from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, localcontext
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from security_lab.budget import BudgetLedger, estimated_token_cost, euros
from security_lab.contracts import BudgetExceeded


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'budget.json'

    def test_pending_requests_and_restart_count_against_cap(self):
        ledger = BudgetLedger(self.path, 1, 1)
        first = ledger.reserve('0.7')
        restarted = BudgetLedger(self.path, 1, 1)
        with self.assertRaises(BudgetExceeded):
            restarted.reserve('0.4')
        ledger.settle(first, '0.2')
        ledger.reserve('0.8')
        self.assertEqual(ledger.snapshot()['accounted_eur'], '1.0')

    def test_overrun_is_preserved_and_halts_future_requests(self):
        ledger = BudgetLedger(self.path, 5, 1)
        entry = ledger.reserve('0.5')
        self.assertFalse(ledger.settle(entry, '0.8'))
        self.assertEqual(ledger.snapshot()['accounted_eur'], '0.8')
        restarted = BudgetLedger(self.path, 5, 1)
        with self.assertRaises(BudgetExceeded):
            restarted.reserve('0.1')

    def test_reservation_cannot_be_settled_twice(self):
        ledger = BudgetLedger(self.path, 1, 1)
        entry = ledger.reserve('0.5')
        ledger.settle(entry, '0.1')
        with self.assertRaises(BudgetExceeded):
            ledger.settle(entry, 0)

    def test_reservation_id_collision_preserves_the_original_entry(self):
        ledger = BudgetLedger(self.path, 1, 1)
        old = ledger.reserve('0.4')
        ledger.settle(old, '0.2')
        before = self.path.read_bytes()
        with patch('security_lab.budget.uuid4') as duplicate:
            duplicate.return_value.hex = old
            with self.assertRaises(BudgetExceeded):
                ledger.reserve('0.1')
        self.assertEqual(self.path.read_bytes(), before)

    def test_corruption_and_existing_lock_fail_closed(self):
        self.path.write_text('{bad json', encoding='utf-8')
        ledger = BudgetLedger(self.path, 1, 1)
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.1')
        self.assertFalse(ledger.lock_path.exists())
        ledger.lock_path.write_text('interrupted process', encoding='utf-8')
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.1')
        self.assertTrue(ledger.lock_path.exists())

    def test_parallel_reservations_never_exceed_cap(self):
        def attempt(_):
            try:
                BudgetLedger(self.path, 1, 1).reserve('0.4')
                return True
            except BudgetExceeded:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            success = sum(pool.map(attempt, range(20)))
        self.assertLessEqual(success, 2)
        self.assertEqual(float(BudgetLedger(self.path, 1, 1).snapshot()['accounted_eur']), success * 0.4)

    def test_invalid_amounts_or_project_cap_rejected(self):
        for invalid in (251, float('nan'), float('inf'), 0, -1, True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                BudgetLedger(self.path, invalid)
        ledger = BudgetLedger(self.path)
        for invalid in (float('nan'), 0, -1, True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ledger.reserve(invalid)
        self.assertFalse(self.path.exists())

    def test_per_request_ceiling_enforced_before_file_creation(self):
        ledger = BudgetLedger(self.path, 10, '0.1')
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.11')
        self.assertFalse(self.path.exists())

    def test_rounding_cannot_create_room_for_a_reservation_or_claim(self):
        ledger = BudgetLedger(self.path, 1, 1)
        with localcontext() as low_precision:
            low_precision.prec = 2
            maximum = estimated_token_cost(32768, 1024, Decimal('0.15'), Decimal('0.60'))
            self.assertEqual(maximum, Decimal('0.0055296'))
            ledger.settle(ledger.reserve('1'), '0.99999')
            self.assertEqual(ledger.snapshot()['remaining_eur'], '0.00001')
            too_much = '0.0000100000000000000000000000000000001'
            original = self.path.read_bytes()
            with self.assertRaises(BudgetExceeded):
                ledger.review_study(too_much, study_plan_sha256='a' * 64)
            with self.assertRaises(BudgetExceeded):
                ledger.reserve(too_much)
            self.assertEqual(self.path.read_bytes(), original)
            ledger.reserve('0.00001')
            self.assertEqual(Decimal(ledger.snapshot()['accounted_eur']), 1)
            self.assertEqual(low_precision.prec, 2)

    def test_exact_cost_and_overrun_preserve_prior_settlements(self):
        ledger = BudgetLedger(self.path, 1, 1)
        old = ledger.reserve('0.5')
        ledger.settle(old, '0.5000')
        original = ledger.snapshot()['reservations'][old]
        current = ledger.reserve('0.5')
        cost = estimated_token_cost(500000, 1, Decimal('1'), Decimal('1E-40'))
        self.assertEqual(cost, Decimal('0.5' + '0' * 44 + '1'))
        self.assertFalse(ledger.settle(current, cost))
        after = BudgetLedger(self.path, 1, 1).snapshot()
        self.assertTrue(after['halted'])
        self.assertEqual(after['reservations'][old], original)
        self.assertEqual(after['reservations'][current]['amount_eur'], str(cost))
        self.assertGreater(Decimal(after['accounted_eur']), 1)
        self.assertEqual(Decimal(after['remaining_eur']), 0)

    def test_invalid_decimal_ranges_and_token_counts_fail_before_charging(self):
        for value in ('1E-999999999', '1E+999999999', 'sNaN', 'Infinity', object()):
            with self.subTest(value=value), self.assertRaises(ValueError):
                euros(value)
        for count in (True, -1, 0.1):
            with self.subTest(count=count), self.assertRaises(ValueError):
                estimated_token_cost(count, 1, Decimal('1'), Decimal('1'))

    def test_inconsistent_reservations_cannot_free_up_spending_room(self):
        ledger = BudgetLedger(self.path, 1, 1)
        pending = ledger.reserve('1')
        original = self.path.read_text()
        for replacement in ({'amount_eur': '0.1'}, {'amount_eur': 1.0},
                            {'state': 'settled', 'amount_eur': '1.001'}):
            changed = json.loads(original)
            changed['reservations'][pending].update(replacement)
            self.path.write_text(json.dumps(changed))
            with self.subTest(replacement=replacement), self.assertRaises(BudgetExceeded):
                ledger.snapshot()
        self.path.write_text(original.replace('"reservations":', '"reservations": {}, "reservations":'))
        with self.assertRaises(BudgetExceeded):
            ledger.snapshot()

    def claim(self):
        ledger = BudgetLedger(self.path, 1, 1)
        ledger.settle(ledger.reserve('0.03', {'model': 'old', 'index': 1}), '0.01')
        with ledger.preflight_study('0.2', study_plan_sha256='a' * 64):
            pass
        metadata = {'study_plan_sha256': 'a' * 64, 'study_attempt_id': 'b' * 32, 'study_request_index': 1}
        return ledger, metadata

    def test_study_binding_and_attempt_order_survive_settlement(self):
        ledger, initial = self.claim()
        with self.assertRaises(BudgetExceeded), ledger.preflight_study('0.8', study_plan_sha256='c' * 64):
            self.fail('Duplicate preflight')
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.1')
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.1', {**initial, 'study_plan_sha256': 'c' * 64}, require_existing=True)
        first = ledger.reserve('0.2', initial, require_existing=True)
        ledger.settle(first, '0.075')
        second = {**initial, 'study_request_index': 2}
        for invalid in (initial, {**second, 'study_request_index': 2.0},
                        {**second, 'study_attempt_id': 'd' * 32}, {**second, 'study_request_index': 3}):
            with self.subTest(invalid=invalid), self.assertRaises(BudgetExceeded):
                ledger.reserve('0.01', invalid, require_existing=True)
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.125000000000000000000000000000001', second, require_existing=True)
        entry = ledger.reserve('0.125', second, require_existing=True)
        self.assertTrue(ledger.settle(entry, '0.125'))
        self.assertEqual(Decimal(ledger.snapshot()['accounted_eur']), Decimal('0.21'))

    def test_ledger_replacement_or_foreign_settlement_stops_bound_study(self):
        ledger, initial = self.claim()
        original = self.path.read_bytes()
        changed = json.loads(original)
        previous, = changed['reservations'].values()
        previous['metadata']['index'] = True
        self.path.write_text(json.dumps(changed))
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.1', initial, require_existing=True)
        self.path.write_bytes(original)
        entry = ledger.reserve('0.1', initial, require_existing=True)
        other = BudgetLedger(self.path, 1, 1)
        other.settle(other.reserve('0.1'), '0.02')
        before = self.path.read_bytes()
        with self.assertRaises(BudgetExceeded):
            ledger.settle(entry, '0.03')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(other.snapshot()['reservations'][entry]['state'], 'reserved')

    @unittest.skipUnless(os.name == 'posix', 'Directory fsync requires POSIX')
    def test_directory_sync_after_publish_fails_closed(self):
        ledger, initial = self.claim()
        sync = os.fsync
        def fail_directory(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError('directory fsync failed')
            sync(fd)
        with patch('os.fsync', side_effect=fail_directory), self.assertRaisesRegex(OSError, 'directory fsync'):
            ledger.reserve('0.1', initial, require_existing=True)
        with self.assertRaises(BudgetExceeded):
            ledger.reserve('0.1', initial, require_existing=True)
        restored = BudgetLedger(self.path, 1, 1).snapshot()
        self.assertCountEqual([e['state'] for e in restored['reservations'].values()], ['settled', 'reserved'])


if __name__ == '__main__':
    unittest.main()

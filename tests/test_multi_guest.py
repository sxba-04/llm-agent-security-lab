"""Verify the guest barriers and cold inspection without booting a VM."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from analysis import live_guest, multi_runs, series_worker, vm_drill, vm_guest, vm_image
from tests.test_live_guest import _inventory
from tests.test_vm_evidence import _boot


class MultiGuestTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root, self.copy = base / "data", base / "copy"
        self.root.mkdir()
        boot = _boot()
        identity = {key: boot[key] for key in ("boot_id", "kernel")}
        env = {key: boot[key] for key in ("uid", "interfaces", "filesystem")}
        self.environment = self.enterContext(patch.object(vm_guest, "_environment", return_value=env))
        self.enterContext(patch.object(vm_guest, "_identity", return_value=identity))
        self.enterContext(patch.object(vm_guest, "_seccomp", return_value="passed"))
        self.enterContext(patch.object(vm_guest.check_worker_isolation, "run_probe", return_value=boot["isolation"]))
        self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))

    def _invoke(self, root, mode, receive):
        with (patch("sys.argv", ["guest", mode]), patch.object(vm_guest, "_ROOT", root),
              patch.object(vm_guest, "_emit", receive)):
            live_guest.main()

    def test_only_fixed_offline_modes(self):
        self.assertIn("analysis/multi_runs.py", vm_image.GUEST_FILES)
        with patch.object(vm_drill, "_tool", return_value="qemu"):
            for mode in ("multi-capture", "multi-inspect"):
                command = vm_drill._command(self.root, mode)
                self.assertEqual(command[command.index("-nic") + 1], "none")
                self.assertTrue(command[command.index("-append") + 1].endswith(" lab=" + mode))
            for mode in ("multi", "multi-resume", "multi-inspect lab=multi-capture"):
                with self.subTest(mode=mode), self.assertRaises(ValueError):
                    vm_drill._command(self.root, mode)

    def test_unconfirmed_partial_run_cannot_issue_the_followup_request(self):
        stages = []

        def disconnected(stage, _payload):
            stages.append(stage)
            if stage == "receipt-2":
                raise ValueError("No confirmation")

        with self.assertRaisesRegex(ValueError, "No confirmation"):
            self._invoke(self.root, "multi-capture", disconnected)
        self.environment.assert_called_once_with("capture")
        self.assertEqual(stages, ["boot", *series_worker.STAGES[:5]])
        self.assertTrue((self.root / "live/receipt-2.json").is_file())
        self.assertFalse((self.root / "live/sent-3.json").exists())
        budget = json.loads((self.root / "live/budget.json").read_bytes())
        self.assertEqual(len(budget["reservations"]), 2)

    def test_cold_copy_retains_incomplete_run_without_retry_or_repair(self):
        messages = {}

        def receive(kind, payload):
            messages[kind] = payload
            if kind == "cut":
                shutil.copytree(self.root, self.copy)
                raise SystemExit(2)

        with self.assertRaises(SystemExit):
            self._invoke(self.root, "multi-capture", receive)
        self.assertEqual(tuple(messages), ("boot", *series_worker.STAGES, "cut"))
        final = messages["sent-3"]
        report = multi_runs.check(final["runs"], final["bookings"], "sent-3")
        self.assertEqual((report["completed_runs"], report["incomplete_runs"]), (1, 1))
        before = _inventory(self.copy)
        with (patch.object(multi_runs, "run", side_effect=AssertionError),
              patch.object(vm_guest.budget.BudgetLedger, "_locked", side_effect=AssertionError),
              patch("subprocess.Popen", side_effect=AssertionError)):
            self._invoke(self.copy, "multi-inspect", receive)
        self.environment.assert_called_with("inspect")
        self.assertEqual(_inventory(self.copy), before)
        self.assertEqual(messages["inspected"]["runs"], final["runs"])
        self.assertEqual(messages["inspected"]["files"], final["bookings"])
        with patch.object(vm_guest, "_emit", side_effect=AssertionError), self.assertRaises(ValueError):
            live_guest._inspect(self.copy)

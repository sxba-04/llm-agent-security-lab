"""Portable host protocol tests. The simulated frames make no claim of an actual VM boot."""
from contextlib import nullcontext
from copy import deepcopy
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from analysis import live_drill as host, live_guest, live_runs, multi_drill, multi_runs, vm_guest
from tests.test_vm_evidence import _boot


class HostFrames(unittest.TestCase):
    driver = live_runs
    protocol = host.FullSnapshots

    @classmethod
    def setUpClass(cls):
        boot = _boot()
        cls.payloads = {}

        def emit(kind, payload):
            cls.payloads[kind] = payload
            if kind == "cut":
                raise SystemExit(2)

        identity = {key: boot[key] for key in ("boot_id", "kernel")}
        environment = {key: boot[key] for key in ("uid", "interfaces", "filesystem")}
        with (tempfile.TemporaryDirectory() as tmp, patch.object(vm_guest, "_emit", emit),
              patch.object(vm_guest, "_identity", return_value=identity),
              patch.object(vm_guest, "_seccomp", return_value="passed"),
              patch.object(vm_guest.check_worker_isolation, "run_probe", return_value=boot["isolation"]),
              patch("security_lab.providers._http_transport", side_effect=AssertionError)):
            try:
                live_guest._capture(Path(tmp).resolve(), environment, driver=cls.driver)
            except SystemExit as error:
                if error.code != 2 or "cut" not in cls.payloads:
                    raise
        last = cls.payloads["sent-3"]
        cls.cold = {"kernel": boot["kernel"], "boot_id": str(uuid4()), "files": last["bookings"],
                    "runs": last["runs"], **{k: v for k, v in cls.payloads["cut"].items() if k != "full_length"}}

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.process = SimpleNamespace(stdin=BytesIO(), stdout=None)
        self.image = "c" * 64
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError))
        self.enterContext(patch("sys.stdout", StringIO()))
        for part in ("incoming", "outgoing"):
            (self.root / part).mkdir()
        self.frames = {key: b"LAB " + json.dumps({"kind": key, "payload": value}).encode()
                       for key, value in self.payloads.items()}
        self.enterContext(patch.object(host.vm, "_line", side_effect=self.frames.values()))

    def _capture(self, courier):
        with patch.object(host, "_receive_copy", side_effect=courier):
            return host._capture(self.process, self.root, self.image, self.protocol)


class ActiveBackupTests(HostFrames):

    def test_only_confirmed_checkpoints_advance_and_recovery_precedes_cold_inspection(self):
        log = []
        last_seen = []

        def courier(target, source, digest):
            raw = source.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
            self.assertEqual(len(self.process.stdin.getvalue().splitlines()), len(log) + 1)
            target.write_bytes(raw)
            log.append(target.name)
            last_seen.append(raw)

        captured = self._capture(courier)
        boot, stages, rows, cut = captured
        self.assertEqual(tuple(stages), host.series.STAGES)
        self.assertEqual([r["recovery"]["completed_runs"] for r in rows], [0, 0, 1, 1, 2, 2, 2])
        self.assertEqual([r["file"] for r in rows], log)
        acks = [name + " " + hashlib.sha256(self.frames[name]).hexdigest()
                for name in ("boot", *host.series.STAGES)]
        self.assertEqual(self.process.stdin.getvalue().decode().splitlines(), acks)
        self.assertEqual(boot, self.payloads["boot"])
        self.assertEqual(cut, self.payloads["cut"])
        disk = self.root / "test.raw"
        disk.write_bytes(bytes(512 * 1024))

        def inspect(*args):
            self.assertTrue((self.root / "restored" / "runs" / "summary.json").is_file())
            self.assertEqual(args[-1], "live-inspect")
            return nullcontext(self.process)

        def post_cut(path, source, digest):
            self.assertEqual(path.name, "08-recovery.json")
            path.write_bytes(last_seen[-1])

        with (patch.object(host, "_receive_copy", side_effect=post_cut),
              patch.object(host.vm, "_SIZE", disk.stat().st_size), patch.object(host.vm, "_machine", inspect),
              patch.object(host.vm, "_receive", return_value=(self.cold, b""))):
            report = host._recover(self.root, disk, captured, self.image, self.root / "image")
        self.assertEqual(report["recovery"], rows[-1]["recovery"])
        self.assertEqual(report["recovery"]["open_reservations"], 1)
        self.assertTrue(report["recovery"]["other_plan_blocked"])
        self.assertEqual(json.loads((self.root / "report.json").read_bytes()), report)

    def test_rollback_prevents_ack_and_any_further_processing(self):
        def replay(target, source, digest):
            previous = target.parent / "03-receipt-1.json"
            target.write_bytes((previous if previous.exists() else source).read_bytes())

        with self.assertRaisesRegex(ValueError, "checksum"):
            self._capture(replay)
        self.assertEqual(len(self.process.stdin.getvalue().splitlines()), 4)
        self.assertFalse((self.root / "checked-4").exists())
        self.assertFalse((self.root / "outgoing" / "05-receipt-2.json").exists())

    def test_unrestorable_first_checkpoint_does_not_authorize_first_reservation(self):
        def copy(target, source, digest):
            target.write_bytes(source.read_bytes())

        with (patch.object(host.live_archive, "restore", side_effect=OSError("disk full")),
              self.assertRaises(OSError)):
            self._capture(copy)
        self.assertEqual(len(self.process.stdin.getvalue().splitlines()), 1)
        self.assertFalse((self.root / "frames" / "started.frame").exists())

    def test_stale_or_missing_return_cannot_release_the_guest(self):
        target = self.root / "in"
        original = self.root / "out"
        target.touch()
        with self.assertRaises(FileExistsError):
            host._receive_copy(target, original, "d" * 64)
        target.unlink()
        with patch.object(host.time, "monotonic", side_effect=[0, 999]), self.assertRaises(TimeoutError):
            host._receive_copy(target, original, "d" * 64)

    def test_cold_copy_must_preserve_events_as_well_as_bookings(self):
        cold = deepcopy(self.cold)
        cold["runs"]["events/run-00001.jsonl"] += "\n"
        final = self.payloads["sent-3"]
        with self.assertRaisesRegex(ValueError, "original evidence"):
            host.vm_evidence.check_cold_copy(self.payloads["boot"], self.payloads["cut"], cold,
                                              final["bookings"], "runs", final["runs"])


class IncrementalBackupTests(HostFrames):
    driver = multi_runs
    protocol = multi_drill.Incremental

    @staticmethod
    def _copy(target, source, digest):
        target.write_bytes(source.read_bytes())

    def _recover(self, captured, courier):
        disk = self.root / "disk.raw"
        disk.write_bytes(bytes(512 * 1024))

        def inspect(*args):
            self.assertEqual(args[-1], "multi-inspect")
            self.assertTrue((self.root / "restored" / "runs" / "partial.json").is_file())
            return nullcontext(self.process)

        with (patch.object(host, "_receive_copy", side_effect=courier),
              patch.object(host.vm, "_SIZE", 512 * 1024),
              patch.object(host.vm, "_machine", side_effect=inspect),
              patch.object(host.vm, "_receive", return_value=(self.cold, b""))):
            return host._recover(self.root, disk, captured, self.image, self.root / "image", self.protocol)

    def test_partial_run_is_only_recovered_from_fresh_returns_of_all_packets(self):
        captured = self._capture(self._copy)
        rows = captured[2]
        self.assertEqual([r["recovery"]["completed_runs"] for r in rows], [0, 0, 1, 1, 1, 1, 1])
        self.assertEqual([r["recovery"]["incomplete_runs"] for r in rows][-3:], [1, 1, 1])
        fetched = []

        def post_cut(path, source, digest):
            self.assertEqual(path.parent, self.root / "recovery")
            fetched.append(path.name)
            self._copy(path, source, digest)

        report = self._recover(captured, post_cut)
        self.assertEqual(fetched, [r["file"] for r in rows])
        self.assertEqual(report["recovery"], rows[-1]["recovery"])
        self.assertTrue(report["recovery"]["other_plan_blocked"])
        self.assertEqual(report["recovery"]["receipts"], 2)
        self.assertEqual(report["recovery"]["open_reservations"], 1)

    def test_stale_reservation_after_first_turn_prevents_another_simulated_send(self):
        def replay(path, source, digest):
            if path.name == "06-reserved-3.json":
                source = source.parent / "04-reserved-2.json"
            self._copy(path, source, digest)

        with self.assertRaises(ValueError):
            self._capture(replay)
        self.assertEqual(len(self.process.stdin.getvalue().splitlines()), 6)
        self.assertFalse((self.root / "frames" / "reserved-3.frame").exists())
        self.assertFalse((self.root / "outgoing" / "07-sent-3.json").exists())

    def test_lost_packet_after_failure_cannot_be_substituted_from_earlier_checks(self):
        captured = self._capture(self._copy)

        def lost(path, source, digest):
            if path.name == "05-receipt-2.json":
                raise TimeoutError("Missing partial run")
            self._copy(path, source, digest)

        with self.assertRaises(TimeoutError):
            self._recover(captured, lost)
        self.assertTrue((self.root / "incoming" / "05-receipt-2.json").exists())
        for name in ("restored", "inspect", "report.json"):
            self.assertFalse((self.root / name).exists())

"""Exercise the guest's synchronous barriers on temporary files without starting a VM."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from analysis import live_guest, live_runs, series_worker, vm_drill, vm_guest, vm_image
from tests.test_vm_evidence import _boot


def _inventory(root):
    return {f.relative_to(root): f.read_bytes() for f in root.rglob("*") if f.is_file()}


class LiveGuestTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root, self.copy = base / "data", base / "copy"
        self.root.mkdir()
        self.boot = _boot()
        self.env = {key: self.boot[key] for key in ("uid", "interfaces", "filesystem")}
        identity = {key: self.boot[key] for key in ("boot_id", "kernel")}
        self.enterContext(patch.object(vm_guest, "_identity", return_value=identity))
        self.seccomp = self.enterContext(patch.object(vm_guest, "_seccomp", return_value="passed"))
        self.probe = self.enterContext(patch.object(vm_guest.check_worker_isolation, "run_probe",
                                                    return_value=self.boot["isolation"]))
        self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))

    def test_guest_profiles_are_offline_and_inspection_never_selects_capture(self):
        for name in ("analysis/live_guest.py", "analysis/live_runs.py"):
            self.assertIn(name, vm_image.GUEST_FILES)
        with patch.object(vm_drill, "_tool", return_value="qemu"):
            for mode in ("live-capture", "live-inspect"):
                command = vm_drill._command(self.root, mode)
                self.assertEqual(command[command.index("-nic") + 1], "none")
                self.assertIn("lab=" + mode, command[command.index("-append") + 1])
        with (patch("sys.argv", ["guest", "inspect"]), patch.object(vm_guest, "_environment") as environment,
              patch.object(live_guest, "_capture", side_effect=AssertionError),
              patch.object(live_guest, "_inspect") as inspect):
            live_guest.main()
            environment.assert_called_once_with("inspect")
            inspect.assert_called_once_with(vm_guest._ROOT)

    def test_boot_stops_on_failed_or_skipped_preflight_and_existing_data(self):
        with patch.object(vm_guest, "_emit", side_effect=AssertionError):
            for status in ("failed", "skipped"):
                self.seccomp.return_value = status
                with self.subTest(status=status), self.assertRaises(ValueError):
                    live_guest._capture(self.root, self.env)
            self.seccomp.return_value = "passed"
            self.probe.return_value = {**self.boot["isolation"], "checks": {}}
            with self.assertRaises(ValueError):
                live_guest._capture(self.root, self.env)
            self.assertFalse(any(self.root.iterdir()))
            (self.root / "old").touch()
            self.probe.reset_mock()
            with self.assertRaises(ValueError):
                live_guest._capture(self.root, self.env)
            self.probe.assert_not_called()

    def test_missing_receipt_acknowledgement_blocks_the_next_send(self):
        stages = []

        def disconnected(stage, _payload):
            stages.append(stage)
            if stage == "receipt-1":
                raise ValueError("No confirmation")

        with patch.object(vm_guest, "_emit", disconnected), self.assertRaisesRegex(ValueError, "No confirmation"):
            live_guest._capture(self.root, self.env)
        self.assertEqual(stages, ["boot", "started", "reserved-1", "receipt-1"])
        self.assertTrue((self.root / "live/receipt-1.json").is_file())
        self.assertFalse((self.root / "live/sent-2.json").exists())
        budget = json.loads((self.root / "live/budget.json").read_bytes())
        self.assertEqual(len(budget["reservations"]), 1)

    def test_changed_bytes_after_acknowledgement_prevent_first_send(self):
        def changed(stage, _payload):
            if stage == "started":
                with (self.root / "live/start.json").open("ab") as stream:
                    stream.write(b" ")

        with patch.object(vm_guest, "_emit", changed), self.assertRaisesRegex(ValueError, "changed during transfer"):
            live_guest._capture(self.root, self.env)
        self.assertFalse((self.root / "live/sent-1.json").exists())

    def test_read_only_inspection_matches_both_evidence_sets_and_rejects_extras(self):
        messages = {}

        def receive(kind, payload):
            messages[kind] = payload
            if kind == "cut":
                # Preserve the live bytes before this local test unwinds the write.
                shutil.copytree(self.root, self.copy)
                raise SystemExit(2)

        with patch.object(vm_guest, "_emit", receive), self.assertRaises(SystemExit):
            live_guest._capture(self.root, self.env)
        self.assertEqual(tuple(messages), ("boot", *series_worker.STAGES, "cut"))
        self.assertEqual(messages["boot"], self.boot)
        cut = messages["cut"].copy()
        length = cut.pop("full_length")
        self.assertLess(cut["prefix_length"], length)
        before = _inventory(self.copy)
        with (patch.object(vm_guest, "_emit", receive), patch.object(live_runs, "run", side_effect=AssertionError),
              patch.object(vm_guest.budget.BudgetLedger, "_locked", side_effect=AssertionError),
              patch("subprocess.Popen", side_effect=AssertionError)):
            live_guest._inspect(self.copy)
        self.assertEqual(_inventory(self.copy), before)
        final = messages["sent-3"]
        self.assertEqual(messages["inspected"], {**vm_guest._identity(), **cut, "files": final["bookings"],
                                                 "runs": final["runs"]})
        for name in ("unknown", "live/receipt-3.json", "runs/unknown"):
            extra = self.copy / name
            extra.touch()
            with (self.subTest(extra=name), patch.object(vm_guest, "_emit", side_effect=AssertionError),
                  self.assertRaises(ValueError)):
                live_guest._inspect(self.copy)
            extra.unlink()

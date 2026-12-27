"""Test the guest protocol and disk boundary locally, without pretending to boot a VM."""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from analysis import series_worker as series, vm_guest as guest


_BOOT = {"boot_id": "196ad4e9-b36c-4c7f-bb3d-69d79e3bc050", "kernel": "test"}
_ENV = {"uid": 1000, "filesystem": "ext4", "interfaces": ["lo"]}
_REPORT = {"status": "passed", "preflight_passed": True, "checks": {str(i): True for i in range(14)}}


def _inventory(root):
    return {f.relative_to(root): f.read_bytes() for f in root.rglob("*") if f.is_file()}


class GuestProtocolTests(unittest.TestCase):
    def test_digest_binds_prefix_and_exact_bytes_without_line_feed(self):
        expected = b'LAB {"kind":"started","payload":{"fixture":true}}'
        correct = b"started " + hashlib.sha256(expected).hexdigest().encode() + b"\n"
        for ack in (correct, b"", correct[:-1], correct.replace(b"started", b"receipt-1"),
                    b"started " + hashlib.sha256(expected + b"\n").hexdigest().encode() + b"\n"):
            output = BytesIO()
            with (self.subTest(ack=ack), patch("sys.stdin", SimpleNamespace(buffer=BytesIO(ack))),
                  patch("sys.stdout", SimpleNamespace(buffer=output))):
                if ack == correct:
                    guest._emit("started", {"fixture": True})
                else:
                    with self.assertRaises(ValueError):
                        guest._emit("started", {"fixture": True})
                self.assertEqual(output.getvalue(), expected + b"\n")

    def test_final_barriers_never_release_on_input_or_disconnect(self):
        for kind in ("cut", "inspected"):
            for raw in (b"", b"continue\n"):
                with (self.subTest(kind=kind, raw=raw),
                      patch("sys.stdin", SimpleNamespace(buffer=BytesIO(raw))),
                      patch("sys.stdout", SimpleNamespace(buffer=BytesIO())),
                      self.assertRaises(SystemExit) as stopped):
                    guest._emit(kind, {})
                self.assertEqual(stopped.exception.code, 2)

    def test_skip_is_distinct_from_the_sender_socket_test_actually_passing(self):
        for status, output, expected in ((0, b"Ran 1 test in 1.0s\n\nOK\n", "passed"),
                                         (0, b"Ran 1 test in 1.0s\n\nOK (skipped=1)\n", "skipped"),
                                         (0, b"Ran 0 tests in 0s\n\nOK\n", "failed"),
                                         (1, b"Ran 1 test in 1.0s\n\nFAILED\n", "failed")):
            result = subprocess.CompletedProcess([], status, b"", output)
            with self.subTest(expected=expected), patch.object(subprocess, "run", return_value=result) as run:
                self.assertEqual(guest._seccomp(), expected)
                self.assertEqual(run.call_args.args[0][-1], guest._SOCKET_TEST)
                self.assertNotIn("OPENAI_API_KEY", run.call_args.kwargs["env"])

    @unittest.skipUnless(os.name == "posix", "A Linux guest requires POSIX mount and UID checks")
    def test_require_unprivileged_user_separate_disk_and_no_other_interfaces(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        disk = base.stat().st_dev
        dev = f"{os.major(disk)}:{os.minor(disk)}"
        mounted = f"31 1 {dev} / /data rw,nodev,nosuid,noexec,relatime shared:1 - ext4 /dev/vda rw\n"
        readonly = mounted.replace("rw", "ro")
        with (patch.object(guest, "_ROOT", base), patch.object(guest.sys, "platform", "linux"),
              patch.object(os, "getuid", return_value=1000) as real,
              patch.object(os, "geteuid", return_value=1000) as uid,
              patch.object(guest.socket, "if_nameindex", return_value=[(1, "lo")]) as interfaces,
              patch.object(Path, "read_text", return_value=mounted) as mounts):
            self.assertEqual(guest._environment("capture"), _ENV)
            with self.assertRaises(ValueError):
                guest._environment("inspect")
            mounts.return_value = readonly
            self.assertEqual(guest._environment("inspect"), _ENV)
            for value in ("", mounted * 2, readonly, mounted.replace("rw,", "rw,ro,"),
                          mounted.replace("ext4", "tmpfs"), mounted.replace("/data", "/other"),
                          mounted.replace(dev, "999:999"), mounted.replace("/dev/vda", "/dev/vda1"),
                          *(mounted.replace(flag, "") for flag in ("nodev,", "nosuid,", "noexec,"))):
                mounts.return_value = value
                with self.subTest(mount=value), self.assertRaises(ValueError):
                    guest._environment("capture")
            mounts.return_value = mounted
            interfaces.return_value = [(1, "lo"), (2, "eth0")]
            with self.assertRaises(ValueError):
                guest._environment("capture")
            interfaces.return_value = [(1, "lo")]
            for ids in ((0, 0), (999, 999), (0, 1000), (1000, 0)):
                real.return_value, uid.return_value = ids
                with self.subTest(ids=ids), self.assertRaises(ValueError):
                    guest._environment("capture")


class GuestDiskTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.source, self.copy = root / "data", root / "copy"
        self.source.mkdir()
        self.probe = self.enterContext(patch.object(guest.check_worker_isolation, "run_probe", return_value=_REPORT))
        self.enterContext(patch.object(guest, "_seccomp", return_value="passed"))
        self.enterContext(patch.object(guest, "_identity", return_value=_BOOT))
        self.enterContext(patch("security_lab.providers._http_transport", side_effect=AssertionError))

    def test_no_disk_activity_if_isolation_incomplete_or_disk_claimed(self):
        with patch.object(guest, "_emit", side_effect=AssertionError):
            for checks in ({}, {**_REPORT["checks"], "1": 1}, {**_REPORT["checks"], "0": False}):
                self.probe.return_value = {**_REPORT, "checks": checks}
                with self.assertRaises(ValueError):
                    guest._capture(self.source, _ENV)
                self.assertFalse(any(self.source.iterdir()))
            (self.source / "old").touch()
            self.probe.reset_mock()
            with self.assertRaises(ValueError):
                guest._capture(self.source, _ENV)
            self.probe.assert_not_called()

    def test_partial_real_transaction_survives_in_copy_and_inspection_is_read_only(self):
        messages = {}

        def receive(kind, payload):
            messages[kind] = payload
            if kind == "cut":
                # Preserve the exact observed bytes before Python unwinds the
                # transaction in this local test. VM loss is a separate exercise.
                shutil.copytree(self.source, self.copy)
                raise SystemExit(2)

        with patch.object(guest, "_emit", receive), self.assertRaises(SystemExit):
            guest._capture(self.source, _ENV)
        self.assertEqual(tuple(messages), ("boot", "controls", *series.STAGES, "cut"))
        self.assertEqual(messages["boot"], {**_BOOT, **_ENV, "isolation": _REPORT, "seccomp": "passed"})
        cut = messages["cut"].copy()
        size = cut.pop("full_length")
        self.assertLess(cut["prefix_length"], size)
        self.assertEqual(cut["lock_pid"], os.getpid())
        live = self.copy / "live"
        temp = live / cut["temp_name"]
        prefix = temp.read_bytes()
        self.assertEqual(hashlib.sha256(prefix).hexdigest(), cut["prefix_sha256"])
        self.assertTrue(prefix.endswith(b'"state": "settled"'))
        with self.assertRaises(json.JSONDecodeError):
            json.loads(prefix)
        published = (live / "budget.json").read_bytes()
        self.assertEqual(published, messages["sent-3"]["budget.json"].encode())
        self.assertEqual([row["state"] for row in json.loads(published)["reservations"].values()],
                         ["settled", "settled", "reserved"])
        before = _inventory(self.copy)
        with (patch.object(guest, "_emit", receive), patch.object(series, "run", side_effect=AssertionError),
              patch.object(guest.budget.BudgetLedger, "_locked", side_effect=AssertionError),
              patch.object(subprocess, "Popen", side_effect=AssertionError)):
            guest._inspect(self.copy)
        self.assertEqual(_inventory(self.copy), before)
        self.assertEqual(messages["inspected"], {**_BOOT, **cut, "files": messages["sent-3"],
                                                 "control_files": messages["controls"]["files"]})
        for path, content in ((temp, prefix[:-1]), (temp, published), (live / "budget.json.lock", b"0"),
                              (live / "receipt-3.json", b"{}"), (self.copy / "control-backup" / "extra", b"{}")):
            with self.subTest(path=path), patch.object(guest, "_emit", side_effect=AssertionError):
                original = path.read_bytes() if path.exists() else None
                path.write_bytes(content)
                with self.assertRaises(ValueError):
                    guest._inspect(self.copy)
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)

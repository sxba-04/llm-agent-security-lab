"""Portable host protocol checks. No QEMU instance, guest boot or power loss is claimed."""
import hashlib
from io import BytesIO, StringIO
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from analysis import series_worker as series, vm_drill as host, vm_guest as guest
from tests.test_vm_evidence import _boot


def _frame(kind, payload):
    return b"LAB " + json.dumps({"kind": kind, "payload": payload}, separators=(",", ":")).encode()


class HostProtocolTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.process = SimpleNamespace(stdin=BytesIO(), stdout=MagicMock())
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError))

    def test_fragmented_frame_boundaries_timeout_and_disconnect(self):
        stream = self.process.stdout
        with (patch.object(host.select, "select", return_value=([stream], [], [])) as ready,
              patch.object(host.os, "read") as read):
            read.side_effect = [b"LA", b"B ", b'{"kind":"boot",', b'"payload":{}}\n']
            self.assertEqual(host._receive(self.process, "boot"), ({}, _frame("boot", {})))
            for parts in ([b""], [b"unfinished", b""], [b"first\nsecond\n"], [b"first\ntail"],
                          [b"x" * host.archive._ARCHIVE_LIMIT, b"\n"]):
                read.side_effect = parts
                with self.subTest(length=len(parts[0])), self.assertRaises(ValueError):
                    host._line(stream)
            ready.return_value = ([], [], [])
            with self.assertRaises(TimeoutError):
                host._line(stream)

    def test_unexpected_and_ambiguous_frames_are_never_acknowledged(self):
        cases = (b"unrelated", _frame("controls", _boot()), _frame("boot", []),
                 b'LAB {"kind":"boot","kind":"boot","payload":{}}',
                 b'LAB {"kind":"boot","payload":{"x":NaN}}',
                 b'LAB {"kind":"boot","payload":{},"extra":false}')
        for index, raw in enumerate(cases):
            folder = host.drill._new_folder(self.root / f"case-{index}")
            with self.subTest(case=index), patch.object(host, "_line", return_value=raw), self.assertRaises(ValueError):
                host._capture(self.process, folder, self.root / "backup.json", None, "a" * 64)
            self.assertFalse(any((folder / "checkpoints").iterdir()))
        self.assertEqual(self.process.stdin.getvalue(), b"")

    def test_archive_before_acknowledgement_and_no_retry_on_short_write(self):
        raw = _frame("boot", {})
        frame = self.root / "boot.frame"

        def partial_write(ack):
            self.assertEqual(frame.read_bytes(), raw + b"\n")
            self.assertEqual(ack, b"boot " + hashlib.sha256(raw).hexdigest().encode() + b"\n")
            return len(ack) - 1

        self.process.stdin = MagicMock()
        self.process.stdin.write.side_effect = partial_write
        with self.assertRaises(ValueError):
            host._ack(self.process, self.root, "boot", raw)
        with self.assertRaises(FileExistsError):
            host._ack(self.process, self.root, "boot", raw)
        self.process.stdin.write.assert_called_once()

    def test_wait_for_copy_has_a_deadline_and_rejects_the_original(self):
        original = self.root / "source.json"
        original.touch()
        with (patch("sys.stdout", StringIO()), patch.object(host.time, "monotonic", side_effect=[0, 1000]),
              patch.object(host.time, "sleep", side_effect=AssertionError),
              patch.object(host.vm_backup, "restore", side_effect=AssertionError)):
            with self.assertRaises(TimeoutError):
                host._confirm(original, self.root / "missing", "a" * 64, self.root)
        with (patch("sys.stdout", StringIO()), patch.object(host.vm_backup, "restore", side_effect=AssertionError),
              self.assertRaises(ValueError)):
            host._confirm(original, original, "a" * 64, self.root)

    def test_disk_clone_requires_same_length_and_digest_without_overwriting(self):
        source = self.root / "disk.raw"
        original = b"disposable test data"
        source.write_bytes(original)
        clone = host.drill._new_folder(self.root / "clone")
        with patch.object(host, "_SIZE", len(original)):
            self.assertEqual(host._clone(source, clone), hashlib.sha256(original).hexdigest())
            copied = clone / "disk.raw"
            self.assertFalse(copied.samefile(source))
            self.assertEqual(copied.read_bytes(), original)
            with self.assertRaises(FileExistsError):
                host._clone(source, clone)
            for index, bad in enumerate((original[:-1], original.upper())):
                target = host.drill._new_folder(self.root / f"incomplete-{index}")
                with (patch.object(host.shutil, "copyfileobj", side_effect=lambda src, dst: dst.write(bad)),
                      self.assertRaises(ValueError)):
                    host._clone(source, target)
        self.assertEqual(source.read_bytes(), original)

    def test_only_the_pinned_image_can_reach_an_offline_command(self):
        manifest = {}
        for name in ("vmlinuz", "initramfs.gz"):
            (self.root / name).write_bytes(name.encode())
            manifest[name] = hashlib.sha256(name.encode()).hexdigest()
        raw = json.dumps(manifest).encode()
        (self.root / "image.json").write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        host._image(self.root, digest)
        with patch.object(host, "_tool", return_value="mocked"):
            for mode in ("capture", "inspect"):
                args = host._command(self.root, mode)
                for flag in ("-nic", "-monitor", "-display"):
                    self.assertEqual(args[args.index(flag) + 1], "none")
                self.assertIn("-nodefaults", args)
                self.assertIn("lab=" + mode, args[args.index("-append") + 1])
            with self.assertRaises(ValueError):
                host._command(self.root, "unexpected")
        (self.root / "initramfs.gz").write_bytes(b"changed")
        with self.assertRaises(ValueError), host._machine(self.root, digest, self.root, "capture"):
            self.fail("Modified image accepted")

    def test_controller_reaps_its_child_on_abort_and_refuses_unexpected_shutdown(self):
        for code, trailing, aborted in ((-9, b"", True), (0, b"", False), (-9, b"extra", False)):
            process = MagicMock()
            process.poll.return_value = None
            process.wait.return_value = code
            process.stdout = BytesIO(trailing)
            with (self.subTest(code=code, trailing=trailing), patch.object(host, "_image"),
                  patch.object(host, "_tool", return_value="mocked"),
                  patch.object(host.signal, "SIGKILL", 9, create=True),
                  patch.object(host.subprocess, "Popen") as start):
                start.return_value.__enter__.return_value = process
                with (self.assertRaises(TimeoutError if aborted else ValueError),
                      host._machine(self.root, "a" * 64, self.root, "capture")):
                    if aborted:
                        raise TimeoutError("simulated disconnect")
                process.kill.assert_called_once()
                process.wait.assert_called_once()
                self.assertNotIn("OPENAI_API_KEY", start.call_args.kwargs["env"])


class HostCaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Obtain real synthetic checkpoints once. Only the guest environment is a fixture.
        boot = _boot()
        cls.frames = {}

        def record(kind, payload):
            cls.frames[kind] = _frame(kind, payload)
            if kind == "cut":
                raise SystemExit(2)

        identity = {key: boot[key] for key in ("boot_id", "kernel")}
        environment = {key: boot[key] for key in ("uid", "interfaces", "filesystem")}
        with (tempfile.TemporaryDirectory() as tmp, patch.object(guest, "_emit", record),
              patch.object(guest, "_identity", return_value=identity), patch.object(guest, "_seccomp", return_value="passed"),
              patch.object(guest.check_worker_isolation, "run_probe", return_value=boot["isolation"]),
              patch("security_lab.providers._http_transport", side_effect=AssertionError)):
            try:
                guest._capture(Path(tmp).resolve(), environment)
            except SystemExit as error:
                if error.code != 2 or "cut" not in cls.frames:
                    raise

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = host.drill._new_folder(root / "controller")
        self.backup = root / "backup.json"
        self.process = SimpleNamespace(stdin=BytesIO(), stdout=None)
        self.receive = self.enterContext(patch.object(host, "_line", side_effect=self.frames.values()))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError))
        self.enterContext(patch("sys.stdout", StringIO()))

    def test_positive_capture_prechecks_all_records_and_never_acknowledges_cut(self):
        *_, digest = host._capture(self.process, self.folder, self.backup, None, "a" * 64)
        self.assertEqual(digest, hashlib.sha256(self.backup.read_bytes()).hexdigest())
        frames = self.folder / "checkpoints"
        acks = []
        for kind in ("boot", "controls", *series.STAGES):
            raw = self.frames[kind]
            self.assertEqual((frames / (kind + ".frame")).read_bytes(), raw + b"\n")
            acks.append(f"{kind} {hashlib.sha256(raw).hexdigest()}\n".encode())
        self.assertEqual(self.process.stdin.getvalue(), b"".join(acks))
        self.assertTrue((self.folder / "precheck" / "series" / "sent-3.json").is_file())

    def test_corrupt_second_copy_withholds_final_acknowledgement_and_cut(self):
        copy = self.folder.parent / "copy.json"
        copy.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            host._capture(self.process, self.folder, self.backup, copy, "a" * 64)
        self.assertTrue(self.backup.is_file())
        self.assertFalse((self.folder / "precheck").exists())
        self.assertNotIn(b"sent-3 ", self.process.stdin.getvalue())
        self.assertEqual(self.receive.call_count, len(self.frames) - 1)

    def test_select_independent_copy_for_precheck_before_releasing_final_stage(self):
        copy = self.folder.parent / "independent.json"
        publish = host.vm_backup.write_backup

        def duplicate(*args):
            digest = publish(*args)
            copy.write_bytes(self.backup.read_bytes())
            return digest

        restore = host.vm_backup.restore

        def precheck(path, digest, directory):
            self.assertEqual(path, copy)
            self.assertNotIn(b"sent-3 ", self.process.stdin.getvalue())
            return restore(path, digest, directory)

        with (patch.object(host.vm_backup, "write_backup", duplicate),
              patch.object(host.vm_backup, "restore", side_effect=precheck) as actual):
            host._capture(self.process, self.folder, self.backup, copy, "a" * 64)
        actual.assert_called_once()
        self.assertIn(b"sent-3 ", self.process.stdin.getvalue())

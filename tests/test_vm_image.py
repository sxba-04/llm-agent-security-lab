"""Verify offline guest inputs and packaging without any external tools."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from analysis import vm_image as image


class VMImageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.packages = self.root / "packages"
        self.packages.mkdir()
        self.run_tool = self.enterContext(patch.object(subprocess, "run"))

    def test_locked_packages_and_guest_sources(self):
        names = set()
        for line in image.LOCK.read_text(encoding="ascii").splitlines():
            self.assertRegex(line, r"^[0-9a-f]{64}  pool/main/[^/]+/[^/]+/[^/]+_amd64\.deb$")
            name = Path(line.split()[1]).name.split("_")[0]
            self.assertNotIn(name, names)
            names.add(name)
        self.assertEqual(sum(name.startswith("linux-image-") for name in names), 1)
        for required in ("busybox-static", "bubblewrap", "libseccomp2", "util-linux", "python3.13-minimal"):
            self.assertIn(required, names)
        for path in image.GUEST_FILES:
            self.assertTrue((image.ROOT / path).is_file(), path)

    def test_only_verified_bytes_reach_the_extractor(self):
        package = self.packages / "demo_1_amd64.deb"
        raw = b"synthetic package"
        package.write_bytes(raw)
        line = f"{hashlib.sha256(raw).hexdigest()}  pool/main/d/demo/{package.name}\n"
        lock = self.root / "lock"
        self.enterContext(patch.object(image, "LOCK", lock))
        dest = self.root / "dest"
        lock.write_text(line, encoding="ascii")
        image._unpack(self.packages, dest)
        self.run_tool.assert_called_once_with(["dpkg-deb", "-x", "-", dest], input=raw, check=True)
        for invalid, max_calls in ((line.replace("pool/main", "other"), 0),
                                   (line.replace("/d/", "/../"), 0), (line + line, 1)):
            self.run_tool.reset_mock()
            lock.write_text(invalid, encoding="ascii")
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                image._unpack(self.packages, dest)
            self.assertLessEqual(self.run_tool.call_count, max_calls)
        self.run_tool.reset_mock()
        lock.write_text(line, encoding="ascii")
        package.write_bytes(raw + b"changed")
        with self.assertRaises(ValueError):
            image._unpack(self.packages, dest)
        self.run_tool.assert_not_called()

    def test_archive_has_sorted_paths_and_no_host_time_or_target_name(self):
        tree = self.root / "tree"
        (tree / "lab").mkdir(parents=True)
        (tree / "lab/demo file").touch()
        (tree / "init").touch()
        loader = tree / "usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2"
        loader.parent.mkdir(parents=True)
        loader.touch()

        def fake_cpio(command, *, cwd, input, stdout, check):
            self.assertEqual(cwd, tree)
            self.assertTrue(check)
            for required in ("cpio", "--null", "--owner=0:0", "--reproducible", "newc"):
                self.assertIn(required, command)
            self.assertEqual(input, b"init\0lab\0lab/demo file\0usr\0usr/lib\0usr/lib/x86_64-linux-gnu\0"
                                    b"usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2\0")
            stdout.write(b"synthetic cpio")

        self.run_tool.side_effect = fake_cpio
        first, second = self.root / "a.gz", self.root / "b.gz"
        with patch.object(os, "utime") as timestamps:
            image._pack(tree, first)
            timestamps.assert_any_call(tree / "lab/demo file", (0, 0), follow_symlinks=False)
            image._pack(tree, second)
        if os.name == "posix":
            self.assertEqual((tree / "init").stat().st_mode & 0o777, 0o755)
            self.assertEqual(loader.stat().st_mode & 0o777, 0o755)
            self.assertEqual((tree / "lab/demo file").stat().st_mode & 0o777, 0o644)
        raw = first.read_bytes()
        self.assertEqual(raw, second.read_bytes())
        self.assertEqual(raw[4:8], bytes(4))
        self.assertEqual(gzip.decompress(raw), b"synthetic cpio")

    def test_manifest_binds_both_outputs_and_existing_targets_are_untouched(self):
        def unpack(_packages, pool):
            (pool / "boot").mkdir(parents=True)
            (pool / "boot/vmlinuz-demo-cloud-amd64").write_bytes(b"kernel")

        target = self.root / "image"
        with (patch.object(image, "_unpack", side_effect=unpack) as extract,
              patch.object(image, "_runtime"),
              patch.object(image, "_pack", side_effect=lambda _, path: path.write_bytes(b"initramfs"))):
            digest = image.build(self.packages, target)
            with self.assertRaises(FileExistsError):
                image.build(self.packages, target)
            with self.assertRaises(ValueError):
                image.build(self.packages, self.packages / "image")
            extract.assert_called_once()
        raw = (target / "image.json").read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
        self.assertEqual(json.loads(raw), {"vmlinuz": hashlib.sha256(b"kernel").hexdigest(),
                                          "initramfs.gz": hashlib.sha256(b"initramfs").hexdigest()})
        self.run_tool.assert_not_called()

"""Exercise split offline snapshots against the ordinary workspace test fixture."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from analysis import large_backup as large
from security_lab import backup
from security_lab.jobs import _worker_lease
from tests import test_workspace_backup


def _contents(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


class LargeBackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory())).resolve()
        fixture = test_workspace_backup.WorkspaceBackupTests()
        fixture.setUpClass()
        cls.template, cls.source, campaign, _ = fixture.fixture(root)
        cls.campaign = campaign.relative_to(cls.template)
        cls.expected = _contents(cls.template)
        del cls.expected["exports/cache.zip"], cls.expected["workers/retired.lock"]
        cls.sources = {name: (cls.source / name).read_bytes() for name in (*backup.SOURCE_LOCKFILES, "main.py")}
        cls.total = len(cls.expected) + len(cls.sources)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.workspace = shutil.copytree(self.template, self.root / "workspace")
        self.studies = self.workspace / "studies"
        self.bundle = self.root / "bundle"
        self.manifest = self.bundle / "manifest.json"
        self.target = self.root / "recovered"
        self.enterContext(patch.object(large, "PART_FILES", (self.total + 1) // 2))

    def export(self):
        return large.export_workspace(self.workspace, self.source, self.bundle)

    def assert_rejected(self, expected):
        with self.assertRaises((ValueError, OSError)):
            large.verify_workspace_backup(self.bundle, expected)
        with self.assertRaises((ValueError, OSError)):
            large.restore_workspace_backup(self.bundle, self.target, expected)
        self.assertFalse(self.target.exists())

    def test_roundtrip_preserves_every_evidence_and_source_byte_without_replay(self):
        exported = self.export()
        expected = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        parts = sorted(self.bundle.glob("*.zip"))
        self.assertEqual([p.name for p in parts], ["part-0001.zip", "part-0002.zip"])
        for part in parts:
            with zipfile.ZipFile(part) as archive:
                self.assertLessEqual(len(archive.infolist()), large.PART_FILES)
            with self.assertRaises(ValueError):
                backup.verify_workspace_backup(part)
        shutil.rmtree(self.workspace)
        with patch("subprocess.Popen", side_effect=AssertionError), patch("socket.socket", side_effect=AssertionError):
            verified = large.verify_workspace_backup(self.bundle, expected)
            recovered = large.restore_workspace_backup(self.bundle, self.target, expected)
        for report in (exported, verified, recovered):
            self.assertEqual(report["manifest_sha256"], expected)
            self.assertEqual((report["files"], report["parts"]), (self.total, 2))
            self.assertIs(report["source_evidence_complete"], True)
        workspace = Path(recovered["workspace"])
        self.assertEqual(_contents(workspace), self.expected)
        commit = json.loads(self.expected[(self.campaign / "manifest.json").as_posix()])["provenance"]["git_commit"]
        self.assertEqual(_contents(workspace.parent / "source" / commit), self.sources)

    def test_exact_capacity_includes_sources_and_one_more_file_fails_without_publication(self):
        per_part = (self.total + large.MAX_PARTS - 1) // large.MAX_PARTS
        bound = per_part * large.MAX_PARTS
        self.studies.mkdir(exist_ok=True)
        for i in range(bound - self.total):
            (self.studies / f"extra-{i}.json").write_bytes(b"{}")
        with patch.object(large, "PART_FILES", per_part):
            report = self.export()
            self.assertEqual((report["files"], report["parts"]), (bound, large.MAX_PARTS))
            (self.studies / "one-more.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                large.export_workspace(self.workspace, self.source, self.target)
            self.assertFalse(self.target.exists())

    def test_expanded_size_limit_applies_across_parts_including_source(self):
        digest = self.export()["manifest_sha256"]
        limit = sum(map(len, self.expected.values())) + sum(map(len, self.sources.values())) - 1
        with patch.object(backup.archives, "MAX_TOTAL_BYTES", limit):
            self.assert_rejected(digest)
            with self.assertRaises(ValueError):
                large.export_workspace(self.workspace, self.source, self.target)
            self.assertFalse(self.target.exists())

    def test_separate_digest_binds_manifest_bytes(self):
        expected = self.export()["manifest_sha256"]
        self.assert_rejected("0" * 64)
        self.manifest.write_bytes(self.manifest.read_bytes() + b"\n")
        self.assert_rejected(expected)

    def test_matched_manifest_and_part_digests_cannot_hide_a_wrong_file_hash(self):
        self.export()
        manifest = json.loads(self.manifest.read_bytes())
        last = manifest["parts"][-1]
        self.assertEqual(last["sha256"], hashlib.sha256((self.bundle / last["name"]).read_bytes()).hexdigest())
        next(iter(last["files"].values()))["sha256"] = "0" * 64
        self.manifest.write_bytes(json.dumps(manifest, separators=(",", ":")).encode())
        self.assert_rejected(hashlib.sha256(self.manifest.read_bytes()).hexdigest())

    def test_new_empty_start_marker_during_verification_prevents_publication(self):
        verify = large.verify_workspace_backup
        marker = self.studies / "dev-comparison-v2"

        def concurrent_start(*args):
            result = verify(*args)
            marker.mkdir(parents=True)
            return result

        with patch.object(large, "verify_workspace_backup", side_effect=concurrent_start):
            with self.assertRaises(ValueError):
                self.export()
        self.assertTrue(marker.is_dir())
        self.assertFalse(self.bundle.exists())

    def test_cross_part_path_collision_and_unexpected_location_are_rejected(self):
        self.export()
        original = self.manifest.read_bytes()
        first = json.loads(original)["parts"][0]["files"]
        for invalid in [next(iter(first)), "../unmanaged", "workspace/../unmanaged", "workspace/CON"]:
            with self.subTest(path=invalid):
                manifest = json.loads(original)
                files = manifest["parts"][1]["files"]
                files[invalid] = files.pop(next(iter(files)))
                self.manifest.write_bytes(json.dumps(manifest).encode())
                reference = hashlib.sha256(self.manifest.read_bytes()).hexdigest()
                with patch.object(large, "_extract_part", side_effect=AssertionError):
                    self.assert_rejected(reference)
                self.assertFalse((self.root / "unmanaged").exists())

    def test_publication_interrupted_after_parts_does_not_expose_a_partial_set(self):
        link = os.link

        def stop_before_manifest(source, destination):
            if destination == self.manifest:
                self.assertEqual(sorted(p.name for p in self.bundle.iterdir()), ["part-0001.zip", "part-0002.zip"])
                raise OSError("Interrupted before manifest publication")
            return link(source, destination)

        with patch.object(os, "link", side_effect=stop_before_manifest):
            with self.assertRaisesRegex(OSError, "Interrupted before manifest"):
                self.export()
        self.assertFalse(self.bundle.exists())
        self.assertEqual(self.export()["files"], self.total)

    def test_missing_extra_swapped_or_changed_parts_never_publish_a_workspace(self):
        expected = self.export()["manifest_sha256"]
        first, second = sorted(self.bundle.glob("*.zip"))
        a, b = first.read_bytes(), second.read_bytes()
        second.unlink()
        self.assert_rejected(expected)
        second.write_bytes(b)
        extra = self.bundle / "part-0003.zip"
        extra.write_bytes(b)
        self.assert_rejected(expected)
        extra.unlink()
        first.write_bytes(b)
        second.write_bytes(a)
        self.assert_rejected(expected)
        first.write_bytes(a)
        second.write_bytes(b[:-1])
        self.assert_rejected(expected)

    def test_preserves_existing_destinations_and_refuses_live_workspace_output(self):
        internal = self.studies / "bundle"
        with self.assertRaises(ValueError):
            large.export_workspace(self.workspace, self.source, internal)
        self.assertFalse(internal.exists())
        expected = self.export()["manifest_sha256"]
        original = _contents(self.bundle)
        with self.assertRaises(FileExistsError):
            self.export()
        self.target.mkdir()
        (self.target / "keep").write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            large.restore_workspace_backup(self.bundle, self.target, expected)
        self.assertEqual(_contents(self.target), {"keep": b"original"})
        self.assertEqual(_contents(self.bundle), original)

    def test_active_writer_and_interrupted_dev_attempt_stay_ineligible(self):
        lease = _worker_lease(self.workspace / "workers" / "live.lock")
        self.assertIsNotNone(lease)
        try:
            with self.assertRaises(ValueError):
                self.export()
        finally:
            lease.close()
        self.assertFalse(self.bundle.exists())
        (self.studies / "dev-comparison-v2").mkdir(parents=True)
        with self.assertRaises(ValueError):
            self.export()
        self.assertFalse(self.bundle.exists())

    def test_cli_requires_stopped_writers_and_the_separate_digest(self):
        export = ["export", "--workspace", str(self.workspace), "--source", str(self.source),
                  "--output", str(self.bundle)]
        verify = ["verify", str(self.bundle)]
        restore = ["restore", str(self.bundle), str(self.target)]
        output = io.StringIO()
        with redirect_stderr(io.StringIO()), redirect_stdout(output):
            with self.assertRaises(SystemExit):
                large.main(export)
            self.assertFalse(self.bundle.exists())
            self.assertEqual(large.main([*export, "--writers-stopped"]), 0)
            digest = ["--sha256", json.loads(output.getvalue())["manifest_sha256"]]
            for args in (verify, restore):
                with self.assertRaises(SystemExit):
                    large.main(args)
                self.assertNotEqual(large.main([*args, "--sha256", "0" * 64]), 0)
                self.assertFalse(self.target.exists())
                self.assertEqual(large.main([*args, *digest]), 0)
        self.assertTrue(self.target.is_dir())

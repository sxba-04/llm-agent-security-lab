"""Incremental recovery, including semantically invalid but rehashed histories."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from analysis import delta_archive as archive, live_archive, multi_runs, series_archive, series_worker as series
from tests.test_multi_runs import capture
from tests.test_vm_evidence import _boot


_IMAGE = "a" * 64


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


class DeltaArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.boot = _boot()
        with tempfile.TemporaryDirectory() as tmp:
            cls.stages = capture(Path(tmp).resolve())
        with tempfile.TemporaryDirectory() as tmp:
            cls.unrelated = capture(Path(tmp).resolve())

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = self.root / "backup"
        self.folder.mkdir()
        self.target = self.root / "restored"
        self.paths = [self.folder / archive.filename(stage) for stage in series.STAGES]
        for name in ("subprocess.Popen", "socket.socket", "analysis.series_worker.OpenAIModel",
                     "security_lab.budget.BudgetLedger._locked"):
            self.enterContext(patch(name, side_effect=AssertionError))

    def publish(self, count=7):
        prefix = {}
        for path, stage in zip(self.paths[:count], series.STAGES[:count], strict=True):
            prefix[stage] = self.stages[stage]
            sha = archive.write(path, _IMAGE, self.boot, prefix)
        return sha

    def reject(self, sha):
        with self.assertRaises(ValueError):
            archive.restore(self.folder, sha, self.target)
        self.assertFalse(self.target.exists())

    def test_only_changes_are_sent_and_each_prefix_recovers_offline(self):
        previous, prefix, prior = {}, {}, None
        for index, stage in enumerate(series.STAGES):
            with self.subTest(stage=stage):
                item = prefix[stage] = self.stages[stage]
                path = self.folder / f"{index + 1:02d}-{stage}.json"
                sha = archive.write(path, _IMAGE, self.boot, prefix)
                self.assertEqual(_sha(path.read_bytes()), sha)
                if os.name == "posix":
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                data = json.loads(path.read_bytes())
                self.assertEqual(data["previous_sha256"], prior)
                self.assertEqual("boot" in data, not index)
                for area, files in item.items():
                    changed = set(files.items()) - set(previous.get(area, {}).items())
                    self.assertEqual(set(data["changes"][area].items()), changed)
                self.assertEqual(archive.check(self.folder, sha)["stages"], prefix)
                restored = self.root / stage
                result = archive.restore(self.folder, sha, restored)
                self.assertEqual(multi_runs.snapshot(restored, stage), item["runs"])
                self.assertEqual(series_archive.snapshot(restored / "live", stage), item["bookings"])
                self.assertEqual(result["completed_runs"], int(index >= 2))
                self.assertEqual(result["incomplete_runs"], int(index >= 4))
                self.assertEqual(result["receipts"], min(index // 2, 2))
                self.assertEqual(result["open_reservations"], int(index in {1, 3, 5, 6}))
                self.assertIs(result["restart_blocked"], True)
                self.assertEqual(result["model_api_requests"], 0)
                with self.assertRaises(SystemExit) as stopped:
                    series.run(restored / "live", self.fail)
                self.assertEqual(stopped.exception.code, 3)
                previous, prior = item, sha

    def test_wrong_tip_missing_reordered_foreign_and_extra_packets_fail(self):
        tip = self.publish()
        self.reject("0" * 64)
        self.reject(_sha(self.paths[-2].read_bytes()))
        middle = self.paths[3]
        valid = middle.read_bytes()
        middle.unlink()
        self.reject(tip)
        middle.write_bytes(self.paths[2].read_bytes())
        self.reject(tip)
        middle.write_bytes(valid)
        foreign = self.folder / "extra.json"
        foreign.write_bytes(b"{}")
        self.reject(tip)
        foreign.unlink()
        first = self.paths[0]
        first.unlink()
        (self.root / "other").mkdir()
        archive.write(self.root / "other" / first.name, _IMAGE, self.boot, {"started": self.unrelated["started"]})
        first.write_bytes((self.root / "other" / first.name).read_bytes())
        self.reject(tip)

    def test_unchanged_files_and_semantic_errors_fail_even_with_recomputed_hashes(self):
        self.publish()
        packets = [json.loads(path.read_bytes()) for path in self.paths]
        files = self.stages["sent-3"]["runs"]
        for index, area, name, value in (
            (6, "runs", "partial.json", files["partial.json"]),
            (6, "runs", "partial.json", files["partial.json"] + " "),
            (4, "runs", "partial.json", "{}"),
            (3, "runs", "summary.json", files["summary.json"] + "\n"),
            (2, "runs", "../outside", "{}"),
            (2, "bookings", "receipt-1.json", "{}"),
            (1, "bookings", "budget.json", self.unrelated["reserved-1"]["bookings"]["budget.json"]),
        ):
            with self.subTest(index=index, name=name):
                changed = deepcopy(packets)
                changed[index]["changes"][area][name] = value
                prior = None
                for path, packet in zip(self.paths, changed, strict=True):
                    packet["previous_sha256"] = prior
                    raw = (json.dumps(packet, indent=2) + "\n").encode()
                    path.write_bytes(raw)
                    prior = _sha(raw)
                self.reject(prior)
                self.assertFalse((self.root / "outside").exists())

    def test_noncanonical_invalid_or_truncated_tip_cannot_be_restored(self):
        self.publish()
        path = self.paths[-1]
        raw = path.read_bytes()
        for value in (raw[:-12], raw + b" ", raw.replace(b"{", b'{"stage":"sent-3",', 1),
                      raw.replace(b"sent-3", b"sent-4"), b"{}", b"[]", b"x" * (archive._LIMIT + 1)):
            path.write_bytes(value)
            self.reject(_sha(value))

    def test_writer_refuses_stale_predecessors_and_inconsistent_histories(self):
        self.publish(6)
        tip = self.paths[-1]
        changed = deepcopy(self.stages)
        changed["sent-3"]["runs"]["partial.json"] += " "
        for invalid in ({}, dict(reversed(self.stages.items())), changed,
                        {**self.stages, "sent-3": self.unrelated["sent-3"]}):
            with self.assertRaises(ValueError):
                archive.write(tip, _IMAGE, self.boot, invalid)
        self.paths[0].write_bytes(b"{}")
        with self.assertRaises(ValueError):
            archive.write(tip, _IMAGE, self.boot, self.stages)
        self.assertFalse(tip.exists())

    def test_recheck_the_whole_chain_before_publication(self):
        tip = self.publish()
        original = live_archive._verify

        def intervene(*args, **kwargs):
            result = original(*args, **kwargs)
            self.paths[0].write_bytes(b"{}")
            return result

        with patch.object(live_archive, "_verify", intervene):
            self.reject(tip)

    def test_existing_paths_and_aliases_remain_untouched(self):
        tip = self.publish()
        with self.assertRaises(FileExistsError):
            archive.write(self.paths[-1], _IMAGE, self.boot, self.stages)
        with self.assertRaises(ValueError):
            archive.restore(self.folder, tip, self.folder / "nested")
        if os.name == "posix":
            alias = self.root / "alias"
            alias.symlink_to(self.folder, target_is_directory=True)
            with self.assertRaises(ValueError):
                archive.restore(alias, tip, self.target)
            (self.root / "hardlink").hardlink_to(self.paths[0])
            self.reject(tip)
            (self.root / "hardlink").unlink()
        self.target.mkdir()
        with self.assertRaises(FileExistsError):
            archive.restore(self.folder, tip, self.target)
        self.assertFalse(any(self.target.iterdir()))

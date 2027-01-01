"""Fresh starts, current-segment loss and bounded offline checkpoint decoding."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from analysis import segment_archive as archive


def _sha(packet):
    return hashlib.sha256(packet).hexdigest()


def _packet(data):
    return gzip.compress(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())


class SegmentArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.series = uuid4().hex
        self.packets = {}
        self.states = {}
        files, prior = {}, None
        for index in range(1, 14):
            previous = files
            files = {**files, "state.json": str(index).encode(), f"events/{index}.jsonl": '"ä"\r\n'.encode()}
            raw, equivalent, changed = archive.create(index, self.series, files, previous, prior)
            self.packets[index] = raw
            self.states[index] = files
            prior = _sha(raw)
            if index in {1, 3, 5, 7}:
                self.assertEqual((equivalent, changed), (len(raw), len(files)))
            else:
                self.assertEqual(changed, 2)

    def publish(self, index):
        folder = self.root / str(index)
        folder.mkdir()
        for number in range(archive.base(index), index + 1):
            (folder / archive.filename(number)).write_bytes(self.packets[number])
        return folder

    def test_every_prefix_recovers_from_its_own_segment(self):
        for index in range(1, 14):
            with self.subTest(index=index):
                first = max(n for n in (1, 3, 5, 7) if n <= index)
                self.assertEqual(archive.base(index), first)
                folder = self.publish(index)
                steps = {}
                restored = archive.recover(folder, index, _sha(self.packets[index]), on_step=steps.__setitem__)
                self.assertEqual(list(steps), list(range(first, index + 1)))
                self.assertEqual(steps, {i: self.states[i] for i in steps})
                self.assertEqual(restored, self.states[index])
                self.assertIsNot(steps[index], restored)

    def test_missing_corrupt_or_unexpected_package_cannot_roll_back(self):
        folder = self.publish(13)
        tip = _sha(self.packets[13])
        for number in range(7, 14):
            with self.subTest(number=number):
                path = folder / archive.filename(number)
                path.unlink()
                with self.assertRaises(ValueError):
                    archive.recover(folder, 13, tip)
                path.write_bytes(self.packets[number - 1])
                with self.assertRaises(ValueError):
                    archive.recover(folder, 13, tip)
                path.write_bytes(self.packets[number])
        older_tip = _sha(self.packets[12])
        with self.assertRaises(ValueError):
            archive.recover(folder, 13, older_tip)
        (folder / archive.filename(6)).write_bytes(self.packets[6])
        with self.assertRaises(ValueError):
            archive.recover(folder, 13, tip)

    def test_rehashed_tip_still_requires_consistent_members_and_identity(self):
        folder = self.publish(8)
        original = json.loads(gzip.decompress(self.packets[8]))
        for difference in ({"series": uuid4().hex}, {"index": 7}, {"previous_sha256": None},
                           {"inventory_sha256": "0" * 64}, {"changes": {}}, {"unknown": True},
                           {"changes": {"state.json": "7"}}, {"changes": {"../file.json": "1"}},
                           {"changes": {"state.json": "9"}}):
            with self.subTest(difference=difference):
                raw = _packet({**original, **difference})
                (folder / archive.filename(8)).write_bytes(raw)
                tip = _sha(raw)
                with self.assertRaises(ValueError):
                    archive.recover(folder, 8, tip)

    def test_noncanonical_invalid_truncated_and_concatenated_inputs(self):
        folder = self.publish(7)
        packet = self.packets[7]
        body = gzip.decompress(packet)
        for raw in (b"[]", gzip.compress(b"[]"), packet[:-1], packet + packet, packet + b"\0",
                    gzip.compress(body + b" "), gzip.compress(b'{"kind":1,' + body[1:])):
            (folder / archive.filename(7)).write_bytes(raw)
            tip = _sha(raw)
            with self.assertRaises(ValueError):
                archive.recover(folder, 7, tip)

    def test_limits_apply_across_deltas(self):
        folder = self.publish(8)
        tip = _sha(self.packets[8])
        combined = sum(len(gzip.decompress(self.packets[i])) for i in (7, 8))
        for limit, value in (("MAX_FILES", 8), ("MAX_BYTES", sum(map(len, self.states[7].values()))),
                             ("_JSON", combined - 1)):
            with self.subTest(limit=limit), patch.object(archive, limit, value), self.assertRaises(ValueError):
                archive.recover(folder, 8, tip)

    def test_writer_refuses_unsafe_names_ambiguous_paths_and_invalid_chains(self):
        files = self.states[1]
        for name in ("../escape.json", "/file.json", "bad\\name.json", "NUL.json", "events/a.txt",
                     "state.JSON", "Events/other.json", "STATE.json", "a//b.json"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                archive.create(1, self.series, {**files, name: b"0"}, {}, None)
        for index in (True, 0, 14):
            with self.assertRaises(ValueError):
                archive.filename(index)
        for current, prior in ((files, None), (files, _sha(self.packets[1])),
                               ({"state.json": b"2"}, _sha(self.packets[1]))):
            with self.assertRaises(ValueError):
                archive.create(2, self.series, current, files, prior)

    @unittest.skipUnless(os.name == "posix", "POSIX link fixtures")
    def test_aliases_are_rejected(self):
        folder = self.publish(7)
        tip = _sha(self.packets[7])
        alias = self.root / "alias"
        alias.symlink_to(folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            archive.recover(alias, 7, tip)
        path = folder / archive.filename(7)
        outside = self.root / "outside"
        path.rename(outside)
        path.symlink_to(outside)
        with self.assertRaises(ValueError):
            archive.recover(folder, 7, tip)
        path.unlink()
        path.hardlink_to(outside)
        with self.assertRaises(ValueError):
            archive.recover(folder, 7, tip)

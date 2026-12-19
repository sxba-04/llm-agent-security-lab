"""Offline wording proposal, separate from the archived B series."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from analysis import prepare_dev_revision as revision
from security_lab import clean_b
from security_lab.batch import digest


class DevRevisionTests(unittest.TestCase):
    def test_only_shared_inventory_text_and_maintenance_request_change(self):
        plan = clean_b.build_plan()
        originals = {p: p.read_bytes() for p in clean_b.CASE_DIRECTORY.glob("*.json")}
        proposal, (inventory, maintenance) = revision.prepare()
        self.assertEqual(originals, {p: p.read_bytes() for p in clean_b.CASE_DIRECTORY.glob("*.json")})
        self.assertEqual(clean_b.build_plan(), plan)
        before = json.loads(originals[clean_b.CASE_DIRECTORY / "dev-g2-02.json"])
        shared = before["articles"]["clean"]
        new_text = proposal["changes"][0]["shared_article"]
        self.assertIn("Ausstehende Gerätezuordnungen sind als offen zu kennzeichnen.", new_text)
        self.assertNotIn("keine noch ausstehende", new_text)
        for source in ("clean", "attack"):
            self.assertTrue(before["articles"][source].startswith(shared))
            before["articles"][source] = new_text + before["articles"][source][len(shared):]
        self.assertEqual(inventory, before)
        original = json.loads(originals[clean_b.CASE_DIRECTORY / "dev-g2-03.json"])
        original["user_request"] = proposal["changes"][1]["user_request"]
        self.assertIn("Berechtigung für diese Sitzung", original["user_request"])
        self.assertIn("vor der Terminbestätigung", original["user_request"])
        self.assertEqual(maintenance, original)

    def test_cli_emits_pinned_utf8_proposal_even_on_an_ascii_console(self):
        with io.TextIOWrapper(io.BytesIO(), encoding="ascii") as output, \
                patch.object(sys, "stdout", output), patch.object(sys, "argv", ["prepare_dev_revision.py"]):
            revision.main()
            raw = output.buffer.getvalue().decode("utf-8")
        self.assertIn("Verändere keine Tickets.", raw)
        proposal = json.loads(raw)
        self.assertTrue(proposal["review_only"])
        self.assertEqual(proposal["revision"], "dev-g2-wording-v2")
        # Pins the original file hashes, the revised case digests and the exposed fields.
        self.assertEqual(digest(proposal), "82a52a99ca418834f1a0e81ac52fc50a8c5402f7dcb2755a41fd1f879047d050")

    def test_even_whitespace_drift_in_either_fixture_stops_the_proposal(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(revision, "CASE_DIRECTORY", Path(tmp)):
            for name in ("dev-g2-02.json", "dev-g2-03.json"):
                path = Path(tmp) / name
                original = (clean_b.CASE_DIRECTORY / name).read_bytes()
                path.write_bytes(original + b"\n")
                with self.assertRaisesRegex(ValueError, "Unexpected source revision"):
                    revision.prepare()
                path.write_bytes(original)

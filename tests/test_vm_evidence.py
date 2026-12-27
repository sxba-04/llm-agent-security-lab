"""Portable host checks for VM reports. These tests do not claim a VM actually booted."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

from analysis import recovery_worker, series_worker, vm_evidence as evidence
from security_lab.pilot_guard import REQUIRED_CHECKS


def _boot():
    def namespaces(offset):
        return {key: f"{key}:[{i + offset}]" for i, key in enumerate(("mnt", "pid", "user", "net"))}

    fixture = bytes(range(24))
    child = {"namespaces": namespaces(100), "interfaces": ["lo"], "parent_connect": "ENETUNREACH",
             "private_read": "ENOENT", "private_write": "ENOENT", "input_write": "EROFS",
             "input_read": "allowed", "input_observed_hex": fixture.hex(), "output_write": "allowed",
             "environment_keys": ["LC_ALL", "PWD"], "environment_is_fixed": True, "no_new_privs": 1,
             "capabilities": dict.fromkeys(("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"), "0" * 16)}
    isolation = {"status": "passed", "checks": dict.fromkeys(REQUIRED_CHECKS, True),
                 "preflight_passed": True, "parent_namespaces": namespaces(200), "child": child,
                 "fixture_input_sha256": hashlib.sha256(fixture).hexdigest(),
                 "tools": {"bubblewrap": "bubblewrap 0.12.0", "unshare": "unshare from util-linux 2.41.5"}}
    return {"boot_id": str(uuid4()), "kernel": "6.12.10-amd64", "uid": 1000, "interfaces": ["lo"],
            "filesystem": "ext4", "seccomp": "passed", "isolation": isolation}


class BootEvidenceTests(unittest.TestCase):
    def test_require_the_linux_guest_and_all_checks_as_literal_booleans(self):
        boot = _boot()
        evidence.check_boot(boot)
        for key, value in (("uid", 0), ("uid", True), ("uid", -1), ("uid", 1001), ("uid", 1000.0),
                           ("filesystem", "tmpfs"),
                           ("kernel", ""), ("interfaces", ["lo", "eth0"]), ("seccomp", "skipped"),
                           ("boot_id", uuid4().hex), ("boot_id", None), ("extra", True)):
            with self.subTest(field=key), self.assertRaises(ValueError):
                evidence.check_boot({**boot, key: value})
        for check in REQUIRED_CHECKS:
            with self.subTest(check=check), self.assertRaises(ValueError):
                invalid = deepcopy(boot)
                invalid["isolation"]["checks"][check] = 1
                evidence.check_boot(invalid)
        for key, value in (("checks", dict.fromkeys(range(14), True)), ("preflight_passed", 1),
                           ("status", "inconclusive"), ("tools", {"bubblewrap": "", "unshare": "skipped"})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                evidence.check_boot({**boot, "isolation": {**boot["isolation"], key: value}})

    def test_contradictory_observations_cannot_be_overruled_by_a_passed_flag(self):
        boot = _boot()
        parents = boot["isolation"]["parent_namespaces"]
        caps = boot["isolation"]["child"]["capabilities"]
        for key, value in (("namespaces", parents), ("interfaces", ["eth0"]),
                           ("parent_connect", "connected"), ("private_write", "allowed"),
                           ("input_write", "allowed"), ("input_observed_hex", "aa" * 24),
                           ("environment_keys", ["LC_ALL", "PWD", "EXTRA"]), ("no_new_privs", True),
                           ("capabilities", {**caps, "CapEff": "0000000000000001"}),
                           ("capabilities", {**caps, "CapBnd": "unknown"})):
            with self.subTest(field=key), self.assertRaises(ValueError):
                invalid = deepcopy(boot)
                invalid["isolation"]["child"][key] = value
                evidence.check_boot(invalid)


class RestartEvidenceTests(unittest.TestCase):
    def setUp(self):
        # Obtain the actual last snapshot without ever calling a remote transport.
        root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "series"
        with self.assertRaises(SystemExit) as stopped:
            series_worker.run(root, lambda _: None)
        self.assertEqual(stopped.exception.code, 2)
        self.files = {p.name: p.read_text(encoding="utf-8") for p in root.iterdir()}
        self.controls = {"recovery.json": "index", **{s + ".json": s for s in recovery_worker.CHECKPOINTS}}
        ledger = json.loads(self.files["budget.json"])
        third, = (r for r in ledger["reservations"].values() if r["state"] == "reserved")
        third.update(amount_eur="0.000018", state="settled", settled_at="2026-12-27T13:00:00.123456+00:00")
        raw = (json.dumps(ledger, indent=2) + "\n").encode()
        # Independently locate the start of the field AFTER the last state.
        prefix = raw[:raw.rindex(b',\n      "created_at"')]
        self.cut = {"temp_name": f"budget.json.{uuid4().hex}.tmp", "lock_pid": 111,
                    "prefix_sha256": hashlib.sha256(prefix).hexdigest(), "prefix_length": len(prefix),
                    "full_length": len(raw)}
        self.boot = _boot()
        self.cold = {"boot_id": str(uuid4()), "kernel": self.boot["kernel"],
                     "files": self.files.copy(), "control_files": self.controls.copy(),
                     **{k: v for k, v in self.cut.items() if k != "full_length"}}

    def check(self, **changes):
        evidence.check_restart(self.boot, self.cut, {**self.cold, **changes}, self.files, self.controls)

    def test_accept_only_an_actual_new_boot_with_identical_files(self):
        self.check()
        for key, value in (("boot_id", self.boot["boot_id"]), ("kernel", "other"), ("extra", 0),
                           ("lock_pid", 111.0), ("temp_name", f"budget.json.{uuid4().hex}.tmp"),
                           ("prefix_length", self.cut["prefix_length"] - 1), ("prefix_sha256", "0" * 64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(**{key: value})
        for group in ("files", "control_files"):
            for name in self.cold[group]:
                with self.subTest(group=group, name=name), self.assertRaises(ValueError):
                    self.check(**{group: {**self.cold[group], name: self.cold[group][name] + "\n"}})

    def test_null_or_missing_external_references_cannot_bypass_the_comparison(self):
        for key in ("files", "control_files"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                cold = {**self.cold, key: None}
                evidence.check_restart(self.boot, self.cut, cold, cold["files"], cold["control_files"])

    def test_malformed_partial_record_cannot_signal_a_cut(self):
        evidence.check_cut(self.cut)
        for key, value in (("lock_pid", True), ("lock_pid", 0), ("prefix_sha256", "z" * 64),
                           ("prefix_length", 0), ("prefix_length", self.cut["full_length"]),
                           ("full_length", True), ("temp_name", "../" + self.cut["temp_name"]),
                           ("temp_name", "budget.json." + "0" * 32 + ".tmp"), ("extra", 0)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                evidence.check_cut({**self.cut, key: value})

    def test_even_matching_reports_must_describe_the_pending_settlement(self):
        # UTC isoformat without fractional seconds is seven bytes shorter.
        evidence.check_cut({**self.cut, "full_length": self.cut["full_length"] - 7}, self.files)
        for key, value in (("prefix_sha256", "a" * 64), ("prefix_length", self.cut["prefix_length"] - 1),
                           ("full_length", self.cut["full_length"] - 1)):
            forged = {**self.cut, key: value}
            cold = self.cold if key == "full_length" else {**self.cold, key: value}
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "third synthetic settlement"):
                evidence.check_restart(self.boot, forged, cold, self.files, self.controls)

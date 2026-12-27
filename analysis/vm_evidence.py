"""Check the fixed offline VM's reports against observations and the external copies."""
import hashlib
import json
import re
from uuid import UUID

from scripts import check_worker_isolation as probe
from security_lab.pilot_guard import REQUIRED_CHECKS

from . import recovery_archive as archive, recovery_drill as drill, recovery_worker as worker
from . import series_archive, series_worker

_NAMESPACES = {"mnt", "pid", "net", "user"}
_PARTIAL = {"temp_name", "prefix_sha256", "prefix_length", "lock_pid"}


def _fields(value, names):
    if not isinstance(value, dict) or value.keys() != names:
        raise ValueError("Missing or unexpected VM evidence fields")


def _matches(pattern, text):
    return isinstance(text, str) and re.fullmatch(pattern, text) is not None


def _boot_id(value):
    if not isinstance(value, str) or str(UUID(value, version=4)) != value:
        raise ValueError("Expected a canonical Linux boot UUID")


def _namespaces(values):
    _fields(values, _NAMESPACES)
    for name in _NAMESPACES:
        if not _matches(name + r":\[[1-9][0-9]{0,9}\]", values[name]):
            raise ValueError("Malformed namespace identifier")


def _observations(report):
    """Repeat the child classification. The four parent controls come from the guest."""
    parent, child = report["parent_namespaces"], report["child"]
    _fields(child, {"namespaces", "interfaces", "parent_connect", "private_read", "private_write",
                    "input_write", "input_read", "input_observed_hex", "output_write", "environment_keys",
                    "environment_is_fixed", "no_new_privs", "capabilities"})
    _namespaces(parent)
    _namespaces(child["namespaces"])
    caps = child["capabilities"]
    _fields(caps, {"CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"})
    if (not all(_matches("[a-f0-9]{16}", v) for v in caps.values())
            or child["environment_keys"] not in (["LC_ALL"], ["LC_ALL", "PWD"])
            or not isinstance(child["parent_connect"], str)):
        raise ValueError("Invalid worker environment or capabilities")
    nonce = child["input_observed_hex"]
    if (not _matches("[a-f0-9]{48}", nonce)
            or hashlib.sha256(bytes.fromhex(nonce)).hexdigest() != report["fixture_input_sha256"]):
        raise ValueError("Wrong isolation fixture")
    # Only the parent could observe its marker and files. Its corresponding
    # flags must already be true before recomputing the child-side conditions.
    checks = report["checks"]
    observed = probe.classify(parent, child, checks["parent_marker_preserved"],
                              checks["input_read_only"], checks["writable_output_returned"], nonce)
    if not all(observed.values()):
        raise ValueError("Isolation observations contradict the declared result")


def check_boot(boot: dict) -> None:
    """Accept an unprivileged offline boot only with the complete real probe."""
    _fields(boot, {"boot_id", "kernel", "uid", "filesystem", "interfaces", "isolation", "seccomp"})
    _boot_id(boot["boot_id"])
    if (not _matches(r"[0-9]{1,3}\.[0-9][a-zA-Z0-9._+~-]{0,62}", boot["kernel"])
            or type(boot["uid"]) is not int or boot["uid"] != 1000
            or boot["filesystem"] != "ext4" or boot["interfaces"] != ["lo"] or boot["seccomp"] != "passed"):
        raise ValueError("Invalid guest environment or missing seccomp evidence")
    report = boot["isolation"]
    _fields(report, {"status", "checks", "preflight_passed", "parent_namespaces",
                     "child", "fixture_input_sha256", "tools"})
    _fields(report["tools"], {"bubblewrap", "unshare"})
    if (not _matches(r"bubblewrap [0-9][0-9.]+", report["tools"]["bubblewrap"])
            or not _matches(r"unshare from util-linux [0-9][0-9.]+", report["tools"]["unshare"])):
        raise ValueError("Unexpected isolation tools")
    _fields(report["checks"], REQUIRED_CHECKS)
    if (report["status"] != "passed" or report["preflight_passed"] is not True
            or not all(passed is True for passed in report["checks"].values())):
        raise ValueError("Incomplete isolation preflight")
    _observations(report)


def _check_prefix(cut, files):
    """Reconstruct the bytes up to the interrupted third settlement, without a clock."""
    series_archive._inspect(files, series_worker.STAGES[-1])
    ledger = archive._document(files["budget.json"])
    third = list(ledger["reservations"].values())[-1]
    third.update(state="settled", amount_eur=drill._SETTLED)
    # datetime.isoformat() writes either seconds or six fractional digits.
    lengths = set()
    for instant in ("2000-01-01T00:00:00+00:00", "2000-01-01T00:00:00.000001+00:00"):
        third["settled_at"] = instant
        raw = json.dumps(ledger, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
        lengths.add(len(raw) + 1)  # Final line feed in BudgetLedger._save.
    head, marker, _ = raw.rpartition(b'"state": "settled"')
    prefix = head + marker
    if (not marker or cut["full_length"] not in lengths or len(prefix) != cut["prefix_length"]
            or hashlib.sha256(prefix).hexdigest() != cut["prefix_sha256"]):
        raise ValueError("Partial write does not match the third synthetic settlement")


def check_cut(cut: dict, files: dict | None = None) -> None:
    """Check the pending write and, when available, bind it to the last snapshot."""
    _fields(cut, _PARTIAL | {"full_length"})
    if (not _matches(r"budget\.json\.[a-f0-9]{32}\.tmp", cut["temp_name"])
            or UUID(hex=cut["temp_name"].split(".")[2]).version != 4
            or not _matches("[0-9a-f]{64}", cut["prefix_sha256"])
            or type(cut["lock_pid"]) is not int or not 0 < cut["lock_pid"] < 2**22
            or type(cut["prefix_length"]) is not int or type(cut["full_length"]) is not int
            or not 0 < cut["prefix_length"] < cut["full_length"] <= archive._MEMBER_LIMIT):
        raise ValueError("Invalid interrupted-write metadata")
    if files is not None:
        _check_prefix(cut, files)


def check_restart(boot: dict, cut: dict, inspected: dict, files: dict, control_files: dict) -> None:
    """Compare cold-boot evidence with the externally verified series and controls."""
    _fields(control_files, {drill._INDEX, *(stage + ".json" for stage in worker.CHECKPOINTS)})
    check_cold_copy(boot, cut, inspected, files, "control_files", control_files)


def check_cold_copy(boot, cut, inspected, files, group, extra):
    """Check the lock and fragment plus both independent sets of original bytes."""
    check_boot(boot)
    if not isinstance(files, dict):
        raise ValueError("Missing external series evidence")
    check_cut(cut, files)
    if group not in ("control_files", "runs") or not isinstance(extra, dict) or not extra:
        raise ValueError("Missing second evidence set")
    _fields(inspected, _PARTIAL | {"boot_id", "kernel", "files", group})
    _boot_id(inspected["boot_id"])
    if inspected["boot_id"] == boot["boot_id"] or inspected["kernel"] != boot["kernel"]:
        raise ValueError("Expected a different boot of the same kernel")
    if (not all(isinstance(text, str) for text in extra.values())
            or inspected["files"] != files or inspected[group] != extra):
        raise ValueError("Cold boot did not preserve the original evidence")
    if any(type(inspected[key]) is not type(cut[key]) or inspected[key] != cut[key] for key in _PARTIAL):
        raise ValueError("Cold boot did not preserve the partial write and lock")

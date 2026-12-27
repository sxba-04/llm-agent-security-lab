"""Offline guest that holds each simulated request until the host confirms both evidence sets."""
import argparse
from pathlib import Path

from security_lab.documents import reject_symlinks

from . import live_runs, multi_runs, recovery_archive, series_archive, series_worker, vm_guest

_FINAL = series_worker.STAGES[-1]


def _snapshot(root: Path, stage: str, driver=live_runs, *, cold: bool = False) -> dict:
    if {entry.name for entry in root.iterdir()} != {"live", "runs"}:
        raise ValueError("Unexpected guest evidence directories")
    live = reject_symlinks(root / "live")
    if cold:
        # The interrupted transaction also left a lock and a fragment. Validate
        # those separately with _partial before sending the inspection frame.
        bookings = {name: recovery_archive._read(live / name, recovery_archive._MEMBER_LIMIT).decode("utf-8")
                    for name in sorted(series_archive._names(stage))}
        series_archive._inspect(bookings, stage)
    else:
        bookings = series_archive.snapshot(live, stage)
    runs = driver.snapshot(root, stage)
    driver.check(runs, bookings, stage)
    return {"bookings": bookings, "runs": runs}


def _capture(root: Path, environment: dict, *, driver=live_runs) -> None:
    if any(root.iterdir()):
        raise ValueError("A fresh test disk is mandatory")
    report = vm_guest.check_worker_isolation.run_probe()
    checks = report["checks"]
    if (report["status"] != "passed" or report["preflight_passed"] is not True
            or len(checks) != 14 or not all(v is True for v in checks.values())):
        raise ValueError("Guest isolation preflight failed")
    seccomp = vm_guest._seccomp()
    if seccomp != "passed":
        raise ValueError("Guest sender socket check failed")
    vm_guest._emit("boot", {**vm_guest._identity(), **environment, "isolation": report, "seccomp": seccomp})

    def checkpoint(stage: str) -> None:
        evidence = _snapshot(root, stage, driver)
        vm_guest._emit(stage, evidence)
        if _snapshot(root, stage, driver) != evidence:
            raise ValueError("Guest evidence changed during transfer")
        if stage == _FINAL:
            vm_guest._interrupt(root / "live", evidence["bookings"])

    driver.run(root, checkpoint)
    raise RuntimeError("Series returned without interruption")


def _inspect(root: Path, *, driver=live_runs) -> None:
    """Inspect only the cold boot's read-only data copy. Never launch the worker."""
    snapshot = _snapshot(root, _FINAL, driver, cold=True)
    files = snapshot["bookings"]
    partial = vm_guest._partial(root / "live", files)
    vm_guest._emit("inspected", {**vm_guest._identity(), **partial, "files": files, "runs": snapshot["runs"]})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "inspect", "multi-capture", "multi-inspect"))
    mode = parser.parse_args().action
    action = mode.removeprefix("multi-")
    environment = vm_guest._environment(action)
    options = {"driver": multi_runs} if mode.startswith("multi-") else {}
    if action == "capture":
        _capture(vm_guest._ROOT, environment, **options)
    else:
        _inspect(vm_guest._ROOT, **options)


if __name__ == "__main__":
    main()

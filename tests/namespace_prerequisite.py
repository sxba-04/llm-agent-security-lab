"""Check the real launcher's prerequisites before tests open the worker pipe."""
import os
import subprocess
import unittest

from scripts import check_worker_isolation as isolation


def require_worker_namespaces():
    tools = (isolation.UNSHARE, isolation.BWRAP, isolation.RUNTIME, "/usr/bin/ldd")
    missing = [path for path in tools if not os.access(path, os.X_OK)]
    if missing:
        raise unittest.SkipTest(f"Fixed Linux runtime tools unavailable: {missing}")

    # An unshare process rejected by the host can exit before the first stdin flush.
    # This independent command has no protocol pipe and uses the same namespace flags.
    result = subprocess.run(
        [isolation.UNSHARE, "--user", "--map-root-user", "--net", "--", "/usr/bin/true"],
        stdin=subprocess.DEVNULL, env={"LC_ALL": "C"}, capture_output=True, text=True, timeout=5,
    )
    if result.returncode == 0:
        return
    reason = result.stderr.strip()
    if result.returncode == 1 and reason in {
        "unshare: unshare failed: Operation not permitted",
        "unshare: write failed /proc/self/uid_map: Operation not permitted",
        "unshare: write failed /proc/self/gid_map: Operation not permitted",
    }:
        raise unittest.SkipTest("Host policy independently denied namespace creation: " + reason)
    raise RuntimeError(f"Unexpected namespace prerequisite failure (exit {result.returncode}): {reason}")

"""Build the offline Debian test guest from pinned local packages, without root."""
import argparse
import gzip
import hashlib
import lzma
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from security_lab.documents import reject_symlinks

from . import recovery_drill as drill, recovery_worker as worker

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "configs/vm-debian13.sha256"
GUEST_MODULES = (
    "__init__", "archives", "batch", "budget", "cases", "comparisons", "contracts", "core", "documents",
    "evaluation", "providers", "review", "study",
)
GUEST_FILES = (
    *(f"src/security_lab/{name}.py" for name in GUEST_MODULES),
    "scripts/check_worker_isolation.py", "scripts/check_sender_isolation.py",
    "tests/test_sender_isolation.py", "analysis/recovery_archive.py",
    "analysis/recovery_drill.py", "analysis/recovery_worker.py", "analysis/series_archive.py",
    "analysis/series_worker.py", "analysis/vm_guest.py", "analysis/live_runs.py", "analysis/live_guest.py",
    "analysis/multi_runs.py",
)


def _unpack(packages, dest):
    seen = set()
    for line in LOCK.read_text(encoding="ascii").splitlines():
        expected, path = line.split()
        if not re.fullmatch(r"pool/main/[a-z0-9+.-]+/[a-z0-9+.-]+/[A-Za-z0-9._+~-]+_amd64\.deb", path):
            raise ValueError("Invalid Debian package reference")
        name = Path(path).name
        if name in seen or any(part in (".", "..") for part in path.split("/")):
            raise ValueError("Invalid or repeated package path")
        seen.add(name)
        raw = reject_symlinks(packages / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Debian package checksum mismatch")
        subprocess.run(["dpkg-deb", "-x", "-", dest], input=raw, check=True)


def _runtime(pool, root):
    for name in ("usr/bin", "usr/sbin", "usr/lib/x86_64-linux-gnu", "etc", "tmp", "sys", "dev", "proc", "data"):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name in ("bin", "sbin", "lib", "lib64"):
        (root / name).symlink_to("usr/" + name)
    for name in ("busybox", "bash", "ldd", "bwrap", "unshare", "python3.13"):
        shutil.copy(pool / "usr/bin" / name, root / "usr/bin" / name)
    shutil.copy(pool / "usr/sbin/ldconfig", root / "usr/sbin")
    (root / "usr/bin/python3").symlink_to("python3.13")
    for name in ("sh", "cat", "sed"):
        (root / "usr/bin" / name).symlink_to("busybox")
    for name in ("usr/lib64", "usr/lib/python3.13"):
        shutil.copytree(pool / name, root / name, symlinks=True)
    for lib in (pool / "usr/lib/x86_64-linux-gnu").glob("*.so*"):
        shutil.copy(lib, root / "usr/lib/x86_64-linux-gnu", follow_symlinks=False)
    module, = (pool / "usr/lib/modules").rglob("virtio_blk.ko.xz")
    (root / "virtio_blk.ko").write_bytes(lzma.decompress(module.read_bytes()))
    shutil.copyfile(ROOT / "configs/vm-init.sh", root / "init")
    (root / "init").chmod(0o755)
    for name in GUEST_FILES:
        target = root / "lab" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(reject_symlinks(ROOT / name), target)


def _pack(root, target):
    paths = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    for name in paths:
        entry = root / name
        if not entry.is_symlink():
            executable = (entry.is_dir() or name == "init" or name.startswith(("usr/bin/", "usr/sbin/"))
                          or entry.name in ("ld-linux-x86-64.so.2", "libc.so.6"))
            entry.chmod(0o755 if executable else 0o644)
        os.utime(entry, (0, 0), follow_symlinks=False)
    with tempfile.TemporaryFile() as raw:
        subprocess.run(["cpio", "--null", "-o", "-H", "newc", "--owner=0:0", "--reproducible", "--quiet"],
                       cwd=root, input=("\0".join(paths) + "\0").encode(), stdout=raw, check=True)
        raw.seek(0)
        with target.open("xb") as out, gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=0, compresslevel=9) as stream:
            shutil.copyfileobj(raw, stream)


def build(packages, image):
    drill._separate(packages, image)
    image = drill._new_folder(image)
    with tempfile.TemporaryDirectory() as work:
        pool, root = Path(work) / "pool", Path(work) / "root"
        _unpack(packages, pool)
        kernel, = (pool / "boot").glob("vmlinuz-*-cloud-amd64")
        shutil.copyfile(kernel, image / "vmlinuz")
        _runtime(pool, root)
        _pack(root, image / "initramfs.gz")
    hashes = {name: hashlib.sha256((image / name).read_bytes()).hexdigest() for name in ("vmlinuz", "initramfs.gz")}
    worker._publish(image / "image.json", hashes)
    return hashlib.sha256((image / "image.json").read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages", required=True, type=Path)
    parser.add_argument("--image", required=True, type=Path)
    args = parser.parse_args()
    print(build(args.packages, args.image))

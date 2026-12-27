"""Offline-only multipart workspace snapshots. Never execute recovered files or resume work."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile
import zlib

from security_lab import archives, backup
from security_lab.budget import _sync_directory
from security_lab.documents import reject_symlinks

KIND = "security-lab-workspace-parts"
MANIFEST = "manifest.json"
MAX_MANIFEST = 16 * 1024 * 1024
PART_FILES = archives.MAX_FILES
MAX_PARTS = 4
SHA = re.compile(r"[a-f0-9]{64}")


def _part_name(number):
    return f"part-{number:04d}.zip"


def _inventory(workspace):
    return backup._workspace_files(workspace, max_files=PART_FILES * MAX_PARTS)


def _new_output(path, original):
    target = reject_symlinks(Path(path))
    if target.resolve().is_relative_to(original.resolve()):
        raise ValueError("Choose a destination outside the input directory")
    if target.exists():
        raise FileExistsError("Choose a new, unused destination")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _write_part(path, entries):
    index = {}
    with path.open("xb") as stream:
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, source, stamp in entries:
                current = source.stat()
                if source.is_symlink() or (current.st_size, current.st_mtime_ns, current.st_ino) != stamp:
                    raise ValueError("Evidence changed while preparing a part")
                with source.open("rb") as handle:
                    data = handle.read(stamp[0] + 1)
                if len(data) != stamp[0]:
                    raise ValueError("Evidence size changed during backup")
                archive.writestr(name, data)
                index[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        stream.flush()
        os.fsync(stream.fileno())
    return {"name": path.name, "bytes": path.stat().st_size, "sha256": archives._sha(path), "files": index}


def _write_bundle(folder, files, sources):
    if len(files) > MAX_PARTS * PART_FILES or sum(stamp[0] for _, _, stamp in files) > archives.MAX_TOTAL_BYTES:
        raise ValueError("Workspace and sources exceed the combined backup limits")
    parts = []
    for start in range(0, len(files), PART_FILES):
        path = folder / _part_name(len(parts) + 1)
        parts.append(_write_part(path, files[start:start + PART_FILES]))
    manifest = {"schema_version": 1, "kind": KIND, "sources": sources, "parts": parts}
    raw = json.dumps(manifest, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(raw) > MAX_MANIFEST:
        raise ValueError("Manifest exceeds size limit")
    with (folder / MANIFEST).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return manifest, hashlib.sha256(raw).hexdigest()


def _read_manifest(folder, expected):
    path = reject_symlinks(folder / MANIFEST, folder)
    if not path.is_file() or not isinstance(expected, str) or not SHA.fullmatch(expected):
        raise ValueError("A manifest and its independently retained SHA-256 are required")
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST + 1)
    if len(raw) > MAX_MANIFEST or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Wrong manifest digest or size")
    manifest = archives._json(raw)
    if (not isinstance(manifest, dict) or set(manifest) != {"kind", "schema_version", "sources", "parts"}
            or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1
            or manifest["kind"] != KIND or not isinstance(manifest["parts"], list)
            or not 1 <= len(manifest["parts"]) <= MAX_PARTS):
        raise ValueError("Invalid multipart backup manifest")
    return manifest, len(raw)


def _validate_part(part, number):
    if (not isinstance(part, dict) or set(part) != {"name", "bytes", "sha256", "files"}
            or part["name"] != _part_name(number) or type(part["bytes"]) is not int or part["bytes"] <= 0
            or not isinstance(part["sha256"], str) or not SHA.fullmatch(part["sha256"])
            or not isinstance(part["files"], dict) or not 1 <= len(part["files"]) <= PART_FILES):
        raise ValueError("Invalid or out-of-order part")


def _validate_entry(name, entry, seen):
    archives._safe_name(name)
    if not name.startswith(("workspace/", backup.SOURCE_PREFIX)) or name.casefold() in seen:
        raise ValueError("Unexpected or colliding path across parts")
    seen.add(name.casefold())
    if (not isinstance(entry, dict) or set(entry) != {"size", "sha256"}
            or type(entry["size"]) is not int or not 0 <= entry["size"] <= archives.MAX_FILE_BYTES
            or not isinstance(entry["sha256"], str) or not SHA.fullmatch(entry["sha256"])):
        raise ValueError("Invalid file metadata")
    return entry["size"]


def _validate_manifest(manifest, manifest_bytes):
    stored = manifest_bytes
    expanded = 0
    seen = set()
    index = {}
    for number, part in enumerate(manifest["parts"], 1):
        _validate_part(part, number)
        stored += part["bytes"]
        for name, entry in part["files"].items():
            expanded += _validate_entry(name, entry, seen)
            index[name] = entry
    if stored > archives.MAX_ARCHIVE_BYTES or expanded > archives.MAX_TOTAL_BYTES:
        raise ValueError("Combined backup size limit exceeded")
    backup._validate_source_info(manifest["sources"], index)
    return index, expanded


def _check_folder(folder, parts):
    expected = {MANIFEST, *(part["name"] for part in parts)}
    for item in folder.iterdir():
        if item.name not in expected or not reject_symlinks(item, folder).is_file():
            raise ValueError("Unrecognized entry in backup directory")
        expected.remove(item.name)
    if expected:
        raise ValueError("Incomplete backup directory")


def _extract_part(folder, part, destination):
    path = reject_symlinks(folder / part["name"], folder)
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size != part["bytes"] or hashlib.file_digest(stream, "sha256").hexdigest() != part["sha256"]:
            raise ValueError("Part size or digest mismatch")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            names = archives._archive_members(archive)
            members = part["files"]
            if names.keys() != members.keys() or any(info.file_size != members[name]["size"] for name, info in names.items()):
                raise ValueError("Part inventory mismatch")
            archives._extract_verified_members(archive, names, members, destination)


def _read_back(destination, index):
    workspace = destination / "workspace"
    workspace.mkdir(exist_ok=True)
    names = {name for name, _, _ in _inventory(workspace)}
    if names != {name for name in index if name.startswith("workspace/")}:
        raise ValueError("Unexpected files in restored workspace")
    for name, entry in index.items():
        restored = destination / name
        if restored.stat().st_size != entry["size"] or archives._sha(restored) != entry["sha256"]:
            raise ValueError("Restored file differs from its manifest")
    return workspace


def _verify_into(folder, destination, expected):
    """Validate all limits before extraction and run the shared evidence checks on the assembled tree."""
    folder = reject_symlinks(Path(folder))
    try:
        manifest, size = _read_manifest(folder, expected)
        index, expanded = _validate_manifest(manifest, size)
        parts = manifest["parts"]
        _check_folder(folder, parts)
        for part in parts:
            _extract_part(folder, part, destination)
        workspace = _read_back(destination, index)
        with ExitStack() as stack:
            backup._check_no_active_workers(workspace, stack)
            evidence = backup._restored_evidence(destination, manifest["sources"])
        _check_folder(folder, parts)
        if archives._sha(folder / MANIFEST) != expected or any(archives._sha(folder / p["name"]) != p["sha256"] for p in parts):
            raise ValueError("Bundle changed during verification")
        return {"verified": True, "authenticity_verified": False, "kind": KIND, "schema_version": 1,
                "manifest_sha256": expected, "parts": len(parts), "files": len(index),
                "expanded_bytes": expanded, **evidence}
    except (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, KeyError, TypeError, RecursionError, EOFError) as exc:
        raise ValueError("Invalid multipart backup") from exc


def verify_workspace_backup(bundle, expected_sha256):
    with tempfile.TemporaryDirectory(prefix="lab-verify-") as scratch:
        return _verify_into(bundle, Path(scratch), expected_sha256)


def _recheck(workspace, files, source, manifest):
    if _inventory(workspace) != files:
        raise ValueError("Workspace changed during backup")
    index = {name: entry for part in manifest["parts"] for name, entry in part["files"].items()}
    for name, path, _ in files:
        if path.is_symlink() or archives._sha(path) != index[name]["sha256"]:
            raise ValueError("Evidence changed during backup")
    if (backup._git(source, "rev-parse", "HEAD").decode().strip() != manifest["sources"]["current_commit"]
            or backup._git(source, "status", "--porcelain", "--untracked-files=no").strip()):
        raise ValueError("Source checkout changed during backup")


def _publish(folder, target, parts):
    # Reserve a fresh directory. Without the last link (manifest) no partial set is consumable.
    target.mkdir(mode=0o700)
    with ExitStack() as cleanup:
        cleanup.callback(target.rmdir)
        for name in [*(p["name"] for p in parts), MANIFEST]:
            os.link(folder / name, target / name)
            cleanup.callback((target / name).unlink)
        _sync_directory(target)
        _sync_directory(target.parent)
        cleanup.pop_all()


def export_workspace(workspace, source_root, output):
    """Make one bounded set with a single source snapshot after all writers have stopped."""
    workspace = reject_symlinks(Path(workspace))
    if not workspace.is_dir():
        raise ValueError("Expected an existing workspace")
    source = reject_symlinks(Path(source_root))
    target = _new_output(output, workspace)
    with ExitStack() as stack, tempfile.TemporaryDirectory(prefix=".lab-export-", dir=target.parent) as tmp:
        backup._check_no_active_workers(workspace, stack)
        files = _inventory(workspace)
        before = backup._check_workspace(workspace)
        sources = backup._freeze_sources(source, Path(tmp), before)
        code = [(backup.SOURCE_PREFIX + name, path, stamp)
                for name, path, stamp in archives._export_files(Path(tmp) / "source")]
        folder = Path(tmp) / "parts"
        folder.mkdir()
        manifest, expected = _write_bundle(folder, files + code, sources)
        report = verify_workspace_backup(folder, expected)
        if any(report.get(key) != value for key, value in before.items()):
            raise ValueError("Restored evidence differs from the original workspace")
        _recheck(workspace, files, source, manifest)
        # An empty start directory can consume an attempt without changing the file list.
        if backup._check_workspace(workspace) != before:
            raise ValueError("Workspace state changed before publication")
        _publish(folder, target, manifest["parts"])
        return {**report, "bundle": str(target)}


def restore_workspace_backup(bundle, destination, expected_sha256):
    """Publish only a checked snapshot in a new container. Never touch the input or an older restore."""
    folder = reject_symlinks(Path(bundle))
    target = _new_output(destination, folder)
    with tempfile.TemporaryDirectory(prefix=".lab-restore-", dir=target.parent) as tmp:
        snapshot = Path(tmp) / "snapshot"
        snapshot.mkdir(mode=0o700)
        report = _verify_into(folder, snapshot, expected_sha256)
        receipt = snapshot / "restore-receipt.json"
        receipt.write_text(json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
        target.mkdir(mode=0o700)
        try:
            snapshot.rename(target / "snapshot")
        except OSError:
            target.rmdir()
            raise
        return {**report, "workspace": str(target / "snapshot" / "workspace")}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline workspace backups in bounded ZIP parts")
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--workspace", type=Path, required=True)
    export.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--writers-stopped", action="store_true", required=True)
    for command in ("verify", "restore"):
        reader = commands.add_parser(command)
        reader.add_argument("bundle", type=Path)
        if command == "restore":
            reader.add_argument("destination", type=Path)
        reader.add_argument("--sha256", required=True, help="Trusted manifest hash recorded separately at export")
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            result = export_workspace(args.workspace, args.source, args.output)
        elif args.command == "verify":
            result = verify_workspace_backup(args.bundle, args.sha256)
        else:
            result = restore_workspace_backup(args.bundle, args.destination, args.sha256)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(f"Backup failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

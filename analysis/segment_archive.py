"""Bounded full checkpoints and deltas for the synthetic load drill only."""
import gzip
import hashlib
from itertools import islice
import json
from pathlib import Path
import re
import zlib

from security_lab import archives, batch, study
from security_lab.documents import reject_symlinks

from . import recovery_archive

_BASES = (1, 3, 5, 7)
_LAST = 13
_FORMAT = "synthetic-segment-v1"
MAX_FILES = 30_000
MAX_BYTES = 96 * 1024 * 1024
_JSON = 128 * 1024 * 1024
_NAME = re.compile(r"(?:[a-zA-Z0-9_-]{1,80}/){0,8}[a-zA-Z0-9_.-]{1,100}\.jsonl?")


def base(index: int) -> int:
    if type(index) is not int or not 1 <= index <= _LAST:
        raise ValueError("Invalid load checkpoint")
    return max(number for number in _BASES if number <= index)


def filename(index: int) -> str:
    base(index)
    return f"segment-{index:02d}.json.gz"


def _identity(series, prior, full):
    if not isinstance(series, str) or not re.fullmatch("[0-9a-f]{32}", series):
        raise ValueError("Invalid synthetic series identifier")
    if full:
        if prior is not None:
            raise ValueError("A full checkpoint must be independent")
    elif not isinstance(prior, str) or not study.SHA256.fullmatch(prior):
        raise ValueError("Delta lacks a predecessor")


def _inventory(files, changed=None):
    if not isinstance(files, dict) or not 1 <= len(files) <= MAX_FILES:
        raise ValueError("Invalid load checkpoint file count")
    if (any(not isinstance(raw, bytes) or len(raw) > study.MAX_JSON_BYTES for raw in files.values())
            or sum(map(len, files.values())) > MAX_BYTES):
        raise ValueError("Invalid load checkpoint size")
    for name in files if changed is None else changed:
        if not _NAME.fullmatch(archives._safe_name(name)):
            raise ValueError("Unexpected load checkpoint path")
    # Include previously validated paths when checking for Windows aliases.
    paths = {}
    for parent in {name.rpartition("/")[0] for name in files}:
        parts = parent.split("/")
        for pos in range(1, len(parts) + 1):
            folder = "/".join(parts[:pos])
            if paths.setdefault(folder.lower(), folder) != folder:
                raise ValueError("Ambiguous directory")
    if len({name.lower() for name in files}) != len(files):
        raise ValueError("Ambiguous file")
    return batch.digest({name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()})


def _encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _pack(header, prior, files):
    raw = _encode({**header, "previous_sha256": prior, "changes": files})
    if len(raw) > _JSON:
        raise ValueError("Load checkpoint exceeds uncompressed limit")
    packet = gzip.compress(raw, compresslevel=6, mtime=0)
    if len(packet) > study.MAX_JSON_BYTES:
        raise ValueError("Load checkpoint exceeds compressed limit")
    return packet


def create(index: int, series: str, files: dict[str, bytes], previous: dict[str, bytes],
           previous_sha256: str | None) -> tuple[bytes, int, int]:
    """Return packet bytes, equivalent standalone size, and transmitted member count."""
    full = base(index) == index
    _identity(series, None if full else previous_sha256, full)
    if not previous.keys() <= files.keys() or (not full and not previous):
        raise ValueError("Missing previous load evidence")
    header = {"kind": _FORMAT, "index": index, "series": series, "inventory_sha256": _inventory(files)}
    text = {name: raw.decode() for name, raw in files.items()}
    packet = _pack(header, None, text)
    if full:
        return packet, len(packet), len(files)
    changes = {name: value for name, value in text.items() if previous.get(name) != files[name]}
    if not changes:
        raise ValueError("Expected new load evidence")
    return _pack(header, previous_sha256, changes), len(packet), len(changes)


def _decode(packet, index, remaining):
    decoder = zlib.decompressobj(wbits=31)  # exactly one gzip member, including checksum
    raw = decoder.decompress(packet, remaining + 1)
    if not decoder.eof or decoder.unused_data or len(raw) > remaining:
        raise ValueError("Incomplete, trailing or oversized load checkpoint")
    data = archives._json(raw)
    fields = {"kind", "index", "series", "inventory_sha256", "previous_sha256", "changes"}
    if (not isinstance(data, dict) or set(data) != fields or data["kind"] != _FORMAT
            or type(data["index"]) is not int or data["index"] != index or _encode(data) != raw):
        raise ValueError("Unexpected load checkpoint header or encoding")
    _identity(data["series"], data["previous_sha256"], base(index) == index)
    changes = data["changes"]
    if (not isinstance(changes, dict) or not 1 <= len(changes) <= MAX_FILES
            or any(not isinstance(text, str) for text in changes.values())):
        raise ValueError("Expected a bounded set of load checkpoint changes")
    return data, remaining - len(raw)


def _recover(directory, index, sha256, on_step):
    first = base(index)
    names = {filename(pos) for pos in range(first, index + 1)}
    if {p.name for p in islice(directory.iterdir(), len(names) + 1)} != names:
        raise ValueError("Expected exactly the current load segment")

    # Authenticate from the detached tip before decoding each predecessor.
    history = []
    remaining = _JSON
    for pos in range(index, first - 1, -1):
        packet = recovery_archive._read(directory / filename(pos), study.MAX_JSON_BYTES)
        if hashlib.sha256(packet).hexdigest() != sha256:
            raise ValueError("Load checkpoint checksum mismatch")
        data, remaining = _decode(packet, pos, remaining)
        if history and data["series"] != history[0]["series"]:
            raise ValueError("Mixed synthetic series")
        history.append(data)
        sha256 = data["previous_sha256"]

    files = {}
    for data in reversed(history):
        for name, text in data["changes"].items():
            raw = text.encode()
            if files.get(name) == raw:
                raise ValueError("Redundant load checkpoint member")
            files[name] = raw
        if _inventory(files, data["changes"]) != data["inventory_sha256"]:
            raise ValueError("Load checkpoint inventory mismatch")
        if on_step is not None:
            on_step(data["index"], files.copy())
    return files


def recover(directory: Path, index: int, sha256: str, *, on_step=None) -> dict[str, bytes]:
    """Recover only from the latest base through the independently pinned tip."""
    try:
        return _recover(reject_symlinks(directory), index, sha256, on_step)
    except (zlib.error, RecursionError, OverflowError) as error:
        raise ValueError("Malformed load checkpoint") from error

"""Shared deterministic foundation for UNTW Cross-OS Python 3.11-3.15 helpers.

Zero third-party dependencies. Provides:
- Exit codes (0, 2, 3, 4, 5, 6), UNTWError, JSON CLI framing
- Lexical & realpath containment + Python 3.11-safe symlink/junction rejection
- Atomic same-filesystem writes (Windows 4x25ms retry + POSIX dir fsync)
- Multi-target WAL transactions with UNTW_TEST_CRASH_AFTER_TARGET_INDEX hook & idempotent recovery
- Safe ZIP archive reader blocking path traversal, symlinks, zip bombs & ambiguous names
- Tier-3 active helper lease (.system.lock + .active_helpers.json)
- Raw authority byte-span chapter parser separated from normalized analysis text
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import ctypes
import datetime as dt
import errno
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _os_lock  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_GATE_BLOCKED = 3
EXIT_LOCK_BUSY = 4
EXIT_CONFLICT = 5
EXIT_IO = 6

TIER2_FILES = (
    "MASTER_GLOSSARY.json",
    "NEGATIVE_KEEP.jsonl",
    "ISSUES_AND_LESSONS.csv",
    "CHAPTER_MAP.csv",
    "CANON_STYLE.md",
    "DOMAIN_ERRORS_AND_LORE.md",
    "NOVEL_PROFILE.json",
)

CORE_TRACKED_ROOTS = (
    "AGENTS.md",
    "CLAUDE.md",
    "untw.py",
    "harness_surfaces.json",
    ".agents",
    ".cursor",
    ".github",
    "core",
    "presets",
    "tools",
    "novels/_template",
)

PROTECTED_EVALUATOR_PREFIXES = (
    ".agents/rules/untw-safety-invariants.md",
    "tools/lint_harness.py",
    "core/workflow/tests/",
    "core/workflow/schemas/",
)

NOVEL_LOCK_NAME = ".novel.lock"
SYSTEM_LOCK_NAME = ".system.lock"
ACTIVE_HELPERS_NAME = ".active_helpers.json"
TIER3_SWAP_JOURNAL_NAME = ".tier3_swap_journal.json"

MAX_BATCH_CHAPTER_SPAN = 5000
DEFAULT_ZIP_MAX_ENTRIES = 5000
DEFAULT_ZIP_MAX_TOTAL_BYTES = 256 * 1024 * 1024

_IGNORABLE_DIR_FSYNC_ERRNOS = frozenset(
    getattr(errno, name)
    for name in ("EINVAL", "EACCES", "EPERM", "EROFS", "ENOTSUP", "EOPNOTSUPP", "ENOSYS")
    if hasattr(errno, name)
)

_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "兩": 2, "三": 3,
    "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000, "萬": 10000}
_FW_TRANS = str.maketrans("０１２３４５６７８９", "0123456789")


class UNTWError(Exception):
    def __init__(self, exit_code: int, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.code = code
        self.message = message
        self.details = details or {}


class UNTWArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise UNTWError(EXIT_USAGE, "CLI_USAGE_ERROR", message)


def configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            with contextlib.suppress(Exception):
                stream.reconfigure(encoding="utf-8", errors="replace")


def utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                h.update(chunk)
    except OSError as exc:
        raise UNTWError(EXIT_IO, "FILE_READ_ERROR", f"Cannot read file: {path} ({exc})") from exc
    return h.hexdigest()


def read_bytes_strict(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise UNTWError(EXIT_IO, "FILE_READ_ERROR", f"Cannot read file: {path} ({exc})") from exc


def read_utf8_strict(path: Path) -> str:
    raw = read_bytes_strict(path)
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise UNTWError(EXIT_IO, "UTF8_DECODE_ERROR", f"Invalid UTF-8 in {path}: {exc}") from exc
    if "\ufffd" in text:
        raise UNTWError(EXIT_IO, "REPLACEMENT_CHAR_ERROR", f"U+FFFD replacement char found in {path}")
    return text


def is_reparse_or_symlink(path: Path) -> bool:
    """Python 3.11-compatible symlink/junction check (never calls 3.12+ Path.is_junction)."""
    if os.path.islink(path):
        return True
    if os.name == "nt":
        attrs = ctypes.windll.kernel32.GetFileAttributesW(os.fspath(path))
        if attrs != 0xFFFFFFFF and bool(attrs & 0x0400):
            return True
    return False


def assert_no_junction_escape(target: Path, allowed_root: Path) -> Path:
    """Enforce strict lexical + realpath containment and zero symlink/junction segments."""
    if any(part == ".." for part in target.parts):
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Path traversal forbidden: {target}")
    if allowed_root.exists() or os.path.islink(allowed_root):
        if is_reparse_or_symlink(allowed_root):
            raise UNTWError(
                EXIT_CONFLICT,
                "PATH_CONTAINMENT_VIOLATION",
                f"Allowed root itself cannot be a symlink or junction: {allowed_root}",
            )
    root_real = Path(os.path.realpath(allowed_root))
    candidate_abs = target if target.is_absolute() else (root_real / target)

    # Check lexical relative relationship before resolving
    try:
        rel_lex = candidate_abs.relative_to(allowed_root) if candidate_abs.is_relative_to(allowed_root) else candidate_abs.relative_to(root_real)
    except ValueError as exc:
        # Resolve only to check containment if allowed_root itself uses macOS /var -> /private/var
        cand_real_probe = Path(os.path.realpath(candidate_abs))
        try:
            rel_lex = cand_real_probe.relative_to(root_real)
        except ValueError:
            raise UNTWError(
                EXIT_CONFLICT,
                "PATH_CONTAINMENT_VIOLATION",
                f"Path {target} escapes allowed root {allowed_root}",
            ) from exc

    # Walk every segment under root_real rejecting symlinks and Windows junctions
    cur = root_real
    for seg in rel_lex.parts:
        cur = cur / seg
        if cur.exists() or os.path.islink(cur):
            if is_reparse_or_symlink(cur):
                raise UNTWError(
                    EXIT_CONFLICT,
                    "PATH_CONTAINMENT_VIOLATION",
                    f"Symlink or junction forbidden at {cur}",
                )

    resolved = Path(os.path.realpath(candidate_abs))
    try:
        resolved.relative_to(root_real)
    except ValueError as exc:
        raise UNTWError(
            EXIT_CONFLICT,
            "PATH_CONTAINMENT_VIOLATION",
            f"Resolved path {resolved} escapes allowed root {root_real}",
        ) from exc
    return resolved


def validate_safe_id(value: str, label: str, *, max_len: int = 64) -> str:
    if not vs.validate_identifier(value, max_len=max_len):
        raise UNTWError(EXIT_CONFLICT, "INVALID_IDENTIFIER", f"Unsafe {label} identifier: {value!r}")
    return value


def _fsync_dir(dir_path: Path) -> None:
    if os.name == "nt":
        return
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        fd = os.open(os.fspath(dir_path), flags)
    except OSError as exc:
        if exc.errno in _IGNORABLE_DIR_FSYNC_ERRNOS or exc.errno == errno.EISDIR:
            return
        raise UNTWError(EXIT_IO, "DIR_FSYNC_ERROR", f"Cannot open dir {dir_path}: {exc}") from exc
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in _IGNORABLE_DIR_FSYNC_ERRNOS:
            raise UNTWError(EXIT_IO, "DIR_FSYNC_ERROR", f"Directory fsync failed for {dir_path}: {exc}") from exc
    finally:
        with contextlib.suppress(OSError):
            os.close(fd)


def atomic_replace(src_tmp: Path, dest: Path) -> None:
    """Replace dest with src_tmp atomically (Windows 4x25ms retry on WinError 5/32 + POSIX dir fsync)."""
    last_exc: OSError | None = None
    attempts = 4 if os.name == "nt" else 1
    for idx in range(attempts):
        try:
            os.replace(src_tmp, dest)
            _fsync_dir(dest.parent)
            return
        except PermissionError as exc:
            last_exc = exc
            if idx + 1 < attempts:
                time.sleep(0.025)
        except OSError as exc:
            winerr = getattr(exc, "winerror", None)
            if os.name == "nt" and winerr in (5, 32) and idx + 1 < attempts:
                last_exc = exc
                time.sleep(0.025)
            else:
                raise UNTWError(EXIT_IO, "ATOMIC_REPLACE_ERROR", f"Failed replacing {dest}: {exc}") from exc
    raise UNTWError(EXIT_IO, "ATOMIC_REPLACE_ERROR", f"Failed replacing {dest} after retries: {last_exc}")


def atomic_write_bytes(dest: Path, data: bytes, *, allowed_root: Path | None = None) -> str:
    """Write bytes to same-dir .tmp + flush + fsync + atomic_replace + readback SHA-256."""
    if allowed_root is not None:
        dest = assert_no_junction_escape(dest, allowed_root)
    if dest.exists() and is_reparse_or_symlink(dest):
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Cannot write symlink/junction: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{dest.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    expected_sha = sha256_bytes(data)
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        atomic_replace(tmp, dest)
    except Exception:
        with contextlib.suppress(OSError):
            if tmp.exists():
                tmp.unlink()
        raise
    actual_sha = sha256_file(dest)
    if actual_sha != expected_sha:
        raise UNTWError(EXIT_IO, "SHA_READBACK_MISMATCH", f"Readback SHA mismatch for {dest}")
    return actual_sha


def atomic_write_json(dest: Path, payload: Any, *, allowed_root: Path | None = None) -> str:
    raw = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return atomic_write_bytes(dest, raw, allowed_root=allowed_root)


def safe_zip_read(
    zip_path: Path,
    *,
    max_entries: int = DEFAULT_ZIP_MAX_ENTRIES,
    max_total_bytes: int = DEFAULT_ZIP_MAX_TOTAL_BYTES,
) -> dict[str, bytes]:
    """Read ZIP archive safely rejecting path traversal, symlinks, zip bombs, and case collisions."""
    if not zip_path.is_file():
        raise UNTWError(EXIT_IO, "ZIP_NOT_FOUND", f"ZIP file not found: {zip_path}")
    entries: dict[str, bytes] = {}
    seen_lower: dict[str, str] = {}
    total_bytes = 0
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > max_entries:
                raise UNTWError(EXIT_CONFLICT, "ZIP_TOO_MANY_ENTRIES", f"ZIP exceeds {max_entries} entries: {len(infos)}")
            for info in infos:
                name = info.filename
                if name.startswith(("/", "\\")) or ":" in name.split("/", 1)[0]:
                    raise UNTWError(EXIT_CONFLICT, "ZIP_PATH_TRAVERSAL", f"Absolute path in ZIP: {name!r}")
                norm_parts = Path(name.replace("\\", "/")).parts
                if ".." in norm_parts:
                    raise UNTWError(EXIT_CONFLICT, "ZIP_PATH_TRAVERSAL", f"Traversal '..' in ZIP: {name!r}")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise UNTWError(EXIT_CONFLICT, "ZIP_SYMLINK_FORBIDDEN", f"Symlink entry forbidden in ZIP: {name!r}")
                if info.is_dir():
                    continue
                low = name.replace("\\", "/").lower()
                if low in seen_lower and seen_lower[low] != name:
                    raise UNTWError(
                        EXIT_CONFLICT,
                        "ZIP_AMBIGUOUS_MEMBER",
                        f"Ambiguous case-colliding ZIP members: {seen_lower[low]!r} vs {name!r}",
                    )
                seen_lower[low] = name
                with zf.open(info, "r") as fh:
                    buf = bytearray()
                    while True:
                        chunk = fh.read(65536)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > max_total_bytes:
                            raise UNTWError(
                                EXIT_CONFLICT,
                                "ZIP_BOMB_LIMIT",
                                f"Uncompressed ZIP payload exceeds {max_total_bytes} bytes",
                            )
                        buf.extend(chunk)
                    entries[name.replace("\\", "/")] = bytes(buf)
    except UNTWError:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise UNTWError(EXIT_IO, "ZIP_READ_ERROR", f"Corrupt or unreadable ZIP {zip_path}: {exc}") from exc
    return entries


# ---------------------------------------------------------------------------
# Multi-target WAL & Idempotent Crash Recovery (P0-2)
# ---------------------------------------------------------------------------

def _iter_intent_dirs(novel_dir: Path) -> list[Path]:
    dirs: list[Path] = []
    nh = novel_dir / "history"
    if nh.is_dir():
        dirs.append(nh)
    batches = novel_dir / "batches"
    if batches.is_dir():
        for bdir in sorted(batches.iterdir()):
            bh = bdir / "history"
            if bdir.is_dir() and not is_reparse_or_symlink(bdir) and bh.is_dir():
                dirs.append(bh)
    return dirs


def recover_pending_intents(novel_dir: Path) -> list[str]:
    """Idempotently recover or roll back any incomplete WAL intents under .novel.lock.

    Enforces lexical containment + non-symlink checks on every intent and every target BEFORE reading/replacing.
    """
    recovered_ops: list[str] = []
    for hdir in _iter_intent_dirs(novel_dir):
        assert_no_junction_escape(hdir, novel_dir)
        for intent_file in sorted(hdir.glob("intent_*.json")):
            assert_no_junction_escape(intent_file, novel_dir)
            if is_reparse_or_symlink(intent_file) or not intent_file.is_file():
                raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Invalid intent file: {intent_file}")
            intent = vs.strict_json_loads(read_utf8_strict(intent_file))
            op_id = str(intent.get("op_id", ""))
            status = str(intent.get("status", ""))
            stage_dir = assert_no_junction_escape(hdir / f".intent_stage_{op_id}", novel_dir)
            targets = intent.get("targets", [])
            created_dirs = intent.get("created_dirs", [])

            # Validate ALL target paths lexically before touching disk
            resolved_targets: list[tuple[dict[str, Any], Path]] = []
            for t in targets:
                rel = str(t["relpath"])
                dest = assert_no_junction_escape(novel_dir / rel, novel_dir)
                if dest.exists() and (is_reparse_or_symlink(dest) or not dest.is_file()):
                    raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"WAL target is not a regular file: {dest}")
                resolved_targets.append((t, dest))

            if status == "COMMITTED":
                # Replay forward deterministically until every target matches after_sha256
                for t, dest in resolved_targets:
                    want_sha = str(t["after_sha256"])
                    if dest.is_file() and sha256_file(dest) == want_sha:
                        continue
                    after_file = assert_no_junction_escape(stage_dir / str(t["stage_after_name"]), novel_dir)
                    if not after_file.is_file():
                        raise UNTWError(EXIT_IO, "WAL_STAGE_MISSING", f"Missing WAL payload {after_file} for op {op_id}")
                    payload = read_bytes_strict(after_file)
                    if sha256_bytes(payload) != want_sha:
                        raise UNTWError(EXIT_IO, "WAL_STAGE_CORRUPT", f"Corrupt WAL payload {after_file}")
                    atomic_write_bytes(dest, payload, allowed_root=novel_dir)
            elif status == "STAGING":
                # Explicit pre-commit rollback: fail closed if metadata is missing/corrupt; never rmtree existing dirs
                for t, dest in resolved_targets:
                    existed_before = t.get("existed_before")
                    if not isinstance(existed_before, bool):
                        raise UNTWError(
                            EXIT_CONFLICT,
                            "WAL_CORRUPT_INTENT",
                            f"Missing or non-boolean existed_before for WAL target {t.get('relpath')!r} in op {op_id}.",
                        )
                    if existed_before:
                        before_name = t.get("stage_before_name")
                        want_before = t.get("before_sha256")
                        if not isinstance(before_name, str) or not before_name or not isinstance(want_before, str) or not re.fullmatch(r"[0-9a-f]{64}", want_before):
                            raise UNTWError(
                                EXIT_CONFLICT,
                                "WAL_CORRUPT_INTENT",
                                f"Missing or invalid before_sha256/stage_before_name for WAL target {t.get('relpath')!r} in op {op_id}.",
                            )
                        before_file = assert_no_junction_escape(stage_dir / before_name, novel_dir)
                        if not before_file.is_file():
                            raise UNTWError(EXIT_IO, "WAL_STAGE_MISSING", f"Missing WAL backup {before_file} for op {op_id}")
                        before_payload = read_bytes_strict(before_file)
                        if sha256_bytes(before_payload) != want_before:
                            raise UNTWError(EXIT_IO, "WAL_STAGE_CORRUPT", f"Corrupt WAL backup {before_file}")
                        atomic_write_bytes(dest, before_payload, allowed_root=novel_dir)
                    elif dest.is_file():
                        dest.unlink()
                protected_dirs = {"", ".", "history", "SOURCE", "staging", "batches"}
                for cdir_rel in reversed(created_dirs):
                    norm_rel = str(cdir_rel).replace("\\", "/").strip("/")
                    if norm_rel in protected_dirs:
                        raise UNTWError(
                            EXIT_CONFLICT,
                            "WAL_CORRUPT_INTENT",
                            f"Refusing to remove protected directory {cdir_rel!r} during WAL rollback.",
                        )
                    cdir = assert_no_junction_escape(novel_dir / norm_rel, novel_dir)
                    if cdir.is_dir() and not is_reparse_or_symlink(cdir):
                        with contextlib.suppress(OSError):
                            cdir.rmdir()
            else:
                raise UNTWError(
                    EXIT_CONFLICT,
                    "WAL_CORRUPT_INTENT",
                    f"Unsupported or missing WAL intent status {status!r} in {intent_file.name}; refusing destructive recovery.",
                )

            # Cleanup intent and staging directory cleanly
            if intent_file.exists():
                intent_file.unlink()
                _fsync_dir(intent_file.parent)
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            recovered_ops.append(op_id)

        # Clean up orphan .intent_stage_* directories left by crashes before commit point
        for stage_entry in sorted(hdir.glob(".intent_stage_*")):
            if not stage_entry.is_dir() or is_reparse_or_symlink(stage_entry):
                continue
            op_suffix = stage_entry.name[len(".intent_stage_"):]
            if not (hdir / f"intent_{op_suffix}.json").exists():
                assert_no_junction_escape(stage_entry, novel_dir)
                shutil.rmtree(stage_entry, ignore_errors=True)
    return recovered_ops


def run_wal_transaction(
    novel_dir: Path,
    intent_dir: Path,
    writes: list[tuple[Path, bytes]],
    *,
    op_name: str,
    created_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Execute a multi-target WAL atomic transaction (caller MUST already hold .novel.lock).

    Order (P0-2):
    1. Lexical containment + regular-file verification on every target.
    2. Write before_*.bin and after_*.bin to .intent_stage_<op_id>/.
    3. Atomically write intent_<op_id>.json (status="COMMITTED") — WAL commit point.
    4. Sequentially atomic-replace targets (honoring UNTW_TEST_CRASH_AFTER_TARGET_INDEX for tests).
    5. Remove intent_<op_id>.json and .intent_stage_<op_id>/.
    """
    intent_dir = assert_no_junction_escape(intent_dir, novel_dir)
    intent_dir.mkdir(parents=True, exist_ok=True)
    op_id = f"{op_name}_{uuid.uuid4().hex[:12]}"
    stage_dir = assert_no_junction_escape(intent_dir / f".intent_stage_{op_id}", novel_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    intent_path = assert_no_junction_escape(intent_dir / f"intent_{op_id}.json", novel_dir)

    target_records: list[dict[str, Any]] = []
    staged_writes: list[tuple[Path, bytes, str]] = []

    try:
        for idx, (raw_dest, new_bytes) in enumerate(writes):
            dest = assert_no_junction_escape(raw_dest, novel_dir)
            if dest.exists() and (is_reparse_or_symlink(dest) or not dest.is_file()):
                raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Target is not regular file: {dest}")
            rel = dest.relative_to(Path(os.path.realpath(novel_dir))).as_posix()
            existed = dest.is_file()
            before_sha: str | None = None
            before_name = f"before_{idx}.bin"
            after_name = f"after_{idx}.bin"
            if existed:
                bbytes = read_bytes_strict(dest)
                before_sha = sha256_bytes(bbytes)
                atomic_write_bytes(stage_dir / before_name, bbytes, allowed_root=novel_dir)
            after_sha = sha256_bytes(new_bytes)
            atomic_write_bytes(stage_dir / after_name, new_bytes, allowed_root=novel_dir)
            target_records.append(
                {
                    "relpath": rel,
                    "existed_before": existed,
                    "before_sha256": before_sha,
                    "after_sha256": after_sha,
                    "stage_before_name": before_name,
                    "stage_after_name": after_name,
                }
            )
            staged_writes.append((dest, new_bytes, after_sha))

        created_rels = [
            assert_no_junction_escape(d, novel_dir).relative_to(Path(os.path.realpath(novel_dir))).as_posix()
            for d in (created_dirs or [])
        ]
        intent_doc = {
            "schema_version": 1,
            "op_id": op_id,
            "op_name": op_name,
            "status": "COMMITTED",
            "created_at": utc_now_iso(),
            "created_dirs": created_rels,
            "targets": target_records,
        }
        # Commit Point
        atomic_write_json(intent_path, intent_doc, allowed_root=novel_dir)

        crash_idx_env = os.environ.get("UNTW_TEST_CRASH_AFTER_TARGET_INDEX", "").strip()
        crash_idx = int(crash_idx_env) if crash_idx_env.isdigit() else None

        for idx, (dest, new_bytes, _after_sha) in enumerate(staged_writes):
            dest.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(dest, new_bytes, allowed_root=novel_dir)
            if crash_idx is not None and idx == crash_idx:
                # Deterministic mid-WAL crash simulation for automated recovery tests
                raise SystemExit(99)

        if intent_path.exists():
            intent_path.unlink()
            _fsync_dir(intent_path.parent)
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        return {"op_id": op_id, "targets": target_records}
    except SystemExit:
        raise
    except Exception:
        # Before commit point, clean up stage dir if intent was never committed
        if not intent_path.exists() and stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise


@contextlib.contextmanager
def novel_commit_lock(novel_dir: Path, *, op: str = "novel_op", recover: bool = True) -> Iterator[list[str]]:
    """Acquire stable novels/<id>/.novel.lock and optionally recover any pending WAL intents first."""
    lock_path = novel_dir / NOVEL_LOCK_NAME
    try:
        with _os_lock.acquire_stable_lock(lock_path, op=op):
            recovered = recover_pending_intents(novel_dir) if recover else []
            yield recovered
    except _os_lock.LockBusyError as exc:
        raise UNTWError(EXIT_LOCK_BUSY, "LOCK_BUSY", str(exc)) from exc


@contextlib.contextmanager
def helper_lease(workspace: Path, *, op: str = "helper", role: str = "helper") -> Iterator[None]:
    """Register active helper PID+start-time lease under core/shared/system_patches/.system.lock (P0-3)."""
    sys_dir = workspace / "core" / "shared" / "system_patches"
    if not sys_dir.is_dir():
        yield
        return
    lock_path = sys_dir / SYSTEM_LOCK_NAME
    journal_path = sys_dir / "pending" / TIER3_SWAP_JOURNAL_NAME
    leases_path = sys_dir / ACTIVE_HELPERS_NAME
    lease_id = f"{os.getpid()}_{uuid.uuid4().hex[:8]}"

    if role == "promoter":
        yield
        return

    try:
        with _os_lock.acquire_stable_lock(lock_path, op=f"lease_enter:{op}"):
            if journal_path.exists():
                raise UNTWError(
                    EXIT_LOCK_BUSY,
                    "TIER3_RECOVERY_PENDING",
                    "Incomplete Tier-3 swap journal detected; run 'integrity.py system-recover' first.",
                )
            leases: list[dict[str, Any]] = []
            if leases_path.is_file():
                try:
                    loaded = vs.strict_json_loads(read_utf8_strict(leases_path))
                except Exception as exc:
                    raise UNTWError(
                        EXIT_GATE_BLOCKED,
                        "HELPER_REGISTRY_CORRUPT",
                        f"Cannot parse active helper lease registry {leases_path}: {exc}",
                    ) from exc
                if not isinstance(loaded, list) or any(not isinstance(e, dict) or "pid" not in e for e in loaded):
                    raise UNTWError(
                        EXIT_GATE_BLOCKED,
                        "HELPER_REGISTRY_CORRUPT",
                        f"Active helper lease registry {leases_path} is corrupt (must be a JSON list of lease objects).",
                    )
                leases = loaded
            ident = _os_lock.get_current_process_identity()
            leases.append({"lease_id": lease_id, "role": role, "op": op, **ident})
            atomic_write_json(leases_path, leases, allowed_root=workspace)
    except _os_lock.LockBusyError as exc:
        raise UNTWError(EXIT_LOCK_BUSY, "SYSTEM_LOCK_BUSY", str(exc)) from exc

    try:
        yield
    finally:
        with contextlib.suppress(Exception):
            with _os_lock.acquire_stable_lock(lock_path, op=f"lease_exit:{op}"):
                if leases_path.is_file():
                    loaded = vs.strict_json_loads(read_utf8_strict(leases_path))
                    if isinstance(loaded, list):
                        remaining = [entry for entry in loaded if entry.get("lease_id") != lease_id]
                        atomic_write_json(leases_path, remaining, allowed_root=workspace)


def reap_dead_helper_leases(workspace: Path) -> list[dict[str, Any]]:
    """Return currently alive helper leases (reaping verified dead PIDs; fail-closed on EPERM or corrupt registry)."""
    sys_dir = workspace / "core" / "shared" / "system_patches"
    leases_path = sys_dir / ACTIVE_HELPERS_NAME
    if not leases_path.is_file():
        return []
    try:
        loaded = vs.strict_json_loads(read_utf8_strict(leases_path))
    except Exception as exc:
        raise UNTWError(
            EXIT_GATE_BLOCKED,
            "HELPER_REGISTRY_CORRUPT",
            f"Cannot parse active helper lease registry {leases_path}: {exc}",
        ) from exc
    if not isinstance(loaded, list):
        raise UNTWError(
            EXIT_GATE_BLOCKED,
            "HELPER_REGISTRY_CORRUPT",
            f"Active helper lease registry {leases_path} must be a JSON list.",
        )
    alive: list[dict[str, Any]] = []
    for entry in loaded:
        if not isinstance(entry, dict) or "pid" not in entry:
            raise UNTWError(
                EXIT_GATE_BLOCKED,
                "HELPER_REGISTRY_CORRUPT",
                f"Malformed lease entry in {leases_path}: {entry!r}",
            )
        pid = int(entry.get("pid", 0))
        tok = entry.get("start_time_token")
        if _os_lock.is_process_alive_matching(pid, str(tok) if tok else None):
            alive.append(entry)
    if len(alive) != len(loaded):
        atomic_write_json(leases_path, alive, allowed_root=workspace)
    return alive


# ---------------------------------------------------------------------------
# Universal Range & Raw-Byte Chapter Span Parsing
# ---------------------------------------------------------------------------

def parse_chinese_numeral(token: str) -> int | None:
    s = token.strip().translate(_FW_TRANS)
    if s.isdigit():
        return int(s)
    total = 0
    current = 0
    for ch in s:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if unit == 10000:
                total = (total + (current or 1)) * 10000
                current = 0
            else:
                if current == 0:
                    current = 1
                total += current * unit
                current = 0
        else:
            return None
    val = total + current
    return val if val > 0 else None


def parse_range_expr(expr: str) -> tuple[int, int]:
    cleaned = expr.strip().translate(_FW_TRANS)
    # Match single number or start-end / start_end
    m = re.match(r"^(?:[Cc]|(?:chương|chuong|chapter|ch\.?)\s*)?(\d+)(?:\s*[-_~]\s*(?:[Cc]|(?:chương|chuong|chapter|ch\.?)\s*)?(\d+))?$", cleaned, re.IGNORECASE)
    if not m:
        raise UNTWError(EXIT_USAGE, "INVALID_RANGE", f"Invalid chapter range expression: {expr!r}")
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else start
    if start < 1 or end < start or (end - start + 1) > MAX_BATCH_CHAPTER_SPAN:
        raise UNTWError(EXIT_USAGE, "INVALID_RANGE", f"Chapter range out of bounds: {start}..{end}")
    return start, end


@dataclass(frozen=True)
class ChapterSpan:
    chapter_num: int
    heading_line: str
    raw_bytes: bytes
    normalized_text: str
    byte_sha256: str
    start_byte: int
    end_byte: int
    body_nonempty_lines: int


UNIVERSAL_TARGET_HEADING_REGEX = (
    r"^(?:\*{0,3}\s*)?(?:Chapter|Ch\.|Ch\u01b0\u01a1ng|Chuong|H\u1ed3i|Hoi|Chapitre|Cap\u00edtulo|Kapitel|\u0413\u043b\u0430\u0432\u0430)\s+[0-9\uff10-\uff19]+"
    r"(?:\s*$|\s*[:\uff1a.\-\u2014\u2013|\s].*$)"
    r"|^\u7b2c[0-9\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07\u4e24\u5169\uff10-\uff19]+[\u7ae0\u8bdd\u8a71\u56de\u8282\u7bc0](?:\s*$|\s*[:\uff1a.\-\u2014\u2013\s].*$)"
    r"|^[0-9\uff10-\uff19]+\s*\ud654(?:\s*$|\s*[:\uff1a.\-\u2014\u2013\s].*$)"
)


def get_target_heading_regex(profile: dict[str, Any]) -> str:
    """Return heading regex matching translated target-language chapters (RAW0/Reader/W3 chunks)."""
    src_re = str(profile.get("chapter_heading_regex", "")).strip()
    if src_re:
        return f"(?:{UNIVERSAL_TARGET_HEADING_REGEX})|(?:{src_re})"
    return UNIVERSAL_TARGET_HEADING_REGEX


def extract_chapter_number(heading_line: str, fallback_idx: int) -> int:
    s = heading_line.strip().translate(_FW_TRANS)
    m_num = re.search(r"(?:Chapter|Chương|Chuong|Ch\.|Hồi|Hoi|第)\s*([0-9]+)|^([0-9]+)\s*화", s, re.IGNORECASE)
    if m_num:
        raw = m_num.group(1) or m_num.group(2)
        return int(raw)
    m_cn = re.search(r"第([零〇一二两兩三四五六七八九十百千万萬]+)[章话話回节節]", s)
    if m_cn:
        val = parse_chinese_numeral(m_cn.group(1))
        if val is not None:
            return val
    return fallback_idx


def parse_chapters_from_bytes(
    raw_bytes: bytes,
    heading_regex: str,
    *,
    false_heading_guards: list[dict[str, str]] | None = None,
    dialogue_openers: tuple[str, ...] = ("“", "「", "『", '"'),
    encoding: str = "utf-8",
) -> list[ChapterSpan]:
    """Split raw authority bytes on chapter heading lines while preserving exact raw byte spans."""
    try:
        full_text = raw_bytes.decode(encoding, errors="strict")
    except UnicodeDecodeError as exc:
        raise UNTWError(EXIT_IO, "DECODE_ERROR", f"Failed decoding bytes as {encoding}: {exc}") from exc
    if "\ufffd" in full_text:
        raise UNTWError(EXIT_IO, "REPLACEMENT_CHAR_ERROR", "Replacement character U+FFFD found in source text")

    heading_re = re.compile(heading_regex, re.IGNORECASE)
    guard_res = [re.compile(g["pattern"]) for g in (false_heading_guards or []) if g.get("pattern")]

    # Split preserving exact raw byte offsets per line
    raw_lines = raw_bytes.splitlines(keepends=True)
    headings: list[tuple[int, int, str]] = []  # (byte_offset, line_idx, decoded_line_stripped)
    offset = 0
    for idx, rline in enumerate(raw_lines):
        line_str = rline.decode(encoding, errors="strict").rstrip("\r\n")
        stripped = line_str.lstrip("\ufeff").strip()
        if stripped and not any(stripped.startswith(op) for op in dialogue_openers):
            if heading_re.match(stripped) and not any(gr.search(stripped) for gr in guard_res):
                headings.append((offset, idx, stripped))
        offset += len(rline)

    spans: list[ChapterSpan] = []
    for h_idx, (start_b, _line_idx, heading_str) in enumerate(headings):
        end_b = headings[h_idx + 1][0] if h_idx + 1 < len(headings) else len(raw_bytes)
        slice_bytes = raw_bytes[start_b:end_b]
        norm = slice_bytes.decode(encoding, errors="strict").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        norm_lines = norm.splitlines()
        body_nonempty = sum(1 for ln in norm_lines[1:] if ln.strip())
        ch_num = extract_chapter_number(heading_str, h_idx + 1)
        spans.append(
            ChapterSpan(
                chapter_num=ch_num,
                heading_line=heading_str,
                raw_bytes=slice_bytes,
                normalized_text=norm,
                byte_sha256=sha256_bytes(slice_bytes),
                start_byte=start_b,
                end_byte=end_b,
                body_nonempty_lines=body_nonempty,
            )
        )
    return spans


# ---------------------------------------------------------------------------
# Authority Loaders & Writers
# ---------------------------------------------------------------------------

def resolve_workspace(workspace_arg: str | None) -> Path:
    if workspace_arg:
        ws = Path(workspace_arg).resolve()
    else:
        env_root = os.environ.get("UNTW_ROOT", "").strip()
        ws = Path(env_root).resolve() if env_root else _REPO_ROOT
    if not (ws.is_dir() and (ws / "core" / "WORKSPACE.json").is_file()):
        raise UNTWError(EXIT_USAGE, "INVALID_WORKSPACE", f"Not a valid UNTW workspace: {ws}")
    return ws


def get_novel_dir(workspace: Path, novel_id: str, *, must_exist: bool = True) -> Path:
    validate_safe_id(novel_id, "novel_id")
    nd = assert_no_junction_escape(workspace / "novels" / novel_id, workspace / "novels")
    if must_exist and not nd.is_dir():
        raise UNTWError(EXIT_IO, "NOVEL_NOT_FOUND", f"Novel directory not found: {nd}")
    return nd


def get_batch_dir(novel_dir: Path, batch_id: str, *, must_exist: bool = True) -> Path:
    validate_safe_id(batch_id, "batch_id")
    bd = assert_no_junction_escape(novel_dir / "batches" / batch_id, novel_dir / "batches")
    if must_exist and not bd.is_dir():
        raise UNTWError(EXIT_IO, "BATCH_NOT_FOUND", f"Batch directory not found: {bd}")
    return bd


def load_json_validated(path: Path, schema_kind: str, *, apply_defaults: bool = True) -> dict[str, Any]:
    try:
        raw = vs.strict_json_loads(read_utf8_strict(path))
    except UNTWError:
        raise
    except Exception as exc:
        raise UNTWError(EXIT_USAGE, "JSON_PARSE_ERROR", f"Malformed JSON in {path}: {exc}") from exc
    data = vs.apply_legacy_defaults(schema_kind, raw) if apply_defaults and isinstance(raw, dict) else raw
    errs = vs.validate_document(schema_kind, data)
    if errs:
        raise UNTWError(EXIT_USAGE, "SCHEMA_ERROR", f"{schema_kind} validation failed for {path}: {errs[0]}", {"errors": errs})
    return data


def format_csv_bytes(header: list[str], rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=header, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r.get(k, "") for k in header})
    return buf.getvalue().encode("utf-8")


def load_chapter_map(novel_dir: Path) -> list[dict[str, str]]:
    text = read_utf8_strict(novel_dir / "CHAPTER_MAP.csv")
    rows, errs = vs.validate_chapter_map_csv_text(text)
    if errs:
        raise UNTWError(EXIT_USAGE, "CHAPTER_MAP_INVALID", errs[0], {"errors": errs})
    return rows


def load_issues_csv(novel_dir: Path) -> list[dict[str, str]]:
    text = read_utf8_strict(novel_dir / "ISSUES_AND_LESSONS.csv")
    rows, errs = vs.validate_issues_csv_text(text)
    if errs:
        raise UNTWError(EXIT_USAGE, "ISSUES_CSV_INVALID", errs[0], {"errors": errs})
    return rows


def get_live_authority_version(novel_dir: Path) -> int:
    ver_file = novel_dir / "history" / "authority_version.json"
    if not ver_file.is_file():
        return 1
    obj = vs.strict_json_loads(read_utf8_strict(ver_file))
    return int(obj.get("authority_version", 1))


def load_active_batches(novel_dir: Path) -> dict[str, Any]:
    return load_json_validated(novel_dir / "ACTIVE_BATCHES.json", "ACTIVE_BATCHES", apply_defaults=False)


def any_novel_has_active_batch(workspace: Path) -> list[str]:
    """Return list of '<novel_id>/<batch_id>' currently in_progress across ALL novels/ (fail-closed if unreadable)."""
    novels_root = workspace / "novels"
    active: list[str] = []
    if not novels_root.is_dir():
        return active
    for nd in sorted(novels_root.iterdir()):
        if not nd.is_dir() or nd.name == "_template" or is_reparse_or_symlink(nd):
            continue
        ab_file = nd / "ACTIVE_BATCHES.json"
        if not ab_file.is_file():
            raise UNTWError(
                EXIT_GATE_BLOCKED,
                "ACTIVE_BATCHES_UNVERIFIABLE",
                f"Novel directory {nd.name!r} is missing ACTIVE_BATCHES.json; cannot prove Tier-3 quiescence.",
            )
        ab = load_active_batches(nd)
        for item in ab.get("active_batches", []):
            if item.get("status") == "in_progress":
                active.append(f"{nd.name}/{item.get('batch_id')}")
    return active


def emit_result(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        status = payload.get("status", "OK")
        msg = payload.get("message", "")
        sys.stdout.write(f"[{status}] {msg}\n" if msg else f"[{status}]\n")


def run_cli_main(dispatch_fn: Callable[[list[str] | None], tuple[int, dict[str, Any], bool]], argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    as_json = "--json" in (argv if argv is not None else sys.argv[1:])
    try:
        rc, payload, emit_json_flag = dispatch_fn(argv)
        emit_result(payload, as_json=emit_json_flag)
        return rc
    except UNTWError as exc:
        err_payload = {
            "status": "ERROR",
            "code": exc.code,
            "message": exc.message,
            "exit_code": exc.exit_code,
            "details": exc.details,
        }
        if as_json:
            sys.stdout.write(json.dumps(err_payload, ensure_ascii=False, indent=2) + "\n")
        else:
            sys.stderr.write(f"ERROR [{exc.code}] (exit {exc.exit_code}): {exc.message}\n")
        return exc.exit_code
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        return 1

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
import subprocess
import sys
import tempfile
import time
import unicodedata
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
    ".claude",
    ".codex",
    ".cursor",
    ".github",
    ".opencode",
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
_EN_WORD_NUMS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_ROMAN_VAL = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_FW_TRANS = str.maketrans(
    "０１２３４５６７８９"
    "٠١٢٣٤٥٦٧٨٩"
    "۰۱۲۳۴۵۶۷۸۹"
    "०१२३४५६७८९"
    "๐๑๒๓๔๕๖๗๘๙",
    "0123456789" * 5,
)
MAX_HYGIENE_LINE_CHARS = 200
_SPECIAL_HEADING_PREFIX_RE = re.compile(
    r"^(?:Prologue|Epilogue|Side\s+Story|楔子|序章|尾声|番外|プロローグ|エピローグ|終章|間章|幕間|番外編|外伝|프롤로그|에필로그|외전|특별편|인터루드)\b",
    re.IGNORECASE,
)
_CJK_SPECIAL_PREFIX_RE = re.compile(
    r"^(?:楔子|序章|尾声|番外|プロローグ|エピローグ|終章|間章|幕間|番外編|外伝|프롤로그|에필로그|외전|특별편|인터루드)"
)
REDOS_STRESS_PROBES = (
    "a" * 4000 + "!",
    " " * 3000 + "Chapter " + "9" * 1500 + "!",
    "Next Chapter" + " " * 3000 + "X",
    "작가의 말" + " " * 3000 + "X",
    "다음 화에 계속" + " " * 3000 + "X",
    "이어서 계속" + " " * 3000 + "X",
    "求月票" + " " * 3000 + "X",
    "本章未完" + "！" * 2000 + "X",
    "求" * 2000 + "测试正文",
    "感謝" * 1500 + "ブックマーク" + "あ" * 1000,
    "무단" * 1500 + "전개",
    "（" + " " * 2000 + "x",
)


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
    if is_reparse_or_symlink(path):
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Reading symlink or junction forbidden: {path}")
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


_ALLOWED_SUBPROCESS_ENV_KEYS = frozenset(
    {
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "OS",
        "SYSTEMDRIVE",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "TEMP",
        "TMP",
        "TMPDIR",
        "PATH",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TZ",
        "VIRTUAL_ENV",
        "CONDA_PREFIX",
        "PYTHONIOENCODING",
    }
)


def build_clean_subprocess_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build an allowlisted OS/Python subprocess environment without host tokens or bypass flags."""
    env: dict[str, str] = {}
    for k, v in os.environ.items():
        if k.upper() in _ALLOWED_SUBPROCESS_ENV_KEYS:
            env[k] = v
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if extra:
        env.update(extra)
    return env


def is_site_packages_path(path: Path) -> bool:
    """Return True if path resides inside Python site-packages or dist-packages."""
    return any(part.lower() in {"site-packages", "dist-packages"} for part in path.parts)


def assert_safe_report_output(
    out_path: Path,
    novel_dir: Path,
    *,
    forbidden_paths: tuple[Path, ...] | list[Path] = (),
) -> Path:
    """Block report exports from overwriting canonical novel authority files, SOURCE, history, or locks."""
    resolved = assert_no_junction_escape(out_path, novel_dir)
    nd_real = Path(os.path.realpath(novel_dir))
    rel = resolved.relative_to(nd_real).as_posix()
    protected_names = set(TIER2_FILES) | {
        "ACTIVE_BATCHES.json",
        NOVEL_LOCK_NAME,
        ".novel_commit.lock",
        ".novel.lock",
        "BATCH_STATE.json",
        "RAW0.txt",
        "Reader_CURRENT.txt",
        "SOURCE_CLEAN.txt",
        "QA_LEDGER.jsonl",
        "W3_MANIFEST.json",
        "snapshot_manifest.json",
    }
    if (
        rel.startswith(("SOURCE/", "history/"))
        or "/SOURCE/" in f"/{rel}"
        or "/history/" in f"/{rel}"
        or "/deliveries/" in f"/{rel}"
        or "/w3_chunks/" in f"/{rel}"
        or resolved.name in protected_names
        or resolved.suffix.lower() == ".lock"
    ):
        raise UNTWError(
            EXIT_CONFLICT,
            "FORBIDDEN_OUTPUT_PATH",
            f"Output path cannot overwrite protected canonical, lock, or source path: {rel}",
        )
    for fp in forbidden_paths:
        if resolved == Path(os.path.realpath(fp)):
            raise UNTWError(
                EXIT_CONFLICT,
                "FORBIDDEN_OUTPUT_PATH",
                f"Output path {rel!r} collides with reserved or input path.",
            )
    return resolved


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


def _check_raw_input_windows_segments(raw_str: str) -> None:
    """Reject NUL bytes, Windows UNC/device paths, NTFS ADS colons, '..' traversal, and reserved device names before resolve()."""
    if not isinstance(raw_str, str) or not raw_str.strip() or "\x00" in raw_str:
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", "Empty or NUL-byte input path forbidden.")
    norm = raw_str.replace("/", "\\")
    if norm.startswith("\\\\"):
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Windows UNC or device path forbidden: {raw_str!r}")
    colon_probe = norm[2:] if re.match(r"^[A-Za-z]:(?:$|\\)", norm) else norm
    if ":" in colon_probe:
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Colon or NTFS ADS segment forbidden in path: {raw_str!r}")
    parts = [seg for seg in re.split(r"[\\/]+", raw_str) if seg and seg != "."]
    for idx, seg in enumerate(parts):
        if idx == 0 and re.fullmatch(r"[A-Za-z]:", seg):
            continue
        if seg == "..":
            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Path traversal '..' forbidden in raw input path: {raw_str!r}")
        if seg.rstrip(". ").upper() in vs.WIN_RESERVED_NAMES:
            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Reserved Windows device name {seg!r} forbidden in path: {raw_str!r}")
        stem = seg.split(".", 1)[0].rstrip(" ").upper()
        if stem in vs.WIN_RESERVED_NAMES:
            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Reserved Windows device stem {seg!r} forbidden in path: {raw_str!r}")


def check_input_path(
    raw_path: str | Path,
    workspace: Path,
    *,
    novel_id: str | None = None,
    allowed_root: Path | None = None,
    allowed_roots: tuple[Path, ...] | None = None,
    allow_external: bool = False,
) -> Path:
    """Validate CLI/API path before resolve(): lexical checks, Windows ADS/device guard, junction checks, containment, and cross-novel isolation."""
    raw_str = os.fspath(raw_path)
    _check_raw_input_windows_segments(raw_str)
    ws_real = Path(os.path.realpath(workspace))
    raw_p = Path(raw_str)
    cand = raw_p if raw_p.is_absolute() else (Path.cwd() / raw_p)

    roots_to_try: tuple[Path, ...]
    if allowed_roots is not None:
        roots_to_try = tuple(allowed_roots)
    elif allowed_root is not None:
        roots_to_try = (allowed_root,)
    elif not allow_external:
        roots_to_try = (workspace,)
    else:
        roots_to_try = ()

    resolved: Path | None = None
    if roots_to_try:
        candidates = [cand]
        if not raw_p.is_absolute():
            ws_cand = workspace / raw_p
            if not (cand.exists() or os.path.islink(cand)):
                candidates.append(ws_cand)
                for root in roots_to_try:
                    candidates.append(root / raw_p)
            elif ws_cand.exists() or os.path.islink(ws_cand):
                try:
                    Path(os.path.realpath(cand)).relative_to(ws_real)
                    cand_in_ws = True
                except ValueError:
                    cand_in_ws = False
                if not cand_in_ws:
                    candidates.append(ws_cand)
        for cand_item in candidates:
            for root in roots_to_try:
                try:
                    resolved = assert_no_junction_escape(cand_item, root)
                    break
                except UNTWError:
                    continue
            if resolved is not None:
                break
        if resolved is None:
            raise UNTWError(
                EXIT_CONFLICT,
                "PATH_CONTAINMENT_VIOLATION",
                f"Input path {raw_str!r} escapes allowed root bounds.",
            )
    else:
        if not raw_p.is_absolute():
            cur = Path.cwd()
            for seg in raw_p.parts:
                cur = cur / seg
                if (cur.exists() or os.path.islink(cur)) and is_reparse_or_symlink(cur):
                    raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink or junction forbidden at {cur}")
        if (cand.exists() or os.path.islink(cand)) and is_reparse_or_symlink(cand):
            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink or junction forbidden at {cand}")
        cand_real = Path(os.path.realpath(cand))
        in_ws = False
        try:
            cand_real.relative_to(ws_real)
            in_ws = True
        except ValueError:
            in_ws = cand.is_relative_to(workspace)
        resolved = assert_no_junction_escape(cand, workspace) if in_ws else cand_real

    novels_real = Path(os.path.realpath(ws_real / "novels"))
    try:
        rel_novels = resolved.relative_to(novels_real)
    except ValueError:
        rel_novels = None
    if rel_novels is not None and rel_novels.parts:
        target_novel = rel_novels.parts[0]
        if novel_id is not None and target_novel != novel_id:
            raise UNTWError(
                EXIT_CONFLICT,
                "CROSS_NOVEL_PATH_FORBIDDEN",
                f"Cross-novel access forbidden ({target_novel!r} != {novel_id!r}): {resolved}",
            )
    return resolved


def validate_safe_id(value: str, label: str, *, max_len: int = 64) -> str:
    if not vs.validate_identifier(value, max_len=max_len):
        raise UNTWError(EXIT_CONFLICT, "INVALID_IDENTIFIER", f"Unsafe {label} identifier: {value!r}")
    return value


def validate_preset_slug(value: str, label: str = "preset_slug") -> str:
    if value == "_template":
        return value
    if not isinstance(value, str) or not vs.SAFE_SLUG_RE.fullmatch(value):
        raise UNTWError(EXIT_CONFLICT, "INVALID_PRESET_SLUG", f"Unsafe {label}: {value!r}")
    if value.split(".", 1)[0].upper() in vs.WIN_RESERVED_NAMES:
        raise UNTWError(EXIT_CONFLICT, "INVALID_PRESET_SLUG", f"Reserved Windows name forbidden for {label}: {value!r}")
    return value


def validate_bcp47_tag(value: str, label: str = "language_tag") -> str:
    if value == "_template":
        return value
    if not isinstance(value, str) or not vs.BCP47_TAG_RE.fullmatch(value):
        raise UNTWError(EXIT_CONFLICT, "INVALID_LANGUAGE_TAG", f"Invalid BCP-47 {label}: {value!r}")
    if value.split("-", 1)[0].upper() in vs.WIN_RESERVED_NAMES:
        raise UNTWError(EXIT_CONFLICT, "INVALID_LANGUAGE_TAG", f"Reserved Windows name forbidden for {label}: {value!r}")
    return value


def fold_digits(text: str) -> str:
    """Normalize NFC and fold Unicode decimal digits (Fullwidth, Arabic-Indic, Persian, Devanagari, Thai) to ASCII 0-9."""
    return unicodedata.normalize("NFC", text).translate(_FW_TRANS)


def run_regex_redos_gate(regex_items: list[tuple[str, str]], *, timeout_s: float = 10.0, per_probe_ms: float = 50.0) -> list[str]:
    """Run OS-enforced subprocess Anti-ReDoS gate (-X utf8) on compiled regexes BEFORE corpus execution."""
    errors: list[str] = []
    if not regex_items:
        return errors
    valid_items: list[tuple[str, str]] = []
    for label, pat in regex_items:
        try:
            re.compile(pat)
        except re.error as exc:
            errors.append(f"REGEX_COMPILE_FAIL [{label}]: {exc}")
            continue
        valid_items.append((label, pat))
    if not valid_items:
        return errors
    worker = (
        "import json, re, sys, time\n"
        "sys.stdin.reconfigure(encoding='utf-8')\n"
        "sys.stdout.reconfigure(encoding='utf-8')\n"
        "payload = json.loads(sys.stdin.read())\n"
        "probes = payload['probes']\n"
        "limit_ms = float(payload['limit_ms'])\n"
        "slow = []\n"
        "for label, pat in payload['patterns']:\n"
        "    rx = re.compile(pat)\n"
        "    for idx, pr in enumerate(probes):\n"
        "        t0 = time.perf_counter()\n"
        "        rx.search(pr)\n"
        "        dt = (time.perf_counter() - t0) * 1000.0\n"
        "        if dt > limit_ms:\n"
        "            slow.append(f'REDOS_SLOW [{label}] probe#{idx} took {dt:.1f}ms')\n"
        "print(json.dumps(slow, ensure_ascii=False))\n"
    )
    payload = json.dumps({"probes": list(REDOS_STRESS_PROBES), "patterns": valid_items, "limit_ms": per_probe_ms}, ensure_ascii=False)
    try:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-c", worker],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        errors.append(f"REDOS_HARD_TIMEOUT: batch regex stress suite exceeded {timeout_s:.1f}s OS timeout")
        return errors
    if proc.returncode != 0:
        errors.append(f"REDOS_WORKER_FAIL: {(proc.stderr or '').strip()}")
        return errors
    try:
        slow_list = json.loads(proc.stdout or "[]")
    except Exception as exc:
        errors.append(f"REDOS_OUTPUT_PARSE_FAIL: {exc}")
        return errors
    errors.extend(str(m) for m in slow_list)
    return errors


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


def build_zip_bytes(entries: list[tuple[str, bytes]]) -> tuple[bytes, str]:
    """Build a compressed ZIP payload in memory, verify CRC via testzip(), and return (bytes, sha256)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arcname, payload in entries:
            zf.writestr(arcname, payload)
    data = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        if zf.testzip() is not None:
            raise UNTWError(EXIT_IO, "ZIP_CRC_FAIL", "ZIP CRC verification failed.")
    return data, sha256_bytes(data)


def write_zip_atomic(
    zpath: Path,
    entries: list[tuple[str, bytes]],
    *,
    allowed_root: Path | None = None,
) -> str:
    """Create a ZIP archive safely via O_EXCL temp file, CRC testzip(), and atomic_replace."""
    if allowed_root is not None:
        zpath = assert_no_junction_escape(zpath, allowed_root)
    if (zpath.exists() or os.path.islink(zpath)) and is_reparse_or_symlink(zpath):
        raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Cannot overwrite symlink/junction ZIP: {zpath}")
    if zpath.is_dir():
        raise UNTWError(EXIT_CONFLICT, "ZIP_ALIAS_COLLISION", f"ZIP target path is an existing directory: {zpath}")
    data, expected_sha = build_zip_bytes(entries)
    zpath.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{zpath.name}.", suffix=".tmp", dir=str(zpath.parent))
    tmp_p = Path(tmp_name)
    try:
        try:
            fh = os.fdopen(fd, "wb")
        except BaseException:
            os.close(fd)
            raise
        with fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        if is_reparse_or_symlink(tmp_p):
            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Temp ZIP is a symlink/junction: {tmp_p}")
        with zipfile.ZipFile(tmp_p, "r") as zf:
            if zf.testzip() is not None:
                raise UNTWError(EXIT_IO, "ZIP_CRC_FAIL", f"ZIP CRC verification failed for {zpath.name}.")
        atomic_replace(tmp_p, zpath)
    except Exception:
        with contextlib.suppress(OSError):
            if tmp_p.exists() or os.path.islink(tmp_p):
                tmp_p.unlink()
        raise
    actual_sha = sha256_file(zpath)
    if actual_sha != expected_sha:
        raise UNTWError(EXIT_IO, "SHA_READBACK_MISMATCH", f"Readback SHA mismatch for {zpath}")
    return actual_sha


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
                raw_deletes = intent.get("deletes") or []
                if not isinstance(raw_deletes, list):
                    raise UNTWError(EXIT_CONFLICT, "WAL_CORRUPT_INTENT", f"Invalid deletes[] in WAL intent {intent_file.name}.")
                for drel in raw_deletes:
                    if not isinstance(drel, str) or not drel:
                        raise UNTWError(EXIT_CONFLICT, "WAL_CORRUPT_INTENT", f"Invalid delete entry in WAL intent {intent_file.name}.")
                    del_p = assert_no_junction_escape(novel_dir / drel, novel_dir)
                    if del_p.exists() or os.path.islink(del_p):
                        if is_reparse_or_symlink(del_p) or not del_p.is_file():
                            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"WAL delete target is not a regular file: {del_p}")
                        del_p.unlink()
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
    deletes: list[Path] | None = None,
) -> dict[str, Any]:
    """Execute a multi-target WAL atomic transaction (caller MUST already hold .novel.lock).

    Order (P0-2):
    1. Lexical containment + regular-file verification on every target & delete.
    2. Write before_*.bin and after_*.bin to .intent_stage_<op_id>/.
    3. Atomically write intent_<op_id>.json (status="COMMITTED") — WAL commit point.
    4. Sequentially atomic-replace targets (honoring UNTW_TEST_CRASH_AFTER_TARGET_INDEX for tests).
    5. Remove validated post-commit delete targets.
    6. Remove intent_<op_id>.json and .intent_stage_<op_id>/.
    """
    intent_dir = assert_no_junction_escape(intent_dir, novel_dir)
    intent_dir.mkdir(parents=True, exist_ok=True)
    op_id = f"{op_name}_{uuid.uuid4().hex[:12]}"
    stage_dir = assert_no_junction_escape(intent_dir / f".intent_stage_{op_id}", novel_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    intent_path = assert_no_junction_escape(intent_dir / f"intent_{op_id}.json", novel_dir)

    novel_real = Path(os.path.realpath(novel_dir))
    target_records: list[dict[str, Any]] = []
    staged_writes: list[tuple[Path, bytes, str]] = []
    staged_deletes: list[Path] = []
    delete_rels: list[str] = []

    try:
        write_resolved: set[Path] = set()
        for idx, (raw_dest, new_bytes) in enumerate(writes):
            dest = assert_no_junction_escape(raw_dest, novel_dir)
            if dest.exists() and (is_reparse_or_symlink(dest) or not dest.is_file()):
                raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Target is not regular file: {dest}")
            rel = dest.relative_to(novel_real).as_posix()
            write_resolved.add(dest.resolve())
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

        seen_del_resolved: set[Path] = set()
        for raw_del in deletes or []:
            del_p = assert_no_junction_escape(raw_del, novel_dir)
            del_res = del_p.resolve()
            if del_res in write_resolved or del_res in seen_del_resolved:
                continue
            if not (del_p.exists() or os.path.islink(del_p)):
                continue
            if is_reparse_or_symlink(del_p) or not del_p.is_file():
                raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"WAL delete target is not regular file: {del_p}")
            seen_del_resolved.add(del_res)
            delete_rels.append(del_p.relative_to(novel_real).as_posix())
            staged_deletes.append(del_p)

        created_rels = [
            assert_no_junction_escape(d, novel_dir).relative_to(novel_real).as_posix()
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
            "deletes": delete_rels,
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

        for del_p in staged_deletes:
            if del_p.is_file() and not is_reparse_or_symlink(del_p):
                del_p.unlink()

        if intent_path.exists():
            intent_path.unlink()
            _fsync_dir(intent_path.parent)
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        return {"op_id": op_id, "targets": target_records, "deletes": delete_rels}
    except SystemExit:
        raise
    except Exception:
        # Before commit point, clean up stage dir if intent was never committed
        if not intent_path.exists() and stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise


def assert_release_ready_binding(
    novel_dir: Path,
    bstate: dict[str, Any],
    live_rdr_sha: str,
    *,
    caller: str,
) -> None:
    """Fail-closed Gate A51 + live authority + unconditional live Reader SHA parity check."""
    if bstate.get("lifecycle_flags", {}).get("release_ready") is not True:
        raise UNTWError(EXIT_GATE_BLOCKED, "A51_NOT_PASSED", f"Pass integrity.py check-a51 before {caller}.")
    live_ver = get_live_authority_version(novel_dir)
    if int(bstate.get("authority_version", 0)) != live_ver or int(bstate.get("last_diffed_authority_version", 0)) != live_ver:
        raise UNTWError(
            EXIT_GATE_BLOCKED,
            "AUTHORITY_DIFF_STALE",
            f"Authority version drifted since check-a51 (live={live_ver}); run diff-master and check-a51 before {caller}.",
        )
    pinned_rdr = bstate.get("reader_current_sha")
    if not isinstance(pinned_rdr, str) or not pinned_rdr or pinned_rdr != live_rdr_sha:
        raise UNTWError(
            EXIT_CONFLICT,
            "UNSYNCED_MANUAL_EDIT",
            "Reader_CURRENT.txt SHA missing or differs from BATCH_STATE.json; run 'guarded_patch.py sync-manual-edit' (/save-edits) and check-a51 first.",
        )


def has_any_active_batches_workspace(workspace: Path) -> bool:
    """Return True if ANY non-template novel under workspace/novels/ currently has an active batch."""
    novels_root = workspace / "novels"
    if not novels_root.is_dir() or is_reparse_or_symlink(novels_root):
        return False
    for child in sorted(novels_root.iterdir()):
        if child.name in {"_template"} or child.name.startswith(".") or is_reparse_or_symlink(child) or not child.is_dir():
            continue
        ab_p = child / "ACTIVE_BATCHES.json"
        if not ab_p.is_file() or is_reparse_or_symlink(ab_p):
            continue
        try:
            ab = vs.strict_json_loads(read_utf8_strict(ab_p))
            if isinstance(ab, dict) and any(
                isinstance(x, dict) and x.get("status", "in_progress") == "in_progress"
                for x in (ab.get("active_batches") or [])
            ):
                return True
        except Exception:
            # Conservative: unreadable ACTIVE_BATCHES.json treated as busy so reminder never interrupts recovery.
            return True
    return False


def check_offline_update_reminder(
    workspace: Path,
    *,
    seed_only: bool = False,
    today_iso: str | None = None,
    mark_checked: bool = False,
) -> dict[str, Any]:
    """Zero-network, workspace-locked offline update reminder stored in user_config/USER_PREFERENCES.json.

    Under `user_config/.user_prefs.lock`, exactly one concurrent session across all novels can win
    and receive `should_remind=True` per interval because `last_update_reminder_at` is atomically
    stamped BEFORE returning.
    """
    from datetime import date as _date, datetime as _datetime, timezone as _timezone

    if today_iso is not None:
        today_d = _date.fromisoformat(today_iso)
    else:
        today_d = _datetime.now(_timezone.utc).date()
    today_s = today_d.isoformat()

    uc_dir = workspace / "user_config"
    uc_dir.mkdir(parents=True, exist_ok=True)
    lock_p = assert_no_junction_escape(uc_dir / ".user_prefs.lock", workspace)
    pfile = assert_no_junction_escape(uc_dir / "USER_PREFERENCES.json", workspace)

    try:
        with _os_lock.acquire_stable_lock(lock_p, op="update_reminder"):
            if pfile.is_file():
                prefs = load_json_validated(pfile, "USER_PREFERENCES", apply_defaults=True)
            else:
                prefs = vs.apply_legacy_defaults("USER_PREFERENCES", {"schema_version": 1})
            enabled = bool(prefs.get("update_reminder_enabled", True))
            interval_days = int(prefs.get("update_reminder_interval_days", 21))
            last_raw = prefs.get("last_update_reminder_at")

            if mark_checked:
                prefs["last_update_reminder_at"] = today_s
                atomic_write_json(pfile, prefs, allowed_root=workspace)
                return {
                    "should_remind": False,
                    "reason": "marked_checked",
                    "last_update_reminder_at": today_s,
                    "interval_days": interval_days,
                    "network_calls": 0,
                }

            if not last_raw:
                prefs["last_update_reminder_at"] = today_s
                atomic_write_json(pfile, prefs, allowed_root=workspace)
                return {
                    "should_remind": False,
                    "reason": "seeded_first_run",
                    "last_update_reminder_at": today_s,
                    "interval_days": interval_days,
                    "network_calls": 0,
                }

            if seed_only:
                return {
                    "should_remind": False,
                    "reason": "seed_only",
                    "last_update_reminder_at": last_raw,
                    "interval_days": interval_days,
                    "network_calls": 0,
                }

            if not enabled:
                return {
                    "should_remind": False,
                    "reason": "disabled",
                    "last_update_reminder_at": last_raw,
                    "interval_days": interval_days,
                    "network_calls": 0,
                }

            try:
                last_d = _date.fromisoformat(str(last_raw))
            except ValueError:
                prefs["last_update_reminder_at"] = today_s
                atomic_write_json(pfile, prefs, allowed_root=workspace)
                return {
                    "should_remind": False,
                    "reason": "reset_invalid_date",
                    "last_update_reminder_at": today_s,
                    "interval_days": interval_days,
                    "network_calls": 0,
                }

            elapsed = (today_d - last_d).days
            if elapsed < interval_days:
                return {
                    "should_remind": False,
                    "reason": "interval_not_elapsed",
                    "elapsed_days": elapsed,
                    "interval_days": interval_days,
                    "last_update_reminder_at": last_raw,
                    "network_calls": 0,
                }

            if has_any_active_batches_workspace(workspace):
                return {
                    "should_remind": False,
                    "reason": "active_batch_in_progress",
                    "elapsed_days": elapsed,
                    "interval_days": interval_days,
                    "last_update_reminder_at": last_raw,
                    "network_calls": 0,
                }

            prefs["last_update_reminder_at"] = today_s
            atomic_write_json(pfile, prefs, allowed_root=workspace)
            lang = str(prefs.get("language", "en")).split("-", 1)[0].lower()
            if lang == "vi":
                msg = (
                    f"Gợi ý nhỏ: Đã {elapsed} ngày kể từ lần kiểm tra bản mới gần nhất. "
                    "Khi rảnh (không có đợt dịch đang dở), bạn có thể gõ `/upgrade` ở một khung chat mới để AI tự kiểm tra và cập nhật "
                    "(hoặc nhắn nếu muốn tắt lời nhắc này)."
                )
            else:
                msg = (
                    f"Quick tip: It has been {elapsed} days since your last version check. "
                    "When no batch is active, run `/upgrade` in a fresh chat to check for updates "
                    "(or ask me to turn this reminder off)."
                )
            return {
                "should_remind": True,
                "reason": "due",
                "elapsed_days": elapsed,
                "interval_days": interval_days,
                "last_update_reminder_at": today_s,
                "message": msg,
                "network_calls": 0,
            }
    except _os_lock.LockBusyError:
        return {"should_remind": False, "reason": "lock_busy", "network_calls": 0}


def get_os_lock_dir(workspace: Path) -> Path:
    """Return an OS-local lock directory outside Google Drive / synced workspace trees."""
    import tempfile

    env_dir = os.environ.get("UNTW_LOCK_DIR", "").strip()
    if env_dir:
        ldir = Path(env_dir)
    else:
        ws_norm = os.path.normcase(os.path.realpath(workspace))
        ws_hash = hashlib.sha256(ws_norm.encode("utf-8")).hexdigest()[:12]
        ldir = Path(tempfile.gettempdir()) / f"untw_locks_{ws_hash}"
    ldir.mkdir(parents=True, exist_ok=True)
    return ldir


def get_novel_lock_path(novel_dir: Path) -> Path:
    """Return OS-local lock file path for a novel workspace (WAL history/intents/ remains inside novel_dir)."""
    ws_root = novel_dir.parent.parent if novel_dir.parent.name == "novels" else novel_dir.parent
    ldir = get_os_lock_dir(ws_root)
    nd_hash = hashlib.sha256(os.path.normcase(os.path.realpath(novel_dir)).encode("utf-8")).hexdigest()[:12]
    return ldir / f"novel_{novel_dir.name}_{nd_hash}.lock"


def get_system_lock_path(workspace: Path) -> Path:
    """Return OS-local lock file path for Tier-3 system operations."""
    return get_os_lock_dir(workspace) / "system.lock"


def get_active_helpers_path(workspace: Path) -> Path:
    """Return OS-local active helper lease registry path."""
    return get_os_lock_dir(workspace) / "active_helpers.json"


@contextlib.contextmanager
def novel_commit_lock(novel_dir: Path, *, op: str = "novel_op", recover: bool = True) -> Iterator[list[str]]:
    """Acquire stable OS-local novel lock and optionally recover any pending WAL intents first."""
    lock_path = get_novel_lock_path(novel_dir)
    try:
        with _os_lock.acquire_stable_lock(lock_path, op=op):
            recovered = recover_pending_intents(novel_dir) if recover else []
            yield recovered
    except _os_lock.LockBusyError as exc:
        raise UNTWError(EXIT_LOCK_BUSY, "LOCK_BUSY", str(exc)) from exc


@contextlib.contextmanager
def helper_lease(workspace: Path, *, op: str = "helper", role: str = "helper") -> Iterator[None]:
    """Register active helper PID+start-time lease under OS-local system lock (P0-3)."""
    sys_dir = workspace / "core" / "shared" / "system_patches"
    if not sys_dir.is_dir():
        yield
        return
    lock_dir = get_os_lock_dir(workspace)
    lock_path = get_system_lock_path(workspace)
    journal_path = sys_dir / "pending" / TIER3_SWAP_JOURNAL_NAME
    leases_path = get_active_helpers_path(workspace)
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
            atomic_write_json(leases_path, leases, allowed_root=lock_dir)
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
                        atomic_write_json(leases_path, remaining, allowed_root=lock_dir)


def reap_dead_helper_leases(workspace: Path) -> list[dict[str, Any]]:
    """Return currently alive helper leases (reaping verified dead PIDs; fail-closed on EPERM or corrupt registry)."""
    lock_dir = get_os_lock_dir(workspace)
    leases_path = get_active_helpers_path(workspace)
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
        atomic_write_json(leases_path, alive, allowed_root=lock_dir)
    return alive


# ---------------------------------------------------------------------------
# Universal Range & Raw-Byte Chapter Span Parsing
# ---------------------------------------------------------------------------

def parse_roman_numeral(token: str) -> int | None:
    s = token.strip().upper()
    if not s or not re.fullmatch(r"[IVXLCDM]+", s):
        return None
    total = 0
    prev = 0
    for ch in reversed(s):
        val = _ROMAN_VAL[ch]
        total += -val if val < prev else val
        prev = val
    return total if 1 <= total <= 3999 else None


def parse_chinese_numeral(token: str, *, colloquial_shorthand: bool = False) -> int | None:
    """Convert Arabic digits or Chinese numerals to int.

    Keep ``colloquial_shorthand=False`` (default) for chapter headings (三百五 -> 305).
    Pass ``colloquial_shorthand=True`` for story prose counts (三百五 -> 350, 两千五 -> 2500,
    一万五 -> 15000, 一万二千五 -> 12500; explicit zero 三百零五 -> 305 in both modes).
    """
    s = fold_digits(token.strip())
    if not s:
        return None
    if s.isdigit():
        return int(s)
    # Pure digit-by-digit strings without units (e.g. 一零一 -> 101, 二三四 -> 234, 一〇〇一 -> 1001, 二〇二 -> 202)
    if all(ch in _CN_DIGITS for ch in s):
        if len(s) == 1:
            val = _CN_DIGITS[s]
            return val if val > 0 else None
        val = int("".join(str(_CN_DIGITS[ch]) for ch in s))
        return val if val > 0 else None
    # Omitted 百 before tens (e.g. 一九十九 -> 199, 二三十五 -> 235)
    if re.fullmatch(r"[一二三四五六七八九两兩][一二三四五六七八九]十[一二三四五六七八九]?", s):
        d1 = _CN_DIGITS[s[0]]
        d2 = _CN_DIGITS[s[1]]
        d3 = _CN_DIGITS[s[3]] if len(s) == 4 else 0
        return d1 * 100 + d2 * 10 + d3
    total = 0
    section = 0
    current = 0
    last_unit: int | None = None
    has_any = False
    for ch in s:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
            if current == 0:
                last_unit = None
            has_any = True
        elif ch in _CN_UNITS:
            has_any = True
            unit = _CN_UNITS[ch]
            if unit == 10000:
                section = (section + current) if (section + current) else 1
                total += section * 10000
                section = 0
                current = 0
            else:
                if current == 0 and unit == 10:
                    current = 1
                section += current * unit
                current = 0
            last_unit = unit
        else:
            return None
    if not has_any:
        return None
    if (
        colloquial_shorthand
        and current > 0
        and last_unit is not None
        and last_unit >= 100
        and len(s) >= 2
        and s[-1] in _CN_DIGITS
        and s[-2] in _CN_UNITS
    ):
        current *= last_unit // 10
    val = total + section + current
    return val if val > 0 else None


def is_hygiene_candidate_line(
    line: str,
    dialogue_openers: tuple[str, ...] | list[str],
    *,
    max_chars: int = MAX_HYGIENE_LINE_CHARS,
    position_zone: str = "boundary",
    has_metadata_context: bool = False,
) -> bool:
    """Positional/metadata + line-length confirmation guard for auto-hygiene stripping."""
    stripped = line.strip()
    if not stripped or len(stripped) > max_chars:
        return False
    if position_zone != "boundary" and not has_metadata_context:
        return False
    return not any(stripped.startswith(op) for op in dialogue_openers)


def get_dialogue_openers(profile: dict[str, Any] | None) -> tuple[str, ...]:
    default_openers = ("“", "「", "『", '"', "«", "„")
    if not isinstance(profile, dict):
        return default_openers
    eff = profile.get("effective_config")
    if isinstance(eff, dict):
        hp = eff.get("hygiene_patterns")
        if isinstance(hp, dict) and hp.get("dialogue_quote_openers"):
            return tuple(str(x) for x in hp["dialogue_quote_openers"] if x)
    return default_openers


def parse_range_expr(expr: str) -> tuple[int, int]:
    cleaned = fold_digits(expr.strip())
    # Match single number or start-end / start_end
    m = re.match(r"^(?:[Cc]|(?:chương|chuong|chapter|ch\.?)\s*)?(\d+)(?:\s*[-_~]\s*(?:[Cc]|(?:chương|chuong|chapter|ch\.?)\s*)?(\d+))?$", cleaned, re.IGNORECASE)
    if not m:
        raise UNTWError(EXIT_USAGE, "INVALID_RANGE", f"Invalid chapter range expression: {expr!r}")
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else start
    if start < 1 or end < start or (end - start + 1) > MAX_BATCH_CHAPTER_SPAN:
        raise UNTWError(EXIT_USAGE, "INVALID_RANGE", f"Chapter range out of bounds: {start}..{end}")
    return start, end


def parse_chapter_selection(expr: str) -> list[int]:
    """Parse discrete/mixed chapter selection (e.g. '102,107,144' or '102,105-107') into sorted unique ints."""
    raw = fold_digits((expr or "").strip())
    if not raw:
        raise UNTWError(EXIT_USAGE, "INVALID_CHAPTER_SELECTION", "Empty chapter selection.")
    chapters: set[int] = set()
    for part in raw.split(","):
        tok = part.strip()
        if not tok:
            raise UNTWError(EXIT_USAGE, "INVALID_CHAPTER_SELECTION", f"Empty token in chapter selection: {expr!r}")
        s_ch, e_ch = parse_range_expr(tok)
        for ch in range(s_ch, e_ch + 1):
            chapters.add(ch)
            if len(chapters) > MAX_BATCH_CHAPTER_SPAN:
                raise UNTWError(EXIT_USAGE, "INVALID_CHAPTER_SELECTION", f"Chapter selection exceeds {MAX_BATCH_CHAPTER_SPAN} chapters.")
    if not chapters:
        raise UNTWError(EXIT_USAGE, "INVALID_CHAPTER_SELECTION", f"No chapters parsed from {expr!r}")
    return sorted(chapters)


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
    start_line: int = 1


_UNI_DIGITS = r"0-9\uff10-\uff19\u0660-\u0669\u06f0-\u06f9\u0966-\u096f\u0e50-\u0e59"

UNIVERSAL_TARGET_HEADING_REGEX = (
    r"^(?:\*{0,3}\s*)?(?:Chapter|Ch\.|Ch\u01b0\u01a1ng|Chuong|H\u1ed3i|Hoi|Chapitre|Cap\u00edtulo|Capitulo|Kapitel|\u0413\u043b\u0430\u0432\u0430|Bab|B\u00f6l\u00fcm|Bolum|Capitolo|\u0e15\u0e2d\u0e19\u0e17\u0e35\u0e48|\u0e1a\u0e17\u0e17\u0e35\u0e48|\u0627\u0644\u0641\u0635\u0644|\u0905\u0927\u094d\u092f\u093e\u092f)\s*["
    + _UNI_DIGITS
    + r"]+(?:\.[0-9]+)?(?:\s*$|\s*[:\uff1a.\-\u2014\u2013|\u3000\s].*$)"
    r"|^(?:Chapter|Act|Part)\s+(?:[IVXLCDM]+|One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten)(?:\s*$|\s*[:.\-\u2014\u2013\s].*$)"
    r"|^\u7b2c["
    + _UNI_DIGITS
    + r"\u4e00\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07\u4e24\u5169\u96f6\u3007]+[\u7ae0\u8bdd\u8a71\u56de\u8282\u7bc0\u5377\u96c6\u5e55\u90e8\u7de8](?:\s*$|\s*[:\uff1a.\-\u2014\u2013\u3000\s].*$)"
    r"|^(?:\uc81c\s*)?["
    + _UNI_DIGITS
    + r"]+\s*[\ud654\uc7a5\u8a71](?:\s*$|\s*[:\uff1a.\-\u2014\u2013\u3000\s].*$)"
)


def get_target_heading_regex(profile: dict[str, Any]) -> str:
    """Return heading regex matching translated target-language chapters (preset first, then universal + source)."""
    parts: list[str] = []
    eff = profile.get("effective_config")
    if isinstance(eff, dict):
        tgt_re = str(eff.get("target_heading_regex") or "").strip()
        if tgt_re:
            parts.append(f"(?:{tgt_re})")
    parts.append(f"(?:{UNIVERSAL_TARGET_HEADING_REGEX})")
    src_re = str(profile.get("chapter_heading_regex", "")).strip()
    if src_re:
        parts.append(f"(?:{src_re})")
    return "|".join(parts)


def get_target_number_regex(profile: dict[str, Any] | None) -> str | None:
    if not isinstance(profile, dict):
        return None
    eff = profile.get("effective_config")
    if isinstance(eff, dict):
        num_re = str(eff.get("target_number_regex") or "").strip()
        if num_re:
            return num_re
    return None


def parse_heading_metadata(
    line: str,
    *,
    heading_rx: re.Pattern[str] | None = None,
    number_rx: re.Pattern[str] | None = None,
) -> dict[str, Any] | None:
    """Structured chapter heading classifier supporting folded digits, Roman, English words, CJK, sub-chapters, and specials."""
    stripped = line.strip()
    if not stripped:
        return None
    if heading_rx is not None and not heading_rx.match(stripped):
        return None
    folded = fold_digits(stripped)

    # 1. Decimal sub-chapter across all supported heading prefixes (e.g., Chương 98.5, Chapter 12.5, 第98.5章, 제98.5화, 98.5)
    _sub_clean = re.sub(r"^\*{1,3}\s*", "", folded)
    m_sub = re.match(
        r"^(?:(?:Interlude|Side\s+Story|Chapter|Ch\.|Chương|Chuong|Hồi|Hoi|Chapitre|Capítulo|Capitulo|Kapitel|Глава|Bab|Bölüm|Bolum|Capitolo|ตอนที่|บทที่|الفصل|अध्याय|Part|Act)\s*([0-9]+)\s*\.([0-9]+)"
        r"|제\s*([0-9]+)\s*\.([0-9]+)\s*(?:화|장|편)?"
        r"|第\s*([0-9]+)\s*\.([0-9]+)\s*[章话話回节節卷集幕部編]"
        r"|([0-9]+)\s*\.([0-9]+)\s*(?:화|장|話)?)(?=$|[:：.\-—–|\u3000\s])",
        _sub_clean,
        re.IGNORECASE,
    )
    if m_sub:
        maj = m_sub.group(1) or m_sub.group(3) or m_sub.group(5) or m_sub.group(7)
        sub = m_sub.group(2) or m_sub.group(4) or m_sub.group(6) or m_sub.group(8)
        return {"kind": "subchapter", "major_num": int(maj), "sub_part": sub}

    # 2. Special sections: ONLY numbered-special keywords may extract an immediately following number;
    #    unnumbered specials ALWAYS return major_num=None even if their subtitle contains digits.
    if _SPECIAL_HEADING_PREFIX_RE.match(folded) or _CJK_SPECIAL_PREFIX_RE.match(folded):
        m_num_sp = re.match(
            r"^(?:番外|외전|특별편|인터루드|Side\s+Story)[ \t]*(?:([0-9]+)|([一二三四五六七八九十百千两兩零〇]+))(?=$|[:：.\-—– \t])",
            folded,
            re.IGNORECASE,
        )
        if m_num_sp:
            if m_num_sp.group(1):
                return {"kind": "special", "major_num": int(m_num_sp.group(1)), "sub_part": None}
            return {"kind": "special", "major_num": parse_chinese_numeral(m_num_sp.group(2)), "sub_part": None}
        return {"kind": "special", "major_num": None, "sub_part": None}

    # 3. Target-supplied chapter_number_regex (highest priority when provided)
    if number_rx is not None:
        m = number_rx.search(stripped)
        if m:
            g = next((x for x in m.groups() if x is not None), "")
            if g:
                fg = fold_digits(g)
                if fg.isdigit():
                    return {"kind": "numbered", "major_num": int(fg), "sub_part": None}
                cn_v = parse_chinese_numeral(fg)
                if cn_v is not None:
                    return {"kind": "numbered", "major_num": cn_v, "sub_part": None}

    # 4. General source/target heading extractors: CJK -> 16-lang prefix -> English word -> Roman -> fallback digits
    m_cjk = re.match(r"^第([0-9一二三四五六七八九十百千万萬两兩零〇]+)[章话話回节節卷集幕部編]", folded)
    if m_cjk:
        val = parse_chinese_numeral(m_cjk.group(1))
        return {"kind": "numbered", "major_num": val, "sub_part": None}

    m_multi = re.search(
        r"(?:Chapter|Chương|Chuong|Ch\.|Hồi|Hoi|Chapitre|Capítulo|Capitulo|Kapitel|Глава|Bab|Bölüm|Bolum|Capitolo|ตอนที่|บทที่|الفصل|अध्याय|제|第)\s*([0-9]+)"
        r"|^([0-9]+)\s*(?:화|장|話)",
        folded,
        re.IGNORECASE,
    )
    if m_multi:
        raw_num = m_multi.group(1) or m_multi.group(2)
        return {"kind": "numbered", "major_num": int(raw_num), "sub_part": None}

    m_en_word = re.match(r"^Chapter\s+(One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten)(?=$|[:.\-—–])", folded)
    if m_en_word:
        return {"kind": "numbered", "major_num": _EN_WORD_NUMS[m_en_word.group(1).lower()], "sub_part": None}

    m_rom = re.match(
        r"^(?:Chapter|Chapitre|Cap[ií]tulo|Kapitel|Capitolo|Глава|Часть|Act|Part)\s+([IVXLCDM]+)(?=$|[:.\-—–\s])",
        folded,
    )
    if m_rom:
        val = parse_roman_numeral(m_rom.group(1))
        if val is not None:
            return {"kind": "numbered", "major_num": val, "sub_part": None}

    m_dec = re.search(r"([0-9]+)", folded)
    if m_dec:
        return {"kind": "numbered", "major_num": int(m_dec.group(1)), "sub_part": None}

    return {"kind": "special", "major_num": None, "sub_part": None}


def extract_chapter_number(
    heading_line: str,
    fallback_idx: int,
    *,
    target_number_regex: str | None = None,
) -> int:
    num_rx = re.compile(target_number_regex, re.IGNORECASE) if target_number_regex else None
    meta = parse_heading_metadata(heading_line, number_rx=num_rx)
    if meta is not None and isinstance(meta.get("major_num"), int):
        return int(meta["major_num"])
    return fallback_idx


def detect_decimal_subchapter_headings(text: str) -> list[dict[str, Any]]:
    """Detect decimal sub-chapter headings (e.g. 'Chương 98.5', '第98.5章') without truncating to integer chapter."""
    hits: list[dict[str, Any]] = []
    for idx, line in enumerate(text.splitlines(), 1):
        s = line.lstrip("\ufeff").strip()
        if not s:
            continue
        meta = parse_heading_metadata(s)
        if meta is not None and meta.get("kind") == "subchapter":
            hits.append(
                {
                    "line": idx,
                    "heading": s,
                    "major_num": meta["major_num"],
                    "sub_part": meta["sub_part"],
                }
            )
    return hits


def parse_chapters_from_bytes(
    raw_bytes: bytes,
    heading_regex: str,
    *,
    false_heading_guards: list[dict[str, str]] | None = None,
    dialogue_openers: tuple[str, ...] = ("“", "「", "『", '"'),
    encoding: str = "utf-8",
    target_number_regex: str | None = None,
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

    # Split preserving exact raw byte offsets per line (code-unit aligned for UTF-16/UTF-32!)
    enc_norm = encoding.strip().lower().replace("_", "-")
    dec_enc = encoding
    raw_lines: list[bytes] = []
    if enc_norm.startswith(("utf-16", "utf16", "utf-32", "utf32")):
        stride = 4 if "32" in enc_norm else 2
        be = enc_norm.endswith("-be")
        if not (enc_norm.endswith("-le") or enc_norm.endswith("-be")):
            if stride == 2 and raw_bytes.startswith(b"\xfe\xff"):
                be = True
            elif stride == 4 and raw_bytes.startswith(b"\x00\x00\xfe\xff"):
                be = True
        dec_enc = f"utf-{8 * stride}-{'be' if be else 'le'}"
        lf_unit = "\n".encode(dec_enc)
        line_start = 0
        pos_b = 0
        n_b = len(raw_bytes)
        while pos_b + stride <= n_b:
            if raw_bytes[pos_b : pos_b + stride] == lf_unit:
                raw_lines.append(raw_bytes[line_start : pos_b + stride])
                line_start = pos_b + stride
            pos_b += stride
        if line_start < n_b:
            raw_lines.append(raw_bytes[line_start:])
    else:
        raw_lines = raw_bytes.splitlines(keepends=True)

    headings: list[tuple[int, int, str]] = []  # (byte_offset, line_idx, decoded_line_stripped)
    offset = 0
    for idx, rline in enumerate(raw_lines):
        line_dec = rline.decode(dec_enc, errors="strict")
        line_str = line_dec.rstrip("\r\n")
        stripped = line_str.lstrip("\ufeff").strip()
        if stripped and not any(stripped.startswith(op) for op in dialogue_openers):
            if heading_re.match(stripped) and not any(gr.search(stripped) for gr in guard_res):
                h_meta = parse_heading_metadata(stripped)
                if h_meta is not None and h_meta.get("kind") == "subchapter":
                    offset += len(rline)
                    continue
                headings.append((offset, idx, stripped))
        offset += len(rline)

    spans: list[ChapterSpan] = []
    for h_idx, (start_b, _line_idx, heading_str) in enumerate(headings):
        end_b = headings[h_idx + 1][0] if h_idx + 1 < len(headings) else len(raw_bytes)
        slice_bytes = raw_bytes[start_b:end_b]
        norm = slice_bytes.decode(dec_enc, errors="strict").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        norm_lines = norm.splitlines()
        body_nonempty = sum(1 for ln in norm_lines[1:] if ln.strip())
        ch_num = extract_chapter_number(heading_str, h_idx + 1, target_number_regex=target_number_regex)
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
                start_line=_line_idx + 1,
            )
        )
    return spans


def verify_republish_receipt_shared(
    workspace: Path,
    novel_dir: Path,
    novel_id: str,
    edition_id: str,
    batch_id: str,
    receipt_path_str: str,
) -> tuple[dict[str, Any], dict[int, str], Path, str]:
    """Shared strict verifier for --ceo-republish-receipt used by BOTH mark-posted AND export w5-export."""
    rpath = check_input_path(receipt_path_str, workspace, novel_id=novel_id, allowed_root=novel_dir)
    try:
        doc = vs.strict_json_loads(read_utf8_strict(rpath))
    except Exception as exc:
        raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Invalid JSON in republish receipt: {exc}") from exc
    if not isinstance(doc, dict):
        raise UNTWError(EXIT_CONFLICT, "INVALID_REPUBLISH_RECEIPT", "Republish receipt must be a JSON object.")
    has_app = "approved" in doc
    has_ceo = "ceo_approved" in doc
    if (has_app and doc.get("approved") is not True) or (has_ceo and doc.get("ceo_approved") is not True) or not (has_app or has_ceo):
        raise UNTWError(EXIT_CONFLICT, "INVALID_REPUBLISH_RECEIPT", "Republish receipt requires approved=true (or ceo_approved=true).")
    if str(doc.get("novel_id", "")).casefold() != novel_id.casefold():
        raise UNTWError(EXIT_CONFLICT, "INVALID_REPUBLISH_RECEIPT", "Republish receipt novel_id mismatch.")
    if str(doc.get("edition_id", "")).casefold() != edition_id.casefold():
        raise UNTWError(EXIT_CONFLICT, "INVALID_REPUBLISH_RECEIPT", "Republish receipt edition_id mismatch.")
    if doc.get("batch_id") != batch_id:
        raise UNTWError(EXIT_CONFLICT, "INVALID_REPUBLISH_RECEIPT", "Republish receipt batch_id mismatch.")

    chs = doc.get("chapters")
    chapter_map: dict[int, str] = {}
    if isinstance(chs, dict) and chs:
        for k, v in chs.items():
            if not str(k).isdigit() or int(k) < 1:
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Invalid chapter key in republish receipt: {k!r}")
            ch_num = int(k)
            if isinstance(v, dict):
                item_ed = v.get("edition_id")
                if item_ed is not None and str(item_ed).casefold() != edition_id.casefold():
                    continue
                sha = v.get("expected_new_sha")
            elif isinstance(v, str):
                sha = v
            else:
                sha = None
            if not isinstance(sha, str) or not vs.HEX64_RE.fullmatch(sha):
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Invalid expected_new_sha for chapter {ch_num}")
            if ch_num in chapter_map:
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Duplicate normalized chapter key in republish receipt: {ch_num} ({k!r})")
            chapter_map[ch_num] = sha
    elif isinstance(chs, list) and chs:
        for item in chs:
            if not isinstance(item, dict):
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", "Republish receipt chapters[] items must be objects.")
            item_ed = item.get("edition_id")
            if item_ed is not None and str(item_ed).casefold() != edition_id.casefold():
                continue
            ch_raw = item.get("canonical_chapter")
            sha = item.get("expected_new_sha")
            if not isinstance(ch_raw, int) or isinstance(ch_raw, bool) or ch_raw < 1:
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Invalid canonical_chapter in receipt: {ch_raw!r}")
            if not isinstance(sha, str) or not vs.HEX64_RE.fullmatch(sha):
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Invalid expected_new_sha for chapter {ch_raw}")
            if ch_raw in chapter_map:
                raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", f"Duplicate canonical_chapter in republish receipt: {ch_raw}")
            chapter_map[ch_raw] = sha
    else:
        raise UNTWError(EXIT_USAGE, "INVALID_REPUBLISH_RECEIPT", "Republish receipt requires non-empty 'chapters' dict or list binding expected_new_sha.")

    return doc, chapter_map, rpath, sha256_file(rpath)


def require_verified_w2_delivery(bstate: dict[str, Any], batch_id: str) -> str:
    """Fail closed unless batch has completed integrity.py verify-w2-delivery (batch_effective + delivery_id)."""
    flags = bstate.get("lifecycle_flags") or {}
    did = bstate.get("delivery_id")
    if flags.get("batch_effective") is not True or not isinstance(did, str) or not did.strip():
        raise UNTWError(
            EXIT_GATE_BLOCKED,
            "W2_DELIVERY_REQUIRED",
            f"Batch {batch_id!r} requires a verified W2 delivery (integrity.py verify-w2-delivery) before entering W3.",
        )
    return did


def posted_chapters_for_edition(cmap_rows: list[dict[str, str]], edition_id: str) -> dict[int, dict[str, str]]:
    """Return exact {canonical_chapter: row} map of POSTED chapters for edition_id (handles gapped histories & multi-edition)."""
    return {
        int(r["canonical_chapter"]): r
        for r in cmap_rows
        if r.get("edition_id") == edition_id and r.get("posted", "").strip().lower() == "true"
    }


# ---------------------------------------------------------------------------
# Authority Loaders & Writers
# ---------------------------------------------------------------------------

def resolve_workspace(workspace_arg: str | None) -> Path:
    if workspace_arg:
        ws = Path(workspace_arg).resolve()
    else:
        env_root = os.environ.get("UNTW_ROOT", "").strip()
        ws = Path(env_root).resolve() if env_root else _REPO_ROOT
    ws_real = Path(os.path.realpath(ws))
    if is_site_packages_path(ws) or is_site_packages_path(ws_real):
        raise UNTWError(
            EXIT_USAGE,
            "SITE_PACKAGES_WORKSPACE_FORBIDDEN",
            f"Refusing to treat Python site-packages as a UNTW workspace: {ws}. "
            "Pass --workspace <path> or set UNTW_ROOT=<path> pointing to a full UNTW workspace.",
        )
    ws_marker = ws / "core" / "WORKSPACE.json"
    if not (ws.is_dir() and ws_marker.is_file() and not is_reparse_or_symlink(ws_marker)):
        raise UNTWError(
            EXIT_USAGE,
            "INVALID_WORKSPACE",
            f"Not a valid UNTW workspace (missing core/WORKSPACE.json): {ws}. "
            "Point UNTW_ROOT or --workspace to a full UNTW workspace (git clone or extracted source ZIP).",
        )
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


_PLATFORM_FILTER_DISCLAIMER = (
    "Stylistic ALL-CAPS (uppercase_explicit) is a formatting convention and is NOT guaranteed "
    "to bypass publishing platform censorship filters. Choose from uppercase_explicit, "
    "euphemism_or_pun, masked_asterisk, or equivalent_intensity per target platform."
)


def resolve_profanity_policy(profile: dict[str, Any] | None, workspace: Path | None = None) -> dict[str, Any]:
    """Resolve data-driven multilingual profanity policy from target preset + NOVEL_PROFILE (0 hardcoded language terms)."""
    base: dict[str, Any] = {
        "enabled": False,
        "matcher_mode": "word_boundary",
        "strategy": "equivalent_intensity",
        "uppercase_explicit": False,
        "explicit_terms": [],
        "safe_compounds": [],
        "polysemy_terms": [],
        "style_options": ["uppercase_explicit", "euphemism_or_pun", "masked_asterisk", "equivalent_intensity"],
        "platform_filter_disclaimer": _PLATFORM_FILTER_DISCLAIMER,
    }
    warnings: list[str] = []
    if not isinstance(profile, dict):
        base["policy_warnings"] = warnings
        return base
    eff = profile.get("effective_config") if isinstance(profile.get("effective_config"), dict) else {}
    preset_pol = eff.get("profanity_policy") if isinstance(eff.get("profanity_policy"), dict) else None
    if preset_pol is None and workspace is not None:
        tlang = str(profile.get("target_language") or "").strip().lower().split("-")[0]
        if tlang:
            pp = workspace / "presets" / "target_languages" / tlang / "profile.json"
            if pp.is_file():
                try:
                    pdoc = json.loads(pp.read_text(encoding="utf-8"))
                    if isinstance(pdoc, dict) and isinstance(pdoc.get("profanity_policy"), dict):
                        preset_pol = pdoc["profanity_policy"]
                except Exception:
                    warnings.append("preset_profanity_policy_parse_error")
                    preset_pol = None

    def _merge_policy_dict(src_pol: dict[str, Any], prefix: str) -> None:
        if "enabled" in src_pol and src_pol["enabled"] is not None:
            if isinstance(src_pol["enabled"], bool):
                base["enabled"] = src_pol["enabled"]
            else:
                warnings.append(f"{prefix}:invalid_enabled_type")
        if "uppercase_explicit" in src_pol and src_pol["uppercase_explicit"] is not None:
            if isinstance(src_pol["uppercase_explicit"], bool):
                base["uppercase_explicit"] = src_pol["uppercase_explicit"]
            else:
                warnings.append(f"{prefix}:invalid_uppercase_explicit_type")
        if "matcher_mode" in src_pol and src_pol["matcher_mode"] is not None:
            mm = str(src_pol["matcher_mode"]).strip()
            if mm in {"word_boundary", "substring_with_exclusions"}:
                base["matcher_mode"] = mm
            else:
                warnings.append(f"{prefix}:invalid_matcher_mode:{mm}")
        for k in ("strategy", "platform_filter_disclaimer"):
            if k in src_pol and src_pol[k] is not None:
                if isinstance(src_pol[k], str):
                    base[k] = src_pol[k]
                else:
                    warnings.append(f"{prefix}:invalid_{k}_type")
        for list_k in ("explicit_terms", "extra_explicit_terms", "safe_compounds", "extra_safe_compounds", "polysemy_terms", "allowlist_terms", "style_options"):
            if list_k in src_pol and src_pol[list_k] is not None and not isinstance(src_pol[list_k], list):
                warnings.append(f"{prefix}:invalid_{list_k}_type")
        if isinstance(src_pol.get("explicit_terms"), list):
            base["explicit_terms"] = [x.strip() for x in src_pol["explicit_terms"] if isinstance(x, str) and x.strip()]
        if isinstance(src_pol.get("extra_explicit_terms"), list):
            base["explicit_terms"] = list(dict.fromkeys(base["explicit_terms"] + [x.strip() for x in src_pol["extra_explicit_terms"] if isinstance(x, str) and x.strip()]))
        if isinstance(src_pol.get("safe_compounds"), list):
            base["safe_compounds"] = [x.strip() for x in src_pol["safe_compounds"] if isinstance(x, str) and x.strip()]
        if isinstance(src_pol.get("extra_safe_compounds"), list):
            base["safe_compounds"] = list(dict.fromkeys(base["safe_compounds"] + [x.strip() for x in src_pol["extra_safe_compounds"] if isinstance(x, str) and x.strip()]))
        if isinstance(src_pol.get("polysemy_terms"), list):
            base["polysemy_terms"] = [x.strip() for x in src_pol["polysemy_terms"] if isinstance(x, str) and x.strip()]
        if isinstance(src_pol.get("style_options"), list):
            base["style_options"] = [x.strip() for x in src_pol["style_options"] if isinstance(x, str) and x.strip()]
        if isinstance(src_pol.get("allowlist_terms"), list):
            allow_set = {x.strip().casefold() for x in src_pol["allowlist_terms"] if isinstance(x, str) and x.strip()}
            if allow_set:
                base["explicit_terms"] = [t for t in base["explicit_terms"] if t.casefold() not in allow_set]

    if isinstance(preset_pol, dict):
        _merge_policy_dict(preset_pol, "preset")
    override = profile.get("profanity_policy")
    if override is not None and not isinstance(override, dict):
        warnings.append("override:not_object")
    elif isinstance(override, dict):
        _merge_policy_dict(override, "override")
    base["policy_warnings"] = warnings
    return base


def _is_unicode_word_char(ch: str) -> bool:
    import unicodedata as _ud  # noqa: PLC0415

    return ch.isalnum() or _ud.category(ch) in {"Mn", "Mc"}


def scan_explicit_profanity(text: str, policy: dict[str, Any]) -> list[dict[str, Any]]:
    """Script-aware multilingual profanity scanner (pure stdlib, Unicode NFC, safe-compound masking, polysemy tagging)."""
    import unicodedata as _ud  # noqa: PLC0415

    if not isinstance(policy, dict) or not policy.get("enabled", False):
        return []
    raw_terms = policy.get("explicit_terms")
    if not isinstance(raw_terms, list):
        return []
    terms = sorted(
        {_ud.normalize("NFC", t.strip()) for t in raw_terms if isinstance(t, str) and t.strip()},
        key=len,
        reverse=True,
    )
    if not terms:
        return []
    matcher_mode = str(policy.get("matcher_mode") or "word_boundary").strip()
    uppercase_explicit = bool(policy.get("uppercase_explicit", False))
    raw_sc = policy.get("safe_compounds")
    safe_compounds = sorted(
        {_ud.normalize("NFC", s.strip()) for s in (raw_sc if isinstance(raw_sc, list) else []) if isinstance(s, str) and s.strip()},
        key=len,
        reverse=True,
    )
    raw_poly = policy.get("polysemy_terms")
    polysemy_cf = {
        _ud.normalize("NFC", p.strip()).casefold()
        for p in (raw_poly if isinstance(raw_poly, list) else [])
        if isinstance(p, str) and p.strip()
    }
    norm_text = _ud.normalize("NFC", text)
    masked_chars = list(norm_text)
    if safe_compounds:
        sc_flags = re.IGNORECASE if matcher_mode == "word_boundary" else 0
        for sc in safe_compounds:
            for m in re.finditer(re.escape(sc), norm_text, flags=sc_flags):
                s_i, e_i = m.start(), m.end()
                if matcher_mode == "word_boundary":
                    if s_i > 0 and _is_unicode_word_char(norm_text[s_i - 1]):
                        continue
                    if e_i < len(norm_text) and _is_unicode_word_char(norm_text[e_i]):
                        continue
                for k in range(s_i, e_i):
                    masked_chars[k] = "\x00"
    masked_text = "".join(masked_chars)

    occupied = [False] * len(norm_text)
    hits: list[dict[str, Any]] = []
    t_flags = re.IGNORECASE if matcher_mode == "word_boundary" else 0
    for term in terms:
        for m in re.finditer(re.escape(term), masked_text, flags=t_flags):
            s_i, e_i = m.start(), m.end()
            if any(occupied[s_i:e_i]):
                continue
            if matcher_mode == "word_boundary":
                if s_i > 0 and _is_unicode_word_char(norm_text[s_i - 1]):
                    continue
                if e_i < len(norm_text) and _is_unicode_word_char(norm_text[e_i]):
                    continue
            matched = norm_text[s_i:e_i]
            if uppercase_explicit and matched == matched.upper() and matched != matched.lower():
                continue
            for k in range(s_i, e_i):
                occupied[k] = True
            hit_rec: dict[str, Any] = {
                "term": term,
                "matched_text": matched,
                "start": s_i,
                "end": e_i,
                "matcher_mode": matcher_mode,
            }
            if term.casefold() in polysemy_cf:
                hit_rec["is_polysemy"] = True
                hit_rec["advisory_note"] = "polysemous_term_verify_context"
            hits.append(hit_rec)
    hits.sort(key=lambda h: h["start"])
    return hits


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

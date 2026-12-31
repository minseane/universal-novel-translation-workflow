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
import stat
import re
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

PROJECT_FOUNDATION_GEN = 1
RETIRED_CONFIG_KEYS = frozenset({
    "default_w3_lane",
    "default_w3_adapter",
    "w3_lane",
    "w3_adapter",
    "no_ask_lane",
})

TIER2_FILES = (
    "MASTER_GLOSSARY.json",
    "CAST_RELATIONS.json",
    "NEGATIVE_KEEP.jsonl",
    "CHAPTER_MAP.csv",
    "CANON_STYLE.md",
    "DOMAIN_ERRORS_AND_LORE.md",
    "NOVEL_PROFILE.json",
)

CORE_TRACKED_ROOTS = (
    ".gitignore", ".gitattributes", "pyproject.toml", "LICENSE", "NOTICE",
    "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "CONTRIBUTING.md",
    "CHANGELOG.md", "assets",
    "README.md", "START_HERE.md", "UPGRADE.md", "docs",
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
        if attrs not in (-1, 0xFFFFFFFF) and bool(attrs & 0x0400):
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
    if not target.is_absolute():
        # Reject a duplicated root prefix, including novels/<id>/... under that novel.
        prefixes = [allowed_root.parts] if not allowed_root.is_absolute() else []
        if root_real.parent.name == "novels":
            prefixes.append(root_real.parts[-2:])
        if any(parts and target.is_relative_to(Path(*parts)) for parts in prefixes):
            raise UNTWError(EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Repeated root: {target}")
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


def atomic_write_bytes(dest: Path, data: bytes, *, allowed_root: Path | None = None,
                       expected_before: str | None = "unchecked") -> str:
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
        if expected_before != "unchecked":
            if _wal_hash(allowed_root or dest.parent, dest) != expected_before:
                raise UNTWError(EXIT_CONFLICT, "WAL_CONFLICT", f"Changed during write: {dest}")
        if expected_before is None:
            # Atomic publication without clobbering a file created by another writer.
            try:
                if os.name == "nt":
                    os.rename(tmp, dest)
                else:
                    os.link(tmp, dest)
                    tmp.unlink()
                _fsync_dir(dest.parent)
            except FileExistsError as exc:
                raise UNTWError(EXIT_CONFLICT, "WAL_CONFLICT", f"Another writer created {dest}") from exc
        else:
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
    batches = assert_no_junction_escape(novel_dir / "batches", novel_dir)
    if batches.is_dir():
        for bdir in sorted(batches.iterdir()):
            bh = bdir / "history"
            if bdir.is_dir() and not is_reparse_or_symlink(bdir) and bh.is_dir():
                dirs.append(bh)
    return dirs


def _wal_require(ok: bool, detail: str, code: str = "WAL_CORRUPT_INTENT") -> None:
    if not ok:
        raise UNTWError(EXIT_CONFLICT, code, detail)


def _wal_hash(root: Path, path: Path, phase="hash") -> str | None:
    path = assert_no_junction_escape(path, root)
    if not os.path.lexists(path):
        return None
    started = time.monotonic()
    if not path.is_file() or not unique_link(path):
        _wal_require(False, f"WAL {phase}: not a unique regular file: "+_link_detail(path, started))
    return sha256_file(path)


def _wal_path(root: Path, rel: str) -> Path:
    _wal_require(isinstance(rel, str) and rel and Path(rel).as_posix() == rel
                 and not Path(rel).anchor and ":" not in rel and "\\" not in rel
                 and all(not x.endswith((" ", ".")) and not x.lower().startswith(
                     ("intent_", ".intent_stage_")) for x in rel.split("/")), f"Invalid target: {rel!r}")
    p = assert_no_junction_escape(root / rel, root)
    _wal_require(all(not d.exists() or d.is_dir() for d in p.parents if d.is_relative_to(root)),
                 f"Invalid parent of {rel}")
    return p


def _wal_scope(root, created, names):
    dirs = [_wal_path(root, d) for d in created]
    _wal_require(all(d.parent == root / "batches" and (not d.exists() or d.is_dir()) for d in dirs),
                 "Invalid batch directory in WAL")
    seen = set()
    for rel in names:
        dest = _wal_path(root, rel)
        key = unicodedata.normalize("NFC", dest.resolve().as_posix()).casefold()
        _wal_require(key not in seen and not any(key.startswith(k+"/") or k.startswith(key+"/") for k in seen),
                     f"Overlapping WAL targets: {rel}")
        seen.add(key)
    return dirs


def _wal_plan(root: Path, journal: Path, doc: dict, *, fresh: bool = False):
    """Validate every member, including payloads, before allowing the first change."""
    op = doc["op_id"]
    version, status = doc["schema_version"], doc["status"]
    _wal_require(type(version) is int and (version, status) in {
        (1, "COMMITTED"), (1, "STAGING"), (2, "COMMITTED_V2")
    } and re.fullmatch(r"[A-Za-z0-9_-]+", op) and journal.name == f"intent_{op}.json",
                 f"Unknown WAL identity or status: {journal}")
    stage = assert_no_junction_escape(journal.parent / f".intent_stage_{op}", root)
    targets, deletes, created = doc["targets"], doc.get("deletes", []), doc.get("created_dirs", [])
    _wal_require(all(isinstance(x, list) for x in (targets, deletes, created)), "Invalid WAL lists")
    backups = doc["delete_before"] if version == 2 else {}
    if version == 2:
        _wal_require(doc["novel"] == root.name and doc["history"] == journal.parent.relative_to(root).as_posix()
                     and isinstance(backups, dict) and set(backups) == set(deletes), "WAL scope changed")
    rollback = status == "STAGING"
    dirs = _wal_scope(root, created, [t["relpath"] for t in targets] + deletes)
    changes, payloads = [], {}

    def payload(row, which):
        name, digest = row["stage_"+which+"_name"], row[which+"_sha256"]
        _wal_require(isinstance(name, str) and Path(name).name == name and
                     re.fullmatch(r"[\w.-]+", name) and re.fullmatch("[0-9a-f]{64}", digest),
                     "Malformed WAL payload reference")
        src = stage / name
        _wal_require(_wal_hash(root, src, "recovery") == digest, f"Missing or changed backup: {src}", "WAL_STAGE_CORRUPT")
        payloads[src] = digest
        return digest, src

    members = [(t["relpath"], t, False) for t in targets] + [(d, backups.get(d), True) for d in deletes]
    for rel, row, removing in members:
        dest = _wal_path(root, rel)
        live = _wal_hash(root, dest, "recovery")
        if removing and version == 1:
            _wal_require(not rollback and live is None, f"Legacy delete lacks before image: {rel}", "WAL_CONFLICT")
            changes.append((dest, None, None, None))
            continue
        existed = row["existed_before"]
        _wal_require(type(existed) is bool and (existed or row.get("before_sha256") is None),
                     f"Invalid before state: {rel}")
        old, saved = payload(row, "before") if existed else (None, None)
        new, source = (None, None) if removing else payload(row, "after")
        _wal_require(live == old or (not fresh and live == new and not (rollback and not existed)),
                     f"Unrecognized edit at {rel}. Kept intent {op} and remaining files.", "WAL_CONFLICT")
        changes.append((dest, live, old if rollback else new, saved if rollback else source))
    return changes, payloads, dirs if rollback else [], stage


def _finish_wal(root: Path, journal: Path, authorize=None) -> str:
    digest = _wal_hash(root, journal, "recovery")
    try:
        doc = vs.strict_json_loads(read_utf8_strict(journal))
        changes, payloads, dirs, stage = _wal_plan(root, journal, doc)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise UNTWError(EXIT_CONFLICT, "WAL_CORRUPT_INTENT", f"Invalid intent {journal}: {exc}") from exc
    if authorize is not None:
        _wal_require(authorize(root, doc) is True, f"Recovery on hold: {journal}", "WAL_HOLD")
    # Only legacy STAGING returns created directories. Check before any rollback.
    for d in dirs:
        if os.path.lexists(d):
            _wal_require(not any(work_members(d)), f"Unexpected rollback member: {d}", "WAL_CONFLICT")
    for idx, (dest, observed, want, src) in enumerate(changes):
        _wal_require(_wal_hash(root, dest, "recovery") == observed, f"Changed at step {idx+1}: {dest}", "WAL_CONFLICT")
        if observed == want:
            if os.environ.get("UNTW_TEST_CRASH_AFTER_TARGET_INDEX") == str(idx):
                raise SystemExit(99)
            continue
        if want is None:
            dest.unlink()
            _fsync_dir(dest.parent)
        else:
            data = read_bytes_strict(assert_no_junction_escape(src, root))
            _wal_require(sha256_bytes(data) == want, f"Payload changed: {src}")
            atomic_write_bytes(dest, data, allowed_root=root, expected_before=observed)
        if os.environ.get("UNTW_TEST_CRASH_AFTER_TARGET_INDEX") == str(idx):
            raise SystemExit(99)
    for dest, _, want, _ in changes:
        _wal_require(_wal_hash(root, dest, "recovery") == want, f"Readback failed: {dest}", "WAL_CONFLICT")
    _wal_require(_wal_hash(root, journal, "recovery") == digest, f"Intent changed: {journal}")
    for d in reversed(dirs):
        if os.path.lexists(d):
            try:
                _rmdir_owned(root, d)
            except OSError as exc:
                raise UNTWError(EXIT_CONFLICT, "WAL_CONFLICT", f"Kept journal for {d}: {exc}") from exc
    journal.unlink()
    _fsync_dir(journal.parent)
    # Only remove verified payloads of this operation. Leave unrelated files intact.
    _release_owned(root, stage, payloads.items())
    return doc["op_id"]


def _pending_wal(root: Path):
    for hdir in _iter_intent_dirs(root):
        yield from sorted(assert_no_junction_escape(hdir, root).glob("intent_*.json"))


def recover_pending_intents(novel_dir: Path, *, authorize=None) -> list[str]:
    """Caller holds the novel lock. Only the host can verify continued authority over the original transaction."""
    root = assert_no_junction_escape(novel_dir.absolute(), novel_dir.absolute())
    return [_finish_wal(root, p, authorize if authorize is not None else lambda *_: False) for p in _pending_wal(root)]


def run_wal_transaction(
    novel_dir: Path, intent_dir: Path, writes: list[tuple[Path, bytes]], *,
    op_name: str, created_dirs: list[Path] | None = None, deletes: list[Path] | None = None,
    create_only: bool = False, expected_before: dict[Path, str] | None = None,
) -> dict[str, Any]:
    """Stage a recoverable commit under the caller's lock. Publication is sequential."""
    novel_dir = novel_dir.absolute()
    root = novel_dir.resolve()
    history = assert_no_junction_escape(intent_dir.absolute(), novel_dir)
    _wal_require(history == root / "history" or
                 (history.name == "history" and history.parent.parent == root / "batches"),
                 f"Invalid intent directory: {history}")
    op = uuid.uuid4().hex
    stage = history / f".intent_stage_{op}"
    journal = history / f"intent_{op}.json"
    def relative(path):
        return assert_no_junction_escape(path.absolute(), root).relative_to(root).as_posix()
    targets, backups = [], {}
    paths = [relative(p) for p in deletes or []]
    doc = dict(schema_version=2, status="COMMITTED_V2", novel=root.name,
               history=relative(history), op_id=op, op_name=op_name, created_at=utc_now_iso(),
               created_dirs=[relative(d) for d in created_dirs or []], targets=targets,
               deletes=paths, delete_before=backups)
    members = [(relative(p), b) for p, b in writes] + [(r, None) for r in paths]
    _wal_scope(root, doc["created_dirs"], [name for name, _ in members])
    for rel, _ in members:
        member = _wal_path(root,rel)
        if os.path.lexists(member):
            started = time.monotonic()
            if not member.is_file() or not unique_link(member):
                _wal_require(False, "WAL preflight: not a unique regular file: "+_link_detail(member, started))
    if create_only and any(os.path.lexists(root/rel) for rel, _ in members):
        raise UNTWError(EXIT_CONFLICT, "OUTPUT_EXISTS", "Choose a new name for each output.")
    stage.mkdir(parents=True, exist_ok=False)
    for i, (rel, data) in enumerate(members):
        dest = _wal_path(root, rel)
        old = _wal_hash(root, dest, "preflight")
        _wal_require(not create_only or old is None, f"Output already exists: {rel}")
        row = dict(existed_before=old is not None, before_sha256=old, stage_before_name=f"before_{i}.bin")
        if old is not None:
            atomic_write_bytes(stage / row["stage_before_name"], read_bytes_strict(dest), allowed_root=root)
        if i < len(writes):
            row.update(relpath=rel, after_sha256=sha256_bytes(data), stage_after_name=f"after_{i}.bin")
            atomic_write_bytes(stage / row["stage_after_name"], data, allowed_root=root)
            targets.append(row)
        else:
            backups[rel] = row
    for path, digest in (expected_before or {}).items():
        _wal_require(_wal_hash(root, path) == digest, "Input changed before commit.")
    _wal_plan(root, journal, doc, fresh=True)
    atomic_write_bytes(journal, (json.dumps(doc, ensure_ascii=False, indent=2)+"\n").encode(),
                       allowed_root=root, expected_before=None)
    _finish_wal(root, journal)
    return dict(op_id=op, targets=targets, deletes=paths)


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
def novel_commit_lock(novel_dir: Path, *, op: str = "novel_op", recover: bool = False, authorize_recovery=None) -> Iterator[list[str]]:
    """Acquire stable OS-local novel lock and optionally recover any pending WAL intents first."""
    novel_dir = assert_no_junction_escape(novel_dir.absolute(), novel_dir.absolute())
    lock_path = get_novel_lock_path(novel_dir)
    try:
        with _os_lock.acquire_stable_lock(lock_path, op=op):
            if (not recover or authorize_recovery is None) and (pending := list(_pending_wal(novel_dir))):
                raise UNTWError(EXIT_CONFLICT, "WAL_PENDING", f"Pending {', '.join(p.relative_to(novel_dir).as_posix() for p in pending)}. Check original permissions before recovery.")
            recovered = recover_pending_intents(novel_dir, authorize=authorize_recovery) if recover else []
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
                    "Incomplete upgrade journal detected; run 'integrity.py upgrade-recover' first.",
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
    for idx, ch in enumerate(s):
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
                if current == 0 and unit in (100, 1000) and idx:
                    return None  # Stacked scales such as 千百万 are not exact counts.
                if current == 0 and unit in (10, 100, 1000):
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
    nonempty_before: int = 0

    @property
    def end_line(self):
        return self.start_line + len(self.raw_bytes.splitlines()) - 1

    @property
    def body_text(self):
        return self.normalized_text.partition("\n")[2]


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

    m_en_word = re.match(r"^Chapter\s+(One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten)(?=$|[ \t]*[:.\-—–])", folded, re.I)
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
        cr_unit, lf_unit = "\r".encode(dec_enc), "\n".encode(dec_enc)
        line_start = 0
        pos_b = 0
        n_b = len(raw_bytes)
        while pos_b + stride <= n_b:
            unit = raw_bytes[pos_b : pos_b + stride]
            pos_b += stride
            if unit in (cr_unit, lf_unit):
                if unit == cr_unit and raw_bytes[pos_b : pos_b + stride] == lf_unit:
                    pos_b += stride
                raw_lines.append(raw_bytes[line_start:pos_b])
                line_start = pos_b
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
        aozora_heading = stripped.endswith("」は中見出し］") and "［＃「" in stripped and "中見出し" in heading_regex
        if stripped and (aozora_heading or not any(stripped.startswith(op) for op in dialogue_openers)):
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
        norm_lines = norm.split("\n")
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


def posted_chapters_for_edition(cmap_rows: list[dict[str, str]], edition_id: str) -> dict[int, dict[str, str]]:
    """Return exact {canonical_chapter: row} map of POSTED chapters for edition_id (handles gapped histories & multi-edition)."""
    return {
        int(r["canonical_chapter"]): r
        for r in cmap_rows
        if r.get("edition_id") == edition_id and already_posted(r)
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
    text = read_utf8_strict(assert_no_junction_escape(novel_dir.absolute() / "CHAPTER_MAP.csv", novel_dir))
    rows, errs = vs.validate_chapter_map_csv_text(text)
    if errs:
        raise UNTWError(EXIT_USAGE, "CHAPTER_MAP_INVALID", errs[0], {"errors": errs})
    return rows


def scene_page(rows, args):
    offset, limit = args.offset, args.limit
    if offset < 0 or limit < 1:
        raise UNTWError(EXIT_USAGE, "PAGE_RANGE", "Use --offset >= 0 and --limit >= 1")
    page = rows[offset:offset+limit]
    distinct = len({(r["file"],r["chapter_id"],r["line"]) for r in rows})
    more = offset + len(page) < len(rows)
    return dict(occurrences=len(rows), matching_lines=distinct, passages=page,
                has_more=more, next_offset=offset+limit if more else None)


def physical_lines(text, keepends=False):
    """Reader coordinates follow CR/LF byte boundaries, even inside Unicode prose."""
    return [line.decode() for line in text.encode().splitlines(keepends)]


def draft_scope(bd, *, writing=False):
    meta = assert_no_junction_escape(bd/"staging"/"W4.json", bd)
    if not meta.exists() and not writing:
        return None
    info = read_json_file(meta)
    chapters = info.get("chapters") if isinstance(info, dict) else None
    if not isinstance(chapters, list) or not chapters or any(type(n) is not int for n in chapters):
        raise UNTWError(EXIT_CONFLICT, "INVALID_W4_SCOPE", str(meta))
    if writing and ("sha" in info or "source_sha" in info):
        base = assert_no_junction_escape(bd/"Reader_CURRENT.txt", bd)
        if not base.exists():
            base = assert_no_junction_escape(bd/"RAW0.txt", bd)
        source = assert_no_junction_escape(bd/"SOURCE_CLEAN.txt", bd)
        if (base.name != info.get("base") or sha256_file(base) != info.get("sha")
                or sha256_file(source) != info.get("source_sha")):
            raise UNTWError(EXIT_CONFLICT, "W4_BASE_CHANGED", "Compare draft with current text before reopening W4")
    return set(chapters)


def scene_lookup(workspace, nd, bd, args, terms):
    """Locate the actual occurrences on each side independently. Never infer alignment."""
    profile = load_novel_profile(workspace, nd)
    query = (args.query or "").strip()
    if not query:
        raise UNTWError(EXIT_USAGE,"QUERY_REQUIRED","Use --query with --batch")
    matches = []
    scope = draft_scope(bd) if args.draft else None
    if getattr(args,"chapters",None):
        selected=set(parse_chapter_selection(args.chapters))
        scope = selected if scope is None else selected & scope
    def sections():
        if getattr(args,"history",False):
            if bd or args.draft or not scope:
                raise UNTWError(EXIT_USAGE,"HISTORY_SCOPE","Use --history --chapters RANGE --query TEXT without --batch or --draft")
            edition = args.edition or profile["primary_edition_id"]
            for num,(path,part) in sorted(historical_chapters(nd,profile,scope,edition).items()):
                yield "history",path.relative_to(nd).as_posix(),{num:part}
            return
        for side, name in (("source","SOURCE_CLEAN.txt"),("reader","staging/W4.txt" if args.draft else "Reader_CURRENT.txt")):
            file = assert_no_junction_escape(bd/name,nd)
            if not file.is_file():
                if args.draft and side=="reader":
                    raise UNTWError(EXIT_CONFLICT,"NO_W4_DRAFT",str(file))
                continue
            if side=="reader" and not args.draft:
                parts=reader_chapters(nd,profile,None,edition_id=args.edition,batch_id=bd.name)
                yield side,name,{p.chapter_num:p for p in parts}
            else:
                yield side,name,indexed_chapters(read_bytes_strict(file),profile,side)
    for side,name,parts in sections():
        probes = {query}
        for term in terms:
            names = [s.strip() for value in [term["source"], *(term.get("source_variants") or [])]
                     for s in value.split("|") if s.strip()]
            if term.get("decision_status") == "deprecated" or query.casefold() not in {
                    s.casefold() for s in [*names, term["target"], *(r["target"] for r in term.get("uses",[])), term.get("canonical_id") or ""]}:
                continue
            if side == "source":
                probes.update(names)
            else:
                probes.add(term["target"])
                probes.update(r["target"] for r in term.get("uses",[]))
        pattern = re.compile("|".join(re.escape(s) for s in sorted(filter(None,probes),key=lambda s:(-len(s),s))),re.I)
        for n,part in parts.items():
            if scope is not None and n not in scope:
                continue
            lines = [b.decode("utf-8-sig") for b in part.raw_bytes.splitlines()]
            for i,line in enumerate(lines):
                for m in pattern.finditer(line):
                    matches.append(dict(file=name, chapter_id=n,line=part.start_line+i,
                        span=list(m.span()), text=m.group(), context=lines[max(0,i-1):i+2]))
    return scene_page(matches,args)


def display_passages(page):
    print(f"{page['occurrences']} occurrences / {page['matching_lines']} lines")
    for row in page["passages"]:
        context = row["context"]
        if isinstance(context,list):
            context = "\n".join(context)
        print(f"{row['file']} C{row['chapter_id']} L{row['line']} · {row['text']}\n{context}")
        if row.get("protected"):
            print("KEEP")
        if row.get("parallel"):
            print(("≈ " if not row.get("aligned") else "↔ ") + row["parallel"])
    if page["has_more"]:
        print(f"--offset {page['next_offset']}")


def emit_result(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    else:
        if "post_check" in payload:
            fields = ("status", "workspace_version", "tag", "updated_count", "added_count", "removed_count",
                      "saved_skill_changed", "hydration_refreshed", "core_hydration_zip_refresh",
                      "backup_relpath", "post_check", "message")
            print(json.dumps({k: payload[k] for k in fields if k in payload}, ensure_ascii=False, indent=2))
            return
        if "chunks" in payload and "stage" in payload:
            chunks = payload["chunks"]
            unfinished = [x for x in chunks if x.get("status")!="validated"]
            stage = payload["stage"]
            todo = ("Recover pending write" if payload.get("pending") else
                    "Resume unfinished chunks" if unfinished and stage=="W3" else
                    "Resume review" if "staging/W4.txt" in payload.get("existing",[]) else
                    "Read current Reader" if "Reader_CURRENT.txt" in payload.get("existing",[]) else
                    "Continue "+str(stage))
            payload = dict(payload, batch=payload["batch_id"], next_step=todo,
                           chunks=unfinished, validated=len(chunks)-len(unfinished))
            if payload.get("unrecorded_on_disk") and not payload.get("pending"):
                payload["next_step"] = "Inspect unrecorded output before reassigning"
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return
        if "changed_count" in payload:
            payload = {k:v for k,v in payload.items() if k!="terms"}
        if "scenes" in payload:
            display_passages(payload["scenes"])
            if payload.get("outside_scope_total"):
                print("Outside scope", payload["outside_scope_total"], "chapters", payload["outside_scope_chapters"])
                for example in payload.get("outside_scope_examples", [])[:3]:
                    print(f"C{example['chapter_id']} · {example.get('example') or example.get('context', '')}")
                if len(payload.get("outside_scope_examples", [])) > 3:
                    print("--json → outside_scope_examples")
            if payload.get("out") or payload.get("out_path"):
                print(payload.get("out") or payload.get("out_path"))
            if "patterns_evaluated" in payload or "family_id" in payload:
                return
        if "scenes" in payload or ("terms" in payload and "total_matches" in payload):
            entries = payload.get("terms",payload.get("results",[]))
            print("Matches:",payload.get("total_matches",len(entries)))
            for entry in entries:
                term = entry.get("term",entry)
                from core.workflow.helpers.terms import display_note
                print(f"{term['source']} → {term['target']} · {display_note(term)}")
            if payload.get("next_cursor"):
                print("--cursor "+payload["next_cursor"])
            return
        status = payload.get("status", "OK")
        msg = payload.get("message", "")
        sys.stdout.write(f"[{status}] {msg}\n" if msg else f"[{status}]\n")
        for key in ("sha256","estimated_source_tokens","estimated_target_tokens","modes","recommendation","required_chapters","included_chapters","remaining_chapters","batch_id", "stage", "existing", "held", "pending", "pack", "prefix", "out",
                    "out_path", "draft", "output", "notes_path", "check_summary", "raw0", "reader", "target_path", "candidate_sha",
                    "affected_chapters", "delta_id", "warnings", "resolve_first"):
            value = payload.get(key)
            if value and not isinstance(value, bool):
                print(key, value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
        for chunk in payload.get("chunks") or []:
            if isinstance(chunk, dict):
                print(chunk.get("chunk_id"), chunk.get("status"), chunk.get("output_relpath", ""))
        if payload.get("check_only") and payload.get("edits"):
            for edit in payload["edits"]:
                print(f"C{edit['chapter_id']} L{edit['before_line']}  {edit['before'].rstrip()} → {edit['after'].rstrip()}")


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


def read_negative_keep(workspace: Path, novel_dir: Path) -> list[dict[str, Any]]:
    path = assert_no_junction_escape(novel_dir / "NEGATIVE_KEEP.jsonl", novel_dir)
    if not path.is_file():
        return []
    text = read_utf8_strict(path)
    records: list[dict[str, Any]] = []
    for idx, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = vs.strict_json_loads(line)
        except (json.JSONDecodeError, ValueError) as exc:
            raise UNTWError(EXIT_USAGE, "NEGATIVE_KEEP_JSON_ERROR", f"Invalid JSON at line {idx}: {exc}") from exc
        errs = vs.validate_document("NEGATIVE_KEEP", rec)
        if errs:
            raise UNTWError(EXIT_USAGE, "INVALID_NEGATIVE_KEEP", f"Line {idx} invalid: {errs[0]}", {"errors": errs})
        if isinstance(rec,dict):
            rec.pop("keep_id",None)
            rec.pop("unchanged_verified",None)
        records.append(rec)
    return records


def indexed_chapters(data, profile, mode="reader", *, source=False):
    from dataclasses import replace
    if isinstance(data, Path):
        data = read_bytes_strict(data)
    src = source or mode == "source"
    parts = parse_chapters_from_bytes(data, profile["chapter_heading_regex"] if src else get_target_heading_regex(profile),
        false_heading_guards=profile.get("false_heading_guards",[]) if src else [],
                                      dialogue_openers=get_dialogue_openers(profile) if src else ("“","「","『",chr(34)),
        target_number_regex=None if src else get_target_number_regex(profile))
    count = 0
    for idx, part in enumerate(parts):
        parts[idx] = replace(part, nonempty_before=count)
        count += part.body_nonempty_lines + 1
    ids = [s.chapter_num for s in parts]
    if not ids or ids != sorted(set(ids)):
        raise UNTWError(EXIT_CONFLICT, "CHAPTER_ORDER", f"Expected unique ascending {mode} headings, got {ids}")
    prefix = data[:parts[0].start_byte].decode("utf-8-sig").strip()
    if prefix:
        # Keep a Chinese volume title with the opening scene. Never discard unassigned prose.
        if not src or not re.fullmatch(r"第[一二三四五六七八九十百千零〇两\d]+卷(?:[ \t　:：]+[^\r\n]+)?", prefix):
            raise UNTWError(EXIT_CONFLICT, "UNASSIGNED_TEXT", "Text before first chapter, check heading settings")
        first = parts[0]
        raw = data[:first.end_byte]
        parts[0] = replace(first, start_line=1, start_byte=0, raw_bytes=raw, byte_sha256=sha256_bytes(raw),
                           normalized_text=raw.decode("utf-8-sig").replace("\r\n","\n").replace("\r","\n"))
    return {s.chapter_num: s for s in parts}


def historical_chapters(nd, profile, chapters, edition):
    """Read only explicitly mapped historical text. Never resolve CURRENT through this path."""
    wanted = set(chapters)
    if not wanted or edition not in {e["edition_id"] for e in profile["editions"]}:
        raise UNTWError(EXIT_USAGE, "INVALID_HISTORY_SCOPE", str(edition))
    groups = {}
    assert_no_junction_escape(nd/"CHAPTER_MAP.csv", nd)
    for row in load_chapter_map(nd):
        if row["edition_id"] != edition or row.get("posted","").lower() != "true":
            continue
        num = int(row["canonical_chapter"])
        if num not in wanted:
            continue
        raw = row.get("posted_reader_relpath","")
        rel = Path(raw)
        if (not rel.parts or rel.anchor or ":" in raw or ".." in rel.parts or
                rel.parts[0] not in {"history","exports","batches"} or rel.suffix.lower() not in {".txt",".md"}):
            raise UNTWError(EXIT_CONFLICT,"INVALID_HISTORY_PATH",raw)
        path = assert_no_junction_escape(nd/rel,nd)
        groups.setdefault(path,[]).append((num,row.get("chapter_byte_sha256")))
    result = {}
    for path,refs in groups.items():
        parts = indexed_chapters(read_bytes_strict(path),profile)
        for num,digest in refs:
            if num in result or num not in parts or digest and digest.lower()!=sha256_bytes(parts[num].raw_bytes):
                raise UNTWError(EXIT_CONFLICT,"HISTORY_MISMATCH",f"{path} C{num}")
            result[num] = (path,parts[num])
    if wanted-result.keys():
        raise UNTWError(EXIT_CONFLICT,"HISTORY_MISSING",str(sorted(wanted-result.keys())))
    return result


def tier2_problems(folder, master, profile):
    """One read-only validation path for diagnose and the upgrade fallback (Master v2)."""
    from core.workflow.helpers import terms
    root = folder.parent.parent
    problems = {}
    editions = None
    try:
        # Retired settings are reported separately. Validate all other fields on a copy.
        current = {k: v for k, v in profile.items() if k not in RETIRED_CONFIG_KEYS}
        checked = validate_novel_profile_doc(root, folder, current)
        editions = {e["edition_id"] for e in checked["editions"]}
    except (UNTWError, ValueError, KeyError, TypeError, AttributeError) as exc:
        problems["unreadable_profile"] = str(exc)
    errors = terms.master_schema_issues(root, folder, master)
    if not errors and editions is not None:
        errors = list(terms.term_issues(master, editions))
    if errors:
        problems["unreadable_master"] = errors[0]
        editions = None
    cp = folder / "CAST_RELATIONS.json"
    try:
        if not cp.exists() and not cp.is_symlink():
            problems["missing_cast"] = "Missing CAST_RELATIONS.json"
        elif cp.is_symlink() or getattr(cp.lstat(), "st_file_attributes", 0) & 1024 or not cp.is_file():
            problems["invalid_cast"] = "Unsafe CAST_RELATIONS.json"
        else:
            cast = read_json_file(assert_no_junction_escape(cp, folder))
            errors = terms.cast_issues(root, cast, master, editions)
            if errors:
                problems["invalid_cast"] = errors[0]
    except (UNTWError, OSError, ValueError) as exc:
        problems["invalid_cast"] = str(exc)
    return problems


def drive_issues(folder, state=None, preloaded=None):
    """Check project files without selecting, renaming or repairing Drive copies."""
    history = folder/"history"
    if history.is_dir() and not history.is_symlink() and not getattr(history.lstat(),"st_file_attributes",0) & 1024:
        for item in history.glob(".intent_stage_*"):
            op = item.name.removeprefix(".intent_stage_")
            if not os.path.lexists(history/f"intent_{op}.json"):
                yield f"WAL_STAGE_RETAINED:{folder.name}/history/{item.name}"
    if state is None:
        expected = ["NOVEL_PROFILE.json", "MASTER_GLOSSARY.json", "CANON_STYLE.md"]
        if (folder/"MASTER_GLOSSARY.json").is_file():
            try:
                master = preloaded["master"] if preloaded is not None else read_json_file(assert_no_junction_escape(folder/"MASTER_GLOSSARY.json",folder))
                if type(master.get("schema_version")) is int and master.get("schema_version") == 2:
                    expected.append("CAST_RELATIONS.json")
                    if preloaded is None:
                        # Normal batch validation remains strict, including retired fields.
                        from core.workflow.helpers.terms import validate_master
                        if (folder / "CAST_RELATIONS.json").is_file():
                            errors = validate_master(folder.parent.parent, folder, master)
                            if errors:
                                yield f"INVALID_TIER2:{folder.name}/{errors[0]}"
                    else:
                        problems = tier2_problems(folder, master, preloaded["profile"])
                        preloaded["tier2_problems"] = problems
                        for reason, detail in problems.items():
                            if reason == "unreadable_profile":
                                yield f"CHECK_DRIVE_COPY:{folder.name}/Tier2"
                            elif reason != "missing_cast":
                                yield f"INVALID_TIER2:{folder.name}/{detail}"
            except (OSError,ValueError,AttributeError,UNTWError):
                yield f"CHECK_DRIVE_COPY:{folder.name}/Tier2"
        known = set(expected) | {"CAST_RELATIONS.json", "NEGATIVE_KEEP.jsonl", "DOMAIN_ERRORS_AND_LORE.md", "ACTIVE_BATCHES.json"}
    else:
        stage = state.get("stage")
        expected = ["SOURCE_CLEAN.txt"] if stage in ("W2","W3","W4") else []
        if stage == "W4":
            expected.append("RAW0.txt")
        if stage in ("W5","W6") or state.get("completed") == "reader":
            expected.append("Reader_CURRENT.txt")
        elif not (folder/"Reader_CURRENT.txt").is_file() and (folder/"staging/W4.json").is_file():
            # A resumed draft can be the only surviving evidence of a prior Reader.
            try:
                draft = read_json_file(assert_no_junction_escape(folder/"staging/W4.json", folder))
                if not isinstance(draft, dict) or draft.get("base") != "RAW0.txt":
                    expected.append("Reader_CURRENT.txt")
            except (OSError, ValueError, UNTWError):
                yield f"CHECK_DRIVE_COPY:{folder.name}/staging/W4.json"
                expected.append("Reader_CURRENT.txt")
        known = {"BATCH_STATE.json","SOURCE_CLEAN.txt","Reader_CURRENT.txt","RAW0.txt"}
    names = {p.name for p in folder.iterdir()}
    for name in sorted(names):
        clean = name.partition("__tmp")[0].removesuffix(".gdoc").replace(" (1)", "")
        if name == clean:
            continue
        key = next((k for k in known if clean in (k, Path(k).stem)), None)
        if key or clean in names or "__tmp" in name:
            yield f"CHECK_DRIVE_COPY:{folder.name}/{name}"
            if key and key not in expected:
                expected.append(key)
    for key in expected:
        if not (folder/key).is_file():
            yield f"MISSING_PROJECT_FILE:{folder.name}/{key}"


def reader_interrupted(bd, state):
    return any(issue.startswith("MISSING_PROJECT_FILE:") and issue.endswith("/Reader_CURRENT.txt")
               for issue in drive_issues(bd, state))


def reader_chapters(novel_dir, profile, chapters, *, edition_id=None, batch_id=None, origins_out=None):
    """Resolve only requested current chapters. An explicit batch disambiguates overlap."""
    edition = edition_id or profile.get("primary_edition_id", "main")
    wanted = None if chapters is None else list(chapters)
    if wanted is None and not batch_id:
        raise UNTWError(EXIT_USAGE, "MISSING_SELECTION", "Specify a batch or chapters")
    if wanted is not None and (not wanted or len(set(wanted)) != len(wanted)):
        raise UNTWError(EXIT_USAGE, "INVALID_SELECTION", str(wanted))
    root = assert_no_junction_escape(novel_dir / "batches", novel_dir)
    if batch_id:
        candidates = [root / validate_safe_id(batch_id, "batch_id")]
    else:
        candidates = sorted(root.iterdir()) if root.is_dir() else []
    found, origins = {}, {}
    for folder in candidates:
        path = assert_no_junction_escape(folder / "Reader_CURRENT.txt", novel_dir)
        if not folder.is_dir():
            continue
        meta = assert_no_junction_escape(folder / "BATCH_STATE.json", novel_dir)
        state = read_json_file(meta) if meta.exists() else {}
        if not path.is_file():
            covered = state.get("active_chapters")
            if (state.get("edition_id", edition) == edition and
                    not (wanted and covered and set(wanted).isdisjoint(covered)) and reader_interrupted(folder,state)):
                raise UNTWError(EXIT_CONFLICT, "READER_MISSING", str(path))
            continue
        if state.get("edition_id", profile.get("primary_edition_id", "main")) != edition:
            continue
        if not state.get("edition_id") and len(profile.get("editions", [])) > 1:
            raise UNTWError(EXIT_CONFLICT, "EDITION_UNCLEAR", str(folder))
        if state.get("novel_id", novel_dir.name) != novel_dir.name or state.get("batch_id", folder.name) != folder.name:
            raise UNTWError(EXIT_CONFLICT, "READER_WRONG_PROJECT", str(folder))
        covered = state.get("active_chapters")
        if wanted and covered and set(wanted).isdisjoint(covered):
            continue
        parts = indexed_chapters(read_bytes_strict(path), profile)
        for number, part in parts.items():
            if wanted is not None and number not in wanted:
                continue
            if state.get("reader_status") == "draft":
                raise UNTWError(EXIT_CONFLICT, "READER_DRAFT", f"Confirm intended text for {folder.name} C{number}")
            if number in found and (origins_out is not None or found[number].raw_bytes!=part.raw_bytes):
                raise UNTWError(EXIT_CONFLICT, "READER_OVERLAP", f"C{number}: {origins[number]} / {path}")
            found[number], origins[number] = part, path
    missing = set(wanted or []) - found.keys()
    if missing or not found:
        raise UNTWError(EXIT_CONFLICT, "READER_MISSING", f"{edition}: {sorted(missing) or batch_id}")
    if origins_out is not None:
        origins_out.update(origins)
    return [found[num] for num in (wanted or sorted(found))]


def w4_target(batch_dir):
    path = assert_no_junction_escape(batch_dir / "staging" / "W4.txt", batch_dir)
    if not path.is_file():
        raise UNTWError(EXIT_CONFLICT, "NO_W4_DRAFT", "Start W4 on the actual Reader or RAW0 first.")
    return path


def protected_spans(records, chapter, *, uncertain=False):
    """Ambiguity can block removal, never silence a signal."""
    lines = {chapter.start_line+i: b.decode("utf-8") for i,b in enumerate(chapter.raw_bytes.splitlines())}
    spans = []
    for rec in records:
        scope = rec.get("scope", "line")
        if rec.get("chapter_id") != chapter.chapter_num and scope not in {"global", "batch"}:
            continue
        text = rec["source_exact"]
        hits = [n for n, s in lines.items() if text in s]
        if scope != "line":
            spans.extend((n, text) for n in hits)
            continue
        anchor = (rec.get("anchor_ref") or "").strip()
        mode = rec.get("coord_mode")
        combined = re.fullmatch(r"C(\d+):(.+)", anchor)
        if combined:
            if int(combined[1]) != chapter.chapter_num:
                if uncertain:
                    spans.extend((n, text) for n in hits)
                continue
            anchor = combined[2]
        number = None
        m = re.fullmatch(r"L?(\d+)", anchor)
        par = re.fullmatch(r"P?(\d+)(?::(.*))?" if mode == "nonempty_index" else r"P(\d+)(?::(.*))?", anchor)
        if m and mode == "absolute_line":
            number = int(m[1])
        elif par and mode in {"nonempty_index", "anchor_quote"}:
            nonempty = [n for n, s in lines.items() if s.strip()]
            pos = int(par[1]) - (0 if combined else chapter.nonempty_before)
            if 1 <= pos <= len(nonempty):
                number = nonempty[pos-1]
            if par[2]:
                hits = [n for n in hits if par[2] in lines[n]]
        elif mode == "anchor_quote":
            hits = [n for n in hits if anchor in lines[n]]
        if number in hits:
            spans.append((number, text))
        elif uncertain or (number is None and len(hits) == 1 and (not anchor or mode == "anchor_quote")):
            spans.extend((n, text) for n in hits)
    return spans


def pending_intents(nd):
    return list(_pending_wal(nd))


def read_json_file(path):
    return vs.strict_json_loads(read_utf8_strict(path))


def dump_json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode()


def dump_jsonl_bytes(rows):
    return b"".join((json.dumps(row, ensure_ascii=False, allow_nan=False)+"\n").encode() for row in rows)


def validate_novel_profile_doc(workspace, nd, doc):
    if not isinstance(doc, dict):
        raise UNTWError(EXIT_USAGE, "SCHEMA_ERROR", f"NOVEL_PROFILE validation failed for {nd / 'NOVEL_PROFILE.json'}: root payload must be a JSON object")
    data = vs.apply_legacy_defaults("NOVEL_PROFILE", doc)
    errs = vs.validate_document("NOVEL_PROFILE", data)
    if errs:
        raise UNTWError(EXIT_USAGE, "SCHEMA_ERROR", f"NOVEL_PROFILE validation failed for {nd / 'NOVEL_PROFILE.json'}: {errs[0]}", {"errors": errs})
    return data


def load_novel_profile(workspace, nd):
    path = assert_no_junction_escape(nd / "NOVEL_PROFILE.json", nd)
    try:
        raw = read_json_file(path)
    except UNTWError:
        raise
    except Exception as exc:
        raise UNTWError(EXIT_USAGE, "JSON_PARSE_ERROR", f"Malformed JSON in {path}: {exc}") from exc
    return validate_novel_profile_doc(workspace, nd, raw)


def load_batch_state(workspace, bd):
    doc = read_json_file(assert_no_junction_escape(bd/"BATCH_STATE.json",bd))
    doc = vs.apply_legacy_defaults("BATCH_STATE",doc)
    if "reserved_range" in doc:
        doc.setdefault("chapter_range",doc.pop("reserved_range"))
    doc.pop("chapters_hold",None)
    errors = vs.validate_document("BATCH_STATE",doc)
    if errors:
        raise UNTWError(EXIT_USAGE,"INVALID_BATCH_STATE",errors[0])
    if doc["batch_id"] != bd.name or doc["novel_id"] != bd.parents[1].name:
        raise UNTWError(EXIT_CONFLICT,"WRONG_BATCH",str(bd))
    return doc


def new_output(raw, root, workspace, *, novel_id=None, **kw):
    p = check_input_path(raw, workspace, novel_id=novel_id, allowed_root=root)
    if p.exists():
        raise UNTWError(EXIT_CONFLICT,"OUTPUT_EXISTS",str(p))
    return p


def commit_files(nd, history, *, operation, targets, expected_before=None, batch_id=None, **kw):
    writes = [(path, data) for path, data in targets if data is not None]
    deletes = [path for path, data in targets if data is None]
    return run_wal_transaction(nd, history, writes, op_name=operation, deletes=deletes, expected_before=expected_before, create_only=kw.get("create_only", False), created_dirs=kw.get('created_dirs'))


def run_cli_main(dispatch_fn: Callable[[list[str] | None], tuple[int, dict[str, Any], bool]], argv: list[str] | None = None, *, json_output=None) -> int:
    configure_utf8_stdio()
    as_json = "--json" in (argv if argv is not None else sys.argv[1:])
    try:
        rc, payload, emit_json_flag = dispatch_fn(argv)
        if emit_json_flag and json_output:
            sys.stdout.write(json_output(payload))
        else:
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
            sys.stdout.write(json_output(err_payload) if json_output else json.dumps(err_payload, ensure_ascii=False, indent=2) + "\n")
        else:
            sys.stderr.write(f"ERROR [{exc.code}] (exit {exc.exit_code}): {exc.message}\n")
        return exc.exit_code
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        return 1


def already_posted(row):
    return (str(row.get("posted", "")).strip().lower() == "true" or
            row.get("status") == "ADOPTED_EXTERNAL_POSTED" and
            bool(re.fullmatch(r"adopted_external:\s*\S.*", row.get("notes","").strip())))


def updated_map(nd, changes):
    """Keep legacy columns and posting evidence. Touch only supplied rows."""
    import csv, io
    path = assert_no_junction_escape(nd/"CHAPTER_MAP.csv",nd)
    text = read_utf8_strict(path)
    header = next(csv.reader(io.StringIO(text)))
    rows = {(r["edition_id"],int(r["canonical_chapter"])):r for r in load_chapter_map(nd)}
    for row in changes:
        key = (row["edition_id"],int(row["canonical_chapter"]))
        old = rows.get(key,{})
        if old.get("status")=="ADOPTED_EXTERNAL_POSTED":
            row["status"] = old["status"]
        if not old and "posted" in header:
            row.setdefault("posted", "false")
        rows[key] = {**old, **row}
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream,header,lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows.values())
    result = stream.getvalue()
    errors = vs.validate_chapter_map_csv_text(result)[1]
    if errors:
        raise UNTWError(EXIT_CONFLICT,"INVALID_MAP",errors[0])
    return path,result.encode()

OS_IGNORED_FILES = {"desktop.ini"}


def os_metadata(entry):
    if entry.name.casefold() not in OS_IGNORED_FILES:
        return False
    import stat
    st = entry.lstat()
    return stat.S_ISREG(st.st_mode) and not getattr(st,"st_file_attributes",0) & 1024 and st.st_nlink==1


def work_members(folder):
    return (entry for entry in folder.iterdir() if not os_metadata(entry))


def _rmdir_owned(root, folder):
    folder = assert_no_junction_escape(folder, root)
    original = folder.lstat()
    entries = list(folder.iterdir())
    if not all(os_metadata(p) for p in entries):
        raise OSError(errno.ENOTEMPTY, "Unowned directory entry", str(folder))
    for p in entries:
        assert_no_junction_escape(p, root)
        if not os_metadata(p):
            raise OSError(errno.EBUSY, "Metadata changed", str(p))
        if os.name == "nt" and p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
            p.chmod(stat.S_IWRITE)
        p.unlink()
    assert_no_junction_escape(folder, root)
    current = folder.lstat()
    if not os.path.samestat(original, current) or any(folder.iterdir()):
        raise OSError(errno.ENOTEMPTY, "Directory changed during cleanup", str(folder))
    if os.name == "nt" and current.st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
        folder.chmod(stat.S_IWRITE)
    folder.rmdir()


def unique_link(path):
    """Wait only for a transient extra link to the same regular file."""
    first = path.lstat()
    if not stat.S_ISREG(first.st_mode) or getattr(first, "st_file_attributes", 0) & 1024:
        return False
    if first.st_nlink == 1:
        return True
    if first.st_nlink < 2 or not first.st_ino:
        return False
    # Drive can hold an upload link for 2–8 s. Never trust a link by its name.
    deadline = time.monotonic() + 15
    delays = (0, .025, .050, .100, .150) + (.5,) * 30 if os.name == "nt" else (0,)
    for delay in delays:
        if delay:
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            time.sleep(min(delay, left))
        now = path.lstat()
        if (time.monotonic() > deadline or not os.path.samestat(first, now)
                or not stat.S_ISREG(now.st_mode) or getattr(now, "st_file_attributes", 0) & 1024):
            return False
        if now.st_nlink <= 1:
            return now.st_nlink == 1
    return False


def read_parts(folder, data, *, direct=False, verify=False):
    """Small Direct packs already are the reading copy. Bind every other part to its assignment."""
    lines = data.decode("utf-8").splitlines(True)
    if direct and len(data) <= 36000 and len(lines) <= 750:
        if any(folder.glob("read_part_*.md")):
            raise UNTWError(EXIT_CONFLICT, "READ_PART_MISMATCH", "Unexpected reading part")
        return []
    digest = sha256_bytes(data)
    parts, buf = [], bytearray()
    count = 0
    # Reserve the first physical line for provenance. Prefer whole lines.
    for line in lines:
        raw = line.encode()
        if buf and (count >= 749 or len(buf)+len(raw) > 35500):
            parts.append(bytes(buf))
            buf.clear()
            count = 0
        while len(raw) > 35500:
            cut = 35500
            while raw[cut] & 192 == 128:
                cut -= 1
            # Keep a base with its combining marks when a long paragraph spans files.
            previous = cut
            while cut and unicodedata.category(raw[cut:cut+4].decode("utf8","ignore")[0]).startswith("M"):
                cut -= 1
                while raw[cut] & 192 == 128:
                    cut -= 1
            cut = cut or previous
            if raw[cut-1:cut+1] == b"\r\n":
                cut -= 1
            parts.append(raw[:cut])
            raw = raw[cut:]
        buf.extend(raw)
        count += 1
    if buf:
        parts.append(bytes(buf))
    if not parts or b"".join(parts) != data:
        raise UNTWError(EXIT_CONFLICT, "READ_PART_MISMATCH", "Incomplete reading copy")
    files = []
    for i, body in enumerate(parts, 1):
        path = folder / f"read_part_{i:02d}.md"
        header = f"# {folder.name} {i}/{len(parts)} pack_sha={digest}\n".encode()
        expected = header + body
        if len(expected) > 36000:
            raise UNTWError(EXIT_CONFLICT, "READ_PART_MISMATCH", path.name)
        if not verify:
            atomic_write_bytes(path, expected, expected_before=None)
        assert_no_junction_escape(path, folder)
        if not path.is_file() or not unique_link(path) or path.read_bytes() != expected:
            raise UNTWError(EXIT_CONFLICT, "READ_PART_MISMATCH", path.name)
        files.append(str(path))
    if set(folder.glob("read_part_*.md")) != set(map(Path,files)):
        raise UNTWError(EXIT_CONFLICT, "READ_PART_MISMATCH", "Unexpected reading part")
    return files


# Only complete editorial labels. Literal game tags such as [OCR enabled] remain prose.
_EDITORIAL = re.compile(
    r"(?:unclear(?:\s*[:：].*)?|(?:missing|corrupt(?:ed)?|unreadable|damaged)\s+source"
    r"|source\s+(?:missing|corrupt(?:ed)?|unreadable|damaged)"
    r"|(?:đoạn này\s+)?(?:nguồn\s+(?:ocr\s+)?(?:hỏng(?: nặng)?|thiếu|lỗi|khuyết|không đọc được)"
    r"|(?:thiếu|lỗi|khuyết|hỏng)\s+nguồn|ocr\s+(?:hỏng(?: nặng)?|lỗi|error|failed|unreadable))"
    r"|原文(?:缺失|损坏|損壞|判読不能|欠落)|원문\s*(?:판독 불가|누락))(?:\s*[:：].*)?", re.I)
_BRACKETED = re.compile(r"\[([^\[\]\r\n]+)\]|［([^［］\r\n]+)］|【([^【】\r\n]+)】")


def find_editorial_placeholders(text):
    """Line numbers in visible material, before removing bracket markup."""
    if not any(opener in text for opener in "[［【"):
        return []
    return [i for i,line in enumerate(text.splitlines(),1)
            if any(_EDITORIAL.fullmatch(m[m.lastindex].strip()) for m in _BRACKETED.finditer(line))]


def check_editorial(text, *, manual=False, chapter=None):
    lines = find_editorial_placeholders(text)
    if not lines:
        return []
    issue = dict(check="EDITORIAL_PLACEHOLDER", count=len(lines), line_samples=lines[:10])
    if chapter is not None:
        issue["chapter"] = chapter
    if manual:
        return [dict(issue, action="Remove editorial labels in W4 before acceptance")]
    raise UNTWError(EXIT_CONFLICT, issue["check"], f"EDITORIAL_PLACEHOLDER: {issue}", issue)


def paragraph_spacing(profile, pairs):
    """Compare only aligned, nonempty lines inside each chapter. Never edit text."""
    from core.workflow.helpers.inline_notes import without_note_markup
    findings = []
    missing = uncertain = 0
    examples, review = [], []
    for chapter, source, target in pairs:
        forms = {}
        original = [x for x in source.splitlines() if x.strip()]
        body = [x for x in without_note_markup(target,body=True).splitlines() if x.strip()]
        for j, text in enumerate(body):
            paired = original[j] if len(original)==len(body) else ""
            for label, pattern in (
                ("repeated dots",r"\.{4,}|…{3,}"),
                ("dangling punctuation",r"^\s*[,，;；:：。.!?]\s*$"),
                ("embedded marker",r"(?<=\w)[@#©¤§�](?=\w)"),
                ("joined dialogue",r'[”」』][“「『]'),
                ("reversed brackets",r'^\s*[)\]】]'),
            ):
                if re.search(pattern,text) and not re.search(pattern,paired):
                    forms.setdefault(label,[]).append(j+1)
        if forms:
            findings.append(dict(chapter=chapter,paragraphs=forms))
        if profile.get("blank_line_policy") != "single_blank_between_paragraphs":
            continue
        left, right = ([i for i, line in enumerate(text.splitlines(), 1) if line.strip()]
                       for text in (source, target))
        if len(left) != len(right):
            uncertain += 1
            if len(review) < 5:
                review.append(chapter)
            continue
        for i in range(1, len(right)):
            if left[i] > left[i-1] + 1 and right[i] == right[i-1] + 1:
                missing += 1
                if len(examples) < 5:
                    examples.append({"chapter": chapter, "before_line_in_slice": right[i]})
    alerts = {"form_review":findings} if findings else {}
    if not (missing or uncertain):
        return alerts
    return {**alerts, "spacing_review": {"missing": missing, "examples": examples,
                               "unaligned": uncertain, "review_chapters": review}}


def _reading_radar(row):
    if not isinstance(row,dict) or row.get("check") != "w4_watchlist_hit" or not row.get("source_chapter_lines"):
        return row
    if row.get("check_exceptions") or "chapter_id" not in row or "detail" not in row:
        return row
    lines = ",".join(map(str,row["source_chapter_lines"]))
    return (f"C{row['chapter_id']} watchlist {row.get('severity','')} · source lines in chapter "
            f"{lines} · {row['detail']} · {row.get('snippet','')}")


def scene_text(pack, *, numbered=False):
    """Resolve shared indices before presentation. Native scenes only carry target text."""
    def render(value):
        return value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,separators=(",",":"))
    rows = []
    for key,val in pack.items():
        if key in ("chapters","items","shared_terms"):
            continue
        # Keep the ordered JSON array, but let reading parts break between findings.
        if key == "radar" and isinstance(val,list) and val:
            rows.append("radar: [\n" + ",\n".join(json.dumps(_reading_radar(x),ensure_ascii=False,separators=(",",":")) for x in val) + "\n]")
        else:
            rows.append(f"{key}: {render(val)}")
    refs = {}
    for n,scene in pack["chapters"].items():
        for idx in scene.get("terms",[]):
            if type(idx) is int:
                if not 0 <= idx < len(pack["shared_terms"]):
                    raise UNTWError(EXIT_CONFLICT,"READ_PART_MISMATCH","Invalid shared term index")
                refs.setdefault(idx,[]).append(str(n))
    rows.extend("C"+",".join(chapters)+" · "+render(pack["shared_terms"][idx]) for idx,chapters in refs.items())
    for n,scene in pack["chapters"].items():
        rows.append(f"\n## C{n}")
        for key,val in scene.items():
            if key == "terms":
                rows.extend(render(v) for v in val if type(v) is not int)
            elif key in ("source","target","context_only"):
                if numbered and key in ("source","target"):
                    val = "".join(f"[L{j}] {line}" for j,line in enumerate(val.splitlines(True),scene[key+"_line"]))
                rows.append(f"### {key} {scene.get(key+'_line','')}\n{val}")
            elif val or val == 0:
                rows.append(f"{key}: {render(val)}")
    return "\n".join(rows)+"\n"


def merged_hint(bd, digest):
    # A stale merge from another attempt is not evidence of a disposable copy.
    path = bd / "staging" / f"merged_{digest[:16]}.txt"
    try:
        assert_no_junction_escape(path, bd)
        if path.is_file() and path.lstat().st_nlink == 1 and sha256_file(path) == digest:
            return {"temp_merged_files": [path.name]}
    except (OSError, UNTWError):
        pass
    return {}


def _release_owned(root, stage, owned):
    """Retry only a still-identical, journal-bound payload after publication."""
    for src, digest in owned:
        if not digest:
            continue
        try:
            assert_no_junction_escape(src, root)
            first = src.lstat()
            for attempt in range(3):
                try:
                    if _wal_hash(root, src) != digest:
                        break
                    assert_no_junction_escape(src, root)
                    now = src.lstat()
                    if (os.path.samestat(first, now) and now.st_nlink == 1 and stat.S_ISREG(now.st_mode)
                            and not getattr(now,"st_file_attributes",0) & 1024):
                        src.unlink()
                    break
                except PermissionError:
                    if attempt == 2:
                        break
                    time.sleep(.05)
        except (OSError, UNTWError):
            continue
    with contextlib.suppress(OSError, UNTWError):
        original = stage.lstat()
        for attempt in range(3):
            try:
                if os.path.samestat(original, stage.lstat()):
                    _rmdir_owned(root, stage)
                break
            except PermissionError:
                if attempt == 2:
                    break
                time.sleep(.05)
    if os.path.lexists(stage):
        print(f"WAL_STAGE_RETAINED: {stage.name}. Verify before cleanup.", file=sys.stderr)


def _link_detail(path, started):
    try:
        info = path.lstat()
        attrs = f"nlink={info.st_nlink}, reparse={bool(getattr(info,'st_file_attributes',0) & 1024)}"
    except OSError:
        attrs = "unavailable"
    return f"{path.name} ({attrs}, elapsed={time.monotonic()-started:.3f}s)"

def pinned_delivery(state):
    """Earlier Direct builds could assign a label without issuing any files."""
    return bool(state.get("delivery_files") or (state.get("delivery_id") and not state.get("w2_verified")))


def trim_scene_edges(body: str, *, head=True, tail=True) -> tuple[str,int]:
    """Return trimmed text and the shift in nonempty-line image anchors."""
    lines = body.splitlines(keepends=True)
    used = [i for i,line in enumerate(lines) if line.strip()]
    if len(used)<2 or re.search(r"(?im)^\s*(?:```|~~~|>|!\[|\[.*?\]:)|<img\b", body) or body.count("“")!=body.count("”") or body.count('"')%2:
        return body,0
    def orphan(i,j):
        adjacent = lines[used[j]]
        return (re.fullmatch(r"(?:[*＊]\s*){3}|-{3,}|─{3,}|={3,}",lines[used[i]].strip())
                and "[[note:" not in adjacent.lower() and any(ch.isalnum() for ch in adjacent))
    first = bool(head and orphan(0,1))
    last = bool(tail and orphan(-1,-2))
    return "".join(lines[used[0]+1 if first else 0:used[-1] if last else None]),int(first)


def trim_orphan_scene(body: str) -> str:
    return trim_scene_edges(body)[0]


def format_hako_body(text: str) -> str:
    """Format prose only. Preserve protected spans and original line endings."""
    pattern = re.compile(
        # A bare tilde line separates scenes. Only a labeled tilde fence opens code.
        r"(?ims)^[ \t]*(~{3,}(?=[ \t]*[^\s~])|\x60{3,})[^\r\n]*\r?\n.*?^[ \t]*\1[ \t]*(?=\r?$)"
        r"|\[\[note:.*?\]\]|\[note\d+\]|<!--.*?-->|<(?:/|!|\?)?[a-z][^<>\r\n]*>"
        r"|https?://[^\s‘’“”]+|\x60[^\n\x60]*\x60"
        r"|(?P<stars>^[ \t]*\*{3,}[ \t]*(?=\r?$))|“‘|’”")
    def render(match):
        if match["stars"]:
            return "* * *"
        return {"“‘":"“ ‘","’”":"’ ”"}.get(match[0],match[0])
    return pattern.sub(render,text)

def normalize_term_fields(item):
    """Resolve legacy names before comparing proposals or applying an edit."""
    term = item["term"] if isinstance(item.get("term"), dict) else item
    for key, aliases in (("source", ("term_source", "term_cn")), ("target", ("proposed_target",)),
                         ("source_variants", ("variants",))):
        for obj in ([item,term] if item is not term else [term]):
            for alias in (key,*aliases):
                if obj is not term and alias=="target" and obj.get(alias)=="MASTER_GLOSSARY.json":
                    continue
                if alias not in obj:
                    continue
                value = obj.pop(alias)
                if key in term and term[key] != value:
                    raise UNTWError(EXIT_USAGE,"CONFLICTING_TERM_FIELDS",f"Conflicting {key} and {alias}")
                term[key] = value
    return term


def normalize_proposal(row, filename):
    if row.get("op") == "master_adjustment":
        row["op"] = "adjust_master"
    term = normalize_term_fields(row)
    pack = str(row.get("pack") or row.get("proposal_pack") or filename).strip()
    qa = str(row.get("qa_id") or term.get("qa_id") or "").strip()
    if not qa:
        identity = {k:v for k,v in {**row,**term}.items()
                    if k not in {"term","proposal_pack","pack","qa_id","chapters","source_variants"}}
        qa = "q-" + sha256_bytes(json.dumps(identity,sort_keys=True,ensure_ascii=False).encode())[:16]
    row.update(pack=pack, qa_id=qa)
    return term

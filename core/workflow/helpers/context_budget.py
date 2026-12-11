"""Pure-stdlib one-call context-budget analyzer for Main and subagent sessions.

Zero external dependencies, zero daemons, zero DBs, zero MCPs, zero network calls,
zero undocumented local RPC probing, zero mtime session guessing, zero prose export.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

DEFAULT_TAIL_BYTES = 32768
DEFAULT_MAX_TAIL_BYTES = 524288
DEFAULT_MAX_SCAN_BYTES = 32 * 1024 * 1024
DEFAULT_BYTES_PER_TOKEN = 3.5
DEFAULT_OVERHEAD_TOKENS = 4000
DEFAULT_RESERVE_TOKENS = 32000
DEFAULT_TARGET_UTILIZATION = 0.75
DEFAULT_STALE_AFTER_SEC = 7200

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_VALID_RUNTIMES = frozenset({"auto", "antigravity", "codex", "claude", "opencode"})
_VALID_ROLES = frozenset({"main", "worker"})
_CHECKPOINT_TYPES = frozenset({"CHECKPOINT", "COMPACTION", "CONTEXT_COMPACTION", "COMPACT_BOUNDARY"})

_FAST_SCAN_MARKERS: tuple[bytes, ...] = (
    b"checkpoint",
    b"compaction",
    b"compact_boundary",
    b"planner_response",
    b"input_tokens",
    b"last_token_usage",
    b"cache_read_input_tokens",
    b"cache_creation_input_tokens",
    b'"tokens"',
)


def _is_strict_nonneg_int(val: Any) -> bool:
    return type(val) is int and val >= 0


def _is_strict_pos_int(val: Any) -> bool:
    return type(val) is int and val > 0


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        st = path.lstat()
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & 0x400)


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _validate_session_id(session_id: str) -> str:
    sid = str(session_id or "").strip()
    if not sid or ".." in sid or not _SESSION_ID_RE.fullmatch(sid):
        raise ValueError(f"invalid session_id: {session_id!r}")
    return sid


def _resolve_antigravity_base(app_data_dir: str | Path | None = None) -> Path:
    if app_data_dir is not None and str(app_data_dir).strip():
        return Path(app_data_dir)
    env_dir = os.environ.get("ANTIGRAVITY_APP_DATA_DIR", "").strip()
    return Path(env_dir) if env_dir else (Path.home() / ".gemini" / "antigravity")


def _resolve_antigravity_log(session_id: str, app_data_dir: str | Path | None = None) -> Path:
    sid = _validate_session_id(session_id)
    base = _resolve_antigravity_base(app_data_dir)
    return base / "brain" / sid / ".system_generated" / "logs" / "transcript.jsonl"


def _path_has_reparse_or_escape(target_path: Path, boundary_root: Path | None = None) -> bool:
    """Reject symlinks/junctions on target or ancestor path components and verify containment."""
    if _is_reparse_or_symlink(target_path):
        return True
    if boundary_root is not None:
        if _is_reparse_or_symlink(boundary_root):
            return True
        try:
            rel_parts = target_path.relative_to(boundary_root).parts
        except ValueError:
            return True
        cur = boundary_root
        for part in rel_parts:
            cur = cur / part
            if _is_reparse_or_symlink(cur):
                return True
        try:
            root_real = os.path.realpath(boundary_root)
            target_real = os.path.realpath(target_path)
            if os.path.commonpath([root_real, target_real]) != root_real:
                return True
        except (OSError, ValueError):
            return True
    else:
        abs_target = Path(os.path.abspath(str(target_path)))
        darwin_os_links = {"/var", "/tmp", "/etc"} if sys.platform == "darwin" else set()
        parts = abs_target.parts
        if parts:
            cur = Path(parts[0])
            for part in parts[1:]:
                cur = cur / part
                if darwin_os_links and str(cur) in darwin_os_links:
                    continue
                if _is_reparse_or_symlink(cur):
                    return True
    return False


def _read_bounded_tail(
    path: Path,
    *,
    tail_bytes: int,
) -> tuple[list[str], bool, bool, int, tuple[int, int], tuple[int, int]]:
    """Read up to tail_bytes from end of path safely without exporting full logs.

    Returns (complete_lines, partial_tail_line, concurrent_drift, file_size, stat_before, stat_after).
    """
    st_before = path.lstat()
    if stat.S_ISLNK(st_before.st_mode) or (getattr(st_before, "st_file_attributes", 0) & 0x400):
        raise ValueError(f"symlink or reparse point rejected: {path}")
    if not stat.S_ISREG(st_before.st_mode):
        raise ValueError(f"not a regular file: {path}")

    size_before = st_before.st_size
    mtime_before = st_before.st_mtime_ns
    stat_before = (size_before, mtime_before)
    if size_before == 0:
        return [], False, False, 0, stat_before, stat_before

    read_size = min(size_before, max(1, int(tail_bytes)))
    offset = size_before - read_size
    prev_is_newline = True
    with path.open("rb") as fh:
        if offset > 0:
            fh.seek(offset - 1)
            prev_is_newline = fh.read(1) == b"\n"
        else:
            fh.seek(0)
        chunk = fh.read(read_size)

    st_after = path.lstat()
    stat_after = (st_after.st_size, st_after.st_mtime_ns)
    drift = stat_after != stat_before

    text = chunk.decode("utf-8", errors="replace")
    raw_lines = text.splitlines()
    if offset > 0 and not prev_is_newline and raw_lines:
        raw_lines = raw_lines[1:]

    partial_tail = False
    if raw_lines and not chunk.endswith((b"\n", b"\r")):
        try:
            json.loads(raw_lines[-1])
        except Exception:
            partial_tail = True
            raw_lines = raw_lines[:-1]
    return raw_lines, partial_tail, drift, size_before, stat_before, stat_after


def _extract_record(obj: dict[str, Any], requested_runtime: str) -> dict[str, Any] | None:
    """Parse one JSONL line into a normalized event dict (never includes prose)."""
    rec_type = str(obj.get("type") or obj.get("event") or obj.get("kind") or "").strip()
    subtype = str(obj.get("subtype") or "").strip()
    source = str(obj.get("source") or obj.get("role") or "").strip()
    status = str(obj.get("status") or "").strip()
    created_at = obj.get("created_at") or obj.get("timestamp") or obj.get("ts")
    step_index = obj.get("step_index")
    if step_index is not None and not _is_strict_nonneg_int(step_index):
        step_index = None

    # 1. Antigravity / Claude / generic CHECKPOINT / COMPACTION / compact_boundary invalidation event
    if rec_type.upper() in _CHECKPOINT_TYPES or subtype.upper() in _CHECKPOINT_TYPES:
        return {
            "kind": "checkpoint",
            "runtime": "antigravity" if requested_runtime == "auto" else requested_runtime,
            "step_index": step_index,
            "created_at": created_at,
        }

    # 2. Antigravity PLANNER_RESPONSE
    if requested_runtime in {"auto", "antigravity"} and (
        rec_type == "PLANNER_RESPONSE" or (source == "MODEL" and "input_tokens" in obj and "cache_read_tokens" in obj)
    ):
        if status and status != "DONE":
            return {
                "kind": "pending",
                "runtime": "antigravity",
                "step_index": step_index,
                "created_at": created_at,
            }
        inp = obj.get("input_tokens")
        cache_read = obj.get("cache_read_tokens", 0)
        out = obj.get("output_tokens", 0)
        if not (_is_strict_nonneg_int(inp) and _is_strict_nonneg_int(cache_read) and _is_strict_nonneg_int(out)):
            return {
                "kind": "invalid_counter",
                "runtime": "antigravity",
                "step_index": step_index,
                "created_at": created_at,
            }
        return {
            "kind": "measured",
            "runtime": "antigravity",
            "model": str(obj.get("model") or "").strip() or None,
            "cache_semantics": "disjoint",
            "input_tokens": inp,
            "cache_read_tokens": cache_read,
            "output_tokens": out,
            "request_tokens": inp + cache_read,
            "step_index": step_index,
            "created_at": created_at,
        }

    # 3. Codex JSONL (last_token_usage only; NEVER cumulative total_token_usage)
    if requested_runtime in {"auto", "codex"}:
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
        info = payload.get("info") if isinstance(payload.get("info"), dict) else None
        usage = None
        if info and isinstance(info.get("last_token_usage"), dict):
            usage = info["last_token_usage"]
        elif rec_type in {"response.completed", "turn.completed"} and isinstance(payload.get("usage"), dict):
            usage = payload["usage"]
        elif isinstance(obj.get("last_token_usage"), dict):
            usage = obj["last_token_usage"]
        if isinstance(usage, dict) and "input_tokens" in usage:
            inp = usage.get("input_tokens")
            cached = usage.get("cached_input_tokens", 0)
            out = usage.get("output_tokens", 0)
            if not (_is_strict_nonneg_int(inp) and _is_strict_nonneg_int(cached) and _is_strict_nonneg_int(out)):
                return {
                    "kind": "invalid_counter",
                    "runtime": "codex",
                    "step_index": step_index,
                    "created_at": created_at,
                }
            if cached > inp:
                return {
                    "kind": "cache_mismatch",
                    "runtime": "codex",
                    "step_index": step_index,
                    "created_at": created_at,
                }
            model_cap = info.get("model_context_window") if isinstance(info, dict) else None
            if not _is_strict_pos_int(model_cap):
                model_cap = None
            return {
                "kind": "measured",
                "runtime": "codex",
                "model": str(payload.get("model") or obj.get("model") or "").strip() or None,
                "cache_semantics": "subset",
                "input_tokens": inp,
                "cache_read_tokens": cached,
                "output_tokens": out,
                "request_tokens": inp,
                "reported_cap": model_cap,
                "step_index": step_index,
                "created_at": created_at,
            }

    # 4. Claude Code JSONL (message.usage with cache_read_input_tokens / cache_creation_input_tokens)
    if requested_runtime in {"auto", "claude"}:
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
        usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else None
        if isinstance(usage, dict) and (
            "cache_read_input_tokens" in usage or "cache_creation_input_tokens" in usage
        ):
            inp = usage.get("input_tokens")
            c_read = usage.get("cache_read_input_tokens", 0)
            c_create = usage.get("cache_creation_input_tokens", 0)
            out = usage.get("output_tokens", 0)
            if not (
                _is_strict_nonneg_int(inp)
                and _is_strict_nonneg_int(c_read)
                and _is_strict_nonneg_int(c_create)
                and _is_strict_nonneg_int(out)
            ):
                return {
                    "kind": "invalid_counter",
                    "runtime": "claude",
                    "step_index": step_index,
                    "created_at": created_at,
                }
            return {
                "kind": "measured",
                "runtime": "claude",
                "model": str(msg.get("model") or obj.get("model") or "").strip() or None,
                "cache_semantics": "disjoint",
                "input_tokens": inp,
                "cache_read_tokens": c_read + c_create,
                "output_tokens": out,
                "request_tokens": inp + c_read + c_create,
                "step_index": step_index,
                "created_at": created_at,
            }

    # 5. OpenCode JSONL (tokens.{input, cache.{read, write}})
    if requested_runtime in {"auto", "opencode"} and isinstance(obj.get("tokens"), dict):
        toks = obj["tokens"]
        if "input" in toks:
            inp = toks.get("input")
            cache_obj = toks.get("cache") if isinstance(toks.get("cache"), dict) else {}
            c_read = cache_obj.get("read", 0)
            c_write = cache_obj.get("write", 0)
            out = toks.get("output", 0)
            if not (
                _is_strict_nonneg_int(inp)
                and _is_strict_nonneg_int(c_read)
                and _is_strict_nonneg_int(c_write)
                and _is_strict_nonneg_int(out)
            ):
                return {
                    "kind": "invalid_counter",
                    "runtime": "opencode",
                    "step_index": step_index,
                    "created_at": created_at,
                }
            return {
                "kind": "measured",
                "runtime": "opencode",
                "model": str(obj.get("model") or obj.get("modelID") or "").strip() or None,
                "cache_semantics": "disjoint",
                "input_tokens": inp,
                "cache_read_tokens": c_read + c_write,
                "output_tokens": out,
                "request_tokens": inp + c_read + c_write,
                "step_index": step_index,
                "created_at": created_at,
            }

    return None


def _line_has_scan_marker(raw_line: bytes) -> bool:
    low = raw_line.lower()
    for marker in _FAST_SCAN_MARKERS:
        if marker in low:
            return True
    return False


def _scan_compaction_history(
    path: Path,
    *,
    requested_runtime: str,
    max_scan_bytes: int,
) -> dict[str, Any]:
    """Stream up to max_scan_bytes from EOF to detect historical compactions and pre-compaction peaks.

    Zero prose export; bounded memory; safe under concurrent writes and partial trailing lines.
    """
    st_before = path.lstat()
    if stat.S_ISLNK(st_before.st_mode) or (getattr(st_before, "st_file_attributes", 0) & 0x400):
        raise ValueError(f"symlink or reparse point rejected: {path}")
    if not stat.S_ISREG(st_before.st_mode):
        raise ValueError(f"not a regular file: {path}")

    size_before = st_before.st_size
    mtime_before = st_before.st_mtime_ns
    stat_before = (size_before, mtime_before)
    scan_limit = int(max_scan_bytes)
    if scan_limit <= 0:
        raise ValueError("max_scan_bytes must be > 0")
    if size_before == 0:
        return {
            "compactions_observed": 0,
            "latest_compaction_step_index": None,
            "latest_compaction_at": None,
            "latest_compaction_peak": None,
            "latest_compaction_runtime": None,
            "latest_compaction_model": None,
            "compaction_scan_scope": "FULL_FILE",
            "compaction_scanned_bytes": 0,
            "file_size_bytes": 0,
            "earlier_compaction_unscanned": False,
            "all_seen_models": set(),
            "all_seen_runtimes": set(),
            "drift": False,
            "stat_before": stat_before,
            "stat_after": stat_before,
        }

    earlier_unscanned = size_before > scan_limit
    scanned_bytes = scan_limit if earlier_unscanned else size_before
    offset = size_before - scanned_bytes
    scan_scope = "BOUNDED_TAIL" if earlier_unscanned else "FULL_FILE"

    compactions_observed = 0
    latest_compaction_step_index: int | None = None
    latest_compaction_at: str | None = None
    latest_compaction_peak: int | None = None
    latest_compaction_runtime: str | None = None
    latest_compaction_model: str | None = None

    cur_seg_runtime: str | None = None
    cur_seg_model: str | None = None
    cur_seg_peak: int | None = None
    all_seen_models: set[str] = set()
    all_seen_runtimes: set[str] = set()

    with path.open("rb") as fh:
        drop_first = False
        if offset > 0:
            fh.seek(offset - 1)
            drop_first = fh.read(1) != b"\n"
        else:
            fh.seek(0)

        remaining = scanned_bytes
        buf = b""
        chunk_size = 262144  # 256 KiB streaming buffer
        first_line_pending = drop_first

        def _process_raw_line(line_bytes: bytes) -> None:
            nonlocal compactions_observed, latest_compaction_step_index, latest_compaction_at
            nonlocal latest_compaction_peak, latest_compaction_runtime, latest_compaction_model
            nonlocal cur_seg_runtime, cur_seg_model, cur_seg_peak
            if not line_bytes or not _line_has_scan_marker(line_bytes):
                return
            try:
                obj = json.loads(line_bytes.decode("utf-8", errors="replace"))
            except Exception:
                return
            if not isinstance(obj, dict):
                return
            ev = _extract_record(obj, requested_runtime)
            if ev is None:
                return
            kind = ev["kind"]
            if kind == "measured":
                ev_rt = ev.get("runtime")
                ev_model = ev.get("model")
                ev_tok = ev["request_tokens"]
                if ev_rt:
                    all_seen_runtimes.add(ev_rt)
                if ev_model:
                    all_seen_models.add(ev_model)
                if cur_seg_peak is not None and (ev_rt != cur_seg_runtime or ev_model != cur_seg_model):
                    cur_seg_runtime = ev_rt
                    cur_seg_model = ev_model
                    cur_seg_peak = ev_tok
                else:
                    cur_seg_runtime = ev_rt
                    cur_seg_model = ev_model
                    cur_seg_peak = ev_tok if cur_seg_peak is None else max(cur_seg_peak, ev_tok)
            elif kind == "checkpoint":
                compactions_observed += 1
                latest_compaction_step_index = ev.get("step_index")
                latest_compaction_at = ev.get("created_at")
                latest_compaction_peak = cur_seg_peak
                latest_compaction_runtime = cur_seg_runtime
                latest_compaction_model = cur_seg_model
                cur_seg_runtime = None
                cur_seg_model = None
                cur_seg_peak = None

        while remaining > 0:
            data = fh.read(min(chunk_size, remaining))
            if not data:
                break
            remaining -= len(data)
            buf += data
            parts = buf.split(b"\n")
            buf = parts.pop()
            for part in parts:
                if first_line_pending:
                    first_line_pending = False
                    continue
                _process_raw_line(part)

        if buf and not first_line_pending:
            _process_raw_line(buf)

    st_after = path.lstat()
    stat_after = (st_after.st_size, st_after.st_mtime_ns)
    drift = stat_after != stat_before

    return {
        "compactions_observed": compactions_observed,
        "latest_compaction_step_index": latest_compaction_step_index,
        "latest_compaction_at": latest_compaction_at,
        "latest_compaction_peak": latest_compaction_peak,
        "latest_compaction_runtime": latest_compaction_runtime,
        "latest_compaction_model": latest_compaction_model,
        "compaction_scan_scope": scan_scope,
        "compaction_scanned_bytes": scanned_bytes,
        "file_size_bytes": size_before,
        "earlier_compaction_unscanned": earlier_unscanned,
        "all_seen_models": all_seen_models,
        "all_seen_runtimes": all_seen_runtimes,
        "drift": drift,
        "stat_before": stat_before,
        "stat_after": stat_after,
    }


def _compute_next_workload(
    *,
    next_files: tuple[str | Path, ...] | list[str | Path],
    next_units: int,
    unit_bytes: int,
    unit_tokens: int,
    bytes_per_token: float,
    overhead_tokens: int,
) -> tuple[dict[str, Any], list[str]]:
    flags: list[str] = []
    bpt = float(bytes_per_token)
    if not math.isfinite(bpt) or bpt <= 0:
        raise ValueError("bytes_per_token must be > 0")
    files_bytes = 0
    missing_files = 0
    for raw_p in next_files or ():
        p = Path(raw_p)
        if not p.is_file() or _is_reparse_or_symlink(p):
            missing_files += 1
            continue
        files_bytes += p.stat().st_size
    if missing_files:
        flags.append(f"MISSING_NEXT_FILES:{missing_files}")
    files_tokens = int(math.ceil(files_bytes / bpt)) if files_bytes > 0 else 0

    req_units = max(0, int(next_units or 0))
    if int(unit_tokens or 0) > 0:
        per_unit_tokens = int(unit_tokens)
    elif int(unit_bytes or 0) > 0:
        per_unit_tokens = int(math.ceil(int(unit_bytes) / bpt))
    else:
        per_unit_tokens = 0
    units_total_tokens = req_units * per_unit_tokens
    overhead = max(0, int(overhead_tokens or 0)) if (files_tokens or units_total_tokens) else 0
    total_next = files_tokens + units_total_tokens + overhead
    return (
        {
            "files_bytes": files_bytes,
            "files_tokens": files_tokens,
            "requested_units": req_units,
            "unit_tokens": per_unit_tokens,
            "overhead_tokens": overhead,
            "total_next_tokens": total_next,
        },
        flags,
    )


def _empty_observability_fields() -> dict[str, Any]:
    return {
        "compactions_observed": 0,
        "historical_compaction_detected": False,
        "latest_compaction_step_index": None,
        "latest_compaction_at": None,
        "pre_compaction_peak_tokens": None,
        "idle_seconds": None,
        "projected_total_tokens": None,
        "payload_to_context_ratio": None,
        "compaction_scan_scope": None,
        "compaction_scanned_bytes": 0,
        "file_size_bytes": 0,
        "earlier_compaction_unscanned": False,
    }


def analyze_session(
    *,
    session_id: str | None = None,
    log_file: str | Path | None = None,
    runtime: str = "auto",
    app_data_dir: str | Path | None = None,
    tail_bytes: int = DEFAULT_TAIL_BYTES,
    max_tail_bytes: int = DEFAULT_MAX_TAIL_BYTES,
    max_scan_bytes: int = DEFAULT_MAX_SCAN_BYTES,
    next_files: tuple[str | Path, ...] | list[str | Path] = (),
    next_units: int = 0,
    unit_bytes: int = 0,
    unit_tokens: int = 0,
    bytes_per_token: float = DEFAULT_BYTES_PER_TOKEN,
    overhead_tokens: int = DEFAULT_OVERHEAD_TOKENS,
    recent_growth_tokens: int | None = None,
    reserve_tokens: int = DEFAULT_RESERVE_TOKENS,
    effective_cap: int | None = None,
    target_utilization: float = DEFAULT_TARGET_UTILIZATION,
    role: str = "main",
    reuses_so_far: int = 0,
    stale_after_sec: int = DEFAULT_STALE_AFTER_SEC,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Measure one scoped session and compute actionable allocation/rotation in one call."""
    rt = str(runtime or "auto").strip().lower()
    if rt not in _VALID_RUNTIMES:
        raise ValueError(f"unsupported runtime: {runtime!r}")
    role_norm = str(role or "main").strip().lower()
    if role_norm not in _VALID_ROLES:
        raise ValueError(f"unsupported role: {role!r}")
    if effective_cap is not None and not _is_strict_pos_int(effective_cap):
        raise ValueError("effective_cap must be a positive integer when provided")
    if not (0.1 <= float(target_utilization) <= 0.98):
        raise ValueError("target_utilization must be in [0.1, 0.98]")
    if not _is_strict_pos_int(max_scan_bytes):
        raise ValueError("max_scan_bytes must be a positive integer")

    workload, wl_flags = _compute_next_workload(
        next_files=next_files,
        next_units=next_units,
        unit_bytes=unit_bytes,
        unit_tokens=unit_tokens,
        bytes_per_token=bytes_per_token,
        overhead_tokens=overhead_tokens,
    )
    flags: set[str] = set(wl_flags)

    # Resolve target log strictly by explicit ID, explicit log_file, or ANTIGRAVITY_CONVERSATION_ID.
    # NEVER guess by newest mtime and NEVER scan unrelated sessions.
    resolved_sid = session_id
    target_path: Path | None = None
    boundary_root: Path | None = None
    id_source = "explicit_log_file"
    if log_file is not None and str(log_file).strip():
        target_path = Path(log_file)
        if app_data_dir is not None and str(app_data_dir).strip():
            boundary_root = _resolve_antigravity_base(app_data_dir)
        if resolved_sid:
            resolved_sid = _validate_session_id(resolved_sid)
        else:
            resolved_sid = target_path.stem
    else:
        if not resolved_sid:
            env_sid = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
            if env_sid:
                resolved_sid = env_sid
                id_source = "env_antigravity_conversation_id"
        else:
            id_source = "explicit_session_id"

        if not resolved_sid:
            flags.add("SESSION_IDENTITY_MISSING")
            return {
                "status": "UNKNOWN",
                "session_id": None,
                "runtime": rt,
                "model": None,
                "cache_semantics": "unknown",
                "latest_request_tokens": None,
                "peak_request_tokens": None,
                "recent_step_growth_tokens": recent_growth_tokens,
                "measured_turns_in_tail": 0,
                "checkpoint_detected": False,
                **_empty_observability_fields(),
                "effective_cap": effective_cap,
                "headroom_tokens": None,
                "headroom_pct": None,
                "next_workload_estimate": workload,
                "safe_units_estimate": None,
                "reuse_recommendation": "REVIEW_SCOPE",
                "action": "REVIEW_SCOPE",
                "basis": "no_session_identity",
                "uncertainty_flags": sorted(flags),
                "reason": "No session_id or ANTIGRAVITY_CONVERSATION_ID provided; refusing mtime fallback.",
            }
        resolved_sid = _validate_session_id(resolved_sid)
        boundary_root = _resolve_antigravity_base(app_data_dir)
        target_path = _resolve_antigravity_log(resolved_sid, app_data_dir=app_data_dir)

    if _path_has_reparse_or_escape(target_path, boundary_root) or not target_path.exists() or not target_path.is_file():
        flags.add("TRANSCRIPT_NOT_FOUND")
        return {
            "status": "UNKNOWN",
            "session_id": resolved_sid,
            "runtime": rt,
            "model": None,
            "cache_semantics": "unknown",
            "latest_request_tokens": None,
            "peak_request_tokens": None,
            "recent_step_growth_tokens": recent_growth_tokens,
            "measured_turns_in_tail": 0,
            "checkpoint_detected": False,
            **_empty_observability_fields(),
            "effective_cap": effective_cap,
            "headroom_tokens": None,
            "headroom_pct": None,
            "next_workload_estimate": workload,
            "safe_units_estimate": None,
            "reuse_recommendation": "REVIEW_SCOPE",
            "action": "REVIEW_SCOPE",
            "basis": f"{id_source}:missing_transcript",
            "uncertainty_flags": sorted(flags),
            "reason": "Scoped transcript file is missing or not a regular file.",
        }

    # Streaming bounded scan for historical compactions & pre-compaction peaks (up to max_scan_bytes)
    hist = _scan_compaction_history(target_path, requested_runtime=rt, max_scan_bytes=max_scan_bytes)
    if hist["drift"]:
        flags.add("CONCURRENT_WRITE_DRIFT")
    if hist["earlier_compaction_unscanned"]:
        flags.add("PARTIAL_SCAN_EARLIER_COMPACTION_UNKNOWN")
    compactions_observed = int(hist["compactions_observed"])
    historical_compaction_detected = compactions_observed > 0

    def _build_obs_fields(
        *,
        detected_runtime_val: str | None,
        latest_model_val: str | None,
        idle_sec: float | None,
        proj_total: int | None,
        payload_ratio: float | None,
    ) -> dict[str, Any]:
        pre_peak: int | None = None
        if compactions_observed > 0:
            hist_rt = hist["latest_compaction_runtime"]
            hist_mod = hist["latest_compaction_model"]
            if latest_model_val is not None:
                if hist_mod == latest_model_val and hist_rt == detected_runtime_val:
                    pre_peak = hist["latest_compaction_peak"]
            else:
                if detected_runtime_val in (None, "auto") or hist_rt == detected_runtime_val:
                    pre_peak = hist["latest_compaction_peak"]
        return {
            "compactions_observed": compactions_observed,
            "historical_compaction_detected": historical_compaction_detected,
            "latest_compaction_step_index": hist["latest_compaction_step_index"],
            "latest_compaction_at": hist["latest_compaction_at"],
            "pre_compaction_peak_tokens": pre_peak,
            "idle_seconds": idle_sec,
            "projected_total_tokens": proj_total,
            "payload_to_context_ratio": payload_ratio,
            "compaction_scan_scope": hist["compaction_scan_scope"],
            "compaction_scanned_bytes": hist["compaction_scanned_bytes"],
            "file_size_bytes": hist["file_size_bytes"],
            "earlier_compaction_unscanned": hist["earlier_compaction_unscanned"],
        }

    # Bounded tail read with bounded expansion if giant non-counter records fill initial 32 KiB.
    max_window = max(1024, int(max_tail_bytes))
    cur_window = min(max_window, max(1024, int(tail_bytes)))
    events: list[dict[str, Any]] = []
    malformed_lines = 0
    partial_tail = False
    drift = False
    file_size = 0
    window_used = cur_window
    tail_stat_before = hist["stat_before"]
    tail_stat_after = hist["stat_after"]

    while True:
        raw_lines, partial_tail, drift, file_size, tail_stat_before, tail_stat_after = _read_bounded_tail(
            target_path, tail_bytes=cur_window
        )
        window_used = min(cur_window, file_size) if file_size else 0
        events = []
        malformed_lines = 0
        for ln in raw_lines:
            s = ln.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except Exception:
                malformed_lines += 1
                continue
            if not isinstance(obj, dict):
                malformed_lines += 1
                continue
            ev = _extract_record(obj, rt)
            if ev is not None:
                events.append(ev)
        has_signal = any(e["kind"] in {"measured", "checkpoint", "invalid_counter", "cache_mismatch"} for e in events)
        if has_signal or cur_window >= file_size or cur_window >= max_window:
            break
        cur_window = min(max_window, cur_window * 4)

    if partial_tail:
        flags.add("PARTIAL_TAIL_LINE")
    if drift or tail_stat_before != hist["stat_before"] or tail_stat_after != hist["stat_after"]:
        flags.add("CONCURRENT_WRITE_DRIFT")
    if malformed_lines:
        flags.add("MALFORMED_JSON_LINES")

    # Step-index monotonicity check & post-checkpoint segment isolation
    prev_step: int | None = None
    step_rollback = False
    tail_checkpoint_detected = False
    segment_events: list[dict[str, Any]] = []
    pending_after_measured = False
    invalid_counter_seen = False
    cache_mismatch_seen = False

    for ev in events:
        si = ev.get("step_index")
        if si is not None:
            if prev_step is not None and si < prev_step:
                step_rollback = True
            prev_step = si
        kind = ev["kind"]
        if kind == "checkpoint":
            tail_checkpoint_detected = True
            segment_events = []
            pending_after_measured = False
        elif kind == "measured":
            segment_events.append(ev)
            pending_after_measured = False
        elif kind == "pending":
            if segment_events:
                pending_after_measured = True
        elif kind == "invalid_counter":
            invalid_counter_seen = True
            segment_events.append(ev)
        elif kind == "cache_mismatch":
            cache_mismatch_seen = True
            segment_events.append(ev)

    checkpoint_detected = bool(tail_checkpoint_detected or historical_compaction_detected)

    if step_rollback:
        flags.add("STEP_ROLLBACK")
    if pending_after_measured:
        flags.add("PENDING_TAIL_RECORD")
    if invalid_counter_seen:
        flags.add("INVALID_TOKEN_COUNTER")
    if cache_mismatch_seen:
        flags.add("CACHE_SEMANTICS_MISMATCH")

    # Fail-closed to UNKNOWN on step rollback, post-checkpoint without fresh measurement, or corrupted latest counter
    if step_rollback or cache_mismatch_seen or (segment_events and segment_events[-1]["kind"] == "invalid_counter"):
        err_rt = events[-1]["runtime"] if events else rt
        return {
            "status": "UNKNOWN",
            "session_id": resolved_sid,
            "runtime": err_rt,
            "model": None,
            "cache_semantics": "unknown",
            "latest_request_tokens": None,
            "peak_request_tokens": None,
            "recent_step_growth_tokens": recent_growth_tokens,
            "measured_turns_in_tail": 0,
            "checkpoint_detected": checkpoint_detected,
            **_build_obs_fields(
                detected_runtime_val=err_rt,
                latest_model_val=None,
                idle_sec=None,
                proj_total=None,
                payload_ratio=None,
            ),
            "effective_cap": effective_cap,
            "headroom_tokens": None,
            "headroom_pct": None,
            "next_workload_estimate": workload,
            "safe_units_estimate": None,
            "reuse_recommendation": "REVIEW_SCOPE",
            "action": "REVIEW_SCOPE",
            "basis": f"{id_source}:integrity_guard",
            "uncertainty_flags": sorted(flags),
            "reason": "Transcript integrity anomaly (rollback/corrupt counter/cache mismatch); refusing unsafe estimate.",
        }

    measured = [e for e in segment_events if e["kind"] == "measured"]
    if not measured:
        if tail_checkpoint_detected:
            flags.add("POST_CHECKPOINT_UNMEASURED")
            reason = "CHECKPOINT/compaction detected with no newer measured turn yet; occupancy unknown."
        else:
            flags.add("NO_MEASURED_RECORDS_IN_TAIL")
            reason = f"No valid measured token records found within {window_used} B tail window."
        unm_rt = events[-1]["runtime"] if events else rt
        return {
            "status": "UNKNOWN",
            "session_id": resolved_sid,
            "runtime": unm_rt,
            "model": None,
            "cache_semantics": "unknown",
            "latest_request_tokens": None,
            "peak_request_tokens": None,
            "recent_step_growth_tokens": recent_growth_tokens,
            "measured_turns_in_tail": 0,
            "checkpoint_detected": checkpoint_detected,
            **_build_obs_fields(
                detected_runtime_val=unm_rt,
                latest_model_val=None,
                idle_sec=None,
                proj_total=None,
                payload_ratio=None,
            ),
            "effective_cap": effective_cap,
            "headroom_tokens": None,
            "headroom_pct": None,
            "next_workload_estimate": workload,
            "safe_units_estimate": None,
            "reuse_recommendation": "REVIEW_SCOPE",
            "action": "REVIEW_SCOPE",
            "basis": f"{id_source}:tail={window_used}B",
            "uncertainty_flags": sorted(flags),
            "reason": reason,
        }

    latest = measured[-1]
    detected_runtime = latest["runtime"]
    latest_model = latest.get("model")
    cache_sem = latest["cache_semantics"]

    # Detect model/runtime switch across tail AND scanned history, and isolate latest contiguous same-(runtime, model) segment
    distinct_models = {e.get("model") for e in measured if e.get("model")} | set(hist["all_seen_models"])
    if len(distinct_models) > 1:
        flags.add("MODEL_SWITCHED")
    distinct_runtimes = {e.get("runtime") for e in measured if e.get("runtime")} | set(hist["all_seen_runtimes"])
    if len(distinct_runtimes) > 1:
        flags.add("RUNTIME_SWITCHED")
    same_model_seg: list[dict[str, Any]] = []
    for ev in reversed(measured):
        if ev.get("runtime") != detected_runtime:
            break
        if latest_model is not None and ev.get("model") != latest_model:
            break
        same_model_seg.append(ev)
    same_model_seg.reverse()

    latest_tokens = latest["request_tokens"]
    peak_tokens = max(e["request_tokens"] for e in same_model_seg)

    # Compute exact recent step growth from measured deltas unless caller overrides
    if recent_growth_tokens is not None:
        step_growth = max(0, int(recent_growth_tokens))
    elif len(same_model_seg) >= 2:
        deltas = [
            max(0, same_model_seg[i]["request_tokens"] - same_model_seg[i - 1]["request_tokens"])
            for i in range(1, len(same_model_seg))
        ]
        deltas_sorted = sorted(deltas)
        step_growth = deltas_sorted[len(deltas_sorted) // 2]
    else:
        step_growth = None

    # Staleness & idle_seconds check
    latest_ts = _parse_iso_utc(latest.get("created_at"))
    now_ref = now_utc.astimezone(timezone.utc) if now_utc is not None else datetime.now(timezone.utc)
    idle_seconds: float | None = None
    if latest_ts is not None:
        age_sec = (now_ref - latest_ts).total_seconds()
        idle_seconds = max(0.0, round(age_sec, 1))
        if stale_after_sec > 0 and age_sec > stale_after_sec:
            flags.add("STALE_OBSERVATION")

    # Projected total & payload ratio
    next_total = workload["total_next_tokens"]
    projected_total_tokens = (latest_tokens + next_total) if next_total > 0 else None
    payload_to_context_ratio = (
        round(next_total / latest_tokens, 4) if (next_total > 0 and latest_tokens > 0) else None
    )

    obs_fields = _build_obs_fields(
        detected_runtime_val=detected_runtime,
        latest_model_val=latest_model,
        idle_sec=idle_seconds,
        proj_total=projected_total_tokens,
        payload_ratio=payload_to_context_ratio,
    )

    # Resolve effective cap strictly (explicit arg OR verified runtime-reported window like Codex model_context_window; NEVER fabricated!)
    cap_source = None
    cap_val = effective_cap
    if cap_val is not None:
        cap_source = "explicit_cap"
    elif _is_strict_pos_int(latest.get("reported_cap")):
        cap_val = int(latest["reported_cap"])
        cap_source = f"{detected_runtime}_reported_window"
    else:
        flags.add("EFFECTIVE_CAP_UNKNOWN")

    step_tag = f"step={latest['step_index']}" if latest.get("step_index") is not None else f"turns={len(same_model_seg)}"
    basis = f"{detected_runtime}_tail:{step_tag}:{cache_sem}"

    if cap_val is None:
        return {
            "status": "OBSERVED_PROXY",
            "session_id": resolved_sid,
            "runtime": detected_runtime,
            "model": latest_model,
            "cache_semantics": cache_sem,
            "latest_request_tokens": latest_tokens,
            "peak_request_tokens": peak_tokens,
            "recent_step_growth_tokens": step_growth,
            "measured_turns_in_tail": len(same_model_seg),
            "checkpoint_detected": checkpoint_detected,
            **obs_fields,
            "effective_cap": None,
            "headroom_tokens": None,
            "headroom_pct": None,
            "next_workload_estimate": workload,
            "safe_units_estimate": None,
            "reuse_recommendation": "REVIEW_SCOPE",
            "action": "REVIEW_SCOPE",
            "basis": basis,
            "uncertainty_flags": sorted(flags),
            "reason": (
                f"Observed {latest_tokens:,} live request tokens ({cache_sem}), "
                f"next workload ~{workload['total_next_tokens']:,} tok; effective cap unverified so headroom is null."
            ),
        }

    # Exact capacity & one-call allocation/reuse/rotation arithmetic
    headroom_tokens = cap_val - latest_tokens
    headroom_pct = round((headroom_tokens / cap_val) * 100.0, 2)
    working_ceiling = int(cap_val * float(target_utilization))
    safe_budget = max(0, working_ceiling - max(0, int(reserve_tokens)) - latest_tokens)
    per_unit = workload["unit_tokens"]
    req_units = workload["requested_units"]
    overhead = workload["overhead_tokens"]
    files_tok = workload["files_tokens"]

    if per_unit > 0:
        budget_for_units = max(0, safe_budget - files_tok - overhead)
        safe_units = budget_for_units // per_unit
    else:
        safe_units = None

    if "STALE_OBSERVATION" in flags or "CONCURRENT_WRITE_DRIFT" in flags:
        action = "REVIEW_SCOPE"
        reuse_rec = "REVIEW_SCOPE"
        reason = f"Measured {latest_tokens:,}/{cap_val:,} tok ({headroom_pct}% headroom), but observation flagged {sorted(flags)}."
    elif safe_budget <= 0 or headroom_pct < 12.0:
        action = "HANDOFF" if role_norm == "main" else "ROTATE"
        reuse_rec = "HANDOFF_NEW_SESSION" if role_norm == "main" else "ROTATE_FRESH"
        reason = (
            f"Live {latest_tokens:,}/{cap_val:,} tok ({headroom_pct}% headroom) leaves {safe_budget:,} safe budget "
            f"after {reserve_tokens:,} reserve; {'handoff to clean session' if role_norm == 'main' else 'rotate fresh worker'}."
        )
    elif next_total > safe_budget:
        if safe_units is not None and safe_units >= 1 and req_units > safe_units:
            action = "SHRINK"
            reuse_rec = "REUSE_WITH_SHRINK"
            reason = (
                f"Next workload ({next_total:,} tok for {req_units} units) exceeds safe budget ({safe_budget:,} tok); "
                f"shrink to <= {safe_units} unit(s) to reuse warm session safely."
            )
        else:
            action = "HANDOFF" if role_norm == "main" else "ROTATE"
            reuse_rec = "HANDOFF_NEW_SESSION" if role_norm == "main" else "ROTATE_FRESH"
            reason = (
                f"Next workload ({next_total:,} tok) exceeds remaining safe budget ({safe_budget:,} tok); "
                f"{'checkpoint & handoff' if role_norm == 'main' else 'rotate fresh worker'}."
            )
    else:
        action = "CONTINUE"
        reuse_rec = "REUSE_SAFE"
        unit_note = f" (fits up to {safe_units} units)" if safe_units is not None else ""
        reason = (
            f"Live {latest_tokens:,}/{cap_val:,} tok ({headroom_pct}% headroom), safe budget {safe_budget:,} tok "
            f"covers next {next_total:,} tok{unit_note}; reuses={reuses_so_far}."
        )

    return {
        "status": "MEASURED_WITH_CAP",
        "session_id": resolved_sid,
        "runtime": detected_runtime,
        "model": latest_model,
        "cache_semantics": cache_sem,
        "latest_request_tokens": latest_tokens,
        "peak_request_tokens": peak_tokens,
        "recent_step_growth_tokens": step_growth,
        "measured_turns_in_tail": len(same_model_seg),
        "checkpoint_detected": checkpoint_detected,
        **obs_fields,
        "effective_cap": cap_val,
        "headroom_tokens": headroom_tokens,
        "headroom_pct": headroom_pct,
        "next_workload_estimate": workload,
        "safe_units_estimate": safe_units,
        "reuse_recommendation": reuse_rec,
        "action": action,
        "basis": f"{basis}:{cap_source}",
        "uncertainty_flags": sorted(flags),
        "reason": reason,
    }


def analyze_sessions(
    session_ids: list[str],
    **kwargs: Any,
) -> dict[str, Any]:
    """Evaluate Main + multiple subagent sessions in ONE single CLI call."""
    results: list[dict[str, Any]] = []
    for idx, sid in enumerate(session_ids):
        call_kwargs = dict(kwargs)
        call_kwargs["session_id"] = sid
        call_kwargs["log_file"] = None
        if "role" not in kwargs or kwargs["role"] is None:
            call_kwargs["role"] = "main" if idx == 0 else "worker"
        results.append(analyze_session(**call_kwargs))

    reusable = [r["session_id"] for r in results if r["reuse_recommendation"] in {"REUSE_SAFE", "REUSE_WITH_SHRINK"}]
    rotate = [r["session_id"] for r in results if r["reuse_recommendation"] in {"ROTATE_FRESH", "HANDOFF_NEW_SESSION"}]
    review = [r["session_id"] for r in results if r["reuse_recommendation"] == "REVIEW_SCOPE"]

    # Group empirical compaction ceilings strictly by (runtime, model), omitting unknown-model, MODEL_SWITCHED, or RUNTIME_SWITCHED sessions
    grouped_peaks: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for r in results:
        if r.get("compactions_observed", 0) <= 0:
            continue
        pre_peak = r.get("pre_compaction_peak_tokens")
        rt_val = r.get("runtime")
        mod_val = r.get("model")
        uflags = r.get("uncertainty_flags") or []
        if (
            not _is_strict_pos_int(pre_peak)
            or not rt_val
            or not mod_val
            or "MODEL_SWITCHED" in uflags
            or "RUNTIME_SWITCHED" in uflags
            or "CONCURRENT_WRITE_DRIFT" in uflags
        ):
            continue
        grouped_peaks.setdefault((str(rt_val), str(mod_val)), []).append((int(pre_peak), str(r.get("session_id") or "")))

    ceilings_by_model: dict[str, dict[str, Any]] = {}
    for (rt_val, mod_val), entries in sorted(grouped_peaks.items()):
        peaks = sorted(p for p, _ in entries)
        sids = sorted(sid for _, sid in entries if sid)
        mid = len(peaks) // 2
        if len(peaks) % 2 == 1:
            med_val: int | float = peaks[mid]
        else:
            total_mid = peaks[mid - 1] + peaks[mid]
            med_val = (total_mid // 2) if (total_mid % 2 == 0) else (total_mid / 2)
        ceilings_by_model[f"{rt_val}:{mod_val}"] = {
            "runtime": rt_val,
            "model": mod_val,
            "compacted_session_count": len(peaks),
            "min_pre_compaction_peak_tokens": peaks[0],
            "max_pre_compaction_peak_tokens": peaks[-1],
            "median_pre_compaction_peak_tokens": med_val,
            "session_ids": sids,
        }

    return {
        "status": "OK",
        "mode": "multi_session",
        "session_count": len(results),
        "summary": {
            "reusable_sessions": reusable,
            "rotate_or_handoff_sessions": rotate,
            "review_scope_sessions": review,
            "observed_compaction_ceilings_by_model": ceilings_by_model,
        },
        "sessions": results,
    }


def add_context_budget_arguments(parser: argparse.ArgumentParser, *, json_default: Any = False) -> argparse.ArgumentParser:
    parser.add_argument("--session-id", default=None, help="Explicit Main or subagent session UUID (defaults to ANTIGRAVITY_CONVERSATION_ID)")
    parser.add_argument("--sessions", default=None, help="Comma-separated list of session UUIDs (Main + workers) to inspect in one call")
    parser.add_argument("--log-file", default=None, help="Explicit scoped transcript JSONL path (offline replay / external CLI)")
    parser.add_argument("--runtime", default="auto", choices=sorted(_VALID_RUNTIMES))
    parser.add_argument("--app-data-dir", default=None, help="Override Antigravity app data dir (defaults to ANTIGRAVITY_APP_DATA_DIR)")
    parser.add_argument("--tail-bytes", type=int, default=DEFAULT_TAIL_BYTES)
    parser.add_argument("--max-tail-bytes", type=int, default=DEFAULT_MAX_TAIL_BYTES)
    parser.add_argument("--max-scan-bytes", type=int, default=DEFAULT_MAX_SCAN_BYTES, help="Bounded scan limit from EOF for historical compaction detection (default 32 MiB)")
    parser.add_argument("--next-files", nargs="*", default=[], help="Upcoming files to measure exact bytes for next-workload token estimate")
    parser.add_argument("--next-units", type=int, default=0, help="Requested upcoming units (chapters/chunks/tasks)")
    parser.add_argument("--unit-bytes", type=int, default=0, help="Average bytes per unit")
    parser.add_argument("--unit-tokens", type=int, default=0, help="Explicit tokens per unit (overrides --unit-bytes)")
    parser.add_argument("--bytes-per-token", type=float, default=DEFAULT_BYTES_PER_TOKEN)
    parser.add_argument("--overhead-tokens", type=int, default=DEFAULT_OVERHEAD_TOKENS)
    parser.add_argument("--recent-growth-tokens", type=int, default=None)
    parser.add_argument("--reserve-tokens", type=int, default=DEFAULT_RESERVE_TOKENS)
    parser.add_argument("--effective-cap", type=int, default=None, help="Verified effective context cap (never fabricated when omitted)")
    parser.add_argument("--target-utilization", type=float, default=DEFAULT_TARGET_UTILIZATION)
    parser.add_argument("--role", default=None, choices=sorted(_VALID_ROLES))
    parser.add_argument("--reuses-so-far", type=int, default=0)
    parser.add_argument("--stale-after-sec", type=int, default=DEFAULT_STALE_AFTER_SEC)
    parser.add_argument("--now", default=None, help="Optional ISO-8601 UTC timestamp for deterministic testing")
    parser.add_argument("--json", action="store_true", default=json_default, help="Emit compact JSON")
    return parser


def run_from_args(args: argparse.Namespace) -> dict[str, Any]:
    now_dt = _parse_iso_utc(getattr(args, "now", None)) if getattr(args, "now", None) else None
    common = {
        "runtime": args.runtime,
        "app_data_dir": args.app_data_dir,
        "tail_bytes": args.tail_bytes,
        "max_tail_bytes": args.max_tail_bytes,
        "max_scan_bytes": getattr(args, "max_scan_bytes", DEFAULT_MAX_SCAN_BYTES),
        "next_files": args.next_files or (),
        "next_units": args.next_units,
        "unit_bytes": args.unit_bytes,
        "unit_tokens": args.unit_tokens,
        "bytes_per_token": args.bytes_per_token,
        "overhead_tokens": args.overhead_tokens,
        "recent_growth_tokens": args.recent_growth_tokens,
        "reserve_tokens": args.reserve_tokens,
        "effective_cap": args.effective_cap,
        "target_utilization": args.target_utilization,
        "role": args.role,
        "reuses_so_far": args.reuses_so_far,
        "stale_after_sec": args.stale_after_sec,
        "now_utc": now_dt,
    }
    sessions_arg = getattr(args, "sessions", None)
    if sessions_arg:
        sids = [s.strip() for s in str(sessions_arg).split(",") if s.strip()]
        if not sids:
            raise ValueError("--sessions must contain at least one session ID")
        return analyze_sessions(sids, **common)
    common["role"] = common["role"] or "main"
    return analyze_session(session_id=args.session_id, log_file=args.log_file, **common)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="context-budget",
        description="Pure-stdlib one-call context budget & workload allocation estimator (Main + subagents).",
    )
    add_context_budget_arguments(parser)
    args = parser.parse_args(argv)
    try:
        result = run_from_args(args)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"context-budget error: {exc}\n")
        return 2
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

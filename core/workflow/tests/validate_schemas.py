"""Zero-dependency stdlib JSON Schema, CSV, and contract validator for UNTW.

Supports Python 3.11-3.15 without external packages.
Enforces strict JSON parsing (rejecting duplicate keys and non-finite floats),
additionalProperties=false, required keys, enums, regex patterns, numeric bounds,
strict int-vs-bool checks, cross-field invariants, and legacy default migration.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import math
import re
from pathlib import Path
from typing import Any

SCHEMAS_DIR = Path(__file__).resolve().parents[1] / "schemas"

ISSUES_CSV_HEADER = [
    "issue_id",
    "entry_type",
    "stage",
    "root_cause_type",
    "owner_job",
    "consumer",
    "status",
    "rule_or_guard_ref",
    "summary",
    "created_at",
    "updated_at",
]

ISSUES_ENTRY_TYPES = frozenset({"DEFECT", "POSITIVE_PATTERN", "HYPOTHESIS", "ERRATA"})
ISSUES_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "HYPOTHESIS", "VERIFIED", "DEFERRED", "REJECTED", "CLOSED", "RETIRED", "ERRATA"})

CHAPTER_MAP_HEADER = [
    "canonical_chapter",
    "physical_index",
    "logical_index",
    "publish_index",
    "edition_id",
    "title",
    "status",
    "notes",
    "posted",
    "posted_reader_relpath",
    "chapter_byte_sha256",
]

SAFE_ID_RE = re.compile(r"\A[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9_-])?\Z")
SAFE_EDITION_RE = re.compile(r"\A[A-Za-z0-9](?:[A-Za-z0-9._-]{0,38}[A-Za-z0-9_-])?\Z")
SAFE_SLUG_RE = re.compile(r"\A[a-z0-9](?:[a-z0-9_-]{0,48}[a-z0-9])?\Z")
BCP47_TAG_RE = re.compile(r"\A[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*\Z")
HEX64_RE = re.compile(r"\A[0-9a-f]{64}\Z")
WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

_SCHEMA_CACHE: dict[str, dict[str, Any]] = {}


def is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def is_strict_number(val: Any) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, int):
        return True
    return isinstance(val, float) and math.isfinite(val)


def _reject_dup_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"Duplicate JSON key: {k!r}")
        out[k] = v
    return out


def _reject_const(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant forbidden: {token!r}")


def _parse_finite(raw: str) -> float:
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f"Non-finite JSON float forbidden: {raw!r}")
    return val


def strict_json_loads(text: str) -> Any:
    return json.loads(
        text,
        object_pairs_hook=_reject_dup_keys,
        parse_constant=_reject_const,
        parse_float=_parse_finite,
    )


def load_schema(schema_name: str) -> dict[str, Any]:
    if schema_name not in _SCHEMA_CACHE:
        fname = schema_name if schema_name.endswith(".schema.json") else f"{schema_name}.schema.json"
        path = SCHEMAS_DIR / fname
        _SCHEMA_CACHE[schema_name] = strict_json_loads(path.read_text(encoding="utf-8"))
    return _SCHEMA_CACHE[schema_name]


def _check_type(val: Any, expected: str | list[str]) -> bool:
    types = [expected] if isinstance(expected, str) else expected
    for t in types:
        if t == "null" and val is None:
            return True
        if t == "boolean" and isinstance(val, bool):
            return True
        if t == "integer" and is_strict_int(val):
            return True
        if t == "number" and is_strict_number(val):
            return True
        if t == "string" and isinstance(val, str):
            return True
        if t == "array" and isinstance(val, list):
            return True
        if t == "object" and isinstance(val, dict):
            return True
    return False


MAX_VALIDATION_ERRORS = 20
MAX_VALIDATION_ERROR_BYTES = 8192


def _safe_repr(val: Any, max_len: int = 160) -> str:
    """Bounded repr preventing giant payloads (e.g. 500 KB strings/enums) from flooding LLM context."""
    raw = repr(val)
    if len(raw) <= max_len:
        return raw
    return raw[: max(16, max_len - 24)] + f"...<len={len(raw)}>"


def _bound_errors(errors: list[str]) -> list[str]:
    if not errors:
        return errors
    total = len(errors)
    bounded: list[str] = []
    used_bytes = 0
    truncated = False
    for err in errors:
        if len(bounded) >= MAX_VALIDATION_ERRORS:
            truncated = True
            break
        eb = len(err.encode("utf-8", errors="replace"))
        if bounded and used_bytes + eb > MAX_VALIDATION_ERROR_BYTES - 96:
            truncated = True
            break
        bounded.append(err)
        used_bytes += eb
    if truncated:
        bounded.append(f"... (truncated=true, total_errors={total}, shown={len(bounded)})")
    return bounded


def validate_against_schema(data: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    if "const" in schema:
        if data != schema["const"] or type(data) is not type(schema["const"]):
            errors.append(f"{path}: expected const {_safe_repr(schema['const'])}, got {_safe_repr(data)}")
            return errors
    if "enum" in schema:
        if not any(data == opt and type(data) is type(opt) for opt in schema["enum"]):
            errors.append(f"{path}: value {_safe_repr(data)} not in enum {_safe_repr(schema['enum'])}")
            return errors
    if "type" in schema:
        if not _check_type(data, schema["type"]):
            errors.append(f"{path}: expected type {schema['type']!r}, got {type(data).__name__}")
            return errors

    if isinstance(data, str):
        if "minLength" in schema and len(data) < schema["minLength"]:
            errors.append(f"{path}: string shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(data) > schema["maxLength"]:
            errors.append(f"{path}: string longer than maxLength {schema['maxLength']}")
        if "pattern" in schema and re.search(schema["pattern"], data) is None:
            errors.append(f"{path}: string {_safe_repr(data)} does not match pattern {_safe_repr(schema['pattern'])}")

    if is_strict_number(data):
        if "minimum" in schema and data < schema["minimum"]:
            errors.append(f"{path}: value {data} < minimum {schema['minimum']}")
        if "exclusiveMinimum" in schema and data <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: value {data} <= exclusiveMinimum {schema['exclusiveMinimum']}")
        if "maximum" in schema and data > schema["maximum"]:
            errors.append(f"{path}: value {data} > maximum {schema['maximum']}")

    if isinstance(data, list):
        if "minItems" in schema and len(data) < schema["minItems"]:
            errors.append(f"{path}: array length {len(data)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(data) > schema["maxItems"]:
            errors.append(f"{path}: array length {len(data)} > maxItems {schema['maxItems']}")
        if schema.get("uniqueItems"):
            seen: list[Any] = []
            for item in data:
                if item in seen:
                    errors.append(f"{path}: duplicate array item {_safe_repr(item)}")
                    break
                seen.append(item)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(data):
                errors.extend(validate_against_schema(item, item_schema, f"{path}[{idx}]"))

    if isinstance(data, dict):
        props = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in data:
                errors.append(f"{path}: missing required key {req!r}")
        addl = schema.get("additionalProperties", True)
        for k, v in data.items():
            if k in props:
                errors.extend(validate_against_schema(v, props[k], f"{path}.{k}"))
            elif addl is False:
                errors.append(f"{path}: unexpected additional property {k!r}")
            elif isinstance(addl, dict):
                errors.extend(validate_against_schema(v, addl, f"{path}.{k}"))

    if errors and path == "$":
        hint = format_schema_example_hint(schema)
        if hint:
            errors[0] = f"{errors[0]} | example: {hint}"
        errors = _bound_errors(errors)
    return errors


def format_schema_example_hint(schema: dict[str, Any]) -> str:
    """Return a concise 1-line schema key hint derived from required properties (respecting min/enum/const)."""
    if not isinstance(schema, dict) or schema.get("type") != "object":
        return ""
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    req = schema.get("required") if isinstance(schema.get("required"), list) else []
    sample: dict[str, Any] = {}
    for k in req:
        ps = props.get(k) if isinstance(props.get(k), dict) else {}
        if "const" in ps:
            sample[k] = ps["const"]
        elif isinstance(ps.get("enum"), list) and ps["enum"]:
            sample[k] = ps["enum"][0]
        else:
            t = ps.get("type")
            t0 = t[0] if isinstance(t, list) and t else t
            if t0 == "integer":
                sample[k] = int(ps.get("minimum", 1))
            elif t0 == "number":
                sample[k] = float(ps.get("minimum", 0.0))
            elif t0 == "boolean":
                sample[k] = True
            elif t0 == "array":
                sample[k] = ["<item>"] if int(ps.get("minItems", 0) or 0) > 0 else []
            elif t0 == "object":
                sample[k] = {}
            elif t0 == "null":
                sample[k] = None
            else:
                pat = str(ps.get("pattern") or "")
                if pat == "^[0-9]{4}-[0-9]{2}-[0-9]{2}$":
                    sample[k] = "2026-01-01"
                elif pat == "^[0-9a-f]{64}$":
                    sample[k] = "0" * 64
                else:
                    sample[k] = f"<{k}>"
    if not sample:
        return ""
    rendered = json.dumps(sample, ensure_ascii=False, separators=(",", ":"))
    return rendered if len(rendered) <= 420 else rendered[:417] + "..."


def apply_legacy_defaults(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of payload with backward-compatible optional defaults populated."""
    out = copy.deepcopy(payload)
    if kind == "NOVEL_PROFILE":
        out.setdefault("secondary_mixins", [])
        out.setdefault("w3_lane", "external_adapter")
        out.setdefault("w3_adapter", "tbl")
        out.setdefault("qa_mode", "full_mode")
        out.setdefault("review_scope", "all")
        out.setdefault("post_w4_mode", "full_w5_w6")
        out.setdefault("source_hygiene_state", "UNPROBED")
        out.setdefault("ruby_policy", "keep_paren")
        out.setdefault("preserve_fullwidth_lenticular_brackets", False)
        out.setdefault("q1_editorial_allowed", False)
        out.setdefault("false_heading_guards", [])
        out.setdefault("notes", "")
        if isinstance(out.get("export_profile"), dict):
            out["export_profile"].setdefault("custom_template_path", None)
        if isinstance(out.get("effective_config"), dict):
            ec = out["effective_config"]
            dst_script = str((ec.get("target_detection_markers") or {}).get("script", "latin")).lower()
            ec.setdefault("target_rtl", dst_script == "arabic")
            ec.setdefault("target_word_spaced", dst_script not in {"cjk_han", "japanese", "thai"})
            ec.setdefault("preset_origin", {"source_language": "tracked", "target_language": "tracked", "primary_genre": "tracked", "secondary_mixins": {}})
            ec.setdefault("preset_snapshot_sha256", None)
            ec.setdefault("preset_release_version", None)
    elif kind == "BATCH_STATE":
        out.setdefault("w3_lane", "external_adapter")
        out.setdefault("w3_lane_generation", 1)
        out.setdefault("w3_adapter", "tbl")
        out.setdefault("raw0_origin", None)
        out.setdefault("w3_translator_sessions", [])
        out.setdefault("qa_mode", "full_mode")
        out.setdefault("review_scope", "all")
        out.setdefault("contamination_flag", "CLEAN")
        out.setdefault("spot_checked", False)
        out.setdefault("audited_chapters", [])
        out.setdefault("w3_chunks", [])
        out.setdefault("delivery_dir_relpath", None)
        out.setdefault("delivery_receipt_relpath", None)
        out.setdefault("style_projection_filename", None)
        out.setdefault("verified_title_only_chapters", [])
        out.setdefault("verified_title_only_source_sha", None)
        out.setdefault("early_close_reason", None)
    elif kind == "MASTER_GLOSSARY":
        terms = out.get("terms")
        if isinstance(terms, list):
            for term in terms:
                if isinstance(term, dict):
                    term.setdefault("deprecated_targets", [])
                    term.setdefault("negative_guards", [])
                    term.setdefault("first_use", None)
                    term.setdefault("gender", "unknown")
    elif kind == "USER_PREFERENCES":
        out.setdefault("language", "en")
        out.setdefault("adaptive_level_enabled", True)
        out.setdefault("guidance_level", "standard")
        out.setdefault("language_proficiency", {})
        out.setdefault("level_nudge_shown", False)
        out.setdefault("session_habit", "recommended")
        out.setdefault("host_environment", None)
        out.setdefault("external_ai_assist", False)
        out.setdefault("external_ai_tools", [])
        out.setdefault("onboarding_env_captured", False)
        out.setdefault("tool_decisions", {})
        out.setdefault("update_reminder_enabled", True)
        out.setdefault("update_reminder_interval_days", 21)
        out.setdefault("last_update_reminder_at", None)
    return out


def validate_document(
    kind: str,
    payload: Any,
    *,
    apply_defaults: bool = False,
    workspace_root: Path | None = None,
    artifact_verifier: Any = None,
    verified_connector_receipts: dict[str, str] | None = None,
    egress_approved_tools: set[str] | frozenset[str] = frozenset(),
    egress_approved_refs: dict[str, set[str] | frozenset[str]] | None = None,
) -> list[str]:
    """Validate structured JSON document against schema AND cross-field invariants."""
    if not isinstance(payload, dict):
        return [f"{kind}: root payload must be a JSON object"]
    data = apply_legacy_defaults(kind, payload) if apply_defaults else payload
    schema = load_schema(kind)
    errors = validate_against_schema(data, schema, "$")

    if kind == "NOVEL_PROFILE" and not errors:
        primary = data["primary_genre"]
        mixins = data["secondary_mixins"]
        if primary in mixins:
            errors.append("$.secondary_mixins: cannot contain primary_genre")
        if data["w3_lane"] == "agent_direct" and data["w3_adapter"] != "agent_direct":
            errors.append("$.w3_adapter: must be 'agent_direct' when w3_lane == 'agent_direct'")
        if data["w3_lane"] == "external_adapter" and data["w3_adapter"] == "agent_direct":
            errors.append("$.w3_adapter: cannot be 'agent_direct' when w3_lane == 'external_adapter'")
        edition_ids = [e["edition_id"] for e in data["editions"]]
        if len(set(edition_ids)) != len(edition_ids):
            errors.append("$.editions: duplicate edition_id")
        if data["primary_edition_id"] not in edition_ids:
            errors.append("$.primary_edition_id: not present in editions[]")
        if data["review_scope"] == "flagged_only" and data["qa_mode"] != "light_mode":
            errors.append("$.review_scope: 'flagged_only' requires qa_mode == 'light_mode'")

    elif kind == "BATCH_STATE" and not errors:
        rr = data["reserved_range"]
        if rr["start"] > rr["end"]:
            errors.append("$.reserved_range: start must be <= end")
        if data["w3_lane"] == "agent_direct" and data["w3_adapter"] != "agent_direct":
            errors.append("$.w3_adapter: must be 'agent_direct' when w3_lane == 'agent_direct'")
        if data["w3_lane"] == "external_adapter" and data["w3_adapter"] == "agent_direct":
            errors.append("$.w3_adapter: cannot be 'agent_direct' when w3_lane == 'external_adapter'")
        if data["spot_checked"]:
            if not (data["qa_mode"] == "light_mode" and data["review_scope"] == "flagged_only"):
                errors.append("$.spot_checked: valid ONLY when qa_mode == 'light_mode' and review_scope == 'flagged_only'")
            if data["lifecycle_flags"]["semantic_verified"]:
                errors.append("$.lifecycle_flags.semantic_verified: MUST be false when spot_checked is true")
        any_spot_ch = False
        for ch_key, ch_obj in data["chapters"].items():
            if ch_obj["state"] == "spot_checked":
                any_spot_ch = True
                if not (data["qa_mode"] == "light_mode" and data["review_scope"] == "flagged_only"):
                    errors.append(f"$.chapters.{ch_key}.state: 'spot_checked' invalid outside light_mode+flagged_only")
        if any_spot_ch:
            if not data["spot_checked"]:
                errors.append("$.spot_checked: MUST be true when any chapter has state 'spot_checked'")
            if data["lifecycle_flags"]["semantic_verified"]:
                errors.append("$.lifecycle_flags.semantic_verified: MUST be false when any chapter has state 'spot_checked'")

    elif kind == "ACTIVE_BATCHES" and not errors:
        seen_dirs: set[str] = set()
        ranges_by_ed: dict[str, list[tuple[int, int, str]]] = {}
        for entry in data["active_batches"]:
            rr = entry["reserved_range"]
            if rr["start"] > rr["end"]:
                errors.append(f"active_batches[{entry['batch_id']}]: start > end")
            cdir = entry["canonical_dir"].replace("\\", "/").lower()
            if cdir in seen_dirs:
                errors.append(f"active_batches[{entry['batch_id']}]: duplicate canonical_dir {entry['canonical_dir']!r}")
            seen_dirs.add(cdir)
            if entry["status"] == "in_progress":
                ed = entry["edition_id"]
                for o_start, o_end, o_bid in ranges_by_ed.get(ed, []):
                    if not (rr["end"] < o_start or rr["start"] > o_end):
                        errors.append(
                            f"active_batches[{entry['batch_id']}]: overlapping range with {o_bid} on edition {ed}"
                        )
                ranges_by_ed.setdefault(ed, []).append((rr["start"], rr["end"], entry["batch_id"]))

    elif kind == "TASK_RESULT" and not errors:
        if any(data.get(k) for k in ("selected_tools", "tool_omission_rationale", "tool_receipts")):
            from core.workflow.helpers.tool_obligations import validate_tool_obligations  # noqa: PLC0415

            t_res = validate_tool_obligations(
                selected_tools=data.get("selected_tools") or (),
                tool_omission_rationale=data.get("tool_omission_rationale") or (),
                tool_receipts=data.get("tool_receipts") or (),
                require_receipts=True,
                workspace_root=workspace_root,
                artifact_verifier=artifact_verifier,
                verified_connector_receipts=verified_connector_receipts,
                egress_approved_tools=egress_approved_tools,
                egress_approved_refs=egress_approved_refs,
            )
            for err in t_res["errors"]:
                errors.append(f"TASK_RESULT_TOOL_OBLIGATION:{err}")

    elif kind == "EGRESS_CONSENT" and not errors:
        for idx, item in enumerate(data["allowed_files"]):
            rel = item["relpath"]
            if (
                rel.startswith(("/", "\\"))
                or bool(re.match(r"^[A-Za-z]:", rel))
                or Path(rel).is_absolute()
                or ".." in Path(rel.replace("\\", "/")).parts
            ):
                errors.append(f"$.allowed_files[{idx}].relpath: traversal, drive-letter, or absolute path forbidden")

    return errors


def validate_issues_csv_text(text: str) -> tuple[list[dict[str, str]], list[str]]:
    """Validate 11-column ISSUES_AND_LESSONS.csv format and row semantics."""
    errors: list[str] = []
    reader = csv.reader(io.StringIO(text))
    rows_raw = list(reader)
    if not rows_raw:
        return [], ["ISSUES_AND_LESSONS.csv: missing header row"]
    header = rows_raw[0]
    if header != ISSUES_CSV_HEADER:
        return [], [f"ISSUES_AND_LESSONS.csv: expected 11-column header {ISSUES_CSV_HEADER}, got {header}"]
    parsed: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for line_no, raw_row in enumerate(rows_raw[1:], start=2):
        if not any(cell.strip() for cell in raw_row):
            continue
        if len(raw_row) != len(ISSUES_CSV_HEADER):
            errors.append(f"line {line_no}: expected {len(ISSUES_CSV_HEADER)} columns, got {len(raw_row)}")
            continue
        row = dict(zip(ISSUES_CSV_HEADER, raw_row))
        iid = row["issue_id"].strip()
        if not iid:
            errors.append(f"line {line_no}: empty issue_id")
        elif iid in seen_ids:
            errors.append(f"line {line_no}: duplicate issue_id {iid!r}")
        seen_ids.add(iid)
        if row["entry_type"] not in ISSUES_ENTRY_TYPES:
            errors.append(f"line {line_no}: invalid entry_type {row['entry_type']!r}")
        if row["status"] not in ISSUES_STATUSES:
            errors.append(f"line {line_no}: invalid status {row['status']!r}")
        parsed.append(row)
    return parsed, errors


def validate_chapter_map_csv_text(text: str) -> tuple[list[dict[str, str]], list[str]]:
    errors: list[str] = []
    reader = csv.reader(io.StringIO(text))
    rows_raw = list(reader)
    if not rows_raw:
        return [], ["CHAPTER_MAP.csv: missing header row"]
    if rows_raw[0] != CHAPTER_MAP_HEADER:
        return [], [f"CHAPTER_MAP.csv: expected header {CHAPTER_MAP_HEADER}, got {rows_raw[0]}"]
    parsed: list[dict[str, str]] = []
    seen_keys: set[tuple[str, int]] = set()
    for line_no, raw_row in enumerate(rows_raw[1:], start=2):
        if not any(cell.strip() for cell in raw_row):
            continue
        if len(raw_row) != len(CHAPTER_MAP_HEADER):
            errors.append(f"line {line_no}: expected {len(CHAPTER_MAP_HEADER)} columns, got {len(raw_row)}")
            continue
        row = dict(zip(CHAPTER_MAP_HEADER, raw_row))
        try:
            ch = int(row["canonical_chapter"])
            if ch < 1:
                raise ValueError
        except ValueError:
            errors.append(f"line {line_no}: canonical_chapter must be positive integer")
            continue
        key = (row["edition_id"], ch)
        if key in seen_keys:
            errors.append(f"line {line_no}: duplicate (edition_id, canonical_chapter)={key}")
        seen_keys.add(key)
        posted_val = row["posted"].strip().lower()
        row_status = row["status"].strip()
        if posted_val not in {"true", "false"}:
            errors.append(f"line {line_no}: posted must be true/false")
        elif posted_val == "true":
            if row_status == "ADOPTED_EXTERNAL_POSTED":
                if row["chapter_byte_sha256"] != "":
                    errors.append(f"line {line_no}: ADOPTED_EXTERNAL_POSTED requires empty chapter_byte_sha256")
            elif not HEX64_RE.fullmatch(row["chapter_byte_sha256"]):
                errors.append(f"line {line_no}: posted=true requires valid 64-hex chapter_byte_sha256")
        parsed.append(row)
    return parsed, errors


def validate_identifier(value: str, *, max_len: int = 64) -> bool:
    if not isinstance(value, str) or not value or len(value) > max_len or "\n" in value or "\r" in value:
        return False
    pattern = SAFE_EDITION_RE if max_len <= 40 else SAFE_ID_RE
    if not pattern.fullmatch(value):
        return False
    stem = value.split(".", 1)[0].upper()
    if stem in WIN_RESERVED_NAMES:
        return False
    return True

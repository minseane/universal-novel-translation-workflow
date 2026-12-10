"""Selection-to-Execution Tool Obligation & Alias-Normalized Durable Refusal Validator.

Pure Python 3.11-3.15 stdlib (zero external dependencies, zero new database/manager).
Reuses existing WORK.json (ArborGraft) and WORK_ORDER / TASK_RESULT / USER_PREFERENCES
(NWU / UNTW) contracts to enforce:
  Stage A (Anti-Avoidance): relevant enabled tools must be selected OR explicitly omitted
                            with a strict reason_code + note.
  Stage B (Anti-Fabrication): every selected tool must close with a machine-checkable
                              receipt (rejecting --version/--help/list-only/self-authored USED).
  Durable Refusal: normalized tool aliases prevent re-pitching declined tools unless
                   explicitly reopened by the user.
"""

from __future__ import annotations

import re
from typing import Any

VALID_OMISSION_REASON_CODES = frozenset({
    "LOCAL_NATIVE_SUFFICIENT",
    "NO_EGRESS_CONSENT",
    "OUT_OF_SCOPE",
    "UNAVAILABLE",
    "USER_DECLINED",
})

VALID_RECEIPT_STATUSES = frozenset({
    "EXECUTED",
    "FALLBACK_JUSTIFIED",
    "SKIPPED_SCOPE_CHANGED",
    "UNAVAILABLE",
    "DECLINED",
})

VALID_REFUSAL_DECISIONS = frozenset({
    "allow",
    "global_never",
    "project_only",
    "defer",
})

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_FAKE_PROBE_RE = re.compile(
    r"(?:^|\s)(?:--version|-v|--help|-h|list-tools|tool-list|list_tools|capabilities\s+--list)(?:\s|$)",
    re.IGNORECASE,
)
_BARE_CLAIMS = frozenset({"used", "done", "ok", "true", "yes", "verified", "ran", "executed", "n/a", "none"})

_TOOL_ALIAS_MAP: dict[str, str] = {
    "nlm": "notebooklm",
    "notebooklm": "notebooklm",
    "notebooklm-cli": "notebooklm",
    "notebooklmcli": "notebooklm",
    "notebook-lm": "notebooklm",
    "notebook_lm": "notebooklm",
    "google-notebooklm": "notebooklm",
    "bm": "basic-memory-local",
    "basic-memory": "basic-memory-local",
    "basic_memory": "basic-memory-local",
    "basicmemory": "basic-memory-local",
    "basic-memory-local": "basic-memory-local",
    "basic_memory_local": "basic-memory-local",
    "rg": "ripgrep",
    "ripgrep": "ripgrep",
    "pw": "playwright",
    "playwright": "playwright",
    "v8-playwright": "playwright",
    "playwright-mcp": "playwright",
    "serena": "serena",
    "v8-serena": "serena",
    "serena-mcp": "serena",
    "context7": "context7",
    "v8-context7": "context7",
    "context7_context7": "context7",
    "context7-mcp": "context7",
    "markitdown": "markitdown",
    "v8-markitdown": "markitdown",
    "obsidian": "obsidian",
    "obsidian-desktop": "obsidian",
    "ast-grep": "ast-grep",
    "ast_grep": "ast-grep",
    "sg": "ast-grep",
    "ruff": "ruff",
    "pandoc": "pandoc",
}


def normalize_tool_id(raw: str) -> str:
    """Normalize tool name / alias deterministically to canonical slug."""
    cleaned = re.sub(r"[^a-z0-9._-]+", "-", str(raw or "").strip().lower()).strip("-_.")
    if not cleaned:
        raise ValueError("tool_id must be non-empty")
    if cleaned in _TOOL_ALIAS_MAP:
        return _TOOL_ALIAS_MAP[cleaned]
    compact = cleaned.replace("_", "-")
    return _TOOL_ALIAS_MAP.get(compact, compact)


def should_pitch_tool(
    tool_id: str,
    tool_decisions: dict[str, Any] | None,
    *,
    project_id: str | None = None,
    trigger_satisfied: bool = False,
    explicit_reopen: bool = False,
) -> tuple[bool, str]:
    """Decide whether /new or onboarding may pitch a tool respecting durable refusals."""
    canonical = normalize_tool_id(tool_id)
    if explicit_reopen:
        return True, "EXPLICIT_USER_REOPEN"
    if not isinstance(tool_decisions, dict):
        return True, "NO_PRIOR_DECISION"

    matched_entry = None
    for k, v in tool_decisions.items():
        try:
            if normalize_tool_id(str(k)) == canonical and isinstance(v, dict):
                matched_entry = v
                break
        except ValueError:
            continue
    if matched_entry is None:
        return True, "NO_PRIOR_DECISION"

    decision = str(matched_entry.get("decision") or "").strip().lower()
    if decision == "allow":
        return True, "USER_ALLOWED"
    if decision == "global_never":
        return False, "SUPPRESSED_GLOBAL_NEVER"
    if decision == "project_only":
        scope_id = str(matched_entry.get("scope_id") or "").strip()
        if project_id and scope_id and project_id.casefold() == scope_id.casefold():
            return False, "SUPPRESSED_PROJECT_ONLY"
        return True, "OTHER_PROJECT_ALLOWED"
    if decision == "defer":
        if trigger_satisfied:
            return True, "DEFER_TRIGGER_SATISFIED"
        return False, "SUPPRESSED_DEFERRED"
    return True, "UNKNOWN_DECISION_FALLBACK"


def parse_tool_decision_spec(spec: str, *, updated_at: str) -> tuple[str, dict[str, Any]]:
    """Parse CLI --tool-decision '<tool>=<decision>[:<scope_or_trigger>]'."""
    if "=" not in spec:
        raise ValueError(f"Expected tool=decision[:scope_or_trigger], got {spec!r}")
    raw_tool, raw_val = spec.split("=", 1)
    canonical = normalize_tool_id(raw_tool)
    if ":" in raw_val:
        dec, extra = raw_val.split(":", 1)
    else:
        dec, extra = raw_val, ""
    dec = dec.strip().lower()
    extra = extra.strip()
    if dec not in VALID_REFUSAL_DECISIONS:
        raise ValueError(f"Invalid tool decision {dec!r}; expected one of {sorted(VALID_REFUSAL_DECISIONS)}")
    if dec == "project_only" and not extra:
        raise ValueError("project_only decision requires :<project_or_novel_id>")
    entry: dict[str, Any] = {
        "decision": dec,
        "scope_id": extra if dec == "project_only" else None,
        "trigger": extra if dec == "defer" and extra else None,
        "updated_at": updated_at,
    }
    return canonical, entry


def validate_tool_obligations(
    *,
    applicable_tools: list[str] | tuple[str, ...] = (),
    selected_tools: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    tool_omission_rationale: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    tool_receipts: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    require_receipts: bool = True,
    expected_authority_sha: str | None = None,
    egress_approved_tools: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Validate Stage A (Selection Fit) + Stage B (Anti-Fabrication Execution Receipts)."""
    errors: list[str] = []

    selected_map: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(selected_tools or ()):
        if not isinstance(item, dict):
            errors.append(f"INVALID_SELECTED_TOOL:{idx}:expected object")
            continue
        raw_tid = item.get("tool_id")
        if not isinstance(raw_tid, str) or not raw_tid.strip():
            errors.append(f"INVALID_SELECTED_TOOL:{idx}:missing tool_id")
            continue
        tid = normalize_tool_id(raw_tid)
        if tid in selected_map:
            errors.append(f"DUPLICATE_SELECTED_TOOL:{tid}")
            continue
        cap = str(item.get("capability") or "").strip()
        scope = str(item.get("scope") or "").strip()
        expected_ev = str(item.get("expected_evidence") or "").strip()
        if not cap or not scope or not expected_ev:
            errors.append(f"INCOMPLETE_SELECTED_TOOL:{tid}:requires capability, scope, expected_evidence")
        requires_egress = bool(item.get("requires_egress", False))
        consent_ref = str(item.get("consent_ref") or "").strip()
        if requires_egress:
            if not consent_ref:
                errors.append(f"EGRESS_CONSENT_REQUIRED:{tid}:missing consent_ref")
            elif egress_approved_tools is not None and tid not in {normalize_tool_id(t) for t in egress_approved_tools}:
                errors.append(f"EGRESS_CONSENT_DENIED:{tid}:tool not in approved egress scope")
        selected_map[tid] = item

    omission_map: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(tool_omission_rationale or ()):
        if not isinstance(item, dict):
            errors.append(f"INVALID_OMISSION:{idx}:expected object")
            continue
        raw_tid = item.get("tool_id")
        if not isinstance(raw_tid, str) or not raw_tid.strip():
            errors.append(f"INVALID_OMISSION:{idx}:missing tool_id")
            continue
        tid = normalize_tool_id(raw_tid)
        reason_code = str(item.get("reason_code") or "").strip()
        note = str(item.get("note") or "").strip()
        if reason_code not in VALID_OMISSION_REASON_CODES:
            errors.append(f"INVALID_OMISSION_REASON_CODE:{tid}:{reason_code}")
        if not note:
            errors.append(f"EMPTY_OMISSION_NOTE:{tid}")
        if tid in selected_map:
            errors.append(f"CONFLICT_SELECTED_AND_OMITTED:{tid}")
        omission_map[tid] = item

    # Stage A: Anti-Avoidance check against applicable enabled tools
    for raw_app in applicable_tools or ():
        tid = normalize_tool_id(raw_app)
        if tid not in selected_map and tid not in omission_map:
            errors.append(f"SILENT_TOOL_OMISSION:{tid}:must either select or record valid tool_omission_rationale")

    # Stage B: Anti-Fabrication Receipt Validation
    receipt_map: dict[str, dict[str, Any]] = {}
    for idx, rec in enumerate(tool_receipts or ()):
        if not isinstance(rec, dict):
            errors.append(f"INVALID_RECEIPT:{idx}:expected object")
            continue
        raw_tid = rec.get("tool_id")
        if not isinstance(raw_tid, str) or not raw_tid.strip():
            errors.append(f"INVALID_RECEIPT:{idx}:missing tool_id")
            continue
        tid = normalize_tool_id(raw_tid)
        status = str(rec.get("status") or "").strip()
        if status not in VALID_RECEIPT_STATUSES:
            errors.append(f"INVALID_RECEIPT_STATUS:{tid}:{status}")
            continue
        receipt_map[tid] = rec

        if status == "EXECUTED":
            locator = str(rec.get("locator") or "").strip()
            cmd_preview = str(rec.get("command_preview") or "").strip()
            exit_code = rec.get("exit_code")
            out_sha = str(rec.get("output_sha256") or "").strip().lower()
            primary_verified = rec.get("primary_verified")
            auth_sha = str(rec.get("authority_sha256") or "").strip().lower()

            if not locator or locator.lower() in _BARE_CLAIMS:
                errors.append(f"FABRICATED_OR_EMPTY_LOCATOR:{tid}")
            if _FAKE_PROBE_RE.search(cmd_preview) or _FAKE_PROBE_RE.search(locator):
                errors.append(f"NON_EXECUTION_PROBE_REJECTED:{tid}:version/help/list-only does not count as EXECUTED")
            if type(exit_code) is not int or exit_code != 0:
                errors.append(f"NONZERO_OR_INVALID_EXIT_CODE:{tid}:{exit_code!r}")
            if not _HEX64_RE.fullmatch(out_sha):
                errors.append(f"INVALID_OUTPUT_SHA256:{tid}")
            sel_meta = selected_map.get(tid, {})
            if sel_meta.get("requires_egress") and primary_verified is not True:
                errors.append(f"EXTERNAL_CLAIM_NOT_PRIMARY_VERIFIED:{tid}")
            if expected_authority_sha:
                exp = expected_authority_sha.strip().lower()
                if not auth_sha or auth_sha != exp:
                    errors.append(f"STALE_OR_MISMATCHED_AUTHORITY_SHA:{tid}")
        else:
            reason = str(rec.get("reason") or "").strip()
            fallback_used = str(rec.get("fallback_used") or "").strip()
            if not reason or reason.lower() in _BARE_CLAIMS:
                errors.append(f"MISSING_FALLBACK_REASON:{tid}:{status}")
            if status in {"FALLBACK_JUSTIFIED", "UNAVAILABLE"} and not fallback_used:
                errors.append(f"MISSING_FALLBACK_USED:{tid}:{status}")

    if require_receipts:
        for tid in selected_map:
            if tid not in receipt_map:
                errors.append(f"MISSING_TOOL_RECEIPT:{tid}:selected tool has no closing receipt")

    return {
        "ok": len(errors) == 0,
        "status": "PASS" if not errors else "FAIL",
        "selected_count": len(selected_map),
        "omitted_count": len(omission_map),
        "receipt_count": len(receipt_map),
        "errors": errors,
    }

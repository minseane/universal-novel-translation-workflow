"""Legacy v1 Lane B (`agent_direct`) W2 -> W3_DIRECT adapter bridge (emits W3_DIRECT_BRIEF.md only)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    build_cast_block,
    build_target_language_guidance,
    verify_cast_block,
    verify_projected_glossary_semantics,
    verify_target_language_guidance,
)

_CAST_HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s+CAST\s*-\s*CHARACTER\s+GENDERS\b")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def direct_cast(terms):
    return [t for t in terms if t.get("gender") not in ("unknown",None,"")
            or t.get("decision_status","").startswith("branch_")
            or any(t.get(k) for k in ("pronouns","address_notes","remark","nicknames","condition","source_context_short"))]


def _has_real_cast_heading(text: str) -> bool:
    """Return True only when text contains a real Markdown ATX '# CAST - CHARACTER GENDERS' heading (0..3 leading spaces, outside fenced/indented code)."""
    in_fence = False
    fence_char = ""
    fence_len = 0
    for ln in text.splitlines():
        fm = _FENCE_OPEN_RE.match(ln)
        if fm:
            marker = fm.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and ln[fm.end():].strip() == "":
                in_fence = False
                fence_char = ""
                fence_len = 0
            continue
        if not in_fence and _CAST_HEADING_RE.match(ln):
            return True
    return False


def _resolve_local_source_path(delivery_dir: Path) -> Path | None:
    """Locate local SOURCE_CLEAN.txt in the same batch workspace or legacy delivery dir (read-only)."""
    if delivery_dir.parent.name == "deliveries":
        batch_src = delivery_dir.parent.parent / "SOURCE_CLEAN.txt"
        if batch_src.is_file():
            return batch_src
    legacy_src = delivery_dir / "SOURCE_CLEAN.txt"
    if legacy_src.is_file():
        return legacy_src
    return None


class AgentDirectAdapter(BaseAdapter):
    adapter_id = "agent_direct"
    lane = "agent_direct"

    def serialize_delivery(
        self,
        *,
        out_dir: Path,
        source_clean_path: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        style_text: str,
        batch_id: str,
        adapter_config: dict[str, Any] | None = None,
    ) -> dict[str, Path]:
        if master_glossary.get("schema_version") == 2:
            # Current Direct input belongs to batch.w3-next. No parallel delivery.
            return {}
        out_dir.mkdir(parents=True, exist_ok=True)
        src_bytes = source_clean_path.read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")

        raw_terms = master_glossary.get("terms") or []
        cast_block = build_cast_block(direct_cast(raw_terms), source_text=src_text)
        target_guidance = build_target_language_guidance(novel_profile)
        clean_style_text = style_text.replace("\r\n", "\n").replace("\r", "\n").strip()

        novel_id = str(novel_profile.get("novel_id") or "").strip() if isinstance(novel_profile, dict) else ""
        parts = [
            f"# Lane B W3_DIRECT Brief ({novel_id} / {batch_id})",
            clean_style_text,
            target_guidance,
        ]
        if cast_block.strip():
            if not _has_real_cast_heading(clean_style_text):
                parts.append(cast_block.strip())
            else:
                existing_lines = {ln.strip() for ln in clean_style_text.splitlines()}
                missing_cast = [
                    ln for ln in cast_block.splitlines() if ln.strip().startswith("- ") and ln.strip() not in existing_lines
                ]
                if missing_cast:
                    parts.append("# ADDITIONAL SCENE SPEAKERS\n" + "\n".join(missing_cast))

        dest_brief = out_dir / "W3_DIRECT_BRIEF.md"
        dest_brief.write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8", newline="\n")
        return {"brief": dest_brief}

    def verify_delivery(
        self,
        *,
        delivery_dir: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        w2_decisions: dict[str, Any] | None = None,
        expected_source_sha: str | None = None,
        source_clean_path: Path | None = None,
    ) -> list[str]:
        if master_glossary.get("schema_version") == 2:
            return ["Use integrity verify-w2-delivery on the current Direct batch"]
        errors: list[str] = []
        brief_path = delivery_dir / "W3_DIRECT_BRIEF.md"
        if not brief_path.is_file():
            return ["agent_direct delivery missing W3_DIRECT_BRIEF.md"]
        try:
            brief_text = brief_path.read_bytes().decode("utf-8", errors="strict")
        except Exception as exc:
            return [f"agent_direct W3_DIRECT_BRIEF.md invalid UTF-8: {exc}"]
        if "\ufffd" in brief_text:
            errors.append("agent_direct W3_DIRECT_BRIEF.md contains replacement character U+FFFD")
        if not brief_text.strip():
            errors.append("agent_direct W3_DIRECT_BRIEF.md is empty")
        if errors:
            return errors

        errors.extend(verify_target_language_guidance(brief_path, novel_profile))

        local_src = source_clean_path if source_clean_path is not None else _resolve_local_source_path(delivery_dir)
        if local_src is not None:
            try:
                src_bytes = local_src.read_bytes()
                src_text = src_bytes.decode("utf-8", errors="strict")
            except Exception as exc:
                return errors + [f"agent_direct local SOURCE_CLEAN.txt unreadable: {exc}"]
            errors.extend(verify_cast_block(brief_path, dict(master_glossary,terms=direct_cast(master_glossary["terms"])), src_text))
            errors.extend(
                verify_projected_glossary_semantics(
                    projected_pairs=(),
                    master_glossary=master_glossary,
                    source_text=src_text,
                    artifact_label="W3_DIRECT_BRIEF.md",
                    w2_decisions=w2_decisions,
                    expected_source_sha=expected_source_sha,
                    source_bytes=src_bytes,
                    check_pairs=False,
                )
            )
        else:
            errors.extend(
                verify_projected_glossary_semantics(
                    projected_pairs=(),
                    master_glossary=master_glossary,
                    source_text=None,
                    artifact_label="W3_DIRECT_BRIEF.md",
                    w2_decisions=w2_decisions,
                    expected_source_sha=None,
                    source_bytes=None,
                    check_pairs=False,
                )
            )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["W3_DIRECT_BRIEF.md"]

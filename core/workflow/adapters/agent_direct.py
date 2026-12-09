"""Lane B (`agent_direct`) W2 -> W3_DIRECT adapter bridge."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    active_projected_terms,
    always_inject_cast_gender_block,
    build_target_language_guidance,
    verify_projected_glossary_semantics,
)
from core.workflow.tests.validate_schemas import strict_json_loads

_CAST_HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s+CAST\s*-\s*CHARACTER\s+GENDERS\b")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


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
        out_dir.mkdir(parents=True, exist_ok=True)
        src_bytes = source_clean_path.read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        dest_src = out_dir / "SOURCE_CLEAN.txt"
        dest_src.write_bytes(src_bytes)

        terms = active_projected_terms(master_glossary.get("terms", []), source_text=src_text)
        cast_block = always_inject_cast_gender_block(master_glossary.get("terms", []), source_text=src_text)
        target_guidance = build_target_language_guidance(novel_profile)
        clean_style_text = style_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        parts = [
            f"# Lane B W3_DIRECT Brief ({novel_profile['novel_id']} / {batch_id})\n"
            f"- Worker Role: `w3-chunk-translator` (single role, single integrator)\n"
            f"- Active Terms: {len(terms)}",
            clean_style_text,
            target_guidance,
        ]
        if cast_block.strip() and not _has_real_cast_heading(clean_style_text):
            parts.append(cast_block.strip())
        dest_brief = out_dir / "W3_DIRECT_BRIEF.md"
        dest_brief.write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8", newline="\n")
        dest_meta = out_dir / "lane_b_contract.json"
        dest_meta.write_text(
            json.dumps(
                {
                    "lane": "agent_direct",
                    "worker_role": "w3-chunk-translator",
                    "single_integrator": True,
                    "requires_independent_w4": True,
                    "active_term_count": len(terms),
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return {"source_clean": dest_src, "brief": dest_brief, "contract": dest_meta}

    def verify_delivery(
        self,
        *,
        delivery_dir: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        w2_decisions: dict[str, Any] | None = None,
        expected_source_sha: str | None = None,
    ) -> list[str]:
        errors: list[str] = []
        for req in ("SOURCE_CLEAN.txt", "W3_DIRECT_BRIEF.md", "lane_b_contract.json"):
            if not (delivery_dir / req).is_file():
                errors.append(f"agent_direct delivery missing {req}")
        if errors:
            return errors
        try:
            contract = strict_json_loads((delivery_dir / "lane_b_contract.json").read_text(encoding="utf-8"))
        except Exception as exc:
            return [f"agent_direct lane_b_contract.json invalid JSON: {exc}"]
        if not isinstance(contract, dict):
            return ["agent_direct lane_b_contract.json must be a JSON object"]
        if contract.get("lane") != "agent_direct":
            errors.append("agent_direct lane_b_contract.json must declare lane='agent_direct'")
        if contract.get("worker_role") != "w3-chunk-translator":
            errors.append("agent_direct lane_b_contract.json must declare worker_role='w3-chunk-translator'")
        if contract.get("single_integrator") is not True or contract.get("requires_independent_w4") is not True:
            errors.append("agent_direct lane_b_contract.json must require single_integrator=true and requires_independent_w4=true")
        if not isinstance(contract.get("active_term_count"), int) or isinstance(contract.get("active_term_count"), bool):
            errors.append("agent_direct lane_b_contract.json missing integer active_term_count")
        if errors:
            return errors
        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        expected_count = len(active_projected_terms(master_glossary.get("terms", []), source_text=src_text))
        if contract["active_term_count"] != expected_count:
            errors.append(
                f"agent_direct active_term_count mismatch: contract={contract['active_term_count']}, live={expected_count}"
            )
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=(),
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label="lane_b_contract.json",
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
                check_pairs=False,
            )
        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["SOURCE_CLEAN.txt", "W3_DIRECT_BRIEF.md", "lane_b_contract.json"]

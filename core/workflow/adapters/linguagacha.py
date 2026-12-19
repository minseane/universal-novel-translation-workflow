"""Thin file-contract adapter for LinguaGacha (flat JSON glossary + text_preserve)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    _term_aliases,
    active_projected_terms,
    retention_tokens_for,
    build_cast_block,
    build_target_language_guidance,
    contextual_notes,
    scene_readable_terms,
    verify_cast_block,
    verify_context,
    verify_projected_glossary_semantics,
    verify_target_language_guidance,
)
from core.workflow.tests.validate_schemas import strict_json_loads


def _literal(token: str) -> str:
    """RegExp constructor with Unicode mode rejects Python's escaped spaces and hyphens."""
    return "".join("\\" + c if c in ".*+?^${}()|[]\\" else c for c in token)


class LinguaGachaAdapter(BaseAdapter):
    adapter_id = "linguagacha"
    lane = "external_adapter"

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

        raw_terms = master_glossary.get("terms") or []
        terms = active_projected_terms(raw_terms, source_text=src_text, include_branch_c=False)
        readable_terms = scene_readable_terms(raw_terms, source_text=src_text)
        notes = list(contextual_notes(readable_terms))
        clean_style = style_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        context_block = (
            "Use the glossary in context, not as automatic replacements.\n" + "\n".join(notes)
            if notes
            else ""
        )
        flat_glossary: list[dict[str, Any]] = []
        text_preserve: list[dict[str, str]] = []
        seen_preserve: set[str] = set()
        for t in terms:
            info = f"{t.get('category', '')}" + (f" ({t['gender']})" if t.get("gender") in {"male", "female", "neutral"} else "")
            target_str = str(t["target"])
            for s in _term_aliases(t):
                flat_glossary.append(
                    {"src": s, "dst": target_str, "info": info, "regex": False, "case_sensitive": True}
                )
                if s == target_str and s not in seen_preserve:
                    seen_preserve.add(s)
                    text_preserve.append({"src": _literal(s), "info": info})

        dest_g = out_dir / "glossary.json"
        dest_tp = out_dir / "text_preserve.json"
        dest_g.write_text(json.dumps(flat_glossary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        dest_tp.write_text(json.dumps(text_preserve, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

        cast_block = build_cast_block(raw_terms, source_text=src_text)
        target_guidance = build_target_language_guidance(novel_profile)
        parts = [
            f"# LinguaGacha Brief ({novel_profile['novel_id']} / {batch_id})",
            clean_style,
            context_block,
            target_guidance,
            cast_block.strip(),
        ]
        dest_brief = out_dir / "TRANSLATOR_BRIEF.md"
        dest_brief.write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8", newline="\n")
        return {"source_clean": dest_src, "glossary": dest_g, "text_preserve": dest_tp, "brief": dest_brief}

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
        for req in ("SOURCE_CLEAN.txt", "glossary.json", "text_preserve.json", "TRANSLATOR_BRIEF.md"):
            if not (delivery_dir / req).is_file():
                errors.append(f"LinguaGacha delivery missing {req}")
        if errors:
            return errors
        gl: Any = None
        try:
            gl = strict_json_loads((delivery_dir / "glossary.json").read_text(encoding="utf-8"))
            tp = strict_json_loads((delivery_dir / "text_preserve.json").read_text(encoding="utf-8"))
            if not isinstance(gl, list) or not isinstance(tp, list):
                errors.append("LinguaGacha glossary.json and text_preserve.json must be arrays")
            else:
                for idx, item in enumerate(gl):
                    if not isinstance(item, dict) or not {"src", "dst", "info", "regex", "case_sensitive"}.issubset(item.keys()):
                        errors.append(f"LinguaGacha glossary[{idx}] missing required flat keys")
                    elif not (
                        isinstance(item["src"], str)
                        and isinstance(item["dst"], str)
                        and isinstance(item["info"], str)
                        and isinstance(item["regex"], bool)
                        and isinstance(item["case_sensitive"], bool)
                    ):
                        errors.append(f"LinguaGacha glossary[{idx}] has invalid field types")
                for idx, item in enumerate(tp):
                    if not isinstance(item, dict) or not isinstance(item.get("src"), str) or not isinstance(item.get("info"), str):
                        errors.append(f"LinguaGacha text_preserve[{idx}] must be an object with string src and info")
        except Exception as exc:
            errors.append(f"LinguaGacha JSON invalid: {exc}")
        if errors:
            return errors
        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        expected = {_literal(token) for token in retention_tokens_for(master_glossary, src_text)}
        if {row["src"] for row in tp} != expected:
            errors.append("LinguaGacha text_preserve.json must match active literal retention tokens")
        projected_pairs = [(item["src"], item["dst"]) for item in gl]
        brief_path = delivery_dir / "TRANSLATOR_BRIEF.md"
        errors.extend(verify_context(brief_path, master_glossary, src_text))
        errors.extend(verify_target_language_guidance(brief_path, novel_profile))
        errors.extend(verify_cast_block(brief_path, master_glossary, src_text))
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=projected_pairs,
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label="glossary.json",
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
            )
        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["SOURCE_CLEAN.txt", "TRANSLATOR_BRIEF.md", "glossary.json", "text_preserve.json"]

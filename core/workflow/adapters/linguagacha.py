"""Thin file-contract adapter for LinguaGacha (flat JSON glossary + text_preserve)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import BaseAdapter, active_projected_terms, always_inject_cast_gender_block, build_target_language_guidance
from core.workflow.tests.validate_schemas import strict_json_loads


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

        terms = active_projected_terms(master_glossary.get("terms", []), source_text=src_text)
        flat_glossary: list[dict[str, Any]] = []
        text_preserve: list[dict[str, str]] = []
        for t in terms:
            info = f"{t.get('category', '')}" + (f" ({t['gender']})" if t.get("gender") in {"male", "female", "neutral"} else "")
            for s in [t["source"]] + list(t.get("source_variants", [])):
                if s:
                    flat_glossary.append(
                        {"src": str(s), "dst": str(t["target"]), "info": info, "regex": False, "case_sensitive": True}
                    )
            if t["source"] == t["target"]:
                text_preserve.append({"src": str(t["source"]), "info": info})

        dest_g = out_dir / "glossary.json"
        dest_tp = out_dir / "text_preserve.json"
        dest_g.write_text(json.dumps(flat_glossary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        dest_tp.write_text(json.dumps(text_preserve, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

        cast_block = always_inject_cast_gender_block(master_glossary.get("terms", []))
        target_guidance = build_target_language_guidance(novel_profile)
        parts = [f"# LinguaGacha Brief ({novel_profile['novel_id']} / {batch_id})", style_text.strip(), target_guidance, cast_block.strip()]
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
    ) -> list[str]:
        errors: list[str] = []
        for req in ("SOURCE_CLEAN.txt", "glossary.json", "text_preserve.json", "TRANSLATOR_BRIEF.md"):
            if not (delivery_dir / req).is_file():
                errors.append(f"LinguaGacha delivery missing {req}")
        if errors:
            return errors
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
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["SOURCE_CLEAN.txt", "TRANSLATOR_BRIEF.md", "glossary.json", "text_preserve.json"]

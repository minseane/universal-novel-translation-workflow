"""Thin file-contract adapter for AiNiee (4 distinct JSON tables)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import BaseAdapter, active_projected_terms, always_inject_cast_gender_block, build_target_language_guidance
from core.workflow.tests.validate_schemas import strict_json_loads


class AiNieeAdapter(BaseAdapter):
    adapter_id = "ainiee"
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
        prompt_dict: list[dict[str, str]] = []
        exclusion_list: list[dict[str, str]] = []
        pre_trans: list[dict[str, str]] = []
        post_trans: list[dict[str, str]] = []

        for t in terms:
            info_bits = [str(t.get("category", ""))]
            if t.get("gender") in {"male", "female", "neutral"}:
                info_bits.append(f"gender={t['gender']}")
            info = ", ".join(b for b in info_bits if b)
            for s in [t["source"]] + list(t.get("source_variants", [])):
                if s:
                    prompt_dict.append({"src": str(s), "dst": str(t["target"]), "info": info})
            for ng in t.get("negative_guards", []):
                exclusion_list.append({"src": str(ng), "info": f"guard:{t['canonical_id']}"})
            for dep in t.get("deprecated_targets", []):
                post_trans.append({"src": str(dep["stale_target"]), "dst": str(dep["replacement"]), "info": str(dep.get("rationale", ""))})

        files = {
            "prompt_dictionary": out_dir / "prompt_dictionary.json",
            "exclusion_list": out_dir / "exclusion_list.json",
            "pre_translation": out_dir / "pre_translation.json",
            "post_translation": out_dir / "post_translation.json",
        }
        for key, data in (
            ("prompt_dictionary", prompt_dict),
            ("exclusion_list", exclusion_list),
            ("pre_translation", pre_trans),
            ("post_translation", post_trans),
        ):
            files[key].write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

        cast_block = always_inject_cast_gender_block(master_glossary.get("terms", []))
        target_guidance = build_target_language_guidance(novel_profile)
        parts = [f"# AiNiee Translator Brief ({novel_profile['novel_id']} / {batch_id})", style_text.strip(), target_guidance, cast_block.strip()]
        brief = "\n\n".join(p for p in parts if p) + "\n"
        dest_brief = out_dir / "TRANSLATOR_BRIEF.md"
        dest_brief.write_text(brief, encoding="utf-8", newline="\n")
        return {"source_clean": dest_src, "brief": dest_brief, **files}

    def verify_delivery(
        self,
        *,
        delivery_dir: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        w2_decisions: dict[str, Any] | None = None,
    ) -> list[str]:
        errors: list[str] = []
        req_tables = ("prompt_dictionary.json", "exclusion_list.json", "pre_translation.json", "post_translation.json")
        for req in ("SOURCE_CLEAN.txt", "TRANSLATOR_BRIEF.md") + req_tables:
            if not (delivery_dir / req).is_file():
                errors.append(f"AiNiee delivery missing {req}")
        if errors:
            return errors
        req_keys_by_table = {
            "prompt_dictionary.json": ("src", "dst", "info"),
            "exclusion_list.json": ("src", "info"),
            "pre_translation.json": ("src", "dst"),
            "post_translation.json": ("src", "dst"),
        }
        for tbl in req_tables:
            try:
                parsed = strict_json_loads((delivery_dir / tbl).read_text(encoding="utf-8"))
                if not isinstance(parsed, list):
                    errors.append(f"AiNiee {tbl} must be a JSON array")
                    continue
                req_k = req_keys_by_table[tbl]
                for idx, row in enumerate(parsed):
                    if not isinstance(row, dict):
                        errors.append(f"AiNiee {tbl}[{idx}] must be a JSON object")
                        continue
                    for k in req_k:
                        if not isinstance(row.get(k), str):
                            errors.append(f"AiNiee {tbl}[{idx}].{k} must be a string")
            except Exception as exc:
                errors.append(f"AiNiee {tbl} invalid JSON: {exc}")
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return [
            "SOURCE_CLEAN.txt",
            "TRANSLATOR_BRIEF.md",
            "exclusion_list.json",
            "post_translation.json",
            "pre_translation.json",
            "prompt_dictionary.json",
        ]

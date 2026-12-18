"""Thin file-contract adapter for TranslateBooksWithLLMs (TBL) — 3-file W2 bundle."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    VALID_CAST_GENDERS,
    _term_aliases,
    active_projected_terms,
    build_cast_block,
    build_target_language_guidance,
    contextual_notes,
    scene_readable_terms,
    verify_cast_block,
    verify_context,
    verify_projected_glossary_semantics,
    verify_target_language_guidance,
)
from core.workflow.tests.validate_schemas import strict_json_loads, validate_document

BANNED_STYLE_TOKENS_RE = re.compile(
    r"(?i)\b(?:sha256|sha-256|changelog|issue_id|root_cause_type|delta_id|w4_watchlist|check-a51)\b"
)


def _flat_tbl_category(category: str) -> str:
    category = {"entity.character":"character.name","entity.location":"location.general"}.get(category,category)
    prefix = category.split(".", 1)[0].strip().lower()
    mapping = {
        "character": "character",
        "person": "character",
        "place": "location",
        "location": "location",
        "organization": "organization",
        "faction": "organization",
        "item": "item",
        "skill": "skill",
        "title": "title",
        "concept": "concept",
        "term": "term",
    }
    return mapping.get(prefix, "term")


def _validate_single_key_style_yaml(text: str) -> list[str]:
    errors: list[str] = []
    lines = text.splitlines()
    first_key_idx: int | None = None
    for idx, ln in enumerate(lines):
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        first_key_idx = idx
        break
    if first_key_idx is None:
        return ["STYLE.yaml: empty file"]
    if lines[first_key_idx].strip() != "translation: |-":
        errors.append("STYLE.yaml: first non-comment line must be exactly 'translation: |-'")
    for idx, ln in enumerate(lines[first_key_idx + 1 :], start=first_key_idx + 2):
        if not ln.strip():
            continue
        if not ln.startswith("  "):
            errors.append(f"STYLE.yaml line {idx}: top-level key other than 'translation' is forbidden")
    if BANNED_STYLE_TOKENS_RE.search(text):
        errors.append("STYLE.yaml: contains banned workflow/SHA/changelog metadata tokens")
    return errors


class TBLAdapter(BaseAdapter):
    adapter_id = "tbl"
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
        dest_source = out_dir / "SOURCE_CLEAN.txt"
        dest_source.write_bytes(src_bytes)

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
        projected_terms: list[dict[str, Any]] = []
        for t in terms:
            aliases = _term_aliases(t)
            if not aliases:
                continue
            entry: dict[str, Any] = {
                "category": _flat_tbl_category(str(t.get("category", "term.general"))),
                "source": "|".join(aliases),
                "target": str(t["target"]),
            }
            g = str(t.get("gender", "")).strip().lower()
            if g in VALID_CAST_GENDERS:
                entry["gender"] = g
            projected_terms.append(entry)

        glossary_payload = {
            "name": f"{novel_profile['novel_id']}_{batch_id}",
            "source_lang": novel_profile["source_language"],
            "target_lang": novel_profile["target_language"],
            "terms": projected_terms,
        }
        dest_glossary = out_dir / "BATCH_GLOSSARY.json"
        dest_glossary.write_text(
            json.dumps(glossary_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        cast_block = build_cast_block(raw_terms, source_text=src_text)
        body_parts = [clean_style, context_block]
        target_guidance = build_target_language_guidance(novel_profile)
        if target_guidance:
            body_parts.append(target_guidance)
        if cast_block:
            body_parts.append(cast_block.strip())
        combined_body = "\n\n".join(p for p in body_parts if p)
        yaml_lines = ["translation: |-"]
        for ln in combined_body.splitlines():
            yaml_lines.append(f"  {ln}" if ln.strip() else "")
        dest_style = out_dir / "STYLE.yaml"
        dest_style.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8", newline="\n")

        return {
            "source_clean": dest_source,
            "batch_glossary": dest_glossary,
            "style": dest_style,
        }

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
        for req in ("SOURCE_CLEAN.txt", "BATCH_GLOSSARY.json", "STYLE.yaml"):
            if not (delivery_dir / req).is_file():
                errors.append(f"TBL delivery missing required file: {req}")
        if errors:
            return errors

        style_text = (delivery_dir / "STYLE.yaml").read_text(encoding="utf-8")
        errors.extend(_validate_single_key_style_yaml(style_text))

        try:
            bg = strict_json_loads((delivery_dir / "BATCH_GLOSSARY.json").read_text(encoding="utf-8"))
        except Exception as exc:
            return errors + [f"BATCH_GLOSSARY.json invalid JSON: {exc}"]

        errors.extend(validate_document("BATCH_GLOSSARY", bg))
        if errors:
            return errors

        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        projected_pairs = [
            (alias, str(item["target"]))
            for item in bg.get("terms", [])
            for alias in str(item["source"]).split("|")
            if alias
        ]
        style_path = delivery_dir / "STYLE.yaml"
        errors.extend(verify_context(style_path, master_glossary, src_text))
        errors.extend(verify_target_language_guidance(style_path, novel_profile))
        errors.extend(verify_cast_block(style_path, master_glossary, src_text))
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=projected_pairs,
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label="BATCH_GLOSSARY.json",
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
            )
        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["BATCH_GLOSSARY.json", "SOURCE_CLEAN.txt", "STYLE.yaml"]

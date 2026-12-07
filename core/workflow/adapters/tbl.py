"""Thin file-contract adapter for TranslateBooksWithLLMs (TBL) — 3-file W2 bundle."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    VALID_CAST_GENDERS,
    active_projected_terms,
    always_inject_cast_gender_block,
)
from core.workflow.tests.validate_schemas import strict_json_loads, validate_document

BANNED_STYLE_TOKENS_RE = re.compile(
    r"(?i)\b(?:sha256|sha-256|changelog|issue_id|root_cause_type|delta_id|w4_watchlist|check-a51)\b"
)


def _flat_tbl_category(category: str) -> str:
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

        terms = active_projected_terms(master_glossary.get("terms", []), source_text=src_text)
        projected_terms: list[dict[str, Any]] = []
        for t in terms:
            aliases = [str(t["source"])] + [str(v) for v in t.get("source_variants", []) if v and v != t["source"]]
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

        cast_block = always_inject_cast_gender_block(master_glossary.get("terms", []))
        body_parts = [style_text.strip()]
        if novel_profile.get("effective_config", {}).get("target_inflected"):
            body_parts.append(
                "Inflected target language: inflect glossary nouns and titles grammatically to fit sentence case."
            )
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

        # Check ceo_lock preservation (including missing locked terms & variant overrides) and Branch C omission (all aliases!)
        src_text = (delivery_dir / "SOURCE_CLEAN.txt").read_text(encoding="utf-8")
        bg_by_src: dict[str, set[str]] = {}
        for item in bg.get("terms", []):
            for alias in str(item["source"]).split("|"):
                if alias:
                    bg_by_src.setdefault(alias, set()).add(str(item["target"]))

        for term in master_glossary.get("terms", []):
            src = str(term.get("source", ""))
            aliases = [src] + [str(v) for v in term.get("source_variants", []) if v]
            status = term.get("decision_status", "approved")
            if status == "deprecated":
                continue
            if status == "branch_c_watchlist":
                for al in aliases:
                    if al in bg_by_src:
                        errors.append(f"Branch C short term/variant {al!r} MUST be omitted from BATCH_GLOSSARY.json")
                continue
            if term.get("target_lock") == "ceo_lock":
                expected_t = str(term.get("target", ""))
                for al in aliases:
                    if al and al in src_text and al not in bg_by_src:
                        errors.append(
                            f"ceo_lock term/alias {al!r} (canonical {src!r}) appears in SOURCE_CLEAN.txt but is missing from BATCH_GLOSSARY.json"
                        )
                    if al in bg_by_src and bg_by_src[al] != {expected_t}:
                        errors.append(
                            f"ceo_lock target mismatch for {al!r}: expected {expected_t!r}, got {sorted(bg_by_src[al])!r}"
                        )

        if w2_decisions is not None:
            watchlist_terms = {w.get("term_source") for w in w2_decisions.get("w4_watchlist", []) if isinstance(w, dict)}
            for term in master_glossary.get("terms", []):
                if term.get("decision_status") in {"branch_b_watchlist", "branch_c_watchlist"}:
                    if term.get("source") not in watchlist_terms:
                        errors.append(f"Branch B/C term {term.get('source')!r} missing from w4_watchlist")
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["BATCH_GLOSSARY.json", "SOURCE_CLEAN.txt", "STYLE.yaml"]

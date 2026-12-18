"""Thin universal CSV + Markdown adapter (`glossary.csv`, `style_brief.md`, `cast_gender.md`)."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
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


class GenericCsvMdAdapter(BaseAdapter):
    adapter_id = "generic_csv_md"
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
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["source", "target", "category", "gender", "variants"])
        for t in terms:
            aliases = _term_aliases(t)
            if not aliases:
                continue
            writer.writerow(
                [
                    aliases[0],
                    t["target"],
                    t.get("category", "term.general"),
                    t.get("gender", "unknown"),
                    "|".join(aliases[1:]),
                ]
            )

        dest_csv = out_dir / "glossary.csv"
        dest_csv.write_text(buf.getvalue(), encoding="utf-8", newline="\n")

        target_guidance = build_target_language_guidance(novel_profile)
        style_parts = [
            f"# Style Brief ({novel_profile['novel_id']} / {batch_id})",
            clean_style,
            context_block,
            target_guidance,
        ]
        dest_style = out_dir / "style_brief.md"
        dest_style.write_text("\n\n".join(p for p in style_parts if p) + "\n", encoding="utf-8", newline="\n")

        cast_block = build_cast_block(raw_terms, source_text=src_text)
        dest_cast = out_dir / "cast_gender.md"
        dest_cast.write_text(cast_block or "# CAST - CHARACTER GENDERS\n(none)\n", encoding="utf-8", newline="\n")
        return {"source_clean": dest_src, "glossary_csv": dest_csv, "style_brief": dest_style, "cast_gender": dest_cast}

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
        for req in ("SOURCE_CLEAN.txt", "glossary.csv", "style_brief.md", "cast_gender.md"):
            if not (delivery_dir / req).is_file():
                errors.append(f"generic_csv_md delivery missing {req}")
        if errors:
            return errors
        rows = list(csv.reader(io.StringIO((delivery_dir / "glossary.csv").read_text(encoding="utf-8"))))
        expected_hdr = ["source", "target", "category", "gender", "variants"]
        projected_pairs: list[tuple[str, str]] = []
        if not rows or rows[0] != expected_hdr:
            errors.append("generic_csv_md glossary.csv header mismatch")
        else:
            for ridx, row in enumerate(rows[1:], start=2):
                if len(row) != len(expected_hdr):
                    errors.append(f"generic_csv_md glossary.csv line {ridx} has {len(row)} columns (expected {len(expected_hdr)})")
                else:
                    projected_pairs.append((row[0], row[1]))
                    for alias in row[4].split("|"):
                        if alias:
                            projected_pairs.append((alias, row[1]))
        if errors:
            return errors
        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        style_path = delivery_dir / "style_brief.md"
        cast_path = delivery_dir / "cast_gender.md"
        errors.extend(verify_context(style_path, master_glossary, src_text))
        errors.extend(verify_target_language_guidance(style_path, novel_profile))
        errors.extend(verify_cast_block(cast_path, master_glossary, src_text))
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=projected_pairs,
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label="glossary.csv",
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
            )
        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["SOURCE_CLEAN.txt", "cast_gender.md", "glossary.csv", "style_brief.md"]

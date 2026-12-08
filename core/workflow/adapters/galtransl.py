"""Thin file-contract adapter for GalTransl (TSV GPT字典.txt + preDict/postDict)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.workflow.adapters._base import BaseAdapter, active_projected_terms, always_inject_cast_gender_block, build_target_language_guidance


class GalTranslAdapter(BaseAdapter):
    adapter_id = "galtransl"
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
        gpt_lines: list[str] = []
        pre_lines: list[str] = []
        post_lines: list[str] = []
        for t in terms:
            info = str(t.get("category", "")) + (f";gender={t['gender']}" if t.get("gender") in {"male", "female", "neutral"} else "")
            for s in [t["source"]] + list(t.get("source_variants", [])):
                if s:
                    clean_s = str(s).replace("\t", " ").replace("\n", " ")
                    clean_d = str(t["target"]).replace("\t", " ").replace("\n", " ")
                    gpt_lines.append(f"{clean_s}\t{clean_d}\t{info}")
            for dep in t.get("deprecated_targets", []):
                post_lines.append(f"{str(dep['stale_target']).replace(chr(9), ' ')}\t{str(dep['replacement']).replace(chr(9), ' ')}")

        dest_gpt = out_dir / "GPT字典.txt"
        dest_pre = out_dir / "preDict.txt"
        dest_post = out_dir / "postDict.txt"
        dest_gpt.write_text("\n".join(gpt_lines) + ("\n" if gpt_lines else ""), encoding="utf-8", newline="\n")
        dest_pre.write_text("\n".join(pre_lines) + ("\n" if pre_lines else ""), encoding="utf-8", newline="\n")
        dest_post.write_text("\n".join(post_lines) + ("\n" if post_lines else ""), encoding="utf-8", newline="\n")

        cast_block = always_inject_cast_gender_block(master_glossary.get("terms", []))
        target_guidance = build_target_language_guidance(novel_profile)
        parts = [f"# GalTransl Brief ({novel_profile['novel_id']} / {batch_id})", style_text.strip(), target_guidance, cast_block.strip()]
        dest_brief = out_dir / "TRANSLATOR_BRIEF.md"
        dest_brief.write_text("\n\n".join(p for p in parts if p) + "\n", encoding="utf-8", newline="\n")
        return {"source_clean": dest_src, "gpt_dict": dest_gpt, "pre_dict": dest_pre, "post_dict": dest_post, "brief": dest_brief}

    def verify_delivery(
        self,
        *,
        delivery_dir: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        w2_decisions: dict[str, Any] | None = None,
    ) -> list[str]:
        errors: list[str] = []
        for req in ("SOURCE_CLEAN.txt", "GPT字典.txt", "preDict.txt", "postDict.txt", "TRANSLATOR_BRIEF.md"):
            if not (delivery_dir / req).is_file():
                errors.append(f"GalTransl delivery missing {req}")
        if errors:
            return errors
        for fname in ("GPT字典.txt", "preDict.txt", "postDict.txt"):
            max_cols = 3 if fname == "GPT字典.txt" else 2
            for idx, ln in enumerate((delivery_dir / fname).read_text(encoding="utf-8").splitlines(), start=1):
                if ln.strip():
                    parts = ln.split("\t")
                    if len(parts) < 2 or len(parts) > max_cols or not parts[0].strip() or not parts[1].strip():
                        errors.append(
                            f"GalTransl {fname} line {idx} must have 2..{max_cols} tab-separated columns (got {len(parts)})"
                        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["GPT字典.txt", "SOURCE_CLEAN.txt", "TRANSLATOR_BRIEF.md", "postDict.txt", "preDict.txt"]

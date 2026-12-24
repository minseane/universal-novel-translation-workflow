"""Thin file-contract adapter for GalTransl (TSV GPT字典.txt + preDict/postDict)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    _term_aliases,
    app_guidance,
    app_terms,
    verify_app_gender,
    post_targets,
    post_conflict,
    build_target_language_guidance,
    verify_cast_block,
    verify_context,
    verify_projected_glossary_semantics,
    verify_target_language_guidance,
)

_TSV_CTRL_RE = re.compile(r"\r\n|[\t\r\n\x0b\x0c\u0085\u2028\u2029]")


def _clean_tsv_cell(val: Any) -> str:
    return _TSV_CTRL_RE.sub(" ", str(val))


def _format_warnings(gpt, pre, post):
    reserved = {"mono", "diag"} | {f"{a}_{b}" for a in ("pre", "post") for b in ("src", "dst", "jp", "zh")}
    for name, rows in (("GPT字典.txt", gpt), ("preDict.txt", pre), ("postDict.txt", post)):
        for index, row in enumerate(rows, 1):
            key = row.split("\t", 1)[0]
            special = ("->" in row if rows is gpt else "\\" in row or key in reserved)
            if special or "    " in row or key.startswith(("^^", "1^")):
                yield f"{name}:{index} — check in context before import. GalTransl may reinterpret {row!r}."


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

        terms, notes, cast_block = app_guidance(master_glossary, src_text)
        clean_style = style_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        context_block = (
            "Use the glossary in context, not as automatic replacements.\n" + "\n".join(notes)
            if notes
            else ""
        )
        gpt_lines: list[str] = []
        pre_lines: list[str] = []
        post_lines: list[str] = []
        locked = post_targets(master_glossary, _clean_tsv_cell)
        skipped: list[str] = []
        for t in terms:
            raw_info = str(t.get("category", "")) + (f";gender={t['gender']}" if t.get("gender") in {"male", "female", "neutral"} else "")
            clean_info = _clean_tsv_cell(raw_info)
            clean_d = _clean_tsv_cell(t["target"])
            for s in _term_aliases(t):
                clean_s = _clean_tsv_cell(s)
                gpt_lines.append(f"{clean_s}\t{clean_d}\t{clean_info}")
            for dep in t.get("deprecated_targets") or []:
                if isinstance(dep, dict) and dep.get("stale_target") and dep.get("replacement"):
                    stale_c = _clean_tsv_cell(dep["stale_target"])
                    repl_c = _clean_tsv_cell(dep["replacement"])
                    if stale_c.strip() and repl_c.strip():
                        old, new = stale_c, repl_c
                        hit = post_conflict(locked, old, new)
                        if hit is not None:
                            skipped.append(f"Review in context: {old!r} → {new!r} omitted to preserve {hit!r}.")
                            continue
                        post_lines.append(f"{stale_c}\t{repl_c}")

        dest_gpt = out_dir / "GPT字典.txt"
        dest_pre = out_dir / "preDict.txt"
        dest_post = out_dir / "postDict.txt"
        dest_gpt.write_text("\n".join(gpt_lines) + ("\n" if gpt_lines else ""), encoding="utf-8", newline="\n")
        dest_pre.write_text("\n".join(pre_lines) + ("\n" if pre_lines else ""), encoding="utf-8", newline="\n")
        dest_post.write_text("\n".join(post_lines) + ("\n" if post_lines else ""), encoding="utf-8", newline="\n")

        target_guidance = build_target_language_guidance(novel_profile)
        post_warn = (
            f"# POST-DICT GLOBAL REPLACE WARNING\n"
            f"- `postDict.txt` contains {len(post_lines)} `deprecated_targets` entry(ies) and applies **global unconditional substring replacement** across translated output. Review short/common strings before enabling auto post-replace."
            if post_lines or skipped
            else ""
        )
        parts = [
            f"# GalTransl Brief ({novel_profile['novel_id']} / {batch_id})",
            clean_style,
            context_block,
            target_guidance,
            post_warn,
            "\n".join(skipped),
            "\n".join(_format_warnings(gpt_lines, pre_lines, post_lines)),
            cast_block.strip(),
        ]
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
        expected_source_sha: str | None = None,
    ) -> list[str]:
        errors: list[str] = []
        for req in ("SOURCE_CLEAN.txt", "GPT字典.txt", "preDict.txt", "postDict.txt", "TRANSLATOR_BRIEF.md"):
            if not (delivery_dir / req).is_file():
                errors.append(f"GalTransl delivery missing {req}")
        if errors:
            return errors
        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        gender_rows = []
        projected_pairs: list[tuple[str, str]] = []
        post_pairs: list[tuple[str, str]] = []
        for fname in ("GPT字典.txt", "preDict.txt", "postDict.txt"):
            max_cols = 3 if fname == "GPT字典.txt" else 2
            raw_text = (delivery_dir / fname).read_bytes().decode("utf-8", errors="strict")
            if "\r" in raw_text or any(ch in raw_text for ch in ("\x0b", "\x0c", "\u0085", "\u2028", "\u2029")):
                errors.append(f"GalTransl {fname} contains unsanitized CR or line-break control character")
                continue
            for idx, ln in enumerate(raw_text.split("\n"), start=1):
                if ln.strip():
                    parts = ln.split("\t")
                    if len(parts) < 2 or len(parts) > max_cols or not parts[0].strip() or not parts[1].strip():
                        errors.append(
                            f"GalTransl {fname} line {idx} must have 2..{max_cols} tab-separated columns (got {len(parts)})"
                        )
                    elif fname == "GPT字典.txt":
                        projected_pairs.append((parts[0], parts[1]))
                        gender_rows.append((parts[0], parts[-1].partition(";gender=")[2]))
                    elif fname == "postDict.txt":
                        post_pairs.append((parts[0], parts[1]))
        if errors:
            return errors
        # Verify postDict.txt entries strictly match approved deprecated_targets and never rewrite a current target
        approved_post: set[tuple[str, str]] = set()
        locked_targets = post_targets(master_glossary, _clean_tsv_cell)
        post_terms = (app_terms(master_glossary, src_text)[0] if master_glossary.get("schema_version") == 2
                      else master_glossary.get("terms") or [])
        for t in post_terms:
            if not isinstance(t, dict) or t.get("decision_status") == "deprecated":
                continue
            for dep in t.get("deprecated_targets") or []:
                if isinstance(dep, dict):
                    st = _clean_tsv_cell(str(dep.get("stale_target") or ""))
                    rp = _clean_tsv_cell(str(dep.get("replacement") or ""))
                    if st and rp:
                        approved_post.add((st, rp))
        for st_p, rp_p in post_pairs:
            mutated_lock = post_conflict(locked_targets, st_p, rp_p)
            if mutated_lock is not None:
                errors.append(
                    f"GalTransl postDict.txt rule ({st_p!r} -> {rp_p!r}) would mutate current target {mutated_lock!r}"
                )
            elif (st_p, rp_p) not in approved_post:
                errors.append(f"GalTransl postDict.txt entry ({st_p!r} -> {rp_p!r}) is not an approved deprecated_target")
        brief_path = delivery_dir / "TRANSLATOR_BRIEF.md"
        errors.extend(verify_app_gender(master_glossary, src_text,
            gender_rows, normalize=_clean_tsv_cell))
        errors.extend(verify_context(brief_path, master_glossary, src_text))
        errors.extend(verify_target_language_guidance(brief_path, novel_profile))
        errors.extend(verify_cast_block(brief_path, master_glossary, src_text))
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=projected_pairs,
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label="GPT字典.txt",
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
                normalize_token=_clean_tsv_cell,
            )
        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        return ["GPT字典.txt", "SOURCE_CLEAN.txt", "TRANSLATOR_BRIEF.md", "postDict.txt", "preDict.txt"]

"""Thin file-contract adapter for AiNiee (4 distinct JSON tables)."""

from __future__ import annotations

import json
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
        seen_exclusions: set[str] = set()
        pre_trans: list[dict[str, str]] = []
        post_trans: list[dict[str, str]] = []
        guard_notes: list[str] = []

        for t in terms:
            info_bits = [str(t.get("category", ""))]
            if t.get("gender") in {"male", "female", "neutral"}:
                info_bits.append(f"gender={t['gender']}")
            neg_guards = [str(ng).strip() for ng in (t.get("negative_guards") or []) if isinstance(ng, str) and ng.strip()]
            if neg_guards:
                info_bits.append(f"do_not_force={'; '.join(neg_guards)}")
                guard_notes.append(f"- `{t['source']}` → `{t['target']}`: do not force on {', '.join(f'`{g}`' for g in neg_guards)}")
            info = ", ".join(b for b in info_bits if b)
            target_str = str(t["target"])
            for s in dict.fromkeys(str(x) for x in [t["source"], *(t.get("source_variants") or [])] if x):
                prompt_dict.append({"src": s, "dst": target_str, "info": info})
                # NEW-01: exclusion_list.json preserves raw tokens verbatim; include ONLY source == target retention tokens.
                if s == target_str and s not in seen_exclusions:
                    seen_exclusions.add(s)
                    exclusion_list.append({"src": s, "info": info})
            for dep in t.get("deprecated_targets") or []:
                if isinstance(dep, dict) and dep.get("stale_target") and dep.get("replacement"):
                    post_trans.append(
                        {
                            "src": str(dep["stale_target"]),
                            "dst": str(dep["replacement"]),
                            "info": str(dep.get("rationale", "")),
                        }
                    )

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

        cast_block = always_inject_cast_gender_block(master_glossary.get("terms", []), source_text=src_text)
        target_guidance = build_target_language_guidance(novel_profile)
        guard_block = ""
        if guard_notes:
            guard_block = (
                "# NEGATIVE GUARDS (Context Exceptions — Do NOT Put in exclusion_list.json)\n"
                + "\n".join(guard_notes)
            )
        parts = [
            f"# AiNiee Translator Brief ({novel_profile['novel_id']} / {batch_id})",
            style_text.strip(),
            target_guidance,
            guard_block,
            cast_block.strip(),
        ]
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
        expected_source_sha: str | None = None,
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
        parsed_tables: dict[str, list[dict[str, str]]] = {}
        for tbl in req_tables:
            try:
                parsed = strict_json_loads((delivery_dir / tbl).read_text(encoding="utf-8"))
                if not isinstance(parsed, list):
                    errors.append(f"AiNiee {tbl} must be a JSON array")
                    continue
                req_k = req_keys_by_table[tbl]
                valid_rows: list[dict[str, str]] = []
                for idx, row in enumerate(parsed):
                    if not isinstance(row, dict):
                        errors.append(f"AiNiee {tbl}[{idx}] must be a JSON object")
                        continue
                    row_ok = True
                    for k in req_k:
                        if not isinstance(row.get(k), str):
                            errors.append(f"AiNiee {tbl}[{idx}].{k} must be a string")
                            row_ok = False
                    if row_ok:
                        valid_rows.append(row)
                parsed_tables[tbl] = valid_rows
            except Exception as exc:
                errors.append(f"AiNiee {tbl} invalid JSON: {exc}")
        if errors:
            return errors

        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        projected_pairs = [(row["src"], row["dst"]) for row in parsed_tables.get("prompt_dictionary.json", [])]
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=projected_pairs,
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label="prompt_dictionary.json",
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
            )
        )
        # NEW-01 guard: exclusion_list.json MUST contain ONLY active source==target retention tokens (never negative_guards or non-retention terms).
        retention_tokens: set[str] = set()
        approved_post: set[tuple[str, str]] = set()
        locked_targets: set[str] = set()
        locked_sources: set[str] = set()
        for t in master_glossary.get("terms") or []:
            if not isinstance(t, dict) or t.get("decision_status") == "deprecated":
                continue
            tgt = str(t.get("target", ""))
            is_lock = t.get("target_lock") == "ceo_lock"
            if is_lock and tgt:
                locked_targets.add(tgt)
            for s in [t.get("source", ""), *(t.get("source_variants") or [])]:
                if isinstance(s, str) and s:
                    if s == tgt:
                        retention_tokens.add(s)
                    if is_lock:
                        locked_sources.add(s)
            for dep in t.get("deprecated_targets") or []:
                if isinstance(dep, dict):
                    st = str(dep.get("stale_target") or "").strip()
                    rp = str(dep.get("replacement") or "").strip()
                    if st and rp:
                        approved_post.add((st, rp))
        for row in parsed_tables.get("exclusion_list.json", []):
            ex_src = row["src"].strip()
            if ex_src not in retention_tokens:
                errors.append(
                    f"AiNiee exclusion_list.json entry {ex_src!r} is not an active source==target retention token (negative_guard / non-retention tokens belong in TRANSLATOR_BRIEF.md)"
                )
        for idx, row in enumerate(parsed_tables.get("post_translation.json", [])):
            st_p, rp_p = row["src"], row["dst"]
            mutated_lock = next((lt for lt in sorted(locked_targets) if st_p and st_p in lt and lt.replace(st_p, rp_p) != lt), None)
            if mutated_lock is not None:
                errors.append(
                    f"AiNiee post_translation.json[{idx}] ({st_p!r} -> {rp_p!r}) would mutate ceo_lock target {mutated_lock!r}"
                )
            elif (st_p, rp_p) not in approved_post:
                errors.append(
                    f"AiNiee post_translation.json[{idx}] ({st_p!r} -> {rp_p!r}) is not an approved deprecated_target"
                )
        for idx, row in enumerate(parsed_tables.get("pre_translation.json", [])):
            pre_s, pre_d = row["src"], row["dst"]
            mutated_src = next((ls for ls in sorted(locked_sources) if pre_s and pre_s in ls and ls.replace(pre_s, pre_d) != ls), None)
            if mutated_src is not None:
                errors.append(
                    f"AiNiee pre_translation.json[{idx}] ({pre_s!r} -> {pre_d!r}) would mutate ceo_lock source {mutated_src!r}"
                )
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

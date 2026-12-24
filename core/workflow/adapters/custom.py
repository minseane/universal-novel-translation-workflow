"""Pure declarative JSON-configured custom W3 adapter (ZERO Python code execution / anti-RCE).

Loads column/delimiter mapping strictly from a validated JSON schema.
Forbids `.py` plugins, `eval`, `exec`, `importlib`, shell commands, or arbitrary callable hooks.
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any

from core.workflow.adapters._base import (
    BaseAdapter,
    _term_aliases,
    app_guidance,
    verify_app_gender,
    build_target_language_guidance,
    verify_cast_block,
    verify_context,
    verify_projected_glossary_semantics,
    verify_target_language_guidance,
)
from core.workflow.helpers import _common as c
from core.workflow.tests.validate_schemas import strict_json_loads

ALLOWED_CONFIG_KEYS = frozenset(
    {
        "schema_version",
        "adapter_name",
        "format",
        "filename",
        "delimiter",
        "include_header",
        "columns",
        "include_style_md",
        "include_cast_gender_md",
    }
)
ALLOWED_FORMATS = frozenset({"csv", "tsv", "json_array"})
ALLOWED_TERM_FIELDS = frozenset({"source", "target", "category", "gender", "info", "variants"})
FORBIDDEN_EXEC_KEYS = frozenset({"python", "script", "module", "exec", "eval", "command", "shell", "hook", "callable"})
RESERVED_CUSTOM_FILENAMES = frozenset(
    {"source_clean.txt", "custom_adapter_manifest.json", "style_brief.md", "cast_gender.md", "batch_state.json"}
)
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _is_safe_custom_filename(fname: Any) -> bool:
    if not isinstance(fname, str) or not fname:
        return False
    if not SAFE_FILENAME_RE.match(fname):
        return False
    if ".." in fname or fname.lower().endswith(".py") or fname.lower() in RESERVED_CUSTOM_FILENAMES:
        return False
    return True


def validate_custom_adapter_config(cfg: Any) -> list[str]:
    if not isinstance(cfg, dict):
        return ["custom adapter config must be a JSON object"]
    errors: list[str] = []
    for k in cfg:
        if k.lower() in FORBIDDEN_EXEC_KEYS:
            errors.append(f"SECURITY: executable key {k!r} is strictly forbidden in declarative custom adapter config")
        elif k not in ALLOWED_CONFIG_KEYS:
            errors.append(f"Unknown key {k!r} in declarative custom adapter config")
    fmt = cfg.get("format")
    if fmt not in ALLOWED_FORMATS:
        errors.append(f"format must be one of {sorted(ALLOWED_FORMATS)}, got {fmt!r}")
    fname = cfg.get("filename", "")
    if not _is_safe_custom_filename(fname):
        errors.append(f"Unsafe, reserved, or invalid output filename {fname!r}")
    if "delimiter" in cfg:
        delim = cfg["delimiter"]
        if not isinstance(delim, str) or len(delim) != 1 or delim in {"\r", "\n"}:
            errors.append(f"delimiter must be a single non-newline character, got {delim!r}")
    cols = cfg.get("columns")
    if not isinstance(cols, list) or not cols:
        errors.append("columns must be a non-empty list of {header, field} mappings")
    else:
        seen_headers: set[str] = set()
        seen_fields: set[str] = set()
        for idx, col in enumerate(cols):
            if not isinstance(col, dict) or not isinstance(col.get("header"), str) or not col["header"].strip() or col.get("field") not in ALLOWED_TERM_FIELDS:
                errors.append(f"columns[{idx}] must have non-empty string 'header' and 'field' in {sorted(ALLOWED_TERM_FIELDS)}")
                continue
            hdr = col["header"]
            if hdr in seen_headers:
                errors.append(f"columns[{idx}] duplicates header {hdr!r}")
            seen_headers.add(hdr)
            seen_fields.add(str(col["field"]))
        if "source" not in seen_fields or "target" not in seen_fields:
            errors.append("columns must include both 'source' and 'target' field mappings")
    return errors


def _extract_field(term: dict[str, Any], field: str) -> str:
    if field == "variants":
        return "|".join(_term_aliases(term)[1:])
    if field == "info":
        return f"{term.get('category', '')} ({term.get('gender', 'unknown')})"
    return str(term.get(field, ""))


class CustomDeclarativeAdapter(BaseAdapter):
    adapter_id = "custom"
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
        if adapter_config is None:
            raise ValueError("custom adapter requires declarative JSON adapter_config")
        errs = validate_custom_adapter_config(adapter_config)
        if errs:
            raise ValueError("; ".join(errs))

        out_dir.mkdir(parents=True, exist_ok=True)
        src_bytes = source_clean_path.read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        dest_src = c.assert_no_junction_escape(out_dir / "SOURCE_CLEAN.txt", out_dir)
        dest_data = c.assert_no_junction_escape(out_dir / str(adapter_config["filename"]), out_dir)
        c.atomic_write_bytes(dest_src, src_bytes, allowed_root=out_dir)

        gender_column = any(col["field"] in ("gender", "info") for col in adapter_config["columns"])
        terms, notes, cast_block = app_guidance(master_glossary, src_text, gender_column=gender_column)
        clean_style = style_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        context_block = (
            "Use the glossary in context, not as automatic replacements.\n" + "\n".join(notes)
            if notes
            else ""
        )
        fmt = adapter_config["format"]
        cols = adapter_config["columns"]

        has_variants_col = any(str(col["field"]) == "variants" for col in cols)
        expanded_terms: list[dict[str, Any]] = []
        for t in terms:
            if has_variants_col:
                expanded_terms.append(t)
            else:
                aliases = _term_aliases(t)
                for al in aliases:
                    expanded_terms.append(t if al == str(t.get("source", "")) else {**t, "source": al})

        if fmt == "json_array":
            rows = [{str(col["header"]): _extract_field(t, str(col["field"])) for col in cols} for t in expanded_terms]
            c.atomic_write_bytes(dest_data, (json.dumps(rows, ensure_ascii=False, indent=2) + "\n").encode("utf-8"), allowed_root=out_dir)
        else:
            delim = "\t" if fmt == "tsv" else str(adapter_config.get("delimiter", ","))
            buf = io.StringIO()
            writer = csv.writer(buf, delimiter=delim, lineterminator="\n")
            if adapter_config.get("include_header", True):
                writer.writerow([str(col["header"]) for col in cols])
            for t in expanded_terms:
                writer.writerow([_extract_field(t, str(col["field"])) for col in cols])
            c.atomic_write_bytes(dest_data, buf.getvalue().encode("utf-8"), allowed_root=out_dir)

        written = {"source_clean": dest_src, "glossary": dest_data}
        include_style = bool(adapter_config.get("include_style_md", True))
        include_cast = bool(adapter_config.get("include_cast_gender_md", True))
        if master_glossary.get("schema_version") == 2:
            if include_style and not include_cast and cast_block:
                clean_style += "\n\n" + cast_block.strip()
            if include_cast and not include_style:
                cast_block = "\n\n".join(p for p in (clean_style, context_block, build_target_language_guidance(novel_profile), cast_block.strip()) if p) + "\n"
        if include_style:
            ds = c.assert_no_junction_escape(out_dir / "style_brief.md", out_dir)
            target_guidance = build_target_language_guidance(novel_profile)
            s_body = "\n\n".join(p for p in (clean_style, context_block, target_guidance) if p) + "\n"
            c.atomic_write_bytes(ds, s_body.encode("utf-8"), allowed_root=out_dir)
            written["style_brief"] = ds
        if include_cast:
            dc = c.assert_no_junction_escape(out_dir / "cast_gender.md", out_dir)
            c.atomic_write_bytes(
                dc,
                (cast_block or "# CAST - CHARACTER GENDERS\n(none)\n").encode("utf-8"),
                allowed_root=out_dir,
            )
            written["cast_gender"] = dc

        # Save verified config copy for delivery verification
        delim_saved = "\t" if fmt == "tsv" else (str(adapter_config.get("delimiter", ",")) if fmt == "csv" else None)
        include_hdr = bool(adapter_config.get("include_header", True))
        headers_saved = [str(col["header"]) for col in cols]
        columns_saved = [{"header": str(col["header"]), "field": str(col["field"])} for col in cols]
        manifest_dest = c.assert_no_junction_escape(out_dir / "custom_adapter_manifest.json", out_dir)
        c.atomic_write_bytes(
            manifest_dest,
            (
                json.dumps(
                    {
                        "filename": str(adapter_config["filename"]),
                        "format": fmt,
                        "delimiter": delim_saved,
                        "include_header": include_hdr,
                        "headers": headers_saved,
                        "columns": columns_saved,
                        "include_style_md": include_style,
                        "include_cast_gender_md": include_cast,
                    },
                    indent=2,
                )
                + "\n"
            ).encode("utf-8"),
            allowed_root=out_dir,
        )
        return written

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
        if not (delivery_dir / "SOURCE_CLEAN.txt").is_file():
            errors.append("custom delivery missing SOURCE_CLEAN.txt")
        mf = delivery_dir / "custom_adapter_manifest.json"
        if not mf.is_file():
            errors.append("custom delivery missing custom_adapter_manifest.json")
            return errors
        obj = strict_json_loads(mf.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            return ["custom_adapter_manifest.json must be a JSON object"]
        fname = obj.get("filename", "")
        if not _is_safe_custom_filename(fname):
            errors.append(f"custom delivery manifest has unsafe or reserved filename {fname!r}")
            return errors
        try:
            target_p = c.assert_no_junction_escape(delivery_dir / str(fname), delivery_dir)
        except Exception as exc:
            errors.append(f"custom delivery filename escapes delivery_dir: {exc}")
            return errors
        parsed_json_rows: list[dict[str, Any]] | None = None
        parsed_csv_rows: list[list[str]] | None = None
        fmt = str(obj.get("format", ""))
        headers = obj.get("headers")
        if not target_p.is_file():
            errors.append(f"custom delivery missing declared glossary file {fname!r}")
        else:
            try:
                raw_data = target_p.read_text(encoding="utf-8")
            except Exception as exc:
                errors.append(f"custom delivery glossary file {fname!r} unreadable UTF-8: {exc}")
                raw_data = None
            if raw_data is not None:
                if fmt == "json_array":
                    try:
                        parsed = strict_json_loads(raw_data)
                    except Exception as exc:
                        errors.append(f"custom delivery glossary {fname!r} invalid JSON: {exc}")
                    else:
                        if not isinstance(parsed, list):
                            errors.append(f"custom delivery glossary {fname!r} must be a JSON array")
                        else:
                            json_ok = True
                            for idx, row in enumerate(parsed):
                                if not isinstance(row, dict):
                                    errors.append(f"custom delivery glossary {fname!r}[{idx}] must be an object")
                                    json_ok = False
                                    break
                                if isinstance(headers, list) and any(h not in row for h in headers):
                                    errors.append(f"custom delivery glossary {fname!r}[{idx}] missing declared headers {headers!r}")
                                    json_ok = False
                                    break
                            if json_ok:
                                parsed_json_rows = parsed
                elif fmt in {"csv", "tsv"}:
                    delim = "\t" if fmt == "tsv" else str(obj.get("delimiter") or ",")
                    # Detect unclosed RFC-4180 quoted field at EOF (while allowing literal quotes inside unquoted fields)
                    in_quote = False
                    at_field_start = True
                    i_ch = 0
                    n_ch = len(raw_data)
                    while i_ch < n_ch:
                        ch = raw_data[i_ch]
                        if in_quote:
                            if ch == '"':
                                if i_ch + 1 < n_ch and raw_data[i_ch + 1] == '"':
                                    i_ch += 2
                                    continue
                                in_quote = False
                        else:
                            if at_field_start and ch == '"':
                                in_quote = True
                                at_field_start = False
                            elif ch == delim or ch in ("\n", "\r"):
                                at_field_start = True
                            else:
                                at_field_start = False
                        i_ch += 1
                    if in_quote:
                        errors.append(f"custom delivery glossary {fname!r} has unclosed quoted field (possible truncated CSV/TSV)")
                    try:
                        rows = list(csv.reader(io.StringIO(raw_data), delimiter=delim, strict=True))
                    except Exception as exc:
                        errors.append(f"custom delivery glossary {fname!r} invalid CSV/TSV: {exc}")
                    else:
                        csv_ok = True
                        if obj.get("include_header", True) and isinstance(headers, list):
                            if not rows or rows[0] != headers:
                                errors.append(f"custom delivery glossary {fname!r} header mismatch: expected {headers!r}")
                                csv_ok = False
                        if isinstance(headers, list):
                            for r_idx, row in enumerate(rows, start=1):
                                if row and len(row) != len(headers):
                                    errors.append(
                                        f"custom delivery glossary {fname!r} row {r_idx} has {len(row)} columns, expected {len(headers)}"
                                    )
                                    csv_ok = False
                                    break
                        if csv_ok:
                            parsed_csv_rows = rows[1:] if obj.get("include_header", True) else rows
                else:
                    errors.append(f"custom delivery manifest has unsupported format {fmt!r}")
        if obj.get("include_style_md") and not (delivery_dir / "style_brief.md").is_file():
            errors.append("custom delivery missing style_brief.md")
        if obj.get("include_cast_gender_md") and not (delivery_dir / "cast_gender.md").is_file():
            errors.append("custom delivery missing cast_gender.md")
        if errors:
            return errors

        # Resolve column -> semantic field mapping (manifest columns preferred; exact legacy header fallback).
        col_defs: list[tuple[str, str]] = []
        raw_cols = obj.get("columns")
        if isinstance(raw_cols, list) and raw_cols:
            for idx, col in enumerate(raw_cols):
                if (
                    not isinstance(col, dict)
                    or not isinstance(col.get("header"), str)
                    or not col["header"].strip()
                    or col.get("field") not in ALLOWED_TERM_FIELDS
                ):
                    errors.append(f"custom_adapter_manifest.json columns[{idx}] invalid")
                    return errors
                col_defs.append((col["header"], str(col["field"])))
            if isinstance(headers, list) and [h for h, _ in col_defs] != headers:
                errors.append("custom_adapter_manifest.json columns headers mismatch manifest headers")
                return errors
        elif isinstance(headers, list) and all(isinstance(h, str) for h in headers):
            cfg_cols = self.config.get("columns") if isinstance(getattr(self, "config", None), dict) else None
            if isinstance(cfg_cols, list) and len(cfg_cols) == len(headers) and [str(x.get("header", "")) for x in cfg_cols if isinstance(x, dict)] == headers:
                col_defs = [(str(x["header"]), str(x["field"])) for x in cfg_cols]
            else:
                col_defs = [(h, h.strip().lower()) for h in headers]

        src_cols = [(idx, h) for idx, (h, f) in enumerate(col_defs) if f == "source"]
        dst_cols = [(idx, h) for idx, (h, f) in enumerate(col_defs) if f == "target"]
        var_cols = [(idx, h) for idx, (h, f) in enumerate(col_defs) if f == "variants"]
        if not src_cols or not dst_cols:
            errors.append("custom_adapter_manifest.json missing resolvable 'source'/'target' column mapping")
            return errors

        projected_pairs: list[tuple[str, str]] = []
        src_idx, src_hdr = src_cols[0]
        dst_idx, dst_hdr = dst_cols[0]
        if parsed_json_rows is not None:
            for r_idx, row in enumerate(parsed_json_rows):
                sv_raw = row.get(src_hdr)
                dv_raw = row.get(dst_hdr)
                if not isinstance(sv_raw, str) or not isinstance(dv_raw, str):
                    errors.append(f"custom delivery glossary {fname!r}[{r_idx}] source/target must be strings")
                    return errors
                projected_pairs.append((sv_raw, dv_raw))
                for _vi, vh in var_cols:
                    vv_raw = row.get(vh, "")
                    if not isinstance(vv_raw, str):
                        errors.append(f"custom delivery glossary {fname!r}[{r_idx}].{vh} must be a string")
                        return errors
                    for al in vv_raw.split("|"):
                        if al:
                            projected_pairs.append((al, dv_raw))
        elif parsed_csv_rows is not None:
            for row in parsed_csv_rows:
                if not row:
                    continue
                if src_idx >= len(row) or dst_idx >= len(row):
                    errors.append(f"custom delivery glossary {fname!r} row too short for source/target columns")
                    return errors
                sv = row[src_idx]
                dv = row[dst_idx]
                projected_pairs.append((sv, dv))
                for vi, _vh in var_cols:
                    if vi < len(row):
                        for al in row[vi].split("|"):
                            if al:
                                projected_pairs.append((al, dv))

        src_bytes = (delivery_dir / "SOURCE_CLEAN.txt").read_bytes()
        src_text = src_bytes.decode("utf-8", errors="strict")
        if master_glossary.get("schema_version") == 2:
            include_style, include_cast = obj.get("include_style_md"), obj.get("include_cast_gender_md")
            style_path = delivery_dir / ("style_brief.md" if include_style else "cast_gender.md")
            cast_path = delivery_dir / ("cast_gender.md" if include_cast else "style_brief.md")
            if not (include_style or include_cast):
                return ["W2_CONTEXT_MISSING: enable style or cast for the book's instructions"]
            for flag, filename in ((include_style, "style_brief.md"), (include_cast, "cast_gender.md")):
                if bool(flag) != (delivery_dir / filename).is_file():
                    errors.append(f"W2_CONFIG_MISMATCH: {filename}")
            gender_cols = [(i, h, f) for i, (h, f) in enumerate(col_defs) if f in ("gender", "info")]
            if gender_cols:
                gender_rows = []
                for row in parsed_json_rows or parsed_csv_rows or []:
                    if not row:
                        continue
                    def cell(i, h):
                        return row.get(h, "") if isinstance(row, dict) else row[i]
                    names = [cell(src_idx, src_hdr)]
                    for i, h in var_cols:
                        names.extend(cell(i, h).split("|"))
                    for i, h, field in gender_cols:
                        value = str(cell(i, h))
                        gender = value.rpartition("(")[2].removesuffix(")") if field == "info" else value
                        gender_rows.extend((alias, gender) for alias in names if alias)
                errors.extend(verify_app_gender(master_glossary, src_text, gender_rows))
            errors.extend(verify_context(style_path, master_glossary, src_text))
            errors.extend(verify_target_language_guidance(style_path, novel_profile))
            errors.extend(verify_cast_block(cast_path, master_glossary, src_text, gender_column=bool(gender_cols)))
        else:
            style_path = delivery_dir / "style_brief.md"
            cast_path = delivery_dir / "cast_gender.md"
            errors.extend(verify_context(style_path, master_glossary, src_text))
            if obj.get("include_style_md") or style_path.is_file():
                errors.extend(verify_target_language_guidance(style_path, novel_profile))
            if obj.get("include_cast_gender_md") or cast_path.is_file():
                errors.extend(verify_cast_block(cast_path, master_glossary, src_text))
        errors.extend(
            verify_projected_glossary_semantics(
                projected_pairs=projected_pairs,
                master_glossary=master_glossary,
                source_text=src_text,
                artifact_label=str(fname),
                w2_decisions=w2_decisions,
                expected_source_sha=expected_source_sha,
                source_bytes=src_bytes,
            )
        )
        return errors

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        files = ["SOURCE_CLEAN.txt", "custom_adapter_manifest.json"]
        mf = delivery_dir / "custom_adapter_manifest.json"
        if mf.is_file():
            obj = strict_json_loads(mf.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                fname = obj.get("filename", "")
                if _is_safe_custom_filename(fname):
                    files.append(str(fname))
                if obj.get("include_style_md") or (delivery_dir / "style_brief.md").is_file():
                    files.append("style_brief.md")
                if obj.get("include_cast_gender_md") or (delivery_dir / "cast_gender.md").is_file():
                    files.append("cast_gender.md")
        return sorted(set(files))

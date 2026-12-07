#!/usr/bin/env python3
"""UNTW Batch, Onboarding, Multilang Hygiene, Lane B Planning & Lifecycle CLI Helper."""

from __future__ import annotations

import contextlib
import hashlib
import html
import json
import math
import os
import posixpath
import re
import shutil
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.adapters._base import active_projected_terms, always_inject_cast_gender_block  # noqa: E402
from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

PUA_RE = re.compile(r"[\uE000-\uF8FF\U000F0000-\U000FFFFD\U00100000-\U0010FFFD]")
NON_BODY_TITLE_RE = re.compile(
    r"(?i)\b(?:patreon|ko-fi|copyright|table\s+of\s+contents|cover\s+page|title\s+page|dedication|support\s+on)\b"
)
DEFAULT_FALLBACKS_BY_LANG = {
    "zh": ["utf-8-sig", "utf-8", "gb18030", "big5"],
    "ja": ["utf-8-sig", "utf-8", "cp932", "euc_jp"],
    "ko": ["utf-8-sig", "utf-8", "cp949", "euc_kr"],
    "en": ["utf-8-sig", "utf-8", "cp1252", "latin-1"],
}
DEFAULT_DENSITY_BY_LANG = {"zh": 0.50, "ja": 0.60, "ko": 0.70, "en": 1.00, "vi": 1.20}


# ---------------------------------------------------------------------------
# Preset Seed Loader (1-Time Seed at /new -> Frozen into NOVEL_PROFILE.json)
# ---------------------------------------------------------------------------

def _load_preset_json(path: Path) -> dict[str, Any]:
    if path.is_file():
        return vs.strict_json_loads(c.read_utf8_strict(path))
    return {}


def build_effective_config(
    workspace: Path,
    *,
    source_lang: str,
    target_lang: str,
    primary_genre: str,
    secondary_mixins: list[str],
    source_override_encoding: str | None = None,
) -> tuple[dict[str, Any], str]:
    src_dir = workspace / "presets" / "source_languages" / source_lang
    src_preset = _load_preset_json(src_dir / "hygiene_patterns.json")
    if not src_preset:
        src_preset = _load_preset_json(workspace / "presets" / "source_languages" / "_template" / "hygiene_patterns.json")

    dst_dir = workspace / "presets" / "target_languages" / target_lang
    dst_preset = _load_preset_json(dst_dir / "profile.json")
    if not dst_preset:
        dst_preset = _load_preset_json(workspace / "presets" / "target_languages" / "_template" / "profile.json")

    enc_fallbacks = list(src_preset.get("encoding_fallbacks") or DEFAULT_FALLBACKS_BY_LANG.get(source_lang, ["utf-8-sig", "utf-8"]))
    if source_override_encoding:
        enc_fallbacks = [source_override_encoding] + [
            e for e in enc_fallbacks if e.lower() != source_override_encoding.lower()
        ]

    heading_regex = str(
        src_preset.get("heading_regex")
        or r"^(?:Chapter\s+[0-9]+|Chương\s+[0-9]+|第[0-9一二三四五六七八九十百千万两兩０-９]+[章话話回节節]|\d+화)(?:\s|$|[:：.\-—–\s].*)$"
    )

    src_markers = dict(src_preset.get("detection_markers") or {"script": "latin", "stopwords": []})
    dst_markers = dict(dst_preset.get("detection_markers") or {"script": "latin", "stopwords": []})
    if not dst_markers.get("stopwords") and target_lang == "ja":
        dst_markers = {
            "script": "japanese",
            "kana_required": True,
            "stopwords": ["の", "に", "は", "を", "た", "が", "で", "て", "と", "し"],
        }

    eff = {
        "seeded_from": {
            "source_language": source_lang,
            "target_language": target_lang,
            "primary_genre": primary_genre,
            "secondary_mixins": list(secondary_mixins),
        },
        "source_density_factor": float(src_preset.get("density_factor", DEFAULT_DENSITY_BY_LANG.get(source_lang, 1.0))),
        "target_density_factor": float(dst_preset.get("density_factor", DEFAULT_DENSITY_BY_LANG.get(target_lang, 1.0))),
        "target_inflected": bool(dst_preset.get("inflected", False)),
        "min_ratio_chars": int(dst_preset.get("min_ratio_chars", 80)),
        "source_detection_markers": src_markers,
        "target_detection_markers": dst_markers,
        "encoding_fallbacks": enc_fallbacks,
        "punctuation_policy": dict(
            dst_preset.get("punctuation_policy")
            or {
                "flag_fullwidth_cjk_punct": True,
                "flag_fullwidth_bracket_spacing": True,
                "flag_fullwidth_ellipsis": True,
                "flag_unusual_whitespace": True,
                "flag_empty_parens": True,
                "soft_em_dash_warning": True,
                "dialogue_quote_style": "double_quotes",
            }
        ),
        "capitalization_policy": dict(
            dst_preset.get("capitalization_policy")
            or {"enabled": True, "enforce_sentence_start": True, "lowercase_prefix_mid_sentence": True}
        ),
        "hygiene_patterns": {
            "heading_regex": heading_regex,
            "noise_line_patterns": list(src_preset.get("noise_line_patterns", [])),
            "dialogue_quote_openers": list(src_preset.get("dialogue_quote_openers", ["“", "「", "『", '"'])),
            "two_in_one_markers": list(src_preset.get("two_in_one_markers", ["二合一"])),
            "author_note_patterns": list(src_preset.get("author_note_patterns", [])),
        },
    }
    return eff, heading_regex


def _decode_with_fallbacks(raw: bytes, fallbacks: list[str], forced_encoding: str | None = None) -> tuple[str, str, bool]:
    """Decode bytes strictly returning (text, detected_encoding, had_bom)."""
    bom_enc: str | None = None
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        bom_enc = "utf-32"
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        bom_enc = "utf-16"
    elif raw.startswith(b"\xef\xbb\xbf"):
        bom_enc = "utf-8-sig"
    had_bom = bom_enc is not None
    if forced_encoding:
        candidates = [forced_encoding]
    else:
        candidates = list(fallbacks) if fallbacks else ["utf-8-sig", "utf-8"]
        if bom_enc:
            candidates = [bom_enc] + [e for e in candidates if e.lower() != bom_enc.lower()]
    last_err: Exception | None = None
    for enc in candidates:
        try:
            text = raw.decode(enc, errors="strict")
            if "\ufffd" in text:
                raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", f"Replacement U+FFFD found when decoding with {enc}")
            return text, enc, had_bom
        except UnicodeDecodeError as exc:
            last_err = exc
    raise c.UNTWError(c.EXIT_IO, "DECODE_ERROR", f"Cannot decode source using {candidates}: {last_err}")


def _detect_eol(text: str) -> str:
    has_crlf = "\r\n" in text
    stripped_crlf = text.replace("\r\n", "")
    has_lf = "\n" in stripped_crlf
    has_cr = "\r" in stripped_crlf
    kinds = sum(bool(x) for x in (has_crlf, has_lf, has_cr))
    if kinds > 1:
        return "MIXED"
    if has_crlf:
        return "CRLF"
    if has_cr:
        return "CR"
    return "LF"


def _pua_stats(text: str) -> tuple[int, float]:
    non_ws = [ch for ch in text if not ch.isspace()]
    if not non_ws:
        return 0, 0.0
    pua_count = len(PUA_RE.findall(text))
    return pua_count, round(pua_count / len(non_ws), 6)


# ---------------------------------------------------------------------------
# Subcommand: init-novel & prefs-get/prefs-set
# ---------------------------------------------------------------------------

def cmd_init_novel(args: Any, workspace: Path) -> dict[str, Any]:
    novel_id = c.validate_safe_id(args.novel, "novel_id")
    novels_root = workspace / "novels"
    novels_root.mkdir(parents=True, exist_ok=True)

    # Case-insensitive collision scan
    existing_dir: Path | None = None
    for item in novels_root.iterdir():
        if item.name.lower() == novel_id.lower() and item.name != "_template":
            existing_dir = item
            break

    if existing_dir is not None:
        max_mapped = 0
        max_posted = 0
        active_ids: list[str] = []
        if (existing_dir / "CHAPTER_MAP.csv").is_file():
            for row in c.load_chapter_map(existing_dir):
                ch = int(row["canonical_chapter"])
                max_mapped = max(max_mapped, ch)
                if row["posted"].lower() == "true":
                    max_posted = max(max_posted, ch)
        if (existing_dir / "ACTIVE_BATCHES.json").is_file():
            ab = c.load_active_batches(existing_dir)
            active_ids = [b["batch_id"] for b in ab.get("active_batches", []) if b.get("status") == "in_progress"]
        payload = {
            "status": "EXISTING_NOVEL_DISPATCH",
            "triage": "EXISTING_NOVEL_DISPATCH",
            "novel_id": existing_dir.name,
            "max_mapped_chapter": max_mapped,
            "max_posted_chapter": max_posted,
            "active_batch_ids": active_ids,
            "dispatch_routes": ["next_batch", "incremental_source", "w5_maintenance"],
        }
        if args.check_only:
            return payload
        raise c.UNTWError(c.EXIT_CONFLICT, "EXISTING_NOVEL_DISPATCH", f"Novel {existing_dir.name!r} already exists; overwrite forbidden.", payload)

    if args.check_only:
        return {"status": "OK", "triage": "NEW_NOVEL", "novel_id": novel_id}

    mixins = list(args.secondary_mixin or [])
    if len(mixins) > 2 or len(set(mixins)) != len(mixins) or args.primary_genre in mixins:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_GENRE_MIXINS", "secondary_mixins must have <=2 unique slugs distinct from primary_genre.")

    w3_lane = args.w3_lane
    w3_adapter = args.w3_adapter
    if w3_lane == "agent_direct":
        w3_adapter = "agent_direct"
    elif w3_adapter == "agent_direct":
        w3_lane = "agent_direct"

    eff_cfg, heading_regex = build_effective_config(
        workspace,
        source_lang=args.source_lang,
        target_lang=args.target_lang,
        primary_genre=args.primary_genre,
        secondary_mixins=mixins,
        source_override_encoding=args.source_encoding,
    )

    tpl_dir = workspace / "novels" / "_template"
    target_dir = c.assert_no_junction_escape(novels_root / novel_id, novels_root)
    stage_dir = novels_root / f".init_stage_{novel_id}_{os.getpid()}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    try:
        shutil.copytree(tpl_dir, stage_dir)
        now = c.utc_now_iso()
        profile = vs.strict_json_loads(c.read_utf8_strict(stage_dir / "NOVEL_PROFILE.json"))
        profile.update(
            {
                "novel_id": novel_id,
                "display_title": args.title or novel_id,
                "source_language": args.source_lang,
                "target_language": args.target_lang,
                "primary_genre": args.primary_genre,
                "secondary_mixins": mixins,
                "source_encoding": args.source_encoding or eff_cfg["encoding_fallbacks"][0],
                "chapter_heading_regex": heading_regex,
                "w3_lane": w3_lane,
                "w3_adapter": w3_adapter,
                "qa_mode": args.qa_mode,
                "review_scope": args.review_scope,
                "post_w4_mode": args.post_w4_mode,
                "ruby_policy": args.ruby_policy,
                "export_profile": {
                    "publish_format": args.publish_format,
                    "full_reader_format": args.reader_format,
                    "source_input_format": args.source_input_format,
                    "custom_template_path": args.custom_template_path,
                },
                "effective_config": eff_cfg,
            }
        )
        errs = vs.validate_document("NOVEL_PROFILE", profile)
        if errs:
            raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0], {"errors": errs})
        c.atomic_write_json(stage_dir / "NOVEL_PROFILE.json", profile, allowed_root=novels_root)

        ab = vs.strict_json_loads(c.read_utf8_strict(stage_dir / "ACTIVE_BATCHES.json"))
        ab["novel_id"] = novel_id
        ab["updated_at"] = now
        c.atomic_write_json(stage_dir / "ACTIVE_BATCHES.json", ab, allowed_root=novels_root)

        mg = vs.strict_json_loads(c.read_utf8_strict(stage_dir / "MASTER_GLOSSARY.json"))
        mg["novel_id"] = novel_id
        mg["updated_at"] = now
        mg["terms"] = []
        c.atomic_write_json(stage_dir / "MASTER_GLOSSARY.json", mg, allowed_root=novels_root)

        c.atomic_write_json(stage_dir / "history" / "authority_version.json", {"authority_version": 1, "updated_at": now}, allowed_root=novels_root)
        (stage_dir / "staging").mkdir(parents=True, exist_ok=True)
        os.rename(stage_dir, target_dir)
    except Exception:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise

    if args.register_local:
        uc_dir = workspace / "user_config"
        uc_dir.mkdir(parents=True, exist_ok=True)
        reg_file = uc_dir / "registered_novels.json"
        reg = vs.strict_json_loads(c.read_utf8_strict(reg_file)) if reg_file.is_file() else {"registered_novels": []}
        if novel_id not in reg["registered_novels"]:
            reg["registered_novels"].append(novel_id)
            c.atomic_write_json(reg_file, reg, allowed_root=workspace)

    return {
        "status": "OK",
        "triage": "NEW_NOVEL",
        "novel_id": novel_id,
        "novel_dir": str(target_dir),
        "w3_lane": w3_lane,
        "w3_adapter": w3_adapter,
        "qa_mode": args.qa_mode,
        "review_scope": args.review_scope,
    }


def cmd_prefs(args: Any, workspace: Path) -> dict[str, Any]:
    uc_dir = workspace / "user_config"
    uc_dir.mkdir(parents=True, exist_ok=True)
    pfile = c.assert_no_junction_escape(uc_dir / "USER_PREFERENCES.json", workspace)
    if pfile.is_file():
        prefs = c.load_json_validated(pfile, "USER_PREFERENCES", apply_defaults=True)
    else:
        prefs = vs.apply_legacy_defaults("USER_PREFERENCES", {"schema_version": 1})

    if args.subcmd == "prefs-get":
        return {"status": "OK", "preferences": prefs}

    # prefs-set
    if args.language is not None:
        prefs["language"] = args.language
    if args.adaptive_level is not None:
        prefs["adaptive_level_enabled"] = args.adaptive_level == "on"
    if args.guidance_level is not None:
        prefs["guidance_level"] = args.guidance_level
    if args.session_habit is not None:
        prefs["session_habit"] = args.session_habit
    if args.mark_nudge_shown:
        prefs["level_nudge_shown"] = True
    for item in args.lang_prof or []:
        if "=" not in item:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_LANG_PROF", f"Expected lang=level, got {item!r}")
        lang_k, lvl = item.split("=", 1)
        prefs["language_proficiency"][lang_k.strip()] = lvl.strip()

    errs = vs.validate_document("USER_PREFERENCES", prefs)
    if errs:
        raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0], {"errors": errs})
    c.atomic_write_json(pfile, prefs, allowed_root=workspace)
    return {"status": "OK", "preferences": prefs}


# ---------------------------------------------------------------------------
# Subcommand: probe-source & convert-source v2 (Dirty EPUB + Ruby + LitRPG)
# ---------------------------------------------------------------------------

def cmd_probe_source(args: Any, workspace: Path) -> dict[str, Any]:
    src_path = Path(args.source).resolve()
    raw = c.read_bytes_strict(src_path)
    raw_sha = c.sha256_bytes(raw)

    fallbacks = DEFAULT_FALLBACKS_BY_LANG.get(args.source_lang or "zh", ["utf-8-sig", "utf-8"])
    heading_regex = r"^(?:Chapter\s+[0-9]+|Chương\s+[0-9]+|第[0-9一二三四五六七八九十百千万两兩０-９]+[章话話回节節]|\d+화)(?:\s|$|[:：.\-—–\s].*)$"
    guards: list[dict[str, str]] = []
    dialogue_openers = ("“", "「", "『", '"')

    if args.novel:
        nd = c.get_novel_dir(workspace, args.novel)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        eff = profile["effective_config"]
        fallbacks = list(eff["encoding_fallbacks"])
        heading_regex = profile["chapter_heading_regex"]
        guards = list(profile.get("false_heading_guards", []))
        dialogue_openers = tuple(eff["hygiene_patterns"].get("dialogue_quote_openers", dialogue_openers))

    text, det_enc, had_bom = _decode_with_fallbacks(raw, fallbacks, args.source_encoding)
    eol = _detect_eol(text)
    pua_count, pua_ratio = _pua_stats(text)
    spans = c.parse_chapters_from_bytes(
        raw,
        heading_regex,
        false_heading_guards=guards,
        dialogue_openers=dialogue_openers,
        encoding=det_enc,
    )
    ch_nums = [s.chapter_num for s in spans]
    dup_nums = sorted({n for n, cnt in Counter(ch_nums).items() if cnt > 1})
    unique_nums = sorted(set(ch_nums))

    delivery_state = "NEW"
    if args.known_sha:
        delivery_state = "DELIVER_ONLY" if args.known_sha.lower() == raw_sha else "RESUME"

    sample_indices: list[int] = []
    if unique_nums:
        sample_indices = sorted({unique_nums[0], unique_nums[len(unique_nums) // 2], unique_nums[-1]})

    return {
        "status": "OK",
        "source_path": str(src_path),
        "sha256": raw_sha,
        "delivery_state": delivery_state,
        "detected_encoding": det_enc,
        "has_bom": had_bom,
        "source_eol": eol,
        "bytes": len(raw),
        "lines": len(text.splitlines()),
        "pua_char_count": pua_count,
        "pua_ratio": pua_ratio,
        "pua_obfuscation_warning": pua_ratio >= 0.02,
        "chapter_count": len(unique_nums),
        "chapter_range": [unique_nums[0], unique_nums[-1]] if unique_nums else [],
        "duplicate_chapter_numbers": dup_nums,
        "first_heading": spans[0].heading_line if spans else None,
        "last_heading": spans[-1].heading_line if spans else None,
        "stratified_sample_chapters": sample_indices,
        "coverage_checkpoint": {
            "path": str(src_path),
            "sha256": raw_sha,
            "coverage_status": "SAMPLED" if unique_nums else "EMPTY",
            "sampled_chapters": sample_indices,
        },
    }


class _EpubHtmlToText(HTMLParser):
    """Stdlib XHTML/HTML converter preserving <hr> -> ***, LitRPG <table> -> pipe blocks, Ruby policies."""

    def __init__(self, ruby_policy: str) -> None:
        super().__init__(convert_charrefs=True)
        self.ruby_policy = ruby_policy
        self.lines: list[str] = []
        self._buf: list[str] = []
        self._skip_depth = 0
        self._in_ruby = False
        self._in_rt = False
        self._in_rp = False
        self._rb_buf: list[str] = []
        self._rt_buf: list[str] = []
        self._in_table = False
        self._row_cells: list[str] = []
        self._cell_buf: list[str] = []
        self._in_cell = False
        self.dual_ruby_warnings: list[str] = []
        self.stripped_vertical_css = False

    def _flush_buf(self) -> None:
        text = "".join(self._buf).strip()
        if text:
            self.lines.append(re.sub(r"[ \t]+", " ", text))
        self._buf.clear()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "writing-mode" in attr_map.get("style", "").lower() and "vertical" in attr_map.get("style", "").lower():
            self.stripped_vertical_css = True
        if t in {"style", "script", "head"}:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "hr":
            self._flush_buf()
            self.lines.append("***")
            return
        if t == "br":
            self._flush_buf()
            return
        if t == "ruby":
            self._in_ruby = True
            self._in_rt = False
            self._in_rp = False
            self._rb_buf.clear()
            self._rt_buf.clear()
            return
        if t == "rt" and self._in_ruby:
            self._in_rt = True
            return
        if t == "rp" and self._in_ruby:
            self._in_rp = True
            return
        if t == "table":
            self._flush_buf()
            self._in_table = True
            return
        if t == "tr" and self._in_table:
            self._row_cells.clear()
            return
        if t in {"td", "th"} and self._in_table:
            self._in_cell = True
            self._cell_buf.clear()
            return
        if t in {"p", "div", "h1", "h2", "h3", "h4", "li"}:
            self._flush_buf()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"style", "script", "head"}:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t == "rt" and self._in_ruby:
            self._in_rt = False
            return
        if t == "rp" and self._in_ruby:
            self._in_rp = False
            return
        if t == "ruby" and self._in_ruby:
            base = "".join(self._rb_buf).strip()
            rt = "".join(self._rt_buf).strip()
            self._in_ruby = False
            self._in_rt = False
            self._in_rp = False
            rendered = _render_ruby(base, rt, self.ruby_policy, self.dual_ruby_warnings)
            target = self._cell_buf if self._in_cell else self._buf
            target.append(rendered)
            return
        if t in {"td", "th"} and self._in_cell:
            self._row_cells.append("".join(self._cell_buf).strip())
            self._in_cell = False
            self._cell_buf.clear()
            return
        if t == "tr" and self._in_table:
            if self._row_cells:
                self.lines.append("| " + " | ".join(self._row_cells) + " |")
            self._row_cells.clear()
            return
        if t == "table" and self._in_table:
            self._in_table = False
            return
        if t in {"p", "div", "h1", "h2", "h3", "h4", "li"}:
            self._flush_buf()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            if "writing-mode" in data.lower() and "vertical" in data.lower():
                self.stripped_vertical_css = True
            return
        if self._in_ruby:
            if self._in_rp:
                return
            if self._in_rt:
                self._rt_buf.append(data)
            else:
                self._rb_buf.append(data)
            return
        if self._in_cell:
            self._cell_buf.append(data)
            return
        self._buf.append(data)

    def finalize(self) -> str:
        self._flush_buf()
        return "\n".join(self.lines)


def _render_ruby(base: str, rt: str, policy: str, warnings: list[str]) -> str:
    if not rt:
        return base
    if policy == "strip":
        return base
    if policy == "preserve_dual_warning":
        warnings.append(f"{base}({rt})")
        return f"{base}({rt})"
    return f"{base}({rt})"


def _normalize_inline_ruby(text: str, ruby_policy: str) -> tuple[str, list[str]]:
    warnings: list[str] = []

    def _repl_xml(m: re.Match[str]) -> str:
        return _render_ruby(m.group(1), m.group(2), ruby_policy, warnings)

    def _repl_aozora(m: re.Match[str]) -> str:
        return _render_ruby(m.group(1), m.group(2), ruby_policy, warnings)

    out = re.sub(r"<ruby>\s*(?:<rb>)?(.*?)(?:</rb>)?\s*(?:<rp>.*?</rp>)?\s*<rt>(.*?)</rt>\s*(?:<rp>.*?</rp>)?\s*</ruby>", _repl_xml, text)
    out = re.sub(r"[|｜]([^|\n《》]+)《([^》\n]+)》", _repl_aozora, out)
    return out, warnings


def _decode_epub_xhtml_strict(raw: bytes, fallbacks: list[str], forced_encoding: str | None = None) -> str:
    """Strictly decode EPUB XHTML bytes respecting XML/meta encoding declarations (never silently emitting U+FFFD)."""
    head = raw[:512].decode("ascii", errors="ignore")
    m = re.search(r'(?i)(?:encoding|charset)\s*=\s*["\']?([A-Za-z0-9._-]+)', head)
    cands: list[str] = []
    if forced_encoding:
        cands.append(forced_encoding)
    if m and m.group(1):
        cands.append(m.group(1))
    for fb in fallbacks:
        if fb not in cands:
            cands.append(fb)
    if "utf-8-sig" not in cands:
        cands.insert(0, "utf-8-sig")
    text, _enc, _bom = _decode_with_fallbacks(raw, cands, None)
    return text


def _extract_epub_entries(
    epub_path: Path,
    ruby_policy: str,
    preview_scope: bool,
    *,
    fallbacks: list[str] | None = None,
    forced_encoding: str | None = None,
) -> dict[str, Any]:
    entries = c.safe_zip_read(epub_path)
    lower_lookup = {k.lower(): k for k in entries}
    enc_fallbacks = list(fallbacks or ["utf-8-sig", "utf-8", "cp1252"])

    # Resolve OPF path from META-INF/container.xml or fallback
    opf_path: str | None = None
    container_key = lower_lookup.get("meta-inf/container.xml")
    if container_key:
        try:
            root = ET.fromstring(entries[container_key])
            for elem in root.iter():
                if elem.tag.endswith("rootfile") and elem.attrib.get("full-path"):
                    opf_path = urllib.parse.unquote(elem.attrib["full-path"]).replace("\\", "/")
                    break
        except ET.ParseError:
            opf_path = None
    if not opf_path:
        for k in sorted(entries):
            if k.lower().endswith(".opf"):
                opf_path = k
                break

    ordered_html_keys: list[str] = []
    if opf_path and opf_path.lower() in lower_lookup:
        real_opf_key = lower_lookup[opf_path.lower()]
        opf_dir = posixpath.dirname(real_opf_key.replace("\\", "/"))
        try:
            opf_root = ET.fromstring(entries[real_opf_key])
            manifest: dict[str, str] = {}
            for elem in opf_root.iter():
                if elem.tag.endswith("item") and elem.attrib.get("id") and elem.attrib.get("href"):
                    href = urllib.parse.unquote(elem.attrib["href"]).split("#", 1)[0].replace("\\", "/")
                    joined = posixpath.normpath(posixpath.join(opf_dir, href)) if opf_dir else posixpath.normpath(href)
                    if joined.startswith("../") or joined == ".." or joined.startswith("/"):
                        continue
                    manifest[elem.attrib["id"]] = joined
            for elem in opf_root.iter():
                if elem.tag.endswith("itemref") and elem.attrib.get("idref"):
                    idref = elem.attrib["idref"]
                    cand = manifest.get(idref)
                    if not cand or cand.lower() not in lower_lookup:
                        raise c.UNTWError(
                            c.EXIT_IO,
                            "EPUB_BROKEN_SPINE_REF",
                            f"EPUB OPF spine references missing or invalid item idref={idref!r} ({cand!r}).",
                        )
                    ordered_html_keys.append(lower_lookup[cand.lower()])
        except ET.ParseError as exc:
            raise c.UNTWError(c.EXIT_IO, "EPUB_CORRUPT_OPF", f"Malformed EPUB OPF XML in {real_opf_key!r}: {exc}") from exc

    if not ordered_html_keys:
        ordered_html_keys = sorted(
            k for k in entries if k.lower().endswith((".xhtml", ".html", ".htm")) and not k.lower().endswith("nav.xhtml")
        )

    kept_docs: list[str] = []
    skipped_non_body: list[str] = []
    ruby_warnings: list[str] = []
    stripped_tategaki = False

    for k in ordered_html_keys:
        raw_html = _decode_epub_xhtml_strict(entries[k], enc_fallbacks, forced_encoding)
        parser = _EpubHtmlToText(ruby_policy)
        parser.feed(raw_html)
        doc_text = parser.finalize()
        if parser.stripped_vertical_css:
            stripped_tategaki = True
        ruby_warnings.extend(parser.dual_ruby_warnings)
        first_line = doc_text.splitlines()[0] if doc_text.splitlines() else ""
        if preview_scope and (NON_BODY_TITLE_RE.search(k) or NON_BODY_TITLE_RE.search(first_line)):
            skipped_non_body.append(k)
            continue
        if doc_text.strip():
            kept_docs.append(doc_text.strip())

    combined = "\n\n".join(kept_docs) + ("\n" if kept_docs else "")
    return {
        "text": combined,
        "spine_count": len(ordered_html_keys),
        "kept_count": len(kept_docs),
        "skipped_non_body": skipped_non_body,
        "ruby_warnings": ruby_warnings,
        "stripped_tategaki": stripped_tategaki,
    }


def cmd_convert_source(args: Any, workspace: Path) -> dict[str, Any]:
    in_path = Path(args.input).resolve()
    out_path = c.assert_no_junction_escape(Path(args.out).resolve(), workspace)
    if os.path.normcase(os.path.realpath(in_path)) == os.path.normcase(os.path.realpath(out_path)):
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "INPLACE_OVERWRITE_FORBIDDEN",
            "convert-source --out cannot overwrite --input in place.",
        )

    # Forbid overwriting Core paths, SOURCE/ORIGINAL, SOURCE/WITNESSES, active batch files, or Tier-2 authority files
    rel_out = out_path.relative_to(Path(os.path.realpath(workspace))).as_posix()
    protected_names = set(c.TIER2_FILES) | {"ACTIVE_BATCHES.json", "BATCH_STATE.json", "RAW0.txt", "Reader_CURRENT.txt", "SOURCE_CLEAN.txt", "QA_LEDGER.jsonl"}
    if (
        rel_out.startswith(("core/", "tools/", ".agents/", "presets/"))
        or "/SOURCE/ORIGINAL/" in f"/{rel_out}"
        or "/SOURCE/WITNESSES/" in f"/{rel_out}"
        or "/batches/" in f"/{rel_out}"
        or out_path.name in protected_names
    ):
        raise c.UNTWError(c.EXIT_CONFLICT, "FORBIDDEN_OUTPUT_PATH", f"convert-source cannot write to protected path: {rel_out}")

    fmt = args.format
    if fmt == "auto":
        ext = in_path.suffix.lower().lstrip(".")
        fmt = ext if ext in {"epub", "docx", "md", "txt"} else "txt"

    ruby_policy = args.ruby_policy or "keep_paren"
    meta: dict[str, Any] = {"format": fmt, "xhtml_roundtrip_note": "XHTML structural round-trip deferred to v1.1+"}

    if fmt == "epub":
        fallbacks = DEFAULT_FALLBACKS_BY_LANG.get(args.source_lang or "en", ["utf-8-sig", "utf-8", "cp1252"])
        res = _extract_epub_entries(
            in_path,
            ruby_policy,
            args.preview_scope,
            fallbacks=fallbacks,
            forced_encoding=args.source_encoding,
        )
        text = res["text"]
        meta.update({k: v for k, v in res.items() if k != "text"})
    elif fmt == "docx":
        entries = c.safe_zip_read(in_path)
        doc_xml = entries.get("word/document.xml")
        if not doc_xml:
            raise c.UNTWError(c.EXIT_IO, "DOCX_INVALID", "Missing word/document.xml")
        root = ET.fromstring(doc_xml)
        paras: list[str] = []
        for p_elem in root.iter():
            if p_elem.tag.endswith("}p") or p_elem.tag == "p":
                texts = [t.text for t in p_elem.iter() if (t.tag.endswith("}t") or t.tag == "t") and t.text]
                line = "".join(texts).strip()
                if line:
                    paras.append(line)
        text = "\n\n".join(paras) + ("\n" if paras else "")
    else:
        raw = c.read_bytes_strict(in_path)
        fallbacks = DEFAULT_FALLBACKS_BY_LANG.get(args.source_lang or "zh", ["utf-8-sig", "utf-8"])
        decoded, det_enc, _bom = _decode_with_fallbacks(raw, fallbacks, args.source_encoding)
        text = decoded.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        text, rw = _normalize_inline_ruby(text, ruby_policy)
        meta["detected_encoding"] = det_enc
        meta["ruby_warnings"] = rw

    pua_cnt, pua_ratio = _pua_stats(text)
    meta["pua_char_count"] = pua_cnt
    meta["pua_ratio"] = pua_ratio
    if pua_ratio >= 0.02:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "PUA_OBFUSCATION_DETECTED",
            f"Source contains {pua_cnt} Private Use Area chars ({pua_ratio:.2%}); obtain a clean rendered source rather than guessing.",
            meta,
        )

    sha = c.atomic_write_bytes(out_path, text.encode("utf-8"), allowed_root=workspace)
    meta["out_path"] = str(out_path)
    meta["sha256"] = sha
    return {"status": "OK", **meta}


# ---------------------------------------------------------------------------
# Subcommand: clean-source (2-Phase Core Hygiene Engine)
# ---------------------------------------------------------------------------

def cmd_clean_source(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    eff = profile["effective_config"]
    hygiene = eff["hygiene_patterns"]

    src_path = Path(args.source).resolve()
    raw = c.read_bytes_strict(src_path)
    text, det_enc, _bom = _decode_with_fallbacks(raw, list(eff["encoding_fallbacks"]), args.source_encoding)
    spans = c.parse_chapters_from_bytes(
        raw,
        profile["chapter_heading_regex"],
        false_heading_guards=profile.get("false_heading_guards", []),
        dialogue_openers=tuple(hygiene.get("dialogue_quote_openers", ["“", "「", "『", '"'])),
        encoding=det_enc,
    )
    if not spans:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NO_CHAPTERS_DETECTED", "No chapters matched chapter_heading_regex.")

    # Incremental Re-Clean Guard (<= max_posted_ch immutable; --allow-above-posted-only actively filters out <= max_posted_ch)
    cmap = c.load_chapter_map(nd)
    max_posted_ch = max((int(r["canonical_chapter"]) for r in cmap if r["posted"].lower() == "true"), default=0)
    skipped_posted_chapters: list[int] = []
    if max_posted_ch > 0:
        span_nums = [s.chapter_num for s in spans]
        if any(n <= max_posted_ch for n in span_nums):
            if args.allow_above_posted_only:
                skipped_posted_chapters = [s.chapter_num for s in spans if s.chapter_num <= max_posted_ch]
                spans = [s for s in spans if s.chapter_num > max_posted_ch]
                if not spans:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "NO_CHAPTERS_ABOVE_POSTED",
                        f"All input chapters are <= max_posted_ch ({max_posted_ch}); nothing eligible to clean.",
                    )
            elif args.apply:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "POSTED_CLEAN_GUARD",
                    f"Cannot re-clean chapters <= max_posted_ch ({max_posted_ch}); pass --allow-above-posted-only to filter to chapters > {max_posted_ch}.",
                )

    noise_res = [re.compile(p) for p in hygiene.get("noise_line_patterns", [])]
    two_in_one_markers = tuple(hygiene.get("two_in_one_markers", ["二合一"]))

    # Statistical line-frequency watermark detector across chapters (>=4 chapters)
    line_chapter_freq: Counter[str] = Counter()
    if len(spans) >= 4:
        for sp in spans:
            unique_lines = {ln.strip() for ln in sp.normalized_text.splitlines()[1:] if 4 <= len(ln.strip()) <= 80}
            for ln in unique_lines:
                line_chapter_freq[ln] += 1
    watermark_lines = {ln for ln, cnt in line_chapter_freq.items() if len(spans) >= 4 and (cnt / len(spans)) >= 0.6}

    cleaned_chapters: list[str] = []
    removed_lines_count = 0
    preserved_2in1: list[int] = []
    retention_violations: list[dict[str, Any]] = []
    seen_chapter_shas: dict[str, int] = {}
    seen_bigrams: list[tuple[int, set[str]]] = []
    duplicate_chapters: list[tuple[int, int]] = []
    near_duplicate_chapters: list[tuple[int, int, float]] = []

    for sp in spans:
        lines = sp.normalized_text.splitlines()
        heading = lines[0]
        if any(mk in heading for mk in two_in_one_markers):
            preserved_2in1.append(sp.chapter_num)
        orig_body_chars = sum(len(ln.strip()) for ln in lines[1:])
        kept_body: list[str] = []
        non_whitelist_removed_chars = 0
        for ln in lines[1:]:
            s = ln.strip()
            if not s:
                kept_body.append("")
                continue
            if any(nr.search(s) for nr in noise_res):
                removed_lines_count += 1
                continue
            if s in watermark_lines:
                removed_lines_count += 1
                non_whitelist_removed_chars += len(s)
                continue
            kept_body.append(ln.rstrip())

        drop_ratio = (non_whitelist_removed_chars / orig_body_chars) if orig_body_chars > 0 else 0.0
        if drop_ratio > 0.03:
            retention_violations.append({"chapter": sp.chapter_num, "drop_ratio": round(drop_ratio, 4)})

        body_str = "\n".join(kept_body).strip()
        body_sha = c.sha256_bytes(body_str.encode("utf-8"))
        if body_sha in seen_chapter_shas:
            duplicate_chapters.append((seen_chapter_shas[body_sha], sp.chapter_num))
        else:
            seen_chapter_shas[body_sha] = sp.chapter_num
            compact_body = re.sub(r"\s+", "", body_str)
            if len(compact_body) >= 50:
                bg = {compact_body[i : i + 2] for i in range(len(compact_body) - 1)}
                for prev_ch, prev_bg in seen_bigrams:
                    dice = (2.0 * len(bg.intersection(prev_bg))) / (len(bg) + len(prev_bg)) if (bg or prev_bg) else 0.0
                    if dice >= 0.99:
                        near_duplicate_chapters.append((prev_ch, sp.chapter_num, round(dice, 4)))
                seen_bigrams.append((sp.chapter_num, bg))
        cleaned_chapters.append(f"{heading}\n{body_str}\n")

    if retention_violations:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "RETENTION_DROP_EXCEEDED",
            f"per_chapter_retention_check > 3% triggered on {len(retention_violations)} chapter(s); refusing blind clean.",
            {"violations": retention_violations},
        )

    out_text = "\n".join(cleaned_chapters)
    result: dict[str, Any] = {
        "status": "OK",
        "mode": "apply" if args.apply else "dry_run",
        "detected_encoding": det_enc,
        "chapters": len(spans),
        "skipped_posted_chapters": skipped_posted_chapters,
        "removed_lines": removed_lines_count,
        "preserved_two_in_one_chapters": preserved_2in1,
        "duplicate_chapters": duplicate_chapters,
        "near_duplicate_chapters": near_duplicate_chapters,
    }
    if args.apply:
        if not args.out:
            raise c.UNTWError(c.EXIT_USAGE, "OUT_REQUIRED", "--out is required with --apply")
        out_path = c.assert_no_junction_escape(Path(args.out).resolve(), nd / "SOURCE" / "CORRECTED")
        sha = c.atomic_write_bytes(out_path, out_text.encode("utf-8"), allowed_root=nd)
        result["out_path"] = str(out_path)
        result["sha256"] = sha
    return result


# ---------------------------------------------------------------------------
# Subcommand: glossary-query, estimate, diff-view (/compare)
# ---------------------------------------------------------------------------

def cmd_glossary_query(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    terms = mg.get("terms", [])
    matches: list[dict[str, Any]] = []

    text_haystack: str | None = None
    if args.text_file:
        text_haystack = c.read_utf8_strict(Path(args.text_file).resolve())
    query_str = (args.query or "").strip()
    cat_filter = (args.category or "").strip().lower()

    for t in terms:
        if cat_filter and not str(t.get("category", "")).lower().startswith(cat_filter):
            continue
        candidates = [str(t.get("source", ""))] + [str(v) for v in t.get("source_variants", [])] + [str(t.get("target", ""))]
        hit = False
        if text_haystack is not None:
            # Works cleanly on unspaced CJK/JA/Thai scripts via direct substring containment
            if any(cand and cand in text_haystack for cand in candidates):
                hit = True
        elif query_str:
            q_low = query_str.lower()
            if any(cand and (q_low in cand.lower() or cand.lower() in q_low) for cand in candidates):
                hit = True
        else:
            hit = True
        if hit:
            matches.append(
                {
                    "canonical_id": t["canonical_id"],
                    "source": t["source"],
                    "source_variants": t["source_variants"],
                    "target": t["target"],
                    "category": t["category"],
                    "gender": t["gender"],
                    "target_lock": t["target_lock"],
                    "decision_status": t["decision_status"],
                    "first_use": t["first_use"],
                }
            )
    matches = matches[: max(1, int(args.limit))]
    return {"status": "OK", "total_master_terms": len(terms), "matched": len(matches), "terms": matches}


def cmd_estimate(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    eff = profile["effective_config"]
    src_path = Path(args.source).resolve()
    raw = c.read_bytes_strict(src_path)
    text, _enc, _bom = _decode_with_fallbacks(raw, list(eff["encoding_fallbacks"]))
    norm_chars = len(re.sub(r"\s+", "", text))
    src_density = float(eff["source_density_factor"])
    dst_density = float(eff["target_density_factor"])
    est_src_tokens = max(1, int(norm_chars * (1.2 if src_density < 0.8 else 0.35)))
    est_dst_tokens = max(1, int(est_src_tokens * (dst_density / src_density)))
    return {
        "status": "OK",
        "novel_id": args.novel,
        "normalized_unicode_chars": norm_chars,
        "estimated_source_tokens": est_src_tokens,
        "estimated_target_tokens": est_dst_tokens,
        "modes": {
            "full_mode": {"est_total_tokens": est_src_tokens * 4 + est_dst_tokens * 3},
            "light_mode_all": {"est_total_tokens": est_src_tokens * 2 + est_dst_tokens * 2},
            "light_mode_flagged_only": {"est_total_tokens": int((est_src_tokens + est_dst_tokens) * 0.4)},
            "lane_b_agent_direct": {"est_total_tokens": est_src_tokens * 2 + est_dst_tokens * 2},
        },
        "recommendation": "Use 20-30 chapter batches for metered API keys." if est_src_tokens > 40000 else "Single batch fits cleanly.",
    }


def cmd_diff_view(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    start_ch, end_ch = c.parse_range_expr(args.chapters)
    wanted = set(range(start_ch, end_ch + 1))

    src_spans = {
        s.chapter_num: s.normalized_text
        for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "SOURCE_CLEAN.txt"), profile["chapter_heading_regex"])
    }
    raw0_spans = {
        s.chapter_num: s.normalized_text
        for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "RAW0.txt"), c.get_target_heading_regex(profile))
    }
    rdr_spans = {
        s.chapter_num: s.normalized_text
        for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "Reader_CURRENT.txt"), c.get_target_heading_regex(profile))
    }

    layout = args.layout
    chunks_out: list[str] = []
    if layout == "html":
        rows_html: list[str] = []
        for ch in sorted(wanted):
            src_t = html.escape(src_spans.get(ch, ""))
            raw_t = html.escape(raw0_spans.get(ch, ""))
            rdr_t = html.escape(rdr_spans.get(ch, ""))
            same_raw = raw0_spans.get(ch, "") == rdr_spans.get(ch, "")
            raw_col = "<em>(identical to Reader)</em>" if same_raw else f"<pre>{raw_t}</pre>"
            rows_html.append(
                f"<tr><td><strong>Ch {ch}</strong><pre>{src_t}</pre></td><td>{raw_col}<hr/><pre>{rdr_t}</pre></td></tr>"
            )
        rendered = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'/>"
            "<title>UNTW Diff View</title>"
            "<style>body{font-family:system-ui,sans-serif;margin:16px}table{width:100%;border-collapse:collapse}"
            "td{width:50%;vertical-align:top;border:1px solid #cbd5e1;padding:10px}pre{white-space:pre-wrap;margin:0}</style>"
            f"</head><body><h1>UNTW Diff View ({html.escape(args.novel)} / {html.escape(args.batch)})</h1>"
            f"<table>{''.join(rows_html)}</table></body></html>\n"
        )
    elif layout == "table":
        lines = ["| Chapter | Source | Reader |", "|---|---|---|"]
        for ch in sorted(wanted):
            s_one = src_spans.get(ch, "").replace("\n", " ").replace("|", "\\|")[:120]
            r_one = rdr_spans.get(ch, "").replace("\n", " ").replace("|", "\\|")[:120]
            lines.append(f"| {ch} | {s_one} | {r_one} |")
        rendered = "\n".join(lines) + "\n"
    else:
        for ch in sorted(wanted):
            s_txt = src_spans.get(ch, "").strip()
            raw_txt = raw0_spans.get(ch, "").strip()
            rdr_txt = rdr_spans.get(ch, "").strip()
            block = [f"=== Chapter {ch} ===", "[SOURCE]", s_txt]
            if raw_txt != rdr_txt:
                block.extend(["[RAW0]", raw_txt])
            block.extend(["[READER]", rdr_txt])
            chunks_out.append("\n".join(block))
        rendered = "\n\n".join(chunks_out) + "\n"

    out_path_str: str | None = None
    if args.out:
        out_p = c.assert_no_junction_escape(Path(args.out).resolve(), bd / "staging")
        c.atomic_write_bytes(out_p, rendered.encode("utf-8"), allowed_root=bd / "staging")
        out_path_str = str(out_p)
    return {"status": "OK", "layout": layout, "chapters": sorted(wanted), "out_path": out_path_str, "preview": rendered[:2000]}


# ---------------------------------------------------------------------------
# Batch Lifecycle: start, resume, close, check-source, pending-terms, diff-master, mark-*
# ---------------------------------------------------------------------------

def _build_authority_snapshot(novel_dir: Path) -> dict[str, Any]:
    files_sha: dict[str, str] = {}
    for fname in c.TIER2_FILES:
        p = novel_dir / fname
        files_sha[fname] = c.sha256_file(p) if p.is_file() else ""
    mg = c.load_json_validated(novel_dir / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    term_links = {t["canonical_id"]: dict(t.get("occurrences_by_batch", {})) for t in mg.get("terms", [])}
    return {
        "schema_version": 1,
        "captured_at": c.utc_now_iso(),
        "authority_version": c.get_live_authority_version(novel_dir),
        "tier2_sha256": files_sha,
        "term_links": term_links,
    }


def _get_system_rules_version(workspace: Path) -> int:
    sv_file = workspace / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json"
    if not sv_file.is_file():
        return 1
    sv = vs.strict_json_loads(c.read_utf8_strict(sv_file))
    return int(sv.get("rules_version", 1))


def cmd_start(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    start_ch, end_ch = c.parse_range_expr(args.range)

    with c.novel_commit_lock(nd, op="batch_start"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        edition_id = args.edition or profile["primary_edition_id"]
        c.validate_safe_id(edition_id, "edition_id", max_len=40)

        # Bridge Guard atomic enforcement
        if profile["source_authority_state"] == "UNRESOLVED":
            if not args.bridge_receipt:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BRIDGE_GUARD_BLOCKED", "source_authority_state is UNRESOLVED; --bridge-receipt required.")
            rcpt = vs.strict_json_loads(c.read_utf8_strict(Path(args.bridge_receipt).resolve()))
            if rcpt.get("novel_id") != args.novel or rcpt.get("edition_id") != edition_id or rcpt.get("approved") is not True:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "BRIDGE_RECEIPT_MISMATCH", "Bridge receipt does not match (novel_id, edition_id).")

        multi_ed = len(profile["editions"]) > 1
        batch_id = f"{edition_id}__C{start_ch}_{end_ch}" if multi_ed else f"C{start_ch}_{end_ch}"
        c.validate_safe_id(batch_id, "batch_id")
        bd = c.assert_no_junction_escape(nd / "batches" / batch_id, nd / "batches")
        if bd.exists():
            raise c.UNTWError(c.EXIT_CONFLICT, "BATCH_DIR_EXISTS", f"Batch directory already exists: {batch_id}")

        ab = c.load_active_batches(nd)
        for entry in ab["active_batches"]:
            if entry["status"] == "in_progress" and entry["edition_id"] == edition_id:
                rr = entry["reserved_range"]
                if not (end_ch < rr["start"] or start_ch > rr["end"]):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "RANGE_OVERLAP",
                        f"Range {start_ch}-{end_ch} overlaps active batch {entry['batch_id']} ({rr['start']}-{rr['end']})",
                    )

        w3_lane = args.w3_lane or profile["w3_lane"]
        w3_adapter = args.w3_adapter or profile["w3_adapter"]
        if w3_lane == "agent_direct":
            w3_adapter = "agent_direct"
        elif w3_adapter == "agent_direct":
            w3_lane = "agent_direct"

        qa_mode = args.qa_mode or profile["qa_mode"]
        review_scope = args.review_scope or profile["review_scope"]
        if review_scope == "flagged_only" and qa_mode != "light_mode":
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_REVIEW_SCOPE", "review_scope='flagged_only' requires qa_mode='light_mode'.")

        now = c.utc_now_iso()
        live_ver = c.get_live_authority_version(nd)
        rules_ver = _get_system_rules_version(workspace)
        active_chs = list(range(start_ch, end_ch + 1))

        ab["active_batches"].append(
            {
                "batch_id": batch_id,
                "edition_id": edition_id,
                "reserved_range": {"start": start_ch, "end": end_ch},
                "canonical_dir": f"batches/{batch_id}",
                "session_id": args.session,
                "slot_generation": 1,
                "status": "in_progress",
                "started_at": now,
            }
        )
        ab["updated_at"] = now

        bstate = {
            "schema_version": 1,
            "novel_id": args.novel,
            "batch_id": batch_id,
            "edition_id": edition_id,
            "reserved_range": {"start": start_ch, "end": end_ch},
            "coord_mode": profile["coord_mode"],
            "w3_lane": w3_lane,
            "w3_adapter": w3_adapter,
            "qa_mode": qa_mode,
            "review_scope": review_scope,
            "contamination_flag": "CLEAN",
            "spot_checked": False,
            "audited_chapters": [],
            "w3_chunks": [],
            "active_chapters": active_chs,
            "releasable_chapters": list(active_chs),
            "chapters_hold": [],
            "chapters_posted": [],
            "stage": "W1",
            "current_gate": "W1_PENDING",
            "lifecycle_flags": {
                "file_ready": False,
                "batch_effective": False,
                "gui_imported": False,
                "semantic_verified": False,
                "release_ready": False,
                "posted": False,
            },
            "authority_version": live_ver,
            "last_diffed_authority_version": live_ver,
            "seen_system_rules_version": rules_ver,
            "source_clean_sha": None,
            "batch_glossary_sha": None,
            "master_sha256": None,
            "lineage_proven": False,
            "delivery_id": None,
            "style_projection_sha": None,
            "style_projection_sha_at_raw0": None,
            "raw0_sha": None,
            "reader_current_sha": None,
            "w4_watchlist": [],
            "chapters": {
                str(ch): {
                    "state": "unreviewed",
                    "input_sha256": None,
                    "reviewed_authority_version": live_ver,
                    "hold_receipt_ref": None,
                }
                for ch in active_chs
            },
            "last_session_id": args.session,
            "updated_at": now,
        }
        errs = vs.validate_document("BATCH_STATE", bstate)
        if errs:
            raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0], {"errors": errs})

        snap = _build_authority_snapshot(nd)
        for sub in ("staging", "deliveries", "exports", "history"):
            (bd / sub).mkdir(parents=True, exist_ok=True)

        writes = [
            (nd / "ACTIVE_BATCHES.json", (json.dumps(ab, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            (bd / "deliveries" / "authority_snapshot_at_start.json", (json.dumps(snap, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            (bd / "QA_LEDGER.jsonl", b""),
        ]
        c.run_wal_transaction(nd, nd / "history", writes, op_name="batch_start", created_dirs=[bd])

    return {
        "status": "OK",
        "novel_id": args.novel,
        "batch_id": batch_id,
        "w3_lane": w3_lane,
        "w3_adapter": w3_adapter,
        "qa_mode": qa_mode,
        "review_scope": review_scope,
    }


def cmd_resume(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="batch_resume"):
        ab = c.load_active_batches(nd)
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        slot = next((x for x in ab["active_batches"] if x["batch_id"] == args.batch and x["status"] == "in_progress"), None)
        if slot is None:
            raise c.UNTWError(c.EXIT_CONFLICT, "BATCH_NOT_ACTIVE", f"Batch {args.batch!r} is not active.")

        if slot["session_id"] != args.session:
            if args.from_session and slot["session_id"] == args.from_session:
                slot["session_id"] = args.session
                slot["slot_generation"] = int(slot["slot_generation"]) + 1
            elif args.ceo_force_session_takeover:
                rcpt = vs.strict_json_loads(c.read_utf8_strict(Path(args.ceo_force_session_takeover).resolve()))
                if rcpt.get("approved") is not True or rcpt.get("batch_id") != args.batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TAKEOVER_RECEIPT_INVALID", "Invalid force takeover receipt.")
                slot["session_id"] = args.session
                slot["slot_generation"] = int(slot["slot_generation"]) + 1
            else:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "SESSION_OWNERSHIP_MISMATCH",
                    f"Batch owned by {slot['session_id']!r}; pass --from-session or takeover receipt.",
                )

        # Truncate any partial trailing crash line in QA_LEDGER.jsonl & summarize per-stream coverage (PASS + live SHA only!)
        ledger_path = bd / "QA_LEDGER.jsonl"
        truncated_partial = False
        live_rdr_sha = c.sha256_file(bd / "Reader_CURRENT.txt") if (bd / "Reader_CURRENT.txt").is_file() else None
        verified_streams_by_mode: dict[str, set[int]] = {}
        open_tracker: dict[tuple[str, str], str] = {}
        if ledger_path.is_file():
            raw_lines = ledger_path.read_bytes().splitlines(keepends=True)
            valid_lines: list[bytes] = []
            for idx, rline in enumerate(raw_lines):
                if not rline.strip():
                    continue
                try:
                    lobj = vs.strict_json_loads(rline.decode("utf-8", errors="strict"))
                    valid_lines.append(rline if rline.endswith(b"\n") else rline + b"\n")
                    if isinstance(lobj, dict) and lobj.get("chapter_id") is not None and lobj.get("review_mode"):
                        ch_id = int(lobj["chapter_id"])
                        ch_key = str(ch_id)
                        rmode = str(lobj["review_mode"])
                        astatus = str(lobj.get("action_status", "")).upper()
                        verdict = str(lobj.get("verdict", "")).upper()
                        fid = str(lobj.get("finding_id") or "").strip()
                        if astatus == "OPEN" or verdict in {"FAIL", "BLOCKED"}:
                            tk = (ch_key, fid or f"__mode__:{rmode}")
                            open_tracker[tk] = fid or rmode
                        else:
                            if fid:
                                open_tracker.pop((ch_key, fid), None)
                            if verdict == "PASS" and astatus != "OPEN":
                                sha_ok = live_rdr_sha is not None and (
                                    lobj.get("input_sha256") == live_rdr_sha
                                    or lobj.get("reader_readback_sha") == live_rdr_sha
                                )
                                if sha_ok:
                                    open_tracker.pop((ch_key, f"__mode__:{rmode}"), None)
                                    verified_streams_by_mode.setdefault(rmode, set()).add(ch_id)
                except Exception:
                    if idx == len(raw_lines) - 1:
                        truncated_partial = True
                    else:
                        raise c.UNTWError(c.EXIT_IO, "LEDGER_CORRUPT", f"Corrupt mid-file line {idx+1} in QA_LEDGER.jsonl")
            if truncated_partial:
                c.atomic_write_bytes(ledger_path, b"".join(valid_lines), allowed_root=nd)
        open_findings_by_chapter: dict[str, list[str]] = {}
        for (ch_key, _), label in open_tracker.items():
            open_findings_by_chapter.setdefault(ch_key, []).append(label)

        # Sticky CONTAMINATED flag is NEVER cleared by resume/compaction!
        bstate["last_session_id"] = args.session
        bstate["updated_at"] = c.utc_now_iso()
        ab["updated_at"] = bstate["updated_at"]
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (nd / "ACTIVE_BATCHES.json", (json.dumps(ab, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="batch_resume",
        )
        live_rules = _get_system_rules_version(workspace)
        remaining = [
            ch
            for ch in bstate["active_chapters"]
            if bstate["chapters"].get(str(ch), {}).get("state") not in {"verified", "hold"}
        ]
        # Deterministic RESUME FIRST — RE-DISPATCH LAST reconciliation view
        w3_dir = bd / "staging" / "w3_chunks"
        w3_validated: list[str] = []
        w3_validate_first: list[dict[str, Any]] = []
        w3_resumable: list[dict[str, Any]] = []
        w3_pending: list[str] = []
        for ch_obj in bstate.get("w3_chunks", []):
            cid = str(ch_obj["chunk_id"])
            st = str(ch_obj.get("status", "pending"))
            aid = int(ch_obj.get("attempt_id", 0))
            sref = ch_obj.get("worker_session_ref")
            if st == "validated":
                w3_validated.append(cid)
            elif st == "pending":
                w3_pending.append(cid)
            elif st in {"claimed", "failed"}:
                cand_out = w3_dir / f"{cid}_{aid}.txt"
                if aid >= 1 and cand_out.is_file() and cand_out.stat().st_size > 0:
                    w3_validate_first.append(
                        {
                            "chunk_id": cid,
                            "attempt_id": aid,
                            "output_relpath": f"batches/{args.batch}/staging/w3_chunks/{cid}_{aid}.txt",
                            "worker_session_ref": sref,
                        }
                    )
                else:
                    w3_resumable.append(
                        {
                            "chunk_id": cid,
                            "attempt_id": aid,
                            "status": st,
                            "worker_session_ref": sref,
                        }
                    )
    return {
        "status": "OK",
        "batch_id": args.batch,
        "session_id": slot["session_id"],
        "slot_generation": slot["slot_generation"],
        "contamination_flag": bstate["contamination_flag"],
        "rules_version_changed": live_rules != bstate["seen_system_rules_version"],
        "truncated_partial_ledger_line": truncated_partial,
        "remaining_chapters": remaining,
        "reconciliation": {
            "policy": "RESUME_FIRST_REDISPATCH_LAST",
            "order": ["1_native_runtime_sessions", "2_readonly_transcripts", "3_disk_state_and_receipts"],
            "w3_chunks": {
                "validated": w3_validated,
                "claimed_with_output_validate_first": w3_validate_first,
                "claimed_resumable": w3_resumable,
                "pending": w3_pending,
            },
            "qa_ledger_streams_by_mode": {k: sorted(v) for k, v in sorted(verified_streams_by_mode.items())},
            "open_findings_by_chapter": open_findings_by_chapter,
        },
    }


def cmd_close(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="batch_close"):
        ab = c.load_active_batches(nd)
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        slot = next((x for x in ab["active_batches"] if x["batch_id"] == args.batch and x["status"] == "in_progress"), None)
        if slot is None:
            raise c.UNTWError(c.EXIT_CONFLICT, "BATCH_NOT_ACTIVE", f"Batch {args.batch!r} is not active.")
        if args.slot_generation is not None and int(slot["slot_generation"]) != int(args.slot_generation):
            raise c.UNTWError(c.EXIT_CONFLICT, "SLOT_GENERATION_MISMATCH", "slot_generation mismatch.")
        if slot["session_id"] != args.session:
            if args.ceo_force_session_takeover:
                rcpt = vs.strict_json_loads(c.read_utf8_strict(Path(args.ceo_force_session_takeover).resolve()))
                if rcpt.get("approved") is not True or rcpt.get("batch_id") != args.batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TAKEOVER_RECEIPT_INVALID", "Invalid force takeover receipt.")
            else:
                raise c.UNTWError(c.EXIT_CONFLICT, "SESSION_OWNERSHIP_MISMATCH", f"Batch owned by {slot['session_id']!r}.")
        if not args.force_abandon:
            if not (bstate["lifecycle_flags"]["release_ready"] or bstate["lifecycle_flags"]["semantic_verified"] or bstate["spot_checked"]):
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "A51_REQUIRED_BEFORE_CLOSE", "Pass check-a51 before closing batch (or use --force-abandon).")

        ab["active_batches"] = [x for x in ab["active_batches"] if x["batch_id"] != args.batch]
        now = c.utc_now_iso()
        ab["updated_at"] = now
        bstate["stage"] = "CLOSED"
        bstate["current_gate"] = "ABANDONED" if args.force_abandon else "CLOSED"
        bstate["updated_at"] = now
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (nd / "ACTIVE_BATCHES.json", (json.dumps(ab, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="batch_close",
        )
        # Clean temporary last-committed edit cache on close
        last_comm = bd / "history" / "Reader_LAST_COMMITTED.txt"
        if last_comm.is_file():
            last_comm.unlink()
    return {"status": "OK", "batch_id": args.batch, "closed_mode": "abandoned" if args.force_abandon else "closed"}


def cmd_check_source(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    src_path = Path(args.source).resolve()
    raw = c.read_bytes_strict(src_path)

    with c.novel_commit_lock(nd, op="check_source"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        eff = profile["effective_config"]
        text, det_enc, _bom = _decode_with_fallbacks(raw, list(eff["encoding_fallbacks"]), args.source_encoding)
        pua_cnt, pua_ratio = _pua_stats(text)
        if pua_ratio >= 0.02:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "PUA_OBFUSCATION_DETECTED",
                f"Source contains {pua_cnt} Private Use Area chars ({pua_ratio:.2%}); obtain a clean rendered source before W1 check-source.",
                {"pua_char_count": pua_cnt, "pua_ratio": pua_ratio},
            )
        utf8_bytes_preview = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        sc_sha_preview = c.sha256_bytes(utf8_bytes_preview)
        if bstate.get("source_clean_sha") and (
            bstate.get("raw0_sha") or bstate.get("stage") in {"W3_EXTERNAL", "W3_DIRECT", "W4", "W5", "W6"}
        ):
            if sc_sha_preview != bstate["source_clean_sha"]:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "SOURCE_ALREADY_LOCKED",
                    f"Batch {args.batch!r} is already at stage {bstate['stage']!r} with locked source_clean_sha; refusing to overwrite SOURCE_CLEAN.txt.",
                )
            sc_disk = bd / "SOURCE_CLEAN.txt"
            if not sc_disk.is_file() or c.sha256_file(sc_disk) != bstate["source_clean_sha"]:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "SOURCE_CLEAN_DRIFT_OR_MISSING",
                    f"Locked SOURCE_CLEAN.txt in batch {args.batch!r} is missing or drifted from source_clean_sha.",
                )
            return {
                "status": "NOOP",
                "detected_encoding": det_enc,
                "source_clean_sha": sc_sha_preview,
                "active_chapters": list(bstate["active_chapters"]),
                "stage": bstate["stage"],
            }
        spans = c.parse_chapters_from_bytes(
            raw,
            profile["chapter_heading_regex"],
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=tuple(eff["hygiene_patterns"].get("dialogue_quote_openers", ["“", "「", "『", '"'])),
            encoding=det_enc,
        )
        by_num = {s.chapter_num: s for s in spans}
        rr = bstate["reserved_range"]
        excluded: set[int] = set()
        if args.ceo_exclude_receipt:
            ex_obj = vs.strict_json_loads(c.read_utf8_strict(Path(args.ceo_exclude_receipt).resolve()))
            if ex_obj.get("approved") is True and ex_obj.get("batch_id") == args.batch:
                excluded = {int(x) for x in ex_obj.get("excluded_chapters", [])}

        body_missing: list[int] = []
        title_only: list[int] = []
        active_chapters: list[int] = []
        staged_rows: list[dict[str, Any]] = []
        for ch in range(rr["start"], rr["end"] + 1):
            sp = by_num.get(ch)
            if sp is None:
                status = "BODY_MISSING"
                title = ""
            elif sp.body_nonempty_lines == 0:
                status = "TITLE_ONLY"
                title = sp.heading_line
                title_only.append(ch)
            else:
                status = "NORMAL"
                title = sp.heading_line
            if ch not in excluded:
                active_chapters.append(ch)
                if status == "BODY_MISSING":
                    body_missing.append(ch)
            staged_rows.append(
                {
                    "target_file": "CHAPTER_MAP.csv",
                    "op": "upsert",
                    "key": {"edition_id": bstate["edition_id"], "canonical_chapter": ch},
                    "row": {
                        "canonical_chapter": str(ch),
                        "physical_index": str(ch),
                        "logical_index": str(ch),
                        "publish_index": str(ch),
                        "edition_id": bstate["edition_id"],
                        "title": title,
                        "status": status,
                        "notes": "excluded_by_receipt" if ch in excluded else "",
                        "posted": "false",
                        "posted_reader_relpath": "",
                        "chapter_byte_sha256": "",
                    },
                }
            )

        if args.build_map:
            delta_path = c.assert_no_junction_escape(bd / "staging" / "chapter_map_delta.jsonl", bd / "staging")
            lines = [json.dumps(r, ensure_ascii=False) for r in staged_rows]
            c.atomic_write_bytes(delta_path, ("\n".join(lines) + "\n").encode("utf-8"), allowed_root=nd)

        if body_missing:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "BODY_MISSING_GATE",
                f"Unresolved BODY_MISSING chapters in active_chapters: {body_missing}",
                {"body_missing": body_missing},
            )

        utf8_bytes = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        sc_sha = c.sha256_bytes(utf8_bytes)
        bstate["active_chapters"] = active_chapters
        bstate["releasable_chapters"] = [ch for ch in active_chapters if ch not in set(bstate["chapters_hold"])]
        bstate["source_clean_sha"] = sc_sha
        bstate["stage"] = "W2"
        bstate["current_gate"] = "W1_PASS"
        bstate["lifecycle_flags"]["file_ready"] = True
        bstate["updated_at"] = c.utc_now_iso()
        for ch in active_chapters:
            bstate["chapters"].setdefault(
                str(ch),
                {"state": "unreviewed", "input_sha256": None, "reviewed_authority_version": bstate["authority_version"], "hold_receipt_ref": None},
            )

        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (bd / "SOURCE_CLEAN.txt", utf8_bytes),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="check_source",
        )
    return {
        "status": "OK",
        "detected_encoding": det_enc,
        "source_clean_sha": sc_sha,
        "active_chapters": active_chapters,
        "title_only": title_only,
    }


def cmd_pending_terms(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.assert_no_junction_escape(Path(args.out).resolve(), bd / "staging")
    src_text = c.read_utf8_strict(Path(args.source_clean).resolve())
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    known = {t["source"] for t in mg.get("terms", [])}
    for t in mg.get("terms", []):
        known.update(t.get("source_variants", []))

    # Extract recurring multi-char proper-noun-like tokens (Capitalized Latin sequences or 2-4 char CJK/Hangul runs)
    counts: Counter[str] = Counter()
    for m in re.finditer(r"(?:[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}|[\u4e00-\u9fff]{2,4}|[\uac00-\ud7af]{2,4}|[\u30a0-\u30ff]{2,8})", src_text):
        tok = m.group(0)
        if tok not in known:
            counts[tok] += 1
    candidates = [{"term": tok, "count": cnt} for tok, cnt in counts.most_common(100) if cnt >= 2]
    payload = {"status": "OK", "batch_id": args.batch, "candidate_count": len(candidates), "candidates": candidates}
    c.atomic_write_json(out_p, payload, allowed_root=nd)
    return payload


# ---------------------------------------------------------------------------
# Lane B W3_DIRECT: w3-plan, w3-next --reclaim, slice-window
# ---------------------------------------------------------------------------

def cmd_w3_plan(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    chunk_size = max(1, min(10, int(args.chunk_size)))
    with c.novel_commit_lock(nd, op="w3_plan"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        if bstate["w3_lane"] != "agent_direct":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NOT_AGENT_DIRECT_LANE", f"Batch lane is {bstate['w3_lane']!r}, not 'agent_direct'.")
        if bstate.get("stage") in {"W4", "W5", "W6"} or bstate.get("raw0_sha"):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "W3_PLAN_ALREADY_LOCKED",
                f"Batch {args.batch!r} has already progressed to stage {bstate['stage']!r}; refusing to reset W3 plan.",
            )
        existing_chunks = bstate.get("w3_chunks", [])
        if any(int(ch.get("attempt_id", 0)) > 0 or ch.get("status") != "pending" for ch in existing_chunks):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "W3_PLAN_ALREADY_ACTIVE",
                "Cannot re-plan W3 chunks after workers have claimed attempts (would recycle attempt_id); use w3-next --reclaim instead.",
            )
        active = list(bstate["active_chapters"])
        chunks: list[dict[str, Any]] = []
        for idx in range(0, len(active), chunk_size):
            chs = active[idx : idx + chunk_size]
            cid = f"chunk_{idx // chunk_size + 1:03d}"
            chunks.append(
                {
                    "chunk_id": cid,
                    "chapters": chs,
                    "attempt_id": 0,
                    "status": "pending",
                    "output_sha256": None,
                    "newterms_sha256": None,
                    "claimed_at": None,
                }
            )
        bstate["w3_chunks"] = chunks
        bstate["stage"] = "W3_DIRECT"
        bstate["current_gate"] = "W3_PLANNED"
        bstate["updated_at"] = c.utc_now_iso()
        manifest = {
            "schema_version": 1,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "mode": args.mode,
            "worker_role": "w3-chunk-translator",
            "single_integrator": True,
            "chunks": chunks,
            "updated_at": bstate["updated_at"],
        }
        w3_dir = bd / "staging" / "w3_chunks"
        w3_dir.mkdir(parents=True, exist_ok=True)
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (w3_dir / "W3_MANIFEST.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="w3_plan",
        )
    return {"status": "OK", "batch_id": args.batch, "mode": args.mode, "chunk_count": len(chunks), "chunks": chunks}


def cmd_w3_next(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    session_ref_raw = getattr(args, "session_ref", None)
    session_ref: str | None = None
    if session_ref_raw is not None:
        session_ref = str(session_ref_raw).strip()
        if not session_ref:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SESSION_REF", "--session-ref must be non-empty.")
    req_attempt = getattr(args, "attempt_id", None)
    force_reclaim = bool(getattr(args, "force_reclaim", False))
    with c.novel_commit_lock(nd, op="w3_next"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        chunks = bstate.get("w3_chunks", [])
        if not chunks:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "W3_NOT_PLANNED", "Run w3-plan before w3-next.")

        w3_dir = bd / "staging" / "w3_chunks"
        w3_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = w3_dir / "W3_MANIFEST.json"

        # Non-destructive session-handle attachment onto an already-claimed chunk (no attempt_id bump)
        if args.chunk and session_ref and not args.reclaim:
            existing = next((ch for ch in chunks if ch["chunk_id"] == args.chunk), None)
            if existing is not None and existing["status"] == "claimed":
                if req_attempt is None and (int(existing["attempt_id"]) > 1 or existing.get("worker_session_ref")):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "ATTEMPT_ID_REQUIRED_TO_REPLACE_SESSION",
                        f"Chunk {args.chunk!r} is on attempt {existing['attempt_id']} (existing handle={existing.get('worker_session_ref')!r}); pass --attempt-id explicitly to prevent stale-attempt handle overwrites.",
                    )
                if req_attempt is not None and int(req_attempt) != int(existing["attempt_id"]):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "STALE_ATTEMPT_REJECTED",
                        f"Chunk {args.chunk!r} active attempt is {existing['attempt_id']}; refusing to attach handle for stale attempt {req_attempt}.",
                    )
                existing["worker_session_ref"] = session_ref
                bstate["updated_at"] = c.utc_now_iso()
                manifest = vs.strict_json_loads(c.read_utf8_strict(manifest_path)) if manifest_path.is_file() else {"schema_version": 1}
                manifest["chunks"] = chunks
                manifest["updated_at"] = bstate["updated_at"]
                c.run_wal_transaction(
                    nd,
                    bd / "history",
                    [
                        (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                        (manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                    ],
                    op_name="w3_attach_session",
                )
                cid = existing["chunk_id"]
                aid = int(existing["attempt_id"])
                return {
                    "status": "OK",
                    "action": "attached_session_ref",
                    "chunk": existing,
                    "expected_output_relpath": f"batches/{args.batch}/staging/w3_chunks/{cid}_{aid}.txt",
                    "expected_newterms_relpath": f"batches/{args.batch}/staging/w3_chunks/newterms_{cid}_{aid}.tsv",
                }

        selected: dict[str, Any] | None = None
        for ch in chunks:
            if args.chunk and ch["chunk_id"] != args.chunk:
                continue
            if ch["status"] == "pending":
                selected = ch
                break
            if args.reclaim and ch["status"] in {"claimed", "failed"}:
                selected = ch
                break

        if selected is None:
            return {"status": "NOOP", "message": "No claimable chunks remaining.", "chunk": None}

        # RESUME FIRST — RE-DISPATCH LAST guard on --reclaim: never discard valid output or active session handle blindly
        if args.reclaim and selected["status"] in {"claimed", "failed"}:
            cur_aid = int(selected.get("attempt_id", 0))
            if req_attempt is not None and int(req_attempt) != cur_aid:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "STALE_ATTEMPT_REJECTED",
                    f"Chunk {selected['chunk_id']!r} active attempt is {cur_aid}; refusing --reclaim for stale attempt {req_attempt}.",
                )
            if not force_reclaim:
                cur_cid = str(selected["chunk_id"])
                existing_out = w3_dir / f"{cur_cid}_{cur_aid}.txt"
                if cur_aid >= 1 and existing_out.is_file() and existing_out.stat().st_size > 0:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "CHUNK_OUTPUT_EXISTS_VALIDATE_FIRST",
                        f"Output {existing_out.name!r} already exists for {cur_cid!r} attempt {cur_aid}; run integrity.py validate-w3-chunk first or pass --force-reclaim only if output is invalid.",
                        {"chunk_id": cur_cid, "attempt_id": cur_aid, "existing_output": str(existing_out)},
                    )
                existing_sref = selected.get("worker_session_ref")
                if existing_sref:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "CHUNK_HAS_RESUMABLE_SESSION",
                        f"Chunk {cur_cid!r} attempt {cur_aid} has recorded session handle {existing_sref!r}; resume that native session first or pass --force-reclaim if resume is genuinely unavailable.",
                        {"chunk_id": cur_cid, "attempt_id": cur_aid, "worker_session_ref": existing_sref},
                    )

        # Increment attempt_id deterministically (invalidates any late prior-attempt outputs!)
        selected["attempt_id"] = int(selected["attempt_id"]) + 1
        selected["status"] = "claimed"
        selected["claimed_at"] = c.utc_now_iso()
        selected["worker_session_ref"] = str(session_ref).strip() if session_ref else None
        bstate["updated_at"] = selected["claimed_at"]

        manifest = vs.strict_json_loads(c.read_utf8_strict(manifest_path)) if manifest_path.is_file() else {"schema_version": 1}
        manifest["chunks"] = chunks
        manifest["updated_at"] = bstate["updated_at"]

        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="w3_next",
        )
        cid = selected["chunk_id"]
        aid = selected["attempt_id"]
    return {
        "status": "OK",
        "chunk": selected,
        "expected_output_relpath": f"batches/{args.batch}/staging/w3_chunks/{cid}_{aid}.txt",
        "expected_newterms_relpath": f"batches/{args.batch}/staging/w3_chunks/newterms_{cid}_{aid}.tsv",
    }


def cmd_slice_window(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_dir = c.assert_no_junction_escape(Path(args.out_dir).resolve(), bd / "staging")
    out_dir.mkdir(parents=True, exist_ok=True)

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    style_text = c.read_utf8_strict(nd / "CANON_STYLE.md")

    src_spans = {
        s.chapter_num: s.normalized_text
        for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "SOURCE_CLEAN.txt"), profile["chapter_heading_regex"])
    }

    if args.chunk:
        chunk_obj = next((x for x in bstate.get("w3_chunks", []) if x["chunk_id"] == args.chunk), None)
        if not chunk_obj:
            raise c.UNTWError(c.EXIT_USAGE, "CHUNK_NOT_FOUND", f"Unknown chunk_id: {args.chunk!r}")
        chapters = list(chunk_obj["chapters"])
        attempt_id = int(chunk_obj["attempt_id"])
    else:
        s_ch, e_ch = c.parse_range_expr(args.chapters)
        chapters = list(range(s_ch, e_ch + 1))
        attempt_id = 0

    emitted: dict[str, str] = {}
    if args.mode == "w3-direct":
        # 6-layer deterministic KV-cache static-top prev_scene_v2 self-contained bundle
        cast_block = always_inject_cast_gender_block(mg.get("terms", []), limit=80)
        curr_text = "\n\n".join(src_spans.get(ch, "").strip() for ch in chapters if ch in src_spans)
        next_ch = max(chapters) + 1
        next_head = src_spans.get(next_ch, "")[:400].strip()

        # Look for previous validated chunk output tail (~500 chars) for prev_v2_tail
        prev_tail = ""
        w3_dir = bd / "staging" / "w3_chunks"
        if args.chunk:
            for prev_chunk in reversed(bstate.get("w3_chunks", [])):
                if prev_chunk["chunk_id"] == args.chunk:
                    continue
                if max(prev_chunk["chapters"]) < min(chapters) and prev_chunk["status"] == "validated":
                    pfile = w3_dir / f"{prev_chunk['chunk_id']}_{prev_chunk['attempt_id']}.txt"
                    if pfile.is_file():
                        prev_tail = c.read_utf8_strict(pfile)[-600:].strip()
                        break

        # Deterministic sorted window glossary (excludes deprecated AND branch_c_watchlist consistently with adapters)
        win_terms = active_projected_terms(
            mg.get("terms", []),
            source_text=(curr_text + next_head),
            include_branch_c=False,
        )
        win_terms.sort(key=lambda t: (str(t["canonical_id"]), str(t["source"])))
        gloss_lines = [f"- {t['source']} => {t['target']} [{t['category']}, gender={t['gender']}]" for t in win_terms]

        cid_label = args.chunk or f"C{min(chapters)}_{max(chapters)}"
        bundle_text = (
            "<!-- LAYER 1: STATIC PREFIX (KV-CACHE PINNED) -->\n"
            "# W3 DIRECT SHIFT-LEFT RULES\n"
            "1. Accuracy > Terminology > Naturalness > Voice > Pragmatic > Cultural.\n"
            "2. Honor Cast Gender Block & Pair-Wise Pronoun Matrix.\n"
            "3. Preserve Protected Choices, modality hedges, markers, and 1:1 chapter/paragraph structure.\n\n"
            f"{style_text.strip()}\n\n"
            f"{cast_block.strip()}\n\n"
            "<!-- LAYER 2: WINDOW GLOSSARY -->\n"
            + ("\n".join(gloss_lines) if gloss_lines else "(none)")
            + "\n\n<!-- LAYER 3: PREV_SCENE_V2 TAIL (TARGET CONTINUITY) -->\n"
            + (prev_tail or "(start of batch)")
            + "\n\n<!-- LAYER 4: NEXT_SOURCE_HEAD (READ-ONLY LOOKAHEAD) -->\n"
            + (next_head or "(end of batch)")
            + "\n\n<!-- LAYER 5: TRANSLATE_THIS -->\n<TRANSLATE_THIS>\n"
            + curr_text
            + "\n</TRANSLATE_THIS>\n\n"
            + "<!-- LAYER 6: OUTPUT CONTRACT -->\n"
            + f"Write translation ONLY to: batches/{args.batch}/staging/w3_chunks/{cid_label}_{attempt_id}.txt\n"
            + f"Write new terms ONLY to: batches/{args.batch}/staging/w3_chunks/newterms_{cid_label}_{attempt_id}.tsv\n"
            + "FORBIDDEN: Do NOT edit RAW0.txt or MASTER_GLOSSARY.json.\n"
        )
        bpath = out_dir / f"bundle_{cid_label}_a{attempt_id}.md"
        emitted[bpath.name] = c.atomic_write_bytes(bpath, bundle_text.encode("utf-8"), allowed_root=nd)
    elif args.mode == "w4-blind-reader":
        rdr_spans = {
            s.chapter_num: s.normalized_text
            for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "Reader_CURRENT.txt"), c.get_target_heading_regex(profile))
        }
        body = "\n\n".join(rdr_spans.get(ch, "").strip() for ch in chapters if ch in rdr_spans) + "\n"
        p = out_dir / "reader_blind_slice.txt"
        emitted[p.name] = c.atomic_write_bytes(p, body.encode("utf-8"), allowed_root=nd)
    else:
        src_body = "\n\n".join(src_spans.get(ch, "").strip() for ch in chapters if ch in src_spans) + "\n"
        p = out_dir / "source_slice.txt"
        emitted[p.name] = c.atomic_write_bytes(p, src_body.encode("utf-8"), allowed_root=nd)
        if args.mode == "w4-semantic" and (bd / "Reader_CURRENT.txt").is_file():
            rdr_spans = {
                s.chapter_num: s.normalized_text
                for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "Reader_CURRENT.txt"), c.get_target_heading_regex(profile))
            }
            rbody = "\n\n".join(rdr_spans.get(ch, "").strip() for ch in chapters if ch in rdr_spans) + "\n"
            rp = out_dir / "reader_slice.txt"
            emitted[rp.name] = c.atomic_write_bytes(rp, rbody.encode("utf-8"), allowed_root=nd)

    manifest = {
        "schema_version": 1,
        "mode": args.mode,
        "chapters": chapters,
        "authority_version": bstate["authority_version"],
        "files": emitted,
    }
    c.atomic_write_json(out_dir / "slice_manifest.json", manifest, allowed_root=nd)
    return {"status": "OK", **manifest}


def cmd_diff_master(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="diff_master"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        live_ver = c.get_live_authority_version(nd)

        # Read committed Tier-2 delta records in novels/<id>/history/ (fail-closed on unreadable/corrupt/missing delta JSON)
        deltas_by_ver: dict[int, list[dict[str, Any]]] = {}
        for df in sorted((nd / "history").glob("delta_*.json")):
            try:
                obj = vs.strict_json_loads(c.read_utf8_strict(df))
            except Exception as exc:
                raise c.UNTWError(
                    c.EXIT_IO,
                    "CORRUPT_DELTA_FILE",
                    f"Cannot parse authority delta record {df.name}; refusing to advance reviewed_authority_version ({exc}).",
                ) from exc
            if not isinstance(obj, dict) or not vs.is_strict_int(obj.get("authority_version")):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "CORRUPT_DELTA_FILE",
                    f"Malformed authority delta record {df.name}: requires integer authority_version.",
                )
            if "changes" not in obj and obj.get("kind") == "tier2_rollover":
                obj = {**obj, "changes": []}
            elif not isinstance(obj.get("changes"), list):
                raise c.UNTWError(
                    c.EXIT_IO,
                    "CORRUPT_DELTA_FILE",
                    f"Malformed authority delta record {df.name}: requires changes[] list.",
                )
            deltas_by_ver.setdefault(int(obj["authority_version"]), []).append(obj)

        src_spans: dict[int, str] = {}
        if (bd / "SOURCE_CLEAN.txt").is_file():
            src_spans = {
                s.chapter_num: s.normalized_text
                for s in c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "SOURCE_CLEAN.txt"), profile["chapter_heading_regex"])
            }

        stale_marked: list[int] = []
        for ch in bstate["releasable_chapters"]:
            ch_entry = bstate["chapters"][str(ch)]
            rev_ver = int(ch_entry["reviewed_authority_version"])
            if rev_ver >= live_ver:
                continue
            missing_vers = [v for v in range(rev_ver + 1, live_ver + 1) if v not in deltas_by_ver]
            if missing_vers:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "MISSING_DELTA_VERSION",
                    f"Missing authority delta record(s) for version(s) {missing_vers}; refusing to advance reviewed_authority_version.",
                )
            affected = False
            ch_text = src_spans.get(ch, "")
            for d_ver in range(rev_ver + 1, live_ver + 1):
                for d in deltas_by_ver[d_ver]:
                    for chg in d["changes"]:
                        if not isinstance(chg, dict):
                            affected = True
                            continue
                        tfile = chg.get("target_file", "")
                        if tfile in {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md"}:
                            affected = True
                        elif tfile == "MASTER_GLOSSARY.json":
                            src_term = str(chg.get("source", ""))
                            if not ch_text or not src_term or (src_term in ch_text):
                                affected = True
                        elif tfile == "CHAPTER_MAP.csv":
                            c_ch = chg.get("canonical_chapter")
                            if c_ch is None or int(c_ch) == ch:
                                affected = True
            if affected and ch_entry["state"] in {"verified", "spot_checked"}:
                ch_entry["state"] = "stale"
                stale_marked.append(ch)
            elif not affected and ch_entry["state"] != "stale":
                ch_entry["reviewed_authority_version"] = live_ver

        bstate["authority_version"] = live_ver
        bstate["last_diffed_authority_version"] = live_ver
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="diff_master",
        )
    return {"status": "OK", "live_authority_version": live_ver, "stale_chapters": stale_marked}


def cmd_mark_reviewed(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    s_ch, e_ch = c.parse_range_expr(args.chapters)
    with c.novel_commit_lock(nd, op="mark_reviewed"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        live_ver = c.get_live_authority_version(nd)
        auth_ver = int(args.authority_version) if args.authority_version is not None else live_ver
        if auth_ver < 1:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_AUTHORITY_VERSION", "authority_version must be >= 1")
        if auth_ver > live_ver:
            raise c.UNTWError(c.EXIT_CONFLICT, "FUTURE_AUTHORITY_VERSION", f"authority_version {auth_ver} > live {live_ver}")

        new_state = "spot_checked" if args.spot_checked else "verified"
        if args.spot_checked:
            if not (bstate["qa_mode"] == "light_mode" and bstate["review_scope"] == "flagged_only"):
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "SPOT_CHECKED_DISALLOWED",
                    "--spot-checked is valid ONLY when qa_mode=='light_mode' and review_scope=='flagged_only'.",
                )
            bstate["spot_checked"] = True
            bstate["lifecycle_flags"]["semantic_verified"] = False

        audited = set(bstate.get("audited_chapters", []))
        updated: list[int] = []
        for ch in range(s_ch, e_ch + 1):
            if ch not in bstate["active_chapters"]:
                raise c.UNTWError(c.EXIT_USAGE, "CHAPTER_NOT_IN_BATCH", f"Chapter {ch} not in active_chapters.")
            bstate["chapters"][str(ch)]["state"] = new_state
            bstate["chapters"][str(ch)]["input_sha256"] = args.input_sha
            bstate["chapters"][str(ch)]["reviewed_authority_version"] = auth_ver
            if args.audited or not args.spot_checked:
                audited.add(ch)
            updated.append(ch)
        bstate["audited_chapters"] = sorted(audited)
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="mark_reviewed",
        )
    return {"status": "OK", "state": new_state, "chapters": updated, "audited_chapters": bstate["audited_chapters"]}


def cmd_mark_hold(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    s_ch, e_ch = c.parse_range_expr(args.chapters)
    rcpt_path = Path(args.ceo_hold_receipt).resolve()
    rcpt = vs.strict_json_loads(c.read_utf8_strict(rcpt_path))
    if rcpt.get("approved") is not True or rcpt.get("batch_id") != args.batch:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "INVALID_HOLD_RECEIPT", "Hold receipt must be approved and match batch_id.")

    with c.novel_commit_lock(nd, op="mark_hold"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        holds = set(bstate["chapters_hold"])
        for ch in range(s_ch, e_ch + 1):
            holds.add(ch)
            bstate["chapters"][str(ch)]["state"] = "hold"
            bstate["chapters"][str(ch)]["hold_receipt_ref"] = str(rcpt_path)
        bstate["chapters_hold"] = sorted(holds)
        bstate["releasable_chapters"] = [ch for ch in bstate["active_chapters"] if ch not in holds]
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="mark_hold",
        )
    return {"status": "OK", "chapters_hold": bstate["chapters_hold"], "releasable_chapters": bstate["releasable_chapters"]}


def cmd_mark_posted(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    s_ch, e_ch = c.parse_range_expr(args.range)
    rdr_path = c.assert_no_junction_escape(Path(args.reader).resolve(), nd)
    rdr_bytes = c.read_bytes_strict(rdr_path)
    rdr_rel = rdr_path.relative_to(Path(os.path.realpath(nd))).as_posix()

    with c.novel_commit_lock(nd, op="mark_posted"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)
        ed = bstate["edition_id"]

        spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                rdr_bytes,
                c.get_target_heading_regex(profile),
                false_heading_guards=profile.get("false_heading_guards", []),
            )
        }
        cmap_by_key = {(r["edition_id"], int(r["canonical_chapter"])): r for r in cmap}

        republish_ok = False
        if args.ceo_republish_receipt:
            rr = vs.strict_json_loads(c.read_utf8_strict(Path(args.ceo_republish_receipt).resolve()))
            if rr.get("approved") is True and rr.get("batch_id") == args.batch:
                republish_ok = True

        changed = False
        posted_set = set(bstate["chapters_posted"])
        active_set = set(bstate["active_chapters"])
        hold_set = set(bstate["chapters_hold"])
        releasable_set = set(bstate["releasable_chapters"])
        for ch in range(s_ch, e_ch + 1):
            if ch not in active_set:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "CHAPTER_OUT_OF_BATCH",
                    f"Chapter {ch} is not in batch {args.batch!r} active_chapters {sorted(active_set)}.",
                )
            if ch in hold_set or bstate["chapters"].get(str(ch), {}).get("state") == "hold":
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "CHAPTER_ON_HOLD",
                    f"Chapter {ch} is in HOLD state and cannot be marked POSTED.",
                )
            if ch not in releasable_set:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "CHAPTER_NOT_RELEASABLE",
                    f"Chapter {ch} is not in releasable_chapters for batch {args.batch!r}.",
                )
            sp = spans.get(ch)
            if sp is None:
                raise c.UNTWError(c.EXIT_IO, "CHAPTER_MISSING_IN_READER", f"Chapter {ch} missing in {rdr_path}")
            row = cmap_by_key.get((ed, ch))
            if row is None:
                row = {
                    "canonical_chapter": str(ch),
                    "physical_index": str(ch),
                    "logical_index": str(ch),
                    "publish_index": str(ch),
                    "edition_id": ed,
                    "title": sp.heading_line,
                    "status": "NORMAL",
                    "notes": "",
                    "posted": "false",
                    "posted_reader_relpath": "",
                    "chapter_byte_sha256": "",
                }
                cmap.append(row)
                cmap_by_key[(ed, ch)] = row

            if row["posted"].lower() == "true":
                if row["chapter_byte_sha256"] == sp.byte_sha256:
                    posted_set.add(ch)
                    continue
                if not republish_ok:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_SHA_CONFLICT",
                        f"Chapter {ch} already POSTED with different byte SHA; --ceo-republish-receipt required.",
                    )
            row["posted"] = "true"
            row["posted_reader_relpath"] = rdr_rel
            row["chapter_byte_sha256"] = sp.byte_sha256
            posted_set.add(ch)
            changed = True

        if not changed:
            return {"status": "NOOP", "chapters_posted": sorted(posted_set)}

        bstate["chapters_posted"] = sorted(posted_set)
        if set(bstate["releasable_chapters"]).issubset(posted_set) and bstate["releasable_chapters"]:
            bstate["lifecycle_flags"]["posted"] = True
        bstate["updated_at"] = c.utc_now_iso()
        cmap_bytes = c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (nd / "CHAPTER_MAP.csv", cmap_bytes),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="mark_posted",
        )
    return {"status": "OK", "chapters_posted": bstate["chapters_posted"]}


# ---------------------------------------------------------------------------
# CLI Router
# ---------------------------------------------------------------------------

def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="batch.py", description="UNTW Batch & Onboarding Helper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_init = sub.add_parser("init-novel")
    p_init.add_argument("--novel", required=True)
    p_init.add_argument("--title", default=None)
    p_init.add_argument("--source-lang", default="zh")
    p_init.add_argument("--target-lang", default="en")
    p_init.add_argument("--primary-genre", default="generic_prose")
    p_init.add_argument("--secondary-mixin", action="append", default=[])
    p_init.add_argument("--source-encoding", default=None)
    p_init.add_argument("--w3-lane", default="external_adapter", choices=["external_adapter", "agent_direct"])
    p_init.add_argument("--w3-adapter", default="tbl", choices=["tbl", "ainiee", "linguagacha", "galtransl", "generic_csv_md", "agent_direct", "custom"])
    p_init.add_argument("--qa-mode", default="full_mode", choices=["full_mode", "light_mode"])
    p_init.add_argument("--review-scope", default="all", choices=["all", "flagged_only"])
    p_init.add_argument("--publish-format", default="markdown", choices=["plain_txt", "markdown", "epub", "custom"])
    p_init.add_argument("--reader-format", default="plain_txt", choices=["plain_txt", "markdown", "epub"])
    p_init.add_argument("--source-input-format", default="txt", choices=["txt", "md", "epub", "docx", "pdf_via_mcp"])
    p_init.add_argument("--custom-template-path", default=None)
    p_init.add_argument("--post-w4-mode", default="full_w5_w6", choices=["full_w5_w6", "fast_publish_after_w4"])
    p_init.add_argument("--ruby-policy", default="keep_paren", choices=["strip", "keep_paren", "preserve_dual_warning"])
    p_init.add_argument("--check-only", action="store_true")
    p_init.add_argument("--register-local", action="store_true")

    sub.add_parser("prefs-get")
    p_ps = sub.add_parser("prefs-set")
    p_ps.add_argument("--language", default=None)
    p_ps.add_argument("--adaptive-level", choices=["on", "off"], default=None)
    p_ps.add_argument("--guidance-level", choices=["beginner", "standard", "veteran"], default=None)
    p_ps.add_argument("--session-habit", choices=["recommended", "per_stage", "freeform"], default=None)
    p_ps.add_argument("--lang-prof", action="append", default=[])
    p_ps.add_argument("--mark-nudge-shown", action="store_true")

    p_pr = sub.add_parser("probe-source")
    p_pr.add_argument("--source", required=True)
    p_pr.add_argument("--novel", default=None)
    p_pr.add_argument("--source-lang", default=None)
    p_pr.add_argument("--source-encoding", default=None)
    p_pr.add_argument("--known-sha", default=None)

    p_cv = sub.add_parser("convert-source")
    p_cv.add_argument("--input", required=True)
    p_cv.add_argument("--out", required=True)
    p_cv.add_argument("--format", default="auto", choices=["auto", "epub", "docx", "md", "txt"])
    p_cv.add_argument("--source-lang", default=None)
    p_cv.add_argument("--source-encoding", default=None)
    p_cv.add_argument("--ruby-policy", default="keep_paren", choices=["strip", "keep_paren", "preserve_dual_warning"])
    p_cv.add_argument("--preview-scope", action="store_true")

    p_cl = sub.add_parser("clean-source")
    p_cl.add_argument("--novel", required=True)
    p_cl.add_argument("--source", required=True)
    p_cl.add_argument("--source-encoding", default=None)
    p_cl.add_argument("--out", default=None)
    p_cl.add_argument("--dry-run", action="store_true")
    p_cl.add_argument("--apply", action="store_true")
    p_cl.add_argument("--allow-above-posted-only", action="store_true")

    p_gq = sub.add_parser("glossary-query")
    p_gq.add_argument("--novel", required=True)
    p_gq.add_argument("--query", default=None)
    p_gq.add_argument("--text-file", default=None)
    p_gq.add_argument("--category", default=None)
    p_gq.add_argument("--limit", type=int, default=50)

    p_est = sub.add_parser("estimate")
    p_est.add_argument("--novel", required=True)
    p_est.add_argument("--source", required=True)

    p_dv = sub.add_parser("diff-view")
    p_dv.add_argument("--novel", required=True)
    p_dv.add_argument("--batch", required=True)
    p_dv.add_argument("--chapters", required=True)
    p_dv.add_argument("--layout", default="stacked", choices=["stacked", "html", "table"])
    p_dv.add_argument("--out", default=None)

    p_rng = sub.add_parser("parse-range")
    p_rng.add_argument("--expr", required=True)

    p_st = sub.add_parser("start")
    p_st.add_argument("--novel", required=True)
    p_st.add_argument("--range", required=True)
    p_st.add_argument("--edition", default=None)
    p_st.add_argument("--session", required=True)
    p_st.add_argument("--bridge-receipt", default=None)
    p_st.add_argument("--w3-lane", default=None, choices=["external_adapter", "agent_direct"])
    p_st.add_argument("--w3-adapter", default=None, choices=["tbl", "ainiee", "linguagacha", "galtransl", "generic_csv_md", "agent_direct", "custom"])
    p_st.add_argument("--qa-mode", default=None, choices=["full_mode", "light_mode"])
    p_st.add_argument("--review-scope", default=None, choices=["all", "flagged_only"])

    p_rs = sub.add_parser("resume")
    p_rs.add_argument("--novel", required=True)
    p_rs.add_argument("--batch", required=True)
    p_rs.add_argument("--session", required=True)
    p_rs.add_argument("--from-session", default=None)
    p_rs.add_argument("--ceo-force-session-takeover", default=None)

    p_clo = sub.add_parser("close")
    p_clo.add_argument("--novel", required=True)
    p_clo.add_argument("--batch", required=True)
    p_clo.add_argument("--session", required=True)
    p_clo.add_argument("--slot-generation", type=int, default=None)
    p_clo.add_argument("--force-abandon", action="store_true")
    p_clo.add_argument("--ceo-force-session-takeover", default=None)

    p_cs = sub.add_parser("check-source")
    p_cs.add_argument("--novel", required=True)
    p_cs.add_argument("--batch", required=True)
    p_cs.add_argument("--source", required=True)
    p_cs.add_argument("--source-encoding", default=None)
    p_cs.add_argument("--build-map", action="store_true")
    p_cs.add_argument("--ceo-exclude-receipt", default=None)

    p_pt = sub.add_parser("pending-terms")
    p_pt.add_argument("--novel", required=True)
    p_pt.add_argument("--batch", required=True)
    p_pt.add_argument("--source-clean", required=True)
    p_pt.add_argument("--out", required=True)

    p_wp = sub.add_parser("w3-plan")
    p_wp.add_argument("--novel", required=True)
    p_wp.add_argument("--batch", required=True)
    p_wp.add_argument("--chunk-size", type=int, default=3)
    p_wp.add_argument("--mode", default="sequential", choices=["sequential", "wave"])

    p_wn = sub.add_parser("w3-next")
    p_wn.add_argument("--novel", required=True)
    p_wn.add_argument("--batch", required=True)
    p_wn.add_argument("--chunk", default=None)
    p_wn.add_argument("--attempt-id", type=int, default=None)
    p_wn.add_argument("--reclaim", action="store_true")
    p_wn.add_argument("--force-reclaim", action="store_true")
    p_wn.add_argument("--session-ref", default=None)

    p_sw = sub.add_parser("slice-window")
    p_sw.add_argument("--novel", required=True)
    p_sw.add_argument("--batch", required=True)
    p_sw.add_argument("--chapters", default=None)
    p_sw.add_argument("--chunk", default=None)
    p_sw.add_argument("--mode", required=True, choices=["w2-source", "w3-direct", "w4-semantic", "w4-blind-reader"])
    p_sw.add_argument("--out-dir", required=True)

    p_dm = sub.add_parser("diff-master")
    p_dm.add_argument("--novel", required=True)
    p_dm.add_argument("--batch", required=True)

    p_mr = sub.add_parser("mark-reviewed")
    p_mr.add_argument("--novel", required=True)
    p_mr.add_argument("--batch", required=True)
    p_mr.add_argument("--chapters", required=True)
    p_mr.add_argument("--input-sha", required=True)
    p_mr.add_argument("--authority-version", type=int, default=None)
    p_mr.add_argument("--spot-checked", action="store_true")
    p_mr.add_argument("--audited", action="store_true")

    p_mh = sub.add_parser("mark-hold")
    p_mh.add_argument("--novel", required=True)
    p_mh.add_argument("--batch", required=True)
    p_mh.add_argument("--chapters", required=True)
    p_mh.add_argument("--ceo-hold-receipt", required=True)

    p_mp = sub.add_parser("mark-posted")
    p_mp.add_argument("--novel", required=True)
    p_mp.add_argument("--batch", required=True)
    p_mp.add_argument("--range", required=True)
    p_mp.add_argument("--reader", required=True)
    p_mp.add_argument("--ceo-republish-receipt", default=None)

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)

    with c.helper_lease(workspace, op=f"batch:{args.subcmd}"):
        if args.subcmd == "parse-range":
            s, e = c.parse_range_expr(args.expr)
            res = {"status": "OK", "canonical": f"C{s}_{e}", "start": s, "end": e}
        elif args.subcmd == "init-novel":
            res = cmd_init_novel(args, workspace)
        elif args.subcmd in {"prefs-get", "prefs-set"}:
            res = cmd_prefs(args, workspace)
        elif args.subcmd == "probe-source":
            res = cmd_probe_source(args, workspace)
        elif args.subcmd == "convert-source":
            res = cmd_convert_source(args, workspace)
        elif args.subcmd == "clean-source":
            res = cmd_clean_source(args, workspace)
        elif args.subcmd == "glossary-query":
            res = cmd_glossary_query(args, workspace)
        elif args.subcmd == "estimate":
            res = cmd_estimate(args, workspace)
        elif args.subcmd == "diff-view":
            res = cmd_diff_view(args, workspace)
        elif args.subcmd == "start":
            res = cmd_start(args, workspace)
        elif args.subcmd == "resume":
            res = cmd_resume(args, workspace)
        elif args.subcmd == "close":
            res = cmd_close(args, workspace)
        elif args.subcmd == "check-source":
            res = cmd_check_source(args, workspace)
        elif args.subcmd == "pending-terms":
            res = cmd_pending_terms(args, workspace)
        elif args.subcmd == "w3-plan":
            res = cmd_w3_plan(args, workspace)
        elif args.subcmd == "w3-next":
            res = cmd_w3_next(args, workspace)
        elif args.subcmd == "slice-window":
            res = cmd_slice_window(args, workspace)
        elif args.subcmd == "diff-master":
            res = cmd_diff_master(args, workspace)
        elif args.subcmd == "mark-reviewed":
            res = cmd_mark_reviewed(args, workspace)
        elif args.subcmd == "mark-hold":
            res = cmd_mark_hold(args, workspace)
        elif args.subcmd == "mark-posted":
            res = cmd_mark_posted(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""UNTW Batch, Onboarding, Multilang Hygiene, User Presets, Adoption, Lane B F1-F7 & Lifecycle CLI Helper."""

from __future__ import annotations

import unicodedata
import uuid
import argparse
import io
import base64
import contextlib
import copy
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

from core.workflow.helpers.terms import forms, term_matches_in_text as matches, compact_term, display_note, window_term, w2_open_note, has_unresolved_remark, normalize_watch, review_terms, old_names, target_context
from core.workflow.helpers.terms import (  # noqa: E402
    active_projected_terms,
    build_target_language_guidance,
)
from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

cm = c
PUA_RE = re.compile(r"[\uE000-\uF8FF\U000F0000-\U000FFFFD\U00100000-\U0010FFFD]")
NON_BODY_TITLE_RE = re.compile(
    r"(?i)\b(?:patreon|ko-fi|copyright|table\s+of\s+contents|cover\s+page|title\s+page|dedication|support\s+on)\b"
)
_VIP_STUB_RE = re.compile(
    r"(?i)(?:vip\s*章节|订阅后可看|付费章节|本章节为付费|购买后继续阅读|please\s+unlock|paywall|paid\s+chapter|locked\s+chapter|vui\s+lòng\s+mua\s+chương|mở\s+khóa\s+chương|nạp\s+tệ|有料会員|課金して続きを読む|유료\s*회차|결제\s*후\s*열람|платная\s+глава)"
)
_HEX64_IN_PROSE_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
_RAW_TELEMETRY_FRONT_RE = re.compile(r"(?:\bbyte_count\b|\bbytes=\d+|\bsha256\s*[:=])", re.IGNORECASE)
RULE_TAG_STRIP_RE = re.compile(r"`?\[(?:rule_id|status|severity|owner|source|canon_id)\s*:[^\]]*\]`?", re.IGNORECASE)
_CJK_STOPWORDS: frozenset[str] = frozenset(
    {
        "我们", "你们", "他们", "她们", "它们", "自己", "什么", "怎么", "为什么", "因为",
        "所以", "但是", "可是", "不过", "虽然", "如果", "就是", "还是", "或者", "已经",
        "没有", "不是", "可以", "可能", "应该", "需要", "开始", "时候", "地方", "事情",
        "东西", "这样", "那样", "这里", "那里", "现在", "刚才", "突然", "立刻", "马上",
        "然后", "接着", "之后", "之前", "一直", "一样", "一些", "一个", "一种", "一下",
        "只是", "只有", "只要", "这么", "那么", "非常", "十分", "完全", "其实", "确实",
        "看着", "说道", "问道", "笑着", "点点头", "摇摇头", "不知道", "看起来",
        # Traditional equivalents & high-frequency prose glue
        "我們", "你們", "他們", "她們", "它們", "什麼", "怎麼", "為什麼", "因為", "雖然",
        "還是", "已經", "沒有", "應該", "開始", "時候", "東西", "這樣", "那樣", "這裡",
        "那裡", "現在", "剛才", "然後", "接著", "之後", "之前", "一樣", "一個", "一種",
        "這麼", "那麼", "其實", "確實", "看著", "說道", "問道", "笑著", "點點頭", "搖搖頭",
        "看起來", "不過", "還好", "來說", "的話", "這種", "那種", "看到", "真的", "大家",
        "知道", "不會", "到了", "也是", "突然", "立刻", "馬上",
    }
)
_GENERIC_FAMILY_TOKENS: frozenset[str] = frozenset(
    {
        "FAM", "PRONOUN", "TERM", "STYLE", "NARR", "NARRATION", "NARRATOR",
        "DRIFT", "MISC", "CHECK", "FIX", "ERROR", "ISSUE", "SCENE", "CHAPTER",
        "QUOTE", "DIALOGUE", "VOICE", "TITLE", "NAME", "GLOSSARY", "WATCHLIST",
    }
)


from core.workflow.helpers.terms import project, scoped_notes, live_glossary


_HAN_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def _repeated_body(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines)<12:
        return False
    mid = len(lines)//2
    first,last = lines[:mid],lines[mid:]
    long = {x for x in first if len(x)>=10}
    if len(long)<6 or len(long.intersection(last)) * 100 < 45 * len(long):
        return False
    triples = set(zip(first,first[1:],first[2:]))
    return any(block in triples for block in zip(last,last[1:],last[2:]))


def _sample_coords(parts,transitions):
    if not parts:
        return []
    size = len(parts)
    chosen = {i:"opening" for i in range(min(3,size))}
    for pct in (4,30,60,90):
        chosen[round((size-1)*pct/100)] = f"position_{pct}pct"
    chosen[size-1] = "last_chapter"
    lengths = [len(p.body_text.strip()) for p in parts]
    for i in sorted((i for i,n in enumerate(lengths) if n),key=lengths.__getitem__)[:5]:
        chosen[i] = "shortest_chapter"
    result, counts = [], {}
    for i,part in enumerate(parts):
        num = part.chapter_num
        counts[num] = counts.get(num,0)+1
        if transitions and part.start_line==transitions[0]["line"]:
            chosen.setdefault(i,"first_format_transition")
        if i in chosen:
            result.append(dict(chapter_num=num,occurrence_index=counts[num],start_line=part.start_line,
                               end_line=part.end_line,body_chars=lengths[i],reason=chosen[i]))
    return result


def _compute_source_volume_stats(
    spans: list[Any],
    raw_bytes: bytes,
    source_lang: str = "zh", *, full: bool = False,
) -> dict[str, Any]:
    """Compute language-appropriate volume statistics (pure stdlib; never conflates Han chars with words/tokens)."""
    per_ch_chars: list[tuple[int, int]] = []
    total_chars = 0
    nonspace_chars = 0
    han_cjk_chars = 0
    word_count_spaced = 0
    for sp in spans:
        txt = str(getattr(sp, "normalized_text", "") or "").strip()
        c_len = len(txt)
        total_chars += c_len
        nonspace_chars += sum(1 for ch in txt if not ch.isspace())
        han_cjk_chars += len(_HAN_CJK_RE.findall(txt))
        word_count_spaced += len(txt.split())
        per_ch_chars.append((int(getattr(sp, "chapter_num", 0)), c_len))
    lens = sorted(x[1] for x in per_ch_chars)
    if lens:
        n = len(lens)
        median_c = lens[n // 2] if n % 2 == 1 else (lens[n // 2 - 1] + lens[n // 2]) // 2
        p90_c = lens[min(n - 1, int(math.ceil(n * 0.90)) - 1)]
        mean_c = round(sum(lens) / n, 1)
        mega_thresh = max(8000, int(median_c * 2.5))
        mega_chs = [ch_n for ch_n, c_len in per_ch_chars if c_len >= mega_thresh][:25]
        ch_stats: dict[str, Any] = {
            "min": lens[0],
            "median": median_c,
            "p90": p90_c,
            "max": lens[-1],
            "mean": mean_c,
            "mega_chapter_threshold_chars": mega_thresh,
            "mega_chapters": mega_chs,
        }
    else:
        ch_stats = {"min": 0, "median": 0, "p90": 0, "max": 0, "mean": 0.0, "mega_chapter_threshold_chars": 8000, "mega_chapters": []}
    slang = (source_lang or "zh").strip().lower()
    lang_base = slang.split("-", 1)[0].split("_", 1)[0]
    if lang_base == "zh":
        primary_unit, primary_count = "han_cjk_chars", han_cjk_chars
    elif lang_base in {"ja", "ko", "th"}:
        primary_unit, primary_count = "nonspace_chars", nonspace_chars
    else:
        primary_unit, primary_count = "words", word_count_spaced
    repeated, counts = [], {}
    for part in spans:
        num = part.chapter_num
        counts[num] = counts.get(num,0)+1
        if _repeated_body(part.body_text):
            repeated.append(dict(chapter_num=num,occurrence_index=counts[num],start_line=part.start_line))
    samples = repeated if full else repeated[:25]
    return {
        "internal_chapter_duplication": dict(count=len(repeated),chapters=[m["chapter_num"] for m in samples],samples=samples),
        "source_lang": slang,
        "total_bytes": len(raw_bytes),
        "chapter_count": len(spans),
        "total_chars": total_chars,
        "nonspace_chars": nonspace_chars,
        "han_cjk_chars": han_cjk_chars,
        "word_count_spaced": word_count_spaced,
        "primary_unit": primary_unit,
        "primary_count": primary_count,
        "chapter_char_stats": ch_stats,
    }


def _dump_one_record_per_line_json_bytes(doc):
    """Strict JSON. Each record stays on one physical line, even for long notes."""
    def encode(value):
        return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    lines = ["{"]
    for i,(k,v) in enumerate(doc.items()):
        body = encode(v)
        if isinstance(v,list) and v:
            body = "[\n    " + ",\n    ".join(map(encode,v)) + "\n  ]"
        lines.append("  "+encode(k)+": "+body+("," if i+1<len(doc) else ""))
    lines.append("}")
    return ("\n".join(lines) + "\n").encode("utf-8")


_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
DEFAULT_FALLBACKS_BY_LANG = {
    "zh": ["utf-8-sig", "utf-8", "gb18030", "big5"],
    "ja": ["utf-8-sig", "utf-8", "cp932", "euc_jp"],
    "ko": ["utf-8-sig", "utf-8", "cp949", "euc_kr"],
    "en": ["utf-8-sig", "utf-8", "cp1252", "latin-1"],
}
DEFAULT_DENSITY_BY_LANG = {
    "zh": 0.50,
    "ja": 0.60,
    "ko": 0.70,
    "en": 1.00,
    "vi": 1.20,
    "es": 1.15,
    "id": 1.10,
    "pt": 1.15,
    "ru": 1.10,
    "th": 0.85,
    "fr": 1.20,
    "de": 1.20,
    "ar": 0.90,
    "tr": 1.00,
    "it": 1.15,
    "hi": 1.05,
}
DEFAULT_FALLBACK_HEADING_REGEX = (
    r"^(?:Chapter\s+[0-9]+|Chương\s+[0-9]+|第[0-9一二三四五六七八九十百千万两兩０-９]+[章话話回节節]|\d+화)"
    r"(?:\s|$|[:：.\-—–\s].*)$"
)


# ---------------------------------------------------------------------------
# Bundled preset resolution. Only reading guides use local Markdown overrides.
# ---------------------------------------------------------------------------

def _workspace_release_version(workspace: Path) -> str:
    ws_file = workspace / "core" / "WORKSPACE.json"
    if ws_file.is_file():
        try:
            obj = vs.strict_json_loads(c.read_utf8_strict(ws_file))
            if isinstance(obj, dict) and obj.get("version"):
                return str(obj["version"])
        except Exception:
            pass
    return "1.1.0"


def _load_preset_json_validated(path: Path, schema_kind: str, allowed_root: Path) -> tuple[dict[str, Any], bytes]:
    resolved = c.assert_no_junction_escape(path, allowed_root)
    raw = c.read_bytes_strict(resolved)
    text = raw.decode("utf-8", errors="strict")
    if "\ufffd" in text:
        raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", f"U+FFFD found in preset {resolved}")
    obj = vs.strict_json_loads(text)
    if schema_kind in {"PRESET_SOURCE_LANGUAGE", "PRESET_TARGET_LANGUAGE"}:
        # Backward compat: only validate strict preset schemas when schema keys are present (or always for user presets)
        errs = vs.validate_document(schema_kind, obj, apply_defaults=False)
        if errs:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "PRESET_SCHEMA_ERROR",
                f"Preset {resolved.name} failed {schema_kind} validation: {errs[0]}",
                {"errors": errs, "path": str(resolved)},
            )
    return obj, raw


def _resolve_lang_preset_dir(
    workspace: Path,
    kind_dir: str,
    tag: str,
    required_filename: str,
) -> tuple[Path | None, str, str]:
    c.validate_bcp47_tag(tag, kind_dir)
    base_tag = tag.split("-", 1)[0].lower()
    exact_tag = tag

    tracked_root = workspace / "presets" / kind_dir

    candidates: list[tuple[Path, Path, str, str]] = []
    if tracked_root.is_dir():
        candidates.append((tracked_root / exact_tag, tracked_root, "tracked", exact_tag))
        if base_tag != exact_tag:
            candidates.append((tracked_root / base_tag, tracked_root, "tracked", base_tag))
        candidates.append((tracked_root / "_template", tracked_root, "_template", "_template"))

    for cand_dir, allowed_root, origin, resolved_slug in candidates:
        if not cand_dir.exists() and not os.path.islink(cand_dir):
            continue
        safe_dir = c.assert_no_junction_escape(cand_dir, allowed_root)
        req_f = safe_dir / required_filename
        if req_f.is_file():
            c.assert_no_junction_escape(req_f, allowed_root)
            return safe_dir, origin, resolved_slug
    return None, "_template", "_template"


def _resolve_genre_preset_file(workspace: Path, slug: str) -> tuple[Path | None, str, str]:
    c.validate_preset_slug(slug, "genre")
    tracked_root = workspace / "presets" / "genres"
    candidates: list[tuple[Path, Path, str, str]] = []
    if tracked_root.is_dir():
        candidates.append((tracked_root / f"{slug}.md", tracked_root, "tracked", slug))
        candidates.append((tracked_root / "_template.md", tracked_root, "_template", "_template"))
    for cand_f, allowed_root, origin, rslug in candidates:
        if not cand_f.exists() and not os.path.islink(cand_f):
            continue
        safe_f = c.assert_no_junction_escape(cand_f, allowed_root)
        if safe_f.is_file():
            return safe_f, origin, rslug
    return None, "_template", "_template"


def _rel_posix(path: Path, workspace: Path) -> str:
    return Path(os.path.realpath(path)).relative_to(Path(os.path.realpath(workspace))).as_posix()


def resolve_guide_paths(workspace: Path, profile: dict, warnings: list[str]) -> list[str]:
    """Resolve reading material only. Never re-seed frozen rules from a guide."""
    paths = []
    root = workspace.absolute()

    def add(override_paths, bundled, label):
        for path in (*override_paths, bundled):
            if path is None:
                continue
            checked = c.assert_no_junction_escape(path, root)
            allowed = root / "presets" if path == bundled else custom
            if not checked.is_relative_to(allowed.resolve()):
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", str(path))
            if checked.is_file():
                if str(checked) not in paths:
                    paths.append(str(checked))
                return
        warnings.append(f"Missing guide: {label}")

    custom = root / "user_config" / "presets"
    for key, directory, anchor, leaf in (
        ("source_language", "source_languages", "hygiene_patterns.json", "qa_guide.md"),
        ("target_language", "target_languages", "profile.json", "style_guide.md"),
    ):
        code = profile[key]
        folder, _, _ = _resolve_lang_preset_dir(root, directory, code, anchor)
        tags = dict.fromkeys((code, code.split("-", 1)[0].lower()))
        add([custom / directory / tag / leaf for tag in tags],
            folder / leaf if folder else None, f"{code}/{leaf}")
    for slug in (profile["primary_genre"], *profile.get("secondary_mixins", [])):
        genre, _, _ = _resolve_genre_preset_file(root, slug)
        add([custom / "genres" / f"{slug}.md"], genre, f"genres/{slug}.md")
    return paths


def build_effective_config(
    workspace: Path,
    *,
    source_lang: str,
    target_lang: str,
    primary_genre: str,
    secondary_mixins: list[str],
    source_override_encoding: str | None = None,
    guide_paths: list[str] | None = None,
) -> tuple[dict[str, Any], str]:
    """Freeze bundled preset data. Resolve current reading paths separately."""
    c.validate_bcp47_tag(source_lang, "source_language")
    c.validate_bcp47_tag(target_lang, "target_language")
    c.validate_preset_slug(primary_genre, "primary_genre")
    for mx in secondary_mixins:
        c.validate_preset_slug(mx, "secondary_mixin")

    src_base = source_lang.split("-", 1)[0].lower()
    dst_base = target_lang.split("-", 1)[0].lower()
    release_ver = _workspace_release_version(workspace)

    src_dir, src_origin, _src_slug = _resolve_lang_preset_dir(workspace, "source_languages", source_lang, "hygiene_patterns.json")
    src_preset: dict[str, Any] = {}
    if src_dir is not None:
        src_allowed = workspace / ("user_config/presets/source_languages" if src_origin == "user" else "presets/source_languages")
        hp_path = src_dir / "hygiene_patterns.json"
        if src_origin == "user":
            src_preset, hp_raw = _load_preset_json_validated(hp_path, "PRESET_SOURCE_LANGUAGE", src_allowed)
        else:
            hp_raw = c.read_bytes_strict(c.assert_no_junction_escape(hp_path, src_allowed))
            src_preset = vs.strict_json_loads(hp_raw.decode("utf-8", errors="strict"))

    dst_dir, dst_origin, _dst_slug = _resolve_lang_preset_dir(workspace, "target_languages", target_lang, "profile.json")
    dst_preset: dict[str, Any] = {}
    if dst_dir is not None:
        dst_allowed = workspace / ("user_config/presets/target_languages" if dst_origin == "user" else "presets/target_languages")
        pr_path = dst_dir / "profile.json"
        if dst_origin == "user":
            dst_preset, pr_raw = _load_preset_json_validated(pr_path, "PRESET_TARGET_LANGUAGE", dst_allowed)
        else:
            pr_raw = c.read_bytes_strict(c.assert_no_junction_escape(pr_path, dst_allowed))
            dst_preset = vs.strict_json_loads(pr_raw.decode("utf-8", errors="strict"))

    genre_f, genre_origin, _g_slug = _resolve_genre_preset_file(workspace, primary_genre)

    mixin_origins = {mx: _resolve_genre_preset_file(workspace, mx)[1] for mx in secondary_mixins}
    if guide_paths is not None:
        guide_paths.extend(resolve_guide_paths(workspace, dict(
            source_language=source_lang, target_language=target_lang,
            primary_genre=primary_genre, secondary_mixins=secondary_mixins), []))

    enc_fallbacks = list(
        src_preset.get("encoding_fallbacks") or DEFAULT_FALLBACKS_BY_LANG.get(src_base, ["utf-8-sig", "utf-8"])
    )
    if source_override_encoding:
        enc_fallbacks = [source_override_encoding] + [
            e for e in enc_fallbacks if e.lower() != source_override_encoding.lower()
        ]

    heading_regex = str(src_preset.get("heading_regex") or DEFAULT_FALLBACK_HEADING_REGEX)
    src_markers = dict(src_preset.get("detection_markers") or {"script": "latin", "stopwords": []})
    dst_markers = dict(dst_preset.get("detection_markers") or {"script": "latin", "stopwords": []})

    preset_origin = {
        "source_language": src_origin,
        "target_language": dst_origin,
        "primary_genre": genre_origin,
        "secondary_mixins": mixin_origins,
    }

    eff: dict[str, Any] = {
        "seeded_from": {
            "source_language": source_lang,
            "target_language": target_lang,
            "primary_genre": primary_genre,
            "secondary_mixins": list(secondary_mixins),
            "preset_release_version": release_ver,
            "preset_origin": preset_origin,
        },
        "preset_origin": preset_origin,
        "preset_release_version": release_ver,
        "source_density_factor": float(src_preset.get("density_factor", DEFAULT_DENSITY_BY_LANG.get(src_base, 1.0))),
        "target_density_factor": float(dst_preset.get("density_factor", DEFAULT_DENSITY_BY_LANG.get(dst_base, 1.0))),
        "target_inflected": bool(dst_preset.get("inflected", False)),
        "target_rtl": bool(dst_preset.get("rtl", dst_base == "ar")),
        "target_word_spaced": bool(
            dst_preset.get("word_spaced")
            if isinstance(dst_preset.get("word_spaced"), bool)
            else dst_base not in {"zh", "ja", "th"}
        ),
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

    if dst_preset.get("toc_title"):
        eff["target_toc_title"] = str(dst_preset["toc_title"])
    if dst_preset.get("chapter_label"):
        eff["target_chapter_label"] = str(dst_preset["chapter_label"])
    if dst_preset.get("chapter_heading_regex") or dst_preset.get("heading_regex"):
        eff["target_heading_regex"] = str(dst_preset.get("chapter_heading_regex") or dst_preset.get("heading_regex"))
    if dst_preset.get("chapter_number_regex"):
        eff["target_number_regex"] = str(dst_preset["chapter_number_regex"])
    if isinstance(dst_preset.get("magnitude_false_friends"), dict):
        eff["target_magnitude_false_friends"] = dict(dst_preset["magnitude_false_friends"])
    if isinstance(dst_preset.get("profanity_policy"), dict):
        eff["profanity_policy"] = copy.deepcopy(dst_preset["profanity_policy"])
    pp = dst_preset.get("punctuation_policy")
    if isinstance(pp, dict) and isinstance(pp.get("cldr_delimiters"), dict):
        eff["target_cldr_delimiters"] = dict(pp["cldr_delimiters"])
    elif isinstance(dst_preset.get("cldr_delimiters"), dict):
        eff["target_cldr_delimiters"] = dict(dst_preset["cldr_delimiters"])


    matrix = dst_preset.get("requires_pairwise_pronoun_matrix")
    if isinstance(matrix, bool):
        eff["requires_pairwise_pronoun_matrix"] = matrix
    for key in ("proper_noun_strategy_by_source","magnitude_false_friends"):
        if key in dst_preset:
            eff[key] = copy.deepcopy(dst_preset[key])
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
# Subcommands: init-novel, preset-list, scan-adoption-inputs
# ---------------------------------------------------------------------------

def cmd_init_novel(args: Any, workspace: Path) -> dict[str, Any]:
    novel_id = c.validate_safe_id(args.novel, "novel_id")
    novels_root = workspace / "novels"

    # Case-insensitive collision scan WITHOUT mutating disk during --check-only!
    existing_dir: Path | None = None
    if novels_root.is_dir():
        for item in novels_root.iterdir():
            if item.name.lower() == novel_id.lower() and item.name != "_template":
                existing_dir = item
                break

    if existing_dir is not None:
        c.assert_no_junction_escape(existing_dir,novels_root)
    if existing_dir is not None and existing_dir.is_dir() and any(existing_dir.iterdir()) and not any(c.work_members(existing_dir)):
        raise c.UNTWError(c.EXIT_CONFLICT,"EXISTING_NOVEL_DISPATCH","Choose a fresh directory for atomic initialization. Only OS metadata found, no novel was identified.")
    if existing_dir is not None:
        max_mapped = 0
        max_posted = 0
        posted = set()
        pp = existing_dir / "NOVEL_PROFILE.json"
        edition = c.read_json_file(pp).get("primary_edition_id") if pp.is_file() else None
        if (existing_dir / "CHAPTER_MAP.csv").is_file():
            for row in c.load_chapter_map(existing_dir):
                if edition and row["edition_id"] != edition:
                    continue
                ch = int(row["canonical_chapter"])
                max_mapped = max(max_mapped, ch)
                if c.already_posted(row):
                    posted.add(ch)
                    max_posted = max(max_posted, ch)
        payload = {
            "status": "EXISTING_NOVEL_DISPATCH",
            "triage": "EXISTING_NOVEL_DISPATCH",
            "novel_id": existing_dir.name,
            "max_mapped_chapter": max_mapped,
            "max_posted_chapter": max_posted, "posted_chapters": sorted(posted),
            "dispatch_routes": ["next_batch", "incremental_source", "w5_maintenance"],
        }
        if args.check_only:
            return payload
        raise c.UNTWError(c.EXIT_CONFLICT, "EXISTING_NOVEL_DISPATCH", f"Novel {existing_dir.name!r} already exists; overwrite forbidden.", payload)

    if args.check_only:
        return {"status": "OK", "triage": "NEW_NOVEL", "novel_id": novel_id}

    c.validate_bcp47_tag(args.source_lang, "source_lang")
    c.validate_bcp47_tag(args.target_lang, "target_lang")
    c.validate_preset_slug(args.primary_genre, "primary_genre")
    mixins = list(args.secondary_mixin or [])
    for mx in mixins:
        c.validate_preset_slug(mx, "secondary_mixin")
    if len(mixins) > 2 or len(set(mixins)) != len(mixins) or args.primary_genre in mixins:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_GENRE_MIXINS", "secondary_mixins must have <=2 unique slugs distinct from primary_genre.")

    guide_paths: list[str] = []
    eff_cfg, heading_regex = build_effective_config(

        workspace,
        source_lang=args.source_lang,
        target_lang=args.target_lang,
        primary_genre=args.primary_genre,
        secondary_mixins=mixins,
        guide_paths=guide_paths,
        source_override_encoding=args.source_encoding,
    )

    novels_root.mkdir(parents=True, exist_ok=True)
    tpl_dir = workspace / "novels" / "_template"
    target_dir = c.assert_no_junction_escape(novels_root / novel_id, novels_root)
    stage_dir = novels_root / f".init_stage_{novel_id}_{os.getpid()}"
    if stage_dir.exists() or c.is_reparse_or_symlink(stage_dir):
        raise c.UNTWError(c.EXIT_CONFLICT,"INIT_STAGE_EXISTS",str(stage_dir))
    try:
        shutil.copytree(tpl_dir, stage_dir)
        style = stage_dir / "CANON_STYLE.md"
        style.write_text(c.read_utf8_strict(style).replace("novels/_template/",f"novels/{novel_id}/"), encoding="utf-8", newline="\n")
        now = c.utc_now_iso()
        (stage_dir / "staging").mkdir(parents=True, exist_ok=True)
        profile = vs.strict_json_loads(c.read_utf8_strict(stage_dir / "NOVEL_PROFILE.json"))
        an_policy = dict(profile.get("author_note_policy") or {"strip_in_publish": False, "preserve_in_full_reader": True, "separator_patterns": []})
        an_choice = getattr(args, "author_note_policy", "preserve") or "preserve"
        an_policy["strip_in_publish"] = an_choice == "strip"
        an_policy["preserve_in_full_reader"] = True
        src_an_pats = list(eff_cfg.get("hygiene_patterns", {}).get("author_note_patterns") or [])
        merged_seps = list(an_policy.get("separator_patterns") or [])
        for pat in src_an_pats:
            if pat not in merged_seps:
                merged_seps.append(pat)
        an_policy["separator_patterns"] = merged_seps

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
                "ruby_policy": args.ruby_policy,
                "author_note_policy": an_policy,
                "export_profile": {
                    "publish_format": args.publish_format,
                    "full_reader_format": args.reader_format,
                    "source_input_format": args.source_input_format,
                    "custom_template_path": args.custom_template_path,
                },
                "effective_config": eff_cfg,
            }
        )
        pin_primary = bool(getattr(args, "pin_primary_source", False))
        pin_source_arg = getattr(args, "primary_source_file", None)
        if pin_primary or pin_source_arg is not None:
            if not pin_source_arg:
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "PRIMARY_SOURCE_FILE_REQUIRED",
                    "--pin-primary-source requires --primary-source-file <path> pointing to a real source file.",
                )
            pin_src_path = c.check_input_path(pin_source_arg, workspace, allow_external=True)
            if not pin_src_path.is_file():
                raise c.UNTWError(c.EXIT_IO, "PRIMARY_SOURCE_NOT_FOUND", f"Primary source file not found: {pin_src_path}")
            src_bytes = c.read_bytes_strict(pin_src_path)
            if not src_bytes.strip():
                raise c.UNTWError(c.EXIT_USAGE, "PRIMARY_SOURCE_EMPTY", f"Primary source file is empty: {pin_src_path}")
            pin_sha = c.sha256_bytes(src_bytes)
            # Source facts only. Pinning does not establish a successful probe.
            if pin_src_path.suffix.lower() == ".txt":
                try:
                    text, encoding, _ = _decode_with_fallbacks(src_bytes, eff_cfg["encoding_fallbacks"], args.source_encoding)
                except (c.UNTWError, UnicodeError):
                    pass  # Preserve the original even if the source needs conversion.
                else:
                    eol = _detect_eol(text)
                    if eol in {"LF", "CRLF"} and "\0" not in text:
                        profile["source_eol"] = eol
                        profile["trailing_eol"] = text.endswith("\n")
                        profile["source_encoding"] = encoding
            original = stage_dir / "SOURCE/ORIGINAL" / pin_src_path.name
            with original.open("xb") as out:
                out.write(src_bytes)
            if c.sha256_file(original) != pin_sha:
                raise c.UNTWError(c.EXIT_IO,"SOURCE_COPY","Pin readback failed")
            profile["source_authority_state"] = "PINNED_PRIMARY"
            prim_ed_id = str(profile.get("primary_edition_id") or "")
            pinned_prov_str = f"init_novel_pin:{pin_src_path.name}:{len(src_bytes)}B:{now}"
            for ed in profile.get("editions", []):
                if str(ed.get("edition_id") or "").casefold() == prim_ed_id.casefold():
                    ed["status"] = "primary"
                    ed["source_relpath"] = f"SOURCE/ORIGINAL/{pin_src_path.name}"
                    ed["source_sha256"] = pin_sha
                    ed["pinned_provenance"] = pinned_prov_str
                    break

        errs = vs.validate_document("NOVEL_PROFILE", profile)
        if errs:
            raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0], {"errors": errs})
        c.atomic_write_json(stage_dir / "NOVEL_PROFILE.json", profile, allowed_root=novels_root)


        mg = vs.strict_json_loads(c.read_utf8_strict(stage_dir / "MASTER_GLOSSARY.json"))
        mg["novel_id"] = novel_id
        mg["updated_at"] = now
        mg["terms"] = []
        c.atomic_write_json(stage_dir / "MASTER_GLOSSARY.json", mg, allowed_root=novels_root)

        cast = c.read_json_file(stage_dir / "CAST_RELATIONS.json")
        c.atomic_write_json(stage_dir / "CAST_RELATIONS.json", dict(cast, novel_id=novel_id), allowed_root=novels_root)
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
        "preset_origin": eff_cfg["preset_origin"],
        "guide_paths": guide_paths,
    }


def cmd_preset_list(args: Any, workspace: Path) -> dict[str, Any]:
    kind_filter = getattr(args, "kind", "all") or "all"
    presets_root_cand = workspace / "presets"
    if not presets_root_cand.is_dir():
        raise c.UNTWError(
            c.EXIT_USAGE,
            "MISSING_PRESETS_DIR",
            "Workspace is missing required 'presets/' directory. "
            "Point UNTW_ROOT or --workspace to a full UNTW workspace (git clone or extracted source ZIP).",
        )
    presets_root = c.assert_no_junction_escape(presets_root_cand, workspace)

    def _scan_lang(sub: str, req_file: str) -> list[dict[str, Any]]:
        tracked_cand = presets_root / sub
        if not tracked_cand.is_dir():
            raise c.UNTWError(
                c.EXIT_USAGE,
                "MISSING_PRESETS_DIR",
                f"Workspace is missing required preset directory 'presets/{sub}'. "
                "Point UNTW_ROOT or --workspace to a full UNTW workspace.",
            )
        tracked_dir = c.assert_no_junction_escape(tracked_cand, presets_root)
        tracked_set = {
            p.name
            for p in tracked_dir.iterdir()
            if p.is_dir() and (p / req_file).is_file() and not c.is_reparse_or_symlink(p)
        }
        if not tracked_set:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "EMPTY_PRESETS_DIR",
                f"Workspace preset directory 'presets/{sub}' contains no valid preset definitions.",
            )
        out: list[dict[str, Any]] = []
        for slug in sorted(tracked_set):
            origin = ("_template" if slug == "_template" else "tracked")
            out.append({"slug": slug, "origin": origin})
        return out

    def _scan_genre() -> list[dict[str, Any]]:
        tracked_cand = presets_root / "genres"
        if not tracked_cand.is_dir():
            raise c.UNTWError(
                c.EXIT_USAGE,
                "MISSING_PRESETS_DIR",
                "Workspace is missing required preset directory 'presets/genres'. "
                "Point UNTW_ROOT or --workspace to a full UNTW workspace.",
            )
        tracked_dir = c.assert_no_junction_escape(tracked_cand, presets_root)
        tracked_set = {
            p.stem
            for p in tracked_dir.glob("*.md")
            if p.is_file() and not c.is_reparse_or_symlink(p)
        }
        if not tracked_set:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "EMPTY_PRESETS_DIR",
                "Workspace preset directory 'presets/genres' contains no valid preset definitions.",
            )
        out: list[dict[str, Any]] = []
        for slug in sorted(tracked_set):
            origin = ("_template" if slug == "_template" else "tracked")
            out.append({"slug": slug, "origin": origin})
        return out

    res: dict[str, Any] = {"status": "OK", "kind": kind_filter}
    if kind_filter in {"all", "source_language"}:
        res["source_languages"] = _scan_lang("source_languages", "hygiene_patterns.json")
    if kind_filter in {"all", "target_language"}:
        res["target_languages"] = _scan_lang("target_languages", "profile.json")
    if kind_filter in {"all", "genre"}:
        res["genres"] = _scan_genre()
    return res


_ADOPTION_GLOSSARY_KEYS = frozenset({
    "glossary", "terms", "term", "entries", "entry", "dictionary", "dict", "tu", "tuv", "termbase",
    "source", "target", "src", "dst", "source_variants", "translation", "translated",
})
_ADOPTION_PRONOUN_STYLE_KEYS = frozenset({
    "pronoun", "pronouns", "addressing", "address_form", "address_forms", "xung_ho", "xưng hô",
    "relationship", "relationships", "speaker", "addressee", "listener", "chapter_range", "style", "voice", "register",
})
_ADOPTION_LORE_CONT_KEYS = frozenset({
    "character", "characters", "cast", "faction", "factions", "lore", "world", "worldbuilding",
    "continuity", "timeline", "arc", "arcs", "location", "locations", "skill", "skills", "realm", "realms", "rules", "errors",
})
_XML_DANGEROUS_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)


def _inspect_structured_adoption(ext: str, text: str | None) -> tuple[str | None, list[str], list[str]]:
    """Stdlib-only, XXE-safe structural sniff for arbitrary .json/.xml adoption inputs -> existing 3 canonical targets."""
    if ext not in {".json", ".xml"} or not text:
        return None, [], []
    if ext == ".xml" and _XML_DANGEROUS_RE.search(text):
        return "xml_unsafe_dtd", [], ["XML_DOCTYPE_OR_ENTITY_REJECTED"]
    if len(text) > 2_000_000:
        return ("xml_needs_review" if ext == ".xml" else "json_needs_review"), [], ["STRUCTURED_FILE_TOO_LARGE_FOR_SNIFF"]
    warnings: list[str] = []
    tokens: set[str] = set()
    has_src_tgt_pair = False

    if ext == ".json":
        try:
            doc = json.loads(text)
        except Exception:
            return "json_needs_review", [], ["MALFORMED_JSON"]
        stack: list[Any] = [doc]
        visited = 0
        while stack and visited < 1500:
            cur = stack.pop()
            visited += 1
            if isinstance(cur, dict):
                lkeys = {str(k).strip().casefold() for k in cur}
                tokens.update(lkeys)
                if ({"source", "target"} <= lkeys) or ({"src", "dst"} <= lkeys) or ({"original", "translated"} <= lkeys) or ({"term", "translation"} <= lkeys):
                    has_src_tgt_pair = True
                for v in list(cur.values())[:64]:
                    if isinstance(v, (dict, list)):
                        stack.append(v)
            elif isinstance(cur, list):
                for item in cur[:64]:
                    if isinstance(item, (dict, list)):
                        stack.append(item)
    else:
        try:
            root = ET.fromstring(text.lstrip("\ufeff"))
        except Exception:
            return "xml_needs_review", [], ["MALFORMED_XML"]
        elem_cnt = 0
        for elem in root.iter():
            elem_cnt += 1
            if elem_cnt > 3000:
                break
            tag = elem.tag.split("}", 1)[-1].strip().casefold()
            tokens.add(tag)
            attr_keys = {k.split("}", 1)[-1].strip().casefold() for k in elem.attrib}
            tokens.update(attr_keys)
            child_tags = {ch.tag.split("}", 1)[-1].strip().casefold() for ch in elem}
            combined_local = attr_keys | child_tags
            if ({"source", "target"} <= combined_local) or ({"src", "dst"} <= combined_local) or ({"original", "translated"} <= combined_local) or ({"term", "translation"} <= combined_local) or (tag == "tu" and "tuv" in child_tags):
                has_src_tgt_pair = True

    targets: list[str] = []
    is_glossary = has_src_tgt_pair or bool(tokens & {"glossary", "terms", "termbase", "dictionary", "tu", "tuv"})
    is_pronoun_style = bool(tokens & _ADOPTION_PRONOUN_STYLE_KEYS)
    is_lore_cont = bool(tokens & _ADOPTION_LORE_CONT_KEYS)
    if is_glossary or bool(tokens & {"character", "characters", "cast", "faction", "factions", "location", "locations", "skill", "skills"}):
        targets.append("MASTER_GLOSSARY.json")
    if is_pronoun_style:
        targets.append("CANON_STYLE.md")
    if is_lore_cont:
        targets.append("DOMAIN_ERRORS_AND_LORE.md")

    if is_glossary and not (is_pronoun_style or is_lore_cont):
        return ("glossary_xml" if ext == ".xml" else "glossary_json"), targets, warnings
    if is_pronoun_style or is_lore_cont:
        return ("continuity_xml" if ext == ".xml" else "continuity_json"), targets, warnings
    if ext == ".xml":
        return "xml_data", targets, warnings
    return None, targets, warnings


def _classify_adoption_hint(path: Path, text_preview: str | None) -> str:
    ext = path.suffix.lower()
    name_l = path.name.lower()
    if ext == ".epub":
        return "epub"
    if ext == ".docx":
        return "docx"
    if ext == ".json":
        if "glossary" in name_l or (text_preview and '"terms"' in text_preview):
            return "glossary_json"
        if any(k in name_l for k in ("char", "pronoun", "xung_ho", "continuity", "lore", "world", "relationship")):
            return "continuity_json"
        return "json_data"
    if ext == ".xml":
        if any(k in name_l for k in ("glossary", "term", "dict", "tbx")):
            return "glossary_xml"
        if any(k in name_l for k in ("char", "pronoun", "xung_ho", "continuity", "lore", "world", "relationship")):
            return "continuity_xml"
        return "xml_data"
    if ext in {".csv", ".tsv"}:
        if "glossary" in name_l or "term" in name_l:
            return "glossary_csv_tsv"
        if "map" in name_l or "chapter" in name_l:
            return "chapter_map_csv"
        return "tabular"
    if ext == ".md":
        if any(k in name_l for k in ("skill", "prompt")):
            return "skill_or_prompt_md"
        if any(k in name_l for k in ("style", "guide", "lore", "bible", "rule", "pronoun")):
            return "style_guide_md"
        return "markdown_text"
    if ext == ".txt":
        if any(k in name_l for k in ("raw", "source", "orig", "goc", "nguyen_tac")):
            return "raw_source_text"
        neg_posted = bool(
            re.search(
                r"(?:^|[^a-z0-9])(unposted|unpublished|not[_\s-]?posted|not[_\s-]?published|non[_\s-]?posted|chua[_\s-]?dang|draft|wip|ban[_\s-]?nhap)(?:$|[^a-z0-9])",
                name_l,
            )
            or "chưa đăng" in name_l
        )
        pos_posted = bool(
            not neg_posted
            and re.search(r"(?:^|[^a-z0-9])(posted|published|da[_\s-]?dang)(?:$|[^a-z0-9])", name_l)
        )
        if neg_posted and re.search(r"(?:^|[^a-z0-9])(da[_\s-]?dang|published_final)(?:$|[^a-z0-9])", name_l):
            return "chapter_text_needs_status_check"
        if neg_posted:
            return "translated_draft_candidate"
        if pos_posted:
            return "posted_chapters_candidate"
        if any(k in name_l for k in ("translated", "reader", "ban_dich")):
            return "translated_draft_candidate"
        return "chapter_text_needs_status_check"
    return "unknown"


def cmd_scan_adoption_inputs(args: Any, workspace: Path) -> dict[str, Any]:
    """Read-only inventory of legacy project files for adoption."""
    raw_paths = list(args.paths or [])
    if not raw_paths:
        raise c.UNTWError(c.EXIT_USAGE, "NO_PATHS", "--paths requires at least one file or directory.")

    files_to_scan: list[Path] = []
    skipped_warnings: list[str] = []
    novels_real = Path(os.path.realpath(workspace / "novels"))
    prune_dir_names = {".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv"}

    for rp in raw_paths:
        p = c.check_input_path(rp, workspace, allow_external=True)
        if not p.exists():
            raise c.UNTWError(c.EXIT_IO, "INPUT_PATH_MISSING", f"Adoption input path not found: {p}")
        if c.is_reparse_or_symlink(p):
            skipped_warnings.append(f"SKIPPED_SYMLINK: {p}")
            continue
        try:
            p.relative_to(novels_real)
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "CROSS_NOVEL_PATH_FORBIDDEN",
                f"scan-adoption-inputs forbids scanning existing workspace novels/ directory: {p}",
            )
        except ValueError:
            pass
        if p.is_file():
            files_to_scan.append(p)
        elif p.is_dir():
            for dirpath, dirnames, filenames in os.walk(p, topdown=True, followlinks=False):
                dp = Path(dirpath)
                kept_dirs: list[str] = []
                for dname in sorted(dirnames):
                    sub_d = dp / dname
                    if dname in prune_dir_names:
                        continue
                    if c.is_reparse_or_symlink(sub_d):
                        skipped_warnings.append(f"SKIPPED_SYMLINK: {sub_d}")
                        continue
                    if Path(os.path.realpath(sub_d)) == novels_real:
                        skipped_warnings.append(f"SKIPPED_WORKSPACE_NOVELS: {sub_d}")
                        continue
                    kept_dirs.append(dname)
                dirnames[:] = kept_dirs
                for fname in sorted(filenames):
                    fp = dp / fname
                    if c.is_reparse_or_symlink(fp):
                        skipped_warnings.append(f"SKIPPED_SYMLINK: {fp}")
                        continue
                    if fp.is_file():
                        files_to_scan.append(c.check_input_path(fp, workspace, allow_external=True))

    inventory: list[dict[str, Any]] = []
    manifest_rows: list[list[Any]] = []
    for fp in sorted(set(files_to_scan)):
        raw = c.read_bytes_strict(fp)
        sha = c.sha256_bytes(raw)
        ext = fp.suffix.lower()
        warnings: list[str] = []
        det_enc: str | None = None
        line_count: int | None = None
        preview: str | None = None
        full_txt: str | None = None
        if len(raw) == 0:
            warnings.append("EMPTY_FILE")
        if ext not in {".epub", ".docx", ".zip", ".pdf", ".png", ".jpg"}:
            try:
                txt, det_enc, _bom = _decode_with_fallbacks(raw, ["utf-8-sig", "utf-8", "gb18030", "cp932", "cp949", "cp1252", "latin-1"])
                if det_enc not in {"utf-8", "utf-8-sig"}:
                    warnings.append(f"NON_UTF8_ENCODING:{det_enc}")
                line_count = len(txt.splitlines())
                preview = txt[:500]
                full_txt = txt
                pua_cnt, pua_ratio = _pua_stats(txt)
                if pua_cnt > 0:
                    warnings.append(f"PUA_CHARS_DETECTED:{pua_cnt} ({pua_ratio:.2%})")
            except c.UNTWError:
                warnings.append("BINARY_OR_UNDECODABLE")
        hint = _classify_adoption_hint(fp, preview)
        mapping_targets: list[str] = []
        if ext in {".json", ".xml"} and full_txt is not None:
            s_hint, s_targets, s_warns = _inspect_structured_adoption(ext, full_txt)
            warnings.extend(s_warns)
            mapping_targets = s_targets
            if s_hint is not None:
                if s_hint in {"xml_unsafe_dtd", "xml_needs_review", "json_needs_review"} or hint in {"json_data", "xml_data", "unknown"}:
                    hint = s_hint
                elif s_hint in {"glossary_json", "glossary_xml"} and hint in {"continuity_json", "continuity_xml"}:
                    hint = s_hint
        try:
            disp = _rel_posix(fp, workspace)
        except ValueError:
            disp = fp.as_posix()
        rec_item: dict[str, Any] = {
            "path": disp,
            "bytes": len(raw),
            "sha256": sha,
            "detected_encoding": det_enc,
            "line_count": line_count,
            "kind_hint": hint,
            "warnings": warnings,
        }
        if mapping_targets:
            rec_item["mapping_targets"] = mapping_targets
        inventory.append(rec_item)
        manifest_rows.append([disp, sha, len(raw)])

    manifest_rows.sort(key=lambda x: x[0])
    input_manifest_sha = c.sha256_bytes(json.dumps(manifest_rows, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    return {
        "status": "OK",
        "file_count": len(inventory),
        "input_manifest_sha256": input_manifest_sha,
        "skipped_warnings": skipped_warnings,
        "adoption_policy_note": (
            "Confirm explicitly with the user which existing translated files/chapters are actually published "
            "(ADOPTED_EXTERNAL_POSTED, locked) vs already translated but NOT yet posted (unposted draft, editable). "
            "Never mark all prior translations as ADOPTED_EXTERNAL_POSTED by default."
        ),
        "files": inventory,
    }


# ---------------------------------------------------------------------------
# Subcommand: probe-source & convert-source v2 (Dirty EPUB/DOCX + Preview Cap + Ruby)
# ---------------------------------------------------------------------------

def _detect_source_bom_untw(raw_bytes: bytes) -> bytes:
    for bom in (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff", b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff"):
        if raw_bytes.startswith(bom):
            return bom
    return b""


def _assert_split_output_safe_untw(target: Path, workspace: Path, source_path: Path) -> None:
    c.assert_no_junction_escape(target, workspace)
    try:
        rel_parts = [p.upper() for p in target.resolve(strict=False).relative_to(workspace.resolve()).parts]
    except ValueError as exc:
        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Output escapes workspace: {target}") from exc
    for idx in range(len(rel_parts) - 1):
        if rel_parts[idx] == "SOURCE" and rel_parts[idx + 1] in {"ORIGINAL", "WITNESSES"}:
            raise c.UNTWError(c.EXIT_CONFLICT, "FORBIDDEN_OUTPUT_PATH", f"split-source cannot write inside SOURCE/ORIGINAL or SOURCE/WITNESSES: {target}")
    if target.exists() and source_path.exists():
        try:
            if os.path.samefile(target, source_path):
                raise c.UNTWError(c.EXIT_CONFLICT, "INPLACE_OVERWRITE_FORBIDDEN", "split-source cannot overwrite --source in place.")
        except OSError:
            pass


def cmd_split_source(args: Any, workspace: Path) -> dict[str, Any]:
    """Offline deterministic source splitter reusing ChapterSpan (0 batches opened, 0 authority writes)."""
    src_path = c.check_input_path(args.source, workspace, novel_id=getattr(args, "novel", None), allow_external=True)
    raw = c.read_bytes_strict(src_path)
    if not raw:
        raise c.UNTWError(c.EXIT_IO, "EMPTY_SOURCE_FILE", f"Source file is empty: {src_path}")
    source_sha = c.sha256_bytes(raw)
    source_bom = _detect_source_bom_untw(raw)

    range_expr = getattr(args, "range", None)
    out_file_arg = getattr(args, "out", None)
    out_dir_arg = getattr(args, "out_dir", None)
    check_only = bool(getattr(args, "check_only", False))

    if range_expr and out_dir_arg:
        raise c.UNTWError(c.EXIT_USAGE, "MODE_CONFLICT", "Cannot combine --range with --out-dir; use --range with --out or --out-dir alone.")
    if out_file_arg and out_dir_arg:
        raise c.UNTWError(c.EXIT_USAGE, "MODE_CONFLICT", "Cannot specify both --out and --out-dir.")
    if range_expr and not out_file_arg and not check_only:
        raise c.UNTWError(c.EXIT_USAGE, "MISSING_REQUIRED_OUT", "--range requires --out <file> (unless --check-only).")
    if not range_expr and not out_dir_arg:
        raise c.UNTWError(c.EXIT_USAGE, "MISSING_OUTPUT_TARGET", "Specify either --range <expr> --out <file> or --out-dir <dir>.")

    chapters_per_part = int(getattr(args, "chapters_per_part", 100) or 100)
    max_part_mb = float(getattr(args, "max_part_mb", 8.0) or 8.0)
    if chapters_per_part < 1:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_CHAPTERS_PER_PART", "--chapters-per-part must be >= 1")
    if max_part_mb <= 0:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_MAX_PART_MB", "--max-part-mb must be > 0")
    max_part_bytes = max(1, int(round(max_part_mb * 1024 * 1024)))

    guards: list[dict[str, str]] = []
    if getattr(args, "novel", None):
        nd = c.get_novel_dir(workspace, args.novel)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        eff = profile["effective_config"]
        fallbacks = list(eff["encoding_fallbacks"])
        heading_regex = profile["chapter_heading_regex"]
        guards = list(profile.get("false_heading_guards", []))
        dialogue_openers = c.get_dialogue_openers(profile)
    else:
        src_lang = getattr(args, "source_lang", None) or "zh"
        eff, heading_regex = build_effective_config(
            workspace,
            source_lang=src_lang,
            target_lang="en",
            primary_genre="generic_prose",
            secondary_mixins=[],
            source_override_encoding=getattr(args, "source_encoding", None),
        )
        fallbacks = list(eff["encoding_fallbacks"])
        dialogue_openers = tuple(eff["hygiene_patterns"].get("dialogue_quote_openers", ["“", "「", "『", '"']))

    if source_bom in {b"\xff\xfe", b"\xfe\xff"} and not getattr(args, "source_encoding", None):
        det_enc = "utf-16-le" if source_bom == b"\xff\xfe" else "utf-16-be"
        text = raw.decode(det_enc, errors="strict")
        if "\ufffd" in text:
            raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", "Replacement character U+FFFD found in UTF-16 source text")
    else:
        _text, det_enc, _had_bom = _decode_with_fallbacks(raw, fallbacks, getattr(args, "source_encoding", None))

    spans = c.parse_chapters_from_bytes(
        raw,
        heading_regex,
        false_heading_guards=guards,
        dialogue_openers=dialogue_openers,
        encoding=det_enc,
    )
    if not spans:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NO_CHAPTERS_FOUND", f"No chapters matched heading regex in {src_path.name}")

    encoded_chapters: list[tuple[int, c.ChapterSpan, bytes]] = []
    for ord_idx, sp in enumerate(spans, start=1):
        ch_b = sp.raw_bytes[len(source_bom):] if (source_bom and sp.raw_bytes.startswith(source_bom)) else sp.raw_bytes
        encoded_chapters.append((ord_idx, sp, ch_b))

    # Keep the prologue in the first part, outside the numbered range selector.
    offset = len(raw) - sum(len(item[2]) for item in encoded_chapters)
    if offset < len(source_bom):
        raise c.UNTWError(c.EXIT_CONFLICT, "SOURCE_BYTE_DRIFT", "Chapter bytes exceed the source.")
    preamble = raw[len(source_bom):offset]
    for _, _, piece in encoded_chapters:
        if not raw.startswith(piece, offset):
            raise c.UNTWError(c.EXIT_CONFLICT, "SOURCE_BYTE_DRIFT", "Cannot split the source losslessly.")
        offset += len(piece)
    if preamble and not range_expr:
        n, heading, body = encoded_chapters[0]
        encoded_chapters[0] = (n, heading, preamble + body)
    if range_expr:
        r_start, r_end = c.parse_range_expr(range_expr)
        canonical_range = f"C{r_start}_{r_end}"
        selected = [(ord_idx, sp, ch_b) for ord_idx, sp, ch_b in encoded_chapters if r_start <= sp.chapter_num <= r_end]
        seen_nums: dict[int, int] = {}
        dups: list[int] = []
        for _, sp, _ in selected:
            seen_nums[sp.chapter_num] = seen_nums.get(sp.chapter_num, 0) + 1
            if seen_nums[sp.chapter_num] == 2:
                dups.append(sp.chapter_num)
        if dups:
            raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_CHAPTER_HEADING", f"Duplicate chapter heading(s) in range {canonical_range}: {sorted(dups)}", {"duplicate_chapters": sorted(dups)})
        present_nums = set(seen_nums.keys())
        missing = [ch for ch in range(r_start, r_end + 1) if ch not in present_nums]
        if missing:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "MISSING_CHAPTERS_IN_RANGE",
                f"Source is missing {len(missing)} chapter(s) in range {canonical_range}: {missing[:10]}{'...' if len(missing) > 10 else ''}",
                {"missing_chapters": missing, "canonical_range": canonical_range},
            )
        out_bytes = source_bom + b"".join(ch_b for _, _, ch_b in selected)
        if getattr(args,"novel",None) and "trailing_eol" in profile:
            eol = b"\r\n" if b"\r\n" in out_bytes else b"\n"
            out_bytes = out_bytes.rstrip(b"\r\n") + (eol if profile["trailing_eol"] else b"")
        out_sha = c.sha256_bytes(out_bytes)
        out_path_str: str | None = None
        if not check_only:
            out_p = Path(out_file_arg)
            if not out_p.is_absolute():
                out_p = workspace / out_p
            _assert_split_output_safe_untw(out_p, workspace, src_path)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            c.atomic_write_bytes(out_p, out_bytes, allowed_root=workspace)
            if c.sha256_file(out_p) != out_sha:
                raise c.UNTWError(c.EXIT_IO, "READBACK_SHA_MISMATCH", f"Readback SHA mismatch for {out_p}")
            out_path_str = str(out_p)
        return {
            "status": "DRY_RUN" if check_only else "OK",
            "mode": "exact_range",
            "excluded_preamble_bytes": len(preamble),
            "excluded_chapters": len(encoded_chapters) - len(selected),
            "excluded_bytes": len(raw) - len(out_bytes),
            "canonical_range": canonical_range,
            "source_sha256": source_sha,
            "detected_encoding": det_enc,
            "has_bom": bool(source_bom),
            "chapter_count": len(selected),
            "ordinal_start": selected[0][0],
            "ordinal_end": selected[-1][0],
            "chapter_start": selected[0][1].chapter_num,
            "chapter_end": selected[-1][1].chapter_num,
            "bytes": len(out_bytes),
            "sha256": out_sha,
            "out_path": out_path_str,
        }

    out_dir = Path(out_dir_arg)
    if not out_dir.is_absolute():
        out_dir = workspace / out_dir
    _assert_split_output_safe_untw(out_dir, workspace, src_path)
    manifest_path = out_dir / "source_parts_manifest.json"
    _SPLIT_PART_RE = re.compile(r"^part_[0-9]{3}_O[0-9]{4}_[0-9]{4}_C[0-9]{4}_[0-9]{4}\.txt$")

    buckets: list[list[tuple[int, c.ChapterSpan, bytes]]] = []
    cur_bucket: list[tuple[int, c.ChapterSpan, bytes]] = []
    cur_bytes = len(source_bom)
    for item in encoded_chapters:
        ch_len = len(item[2])
        if cur_bucket and (len(cur_bucket) >= chapters_per_part or cur_bytes + ch_len > max_part_bytes):
            buckets.append(cur_bucket)
            cur_bucket = []
            cur_bytes = len(source_bom)
        cur_bucket.append(item)
        cur_bytes += ch_len
    if cur_bucket:
        buckets.append(cur_bucket)

    planned_parts: list[tuple[int, str, bytes, str, int, int, int, int, int]] = []
    for p_idx, bucket in enumerate(buckets, start=1):
        ord_s, ord_e = bucket[0][0], bucket[-1][0]
        ch_s, ch_e = bucket[0][1].chapter_num, bucket[-1][1].chapter_num
        fname = f"part_{p_idx:03d}_O{ord_s:04d}_{ord_e:04d}_C{ch_s:04d}_{ch_e:04d}.txt"
        p_bytes = source_bom + b"".join(x[2] for x in bucket)
        p_sha = c.sha256_bytes(p_bytes)
        planned_parts.append((p_idx, fname, p_bytes, p_sha, ord_s, ord_e, ch_s, ch_e, len(bucket)))

    def _check_freshness() -> tuple[str, dict[str, Any] | None]:
        if not manifest_path.is_file():
            return "MISSING", None
        try:
            mdoc = vs.strict_json_loads(c.read_utf8_strict(manifest_path))
        except Exception:
            return "STALE", None
        if (
            not isinstance(mdoc, dict)
            or mdoc.get("source_sha256") != source_sha
            or mdoc.get("chapters_per_part") != chapters_per_part
            or mdoc.get("max_part_bytes") != max_part_bytes
            or mdoc.get("total_chapters") != len(encoded_chapters)
            or mdoc.get("parts_count") != len(planned_parts)
            or not isinstance(mdoc.get("parts"), list)
            or len(mdoc["parts"]) != len(planned_parts)
        ):
            return "STALE", mdoc if isinstance(mdoc, dict) else None
        out_real = out_dir.resolve()
        for pinfo, (exp_idx, exp_fn, exp_bytes, exp_sha, ord_s, ord_e, ch_s, ch_e, ch_cnt) in zip(mdoc["parts"], planned_parts):
            if (
                not isinstance(pinfo, dict)
                or pinfo.get("part_index") != exp_idx
                or pinfo.get("filename") != exp_fn
                or pinfo.get("sha256") != exp_sha
                or pinfo.get("bytes") != len(exp_bytes)
                or pinfo.get("ordinal_start") != ord_s
                or pinfo.get("ordinal_end") != ord_e
                or pinfo.get("chapter_start") != ch_s
                or pinfo.get("chapter_end") != ch_e
                or pinfo.get("chapter_count") != ch_cnt
            ):
                return "STALE", mdoc
            pp = out_dir / exp_fn
            if not pp.is_file() or pp.is_symlink():
                return "STALE", mdoc
            try:
                c.assert_no_junction_escape(pp, out_real)
            except Exception:
                return "STALE", mdoc
            if c.sha256_file(pp) != exp_sha:
                return "STALE", mdoc
        return "FRESH", mdoc

    freshness, existing_manifest = _check_freshness()
    existing_parts_list = (
        existing_manifest["parts"]
        if isinstance(existing_manifest, dict) and isinstance(existing_manifest.get("parts"), list)
        else []
    )
    if check_only:
        return {
            "status": freshness,
            "mode": "parts",
            "freshness": freshness,
            "source_sha256": source_sha,
            "detected_encoding": det_enc,
            "has_bom": bool(source_bom),
            "total_chapters": len(encoded_chapters),
            "chapters_per_part": chapters_per_part,
            "max_part_bytes": max_part_bytes,
            "out_dir": str(out_dir),
            "manifest_exists": manifest_path.is_file(),
            "existing_parts_count": len(existing_parts_list),
        }
    if freshness == "FRESH" and existing_manifest is not None:
        return {
            "status": "NOOP",
            "mode": "parts",
            "freshness": "FRESH",
            "source_sha256": source_sha,
            "detected_encoding": det_enc,
            "has_bom": bool(source_bom),
            "total_chapters": len(encoded_chapters),
            "parts_count": len(existing_manifest["parts"]),
            "out_dir": str(out_dir),
            "manifest_path": str(manifest_path),
            "parts": existing_manifest["parts"],
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_real = out_dir.resolve()
    new_parts: list[dict[str, Any]] = []
    written_filenames: set[str] = set()
    for p_idx, fname, p_bytes, p_sha, ord_s, ord_e, ch_s, ch_e, ch_cnt in planned_parts:
        p_target = out_dir / fname
        _assert_split_output_safe_untw(p_target, workspace, src_path)
        c.atomic_write_bytes(p_target, p_bytes, allowed_root=workspace)
        if c.sha256_file(p_target) != p_sha:
            raise c.UNTWError(c.EXIT_IO, "READBACK_SHA_MISMATCH", f"Readback SHA mismatch for {p_target}")
        written_filenames.add(fname)
        new_parts.append(
            {
                "part_index": p_idx,
                "filename": fname,
                "sha256": p_sha,
                "bytes": len(p_bytes),
                "chapter_count": ch_cnt,
                "ordinal_start": ord_s,
                "ordinal_end": ord_e,
                "chapter_start": ch_s,
                "chapter_end": ch_e,
                "oversized_single_chapter": ch_cnt == 1 and len(p_bytes) > max_part_bytes,
            }
        )

    for old_p in existing_parts_list:
        if not isinstance(old_p, dict):
            continue
        old_fn = old_p.get("filename")
        old_sha = old_p.get("sha256")
        if (
            isinstance(old_fn, str)
            and isinstance(old_sha, str)
            and old_fn not in written_filenames
            and _SPLIT_PART_RE.fullmatch(old_fn)
        ):
            old_path = out_dir / old_fn
            if old_path.is_file() and not old_path.is_symlink():
                try:
                    c.assert_no_junction_escape(old_path, out_real)
                    if not os.path.samefile(old_path, src_path) and c.sha256_file(old_path) == old_sha:
                        old_path.unlink()
                except Exception:
                    pass

    manifest_doc = {
        "schema_version": 1,
        "source_filename": src_path.name,
        "source_sha256": source_sha,
        "source_bytes": len(raw),
        "detected_encoding": det_enc,
        "has_bom": bool(source_bom),
        "chapters_per_part": chapters_per_part,
        "max_part_bytes": max_part_bytes,
        "total_chapters": len(encoded_chapters),
        "parts_count": len(new_parts),
        "parts": new_parts,
    }
    c.atomic_write_json(manifest_path, manifest_doc, allowed_root=workspace)
    return {
        "status": "OK",
        "mode": "parts",
        "freshness": "REGENERATED" if freshness == "STALE" else "CREATED",
        "source_sha256": source_sha,
        "detected_encoding": det_enc,
        "has_bom": bool(source_bom),
        "total_chapters": len(encoded_chapters),
        "parts_count": len(new_parts),
        "out_dir": str(out_dir),
        "manifest_path": str(manifest_path),
        "parts": new_parts,
    }


def _check_profile_format(decoded_text: str, profile: dict[str, Any]) -> list[str]:
    """Validate EOL, trailing_eol, and blank_line_policy on exact decoded text."""
    issues: list[str] = []
    expected_eol = profile.get("source_eol", "LF")
    if expected_eol == "LF":
        if "\r" in decoded_text:
            issues.append("PROFILE_EOL_MISMATCH:expected_LF_found_CR")
    elif expected_eol == "CRLF":
        # Check every \n is preceded by \r and no lone \r
        if re.search(r"(?<!\r)\n", decoded_text) or re.search(r"\r(?!\n)", decoded_text):
            issues.append("PROFILE_EOL_MISMATCH:expected_CRLF_found_non_CRLF")

    expected_trailing = bool(profile.get("trailing_eol", True))
    end_seq = "\r\n" if expected_eol == "CRLF" else "\n"
    if expected_trailing:
        if decoded_text and not decoded_text.endswith(end_seq):
            issues.append("PROFILE_MISSING_TRAILING_EOL")
    elif decoded_text.endswith(("\n", "\r")):
        issues.append("PROFILE_UNEXPECTED_TRAILING_EOL")

    sep = "\r\n" if expected_eol == "CRLF" else "\n"
    raw_lines = decoded_text.split(sep)
    if decoded_text.endswith(sep):
        raw_lines = raw_lines[:-1]

    policy = profile.get("blank_line_policy", "single_blank_between_paragraphs")
    if policy in ("zero_blank_lines", "compact"):
        blank_indices = [i + 1 for i, ln in enumerate(raw_lines) if not ln.strip()]
        if blank_indices:
            issues.append(f"PROFILE_BLANK_LINES_FORBIDDEN:first_at_line_{blank_indices[0]}")
    elif policy == "single_blank_between_paragraphs":
        # Check no consecutive double blank lines and no consecutive non-empty lines missing a blank separator
        for i in range(len(raw_lines) - 1):
            if not raw_lines[i].strip() and not raw_lines[i + 1].strip():
                issues.append(f"PROFILE_DOUBLE_BLANK_LINE:line_{i + 1}")
                break
        for i in range(len(raw_lines) - 1):
            if raw_lines[i].strip() and raw_lines[i + 1].strip():
                issues.append(f"PROFILE_MISSING_BLANK_LINE:line_{i + 2}")
                break
    return issues


def _paragraph_spacing(lines: list[str]) -> str:
    # Ignore sparse breaks at chapter boundaries when inferring paragraph spacing.
    blanks = sum(1 for line in lines if not line.strip())
    paragraphs = len(lines) - blanks
    return "single_blank_between_paragraphs" if blanks and 2 * blanks >= max(1, paragraphs - 1) else "compact"


def cmd_probe_source(args: Any, workspace: Path) -> dict[str, Any]:
    src_path = c.check_input_path(args.source, workspace, novel_id=getattr(args, "novel", None), allow_external=True)
    raw = c.read_bytes_strict(src_path)
    raw_sha = c.sha256_bytes(raw)

    guards: list[dict[str, str]] = []
    profile: dict[str, Any] | None = None
    if args.novel:
        nd = c.get_novel_dir(workspace, args.novel)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        eff = profile["effective_config"]
        fallbacks = list(eff["encoding_fallbacks"])
        heading_regex = profile["chapter_heading_regex"]
        guards = list(profile.get("false_heading_guards", []))
        dialogue_openers = c.get_dialogue_openers(profile)
    else:
        src_lang = args.source_lang or "zh"
        eff, heading_regex = build_effective_config(
            workspace,
            source_lang=src_lang,
            target_lang="en",
            primary_genre="generic_prose",
            secondary_mixins=[],
            source_override_encoding=args.source_encoding,
        )
        fallbacks = list(eff["encoding_fallbacks"])
        dialogue_openers = tuple(eff["hygiene_patterns"].get("dialogue_quote_openers", ["“", "「", "『", '"']))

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
    requested = c.parse_chapter_selection(args.chapters) if getattr(args,"chapters",None) else []
    wanted = set(requested)
    found = set(ch_nums)
    dup_nums = sorted({n for n, cnt in Counter(ch_nums).items() if cnt > 1})
    unique_nums = sorted(set(ch_nums))
    collisions = []
    if dup_nums:
        explicit = [c.extract_chapter_number(span.heading_line, -1) for span in spans]
        for i in range(1,len(spans)-1):
            if (explicit[i] == -1 and explicit[i-1]>=0 and
                    explicit[i-1]+1 == ch_nums[i] == explicit[i+1]):
                collisions.append(dict(line=spans[i].start_line, chapter=ch_nums[i],
                                       heading=spans[i].heading_line[:120],
                                       next_line=spans[i+1].start_line))

    delivery_state = "NEW"
    if args.known_sha:
        delivery_state = "DELIVER_ONLY" if args.known_sha.lower() == raw_sha else "RESUME"

    sample_indices: list[int] = []
    if unique_nums:
        sample_indices = sorted({unique_nums[0], unique_nums[len(unique_nums) // 2], unique_nums[-1]})

    src_lang_pr = str(getattr(args, "source_lang", None) or (profile.get("source_language") if isinstance(profile, dict) else None) or "zh")
    vol_stats_pr = _compute_source_volume_stats(spans, raw, source_lang=src_lang_pr,full=getattr(args,"full",False))
    result = {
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
        "chapter_ids": ch_nums,
        "missing": sorted(wanted - found),
        "outside_selection": sorted(found - wanted) if wanted else [],
        "selection_in_order": [k for k in ch_nums if k in wanted] == requested if wanted else None,
        "empty_body": [part.chapter_num for part in spans if not part.body_text.strip()],
        "chapter_range": [unique_nums[0], unique_nums[-1]] if unique_nums else [],
        "duplicate_chapter_numbers": dup_nums,
        "unnumbered_heading_collisions": collisions,
        "chapter_char_stats": vol_stats_pr["chapter_char_stats"],
        "volume_stats": vol_stats_pr,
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
    result["trailing_eol"] = text.endswith(("\n","\r"))
    result["blank_line_policy"] = _paragraph_spacing(text.splitlines())
    lines = text.splitlines()
    if profile:
        result["format_issues"] = _check_profile_format(text,profile)
    boundary = re.compile(r"^\s*(?:(?:book|volume|vol\.?|part)\s+[0-9ivxlcdm]+(?:\s|[:.])|第.{1,12}[卷部篇]|[卷部]\s*\d+)", re.I)
    marks = [i for i,line in enumerate(lines) if boundary.match(line)]
    marks.extend(b.start_line-1 for a,b in zip(spans,spans[1:]) if b.chapter_num != a.chapter_num+1)
    result["boundary_lines"] = sorted({i+1 for i in marks})
    full = getattr(args,"full",False)
    transitions = []
    prev_style = None
    for sp in spans:
        sp_lines = sp.normalized_text.splitlines()[1:]
        if len([x for x in sp_lines if x.strip()]) < 2:
            continue
        style = _paragraph_spacing(sp_lines)
        if prev_style is not None and style != prev_style:
            transitions.append({"chapter": sp.chapter_num, "line": sp.start_line, "from": prev_style, "to": style})
        prev_style = style
    result["format_transitions"] = transitions if full else transitions[:5]
    result["sample_coords"] = _sample_coords(spans,transitions)
    result["boundary_samples"] = [dict(line=n, before=lines[max(0,n-6):n-1], after=lines[n-1:n+3])
                                  for n in (result["boundary_lines"] if full else result["boundary_lines"][:5])]
    if not full:
        result["total_headings_count"]=len(ch_nums)
        result["unique_chapter_count"]=len(set(ch_nums))
        result["reset_positions"]=[k+2 for k,(a,b) in enumerate(zip(ch_nums,ch_nums[1:])) if b<a]
        for k,v in list(result.items()):
            if isinstance(v,list) and len(v)>100:
                result[k]=dict(count=len(v),first=v[:5],last=v[-5:])
    return result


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
        if t in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "li"}:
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
        if t in {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "li"}:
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


def _normalize_inline_ruby(text: str, ruby_policy: str, *, aozora: bool = True) -> tuple[str, list[str]]:
    warnings: list[str] = []

    def _repl_xml(m: re.Match[str]) -> str:
        return _render_ruby(m.group(1), m.group(2), ruby_policy, warnings)

    def _repl_aozora(m: re.Match[str]) -> str:
        return _render_ruby(m.group(1), m.group(2), ruby_policy, warnings)

    out = re.sub(r"<ruby>\s*(?:<rb>)?(.*?)(?:</rb>)?\s*(?:<rp>.*?</rp>)?\s*<rt>(.*?)</rt>\s*(?:<rp>.*?</rp>)?\s*</ruby>", _repl_xml, text)
    if aozora:
        # A vertical column separator can precede a book title. Leave ambiguous text intact.
        out = re.sub(r"[|｜]((?=[一-鿿ぁ-ゖァ-ヺ々])[^|｜\s《》。、！？]{1,40})《([^《》\r\n]+)》(?!》)", _repl_aozora, out)
    return out, warnings


def _decode_epub_xhtml_strict(raw: bytes, fallbacks: list[str], forced_encoding: str | None = None) -> str:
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
    preview_limit: int = 5,
    fallbacks: list[str] | None = None,
    forced_encoding: str | None = None,
) -> dict[str, Any]:
    entries = c.safe_zip_read(epub_path)
    lower_lookup = {k.lower(): k for k in entries}
    enc_fallbacks = list(fallbacks or ["utf-8-sig", "utf-8", "cp1252"])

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
    preview_truncated = False
    cap = max(1, int(preview_limit))

    for k in ordered_html_keys:
        if preview_scope and len(kept_docs) >= cap:
            preview_truncated = True
            break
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
        "preview_truncated": preview_truncated,
        "preview_limit": cap if preview_scope else None,
        "ruby_warnings": ruby_warnings,
        "stripped_tategaki": stripped_tategaki,
    }


def cmd_convert_source(args: Any, workspace: Path) -> dict[str, Any]:
    in_path = c.check_input_path(args.input, workspace, allow_external=True)
    out_path = c.check_input_path(args.out, workspace, allowed_root=workspace)
    if os.path.normcase(os.path.realpath(in_path)) == os.path.normcase(os.path.realpath(out_path)):
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "INPLACE_OVERWRITE_FORBIDDEN",
            "convert-source --out cannot overwrite --input in place.",
        )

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
    preview_limit = max(1, int(getattr(args, "preview_limit", 5) or 5))
    meta: dict[str, Any] = {"format": fmt, "xhtml_roundtrip_note": "XHTML structural round-trip deferred to v1.2+"}

    if fmt == "epub":
        fallbacks = DEFAULT_FALLBACKS_BY_LANG.get((args.source_lang or "en").split("-", 1)[0].lower(), ["utf-8-sig", "utf-8", "cp1252"])
        res = _extract_epub_entries(
            in_path,
            ruby_policy,
            args.preview_scope,
            preview_limit=preview_limit,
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
        preview_truncated = False
        if args.preview_scope and paras:
            # Filter leading non-body frontmatter and cap to preview_limit chapters (or 150 paragraphs max)
            filtered = [p for p in paras if not NON_BODY_TITLE_RE.search(p)]
            heading_rx = re.compile(c.UNIVERSAL_TARGET_HEADING_REGEX, re.IGNORECASE)
            kept_paras: list[str] = []
            chapters_seen = 0
            for idx_p, para in enumerate(filtered):
                if heading_rx.match(para):
                    chapters_seen += 1
                    if chapters_seen > preview_limit:
                        preview_truncated = True
                        break
                elif chapters_seen == 0 and idx_p >= 150:
                    preview_truncated = True
                    break
                kept_paras.append(para)
            paras = kept_paras
        meta["preview_truncated"] = preview_truncated
        meta["preview_limit"] = preview_limit if args.preview_scope else None
        text = "\n\n".join(paras) + ("\n" if paras else "")
    else:
        raw = c.read_bytes_strict(in_path)
        fallbacks = DEFAULT_FALLBACKS_BY_LANG.get((args.source_lang or "zh").split("-", 1)[0].lower(), ["utf-8-sig", "utf-8"])
        decoded, det_enc, _bom = _decode_with_fallbacks(raw, fallbacks, args.source_encoding)
        text = decoded.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
        japanese = (args.source_lang or "").split("-", 1)[0].lower() == "ja"
        text, rw = _normalize_inline_ruby(text, ruby_policy, aozora=japanese)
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
# Subcommand: clean-source (2-Phase Core Hygiene Engine + Edition-Scoped Posted Set + Positional Guard)
# ---------------------------------------------------------------------------

def _source_layout(text,profile):
    # Input spans are LF-normalized. Do not invent a paragraph at chapter joins.
    if profile.get("trailing_eol",True):
        if text and not text.endswith("\n"):
            text += "\n"
    else:
        text = text.rstrip("\n")
    return text.replace("\n","\r\n") if profile.get("source_eol") == "CRLF" else text


def _standalone_out(path, workspace):
    raw = Path(path).absolute()
    target = c.check_input_path(path, workspace, allow_external=True)
    reserved = {"novels","user_config","workflow","core","tools","presets","schemas","docs","tests","shared",
                ".git",".github",".claude",".agents",".opencode",".cursor",".codex",".idea",".vscode","_gemini_tasks"}
    for part in (raw, *raw.parents):
        if (part.name.endswith((" ", ".")) or (part.name.startswith(".") and part.name.casefold() in reserved)
                or part.is_symlink() or (part.exists() and getattr(part.lstat(), "st_file_attributes", 0) & 1024)):
            raise c.UNTWError(c.EXIT_CONFLICT, "UNSAFE_OUTPUT", str(part))
    root = workspace.resolve()
    if target.exists() or (target.is_relative_to(root) and
                           target.relative_to(root).parts[0].casefold() in reserved):
        raise c.UNTWError(c.EXIT_CONFLICT, "CLEAN_OUT_PROTECTED", str(target))
    return target


def _source_lines(sp):
    # Match the chapter parser's CR/LF line numbers even inside Unicode prose.
    return [line.rstrip("\r\n") for line in io.StringIO(sp.normalized_text, newline="")]


def _hygiene_removals(spans, profile):
    hygiene = profile["effective_config"]["hygiene_patterns"]
    dialogue_openers = c.get_dialogue_openers(profile)
    noise_res = [re.compile(p) for p in hygiene.get("noise_line_patterns", [])]

    policy = profile.get("author_note_policy") or {}
    patterns = policy.get("separator_patterns") or hygiene.get("author_note_patterns", [])
    keep_notes = [re.compile(p) for p in patterns if p.strip()] if policy.get("preserve_in_full_reader") else []

    line_chapter_freq: Counter[str] = Counter()
    if len(spans) >= 4:
        for sp in spans:
            sp_body = _source_lines(sp)[1:]
            sp_nonempty = [idx for idx, ln in enumerate(sp_body) if ln.strip()]
            sp_boundary = set(sp_nonempty[:3]) | set(sp_nonempty[-5:])
            unique_lines = {
                sp_body[idx].strip()
                for idx in sp_boundary
                if 4 <= len(sp_body[idx].strip()) <= 80
            }
            for ln in unique_lines:
                line_chapter_freq[ln] += 1
    watermark_lines = {ln for ln, cnt in line_chapter_freq.items() if len(spans) >= 4 and (cnt / len(spans)) >= 0.6}

    def noise(s, zone):
        return c.is_hygiene_candidate_line(s, dialogue_openers, position_zone=zone) and any(p.search(s) for p in noise_res)

    drops = {}
    for sp in spans:
        body = _source_lines(sp)[1:]
        indices = [i for i, ln in enumerate(body) if ln.strip()]
        boundary = set(indices[:3] + indices[-5:])
        for i in indices:
            text = body[i].strip()
            zone = "boundary" if i in boundary else "interior"
            if any(p.search(text) for p in keep_notes):
                if not re.fullmatch(r"[（(]?本章完[）)]?", text) or any(
                    other.strip() and (any(p.search(other.strip()) for p in keep_notes)
                                       or not noise(other.strip(), "boundary")) for other in body[i+1:]
                ):
                    continue
            if noise(text, zone):
                reason = "noise_pattern"
            elif zone == "boundary" and text in watermark_lines and c.is_hygiene_candidate_line(text, dialogue_openers, position_zone=zone):
                reason = "watermark"
            else:
                continue
            line = sp.start_line + i + 1
            drops[line] = dict(chapter=sp.chapter_num, line=line, reason=reason, zone=zone, text=text)
    return drops


def cmd_clean_source(args: Any, workspace: Path) -> dict[str, Any]:
    standalone = args.novel is None
    custom = getattr(args, "heading_regex", None)
    language = getattr(args, "source_lang", None)
    if standalone:
        if getattr(args, "edition", None) is not None or getattr(args, "allow_above_posted_only", False):
            raise c.UNTWError(c.EXIT_USAGE, "NOVEL_REQUIRED", "Edition and posted-chapter filters require --novel.")
        novel_id = edition_id = None
        if not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]+)*",language or ""):
            raise c.UNTWError(c.EXIT_USAGE, "SOURCE_LANG_REQUIRED", "Specify --source-lang from a bundled source preset.")
        root = workspace/"presets"/"source_languages"
        preset = root/language/"hygiene_patterns.json"
        if not preset.is_file():
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SOURCE_LANG", language)
        hygiene, _ = _load_preset_json_validated(preset,"PRESET_SOURCE_LANGUAGE",root)
        eff = dict(hygiene_patterns=hygiene, encoding_fallbacks=hygiene["encoding_fallbacks"])
        profile = dict(effective_config=eff, chapter_heading_regex=hygiene["heading_regex"],
                       author_note_policy=dict(preserve_in_full_reader=True,
                                              separator_patterns=hygiene.get("author_note_patterns", [])))
        dialogue_openers = c.get_dialogue_openers(profile)
        if custom is not None:
            if not custom.strip():
                raise c.UNTWError(c.EXIT_USAGE, "EMPTY_HEADING_REGEX", "--heading-regex")
            problems = c.run_regex_redos_gate([("heading_regex",custom)])
            if problems:
                raise c.UNTWError(c.EXIT_USAGE,"INVALID_HEADING_REGEX","; ".join(problems))
            profile["chapter_heading_regex"] = custom
    else:
        if custom is not None or language is not None:
            raise c.UNTWError(c.EXIT_USAGE,"STANDALONE_ONLY","With --novel use the project rules.")
        nd = c.get_novel_dir(workspace, args.novel)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        eff = profile["effective_config"]
        hygiene = eff["hygiene_patterns"]
        edition_id = getattr(args, "edition", None) or profile["primary_edition_id"]
        if edition_id not in {e["edition_id"] for e in profile["editions"]}:
            raise c.UNTWError(c.EXIT_USAGE,"UNKNOWN_EDITION",edition_id)
        dialogue_openers = c.get_dialogue_openers(profile)
    src_path = c.check_input_path(args.source, workspace, novel_id=args.novel, allow_external=True)
    raw = c.read_bytes_strict(src_path)
    _text, det_enc, _bom = _decode_with_fallbacks(raw, list(eff["encoding_fallbacks"]), args.source_encoding)
    spans = c.parse_chapters_from_bytes(
        raw,
        profile["chapter_heading_regex"],
        false_heading_guards=profile.get("false_heading_guards", []),
        dialogue_openers=dialogue_openers,
        encoding=det_enc,
    )
    if not spans:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NO_CHAPTERS_DETECTED", "No matching headings." + (" Try --heading-regex." if standalone else ""))


    posted = set() if standalone else {int(r["canonical_chapter"]) for r in c.load_chapter_map(nd)
              if r["edition_id"].casefold() == edition_id.casefold() and c.already_posted(r)}
    skipped = [sp.chapter_num for sp in spans if sp.chapter_num in posted]
    if skipped and (args.apply or getattr(args, "allow_above_posted_only", False)):
        if not getattr(args, "allow_above_posted_only", False):
            raise c.UNTWError(c.EXIT_CONFLICT,"POSTED_CLEAN_GUARD",f"{edition_id}: {skipped}")
        spans = [sp for sp in spans if sp.chapter_num not in posted]
        if not spans:
            raise c.UNTWError(c.EXIT_CONFLICT,"NO_CHAPTERS_ABOVE_POSTED",edition_id)
    source_sha256 = c.sha256_bytes(raw)
    two_in_one_markers = tuple(hygiene.get("two_in_one_markers", ["二合一"]))
    drops = _hygiene_removals(spans, profile)
    cleaned_chapters: list[str] = []
    removed_items = list(drops.values())
    preserved_2in1: list[int] = []
    retention_violations: list[dict[str, Any]] = []
    seen_chapter_shas: dict[str, int] = {}
    seen_bigrams: list[tuple[int, int, set[str]]] = []
    duplicate_chapters: list[tuple[int, int]] = []
    near_duplicate_chapters: list[tuple[int, int, float]] = []

    for sp in spans:
        lines = _source_lines(sp)
        heading = lines[0]
        if any(mk in heading for mk in two_in_one_markers):
            preserved_2in1.append(sp.chapter_num)
        body_lines = lines[1:]
        orig_body_chars = sum(len(ln.strip()) for ln in body_lines)
        kept_body = []
        non_whitelist_removed_chars = 0
        for pos, ln in enumerate(body_lines, sp.start_line + 1):
            drop = drops.get(pos)
            if drop and drop["reason"] == "watermark":
                non_whitelist_removed_chars += len(drop["text"])
            kept_body.append(None if drop else ln.rstrip())

        # Collapse only blank runs joined by a removal. Adjacent removals share a run.
        clean_lines = []
        blanks = []
        gaps = [0]
        for line in [*kept_body, "END"]:
            if line is None:
                gaps.append(0)
            elif not line.strip():
                blanks.append(line)
                gaps[-1] += 1
            else:
                if sum(n > 0 for n in gaps) > 1:
                    policy = profile.get("blank_line_policy","preserve")
                    size = max(gaps) if policy=="preserve" else int(policy=="single_blank_between_paragraphs")
                    blanks = blanks[:size]
                clean_lines.extend(blanks)
                clean_lines.append(line)
                blanks, gaps = [], [0]
        kept_body = clean_lines[:-1]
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
                bg_len = len(bg)
                for prev_ch, prev_len, prev_bg in seen_bigrams:
                    # Necessary length-ratio guard before Dice intersection (exact bound for Dice >= 0.99 is 99/101 ~ 0.9802; 0.95..1.05 pre-filter)
                    if prev_len * 100 < bg_len * 95 or bg_len * 100 < prev_len * 95:
                        continue
                    if min(prev_len, bg_len) * 101 < max(prev_len, bg_len) * 99:
                        continue
                    dice = (2.0 * len(bg.intersection(prev_bg))) / (bg_len + prev_len)
                    if dice >= 0.99:
                        near_duplicate_chapters.append((prev_ch, sp.chapter_num, round(dice, 4)))
                seen_bigrams.append((sp.chapter_num, bg_len, bg))
        if not body_str and any(line.strip() for line in lines[1:]):
            raise c.UNTWError(c.EXIT_CONFLICT,"EMPTY_AFTER_CLEAN",f"C{sp.chapter_num}")
        cleaned_chapters.append("\n".join([heading, *kept_body]) + ("\n" if sp.normalized_text.endswith("\n") else ""))

    if standalone:
        original = _text.removeprefix("\ufeff")
        lines = io.StringIO(original, newline="").readlines()
        preamble = "".join(lines[:spans[0].start_line-1])
        out_text = "".join(line for i,line in enumerate(lines,1) if i not in drops)
        if not original.endswith(("\r","\n")):
            out_text = out_text.removesuffix("\r\n") if out_text.endswith("\r\n") else out_text.removesuffix("\n").removesuffix("\r")
    else:
        out_text = _source_layout("".join(cleaned_chapters),profile)
    out_bytes = out_text.encode("utf-8")
    out_sha = c.sha256_bytes(out_bytes)
    plan_payload = {
        "novel_id": args.novel,
        "edition_id": edition_id,
        "source_sha256": source_sha256,
        "allow_above_posted_only": bool(getattr(args, "allow_above_posted_only", False)),
        "removed_items": removed_items,
        "output_sha256": out_sha,
    }
    if standalone:
        plan_payload.update(mode="standalone", heading_regex=profile["chapter_heading_regex"], source_lang=language)
    plan_sha256 = c.sha256_bytes(json.dumps(plan_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    preview_cap = 200
    result: dict[str, Any] = {
        "status": "OK",
        "mode": "apply" if args.apply else "dry_run",
        "edition_id": edition_id,
        "detected_encoding": det_enc,
        "source_sha256": source_sha256,
        "plan_sha256": plan_sha256,
        "chapters": len(spans),
        "skipped_posted_chapters": skipped if getattr(args, "allow_above_posted_only", False) else [],
        "removed_lines": len(removed_items),
        "removals_to_check": retention_violations,
        "removed_preview": removed_items[:preview_cap],
        "removed_preview_truncated": len(removed_items) > preview_cap,
        "preserved_two_in_one_chapters": preserved_2in1,
        "duplicate_chapters": duplicate_chapters,
        "near_duplicate_chapters": near_duplicate_chapters,
    }
    if standalone:
        result.update(novel_id=None, preserved_preamble_bytes=len(preamble.encode()), heading_regex=profile["chapter_heading_regex"], source_lang=language)
    if retention_violations:
        flagged = {r["chapter"] for r in retention_violations}
        result["watermarks_to_check"] = [r for r in removed_items if r["reason"] == "watermark" and r["chapter"] in flagged]
    if args.apply:
        expected_plan_sha = str(getattr(args, "plan_sha", None) or "").strip().lower()
        if not expected_plan_sha and (not standalone or retention_violations):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "CLEAN_APPROVAL_REQUIRED",
                "clean-source --apply requires --plan-sha <64-hex> returned by --dry-run preview approval.",
                {"plan_sha256": plan_sha256, "source_sha256": source_sha256, "removed_lines": len(removed_items)},
            )
        if expected_plan_sha and (not vs.HEX64_RE.fullmatch(expected_plan_sha) or expected_plan_sha != plan_sha256):
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "CLEAN_PLAN_SHA_MISMATCH",
                f"--plan-sha {expected_plan_sha!r} does not match current clean plan {plan_sha256!r}; re-run --dry-run and review removed_preview.",
                {"expected_plan_sha256": plan_sha256, "got_plan_sha256": expected_plan_sha},
            )
        if standalone:
            if not removed_items:
                return dict(result, status="NOOP")
            if not args.out:
                raise c.UNTWError(c.EXIT_USAGE,"OUT_REQUIRED","--out is required with --apply")
            path = _standalone_out(args.out, workspace)
            digest = c.atomic_write_bytes(path, out_bytes, expected_before=None)
            return dict(result, out_path=str(path), sha256=digest)
        if not args.out:
            raise c.UNTWError(c.EXIT_USAGE, "OUT_REQUIRED", "--out is required with --apply")
        out_path = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=nd / "SOURCE" / "CORRECTED")
        if os.path.normcase(os.path.realpath(out_path)) == os.path.normcase(os.path.realpath(src_path)):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "CLEAN_OUT_EQUALS_SOURCE",
                "--out cannot overwrite --source in place; choose a distinct file under SOURCE/CORRECTED/.",
            )
        sha = c.atomic_write_bytes(out_path, out_bytes, allowed_root=nd)
        result["out_path"] = str(out_path)
        result["sha256"] = sha
    return result


# ---------------------------------------------------------------------------
# Subcommand: glossary-query, estimate
# ---------------------------------------------------------------------------

def cmd_glossary_query(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    mg_path = nd / "MASTER_GLOSSARY.json"
    mg_bytes = c.read_bytes_strict(mg_path)
    master_sha = c.sha256_bytes(mg_bytes)
    expected_sha = getattr(args, "expected_authority_sha", None)
    if expected_sha and expected_sha.lower() != master_sha.lower():
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "AUTHORITY_SHA_MISMATCH",
            f"MASTER_GLOSSARY.json SHA {master_sha} != expected {expected_sha}.",
        )
    try:
        mg_text = mg_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise c.UNTWError(c.EXIT_IO, "UTF8_DECODE_ERROR", f"Invalid UTF-8 in {mg_path}: {exc}") from exc
    if "\ufffd" in mg_text:
        raise c.UNTWError(c.EXIT_IO, "REPLACEMENT_CHAR_ERROR", f"Replacement char U+FFFD found in {mg_path}.")
    try:
        mg_raw = vs.strict_json_loads(mg_text)
    except Exception as exc:
        raise c.UNTWError(c.EXIT_USAGE, "JSON_PARSE_ERROR", f"Malformed JSON in {mg_path}: {exc}") from exc
    mg = vs.apply_legacy_defaults("MASTER_GLOSSARY", live_glossary(mg_raw)) if isinstance(mg_raw, dict) else mg_raw
    mg_errs = vs.validate_document("MASTER_GLOSSARY", mg)
    if mg_errs:
        raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"MASTER_GLOSSARY validation failed for {mg_path}: {mg_errs[0]}", {"errors": mg_errs})
    terms = mg.get("terms", [])
    numbers = cm.parse_chapter_selection(args.chapters) if getattr(args,"chapters",None) else None
    profile = cm.load_novel_profile(workspace,nd)
    bd = c.get_batch_dir(nd,args.batch) if getattr(args,"batch",None) else None
    batch_edition = None
    if bd and (bd/"BATCH_STATE.json").is_file():
        batch_edition = cm.read_json_file(cm.assert_no_junction_escape(bd/"BATCH_STATE.json",bd)).get("edition_id")
    edition = getattr(args,"edition",None) or batch_edition or profile["primary_edition_id"]
    if edition not in {e["edition_id"] for e in profile["editions"]} or batch_edition and edition!=batch_edition:
        raise cm.UNTWError(cm.EXIT_CONFLICT,"EDITION_MISMATCH",edition)
    args.edition=edition
    terms = project(terms, edition, numbers, include_deprecated=True)
    matches: list[dict[str, Any]] = []

    text_haystack: str | None = None
    if args.text_file:
        tf_path = c.check_input_path(args.text_file, workspace, novel_id=args.novel, allowed_root=nd)
        text_haystack = c.read_utf8_strict(tf_path)
    query_str = (args.query or "").strip()
    cat_filter = (args.category or "").strip().lower()
    scope_filter = str(getattr(args, "scope", None) or "all").strip().lower()
    text_sha = c.sha256_bytes(text_haystack.encode("utf-8")) if text_haystack is not None else None
    filter_fp = c.sha256_bytes(
        json.dumps({"query": query_str,"edition":edition,"chapters":numbers, "category": cat_filter, "scope": scope_filter, "text_sha": text_sha}, sort_keys=True, ensure_ascii=False).encode("utf-8")
    )

    offset = 0
    raw_cursor = getattr(args, "cursor", None)
    if raw_cursor:
        try:
            pad = "=" * (-len(raw_cursor) % 4)
            c_obj = vs.strict_json_loads(base64.urlsafe_b64decode(raw_cursor + pad).decode("utf-8"))
        except Exception as exc:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_GLOSSARY_CURSOR", f"Malformed cursor: {exc}") from exc
        if not isinstance(c_obj, dict) or "offset" not in c_obj:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_GLOSSARY_CURSOR", "Cursor missing offset.")
        if c_obj.get("authority_sha256") != master_sha:
            raise c.UNTWError(c.EXIT_CONFLICT, "GLOSSARY_CURSOR_STALE", "MASTER_GLOSSARY.json changed; cursor stale.")
        if c_obj.get("filter_fingerprint") != filter_fp:
            raise c.UNTWError(c.EXIT_USAGE, "GLOSSARY_CURSOR_FILTER_MISMATCH", "Cursor does not match query/category/text-file filters.")
        offset = max(0, int(c_obj["offset"]))

    for t in terms:
        if cat_filter and not str(t.get("category", "")).lower().startswith(cat_filter):
            continue
        if scope_filter != "all":
            t_scope = "contextual" if t.get("uses") else str(t.get("scope", "global")).strip().lower()
            if scope_filter == "global" and t_scope != "global":
                continue
            if scope_filter == "contextual" and t_scope == "global":
                continue
        candidates = [str(t.get("source", ""))] + [str(v) for v in t.get("source_variants", [])] + [str(t.get("target", ""))] + [r["target"] for r in t.get("uses",[])]
        hit = False
        if text_haystack is not None:
            from core.workflow.helpers.terms import term_text
            if any(cand and cand in term_text(cand, text_haystack) for cand in candidates):
                hit = True
        elif query_str:
            q_low = query_str.lower()
            if q_low == t["canonical_id"].lower() or any(cand and (q_low in cand.lower() or cand.lower() in q_low) for cand in candidates):
                hit = True
        else:
            hit = True
        if hit:
            matches.append(t)
    matches.sort(key=lambda t: query_str.casefold() not in {v.casefold() for v in [t["canonical_id"],t["source"],*t.get("source_variants",[])]})
    lim = max(1, int(args.limit))
    total_matches = len(matches)
    page = matches[offset : offset + lim]
    has_more = (offset + len(page)) < total_matches
    next_cursor: str | None = None
    if has_more:
        c_payload = {"offset": offset + len(page), "authority_sha256": master_sha, "filter_fingerprint": filter_fp}
        next_cursor = base64.urlsafe_b64encode(json.dumps(c_payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).decode("ascii").rstrip("=")
    return {
        "status": "OK",
        "total_master_terms": len(terms),
        "total_matches": total_matches,
        "matched": len(page),
        "has_more": has_more,
        "truncated": has_more,
        "next_cursor": next_cursor,
        "authority_sha256": master_sha,
        "terms": page,
        **({"scenes":c.scene_lookup(workspace,nd,bd,args,matches)} if bd or getattr(args,"history",False) else {}),
    }


def cmd_estimate(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    eff = profile["effective_config"]
    src_path = c.check_input_path(args.source, workspace, novel_id=args.novel, allow_external=True)
    raw = c.read_bytes_strict(src_path)
    text, _enc, _bom = _decode_with_fallbacks(raw, list(eff["encoding_fallbacks"]))
    norm_chars = len(re.sub(r"\s+", "", text))
    src_density = float(eff["source_density_factor"])
    dst_density = float(eff["target_density_factor"])
    est_src_tokens = max(1, int(norm_chars * (1.2 if src_density < 0.8 else 0.35)))
    est_dst_tokens = max(1, int(est_src_tokens * (dst_density / src_density)))
    return {
        "status": "OK",
        "is_heuristic": True,
        "disclaimer": "Heuristic token estimate only — NOT a billing or provider quota guarantee.",
        "novel_id": args.novel,
        "normalized_unicode_chars": norm_chars,
        "estimated_source_tokens": est_src_tokens,
        "estimated_target_tokens": est_dst_tokens,
        "modes": {
            "full_mode": {"est_total_tokens": est_src_tokens * 4 + est_dst_tokens * 3},
            "direct": {"est_total_tokens": est_src_tokens * 2 + est_dst_tokens * 2},
        },
        "recommendation": "Use 20-30 chapter batches for metered API keys." if est_src_tokens > 40000 else "Single batch fits cleanly.",
    }


# ---------------------------------------------------------------------------
# Batch Lifecycle: start, resume, close, check-source, pending-terms
# ---------------------------------------------------------------------------

def cmd_start(workspace, args):
    nd = cm.get_novel_dir(workspace, args.novel)
    a,b = cm.parse_range_expr(args.range)
    r = dict(start=a,end=b,canonical=f"C{a}_{b}")
    with cm.novel_commit_lock(nd):
        profile = cm.load_novel_profile(workspace, nd)
        edition = args.edition or profile["primary_edition_id"]
        cm.validate_safe_id(edition, "edition", max_len=40)
        if edition not in {x["edition_id"] for x in profile["editions"]}:
            raise cm.UNTWError(cm.EXIT_USAGE, "UNKNOWN_EDITION", edition)
        bid = (edition+"__" if len(profile["editions"])>1 else "")+r["canonical"]
        bd = cm.get_batch_dir(nd, bid, must_exist=False)
        if bd.exists():
            raise cm.UNTWError(cm.EXIT_CONFLICT,"BATCH_DIR_ALREADY_EXISTS",bid)
        warnings = []
        guides = resolve_guide_paths(workspace, profile, warnings)
        entry = dict(batch_id=bid, edition_id=edition, chapter_range=dict(start=r["start"],end=r["end"]))
        state = dict(schema_version=3, novel_id=nd.name, **entry, stage="W1", updated_at=cm.utc_now_iso(),
                     active_chapters=list(range(r["start"],r["end"]+1)),
                     chapters={})
        cm.commit_files(nd,nd/"history",operation="batch.start",created_dirs=[bd],batch_id=bid,
             targets=[(bd/"BATCH_STATE.json",cm.dump_json_bytes(state))],
             expected_before={bd/"BATCH_STATE.json":None})
        for name in ("history","staging","exports","deliveries"):
            cm.assert_no_junction_escape(bd/name,nd).mkdir(exist_ok=True)
        return dict(batch_id=bid,edition_id=edition,batch_dir=str(bd), guide_paths=guides, warnings=warnings,
                    must_read=[str(nd/"NOVEL_PROFILE.json"),str(bd/"BATCH_STATE.json")])


def cmd_recover(workspace,args):
    nd = cm.get_novel_dir(workspace,args.novel)
    def approved(folder, intent):
        pending = cm.pending_intents(folder)
        # Match only the discovered name or the exact path printed by WAL_PENDING.
        requested = args.intent.replace("\\", "/")
        return (len(pending)==1 and requested in (pending[0].name, pending[0].relative_to(folder).as_posix())
                and cm.read_json_file(pending[0])==intent)
    with cm.novel_commit_lock(nd,recover=True,authorize_recovery=approved) as results:
        return dict(recovered=results)


def _open_batch(workspace, nd):
    root = cm.assert_no_junction_escape(nd/"batches", nd)
    opened, uncertain = [], []
    for path in sorted(root.iterdir()) if root.is_dir() else ():
        try:
            folder = cm.assert_no_junction_escape(path, root)
            if not folder.is_dir():
                continue
            state = cm.load_batch_state(workspace, folder)
            if state.get("stage") in {"W1", "W2", "W3", "W4", "W5", "W6"}:
                opened.append(path.name)
            elif state.get("stage") != "CLOSED":
                uncertain.append(path.name)
        except (cm.UNTWError, OSError, ValueError, KeyError, TypeError):
            uncertain.append(path.name)
    if len(opened) != 1 or uncertain:
        raise cm.UNTWError(cm.EXIT_CONFLICT, "BATCH_REQUIRED",
                f"Specify --batch. Open: {opened}. Unresolved: {uncertain}")
    return opened[0]


def _resume_prefs(workspace):
    file = cm.assert_no_junction_escape(workspace/"user_config"/"USER_PREFERENCES.json",workspace)
    prefs = cm.read_json_file(file) if file.is_file() else {}
    if not isinstance(prefs,dict):
        return {}
    lp = prefs.get("language_proficiency")
    if lp in (None, ""):
        lp = prefs.get("lang_proficiency")
    return {"address_style":prefs.get("address_style"),
            "language_proficiency":lp}


def cmd_resume(workspace,args):
    nd = cm.get_novel_dir(workspace,args.novel)
    batch_id = _open_batch(workspace, nd) if args.batch is None else args.batch
    bd = cm.get_batch_dir(nd,batch_id)
    warnings = list(cm.drive_issues(nd))
    if not (bd/"BATCH_STATE.json").exists():
        warnings.extend(cm.drive_issues(bd, {}))
        if any("BATCH_STATE.json" in w for w in warnings) or (not (bd/"Reader_CURRENT.txt").is_file() and warnings):
            raise cm.UNTWError(cm.EXIT_CONFLICT, "CHECK_DRIVE_COPY", " | ".join(warnings))
    if not (bd/"BATCH_STATE.json").exists() and (bd/"Reader_CURRENT.txt").is_file():
        profile = cm.load_novel_profile(workspace,nd)
        parts = cm.reader_chapters(nd,profile,None,batch_id=bd.name)
        return dict(guide_paths=resolve_guide_paths(workspace, profile, warnings),
                    user_prefs=_resume_prefs(workspace),novel_id=nd.name,batch_id=bd.name,warnings=warnings,edition=profile["primary_edition_id"],
                    chapters=[x.chapter_num for x in parts],existing=[name for name in
                    ("Reader_CURRENT.txt","staging/W4.txt","SOURCE_CLEAN.txt") if (bd/name).is_file()],
                    pending=[str(p) for p in cm.pending_intents(nd)])
    state = cm.load_batch_state(workspace,bd)
    actual = [name for name in ("SOURCE_CLEAN.txt","RAW0.txt","Reader_CURRENT.txt","staging/W4.txt",
               "staging/w3_newterms_merged.json") if (bd/name).is_file()]
    pending = [str(p) for p in cm.pending_intents(nd)]
    warnings.extend(cm.drive_issues(bd, state))
    result = dict(user_prefs=_resume_prefs(workspace),novel_id=nd.name, batch_id=bd.name, edition=state["edition_id"], stage=state.get("stage"), warnings=warnings,
                  chapter_range=state["chapter_range"], active_chapters=state["active_chapters"],
                  existing=actual, notes=state.get("notes"), pending=pending)
    chunks = state.get("w3_chunks", [])
    pending_outputs = []
    for chunk in chunks:
        if chunk.get("status") != "assigned" or not chunk.get("output_relpath"):
            continue
        path = _chunk_path(bd, chunk["output_relpath"])
        if path.is_file():
            if path.stat().st_size and path.stat().st_nlink == 1:
                pending_outputs.append(chunk["chunk_id"])
            else:
                warnings.append("CHECK_ASSIGNED_OUTPUT: " + chunk["chunk_id"])
    if pending_outputs:
        result["unrecorded_on_disk"] = pending_outputs
    reads = [name for name in ("W1_NOTES.md","staging/w3_newterms_merged.json","staging/W4.json")
             if cm.assert_no_junction_escape(bd/name, bd).is_file()]
    staging = cm.assert_no_junction_escape(bd/"staging", bd)
    if staging.is_dir():
        reads.extend("staging/"+p.name for p in sorted(staging.iterdir())
                     if "handoff" in p.name.casefold() and cm.assert_no_junction_escape(p, bd).is_file())
    alerts = {x["chunk_id"]: len(x["warnings"]) for x in chunks if x.get("warnings")}
    if alerts:
        result["chunk_warnings"] = alerts
    if (alerts or pending or warnings or state.get("notes") or not state.get("stage")
            or any(x.get("status") != "validated" for x in chunks) or "staging/W4.txt" in actual):
        reads.insert(0, "BATCH_STATE.json")
    result["must_read"] = reads
    if cm.assert_no_junction_escape(nd/"NOVEL_PROFILE.json", nd).is_file():
        try:
            profile = cm.load_novel_profile(workspace, nd)
        except cm.UNTWError as exc:
            if exc.code not in {"SCHEMA_ERROR", "JSON_PARSE_ERROR"}:
                raise
            result["guide_paths"] = []
            warnings.append(f"NOVEL_PROFILE.json: {exc.code}. Check the profile before resuming work.")
        else:
            result["guide_paths"] = resolve_guide_paths(workspace, profile, warnings)
    else:
        result["guide_paths"] = []
        warnings.append("Missing NOVEL_PROFILE.json: guides unavailable")
    if (getattr(args,"json",False) and not getattr(args,"verbose",False) and chunks and
            (state.get("stage") or "RAW0.txt" in actual and all(x.get("status")=="validated" for x in chunks))):
        unfinished = [x["chunk_id"] for x in chunks if x.get("status")!="validated"]
        result.update(chunk_count=len(chunks),validated_count=len(chunks)-len(unfinished),pending_intents=len(pending))
        if unfinished:
            result["unfinished_chunks"] = unfinished
    else:
        result["chunks"] = chunks
    return result


_DRIVE_META_NAMES = frozenset({"desktop.ini", ".ds_store", "thumbs.db", ".tmp.driveupload", ".tmp.drivedownload", "_drive_superseded"})
_DRIVE_META_EXTS = (".gdoc", ".gsheet", ".gslides", ".gdrive")


def _is_link_or_reparse(path: Path) -> bool:
    import stat
    st = path.lstat()
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _is_staging_meta(entry: Path) -> bool:
    low = entry.name.casefold()
    if low in _DRIVE_META_NAMES or low.startswith(".tmp.drive") or low.endswith(_DRIVE_META_EXTS):
        return True
    try:
        return cm.os_metadata(entry)
    except OSError:
        return True


_RADAR_PRESERVE_TOKENS = (
    "decision", "triage", "report", "finding", "note", "audit",
    "review", "keep", "manual", "summary", "log", "handoff", "question", "backup",
)


def _is_machine_radar_jsonl(low: str) -> bool:
    if not low.endswith(".jsonl") or any(tok in low for tok in _RADAR_PRESERVE_TOKENS):
        return False
    return bool(re.fullmatch(r"(?:w4_|scan_)?radar(?:_[a-z0-9]+)?\.jsonl", low))


def _must_preserve_staging_name(name: str) -> bool:
    low = name.casefold()
    return (
        "handoff" in low
        or low.startswith("sample_guidance")
        or low in {"w1_notes.md", "w4_diff_report.md", "w4.txt", "w4.json"}
        or "newterms" in low
        or "question" in low
    )


def _cleanup_batch_staging(nd: Path, bd: Path, state: dict[str, Any]) -> tuple[int, int, list[str]]:
    """Clean only regenerable machine artifacts inside this batch's staging/ after CLOSED is committed & verified."""
    staging = bd / "staging"
    try:
        if not staging.exists() or _is_link_or_reparse(staging) or not staging.is_dir():
            return 0, 0, []
        staging_real = cm.assert_no_junction_escape(staging, bd)
    except (OSError, cm.UNTWError) as exc:
        return 0, 0, [f"staging_skipped:{exc}"]

    raw0_path = bd / "RAW0.txt"
    raw0_sha: str | None = None
    try:
        if raw0_path.is_file() and not _is_link_or_reparse(raw0_path):
            raw0_sha = cm.sha256_file(raw0_path)
    except OSError:
        raw0_sha = None
    reader_present = (bd / "Reader_CURRENT.txt").is_file()
    w3_chunks_merged = (
        state.get("raw0_origin") != "manual"
        and bool(raw0_sha)
        and state.get("w3_merged_sha") == raw0_sha
    )
    chunks = state.get("w3_chunks") if isinstance(state.get("w3_chunks"), list) else []
    chunks_all_validated = bool(chunks) and all(isinstance(c, dict) and c.get("status") == "validated" for c in chunks)
    chunk_output_shas: dict[str, str] = {}
    if chunks_all_validated:
        for c in chunks:
            rel = c.get("output_relpath")
            sha = c.get("output_sha256")
            if isinstance(rel, str) and isinstance(sha, str) and len(sha) == 64:
                chunk_output_shas[Path(rel).as_posix()] = sha.lower()

    cleaned_files = 0
    cleaned_bytes = 0
    skipped: list[str] = []

    def _try_unlink(fp: Path, *, expected_sha: str | None = None) -> None:
        import stat
        nonlocal cleaned_files, cleaned_bytes
        try:
            cm.assert_no_junction_escape(fp, staging_real)
            st1 = fp.lstat()
            reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
            if not stat.S_ISREG(st1.st_mode) or (getattr(st1, "st_file_attributes", 0) & reparse_flag) or st1.st_nlink != 1:
                skipped.append(f"link_skipped:{fp.relative_to(staging).as_posix()}")
                return
            if expected_sha is not None:
                actual_sha = cm.sha256_bytes(cm.read_bytes_strict(fp))
                if actual_sha.lower() != expected_sha.lower():
                    return
                st2 = fp.lstat()
                if not os.path.samestat(st1, st2) or st2.st_size != st1.st_size or st2.st_mtime_ns != st1.st_mtime_ns or st2.st_nlink != 1:
                    skipped.append(f"changed_skipped:{fp.relative_to(staging).as_posix()}")
                    return
            else:
                st2 = fp.lstat()
                if not os.path.samestat(st1, st2) or st2.st_size != st1.st_size or st2.st_mtime_ns != st1.st_mtime_ns or st2.st_nlink != 1:
                    skipped.append(f"changed_skipped:{fp.relative_to(staging).as_posix()}")
                    return
            size = st1.st_size
            fp.unlink()
            cleaned_files += 1
            cleaned_bytes += size
        except (OSError, cm.UNTWError) as exc:
            skipped.append(f"busy_or_error:{fp.relative_to(staging).as_posix()}:{exc}")

    def _walk(folder: Path, rel_parts: tuple[str, ...]) -> None:
        try:
            entries = sorted(folder.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            skipped.append(f"dir_unreadable:{folder.relative_to(staging).as_posix() if rel_parts else '.'}:{exc}")
            return
        for entry in entries:
            try:
                if _is_staging_meta(entry):
                    continue
                if _is_link_or_reparse(entry):
                    skipped.append(f"link_skipped:{entry.relative_to(staging).as_posix()}")
                    continue
                cm.assert_no_junction_escape(entry, staging_real)
            except (OSError, cm.UNTWError) as exc:
                skipped.append(f"entry_skipped:{entry.name}:{exc}")
                continue
            if entry.is_dir():
                dir_low = entry.name.casefold()
                if dir_low.startswith("interrupted_") or "handoff" in dir_low or "backup" in dir_low:
                    continue
                _walk(entry, rel_parts + (entry.name,))
                # Only remove strictly empty directories (never touch metadata like desktop.ini).
                try:
                    if not _is_link_or_reparse(entry) and not any(entry.iterdir()):
                        entry.rmdir()
                except OSError:
                    pass
                continue
            if _must_preserve_staging_name(entry.name):
                continue
            low = entry.name.casefold()
            # 1. Top-level merged_<16hex>.txt only when full SHA matches attached RAW0.txt.
            if not rel_parts and raw0_sha and re.fullmatch(r"merged_[0-9a-f]{16}\.txt", low):
                if low == f"merged_{raw0_sha[:16]}.txt":
                    _try_unlink(entry, expected_sha=raw0_sha)
                continue
            # 2. Regenerable w3_chunks files only when RAW0 + Reader exist, merged SHA matches RAW0, and all chunks are validated.
            if rel_parts and rel_parts[0].casefold() == "w3_chunks":
                if not (raw0_sha and reader_present and chunks_all_validated and w3_chunks_merged):
                    continue
                if len(rel_parts) == 1 and re.fullmatch(r"brief_[0-9a-f]{16}\.md", low):
                    _try_unlink(entry)
                elif len(rel_parts) == 2 and (low == "input.md" or re.fullmatch(r"read_part_\d+\.(?:md|txt)", low)):
                    _try_unlink(entry)
                elif len(rel_parts) == 2 and low == "translation.txt":
                    rel_to_bd = entry.relative_to(bd).as_posix()
                    exp_sha = chunk_output_shas.get(rel_to_bd)
                    if exp_sha:
                        _try_unlink(entry, expected_sha=exp_sha)
                continue
            # 3. Regenerable slice/review/radar artifacts (strict filename allowlist; never delete folders by prefix).
            if re.fullmatch(r"read_part_\d+\.(?:md|txt)", low) or low in {"window.json", "independent.json"} or _is_machine_radar_jsonl(low):
                _try_unlink(entry)

    _walk(staging, ())
    return cleaned_files, cleaned_bytes, skipped


def cmd_close(workspace,args):
    nd = cm.get_novel_dir(workspace,args.novel)
    bd = cm.get_batch_dir(cm.get_novel_dir(workspace,args.novel),args.batch)
    with cm.novel_commit_lock(nd):
        bp = bd/"BATCH_STATE.json"
        expected = {bp: cm.sha256_file(bp)}
        state = cm.load_batch_state(workspace, bd)
        if (bd/"staging"/"W4.txt").exists() and args.completed=="reader":
            raise cm.UNTWError(cm.EXIT_CONFLICT,"DRAFT_PENDING","Resolve the unfinished W4 draft first")
        if args.completed=="reader" and not (bd/"Reader_CURRENT.txt").is_file():
            raise cm.UNTWError(cm.EXIT_CONFLICT,"READER_MISSING",str(bd))
        if state.get("stage") == "CLOSED" and state.get("completed") in (None, args.completed):
            return dict(batch_id=bd.name,closed=state.get("completed") or args.completed,staging_cleaned_files=0,staging_cleaned_bytes=0)
        state.update(stage="CLOSED",completed=args.completed,updated_at=cm.utc_now_iso())
        committed_bytes = cm.dump_json_bytes(state)
        cm.commit_files(nd,bd/"history",operation="batch.close",batch_id=bd.name,
              targets=[(bp,committed_bytes)],expected_before=expected)
        # Verify committed CLOSED state by readback BEFORE touching staging.
        readback_bytes = cm.read_bytes_strict(bp)
        readback_state = cm.read_json_file(bp)
        if readback_bytes != committed_bytes or readback_state.get("stage") != "CLOSED" or readback_state.get("completed") != args.completed:
            raise cm.UNTWError(cm.EXIT_CONFLICT,"CLOSE_READBACK_FAILED","Closed state readback verification failed; staging preserved.")
        cleaned_files = 0
        cleaned_bytes = 0
        skipped: list[str] = []
        if args.completed == "reader" and not bool(getattr(args, "keep_staging", False)):
            cleaned_files, cleaned_bytes, skipped = _cleanup_batch_staging(nd, bd, readback_state)
        res = dict(batch_id=bd.name,closed=args.completed,staging_cleaned_files=cleaned_files,staging_cleaned_bytes=cleaned_bytes)
        if skipped:
            res["staging_cleanup_skipped"] = skipped
        return res


def cmd_check_source(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    src_path = c.check_input_path(args.source, workspace, novel_id=args.novel, allow_external=True)
    raw = c.read_bytes_strict(src_path)

    with c.novel_commit_lock(nd, op="check_source"):
        bp=bd/"BATCH_STATE.json"
        sc=bd/"SOURCE_CLEAN.txt"
        before={bp:c.sha256_file(bp),sc:c.sha256_file(sc) if sc.exists() else None}
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        eff = profile["effective_config"]
        text, det_enc, _bom = _decode_with_fallbacks(raw, list(eff["encoding_fallbacks"]), args.source_encoding)
        issues = _check_profile_format(text,profile)
        if issues:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED,"SOURCE_FORMAT_MISMATCH","; ".join(issues))
        pua_cnt, pua_ratio = _pua_stats(text)
        if pua_ratio >= 0.02:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "PUA_OBFUSCATION_DETECTED",
                f"Source contains {pua_cnt} Private Use Area chars ({pua_ratio:.2%}); obtain a clean rendered source before W1 check-source.",
                {"pua_char_count": pua_cnt, "pua_ratio": pua_ratio},
            )
        spans = c.parse_chapters_from_bytes(
            raw,
            profile["chapter_heading_regex"],
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=c.get_dialogue_openers(profile),
            encoding=det_enc,
        )
        drops = _hygiene_removals(spans, profile)
        hygiene_result = dict(hygiene_noise_line_count=len(drops), hygiene_samples=[
            dict(line=i, preview=row["text"][:120]) for i,row in list(drops.items())[:10]])
        by_num: dict[int, c.ChapterSpan] = {}
        dup_headings: list[int] = []
        for s in spans:
            if s.chapter_num in by_num:
                dup_headings.append(s.chapter_num)
            else:
                by_num[s.chapter_num] = s
        if dup_headings:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "DUPLICATE_CHAPTER_HEADING",
                f"Duplicate chapter headings detected in source for chapter(s): {sorted(set(dup_headings))}",
                {"duplicate_chapters": sorted(set(dup_headings))},
            )
        rr = bstate["chapter_range"]
        extra_chapters = sorted(ch for ch in by_num if ch < rr["start"] or ch > rr["end"])
        if extra_chapters:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "EXTRA_CHAPTERS_OUTSIDE_RANGE",
                (
                    f"Source contains {len(extra_chapters)} chapter(s) outside chapter_range "
                    f"{rr['start']}-{rr['end']}: {extra_chapters[:10]}"
                    f"{'...' if len(extra_chapters) > 10 else ''}. "
                    "Extract the exact batch range with `batch.py split-source` before check-source."
                ),
                {"extra_chapters": extra_chapters, "chapter_range": rr},
            )
        excluded: set[int] = set()
        if getattr(args, "exclude_chapters", None):
            ex_reason = str(getattr(args, "reason", None) or "").strip()
            if not ex_reason:
                raise c.UNTWError(c.EXIT_USAGE, "EXCLUDE_REASON_REQUIRED", "--exclude-chapters requires non-empty --reason.")
            excluded = set(c.parse_chapter_selection(args.exclude_chapters))
        if list(by_num)!=sorted(by_num):
            raise c.UNTWError(c.EXIT_CONFLICT,"CHAPTER_ORDER","Check source sequence")
        if excluded-set(range(rr["start"],rr["end"]+1)):
            raise c.UNTWError(c.EXIT_USAGE,"INVALID_EXCLUSION","Outside requested range")
        body_missing: list[int] = []
        title_only: list[int] = []
        vip_stubs: list[int] = []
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
                body_txt = "\n".join(sp.normalized_text.splitlines()[1:]).strip()
                if body_txt=="[TITLE_ONLY]":
                    status="TITLE_ONLY"
                    title_only.append(ch)
                elif sp.body_nonempty_lines <= 5 and len(body_txt) <= 320 and _VIP_STUB_RE.search(body_txt):
                    vip_stubs.append(ch)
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
                        "notes": ex_reason if ch in excluded else "",
                    },
                }
            )

        if not active_chapters:
            raise c.UNTWError(c.EXIT_CONFLICT,"EMPTY_RANGE","No active chapters")
        if body_missing:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "BODY_MISSING_GATE",
                f"Unresolved BODY_MISSING chapters in active_chapters: {body_missing}",
                {"body_missing": body_missing},
            )
        active_vip_stubs = [ch for ch in vip_stubs if ch not in excluded]
        if active_vip_stubs:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "VIP_OR_PAYWALL_STUB_DETECTED",
                f"VIP/paywall placeholder stub detected in chapter(s): {active_vip_stubs}",
                {"vip_stub_chapters": active_vip_stubs},
            )
        confirmed = set(c.parse_chapter_selection(args.title_only)) if getattr(args,"title_only",None) else set()
        known = {int(r["canonical_chapter"]) for r in c.load_chapter_map(nd)
                 if r["edition_id"]==bstate["edition_id"] and r["status"]=="TITLE_ONLY"}
        unresolved = set(title_only) - excluded - confirmed - known - set(bstate.get("title_only", []))
        if unresolved or confirmed - set(title_only):
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "TITLE_ONLY_GATE", "Verify missing bodies. Use --title-only only for confirmed headings.", {"unresolved":sorted(unresolved)})
        bstate["title_only"] = sorted(set(title_only) - excluded)
        normalized = text.lstrip("\ufeff").replace("\r\n","\n").replace("\r","\n")
        if excluded:
            if normalized.splitlines()[0:spans[0].start_line-1] and any(x.strip() for x in normalized.splitlines()[:spans[0].start_line-1]):
                raise c.UNTWError(c.EXIT_CONFLICT,"CHECK_PREAMBLE","Inspect text before first heading")
            normalized = "".join(by_num[k].normalized_text for k in active_chapters)
        utf8_bytes = _source_layout(normalized,profile).encode()
        indexed = c.indexed_chapters(utf8_bytes,profile,"source")
        if list(indexed)!=active_chapters:
            raise c.UNTWError(c.EXIT_CONFLICT,"CHECK_RANGE","Check converted headings")
        vol_stats_cs = _compute_source_volume_stats(list(indexed.values()), utf8_bytes, source_lang=str(profile.get("source_language") or "zh"))
        sc_sha=c.sha256_bytes(utf8_bytes)
        if bstate.get("w3_chunks") or bstate.get("delivery_id") or (bd/"RAW0.txt").exists() or (bd/"Reader_CURRENT.txt").exists() or (bd/"staging/W4.txt").exists():
            if before[sc]!=sc_sha or bstate.get("active_chapters")!=active_chapters:
                raise c.UNTWError(c.EXIT_CONFLICT,"SOURCE_LOCKED","Review existing work before changing source")
            return dict(status="NOOP",active_chapters=active_chapters,source_clean_sha=sc_sha,volume_stats=vol_stats_cs, **hygiene_result)
        changes = dict(active_chapters=active_chapters,source_clean_sha=sc_sha,stage="W1",excluded_chapters=sorted(excluded),exclude_reason=args.reason)
        if bstate | changes != bstate:
            bstate.update(changes,updated_at=c.utc_now_iso())
        targets=[(sc,utf8_bytes),(bp,c.dump_json_bytes(bstate))]
        if args.build_map:
            prior = {(row["edition_id"], int(row["canonical_chapter"])): row for row in c.load_chapter_map(nd)}
            for delta in staged_rows:
                key = (bstate["edition_id"], int(delta["row"]["canonical_chapter"]))
                if key in prior:
                    old = prior[key]
                    delta["expected_before"] = old
                    for field in ("physical_index", "logical_index", "publish_index", "notes"):
                        delta["row"][field] = old[field]
                    if old["status"] == "ADOPTED_EXTERNAL_POSTED":
                        delta["row"]["status"] = old["status"]
            targets.append(c.updated_map(nd,[item["row"] for item in staged_rows]))
            before[targets[-1][0]]=c.sha256_file(targets[-1][0])
            c.commit_files(nd,bd/"history",operation="check_source",targets=targets,expected_before=before)
    return {
        "status": "OK",
        "detected_encoding": det_enc,
        "map_updated": bool(args.build_map),
        **hygiene_result,
        "next": "Report W1. Continue only if W2 was assigned and the range is clean, confirmed and has no drops." if args.build_map else "Preview only",
        "source_clean_sha": sc_sha,
        "active_chapters": active_chapters,
        "title_only": title_only,
        "volume_stats": vol_stats_cs,
    }


def cmd_pending_terms(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=bd / "staging")
    sc_p = c.check_input_path(args.source_clean, workspace, novel_id=args.novel, allowed_root=nd)
    src_text = unicodedata.normalize("NFC",c.read_utf8_strict(sc_p))
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    known = {str(t["source"]).strip() for t in mg.get("terms", []) if str(t.get("source", "")).strip()}
    for t in mg.get("terms", []):
        for v in t.get("source_variants", []):
            vs_tok = str(v).strip()
            if vs_tok:
                known.add(vs_tok)

    # Non-CJK masking: use word boundaries for Latin terms and horizontal whitespace [ \t]+ so masked gaps never bridge
    non_cjk_masked = src_text
    if known:
        non_cjk_known = sorted((k for k in known if not _CJK_CHAR_RE.search(k)), key=len, reverse=True)
        if non_cjk_known:
            pat_parts = []
            for k in non_cjk_known:
                esc = re.escape(k)
                if re.search(r"[A-Za-z0-9]", k):
                    pat_parts.append(rf"(?<![A-Za-z0-9_]){esc}(?![A-Za-z0-9_])")
                else:
                    pat_parts.append(esc)
            non_cjk_masked = re.compile("|".join(pat_parts)).sub("\n", non_cjk_masked)

    counts: Counter[str] = Counter()
    # Non-CJK proper-noun/term extraction (Latin Title Case with horizontal spaces only, Korean Hangul, Japanese Katakana)
    for m in re.finditer(r"(?:[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+){0,2}|[\uac00-\ud7af]{2,}|[\u30a1-\u30faー]+(?:[・＝=·][\u30a1-\u30faー]+)*)", non_cjk_masked):
        tok = m.group(0)
        if tok not in known:
            counts[tok] += 1
    # Sliding 2-4 char CJK n-grams with longest-match span masking
    # (suppresses interior sub-grams of known Master terms while preserving longer new compounds like 青龙殿)
    cjk_known = sorted((k for k in known if _CJK_CHAR_RE.search(k)), key=len, reverse=True)
    known_cjk_re: re.Pattern[str] | None = (
        re.compile("|".join(re.escape(k) for k in cjk_known)) if cjk_known else None
    )
    cjk_counts: Counter[str] = Counter()
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", src_text):
        run_len = len(run)
        known_spans = [(km.start(), km.end()) for km in known_cjk_re.finditer(run)] if known_cjk_re is not None else []
        for n in (4, 3, 2):
            if run_len < n:
                continue
            for idx in range(run_len - n + 1):
                if any(s <= idx and idx + n <= e for s, e in known_spans):
                    continue
                gram = run[idx : idx + n]
                if gram in known or gram in _CJK_STOPWORDS:
                    continue
                cjk_counts[gram] += 1
    # Suppress CJK substrings strictly dominated by a longer CJK n-gram with equal or greater count
    cjk_raw = [(t, cnt) for t, cnt in cjk_counts.items() if cnt >= 2]
    cjk_raw.sort(key=lambda x: (-x[1], -len(x[0]), x[0]))
    accepted_cjk: list[tuple[str, int]] = []
    for gram, cnt in cjk_raw:
        if any(gram in longer and l_cnt >= cnt for longer, l_cnt in accepted_cjk):
            continue
        accepted_cjk.append((gram, cnt))
        counts[gram] = cnt
    candidates = [{"term": tok, "count": cnt} for tok, cnt in counts.most_common(100) if cnt >= 2]
    payload = {"status": "OK", "batch_id": args.batch, "candidate_count": len(candidates), "candidates": candidates}
    c.atomic_write_json(out_p, payload, allowed_root=nd)
    return payload

def active_style_lines(text: str):
    """Keep legacy untagged guidance. Exclude inactive bullets with their continuations."""
    muted_indent = None
    visible = re.sub(r"(\x60{3,}.*?\x60{3,}|\x60[^\x60\n]*\x60|~~~.*?~~~)|<!--.*?-->",
                     lambda m: m[1] or "", text, flags=re.DOTALL)
    for line in visible.splitlines():
        indent = len(line) - len(line.lstrip())
        if muted_indent is not None:
            if indent > muted_indent:
                continue
            if indent == muted_indent and line.strip() and not re.match(r"^\s*(?:[-*+]\s|\d+[.)]\s|#|\||\[(?:status|rule_id)\s*:)", line, re.I):
                continue
        status = re.search(r"\[status\s*:\s*([^\]]+)\]", line, re.I)
        if status and status[1].strip().casefold() != "active":
            muted_indent = indent
            continue
        muted_indent = None
        yield line


def _previous(nd, profile, state, first, *, whole_lines=False):
    if first <= 1:
        return ""
    try:
        piece = cm.reader_chapters(nd, profile, [first-1], edition_id=state["edition_id"])[0]
    except cm.UNTWError as exc:
        if exc.code not in {"READER_MISSING", "CHAPTER_ON_HOLD", "READER_DRAFT"}:
            raise
        return f"No verified previous reader for C{first-1}. Check this seam later."
    text = piece.raw_bytes.decode()
    return _context_tail(text) if whole_lines else text[-1600:]


def _radar_rows(path):
    if path.suffix.lower() != ".jsonl":
        yield from _read_rows(path)
        return
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line.strip():
                yield vs.strict_json_loads(line)


def _read_rows(path):
    raw = cm.read_utf8_strict(path)
    try:
        doc = vs.strict_json_loads(raw)
    except ValueError:
        return [vs.strict_json_loads(s) for s in raw.splitlines() if s.strip()]
    return doc if isinstance(doc,list) else [doc]


def _brief(nd,bd,state):
    """Use current style. Only read pinned briefs for historical deliveries."""
    canon = "\n".join(RULE_TAG_STRIP_RE.sub("",line) for line in active_style_lines(cm.read_utf8_strict(nd/"CANON_STYLE.md")))
    name = state.get("delivery_id")
    if state.get("raw0_origin") == "manual" or not cm.pinned_delivery(state):
        return canon
    if name:
        folder = cm.assert_no_junction_escape(bd/"deliveries"/cm.validate_safe_id(name,"delivery"),bd)
        roots = [folder]
    else:
        roots = [bd,*sorted((bd/"deliveries").glob("*"))]
    adapter = state.get("w3_adapter")
    if not name and state.get("source_clean_sha") and not (bd/"RAW0.txt").exists():
        # An unbound delivery from a previous lane is not a current assignment.
        return canon
    leaves = ("W3_DIRECT_BRIEF.md","STYLE.yaml","TRANSLATOR_BRIEF.md","style_brief.md")
    if adapter:
        leaves = {"agent_direct": leaves[:1], "tbl": leaves[1:2]}.get(adapter, leaves[2:])
    for leaf in leaves:
        options = {}
        for root in roots:
            file = cm.assert_no_junction_escape(root/leaf,bd)
            if file.is_file():
                options[cm.read_utf8_strict(file)] = file
        if len(options)>1:
            raise cm.UNTWError(cm.EXIT_CONFLICT,"AMBIGUOUS_BRIEF",str(list(options.values())))
        if options:
            body = next(iter(options))
            digest = state.get("delivery_files",{}).get(leaf)
            if digest and cm.sha256_file(options[body])!=digest and not (bd/"RAW0.txt").exists():
                raise cm.UNTWError(cm.EXIT_CONFLICT,"DELIVERY_CHANGED","Verify the revised delivery before assigning new work")
            body = "\n".join(RULE_TAG_STRIP_RE.sub("",line) for line in active_style_lines(body))
            missing = [line for line in canon.splitlines() if line.strip() and line.strip() not in body]
            return body + ("\n\n## Current book guidance, check conflicts\n"+"\n".join(missing) if missing else "")
    if name and not (bd/"RAW0.txt").exists() and (adapter == "agent_direct" or any(leaf in state.get("delivery_files", {}) for leaf in leaves)):
        raise cm.UNTWError(cm.EXIT_CONFLICT, "DELIVERY_MISSING", f"Missing pinned brief in {folder}")
    return canon


def _compact_mode(chunk):
    if "pack_mode" not in chunk:
        return False
    if chunk["pack_mode"] not in ("compact_v1", "compact_v2"):
        raise cm.UNTWError(cm.EXIT_CONFLICT,"UNKNOWN_PACK_MODE",str(chunk["pack_mode"]))
    return True


def _window_glossary(terms,watchlist,text,*,compact=False,debt=None,risky=None,legacy=False):
    from core.workflow.helpers.terms import forms, watch_matches_term, sense_notes, term_matches_in_text as present
    hits = active_projected_terms(terms,source_text=text,include_branch_c=True)
    hits.sort(key=lambda term:-max(len(s) for s in forms(term) if present(s,text)))
    rows, seen = [], set()
    watches = []
    for item in normalize_watch(watchlist):
        if item not in watches:
            watches.append(item)
    longer = set()
    if risky is not None:
        # Look only at actual hit forms, not at the number of entries in Master.
        import unicodedata as _ud
        all_hits = {word for term in hits for word in forms(term) if present(word,text)}
        longer = {word for word in all_hits if any(word != other and word in other for other in all_hits)}
        hit_cids = {term.get("canonical_id") for term in hits if term.get("canonical_id")}
        folded_text = _ud.normalize("NFKC", text).casefold()
        for term in terms:
            if not isinstance(term, dict) or term.get("decision_status") == "deprecated":
                continue
            cid = term.get("canonical_id")
            if not cid or cid in hit_cids:
                continue
            for word in forms(term):
                fw = _ud.normalize("NFKC", word).casefold()
                if fw and present(fw, folded_text):
                    risky.add(cid)
                    break
    for term in hits:
        matched = [word for word in forms(term) if present(word,text)]
        cid = term.get("canonical_id")
        if risky is not None and cid and (
                term.get("decision_status","approved") != "approved" or term.get("needs_research")
                or w2_open_note(display_note(term)) or term.get("uses")
                or term.get("scope", "global") != "global" or term.get("deprecated_targets")
                or term.get("ordinary_senses_note") or term.get("condition") or term.get("context_condition")
                or len(term.get("senses") or []) > 1 or term.get("negative_guards")
                or any(word != term["source"] or word in longer or len(word) == 1 for word in matched)):
            risky.add(cid)
        if compact:
            term = compact_term(term) if legacy else window_term(term)
        label = " | ".join(v for v in forms(term) if not compact or present(v,text))
        mode = term.get("decision_status","approved")
        meta = [str(term[k]) for k in ("canonical_id","scope","gender","remark","nicknames","ordinary_senses_note","witness","source_context_short","condition","context_condition","pronouns","address_notes","voice","usage_note") if term.get(k)]
        linked = [(i,item) for i,item in enumerate(watches) if watch_matches_term(item, term)]
        for i,item in linked:
            seen.add(i)
            other = item.get("expected_target")
            if other and other!=term["target"]:
                meta.append("conflicting targets, compare scene · "+other)
            meta.extend(str(item[k]) for k in ("branch","remark","ordinary_senses_note","condition","context_condition","witness","source_context_short") if item.get(k))
        conditional = linked or mode.startswith("branch_") or term.get("scope")=="contextual" or any(
            term.get(k) for k in ("condition","context_condition","uses"))
        if debt is not None and term.get("canonical_id") and w2_open_note(display_note(term)):
            debt.add(term["canonical_id"])
        if not conditional and mode=="approved":
            hidden = ("global","unknown")
            meta = [str(term[k]) for k in ("gender","scope","remark","nicknames","ordinary_senses_note","source_context_short","pronouns","address_notes","voice","usage_note")
                    if term.get(k) and (k not in ("gender","scope") or term[k] not in hidden)]
            if term.get("canonical_id") and has_unresolved_remark(display_note(term)):
                meta.insert(0, term["canonical_id"])
            mode = ""
        if term.get("locked") and not any("ceo_lock" in x.casefold() for x in meta):
            meta.append("CEO_LOCK")
        meta = list(dict.fromkeys(v.strip() for v in [*meta,*sense_notes(term)]))
        lead = "only in the intended sense →" if conditional else "→"
        if risky is not None and cid and not conditional and not mode:
            rows.append(f"{cid} {label}→{term['target']}" + "".join(" · "+x for x in meta if x != cid))
        else:
            rows.append(f"- {label} {lead} {term['target']}"+"".join(" · "+x for x in [mode,*meta] if x))
    for i,item in enumerate(watches):
        matched = [s for s in forms(item) if present(s,text)]
        if i not in seen and matched:
            rows.append(f"- [{item.get('branch','?')}] {' | '.join(matched)} · {item.get('expected_target','')} · "
                        f"{item.get('remark','')} {item.get('ordinary_senses_note','')} {item.get('condition') or item.get('context_condition','')} {item.get('witness','')} {item.get('source_context_short','')}")
            seen.add(i)
    return rows,len(hits),len(seen)


def _authority(nd):
    from core.workflow.helpers.terms import load_cast
    from core.workflow.helpers.terms import validate_master
    doc = cm.read_json_file(cm.assert_no_junction_escape(nd/"MASTER_GLOSSARY.json",nd))
    if doc.get("schema_version")==2:
        cast = load_cast(nd)
        errors = validate_master(nd.parent.parent, nd, doc, cast=cast)
        if errors:
            raise cm.UNTWError(cm.EXIT_USAGE,"INVALID_AUTHORITY",str(errors[:3]))
        doc["_cast"] = cast  # ephemeral authority snapshot, never persisted
    return doc


def _cast_lines(nd,master,state,chapters,text,parts,first_line=1,profile=None,tail="",*,legacy=False,projected=None):
    from core.workflow.helpers.terms import relations_for
    if master.get("schema_version")!=2:
        return []
    first = chapters[0]
    if first-1 in parts:
        tail = parts[first-1].raw_bytes.decode()[-1600:]
    elif profile is not None and first > 1 and first_line == 1:
        tail = _previous(nd,profile,state,first)
    if first_line>1:
        tail = (tail + b"".join(parts[first].raw_bytes.splitlines(True)[:first_line-1]).decode())[-1600:]
    rows = relations_for(nd,master["terms"],state.get("edition_id"),chapters,text,tail,cast=master.get("_cast"))
    if legacy:
        return ["CAST " + json.dumps(r,ensure_ascii=False,separators=(",",":")) for r in rows]

    scene_terms = projected if projected is not None else project(master["terms"], state.get("edition_id"), chapters)
    all_by_cid = {t["canonical_id"]: t for t in scene_terms if t.get("canonical_id")}
    scene_text = (tail + "\n" + text) if tail else text
    matched_by_cid = {
        t["canonical_id"]: t
        for t in active_projected_terms(scene_terms, source_text=scene_text, include_branch_c=True)
        if t.get("canonical_id")
    }

    def label_term(t):
        g = t.get("gender")
        return f"{t['target']} ({g})" if g and g not in ("unknown", "not_applicable") else t["target"]

    def fmt_side(data):
        out = []
        name = data.get("name")
        if name:
            out.append(f"name={name}")
        raw_ids = data.get("ids") or []
        if raw_ids:
            source_map = matched_by_cid if any(cid in matched_by_cid for cid in raw_ids) else all_by_cid
            matched = list(dict.fromkeys((source_map[cid]["target"], label_term(source_map[cid])) for cid in raw_ids if cid in source_map))
            if matched:
                if name and len(matched) == 1 and matched[0][0] == name:
                    out[-1] = f"name={matched[0][1]}"
                else:
                    out.append(" / ".join(dict.fromkeys(lbl for _, lbl in matched)))
            else:
                out.append(f"ids={raw_ids}")
        for k, v in data.items():
            if k not in ("name", "ids") and v not in (None, "", [], {}):
                out.append(f"{k}={v}")
        return " ".join(out)

    def fields(data):
        return " ".join(f"{k}={v}" for k,v in data.items() if v not in (None, "", [], {}))
    def render(edge):
        extra = {k:v for k,v in edge.items() if k not in ("id","from","to","from_ch","through_ch")}
        line = (f"CAST {edge['id']} C{edge['from_ch']}–{edge['through_ch'] or '*'} "
                f"{fmt_side(edge['from'])} → {fmt_side(edge['to'])} · {fields(extra)}")
        return " ".join(line.splitlines())
    return [render(edge) for edge in rows]


def _watch(bd):
    path = cm.assert_no_junction_escape(bd/"staging"/"w2_decisions.json",bd)
    return cm.read_json_file(path).get("w4_watchlist",[]) if path.exists() else []


def cmd_slice_window(workspace,args):
    nd = cm.get_novel_dir(workspace,args.novel)
    bd = cm.get_batch_dir(cm.get_novel_dir(workspace,args.novel),args.batch)
    profile = cm.load_novel_profile(workspace,nd)
    state = cm.load_batch_state(workspace,bd)
    wanted = cm.parse_chapter_selection(args.chapters)
    out = cm.new_output(args.out_dir,bd/"staging",workspace,novel_id=nd.name)
    src = cm.indexed_chapters(cm.read_bytes_strict(bd/"SOURCE_CLEAN.txt"),profile,"source")
    if any(n not in state["active_chapters"] or n not in src for n in wanted):
        raise cm.UNTWError(cm.EXIT_CONFLICT,"CHAPTER_NOT_IN_BATCH",str(wanted))
    rows = {}
    from core.workflow.helpers.terms import forms, term_matches_in_text as matches, term_text
    w4 = args.mode in ("w4-semantic","w4-native","w4-verify")
    target = {}
    snapshot = {}
    debt = set() if args.mode=="w2-source" else None
    risky = set() if debt is not None else None
    if w4:
        draft = cm.read_bytes_strict(cm.w4_target(bd))
        target = cm.indexed_chapters(draft, profile)
        snapshot["draft_sha256"] = cm.sha256_bytes(draft)
    scope = cm.draft_scope(bd) if w4 else None
    if scope is not None and not set(wanted) <= scope:
        raise cm.UNTWError(cm.EXIT_CONFLICT,"CHAPTER_OUT_OF_W4_SCOPE",str(sorted(set(wanted)-scope)))
    if w4 and not set(wanted)<=set(target):
        raise cm.UNTWError(cm.EXIT_CONFLICT,"READER_MISSING",str(wanted))
    def write_window(pack, order):
        out.mkdir(parents=True,exist_ok=False)
        data = cm.dump_json_bytes(pack) if getattr(args,"debug_json",False) else b""
        if data:
            cm.atomic_write_bytes(out/"window.json",data,expected_before=None)
        if pack.get("risky_old_hits"):
            sources = {t["canonical_id"]: t["source"] for t in terms}
            pack = dict(pack, risky_old_hits=[f"{k}({sources[k]})" for k in pack["risky_old_hits"]])
        body = cm.scene_text(pack,numbered=args.mode in ("w4-semantic","w4-native")).encode()
        parts = cm.read_parts(out,body)
        return dict(read_parts=parts,out=str(out/"window.json") if data else parts[0],chapters=order,
                    mode=args.mode,size_bytes=len(data) if data else len(body),json_bytes=len(data),
                    reading_bytes=len(body),text_chars=len((data or body).decode()),**snapshot)
    if args.mode=="w4-verify":
        from core.workflow.helpers import review
        review.require(getattr(args,"draft_sha",None)==snapshot["draft_sha256"], "Use the current draft SHA")
        review.require(len(wanted)==1 and getattr(args,"lines",None), "Select one chapter and --lines")
        return write_window(review.verify_slice(src,target,wanted[0],cm.parse_chapter_selection(args.lines)),wanted)
    if args.mode=="w4-native":
        order = [n for n in target if n in set(wanted)]
        pack = dict(guidance='Read all target text in order. Open parts together. Resume cutoffs. Report last continuous part and line, gaps. Cite chapter, line and quote for awkward wording, repetition, address, gender or logic. Explain how odd terms, jokes, units or editorial residue read. Do not edit or invent names.',
                    chapters={n:dict(target=target[n].raw_bytes.decode(),target_line=target[n].start_line) for n in order})
        return write_window(pack,order)
    master = _authority(nd)
    terms = master["terms"]
    records = scoped_notes(cm.read_negative_keep(workspace,nd),state,wanted)
    watch = [] if master.get("schema_version")==2 else state["w4_watchlist"] if "w4_watchlist" in state else _watch(bd)
    for n in wanted:
        s = src[n]
        row = rows[n] = dict(source=s.raw_bytes.decode(),source_line=s.start_line)
        if w4:
            part = target[n]
            row.update(target=part.raw_bytes.decode(),target_line=part.start_line,
                       protected=cm.protected_spans(records,part))
        context = list(review_terms(terms,state.get("edition_id"),n)) if w4 else project(terms,state.get("edition_id"),[n])
        row["terms"] = _window_glossary(context,watch,row["source"],compact=True,debt=debt,risky=risky)[0]
        prior = _previous(nd,profile,state,n) if n-1 not in src else ""
        cast_text = row["source"] + "\n" + row["target"] if w4 else row["source"]
        row["terms"].extend(_cast_lines(nd,master,state,[n],cast_text,src,tail=prior,projected=context))
        if w4:
            names = target_context(context, row["target"], profile)
            for term in context:
                for old in old_names(term, row["target"], names):
                    row["terms"].append(f"Check earlier form {old} · {term['source']} → {term['target']} · {display_note(window_term(term))}")
                labels = [term["target"], *(u["target"] for u in term.get("uses",[]))]
                if any(matches(v,row["target"]) for v in labels if v) and not any(matches(v,row["source"]) for v in forms(term)):
                    hint = "Compare target in context · "+term["source"]+" → "+term["target"]+" "+display_note(window_term(term))
                    if hint not in row["terms"]:
                        row["terms"].append(hint)
            row["exceptions"] = scoped_notes(records,state,[n])
        if n-1 not in wanted:
            if n-1 in src:
                row["context_only"] = src[n-1].raw_bytes.decode()[-1600:]
            else:
                row["context_only"] = prior
    def paths():
        for root in (bd,bd/"staging",nd):
            for name in ("w3_newterms_merged.json","W1_NOTES.md","DOMAIN_ERRORS_AND_LORE.md"):
                if name=="w3_newterms_merged.json" and (state.get("raw0_origin")=="manual" or not state.get("w3_merged_sha") or root!=bd/"staging"):
                    continue
                file = cm.assert_no_junction_escape(root/name,nd)
                if file.is_file():
                    yield str(file)
    pack = dict(chapters=rows, references=list(paths()),guidance=_brief(nd,bd,state))
    occurrences = {}
    for number, row in rows.items():
        for value in row["terms"]:
            occurrences.setdefault(value, set()).add(number)
    shared = {v: i for i,v in enumerate(v for v,ids in occurrences.items() if len(ids)>1)}
    if shared:
        pack["shared_terms"] = list(shared)
        for row in rows.values():
            row["terms"] = [shared.get(v,v) for v in row["terms"]]
    pack["chapters"] = pack.pop("chapters")
    if risky:
        pack["risky_old_hits"] = sorted(risky)
    if debt:
        pack["legacy_verify_ids"] = sorted(debt)
    if args.radar:
        data = _radar_rows(cm.check_input_path(args.radar, workspace, novel_id=nd.name))
        pack["radar"] = [r for r in data if r.get("chapter_id") in wanted]
    if debt is not None:
        snapshot["legacy_verify_ids"] = sorted(debt)
        snapshot["risky_old_hits"] = sorted(risky)
    return write_window(pack,wanted)


_RETIRED_CONFIG_KEYS = frozenset({
    "default_w3_lane",
    "default_w3_adapter",
    "w3_lane",
    "w3_adapter",
    "no_ask_lane",
})


def _novel_lifecycle_status(profile: dict[str, Any]) -> str:
    val = profile.get("lifecycle_status")
    return val if val in ("active", "completed", "archived") else "active"


def _batch_busy_reasons(bd: Path, state: dict[str, Any]) -> list[str]:
    """Return concrete unfinished-work blockers. Historical validated chunk lists are NOT busy."""
    reasons: list[str] = []
    stage = state.get("stage")
    if stage == "CLOSED":
        return reasons
    if (bd / "staging" / "W4.txt").exists():
        reasons.append(f"w4_draft:{bd.name}")
    chunks = state.get("w3_chunks") if isinstance(state.get("w3_chunks"), list) else []
    unfinished = [c.get("chunk_id") for c in chunks if isinstance(c, dict) and c.get("status") != "validated"]
    if unfinished:
        reasons.append(f"unfinished_chunks:{bd.name}:{len(unfinished)}")
    if stage in ("W2", "W3") and (bd / "RAW0.txt").exists():
        reasons.append(f"raw0_pending:{bd.name}")
    return reasons


def _clean_config(workspace: Path, args: Any) -> dict[str, Any]:
    """Remove retired lane/adapter config keys for authorized scope with diff & immutable backup."""
    import io, zipfile
    novel_arg = getattr(args, "novel", None)
    nd = cm.get_novel_dir(workspace, novel_arg) if novel_arg else None
    include_prefs = bool(getattr(args, "include_user_prefs", False))
    apply = bool(getattr(args, "apply", False))

    def _run() -> dict[str, Any]:
        prof_orig_bytes: bytes | None = None
        prof_doc: dict[str, Any] = {}
        pp: Path | None = None
        removed_profile: dict[str, Any] = {}
        if nd is not None:
            pending = [str(p) for p in cm.pending_intents(nd)]
            if pending:
                raise cm.UNTWError(cm.EXIT_CONFLICT, "WAL_PENDING", f"Resolve pending WAL intents before cleaning config: {pending[:5]}")
            pp = cm.assert_no_junction_escape(nd / "NOVEL_PROFILE.json", nd)
            prof_orig_bytes = cm.read_bytes_strict(pp) if pp.is_file() else None
            prof_doc = cm.read_json_file(pp) if pp.is_file() else {}
            if not isinstance(prof_doc, dict):
                raise cm.UNTWError(cm.EXIT_CONFLICT, "INVALID_NOVEL_PROFILE", str(pp))
            removed_profile = {k: prof_doc[k] for k in sorted(_RETIRED_CONFIG_KEYS) if k in prof_doc}

        prefs_path = cm.assert_no_junction_escape(workspace / "user_config" / "USER_PREFERENCES.json", workspace)
        if prefs_path.is_symlink() or (prefs_path.exists() and (not prefs_path.is_file() or prefs_path.lstat().st_nlink != 1)):
            raise cm.UNTWError(cm.EXIT_CONFLICT, "UNSAFE_USER_PREFERENCES", str(prefs_path))
        prefs_exists = prefs_path.is_file()
        prefs_orig_bytes = cm.read_bytes_strict(prefs_path) if prefs_exists else None
        prefs_doc = cm.read_json_file(prefs_path) if prefs_exists else {}
        if prefs_exists and not isinstance(prefs_doc, dict):
            raise cm.UNTWError(cm.EXIT_CONFLICT, "INVALID_USER_PREFERENCES", str(prefs_path))
        prefs_top_keys = sorted(k for k in _RETIRED_CONFIG_KEYS if k in prefs_doc) if prefs_exists else []
        nprefs_all = prefs_doc.get("novel_prefs") if (prefs_exists and isinstance(prefs_doc.get("novel_prefs"), dict)) else {}
        matched_np_key = (
            (nd.name if nd.name in nprefs_all else next((k for k in nprefs_all if k.casefold() == nd.name.casefold()), None))
            if (nd is not None and isinstance(nprefs_all, dict))
            else None
        )
        novel_prefs_entry = nprefs_all.get(matched_np_key) if matched_np_key is not None else None
        prefs_novel_keys = sorted(k for k in _RETIRED_CONFIG_KEYS if isinstance(novel_prefs_entry, dict) and k in novel_prefs_entry)

        orphan_entries: dict[str, dict[str, Any]] = {}
        if nd is None and include_prefs and prefs_exists and isinstance(nprefs_all, dict):
            novels_root = workspace / "novels"
            existing_ids = {
                p.name.casefold()
                for p in (novels_root.iterdir() if novels_root.is_dir() and not novels_root.is_symlink() else [])
                if p.is_dir() and p.name != "_template" and not p.is_symlink()
            }
            for nid, entry in sorted(nprefs_all.items()):
                if nid.casefold() in existing_ids or not isinstance(entry, dict):
                    continue
                okeys = {k: entry[k] for k in sorted(_RETIRED_CONFIG_KEYS) if k in entry}
                if okeys:
                    orphan_entries[nid] = okeys

        removed_prefs: dict[str, Any] = {}
        removed_novel_prefs: dict[str, Any] = {}
        skipped_user_prefs: dict[str, Any] | None = None
        if include_prefs and prefs_exists:
            removed_prefs = {k: prefs_doc[k] for k in prefs_top_keys}
            if isinstance(novel_prefs_entry, dict):
                removed_novel_prefs = {k: novel_prefs_entry[k] for k in prefs_novel_keys}
        elif prefs_top_keys or prefs_novel_keys:
            skipped_user_prefs = {
                "user_prefs_keys": prefs_top_keys,
                "novel_prefs_keys": prefs_novel_keys,
                "requires_flag": "--include-user-prefs",
            }

        has_changes = bool(removed_profile or removed_prefs or removed_novel_prefs or orphan_entries)
        res: dict[str, Any] = {
            "status": ("PREVIEW" if has_changes else "NOOP") if not apply else ("CLEANED" if has_changes else "NOOP"),
            "novel_id": nd.name if nd is not None else None,
            "clean_config": True,
            "lifecycle_status": _novel_lifecycle_status(prof_doc) if nd is not None else None,
            "written": False,
            "removed_profile_keys": sorted(removed_profile),
            "removed_prefs_keys": sorted(removed_prefs),
            "removed_novel_prefs_keys": sorted(removed_novel_prefs),
            "diff": {
                "novel_profile": removed_profile,
                "user_prefs": removed_prefs,
                "novel_prefs": removed_novel_prefs,
            },
        }
        if orphan_entries:
            res["removed_orphan_novel_prefs"] = {nid: sorted(keys) for nid, keys in orphan_entries.items()}
            res["diff"]["orphan_novel_prefs"] = orphan_entries
        if skipped_user_prefs:
            res["skipped_user_prefs"] = skipped_user_prefs
        if not apply or not has_changes:
            return res

        backups: dict[str, str] = {}
        # Verify USER_PREFERENCES pre-image under system lock BEFORE committing NOVEL_PROFILE to avoid partial commits.
        if (removed_prefs or removed_novel_prefs or orphan_entries) and prefs_orig_bytes is not None:
            if cm.read_bytes_strict(prefs_path) != prefs_orig_bytes:
                raise cm.UNTWError(cm.EXIT_CONFLICT, "USER_PREFERENCES_CHANGED", "USER_PREFERENCES.json changed during clean-config")

        if removed_profile and nd is not None and pp is not None and prof_orig_bytes is not None:
            new_prof = {k: v for k, v in prof_doc.items() if k not in removed_profile}
            new_prof_bytes = cm.dump_json_bytes(new_prof)
            archive = cm.assert_no_junction_escape(nd / "history" / f"clean_config_{cm.sha256_bytes(prof_orig_bytes)[:16]}.zip", nd)
            archive.parent.mkdir(parents=True, exist_ok=True)
            if not archive.exists():
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
                    z.writestr("NOVEL_PROFILE.json", prof_orig_bytes)
                cm.atomic_write_bytes(archive, buf.getvalue(), allowed_root=nd, expected_before=None)
            with zipfile.ZipFile(io.BytesIO(cm.read_bytes_strict(archive))) as z:
                if z.read("NOVEL_PROFILE.json") != prof_orig_bytes:
                    raise cm.UNTWError(cm.EXIT_CONFLICT, "BACKUP_MISMATCH", "NOVEL_PROFILE backup mismatch")
            cm.commit_files(
                nd,
                nd / "history",
                operation="clean_config",
                targets=[(pp, new_prof_bytes)],
                expected_before={pp: cm.sha256_bytes(prof_orig_bytes)},
            )
            if cm.read_bytes_strict(pp) != new_prof_bytes:
                raise cm.UNTWError(cm.EXIT_CONFLICT, "READBACK_MISMATCH", "NOVEL_PROFILE readback mismatch")
            backups["novel_profile"] = str(archive)

        if (removed_prefs or removed_novel_prefs or orphan_entries) and prefs_orig_bytes is not None:
            live_bytes = cm.read_bytes_strict(prefs_path)
            if live_bytes != prefs_orig_bytes:
                raise cm.UNTWError(cm.EXIT_CONFLICT, "USER_PREFERENCES_CHANGED", "USER_PREFERENCES.json changed during clean-config")
            new_prefs = dict(prefs_doc)
            for k in removed_prefs:
                new_prefs.pop(k, None)
            if (removed_novel_prefs or orphan_entries) and isinstance(new_prefs.get("novel_prefs"), dict):
                np_copy = dict(new_prefs["novel_prefs"])
                if removed_novel_prefs and matched_np_key is not None and isinstance(np_copy.get(matched_np_key), dict):
                    np_copy[matched_np_key] = {k: v for k, v in np_copy[matched_np_key].items() if k not in removed_novel_prefs}
                for nid, okeys in orphan_entries.items():
                    if isinstance(np_copy.get(nid), dict):
                        np_copy[nid] = {k: v for k, v in np_copy[nid].items() if k not in okeys}
                new_prefs["novel_prefs"] = np_copy
            new_prefs_bytes = cm.dump_json_bytes(new_prefs)
            bak_path = cm.assert_no_junction_escape(
                workspace / "user_config" / "backups" / f"clean_config_{cm.sha256_bytes(prefs_orig_bytes)[:16]}.json",
                workspace,
            )
            bak_path.parent.mkdir(parents=True, exist_ok=True)
            if not bak_path.exists():
                cm.atomic_write_bytes(bak_path, prefs_orig_bytes, allowed_root=workspace, expected_before=None)
            if cm.read_bytes_strict(bak_path) != prefs_orig_bytes:
                raise cm.UNTWError(cm.EXIT_CONFLICT, "BACKUP_MISMATCH", "USER_PREFERENCES backup mismatch")
            cm.atomic_write_bytes(
                prefs_path,
                new_prefs_bytes,
                allowed_root=workspace,
                expected_before=cm.sha256_bytes(prefs_orig_bytes),
            )
            if cm.read_bytes_strict(prefs_path) != new_prefs_bytes:
                raise cm.UNTWError(cm.EXIT_CONFLICT, "READBACK_MISMATCH", "USER_PREFERENCES readback mismatch")
            backups["user_preferences"] = str(bak_path)

        res["written"] = True
        res["backups"] = backups
        return res

    sys_ctx = cm._os_lock.acquire_stable_lock(cm.get_system_lock_path(workspace), op="clean_config") if (apply and include_prefs) else contextlib.nullcontext()
    novel_ctx = cm.novel_commit_lock(nd) if (apply and nd is not None) else contextlib.nullcontext()
    try:
        with sys_ctx, novel_ctx:
            return _run()
    except cm._os_lock.LockBusyError as exc:
        raise cm.UNTWError(cm.EXIT_LOCK_BUSY, "SYSTEM_LOCK_BUSY", str(exc)) from exc


def cmd_migrate_novel(workspace,args):
    """Migrate one selected novel. The verified archive retains the exact v1 snapshots."""
    clean_cfg = bool(getattr(args, "clean_config", False))
    include_prefs = bool(getattr(args, "include_user_prefs", False))
    patch_file = getattr(args, "patch_file", None)
    if clean_cfg and patch_file:
        raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_ARGS", "Cannot combine --clean-config with --patch-file")
    if include_prefs and not clean_cfg:
        raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_ARGS", "--include-user-prefs requires --clean-config")
    if clean_cfg:
        if not getattr(args, "novel", None) and not include_prefs:
            raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_ARGS", "--novel or --include-user-prefs is required with --clean-config")
        return _clean_config(workspace, args)
    if not getattr(args, "novel", None):
        raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_ARGS", "--novel is required for Master migration")
    import io, zipfile
    from core.workflow.helpers.terms import sparse, validate_master, next_id
    from core.workflow.helpers.terms import watch_matches_term

    nd = cm.get_novel_dir(workspace,args.novel)
    def require(ok, message):
        if not ok:
            raise cm.UNTWError(cm.EXIT_CONFLICT,"MIGRATION_REVIEW",str(message))

    def member(rel):
        return cm.assert_no_junction_escape(nd/rel,nd)

    with cm.novel_commit_lock(nd) if args.apply else contextlib.nullcontext():
        mp = member("MASTER_GLOSSARY.json")
        cp = member("CAST_RELATIONS.json")
        doc = cm.read_json_file(mp)
        require(doc.get("novel_id")==nd.name,mp)
        if doc.get("schema_version")==2:
            errors = validate_master(workspace, nd, doc)
            require(not errors,errors[:3])
            return dict(status="NOOP",novel_id=nd.name,written=False)
        pending = [str(p) for p in cm.pending_intents(nd)]
        require(not pending, f"Resolve pending WAL intents before migration: {pending[:5]}")
        require(doc.get("schema_version")==1 and not os.path.lexists(cp),"Expected v1 with no independent CAST")
        files = {member(k):None for k in ("MASTER_GLOSSARY.json","CANON_STYLE.md","DOMAIN_ERRORS_AND_LORE.md","NOVEL_PROFILE.json")}
        before = {p:cm.read_bytes_strict(p) for p in files}
        require(cm.read_json_file(mp)==doc,"Master changed while reading")
        raw = doc["terms"]
        terms = live_glossary(doc)["terms"]
        for old,t in zip(raw,terms):
            if old.get("authority_tier")=="ceo_locked" or old.get("target_lock")=="ceo_lock":
                t["locked"] = True
            if t.get("decision_status","").startswith("branch_"):
                note = t.get("remark") or t.get("source_context_short")
                if note:
                    t["usage_note"] = note
                    if t.get("remark")==note:
                        t.pop("remark")
        result = dict(status="PREVIEW",novel_id=nd.name,source_terms=len(raw),
                      locked=sum(bool(t.get("locked")) for t in terms),written=False)
        changes, history, review = {}, [], []
        for bd in sorted(member("batches").iterdir()) if member("batches").is_dir() else ():
            bp = member(bd/"BATCH_STATE.json")
            if not bp.is_file():
                continue
            state = cm.read_json_file(bp)
            require(state.get("novel_id")==nd.name and state.get("batch_id")==bd.name,bp)
            watches = state["w4_watchlist"] if "w4_watchlist" in state else _watch(bd)
            history.extend((state["batch_id"],w) for w in watches)
            if state.get("stage") not in ("W2","W3"):
                busy = _batch_busy_reasons(bd, state)
                require(not busy, f"Finish active work before migration: {busy}")
                continue
            busy = _batch_busy_reasons(bd, state)
            require(not busy, f"Finish assigned chunks or reconcile the delivery first: {bd.name} ({', '.join(busy)})")
            if state.get("delivery_id") or state.get("delivery_files"):
                pins = state.get("delivery_files",{})
                require(state.get("w3_adapter")=="agent_direct" and state.get("delivery_id")=="w2_tbl_preview"
                        and set(pins)=={"SOURCE_CLEAN.txt","STYLE.yaml","BATCH_GLOSSARY.json"}
                        and pins["SOURCE_CLEAN.txt"]==state.get("source_clean_sha"),"Previously issued delivery: "+bd.name)
                for k,digest in pins.items():
                    path = member(bd/k if k=="SOURCE_CLEAN.txt" else bd/"deliveries"/k)
                    require(cm.sha256_file(path)==digest,"Changed preview: "+k)
                state.pop("delivery_files")
                state.pop("delivery_id")
                result["detached_preview"] = bd.name
            if watches:
                ch = state["active_chapters"]
                for w0 in normalize_watch(watches,strict=True):
                    hits = [t for t in terms if watch_matches_term(w0,t)]
                    note = w0["ordinary_senses_note"]
                    wanted = w0["expected_target"]
                    src = w0["term_source"]
                    if len(note)==240:
                        review.append(dict(source=src,check="note boundary"))
                    if not hits:
                        require(w0["branch"]=="C","Reconcile unbound B: "+src)
                        terms.append(dict(canonical_id=next_id(terms,nd.name),source=src,
                                          source_variants=w0.get("source_variants",[]),target=wanted,
                                          decision_status="branch_c_watchlist",category="term.general",scope="arc",
                                          usage_note=note,provenance=bd.name,uses=[dict(edition_id=state["edition_id"],
                                          from_chapter=min(ch),through_chapter=max(ch),target=wanted)]))
                    else:
                        require(len(hits)==1,"Resolve ambiguous identity: "+src)
                        term = hits[0]
                        if wanted!=term["target"] or note not in term.get("usage_note",""):
                            review.append(dict(source=src,id=term["canonical_id"],check="compare historical decision"))
                            rule = dict(edition_id=state["edition_id"],from_chapter=min(ch),through_chapter=max(ch),
                                        condition=note,target=wanted)
                            if rule not in term.get("uses",[]):
                                require(not term.get("locked"),"Locked: "+term["canonical_id"])
                                term.setdefault("uses",[]).append(rule)
            if "w4_watchlist" in state or bd.name==result.get("detached_preview"):
                before[bp]=cm.read_bytes_strict(bp)
                state.pop("w4_watchlist",None)
                changes[bp]=cm.dump_json_bytes(state)
        result.update(watch_count=len(history),added=len(terms)-len(raw),review=review)
        patch = cm.read_json_file(cm.check_input_path(args.patch_file,workspace,novel_id=nd.name)) if args.patch_file else {}
        require(isinstance(patch,dict) and set(patch)<={"terms","relations","canon_style","domain_errors","profile_notes"},"Unexpected patch fields")
        known = {t["canonical_id"]:t for t in terms}
        changed = set()
        for row in patch.get("terms",[]):
            require(isinstance(row,dict) and set(row)<={"canonical_id","voice","usage_note","uses","senses"},"Invalid term correction")
            key = row.get("canonical_id")
            require(key in known and key not in changed,key)
            changed.add(key)
            require(not known[key].get("locked") or not ({"uses","senses"} & row.keys()),"Locked: "+key)
            known[key].update(row)
        cast = dict(schema_version=1,novel_id=nd.name,relations=patch.get("relations",[]))
        dest = dict(doc,schema_version=2,updated_at=cm.utc_now_iso(),terms=[sparse(t) for t in terms])
        issues = validate_master(workspace,nd,dest,cast=cast)
        changes[mp] = _dump_one_record_per_line_json_bytes(dest)
        changes[cp] = _dump_one_record_per_line_json_bytes(cast)
        for field,filename in (("canon_style","CANON_STYLE.md"),("domain_errors","DOMAIN_ERRORS_AND_LORE.md")):
            if field in patch:
                require(isinstance(patch[field],str) and patch[field].strip(),field)
                changes[member(filename)]=patch[field].encode("utf-8")
        if "profile_notes" in patch:
            pp = member("NOVEL_PROFILE.json")
            require(isinstance(patch["profile_notes"],str),"Invalid profile notes")
            changes[pp]=cm.dump_json_bytes(dict(cm.read_json_file(pp),notes=patch["profile_notes"]))
        style = member("CANON_STYLE.md")
        result.update(issues=issues,master_bytes=len(changes[mp]),cast_count=len(cast["relations"]),
                      canon_bytes=len(changes.get(style,before[style])),qa_required=True)
        if not args.apply:
            return result
        require(not issues,issues[:10])
        # Write and read back one immutable copy before touching the working files.
        archive = member("history/migration_v1_"+cm.sha256_bytes(before[mp])[:16]+".zip")
        archive.parent.mkdir(parents=True,exist_ok=True)
        if not archive.exists():
            buf = io.BytesIO()
            with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
                for p,data in before.items():
                    z.writestr(p.relative_to(nd).as_posix(),data)
            cm.atomic_write_bytes(archive,buf.getvalue(),allowed_root=nd,expected_before=None)
        with zipfile.ZipFile(io.BytesIO(cm.read_bytes_strict(archive))) as z:
            require(len(z.namelist())==len(before) and all(
                z.read(p.relative_to(nd).as_posix())==data for p,data in before.items()),"Backup mismatch")
        expected = {p:cm.sha256_bytes(data) for p,data in before.items()}
        expected[cp] = None
        cm.commit_files(nd,nd/"history",operation="migrate_novel",targets=list(changes.items()),expected_before=expected)
        require(all(cm.read_bytes_strict(p)==data for p,data in changes.items()),"Migration readback mismatch")
        result.update(status="REVIEW",written=True,backup=str(archive),backup_sha256=cm.sha256_file(archive))
        return result


def _active_source_ids(terms):
    """Exact source or alias, with no guess when more than one active ID matches."""
    owners = {}
    for term in terms:
        if term.get("decision_status") == "deprecated":
            continue
        cid = term["canonical_id"]
        for form in {term["source"], *term.get("source_variants", [])}:
            if owners.setdefault(form, cid) != cid:
                owners[form] = None
    return owners


def _reader_preview(entries, issues, missing, vi=True):
    """Render the decisions, not the QA packet or the final Master."""
    def label(vn, en):
        return vn if vi else en

    def show(value):
        if isinstance(value, list):
            return ", ".join(map(show, value))
        if isinstance(value, dict):
            return " · ".join(f"{key} {show(v)}" for key, v in value.items())
        return str(value).replace("\n", " ").strip()

    groups = {}
    title = None
    for view, extra in entries:
        title = title or extra.get("preview_title")
        if "relation" in view:
            edge = view["relation"]
            def end(side):
                obj = edge[side]
                if not isinstance(obj, dict):
                    return "?"
                labels = [" / ".join(view["names"].get(k, [k])) for k in obj.get("ids", []) if isinstance(k, str)]
                return show(labels + (obj.get("triggers") or []))
            heading = label("Quan hệ và xưng hô", "Relationships and address")
            details = {k: v for k, v in edge.items() if k not in ("from", "to", "id", "op")}
            line = f"**{end('from')} → {end('to')}** · {show(details)}"
        else:
            row = view["decision"]
            proposal = view["proposal"]
            term = {**view.get("before", {}), **proposal, **extra, **row}
            action = row.get("decision") or row.get("resolution") or row.get("op")
            cat = str(term.get("category") or "").split(".")[-1]
            heading = {"character": label("Nhân vật", "Characters"), "person": label("Nhân vật", "Characters"),
                       "location": label("Địa danh", "Places"), "place": label("Địa danh", "Places"),
                       "organization": label("Tổ chức", "Organizations"), "skill": label("Năng lực", "Abilities"),
                       "ability": label("Năng lực", "Abilities")}.get(cat, label("Thuật ngữ", "Terms"))
            if action in ("watchlist", "discard", "drop", "reject", "skip", "source_error") or term.get("source_error") or (
                    term.get("branch") in ("B", "C") or str(term.get("decision_status")).startswith("branch_")):
                heading = label("Theo dõi và lỗi nguồn", "Watchlist and source issues")
            target = view.get("merged_label") or view.get("kept_target") or term.get("target") or "?"
            source = term.get("source_form") or term.get("source") or view["ref"]
            line = f"**{show(source)} → {show(target)}**"
            if action not in ("add", "new_term", "adjust_master", "update", "master_adjustment"):
                line += " · " + show(action or "?")
            variants = list(dict.fromkeys(v for obj in (proposal, row) for v in obj.get("source_variants") or []))
            for name, value in ((label("Chương", "Ch."), term.get("chapters") or term.get("chapter_id")),
                                (label("Giới tính", "Gender"), term.get("gender")),
                                (label("Biến thể", "Variants"), variants),
                                (label("Loại", "Dropped"), row.get("dropped_variants")),
                                (label("Phạm vi", "Scope"), term.get("uses") or term.get("scope")),
                                (label("Điều kiện", "Condition"), term.get("condition") or term.get("context_condition")),
                                (label("Ghi chú", "Note"), term.get("usage_note") or term.get("remark") or term.get("ordinary_senses_note")),
                                (label("Lỗi nguồn", "Source issue"), term.get("source_error")),
                                (label("Đối chiếu", "Evidence"), term.get("research_evidence"))):
                if value and value not in ("unknown", "global", "not_applicable"):
                    line += f" · {name} {show(value)}"
            status = term.get("research_status")
            if status:
                line += " · [" + {"no_wiki": label("Chưa có wiki", "No wiki"),
                                 "unreachable": label("Chưa truy cập được", "Not reachable")}.get(str(status), show(status)) + "]"
        groups.setdefault(heading, []).append("- " + line)
    lines = ["# " + (title or label("Duyệt tên và cách gọi", "Review names and forms of address")),
             label(f"{len(entries)} mục. Anh có thể nói “đồng ý” hoặc ghi chương và chỗ muốn đổi.",
                   f"{len(entries)} entries. Approve or name the chapter and the change you want.")]
    if issues or missing:
        lines[1] = label(f"Còn {len(issues)+len(missing)} điểm cần đối lại trước khi duyệt.",
                         f"{len(issues)+len(missing)} issues to check before approval.")
    for heading, items in groups.items():
        lines.extend([f"## {heading} ({len(items)})", "\n\n".join(items)])
    return "\n\n".join(lines) + "\n"


def _w2_qa(workspace, nd, bd, args, master):
    """Show final decisions beside their independent inputs without applying a patch."""
    from core.workflow.helpers.guarded_patch import _load_proposals, _NON_WRITE_DECISIONS, branch_issue, source_collisions
    preview = getattr(args, "preview_out", None)
    entries, raw = [], {} if preview else None
    proposals, by_qa, aliases = _load_proposals(workspace, nd, args.proposal, for_qa=True, presentation=raw)
    incoming = []
    old = {t["canonical_id"]: t for t in master()}
    owners = None
    issues, seen, views, destinations = [], set(), [], {}
    fields = ("canonical_id", "source", "target", "source_variants", "decision_status",
              "meaning", "scope", "uses", "senses", "usage_note", "remark", "gender")
    def snapshot(term):
        return {k: term[k] for k in fields if k in term}

    names = {cid: [term["source"], term["target"]] for cid, term in old.items()}
    for filename in args.inputs:
        path = cm.check_input_path(filename, workspace, novel_id=nd.name)
        for i, item in enumerate(_read_rows(path), 1):
            if not isinstance(item, dict) or not isinstance(item.get("term", {}), dict):
                raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_ITEM", f"{path.name}:{i}")
            ref = f"{path.name}:{i}"
            inner = cm.normalize_term_fields(item)
            row = {**item, **inner}
            extra = {k: row.pop(k) for k in ("research_status", "research_evidence", "source_form", "preview_title", "source_error") if k in row}
            for k in ("term", "discard_reason", "override_reason"):
                row.pop(k, None)
            if "from" in row and "to" in row:
                views.append(dict(ref=ref, relation=row))
                if preview:
                    entries.append((views[-1], extra))
                continue
            pack = str(row.get("pack") or row.get("proposal_pack") or "").strip()
            qid = str(row.get("qa_id") or "").strip()
            key = (pack, qid)
            if proposals:
                keys = [k for k in by_qa.get(qid, []) if not pack or k[0] in aliases.get(pack, {pack})]
                if len(keys) == 1:
                    key = keys[0]
                if len(keys) != 1 or key in seen:
                    issues.append(f"{ref}: missing, duplicate or ambiguous proposal {key}")
                else:
                    seen.add(key)
            prop = proposals.get(key, {})
            action = row.get("decision") or row.get("resolution") or row.get("op")
            update = action in ("update", "adjust_master", "master_adjustment")
            cid = str(row.get("canonical_id") or "").strip()
            if update and not cid and isinstance(row.get("source"), str):
                if owners is None:
                    owners = _active_source_ids(old.values())
                cid = owners.get(row["source"])
            else:
                cid = cid or prop.get("canonical_id")
            before = snapshot(old.get(cid, {}))
            view = dict(ref=ref, proposal=prop, decision=row)
            views.append(view)
            if preview:
                entries.append((view, {**(raw.get(key, {}) if raw else {}), **extra}))
            if before:
                view["before"] = before
            src = row.get("source") or before.get("source") or prop.get("source")
            if before and "source_variants" in row:
                view["variant_mode"] = "replace" if row.get("replace_source_variants") else "append"
            if prop and (row.get("source", prop["source"]) != prop["source"]
                         or prop.get("canonical_id") not in (None, cid)
                         or (action not in _NON_WRITE_DECISIONS and before
                              and prop["source"] not in [before["source"], *before.get("source_variants", [])])):
                issues.append(f"{ref}: source or ID mismatch")
            if action in _NON_WRITE_DECISIONS:
                continue
            issue = branch_issue(item, prop, before if update else None)
            if issue:
                issues.append(f"{ref}: BRANCH_STATUS_MISMATCH {src}: {issue}")
            incoming.append({**before, **row, "source": src})
            dst = row.get("target", before.get("target"))
            if not src or not dst or (update and not before):
                issues.append(f"{ref}: incomplete source, target or current entry")
            if before and "target" not in row:
                view["kept_target"] = dst
            if cid:
                names[cid] = [src, dst]
            if qid:
                destinations[key] = [src, dst]

    for view in views:
        if "relation" in view:
            labels = {}
            for side in ("from","to"):
                end = view["relation"][side]
                if not isinstance(end, dict) or not isinstance(end.get("ids", []), list):
                    issues.append(f"{view['ref']}: check {side} format")
                    continue
                if not (end.get("ids") or end.get("triggers")):
                    issues.append(f"{view['ref']}: missing {side} endpoint")
                for cid in end.get("ids", []):
                    if not isinstance(cid, str) or cid not in names:
                        issues.append(f"{view['ref']}: unknown {cid}")
                    else:
                        labels[cid] = names[cid]
            view["names"] = labels
            continue
        row = view["decision"]
        action = row.get("decision") or row.get("resolution") or row.get("op")
        if action in ("merge","merged"):
            ref = str(row.get("merged_into") or row.get("merge_into") or row.get("canonical_id") or row.get("target") or "").strip()
            pack, sep, qid = ref.rpartition(":")
            keys = [(pack, qid)] if sep else by_qa.get(ref, [])
            candidates = [destinations.get(k) for k in keys]
            if ref in names:
                candidates.append(names[ref])
            if len(candidates) == 1 and candidates[0]:
                view["merged_label"] = candidates[0]
            else:
                issues.append(f"{view['ref']}: unresolved merge {ref}")

    missing = [dict(pack=p, qa_id=q, source=proposals[p,q]["source"]) for p,q in sorted(proposals.keys()-seen)]
    result = dict(status="REVIEW" if issues or missing else "OK", resolve_first=issues,
                  unaccounted_proposals=missing if proposals else None, items=len(views), written=False)
    result["warnings"] = list(source_collisions(old.values(), incoming))
    if not args.check_only:
        if not args.out and not preview:
            raise cm.UNTWError(cm.EXIT_USAGE, "MISSING_OUTPUT", "Supply --out or --preview-out")
        def output(path):
            return cm.new_output(path, bd/"staging", workspace, novel_id=args.novel)
        out = output(args.out) if args.out else None
        if preview:
            path = output(preview)
            if out and (path.is_relative_to(out) or out.is_relative_to(path)):
                raise cm.UNTWError(cm.EXIT_USAGE, "PREVIEW_OVERLAP", "Keep the reader preview outside the QA directory")
            vi = str(cm.load_novel_profile(workspace, nd).get("target_language", "")).lower().split("-")[0] == "vi"
            text = _reader_preview(entries, issues, missing, vi)
            cm.atomic_write_bytes(path, text.encode("utf-8"), expected_before=None)
            result.update(written=True, preview_out=str(path))
        if out:
            out.mkdir(parents=True, exist_ok=False)
            result.update(written=True, read_parts=cm.read_parts(out, cm.dump_jsonl_bytes(views)))
    return result


def cmd_reduce_staging(workspace,args):
    nd = cm.get_novel_dir(workspace,args.novel)
    bd = cm.get_batch_dir(nd,args.batch)
    from core.workflow.helpers.guarded_patch import source_collisions
    rows, unresolved, seen = [], [], {}
    unique = set()
    if getattr(args, "preview_out", None) and args.stage != "w2-qa":
        raise cm.UNTWError(cm.EXIT_USAGE, "W2_QA_ONLY", "--preview-out requires w2-qa")
    emit = getattr(args,"emit_2b_packs",False)
    if emit and args.stage!="w2":
        raise cm.UNTWError(cm.EXIT_USAGE,"W2_ONLY","Research packs require --stage w2")
    cached = None
    def master():
        nonlocal cached
        if cached is None:
            path = cm.assert_no_junction_escape(nd/"MASTER_GLOSSARY.json", nd)
            cached = cm.read_json_file(path).get("terms", []) if path.is_file() else []
        return cached

    if args.stage == "w2-qa":
        return _w2_qa(workspace, nd, bd, args, master)
    if getattr(args, "proposal", None):
        raise cm.UNTWError(cm.EXIT_USAGE, "W2_QA_ONLY", "--proposal requires --stage w2-qa")
    owners = None
    research = {}
    lookup_rows = set()
    qa_identity = {}
    for filename in args.inputs:
        file = cm.check_input_path(filename, workspace, novel_id=args.novel)
        for row in _read_rows(file):
            if not isinstance(row,dict):
                raise cm.UNTWError(cm.EXIT_USAGE,"INVALID_ITEM",str(file))
            if args.stage=="w2":
                if "term" in row and not isinstance(row["term"],dict):
                    raise cm.UNTWError(cm.EXIT_USAGE,"INVALID_ITEM",str(file))
                term = cm.normalize_proposal(row, file.name)
                src_name = term.get("source")
                value = term.get("target") or term.get("expected_target")
                identity = (row["pack"],row["qa_id"])
                if row.get("op") == "adjust_master" and not (term.get("canonical_id") or row.get("canonical_id")):
                    if owners is None:
                        owners = _active_source_ids(master())
                    if cid := owners.get(src_name):
                        term["canonical_id"] = cid
                prior_row = qa_identity.setdefault(identity,row)
                if prior_row is not row:
                    def core(obj):
                        return {k:v for k,v in {**obj,**obj.get("term",{})}.items()
                                if k not in {"term","chapters","source_variants"}}
                    if core(prior_row)!=core(row):
                        unresolved.append(dict(file=file.name, pack=identity[0], qa_id=identity[1],
                                               qa_identity_conflict=[core(prior_row),core(row)]))
                    else:
                        dest_term = prior_row.get("term",prior_row)
                        for field in ("chapters","source_variants"):
                            for other in (row,term) if row is not term else (row,):
                                if isinstance(other.get(field),list):
                                    dest = (prior_row if field in prior_row else dest_term).setdefault(field,[])
                                    dest.extend(v for v in other[field] if v not in dest)
                        continue
                key = (src_name, *(str(term.get(k) or row.get(k) or "") for k in ("canonical_id","meaning","sense_id","edition_id","scope","condition","context_condition","question")))
                flags = [obj["needs_research"] for obj in (row, term) if "needs_research" in obj]
                if any(type(v) is not bool for v in flags):
                    unresolved.append(dict(file=file.name,source=src_name,invalid="needs_research"))
                lookup = any(v is True for v in flags)
                if key[0] and (not value or lookup):
                    group = research.setdefault((key[1] or key[0],*key[2:8]),[])
                    pos = len(rows) + 1
                    if lookup:
                        lookup_rows.add(pos)
                    group.append(pos)
                if row.get("op") not in ("new_term","adjust_master","watchlist") or not key[0]:
                    issue = dict(file=file.name, row=len(rows)+1, invalid="op or source")
                    if not emit:
                        issue["unknown"] = row
                    unresolved.append(issue)
                else:
                    from core.workflow.helpers.terms import interval
                    # Missing details need review, but the proposal can still conflict.
                    missing = []
                    if (row["op"] == "watchlist" or any(obj.get("branch") in ("B", "C") for obj in (row, term))):
                        if not any(isinstance(obj.get(k), str) and obj[k].strip() for obj in (row, term)
                                   for k in ("ordinary_senses_note", "condition", "context_condition", "usage_note")):
                            missing.append("ordinary_senses_note")
                    if row["op"] == "adjust_master" and not any(
                            isinstance(obj.get("canonical_id"), str) and obj["canonical_id"].strip() for obj in (row, term)):
                        missing.append("canonical_id")
                    if missing:
                        unresolved.append(dict(file=file.name, source=key[0], missing=missing))
                    if value:
                        lo, hi = interval({**row, **term})
                        # Research questions and scope labels do not distinguish senses.
                        identity = (*key[:5], *key[6:8])
                        seen.setdefault(identity, []).append((lo, hi or float("inf"), len(rows)+1, value))
            else:
                token = json.dumps(row, ensure_ascii=False, sort_keys=True)
                if token in unique:
                    continue
                unique.add(token)
            rows.append(row)
    for key, spans in seen.items():
        # Sweep each overlapping component once instead of emitting every pair.
        end, groups = 0, []
        for lo, hi, pos, value in sorted(spans):
            if lo > end:
                groups.append([])
            groups[-1].append((pos, value))
            end = max(end, hi)
        for group in groups:
            group.sort()
            alternatives = list(dict.fromkeys(value for _, value in group))
            if len(alternatives) > 1:
                unresolved.append(dict(source=key[0], alternatives=alternatives))
    if not args.check_only:
        if not args.out:
            raise cm.UNTWError(cm.EXIT_USAGE,"MISSING_OUTPUT","Supply --out")
        out = cm.new_output(args.out,bd/"staging",workspace,novel_id=args.novel)
        cm.atomic_write_bytes(out,cm.dump_jsonl_bytes(rows),expected_before=None)
    result = dict(status="REVIEW" if unresolved else "OK",resolve_first=unresolved,
                  items=len(rows),written=not args.check_only)
    if emit:
        roots = {}
        root_senses = {}
        for key,indices in research.items():
            roots.setdefault(key[0],[]).extend(indices)
            sense_tag = " / ".join(x for x in key[1:] if x)
            if sense_tag:
                root_senses.setdefault(key[0], set()).add(sense_tag)
        def category(root):
            row = rows[roots[root][0]-1]
            return str(row.get("term",row).get("category") or "")
        locked_terms = [t for t in (master() if roots else [])
                        if t.get("locked") or t.get("target_lock") == "ceo_lock" or t.get("authority_tier") == "ceo_locked"]
        row_bytes = [len(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 1 for r in rows]
        max_roots_per_pack = 40
        max_bytes_per_pack = 35_000
        groups = []
        for k in sorted(roots, key=category):
            idx_list = sorted(set(roots[k]))
            related_locked = [
                {"canonical_id": t["canonical_id"], "source": t["source"], "target": t["target"]}
                for t in locked_terms
                if t.get("source") and (k in t["source"] or t["source"] in k)
            ]
            # Split an oversized single root into parts so all evidence fits the byte budget.
            chunks_for_root, cur_rows, cur_b = [], [], 0
            for idx in idx_list:
                rb = row_bytes[idx-1]
                if cur_rows and cur_b + rb > max_bytes_per_pack:
                    chunks_for_root.append((cur_rows, cur_b))
                    cur_rows, cur_b = [idx], rb
                else:
                    cur_rows.append(idx)
                    cur_b += rb
            if cur_rows:
                chunks_for_root.append((cur_rows, cur_b))
            for part_no, (part_rows, part_b) in enumerate(chunks_for_root, 1):
                entry = dict(root=k, rows=part_rows, bytes=part_b,
                             needs_research_rows=[i for i in part_rows if i in lookup_rows])
                if len(chunks_for_root) > 1:
                    entry.update(part=part_no, parts=len(chunks_for_root))
                qa_ids = sorted({str(rows[i-1].get("qa_id") or rows[i-1].get("term", rows[i-1]).get("qa_id") or "").strip()
                                 for i in part_rows} - {""})
                if qa_ids:
                    entry["qa_ids"] = qa_ids
                if root_senses.get(k):
                    entry["senses"] = sorted(root_senses[k])
                if related_locked:
                    entry["related_locked"] = related_locked
                groups.append(entry)
        packs, cur_pack, cur_pack_bytes = [], [], 0
        for g in groups:
            gb = g["bytes"]
            if cur_pack and (len(cur_pack) >= max_roots_per_pack or cur_pack_bytes + gb > max_bytes_per_pack):
                packs.append(cur_pack)
                cur_pack, cur_pack_bytes = [g], gb
            else:
                cur_pack.append(g)
                cur_pack_bytes += gb
        if cur_pack:
            packs.append(cur_pack)
        result["research_packs"] = packs
        result["root_count"] = len(roots)
        result["web_root_count"] = len({g["root"] for g in groups if g["needs_research_rows"]})
        if not args.check_only:
            result["rows_file"] = str(out)
    elif args.stage=="w2":
        result["research_groups"] = [dict(root=k[0],rows=v) for k,v in research.items()]
    if args.stage == "w2":
        result["warnings"] = list(source_collisions(master(), ({**x, **x.get("term", {})} for x in rows)))
    return result


def _chunk_path(bd,name):
    if not name or Path(name).is_absolute() or ".." in Path(name).parts:
        raise cm.UNTWError(cm.EXIT_CONFLICT,"INVALID_CHUNK_PATH",str(name))
    path = cm.assert_no_junction_escape(bd/name,bd)
    if not path.is_relative_to(bd/"staging"):
        raise cm.UNTWError(cm.EXIT_CONFLICT,"INVALID_CHUNK_PATH",str(name))
    return path


def _chunk_source(parts, chunk):
    text = b"".join(parts[n].raw_bytes for n in chunk["chapters"])
    if chunk.get("lines"):
        first,last = chunk["lines"]
        text = b"".join(text.splitlines(True)[first-1:last])
    return text.decode()


def _read_output(bd, chunk):
    path = _chunk_path(bd,chunk.get("output_relpath"))
    data = cm.read_bytes_strict(path)
    if cm.sha256_bytes(data)!=chunk.get("output_sha256"):
        raise cm.UNTWError(cm.EXIT_CONFLICT,"CHUNK_OUTPUT_CHANGED",str(path))
    return data.decode()


def _context_tail(text, limit=1600):
    start = len(text) - limit
    if start <= 0 or text[start-1] == "\n":
        return text[-limit:]
    boundary = text.find("\n", start)
    return text[boundary+1:] if boundary >= 0 and text[boundary+1:].strip() else text[start:]


def _context(parts,nd,bd,profile,state,chunk,prior_id=None,style=None):
    first = chunk["chapters"][0]
    start = (chunk.get("lines") or [1])[0]
    prev = first if start>1 else first-1
    for c in state.get("w3_chunks",[]):
        if c.get("status")!="validated" or c["chapters"][-1]!=prev:
            continue
        if start>1:
            if not c.get("lines") or c["lines"][1]!=start-1:
                continue
        elif c.get("lines") and c["lines"][1]!=len(parts[prev].raw_bytes.splitlines()):
            continue
        return _context_tail(_read_output(bd,c))
    if prior_id:
        previous = next((c for c in state["w3_chunks"] if c["chunk_id"]==prior_id),None)
        if (previous and previous["status"]=="assigned" and previous["chapters"][-1]==prev
                and prior_id!=chunk["chunk_id"]
                and (previous.get("lines") or [0,len(parts[prev].raw_bytes.splitlines())])[1]
                    == (start-1 if start>1 else len(parts[prev].raw_bytes.splitlines()))
                and previous.get("prefix") and previous["prefix"].split("/")[-1]=="brief_"+cm.sha256_bytes(style.encode())[:16]+".md"):
            return "Continue only after translating "+prior_id+" in this session. If unavailable, request reissue."
    if start>1:
        chunk["check_seam"] = True
        return "Check previous passage · source\n"+_context_tail(b"".join(parts[first].raw_bytes.splitlines(True)[:start-1]).decode())
    if prev in parts:
        chunk["check_seam"] = True
        return f"Check seam C{prev} · source\n"+_context_tail(parts[prev].raw_bytes.decode())
    return _previous(nd,profile,state,first, whole_lines=True)


def _direct_pack(nd,bd,profile,state,parts,chunk,*,master=None):
    text = _chunk_source(parts,chunk)
    if master is None:
        master = _authority(nd)
    watch = [] if master.get("schema_version")==2 else state["w4_watchlist"] if "w4_watchlist" in state else _watch(bd)
    numbers = chunk["chapters"]
    texts = None
    if master.get("schema_version")==2:
        texts = {n:text if chunk.get("lines") else parts[n].raw_bytes.decode() for n in numbers}
    terms = project(master["terms"],state.get("edition_id"),numbers,texts=texts)
    legacy = chunk.get("pack_mode") != "compact_v2"
    rows,_,_ = _window_glossary(terms,watch,text,compact=_compact_mode(chunk),legacy=legacy)
    rows.extend(_cast_lines(nd,master,state,numbers,text,parts,chunk.get("lines",[1])[0],profile,legacy=legacy,projected=terms))
    # Reader anchors are contextual guidance, never source line coordinates.
    for rec in scoped_notes(cm.read_negative_keep(nd.parent.parent, nd),state,chunk["chapters"]):
        ch, scope = rec["chapter_id"], rec["scope"]
        if scope == "batch" and ch is not None and ch not in state["active_chapters"]:
            continue
        if scope in {"line", "chapter"} and ch not in chunk["chapters"]:
            continue
        label = f"C{ch} · {rec['anchor_ref']}" if ch is not None else scope
        rows.append(f"- Reader exception, check the scene "
                    f"({scope} · {label}) · {rec['source_exact']} · {rec['reason']}")
    style = _brief(nd,bd,state)
    language = build_target_language_guidance(profile)
    if language and language not in style:
        style += "\n\n"+language
    if (nd/"DOMAIN_ERRORS_AND_LORE.md").exists():
        style += "\n\nFor scene-specific rules, open the relevant passage and its counterexample in "+str(nd/"DOMAIN_ERRORS_AND_LORE.md")+" before translating."
    # Verification only: v1 chunks issued before feedback used the plain brief.
    sample = state.get("sample_guidance")
    if chunk.get("pack_mode") != "compact_v2" and sample and chunk.get("input_sha") != cm.sha256_bytes(
            cm.dump_json_bytes(dict(style=style, terms=rows, source=text))):
        style += "\n\n## Approved tone and sample\n"+sample
    return dict(style=style, terms=rows, source=text)


def cmd_w3_next(workspace,args):
    nd = cm.get_novel_dir(workspace,args.novel)
    bd = cm.get_batch_dir(cm.get_novel_dir(workspace,args.novel),args.batch)
    with contextlib.nullcontext() if args.check_only else cm.novel_commit_lock(nd):
        profile = cm.load_novel_profile(workspace,nd)
        state = cm.load_batch_state(workspace,bd)
        source = cm.read_bytes_strict(bd/"SOURCE_CLEAN.txt")
        verified = state.get("w2_verified")
        if verified and verified.get("source_clean_sha")!=cm.sha256_bytes(source):
            raise cm.UNTWError(cm.EXIT_CONFLICT,"W2_SOURCE_CHANGED","Verify the revised W2 source first")
        if cm.pinned_delivery(state) or state.get("w3_merged_sha") or cm.sha256_bytes(source)!=state.get("source_clean_sha") or (bd/"RAW0.txt").exists():
            raise cm.UNTWError(cm.EXIT_CONFLICT,"CHECK_DIRECT_INPUT","Check source, delivery, merge and received RAW0")
        parts = cm.indexed_chapters(source,profile,"source")
        chunks = state.setdefault("w3_chunks",[])
        if any(c.get("is_subchunk") and not c.get("lines") for c in chunks):
            raise cm.UNTWError(cm.EXIT_CONFLICT,"LEGACY_SPLIT","Compare the saved source slices and translations before continuing a legacy split chapter")
        active = state["active_chapters"]
        cid = cm.validate_safe_id(args.chunk_id,"chunk-id")
        old = next((c for c in chunks if c["chunk_id"]==cid),None)
        if not old and any(c["chunk_id"].casefold()==cid.casefold() for c in chunks):
            raise cm.UNTWError(cm.EXIT_CONFLICT,"CHUNK_ID_ALIAS",cid)
        if old and not args.reissue:
            raise cm.UNTWError(cm.EXIT_CONFLICT,"EXISTING_CHUNK","Resume existing work or use --reissue",old)
        selected = cm.parse_chapter_selection(args.chapters)
        if not selected or selected != sorted(selected) or any(n not in active for n in selected):
            raise cm.UNTWError(cm.EXIT_CONFLICT,"INVALID_SCOPE",args.chapters)
        if selected!=active[active.index(selected[0]):active.index(selected[-1])+1]:
            raise cm.UNTWError(cm.EXIT_CONFLICT,"NONCONTIGUOUS_SCOPE",args.chapters)
        if args.direct or args.sample_guidance is not None:
            print("Deprecated: --direct and --sample-guidance are ignored. Direct covers the requested scope.", file=sys.stderr)
        chunk = dict(chapters=selected,chunk_id=cid,status="assigned",pack_mode="compact_v2")
        if args.lines:
            first,last = args.lines
            if len(selected)!=1 or not 1<=first<=last<=len(parts[selected[0]].raw_bytes.splitlines()):
                raise cm.UNTWError(cm.EXIT_USAGE,"INVALID_LINES","Use one chapter and inclusive lines from its heading")
            chunk["lines"]=[first,last]
        for prev in chunks:
            if prev is old:
                if selected!=old["chapters"] or old.get("lines")!=chunk.get("lines"):
                    # Re-split only an unfilled assignment. Keep its old pack intact.
                    if (old.get("status") != "assigned" or not old.get("output_relpath")
                            or _chunk_path(bd, old["output_relpath"]).exists()
                            or not set(selected) <= set(old["chapters"])):
                        raise cm.UNTWError(cm.EXIT_CONFLICT,"CHUNK_SCOPE_CHANGED",cid)
                    if old.get("lines") and (not chunk.get("lines") or first < old["lines"][0] or last > old["lines"][1]):
                        raise cm.UNTWError(cm.EXIT_CONFLICT,"CHUNK_SCOPE_CHANGED",cid)
                continue
            if set(selected)&set(prev["chapters"]):
                if not chunk.get("lines") or not prev.get("lines") or not (last<prev["lines"][0] or first>prev["lines"][1]):
                    raise cm.UNTWError(cm.EXIT_CONFLICT,"CHUNK_OVERLAP",prev["chunk_id"])
        warnings = []
        guides = resolve_guide_paths(workspace, profile, warnings)
        inputs = _direct_pack(nd,bd,profile,state,parts,chunk)
        context = _context(parts,nd,bd,profile,state,chunk,getattr(args,"same_worker_prev",None),inputs["style"])
        if args.check_only:
            return dict(guide_paths=guides,warnings=warnings,chapters=selected,characters=len(inputs["source"]),context=context)
        root = cm.assert_no_junction_escape(bd/"staging"/"w3_chunks",bd)
        prefix = root/("brief_"+cm.sha256_bytes(inputs["style"].encode())[:16]+".md")
        cm.assert_no_junction_escape(prefix,bd)
        if not prefix.exists():
            cm.atomic_write_bytes(prefix,inputs["style"].encode(),expected_before=None)
        if cm.read_utf8_strict(prefix)!=inputs["style"]:
            raise cm.UNTWError(cm.EXIT_CONFLICT,"BRIEF_CHANGED",str(prefix))
        folder = root/(cid+"_"+uuid.uuid4().hex[:10])
        folder.mkdir()
        file = folder/"input.md"
        next_num = selected[-1]+1
        following = parts[next_num].raw_bytes.decode()[:700] if next_num in parts else ""
        if chunk.get("lines"):
            following = b"".join(parts[selected[-1]].raw_bytes.splitlines(True)[last:]).decode()[:700] or following
        from core.workflow.helpers.terms import term_matches_in_text as present
        recent = []
        for earlier in chunks:
            if earlier.get("status")!="validated" or earlier is old:
                continue
            if (earlier["chapters"][-1],earlier.get("lines",[0,0])[1]) >= (selected[0],chunk.get("lines",[0])[0]):
                continue
            for term in earlier.get("newterms",[]):
                if present(term["source"],inputs["source"]):
                    recent.append(f"C{earlier['chapters'][-1]} · {term['source']} → {term['target']} ({term['category']})")
        notes = "\n\n## Provisional usage from earlier scenes, check the meaning here\n"+"\n".join(dict.fromkeys(recent)) if recent else ""
        content = "\n\n".join(["# Shared brief\n../"+prefix.name, "## Preceding passage, context only\n"+context,
                             "## Scene glossary\n"+"\n".join(inputs["terms"])+notes,
                             "## Translate this section\n"+inputs["source"],"## Following passage, context only\n"+following])
        pack_bytes = content.encode()
        cm.atomic_write_bytes(file,pack_bytes,expected_before=None)
        read_parts = cm.read_parts(folder,pack_bytes,direct=True)
        chunk.update(output_relpath=(folder/"translation.txt").relative_to(bd).as_posix(),
                     input_sha=cm.sha256_bytes(cm.dump_json_bytes(inputs)),pack_sha=cm.sha256_bytes(pack_bytes),
                     prefix=prefix.relative_to(bd).as_posix())
        if old:
            chunks.remove(old)
        chunks.append(chunk)
        state["updated_at"] = cm.utc_now_iso()
        state.pop("w3_merged_sha",None)
        cm.atomic_write_json(bd/"BATCH_STATE.json",state)
        return dict(guide_paths=guides,warnings=warnings,pack=str(file),read_parts=read_parts,size_bytes=len(pack_bytes),text_chars=len(content),prefix=str(prefix),output=str(bd/chunk["output_relpath"]),chapters=selected)


def cmd_w3_record(workspace,args):
    from core.workflow.helpers.integrity import validate_chunk
    return validate_chunk(workspace,args,record=True)

def compute_term_locus_delta(
    source_text: str,
    old_patterns: list[str],
    candidate_patterns: list[str],
    *,
    max_evidence: int = 50, starts=None,
) -> dict[str, Any]:
    """Exact position-set delta for root/alias/compound consolidation (multilang)."""
    old_clean = [p for p in dict.fromkeys(str(x).strip() for x in old_patterns if str(x).strip())]
    cand_clean = [p for p in dict.fromkeys(str(x).strip() for x in candidate_patterns if str(x).strip())]
    if not old_clean or not cand_clean:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PATTERNS", "Both old_patterns and candidate_patterns must be non-empty.")

    ch_re = re.compile(r"^\s*(?:第\s*(\d+)\s*[章回节]|Chapter\s+(\d+)|Chương\s+(\d+))", re.IGNORECASE)

    def _find_spans(patterns: list[str]) -> list[tuple[int, int, int, int, str, str]]:
        hits: list[tuple[int, int, int, int, str, str]] = []
        cur_ch = None
        for line_no, line in enumerate(source_text.splitlines(), 1):
            if starts:
                cur_ch = starts.get(line_no,cur_ch)
            m_ch = None if starts else ch_re.match(line)
            if m_ch:
                for g in m_ch.groups():
                    if g:
                        cur_ch = int(g)
                        break
            for pat in patterns:
                start = 0
                while True:
                    idx = line.find(pat, start)
                    if idx < 0:
                        break
                    hits.append((cur_ch, line_no, idx, idx + len(pat), pat, line.strip()[:120]))
                    start = idx + 1
        return hits

    old_hits = _find_spans(old_clean)
    cand_hits = _find_spans(cand_clean)

    old_exact_keys = {(h[0], h[1], h[2], h[3]) for h in old_hits}
    cand_exact_keys = {(h[0], h[1], h[2], h[3]) for h in cand_hits}
    exact_added = [h for h in cand_hits if (h[0], h[1], h[2], h[3]) not in old_exact_keys]
    exact_removed = [h for h in old_hits if (h[0], h[1], h[2], h[3]) not in cand_exact_keys]

    old_by_line: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for och, oln, os_, oe, _, _ in old_hits:
        old_by_line.setdefault((och, oln), []).append((os_, oe))
    cand_by_line: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for cch, cln, cs, ce, _, _ in cand_hits:
        cand_by_line.setdefault((cch, cln), []).append((cs, ce))

    def _covered(span: tuple[int, int, int, int, str, str], by_line: dict[tuple[int, int], list[tuple[int, int]]]) -> bool:
        ch, ln, s, e, _, _ = span
        return any(not (oe <= s or e <= os_) for os_, oe in by_line.get((ch, ln), ()))

    added = [h for h in cand_hits if not _covered(h, old_by_line)]
    removed = [h for h in old_hits if not _covered(h, cand_by_line)]
    retained = len(old_hits) - len(removed)
    cap = max(1, int(max_evidence))
    truncated = len(added) > cap or len(removed) > cap
    return {
        "old_patterns": old_clean,
        "candidate_patterns": cand_clean,
        "old_total_hits": len(old_hits),
        "candidate_total_hits": len(cand_hits),
        "retained_count": retained,
        "added_count": len(added),
        "removed_count": len(removed),
        "exact_added_count": len(exact_added),
        "exact_removed_count": len(exact_removed),
        "matches_complete": not truncated,
        "safe_exact_equivalence": old_exact_keys == cand_exact_keys and len(old_hits) == len(cand_hits),
        "added_loci": [
            {"chapter_id": h[0], "line": h[1], "start_col": h[2], "end_col": h[3], "pattern": h[4], "excerpt": h[5]}
            for h in added[:cap]
        ],
        "removed_loci": [
            {"chapter_id": h[0], "line": h[1], "start_col": h[2], "end_col": h[3], "pattern": h[4], "excerpt": h[5]}
            for h in removed[:cap]
        ],
    }


def cmd_term_locus_delta(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    src_path = c.assert_no_junction_escape(bd / "SOURCE_CLEAN.txt", bd)
    if not src_path.is_file():
        raise c.UNTWError(c.EXIT_IO, "SOURCE_CLEAN_MISSING", f"Missing {src_path}")
    src_text = c.read_utf8_strict(src_path)
    profile = cm.load_novel_profile(workspace, nd)
    spans = cm.indexed_chapters(src_text.encode(),profile,"source")
    delta = compute_term_locus_delta(
        src_text,
        args.old_pattern,
        args.candidate_pattern,
        starts={sp.start_line:n for n,sp in spans.items()},
        max_evidence=int(getattr(args, "max_evidence", 50) or 50),
    )
    return {"status": "OK", "operation": "batch.term-locus-delta", "novel_id": args.novel, "batch_id": args.batch, **delta}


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
    p_init.add_argument("--publish-format", default="markdown", choices=["plain_txt", "markdown", "epub", "custom"])
    p_init.add_argument("--reader-format", default="plain_txt", choices=["plain_txt", "markdown", "epub"])
    p_init.add_argument("--source-input-format", default="txt", choices=["txt", "md", "epub", "docx", "pdf_via_mcp"])
    p_init.add_argument("--custom-template-path", default=None)
    p_init.add_argument("--ruby-policy", default="keep_paren", choices=["strip", "keep_paren", "preserve_dual_warning"])
    p_init.add_argument("--author-note-policy", default="preserve", choices=["strip", "preserve"])
    p_init.add_argument("--check-only", action="store_true")
    p_init.add_argument("--register-local", action="store_true")
    p_init.add_argument("--pin-primary-source", action="store_true", help="Record provenance only. Verify the authorized copy in SOURCE/ORIGINAL before W1.")
    p_init.add_argument("--primary-source-file", default=None)

    p_pl = sub.add_parser("preset-list")
    p_pl.add_argument("--kind", default="all", choices=["all", "source_language", "target_language", "genre"])

    p_sa = sub.add_parser("scan-adoption-inputs")
    p_sa.add_argument("--paths", nargs="+", required=True)

    p_pr = sub.add_parser("probe-source")
    p_pr.add_argument("--full", action="store_true", help="Include all probe lists and boundary samples")
    p_pr.add_argument("--summary",action="store_true",help="Short preview of large chapter lists")
    p_pr.add_argument("--chapters",help="Check exact requested IDs without creating a batch")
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

    p_ss = sub.add_parser("split-source")
    p_ss.add_argument("--source", required=True)
    p_ss.add_argument("--novel", default=None)
    p_ss.add_argument("--source-lang", default=None)
    p_ss.add_argument("--source-encoding", default=None)
    p_ss.add_argument("--range", default=None, help="Extract exact inclusive chapter range into --out")
    p_ss.add_argument("--out", default=None, help="Output file path for --range exact extraction")
    p_ss.add_argument("--out-dir", default=None, help="Output directory for partitioned parts + source_parts_manifest.json")
    p_ss.add_argument("--chapters-per-part", type=int, default=100)
    p_ss.add_argument("--max-part-mb", type=float, default=8.0)
    p_ss.add_argument("--check-only", action="store_true", help="Read-only freshness/dry-run check (0 disk writes)")
    p_cv.add_argument("--preview-scope", action="store_true")
    p_cv.add_argument("--preview-limit", type=int, default=5)

    p_cl = sub.add_parser("clean-source")
    p_cl.add_argument("--novel")
    p_cl.add_argument("--heading-regex")
    p_cl.add_argument("--source-lang")
    p_cl.add_argument("--source", required=True)
    p_cl.add_argument("--edition", default=None)
    p_cl.add_argument("--allow-above-posted-only",action="store_true", help="Explicitly skip already posted chapters in this edition")
    p_cl.add_argument("--source-encoding", default=None)
    p_cl.add_argument("--out", default=None)
    p_cl.add_argument("--dry-run", action="store_true")
    p_cl.add_argument("--apply", action="store_true")
    p_cl.add_argument("--plan-sha", default=None)

    p_gq = sub.add_parser("glossary-query")
    p_gq.add_argument("--novel", required=True)
    p_gq.add_argument("--query", default=None)
    p_gq.add_argument("--batch", help="Include actual passages for --query")
    p_gq.add_argument("--history",action="store_true",help="Read explicitly mapped past passages with --chapters and --query")
    p_gq.add_argument("--draft", action="store_true")
    p_gq.add_argument("--offset", type=int, default=0)
    p_gq.add_argument("--text-file", default=None)
    p_gq.add_argument("--category", default=None)
    p_gq.add_argument("--edition")
    p_gq.add_argument("--chapters")
    p_gq.add_argument("--scope", default="all", choices=["all", "global", "contextual"])
    p_gq.add_argument("--limit", type=int, default=50)
    p_gq.add_argument("--cursor", default=None)
    p_gq.add_argument("--expected-authority-sha", default=None)

    p_est = sub.add_parser("estimate")
    p_est.add_argument("--novel", required=True)
    p_est.add_argument("--source", required=True)

    p_rng = sub.add_parser("parse-range")
    p_rng.add_argument("--expr", required=True)

    p_cs = sub.add_parser("check-source")
    p_cs.add_argument("--novel", required=True)
    p_cs.add_argument("--batch", required=True)
    p_cs.add_argument("--source", required=True)
    p_cs.add_argument("--source-encoding", default=None)
    p_cs.add_argument("--build-map", action="store_true")
    p_cs.add_argument("--title-only",help="Confirmed empty headings, e.g. 3,7")
    p_cs.add_argument("--exclude-chapters", default=None)
    p_cs.add_argument("--reason", default=None)

    p_pt = sub.add_parser("pending-terms")
    p_pt.add_argument("--novel", required=True)
    p_pt.add_argument("--batch", required=True)
    p_pt.add_argument("--source-clean", required=True)
    p_pt.add_argument("--out", required=True)

    p_tld = sub.add_parser("term-locus-delta")
    p_tld.add_argument("--novel", required=True)
    p_tld.add_argument("--batch", required=True)
    p_tld.add_argument("--old-pattern", action="append", required=True)
    p_tld.add_argument("--candidate-pattern", action="append", required=True)
    p_tld.add_argument("--max-evidence", type=int, default=50)

    sp = sub.add_parser("start")
    sp.add_argument("--novel", required=True)
    sp.add_argument("--range", required=True)
    sp.add_argument("--edition", default=None)
    sp = sub.add_parser("recover", help="After checking original write authority, recover the named pending transaction")
    sp.add_argument("--novel", required=True)
    sp.add_argument("--intent", required=True, help="Journal filename or exact relative path shown by WAL_PENDING")
    for name in ("resume", "close"):
        sp = sub.add_parser(name)
        sp.add_argument("--novel", required=True)
        sp.add_argument("--batch", required=(name == "close"))
        if name == "resume":
            sp.add_argument("--verbose", action="store_true", help="Include full W3 chunk details in JSON")
        if name=="close":
            sp.add_argument("--completed",choices=("preparation","draft","reader"),default="reader")
            sp.add_argument("--keep-staging",action="store_true",help="Keep regenerable staging artifacts after closing")

    sp = sub.add_parser("slice-window")
    sp.add_argument("--novel", required=True)
    sp.add_argument("--batch", required=True)
    sp.add_argument("--chapters", required=True)
    sp.add_argument("--mode", required=True, choices=["w2-source", "w4-semantic", "w4-native", "w4-verify"],help="w4-native: target text only, ordered by chapter")
    sp.add_argument("--out-dir", required=True)
    sp.add_argument("--radar")
    sp.add_argument("--lines",help="Physical draft line(s) for w4-verify")
    sp.add_argument("--draft-sha",help="SHA from the original w4-native window")
    sp.add_argument("--debug-json",action="store_true",help="Also export the complete window.json")

    sp = sub.add_parser("migrate-novel")
    sp.add_argument("--novel", default=None)
    sp.add_argument("--patch-file", help="Reviewed one-novel migration JSON")
    sp.add_argument("--clean-config", action="store_true", help="Remove retired lane/adapter config keys for this scope (independent of Master v2)")
    sp.add_argument("--include-user-prefs", action="store_true", help="With --clean-config, also clean user_config/USER_PREFERENCES.json (global and selected novel_prefs)")
    action = sp.add_mutually_exclusive_group(required=True)
    action.add_argument("--dry-run", action="store_true")
    action.add_argument("--apply", action="store_true")

    sp = sub.add_parser("reduce-staging")
    sp.add_argument("--novel", required=True)
    sp.add_argument("--batch", required=True)
    sp.add_argument("--stage", required=True, choices=["w2", "w2-qa", "w4", "w4-qa"])
    sp.add_argument("--proposal",action="append",default=[],help="Original W2 proposals for w2-qa (repeatable)")
    sp.add_argument("--preview-out", help="Separate Markdown for the reader (w2-qa only)")
    sp.add_argument("--inputs", nargs="+", required=True)
    sp.add_argument("--emit-2b-packs",action="store_true",help="Group W2 research by root, referencing rows in the output JSONL")
    sp.add_argument("--out", default=None, help="New directory for w2-qa, otherwise JSON Lines (.jsonl)")
    sp.add_argument("--check-only",action="store_true")

    for name in ("w3-next","w3-record"):
        sp = sub.add_parser(name)
        sp.add_argument("--novel",required=True)
        sp.add_argument("--batch",required=True)
        sp.add_argument("--chunk-id",required=True)
        if name=="w3-next":
            sp.add_argument("--chapters",required=True)
            sp.add_argument("--lines",type=int,nargs=2,help="Inclusive line range within one chapter")
            sp.add_argument("--sample-guidance",help=argparse.SUPPRESS)
            sp.add_argument("--direct",action="store_true",help=argparse.SUPPRESS)
            sp.add_argument("--check-only",action="store_true")
            sp.add_argument("--reissue",action="store_true")
            sp.add_argument("--same-worker-prev",metavar="CHUNK_ID",help="Same live worker, contiguous assigned predecessor only")
        else:
            sp.add_argument("--output")
            sp.add_argument("--newterms")

    for name in ("begin-w4", "build-review-pkg", "render-report", "accept-w4"):
        sp = sub.add_parser(name)
        sp.add_argument("--novel", required=True)
        sp.add_argument("--batch", required=True)
        if name == "begin-w4":
            sp.add_argument("--reopen", action="store_true")
            sp.add_argument("--chapters")
        elif name == "render-report":
            sp.add_argument("--json",action="store_true",default=argparse.SUPPRESS)
            sp.add_argument("--report-notes",help="JSON for final human report only. Omit both options to list keys.")
            sp.add_argument("--out-dir",help="Fresh folder in staging, outside review packets")
        elif name == "build-review-pkg":
            sp.add_argument("--delta-from",help="Latest complete Full or Delta candidate SHA (not partial/debug)")
            sp.add_argument("--debug-json",action="store_true",help="Also export independent.json")
            sp.add_argument("--full-scenes",action="store_true",help="Keep full text even for long chapters with sparse edits")
            sp.add_argument("--chapters", help="Review subset only. Cover all changed/KEEP chapters across initial packets.")
            sp.add_argument("--keep", help="KEEP JSON: chapter_id, line, text. Delta carries prior KEEP. Supply only new or intentionally reopened lines.")
            sp.add_argument("--out-dir", required=True, help="New folder inside batch staging")
        else:
            sp.add_argument("--reason", help="Ignored (legacy). Approval requires the draft SHA.")
            sp.add_argument("--accept", required=True, help="SHA of the draft the user actually accepted after review")


    args = parser.parse_args(argv)
    args.subcommand = args.subcmd
    workspace = c.resolve_workspace(args.workspace)
    from core.workflow.helpers import review
    common = {
        "start":cmd_start,"close":cmd_close,"resume":cmd_resume,"recover":cmd_recover,
        "w3-next":cmd_w3_next,"w3-record":cmd_w3_record,
        "slice-window":cmd_slice_window,"reduce-staging":cmd_reduce_staging,"migrate-novel":cmd_migrate_novel,
        "begin-w4":review.run,"build-review-pkg":review.run,"render-report":review.run,"accept-w4":review.run
    }
    def _run_cmd():
        if args.subcmd in common:
            return common[args.subcmd](workspace,args)
        if args.subcmd == "parse-range":
            start,end = c.parse_range_expr(args.expr)
            return dict(status="OK",canonical=f"C{start}_{end}",start=start,end=end)
        return globals()["cmd_"+args.subcmd.replace("-","_")](args,workspace)

    is_readonly_probe = (
        (args.subcmd == "migrate-novel" and bool(getattr(args, "dry_run", False)))
        or args.subcmd in {"resume", "probe-source", "parse-range", "scan-adoption-inputs", "estimate", "glossary-query", "term-locus-delta"}
        or (args.subcmd == "init-novel" and bool(getattr(args, "check_only", False)))
        or (args.subcmd == "clean-source" and not bool(getattr(args, "apply", False)))
        or (args.subcmd == "reduce-staging" and bool(getattr(args, "check_only", False)))
        or (args.subcmd in {"split-source","w3-next"} and bool(getattr(args, "check_only", False)))
    )
    if is_readonly_probe:
        journal_path = workspace / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
        if journal_path.exists():
            raise c.UNTWError(c.EXIT_LOCK_BUSY, "TIER3_RECOVERY_PENDING", "Incomplete upgrade journal detected; run 'integrity.py upgrade-recover' first.")
        res = _run_cmd()
        if journal_path.exists():
            raise c.UNTWError(c.EXIT_LOCK_BUSY, "TIER3_RECOVERY_PENDING", "Upgrade journal appeared during read-only probe; retry after upgrade completes or recovers.")
        return c.EXIT_OK, res, bool(args.json)

    with c.helper_lease(workspace,op="batch:"+args.subcmd):
        res = _run_cmd()
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

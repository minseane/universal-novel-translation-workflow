#!/usr/bin/env python3
"""UNTW Deterministic Multilang Layer-1 Radar & Layer-3 Family Sweeper (0-Token)."""

from __future__ import annotations

import difflib
import json
import os
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

RUNAWAY_RE = re.compile(r"(.)\1{20,}")
FW_CJK_PUNCT_RE = re.compile(r"[，。！？；：、]")
FW_BRACKET_ONLY_SPACE_RE = re.compile(r"(?:[【「『\[]\s+|\s+[】」』\]])")
FW_BRACKET_AND_PUNCT_SPACE_RE = re.compile(r"(?:[【「『\[]\s+|\s+[】」』\]]|[ \t]+[!?！？])")
FW_ELLIPSIS_RE = re.compile(r"……")
UNUSUAL_WS_NO_NBSP_RE = re.compile(r"(?:[\u3000\u2003\u00a0\u200b\u200c\u200d\ufeff]|  +)")
UNUSUAL_WS_ALLOW_NBSP_RE = re.compile(r"(?:[\u3000\u2003\u200b\u200c\u200d\ufeff]|  +)")
EMPTY_PARENS_RE = re.compile(r"(?:(?<!\w)\(\s*\)|（\s*）|(?<!\w)\[\s*\])")
EM_DASH_NESTED_RE = re.compile(r"—[^—\n]{2,120}—")
EM_DASH_GLUED_RE = re.compile(r"[^\s—]—[^\s—]")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
MARKUP_RE = re.compile(r"(?:<[^>]+>|\[[^\]\n]{1,120}\])")
HAN_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]+")
KANA_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\uff66-\uff9f]+")
HANGUL_RE = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]+")
DEVANAGARI_ASCII_PERIOD_RE = re.compile(r"[\u0900-\u097f]\.")

MID_SENTENCE_PREFIX_VI_RE = re.compile(
    r"(?<=[a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ,;]\s)"
    r"(Thành\s+phố|Học\s+viện|Đội\s+trưởng|Trưởng\s+lão|Hội\s+trưởng|Thủ\s+lĩnh|Giáo\s+sư|Tiến\s+sĩ|Quận|Phường|Tỉnh|Sông|Núi)\s+[A-ZĐÂĂÊÔƠƯ]"
)
MID_SENTENCE_PREFIX_EN_RE = re.compile(
    r"(?<=[a-z,;]\s)(City\s+of|District\s+of|Province\s+of|Kingdom\s+of)\s+[A-Z]"
)

# Count-aware & clause-aligned CJK/Korean magnitude patterns
_SUB_BILLION_YI_RE = re.compile(r"(?<![0-9一二两兩三四五六七八九十百千万萬零〇])[1-9一二两兩三四五六七八九数數几幾]\s*[亿億억]")
_TEN_PLUS_YI_RE = re.compile(r"(?:[1-9][0-9]+(?:\.[0-9]+)?|[一二两兩三四五六七八九]?[十拾百佰千仟万萬][0-9一二两兩三四五六七八九零〇十百千万萬点點.]*)\s*[亿億억]")
_SMALL_WAN_RE = re.compile(r"(?<![0-9一二两兩三四五六七八九十百千零〇])[1-9一二两兩三四五六七八九数數几幾]\s*[万萬만]")
_BIG_WAN_RE = re.compile(r"(?:[1-9][0-9]+(?:\.[0-9]+)?|[一二两兩三四五六七八九]?[十拾百佰千仟][0-9一二两兩三四五六七八九零〇十百千点點.]*)\s*[万萬만]")
_CLAUSE_SPLIT_RE = re.compile(r"[，,；;。\n]+")

_CASELESS_SCRIPTS = frozenset({"cjk_han", "japanese", "hangul", "thai", "arabic", "devanagari"})
_SENTENCE_BOUNDARY_RE = re.compile(
    r'(?:^(?:[“"«„(【「『\[]\s*)?|[.!?…]\s+(?:[“"«„(【「『\[]\s*)?)([^\W\d_])',
    re.UNICODE,
)

_LEGACY_MAGNITUDE_FALLBACK: dict[str, list[str]] = {
    "yi_false_friends": ["tỷ", "tỉ", "ty", "billion", "billions"],
    "yi_valid_multipliers": ["trăm triệu", "hundred million"],
    "wan_false_friends": ["million", "millions", "triệu"],
    "wan_valid_multipliers": ["vạn", "mười nghìn", "ten thousand", "thousand"],
}


def _normalized_unicode_char_count(text: str) -> int:
    nfc = unicodedata.normalize("NFC", text)
    stripped = MARKUP_RE.sub("", nfc)
    return len(re.sub(r"\s+", "", stripped))


def _fold_for_lang(text: str, lang_tag: str) -> str:
    nfc = unicodedata.normalize("NFC", text)
    base = lang_tag.split("-", 1)[0].lower()
    if base == "tr":
        nfc = nfc.replace("İ", "i").replace("I", "ı")
    return nfc.casefold()


def _strip_exemptions_for_strays(text: str, master_terms: list[dict[str, Any]]) -> str:
    from core.workflow.helpers import inline_notes as _inotes  # noqa: PLC0415

    cleaned = _inotes.strip_markup_outside_inline_notes(text, MARKUP_RE)
    tokens: list[str] = []
    for t in master_terms:
        if t.get("decision_status") == "deprecated":
            continue
        for tok in [t.get("source", ""), t.get("target", "")] + list(t.get("source_variants", [])):
            s = unicodedata.normalize("NFC", str(tok))
            if not s:
                continue
            if len(s) >= 2 or (len(s) == 1 and ord(s) > 127):
                tokens.append(s)
    for tok in sorted(set(tokens), key=len, reverse=True):
        cleaned = cleaned.replace(tok, " ")
    return cleaned


def _count_terms(low_text: str, terms: list[str], word_spaced: bool) -> int:
    if not terms:
        return 0
    uniq = sorted({unicodedata.normalize("NFC", t).casefold() for t in terms if t}, key=len, reverse=True)
    if not uniq:
        return 0
    if word_spaced:
        rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(t) for t in uniq) + r")(?!\w)", re.UNICODE)
    else:
        rx = re.compile("(?:" + "|".join(re.escape(t) for t in uniq) + ")", re.UNICODE)
    return len(rx.findall(low_text))


def _check_yi_pair(src_span: str, dst_low: str, yi_ff: list[str], word_spaced: bool) -> bool:
    src_sub = len(_SUB_BILLION_YI_RE.findall(src_span))
    if src_sub <= 0:
        return False
    src_ten_plus = len(_TEN_PLUS_YI_RE.findall(src_span))
    dst_ff = _count_terms(dst_low, yi_ff, word_spaced)
    return dst_ff > src_ten_plus


def _find_lowercase_sentence_start(line: str) -> str | None:
    for m in _SENTENCE_BOUNDARY_RE.finditer(line):
        ch = m.group(1)
        if ch.islower() and ch.upper() != ch:
            return m.group(0)
    return None


def _get_arinashi_pairs(punct: dict[str, Any], eff: dict[str, Any], dst_base: str, dst_body: str) -> tuple[tuple[str, str], ...]:
    cldr = punct.get("cldr_delimiters") or eff.get("target_cldr_delimiters") or {}
    use_german_quotes = (
        (isinstance(cldr, dict) and cldr.get("quotation_start") == "„" and cldr.get("quotation_end") == "“")
        or (dst_base == "de" and "„" in dst_body)
        or punct.get("dialogue_quote_style") in {"german_low_high", "low_high_double"}
    )
    quote_pair = ("„", "“") if use_german_quotes else ("“", "”")
    return (quote_pair, ("«", "»"), ("「", "」"), ("『", "』"), ("【", "】"), ("[", "]"), ("(", ")"))


def scan_chapter_pair(
    *,
    chapter_id: int,
    source_text: str,
    reader_text: str,
    raw0_text: str | None,
    profile: dict[str, Any],
    master_terms: list[dict[str, Any]],
    watchlist: list[dict[str, Any]],
    workspace: Path | None = None,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    eff = profile["effective_config"]
    src_lang = str(profile["source_language"])
    dst_lang = str(profile["target_language"])
    src_base = src_lang.split("-", 1)[0].lower()
    dst_base = dst_lang.split("-", 1)[0].lower()
    punct = eff.get("punctuation_policy", {}) or {}
    cap_pol = eff.get("capitalization_policy", {}) or {}
    dst_markers = eff.get("target_detection_markers", {}) or {}
    dst_script = str(dst_markers.get("script", "latin")).lower()
    word_spaced = bool(eff.get("target_word_spaced", dst_script not in {"cjk_han", "japanese", "thai"}))
    min_ratio_chars = int(eff.get("min_ratio_chars", 80))

    src_nfc = unicodedata.normalize("NFC", source_text)
    rdr_nfc = unicodedata.normalize("NFC", reader_text)
    raw0_nfc = unicodedata.normalize("NFC", raw0_text) if raw0_text is not None else None

    def _add(check: str, severity: str, detail: str, snippet: str = "") -> None:
        findings.append(
            {
                "chapter_id": chapter_id,
                "check": check,
                "severity": severity,
                "detail": detail,
                "snippet": snippet[:180],
            }
        )

    # 1. Dynamic Unicode density_factor length ratio (NFC normalized, with min_ratio_chars floor)
    src_body = "\n".join(src_nfc.splitlines()[1:])
    dst_body = "\n".join(rdr_nfc.splitlines()[1:])
    src_len = _normalized_unicode_char_count(src_body)
    dst_len = _normalized_unicode_char_count(dst_body)
    if src_len >= min_ratio_chars:
        expected = float(eff["target_density_factor"]) / float(eff["source_density_factor"])
        ratio = dst_len / src_len
        if ratio < 0.45 * expected:
            _add("length_ratio_too_short", "blocking", f"ratio={ratio:.2f} < {0.45*expected:.2f} (expected ~{expected:.2f})")
        elif ratio > 2.20 * expected:
            _add("length_ratio_too_long", "warning", f"ratio={ratio:.2f} > {2.20*expected:.2f} (expected ~{expected:.2f})")

    # 2. Runaway repeated char > 20x
    m_run = RUNAWAY_RE.search(dst_body)
    if m_run:
        _add("runaway_repeated_char", "blocking", "Character repeated >20x", m_run.group(0)[:40])

    # 3. Arinashi bracket/quote parity & control chars (German „...“ and French/Russian «...» aware)
    if CONTROL_CHAR_RE.search(dst_body):
        _add("control_char", "blocking", "Unexpected ASCII control character in Reader text")
    for op, cl in _get_arinashi_pairs(punct, eff, dst_base, dst_body):
        c_op, c_cl = dst_body.count(op), dst_body.count(cl)
        if c_op != c_cl:
            _add("arinashi_pair_mismatch", "warning", f"Unbalanced {op}/{cl}: open={c_op}, close={c_cl}")

    # 4. Punctuation checks driven strictly by effective_config.punctuation_policy
    default_flag_cjk = dst_base not in {"zh", "ja"}
    if punct.get("flag_fullwidth_cjk_punct", default_flag_cjk):
        fw_hits = FW_CJK_PUNCT_RE.findall(rdr_nfc)
        if fw_hits:
            _add("fullwidth_cjk_punct", "warning", f"{len(fw_hits)} fullwidth CJK punctuation char(s): {''.join(fw_hits[:8])}")

    if punct.get("flag_fullwidth_bracket_spacing", default_flag_cjk):
        allow_sp_excl = bool(punct.get("allow_space_before_exclamation_question", False))
        br_rx = FW_BRACKET_ONLY_SPACE_RE if allow_sp_excl else FW_BRACKET_AND_PUNCT_SPACE_RE
        m_br = br_rx.search(dst_body)
        if m_br:
            _add("fullwidth_bracket_spacing", "warning", "Stray whitespace inside brackets or before !/?", m_br.group(0))

    if punct.get("flag_fullwidth_ellipsis", default_flag_cjk) and FW_ELLIPSIS_RE.search(dst_body):
        _add("fullwidth_ellipsis", "warning", "Fullwidth ellipsis '……' detected; prefer '...'")

    if dst_base not in {"zh", "ja"} and not profile.get("preserve_fullwidth_lenticular_brackets", False) and ("【" in dst_body or "】" in dst_body):
        _add("fullwidth_lenticular_bracket", "warning", "Fullwidth '【】' detected while preserve_fullwidth_lenticular_brackets=false")

    ws_rx = UNUSUAL_WS_ALLOW_NBSP_RE if punct.get("allow_nbsp", False) else UNUSUAL_WS_NO_NBSP_RE
    if punct.get("flag_unusual_whitespace", True) and ws_rx.search(dst_body):
        _add("unusual_whitespace", "warning", "Unusual whitespace detected")

    if punct.get("flag_empty_parens", True) and EMPTY_PARENS_RE.search(dst_body):
        _add("empty_parens_artifact", "warning", "Empty parentheses artifact '()'/'（）'/'[]' detected")

    if punct.get("soft_em_dash_warning", True):
        src_dashes = src_body.count("——") + src_body.count("--")
        dst_em = dst_body.count("—")
        if EM_DASH_NESTED_RE.search(dst_body) or EM_DASH_GLUED_RE.search(dst_body) or dst_em > src_dashes + 2:
            _add("em_dash_overuse", "info", f"Soft em-dash warning (count={dst_em}, src_double_dash={src_dashes})")

    # Policy-driven language-specific orthographic checks (never unconditional when [STYLE_OPTION] applies)
    if dst_base == "ja" and punct.get("omit_period_before_closing_bracket", False) and "。」" in dst_body:
        _add("ja_period_before_closing_bracket", "warning", "Sentence-final '。' before closing '」' violates omit_period_before_closing_bracket=true")
    if dst_base == "ar" and "?" in MARKUP_RE.sub(" ", dst_body):
        _add("arabic_latin_question_mark", "warning", "ASCII '?' detected in Arabic prose; prefer Arabic question mark '؟'")
    if dst_base == "hi" and DEVANAGARI_ASCII_PERIOD_RE.search(dst_body):
        _add("hindi_ascii_period", "warning", "ASCII '.' after Devanagari word; prefer purna viram (danda) '।'")

    # 5. Leftover source-script strays across FULL chapter text (exempting MASTER_GLOSSARY, [...], and valid short
    # original-script glosses inside [[note: ...]], while NEVER exempting predominantly untranslated note bodies!)
    from core.workflow.helpers import inline_notes as _inotes  # noqa: PLC0415

    src_script_re = HAN_RE if src_base == "zh" else (HANGUL_RE if src_base == "ko" else (KANA_RE if src_base == "ja" else HAN_RE))
    rdr_note_masked, note_syntax_errs = _inotes.mask_inline_notes_for_radar(rdr_nfc, source_script_re=src_script_re)
    for nerr in note_syntax_errs:
        _add("inline_note_syntax_error", "blocking", f"{nerr['code']}: {nerr['message']}")
    exempt_dst = _strip_exemptions_for_strays(rdr_note_masked, master_terms)
    if src_base == "zh" and dst_base not in {"zh", "ja"}:
        leftover = HAN_RE.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Han characters: {leftover[:5]}")
    elif src_base == "ko" and dst_base != "ko":
        leftover = HANGUL_RE.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Hangul characters: {leftover[:5]}")
    elif src_base == "ja" and dst_base != "ja":
        leftover = KANA_RE.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Kana characters: {leftover[:5]}")

    # 6. Unicode Capitalization Check (strictly respects capitalization_policy.enabled & skips caseless scripts)
    cap_enabled = bool(cap_pol.get("enabled", dst_script not in _CASELESS_SCRIPTS)) and (dst_script not in _CASELESS_SCRIPTS)
    if cap_enabled:
        if cap_pol.get("enforce_sentence_start", True):
            for ln in dst_body.splitlines():
                s = ln.strip()
                if not s:
                    continue
                bad_tok = _find_lowercase_sentence_start(s)
                if bad_tok is not None:
                    _add("latin_capitalization_check", "warning", f"Lowercase start after sentence/quote boundary: {bad_tok!r}", s)
                    break
        if cap_pol.get("lowercase_prefix_mid_sentence", False):
            custom_pref_pat = cap_pol.get("mid_sentence_prefix_regex")
            pref_re: re.Pattern[str] | None = None
            if isinstance(custom_pref_pat, str) and custom_pref_pat.strip():
                pref_re = re.compile(custom_pref_pat)
            elif not custom_pref_pat:
                if dst_base == "vi":
                    pref_re = MID_SENTENCE_PREFIX_VI_RE
                elif dst_base == "en":
                    pref_re = MID_SENTENCE_PREFIX_EN_RE
            if pref_re is not None:
                for ln in dst_body.splitlines():
                    s = ln.strip()
                    if not s:
                        continue
                    m_pref = pref_re.search(s)
                    if m_pref:
                        _add("mid_sentence_prefix_capitalization", "warning", f"Check mid-sentence capitalized generic prefix: {m_pref.group(0)!r}", s)
                        break

    # Paragraph alignment (used by Magnitude & Source-Pair Stale Error Gate)
    src_paras = [ln.strip() for ln in src_body.splitlines() if ln.strip()]
    dst_paras = [ln.strip() for ln in dst_body.splitlines() if ln.strip()]
    aligned_pairs = list(zip(src_paras, dst_paras)) if src_paras and len(src_paras) == len(dst_paras) else None

    # 7b. Colloquial CJK Shorthand Numerals in Prose (三百五 -> 350, 两千五 -> 2500, 一万五 -> 15000; headings keep colloquial_shorthand=False)
    if src_base == "zh":
        colloq_re = re.compile(r"(?:[一二两三四五六七八九十百千万億亿零〇]{2,})")
        sh_pairs = aligned_pairs if aligned_pairs is not None else [(src_body, dst_body)]
        for seg_src, seg_dst in sh_pairs:
            for m_sh in colloq_re.finditer(seg_src):
                tok = m_sh.group(0)
                v_strict = c.parse_chinese_numeral(tok, colloquial_shorthand=False)
                v_colloq = c.parse_chinese_numeral(tok, colloquial_shorthand=True)
                if v_strict is not None and v_colloq is not None and v_colloq != v_strict:
                    # Advisory: flag if target contains the naive strict value (e.g. 305) without the true colloquial value (350)
                    s_bad = str(v_strict)
                    s_good = str(v_colloq)
                    s_good_sep = f"{v_colloq:,}"
                    s_good_dot = s_good_sep.replace(",", ".")
                    if (
                        re.search(rf"(?<!\d){re.escape(s_bad)}(?!\d)", seg_dst)
                        and not any(
                            re.search(rf"(?<!\d){re.escape(g)}(?!\d)", seg_dst)
                            for g in (s_good, s_good_sep, s_good_dot)
                        )
                    ):
                        _add(
                            "cjk_colloquial_numeral_mismatch",
                            "warning",
                            f"Colloquial CJK numeral {tok!r} = {v_colloq} (not {v_strict}); verify target prose",
                            seg_dst,
                        )
                        break

    # 7. Count-Aware & Clause-Aligned CJK/KO Magnitude Mismatch (亿/億/억 & 万/萬/만 across all 16 targets)
    if src_base in {"zh", "ja", "ko"} or any(ch in src_body for ch in ("亿", "億", "억", "万", "萬", "만")):
        mag_cfg = eff.get("target_magnitude_false_friends")
        if not isinstance(mag_cfg, dict):
            mag_cfg = _LEGACY_MAGNITUDE_FALLBACK if dst_base in {"en", "vi"} else {}
        yi_ff = list(mag_cfg.get("yi_false_friends", []) or [])
        wan_ff = list(mag_cfg.get("wan_false_friends", []) or [])
        wan_ok = list(mag_cfg.get("wan_valid_multipliers", []) or [])
        mag_pairs = aligned_pairs if aligned_pairs is not None else [(src_body, dst_body)]
        yi_flagged = False
        wan_flagged = False
        for seg_src, seg_dst in mag_pairs:
            seg_dst_low = _fold_for_lang(seg_dst, dst_lang)
            if not yi_flagged and yi_ff:
                yi_hit = _check_yi_pair(seg_src, seg_dst_low, yi_ff, word_spaced)
                if not yi_hit:
                    src_clauses = [cl.strip() for cl in _CLAUSE_SPLIT_RE.split(seg_src) if cl.strip()]
                    dst_clauses = [cl.strip() for cl in _CLAUSE_SPLIT_RE.split(seg_dst_low) if cl.strip()]
                    if len(src_clauses) == len(dst_clauses) and len(src_clauses) > 1:
                        for sc, dc in zip(src_clauses, dst_clauses):
                            if _check_yi_pair(sc, dc, yi_ff, word_spaced):
                                yi_hit = True
                                break
                if yi_hit:
                    _add(
                        "cjk_magnitude_mismatch",
                        "blocking",
                        f"Source uses 亿/億/억 (100M) with insufficient >=10x count, but target uses magnitude false friend ({yi_ff[:3]})",
                        seg_dst,
                    )
                    yi_flagged = True
            if not wan_flagged and wan_ff:
                src_small_wan = len(_SMALL_WAN_RE.findall(seg_src))
                if src_small_wan > 0:
                    src_big_wan = len(_BIG_WAN_RE.findall(seg_src))
                    dst_wan_ff = _count_terms(seg_dst_low, wan_ff, word_spaced)
                    dst_wan_ok = _count_terms(seg_dst_low, wan_ok, word_spaced)
                    if dst_wan_ff > src_big_wan and dst_wan_ok < src_small_wan:
                        _add(
                            "cjk_magnitude_mismatch",
                            "warning",
                            f"Source uses 万/萬/만 (10,000) without >=100x multiplier; verify target scale ({wan_ff[:3]})",
                            seg_dst,
                        )
                        wan_flagged = True

    # 8. Source-Pair Stale Error Gate & Locked Branch-A Term Check (casefold + tr İ/ı + inflected info downgrade)
    dst_body_folded = _fold_for_lang(dst_body, dst_lang)
    target_inflected = bool(eff.get("target_inflected", False))
    for term in master_terms:
        if term.get("decision_status") == "approved" and term.get("target_lock") == "ceo_lock":
            src_t = unicodedata.normalize("NFC", str(term.get("source", "")))
            dst_t = unicodedata.normalize("NFC", str(term.get("target", "")))
            if src_t and dst_t and src_t in src_body and _fold_for_lang(dst_t, dst_lang) not in dst_body_folded:
                if target_inflected:
                    _add(
                        "locked_glossary_term_missing",
                        "info",
                        f"Locked term {src_t!r} -> {dst_t!r} exact lemma missing (inflected target language: verify declined/conjugated form)",
                    )
                else:
                    _add("locked_glossary_term_missing", "warning", f"Locked term {src_t!r} -> {dst_t!r} missing in Reader chapter")
        for dep in term.get("deprecated_targets", []) or []:
            stale_t = unicodedata.normalize("NFC", str(dep["stale_target"]))
            src_exact = unicodedata.normalize("NFC", str(dep["source_exact"]))
            stale_folded = _fold_for_lang(stale_t, dst_lang)
            if not stale_t or stale_folded not in dst_body_folded:
                continue
            if aligned_pairs is not None:
                found_blocking = False
                found_exception = False
                for sp_ln, dp_ln in aligned_pairs:
                    if stale_folded in _fold_for_lang(dp_ln, dst_lang):
                        if src_exact in sp_ln:
                            found_blocking = True
                        else:
                            found_exception = True
                if found_blocking:
                    _add(
                        "deprecated_target_resurfaced",
                        "blocking",
                        f"Stale target {stale_t!r} paired with source {src_exact!r}; prefer {dep['replacement']!r}",
                    )
                if found_exception:
                    _add(
                        "SOURCE_EXPLICIT_EXCEPTION",
                        "info",
                        f"Term {stale_t!r} appears in paragraph without paired source {src_exact!r}; treated as SOURCE-EXPLICIT EXCEPTION",
                    )
            else:
                if src_exact in src_body:
                    _add(
                        "deprecated_target_resurfaced",
                        "blocking",
                        f"Stale target {stale_t!r} paired with source {src_exact!r}; prefer {dep['replacement']!r}",
                    )
                else:
                    _add(
                        "SOURCE_EXPLICIT_EXCEPTION",
                        "info",
                        f"Term {stale_t!r} appears without paired source {src_exact!r}; treated as SOURCE-EXPLICIT EXCEPTION",
                    )

    # 9. W4 Watchlist triggers
    for w in watchlist:
        if unicodedata.normalize("NFC", str(w["term_source"])) in src_body:
            _add("w4_watchlist_hit", "warning", f"Branch {w['branch']} term {w['term_source']!r} -> verify {w['expected_target']!r}")

    # 10. Intra-lingual RAW0 <-> Reader alignment safety check
    if raw0_nfc is not None:
        r0_paras = [ln.strip() for ln in raw0_nfc.splitlines()[1:] if ln.strip()]
        rd_paras = [ln.strip() for ln in dst_body.splitlines() if ln.strip()]
        if r0_paras and rd_paras:
            sim = difflib.SequenceMatcher(None, "\n".join(r0_paras), "\n".join(rd_paras)).ratio()
            if abs(len(r0_paras) - len(rd_paras)) > max(3, int(len(r0_paras) * 0.35)) and sim < 0.35:
                _add("MANUAL_ALIGN_REQUIRED", "warning", f"Paragraph divergence RAW0({len(r0_paras)}) vs Reader({len(rd_paras)}), ratio={sim:.2f}")

    # 11. CAP-02 Advisory Parity Checks (longest-match, mixed-script, reverse leak, double-bracket, duplicate paragraph, zh OCR)
    # 11a. Longest-match active glossary coverage (suppress shorter substrings covered by a longer active source match)
    active_alias_specs: list[tuple[str, str, str]] = []
    for term in master_terms:
        if not isinstance(term, dict) or term.get("decision_status", "approved") != "approved":
            continue
        dst_t = unicodedata.normalize("NFC", str(term.get("target", "")).strip())
        if not dst_t:
            continue
        for raw_al in [term.get("source", ""), *(term.get("source_variants") or [])]:
            al = unicodedata.normalize("NFC", str(raw_al or "").strip())
            if al:
                active_alias_specs.append((al, dst_t, str(term.get("target_lock", "open"))))
    active_alias_specs.sort(key=lambda x: (-len(x[0]), x[0], x[1]))
    covered_spans: list[tuple[int, int]] = []
    seen_lm_missing: set[tuple[str, str]] = set()
    for al, dst_t, tlock in active_alias_specs:
        if al not in src_body:
            continue
        pos = 0
        uncovered_hit = False
        while True:
            idx = src_body.find(al, pos)
            if idx < 0:
                break
            end_idx = idx + len(al)
            if not any(cs <= idx and end_idx <= ce for cs, ce in covered_spans):
                covered_spans.append((idx, end_idx))
                uncovered_hit = True
            pos = idx + len(al)
        if uncovered_hit and tlock != "ceo_lock" and _fold_for_lang(dst_t, dst_lang) not in dst_body_folded:
            key = (al, dst_t)
            if key not in seen_lm_missing:
                seen_lm_missing.add(key)
                _add(
                    "glossary_longest_match",
                    "info",
                    f"Active longest-match term {al!r} -> {dst_t!r} absent from Reader chapter (advisory)",
                )

    # 11b. Reverse glossary leak (target proper term appears in Reader while NO source variant appears in Source)
    seen_rev_leak: set[str] = set()
    for term in master_terms:
        if not isinstance(term, dict) or term.get("decision_status", "approved") in {"deprecated", "branch_c_watchlist"}:
            continue
        dst_t = unicodedata.normalize("NFC", str(term.get("target", "")).strip())
        if len(dst_t) < 4:
            continue
        dst_f = _fold_for_lang(dst_t, dst_lang)
        if dst_f in seen_rev_leak or dst_f not in dst_body_folded:
            continue
        aliases = [
            unicodedata.normalize("NFC", str(x or "").strip())
            for x in [term.get("source", ""), *(term.get("source_variants") or [])]
        ]
        aliases = [a for a in aliases if a]
        if aliases and not any(a in src_nfc for a in aliases):
            seen_rev_leak.add(dst_f)
            _add(
                "reverse_glossary_leak",
                "info",
                f"Glossary target {dst_t!r} appears in Reader without matching source variant {aliases[:3]!r} in Source (advisory)",
            )

    # 11c. Mixed source+target script inside the same paragraph (half-translated line advisory)
    src_script_rx = (
        HAN_RE if (src_base == "zh" and dst_base not in {"zh", "ja"})
        else (KANA_RE if (src_base == "ja" and dst_base != "ja")
        else (HANGUL_RE if (src_base == "ko" and dst_base != "ko") else None))
    )
    if src_script_rx is not None:
        for para in dst_paras:
            ex_p = _strip_exemptions_for_strays(para, master_terms)
            if src_script_rx.search(ex_p) and sum(1 for ch in ex_p if ch.isalpha() and not src_script_rx.match(ch)) >= 4:
                _add("mixed_source_target", "info", "Paragraph mixes untranslated source script with target text (advisory)", para)
                break

    # 11d. Stray doubled brackets ([[...]], 【【...】】, ((...)), 《《...》》)
    m_dbl = re.search(r"\[\[|\]\]|【【|】】|\(\(|\)\)|《《|》》", dst_body)
    if m_dbl:
        _add("double_bracket", "info", f"Doubled bracket artifact {m_dbl.group(0)!r} detected (advisory)", m_dbl.group(0))

    # 11e. Duplicate normalized paragraph >= 60 chars inside same chapter
    seen_para_norms: set[str] = set()
    for para in dst_paras:
        norm_p = re.sub(r"\s+", " ", para).strip()
        if len(norm_p) >= 60:
            if norm_p in seen_para_norms:
                _add("duplicate_paragraph", "info", f"Duplicate paragraph (>=60 chars, len={len(norm_p)}) in Reader (advisory)", norm_p)
                break
            seen_para_norms.add(norm_p)

    # 11f. Optional zh OCR artifacts (_ / ...? / stray °) — advisory only
    if src_base == "zh" and dst_base != "zh" and punct.get("flag_zh_ocr_advisory", True):
        m_ocr = re.search(r"(?:^|\s)_(?:\s|$)|\.\.\.\?|(?<![0-9])°", dst_body)
        if m_ocr:
            _add("zh_ocr_artifact", "info", f"Possible Chinese OCR artifact {m_ocr.group(0).strip()!r} (advisory)", m_ocr.group(0))

    # 11g. Multilingual script-aware explicit_profanity advisory (preset + NOVEL_PROFILE policy-driven, 0 hardcoded language terms)
    prof_pol = c.resolve_profanity_policy(profile, workspace=workspace)
    if prof_pol.get("enabled", False):
        for para in dst_paras:
            for ph in c.scan_explicit_profanity(para, prof_pol):
                _add(
                    "explicit_profanity",
                    "info",
                    f"Explicit profanity token {ph['matched_text']!r} (matcher={ph['matcher_mode']}, strategy={prof_pol.get('strategy')}; advisory)",
                    ph["matched_text"],
                )

    return findings


def cmd_scan(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=bd / "staging")

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")

    src_bytes = c.read_bytes_strict(bd / "SOURCE_CLEAN.txt")
    rdr_bytes = c.read_bytes_strict(bd / "Reader_CURRENT.txt")
    if not src_bytes.strip() or not rdr_bytes.strip():
        raise c.UNTWError(c.EXIT_IO, "EMPTY_RADAR_INPUT", "SOURCE_CLEAN.txt or Reader_CURRENT.txt is empty.")
    raw0_bytes = c.read_bytes_strict(bd / "RAW0.txt") if (bd / "RAW0.txt").is_file() else None

    openers = c.get_dialogue_openers(profile)
    tgt_re = c.get_target_heading_regex(profile)
    tgt_num_re = c.get_target_number_regex(profile)
    src_spans = {
        s.chapter_num: s
        for s in c.parse_chapters_from_bytes(
            src_bytes,
            profile["chapter_heading_regex"],
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=openers,
        )
    }
    rdr_spans = {
        s.chapter_num: s
        for s in c.parse_chapters_from_bytes(
            rdr_bytes, tgt_re, dialogue_openers=openers, target_number_regex=tgt_num_re
        )
    }
    r0_spans = (
        {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                raw0_bytes, tgt_re, dialogue_openers=openers, target_number_regex=tgt_num_re
            )
        }
        if raw0_bytes
        else {}
    )

    all_findings: list[dict[str, Any]] = []
    for ch in bstate["active_chapters"]:
        if ch not in src_spans or ch not in rdr_spans:
            all_findings.append({"chapter_id": ch, "check": "chapter_missing", "severity": "blocking", "detail": f"Chapter {ch} missing in source or reader", "snippet": ""})
            continue
        all_findings.extend(
            scan_chapter_pair(
                chapter_id=ch,
                source_text=src_spans[ch].normalized_text,
                reader_text=rdr_spans[ch].normalized_text,
                raw0_text=r0_spans[ch].normalized_text if ch in r0_spans else None,
                profile=profile,
                master_terms=mg.get("terms", []),
                watchlist=bstate.get("w4_watchlist", []),
                workspace=workspace,
            )
        )

    prov_p = out_p.with_name(out_p.name + ".provenance.json")
    c.assert_no_junction_escape(prov_p, bd / "staging")
    if prov_p.is_file():
        prov_p.unlink()
    out_lines = [json.dumps(f, ensure_ascii=False) for f in all_findings]
    out_sha = c.atomic_write_bytes(out_p, ("\n".join(out_lines) + ("\n" if out_lines else "")).encode("utf-8"), allowed_root=nd)
    prov_doc = {
        "schema_version": 1,
        "novel_id": args.novel,
        "batch_id": args.batch,
        "radar_file": out_p.name,
        "radar_sha256": out_sha,
        "reader_sha256": c.sha256_bytes(rdr_bytes),
        "source_sha256": c.sha256_bytes(src_bytes),
        "generated_at": c.utc_now_iso(),
    }
    prov_sha = c.atomic_write_bytes(
        prov_p,
        (json.dumps(prov_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        allowed_root=nd,
    )
    blocking = sum(1 for f in all_findings if f["severity"] == "blocking")
    return {
        "status": "OK",
        "chapters_scanned": len(bstate["active_chapters"]),
        "total_findings": len(all_findings),
        "blocking_findings": blocking,
        "out_path": str(out_p),
        "out_sha256": out_sha,
        "provenance_out": str(prov_p),
        "provenance_sha256": prov_sha,
    }


def _compile_sweep_patterns(pat_obj: dict[str, Any], pat_path: Path) -> tuple[str, list[tuple[str, re.Pattern[str]]], list[tuple[str, re.Pattern[str]]], str]:
    family_id = str(pat_obj.get("family_id") or pat_path.stem)
    direction = str(pat_obj.get("direction") or pat_obj.get("mode") or "target")

    def _compile_list(raw_items: Any, prefix: str) -> list[tuple[str, re.Pattern[str]]]:
        if raw_items is None:
            return []
        if not isinstance(raw_items, list):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"{prefix} must be a list in {pat_path}")
        compiled: list[tuple[str, re.Pattern[str]]] = []
        for idx, item in enumerate(raw_items):
            if isinstance(item, str):
                pid = f"{prefix}_{idx + 1}"
                raw_rx = item
                flags = re.IGNORECASE
            elif isinstance(item, dict):
                pid = str(item.get("pattern_id") or item.get("id") or f"{prefix}_{idx + 1}")
                raw_rx = str(item.get("regex") or item.get("pattern") or "")
                flags = 0 if bool(item.get("case_sensitive", False)) else re.IGNORECASE
            else:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Invalid pattern entry at {prefix}[{idx}]")
            if not raw_rx:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Empty regex at {prefix}[{idx}]")
            try:
                rx = re.compile(raw_rx, flags)
            except re.error as exc:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Invalid regex in {pid!r}: {exc}") from exc
            if rx.search("") is not None:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Zero-width sweep pattern forbidden ({pid!r}): {raw_rx!r}")
            compiled.append((pid, rx))
        return compiled

    patterns = _compile_list(pat_obj.get("patterns", []), "pat")
    src_patterns = _compile_list(pat_obj.get("source_patterns", []), "src_pat")
    return family_id, patterns, src_patterns, direction


def cmd_sweep_family(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=bd / "staging")
    pat_p = c.check_input_path(
        args.pattern_file,
        workspace,
        novel_id=args.novel,
        allowed_roots=(nd, workspace / "user_config", _REPO_ROOT / "presets"),
    )
    pat_obj = vs.strict_json_loads(c.read_utf8_strict(pat_p))
    if not isinstance(pat_obj, dict):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", "Pattern file must contain a JSON object.")
    family_id, patterns, src_patterns, pat_direction = _compile_sweep_patterns(pat_obj, pat_p)
    direction = str(getattr(args, "direction", None) or pat_direction or "target")
    if direction not in {"target", "target_to_source_reverse"}:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_DIRECTION", f"Unsupported sweep direction: {direction!r}")

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    openers = c.get_dialogue_openers(profile)
    rdr_spans = c.parse_chapters_from_bytes(
        c.read_bytes_strict(bd / "Reader_CURRENT.txt"),
        c.get_target_heading_regex(profile),
        dialogue_openers=openers,
        target_number_regex=c.get_target_number_regex(profile),
    )
    src_spans: dict[int, c.ChapterSpan] = {}
    src_clean_p = bd / "SOURCE_CLEAN.txt"
    if src_clean_p.is_file():
        src_spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                c.read_bytes_strict(src_clean_p),
                profile["chapter_heading_regex"],
                false_heading_guards=profile.get("false_heading_guards", []),
                dialogue_openers=openers,
            )
        }
    elif direction == "target_to_source_reverse":
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "SOURCE_CLEAN_MISSING",
            f"Reverse family sweep requires SOURCE_CLEAN.txt in batch {args.batch!r}.",
        )

    def _nonempty_map(lines: list[str]) -> tuple[list[int], list[str]]:
        idx_map: list[int] = []
        nonempty_lines: list[str] = []
        cursor = 0
        for ln in lines:
            if ln.strip():
                cursor += 1
                idx_map.append(cursor)
                nonempty_lines.append(ln.strip())
            else:
                idx_map.append(0)
        return idx_map, nonempty_lines

    def _aligned_ctx(src_sp: c.ChapterSpan | None, cur_nonempty: int, rdr_ne_count: int, line_idx: int) -> tuple[str, bool]:
        if src_sp is None:
            return "", False
        s_lines = src_sp.normalized_text.splitlines()
        s_ne = [sln.strip() for sln in s_lines if sln.strip()]
        if s_ne and len(s_ne) == rdr_ne_count and cur_nonempty >= 1:
            return s_ne[cur_nonempty - 1], True
        if s_lines:
            approx = min(len(s_lines) - 1, max(0, line_idx if line_idx < len(s_lines) else cur_nonempty - 1))
            return s_lines[approx].strip(), False
        return "", False

    hits: list[dict[str, Any]] = []
    scan_source_reverse = direction == "target_to_source_reverse" and not patterns and bool(src_patterns)
    if scan_source_reverse:
        rdr_by_ch = {s.chapter_num: s for s in rdr_spans}
        for ch_num in sorted(src_spans):
            s_sp = src_spans[ch_num]
            s_lines = s_sp.normalized_text.splitlines()
            s_ne_map, s_ne_lines = _nonempty_map(s_lines)
            r_sp = rdr_by_ch.get(ch_num)
            r_lines = r_sp.normalized_text.splitlines() if r_sp else []
            r_ne = [rln.strip() for rln in r_lines if rln.strip()]
            for idx, ln in enumerate(s_lines):
                cur_ne = s_ne_map[idx]
                tgt_ctx = ""
                aligned = False
                if r_lines:
                    if r_ne and len(r_ne) == len(s_ne_lines) and cur_ne >= 1:
                        tgt_ctx = r_ne[cur_ne - 1]
                        aligned = True
                    else:
                        approx = min(len(r_lines) - 1, max(0, idx if idx < len(r_lines) else cur_ne - 1))
                        tgt_ctx = r_lines[approx].strip()
                ctx = "\n".join(s_lines[max(0, idx - 1) : min(len(s_lines), idx + 2)])
                for pid, pat in src_patterns:
                    for m in pat.finditer(ln):
                        if m.start() == m.end():
                            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Zero-width match forbidden ({pid!r})")
                        hits.append(
                            {
                                "hit_id": f"sweep_{len(hits) + 1:04d}",
                                "family_id": family_id,
                                "pattern_id": pid,
                                "chapter_id": ch_num,
                                "line_index": idx + 1,
                                "abs_line": s_sp.start_line + idx,
                                "nonempty_idx": cur_ne,
                                "span": [m.start(), m.end()],
                                "matched_text": m.group(0),
                                "pattern": pat.pattern,
                                "context": ctx,
                                "source_context": ln.strip(),
                                "target_context": tgt_ctx,
                                "source_context_aligned": aligned,
                                "direction": direction,
                            }
                        )
    else:
        for sp in rdr_spans:
            lines = sp.normalized_text.splitlines()
            ne_map, ne_lines = _nonempty_map(lines)
            src_sp = src_spans.get(sp.chapter_num)
            for idx, ln in enumerate(lines):
                cur_ne = ne_map[idx]
                src_ctx, src_aligned = _aligned_ctx(src_sp, cur_ne, len(ne_lines), idx)
                ctx = "\n".join(lines[max(0, idx - 1) : min(len(lines), idx + 2)])
                for pid, pat in patterns:
                    for m in pat.finditer(ln):
                        if m.start() == m.end():
                            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Zero-width match forbidden ({pid!r})")
                        hit: dict[str, Any] = {
                            "hit_id": f"sweep_{len(hits) + 1:04d}",
                            "family_id": family_id,
                            "pattern_id": pid,
                            "chapter_id": sp.chapter_num,
                            "line_index": idx + 1,
                            "abs_line": sp.start_line + idx,
                            "nonempty_idx": cur_ne,
                            "span": [m.start(), m.end()],
                            "matched_text": m.group(0),
                            "pattern": pat.pattern,
                            "context": ctx,
                            "source_context": src_ctx,
                            "source_context_aligned": src_aligned,
                        }
                        if direction == "target_to_source_reverse":
                            hit["direction"] = direction
                            if src_patterns:
                                hit["source_pattern_hits"] = [
                                    spid for spid, srx in src_patterns if src_ctx and srx.search(src_ctx)
                                ]
                        hits.append(hit)

    c.atomic_write_bytes(out_p, ("\n".join(json.dumps(h, ensure_ascii=False) for h in hits) + ("\n" if hits else "")).encode("utf-8"), allowed_root=nd)
    return {"status": "OK", "family_id": family_id, "direction": direction, "hits": len(hits), "out_path": str(out_p)}


def cmd_sweep_posted(args: Any, workspace: Path) -> dict[str, Any]:
    """Read-only Scope-2 sweep across latest POSTED reader files from CHAPTER_MAP.csv (0 writes to posted files)."""
    nd = c.get_novel_dir(workspace, args.novel)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    edition_id = str(getattr(args, "edition", None) or profile["primary_edition_id"]).strip()
    c.validate_safe_id(edition_id, "edition_id", max_len=40)

    pat_p = c.check_input_path(
        args.pattern_file,
        workspace,
        novel_id=args.novel,
        allowed_roots=(nd, workspace / "user_config", _REPO_ROOT / "presets"),
    )
    pat_obj = vs.strict_json_loads(c.read_utf8_strict(pat_p))
    if not isinstance(pat_obj, dict):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", "Pattern file must contain a JSON object.")
    family_id, patterns, _src_patterns, _pat_direction = _compile_sweep_patterns(pat_obj, pat_p)
    if not patterns:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", "sweep-posted requires non-empty patterns[] in pattern file.")

    wanted_chs: set[int] | None = None
    if getattr(args, "chapters", None):
        wanted_chs = set(c.parse_chapter_selection(args.chapters))

    cmap = c.load_chapter_map(nd)
    posted_rows = c.posted_chapters_for_edition(cmap, edition_id)
    openers = c.get_dialogue_openers(profile)
    heading_re = c.get_target_heading_regex(profile)
    num_re = c.get_target_number_regex(profile)

    # Deduplicate file reads by normalized posted_reader_relpath
    file_to_chapters: dict[str, list[int]] = {}
    unreadable_chapters: list[dict[str, Any]] = []
    for ch in sorted(posted_rows):
        if wanted_chs is not None and ch not in wanted_chs:
            continue
        rel = str(posted_rows[ch].get("posted_reader_relpath") or "").strip()
        if not rel:
            unreadable_chapters.append({"chapter_id": ch, "reason": "no_posted_reader_relpath"})
            continue
        file_to_chapters.setdefault(rel, []).append(ch)

    hits: list[dict[str, Any]] = []
    scanned_chapters: list[int] = []
    scanned_files: list[str] = []
    for rel, ch_list in sorted(file_to_chapters.items()):
        try:
            fp = c.assert_no_junction_escape(nd / rel, nd)
        except c.UNTWError:
            for ch in ch_list:
                unreadable_chapters.append({"chapter_id": ch, "file": rel, "reason": "path_containment_violation"})
            continue
        if not fp.is_file():
            for ch in ch_list:
                unreadable_chapters.append({"chapter_id": ch, "file": rel, "reason": "file_missing"})
            continue
        scanned_files.append(rel)
        spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                c.read_bytes_strict(fp),
                heading_re,
                dialogue_openers=openers,
                target_number_regex=num_re,
                false_heading_guards=profile.get("false_heading_guards"),
            )
        }
        for ch in ch_list:
            sp = spans.get(ch)
            if sp is None:
                unreadable_chapters.append({"chapter_id": ch, "file": rel, "reason": "chapter_missing_in_file"})
                continue
            expected_sha = str(posted_rows[ch].get("chapter_byte_sha256") or "").strip().lower()
            if expected_sha and sp.byte_sha256 != expected_sha:
                unreadable_chapters.append(
                    {
                        "chapter_id": ch,
                        "file": rel,
                        "reason": "sha_drift",
                        "expected_sha256": expected_sha,
                        "live_sha256": sp.byte_sha256,
                    }
                )
                continue
            scanned_chapters.append(ch)
            lines = sp.normalized_text.splitlines()
            for idx, ln in enumerate(lines):
                ctx = "\n".join(lines[max(0, idx - 1) : min(len(lines), idx + 2)])
                for pid, pat in patterns:
                    for m in pat.finditer(ln):
                        if m.start() == m.end():
                            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Zero-width match forbidden ({pid!r})")
                        hits.append(
                            {
                                "hit_id": f"posted_sweep_{len(hits) + 1:04d}",
                                "advisory": True,
                                "read_only": True,
                                "edition_id": edition_id,
                                "family_id": family_id,
                                "pattern_id": pid,
                                "chapter_id": ch,
                                "file": rel,
                                "line": idx + 1,
                                "abs_line": sp.start_line + idx,
                                "matched_text": m.group(0),
                                "match_pattern": pat.pattern,
                                "before": ln,
                                "context": ctx,
                            }
                        )

    out_path_str: str | None = None
    if getattr(args, "out", None):
        st_root = nd / "staging"
        st_root.mkdir(parents=True, exist_ok=True)
        out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=st_root)
        # Protect every posted_reader_relpath registered in CHAPTER_MAP.csv from ever being overwritten by a report
        out_resolved = Path(os.path.realpath(out_p))
        for r in cmap:
            prel = str(r.get("posted_reader_relpath") or "").strip()
            if prel:
                try:
                    p_abs = Path(os.path.realpath(nd / prel))
                except OSError:
                    continue
                if p_abs == out_resolved:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "FORBIDDEN_OUTPUT_PATH",
                        f"Refusing to overwrite POSTED snapshot referenced by CHAPTER_MAP.csv: {prel!r}",
                    )
        report_bytes = ("\n".join(json.dumps(h, ensure_ascii=False) for h in hits) + ("\n" if hits else "")).encode("utf-8")
        out_p.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive atomic creation (O_CREAT|O_EXCL via staged hardlink) prevents racing overwrites of any existing file/snapshot
        tmp_rep = out_p.parent / f".{out_p.name}.stage.{os.getpid()}.{c.sha256_bytes(report_bytes)[:8]}"
        try:
            c.atomic_write_bytes(tmp_rep, report_bytes, allowed_root=nd)
            try:
                os.link(tmp_rep, out_p)
            except FileExistsError as exc:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "OUTPUT_ALREADY_EXISTS",
                    f"Refusing to overwrite existing file at sweep-posted --out: {out_p}",
                ) from exc
        finally:
            try:
                if tmp_rep.exists():
                    tmp_rep.unlink()
            except OSError:
                pass
        out_path_str = str(out_p)

    return {
        "status": "OK",
        "read_only": True,
        "advisory_only": True,
        "novel_id": args.novel,
        "edition_id": edition_id,
        "family_id": family_id,
        "scanned_files": scanned_files,
        "scanned_chapters": sorted(scanned_chapters),
        "unreadable_or_unlinked_chapters": unreadable_chapters,
        "total_hits": len(hits),
        "out_path": out_path_str,
        "hits": hits if out_path_str is None else hits[:50],
    }


def compact_radar_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Lossless worker-facing W4 radar view: versioned envelope avoids any key collision with original records."""
    out: list[dict[str, Any]] = []
    for rec in records:
        if "_radar_compact_v" in rec or "_wrapped" in rec:
            out.append({"_radar_compact_v": 1, "_wrapped": True, "record": dict(rec)})
            continue
        cr = dict(rec)
        det = cr.get("detail")
        if (
            isinstance(det, dict)
            and "context_sentences" in cr
            and "reader_context_sentences" in det
            and det.get("reader_context_sentences") == cr.get("context_sentences")
        ):
            d2 = dict(det)
            d2.pop("reader_context_sentences", None)
            cr["detail"] = d2
            cr["_radar_compact_v"] = 1
        out.append(cr)
    return out


def expand_compact_radar_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Exact 100% lossless roundtrip restoration for compact worker-facing W4 radar view."""
    out: list[dict[str, Any]] = []
    for rec in records:
        if rec.get("_radar_compact_v") == 1 and rec.get("_wrapped") is True and isinstance(rec.get("record"), dict):
            out.append(dict(rec["record"]))
            continue
        rr = dict(rec)
        if rr.pop("_radar_compact_v", None) == 1:
            det = rr.get("detail")
            if isinstance(det, dict) and "context_sentences" in rr:
                d2 = dict(det)
                d2["reader_context_sentences"] = rr["context_sentences"]
                rr["detail"] = d2
        out.append(rr)
    return out


def cmd_compact_view(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    in_p = c.check_input_path(args.input, workspace, novel_id=args.novel, allowed_root=nd)
    out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=bd / "staging")
    out_p = c.assert_safe_report_output(out_p, nd, forbidden_paths=(in_p,))
    raw_bytes = c.read_bytes_strict(in_p)
    records = [vs.strict_json_loads(ln) for ln in raw_bytes.decode("utf-8").splitlines() if ln.strip()]
    if getattr(args, "chapters", None):
        ch_set = set(c.parse_chapter_selection(args.chapters))
        records = [r for r in records if r.get("chapter_id") in ch_set]
    compact = compact_radar_records(records)
    comp_bytes = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in compact).encode("utf-8")
    out_sha = c.atomic_write_bytes(out_p, comp_bytes, allowed_root=nd)
    return {
        "status": "OK",
        "operation": "radar.compact-view",
        "novel_id": args.novel,
        "batch_id": args.batch,
        "record_count": len(compact),
        "input_bytes": len(raw_bytes),
        "output_bytes": len(comp_bytes),
        "out": str(out_p),
        "out_sha256": out_sha,
    }


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="radar.py", description="UNTW Deterministic Multilang Radar & Family Sweeper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_sc = sub.add_parser("scan")
    p_sc.add_argument("--novel", required=True)
    p_sc.add_argument("--batch", required=True)
    p_sc.add_argument("--out", required=True)

    p_sw = sub.add_parser("sweep-family")
    p_sw.add_argument("--novel", required=True)
    p_sw.add_argument("--batch", default=None)
    p_sw.add_argument("--pattern-file", required=True)
    p_sw.add_argument("--out", default=None)
    p_sw.add_argument("--direction", choices=("target", "target_to_source_reverse"), default=None)
    p_sw.add_argument("--posted-history", action="store_true", help="Read-only scan across POSTED chapters from CHAPTER_MAP.csv")
    p_sw.add_argument("--edition", default=None)
    p_sw.add_argument("--chapters", default=None)

    p_sp = sub.add_parser("sweep-posted")
    p_sp.add_argument("--novel", required=True)
    p_sp.add_argument("--pattern-file", required=True)
    p_sp.add_argument("--edition", default=None)
    p_sp.add_argument("--chapters", default=None)
    p_sp.add_argument("--out", default=None)

    p_cv = sub.add_parser("compact-view")
    p_cv.add_argument("--novel", required=True)
    p_cv.add_argument("--batch", required=True)
    p_cv.add_argument("--in", dest="input", required=True)
    p_cv.add_argument("--out", required=True)
    p_cv.add_argument("--chapters", default=None)

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    with c.helper_lease(workspace, op=f"radar:{args.subcmd}"):
        if args.subcmd == "scan":
            res = cmd_scan(args, workspace)
        elif args.subcmd == "sweep-posted":
            res = cmd_sweep_posted(args, workspace)
        elif args.subcmd == "sweep-family" and bool(getattr(args, "posted_history", False)):
            if args.batch and args.out:
                batch_res = cmd_sweep_family(args, workspace)
                # Run Scope-2 historical POSTED sweep read-only without clobbering the batch sweep --out file
                saved_out = args.out
                args.out = None
                try:
                    hist_res = cmd_sweep_posted(args, workspace)
                finally:
                    args.out = saved_out
                res = {**batch_res, "posted_history": hist_res}
            else:
                res = cmd_sweep_posted(args, workspace)
        elif args.subcmd == "sweep-family":
            if not args.batch or not args.out:
                raise c.UNTWError(c.EXIT_USAGE, "CLI_USAGE_ERROR", "sweep-family requires --batch and --out unless --posted-history is set.")
            res = cmd_sweep_family(args, workspace)
        elif args.subcmd == "compact-view":
            res = cmd_compact_view(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""UNTW Deterministic Multilang Layer-1 Radar & Layer-3 Family Sweeper (0-Token)."""

from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers.terms import normalize_watch, review_terms, old_names, _fold_for_lang, uncovered, target_context, current_labels, watch_rows, validate_master
from core.workflow.helpers.terms import term_matches_in_text, _term_aliases
from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

RUNAWAY_RE = re.compile(r"(.)\1{20,}")
FW_CJK_PUNCT_RE = re.compile(r"[，。！？；：、￥％]")
FW_BRACKET_ONLY_SPACE_RE = re.compile(r"(?:[【「『\[]\s+|\s+[】」』\]])")
FW_BRACKET_AND_PUNCT_SPACE_RE = re.compile(r"(?:[【「『\[]\s+|\s+[】」』\]]|[ \t]+[!?！？])")
FW_ELLIPSIS_RE = re.compile(r"……")
UNUSUAL_WS_NO_NBSP_RE = re.compile(r"(?:[\u3000\u2003\u00a0\u200b\u200c\u200d\ufeff]|  +)")
UNUSUAL_WS_ALLOW_NBSP_RE = re.compile(r"(?:[\u3000\u2003\u200b\u200c\u200d\ufeff]|  +)")
EMPTY_PARENS_RE = re.compile(r"(?:(?<!\w)\(\s*\)|（\s*）|(?<!\w)\[\s*\])")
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
_SUB_BILLION_YI_RE = re.compile(
    r"(?<![0-9一二两兩三四五六七八九十百千万萬零〇.])(?:[1-9](?:\.\d+)?|[一二两兩三四五六七八九数數几幾])\s*[亿億억]"
    r"|(?<![가-힣0-9])(?:[일삼사오육칠팔구]\s*|이)억(?![가-힣])")
_TEN_PLUS_YI_RE = re.compile(
    r"(?:[1-9][0-9]+(?:\.[0-9]+)?|[一二两兩三四五六七八九]?[十拾百佰千仟万萬][0-9一二两兩三四五六七八九零〇十百千万萬点點.]*)\s*[亿億억]"
    r"|(?<![가-힣0-9])[일이삼사오육칠팔구]?[십백천만][일이삼사오육칠팔구십백천만]*\s*억(?![가-힣])")
_SMALL_WAN_RE = re.compile(
    r"(?<![0-9.一二两兩三四五六七八九十百千零〇])(?:[1-9](?:\.\d+)?|[一二两兩三四五六七八九数數几幾])\s*[万萬만]"
    # Hangul 만 can mean "only". Require a counter, allowing attached particles (삼만 원을).
    r"|(?<![가-힣0-9])[일이삼사오육칠팔구]\s*만(?=\s*(?:원|명|년|개|배|번|층|리|보|석|냥|톤|달러|엔|위안|킬로|미터|권|장|회|점|마리|여|쯤|이상|이하|정도|가량|군대|대군|병사|척|자)"
    r"(?:[은는이가을를의에과와도]|으로|에서|이다)?(?![가-힣]))")
_BIG_WAN_RE = re.compile(
    r"(?!(?<![0-9一二两兩三四五六七八九])千[万萬][别別不莫要可])"
    r"(?:[1-9][0-9]+(?:\.[0-9]+)?|[一二两兩三四五六七八九]?[十拾百佰千仟][0-9一二两兩三四五六七八九零〇十百千点點.]*)\s*[万萬만]"
    r"|(?<![가-힣0-9])[일이삼사오육칠팔구]?[십백천][일이삼사오육칠팔구십백천]*\s*만(?![가-힣])")
_VI_TY_RE = re.compile(
    r"(?<!\w)(?<!\d[.,])(?!(?:0[.,]\d+)\b)(?:\d+(?:[.,]\d+)*|một|hai|ba|bốn|tư|năm|sáu|bảy|tám|chín|mười|chục|trăm|vài|mấy|hơn|gần|nửa)"
    r"[ \t]*t[ỷỉ]\b(?![ \t]+(?:lệ|số|trọng|suất|phú|mỉ|thí|dụ|như|muội|đệ)\b)"
)
# Consume larger quantities too, so neither "200 nghìn" nor "hai mươi vạn"
# can stand in for a second amount in the 10,000–99,999 range.
_VI_ONES = r"(?:mốt|một|hai|ba|bốn|tư|năm|lăm|sáu|bảy|tám|chín)"
_VI_THOUSANDS = re.compile(
    r"(?<![\w.,])(?:"
    r"(?P<plain>[1-9]\d[.,]?\d{3})(?!\d|[.,]\d)|"
    r"(?:(?P<small>[1-9](?:[.,]\d+)?|một|hai|ba|bốn|tư|năm|sáu|bảy|tám|chín)|"
    rf"(?P<tenk>[1-9]\d(?:[.,]\d+)?|(?:mười|mươi|chục)(?:\s+{_VI_ONES})?)|"
    rf"\d{{3,}}(?:[.,]\d+)?|trăm(?:\s+(?:linh|lẻ|mười|mươi|{_VI_ONES})){{0,3}})"
    r"\s*(?P<unit>nghìn|ngàn|vạn)\b|(?P<bare>vạn)\b)")
_CLAUSE_SPLIT_RE = re.compile(r"[，；;。\n]+|(?<!\d),|,(?!\d)")

_CASELESS_SCRIPTS = frozenset({"cjk_han", "japanese", "hangul", "thai", "arabic", "devanagari"})
_SENTENCE_BOUNDARY_RE = re.compile(
    r'(?:^(?:[“"«„(【「『\[]\s*)?|[.!?…]\s+(?:[“"«„(【「『\[]\s*)?)([^\W\d_])',
    re.UNICODE,
)

_LEGACY_MAGNITUDE_FALLBACK: dict[str, list[str]] = {
    "yi_false_friends": ["tỷ", "tỉ", "billion", "billions"],
    "yi_valid_multipliers": ["trăm triệu", "hundred million"],
    "wan_false_friends": ["million", "millions", "triệu"],
    "wan_valid_multipliers": ["vạn", "mười nghìn", "ten thousand", "thousand"],
}


from core.workflow.helpers.terms import project, scoped_notes, magnitude_config

def _normalized_unicode_char_count(text: str) -> int:
    nfc = unicodedata.normalize("NFC", text)
    stripped = MARKUP_RE.sub("", nfc)
    return len(re.sub(r"\s+", "", stripped))


def _strip_exemptions_for_strays(text: str, master_terms: list[dict[str, Any]]) -> str:
    from core.workflow.helpers import inline_notes as _inotes  # noqa: PLC0415

    cleaned = _inotes.strip_markup_outside_inline_notes(text, MARKUP_RE)
    tokens: list[str] = []
    for t in master_terms:
        if t.get("decision_status") == "deprecated":
            continue
        for tok in [t.get("target") or "",*(u["target"] for u in t.get("uses",[]))]:
            s = unicodedata.normalize("NFC", str(tok))
            if not s:
                continue
            if len(s) >= 2 or (len(s) == 1 and ord(s) > 127):
                tokens.append(s)
    for tok in sorted(set(tokens), key=len, reverse=True):
        if tok in cleaned:
            from core.workflow.helpers.terms import _leading_boundary_class, _trailing_boundary_class, _has_valid_boundaries
            left,right = _leading_boundary_class(tok),_trailing_boundary_class(tok)
            cleaned = re.sub(re.escape(tok),lambda m: " "*len(tok) if _has_valid_boundaries(
                m.string,m.start(),m.end(),left,right) else m[0],cleaned)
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


_YI_VALUES = re.compile(r"(\d+(?:[.,]\d+)?|[零〇一二两兩三四五六七八九十百千]+(?:[点點][零〇一二三四五六七八九]+)?)\s*[亿億억]")
_YI_DIGITS = str.maketrans("零〇一二两兩三四五六七八九点點,", "0012223456789...")


def _yi_millions(token):
    whole,_,fraction = token.translate(_YI_DIGITS).partition(".")
    value = pending = 0
    for ch in whole:
        if ch.isdigit():
            pending = 10*pending + int(ch)
        else:
            value += (pending or 1)*{"十":10,"百":100,"千":1000}[ch]
            pending = 0
    return round(float(f"{value+pending}.{fraction}")*100,6)


def _yi_mismatch(source,target,vi=True):
    """Compare aligned numeric quantities. Leave unaligned prose to the lexical check."""
    values = [_yi_millions(t) for t in _YI_VALUES.findall(source)]
    if not values:
        return None
    units = r"triệu|tỷ|tỉ" if vi else r"millions?|billions?"
    hits = re.findall(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*("+units+r")\b",target)
    if len(hits)!=len(values):
        return None
    for src,(num,unit) in zip(values,hits):
        if len(num.partition("," if vi else ".")[2])==0 and re.search(r"[.,]\d{3}$",num):
            num = num.replace(".","").replace(",","")
        scale = 1000 if unit.startswith(("tỷ","tỉ","b")) else 1
        if round(float(num.replace(",","."))*scale,6)!=src:
            return True
    return False


def _check_yi_pair(src_span: str, dst_low: str, yi_ff: list[str], word_spaced: bool, vi=False) -> bool:
    if vi or "billion" in yi_ff:
        compared = _yi_mismatch(src_span,dst_low,vi)
        if compared is not None:
            return compared
    src_sub = len(_SUB_BILLION_YI_RE.findall(re.sub(r"[十百千][几幾]\s*[亿億]","",src_span)))
    if src_sub <= 0:
        return False
    src_ten_plus = len(_TEN_PLUS_YI_RE.findall(src_span))
    if vi:
        dst_ff = len(_VI_TY_RE.findall(dst_low)) + _count_terms(
            dst_low, [f for f in yi_ff if f not in {"tỷ", "tỉ", "ty"}], word_spaced)
    else:
        dst_ff = _count_terms(dst_low, yi_ff, word_spaced)
    return dst_ff > src_ten_plus


def _find_lowercase_sentence_start(line: str, lang="") -> str | None:
    for m in _SENTENCE_BOUNDARY_RE.finditer(line):
        if line[:m.start()+1].endswith(("...", "…")) or re.search(r"\b(?:Mr|Mrs|Ms|Dr|St|Prof)$",line[:m.start()]):
            continue
        if lang=="vi" and line[m.start()]=="." and re.search(r"(?i)\b(?:tp|q|p|tr|vd|v\.v)$",line[:m.start()]):
            continue
        ch = m.group(1)
        if ch.islower() and ch.upper() != ch:
            return m.group(0)
    return None


def _dialogue_alerts(lines, pairs):
    """Body only. A continued speech may start a new paragraph without closing."""
    nonblank = ((i, s.lstrip()) for i, s in enumerate(lines) if s.strip())
    current = next(nonblank, None)
    while current:
        i, text = current
        current = next(nonblank, None)
        following = current[1] if current else ""
        for op, cl in pairs:
            diff = text.count(op) - text.count(cl)
            if diff < 0:
                yield i, "dangling_close", op + cl
            elif diff > 0 and not following.startswith(op) and cl not in following:
                yield i, "unclosed_open_orphan", op + cl


def _dialogue_pairs(punct, eff):
    marks = punct.get("cldr_delimiters") or eff.get("target_cldr_delimiters") or {}
    style = punct.get("dialogue_quote_style")
    preferred = {"inward_guillemets":"»«", "guillemets":"«»", "double_quotes":"“”",
                 "german_low_high_quotes":"„“", "german_low_high":"„“", "low_high_double":"„“"}.get(style)
    pairs = []
    for pair in (preferred, (marks.get("quotation_start"),marks.get("quotation_end")),
                 (marks.get("alt_start"),marks.get("alt_end"))):
        if not pair or not all(pair):
            continue
        op, cl = pair
        if op + cl in {"“”","„“","«»","»«"} and not any(op in p or cl in p for p in pairs):
            pairs.append((op,cl))
    return pairs


def _get_arinashi_pairs(punct: dict[str, Any], eff: dict[str, Any], dst_base: str, dst_body: str) -> tuple[tuple[str, str], ...]:
    cldr = punct.get("cldr_delimiters") or eff.get("target_cldr_delimiters") or {}
    use_german_quotes = (
        (isinstance(cldr, dict) and cldr.get("quotation_start") == "„" and cldr.get("quotation_end") == "“")
        or (dst_base == "de" and "„" in dst_body)
        or punct.get("dialogue_quote_style") in {"german_low_high_quotes", "german_low_high", "low_high_double"}
    )
    quote_pair = ("„", "“") if use_german_quotes else ("“", "”")
    return (quote_pair, ("«", "»"), ("「", "」"), ("『", "』"), ("【", "】"), ("[", "]"), ("(", ")"))


def _valid_spans(token, view):
    """Boundary checks belong to each occurrence in this exact source/target view."""
    from core.workflow.helpers.terms import _has_valid_boundaries, _leading_boundary_class, _trailing_boundary_class
    left, right = _leading_boundary_class(token), _trailing_boundary_class(token)
    start = view.find(token) if token else -1
    while start >= 0:
        end = start + len(token)
        if _has_valid_boundaries(view, start, end, left, right):
            yield start, end
        start = view.find(token, start+1)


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
    protected=(),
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

    from core.workflow.helpers.terms import reading_text, term_text
    from core.workflow.helpers.inline_notes import without_note_markup
    src_nfc = unicodedata.normalize("NFC", source_text)
    raw_source = src_nfc
    raw_body = "\n".join(raw_source.splitlines()[1:])
    if src_base == "ja":
        src_nfc = reading_text(src_nfc)
    rdr_nfc = unicodedata.normalize("NFC", reader_text)
    raw0_nfc = unicodedata.normalize("NFC", raw0_text) if raw0_text is not None else None

    def _add(check: str, severity: str, detail: str, snippet: str = "") -> None:
        findings.append(
            {
                "chapter_id": chapter_id,
                "check": check,
                "severity": severity,
                "detail": detail,
                **({"snippet":snippet[:180]} if snippet else {}),
            }
        )

    for line in c.find_editorial_placeholders(rdr_nfc):
        _add("editorial_ocr_placeholder", "blocking", f"Editorial label on Reader line {line}")
    # 1. Dynamic Unicode density_factor length ratio (NFC normalized, with min_ratio_chars floor)
    src_body = "\n".join(src_nfc.splitlines()[1:])
    dst_body = without_note_markup("\n".join(rdr_nfc.splitlines()[1:]))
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
    m_run = next((hit for line in dst_body.splitlines()
                  if not re.fullmatch(r"(?:\*{3,}|-{3,}|={3,}|─{3,}|＊{3,}|_{3,})",line.strip())
                  if (hit := RUNAWAY_RE.search(line))), None)
    if m_run:
        _add("runaway_repeated_char", "blocking", "Character repeated >20x", m_run.group(0)[:40])

    # Mask note bodies for the line advisory only. Protected offsets include the heading.
    dialogue = without_note_markup("\n".join(rdr_nfc.splitlines()[1:]), body=True).split("\n")
    for idx, text in protected:
        if 0 < idx <= len(dialogue):
            text = unicodedata.normalize("NFC", text)
            # A protected paragraph still separates two turns.
            dialogue[idx-1] = dialogue[idx-1].replace(text, "·" * len(text))
    for i, reason, pair in _dialogue_alerts(dialogue, _dialogue_pairs(punct, eff)):
        _add("unbalanced_dialogue_quote","warning",f"Reader line {i+2}: {reason} {pair}",dialogue[i].strip())

    # 3. Arinashi bracket/quote parity & control chars (German „...“ and French/Russian «...» aware)
    if CONTROL_CHAR_RE.search(dst_body):
        _add("control_char", "blocking", "Unexpected ASCII control character in Reader text")
    for op, cl in _get_arinashi_pairs(punct, eff, dst_base, dst_body):
        c_op, c_cl = dst_body.count(op), dst_body.count(cl)
        if op in {"“","«","„"} and c_op > c_cl:
            # Continued speech may reopen at each paragraph without an intervening close.
            open_speech = False
            for para in dst_body.splitlines():
                if open_speech and para.lstrip().startswith(op):
                    c_op -= 1
                for char in para:
                    if char in (op,cl):
                        open_speech = char == op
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

    # Compare punctuation in the corresponding paragraph only. Keep uncertain matches visible.
    src_paras = [ln.strip() for ln in src_body.splitlines() if ln.strip()]
    dst_paras = [ln.strip() for ln in dst_body.splitlines() if ln.strip()]
    aligned_pairs = list(zip(src_paras, dst_paras)) if src_paras and len(src_paras)==len(dst_paras) else None
    if dst_base not in {"zh", "ja"} and not profile.get("preserve_fullwidth_lenticular_brackets", False):
        for i, line in enumerate(dst_paras):
            if not ("【" in line or "】" in line):
                continue
            paired = aligned_pairs[i][0] if aligned_pairs else ""
            if line.count("【") != line.count("】") or line.count("【") > min(paired.count("【"), paired.count("】")):
                _add("fullwidth_lenticular_bracket", "warning", f"Check '【】' in paragraph {i+1} against the source.", line)
                break

    ws_rx = UNUSUAL_WS_ALLOW_NBSP_RE if punct.get("allow_nbsp", False) else UNUSUAL_WS_NO_NBSP_RE
    if punct.get("flag_unusual_whitespace", True) and ws_rx.search(dst_body):
        _add("unusual_whitespace", "warning", "Unusual whitespace detected")

    if punct.get("flag_empty_parens", True) and EMPTY_PARENS_RE.search(dst_body):
        _add("empty_parens_artifact", "warning", "Empty parentheses artifact '()'/'（）'/'[]' detected")

    if punct.get("soft_em_dash_warning", True):
        lines = reader_text.splitlines()
        for idx, text in protected:
            if 0 < idx < len(lines):
                lines[idx] = lines[idx].replace(text," " * len(text))
        dash_text = without_note_markup("\n".join(lines[1:]))
        if signal := c.dash_review(src_body, dash_text, dst_base):
            _add("em_dash_overuse", "info", f"Soft em-dash warning {signal['reasons']} "
                 f"(count={signal['target']}, source={signal['source']})", signal["example"])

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

    japanese = KANA_RE if dst_base in {"zh","ko","ja"} else re.compile(f"(?:{KANA_RE.pattern}|{HAN_RE.pattern})")
    src_script_re = {"zh": HAN_RE, "ko": HANGUL_RE, "ja": japanese}.get(src_base, HAN_RE)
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
        leftover = japanese.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Japanese characters: {leftover[:5]}")

    # 6. Unicode Capitalization Check (strictly respects capitalization_policy.enabled & skips caseless scripts)
    cap_enabled = bool(cap_pol.get("enabled", dst_script not in _CASELESS_SCRIPTS)) and (dst_script not in _CASELESS_SCRIPTS)
    if cap_enabled:
        if cap_pol.get("enforce_sentence_start", True):
            for ln in dst_body.splitlines():
                s = ln.strip()
                if not s:
                    continue
                bad_tok = _find_lowercase_sentence_start(s,dst_base)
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
                labels = {label for term in master_terms if term.get("decision_status") != "deprecated"
                          for label in current_labels(term) if label} if dst_base == "vi" else set()
                for ln in dst_body.splitlines():
                    s = ln.strip()
                    for match in pref_re.finditer(s):
                        if any(len(name) >= len(match[0]) and s.startswith(name, match.start())
                               and not s[match.start()+len(name):match.start()+len(name)+1].isalnum()
                               for name in labels):
                            continue
                        _add("mid_sentence_prefix_capitalization", "warning",
                             f"Check mid-sentence capitalized generic prefix: {match[0]!r}", s)
                        break
                    else:
                        continue
                    break

    # Use the same paragraph alignment for magnitude and stale terms.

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
        mag_cfg = magnitude_config(eff, dst_base)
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
                yi_hit = _check_yi_pair(seg_src, seg_dst_low, yi_ff, word_spaced, dst_base == "vi")
                if not yi_hit:
                    src_clauses = [cl.strip() for cl in _CLAUSE_SPLIT_RE.split(seg_src) if cl.strip()]
                    dst_clauses = [cl.strip() for cl in _CLAUSE_SPLIT_RE.split(seg_dst_low) if cl.strip()]
                    if len(src_clauses) == len(dst_clauses) and len(src_clauses) > 1:
                        for sc, dc in zip(src_clauses, dst_clauses):
                            if _check_yi_pair(sc, dc, yi_ff, word_spaced, dst_base == "vi"):
                                yi_hit = True
                                break
                if yi_hit:
                    _add(
                        "cjk_magnitude_mismatch",
                        "blocking",
                        f"Check 亿/億/억 (100M) against the target amount and unit ({yi_ff[:3]})",
                        seg_dst,
                    )
                    yi_flagged = True
            if not wan_flagged and wan_ff:
                src_small_wan = len(_SMALL_WAN_RE.findall(seg_src))
                if src_small_wan > 0:
                    src_big_wan = len(_BIG_WAN_RE.findall(seg_src))
                    dst_wan_ff = _count_terms(seg_dst_low, wan_ff, word_spaced)
                    dst_wan_ok = _count_terms(seg_dst_low, wan_ok, word_spaced)
                    wrong_thousands = 0
                    if dst_base == "vi":
                        dst_wan_ok = 0
                        for m in _VI_THOUSANDS.finditer(seg_dst_low):
                            if m["plain"] or m["bare"]:
                                dst_wan_ok += 1
                            elif m["unit"] == "vạn":
                                dst_wan_ok += bool(m["small"])
                            else:
                                wrong_thousands += bool(m["small"])
                                dst_wan_ok += bool(m["tenk"])
                    if (wrong_thousands or dst_wan_ff > src_big_wan) and dst_wan_ok < src_small_wan:
                        _add(
                            "cjk_magnitude_mismatch",
                            "warning",
                            f"Source uses 万/萬/만 (10,000). Check the value and unit for a possible scale shift.",
                            seg_dst,
                        )
                        wan_flagged = True

    # 8. Source-Pair Stale Error Gate & Locked Branch-A Term Check (casefold + tr İ/ı + inflected info downgrade)
    context = target_context(master_terms, dst_body, profile)
    dst_body_folded, _, active_targets = context
    active_sources = {a for t in master_terms for raw in _term_aliases(t)
                      if (a := unicodedata.normalize("NFC", raw)) in term_text(a, raw_body)}
    raw_paras = [ln.strip() for ln in raw_body.splitlines() if ln.strip()]
    folded_pairs = [(sp, _fold_for_lang(dp, dst_lang)) for sp, dp in zip(raw_paras, dst_paras)]
    target_inflected = bool(eff.get("target_inflected", False))
    for term in master_terms:
        for old in old_names(term, dst_body, context):
            _add("glossary_longest_match","info",f"{old!r} → {term['target']!r}?")
        for dep in term.get("deprecated_targets", []) or []:
            stale_t = unicodedata.normalize("NFC", str(dep["stale_target"]))
            src_exact = unicodedata.normalize("NFC", str(dep["source_exact"]))
            stale_folded = _fold_for_lang(stale_t, dst_lang)
            if not uncovered(stale_folded, dst_body_folded, active_targets):
                continue
            if any(stale_folded == _fold_for_lang(label, dst_lang) for label in current_labels(term) if label):
                continue
            if aligned_pairs is not None:
                found_blocking = False
                found_exception = False
                for sp_ln, dp_ln in folded_pairs:
                    if uncovered(stale_folded, dp_ln, active_targets):
                        if uncovered(src_exact, term_text(src_exact, sp_ln), active_sources):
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
                if uncovered(src_exact, term_text(src_exact, raw_body), active_sources):
                    _add(
                        "deprecated_target_resurfaced",
                        "warning",
                        f"{stale_t!r} and {src_exact!r} occur in this chapter. Check alignment before preferring {dep['replacement']!r}.",
                    )
                else:
                    _add(
                        "SOURCE_EXPLICIT_EXCEPTION",
                        "info",
                        f"Term {stale_t!r} appears without paired source {src_exact!r}; treated as SOURCE-EXPLICIT EXCEPTION",
                    )

    # 9. W4 Watchlist triggers
    for w in normalize_watch(watchlist):
        key = w["term_source"]
        names = [key,*w.get("source_variants",[])]
        if any(term_matches_in_text(v,raw_source) for v in names if v):
            target = w.get("expected_target","")
            source_lines,reader_lines = raw_source.splitlines(),rdr_nfc.splitlines()
            grouped = {}
            for i,line in enumerate(source_lines):
                if any(term_matches_in_text(v,line) for v in names if v):
                    present = term_matches_in_text(target,reader_lines[i]) if len(source_lines)==len(reader_lines) else None
                    grouped.setdefault(present,[]).append(i+1)
            for present,indices in grouped.items():
                # All source locations, one local example. Conditions live with the term.
                line = source_lines[indices[0]-1]
                hit = next((v for v in names if v and v in line),key)
                start = max(0,line.find(hit)-3)
                example = line[start:start+min(120,len(hit)+6)]
                mark = {True:"present",False:"absent",None:"unaligned"}[present]
                ref = w.get("canonical_id") or key
                _add("w4_watchlist_hit","warning",f"{w['branch']} {ref} → {target} ({mark})",example)
                findings[-1]["source_chapter_lines"] = indices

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
    active_alias_specs: list[tuple[str, str]] = []
    for term in master_terms:
        if not isinstance(term, dict) or term.get("decision_status", "approved") != "approved":
            continue
        dst_t = unicodedata.normalize("NFC", str(term.get("target", "")).strip())
        if not dst_t:
            continue
        for raw_al in [term.get("source", ""), *(term.get("source_variants") or [])]:
            al = unicodedata.normalize("NFC", str(raw_al or "").strip())
            if al:
                active_alias_specs.append((al, dst_t))
    active_alias_specs.sort(key=lambda x: (-len(x[0]), x[0], x[1]))
    spans_by_view = {True: [], False: []}
    seen_lm_missing: set[tuple[str, str]] = set()
    for al, dst_t in active_alias_specs:
        view = term_text(al, raw_body)
        covered_spans = spans_by_view[view is raw_body]
        first_hit = None
        for idx, end_idx in _valid_spans(al, view):
            if not any(cs <= idx and end_idx <= ce and ce-cs > len(al) for cs, ce in covered_spans):
                covered_spans.append((idx, end_idx))
                if first_hit is None:
                    first_hit = idx
        if first_hit is not None and not term_matches_in_text(_fold_for_lang(dst_t, dst_lang),dst_body_folded):
            inner = c.unquoted_term(dst_t)
            if inner != dst_t and term_matches_in_text(_fold_for_lang(inner, dst_lang), dst_body_folded):
                continue
            key = (al, dst_t)
            if key not in seen_lm_missing:
                seen_lm_missing.add(key)
                _add(
                    "glossary_longest_match",
                    "info",
                    f"{al!r} → {dst_t!r} absent (chapter {chapter_id}, source line {2 + view.count(chr(10), 0, first_hit)})",
                    view[max(0,first_hit-50):first_hit+130],
                )

    # 11b. Reverse glossary leak (target proper term appears in Reader while NO source variant appears in Source)
    seen_rev_leak: set[str] = set()
    grounded_phrases = None
    for term in master_terms:
        if not isinstance(term, dict) or term.get("decision_status", "approved") in {"deprecated", "branch_c_watchlist"}:
            continue
        dst_t = unicodedata.normalize("NFC", str(term.get("target", "")).strip())
        if len(dst_t) < 4:
            continue
        matched = dst_t
        if not term_matches_in_text(dst_t, dst_body):
            matched = c.unquoted_term(dst_t)
        if matched in seen_rev_leak or not term_matches_in_text(matched, dst_body):
            continue
        aliases = [
            unicodedata.normalize("NFC", str(x or "").strip())
            for x in [term.get("source", ""), *(term.get("source_variants") or [])]
        ]
        aliases = [a for a in aliases if a]
        if aliases and not any(term_matches_in_text(a,raw_source) for a in aliases):
            if grounded_phrases is None:
                grounded_phrases = []
                for longer in master_terms:
                    phrase = unicodedata.normalize("NFC", str(longer.get("target") or ""))
                    if phrase and not term_matches_in_text(phrase, dst_body):
                        phrase = c.unquoted_term(phrase)
                    if (phrase and phrase in dst_body and longer.get("decision_status","approved")=="approved"
                        and any(v and term_matches_in_text(v,raw_source) for v in [longer.get("source"),*longer.get("source_variants",[])])):
                        grounded_phrases.append(phrase)
            covered = [span for phrase in grounded_phrases if matched in phrase
                       for span in _valid_spans(phrase, dst_body)]
            if not any(not any(a <= i and j <= b for a,b in covered)
                       for i,j in _valid_spans(matched, dst_body)):
                continue
            seen_rev_leak.add(matched)
            _add(
                "reverse_glossary_leak",
                "info",
                f"Glossary target {dst_t!r} appears in Reader without matching source variant {aliases[:3]!r} in Source (advisory)",
            )

    # 11c. Mixed source+target script inside the same paragraph (half-translated line advisory)
    src_script_rx = (
        HAN_RE if (src_base == "zh" and dst_base not in {"zh", "ja"})
        else (japanese if (src_base == "ja" and dst_base != "ja")
        else (HANGUL_RE if (src_base == "ko" and dst_base != "ko") else None))
    )
    if src_script_rx is not None:
        for para in exempt_dst.splitlines()[1:]:
            ex_p = para
            if src_script_rx.search(ex_p) and sum(1 for ch in ex_p if ch.isalpha() and not src_script_rx.match(ch)) >= 4:
                _add("mixed_source_target", "info", "Paragraph mixes untranslated source script with target text (advisory)", para)
                break

    # 11d. Stray doubled brackets ([[...]], 【【...】】, ((...)), 《《...》》)
    for i, line in enumerate(dst_paras):
        paired = aligned_pairs[i][0] if aligned_pairs else ""
        hit = next((mark for mark in re.findall(r"\[\[|\]\]|【【|】】|\(\(|\)\)|《《|》》", line)
                    if mark not in ("【【","】】","《《","》》") or line.count(mark)>paired.count(mark)), None)
        if hit:
            _add("double_bracket", "info", f"Doubled bracket artifact {hit!r} in paragraph {i+1} (advisory)", hit)
            break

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
    out_p = c.new_output(args.out,bd/"staging",workspace,novel_id=args.novel)

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    bstate = c.load_batch_state(workspace,bd) if (bd/"BATCH_STATE.json").exists() else {}
    mg = c.load_json_validated(c.assert_no_junction_escape(nd / "MASTER_GLOSSARY.json", nd), "MASTER_GLOSSARY")
    v2 = mg.get("schema_version")==2
    if v2:
        errors = validate_master(workspace, nd, mg)
        if errors:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_MASTER_GLOSSARY", str(errors[0]))

    src_bytes = c.read_bytes_strict(bd / "SOURCE_CLEAN.txt")
    if getattr(args,"draft",False) and not (bd/"staging/W4.txt").is_file():
        raise c.UNTWError(c.EXIT_CONFLICT,"DRAFT_MISSING","Begin W4 before scanning a draft")
    reader = next((c.assert_no_junction_escape(bd/name,nd) for name in ("staging/W4.txt","Reader_CURRENT.txt","RAW0.txt") if (bd/name).is_file()),bd/"Reader_CURRENT.txt")
    if reader.name == "RAW0.txt" and c.reader_interrupted(bd,bstate):
        raise c.UNTWError(c.EXIT_CONFLICT,"READER_MISSING",str(bd/"Reader_CURRENT.txt"))
    rdr_bytes = c.read_bytes_strict(reader)
    if not src_bytes.strip() or not rdr_bytes.strip():
        raise c.UNTWError(c.EXIT_IO, "EMPTY_RADAR_INPUT", "SOURCE_CLEAN.txt or Reader_CURRENT.txt is empty.")
    raw0_bytes = c.read_bytes_strict(bd / "RAW0.txt") if (bd / "RAW0.txt").is_file() else None

    src_spans=c.indexed_chapters(src_bytes,profile,"source")
    rdr_spans=c.indexed_chapters(rdr_bytes,profile)
    r0_spans=c.indexed_chapters(raw0_bytes,profile) if raw0_bytes else {}
    bstate.setdefault("active_chapters",sorted(src_spans.keys()|rdr_spans.keys()))
    scope = c.draft_scope(bd)
    if scope is not None:
        bstate["active_chapters"] = sorted(scope)
    if not v2 and "w4_watchlist" not in bstate:
        from core.workflow.helpers.batch import _watch
        bstate["w4_watchlist"] = _watch(bd)
    keep_records=scoped_notes(c.read_negative_keep(workspace,nd),bstate)
    all_findings: list[dict[str, Any]] = []
    for ch in bstate["active_chapters"]:
        if ch not in src_spans or ch not in rdr_spans:
            all_findings.append({"chapter_id": ch, "check": "chapter_missing", "severity": "blocking", "detail": f"Chapter {ch} missing in source or reader", "snippet": ""})
            continue
        current = list(review_terms(mg.get("terms", []), bstate.get("edition_id"), ch))
        protected=c.protected_spans(keep_records,rdr_spans[ch])
        start=len(all_findings)
        all_findings.extend(
            scan_chapter_pair(
                chapter_id=ch,
                protected=[(line-rdr_spans[ch].start_line,text) for line,text in protected],
                source_text=src_spans[ch].normalized_text,
                reader_text=rdr_spans[ch].normalized_text,
                raw0_text=r0_spans[ch].normalized_text if ch in r0_spans else None,
                profile=profile,
                master_terms=current,
                watchlist=watch_rows(current) if v2 else bstate.get("w4_watchlist", []),
                workspace=workspace,
            )
        )

        # Chapter-level counts cannot establish alignment. Keep findings visible
        # and identify only the exact protected passages for the person checking.
        if protected:
            for finding in all_findings[start:]:
                if finding["check"] in {"locked_glossary_term_missing","glossary_longest_match","reverse_glossary_leak","w4_watchlist_hit","deprecated_target_resurfaced"}:
                    finding["check_exceptions"]=[dict(line=n,text=value) for n,value in protected]
    out_lines = [json.dumps(f, ensure_ascii=False,separators=(",",":")) for f in all_findings]
    out_sha = c.atomic_write_bytes(out_p, ("\n".join(out_lines) + ("\n" if out_lines else "")).encode("utf-8"), expected_before=None, allowed_root=bd/"staging")
    blocking = sum(1 for f in all_findings if f["severity"] == "blocking")
    return {
        "status": "OK",
        "chapters_scanned": len(bstate["active_chapters"]),
        **(c.paragraph_spacing(profile, (
            (num, src_spans[num].raw_bytes.decode(), rdr_spans[num].raw_bytes.decode())
            for num in bstate["active_chapters"] if num in src_spans and num in rdr_spans))
           if getattr(args, "draft", False) else {}),
        "reader":str(reader),
        "main_only": [r for r in all_findings if r.get("chapter_id") is None],
        "total_findings": len(all_findings),
        "blocking_findings": blocking,
        "out_path": str(out_p),
        "out_sha256": out_sha,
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
            if not raw_rx.strip():
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Empty regex at {prefix}[{idx}]")
            try:
                rx = re.compile(raw_rx, flags)
            except re.error as exc:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Invalid regex in {pid!r}: {exc}") from exc
            if rx.fullmatch(" "):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Bare space match forbidden ({pid!r})")
            if any(m.start() == m.end() for probe in ("", "a 字", "1") for m in rx.finditer(probe)):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", f"Zero-width sweep pattern forbidden ({pid!r}): {raw_rx!r}")
            compiled.append((pid, rx))
        return compiled

    patterns = _compile_list(pat_obj.get("patterns", []), "pat")
    src_patterns = _compile_list(pat_obj.get("source_patterns", []), "src_pat")
    return family_id, patterns, src_patterns, direction


def cmd_sweep_family(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=bd/"staging") if args.out else None
    if args.pattern_file:
        pat_p = c.check_input_path(args.pattern_file,workspace,novel_id=args.novel,
                    allowed_roots=(nd, workspace/"user_config", _REPO_ROOT/"presets"))
        pat_obj = c.read_json_file(pat_p)
    else:
        pat_p = Path("inline")
        if any(not pat.strip() for pat in args.pattern):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", "Blank sweep pattern")
        values = [pat if args.regex else re.escape(pat) for pat in args.pattern]
        pat_obj = dict(source_patterns=values,direction="target_to_source_reverse") if args.side=="source" else dict(patterns=values)
    if not isinstance(pat_obj, dict):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", "Pattern file must contain a JSON object.")
    family_id, patterns, src_patterns, pat_direction = _compile_sweep_patterns(pat_obj, pat_p)
    direction = str(getattr(args, "direction", None) or pat_direction or "target")
    if direction not in {"target", "target_to_source_reverse"}:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_DIRECTION", f"Unsupported sweep direction: {direction!r}")

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    if not patterns and not src_patterns:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_SWEEP_PATTERN", "Provide at least one pattern")
    if not patterns:
        direction="target_to_source_reverse"
    reader=c.assert_no_junction_escape(bd/("staging/W4.txt" if args.draft else "Reader_CURRENT.txt"),bd)
    if args.draft and not reader.is_file():
        raise c.UNTWError(c.EXIT_CONFLICT,"NO_W4_DRAFT",str(reader))
    rdr_spans=list(c.indexed_chapters(reader,profile).values()) if reader.is_file() or patterns else []
    src_spans = {}
    src_clean_p = c.assert_no_junction_escape(bd/"SOURCE_CLEAN.txt",bd)
    if src_clean_p.is_file():
        src_spans = c.indexed_chapters(src_clean_p,profile,"source")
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
        s_lines = c.physical_lines(src_sp.normalized_text)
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
            s_lines = c.physical_lines(s_sp.normalized_text)
            s_ne_map, s_ne_lines = _nonempty_map(s_lines)
            r_sp = rdr_by_ch.get(ch_num)
            r_lines = c.physical_lines(r_sp.normalized_text) if r_sp else []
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
            lines = c.physical_lines(sp.normalized_text)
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

    scope = c.draft_scope(bd) if args.draft else None
    outside = []
    outside_examples = {}
    if args.chapters or scope is not None:
        requested=set(c.parse_chapter_selection(args.chapters)) if args.chapters else scope
        if scope is not None and not requested <= scope:
            raise c.UNTWError(c.EXIT_CONFLICT, "CHAPTER_OUT_OF_W4_SCOPE", str(sorted(requested-scope)))
        available=set(src_spans) if scan_source_reverse else {s.chapter_num for s in rdr_spans}
        if requested-available:
            raise c.UNTWError(c.EXIT_CONFLICT,"CHAPTER_MISSING",str(sorted(requested-available)))
        for hit in hits:
            if hit["chapter_id"] not in requested:
                outside.append(hit["chapter_id"])
                outside_examples.setdefault(hit["chapter_id"], dict(chapter_id=hit["chapter_id"],
                    line=hit["abs_line"], text=hit["matched_text"], context=hit["context"]))
        hits=[h for h in hits if h["chapter_id"] in requested]
    if not scan_source_reverse:
        state = c.load_batch_state(workspace,bd) if (bd/"BATCH_STATE.json").exists() else {}
        guards = scoped_notes(c.read_negative_keep(workspace,nd),state)
        loci={sp.chapter_num:c.protected_spans(guards,sp) for sp in rdr_spans}
        lines={sp.chapter_num:c.physical_lines(sp.normalized_text) for sp in rdr_spans}
        for hit in hits:
            ch=hit["chapter_id"]
            text=lines[ch][hit["line_index"]-1]
            i,j=hit["span"]
            hit["protected"]=any(n==hit["abs_line"] and text.count(value)==1
                and 0<=text.find(value)<=i and j<=text.find(value)+len(value) for n,value in loci[ch])
    file = "SOURCE_CLEAN.txt" if scan_source_reverse else reader.relative_to(bd).as_posix()
    scenes = c.scene_page([dict(file=file,chapter_id=h["chapter_id"],line=h["abs_line"],
                   span=h["span"],text=h["matched_text"],context=h["context"],protected=h.get("protected",False),
                   parallel=h.get("target_context" if scan_source_reverse else "source_context"),aligned=h["source_context_aligned"]) for h in hits],args)
    if out_p:
        if out_p.exists():
            raise c.UNTWError(c.EXIT_CONFLICT,"OUTPUT_ALREADY_EXISTS",str(out_p))
        data=c.dump_jsonl_bytes(hits)
        c.atomic_write_bytes(out_p,data,expected_before=None,allowed_root=bd/"staging")
        if out_p.read_bytes()!=data:
            raise c.UNTWError(c.EXIT_IO,"READBACK_SHA_MISMATCH",str(out_p))
    return dict(status="OK",family_id=family_id,direction=direction,hits=len(hits),scenes=scenes,
                outside_scope_total=len(outside), outside_scope_chapters=sorted(set(outside)), outside_scope_examples=list(outside_examples.values()),
                out_path=str(out_p) if out_p else None)


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="radar.py", description="UNTW Deterministic Multilang Radar & Family Sweeper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_sc = sub.add_parser("scan")
    p_sc.add_argument("--novel", required=True)
    p_sc.add_argument("--batch", required=True)
    p_sc.add_argument("--out", required=True, help="Write JSON Lines (.jsonl)")
    p_sc.add_argument("--draft",action="store_true",help="Require the active W4 draft")

    p_sw = sub.add_parser("sweep-family")
    p_sw.add_argument("--novel", required=True)
    p_sw.add_argument("--batch", required=True)
    select = p_sw.add_mutually_exclusive_group(required=True)
    select.add_argument("--pattern-file")
    select.add_argument("--pattern", action="append", help="Repeat for each literal or expression")
    p_sw.add_argument("--regex", action="store_true")
    p_sw.add_argument("--side", choices=("source","reader"),default="reader")
    p_sw.add_argument("--limit", type=int, default=10)
    p_sw.add_argument("--offset", type=int, default=0)
    p_sw.add_argument("--out")
    p_sw.add_argument("--draft",action="store_true")
    p_sw.add_argument("--direction", choices=("target", "target_to_source_reverse"), default=None)
    p_sw.add_argument("--chapters", default=None)

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    with c.helper_lease(workspace, op=f"radar:{args.subcmd}"):
        if args.subcmd == "scan":
            res = cmd_scan(args, workspace)
        elif args.subcmd == "sweep-family":
            res = cmd_sweep_family(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""UNTW Deterministic Multilang Layer-1 Radar & Layer-3 Family Sweeper (0-Token)."""

from __future__ import annotations

import difflib
import json
import re
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

RUNAWAY_RE = re.compile(r"(.)\1{20,}")
FW_CJK_PUNCT_RE = re.compile(r"[，。！？；：、]")
FW_BRACKET_SPACE_RE = re.compile(r"(?:[【「『\[]\s+|\s+[】」』\]]|\s+[!?！？])")
FW_ELLIPSIS_RE = re.compile(r"……")
UNUSUAL_WS_RE = re.compile(r"(?:[\u3000\u2003\u00a0]|  +)")
EMPTY_PARENS_RE = re.compile(r"(?<!\w)\(\s*\)")
EM_DASH_NESTED_RE = re.compile(r"—[^—\n]{2,120}—")
EM_DASH_GLUED_RE = re.compile(r"[^\s—]—[^\s—]")
CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
MARKUP_RE = re.compile(r"(?:<[^>]+>|\[[^\]\n]{1,120}\])")
HAN_RE = re.compile(r"[\u4e00-\u9fff]+")
KANA_RE = re.compile(r"[\u3040-\u30ff]+")
HANGUL_RE = re.compile(r"[\uac00-\ud7af]+")
# Two-tier Latin capitalization checks (warning only, zero blind replace)
CAP_START_RE = re.compile(r'(?:^|[.!?…]\s+|[“"«(【「『\[]\s*)([a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ])')
MID_SENTENCE_PREFIX_VI_RE = re.compile(
    r"(?<=[a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ,;]\s)"
    r"(Thành\s+phố|Học\s+viện|Đội\s+trưởng|Trưởng\s+lão|Hội\s+trưởng|Thủ\s+lĩnh|Giáo\s+sư|Tiến\s+sĩ|Quận|Phường|Tỉnh|Sông|Núi)\s+[A-ZĐÂĂÊÔƠƯ]"
)
MID_SENTENCE_PREFIX_EN_RE = re.compile(
    r"(?<=[a-z,;]\s)(City\s+of|District\s+of|Province\s+of|Kingdom\s+of)\s+[A-Z]"
)
ARINASHI_PAIRS = (("“", "”"), ("「", "」"), ("『", "』"), ("【", "】"), ("[", "]"), ("(", ")"))


def _normalized_unicode_char_count(text: str) -> int:
    stripped = MARKUP_RE.sub("", text)
    return len(re.sub(r"\s+", "", stripped))


def _strip_exemptions_for_strays(text: str, master_terms: list[dict[str, Any]]) -> str:
    cleaned = MARKUP_RE.sub(" ", text)
    tokens: list[str] = []
    for t in master_terms:
        if t.get("decision_status") == "deprecated":
            continue
        for tok in [t.get("source", ""), t.get("target", "")] + list(t.get("source_variants", [])):
            s = str(tok)
            if not s:
                continue
            if len(s) >= 2 or (len(s) == 1 and ord(s) > 127):
                tokens.append(s)
    for tok in sorted(set(tokens), key=len, reverse=True):
        cleaned = cleaned.replace(tok, " ")
    return cleaned


def scan_chapter_pair(
    *,
    chapter_id: int,
    source_text: str,
    reader_text: str,
    raw0_text: str | None,
    profile: dict[str, Any],
    master_terms: list[dict[str, Any]],
    watchlist: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    eff = profile["effective_config"]
    src_lang = profile["source_language"]
    dst_lang = profile["target_language"]
    punct = eff.get("punctuation_policy", {})
    cap_pol = eff.get("capitalization_policy", {})
    min_ratio_chars = int(eff.get("min_ratio_chars", 80))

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

    # 1. Dynamic Unicode density_factor length ratio (with min_ratio_chars floor)
    src_body = "\n".join(source_text.splitlines()[1:])
    dst_body = "\n".join(reader_text.splitlines()[1:])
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
        _add("runaway_repeated_char", "blocking", f"Character repeated >20x", m_run.group(0)[:40])

    # 3. Arinashi bracket/quote parity & control chars
    if CONTROL_CHAR_RE.search(dst_body):
        _add("control_char", "blocking", "Unexpected ASCII control character in Reader text")
    for op, cl in ARINASHI_PAIRS:
        c_op, c_cl = dst_body.count(op), dst_body.count(cl)
        if c_op != c_cl:
            _add("arinashi_pair_mismatch", "warning", f"Unbalanced {op}/{cl}: open={c_op}, close={c_cl}")

    # 4. Punctuation checks driven by effective_config.punctuation_policy
    if dst_lang not in {"zh", "ja"}:
        if punct.get("flag_fullwidth_cjk_punct", True):
            fw_hits = FW_CJK_PUNCT_RE.findall(dst_body)
            if fw_hits:
                _add("fullwidth_cjk_punct", "warning", f"{len(fw_hits)} fullwidth CJK punctuation char(s): {''.join(fw_hits[:8])}")
        if punct.get("flag_fullwidth_bracket_spacing", True) and FW_BRACKET_SPACE_RE.search(dst_body):
            _add("fullwidth_bracket_spacing", "warning", "Stray whitespace inside brackets or before !/?", FW_BRACKET_SPACE_RE.search(dst_body).group(0))  # type: ignore[union-attr]
        if punct.get("flag_fullwidth_ellipsis", True) and FW_ELLIPSIS_RE.search(dst_body):
            _add("fullwidth_ellipsis", "warning", "Fullwidth ellipsis '……' detected; prefer '...'")
        if not profile.get("preserve_fullwidth_lenticular_brackets", False) and ("【" in dst_body or "】" in dst_body):
            _add("fullwidth_lenticular_bracket", "warning", "Fullwidth '【】' detected while preserve_fullwidth_lenticular_brackets=false")

    if punct.get("flag_unusual_whitespace", True) and UNUSUAL_WS_RE.search(dst_body):
        _add("unusual_whitespace", "warning", "Unusual whitespace (U+3000/U+2003/U+00A0 or double space) detected")
    if punct.get("flag_empty_parens", True) and EMPTY_PARENS_RE.search(dst_body):
        _add("empty_parens_artifact", "warning", "Empty parentheses artifact '()' detected")
    if punct.get("soft_em_dash_warning", True):
        src_dashes = src_body.count("——") + src_body.count("--")
        dst_em = dst_body.count("—")
        if EM_DASH_NESTED_RE.search(dst_body) or EM_DASH_GLUED_RE.search(dst_body) or dst_em > src_dashes + 2:
            _add("em_dash_overuse", "info", f"Soft em-dash warning (count={dst_em}, src_double_dash={src_dashes})")

    # 5. Leftover source-script strays (exempting MASTER_GLOSSARY & [...], and allowing Kanji in ja target!)
    exempt_dst = _strip_exemptions_for_strays(dst_body, master_terms)
    if src_lang == "zh" and dst_lang not in {"zh", "ja"}:
        leftover = HAN_RE.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Han characters: {leftover[:5]}")
    elif src_lang == "ko" and dst_lang != "ko":
        leftover = HANGUL_RE.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Hangul characters: {leftover[:5]}")
    elif src_lang == "ja" and dst_lang != "ja":
        leftover = KANA_RE.findall(exempt_dst)
        if leftover:
            _add("leftover_source_script", "blocking", f"Leftover Kana characters: {leftover[:5]}")

    # 6. Two-Tier Latin Capitalization Check (honors enforce_sentence_start & lowercase_prefix_mid_sentence; warning only)
    if cap_pol.get("enabled", True) and dst_lang not in {"zh", "ja", "ko"}:
        if cap_pol.get("enforce_sentence_start", True):
            for ln in dst_body.splitlines():
                s = ln.strip()
                if not s:
                    continue
                m_cap = CAP_START_RE.search(s)
                if m_cap:
                    _add("latin_capitalization_check", "warning", f"Lowercase start after sentence/quote boundary: {m_cap.group(0)!r}", s)
                    break
        if cap_pol.get("lowercase_prefix_mid_sentence", False):
            pref_re = MID_SENTENCE_PREFIX_VI_RE if dst_lang == "vi" else MID_SENTENCE_PREFIX_EN_RE
            for ln in dst_body.splitlines():
                s = ln.strip()
                if not s:
                    continue
                m_pref = pref_re.search(s)
                if m_pref:
                    _add("mid_sentence_prefix_capitalization", "warning", f"Check mid-sentence capitalized generic prefix: {m_pref.group(0)!r}", s)
                    break

    # Paragraph alignment (used by CJK Magnitude & Source-Pair Stale Error Gate)
    src_paras = [ln.strip() for ln in src_body.splitlines() if ln.strip()]
    dst_paras = [ln.strip() for ln in dst_body.splitlines() if ln.strip()]
    aligned_pairs = list(zip(src_paras, dst_paras)) if src_paras and len(src_paras) == len(dst_paras) else None

    # 7. CJK Magnitude Mismatch (1亿..9亿 / 一亿 = 100M != billion/tỷ; 1万..99万 = 10k..990k != million/triệu)
    # Evaluates per aligned paragraph when parity holds so a valid 10亿 in another paragraph never hides an unscaled 1亿.
    if src_lang in {"zh", "ja"}:
        mag_pairs = aligned_pairs if aligned_pairs is not None else [(src_body, dst_body)]
        unscaled_yi_re = re.compile(r"(?<![0-9十百千万萬亿億])[1-9一二三四五六七八九两兩数數几幾]\s*[亿億]")
        scaled_yi_re = re.compile(r"(?:[1-9]\d+(?:\.\d+)?|[十拾百佰千仟万萬][0-9一二三四五六七八九十零〇两兩点點.]*)\s*[亿億]")
        unscaled_wan_re = re.compile(r"(?<![0-9百千万萬亿億])(?:[1-9]\d?|[一二三四五六七八九十两兩数數几幾])\s*[万萬]")
        yi_flagged = False
        wan_flagged = False
        for seg_src, seg_dst in mag_pairs:
            if not yi_flagged and unscaled_yi_re.search(seg_src):
                if re.search(r"(?i)\b(?:tỷ|ty|billion)\b", seg_dst):
                    legitimate_billion_with_scaled_yi = bool(scaled_yi_re.search(seg_src)) and bool(
                        re.search(r"(?i)(?:trăm\s+triệu|hundred\s+million|\b[1-9]00\s+million\b|\b[1-9]00\s+triệu\b)", seg_dst)
                    )
                    if not legitimate_billion_with_scaled_yi:
                        _add("cjk_magnitude_mismatch", "blocking", "Source uses 亿/億 (100 million) without >=10x multiplier, but target uses tỷ/billion", seg_dst)
                        yi_flagged = True
            if not wan_flagged and unscaled_wan_re.search(seg_src):
                if re.search(r"(?i)\b(?:million|triệu)\b", seg_dst) and not re.search(r"(?i)(?:vạn|mười\s+nghìn|ten\s+thousand|thousand)", seg_dst):
                    _add("cjk_magnitude_mismatch", "warning", "Source uses 万/萬 (10,000) without >=100x multiplier, verify million/triệu scaling", seg_dst)
                    wan_flagged = True

    # 8. Source-Pair Stale Error Gate (paragraph-aligned when parity holds, chapter fallback otherwise) & Locked Branch-A Term Check

    for term in master_terms:
        if term.get("decision_status") == "approved" and term.get("target_lock") == "ceo_lock":
            src_t = str(term.get("source", ""))
            dst_t = str(term.get("target", ""))
            if src_t and dst_t and src_t in src_body and dst_t.lower() not in dst_body.lower():
                _add("locked_glossary_term_missing", "warning", f"Locked term {src_t!r} -> {dst_t!r} missing in Reader chapter")
        for dep in term.get("deprecated_targets", []) or []:
            stale_t = str(dep["stale_target"])
            src_exact = str(dep["source_exact"])
            if not stale_t or stale_t.lower() not in dst_body.lower():
                continue
            if aligned_pairs is not None:
                found_blocking = False
                found_exception = False
                for sp_ln, dp_ln in aligned_pairs:
                    if stale_t.lower() in dp_ln.lower():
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
        if w["term_source"] in src_body:
            _add("w4_watchlist_hit", "warning", f"Branch {w['branch']} term {w['term_source']!r} -> verify {w['expected_target']!r}")

    # 10. Intra-lingual RAW0 <-> Reader alignment safety check
    if raw0_text is not None:
        r0_paras = [ln.strip() for ln in raw0_text.splitlines()[1:] if ln.strip()]
        rd_paras = [ln.strip() for ln in dst_body.splitlines() if ln.strip()]
        if r0_paras and rd_paras:
            sim = difflib.SequenceMatcher(None, "\n".join(r0_paras), "\n".join(rd_paras)).ratio()
            if abs(len(r0_paras) - len(rd_paras)) > max(3, int(len(r0_paras) * 0.35)) and sim < 0.35:
                _add("MANUAL_ALIGN_REQUIRED", "warning", f"Paragraph divergence RAW0({len(r0_paras)}) vs Reader({len(rd_paras)}), ratio={sim:.2f}")

    return findings


def cmd_scan(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.assert_no_junction_escape(Path(args.out).resolve(), bd / "staging")

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")

    src_bytes = c.read_bytes_strict(bd / "SOURCE_CLEAN.txt")
    rdr_bytes = c.read_bytes_strict(bd / "Reader_CURRENT.txt")
    if not src_bytes.strip() or not rdr_bytes.strip():
        raise c.UNTWError(c.EXIT_IO, "EMPTY_RADAR_INPUT", "SOURCE_CLEAN.txt or Reader_CURRENT.txt is empty.")
    raw0_bytes = c.read_bytes_strict(bd / "RAW0.txt") if (bd / "RAW0.txt").is_file() else None

    src_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(src_bytes, profile["chapter_heading_regex"])}
    rdr_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(rdr_bytes, c.get_target_heading_regex(profile))}
    r0_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(raw0_bytes, c.get_target_heading_regex(profile))} if raw0_bytes else {}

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
            )
        )

    out_lines = [json.dumps(f, ensure_ascii=False) for f in all_findings]
    c.atomic_write_bytes(out_p, ("\n".join(out_lines) + ("\n" if out_lines else "")).encode("utf-8"), allowed_root=nd)
    blocking = sum(1 for f in all_findings if f["severity"] == "blocking")
    return {
        "status": "OK",
        "chapters_scanned": len(bstate["active_chapters"]),
        "total_findings": len(all_findings),
        "blocking_findings": blocking,
        "out_path": str(out_p),
    }


def cmd_sweep_family(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    out_p = c.assert_no_junction_escape(Path(args.out).resolve(), bd / "staging")
    pat_obj = vs.strict_json_loads(c.read_utf8_strict(Path(args.pattern_file).resolve()))
    patterns = [re.compile(p, re.IGNORECASE) for p in pat_obj.get("patterns", [])]
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    rdr_spans = c.parse_chapters_from_bytes(c.read_bytes_strict(bd / "Reader_CURRENT.txt"), c.get_target_heading_regex(profile))

    hits: list[dict[str, Any]] = []
    for sp in rdr_spans:
        lines = sp.normalized_text.splitlines()
        for idx, ln in enumerate(lines):
            for pat in patterns:
                if pat.search(ln):
                    ctx = "\n".join(lines[max(0, idx - 1) : min(len(lines), idx + 2)])
                    hits.append({"chapter_id": sp.chapter_num, "line_index": idx + 1, "pattern": pat.pattern, "context": ctx})
                    break
    c.atomic_write_bytes(out_p, ("\n".join(json.dumps(h, ensure_ascii=False) for h in hits) + ("\n" if hits else "")).encode("utf-8"), allowed_root=nd)
    return {"status": "OK", "hits": len(hits), "out_path": str(out_p)}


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
    p_sw.add_argument("--batch", required=True)
    p_sw.add_argument("--pattern-file", required=True)
    p_sw.add_argument("--out", required=True)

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

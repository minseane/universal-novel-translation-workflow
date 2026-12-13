#!/usr/bin/env python3
"""UNTW Batch, Onboarding, Multilang Hygiene, User Presets, Adoption, Lane B F1-F7 & Lifecycle CLI Helper."""

from __future__ import annotations

import base64
import contextlib
import copy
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
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.adapters._base import (  # noqa: E402
    active_projected_terms,
    always_inject_cast_gender_block,
    build_target_language_guidance,
)
from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

PUA_RE = re.compile(r"[\uE000-\uF8FF\U000F0000-\U000FFFFD\U00100000-\U0010FFFD]")
NON_BODY_TITLE_RE = re.compile(
    r"(?i)\b(?:patreon|ko-fi|copyright|table\s+of\s+contents|cover\s+page|title\s+page|dedication|support\s+on)\b"
)
_VIP_STUB_RE = re.compile(
    r"(?i)(?:vip\s*章节|订阅后可看|付费章节|本章节为付费|购买后继续阅读|please\s+unlock|paywall|paid\s+chapter|locked\s+chapter|vui\s+lòng\s+mua\s+chương|mở\s+khóa\s+chương|nạp\s+tệ|有料会員|課金して続きを読む|유료\s*회차|결제\s*후\s*열람|платная\s+глава)"
)
_HEX64_IN_PROSE_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")
_RAW_TELEMETRY_FRONT_RE = re.compile(r"(?:\bbyte_count\b|\bbytes=\d+|\bsha256\s*[:=])", re.IGNORECASE)
RULE_TAG_STRIP_RE = re.compile(r"\s*\[(?:rule_id|status|severity|owner|source|canon_id)\s*:[^\]]*\]", re.IGNORECASE)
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
_COMPACT_MASTER_FIELDS: tuple[str, ...] = (
    "canonical_id",
    "source",
    "source_variants",
    "target",
    "senses",
    "category",
    "gender",
    "scope",
    "target_lock",
    "decision_status",
    "negative_guards",
    "first_use",
)
_GENERIC_FAMILY_TOKENS: frozenset[str] = frozenset(
    {
        "FAM", "PRONOUN", "TERM", "STYLE", "NARR", "NARRATION", "NARRATOR",
        "DRIFT", "MISC", "CHECK", "FIX", "ERROR", "ISSUE", "SCENE", "CHAPTER",
        "QUOTE", "DIALOGUE", "VOICE", "TITLE", "NAME", "GLOSSARY", "WATCHLIST",
    }
)


def _compact_master_term(term: dict[str, Any]) -> dict[str, Any]:
    """Project high-signal fields for W2 window lookup (~80-85% smaller; full notes via glossary-query)."""
    out: dict[str, Any] = {}
    for k in _COMPACT_MASTER_FIELDS:
        if k not in term:
            continue
        v = term[k]
        if v is None or v == "" or v == []:
            continue
        out[k] = v
    return out


_HAN_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")


def _compute_source_volume_stats(
    spans: list[Any],
    raw_bytes: bytes,
    source_lang: str = "zh",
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
    return {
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


def _collect_w6_signals_summary(nd: Path, bd: Path) -> dict[str, Any]:
    """Read-only, non-blocking F06 summary of W6 feedback signals & W3 newterms for batch.py close."""
    latest_by_id: dict[str, dict[str, Any]] = {}
    malformed_lines = 0
    for scope_lbl, qpath in (
        ("batch", bd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl"),
        ("novel", nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl"),
    ):
        if not qpath.is_file() or c.is_reparse_or_symlink(qpath):
            continue
        try:
            raw_lines = c.read_utf8_strict(qpath).splitlines()
        except Exception:
            malformed_lines += 1
            continue
        for ln in raw_lines:
            if not ln.strip():
                continue
            try:
                obj = vs.strict_json_loads(ln)
            except Exception:
                malformed_lines += 1
                continue
            if not isinstance(obj, dict):
                malformed_lines += 1
                continue
            tgt = str(obj.get("target_stage") or "").strip().upper()
            fid = str(obj.get("feedback_id") or obj.get("item_id") or "").strip()
            if tgt == "W6" and fid:
                latest_by_id[f"{scope_lbl}:{fid}"] = {
                    "id": fid,
                    "scope": scope_lbl,
                    "status": str(obj.get("status") or "PENDING").strip().upper(),
                }
    pending_ids = sorted(v["id"] for v in latest_by_id.values() if v["status"] == "PENDING")
    deferred_ids = sorted(v["id"] for v in latest_by_id.values() if v["status"] == "DEFERRED")
    nt_count = 0
    nt_p = bd / "staging" / "w3_newterms_merged.json"
    if nt_p.is_file() and not c.is_reparse_or_symlink(nt_p):
        try:
            nt_doc = vs.strict_json_loads(c.read_utf8_strict(nt_p))
            if isinstance(nt_doc, dict):
                nt_count = int(nt_doc.get("term_count") or len(nt_doc.get("terms") or []))
        except Exception:
            nt_count = 0
            malformed_lines += 1
    return {
        "w6_pending_count": len(pending_ids),
        "w6_deferred_count": len(deferred_ids),
        "w6_pending_ids": pending_ids[:25],
        "w6_deferred_ids": deferred_ids[:25],
        "w3_newterms_merged_count": nt_count,
        "has_actionable_w6_signals": bool(pending_ids or deferred_ids or nt_count > 0),
        "malformed_lines": malformed_lines,
        "stats_complete": malformed_lines == 0,
        "non_blocking": True,
        "explicit_opt_out_preserves_pending": True,
    }


def _dump_compact_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def _dump_one_record_per_line_json_bytes(doc: dict[str, Any], *, max_line_bytes: int = 1024) -> bytes:
    """Emit valid strict JSON with compact 1-record-per-line list elements (lines <= max_line_bytes UTF-8)."""
    lines: list[str] = ["{"]
    items = list(doc.items())
    for idx, (k, v) in enumerate(items):
        comma = "," if idx < len(items) - 1 else ""
        k_json = json.dumps(k, ensure_ascii=False, allow_nan=False)
        if isinstance(v, list) and v and all(isinstance(el, dict) for el in v):
            lines.append(f"  {k_json}: [")
            for j, el in enumerate(v):
                el_comma = "," if j < len(v) - 1 else ""
                one_ln = "    " + json.dumps(el, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + el_comma
                if len(one_ln.encode("utf-8")) <= max_line_bytes:
                    lines.append(one_ln)
                else:
                    pretty_el = json.dumps(el, ensure_ascii=False, indent=2, allow_nan=False).splitlines()
                    for pi, pln in enumerate(pretty_el):
                        suf = el_comma if pi == len(pretty_el) - 1 else ""
                        lines.append("    " + pln + suf)
            lines.append(f"  ]{comma}")
        else:
            one_kv = f"  {k_json}: " + json.dumps(v, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + comma
            if len(one_kv.encode("utf-8")) <= max_line_bytes:
                lines.append(one_kv)
            else:
                pretty_v = json.dumps(v, ensure_ascii=False, indent=2, allow_nan=False).splitlines()
                lines.append(f"  {k_json}: " + pretty_v[0])
                for pi, pln in enumerate(pretty_v[1:], 1):
                    suf = comma if pi == len(pretty_v) - 1 else ""
                    lines.append("  " + pln + suf)
    lines.append("}")
    return ("\n".join(lines) + "\n").encode("utf-8")


_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_VALID_SLICE_MODES: frozenset[str] = frozenset({"w2-source", "w3-direct", "w4-semantic", "w4-blind-vi", "w4-blind-reader"})
_BLIND_SLICE_MODES: frozenset[str] = frozenset({"w4-blind-vi", "w4-blind-reader"})
_CAST_HEADING_RE = re.compile(r"^ {0,3}#{1,6}\s+CAST\s*-\s*CHARACTER\s+GENDERS\b")
_ATX_HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _assert_dir_not_blind_or_corrupt_manifest(target_dir: Path, staging_root: Path, caller_label: str) -> None:
    """Fail-closed check that target_dir (and ancestors under staging_root) is neither blind nor has a corrupt/invalid slice_manifest.json."""
    staging_real = staging_root.resolve()
    cur = target_dir.resolve()
    visited: set[str] = set()
    while True:
        key = os.path.normcase(os.fspath(cur))
        if key in visited:
            break
        visited.add(key)
        mpath = cur / "slice_manifest.json"
        if mpath.exists() or mpath.is_symlink():
            c.assert_no_junction_escape(mpath, staging_root)
            if not mpath.is_file():
                raise c.UNTWError(c.EXIT_CONFLICT, "BLIND_DIR_PROTECTED", f"Invalid non-file slice_manifest.json blocking {caller_label}: {cur.name}")
            try:
                mdoc = vs.strict_json_loads(c.read_utf8_strict(mpath))
            except Exception as exc:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "BLIND_DIR_PROTECTED",
                    f"Corrupt slice_manifest.json in {cur.name}; refusing {caller_label} to protect potential blind dir: {exc}",
                ) from exc
            if not isinstance(mdoc, dict) or mdoc.get("mode") not in _VALID_SLICE_MODES:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "BLIND_DIR_PROTECTED",
                    f"Invalid or missing mode in slice_manifest.json ({cur.name}); refusing {caller_label}.",
                )
            if mdoc.get("mode") in _BLIND_SLICE_MODES:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "BLIND_DIR_PROTECTED",
                    f"Refusing {caller_label} inside existing blind directory {cur.name} (mode={mdoc.get('mode')!r}).",
                )
        if os.path.normcase(os.fspath(cur)) == os.path.normcase(os.fspath(staging_real)) or cur.parent == cur:
            break
        try:
            cur.parent.relative_to(staging_real)
        except ValueError:
            break
        cur = cur.parent


def _assert_no_path_alias(target_paths: list[Path], input_paths: list[Path]) -> None:
    """Fail-closed check that no planned output or stale-cleanup target aliases any input path (resolved path or samefile/hardlink)."""
    in_resolved: list[tuple[str, Path]] = []
    for ip in input_paths:
        in_resolved.append((os.path.normcase(os.fspath(ip.resolve())), ip))
    for tp in target_paths:
        tp_key = os.path.normcase(os.fspath(tp.resolve()))
        for ikey, ip in in_resolved:
            if tp_key == ikey:
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_ALIAS_CONFLICT", f"Output target {tp.name!r} aliases input file {ip.name!r}.")
            if tp.exists() and ip.exists():
                try:
                    if os.path.samefile(tp, ip):
                        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_ALIAS_CONFLICT", f"Output target {tp.name!r} aliases input file {ip.name!r} (samefile).")
                except OSError:
                    pass


def _extract_embedded_cast_section(text: str) -> tuple[bool, list[str]]:
    """Detect a real Markdown ATX '# CAST - CHARACTER GENDERS' heading (0..3 leading spaces, ignoring fenced/indented code) and return its '- ' lines."""
    in_fence = False
    fence_char = ""
    fence_len = 0
    in_cast = False
    found_heading = False
    cast_lines: list[str] = []
    for ln in text.splitlines():
        fm = _FENCE_OPEN_RE.match(ln)
        if fm:
            marker = fm.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len and ln[fm.end():].strip() == "":
                in_fence = False
                fence_char = ""
                fence_len = 0
            continue
        if in_fence:
            continue
        if in_cast:
            if _ATX_HEADING_RE.match(ln):
                break
            if ln.lstrip().startswith("- ") and not ln.startswith("    ") and not ln.startswith("\t"):
                cast_lines.append(ln)
            continue
        if _CAST_HEADING_RE.match(ln):
            found_heading = True
            in_cast = True
    return found_heading, cast_lines


def _validate_provisional_terms(raw_terms: Any) -> list[dict[str, Any]]:
    """Fail-closed element-level validation and allowlist projection for W2 --provisional terms[]."""
    if not isinstance(raw_terms, list):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", "Provisional handoff must contain a terms[] list.")
    projected: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_terms):
        if not isinstance(item, dict):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}] must be an object.")
        primary_key = None
        seen_source_vals: dict[str, str] = {}
        for k in ("term_source", "term_cn", "source"):
            sv = item.get(k)
            if sv is not None and not isinstance(sv, str):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}].{k} must be a string.")
            if isinstance(sv, str) and sv.strip():
                sv_s = sv.strip()
                seen_source_vals[k] = sv_s
                if primary_key is None:
                    primary_key = sv_s
        if len(set(seen_source_vals.values())) > 1:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_PROVISIONAL_FORMAT",
                f"Provisional terms[{idx}] has conflicting source term aliases: {seen_source_vals}.",
            )
        if not primary_key:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}] missing non-empty term_source/source.")
        parsed_var_lists: dict[str, list[str]] = {}
        for vk in ("variants", "source_variants"):
            if vk not in item:
                continue
            raw_v = item.get(vk)
            if raw_v is None:
                parsed_var_lists[vk] = []
                continue
            if not isinstance(raw_v, list) or not all(isinstance(v, str) for v in raw_v):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}].{vk} must be a list of strings.")
            dedup_v: list[str] = []
            for v in raw_v:
                vs_s = v.strip()
                if vs_s and vs_s not in dedup_v:
                    dedup_v.append(vs_s)
            parsed_var_lists[vk] = dedup_v
        vars_a = parsed_var_lists.get("variants") or []
        vars_b = parsed_var_lists.get("source_variants") or []
        if vars_a and vars_b and set(vars_a) != set(vars_b):
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_PROVISIONAL_FORMAT",
                f"Provisional terms[{idx}] has conflicting 'variants' ({vars_a}) and 'source_variants' ({vars_b}).",
            )
        clean_vars = vars_a if vars_a else vars_b
        out_item: dict[str, Any] = {"term_source": primary_key, "variants": clean_vars}
        if isinstance(item.get("state"), str):
            out_item["state"] = item["state"]
        if "signatures" in item:
            if not isinstance(item["signatures"], list) or not all(isinstance(s, dict) for s in item["signatures"]):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}].signatures must be a list of objects.")
            out_item["signatures"] = [
                {"target": str(s.get("target") or ""), "branch": str(s.get("branch") or "")}
                for s in item["signatures"]
            ]
        if "chapters" in item:
            if not isinstance(item["chapters"], list) or not all(vs.is_strict_int(ch) for ch in item["chapters"]):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}].chapters must be a list of ints.")
            out_item["chapters"] = list(item["chapters"])
        if "window_count" in item:
            if not vs.is_strict_int(item["window_count"]):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROVISIONAL_FORMAT", f"Provisional terms[{idx}].window_count must be an int.")
            out_item["window_count"] = int(item["window_count"])
        if item.get("has_conflict") is True:
            out_item["has_conflict"] = True
        if isinstance(item.get("target"), str) and item["target"].strip():
            out_item["target"] = item["target"].strip()
        if isinstance(item.get("branch"), str) and item["branch"].strip():
            out_item["branch"] = item["branch"].strip()
        projected.append(out_item)
    return projected


def _validate_wave_hints_payload(raw_fams: Any, raw_clusters: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fail-closed element-level validation and allowlist projection for W4 --wave-hints."""
    if not isinstance(raw_fams, list) or not isinstance(raw_clusters, list):
        raise c.UNTWError(
            c.EXIT_USAGE,
            "INVALID_WAVE_HINTS_FORMAT",
            "Wave hints families and possible_family_alias_clusters must be lists.",
        )
    clean_fams: list[dict[str, Any]] = []
    for idx, fam in enumerate(raw_fams):
        if not isinstance(fam, dict):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints families[{idx}] must be an object.")
        fid = fam.get("family_id")
        if not isinstance(fid, str) or not fid.strip():
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints families[{idx}].family_id must be a non-empty string.")
        entry: dict[str, Any] = {"family_id": fid.strip()}
        for int_k in ("count", "window_count"):
            if int_k in fam:
                if not vs.is_strict_int(fam[int_k]):
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints families[{idx}].{int_k} must be an int.")
                entry[int_k] = int(fam[int_k])
        if "chapters" in fam:
            if not isinstance(fam["chapters"], list) or not all(vs.is_strict_int(ch) for ch in fam["chapters"]):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints families[{idx}].chapters must be a list of ints.")
            entry["chapters"] = list(fam["chapters"])
        if "sample_reasons" in fam:
            if not isinstance(fam["sample_reasons"], list) or not all(isinstance(r, str) for r in fam["sample_reasons"]):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints families[{idx}].sample_reasons must be a list of strings.")
            entry["sample_reasons"] = list(fam["sample_reasons"])
        clean_fams.append(entry)
    clean_clusters: list[dict[str, Any]] = []
    for idx, cl in enumerate(raw_clusters):
        if not isinstance(cl, dict):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints possible_family_alias_clusters[{idx}] must be an object.")
        fids = cl.get("family_ids")
        if not isinstance(fids, list) or not all(isinstance(x, str) and x.strip() for x in fids):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", f"Wave hints cluster[{idx}].family_ids must be a list of strings.")
        clean_clusters.append(
            {
                "advisory_only_never_auto_merge": True,
                "prefix": str(cl.get("prefix") or ""),
                "shared_token": str(cl.get("shared_token") or ""),
                "family_ids": [x.strip() for x in fids],
                "note": str(cl.get("note") or "Advisory only: verify speaker->listener direction and scene scope before unifying."),
            }
        )
    return clean_fams, clean_clusters


def _detect_family_alias_clusters(family_ids: list[str]) -> list[dict[str, Any]]:
    """Return advisory-only clusters of distinct family_ids sharing a prefix + entity token (NEVER auto-merged)."""
    buckets: dict[tuple[str, str], set[str]] = defaultdict(set)
    for fid in sorted(set(family_ids)):
        parts = [p.upper() for p in re.split(r"[^A-Za-z0-9\u4e00-\u9fff]+", fid) if p]
        if len(parts) < 2:
            continue
        if len(parts) >= 3 and parts[0] == "FAM":
            prefix = parts[1]
            tokens = parts[2:]
        else:
            prefix = parts[0]
            tokens = parts[1:]
        for tok in tokens:
            is_cjk_tok = len(tok) >= 2 and bool(_CJK_CHAR_RE.search(tok))
            if (len(tok) >= 3 or is_cjk_tok) and tok not in _GENERIC_FAMILY_TOKENS:
                buckets[(prefix, tok)].add(fid)
    seen_sets: set[tuple[str, ...]] = set()
    clusters: list[dict[str, Any]] = []
    for (prefix, tok), fset in sorted(buckets.items(), key=lambda x: (-len(x[1]), x[0])):
        if len(fset) < 2:
            continue
        ftup = tuple(sorted(fset))
        if ftup in seen_sets:
            continue
        seen_sets.add(ftup)
        clusters.append(
            {
                "advisory_only_never_auto_merge": True,
                "prefix": prefix,
                "shared_token": tok,
                "family_ids": list(ftup),
                "note": "Advisory only: verify speaker->listener direction, scene/arc scope, and contextual exceptions before unifying.",
            }
        )
    return clusters


def _is_terminal_task_result_row(row: dict[str, Any]) -> bool:
    rt = str(row.get("record_type") or "").strip().lower()
    if rt == "task_result":
        return True
    if not rt and str(row.get("type") or "").strip().lower() == "task_result":
        return True
    return ("status" in row and "role" in row and "finding_id" not in row and "op" not in row)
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
# Unified Preset Resolver (user/exact > user/base > tracked/exact > tracked/base > _template)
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
    """Resolve language preset directory in strict precedence: user/exact > user/base > tracked/exact > tracked/base > _template."""
    c.validate_bcp47_tag(tag, kind_dir)
    base_tag = tag.split("-", 1)[0].lower()
    exact_tag = tag

    user_root = workspace / "user_config" / "presets" / kind_dir
    tracked_root = workspace / "presets" / kind_dir

    candidates: list[tuple[Path, Path, str, str]] = []
    if user_root.is_dir():
        candidates.append((user_root / exact_tag, user_root, "user", exact_tag))
        if base_tag != exact_tag:
            candidates.append((user_root / base_tag, user_root, "user", base_tag))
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
    user_root = workspace / "user_config" / "presets" / "genres"
    tracked_root = workspace / "presets" / "genres"
    candidates: list[tuple[Path, Path, str, str]] = []
    if user_root.is_dir():
        candidates.append((user_root / f"{slug}.md", user_root, "user", slug))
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


def build_effective_config_with_snapshot(
    workspace: Path,
    *,
    source_lang: str,
    target_lang: str,
    primary_genre: str,
    secondary_mixins: list[str],
    source_override_encoding: str | None = None,
) -> tuple[dict[str, Any], str, dict[str, bytes], str]:
    """Resolve 3D presets (user > tracked > _template) and collect exact snapshot bytes."""
    c.validate_bcp47_tag(source_lang, "source_language")
    c.validate_bcp47_tag(target_lang, "target_language")
    c.validate_preset_slug(primary_genre, "primary_genre")
    for mx in secondary_mixins:
        c.validate_preset_slug(mx, "secondary_mixin")

    src_base = source_lang.split("-", 1)[0].lower()
    dst_base = target_lang.split("-", 1)[0].lower()
    resolved_files: dict[str, bytes] = {}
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
        resolved_files[_rel_posix(hp_path, workspace)] = hp_raw
        qa_guide = src_dir / "qa_guide.md"
        if qa_guide.is_file():
            resolved_files[_rel_posix(qa_guide, workspace)] = c.read_bytes_strict(c.assert_no_junction_escape(qa_guide, src_allowed))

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
        resolved_files[_rel_posix(pr_path, workspace)] = pr_raw
        sg_path = dst_dir / "style_guide.md"
        if sg_path.is_file():
            resolved_files[_rel_posix(sg_path, workspace)] = c.read_bytes_strict(c.assert_no_junction_escape(sg_path, dst_allowed))

    genre_f, genre_origin, _g_slug = _resolve_genre_preset_file(workspace, primary_genre)
    if genre_f is not None:
        resolved_files[_rel_posix(genre_f, workspace)] = c.read_bytes_strict(genre_f)

    mixin_origins: dict[str, str] = {}
    for mx in secondary_mixins:
        mf, m_origin, _ms = _resolve_genre_preset_file(workspace, mx)
        mixin_origins[mx] = m_origin
        if mf is not None:
            resolved_files[_rel_posix(mf, workspace)] = c.read_bytes_strict(mf)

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

    return eff, heading_regex, resolved_files, release_ver


def build_effective_config(
    workspace: Path,
    *,
    source_lang: str,
    target_lang: str,
    primary_genre: str,
    secondary_mixins: list[str],
    source_override_encoding: str | None = None,
) -> tuple[dict[str, Any], str]:
    eff, heading_regex, _files, _ver = build_effective_config_with_snapshot(
        workspace,
        source_lang=source_lang,
        target_lang=target_lang,
        primary_genre=primary_genre,
        secondary_mixins=secondary_mixins,
        source_override_encoding=source_override_encoding,
    )
    return eff, heading_regex


def _build_preset_snapshot_writes(
    snap_dir: Path,
    resolved_files: dict[str, bytes],
    *,
    novel_id: str,
    baseline_mode: str,
    preset_release_version: str,
) -> tuple[str, dict[str, Any], list[tuple[Path, bytes]]]:
    """Prepare atomic write tuples + canonical preset_snapshot_sha256 matching guarded_patch.compute_preset_snapshot_sha256."""
    files_meta: dict[str, dict[str, Any]] = {}
    records: list[list[Any]] = []
    writes: list[tuple[Path, bytes]] = []
    for rel in sorted(resolved_files):
        raw = resolved_files[rel]
        sha = c.sha256_bytes(raw)
        files_meta[rel] = {"sha256": sha, "bytes": len(raw)}
        records.append([rel, sha, len(raw)])
        writes.append((snap_dir / rel, raw))
    snap_sha = c.sha256_bytes(json.dumps(records, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    now = c.utc_now_iso()
    manifest = {
        "schema_version": 1,
        "novel_id": novel_id,
        "baseline_mode": baseline_mode,
        "preset_release_version": preset_release_version,
        "preset_snapshot_sha256": snap_sha,
        "files": files_meta,
        "created_at": now,
        "updated_at": now,
    }
    writes.append((snap_dir / "snapshot_manifest.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
    return snap_sha, manifest, writes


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
# Subcommands: init-novel, init-preset-snapshot, preset-list, preset-scaffold, scan-adoption-inputs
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

    c.validate_bcp47_tag(args.source_lang, "source_lang")
    c.validate_bcp47_tag(args.target_lang, "target_lang")
    c.validate_preset_slug(args.primary_genre, "primary_genre")
    mixins = list(args.secondary_mixin or [])
    for mx in mixins:
        c.validate_preset_slug(mx, "secondary_mixin")
    if len(mixins) > 2 or len(set(mixins)) != len(mixins) or args.primary_genre in mixins:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_GENRE_MIXINS", "secondary_mixins must have <=2 unique slugs distinct from primary_genre.")

    w3_lane = args.w3_lane
    w3_adapter = args.w3_adapter
    if w3_lane == "agent_direct":
        w3_adapter = "agent_direct"
    elif w3_adapter == "agent_direct":
        w3_lane = "agent_direct"

    eff_cfg, heading_regex, resolved_files, release_ver = build_effective_config_with_snapshot(
        workspace,
        source_lang=args.source_lang,
        target_lang=args.target_lang,
        primary_genre=args.primary_genre,
        secondary_mixins=mixins,
        source_override_encoding=args.source_encoding,
    )

    novels_root.mkdir(parents=True, exist_ok=True)
    tpl_dir = workspace / "novels" / "_template"
    target_dir = c.assert_no_junction_escape(novels_root / novel_id, novels_root)
    stage_dir = novels_root / f".init_stage_{novel_id}_{os.getpid()}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    try:
        shutil.copytree(tpl_dir, stage_dir)
        now = c.utc_now_iso()
        (stage_dir / "staging").mkdir(parents=True, exist_ok=True)
        snap_dir = stage_dir / "staging" / "seeded_preset_snapshot"
        snap_sha, _snap_manifest, snap_writes = _build_preset_snapshot_writes(
            snap_dir,
            resolved_files,
            novel_id=novel_id,
            baseline_mode="init_novel",
            preset_release_version=release_ver,
        )
        for wp, wb in snap_writes:
            c.atomic_write_bytes(wp, wb, allowed_root=novels_root)

        eff_cfg["preset_snapshot_sha256"] = snap_sha
        eff_cfg["seeded_from"]["preset_snapshot_sha256"] = snap_sha

        profile = vs.strict_json_loads(c.read_utf8_strict(stage_dir / "NOVEL_PROFILE.json"))
        an_policy = dict(profile.get("author_note_policy") or {"strip_in_publish": True, "preserve_in_full_reader": True, "separator_patterns": []})
        an_choice = getattr(args, "author_note_policy", "strip") or "strip"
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
                "w3_lane": w3_lane,
                "w3_adapter": w3_adapter,
                "qa_mode": args.qa_mode,
                "review_scope": args.review_scope,
                "post_w4_mode": args.post_w4_mode,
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
        if pin_primary:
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
            profile["source_authority_state"] = "PINNED_PRIMARY"
            prim_ed_id = str(profile.get("primary_edition_id") or "")
            pinned_prov_str = f"init_novel_pin:{pin_src_path.name}:{len(src_bytes)}B:{now}"
            for ed in profile.get("editions", []):
                if str(ed.get("edition_id") or "").casefold() == prim_ed_id.casefold():
                    ed["status"] = "primary"
                    ed["source_sha256"] = pin_sha
                    ed["pinned_provenance"] = pinned_prov_str
                    break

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

    with contextlib.suppress(Exception):
        c.check_offline_update_reminder(workspace, seed_only=True)
    return {
        "status": "OK",
        "triage": "NEW_NOVEL",
        "novel_id": novel_id,
        "novel_dir": str(target_dir),
        "w3_lane": w3_lane,
        "w3_adapter": w3_adapter,
        "qa_mode": args.qa_mode,
        "review_scope": args.review_scope,
        "preset_snapshot_sha256": snap_sha,
        "preset_origin": eff_cfg["preset_origin"],
    }


def cmd_init_preset_snapshot(args: Any, workspace: Path) -> dict[str, Any]:
    """Capture baseline seeded_preset_snapshot/ for legacy pre-v1.1.0 novels under .novel.lock (0 locked file edits)."""
    nd = c.get_novel_dir(workspace, args.novel)
    with c.novel_commit_lock(nd, op="init_preset_snapshot"):
        ab = c.load_active_batches(nd)
        active = [b["batch_id"] for b in ab["active_batches"] if b["status"] == "in_progress"]
        if active:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "PRESET_SNAPSHOT_REQUIRES_QUIESCENCE",
                f"init-preset-snapshot requires ACTIVE_BATCHES == []; active batches: {active}",
            )
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        snap_dir = c.assert_no_junction_escape(nd / "staging" / "seeded_preset_snapshot", nd / "staging")
        if (snap_dir / "snapshot_manifest.json").is_file() and profile.get("effective_config", {}).get("preset_snapshot_sha256"):
            return {
                "status": "NOOP",
                "novel_id": args.novel,
                "preset_snapshot_sha256": profile["effective_config"]["preset_snapshot_sha256"],
                "message": "seeded_preset_snapshot baseline already exists.",
            }

        _eff_new, _hre, resolved_files, release_ver = build_effective_config_with_snapshot(
            workspace,
            source_lang=profile["source_language"],
            target_lang=profile["target_language"],
            primary_genre=profile["primary_genre"],
            secondary_mixins=list(profile.get("secondary_mixins") or []),
            source_override_encoding=profile.get("source_encoding"),
        )
        snap_sha, manifest, snap_writes = _build_preset_snapshot_writes(
            snap_dir,
            resolved_files,
            novel_id=args.novel,
            baseline_mode="legacy_adopted_baseline",
            preset_release_version=release_ver,
        )
        profile["effective_config"]["preset_snapshot_sha256"] = snap_sha
        profile["effective_config"].setdefault("preset_release_version", release_ver)
        if isinstance(profile["effective_config"].get("seeded_from"), dict):
            profile["effective_config"]["seeded_from"]["preset_snapshot_sha256"] = snap_sha
        pin_primary = bool(getattr(args, "pin_primary_source", False))
        pin_source_arg = getattr(args, "primary_source_file", None)
        if pin_primary:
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
            profile["source_authority_state"] = "PINNED_PRIMARY"
            prim_ed_id = str(profile.get("primary_edition_id") or "")
            pinned_prov_str = f"init_novel_pin:{pin_src_path.name}:{len(src_bytes)}B:{now}"
            for ed in profile.get("editions", []):
                if str(ed.get("edition_id") or "").casefold() == prim_ed_id.casefold():
                    ed["status"] = "primary"
                    ed["source_sha256"] = pin_sha
                    ed["pinned_provenance"] = pinned_prov_str
                    break

        errs = vs.validate_document("NOVEL_PROFILE", profile)
        if errs:
            raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0], {"errors": errs})

        writes = snap_writes + [
            (nd / "NOVEL_PROFILE.json", (json.dumps(profile, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        ]
        c.run_wal_transaction(nd, nd / "history", writes, op_name="init_preset_snapshot")
    return {
        "status": "OK",
        "novel_id": args.novel,
        "baseline_mode": "legacy_adopted_baseline",
        "preset_snapshot_sha256": snap_sha,
        "files_captured": sorted(manifest["files"].keys()),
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
        user_dir = workspace / "user_config" / "presets" / sub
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
        user_set = (
            {p.name for p in user_dir.iterdir() if p.is_dir() and (p / req_file).is_file() and not c.is_reparse_or_symlink(p)}
            if user_dir.is_dir()
            else set()
        )
        out: list[dict[str, Any]] = []
        for slug in sorted(tracked_set | user_set):
            origin = "user" if slug in user_set else ("_template" if slug == "_template" else "tracked")
            out.append({"slug": slug, "origin": origin, "user_override": slug in user_set and slug in tracked_set})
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
        user_dir = workspace / "user_config" / "presets" / "genres"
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
        user_set = (
            {p.stem for p in user_dir.glob("*.md") if p.is_file() and not c.is_reparse_or_symlink(p)}
            if user_dir.is_dir()
            else set()
        )
        out: list[dict[str, Any]] = []
        for slug in sorted(tracked_set | user_set):
            origin = "user" if slug in user_set else ("_template" if slug == "_template" else "tracked")
            out.append({"slug": slug, "origin": origin, "user_override": slug in user_set and slug in tracked_set})
        return out

    res: dict[str, Any] = {"status": "OK", "kind": kind_filter}
    if kind_filter in {"all", "source_language"}:
        res["source_languages"] = _scan_lang("source_languages", "hygiene_patterns.json")
    if kind_filter in {"all", "target_language"}:
        res["target_languages"] = _scan_lang("target_languages", "profile.json")
    if kind_filter in {"all", "genre"}:
        res["genres"] = _scan_genre()
    return res


def cmd_preset_scaffold(args: Any, workspace: Path) -> dict[str, Any]:
    if args.scope != "user":
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "TRACKED_PRESET_SCAFFOLD_FORBIDDEN",
            "preset-scaffold only permits --scope user; tracked presets must evolve via Tier-3 system-stage -> system-apply.",
        )
    kind = args.kind
    slug = args.slug
    from_base = getattr(args, "from_preset", None) or "_template"
    display_name = getattr(args, "display_name", None) or slug

    user_presets_root = workspace / "user_config" / "presets"
    user_presets_root.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    if kind in {"source_language", "target_language"}:
        c.validate_bcp47_tag(slug, "slug")
        if slug == "_template":
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SLUG", "Cannot scaffold '_template'.")
        c.validate_bcp47_tag(from_base, "from")
        sub = "source_languages" if kind == "source_language" else "target_languages"
        req_json = "hygiene_patterns.json" if kind == "source_language" else "profile.json"
        req_md = "qa_guide.md" if kind == "source_language" else "style_guide.md"
        schema_kind = "PRESET_SOURCE_LANGUAGE" if kind == "source_language" else "PRESET_TARGET_LANGUAGE"

        src_dir, _orig, _rslug = _resolve_lang_preset_dir(workspace, sub, from_base, req_json)
        if src_dir is None:
            raise c.UNTWError(c.EXIT_IO, "BASE_PRESET_NOT_FOUND", f"Base preset {from_base!r} not found under {sub}.")

        dest_dir = c.assert_no_junction_escape(user_presets_root / sub / slug, user_presets_root)
        if dest_dir.exists():
            raise c.UNTWError(c.EXIT_CONFLICT, "PRESET_ALREADY_EXISTS", f"User preset already exists at {dest_dir}")

        base_obj = vs.strict_json_loads(c.read_utf8_strict(src_dir / req_json))
        base_obj["lang_code"] = slug
        base_obj["display_name"] = display_name
        errs = vs.validate_document(schema_kind, base_obj, apply_defaults=False)
        if errs:
            raise c.UNTWError(c.EXIT_USAGE, "PRESET_SCHEMA_ERROR", errs[0], {"errors": errs})

        dest_json = c.assert_no_junction_escape(dest_dir / req_json, user_presets_root)
        c.atomic_write_json(dest_json, base_obj, allowed_root=workspace)
        created.append(_rel_posix(dest_json, workspace))

        if (src_dir / req_md).is_file():
            dest_md = c.assert_no_junction_escape(dest_dir / req_md, user_presets_root)
            c.atomic_write_bytes(dest_md, c.read_bytes_strict(src_dir / req_md), allowed_root=workspace)
            created.append(_rel_posix(dest_md, workspace))
    elif kind == "genre":
        c.validate_preset_slug(slug, "slug")
        if slug == "_template":
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_SLUG", "Cannot scaffold '_template'.")
        c.validate_preset_slug(from_base, "from")
        src_f, _orig, _rslug = _resolve_genre_preset_file(workspace, from_base)
        if src_f is None:
            raise c.UNTWError(c.EXIT_IO, "BASE_PRESET_NOT_FOUND", f"Base genre preset {from_base!r} not found.")
        dest_f = c.assert_no_junction_escape(user_presets_root / "genres" / f"{slug}.md", user_presets_root)
        if dest_f.exists():
            raise c.UNTWError(c.EXIT_CONFLICT, "PRESET_ALREADY_EXISTS", f"User genre preset already exists at {dest_f}")
        c.atomic_write_bytes(dest_f, c.read_bytes_strict(src_f), allowed_root=workspace)
        created.append(_rel_posix(dest_f, workspace))
    else:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PRESET_KIND", f"Unknown preset kind: {kind!r}")

    return {"status": "OK", "scope": "user", "kind": kind, "slug": slug, "from": from_base, "created_files": created}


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
    """Read-only inventory of legacy project files prior to new-adoption commit-deltas."""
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


def cmd_prefs(args: Any, workspace: Path) -> dict[str, Any]:
    uc_dir = workspace / "user_config"

    if args.subcmd == "prefs-get":
        if not uc_dir.exists():
            prefs = vs.apply_legacy_defaults("USER_PREFERENCES", {"schema_version": 1})
            return {"status": "OK", "preferences": prefs}
        pfile = c.assert_no_junction_escape(uc_dir / "USER_PREFERENCES.json", workspace)
        if pfile.is_file():
            prefs = c.load_json_validated(pfile, "USER_PREFERENCES", apply_defaults=True)
        else:
            prefs = vs.apply_legacy_defaults("USER_PREFERENCES", {"schema_version": 1})
        return {"status": "OK", "preferences": prefs}

    uc_dir.mkdir(parents=True, exist_ok=True)
    pfile = c.assert_no_junction_escape(uc_dir / "USER_PREFERENCES.json", workspace)
    lock_p = c.assert_no_junction_escape(uc_dir / ".user_prefs.lock", workspace)
    with c._os_lock.acquire_stable_lock(lock_p, op="prefs_write"):
        if pfile.is_file():
            prefs = c.load_json_validated(pfile, "USER_PREFERENCES", apply_defaults=True)
        else:
            prefs = vs.apply_legacy_defaults("USER_PREFERENCES", {"schema_version": 1})
        if args.language is not None:
            prefs["language"] = args.language
        if args.session_habit is not None:
            prefs["session_habit"] = args.session_habit
        if getattr(args, "host_environment", None) is not None:
            prefs["host_environment"] = args.host_environment or None
        if getattr(args, "external_ai_assist", None) is not None:
            prefs["external_ai_assist"] = args.external_ai_assist == "on"
        if getattr(args, "external_ai_tools", None) is not None:
            prefs["external_ai_tools"] = [str(x).strip() for x in args.external_ai_tools if str(x).strip()]
        if getattr(args, "onboarding_env_captured", False):
            prefs["onboarding_env_captured"] = True
        tool_decisions_args = getattr(args, "tool_decision", None) or []
        if tool_decisions_args:
            from core.workflow.helpers import tool_obligations as _to  # noqa: PLC0415

            td_map = dict(prefs.get("tool_decisions") or {})
            now_iso = c.utc_now_iso()
            for spec in tool_decisions_args:
                try:
                    canonical, entry = _to.parse_tool_decision_spec(spec, updated_at=now_iso)
                except ValueError as exc:
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_TOOL_DECISION", str(exc)) from exc
                for stale_k in [k for k in list(td_map.keys()) if _to._try_normalize_tool_id(k) == canonical]:
                    td_map.pop(stale_k, None)
                td_map[canonical] = entry
            prefs["tool_decisions"] = td_map
        pref_scope = str(getattr(args, "scope", "workspace") or "workspace")
        pref_novel = getattr(args, "novel", None)
        if pref_scope == "novel":
            ws_only_set = [
                flag for flag, attr in (
                    ("--language", "language"),
                    ("--session-habit", "session_habit"),
                    ("--lang-prof", "lang_prof"),
                    ("--host-environment", "host_environment"),
                    ("--external-ai-assist", "external_ai_assist"),
                    ("--external-ai-tools", "external_ai_tools"),
                    ("--external-ai-preference", "external_ai_preference"),
                    ("--onboarding-env-captured", "onboarding_env_captured"),
                    ("--tool-decision", "tool_decision"),
                    ("--clear-tool-decision", "clear_tool_decision"),
                    ("--update-reminder", "update_reminder"),
                    ("--update-reminder-days", "update_reminder_days"),
                    ("--mark-update-checked", "mark_update_checked"),
                )
                if getattr(args, attr, None) not in (None, False, [])
            ]
            if ws_only_set:
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "SCOPE_FLAG_CONFLICT",
                    f"--scope novel cannot mutate workspace-level flags: {', '.join(ws_only_set)}",
                )
            if not pref_novel or not str(pref_novel).strip():
                raise c.UNTWError(c.EXIT_USAGE, "MISSING_NOVEL_FOR_SCOPE", "--scope novel requires --novel <novel_id>")
            pref_novel = str(pref_novel).strip()
            np_map = dict(prefs.get("novel_prefs") or {})
            np_entry = dict(np_map.get(pref_novel) or {})
            if getattr(args, "default_w3_lane", None) is not None:
                np_entry["default_w3_lane"] = args.default_w3_lane or None
            if getattr(args, "default_w3_adapter", None) is not None:
                np_entry["default_w3_adapter"] = args.default_w3_adapter or None
            if getattr(args, "default_independent_qa", None) is not None:
                np_entry["independent_qa"] = args.default_independent_qa == "on"
            if getattr(args, "no_ask_lane", None) is not None:
                np_entry["no_ask_lane"] = args.no_ask_lane == "on"
            if getattr(args, "no_ask_qa", None) is not None:
                np_entry["no_ask_qa"] = args.no_ask_qa == "on"
            np_map[pref_novel] = np_entry
            prefs["novel_prefs"] = np_map
        else:
            if getattr(args, "default_w3_lane", None) is not None:
                prefs["default_w3_lane"] = args.default_w3_lane or None
            if getattr(args, "default_w3_adapter", None) is not None:
                prefs["default_w3_adapter"] = args.default_w3_adapter or None
            if getattr(args, "default_independent_qa", None) is not None:
                prefs["default_independent_qa"] = args.default_independent_qa == "on"
            if getattr(args, "no_ask_lane", None) is not None:
                prefs["no_ask_lane"] = args.no_ask_lane == "on"
            if getattr(args, "no_ask_qa", None) is not None:
                prefs["no_ask_qa"] = args.no_ask_qa == "on"
        if getattr(args, "update_reminder", None) is not None:
            prefs["update_reminder_enabled"] = args.update_reminder == "on"
        if getattr(args, "update_reminder_days", None) is not None:
            prefs["update_reminder_interval_days"] = int(args.update_reminder_days)
        if getattr(args, "mark_update_checked", False):
            today_arg = getattr(args, "today", None)
            if today_arg:
                from datetime import date as _date
                _date.fromisoformat(today_arg)
                prefs["last_update_reminder_at"] = today_arg
            else:
                prefs["last_update_reminder_at"] = c.utc_now_iso()[:10]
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


def cmd_check_update_reminder(args: Any, workspace: Path) -> dict[str, Any]:
    """Offline, zero-network workspace-locked check for periodic /upgrade reminder."""
    today_arg = getattr(args, "today", None)
    if today_arg is not None:
        from datetime import date as _date
        try:
            _date.fromisoformat(today_arg)
        except ValueError as exc:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_DATE", f"--today must be YYYY-MM-DD, got {today_arg!r}") from exc
    info = c.check_offline_update_reminder(
        workspace,
        seed_only=bool(getattr(args, "seed_only", False)),
        today_iso=today_arg,
        mark_checked=bool(getattr(args, "mark_checked", False)),
    )
    return {"status": "OK", **info}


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
    dup_nums = sorted({n for n, cnt in Counter(ch_nums).items() if cnt > 1})
    unique_nums = sorted(set(ch_nums))

    delivery_state = "NEW"
    if args.known_sha:
        delivery_state = "DELIVER_ONLY" if args.known_sha.lower() == raw_sha else "RESUME"

    sample_indices: list[int] = []
    if unique_nums:
        sample_indices = sorted({unique_nums[0], unique_nums[len(unique_nums) // 2], unique_nums[-1]})

    src_lang_pr = str(getattr(args, "source_lang", None) or (profile.get("source_language") if isinstance(profile, dict) else None) or "zh")
    vol_stats_pr = _compute_source_volume_stats(spans, raw, source_lang=src_lang_pr)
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
# Subcommand: clean-source (2-Phase Core Hygiene Engine + Edition-Scoped Posted Set + Positional Guard)
# ---------------------------------------------------------------------------

def cmd_clean_source(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    eff = profile["effective_config"]
    hygiene = eff["hygiene_patterns"]
    edition_id = getattr(args, "edition", None) or profile["primary_edition_id"]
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
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NO_CHAPTERS_DETECTED", "No chapters matched chapter_heading_regex.")

    # Edition-scoped exact POSTED chapter protection (supports gapped histories & multi-edition!)
    cmap = c.load_chapter_map(nd)
    posted_map = c.posted_chapters_for_edition(cmap, edition_id)
    posted_set = set(posted_map.keys())
    skipped_posted_chapters: list[int] = []
    if posted_set:
        overlapping = [s.chapter_num for s in spans if s.chapter_num in posted_set]
        if overlapping:
            if args.allow_above_posted_only:
                skipped_posted_chapters = overlapping
                spans = [s for s in spans if s.chapter_num not in posted_set]
                if not spans:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "NO_CHAPTERS_ABOVE_POSTED",
                        f"All input chapters are already POSTED for edition {edition_id!r} ({sorted(posted_set)}); nothing eligible to clean.",
                    )
            elif args.apply:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "POSTED_CLEAN_GUARD",
                    f"Cannot re-clean POSTED chapters {overlapping} in edition {edition_id!r}; pass --allow-above-posted-only to skip posted chapters.",
                )

    source_sha256 = c.sha256_bytes(raw)
    noise_res = [re.compile(p) for p in hygiene.get("noise_line_patterns", [])]
    two_in_one_markers = tuple(hygiene.get("two_in_one_markers", ["二合一"]))

    line_chapter_freq: Counter[str] = Counter()
    if len(spans) >= 4:
        for sp in spans:
            sp_body = sp.normalized_text.splitlines()[1:]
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

    cleaned_chapters: list[str] = []
    removed_items: list[dict[str, Any]] = []
    preserved_2in1: list[int] = []
    retention_violations: list[dict[str, Any]] = []
    seen_chapter_shas: dict[str, int] = {}
    seen_bigrams: list[tuple[int, int, set[str]]] = []
    duplicate_chapters: list[tuple[int, int]] = []
    near_duplicate_chapters: list[tuple[int, int, float]] = []

    for sp in spans:
        lines = sp.normalized_text.splitlines()
        heading = lines[0]
        if any(mk in heading for mk in two_in_one_markers):
            preserved_2in1.append(sp.chapter_num)
        body_lines = lines[1:]
        nonempty_indices = [idx for idx, ln in enumerate(body_lines) if ln.strip()]
        boundary_set = set(nonempty_indices[:3]) | set(nonempty_indices[-5:])
        orig_body_chars = sum(len(ln.strip()) for ln in body_lines)
        kept_body: list[str] = []
        non_whitelist_removed_chars = 0
        for b_idx, ln in enumerate(body_lines):
            s = ln.strip()
            if not s:
                kept_body.append("")
                continue
            zone = "boundary" if b_idx in boundary_set else "interior"
            if c.is_hygiene_candidate_line(s, dialogue_openers, position_zone=zone) and any(nr.search(s) for nr in noise_res):
                removed_items.append(
                    {"chapter": sp.chapter_num, "line": sp.start_line + b_idx + 1, "reason": "noise_pattern", "zone": zone, "text": s}
                )
                continue
            if zone == "boundary" and s in watermark_lines and c.is_hygiene_candidate_line(s, dialogue_openers, position_zone=zone):
                removed_items.append(
                    {"chapter": sp.chapter_num, "line": sp.start_line + b_idx + 1, "reason": "watermark", "zone": zone, "text": s}
                )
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
        cleaned_chapters.append(f"{heading}\n{body_str}\n")

    if retention_violations:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "RETENTION_DROP_EXCEEDED",
            f"per_chapter_retention_check > 3% triggered on {len(retention_violations)} chapter(s); refusing blind clean.",
            {"violations": retention_violations},
        )

    out_text = "\n".join(cleaned_chapters)
    out_bytes = out_text.encode("utf-8")
    out_sha = c.sha256_bytes(out_bytes)
    plan_payload = {
        "novel_id": args.novel,
        "edition_id": edition_id,
        "source_sha256": source_sha256,
        "allow_above_posted_only": bool(args.allow_above_posted_only),
        "removed_items": removed_items,
        "output_sha256": out_sha,
    }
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
        "skipped_posted_chapters": skipped_posted_chapters,
        "removed_lines": len(removed_items),
        "removed_preview": removed_items[:preview_cap],
        "removed_preview_truncated": len(removed_items) > preview_cap,
        "preserved_two_in_one_chapters": preserved_2in1,
        "duplicate_chapters": duplicate_chapters,
        "near_duplicate_chapters": near_duplicate_chapters,
    }
    if args.apply:
        expected_plan_sha = str(getattr(args, "plan_sha", None) or "").strip().lower()
        if not expected_plan_sha:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "CLEAN_APPROVAL_REQUIRED",
                "clean-source --apply requires --plan-sha <64-hex> returned by --dry-run preview approval.",
                {"plan_sha256": plan_sha256, "source_sha256": source_sha256, "removed_lines": len(removed_items)},
            )
        if not vs.HEX64_RE.fullmatch(expected_plan_sha) or expected_plan_sha != plan_sha256:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "CLEAN_PLAN_SHA_MISMATCH",
                f"--plan-sha {expected_plan_sha!r} does not match current clean plan {plan_sha256!r}; re-run --dry-run and review removed_preview.",
                {"expected_plan_sha256": plan_sha256, "got_plan_sha256": expected_plan_sha},
            )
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
    mg = vs.apply_legacy_defaults("MASTER_GLOSSARY", mg_raw) if isinstance(mg_raw, dict) else mg_raw
    mg_errs = vs.validate_document("MASTER_GLOSSARY", mg)
    if mg_errs:
        raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"MASTER_GLOSSARY validation failed for {mg_path}: {mg_errs[0]}", {"errors": mg_errs})
    terms = mg.get("terms", [])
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
        json.dumps({"query": query_str, "category": cat_filter, "scope": scope_filter, "text_sha": text_sha}, sort_keys=True, ensure_ascii=False).encode("utf-8")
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
            t_scope = str(t.get("scope", "global")).strip().lower()
            if scope_filter == "global" and t_scope != "global":
                continue
            if scope_filter == "contextual" and t_scope == "global":
                continue
        candidates = [str(t.get("source", ""))] + [str(v) for v in t.get("source_variants", [])] + [str(t.get("target", ""))]
        hit = False
        if text_haystack is not None:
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
                    "source_variants": t.get("source_variants", []),
                    "target": t["target"],
                    "scope": t.get("scope", "global"),
                    "category": t["category"],
                    "gender": t.get("gender", "unknown"),
                    "target_lock": t.get("target_lock"),
                    "decision_status": t.get("decision_status"),
                    "authority_tier": t.get("authority_tier"),
                    "first_use": t.get("first_use"),
                    "senses": t.get("senses", []),
                    "negative_guards": t.get("negative_guards", []),
                    "witness": t.get("witness", ""),
                    "source_context_short": t.get("source_context_short", ""),
                    "remark": t.get("remark", ""),
                    "provenance": t.get("provenance", ""),
                    "deprecated_targets": t.get("deprecated_targets", []),
                    "version": t.get("version", 1),
                }
            )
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
            "light_mode_all": {"est_total_tokens": est_src_tokens * 2 + est_dst_tokens * 2},
            "light_mode_flagged_only": {"est_total_tokens": int((est_src_tokens + est_dst_tokens) * 0.4)},
            "lane_b_agent_direct": {"est_total_tokens": est_src_tokens * 2 + est_dst_tokens * 2},
        },
        "recommendation": "Use 20-30 chapter batches for metered API keys." if est_src_tokens > 40000 else "Single batch fits cleanly.",
    }


# ---------------------------------------------------------------------------
# Batch Lifecycle: start, resume, close, switch-w3-lane, check-source, pending-terms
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

        if profile["source_authority_state"] == "UNRESOLVED":
            allow_unres = bool(getattr(args, "allow_unresolved_source", False))
            unres_reason = str(getattr(args, "reason", None) or "").strip()
            if not (allow_unres and unres_reason):
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "BRIDGE_GUARD_BLOCKED",
                    "source_authority_state is UNRESOLVED; pass --allow-unresolved-source --reason \"...\".",
                )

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

        prefs_st_p = workspace / "user_config" / "USER_PREFERENCES.json"
        novel_pref_u: dict[str, Any] = {}
        if prefs_st_p.is_file():
            with contextlib.suppress(Exception):
                pd_u = vs.strict_json_loads(c.read_utf8_strict(prefs_st_p))
                if isinstance(pd_u, dict) and isinstance(pd_u.get("novel_prefs"), dict) and isinstance(pd_u["novel_prefs"].get(args.novel), dict):
                    novel_pref_u = pd_u["novel_prefs"][args.novel]
        w3_lane = args.w3_lane or novel_pref_u.get("default_w3_lane") or profile["w3_lane"]
        w3_adapter = args.w3_adapter or novel_pref_u.get("default_w3_adapter") or profile["w3_adapter"]
        if w3_lane == "agent_direct":
            w3_adapter = "agent_direct"
        elif w3_adapter == "agent_direct":
            w3_lane = "agent_direct"

        qa_mode = args.qa_mode or profile["qa_mode"]
        review_scope = args.review_scope or profile["review_scope"]
        if review_scope == "flagged_only" and qa_mode != "light_mode":
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_REVIEW_SCOPE", "review_scope='flagged_only' requires qa_mode='light_mode'.")
        req_indep_qa = str(getattr(args, "independent_qa", None) or "auto").strip().lower()
        if qa_mode == "light_mode":
            if req_indep_qa == "on":
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "LIGHT_MODE_INDEPENDENT_QA_CONFLICT",
                    "light_mode (all or flagged_only) enforces Independent QA OFF for both W4 and W6; use --qa-mode full_mode to enable Independent QA.",
                )
            independent_qa_enabled = False
        elif req_indep_qa == "off":
            independent_qa_enabled = False
        elif req_indep_qa == "on":
            independent_qa_enabled = True
        else:
            prefs_path = workspace / "user_config" / "USER_PREFERENCES.json"
            pref_indep: bool | None = None
            if prefs_path.is_file():
                try:
                    pdoc = vs.strict_json_loads(c.read_utf8_strict(prefs_path))
                    nprefs = pdoc.get("novel_prefs") if isinstance(pdoc, dict) else None
                    if isinstance(nprefs, dict) and isinstance(nprefs.get(args.novel), dict):
                        np_val = nprefs[args.novel].get("independent_qa")
                        if isinstance(np_val, bool):
                            pref_indep = np_val
                    if pref_indep is None and isinstance(pdoc, dict):
                        wp_val = pdoc.get("default_independent_qa")
                        if isinstance(wp_val, bool):
                            pref_indep = wp_val
                except Exception:
                    pref_indep = None
            independent_qa_enabled = True if pref_indep is None else pref_indep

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
            "w3_lane_generation": 1,
            "raw0_origin": None,
            "w3_translator_sessions": [],
            "qa_mode": qa_mode,
            "review_scope": review_scope,
            "independent_qa_enabled": independent_qa_enabled,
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
            (
                bd / "history" / "session_history.json",
                (json.dumps({"schema_version": 1, "sessions": [args.session]}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            ),
            (bd / "QA_LEDGER.jsonl", b""),
        ]
        upd_rem: dict[str, Any] = {"should_remind": False, "reason": "skipped"}
        with contextlib.suppress(Exception):
            upd_rem = c.check_offline_update_reminder(workspace)
        c.run_wal_transaction(nd, nd / "history", writes, op_name="batch_start", created_dirs=[bd])

    return {
        "status": "OK",
        "novel_id": args.novel,
        "batch_id": batch_id,
        "w3_lane": w3_lane,
        "w3_adapter": w3_adapter,
        "w3_lane_generation": 1,
        "qa_mode": qa_mode,
        "review_scope": review_scope,
        "update_reminder": upd_rem,
    }


def _plan_w3_stale_archive_wal(w3_dir: Path, arch_subdir: str) -> tuple[list[tuple[Path, bytes]], list[Path]]:
    """Stage copies of stale non-archived W3 files into _stale_gen_* for atomic WAL write + post-commit unlink."""
    if not w3_dir.is_dir():
        return [], []
    arch_dir = w3_dir / arch_subdir
    arch_writes: list[tuple[Path, bytes]] = []
    arch_deletes: list[Path] = []
    planned_dests: set[Path] = set()
    for src_p in sorted(w3_dir.iterdir()):
        if src_p.name.startswith("_stale_gen_") or src_p.name == "W3_MANIFEST.json":
            continue
        if not src_p.exists() and not os.path.islink(src_p):
            continue
        if c.is_reparse_or_symlink(src_p) or not src_p.is_file():
            continue
        dest_p = arch_dir / src_p.name
        idx_s = 1
        while dest_p.exists() or dest_p.resolve() in planned_dests:
            dest_p = arch_dir / f"{src_p.stem}_{idx_s}{src_p.suffix}"
            idx_s += 1
        planned_dests.add(dest_p.resolve())
        arch_writes.append((dest_p, c.read_bytes_strict(src_p)))
        arch_deletes.append(src_p)
    return arch_writes, arch_deletes


def cmd_switch_w3_lane(args: Any, workspace: Path) -> dict[str, Any]:
    """Switch W3 lane pre-RAW0 under .novel.lock, bumping w3_lane_generation; hard-locked once raw0_sha != None (F7)."""
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="switch_w3_lane"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        if bstate.get("raw0_sha") is not None:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "W3_LANE_LOCKED_AFTER_RAW0",
                f"Batch {args.batch!r} already bound RAW0.txt; lane switching is locked across BOTH lanes once raw0_sha exists.",
            )
        new_lane = args.lane
        if new_lane == "agent_direct":
            new_adapter = "agent_direct"
        else:
            new_adapter = args.adapter or (profile["w3_adapter"] if profile["w3_adapter"] != "agent_direct" else "tbl")
            if new_adapter == "agent_direct":
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_EXTERNAL_ADAPTER", "external_adapter lane cannot use adapter='agent_direct'.")

        w3_dir = bd / "staging" / "w3_chunks"
        old_gen = int(bstate.get("w3_lane_generation", 1))
        if bstate["w3_lane"] == new_lane and bstate["w3_adapter"] == new_adapter:
            # Complete any leftover unarchived chunk files before returning idempotent NOOP
            arch_writes_noop, arch_deletes_noop = _plan_w3_stale_archive_wal(w3_dir, f"_stale_gen_{old_gen}")
            if arch_writes_noop or arch_deletes_noop:
                c.run_wal_transaction(
                    nd,
                    bd / "history",
                    arch_writes_noop,
                    deletes=arch_deletes_noop,
                    op_name="switch_w3_lane_archive",
                )
            return {
                "status": "NOOP",
                "batch_id": args.batch,
                "w3_lane": new_lane,
                "w3_adapter": new_adapter,
                "w3_lane_generation": old_gen,
            }

        new_gen = old_gen + 1
        bstate["w3_lane"] = new_lane
        bstate["w3_adapter"] = new_adapter
        bstate["w3_lane_generation"] = new_gen
        bstate["w3_chunks"] = []
        bstate["w3_merged_raw0_sha"] = None
        if bstate.get("delivery_id") is not None or bstate.get("lifecycle_flags", {}).get("batch_effective"):
            bstate["delivery_id"] = None
            bstate["delivery_dir_relpath"] = None
            bstate["delivery_receipt_relpath"] = None
            bstate["style_projection_filename"] = None
            bstate["style_projection_sha"] = None
            bstate["lifecycle_flags"]["batch_effective"] = False
            bstate["stage"] = "W2"
            bstate["current_gate"] = "W2_PENDING"
        elif bstate.get("stage") in {"W3_DIRECT", "W3_EXTERNAL"}:
            bstate["stage"] = "W3_DIRECT" if new_lane == "agent_direct" else "W3_EXTERNAL"
        bstate["updated_at"] = c.utc_now_iso()

        writes = [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))]
        manifest_path = w3_dir / "W3_MANIFEST.json"
        if manifest_path.is_file():
            manifest = vs.strict_json_loads(c.read_utf8_strict(manifest_path))
            manifest["lane_generation"] = new_gen
            manifest["chunks"] = []
            manifest["updated_at"] = bstate["updated_at"]
            writes.append((manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))

        arch_writes, arch_deletes = _plan_w3_stale_archive_wal(w3_dir, f"_stale_gen_{old_gen}")
        writes.extend(arch_writes)
        c.run_wal_transaction(nd, bd / "history", writes, deletes=arch_deletes, op_name="switch_w3_lane")
    return {
        "status": "OK",
        "batch_id": args.batch,
        "w3_lane": new_lane,
        "w3_adapter": new_adapter,
        "w3_lane_generation": new_gen,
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

        cur_session = str(slot["session_id"])
        slot_gen = int(slot.get("slot_generation", 1))
        sess_hist_path = c.assert_no_junction_escape(bd / "history" / "session_history.json", bd / "history")
        prior_sessions: list[str] = []
        if sess_hist_path.exists() or os.path.islink(sess_hist_path):
            if c.is_reparse_or_symlink(sess_hist_path) or not sess_hist_path.is_file():
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", "session_history.json is not a regular file.")
            try:
                sh_doc = vs.strict_json_loads(c.read_utf8_strict(sess_hist_path))
            except Exception as exc:
                raise c.UNTWError(c.EXIT_CONFLICT, "SESSION_HISTORY_CORRUPT", f"Corrupt session_history.json: {exc}") from exc
            if not isinstance(sh_doc, dict) or not isinstance(sh_doc.get("sessions"), list):
                raise c.UNTWError(c.EXIT_CONFLICT, "SESSION_HISTORY_CORRUPT", "session_history.json must contain a 'sessions' list.")
            raw_sess = sh_doc["sessions"]
            if not all(isinstance(s, str) and s.strip() for s in raw_sess):
                raise c.UNTWError(c.EXIT_CONFLICT, "SESSION_HISTORY_CORRUPT", "session_history.json entries must be non-empty strings.")
            prior_sessions = [str(s) for s in raw_sess]
            if len(set(prior_sessions)) < slot_gen or not prior_sessions or prior_sessions[-1] != cur_session:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "SESSION_HISTORY_CORRUPT",
                    f"session_history.json inconsistent with slot_generation={slot_gen} / active session {cur_session!r} (got {len(set(prior_sessions))} unique entries).",
                )
        elif slot_gen > 1:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "SESSION_HISTORY_MISSING",
                f"Missing history/session_history.json on slot_generation={slot_gen}; cannot verify ABA session non-reuse.",
            )
        if cur_session not in prior_sessions:
            prior_sessions.append(cur_session)

        if cur_session != args.session:
            if args.from_session and cur_session == args.from_session:
                if args.session in prior_sessions:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "STALE_SESSION_REUSE",
                        f"Handover requires a fresh --session ID; {args.session!r} was already used in an earlier slot_generation.",
                    )
                slot["session_id"] = args.session
                slot["slot_generation"] = int(slot["slot_generation"]) + 1
                prior_sessions.append(args.session)
            elif args.ceo_force_session_takeover:
                tk_p = c.check_input_path(args.ceo_force_session_takeover, workspace, novel_id=args.novel, allowed_root=nd)
                rcpt = vs.strict_json_loads(c.read_utf8_strict(tk_p))
                if rcpt.get("approved") is not True or rcpt.get("batch_id") != args.batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TAKEOVER_RECEIPT_INVALID", "Invalid force takeover receipt.")
                if args.session in prior_sessions:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "STALE_SESSION_REUSE",
                        f"Takeover requires a fresh --session ID; {args.session!r} was already used in an earlier slot_generation.",
                    )
                slot["session_id"] = args.session
                slot["slot_generation"] = int(slot["slot_generation"]) + 1
                prior_sessions.append(args.session)
            else:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "SESSION_OWNERSHIP_MISMATCH",
                    f"Batch owned by {cur_session!r}; pass --from-session or takeover receipt.",
                )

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

        bstate["last_session_id"] = args.session
        bstate["updated_at"] = c.utc_now_iso()
        ab["updated_at"] = bstate["updated_at"]
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (nd / "ACTIVE_BATCHES.json", (json.dumps(ab, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (
                    sess_hist_path,
                    (json.dumps({"schema_version": 1, "sessions": prior_sessions}, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                ),
            ],
            op_name="batch_resume",
        )
        live_rules = _get_system_rules_version(workspace)
        remaining = [
            ch
            for ch in bstate["active_chapters"]
            if bstate["chapters"].get(str(ch), {}).get("state") not in {"verified", "hold"}
        ]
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


def _export_receipt_matches_live_bundle(
    er_p: Path,
    novel_id: str,
    batch_id: str,
    live_rdr_sha: str,
) -> bool:
    """Verify export_receipt.json structure, required format artifacts, and live on-disk SHA-256 parity."""
    hex64_re = re.compile(r"^[0-9a-f]{64}$")
    try:
        er = vs.strict_json_loads(c.read_utf8_strict(er_p))
    except Exception:
        return False
    if not isinstance(er, dict):
        return False
    if er.get("schema_version") != 1 or er.get("novel_id") != novel_id or er.get("batch_id") != batch_id:
        return False
    rdr_pin = er.get("reader_current_sha")
    if not isinstance(rdr_pin, str) or not hex64_re.fullmatch(rdr_pin) or rdr_pin != live_rdr_sha:
        return False
    pub_fmt = er.get("publish_format")
    if pub_fmt not in {"plain_txt", "markdown", "epub", "custom"}:
        return False
    pub_chs = er.get("publish_chapters")
    if not isinstance(pub_chs, list) or not pub_chs or any(isinstance(x, bool) or not isinstance(x, int) for x in pub_chs):
        return False
    zip_sha = er.get("zip_sha256")
    if zip_sha is not None and (not isinstance(zip_sha, str) or not hex64_re.fullmatch(zip_sha)):
        return False
    files = er.get("files")
    is_publish_only = bool(er.get("publish_only", False))
    if not isinstance(files, dict) or not files or (not is_publish_only and "FULL_Reader.txt" not in files):
        return False
    expected_pub = {"plain_txt": "PUBLISH.txt", "markdown": "PUBLISH.md", "epub": "PUBLISH.epub"}.get(pub_fmt)
    if expected_pub is not None:
        if expected_pub not in files:
            return False
    elif not any(isinstance(k, str) and not k.startswith("FULL_Reader.") for k in files):
        return False
    for fname, want_sha in files.items():
        if (
            not isinstance(fname, str)
            or not fname
            or "/" in fname
            or "\\" in fname
            or fname in {".", ".."}
            or not isinstance(want_sha, str)
            or not hex64_re.fullmatch(want_sha)
        ):
            return False
        try:
            fp = c.assert_no_junction_escape(er_p.parent / fname, er_p.parent)
            if c.is_reparse_or_symlink(fp) or not fp.is_file() or c.sha256_file(fp) != want_sha:
                return False
        except Exception:
            return False
    return True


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
                tk_c_p = c.check_input_path(args.ceo_force_session_takeover, workspace, novel_id=args.novel, allowed_root=nd)
                rcpt = vs.strict_json_loads(c.read_utf8_strict(tk_c_p))
                if rcpt.get("approved") is not True or rcpt.get("batch_id") != args.batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "TAKEOVER_RECEIPT_INVALID", "Invalid force takeover receipt.")
            else:
                raise c.UNTWError(c.EXIT_CONFLICT, "SESSION_OWNERSHIP_MISMATCH", f"Batch owned by {slot['session_id']!r}.")
        if not args.force_abandon:
            live_ver = c.get_live_authority_version(nd)
            rdr_p = bd / "Reader_CURRENT.txt"
            live_rdr_sha = c.sha256_file(rdr_p) if rdr_p.is_file() else None
            a51_valid = (
                bstate["lifecycle_flags"]["release_ready"] is True
                and int(bstate.get("authority_version", 0)) == live_ver
                and int(bstate.get("last_diffed_authority_version", 0)) == live_ver
                and (live_rdr_sha is not None and bstate.get("reader_current_sha") == live_rdr_sha)
            )
            if not a51_valid:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "A51_REQUIRED_BEFORE_CLOSE",
                    "Pass check-a51 on live Reader & authority before closing batch (or use --force-abandon).",
                )
            profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            post_w4_mode = str(profile.get("post_w4_mode", "full_w5_w6"))
            early_reason = str(getattr(args, "early_close_reason", None) or "").strip()
            if post_w4_mode == "full_w5_w6" and not early_reason:
                exp_root = bd / "exports"
                matching_export = False
                if exp_root.is_dir() and live_rdr_sha is not None:
                    cand_receipts = [exp_root / "export_receipt.json", *sorted(exp_root.glob("*/export_receipt.json"))]
                    for er_p in cand_receipts:
                        if c.is_reparse_or_symlink(er_p) or not er_p.is_file():
                            continue
                        if _export_receipt_matches_live_bundle(er_p, args.novel, args.batch, live_rdr_sha):
                            matching_export = True
                            break
                if not matching_export:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EXPORT_REQUIRED_BEFORE_CLOSE",
                        "post_w4_mode='full_w5_w6' requires valid w5-export receipt matching live Reader (or pass --early-close-reason).",
                    )
            if early_reason:
                bstate["early_close_reason"] = early_reason

        prev_stage = str(bstate.get("stage") or "")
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
        last_comm = bd / "history" / "Reader_LAST_COMMITTED.txt"
        if last_comm.is_file():
            last_comm.unlink()
    upd_rem: dict[str, Any] = {"should_remind": False, "reason": "skipped"}
    if not args.force_abandon and prev_stage in {"W4", "W5", "W6", "CLOSED"}:
        with contextlib.suppress(Exception):
            upd_rem = c.check_offline_update_reminder(workspace)
    w6_signals = _collect_w6_signals_summary(nd, bd)
    return {
        "status": "OK",
        "batch_id": args.batch,
        "closed_mode": "abandoned" if args.force_abandon else "closed",
        "w6_signals_summary": w6_signals,
        "update_reminder": upd_rem,
    }


def cmd_check_source(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    src_path = c.check_input_path(args.source, workspace, novel_id=args.novel, allow_external=True)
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
            dialogue_openers=c.get_dialogue_openers(profile),
            encoding=det_enc,
        )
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
        rr = bstate["reserved_range"]
        extra_chapters = sorted(ch for ch in by_num if ch < rr["start"] or ch > rr["end"])
        if extra_chapters:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "EXTRA_CHAPTERS_OUTSIDE_RANGE",
                (
                    f"Source contains {len(extra_chapters)} chapter(s) outside reserved_range "
                    f"{rr['start']}-{rr['end']}: {extra_chapters[:10]}"
                    f"{'...' if len(extra_chapters) > 10 else ''}. "
                    "Extract the exact batch range with `batch.py split-source` before check-source."
                ),
                {"extra_chapters": extra_chapters, "reserved_range": rr},
            )
        excluded: set[int] = set()
        if getattr(args, "exclude_chapters", None):
            ex_reason = str(getattr(args, "reason", None) or "").strip()
            if not ex_reason:
                raise c.UNTWError(c.EXIT_USAGE, "EXCLUDE_REASON_REQUIRED", "--exclude-chapters requires non-empty --reason.")
            excluded = set(c.parse_chapter_selection(args.exclude_chapters))
        verified_title_only_req: set[int] = set()
        if getattr(args, "title_only_evidence_receipt", None):
            to_p = c.check_input_path(args.title_only_evidence_receipt, workspace, novel_id=args.novel, allowed_root=nd)
            to_obj = vs.strict_json_loads(c.read_utf8_strict(to_p))
            if to_obj.get("approved") is not True or to_obj.get("batch_id") != args.batch:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "INVALID_TITLE_ONLY_RECEIPT",
                    "Title-only evidence receipt must have approved=true and matching batch_id.",
                )
            verified_title_only_req = {int(x) for x in to_obj.get("title_only_chapters", [])}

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
                if sp.body_nonempty_lines <= 5 and len(body_txt) <= 320 and _VIP_STUB_RE.search(body_txt):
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
        active_vip_stubs = [ch for ch in vip_stubs if ch not in excluded]
        if active_vip_stubs:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "VIP_OR_PAYWALL_STUB_DETECTED",
                f"VIP/paywall placeholder stub detected in chapter(s): {active_vip_stubs}",
                {"vip_stub_chapters": active_vip_stubs},
            )
        unverified_title_only = [ch for ch in title_only if ch not in excluded and ch not in verified_title_only_req]
        if unverified_title_only:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "TITLE_ONLY_GATE",
                f"Unresolved TITLE_ONLY chapters in active_chapters: {unverified_title_only}; pass --exclude-chapters <chapters> --reason \"...\" or --title-only-evidence-receipt (legacy --ceo-exclude-receipt still accepted).",
                {"title_only_chapters": unverified_title_only},
            )

        utf8_bytes = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        sc_sha = c.sha256_bytes(utf8_bytes)
        verified_title_only_active = sorted(ch for ch in title_only if ch in verified_title_only_req and ch not in excluded)
        bstate["active_chapters"] = active_chapters
        bstate["releasable_chapters"] = [ch for ch in active_chapters if ch not in set(bstate["chapters_hold"])]
        bstate["source_clean_sha"] = sc_sha
        bstate["verified_title_only_chapters"] = verified_title_only_active
        bstate["verified_title_only_source_sha"] = sc_sha if verified_title_only_active else None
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
    vol_stats_cs = _compute_source_volume_stats(spans, utf8_bytes, source_lang=str(profile.get("source_language") or "zh"))
    return {
        "status": "OK",
        "detected_encoding": det_enc,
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
    src_text = c.read_utf8_strict(sc_p)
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
    for m in re.finditer(r"(?:[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+){0,2}|[\uac00-\ud7af]{2,4}|[\u30a0-\u30ff]{2,8})", non_cjk_masked):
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


# ---------------------------------------------------------------------------
# Lane B W3_DIRECT: w3-plan (F1), w3-next, slice-window (F2/F3/F4)
# ---------------------------------------------------------------------------

def _split_mega_chapter_byte_ranges(span: c.ChapterSpan, max_chars: int) -> list[tuple[int, int, int]]:
    """Split a mega-chapter raw byte span into contiguous (start_byte, end_byte, char_count) slices at *** or paragraph bounds."""
    lines = span.raw_bytes.splitlines(keepends=True)
    # Build paragraph blocks (byte_start, byte_end, char_len, is_scene_break)
    blocks: list[tuple[int, int, int, bool]] = []
    cur_start = span.start_byte
    cur_bytes = bytearray()
    offset = span.start_byte
    for rl in lines:
        decoded = rl.decode("utf-8", errors="strict")
        if decoded.strip() == "":
            cur_bytes.extend(rl)
            offset += len(rl)
            if cur_bytes:
                txt = cur_bytes.decode("utf-8", errors="strict")
                blocks.append((cur_start, offset, len(txt), txt.strip() == "***"))
                cur_bytes.clear()
                cur_start = offset
        else:
            if cur_bytes and decoded.strip() == "***":
                txt = cur_bytes.decode("utf-8", errors="strict")
                blocks.append((cur_start, offset, len(txt), False))
                cur_bytes.clear()
                cur_start = offset
            cur_bytes.extend(rl)
            offset += len(rl)
            if decoded.strip() == "***":
                txt = cur_bytes.decode("utf-8", errors="strict")
                blocks.append((cur_start, offset, len(txt), True))
                cur_bytes.clear()
                cur_start = offset
    if cur_bytes:
        txt = cur_bytes.decode("utf-8", errors="strict")
        blocks.append((cur_start, offset, len(txt), txt.strip() == "***"))

    if not blocks:
        return [(span.start_byte, span.end_byte, len(span.normalized_text))]

    slices: list[tuple[int, int, int]] = []
    part_start = blocks[0][0]
    part_end = blocks[0][1]
    part_chars = blocks[0][2]
    last_scene_cut: tuple[int, int] | None = None

    for b_start, b_end, b_chars, is_scene in blocks[1:]:
        if part_chars + b_chars > max_chars and part_chars > 0:
            if last_scene_cut is not None and last_scene_cut[1] >= max_chars * 0.45:
                cut_end, cut_chars = last_scene_cut
                slices.append((part_start, cut_end, cut_chars))
                rem_chars = (part_chars - cut_chars) + b_chars
                part_start = cut_end
                part_end = b_end
                part_chars = rem_chars
                last_scene_cut = None
            else:
                slices.append((part_start, part_end, part_chars))
                part_start = b_start
                part_end = b_end
                part_chars = b_chars
                last_scene_cut = None
        else:
            part_end = b_end
            part_chars += b_chars
            if is_scene:
                last_scene_cut = (part_end, part_chars)
    slices.append((part_start, part_end, part_chars))
    return slices


def cmd_w3_plan(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    explicit_chunk_size = args.chunk_size
    with c.novel_commit_lock(nd, op="w3_plan"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        if bstate["w3_lane"] != "agent_direct":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "NOT_AGENT_DIRECT_LANE", f"Batch lane is {bstate['w3_lane']!r}, not 'agent_direct'.")
        c.require_verified_w2_delivery(bstate, args.batch)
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
        active_gen = int(bstate.get("w3_lane_generation", 1))
        src_density = float(profile.get("effective_config", {}).get("source_density_factor", 1.0))
        target_chars = int(args.target_chars) if getattr(args, "target_chars", None) else max(1500, int(round(12000 * src_density)))
        max_ch_chars = int(args.max_chapter_chars) if getattr(args, "max_chapter_chars", None) else max(2500, int(round(14000 * src_density)))

        sc_path = bd / "SOURCE_CLEAN.txt"
        src_spans: dict[int, c.ChapterSpan] = {}
        if sc_path.is_file():
            for sp in c.parse_chapters_from_bytes(
                c.read_bytes_strict(sc_path),
                profile["chapter_heading_regex"],
                false_heading_guards=profile.get("false_heading_guards", []),
                dialogue_openers=c.get_dialogue_openers(profile),
            ):
                src_spans[sp.chapter_num] = sp

        chunks: list[dict[str, Any]] = []
        seq_idx = 0
        pending_group: list[int] = []
        pending_chars = 0
        cap_count = max(1, min(10, int(explicit_chunk_size))) if explicit_chunk_size is not None else 10

        def _flush_group() -> None:
            nonlocal seq_idx, pending_group, pending_chars
            if not pending_group:
                return
            seq_idx += 1
            chunks.append(
                {
                    "chunk_id": f"chunk_{seq_idx:03d}",
                    "chapters": list(pending_group),
                    "attempt_id": 0,
                    "lane_generation": active_gen,
                    "status": "pending",
                    "output_sha256": None,
                    "newterms_sha256": None,
                    "claimed_at": None,
                    "source_char_count": pending_chars if pending_chars > 0 else None,
                }
            )
            pending_group = []
            pending_chars = 0

        for ch in active:
            sp = src_spans.get(ch)
            ch_chars = len(sp.normalized_text) if sp is not None else 0
            # Mega-chapter auto-splitting (F1)
            if sp is not None and ch_chars > max_ch_chars:
                _flush_group()
                seq_idx += 1
                parent_id = f"chunk_{seq_idx:03d}"
                sub_ranges = _split_mega_chapter_byte_ranges(sp, max_ch_chars)
                total_sub = len(sub_ranges)
                for s_i, (sb, eb, scnt) in enumerate(sub_ranges, start=1):
                    suffix = chr(ord("a") + s_i - 1) if s_i <= 26 else f"p{s_i}"
                    chunks.append(
                        {
                            "chunk_id": f"{parent_id}{suffix}",
                            "parent_chunk_id": parent_id,
                            "chapters": [ch],
                            "sub_chunk_index": s_i,
                            "sub_chunk_total": total_sub,
                            "split_byte_start": sb,
                            "split_byte_end": eb,
                            "source_char_count": scnt,
                            "attempt_id": 0,
                            "lane_generation": active_gen,
                            "status": "pending",
                            "output_sha256": None,
                            "newterms_sha256": None,
                            "claimed_at": None,
                        }
                    )
                continue

            # Fixed --chunk-size override OR soft density-calibrated volume budgeting
            if explicit_chunk_size is not None:
                if len(pending_group) >= cap_count:
                    _flush_group()
            elif pending_group and (pending_chars + ch_chars > target_chars or len(pending_group) >= cap_count):
                _flush_group()
            pending_group.append(ch)
            pending_chars += ch_chars

        _flush_group()

        wo_id = str(getattr(args, "work_order_id", None) or "").strip() or None
        if args.mode == "continuous_work_order":
            wo_id = wo_id or f"WO_{args.batch}_g{active_gen}"
        for ch_rec in chunks:
            ch_rec["execution_mode"] = args.mode
            if wo_id:
                ch_rec["work_order_id"] = wo_id
        bstate["w3_chunks"] = chunks
        bstate["stage"] = "W3_DIRECT"
        bstate["current_gate"] = "W3_PLANNED"
        bstate["updated_at"] = c.utc_now_iso()
        manifest = {
            "schema_version": 1,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "mode": args.mode,
            "work_order_id": wo_id,
            "lane_generation": active_gen,
            "target_chars": target_chars,
            "max_chapter_chars": max_ch_chars,
            "worker_role": "w3-chunk-translator",
            "single_integrator": True,
            "chunks": chunks,
            "updated_at": bstate["updated_at"],
        }
        w3_dir = bd / "staging" / "w3_chunks"
        w3_plan_writes = [
            (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            (w3_dir / "W3_MANIFEST.json", (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ]
        w3_plan_deletes: list[Path] = []
        if not existing_chunks:
            arch_w, arch_d = _plan_w3_stale_archive_wal(w3_dir, f"_stale_gen_pre_{active_gen}")
            w3_plan_writes.extend(arch_w)
            w3_plan_deletes.extend(arch_d)
        c.run_wal_transaction(
            nd,
            bd / "history",
            w3_plan_writes,
            deletes=w3_plan_deletes,
            op_name="w3_plan",
        )
    return {
        "status": "OK",
        "batch_id": args.batch,
        "mode": args.mode,
        "lane_generation": active_gen,
        "chunk_count": len(chunks),
        "chunks": chunks,
    }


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
        c.require_verified_w2_delivery(bstate, args.batch)
        chunks = bstate.get("w3_chunks", [])
        if not chunks:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "W3_NOT_PLANNED", "Run w3-plan before w3-next.")

        w3_dir = bd / "staging" / "w3_chunks"
        w3_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = w3_dir / "W3_MANIFEST.json"

        attach_only = bool(getattr(args, "attach_session", False))
        attach_wo_id = str(getattr(args, "work_order_id", None) or "").strip() or None
        if attach_only:
            if not session_ref:
                raise c.UNTWError(c.EXIT_USAGE, "MISSING_SESSION_REF", "--attach-session requires --session-ref.")
            if args.reclaim:
                raise c.UNTWError(c.EXIT_USAGE, "CONFLICTING_FLAGS", "--attach-session cannot be combined with --reclaim.")
            if not args.chunk and not attach_wo_id:
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "MISSING_ATTACH_SELECTOR",
                    "--attach-session requires --chunk or --work-order-id to avoid binding unrelated claimed chunks.",
                )
        if (args.chunk or attach_only) and session_ref and not args.reclaim:
            if args.chunk:
                target_chunks = [ch for ch in chunks if ch["chunk_id"] == args.chunk]
                if not target_chunks:
                    raise c.UNTWError(c.EXIT_IO, "CHUNK_NOT_FOUND", f"Chunk {args.chunk!r} not found in W3 plan.")
                if attach_wo_id and target_chunks[0].get("work_order_id") != attach_wo_id:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "WORK_ORDER_MISMATCH",
                        f"Chunk {args.chunk!r} does not belong to --work-order-id {attach_wo_id!r}.",
                    )
                if attach_only and target_chunks[0].get("status") != "claimed":
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "CHUNK_NOT_CLAIMED",
                        f"Chunk {args.chunk!r} status is {target_chunks[0].get('status')!r}; cannot attach session_ref.",
                    )
            else:
                target_chunks = [
                    ch for ch in chunks
                    if ch["status"] == "claimed" and (not attach_wo_id or ch.get("work_order_id") == attach_wo_id)
                ]
                if not target_chunks:
                    raise c.UNTWError(c.EXIT_CONFLICT, "NO_CLAIMED_CHUNKS_TO_ATTACH", "No claimed chunks available for --attach-session.")
            if target_chunks and all(ch["status"] == "claimed" for ch in target_chunks):
                # Pre-validate ALL target chunks before mutating any worker_session_ref
                for existing in target_chunks:
                    existing_ref = existing.get("worker_session_ref")
                    if req_attempt is None and (int(existing["attempt_id"]) > 1 or (existing_ref and existing_ref != session_ref)):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "ATTEMPT_ID_REQUIRED_TO_REPLACE_SESSION",
                            f"Chunk {existing['chunk_id']!r} is on attempt {existing['attempt_id']} (existing handle={existing_ref!r}); pass --attempt-id explicitly.",
                        )
                    if req_attempt is not None and int(req_attempt) != int(existing["attempt_id"]):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "STALE_ATTEMPT_REJECTED",
                            f"Chunk {existing['chunk_id']!r} active attempt is {existing['attempt_id']}; refusing to attach handle for stale attempt {req_attempt}.",
                        )
                for existing in target_chunks:
                    existing["worker_session_ref"] = session_ref
                sessions = list(bstate.get("w3_translator_sessions") or [])
                if session_ref not in sessions:
                    sessions.append(session_ref)
                    bstate["w3_translator_sessions"] = sessions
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
                first_ex = target_chunks[0]
                cid = first_ex["chunk_id"]
                aid = int(first_ex["attempt_id"])
                return {
                    "status": "OK",
                    "action": "attached_session_ref",
                    "chunk": first_ex,
                    "attached_chunk_ids": [ch["chunk_id"] for ch in target_chunks],
                    "expected_output_relpath": f"batches/{args.batch}/staging/w3_chunks/{cid}_{aid}.txt",
                    "expected_newterms_relpath": f"batches/{args.batch}/staging/w3_chunks/newterms_{cid}_{aid}.tsv",
                }

        req_mode = str(getattr(args, "mode", None) or "").strip() or None
        max_chunks = getattr(args, "max_chunks", None)
        wo_id = str(getattr(args, "work_order_id", None) or "").strip() or None
        if req_mode == "continuous_work_order" and not args.chunk and not args.reclaim:
            unval_claimed = [ch["chunk_id"] for ch in chunks if ch.get("status") == "claimed"]
            if unval_claimed:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "W3_PRIOR_CHUNK_NOT_VALIDATED",
                    f"Prior claimed chunk(s) must be validated before issuing a new continuous_work_order: {unval_claimed}",
                )
            limit = int(max_chunks) if max_chunks is not None else len(chunks)
            if limit < 1:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_MAX_CHUNKS", "--max-chunks must be >= 1.")
            wo_chunks: list[dict[str, Any]] = []
            for ch in chunks:
                if ch["status"] == "pending":
                    wo_chunks.append(ch)
                    if len(wo_chunks) >= limit:
                        break
                elif wo_chunks:
                    break
            if not wo_chunks:
                return {"status": "NOOP", "message": "No claimable chunks remaining.", "chunk": None, "chunks": []}
            now_wo = c.utc_now_iso()
            eff_wo_id = wo_id or f"WO_{args.batch}_{now_wo.replace('-', '').replace(':', '').split('.')[0]}"
            for ch in wo_chunks:
                ch["attempt_id"] = int(ch["attempt_id"]) + 1
                ch["status"] = "claimed"
                ch["claimed_at"] = now_wo
                ch["worker_session_ref"] = str(session_ref).strip() if session_ref else None
                ch["lane_generation"] = int(bstate.get("w3_lane_generation", 1))
                ch["execution_mode"] = "continuous_work_order"
                ch["work_order_id"] = eff_wo_id
            if session_ref:
                sessions = list(bstate.get("w3_translator_sessions") or [])
                if session_ref not in sessions:
                    sessions.append(session_ref)
                    bstate["w3_translator_sessions"] = sessions
            bstate["updated_at"] = now_wo
            manifest = vs.strict_json_loads(c.read_utf8_strict(manifest_path)) if manifest_path.is_file() else {"schema_version": 1}
            manifest["chunks"] = chunks
            manifest["updated_at"] = now_wo
            c.run_wal_transaction(
                nd,
                bd / "history",
                [
                    (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                    (manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                ],
                op_name="w3_next_continuous_work_order",
            )
            first_c = wo_chunks[0]
            return {
                "status": "OK",
                "mode": "continuous_work_order",
                "work_order_id": eff_wo_id,
                "chunk": first_c,
                "chunks": wo_chunks,
                "expected_output_relpath": f"batches/{args.batch}/staging/w3_chunks/{first_c['chunk_id']}_{first_c['attempt_id']}.txt",
                "expected_newterms_relpath": f"batches/{args.batch}/staging/w3_chunks/newterms_{first_c['chunk_id']}_{first_c['attempt_id']}.tsv",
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
                        f"Output {existing_out.name!r} already exists for {cur_cid!r} attempt {cur_aid}; run integrity.py validate-w3-chunk first or pass --force-reclaim.",
                        {"chunk_id": cur_cid, "attempt_id": cur_aid, "existing_output": str(existing_out)},
                    )
                existing_sref = selected.get("worker_session_ref")
                if existing_sref:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "CHUNK_HAS_RESUMABLE_SESSION",
                        f"Chunk {cur_cid!r} attempt {cur_aid} has recorded session handle {existing_sref!r}; resume first or pass --force-reclaim.",
                        {"chunk_id": cur_cid, "attempt_id": cur_aid, "worker_session_ref": existing_sref},
                    )

        selected["attempt_id"] = int(selected["attempt_id"]) + 1
        selected["status"] = "claimed"
        selected["claimed_at"] = c.utc_now_iso()
        selected["worker_session_ref"] = str(session_ref).strip() if session_ref else None
        selected["lane_generation"] = int(bstate.get("w3_lane_generation", 1))
        if session_ref:
            sessions = list(bstate.get("w3_translator_sessions") or [])
            if session_ref not in sessions:
                sessions.append(session_ref)
                bstate["w3_translator_sessions"] = sessions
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


def _find_cross_batch_prev_tail_with_status(
    nd: Path,
    current_batch_id: str,
    edition_id: str,
    first_ch: int,
    profile: dict[str, Any],
) -> tuple[str, str]:
    """Resolve prev_scene_v2 continuity tail across prior verified batches or adopted posted chapters (D08)."""
    openers = c.get_dialogue_openers(profile)
    num_re = c.get_target_number_regex(profile)
    tgt_re = c.get_target_heading_regex(profile)
    best_ch = -1
    best_tail = ""

    # 1. Check CHAPTER_MAP.csv posted rows for same edition < first_ch
    cmap_path = nd / "CHAPTER_MAP.csv"
    adopted_fallback_ch = -1
    if cmap_path.is_file():
        for row in c.load_chapter_map(nd):
            if row.get("edition_id") != edition_id or row.get("posted", "").lower() != "true":
                continue
            ch = int(row["canonical_chapter"])
            if ch >= first_ch:
                continue
            rel = str(row.get("posted_reader_relpath", "")).strip()
            if rel:
                rp = nd / rel
                if rp.is_file() and not c.is_reparse_or_symlink(rp) and ch > best_ch:
                    spans = {
                        s.chapter_num: s.normalized_text
                        for s in c.parse_chapters_from_bytes(
                            c.read_bytes_strict(rp), tgt_re, dialogue_openers=openers, target_number_regex=num_re
                        )
                    }
                    if ch in spans:
                        best_ch = ch
                        best_tail = spans[ch][-600:].strip()
            elif row.get("status") == "ADOPTED_EXTERNAL_POSTED" and ch > adopted_fallback_ch:
                adopted_fallback_ch = ch

    # 2. Check prior completed/ready (non-ABANDONED, non-HOLD, release_ready) batches for chapter < first_ch
    batches_dir = nd / "batches"
    if batches_dir.is_dir():
        for obd in sorted(batches_dir.iterdir()):
            if not obd.is_dir() or obd.name == current_batch_id or c.is_reparse_or_symlink(obd):
                continue
            obs_p = obd / "BATCH_STATE.json"
            ordr_p = obd / "Reader_CURRENT.txt"
            if not obs_p.is_file() or not ordr_p.is_file():
                continue
            try:
                obs = c.load_json_validated(obs_p, "BATCH_STATE")
            except Exception as exc:
                # Scope corrupt-JSON failure to potentially matching/preceding batches rather than unrelated editions
                raw_txt = ""
                try:
                    raw_txt = obs_p.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    raw_txt = ""
                em = re.search(r'"edition_id"\s*:\s*"([^"]+)"', raw_txt)
                if em and em.group(1) != edition_id:
                    continue
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_PREDECESSOR_STATE",
                    f"Corrupt candidate predecessor BATCH_STATE.json at {obd.name}: {exc}",
                ) from exc
            if obs.get("edition_id") != edition_id:
                continue
            if obs.get("current_gate") == "ABANDONED":
                continue
            if obs.get("lifecycle_flags", {}).get("release_ready") is not True:
                continue
            if not (obs.get("stage") in {"W5", "W6", "CLOSED"} or obs.get("lifecycle_flags", {}).get("release_ready")):
                continue
            spans = {
                s.chapter_num: s.normalized_text
                for s in c.parse_chapters_from_bytes(
                    c.read_bytes_strict(ordr_p), tgt_re, dialogue_openers=openers, target_number_regex=num_re
                )
            }
            hold_chs = {int(x) for x in obs.get("chapters_hold", [])}
            ch_states = obs.get("chapters", {})
            prior_chs = [
                ch
                for ch in spans
                if ch < first_ch
                and ch not in hold_chs
                and ch_states.get(str(ch), {}).get("state") in {"verified", "spot_checked"}
            ]
            if prior_chs:
                cand_ch = max(prior_chs)
                if cand_ch > best_ch:
                    best_ch = cand_ch
                    best_tail = spans[cand_ch][-600:].strip()

    if best_tail:
        return f"(from prior chapter {best_ch})\n{best_tail}", "FOUND"

    # 3. Adopted external fallback: read preceding chapter tail from SOURCE/CORRECTED or SOURCE/ORIGINAL
    if adopted_fallback_ch > 0:
        for sdir in (nd / "SOURCE" / "CORRECTED", nd / "SOURCE" / "ORIGINAL"):
            if not sdir.is_dir():
                continue
            for sf in sorted(sdir.glob("*.txt")):
                if c.is_reparse_or_symlink(sf):
                    continue
                try:
                    spans = {
                        s.chapter_num: s.normalized_text
                        for s in c.parse_chapters_from_bytes(
                            c.read_bytes_strict(sf),
                            profile["chapter_heading_regex"],
                            false_heading_guards=profile.get("false_heading_guards", []),
                            dialogue_openers=openers,
                        )
                    }
                except Exception:
                    continue
                if adopted_fallback_ch in spans:
                    return (
                        f"(adopted external chapter {adopted_fallback_ch} — source tail reference)\n{spans[adopted_fallback_ch][-500:].strip()}",
                        "ADOPTED_SOURCE_FALLBACK",
                    )
    return "", "NOT_FOUND"


def _find_cross_batch_prev_tail(
    nd: Path,
    current_batch_id: str,
    edition_id: str,
    first_ch: int,
    profile: dict[str, Any],
) -> str:
    tail, _status = _find_cross_batch_prev_tail_with_status(nd, current_batch_id, edition_id, first_ch, profile)
    return tail


def _clean_style_for_w3_prefix(style_text: str, bd: Path, profile: dict[str, Any], bstate: dict[str, Any] | None = None) -> str:
    """Strip internal [rule_id:...] tags and blend pinned W2 brief + target language guidance without 2x duplication (F4/D05/E05)."""
    canon_norm = style_text.replace("\r\n", "\n").replace("\r", "\n")
    canon_clean = "\n".join(RULE_TAG_STRIP_RE.sub("", ln).rstrip() for ln in canon_norm.splitlines()).strip()
    deliv_root = bd / "deliveries"
    brief_clean = ""
    has_pinned = isinstance(bstate, dict) and bool(bstate.get("delivery_dir_relpath")) and bool(bstate.get("style_projection_filename"))
    if has_pinned:
        c.assert_no_junction_escape(deliv_root, bd)
        pinned_raw = bd / str(bstate["delivery_dir_relpath"]) / str(bstate["style_projection_filename"])
        pinned_p = c.assert_no_junction_escape(pinned_raw, deliv_root)
        if not pinned_p.is_file():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_STYLE_DRIFT", f"Pinned style file missing: {pinned_p.name}")
        pinned_bytes = c.read_bytes_strict(pinned_p)
        exp_sha = bstate.get("style_projection_sha")
        if not isinstance(exp_sha, str) or not _HEX64_RE.match(exp_sha) or c.sha256_bytes(pinned_bytes) != exp_sha:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_STYLE_DRIFT", f"Pinned style file {pinned_p.name} SHA missing or drifted.")
        brief_norm = pinned_bytes.decode("utf-8", errors="strict").replace("\r\n", "\n").replace("\r", "\n")
        brief_clean = "\n".join(RULE_TAG_STRIP_RE.sub("", ln).rstrip() for ln in brief_norm.splitlines()).strip()
        if not brief_clean:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_STYLE_DRIFT", f"Pinned style file {pinned_p.name} is empty.")
    elif deliv_root.is_dir():
        c.assert_no_junction_escape(deliv_root, bd)
        lane = str((bstate or {}).get("w3_lane") or profile.get("w3_lane") or "agent_direct")
        order = ("W3_DIRECT_BRIEF.md", "STYLE.yaml", "TRANSLATOR_BRIEF.md") if lane == "agent_direct" else ("STYLE.yaml", "W3_DIRECT_BRIEF.md", "TRANSLATOR_BRIEF.md")
        for cand_name in order:
            found = sorted(deliv_root.glob(f"*/{cand_name}"))
            if found:
                safe_cand = c.assert_no_junction_escape(found[-1], deliv_root)
                cand_bytes = c.read_bytes_strict(safe_cand)
                rcpt_p = safe_cand.parent / "W2_DELIVERY_RECEIPT.json"
                if rcpt_p.is_file():
                    rcpt_safe = c.assert_no_junction_escape(rcpt_p, deliv_root)
                    try:
                        rcpt_doc = vs.strict_json_loads(c.read_utf8_strict(rcpt_safe))
                    except Exception as exc:
                        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_STYLE_DRIFT", f"Corrupt W2 delivery receipt: {exc}") from exc
                    if isinstance(rcpt_doc, dict) and rcpt_doc.get("style_projection_sha"):
                        if c.sha256_bytes(cand_bytes) != rcpt_doc["style_projection_sha"]:
                            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELIVERY_STYLE_DRIFT", f"Delivery style file {safe_cand.name} SHA drifted from receipt.")
                raw_b = cand_bytes.decode("utf-8", errors="strict").replace("\r\n", "\n").replace("\r", "\n")
                brief_clean = "\n".join(RULE_TAG_STRIP_RE.sub("", ln).rstrip() for ln in raw_b.splitlines()).strip()
                break
    parts: list[str] = []
    if canon_clean and (not brief_clean or canon_clean not in brief_clean):
        parts.append(canon_clean)
    if brief_clean:
        parts.append(brief_clean)
    lang_guidance = build_target_language_guidance(profile).replace("\r\n", "\n").replace("\r", "\n").strip()
    joined = "\n\n".join(parts)
    if lang_guidance and lang_guidance not in joined:
        parts.append(lang_guidance)
    return "\n\n".join(p for p in parts if p)


_RADAR_LINE_ANCHOR_RE = re.compile(r"^L(\d+)$")
_RADAR_PRIORITY_CRITICAL = frozenset({
    "MANUAL_ALIGN_REQUIRED",
    "chapter_boundary_anomaly",
    "cjk_leak",
    "broken_placeholder",
    "paragraph_mismatch",
    "number_mismatch",
    "duplicate_paragraph",
    "cjk_magnitude_yi_ty",
    "zh_ocr_artifact",
})
_RADAR_PRIORITY_WATCHLIST = frozenset({"watchlist_hit"})
_RADAR_VERBOSE_DETAIL_KEYS = frozenset({
    "context_sentences",
    "source_context_sentences",
    "reader_context_sentences",
    "line_text",
})


def _truncate_snippet(val: Any, max_len: int = 100) -> str | None:
    text = ""
    if isinstance(val, str):
        text = val
    elif isinstance(val, list):
        items = [str(x).strip() for x in val if isinstance(x, str) and str(x).strip()]
        if len(items) == 3:
            text = items[1]
        elif items:
            text = " ".join(items)
    norm = " ".join(text.split())
    if not norm:
        return None
    if len(norm) <= max_len:
        return norm
    return norm[: max_len - 3].rstrip() + "..."


def _radar_kind_priority(kind: str) -> int:
    if kind in _RADAR_PRIORITY_CRITICAL:
        return 0
    if kind in _RADAR_PRIORITY_WATCHLIST:
        return 2
    return 1


def _build_radar_window_index(
    *,
    radar_bytes: bytes,
    radar_relpath: str,
    radar_sha: str,
    novel_id: str,
    batch_id: str,
    chapters: list[int],
    reader_chapter_line_map: dict[int, tuple[int, int, int]],
    source_chapter_line_map: dict[int, tuple[int, int, int]],
    live_reader_sha: str,
    live_source_sha: str,
    reader_slice_lines: list[str],
    source_slice_lines: list[str],
    radar_provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build schema-resilient, lossless-provenance radar_window_index.json for w4-semantic."""
    prov_reader_sha_verified = False
    prov_source_sha_verified = False
    if radar_provenance is not None:
        p_novel = radar_provenance.get("novel_id")
        p_batch = radar_provenance.get("batch_id")
        if p_novel is not None and p_novel != novel_id:
            raise c.UNTWError(c.EXIT_CONFLICT, "STALE_RADAR_INPUT", f"Radar provenance novel_id {p_novel!r} != {novel_id!r}")
        if p_batch is not None and p_batch != batch_id:
            raise c.UNTWError(c.EXIT_CONFLICT, "STALE_RADAR_INPUT", f"Radar provenance batch_id {p_batch!r} != {batch_id!r}")
        if radar_provenance.get("radar_sha256") != radar_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_RADAR_INPUT",
                "Radar provenance radar_sha256 does not match radar JSONL bytes; re-run radar.py scan.",
            )
        if radar_provenance.get("reader_sha256") != live_reader_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_RADAR_INPUT",
                "Radar provenance reader_sha256 does not match live Reader_CURRENT.txt; re-run radar.py scan.",
            )
        if radar_provenance.get("source_sha256") != live_source_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_RADAR_INPUT",
                "Radar provenance source_sha256 does not match live SOURCE_CLEAN.txt; re-run radar.py scan.",
            )
        prov_reader_sha_verified = True
        prov_source_sha_verified = True

    try:
        raw_txt = radar_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise c.UNTWError(c.EXIT_IO, "INVALID_RADAR_JSONL", f"Radar file is not valid UTF-8 ({radar_relpath}): {exc}") from exc

    ch_set = set(chapters)
    counts_by_kind: Counter[str] = Counter()
    watchlist_notes: dict[str, dict[str, Any]] = {}
    hits: list[dict[str, Any]] = []
    unverified_anchor_count = 0

    for ln_no, ln in enumerate(raw_txt.splitlines(), start=1):
        if not ln.strip():
            continue
        try:
            row = vs.strict_json_loads(ln)
        except Exception as exc:
            raise c.UNTWError(c.EXIT_IO, "INVALID_RADAR_JSONL", f"Corrupt JSONL at {radar_relpath}:{ln_no}: {exc}") from exc
        if not isinstance(row, dict):
            raise c.UNTWError(c.EXIT_IO, "INVALID_RADAR_JSONL", f"Non-object JSONL row at {radar_relpath}:{ln_no}")
        row_reader_sha_verified = prov_reader_sha_verified
        row_source_sha_verified = prov_source_sha_verified
        row_rsha = row.get("reader_sha256")
        if row_rsha is not None:
            if not isinstance(row_rsha, str) or row_rsha != live_reader_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "STALE_RADAR_INPUT",
                    f"Radar row at {radar_relpath}:{ln_no} reader_sha256 conflicts with live Reader_CURRENT.txt.",
                )
            row_reader_sha_verified = True
        row_ssha = row.get("source_sha256")
        if row_ssha is not None:
            if not isinstance(row_ssha, str) or row_ssha != live_source_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "STALE_RADAR_INPUT",
                    f"Radar row at {radar_relpath}:{ln_no} source_sha256 conflicts with live SOURCE_CLEAN.txt.",
                )
            row_source_sha_verified = True
        ch_id = row.get("chapter_id")
        if not vs.is_strict_int(ch_id) or int(ch_id) not in ch_set:
            continue
        ch_int = int(ch_id)
        kind = str(row.get("kind") or "unknown").strip() or "unknown"
        counts_by_kind[kind] += 1
        coord_mode = row.get("coord_mode")
        anchor = row.get("anchor")
        detail_in = row.get("detail") if isinstance(row.get("detail"), dict) else {}
        detail_file = str(detail_in.get("file") or "").strip()
        is_source_side = detail_file == "SOURCE_CLEAN.txt"
        is_other_file = bool(detail_file) and detail_file not in {"Reader_CURRENT.txt", "SOURCE_CLEAN.txt"}

        reader_slice_line: int | None = None
        source_slice_line: int | None = None
        anchor_unverified = False
        if coord_mode == "absolute_line" and isinstance(anchor, str) and not is_other_file:
            m = _RADAR_LINE_ANCHOR_RE.match(anchor.strip())
            if m:
                abs_ln = int(m.group(1))
                line_map = source_chapter_line_map if is_source_side else reader_chapter_line_map
                slice_lines = source_slice_lines if is_source_side else reader_slice_lines
                side_sha_verified = row_source_sha_verified if is_source_side else row_reader_sha_verified
                if ch_int in line_map:
                    s_abs, e_abs, s_slice = line_map[ch_int]
                    if not (s_abs <= abs_ln <= e_abs):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "STALE_RADAR_INPUT",
                            f"Radar anchor {anchor} for chapter {ch_int} is outside live bounds L{s_abs}..L{e_abs}; re-run radar.py scan.",
                        )
                    cand_line = s_slice + (abs_ln - s_abs)
                    if not (1 <= cand_line <= len(slice_lines)):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "STALE_RADAR_INPUT",
                            f"Radar anchor {anchor} maps outside live slice lines for chapter {ch_int}; re-run radar.py scan.",
                        )
                    actual_norm = " ".join(slice_lines[cand_line - 1].split())
                    lt_raw = detail_in.get("line_text")
                    if isinstance(lt_raw, str) and lt_raw.strip():
                        if " ".join(lt_raw.split()) != actual_norm:
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "STALE_RADAR_INPUT",
                                f"Radar anchor {anchor} line_text no longer matches live slice line {cand_line} in chapter {ch_int}; re-run radar.py scan.",
                            )
                        verified_line = cand_line
                    elif side_sha_verified:
                        verified_line = cand_line
                    elif abs_ln > s_abs:
                        ctx_raw = row.get("context_sentences")
                        ctx_list: list[str] = []
                        if isinstance(ctx_raw, list):
                            ctx_list.extend(str(s) for s in ctx_raw if isinstance(s, str) and s.strip())
                        elif isinstance(ctx_raw, str) and ctx_raw.strip():
                            ctx_list.append(ctx_raw)
                        side_ctx = detail_in.get("source_context_sentences" if is_source_side else "reader_context_sentences")
                        if isinstance(side_ctx, list):
                            ctx_list.extend(str(s) for s in side_ctx if isinstance(s, str) and s.strip())
                        elif isinstance(side_ctx, str) and side_ctx.strip():
                            ctx_list.append(side_ctx)
                        norm_ctx = [" ".join(s.split()) for s in ctx_list if s.strip()]
                        if norm_ctx and (not actual_norm or not any((ns in actual_norm or actual_norm in ns) for ns in norm_ctx)):
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "STALE_RADAR_INPUT",
                                f"Radar anchor {anchor} context no longer matches live slice line {cand_line} in chapter {ch_int}; re-run radar.py scan.",
                            )
                        # F01: without side SHA provenance or exact detail.line_text,
                        # neighboring context_sentences cannot certify exact target locus.
                        verified_line = None
                        anchor_unverified = True
                        unverified_anchor_count += 1
                    else:
                        verified_line = cand_line
                    if verified_line is not None:
                        if is_source_side:
                            source_slice_line = verified_line
                        else:
                            reader_slice_line = verified_line

        if not is_source_side:
            reader_snippet = (
                _truncate_snippet(detail_in.get("line_text"))
                or _truncate_snippet(detail_in.get("reader_context_sentences"))
                or _truncate_snippet(row.get("context_sentences"))
            )
            source_snippet = _truncate_snippet(detail_in.get("source_context_sentences"))
        else:
            reader_snippet = _truncate_snippet(detail_in.get("reader_context_sentences"))
            source_snippet = (
                _truncate_snippet(detail_in.get("source_context_sentences"))
                or _truncate_snippet(detail_in.get("line_text"))
                or _truncate_snippet(row.get("context_sentences"))
            )

        detail_out: dict[str, Any] = {
            k: v for k, v in detail_in.items() if k not in _RADAR_VERBOSE_DETAIL_KEYS
        }

        if kind == "watchlist_hit":
            term_key = str(detail_in.get("term_cn") or detail_in.get("term_source") or "").strip()
            if term_key:
                if term_key not in watchlist_notes:
                    note_entry: dict[str, Any] = {}
                    for nk in ("branch", "expected_target", "ordinary_senses_note", "negative_keep", "guard", "exception_note"):
                        if nk in detail_in and detail_in[nk] is not None:
                            note_entry[nk] = detail_in[nk]
                    watchlist_notes[term_key] = note_entry
                ref_note = watchlist_notes[term_key]
                for dedup_k in ("branch", "expected_target", "ordinary_senses_note"):
                    if dedup_k in detail_out and dedup_k in ref_note and detail_out[dedup_k] == ref_note[dedup_k]:
                        detail_out.pop(dedup_k, None)

        hit: dict[str, Any] = {
            "candidate_id": row.get("candidate_id"),
            "kind": kind,
            "chapter_id": ch_int,
            "coord_mode": coord_mode,
            "anchor": anchor,
            "reader_slice_line": reader_slice_line,
            "semantic_verdict": row.get("semantic_verdict"),
            "detail": detail_out,
        }
        if anchor_unverified:
            hit["anchor_unverified"] = True
        if source_slice_line is not None:
            hit["source_slice_line"] = source_slice_line
        if reader_snippet is not None:
            hit["reader_snippet"] = reader_snippet
        if source_snippet is not None:
            hit["source_snippet"] = source_snippet
        hits.append(hit)

    hits.sort(key=lambda h: (_radar_kind_priority(str(h["kind"])), int(h["chapter_id"]), str(h.get("candidate_id") or "")))
    return {
        "schema_version": 1,
        "semantic_evidence_notice": "INDEX_ONLY_NOT_SEMANTIC_SUBSTITUTE",
        "provenance_mode": "sha_and_line_content_verified" if (prov_reader_sha_verified and prov_source_sha_verified) else "line_content_verified_legacy_radar",
        "novel_id": novel_id,
        "batch_id": batch_id,
        "radar_source_relpath": radar_relpath,
        "radar_source_sha256": radar_sha,
        "live_reader_sha256": live_reader_sha,
        "live_source_sha256": live_source_sha,
        "unverified_anchor_count": unverified_anchor_count,
        "window_chapters": list(chapters),
        "total_hits": len(hits),
        "counts_by_kind": dict(sorted(counts_by_kind.items())),
        "watchlist_notes": dict(sorted(watchlist_notes.items())),
        "hits": hits,
    }


def cmd_slice_window(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    provisional_arg = getattr(args, "provisional", None)
    wave_hints_arg = getattr(args, "wave_hints", None)
    radar_arg = getattr(args, "radar", None)
    if args.mode == "w4-blind-reader" and (provisional_arg or wave_hints_arg or radar_arg):
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "BLIND_CONTEXT_CONTAMINATED",
            "Passing --provisional, --wave-hints, or --radar to w4-blind-reader is strictly forbidden (blind context isolation).",
        )
    if provisional_arg and args.mode != "w2-source":
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_FLAG_FOR_MODE", "--provisional is only valid with --mode w2-source.")
    if wave_hints_arg and args.mode != "w4-semantic":
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_FLAG_FOR_MODE", "--wave-hints is only valid with --mode w4-semantic.")
    if radar_arg and args.mode != "w4-semantic":
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_FLAG_FOR_MODE", "--radar is only valid with --mode w4-semantic.")
    out_dir = c.check_input_path(args.out_dir, workspace, novel_id=args.novel, allowed_root=bd / "staging")
    if out_dir.exists() and (c.is_reparse_or_symlink(out_dir) or not out_dir.is_dir()):
        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"slice-window out-dir is invalid or symlink/junction: {out_dir}")

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    openers = c.get_dialogue_openers(profile)
    num_re = c.get_target_number_regex(profile)

    def _assert_not_blind_dir(target_dir: Path) -> None:
        _assert_dir_not_blind_or_corrupt_manifest(target_dir, bd / "staging", f"slice-window({args.mode})")

    def _load_mg_single_read() -> tuple[dict[str, Any], str]:
        mg_path_local = nd / "MASTER_GLOSSARY.json"
        mg_bytes_local = c.read_bytes_strict(mg_path_local)
        mg_sha_local = c.sha256_bytes(mg_bytes_local)
        mg_local = vs.strict_json_loads(mg_bytes_local.decode("utf-8", errors="strict"))
        mg_errs_local = vs.validate_document("MASTER_GLOSSARY", mg_local)
        if mg_errs_local:
            raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"{mg_path_local.name}: {mg_errs_local[0]}")
        return mg_local, mg_sha_local

    if args.mode == "w4-blind-reader":
        chapters = c.parse_chapter_selection(args.chapters)
        with c.novel_commit_lock(nd, op="slice_window"):
            bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            active_set = set(bstate.get("active_chapters", []))
            outside = [ch for ch in chapters if ch not in active_set]
            if outside:
                raise c.UNTWError(c.EXIT_CONFLICT, "CHAPTERS_OUTSIDE_ACTIVE", f"Requested chapters not in active_chapters: {outside}")
            if out_dir.exists():
                existing_entries = list(out_dir.iterdir())
                if existing_entries:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "BLIND_DIR_NOT_EMPTY",
                        f"w4-blind-reader requires a fresh/empty staging directory to prevent SOURCE/RAW0 contamination: {out_dir.name}",
                        {"existing_files": sorted(p.name for p in existing_entries)},
                    )
            rdr_path = bd / "Reader_CURRENT.txt"
            if not rdr_path.is_file():
                raise c.UNTWError(c.EXIT_IO, "MISSING_REQUIRED_FILE", "Reader_CURRENT.txt not found for w4-blind-reader.")
            rdr_bytes = c.read_bytes_strict(rdr_path)
            rdr_span_objs = {
                s.chapter_num: s
                for s in c.parse_chapters_from_bytes(
                    rdr_bytes,
                    c.get_target_heading_regex(profile),
                    dialogue_openers=openers,
                    target_number_regex=num_re,
                )
            }
            missing_rdr = [ch for ch in chapters if ch not in rdr_span_objs]
            if missing_rdr:
                raise c.UNTWError(c.EXIT_IO, "MISSING_CHAPTERS_IN_FILE", f"Chapters {missing_rdr} missing from Reader_CURRENT.txt")
            blind_line_ranges: list[dict[str, Any]] = []
            for ch in chapters:
                sp_obj = rdr_span_objs[ch]
                ln_cnt = max(1, len(sp_obj.normalized_text.splitlines()))
                blind_line_ranges.append(
                    {
                        "chapter_id": ch,
                        "start_line": sp_obj.start_line,
                        "end_line": sp_obj.start_line + ln_cnt - 1,
                    }
                )
            out_dir.mkdir(parents=True, exist_ok=True)
            body = "\n\n".join(rdr_span_objs[ch].normalized_text.strip() for ch in chapters) + "\n"
            p = out_dir / "reader_blind_slice.txt"
            emitted_blind = {p.name: c.atomic_write_bytes(p, body.encode("utf-8"), allowed_root=nd)}
            blind_manifest: dict[str, Any] = {
                "schema_version": 1,
                "mode": "w4-blind-reader",
                "chapters": chapters,
                "chapter_line_ranges": blind_line_ranges,
                "authority_version": bstate["authority_version"],
                "files": emitted_blind,
            }
            c.atomic_write_json(out_dir / "slice_manifest.json", blind_manifest, allowed_root=nd)
            actual_names = {ent.name for ent in out_dir.iterdir()}
            expected_blind = {"reader_blind_slice.txt", "slice_manifest.json"}
            if actual_names != expected_blind:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "BLIND_DIR_CONTAMINATED",
                    f"w4-blind-reader output directory contains unexpected files: {sorted(actual_names - expected_blind)}",
                )
        return {"status": "OK", **blind_manifest}

    bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    mg, mg_sha = _load_mg_single_read()
    live_auth_ver = c.get_live_authority_version(nd)
    style_text = c.read_utf8_strict(nd / "CANON_STYLE.md")
    sc_bytes = c.read_bytes_strict(bd / "SOURCE_CLEAN.txt")
    src_span_objs = {
        s.chapter_num: s
        for s in c.parse_chapters_from_bytes(
            sc_bytes,
            profile["chapter_heading_regex"],
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=openers,
        )
    }
    src_spans = {ch: sp.normalized_text for ch, sp in src_span_objs.items()}

    active_gen = int(bstate.get("w3_lane_generation", 1))
    chunk_obj: dict[str, Any] | None = None
    chunk_gen: int | None = None
    if args.chunk:
        chunk_obj = next((x for x in bstate.get("w3_chunks", []) if x["chunk_id"] == args.chunk), None)
        if not chunk_obj:
            raise c.UNTWError(c.EXIT_USAGE, "CHUNK_NOT_FOUND", f"Unknown chunk_id: {args.chunk!r}")
        chunk_gen = int(chunk_obj.get("lane_generation", active_gen))
        if chunk_gen != active_gen:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_LANE_GENERATION",
                f"Chunk {args.chunk!r} belongs to lane generation {chunk_gen}, active generation is {active_gen}.",
            )
        chapters = list(chunk_obj["chapters"])
        attempt_id = int(chunk_obj["attempt_id"])
    else:
        chapters = c.parse_chapter_selection(args.chapters)
        attempt_id = 0

    emitted: dict[str, str] = {}
    input_pack_sha: str | None = None
    prev_tail_status = "SAME_BATCH"
    chapter_line_ranges: list[dict[str, Any]] = []
    for ch in chapters:
        sp_obj = src_span_objs.get(ch)
        if sp_obj is not None:
            ln_cnt = max(1, len(sp_obj.normalized_text.splitlines()))
            chapter_line_ranges.append(
                {
                    "chapter_id": ch,
                    "start_line": sp_obj.start_line,
                    "end_line": sp_obj.start_line + ln_cnt - 1,
                }
            )
    if args.mode == "w3-direct":
        batch_source_text = sc_bytes.decode("utf-8", errors="strict")
        cast_block = always_inject_cast_gender_block(mg.get("terms", []), limit=80, source_text=batch_source_text)
        clean_style = _clean_style_for_w3_prefix(style_text, bd, profile, bstate=bstate)

        # Current chunk text (supports exact byte slice for mega-chapter sub-chunks!)
        if (
            chunk_obj is not None
            and isinstance(chunk_obj.get("split_byte_start"), int)
            and isinstance(chunk_obj.get("split_byte_end"), int)
        ):
            sb = int(chunk_obj["split_byte_start"])
            eb = int(chunk_obj["split_byte_end"])
            curr_text = sc_bytes[sb:eb].decode("utf-8", errors="strict").strip()
        else:
            curr_text = "\n\n".join(src_spans.get(ch, "").strip() for ch in chapters if ch in src_spans)

        # F3: next_head from next sub-chunk OR next chapter in sorted active_chapters (handles excluded gaps!)
        next_head = ""
        all_chunks = bstate.get("w3_chunks", [])
        if chunk_obj is not None and chunk_obj.get("sub_chunk_index") is not None:
            cur_sub = int(chunk_obj["sub_chunk_index"])
            tot_sub = int(chunk_obj.get("sub_chunk_total") or cur_sub)
            if cur_sub < tot_sub:
                nxt_sub = next(
                    (
                        x
                        for x in all_chunks
                        if x.get("parent_chunk_id") == chunk_obj.get("parent_chunk_id")
                        and x.get("sub_chunk_index") == cur_sub + 1
                    ),
                    None,
                )
                if nxt_sub and isinstance(nxt_sub.get("split_byte_start"), int) and isinstance(nxt_sub.get("split_byte_end"), int):
                    next_head = sc_bytes[nxt_sub["split_byte_start"] : nxt_sub["split_byte_end"]].decode("utf-8", errors="strict")[:400].strip()
        if not next_head:
            sorted_active = sorted(int(x) for x in bstate.get("active_chapters", []))
            after_chs = [ch for ch in sorted_active if ch > max(chapters)]
            if after_chs:
                next_head = src_spans.get(after_chs[0], "")[:400].strip()

        # F2: prev_scene_v2 tail & relevant-filtered provisional_newterms (O(1) canonical SHA-256 digest pin; seam continuity preserved)
        prev_tail = ""
        w3_dir = bd / "staging" / "w3_chunks"
        all_provisional_items: list[dict[str, str]] = []
        seen_prov_sources: set[str] = set()
        prev_validated_sources: set[str] = set()
        provisional_digest_entries: list[list[Any]] = []
        provisional_pinned_up_to: str | None = None
        if chunk_obj is not None:
            cur_idx_in_list = next((i for i, x in enumerate(all_chunks) if x["chunk_id"] == chunk_obj["chunk_id"]), -1)
            for prev_chunk in all_chunks[: max(0, cur_idx_in_list)]:
                if prev_chunk["status"] != "validated":
                    continue
                if int(prev_chunk.get("lane_generation", active_gen)) != active_gen:
                    continue
                prev_validated_sources = set()
                pfile_raw = w3_dir / f"{prev_chunk['chunk_id']}_{prev_chunk['attempt_id']}.txt"
                expected_out_sha = prev_chunk.get("output_sha256")
                if isinstance(expected_out_sha, str) and expected_out_sha:
                    pfile = c.assert_no_junction_escape(pfile_raw, w3_dir)
                    if not pfile.is_file():
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "CHUNK_OUTPUT_SHA_DRIFT",
                            f"Validated chunk output missing for {prev_chunk['chunk_id']}: {pfile.name}",
                        )
                    pbytes = c.read_bytes_strict(pfile)
                    if c.sha256_bytes(pbytes) != expected_out_sha:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "CHUNK_OUTPUT_SHA_DRIFT",
                            f"Post-validation SHA drift on chunk output for {prev_chunk['chunk_id']}: {pfile.name}",
                        )
                    prev_tail = pbytes.decode("utf-8", errors="strict")[-600:].strip()
                elif pfile_raw.exists() or c.is_reparse_or_symlink(pfile_raw):
                    pfile = c.assert_no_junction_escape(pfile_raw, w3_dir)
                    if pfile.is_file():
                        prev_tail = c.read_utf8_strict(pfile)[-600:].strip()

                nt_raw = w3_dir / f"newterms_{prev_chunk['chunk_id']}_{prev_chunk['attempt_id']}.tsv"
                expected_nt_sha = prev_chunk.get("newterms_sha256")
                nt_present = nt_raw.exists() or c.is_reparse_or_symlink(nt_raw)
                if expected_nt_sha is None:
                    if nt_present:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "NEWTERMS_SHA_DRIFT",
                            f"Unvalidated newterms file appeared for validated chunk {prev_chunk['chunk_id']}: {nt_raw.name}",
                        )
                    provisional_digest_entries.append([str(prev_chunk["chunk_id"]), active_gen, None])
                    provisional_pinned_up_to = str(prev_chunk["chunk_id"])
                else:
                    nt_f = c.assert_no_junction_escape(nt_raw, w3_dir)
                    if not nt_f.is_file():
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "NEWTERMS_SHA_DRIFT",
                            f"Validated newterms file missing for {prev_chunk['chunk_id']}: {nt_f.name}",
                        )
                    nt_bytes = c.read_bytes_strict(nt_f)
                    actual_nt_sha = c.sha256_bytes(nt_bytes)
                    if actual_nt_sha != expected_nt_sha:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "NEWTERMS_SHA_DRIFT",
                            f"Post-validation SHA drift on newterms for {prev_chunk['chunk_id']}: {nt_f.name}",
                        )
                    provisional_digest_entries.append([str(prev_chunk["chunk_id"]), active_gen, expected_nt_sha])
                    provisional_pinned_up_to = str(prev_chunk["chunk_id"])
                    for ln in nt_bytes.decode("utf-8", errors="strict").splitlines():
                        cols = ln.split("\t")
                        if len(cols) == 3 and cols[0].strip().lower() != "source":
                            s_col = cols[0].strip()
                            t_col = cols[1].strip()
                            cat_col = cols[2].strip()
                            if not s_col:
                                continue
                            prev_validated_sources.add(s_col)
                            if s_col not in seen_prov_sources:
                                seen_prov_sources.add(s_col)
                                all_provisional_items.append({"source": s_col, "target": t_col, "category": cat_col})
        provisional_newterms_digest_sha256 = c.sha256_bytes(
            json.dumps(provisional_digest_entries, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        provisional_newterms_pinned_count = len(provisional_digest_entries)
        prov_match_haystack = curr_text + "\n" + next_head
        filtered_provisional_items = [
            it for it in all_provisional_items
            if (it["source"] in prov_match_haystack) or (it["source"] in prev_validated_sources)
        ]
        provisional_terms: list[str] = [
            f"- {it['source']} => {it['target']} [{it['category']}, provisional]"
            for it in filtered_provisional_items
        ]
        if not prev_tail:
            prev_tail, prev_tail_status = _find_cross_batch_prev_tail_with_status(
                nd, args.batch, bstate["edition_id"], min(chapters), profile
            )

        # Window glossary (longest-match sorted + full fields) + w4_watchlist + fail-closed NEGATIVE_KEEP guards
        win_terms = active_projected_terms(
            mg.get("terms", []),
            source_text=(curr_text + next_head),
            include_branch_c=False,
        )
        def _term_max_len(term_obj: dict[str, Any]) -> int:
            cands = [str(term_obj.get("source", ""))] + [str(v) for v in term_obj.get("source_variants", [])]
            return max((len(x) for x in cands if x), default=0)

        win_terms.sort(key=lambda t: (-_term_max_len(t), str(t["canonical_id"]), str(t["source"])))
        gloss_lines: list[str] = []
        for t in win_terms:
            meta_bits = [f"{t['category']}", f"gender={t.get('gender', 'unknown')}"]
            if t.get("target_lock") == "ceo_lock":
                meta_bits.append("lock=ceo_lock")
            if t.get("source_variants"):
                meta_bits.append(f"aliases={','.join(str(v) for v in t['source_variants'])}")
            sense_bits = [
                f"{s.get('meaning', '')} ({s.get('usage_type', '')})"
                for s in (t.get("senses") or [])
                if isinstance(s, dict) and s.get("meaning")
            ]
            if sense_bits:
                meta_bits.append(f"senses={'; '.join(sense_bits)}")
            if t.get("negative_guards"):
                meta_bits.append(f"guards={','.join(str(g) for g in t['negative_guards'])}")
            gloss_lines.append(f"- {t['source']} => {t['target']} [{', '.join(meta_bits)}]")
        for w_item in bstate.get("w4_watchlist", []):
            ts = str(w_item.get("term_source", ""))
            if ts and ts in curr_text:
                exp_t = w_item.get("expected_target", "")
                sense_n = w_item.get("ordinary_senses_note", "")
                br = w_item.get("branch", "B")
                gloss_lines.append(f"- [WATCHLIST:{br}] {ts} => {exp_t} ({sense_n})")
        gloss_lines.extend(sorted(set(provisional_terms)))

        nk_lines: list[str] = []
        nk_path = nd / "NEGATIVE_KEEP.jsonl"
        if nk_path.is_file():
            ch_set = set(chapters)
            for ln_no, ln in enumerate(c.read_utf8_strict(nk_path).splitlines(), start=1):
                if not ln.strip():
                    continue
                try:
                    nko = vs.strict_json_loads(ln)
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_IO, "INVALID_NEGATIVE_KEEP", f"Corrupt NEGATIVE_KEEP.jsonl line {ln_no}: {exc}") from exc
                nk_errs = vs.validate_document("NEGATIVE_KEEP", nko)
                if nk_errs:
                    raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"NEGATIVE_KEEP.jsonl:{ln_no}: {nk_errs[0]}")
                if nko.get("chapter_id") is None or nko.get("chapter_id") in ch_set:
                    ch_tag = "global" if nko.get("chapter_id") is None else f"ch.{nko['chapter_id']}"
                    nk_lines.append(
                        f"- KEEP [{nko['keep_id']}] ({ch_tag}, {nko['scope']}, {nko['coord_mode']}:{nko['anchor_ref']}): "
                        f"{nko['source_exact']} [{nko['verdict_tag']}] ({nko['reason']})"
                    )

        sub_note = ""
        if chunk_obj is not None and chunk_obj.get("sub_chunk_index") is not None:
            si = int(chunk_obj["sub_chunk_index"])
            st = int(chunk_obj.get("sub_chunk_total") or si)
            if si == 1:
                sub_note = f"\nMEGA-CHAPTER SUB-CHUNK {si}/{st}: Include the translated chapter heading at the top.\n"
            else:
                sub_note = f"\nMEGA-CHAPTER SUB-CHUNK {si}/{st}: CONTINUATION ONLY — DO NOT repeat the chapter heading.\n"

        line_range_str = ", ".join(f"ch.{r['chapter_id']}:L{r['start_line']}-{r['end_line']}" for r in chapter_line_ranges)
        cid_label = args.chunk or f"C{min(chapters)}_{max(chapters)}"
        cast_clean = cast_block.replace("\r\n", "\n").replace("\r", "\n").strip()
        has_cast_heading, _ = _extract_embedded_cast_section(clean_style)
        cast_tail = f"\n\n{cast_clean}\n" if (cast_clean and not has_cast_heading) else "\n"
        static_prefix_body = (
            "<!-- LAYER 1: STATIC PREFIX (KV-CACHE PINNED) -->\n"
            "# W3 DIRECT SHIFT-LEFT RULES\n"
            "1. Accuracy > Terminology > Naturalness > Voice > Pragmatic > Cultural.\n"
            "2. Honor Cast Gender Block & Pair-Wise Pronoun Matrix.\n"
            "3. Preserve Protected Choices, modality hedges, markers, and 1:1 chapter/paragraph structure.\n\n"
            f"{clean_style}{cast_tail}"
        )
        shared_global_path: Path | None = None
        shared_global_bytes: bytes | None = None
        if getattr(args, "shared_global", False):
            shared_global_bytes = static_prefix_body.encode("utf-8")
            sg_sha = c.sha256_bytes(shared_global_bytes)
            shared_global_path = out_dir / f"global_static_prefix_{sg_sha[:12]}.md"
            if shared_global_path.is_file() and c.sha256_file(shared_global_path) != sg_sha:
                raise c.UNTWError(c.EXIT_CONFLICT, "SHARED_PREFIX_SHA_COLLISION", f"Existing {shared_global_path.name} does not match expected SHA {sg_sha}.")
            emitted[shared_global_path.name] = sg_sha
            layer1_str = (
                "<!-- LAYER 1: SHARED STATIC PREFIX REFERENCE (G08 --shared-global) -->\n"
                f"Read shared static prefix: `{shared_global_path.name}` (sha256: `{sg_sha}`)\n\n"
            )
        else:
            layer1_str = static_prefix_body + "\n"
        bundle_text = (
            layer1_str
            + "<!-- LAYER 2: WINDOW GLOSSARY & GUARDS -->\n"
            + ("\n".join(gloss_lines) if gloss_lines else "(none)")
            + (("\n\n### NEGATIVE_KEEP GUARDS\n" + "\n".join(nk_lines)) if nk_lines else "")
            + f"\n\n<!-- LAYER 3: PREV_SCENE_V2 TAIL ({prev_tail_status}) -->\n"
            + (prev_tail or "(start of batch)")
            + "\n\n<!-- LAYER 4: NEXT_SOURCE_HEAD (READ-ONLY LOOKAHEAD) -->\n"
            + (next_head or "(end of batch)")
            + f"\n\n<!-- LAYER 5: TRANSLATE_THIS ({line_range_str}) -->\n"
            + sub_note
            + "<TRANSLATE_THIS>\n"
            + curr_text
            + "\n</TRANSLATE_THIS>\n\n"
            + "<!-- LAYER 6: OUTPUT CONTRACT -->\n"
            + f"Write translation ONLY to: batches/{args.batch}/staging/w3_chunks/{cid_label}_{attempt_id}.txt\n"
            + f"Write new terms ONLY to: batches/{args.batch}/staging/w3_chunks/newterms_{cid_label}_{attempt_id}.tsv\n"
            + "FORBIDDEN: Do NOT edit RAW0.txt or MASTER_GLOSSARY.json.\n"
        )
        bpath = out_dir / f"bundle_{cid_label}_a{attempt_id}.md"
        bundle_bytes = bundle_text.encode("utf-8")
        input_pack_sha = c.sha256_bytes(bundle_bytes)
        emitted[bpath.name] = input_pack_sha
        manifest_out: dict[str, Any] = {
            "schema_version": 1,
            "mode": args.mode,
            "chapters": chapters,
            "chapter_line_ranges": chapter_line_ranges,
            "prev_tail_status": prev_tail_status,
            "authority_version": bstate["authority_version"],
            "provisional_newterms_count": len(filtered_provisional_items),
            "provisional_newterms_total": len(all_provisional_items),
            "provisional_newterms_digest_sha256": provisional_newterms_digest_sha256,
            "provisional_newterms_pinned_up_to": provisional_pinned_up_to,
            "provisional_newterms_pinned_count": provisional_newterms_pinned_count,
            "files": dict(emitted),
            "input_pack_sha256": input_pack_sha,
        }

        if chunk_obj is not None:
            with c.novel_commit_lock(nd, op="slice_window_bind_pack_sha"):
                _assert_not_blind_dir(out_dir)
                bstate_live = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
                live_gen = int(bstate_live.get("w3_lane_generation", 1))
                live_ch = next((x for x in bstate_live.get("w3_chunks", []) if x["chunk_id"] == args.chunk), None)
                if (
                    live_ch is None
                    or live_gen != chunk_gen
                    or int(live_ch.get("lane_generation", live_gen)) != chunk_gen
                    or int(live_ch.get("attempt_id", 0)) != attempt_id
                ):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "STALE_CHUNK_SLICE_CONFLICT",
                        f"Chunk {args.chunk!r} changed generation/attempt ({chunk_gen}/{attempt_id} -> {live_gen}/{live_ch.get('attempt_id') if live_ch else None}).",
                    )
                live_ch["input_pack_sha256"] = input_pack_sha
                bstate_live["updated_at"] = c.utc_now_iso()
                manifest_out["authority_version"] = bstate_live["authority_version"]
                slice_writes = [
                    (bpath, bundle_bytes),
                    (bd / "BATCH_STATE.json", (json.dumps(bstate_live, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                    (out_dir / "slice_manifest.json", (json.dumps(manifest_out, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                ]
                if shared_global_path is not None and shared_global_bytes is not None:
                    slice_writes.append((shared_global_path, shared_global_bytes))
                c.run_wal_transaction(nd, bd / "history", slice_writes, op_name="slice_window_bind_pack_sha")
            return {"status": "OK", **manifest_out}
        with c.novel_commit_lock(nd, op="slice_window"):
            _assert_not_blind_dir(out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            if shared_global_path is not None and shared_global_bytes is not None:
                c.atomic_write_bytes(shared_global_path, shared_global_bytes, allowed_root=nd)
            c.atomic_write_bytes(bpath, bundle_bytes, allowed_root=nd)
            manifest_nc: dict[str, Any] = {
                "schema_version": 1,
                "mode": args.mode,
                "chapters": chapters,
                "chapter_line_ranges": chapter_line_ranges,
                "prev_tail_status": prev_tail_status,
                "authority_version": bstate["authority_version"],
                "provisional_newterms_count": len(filtered_provisional_items),
                "provisional_newterms_total": len(all_provisional_items),
                "provisional_newterms_digest_sha256": provisional_newterms_digest_sha256,
                "provisional_newterms_pinned_up_to": provisional_pinned_up_to,
                "provisional_newterms_pinned_count": provisional_newterms_pinned_count,
                "files": emitted,
            }
            if input_pack_sha:
                manifest_nc["input_pack_sha256"] = input_pack_sha
            c.atomic_write_json(out_dir / "slice_manifest.json", manifest_nc, allowed_root=nd)
        return {"status": "OK", **manifest_nc}
    extra_manifest: dict[str, Any] = {}
    if args.mode == "w2-source":
        with c.novel_commit_lock(nd, op="slice_window"):
            _assert_not_blind_dir(out_dir)
            bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            mg, mg_sha = _load_mg_single_read()
            live_auth_ver = c.get_live_authority_version(nd)
            sc_bytes = c.read_bytes_strict(bd / "SOURCE_CLEAN.txt")
            src_span_objs = {
                s.chapter_num: s
                for s in c.parse_chapters_from_bytes(
                    sc_bytes,
                    profile["chapter_heading_regex"],
                    false_heading_guards=profile.get("false_heading_guards", []),
                    dialogue_openers=openers,
                )
            }
            src_spans = {ch: sp.normalized_text for ch, sp in src_span_objs.items()}
            missing_src = [ch for ch in chapters if ch not in src_spans]
            if missing_src:
                raise c.UNTWError(c.EXIT_IO, "MISSING_CHAPTERS_IN_FILE", f"Chapters {missing_src} missing from SOURCE_CLEAN.txt")
            slice_inputs_w2: list[Path] = [bd / "SOURCE_CLEAN.txt", nd / "MASTER_GLOSSARY.json"]
            validated_prov: tuple[str, list[dict[str, Any]]] | None = None
            if provisional_arg:
                prov_p = c.check_input_path(provisional_arg, workspace, novel_id=args.novel, allowed_root=bd / "staging")
                if not prov_p.is_file():
                    raise c.UNTWError(c.EXIT_IO, "MISSING_PROVISIONAL_FILE", f"Provisional handoff file not found: {prov_p.name}")
                slice_inputs_w2.append(prov_p)
                prov_bytes = c.read_bytes_strict(prov_p)
                prov_sha = c.sha256_bytes(prov_bytes)
                try:
                    prov_doc = vs.strict_json_loads(prov_bytes.decode("utf-8", errors="strict"))
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_IO, "INVALID_PROVISIONAL_JSON", f"Invalid provisional JSON {prov_p.name}: {exc}") from exc
                if not isinstance(prov_doc, dict):
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_PROVISIONAL_FORMAT",
                        "Provisional handoff file must be a JSON object carrying novel_id, batch_id, authority_sha256, and terms[].",
                    )
                if (
                    prov_doc.get("stage") == "w4"
                    or prov_doc.get("status") == "PROVISIONAL_NON_BLIND_HINTS_NOT_VERDICT"
                    or prov_doc.get("wave_hints_handoff") is not None
                ):
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_PROVISIONAL_FORMAT",
                        "Received W4 wave-hints artifact where W2 --provisional handoff was expected.",
                    )
                if "provisional_handoff" in prov_doc:
                    if not isinstance(prov_doc["provisional_handoff"], dict):
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "INVALID_PROVISIONAL_FORMAT",
                            "Malformed 'provisional_handoff' envelope: expected a JSON object.",
                        )
                    handoff_obj = prov_doc["provisional_handoff"]
                else:
                    handoff_obj = prov_doc
                if handoff_obj.get("status") == "PROVISIONAL_NON_BLIND_HINTS_NOT_VERDICT":
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_PROVISIONAL_FORMAT",
                        "Received W4 wave-hints artifact where W2 --provisional handoff was expected.",
                    )
                p_novel = handoff_obj.get("novel_id") if handoff_obj.get("novel_id") is not None else prov_doc.get("novel_id")
                p_batch = handoff_obj.get("batch_id") if handoff_obj.get("batch_id") is not None else prov_doc.get("batch_id")
                p_asha = handoff_obj.get("authority_sha256") if handoff_obj.get("authority_sha256") is not None else prov_doc.get("authority_sha256")
                if not isinstance(p_novel, str) or p_novel != args.novel:
                    raise c.UNTWError(c.EXIT_CONFLICT, "PROVISIONAL_SCOPE_MISMATCH", f"Provisional novel_id {p_novel!r} != {args.novel!r}")
                if not isinstance(p_batch, str) or p_batch != args.batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "PROVISIONAL_SCOPE_MISMATCH", f"Provisional batch_id {p_batch!r} != {args.batch!r}")
                if not isinstance(p_asha, str) or p_asha != mg_sha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "PROVISIONAL_AUTHORITY_STALE",
                        f"Provisional authority_sha256 {str(p_asha)[:12]!r} != live {mg_sha[:12]!r}",
                    )
                if handoff_obj is not prov_doc:
                    if prov_doc.get("novel_id") is not None and prov_doc.get("novel_id") != args.novel:
                        raise c.UNTWError(c.EXIT_CONFLICT, "PROVISIONAL_SCOPE_MISMATCH", "Provisional outer envelope novel_id mismatch.")
                    if prov_doc.get("batch_id") is not None and prov_doc.get("batch_id") != args.batch:
                        raise c.UNTWError(c.EXIT_CONFLICT, "PROVISIONAL_SCOPE_MISMATCH", "Provisional outer envelope batch_id mismatch.")
                    if prov_doc.get("authority_sha256") is not None and prov_doc.get("authority_sha256") != mg_sha:
                        raise c.UNTWError(c.EXIT_CONFLICT, "PROVISIONAL_AUTHORITY_STALE", "Provisional outer envelope authority_sha256 mismatch.")
                clean_prov_terms = _validate_provisional_terms(handoff_obj.get("terms"))
                validated_prov = (prov_sha, clean_prov_terms)

            sg_p_planned = (bd / "staging") / f"W2_SHARED_GLOBAL_TERMS_{mg_sha[:12]}.json"
            planned_w2_targets: list[Path] = [
                out_dir / "source_slice.txt",
                out_dir / "MASTER_GLOSSARY_slice.json",
                out_dir / "PROVISIONAL_WAVE_TERMS_slice.json",
                out_dir / "slice_manifest.json",
            ]
            if getattr(args, "shared_global", False):
                planned_w2_targets.append(sg_p_planned)
            _assert_no_path_alias(planned_w2_targets, slice_inputs_w2)

            out_dir.mkdir(parents=True, exist_ok=True)
            src_body = "\n\n".join(src_spans[ch].strip() for ch in chapters) + "\n"
            p = out_dir / "source_slice.txt"
            emitted[p.name] = c.atomic_write_bytes(p, src_body.encode("utf-8"), allowed_root=nd)

            all_terms = [t for t in mg.get("terms", []) if isinstance(t, dict)]
            global_terms = [t for t in all_terms if t.get("scope") == "global"]
            matched_terms = [
                t for t in all_terms
                if (t.get("source") and t["source"] in src_body)
                or any(v in src_body for v in t.get("source_variants", []))
            ]
            extra_manifest["glossary_metrics"] = {
                "authority_sha256": mg_sha,
                "total_terms": len(all_terms),
                "global_terms": len(global_terms),
                "matched_terms": len(matched_terms),
                "global_ratio": round(len(global_terms) / len(all_terms), 4) if all_terms else 0.0,
                "compact_projection": True,
            }
            if getattr(args, "shared_global", False):
                sg_p = sg_p_planned
                sg_doc = {
                    "schema_version": mg.get("schema_version", 1),
                    "novel_id": args.novel,
                    "authority_sha256": mg_sha,
                    "updated_at": mg.get("updated_at"),
                    "compact_projection": True,
                    "terms": [_compact_master_term(t) for t in global_terms],
                }
                sg_sha = c.atomic_write_bytes(sg_p, _dump_one_record_per_line_json_bytes(sg_doc), allowed_root=nd)
                extra_manifest["shared_global_relpath"] = sg_p.relative_to(bd).as_posix()
                extra_manifest["shared_global_sha256"] = sg_sha
                extra_manifest["global_term_count"] = len(global_terms)
                sliced_terms = [_compact_master_term(t) for t in matched_terms if t.get("scope") != "global"]
            else:
                sliced_terms = [
                    _compact_master_term(t) for t in all_terms
                    if t.get("scope") == "global"
                    or (t.get("source") and t["source"] in src_body)
                    or any(v in src_body for v in t.get("source_variants", []))
                ]
            mg_slice = {
                "schema_version": mg.get("schema_version", 1),
                "novel_id": args.novel,
                "authority_sha256": mg_sha,
                "updated_at": mg.get("updated_at"),
                "compact_projection": True,
                "terms": sliced_terms,
            }
            mg_sl_p = out_dir / "MASTER_GLOSSARY_slice.json"
            emitted[mg_sl_p.name] = c.atomic_write_bytes(mg_sl_p, _dump_compact_json_bytes(mg_slice), allowed_root=nd)

            if validated_prov is not None:
                prov_sha, raw_prov_terms = validated_prov
                matched_prov: list[dict[str, Any]] = []
                for item in raw_prov_terms:
                    keys_to_check = []
                    for k in ("term_source", "term_cn", "source"):
                        sv = item.get(k)
                        if isinstance(sv, str) and sv.strip():
                            keys_to_check.append(sv.strip())
                    for v in item.get("variants", []):
                        keys_to_check.append(v)
                    if any(k in src_body for k in keys_to_check):
                        matched_prov.append(item)
                prov_slice_doc = {
                    "schema_version": 1,
                    "status": "PROVISIONAL_READ_ONLY_NOT_CEO_LOCK",
                    "novel_id": args.novel,
                    "batch_id": args.batch,
                    "authority_sha256": mg_sha,
                    "source_handoff_sha256": prov_sha,
                    "matched_count": len(matched_prov),
                    "total_input_count": len(raw_prov_terms),
                    "terms": matched_prov,
                }
                prov_out_p = out_dir / "PROVISIONAL_WAVE_TERMS_slice.json"
                emitted[prov_out_p.name] = c.atomic_write_bytes(prov_out_p, _dump_compact_json_bytes(prov_slice_doc), allowed_root=nd)
                extra_manifest["provisional_handoff"] = {
                    "source_handoff_sha256": prov_sha,
                    "matched_count": len(matched_prov),
                    "total_input_count": len(raw_prov_terms),
                    "status": "PROVISIONAL_READ_ONLY_NOT_CEO_LOCK",
                }
            else:
                stale_prov = out_dir / "PROVISIONAL_WAVE_TERMS_slice.json"
                if stale_prov.exists() or c.is_reparse_or_symlink(stale_prov):
                    c.assert_no_junction_escape(stale_prov, bd / "staging")
                    if stale_prov.is_file():
                        stale_prov.unlink()
            manifest_w2: dict[str, Any] = {
                "schema_version": 1,
                "mode": args.mode,
                "chapters": chapters,
                "chapter_line_ranges": chapter_line_ranges,
                "prev_tail_status": prev_tail_status,
                "authority_version": bstate["authority_version"],
                **extra_manifest,
                "files": emitted,
            }
            c.atomic_write_json(out_dir / "slice_manifest.json", manifest_w2, allowed_root=nd)
        return {"status": "OK", **manifest_w2}
    else:  # w4-semantic
        with c.novel_commit_lock(nd, op="slice_window"):
            _assert_not_blind_dir(out_dir)
            bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            live_auth_ver = c.get_live_authority_version(nd)
            sc_bytes = c.read_bytes_strict(bd / "SOURCE_CLEAN.txt")
            src_span_objs = {
                s.chapter_num: s
                for s in c.parse_chapters_from_bytes(
                    sc_bytes,
                    profile["chapter_heading_regex"],
                    false_heading_guards=profile.get("false_heading_guards", []),
                    dialogue_openers=openers,
                )
            }
            src_spans = {ch: sp.normalized_text for ch, sp in src_span_objs.items()}
            rdr_path = bd / "Reader_CURRENT.txt"
            raw0_path = bd / "RAW0.txt"
            if not rdr_path.is_file():
                raise c.UNTWError(c.EXIT_IO, "MISSING_REQUIRED_FILE", "Reader_CURRENT.txt not found for w4-semantic.")
            if not raw0_path.is_file():
                raise c.UNTWError(c.EXIT_IO, "MISSING_REQUIRED_FILE", "RAW0.txt not found for w4-semantic.")
            missing_src = [ch for ch in chapters if ch not in src_spans]
            if missing_src:
                raise c.UNTWError(c.EXIT_IO, "MISSING_CHAPTERS_IN_FILE", f"Chapters {missing_src} missing from SOURCE_CLEAN.txt")
            rdr_full_bytes = c.read_bytes_strict(rdr_path)
            live_reader_sha = c.sha256_bytes(rdr_full_bytes)
            rdr_span_objs = {
                s.chapter_num: s
                for s in c.parse_chapters_from_bytes(
                    rdr_full_bytes,
                    c.get_target_heading_regex(profile),
                    dialogue_openers=openers,
                    target_number_regex=num_re,
                )
            }
            rdr_spans = {ch: sp.normalized_text for ch, sp in rdr_span_objs.items()}
            missing_rdr = [ch for ch in chapters if ch not in rdr_spans]
            if missing_rdr:
                raise c.UNTWError(c.EXIT_IO, "MISSING_CHAPTERS_IN_FILE", f"Chapters {missing_rdr} missing from Reader_CURRENT.txt")
            raw0_spans = {
                s.chapter_num: s.normalized_text
                for s in c.parse_chapters_from_bytes(
                    c.read_bytes_strict(raw0_path),
                    c.get_target_heading_regex(profile),
                    dialogue_openers=openers,
                    target_number_regex=num_re,
                )
            }
            missing_raw0 = [ch for ch in chapters if ch not in raw0_spans]
            if missing_raw0:
                raise c.UNTWError(c.EXIT_IO, "MISSING_CHAPTERS_IN_FILE", f"Chapters {missing_raw0} missing from RAW0.txt")

            slice_inputs_w4: list[Path] = [bd / "SOURCE_CLEAN.txt", rdr_path, raw0_path]
            validated_wh: tuple[str, list[dict[str, Any]], list[dict[str, Any]]] | None = None
            if wave_hints_arg:
                wh_p = c.check_input_path(wave_hints_arg, workspace, novel_id=args.novel, allowed_root=bd / "staging")
                if not wh_p.is_file():
                    raise c.UNTWError(c.EXIT_IO, "MISSING_WAVE_HINTS_FILE", f"Wave hints file not found: {wh_p.name}")
                slice_inputs_w4.append(wh_p)
                wh_bytes = c.read_bytes_strict(wh_p)
                wh_sha = c.sha256_bytes(wh_bytes)
                try:
                    wh_doc = vs.strict_json_loads(wh_bytes.decode("utf-8", errors="strict"))
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_IO, "INVALID_WAVE_HINTS_JSON", f"Invalid wave hints JSON {wh_p.name}: {exc}") from exc
                if not isinstance(wh_doc, dict):
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_WAVE_HINTS_FORMAT", "Wave hints file must be a JSON object.")
                if (
                    wh_doc.get("stage") == "w2"
                    or wh_doc.get("status") == "PROVISIONAL_READ_ONLY_NOT_CEO_LOCK"
                    or wh_doc.get("provisional_handoff") is not None
                ):
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_WAVE_HINTS_FORMAT",
                        "Received W2 provisional artifact where W4 --wave-hints handoff was expected.",
                    )
                if "wave_hints_handoff" in wh_doc:
                    if not isinstance(wh_doc["wave_hints_handoff"], dict):
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "INVALID_WAVE_HINTS_FORMAT",
                            "Malformed 'wave_hints_handoff' envelope: expected a JSON object.",
                        )
                    hints_obj = wh_doc["wave_hints_handoff"]
                else:
                    hints_obj = wh_doc
                if hints_obj.get("status") == "PROVISIONAL_READ_ONLY_NOT_CEO_LOCK":
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_WAVE_HINTS_FORMAT",
                        "Received W2 provisional artifact where W4 --wave-hints handoff was expected.",
                    )
                h_novel = hints_obj.get("novel_id") if hints_obj.get("novel_id") is not None else wh_doc.get("novel_id")
                h_batch = hints_obj.get("batch_id") if hints_obj.get("batch_id") is not None else wh_doc.get("batch_id")
                h_auth = hints_obj.get("authority_version") if "authority_version" in hints_obj else wh_doc.get("authority_version")
                h_reader_sha = hints_obj.get("reader_sha256") if "reader_sha256" in hints_obj else wh_doc.get("reader_sha256")
                if not isinstance(h_novel, str) or h_novel != args.novel:
                    raise c.UNTWError(c.EXIT_CONFLICT, "WAVE_HINTS_SCOPE_MISMATCH", f"Wave hints novel_id {h_novel!r} != {args.novel!r}")
                if not isinstance(h_batch, str) or h_batch != args.batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "WAVE_HINTS_SCOPE_MISMATCH", f"Wave hints batch_id {h_batch!r} != {args.batch!r}")
                if not vs.is_strict_int(h_auth) or int(h_auth) != int(live_auth_ver):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "WAVE_HINTS_AUTHORITY_STALE",
                        f"Wave hints authority_version {h_auth!r} != live {live_auth_ver}",
                    )
                if not isinstance(h_reader_sha, str) or h_reader_sha != live_reader_sha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "WAVE_HINTS_READER_STALE",
                        f"Wave hints reader_sha256 {str(h_reader_sha)[:12]!r} != live {live_reader_sha[:12]!r}",
                    )
                if hints_obj is not wh_doc:
                    if wh_doc.get("novel_id") is not None and wh_doc.get("novel_id") != args.novel:
                        raise c.UNTWError(c.EXIT_CONFLICT, "WAVE_HINTS_SCOPE_MISMATCH", "Wave hints outer envelope novel_id mismatch.")
                    if wh_doc.get("batch_id") is not None and wh_doc.get("batch_id") != args.batch:
                        raise c.UNTWError(c.EXIT_CONFLICT, "WAVE_HINTS_SCOPE_MISMATCH", "Wave hints outer envelope batch_id mismatch.")
                    if "authority_version" in wh_doc and (not vs.is_strict_int(wh_doc["authority_version"]) or int(wh_doc["authority_version"]) != int(live_auth_ver)):
                        raise c.UNTWError(c.EXIT_CONFLICT, "WAVE_HINTS_AUTHORITY_STALE", "Wave hints outer envelope authority_version mismatch.")
                    if "reader_sha256" in wh_doc and wh_doc["reader_sha256"] != live_reader_sha:
                        raise c.UNTWError(c.EXIT_CONFLICT, "WAVE_HINTS_READER_STALE", "Wave hints outer envelope reader_sha256 mismatch.")
                if "families" not in hints_obj:
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_WAVE_HINTS_FORMAT",
                        "Wave hints handoff is missing required 'families' list (generate via reduce-staging --stage w4).",
                    )
                raw_clusters = (
                    hints_obj["possible_family_alias_clusters"]
                    if "possible_family_alias_clusters" in hints_obj
                    else []
                )
                clean_fams, clean_clusters = _validate_wave_hints_payload(
                    hints_obj["families"],
                    raw_clusters,
                )
                validated_wh = (wh_sha, clean_fams, clean_clusters)

            validated_radar: tuple[str, str, bytes, dict[str, Any] | None] | None = None
            if radar_arg:
                rad_p = c.check_input_path(radar_arg, workspace, novel_id=args.novel, allowed_root=bd / "staging")
                if not rad_p.is_file():
                    raise c.UNTWError(c.EXIT_IO, "MISSING_RADAR_FILE", f"Radar JSONL file not found: {rad_p.name}")
                slice_inputs_w4.append(rad_p)
                rad_bytes = c.read_bytes_strict(rad_p)
                rad_sha = c.sha256_bytes(rad_bytes)
                rad_rel = rad_p.resolve().relative_to(bd.resolve()).as_posix()
                rad_prov_doc: dict[str, Any] | None = None
                rad_prov_p = rad_p.with_name(rad_p.name + ".provenance.json")
                if rad_prov_p.exists() or c.is_reparse_or_symlink(rad_prov_p):
                    c.assert_no_junction_escape(rad_prov_p, bd / "staging")
                    if rad_prov_p.is_file():
                        slice_inputs_w4.append(rad_prov_p)
                        try:
                            loaded_prov = vs.strict_json_loads(c.read_utf8_strict(rad_prov_p))
                        except Exception as exc:
                            raise c.UNTWError(c.EXIT_IO, "INVALID_RADAR_PROVENANCE", f"Corrupt radar provenance {rad_prov_p.name}: {exc}") from exc
                        if not isinstance(loaded_prov, dict):
                            raise c.UNTWError(c.EXIT_IO, "INVALID_RADAR_PROVENANCE", f"Radar provenance {rad_prov_p.name} must be a JSON object.")
                        rad_prov_doc = loaded_prov
                validated_radar = (rad_rel, rad_sha, rad_bytes, rad_prov_doc)

            live_source_sha = c.sha256_bytes(sc_bytes)
            src_body = "\n\n".join(src_spans[ch].strip() for ch in chapters) + "\n"
            rbody = "\n\n".join(rdr_spans[ch].strip() for ch in chapters) + "\n"

            radar_index_doc: dict[str, Any] | None = None
            if validated_radar is not None:
                rad_rel, rad_sha, rad_bytes, rad_prov_doc = validated_radar
                reader_line_map: dict[int, tuple[int, int, int]] = {}
                cur_r_slice = 1
                for ch in chapters:
                    sp_obj = rdr_span_objs[ch]
                    ch_lns = sp_obj.normalized_text.strip().splitlines()
                    ln_cnt = max(1, len(ch_lns))
                    s_abs = sp_obj.start_line
                    e_abs = s_abs + ln_cnt - 1
                    reader_line_map[ch] = (s_abs, e_abs, cur_r_slice)
                    cur_r_slice += ln_cnt + 1
                source_line_map: dict[int, tuple[int, int, int]] = {}
                cur_s_slice = 1
                for ch in chapters:
                    sp_obj = src_span_objs[ch]
                    ch_lns = sp_obj.normalized_text.strip().splitlines()
                    ln_cnt = max(1, len(ch_lns))
                    s_abs = sp_obj.start_line
                    e_abs = s_abs + ln_cnt - 1
                    source_line_map[ch] = (s_abs, e_abs, cur_s_slice)
                    cur_s_slice += ln_cnt + 1
                radar_index_doc = _build_radar_window_index(
                    radar_bytes=rad_bytes,
                    radar_relpath=rad_rel,
                    radar_sha=rad_sha,
                    novel_id=args.novel,
                    batch_id=args.batch,
                    chapters=chapters,
                    reader_chapter_line_map=reader_line_map,
                    source_chapter_line_map=source_line_map,
                    live_reader_sha=live_reader_sha,
                    live_source_sha=live_source_sha,
                    reader_slice_lines=rbody.splitlines(),
                    source_slice_lines=src_body.splitlines(),
                    radar_provenance=rad_prov_doc,
                )

            planned_w4_targets: list[Path] = [
                out_dir / "source_slice.txt",
                out_dir / "reader_slice.txt",
                out_dir / "raw0_slice.txt",
                out_dir / "WAVE_DIAGNOSIS_HINTS.json",
                out_dir / "radar_window_index.json",
                out_dir / "slice_manifest.json",
            ]
            _assert_no_path_alias(planned_w4_targets, slice_inputs_w4)

            out_dir.mkdir(parents=True, exist_ok=True)
            p = out_dir / "source_slice.txt"
            emitted[p.name] = c.atomic_write_bytes(p, src_body.encode("utf-8"), allowed_root=nd)
            rbody_bytes = rbody.encode("utf-8")
            rp = out_dir / "reader_slice.txt"
            emitted[rp.name] = c.atomic_write_bytes(rp, rbody_bytes, allowed_root=nd)
            raw0_body = "\n\n".join(raw0_spans[ch].strip() for ch in chapters) + "\n"
            raw0_bytes = raw0_body.encode("utf-8")
            raw0_identical = raw0_bytes == rbody_bytes
            extra_manifest["raw0_identical_to_reader"] = raw0_identical
            extra_manifest["raw0_slice_sha256"] = c.sha256_bytes(raw0_bytes)
            extra_manifest["reader_sha256"] = live_reader_sha
            raw0_p = out_dir / "raw0_slice.txt"
            if not raw0_identical:
                emitted[raw0_p.name] = c.atomic_write_bytes(raw0_p, raw0_bytes, allowed_root=nd)
            elif raw0_p.exists() or c.is_reparse_or_symlink(raw0_p):
                c.assert_no_junction_escape(raw0_p, bd / "staging")
                if raw0_p.is_file():
                    raw0_p.unlink()

            if validated_wh is not None:
                wh_sha, h_fams, h_clusters = validated_wh
                wh_out = {
                    "schema_version": 1,
                    "status": "PROVISIONAL_NON_BLIND_HINTS_NOT_VERDICT",
                    "forbidden_in_blind_review": True,
                    "novel_id": args.novel,
                    "batch_id": args.batch,
                    "authority_version": live_auth_ver,
                    "reader_sha256": live_reader_sha,
                    "source_hints_sha256": wh_sha,
                    "families": h_fams,
                    "possible_family_alias_clusters": h_clusters,
                }
                wh_out_p = out_dir / "WAVE_DIAGNOSIS_HINTS.json"
                emitted[wh_out_p.name] = c.atomic_write_bytes(wh_out_p, _dump_compact_json_bytes(wh_out), allowed_root=nd)
                extra_manifest["wave_hints"] = {
                    "source_hints_sha256": wh_sha,
                    "family_count": len(h_fams),
                    "status": "PROVISIONAL_NON_BLIND_HINTS_NOT_VERDICT",
                    "forbidden_in_blind_review": True,
                }
            else:
                stale_wh = out_dir / "WAVE_DIAGNOSIS_HINTS.json"
                if stale_wh.exists() or c.is_reparse_or_symlink(stale_wh):
                    c.assert_no_junction_escape(stale_wh, bd / "staging")
                    if stale_wh.is_file():
                        stale_wh.unlink()

            if radar_index_doc is not None:
                rad_out_p = out_dir / "radar_window_index.json"
                rad_idx_sha = c.atomic_write_bytes(rad_out_p, _dump_compact_json_bytes(radar_index_doc), allowed_root=nd)
                emitted[rad_out_p.name] = rad_idx_sha
                extra_manifest["radar_window_index"] = {
                    "radar_source_relpath": radar_index_doc["radar_source_relpath"],
                    "radar_source_sha256": radar_index_doc["radar_source_sha256"],
                    "index_sha256": rad_idx_sha,
                    "total_hits": radar_index_doc["total_hits"],
                    "counts_by_kind": radar_index_doc["counts_by_kind"],
                    "semantic_evidence_notice": "INDEX_ONLY_NOT_SEMANTIC_SUBSTITUTE",
                }
            else:
                stale_rad = out_dir / "radar_window_index.json"
                if stale_rad.exists() or c.is_reparse_or_symlink(stale_rad):
                    c.assert_no_junction_escape(stale_rad, bd / "staging")
                    if stale_rad.is_file():
                        stale_rad.unlink()
            manifest_w4: dict[str, Any] = {
                "schema_version": 1,
                "mode": args.mode,
                "chapters": chapters,
                "chapter_line_ranges": chapter_line_ranges,
                "prev_tail_status": prev_tail_status,
                "authority_version": bstate["authority_version"],
                **extra_manifest,
                "files": emitted,
            }
            c.atomic_write_json(out_dir / "slice_manifest.json", manifest_w4, allowed_root=nd)
        return {"status": "OK", **manifest_w4}


_VALID_TERMINAL_TASK_STATUSES: frozenset[str] = frozenset(
    {"DONE", "DONE_WITH_CONCERNS", "BLOCKED", "NEEDS_CONTEXT"}
)
_SCOPE_SINGLE_CH_RE = re.compile(r"^[Cc]?(\d+)$")
_SCOPE_RANGE_CH_RE = re.compile(r"^[Cc]?(\d+)(?:\.\.|_|-)[Cc]?(\d+)$")


def _parse_scope_chapters(val: Any, *, strict: bool, src_label: str) -> list[int]:
    if isinstance(val, bool):
        if strict:
            raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Boolean chapter value in {src_label}")
        return []
    if isinstance(val, int):
        if val <= 0:
            if strict:
                raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Non-positive chapter {val} in {src_label}")
            return []
        return [val]
    if isinstance(val, str):
        s = val.strip()
        if not s:
            if strict:
                raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Empty chapter scope string in {src_label}")
            return []
        m1 = _SCOPE_SINGLE_CH_RE.match(s)
        if m1:
            n = int(m1.group(1))
            if n <= 0:
                if strict:
                    raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Non-positive chapter {s!r} in {src_label}")
                return []
            return [n]
        m2 = _SCOPE_RANGE_CH_RE.match(s)
        if m2:
            a, b = int(m2.group(1)), int(m2.group(2))
            if a <= 0 or b < a or (b - a) > 50000:
                if strict:
                    raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Invalid chapter range {s!r} in {src_label}")
                return []
            return list(range(a, b + 1))
        if strict:
            raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Unrecognized chapter scope token {s!r} in {src_label}")
        return []
    if isinstance(val, list):
        out: list[int] = []
        for item in val:
            out.extend(_parse_scope_chapters(item, strict=strict, src_label=src_label))
        return out
    if strict:
        raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_COVERED_SCOPE", f"Unsupported covered_scope type in {src_label}: {type(val).__name__}")
    return []


def cmd_reduce_staging(args: Any, workspace: Path) -> dict[str, Any]:
    """Deterministically group W2/W4 staging JSONL files preserving 100% witnesses, loci, and covered_scope (E05)."""
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    stage = str(args.stage)
    check_only = bool(getattr(args, "check_only", False))
    staging_root = bd / "staging"
    staging_real = staging_root.resolve()

    if not check_only and not getattr(args, "out", None):
        raise c.UNTWError(c.EXIT_USAGE, "MISSING_REQUIRED_OUT", "reduce-staging requires --out unless --check-only is set.")

    resolved_inputs: list[Path] = []
    seen_input_keys: set[str] = set()
    seen_file_ids: set[tuple[int, int]] = set()
    for raw_inp in args.inputs:
        inp_p = c.check_input_path(raw_inp, workspace, novel_id=args.novel, allowed_root=staging_root)
        if not inp_p.is_file():
            raise c.UNTWError(c.EXIT_IO, "MISSING_STAGING_INPUT", f"Staging input file not found: {inp_p.name}")
        inp_key = os.path.normcase(os.fspath(inp_p.resolve()))
        if inp_key in seen_input_keys:
            continue
        st = os.stat(inp_p)
        fid_pair = (st.st_dev, st.st_ino) if st.st_ino else None
        if fid_pair is not None and fid_pair in seen_file_ids:
            continue
        if any(os.path.samefile(inp_p, prev) for prev in resolved_inputs):
            continue
        seen_input_keys.add(inp_key)
        if fid_pair is not None:
            seen_file_ids.add(fid_pair)
        resolved_inputs.append(inp_p)

    out_p: Path | None = None
    if not check_only:
        out_p = c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=staging_root)
        if out_p.name.lower() == "slice_manifest.json":
            raise c.UNTWError(c.EXIT_CONFLICT, "RESERVED_MANIFEST_FILENAME", "reduce-staging --out cannot target reserved 'slice_manifest.json'.")
        _assert_no_path_alias([out_p], resolved_inputs)

    covered_chapters: set[int] = set()
    task_results: list[dict[str, Any]] = []
    chapter_done_records: list[dict[str, Any]] = []
    radar_keep_records: list[dict[str, Any]] = []
    missing_terminal_files: list[str] = []
    parsed_findings: list[tuple[str, str, int, dict[str, Any]]] = []
    observed_auth_versions: set[int] = set()
    observed_auth_shas: set[str] = set()
    observed_reader_shas: set[str] = set()
    input_pin_status: list[bool] = []
    unpinned_inputs: list[str] = []
    input_sha256s: dict[str, str] = {}

    active_chapters_set: set[int] | None = None
    if check_only:
        bs_doc_chk = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        active_chapters_set = set(bs_doc_chk["active_chapters"])

    def _collect_chapters(val: Any, *, target_set: set[int] | None = None, strict: bool = False, src_label: str = "") -> None:
        if val is None:
            return
        parsed = _parse_scope_chapters(val, strict=strict, src_label=src_label)
        for ch in parsed:
            covered_chapters.add(ch)
            if target_set is not None:
                target_set.add(ch)

    def _record_pin_fields(obj: dict[str, Any], src_label: str, file_pins: dict[str, bool]) -> None:
        av = obj.get("authority_version")
        if av is not None:
            if not vs.is_strict_int(av):
                raise c.UNTWError(c.EXIT_CONFLICT, "STAGING_PIN_MISMATCH", f"Invalid authority_version in {src_label}: {av!r}")
            observed_auth_versions.add(int(av))
            file_pins["auth_ver"] = True
        asha = obj.get("authority_sha256")
        if asha is not None:
            if not isinstance(asha, str) or not _HEX64_RE.match(asha):
                raise c.UNTWError(c.EXIT_CONFLICT, "STAGING_PIN_MISMATCH", f"Invalid authority_sha256 in {src_label}")
            observed_auth_shas.add(asha)
            file_pins["auth_sha"] = True
        gm = obj.get("glossary_metrics")
        if isinstance(gm, dict) and isinstance(gm.get("authority_sha256"), str) and _HEX64_RE.match(gm["authority_sha256"]):
            observed_auth_shas.add(gm["authority_sha256"])
            file_pins["auth_sha"] = True
        rsha = obj.get("reader_sha256")
        if rsha is not None:
            if not isinstance(rsha, str) or not _HEX64_RE.match(rsha):
                raise c.UNTWError(c.EXIT_CONFLICT, "STAGING_PIN_MISMATCH", f"Invalid reader_sha256 in {src_label}")
            observed_reader_shas.add(rsha)
            file_pins["reader_sha"] = True

    for inp_p in resolved_inputs:
        inp_real = inp_p.resolve()
        win_label = inp_real.relative_to(staging_real).as_posix()
        logical_win = inp_real.parent.relative_to(staging_real).as_posix() if inp_real.parent != staging_real else win_label
        file_pins = {"auth_ver": False, "auth_sha": False, "reader_sha": False}
        if inp_real.parent != staging_real:
            sib_manifest = inp_real.parent / "slice_manifest.json"
            if sib_manifest.is_file():
                c.assert_no_junction_escape(sib_manifest, staging_root)
                try:
                    sm_doc = vs.strict_json_loads(c.read_utf8_strict(sib_manifest))
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_IO, "INVALID_SLICE_MANIFEST", f"Corrupt sibling manifest for {win_label}: {exc}") from exc
                if isinstance(sm_doc, dict):
                    _record_pin_fields(sm_doc, f"{win_label} (slice_manifest.json)", file_pins)
        raw_bytes = c.read_bytes_strict(inp_p)
        input_sha256s[win_label] = c.sha256_bytes(raw_bytes)
        try:
            raw_txt = raw_bytes.decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise c.UNTWError(c.EXIT_IO, "UTF8_DECODE_ERROR", f"Invalid UTF-8 in staging input {win_label}: {exc}") from exc
        saw_terminal = False
        file_chapters: set[int] = set()
        file_terminal_statuses: list[str] = []
        for ln_no, ln in enumerate(raw_txt.splitlines(), start=1):
            if not ln.strip():
                continue
            try:
                row = vs.strict_json_loads(ln)
            except Exception as exc:
                raise c.UNTWError(c.EXIT_IO, "INVALID_STAGING_JSONL", f"Corrupt JSONL at {win_label}:{ln_no}: {exc}") from exc
            if not isinstance(row, dict):
                raise c.UNTWError(c.EXIT_IO, "INVALID_STAGING_JSONL", f"Non-object JSONL row at {win_label}:{ln_no}")
            _record_pin_fields(row, f"{win_label}:{ln_no}", file_pins)
            if "record_type" in row and not isinstance(row["record_type"], str):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_RECORD_TYPE",
                    f"Non-string 'record_type' ({row['record_type']!r}) at {win_label}:{ln_no}.",
                )
            if "type" in row and not isinstance(row["type"], str):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_RECORD_TYPE",
                    f"Non-string 'type' ({row['type']!r}) at {win_label}:{ln_no}.",
                )
            rec_type = (row.get("record_type") or "").strip()
            alt_type = (row.get("type") or "").strip()
            if rec_type and alt_type and rec_type.casefold() != alt_type.casefold():
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_RECORD_TYPE",
                    f"Conflicting 'type' ({alt_type!r}) and 'record_type' ({rec_type!r}) at {win_label}:{ln_no}.",
                )
            eff_type = (rec_type or alt_type).casefold()
            if eff_type == "semantic_reviewed":
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_RECORD_TYPE",
                    f"Invalid record_type 'semantic_reviewed' at {win_label}:{ln_no}; use record_type='chapter_done' with state='semantic_reviewed'.",
                )
            if _is_terminal_task_result_row(row):
                tr_status = row.get("status")
                tr_role = row.get("role")
                if not isinstance(tr_role, str) or not tr_role.strip():
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_TASK_RESULT",
                        f"TASK_RESULT at {win_label}:{ln_no} is missing non-empty 'role'.",
                    )
                if not isinstance(tr_status, str) or tr_status.strip() not in _VALID_TERMINAL_TASK_STATUSES:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_TASK_RESULT",
                        f"TASK_RESULT at {win_label}:{ln_no} has non-terminal or missing 'status' {tr_status!r}; expected one of {sorted(_VALID_TERMINAL_TASK_STATUSES)}.",
                    )
                if check_only:
                    tr_wo = row.get("work_order_id")
                    if not isinstance(tr_wo, str) or not tr_wo.strip():
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "INVALID_TASK_RESULT",
                            f"TASK_RESULT at {win_label}:{ln_no} is missing non-empty 'work_order_id'.",
                        )
                    raw_cs = row.get("covered_scope")
                    if raw_cs is not None:
                        parsed_cs = _parse_scope_chapters(raw_cs, strict=True, src_label=f"{win_label}:{ln_no} covered_scope")
                        if not parsed_cs:
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "INVALID_COVERED_SCOPE",
                                f"TASK_RESULT at {win_label}:{ln_no} has empty covered_scope.",
                            )
                    file_terminal_statuses.append(tr_status.strip())
                saw_terminal = True
                _collect_chapters(
                    row.get("covered_scope"),
                    target_set=file_chapters,
                    strict=check_only,
                    src_label=f"{win_label}:{ln_no} covered_scope",
                )
                tr_entry: dict[str, Any] = {
                    "file": win_label,
                    "window_id": logical_win,
                    "source_line": ln_no,
                    "work_order_id": row.get("work_order_id"),
                    "role": row.get("role"),
                    "status": row.get("status"),
                    "session_handle": row.get("session_handle"),
                    "covered_scope": row.get("covered_scope"),
                }
                for _tk in ("selected_tools", "tool_omission_rationale", "tool_receipts"):
                    if _tk in row:
                        tr_entry[_tk] = row.get(_tk)
                task_results.append(tr_entry)
            elif eff_type == "chapter_done":
                cd_state = row.get("state")
                if cd_state is not None and not isinstance(cd_state, str):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_RECORD_TYPE",
                        f"chapter_done row at {win_label}:{ln_no} has non-string 'state' {cd_state!r}.",
                    )
                if check_only and not (vs.is_strict_int(row.get("chapter_id")) and int(row["chapter_id"]) > 0):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_COVERED_SCOPE",
                        f"chapter_done row at {win_label}:{ln_no} has invalid chapter_id {row.get('chapter_id')!r}.",
                    )
                _collect_chapters(row.get("chapter_id"), target_set=file_chapters, strict=check_only, src_label=f"{win_label}:{ln_no} chapter_id")
                chapter_done_records.append(
                    {
                        "window": logical_win,
                        "source_file": win_label,
                        "source_line": ln_no,
                        "chapter_id": row.get("chapter_id"),
                        "state": row.get("state"),
                        "covered_100pct": row.get("covered_100pct"),
                        "pronoun_audit_pass": row.get("pronoun_audit_pass"),
                        "boundary_handoff_note": row.get("boundary_handoff_note"),
                        "blocking_count": row.get("blocking_count"),
                        "non_blocking_count": row.get("non_blocking_count"),
                    }
                )
            elif eff_type == "radar_keep":
                _collect_chapters(row.get("chapter_id"), target_set=file_chapters, strict=check_only, src_label=f"{win_label}:{ln_no} chapter_id")
                radar_keep_records.append({"_window": logical_win, "_source_file": win_label, "_source_line": ln_no, **row})
            else:
                if stage == "w4-qa":
                    raw_sid_q = row.get("session_id")
                    if not isinstance(raw_sid_q, str) or not raw_sid_q.strip():
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "MISSING_SESSION_ID",
                            f"w4-qa staging record at {win_label}:{ln_no} requires non-empty string 'session_id'.",
                        )
                    la_raw = row.get("line_anchor")
                    if not vs.is_strict_int(la_raw) or int(la_raw) < 1:
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "INVALID_LINE_ANCHOR",
                            f"w4-qa staging record at {win_label}:{ln_no} requires positive integer 'line_anchor', got {la_raw!r}.",
                        )
                _collect_chapters(row.get("chapters"), target_set=file_chapters, strict=check_only, src_label=f"{win_label}:{ln_no} chapters")
                _collect_chapters(row.get("chapter_id"), target_set=file_chapters, strict=check_only, src_label=f"{win_label}:{ln_no} chapter_id")
                parsed_findings.append((logical_win, win_label, ln_no, row))
        if not saw_terminal:
            missing_terminal_files.append(win_label)
        elif check_only:
            if active_chapters_set is not None:
                out_of_active = sorted(ch for ch in file_chapters if ch not in active_chapters_set)
                if out_of_active:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_COVERED_SCOPE",
                        f"Staging input {win_label} references chapters outside active_chapters: {out_of_active}",
                        {"outside_active_chapters": out_of_active},
                    )
            if any(st in {"DONE", "DONE_WITH_CONCERNS"} for st in file_terminal_statuses) and not file_chapters:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_COVERED_SCOPE",
                    f"Staging input {win_label} reports terminal DONE with empty covered chapter scope.",
                )
        req_ok = (file_pins["auth_ver"] and file_pins["auth_sha"]) if stage == "w2" else (file_pins["auth_ver"] and file_pins["reader_sha"])
        input_pin_status.append(req_ok)
        if not req_ok:
            unpinned_inputs.append(win_label)

    all_inputs_pinned = bool(input_pin_status) and all(input_pin_status)
    pin_provenance = "verified_from_inputs" if all_inputs_pinned else "live_snapshot_unpinned_inputs"
    input_rel_labels = [p.resolve().relative_to(staging_real).as_posix() for p in resolved_inputs]
    live_auth_ver: int = 0
    mg_sha: str | None = None
    rdr_sha: str | None = None

    if stage == "w2":
        term_buckets: dict[str, dict[str, Any]] = {}
        non_term_ops: dict[str, list[dict[str, Any]]] = defaultdict(list)
        total_new_term_rows = 0

        _W2_WRONG_TARGET_ALIASES = (
            "target_vi",
            "target_en",
            "translation",
            "vi_target",
            "proposed_vi",
            "proposed_translation",
        )
        for logical_win, win_label, ln_no, row in parsed_findings:
            raw_op = row.get("op")
            if raw_op is not None and not isinstance(raw_op, str):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 row at {win_label}:{ln_no} has non-string 'op' {raw_op!r}.",
                )
            op = (raw_op or "").strip()
            if not op and any(k in row for k in ("term_cn", "term_source", "source")):
                op = "new_term"
            if op != "new_term":
                non_term_ops[op or "other"].append({"_window": logical_win, "_source_file": win_label, "_source_line": ln_no, **row})
                continue
            src_vals: dict[str, str] = {}
            key = ""
            for sk in ("term_source", "term_cn", "source"):
                sv = row.get(sk)
                if sv is not None and not isinstance(sv, str):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_W2_PROPOSAL_FIELD",
                        f"W2 new_term at {win_label}:{ln_no} has non-string '{sk}' {sv!r}.",
                    )
                if isinstance(sv, str) and sv.strip():
                    sv_s = sv.strip()
                    src_vals[sk] = sv_s
                    if not key:
                        key = sv_s
            if len(set(src_vals.values())) > 1:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} has conflicting source aliases: {src_vals}.",
                )
            if not key:
                non_term_ops["malformed_empty_term"].append({"_window": logical_win, "_source_file": win_label, "_source_line": ln_no, **row})
                continue
            raw_pt = row.get("proposed_target")
            raw_t = row.get("target")
            if raw_pt is not None and not isinstance(raw_pt, str):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} has non-string 'proposed_target' {raw_pt!r}.",
                )
            if raw_t is not None and not isinstance(raw_t, str):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} has non-string 'target' {raw_t!r}.",
                )
            pt_s = (raw_pt or "").strip()
            t_s = (raw_t or "").strip()
            if pt_s and t_s and pt_s != t_s:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} has conflicting 'proposed_target' ({pt_s!r}) and 'target' ({t_s!r}).",
                )
            tgt = pt_s or t_s
            for bad_k in _W2_WRONG_TARGET_ALIASES:
                if bad_k not in row:
                    continue
                bad_v = row.get(bad_k)
                if bad_v is not None and not isinstance(bad_v, str):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_W2_PROPOSAL_FIELD",
                        f"W2 new_term at {win_label}:{ln_no} has non-string disallowed alias '{bad_k}' {bad_v!r}; use 'proposed_target' or 'target'.",
                    )
                bad_s = (bad_v or "").strip()
                if bad_s:
                    if not tgt:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "INVALID_W2_PROPOSAL_FIELD",
                            f"W2 new_term at {win_label}:{ln_no} used non-canonical target key '{bad_k}' ({bad_s!r}) without 'proposed_target'/'target'.",
                        )
                    if bad_s != tgt:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "INVALID_W2_PROPOSAL_FIELD",
                            f"W2 new_term at {win_label}:{ln_no} has conflicting '{bad_k}' ({bad_s!r}) vs canonical target ({tgt!r}).",
                        )
            parsed_w2_vars: dict[str, list[str]] = {}
            for vk in ("variants", "source_variants"):
                if vk not in row:
                    continue
                raw_v = row.get(vk)
                if raw_v is None:
                    parsed_w2_vars[vk] = []
                    continue
                if not isinstance(raw_v, list) or not all(isinstance(v, str) for v in raw_v):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_W2_PROPOSAL_FIELD",
                        f"W2 new_term at {win_label}:{ln_no} requires list[str] for '{vk}', got {type(raw_v).__name__}.",
                    )
                dedup_v: list[str] = []
                for v in raw_v:
                    vs_tok = v.strip()
                    if vs_tok and vs_tok not in dedup_v:
                        dedup_v.append(vs_tok)
                parsed_w2_vars[vk] = dedup_v
            vars_v = parsed_w2_vars.get("variants") or []
            vars_sv = parsed_w2_vars.get("source_variants") or []
            if vars_v and vars_sv and set(vars_v) != set(vars_sv):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} has conflicting 'variants' ({vars_v}) and 'source_variants' ({vars_sv}).",
                )
            row_vars: list[str] = vars_v if vars_v else vars_sv
            raw_nr = row.get("needs_research")
            if raw_nr is not None and not isinstance(raw_nr, bool):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} requires boolean 'needs_research', got {raw_nr!r}.",
                )
            nr_bool = bool(raw_nr) if raw_nr is not None else False
            raw_br = row.get("branch")
            if raw_br is not None and not isinstance(raw_br, str):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W2_PROPOSAL_FIELD",
                    f"W2 new_term at {win_label}:{ln_no} requires string 'branch', got {raw_br!r}.",
                )
            br = (raw_br or "").strip()
            for ak in ("anchor_quote", "anchor"):
                av = row.get(ak)
                if av is not None and not isinstance(av, str):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_W2_PROPOSAL_FIELD",
                        f"W2 new_term at {win_label}:{ln_no} requires string '{ak}', got {av!r}.",
                    )
            row_chs: list[int] = []
            raw_chs = row.get("chapters")
            if raw_chs is not None:
                for ch in _parse_scope_chapters(raw_chs, strict=True, src_label=f"{win_label}:{ln_no} chapters"):
                    if ch not in row_chs:
                        row_chs.append(ch)
            raw_ch_id = row.get("chapter_id")
            if raw_ch_id is not None:
                for ch in _parse_scope_chapters(raw_ch_id, strict=True, src_label=f"{win_label}:{ln_no} chapter_id"):
                    if ch not in row_chs:
                        row_chs.append(ch)
            total_new_term_rows += 1
            b = term_buckets.setdefault(
                key,
                {
                    "term_source": key,
                    "windows": set(),
                    "chapters": set(),
                    "variants": set(),
                    "proposals": [],
                },
            )
            b["windows"].add(logical_win)
            for ch in row_chs:
                b["chapters"].add(ch)
            for vs_tok in row_vars:
                b["variants"].add(vs_tok)
            prop_item: dict[str, Any] = {
                "window": logical_win,
                "source_file": win_label,
                "source_line": ln_no,
                "chapters": sorted(row_chs),
                "variants": row_vars,
                "target": tgt,
                "branch": br,
                "category": row.get("category"),
                "gender": row.get("gender"),
                "anchor_quote": row.get("anchor_quote") or row.get("anchor"),
                "evidence": row.get("evidence"),
                "needs_research": nr_bool,
            }
            for extra_k in ("finding_id", "blocking_level", "ordinary_senses_note", "w4_watchlist_entry"):
                extra_v = row.get(extra_k)
                if extra_v not in (None, "", []):
                    prop_item[extra_k] = extra_v
            b["proposals"].append(prop_item)

        needs_research: list[dict[str, Any]] = []
        multi_agreed: list[dict[str, Any]] = []
        multi_conflicting: list[dict[str, Any]] = []
        single_window: list[dict[str, Any]] = []
        handoff_terms: list[dict[str, Any]] = []

        for key in sorted(term_buckets.keys()):
            b = term_buckets[key]
            wins_sorted = sorted(b["windows"])
            chs_sorted = sorted(b["chapters"])
            vars_sorted = sorted(b["variants"])
            props = b["proposals"]
            sigs: list[tuple[str, str]] = []
            for p in props:
                sig = (p["target"], p["branch"])
                if sig not in sigs:
                    sigs.append(sig)
            has_research_flag = any(p["needs_research"] or p["branch"].upper() == "HOLD" or not p["target"] for p in props)
            entry = {
                "term_source": key,
                "windows": wins_sorted,
                "window_count": len(wins_sorted),
                "chapters": chs_sorted,
                "variants": vars_sorted,
                "signatures": [{"target": t, "branch": br} for t, br in sigs],
                "proposals": props,
            }
            if has_research_flag:
                state_lbl = "needs_research"
                needs_research.append(entry)
            elif len(wins_sorted) >= 2 and len(sigs) == 1:
                state_lbl = "agreed"
                multi_agreed.append(entry)
            elif len(wins_sorted) >= 2:
                state_lbl = "conflicting"
                multi_conflicting.append(entry)
            else:
                state_lbl = "single"
                single_window.append(entry)
            ht_item: dict[str, Any] = {
                "term_source": key,
                "variants": vars_sorted,
                "state": state_lbl,
                "signatures": entry["signatures"],
                "chapters": chs_sorted,
                "window_count": len(wins_sorted),
            }
            if len(sigs) > 1:
                ht_item["has_conflict"] = True
            handoff_terms.append(ht_item)

        w2_pipe_slash_alias_warnings: list[dict[str, Any]] = []
        for key in sorted(term_buckets.keys()):
            if "|" in key or "/" in key:
                w2_pipe_slash_alias_warnings.append(
                    {
                        "term_source": key,
                        "reason": "PIPE_OR_SLASH_IN_SOURCE_TERM",
                        "advisory": "Verify whether '|' or '/' represents variants of ONE entity (split into source + source_variants[]) rather than bundling distinct entities.",
                    }
                )
        out_doc: dict[str, Any] = {
            "schema_version": 1,
            "stage": "w2",
            "novel_id": args.novel,
            "batch_id": args.batch,
            "authority_version": live_auth_ver,
            "authority_sha256": mg_sha,
            "pin_provenance": pin_provenance,
            "input_files": input_rel_labels,
            "covered_scope": sorted(covered_chapters),
            "task_results": task_results,
            "missing_terminal_files": missing_terminal_files,
            "summary": {
                "total_finding_rows": len(parsed_findings),
                "total_new_term_rows": total_new_term_rows,
                "distinct_new_terms": len(term_buckets),
                "needs_research_count": len(needs_research),
                "multi_window_agreed_count": len(multi_agreed),
                "multi_window_conflicting_count": len(multi_conflicting),
                "single_window_count": len(single_window),
                "pipe_slash_alias_warning_count": len(w2_pipe_slash_alias_warnings),
                "non_term_ops_counts": {k: len(v) for k, v in sorted(non_term_ops.items())},
                "chapter_done_count": len(chapter_done_records),
                "radar_keep_count": len(radar_keep_records),
            },
            "w2_pipe_slash_alias_warnings": w2_pipe_slash_alias_warnings,
            "needs_research": needs_research,
            "multi_window_agreed": multi_agreed,
            "multi_window_conflicting": multi_conflicting,
            "single_window": single_window,
            "non_term_ops": dict(sorted(non_term_ops.items())),
            "provisional_handoff": {
                "schema_version": 1,
                "status": "PROVISIONAL_READ_ONLY_NOT_CEO_LOCK",
                "novel_id": args.novel,
                "batch_id": args.batch,
                "authority_sha256": mg_sha,
                "terms": handoff_terms,
            },
            "generated_at": c.utc_now_iso(),
        }
        if chapter_done_records:
            out_doc["chapter_done_records"] = chapter_done_records
        if radar_keep_records:
            out_doc["radar_keep_records"] = radar_keep_records
    else:  # w4
        loci_seen: set[tuple[Any, str, str, str, str, str]] = set()
        fam_map: dict[str, dict[str, Any]] = {}
        ungrouped_ids: list[str] = []
        ungrouped_findings: list[dict[str, Any]] = []

        for idx, (logical_win, win_label, ln_no, row) in enumerate(parsed_findings, start=1):
            for fk in (
                "anchor",
                "anchor_quote",
                "before",
                "before_line",
                "after",
                "after_line",
                "reason",
                "evidence",
                "family_id",
                "blocking_level",
                "coord_mode",
            ):
                fv = row.get(fk)
                if fv is not None and not isinstance(fv, str):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_W4_FINDING_FIELD",
                        f"W4 finding at {win_label}:{ln_no} requires string '{fk}', got {fv!r}.",
                    )
            raw_before = row.get("before") or ""
            raw_before_line = row.get("before_line") or ""
            if raw_before != "" and raw_before_line != "" and raw_before != raw_before_line:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W4_FINDING_FIELD",
                    f"W4 finding at {win_label}:{ln_no} has conflicting 'before' and 'before_line'.",
                )
            raw_after = row.get("after") or ""
            raw_after_line = row.get("after_line") or ""
            if raw_after != "" and raw_after_line != "" and raw_after != raw_after_line:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W4_FINDING_FIELD",
                    f"W4 finding at {win_label}:{ln_no} has conflicting 'after' and 'after_line'.",
                )
            fid = str(row.get("finding_id") or f"{win_label}#{idx}")
            ch = row.get("chapter_id")
            if ch is not None and not (vs.is_strict_int(ch) and int(ch) > 0):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_W4_FINDING_FIELD",
                    f"W4 finding at {win_label}:{ln_no} requires positive integer 'chapter_id', got {ch!r}.",
                )
            coord_mode = row.get("coord_mode") or ""
            coord_loc = str(
                row.get("anchor_ref")
                if row.get("anchor_ref") is not None
                else (
                    row.get("line")
                    if row.get("line") is not None
                    else (
                        row.get("line_num")
                        if row.get("line_num") is not None
                        else (
                            row.get("line_start")
                            if row.get("line_start") is not None
                            else (
                                row.get("paragraph")
                                if row.get("paragraph") is not None
                                else (row.get("p_index") if row.get("p_index") is not None else "")
                            )
                        )
                    )
                )
            )
            anchor = row.get("anchor") or row.get("anchor_quote") or ""
            before = raw_before or raw_before_line
            after = raw_after or raw_after_line
            loci_seen.add((ch, coord_mode, coord_loc, anchor, before, after))

            bl = row.get("blocking_level") or "UNKNOWN"
            rsn = (row.get("reason") or row.get("evidence") or "").strip()
            locus_item: dict[str, Any] = {
                "finding_id": fid,
                "window": logical_win,
                "source_file": win_label,
                "source_line": ln_no,
                "chapter_id": ch,
                "coord_mode": row.get("coord_mode"),
                "anchor": anchor,
                "before": before,
                "after": after,
                "reason": rsn,
                "blocking_level": bl,
                "action": row.get("action"),
            }
            for opt_k in ("anchor_quote", "anchor_ref", "line", "line_num", "line_start", "paragraph", "p_index", "review_mode", "source_quote"):
                if row.get(opt_k) not in (None, ""):
                    locus_item[opt_k] = row.get(opt_k)

            fam = (row.get("family_id") or "").strip()
            if not fam:
                ungrouped_ids.append(fid)
                ungrouped_findings.append(locus_item)
                continue
            fb = fam_map.setdefault(
                fam,
                {
                    "family_id": fam,
                    "count": 0,
                    "windows": set(),
                    "chapters": set(),
                    "blocking_levels": Counter(),
                    "unique_reasons": [],
                    "_reason_set": set(),
                    "finding_ids": [],
                    "loci": [],
                },
            )
            fb["count"] += 1
            fb["windows"].add(logical_win)
            if isinstance(ch, int) and not isinstance(ch, bool):
                fb["chapters"].add(ch)
            fb["blocking_levels"][bl] += 1
            if rsn and rsn not in fb["_reason_set"]:
                fb["_reason_set"].add(rsn)
                fb["unique_reasons"].append(rsn)
            fb["finding_ids"].append(fid)
            fb["loci"].append(locus_item)

        families_out: list[dict[str, Any]] = []
        hint_families: list[dict[str, Any]] = []
        for fam_key in sorted(fam_map.keys(), key=lambda k: (-fam_map[k]["count"], k)):
            fb = fam_map[fam_key]
            wins_s = sorted(fb["windows"])
            chs_s = sorted(fb["chapters"])
            families_out.append(
                {
                    "family_id": fam_key,
                    "count": fb["count"],
                    "window_count": len(wins_s),
                    "windows": wins_s,
                    "chapters": chs_s,
                    "blocking_levels": dict(sorted(fb["blocking_levels"].items())),
                    "unique_reasons": fb["unique_reasons"],
                    "finding_ids": fb["finding_ids"],
                    "loci": fb["loci"],
                }
            )
            hint_families.append(
                {
                    "family_id": fam_key,
                    "count": fb["count"],
                    "window_count": len(wins_s),
                    "chapters": chs_s,
                    "sample_reasons": fb["unique_reasons"][:3],
                }
            )
        alias_clusters = _detect_family_alias_clusters(list(fam_map.keys()))

        out_doc = {
            "schema_version": 1,
            "stage": "w4",
            "novel_id": args.novel,
            "batch_id": args.batch,
            "authority_version": live_auth_ver,
            "reader_sha256": rdr_sha,
            "pin_provenance": pin_provenance,
            "input_files": input_rel_labels,
            "covered_scope": sorted(covered_chapters),
            "task_results": task_results,
            "missing_terminal_files": missing_terminal_files,
            "summary": {
                "total_findings": len(parsed_findings),
                "distinct_loci_count": len(loci_seen),
                "family_count": len(families_out),
                "cross_window_family_count": sum(1 for f in families_out if f["window_count"] >= 2),
                "possible_family_alias_cluster_count": len(alias_clusters),
                "ungrouped_findings_count": len(ungrouped_ids),
                "chapter_done_count": len(chapter_done_records),
                "radar_keep_count": len(radar_keep_records),
            },
            "families": families_out,
            "possible_family_alias_clusters": alias_clusters,
            "ungrouped_finding_ids": ungrouped_ids,
            "ungrouped_findings": ungrouped_findings,
            "chapter_done_records": chapter_done_records,
            "radar_keep_records": radar_keep_records,
            "wave_hints_handoff": {
                "schema_version": 1,
                "status": "PROVISIONAL_NON_BLIND_HINTS_NOT_VERDICT",
                "forbidden_in_blind_review": True,
                "novel_id": args.novel,
                "batch_id": args.batch,
                "authority_version": live_auth_ver,
                "reader_sha256": rdr_sha,
                "families": hint_families,
                "possible_family_alias_clusters": alias_clusters,
            },
            "generated_at": c.utc_now_iso(),
        }

    # Validate tool_obligations on any TASK_RESULT row declaring tool obligation fields (fail-closed!)
    # 4-Link Egress Trust-Chain: USER_PREFERENCES consent -> authoritative egress_bindings.json -> verified local files -> verified connector receipts
    tool_obligations_checked = 0
    _tool_keys = ("selected_tools", "tool_omission_rationale", "tool_receipts")
    if any(any(k in tr for k in _tool_keys) for tr in task_results):
        from core.workflow.helpers import tool_obligations as _to  # noqa: PLC0415

        prefs_path = workspace / "user_config" / "USER_PREFERENCES.json"
        consent_tools: set[str] = set()
        denied_tools: set[str] = set()
        if prefs_path.is_file():
            with contextlib.suppress(Exception):
                pdoc = vs.strict_json_loads(c.read_utf8_strict(prefs_path))
                if isinstance(pdoc, dict) and isinstance(pdoc.get("tool_decisions"), dict):
                    for raw_t, dec_obj in pdoc["tool_decisions"].items():
                        ntid = _to._try_normalize_tool_id(raw_t)
                        if not ntid or not isinstance(dec_obj, dict):
                            continue
                        dec_v = str(dec_obj.get("decision") or "").strip().lower()
                        if dec_v == "global_never":
                            denied_tools.add(ntid)
                        elif dec_v == "project_only" and str(dec_obj.get("scope_id") or "").casefold() == args.novel.casefold():
                            denied_tools.add(ntid)
                        elif dec_v == "allow":
                            consent_tools.add(ntid)
        # Also honor per-novel staging/egress_consent.json service approvals if not denied in USER_PREFERENCES
        ec_path = nd / "staging" / "egress_consent.json"
        if ec_path.is_file() and not c.is_reparse_or_symlink(ec_path):
            with contextlib.suppress(Exception):
                ec_doc = vs.strict_json_loads(c.read_utf8_strict(ec_path))
                if isinstance(ec_doc, dict) and str(ec_doc.get("novel_id") or "").casefold() == args.novel.casefold():
                    ntid = _to._try_normalize_tool_id(ec_doc.get("service"))
                    if ntid and ntid not in denied_tools:
                        consent_tools.add(ntid)

        egress_approved_tools: set[str] = set()
        egress_approved_refs: dict[str, set[str]] = {}
        verified_connector_receipts: dict[str, str] = {}
        binding_paths: list[Path] = []
        raw_eb = getattr(args, "egress_binding", None)
        if raw_eb:
            binding_paths.append(c.check_input_path(raw_eb, workspace, novel_id=args.novel, allowed_root=nd))
        else:
            for cand_eb in (bd / "staging" / "egress_bindings.json", nd / "staging" / "egress_bindings.json"):
                if cand_eb.is_file() and not c.is_reparse_or_symlink(cand_eb):
                    c.assert_no_junction_escape(cand_eb, workspace)
                    binding_paths.append(cand_eb)

        for bp in binding_paths:
            bdoc = vs.strict_json_loads(c.read_utf8_strict(bp))
            if not isinstance(bdoc, dict):
                raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_EGRESS_BINDING", f"Egress binding must be a JSON object: {bp}")
            if bdoc.get("novel_id") and str(bdoc["novel_id"]).casefold() != args.novel.casefold():
                raise c.UNTWError(c.EXIT_CONFLICT, "EGRESS_BINDING_MISMATCH", f"Egress binding novel_id mismatch: {bp}")
            if bdoc.get("batch_id") and str(bdoc["batch_id"]).casefold() != args.batch.casefold():
                raise c.UNTWError(c.EXIT_CONFLICT, "EGRESS_BINDING_MISMATCH", f"Egress binding batch_id mismatch: {bp}")
            raw_bindings = bdoc.get("bindings") if isinstance(bdoc.get("bindings"), list) else []
            for b_item in raw_bindings:
                if not isinstance(b_item, dict):
                    continue
                btid = _to._try_normalize_tool_id(b_item.get("tool_id"))
                bref = str(b_item.get("consent_ref") or "").strip()
                if not btid or not bref or btid not in consent_tools or btid in denied_tools:
                    continue
                egress_approved_tools.add(btid)
                egress_approved_refs.setdefault(btid, set()).add(bref)
                raw_crecs = b_item.get("verified_connector_receipts") or {}
                if isinstance(raw_crecs, dict):
                    for loc, csha in raw_crecs.items():
                        loc_s = str(loc or "").strip()
                        csha_s = str(csha or "").strip().lower()
                        if not loc_s or not vs.HEX64_RE.fullmatch(csha_s):
                            continue
                        local_ws_ok, _ = _to._verify_local_artifact_sha(workspace, loc_s, csha_s)
                        local_bd_ok, _ = _to._verify_local_artifact_sha(bd, loc_s, csha_s)
                        if local_ws_ok or local_bd_ok:
                            verified_connector_receipts[loc_s] = csha_s
                        elif "/" not in loc_s and "\\" not in loc_s and not loc_s.endswith((".json", ".jsonl", ".txt", ".md")):
                            verified_connector_receipts[loc_s] = csha_s

        def _verify_staging_artifact(locator: str, expected_sha: str, _rec: dict[str, Any]) -> tuple[bool, str | None]:
            if locator in verified_connector_receipts:
                if verified_connector_receipts[locator] == expected_sha.lower():
                    return True, None
                return False, f"verified connector receipt sha256 mismatch for {locator!r}"
            ok_ws, err_ws = _to._verify_local_artifact_sha(workspace, locator, expected_sha)
            if ok_ws:
                return True, None
            ok_bd, err_bd = _to._verify_local_artifact_sha(bd, locator, expected_sha)
            if ok_bd:
                return True, None
            return False, err_ws or err_bd

        for tr in task_results:
            if not any(k in tr for k in _tool_keys):
                continue
            for k in _tool_keys:
                if k in tr and tr[k] is not None and not isinstance(tr[k], list):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_TOOL_OBLIGATIONS",
                        f"TASK_RESULT in {tr['file']}:{tr['source_line']} has non-list {k}.",
                    )
            sel = tr.get("selected_tools") or []
            om = tr.get("tool_omission_rationale") or []
            rec = tr.get("tool_receipts") or []
            if not (sel or om or rec):
                continue
            tool_obligations_checked += 1
            to_res = _to.validate_tool_obligations(
                selected_tools=sel,
                tool_omission_rationale=om,
                tool_receipts=rec,
                workspace_root=workspace,
                artifact_verifier=_verify_staging_artifact,
                verified_connector_receipts=verified_connector_receipts,
                egress_approved_tools=egress_approved_tools,
                egress_approved_refs=egress_approved_refs,
                require_verified_artifacts=True,
                require_verified_egress=True,
            )
            if not to_res["ok"]:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_TOOL_OBLIGATIONS",
                    f"TASK_RESULT tool_obligations failed in {tr['file']}:{tr['source_line']}: {'; '.join(to_res['errors'])}",
                    {"errors": to_res["errors"]},
                )

    def _verify_live_pins() -> tuple[int, str | None, str | None]:
        lv = c.get_live_authority_version(nd)
        mg_p = nd / "MASTER_GLOSSARY.json"
        ms = c.sha256_file(mg_p) if mg_p.is_file() else None
        rdr_p = bd / "Reader_CURRENT.txt"
        rs = c.sha256_file(rdr_p) if rdr_p.is_file() else None
        if len(observed_auth_versions) > 1 or (observed_auth_versions and next(iter(observed_auth_versions)) != int(lv)):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STAGING_AUTHORITY_STALE",
                f"Staging input authority_version pin(s) {sorted(observed_auth_versions)} conflict with live {lv}.",
            )
        if len(observed_auth_shas) > 1 or (observed_auth_shas and next(iter(observed_auth_shas)) != ms):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STAGING_AUTHORITY_STALE",
                "Staging input authority_sha256 pin(s) conflict with live MASTER_GLOSSARY.json.",
            )
        if stage in {"w4", "w4-qa"} and (len(observed_reader_shas) > 1 or (observed_reader_shas and next(iter(observed_reader_shas)) != rs)):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STAGING_READER_STALE",
                "Staging input reader_sha256 pin(s) conflict with live Reader_CURRENT.txt.",
            )
        return lv, ms, rs

    if check_only:
        if missing_terminal_files:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "MISSING_TASK_RESULT",
                f"Staging input(s) missing terminal TASK_RESULT row: {missing_terminal_files}",
                {"missing_terminal_files": missing_terminal_files},
            )
        live_auth_ver, mg_sha, rdr_sha = _verify_live_pins()
        live_active_after = set(c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")["active_chapters"])
        out_of_active_after = sorted(ch for ch in covered_chapters if ch not in live_active_after)
        if out_of_active_after:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "INVALID_COVERED_SCOPE",
                f"Staging inputs reference chapters outside live active_chapters: {out_of_active_after}",
                {"outside_active_chapters": out_of_active_after},
            )
        return {
            "status": "OK",
            "operation": "batch.reduce-staging",
            "check_only": True,
            "verification_level": "SCHEMA_AND_STRUCTURAL_ONLY_NOT_SEMANTIC_PASS",
            "stage": stage,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "authority_version": live_auth_ver,
            "pin_provenance": pin_provenance,
            "unpinned_inputs": unpinned_inputs,
            "input_files": input_rel_labels,
            "input_sha256s": input_sha256s,
            "covered_scope": out_doc["covered_scope"],
            "covered_scope_count": len(out_doc["covered_scope"]),
            "findings_count": len(parsed_findings),
            "chapter_done_count": len(chapter_done_records),
            "radar_keep_count": len(radar_keep_records),
            "task_result_count": len(task_results),
            "missing_terminal_files": missing_terminal_files,
            "tool_obligations_checked": tool_obligations_checked,
            "summary": out_doc["summary"],
        }

    assert out_p is not None
    with c.novel_commit_lock(nd, op="reduce_staging"):
        _assert_dir_not_blind_or_corrupt_manifest(out_p.parent, staging_root, "reduce-staging")
        live_auth_ver, mg_sha, rdr_sha = _verify_live_pins()
        out_doc["authority_version"] = live_auth_ver
        out_doc["unpinned_inputs"] = unpinned_inputs
        if stage == "w2":
            out_doc["authority_sha256"] = mg_sha
            out_doc["provisional_handoff"]["authority_sha256"] = mg_sha
        else:
            out_doc["reader_sha256"] = rdr_sha
            out_doc["wave_hints_handoff"]["authority_version"] = live_auth_ver
            out_doc["wave_hints_handoff"]["reader_sha256"] = rdr_sha
        out_sha = c.atomic_write_bytes(out_p, _dump_compact_json_bytes(out_doc), allowed_root=nd)
    out_rel = out_p.resolve().relative_to(staging_real).as_posix()
    return {
        "status": "OK",
        "operation": "batch.reduce-staging",
        "stage": stage,
        "novel_id": args.novel,
        "batch_id": args.batch,
        "out": out_rel,
        "out_sha256": out_sha,
        "pin_provenance": pin_provenance,
        "summary": out_doc["summary"],
        "covered_scope": out_doc["covered_scope"],
        "missing_terminal_files": missing_terminal_files,
    }


def cmd_diff_master(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="diff_master"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        mg_live = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        live_aliases_by_cid: dict[str, set[str]] = {}
        for lt in mg_live.get("terms", []):
            cid_k = str(lt.get("canonical_id") or "")
            if cid_k:
                live_aliases_by_cid[cid_k] = {
                    str(tok)
                    for tok in ([lt.get("source", "")] + list(lt.get("source_variants") or []))
                    if str(tok).strip()
                }
        live_ver = c.get_live_authority_version(nd)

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
                for s in c.parse_chapters_from_bytes(
                    c.read_bytes_strict(bd / "SOURCE_CLEAN.txt"),
                    profile["chapter_heading_regex"],
                    false_heading_guards=profile.get("false_heading_guards", []),
                    dialogue_openers=c.get_dialogue_openers(profile),
                )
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
                        if tfile in {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md", "NOVEL_PROFILE.json"}:
                            affected = True
                        elif tfile == "MASTER_GLOSSARY.json":
                            tok_pool: set[str] = set()
                            for raw_tok in (
                                [chg.get("source")]
                                + list(chg.get("aliases") or [])
                                + list(chg.get("old_aliases") or [])
                                + list(chg.get("source_variants") or [])
                            ):
                                if isinstance(raw_tok, str) and raw_tok.strip():
                                    tok_pool.add(raw_tok)
                            cid_k = str(chg.get("canonical_id") or "")
                            if cid_k and cid_k in live_aliases_by_cid:
                                tok_pool.update(live_aliases_by_cid[cid_k])
                            if not ch_text or not tok_pool or any(tok in ch_text for tok in tok_pool):
                                affected = True
                        elif tfile == "NEGATIVE_KEEP.jsonl":
                            nk_ch = chg.get("chapter_id")
                            if nk_ch is None or str(chg.get("scope") or "") == "global" or int(nk_ch) == ch:
                                affected = True
                        elif tfile == "CHAPTER_MAP.csv":
                            c_ch = chg.get("canonical_chapter")
                            if c_ch is None or int(c_ch) == ch:
                                affected = True
                        elif tfile == "ISSUES_AND_LESSONS.csv":
                            pass
                        else:
                            affected = True
            if affected and ch_entry["state"] in {"verified", "spot_checked"}:
                ch_entry["state"] = "stale"
                stale_marked.append(ch)
            elif not affected and ch_entry["state"] != "stale":
                ch_entry["reviewed_authority_version"] = live_ver

        if stale_marked:
            bstate["lifecycle_flags"]["release_ready"] = False
            bstate["lifecycle_flags"]["semantic_verified"] = False
            if bstate.get("current_gate") == "A51_PASS":
                bstate["current_gate"] = "STALE_AFTER_AUTHORITY_DIFF"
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


def _parse_receipt_chapters(raw_chs: Any, err_code: str) -> set[int]:
    if isinstance(raw_chs, str) and raw_chs.strip():
        rs, re_ = c.parse_range_expr(raw_chs.strip())
        return set(range(rs, re_ + 1))
    if isinstance(raw_chs, list) and raw_chs:
        out: set[int] = set()
        for item in raw_chs:
            if isinstance(item, int) and not isinstance(item, bool) and item >= 1:
                out.add(item)
            else:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, err_code, f"Receipt chapters[] must contain positive integers, got {item!r}.")
        return out
    raise c.UNTWError(c.EXIT_GATE_BLOCKED, err_code, "Receipt must bind non-empty 'chapters' list or range expression.")


def _verify_scoped_hold_receipt(
    rcpt: Any,
    *,
    novel_id: str,
    edition_id: str,
    batch_id: str,
    requested_chapters: list[int],
    err_code: str,
) -> None:
    if (
        not isinstance(rcpt, dict)
        or rcpt.get("approved") is not True
        or rcpt.get("batch_id") != batch_id
        or str(rcpt.get("novel_id", "")).casefold() != novel_id.casefold()
        or str(rcpt.get("edition_id", "")).casefold() != edition_id.casefold()
    ):
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            err_code,
            "Receipt must have approved=true and bind exact novel_id, edition_id, and batch_id.",
        )
    allowed_chs = _parse_receipt_chapters(rcpt.get("chapters"), err_code)
    missing = [ch for ch in requested_chapters if ch not in allowed_chs]
    if missing:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            err_code,
            f"Receipt chapters {sorted(allowed_chs)} do not cover requested chapter(s) {missing}.",
        )


def cmd_mark_hold(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    s_ch, e_ch = c.parse_range_expr(args.chapters)
    req_chs = list(range(s_ch, e_ch + 1))
    reason = str(getattr(args, "reason", None) or "").strip()
    if not reason:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HOLD_REASON_REQUIRED", "mark-hold requires non-empty --reason.")

    with c.novel_commit_lock(nd, op="mark_hold"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        active_set = set(bstate["active_chapters"])
        cmap = c.load_chapter_map(nd)
        posted_rows = c.posted_chapters_for_edition(cmap, bstate["edition_id"])
        posted_in_batch = set(bstate.get("chapters_posted", []))
        for ch in req_chs:
            if ch not in active_set or str(ch) not in bstate.get("chapters", {}):
                raise c.UNTWError(c.EXIT_USAGE, "CHAPTER_NOT_IN_BATCH", f"Chapter {ch} is not in batch {args.batch!r} active_chapters.")
            if ch in posted_rows or ch in posted_in_batch:
                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_HOLD_BLOCKED", f"Cannot HOLD already-POSTED chapter {ch}.")
        holds = set(bstate["chapters_hold"])
        for ch in req_chs:
            holds.add(ch)
            bstate["chapters"][str(ch)]["state"] = "hold"
            bstate["chapters"][str(ch)]["hold_receipt_ref"] = f"reason:{reason}"
        bstate["chapters_hold"] = sorted(holds)
        bstate["releasable_chapters"] = [ch for ch in bstate["active_chapters"] if ch not in holds]
        bstate["lifecycle_flags"]["release_ready"] = False
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="mark_hold",
        )
    return {"status": "OK", "chapters_hold": bstate["chapters_hold"], "releasable_chapters": bstate["releasable_chapters"], "reason": reason}


def cmd_unhold(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    s_ch, e_ch = c.parse_range_expr(args.chapters)
    req_chs = list(range(s_ch, e_ch + 1))
    reason = str(getattr(args, "reason", None) or "").strip()

    with c.novel_commit_lock(nd, op="unhold"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        if not reason:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "UNHOLD_REASON_REQUIRED", "unhold requires non-empty --reason.")
        active_set = set(bstate["active_chapters"])
        cmap = c.load_chapter_map(nd)
        posted_rows = c.posted_chapters_for_edition(cmap, bstate["edition_id"])
        posted_in_batch = set(bstate.get("chapters_posted", []))
        holds = set(bstate["chapters_hold"])
        unheld: list[int] = []
        for ch in req_chs:
            if ch not in active_set or str(ch) not in bstate.get("chapters", {}):
                raise c.UNTWError(c.EXIT_USAGE, "CHAPTER_NOT_IN_BATCH", f"Chapter {ch} not in active_chapters.")
            if ch in holds:
                if ch in posted_rows or ch in posted_in_batch:
                    raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_UNHOLD_BLOCKED", f"Cannot unhold already-POSTED chapter {ch}.")
                holds.remove(ch)
                unheld.append(ch)
                bstate["chapters"][str(ch)]["state"] = "stale"
                bstate["chapters"][str(ch)]["hold_receipt_ref"] = None
        if not unheld:
            return {
                "status": "NOOP",
                "unheld_chapters": [],
                "chapters_hold": bstate["chapters_hold"],
                "releasable_chapters": bstate["releasable_chapters"],
                "reason": reason,
            }
        bstate["chapters_hold"] = sorted(holds)
        bstate["releasable_chapters"] = [ch for ch in bstate["active_chapters"] if ch not in holds]
        bstate["lifecycle_flags"]["release_ready"] = False
        bstate["lifecycle_flags"]["semantic_verified"] = False
        bstate["updated_at"] = c.utc_now_iso()
        c.run_wal_transaction(
            nd,
            bd / "history",
            [(bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))],
            op_name="unhold",
        )
    return {
        "status": "OK",
        "unheld_chapters": unheld,
        "chapters_hold": bstate["chapters_hold"],
        "releasable_chapters": bstate["releasable_chapters"],
        "reason": reason,
    }


def cmd_render_gate_report(args: Any, workspace: Path) -> dict[str, Any]:
    """Render 2-tier Clean-Front Markdown Gate Report + sidecar JSON manifest with strict post-render parity verification (G09)."""
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch) if getattr(args, "batch", None) else None
    in_p = c.check_input_path(args.input, workspace, novel_id=args.novel, allowed_root=nd)
    out_md_raw = c.check_input_path(args.out_md, workspace, novel_id=args.novel, allowed_root=nd)
    out_md = c.assert_safe_report_output(out_md_raw, nd, forbidden_paths=(in_p,))
    if getattr(args, "out_manifest", None):
        out_man_raw = c.check_input_path(args.out_manifest, workspace, novel_id=args.novel, allowed_root=nd)
    else:
        out_man_raw = c.check_input_path(out_md.with_suffix(".manifest.json"), workspace, novel_id=args.novel, allowed_root=nd)
    out_manifest = c.assert_safe_report_output(out_man_raw, nd, forbidden_paths=(in_p, out_md))

    in_bytes = c.read_bytes_strict(in_p)
    in_sha = c.sha256_bytes(in_bytes)
    try:
        in_text = in_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise c.UNTWError(c.EXIT_IO, "INVALID_UTF8", f"Non-UTF-8 gate report input {in_p}: {exc}") from exc
    payload = vs.strict_json_loads(in_text)
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_GATE_REPORT_INPUT", "Input JSON must be an object with items[].")
    items = payload["items"]
    title = " ".join(str(getattr(args, "title", None) or payload.get("title") or f"CEO Gate Decision Report — {args.novel}").splitlines()).strip()
    if not title:
        title = f"CEO Gate Decision Report — {args.novel}"

    # Validate clean-front input requirements first and verify lossless ID/verbatim fields
    clean_items: list[dict[str, str]] = []
    for idx, it in enumerate(items):
        if not isinstance(it, dict):
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_GATE_REPORT_INPUT", f"items[{idx}] must be an object.")
        fid = str(it.get("id", "")).strip()
        if not fid:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_GATE_REPORT_INPUT", f"items[{idx}] missing required non-empty id.")
        decision = str(it.get("decision", it.get("action", "REVIEW")))
        before_txt = str(it.get("before", ""))
        after_txt = str(it.get("after", ""))
        reason_txt = str(it.get("reason", ""))
        chapter_lbl = str(it.get("chapter_id", it.get("chapter", "-")))
        clean_items.append(
            {
                "id": fid,
                "chapter": chapter_lbl,
                "decision": decision,
                "before": before_txt,
                "after": after_txt,
                "reason": reason_txt,
            }
        )

    manifest_uri = out_manifest.resolve().as_uri()
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Novel:** `{args.novel}`" + (f" | **Batch:** `{args.batch}`" if bd else ""),
        f"- **Items Reviewed:** `{len(clean_items)}` (Full lossless details below; veto remains with the CEO on every ID)",
        f"- **Machine Sidecar & Digests:** [{out_manifest.name}]({manifest_uri})",
        "",
        "| ID | Chapter | Decision | Reason |",
        "|---|---|---|---|",
    ]
    for ci in clean_items:
        r_cell = ci["reason"].replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")
        lines.append(f"| `{ci['id']}` | {ci['chapter']} | {ci['decision']} | {r_cell} |")

    def _backtick_fence(payload_txt: str) -> str:
        longest = max((len(m.group(0)) for m in re.finditer(r"`+", payload_txt)), default=0)
        return "`" * max(3, longest + 1)

    record_blocks: list[str] = []
    non_verbatim_lines: list[str] = list(lines)
    lines.extend(["", "## Full Verbatim Records", ""])
    non_verbatim_lines.extend(["", "## Full Verbatim Records", ""])
    for ci in clean_items:
        f_before = _backtick_fence(ci["before"])
        f_after = _backtick_fence(ci["after"])
        hdr_line = f"### {ci['id']} (Chapter {ci['chapter']} — {ci['decision']})"
        rsn_line = f"- **Reason:** {ci['reason']}"
        rec_lines = [
            hdr_line,
            rsn_line,
            "- **Before:**",
            f"{f_before}text",
            ci["before"],
            f_before,
            "- **After:**",
            f"{f_after}text",
            ci["after"],
            f_after,
            "",
        ]
        record_blocks.append("\n".join(rec_lines))
        lines.extend(rec_lines)
        non_verbatim_lines.extend([hdr_line, rsn_line])

    md_text = "\n".join(lines).rstrip() + "\n"
    md_bytes = md_text.encode("utf-8")

    # Deterministic Post-Render Parity & Clean-Front Verifier (before committing).
    # Scan ONLY renderer-owned non-verbatim lines (exempting ONLY rendered before/after verbatim blocks,
    # immune to Markdown fence spoofing via title/reason newlines or indentation).
    front_prose = "\n".join(non_verbatim_lines)
    if _HEX64_IN_PROSE_RE.search(front_prose) or _RAW_TELEMETRY_FRONT_RE.search(front_prose):
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "GATE_REPORT_DIRTY_FRONT",
            "Rendered Markdown clean front must NOT expose raw 64-hex digests or raw byte telemetry.",
        )
    pre_pos = 0
    for ci, rec_block in zip(clean_items, record_blocks):
        rec_trimmed = rec_block.rstrip("\n")
        idx = md_text.find(rec_trimmed, pre_pos)
        if idx == -1 or (ci["reason"] and ci["reason"] not in rec_trimmed):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "GATE_REPORT_PARITY_MISMATCH",
                f"Post-render check failed: verbatim ordered record missing for ID {ci['id']!r}.",
            )
        pre_pos = idx + len(rec_trimmed)

    c.atomic_write_bytes(out_md, md_bytes, allowed_root=nd)
    readback_md = c.read_utf8_strict(out_md)
    rb_pos = 0
    for ci, rec_block in zip(clean_items, record_blocks):
        rec_trimmed = rec_block.rstrip("\n")
        idx = readback_md.find(rec_trimmed, rb_pos)
        if idx == -1 or (ci["reason"] and ci["reason"] not in rec_trimmed):
            raise c.UNTWError(c.EXIT_CONFLICT, "GATE_REPORT_PARITY_MISMATCH", f"Disk readback parity failed for ordered ID {ci['id']!r}.")
        rb_pos = idx + len(rec_trimmed)

    manifest_doc = {
        "schema_version": 1,
        "novel_id": args.novel,
        "batch_id": args.batch if bd else None,
        "input_path": str(in_p),
        "input_sha256": in_sha,
        "report_md_path": str(out_md),
        "report_md_sha256": c.sha256_bytes(md_bytes),
        "item_count": len(clean_items),
        "item_ids": [ci["id"] for ci in clean_items],
        "parity_verified": True,
        "clean_front_verified": True,
        "generated_at": c.utc_now_iso(),
    }
    c.atomic_write_json(out_manifest, manifest_doc, allowed_root=nd)
    return {
        "status": "OK",
        "out_md": str(out_md),
        "out_manifest": str(out_manifest),
        "item_count": len(clean_items),
        "parity_verified": True,
        "clean_front_verified": True,
    }


def cmd_w3_record(args: Any, workspace: Path) -> dict[str, Any]:
    """G08 explicit W3 chunk outcome recorder (stale attempt/generation safe, atomic WAL)."""
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="w3_record"):
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        c.require_verified_w2_delivery(bstate, args.batch)
        active_gen = int(bstate.get("w3_lane_generation", 1))
        if int(args.lane_generation) != active_gen:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_ATTEMPT_REJECTED",
                f"lane_generation {args.lane_generation} != active w3_lane_generation {active_gen}.",
            )
        chunk_obj = next((x for x in bstate.get("w3_chunks", []) if x["chunk_id"] == args.chunk), None)
        if chunk_obj is None:
            raise c.UNTWError(c.EXIT_USAGE, "CHUNK_NOT_FOUND", f"Unknown chunk_id: {args.chunk!r}")
        if int(chunk_obj.get("attempt_id", 0)) != int(args.attempt_id):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "STALE_ATTEMPT_REJECTED",
                f"Chunk {args.chunk!r} active attempt is {chunk_obj.get('attempt_id')}; got {args.attempt_id}.",
            )
        if getattr(args, "input_pack_sha", None):
            pinned_pack = chunk_obj.get("input_pack_sha256")
            if pinned_pack and pinned_pack.lower() != str(args.input_pack_sha).strip().lower():
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INPUT_PACK_SHA_MISMATCH",
                    f"input_pack_sha {args.input_pack_sha!r} does not match pinned {pinned_pack!r}.",
                )
        w3_dir = bd / "staging" / "w3_chunks"
        if args.status == "validated":
            from core.workflow.helpers import integrity as _int_mod

            profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
            val_res, _ = _int_mod._run_validate_w3_chunk_impl(nd, bd, profile, bstate, mg, args)
            live_out_sha = str(val_res["output_sha256"])
            if args.output_sha and live_out_sha != str(args.output_sha).strip().lower():
                raise c.UNTWError(c.EXIT_CONFLICT, "OUTPUT_SHA_MISMATCH", f"Live output SHA {live_out_sha} != {args.output_sha}.")
            if chunk_obj.get("output_sha256") != live_out_sha or chunk_obj.get("newterms_sha256") != val_res["newterms_sha256"]:
                bstate["w3_merged_raw0_sha"] = None
            chunk_obj["output_sha256"] = live_out_sha
            chunk_obj["newterms_sha256"] = val_res["newterms_sha256"]
        else:
            tr_rel_failed: str | None = None
            if getattr(args, "task_result", None):
                tr_p = c.check_input_path(args.task_result, workspace, novel_id=args.novel, allowed_root=bd / "staging")
                tr_doc = c.load_json_validated(tr_p, "TASK_RESULT")
                if tr_doc.get("role") != "w3-chunk-translator":
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "INVALID_TASK_RESULT_ROLE",
                        f"Expected TASK_RESULT role 'w3-chunk-translator', got {tr_doc.get('role')!r}.",
                    )
                tr_rel_failed = tr_p.relative_to(Path(os.path.realpath(bd))).as_posix()
            cur_st = str(chunk_obj.get("status") or "")
            if cur_st == "failed":
                return {
                    "status": "NOOP",
                    "chunk_id": args.chunk,
                    "attempt_id": int(args.attempt_id),
                    "lane_generation": active_gen,
                    "chunk_status": "failed",
                }
            if cur_st != "claimed":
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "CHUNK_NOT_CLAIMED",
                    f"Cannot record chunk {args.chunk!r} as 'failed' from status {cur_st!r}; only 'claimed' chunks may transition to 'failed'.",
                )
            bstate["w3_merged_raw0_sha"] = None
            if tr_rel_failed is not None:
                chunk_obj["task_result_relpath"] = tr_rel_failed
        chunk_obj["status"] = args.status
        if args.status == "validated" and getattr(args, "task_result", None):
            tr_p = c.check_input_path(args.task_result, workspace, novel_id=args.novel, allowed_root=bd / "staging")
            tr_doc = c.load_json_validated(tr_p, "TASK_RESULT")
            if tr_doc.get("role") != "w3-chunk-translator":
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "INVALID_TASK_RESULT_ROLE",
                    f"Expected TASK_RESULT role 'w3-chunk-translator', got {tr_doc.get('role')!r}.",
                )
            chunk_obj["task_result_relpath"] = tr_p.relative_to(Path(os.path.realpath(bd))).as_posix()
        if getattr(args, "session_ref", None):
            sref = str(args.session_ref).strip()
            if sref:
                chunk_obj["worker_session_ref"] = sref
                sessions = list(bstate.get("w3_translator_sessions") or [])
                if sref not in sessions:
                    sessions.append(sref)
                    bstate["w3_translator_sessions"] = sessions
        bstate["updated_at"] = c.utc_now_iso()
        manifest_path = w3_dir / "W3_MANIFEST.json"
        manifest = vs.strict_json_loads(c.read_utf8_strict(manifest_path)) if manifest_path.is_file() else {"schema_version": 1}
        manifest["chunks"] = bstate["w3_chunks"]
        manifest["updated_at"] = bstate["updated_at"]
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (manifest_path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="w3_record",
        )
    return {"status": "OK", "chunk_id": args.chunk, "attempt_id": int(args.attempt_id), "lane_generation": active_gen, "chunk_status": args.status}


_NON_BLIND_STRIP_KEYS = frozenset({
    "translator_note", "self_review", "blind_reader_note", "rationale", "fixer_note", "model_name", "author_opinion",
})
_BLIND_ITEM_ALLOWLIST = frozenset({
    "finding_id", "item_id", "id", "chapter_id", "line", "coord_mode", "anchor", "anchor_ref",
    "category", "issue_type", "blocking_level", "source_term", "source", "raw0", "reader",
    "candidate_target", "scene_context", "context", "snippet", "ceo_lock", "negative_keep",
    "band", "raw0_same_as_reader", "scene_cluster_id", "input_sha256", "reader_readback_sha",
    "risk_flags", "family_id", "sensitive_keep", "w3_seam", "negative_space_sample",
})


def cmd_build_review_pkg(args: Any, workspace: Path) -> dict[str, Any]:
    """Port P12/R03-09: assemble blind, scene-clustered, compact W4 Independent QA wave packages."""
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    max_conc = int(getattr(args, "max_concurrent", 1))
    req_topo_pre = str(getattr(args, "review_topology", "auto") or "auto")
    exp_rev_pre = getattr(args, "expected_reviewers", None)
    if req_topo_pre in {"redteam", "disjoint"} or (exp_rev_pre is not None and int(exp_rev_pre) >= 2) or max_conc >= 2:
        raise c.UNTWError(
            c.EXIT_USAGE,
            "QA2_RETIRED",
            "QA2 / dual-reviewer topologies (redteam/disjoint/expected_reviewers=2/max_concurrent=2) are retired (F08); use 1 Independent QA (--review-topology auto|single|serial, --expected-reviewers 1, --max-concurrent 1). Historical QA2 receipts remain read-only compatible in check-a51.",
        )
    if max_conc != 1:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_MAX_CONCURRENT", f"--max-concurrent must be 1, got {max_conc}.")
    bstate_brp = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    if bstate_brp.get("qa_mode") == "light_mode" or bstate_brp.get("independent_qa_enabled") is False:
        raise c.UNTWError(
            c.EXIT_GATE_BLOCKED,
            "INDEPENDENT_QA_DISABLED",
            f"Batch {args.batch} has Independent QA OFF (qa_mode={bstate_brp.get('qa_mode')!r}, independent_qa_enabled={bstate_brp.get('independent_qa_enabled')!r}); refusing to build Independent QA review package.",
        )
    wave_max_items = int(getattr(args, "wave_max_items", 120))
    wave_max_bytes = int(getattr(args, "wave_max_bytes", 180000))
    scene_radius = int(getattr(args, "scene_radius", 2))
    if wave_max_items < 1 or wave_max_bytes < 512 or scene_radius < 0:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_REVIEW_PKG_BUDGET", "Wave budgets must be positive and scene-radius >= 0.")

    items_path = c.check_input_path(args.items, workspace, novel_id=args.novel, allowed_root=nd)
    raw_txt = c.read_utf8_strict(items_path)
    items_sha = c.sha256_bytes(raw_txt.encode("utf-8"))
    if items_path.suffix.lower() == ".jsonl":
        raw_items = [vs.strict_json_loads(ln) for ln in raw_txt.splitlines() if ln.strip()]
    else:
        parsed = vs.strict_json_loads(raw_txt)
        if isinstance(parsed, list):
            raw_items = parsed
        elif isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
            raw_items = parsed["items"]
        else:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_REVIEW_ITEMS",
                "Review items file must be a JSON array, JSONL of objects, or {\"items\": [...]}.",
            )
    for idx_chk, it_chk in enumerate(raw_items):
        if not isinstance(it_chk, dict):
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_REVIEW_ITEMS",
                f"Review item at index {idx_chk} must be a JSON object (got {type(it_chk).__name__}).",
            )

    out_dir = c.check_input_path(args.out_dir, workspace, novel_id=args.novel, allowed_root=bd / "staging")
    out_dir.mkdir(parents=True, exist_ok=True)

    cleaned: list[dict[str, Any]] = []
    touched_chs: set[int] = set()
    ref_sources: set[str] = set()
    def _sanitize_blind_val(val: Any) -> Any:
        if val is None or isinstance(val, (bool, int, float, str)):
            return val
        if isinstance(val, list):
            return [_sanitize_blind_val(x) for x in val if not isinstance(x, dict) or any(k in _BLIND_ITEM_ALLOWLIST for k in x)]
        if isinstance(val, dict):
            return {
                k: _sanitize_blind_val(v)
                for k, v in val.items()
                if k in _BLIND_ITEM_ALLOWLIST and k not in _NON_BLIND_STRIP_KEYS
            }
        return str(val)

    for idx, it in enumerate(raw_items, start=1):
        if not isinstance(it, dict):
            continue
        row = {
            k: _sanitize_blind_val(v)
            for k, v in it.items()
            if k in _BLIND_ITEM_ALLOWLIST and k not in _NON_BLIND_STRIP_KEYS
        }
        if "raw0" in row and "reader" in row and row["raw0"] == row["reader"]:
            row.pop("raw0")
            row["raw0_same_as_reader"] = True
        cat = str(row.get("category") or row.get("issue_type") or "").casefold()
        is_h = row.get("ceo_lock") is True or row.get("negative_keep") is True or str(row.get("blocking_level") or "") == "A" or cat in {"polysemy", "pronoun", "title"}
        row["band"] = "H" if is_h else "M"
        ch_v = row.get("chapter_id")
        if vs.is_strict_int(ch_v):
            touched_chs.add(ch_v)
        if isinstance(row.get("source_term"), str) and row["source_term"].strip():
            ref_sources.add(row["source_term"].strip())
        if not any(k in row for k in ("finding_id", "item_id", "id")):
            row["item_id"] = f"PKG_{idx:04d}"
        cleaned.append(row)

    by_ch: dict[int, list[dict[str, Any]]] = {}
    for it in cleaned:
        ck = it["chapter_id"] if vs.is_strict_int(it.get("chapter_id")) else 0
        by_ch.setdefault(ck, []).append(it)
    for ck, ch_items in sorted(by_ch.items()):
        ch_items.sort(key=lambda x: (int(x["line"]) if vs.is_strict_int(x.get("line")) else 0, str(x.get("finding_id") or x.get("item_id") or x.get("id") or "")))
        c_idx = 0
        prev_ln: int | None = None
        for it in ch_items:
            ln_v = int(it["line"]) if vs.is_strict_int(it.get("line")) else None
            if prev_ln is None or ln_v is None or abs(ln_v - prev_ln) > scene_radius:
                c_idx += 1
            it["scene_cluster_id"] = f"ch{ck}_sc{c_idx:03d}"
            if ln_v is not None:
                prev_ln = ln_v

    requested_scope = str(getattr(args, "authority_scope", "scene") or "scene")
    if requested_scope not in {"scene", "chapter"}:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_AUTHORITY_SCOPE", f"--authority-scope must be scene or chapter, got {requested_scope!r}")
    effective_scope = requested_scope
    scope_fallback_reason: str | None = None
    if requested_scope == "scene":
        if not cleaned or any(not vs.is_strict_int(it.get("line")) for it in cleaned):
            effective_scope = "chapter"
            scope_fallback_reason = "missing_item_line_coordinates"

    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    bstate_pkg: dict[str, Any] = {}
    with contextlib.suppress(c.UNTWError, OSError):
        bstate_pkg = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    openers = c.get_dialogue_openers(profile)
    num_re = c.get_target_number_regex(profile)

    item_text_parts: list[str] = []
    for it in cleaned:
        for tk in ("source_term", "source", "raw0", "reader", "before", "after", "anchor", "context", "excerpt", "quote"):
            tv = it.get(tk)
            if isinstance(tv, str) and tv.strip():
                item_text_parts.append(tv)

    src_spans_map: dict[int, c.ChapterSpan] = {}
    rdr_spans_map: dict[int, c.ChapterSpan] = {}
    rdr_all_lines: list[str] = []
    src_p = c.assert_no_junction_escape(bd / "SOURCE_CLEAN.txt", bd)
    rdr_p = c.assert_no_junction_escape(bd / "Reader_CURRENT.txt", bd)
    if src_p.is_file():
        for sp in c.parse_chapters_from_bytes(
            c.read_bytes_strict(src_p),
            profile["chapter_heading_regex"],
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=openers,
        ):
            if sp.chapter_num in touched_chs:
                src_spans_map[sp.chapter_num] = sp
    if rdr_p.is_file():
        rdr_raw = c.read_bytes_strict(rdr_p)
        rdr_all_lines = rdr_raw.decode("utf-8", errors="strict").splitlines()
        for sp in c.parse_chapters_from_bytes(
            rdr_raw,
            c.get_target_heading_regex(profile),
            dialogue_openers=openers,
            target_number_regex=num_re,
        ):
            if sp.chapter_num in touched_chs:
                rdr_spans_map[sp.chapter_num] = sp

    if src_p.is_file() and touched_chs:
        missing_src_chs = sorted(ch_k for ch_k in touched_chs if ch_k not in src_spans_map)
        if missing_src_chs:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "MISSING_SOURCE_CHAPTER_SPAN",
                f"SOURCE_CLEAN.txt missing required chapter span(s) {missing_src_chs} for review package.",
            )

    if effective_scope == "scene" and touched_chs:
        if any(ch_k not in rdr_spans_map for ch_k in touched_chs):
            effective_scope = "chapter"
            scope_fallback_reason = "missing_chapter_slices"
        else:
            for ch_k in sorted(touched_chs):
                r_sp_chk = rdr_spans_map[ch_k]
                r_end_ln = r_sp_chk.start_line + max(1, len(r_sp_chk.normalized_text.splitlines())) - 1
                for it_chk in by_ch.get(ch_k, []):
                    ln_chk = int(it_chk["line"])
                    if not (r_sp_chk.start_line <= ln_chk <= r_end_ln):
                        effective_scope = "chapter"
                        scope_fallback_reason = "item_line_out_of_chapter_range"
                        break
                if effective_scope != "scene":
                    break

    combined_parts: list[str] = list(item_text_parts)
    full_src_parts: list[str] = []
    if effective_scope == "scene":
        para_pad = max(scene_radius, 2)
        for ch_k in sorted(touched_chs):
            ch_items = by_ch.get(ch_k, [])
            r_sp = rdr_spans_map.get(ch_k)
            s_sp = src_spans_map.get(ch_k)
            r_para_ratios: list[float] = []
            r_char_ratios: list[float] = []
            r_ne_count = 0
            if r_sp is not None:
                r_lines = r_sp.normalized_text.splitlines()
                r_end_ln = r_sp.start_line + max(1, len(r_lines)) - 1
                if r_lines:
                    combined_parts.append(r_lines[0])
                r_body = r_lines[1:]
                r_ne_idx = [i for i, ln in enumerate(r_body) if ln.strip()]
                r_ne_count = len(r_ne_idx)
                r_cum_chars: list[int] = []
                r_tot_chars = 0
                for idx_ne in r_ne_idx:
                    r_tot_chars += len(r_body[idx_ne].strip())
                    r_cum_chars.append(r_tot_chars)
                picked_r: set[int] = set()
                body_start_abs = r_sp.start_line + 1
                for it in ch_items:
                    ln_abs = int(it["line"])
                    rel_idx = max(0, min(len(r_body) - 1, ln_abs - body_start_abs)) if r_body else 0
                    if r_ne_idx:
                        ne_pos = min(range(len(r_ne_idx)), key=lambda k: abs(r_ne_idx[k] - rel_idx))
                        r_para_ratios.append(ne_pos / max(1, len(r_ne_idx) - 1) if len(r_ne_idx) > 1 else 0.0)
                        if r_tot_chars > 0:
                            r_char_ratios.append(r_cum_chars[ne_pos] / r_tot_chars)
                        for k in range(max(0, ne_pos - para_pad), min(len(r_ne_idx) - 1, ne_pos + para_pad) + 1):
                            picked_r.add(r_ne_idx[k])
                    for off in range(-scene_radius, scene_radius + 1):
                        cand_abs = ln_abs + off
                        if 1 <= cand_abs <= len(rdr_all_lines) and r_sp.start_line <= cand_abs <= r_end_ln:
                            combined_parts.append(rdr_all_lines[cand_abs - 1])
                for li in sorted(picked_r):
                    combined_parts.append(r_body[li])
            if s_sp is not None:
                full_src_parts.append(s_sp.normalized_text)
                s_lines = s_sp.normalized_text.splitlines()
                if s_lines:
                    combined_parts.append(s_lines[0])
                s_body = s_lines[1:]
                s_ne_idx = [i for i, ln in enumerate(s_body) if ln.strip()]
                para_aligned = (
                    r_ne_count > 0
                    and len(s_ne_idx) > 0
                    and abs(len(s_ne_idx) - r_ne_count) <= max(2, int(0.15 * max(1, len(s_ne_idx))))
                )
                if not para_aligned or not r_para_ratios or len(s_ne_idx) <= (2 * (para_pad + 2) + 1):
                    combined_parts.append("\n".join(s_body))
                else:
                    s_cum_chars: list[int] = []
                    s_tot_chars = 0
                    for idx_ne in s_ne_idx:
                        s_tot_chars += len(s_body[idx_ne].strip())
                        s_cum_chars.append(s_tot_chars)
                    picked_s: set[int] = set()
                    s_pad = para_pad + 2
                    for ratio in r_para_ratios:
                        s_pos = int(round(ratio * max(0, len(s_ne_idx) - 1)))
                        for k in range(max(0, s_pos - s_pad), min(len(s_ne_idx) - 1, s_pos + s_pad) + 1):
                            picked_s.add(s_ne_idx[k])
                    if s_tot_chars > 0:
                        for cratio in r_char_ratios:
                            target_c = cratio * s_tot_chars
                            c_pos = min(range(len(s_cum_chars)), key=lambda k: abs(s_cum_chars[k] - target_c))
                            for k in range(max(0, c_pos - s_pad), min(len(s_ne_idx) - 1, c_pos + s_pad) + 1):
                                picked_s.add(s_ne_idx[k])
                    for li in sorted(picked_s):
                        combined_parts.append(s_body[li])
    else:
        for ch_k in sorted(touched_chs):
            if ch_k in src_spans_map:
                full_src_parts.append(src_spans_map[ch_k].normalized_text)
                combined_parts.append(src_spans_map[ch_k].normalized_text)
            if ch_k in rdr_spans_map:
                combined_parts.append(rdr_spans_map[ch_k].normalized_text)

    combined_txt = "\n".join(combined_parts)
    combined_txt_cf = combined_txt.casefold()
    full_src_txt = "\n".join(full_src_parts)
    ref_sources_cf = {rs.casefold() for rs in ref_sources}

    compact_terms: list[dict[str, Any]] = []
    for t in mg.get("terms", []):
        if not isinstance(t, dict):
            continue
        vars_t = [str(t.get("source") or "").strip()] + [str(x).strip() for x in (t.get("source_variants") or [])]
        vars_t = [v for v in vars_t if v]
        tgt_t = str(t.get("target") or "").strip()
        is_ceo_lock = str(t.get("target_lock") or "") == "ceo_lock"
        src_hit = any(
            v in ref_sources
            or (combined_txt and v in combined_txt)
            or (is_ceo_lock and full_src_txt and v in full_src_txt)
            for v in vars_t
        )
        tgt_hit = bool(tgt_t) and (
            tgt_t.casefold() in ref_sources_cf
            or (combined_txt_cf and tgt_t.casefold() in combined_txt_cf)
        )
        if src_hit or tgt_hit:
            compact_terms.append(
                {k: t[k] for k in ("canonical_id", "source", "source_variants", "target", "scope", "target_lock", "decision_status", "senses", "remark") if k in t}
            )
    compact_watchlist: list[dict[str, Any]] = []
    for wl in (bstate_pkg.get("w4_watchlist") or []):
        if not isinstance(wl, dict):
            continue
        wl_src = str(wl.get("term_source") or wl.get("term_cn") or "").strip()
        wl_tgt = str(wl.get("expected_target") or "").strip()
        if (
            (wl_src and (wl_src in ref_sources or (combined_txt and wl_src in combined_txt)))
            or (wl_tgt and (wl_tgt.casefold() in ref_sources_cf or (combined_txt_cf and wl_tgt.casefold() in combined_txt_cf)))
        ):
            compact_watchlist.append(wl)

    nk_compact: list[dict[str, Any]] = []
    nk_p = nd / "NEGATIVE_KEEP.jsonl"
    if nk_p.is_file():
        for ln in c.read_utf8_strict(nk_p).splitlines():
            if ln.strip():
                nko = vs.strict_json_loads(ln)
                if nko.get("chapter_id") in touched_chs or (
                    nko.get("scope") in {"batch", "global"}
                    and (
                        not combined_txt
                        or str(nko.get("source_exact") or "") in combined_txt
                        or str(nko.get("source_exact") or "").casefold() in combined_txt_cf
                        or str(nko.get("source_exact") or "") in ref_sources
                    )
                ):
                    nk_compact.append({k: nko[k] for k in ("keep_id", "chapter_id", "scope", "coord_mode", "anchor_ref", "source_exact", "verdict_tag") if k in nko})

    shared_auth_p = out_dir / "shared_authority_compact.json"
    shared_auth_doc = {
        "schema_version": 1,
        "novel_id": args.novel,
        "batch_id": args.batch,
        "authority_scope_requested": requested_scope,
        "authority_scope_effective": effective_scope,
        "authority_scope_fallback_reason": scope_fallback_reason,
        "touched_chapters": sorted(touched_chs),
        "terms": compact_terms,
        "w4_watchlist": compact_watchlist,
        "negative_keep": nk_compact,
    }
    shared_auth_sha = c.atomic_write_bytes(
        shared_auth_p,
        _dump_one_record_per_line_json_bytes(shared_auth_doc),
        allowed_root=nd,
    )

    waves_out: list[dict[str, Any]] = []
    cur_chs: list[int] = []
    cur_items: list[dict[str, Any]] = []

    def _flush_wave() -> None:
        if not cur_items:
            return
        w_idx = len(waves_out) + 1
        fname = f"review_wave_{w_idx:03d}.json"
        w_chs = sorted(ch for ch in cur_chs if ch > 0)
        payload = {
            "schema_version": 1,
            "wave_index": w_idx,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "shared_authority_ref": "shared_authority_compact.json",
            "shared_authority_sha256": shared_auth_sha,
            "chapters": w_chs,
            "item_count": len(cur_items),
            "items": list(cur_items),
        }
        w_bytes = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        w_sha = c.atomic_write_bytes(out_dir / fname, w_bytes, allowed_root=nd)
        waves_out.append({
            "wave_index": w_idx,
            "relpath": fname,
            "sha256": w_sha,
            "review_package_sha256": w_sha,
            "chapters": w_chs,
            "item_count": len(cur_items),
            "bytes": len(w_bytes),
        })

    def _wave_payload_bytes(chs_list: list[int], items_list: list[dict[str, Any]], w_idx_est: int) -> int:
        sample = {
            "schema_version": 1,
            "wave_index": w_idx_est,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "shared_authority_ref": "shared_authority_compact.json",
            "shared_authority_sha256": shared_auth_sha,
            "chapters": sorted(ch for ch in chs_list if ch > 0),
            "item_count": len(items_list),
            "items": items_list,
        }
        return len((json.dumps(sample, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    for ck in sorted(by_ch):
        ch_grp = by_ch[ck]
        for it_sz in ch_grp:
            single_bytes = _wave_payload_bytes([ck], [it_sz], len(waves_out) + 1)
            if single_bytes > wave_max_bytes:
                it_id = str(it_sz.get("finding_id") or it_sz.get("item_id") or it_sz.get("id") or "?")
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "REVIEW_ITEM_EXCEEDS_WAVE_BUDGET",
                    f"Single review item {it_id!r} ({single_bytes} bytes) exceeds --wave-max-bytes ({wave_max_bytes}).",
                )
        # Keep whole chapters together when possible; split by scene cluster/item only if a single chapter exceeds wave limits
        sub_groups: list[list[dict[str, Any]]] = []
        if len(ch_grp) <= wave_max_items and _wave_payload_bytes([ck], ch_grp, len(waves_out) + 1) <= wave_max_bytes:
            sub_groups = [ch_grp]
        else:
            cur_sub: list[dict[str, Any]] = []
            for it in ch_grp:
                cand_sub = cur_sub + [it]
                if cur_sub and (len(cand_sub) > wave_max_items or _wave_payload_bytes([ck], cand_sub, len(waves_out) + 1) > wave_max_bytes):
                    sub_groups.append(cur_sub)
                    cur_sub = [it]
                else:
                    cur_sub = cand_sub
            if cur_sub:
                sub_groups.append(cur_sub)
        for sg in sub_groups:
            cand_chs = cur_chs + ([ck] if ck not in cur_chs else [])
            cand_items = cur_items + sg
            if cur_items and (len(cand_items) > wave_max_items or _wave_payload_bytes(cand_chs, cand_items, len(waves_out) + 1) > wave_max_bytes):
                _flush_wave()
                cur_chs = []
                cur_items = []
            if ck not in cur_chs:
                cur_chs.append(ck)
            cur_items.extend(sg)
    _flush_wave()

    req_topo = str(getattr(args, "review_topology", "auto") or "auto")
    band_h_count = sum(1 for it in cleaned if it.get("band") == "H")
    if req_topo == "serial":
        rec_topo = "1_SERIAL_WAVES"
    elif req_topo == "single":
        rec_topo = "1_SINGLE"
    elif len(waves_out) <= 1:
        rec_topo = "1_SINGLE"
    else:
        rec_topo = "1_SERIAL_WAVES"

    expected_reviewers_val = 1
    dual_review_scope: dict[str, Any] | None = None
    qa2_waves_out: list[dict[str, Any]] = []
    qa2_selected: list[dict[str, Any]] = []
    qa2_total_bytes = 0
    negative_space_manifest: dict[str, Any] | None = None
    neg_ch_raw = getattr(args, "negative_space_chapters", None)
    if neg_ch_raw:
        neg_chs = sorted({int(x.strip()) for x in str(neg_ch_raw).split(",") if x.strip().isdigit()})
        if neg_chs:
            ns_profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            src_fp = c.assert_no_junction_escape(bd / "SOURCE_CLEAN.txt", bd)
            rdr_fp = c.assert_no_junction_escape(bd / "Reader_CURRENT.txt", bd)
            if not src_fp.is_file() or not rdr_fp.is_file():
                raise c.UNTWError(
                    c.EXIT_IO,
                    "NEGATIVE_SPACE_SOURCE_OR_READER_MISSING",
                    "Negative-space probe requires both SOURCE_CLEAN.txt and Reader_CURRENT.txt in batch directory.",
                )
            src_ns = {
                s.chapter_num: s.normalized_text.splitlines()
                for s in c.parse_chapters_from_bytes(
                    c.read_bytes_strict(src_fp),
                    ns_profile["chapter_heading_regex"],
                    false_heading_guards=ns_profile.get("false_heading_guards"),
                )
            }
            rdr_ns = {
                s.chapter_num: s.normalized_text.splitlines()
                for s in c.parse_chapters_from_bytes(
                    c.read_bytes_strict(rdr_fp),
                    c.get_target_heading_regex(ns_profile),
                    false_heading_guards=ns_profile.get("false_heading_guards"),
                )
            }
            ns_samples = []
            for nch in neg_chs:
                s_lines = src_ns.get(nch, [])[:25]
                r_lines = rdr_ns.get(nch, [])[:25]
                if not s_lines or not r_lines:
                    raise c.UNTWError(
                        c.EXIT_IO,
                        "NEGATIVE_SPACE_CHAPTER_MISSING",
                        f"Requested negative-space chapter {nch} missing excerpt in SOURCE_CLEAN.txt or Reader_CURRENT.txt.",
                    )
                ns_samples.append({
                    "chapter_id": nch,
                    "source_excerpt": "\n".join(s_lines),
                    "reader_excerpt": "\n".join(r_lines),
                    "neutral_negative_space": True,
                })
            ns_sha = c.atomic_write_json(
                out_dir / "qa2_negative_space.json",
                {
                    "schema_version": 1,
                    "novel_id": args.novel,
                    "batch_id": args.batch,
                    "purpose": "NEUTRAL_NEGATIVE_SPACE_PROBE",
                    "chapters": neg_chs,
                    "samples": ns_samples,
                },
                allowed_root=nd,
            )
            negative_space_manifest = {
                "relpath": "qa2_negative_space.json",
                "sha256": ns_sha,
                "chapters": neg_chs,
                "sample_count": len(ns_samples),
            }

    manifest_doc: dict[str, Any] = {
        "schema_version": 1,
        "novel_id": args.novel,
        "batch_id": args.batch,
        "source_items_sha256": items_sha,
        "max_concurrent_reviewers": max_conc,
        "recommended_topology": rec_topo,
        "expected_reviewers": expected_reviewers_val,
        "require_phase2a_independent": bool(dual_review_scope and dual_review_scope.get("require_phase2a_independent")),
        "authority_scope_requested": requested_scope,
        "authority_scope_effective": effective_scope,
        "authority_scope_fallback_reason": scope_fallback_reason,
        "shared_authority_compact_sha256": shared_auth_sha,
        "shared_authority_terms_count": len(compact_terms),
        "total_items": len(cleaned),
        "wave_count": len(waves_out),
        "waves": waves_out,
        "generated_at": c.utc_now_iso(),
    }
    if dual_review_scope is not None:
        manifest_doc["dual_review_scope"] = dual_review_scope
        manifest_doc["qa2_total_items"] = len(qa2_selected)
        manifest_doc["qa2_total_bytes"] = qa2_total_bytes
        manifest_doc["qa2_waves"] = qa2_waves_out
    if negative_space_manifest is not None:
        manifest_doc["negative_space_manifest"] = negative_space_manifest
    mf_path = out_dir / "review_pkg_manifest.json"
    mf_sha = c.atomic_write_json(mf_path, manifest_doc, allowed_root=nd)
    return {
        "status": "OK",
        "out_dir": str(out_dir),
        "manifest_path": str(mf_path),
        "manifest_sha256": mf_sha,
        "wave_count": len(waves_out),
        "total_items": len(cleaned),
        "max_concurrent_reviewers": max_conc,
        "recommended_topology": rec_topo,
        "expected_reviewers": expected_reviewers_val,
        "authority_scope_requested": requested_scope,
        "authority_scope_effective": effective_scope,
        "authority_scope_fallback_reason": scope_fallback_reason,
        "shared_authority_compact_sha256": shared_auth_sha,
        "shared_authority_terms_count": len(compact_terms),
        "qa2_total_items": len(qa2_selected),
        "qa2_total_bytes": qa2_total_bytes,
        "qa2_waves": qa2_waves_out,
        "dual_review_scope": dual_review_scope,
        "negative_space_manifest": negative_space_manifest,
        "waves": waves_out,
    }


def compute_term_locus_delta(
    source_text: str,
    old_patterns: list[str],
    candidate_patterns: list[str],
    *,
    max_evidence: int = 50,
) -> dict[str, Any]:
    """LinguaGacha Candidate A: exact position-set delta for root/alias/compound consolidation (multilang)."""
    old_clean = [p for p in dict.fromkeys(str(x).strip() for x in old_patterns if str(x).strip())]
    cand_clean = [p for p in dict.fromkeys(str(x).strip() for x in candidate_patterns if str(x).strip())]
    if not old_clean or not cand_clean:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PATTERNS", "Both old_patterns and candidate_patterns must be non-empty.")

    ch_re = re.compile(r"^\s*(?:第\s*(\d+)\s*[章回节]|Chapter\s+(\d+)|Chương\s+(\d+))", re.IGNORECASE)

    def _find_spans(patterns: list[str]) -> list[tuple[int, int, int, int, str, str]]:
        hits: list[tuple[int, int, int, int, str, str]] = []
        cur_ch = 0
        for line_no, line in enumerate(source_text.splitlines(), 1):
            m_ch = ch_re.match(line)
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
    delta = compute_term_locus_delta(
        src_text,
        args.old_pattern,
        args.candidate_pattern,
        max_evidence=int(getattr(args, "max_evidence", 50) or 50),
    )
    return {"status": "OK", "operation": "batch.term-locus-delta", "novel_id": args.novel, "batch_id": args.batch, **delta}


def cmd_mark_posted(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    raw_rng = getattr(args, "range", None)
    raw_chs = getattr(args, "chapters", None)
    if bool(raw_rng) == bool(raw_chs):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_MARK_POSTED_SCOPE", "Specify exactly one of --range or --chapters.")
    if raw_chs:
        target_chapters = c.parse_chapter_selection(raw_chs)
    else:
        s_ch, e_ch = c.parse_range_expr(raw_rng)
        target_chapters = list(range(s_ch, e_ch + 1))
    override_posted = bool(getattr(args, "ceo_override_posted", False))
    override_reason = str(getattr(args, "reason", None) or "").strip()
    rdr_path = c.check_input_path(args.reader, workspace, novel_id=args.novel, allowed_root=nd)
    rdr_rel = rdr_path.relative_to(Path(os.path.realpath(nd))).as_posix()

    with c.novel_commit_lock(nd, op="mark_posted"):
        rdr_bytes = c.read_bytes_strict(rdr_path)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)
        ed = bstate["edition_id"]

        if bstate["lifecycle_flags"]["release_ready"] is not True:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "A51_NOT_PASSED", "Pass integrity.py check-a51 before batch.py mark-posted.")
        live_rdr_p = bd / "Reader_CURRENT.txt"
        if not live_rdr_p.is_file():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", f"Missing Reader_CURRENT.txt in batch {args.batch!r}.")
        live_rdr_bytes = c.read_bytes_strict(live_rdr_p)
        live_rdr_sha = c.sha256_bytes(live_rdr_bytes)
        c.assert_release_ready_binding(nd, bstate, live_rdr_sha, caller="batch.py mark-posted")

        openers = c.get_dialogue_openers(profile)
        num_re = c.get_target_number_regex(profile)
        target_h_re = c.get_target_heading_regex(profile)
        spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                rdr_bytes,
                target_h_re,
                false_heading_guards=profile.get("false_heading_guards", []),
                dialogue_openers=openers,
                target_number_regex=num_re,
            )
        }
        live_spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                live_rdr_bytes,
                target_h_re,
                false_heading_guards=profile.get("false_heading_guards", []),
                dialogue_openers=openers,
                target_number_regex=num_re,
            )
        }
        cmap_by_key = {(r["edition_id"], int(r["canonical_chapter"])): r for r in cmap}
        override_posted = bool(getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False))

        changed = False
        posted_set = set(bstate["chapters_posted"])
        active_set = set(bstate["active_chapters"])
        hold_set = set(bstate["chapters_hold"])
        releasable_set = set(bstate["releasable_chapters"])
        for ch in target_chapters:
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
            live_sp = live_spans.get(ch)
            if live_sp is None or sp.byte_sha256 != live_sp.byte_sha256:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "READER_SHA_MISMATCH",
                    f"Chapter {ch} bytes in --reader do not match verified Reader_CURRENT.txt.",
                )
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
                if (
                    row["status"] != "ADOPTED_EXTERNAL_POSTED"
                    and row["chapter_byte_sha256"] == sp.byte_sha256
                    and str(row.get("posted_reader_relpath") or "").strip() == rdr_rel
                ):
                    posted_set.add(ch)
                    continue
                if (
                    row["status"] != "ADOPTED_EXTERNAL_POSTED"
                    and row["chapter_byte_sha256"] == sp.byte_sha256
                    and str(row.get("posted_reader_relpath") or "").strip() != rdr_rel
                ):
                    row["posted_reader_relpath"] = rdr_rel
                    posted_set.add(ch)
                    changed = True
                    continue
                direct_ok = bool(override_posted and override_reason)
                if not direct_ok:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_SHA_CONFLICT",
                        f"Chapter {ch} already POSTED (status={row['status']!r}); requires --ceo-override (or --ceo-override-posted) with --reason \"...\".",
                    )
                if row["status"] == "ADOPTED_EXTERNAL_POSTED":
                    row["status"] = "NORMAL"
                    if not str(row.get("notes", "")).startswith("adopted_external:"):
                        row["notes"] = f"adopted_external: {row.get('notes', '')}".strip()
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
    p_init.add_argument("--author-note-policy", default="strip", choices=["strip", "preserve"])
    p_init.add_argument("--check-only", action="store_true")
    p_init.add_argument("--register-local", action="store_true")
    p_init.add_argument("--pin-primary-source", action="store_true")
    p_init.add_argument("--primary-source-file", default=None)

    p_ips = sub.add_parser("init-preset-snapshot")
    p_ips.add_argument("--novel", required=True)

    p_pl = sub.add_parser("preset-list")
    p_pl.add_argument("--kind", default="all", choices=["all", "source_language", "target_language", "genre"])

    p_psc = sub.add_parser("preset-scaffold")
    p_psc.add_argument("--scope", required=True, choices=["user", "tracked"])
    p_psc.add_argument("--kind", required=True, choices=["source_language", "target_language", "genre"])
    p_psc.add_argument("--slug", required=True)
    p_psc.add_argument("--from", dest="from_preset", default="_template")
    p_psc.add_argument("--display-name", default=None)

    p_sa = sub.add_parser("scan-adoption-inputs")
    p_sa.add_argument("--paths", nargs="+", required=True)

    sub.add_parser("prefs-get")
    p_ps = sub.add_parser("prefs-set")
    p_ps.add_argument("--scope", choices=["workspace", "novel"], default="workspace")
    p_ps.add_argument("--novel", default=None, help="Target novel_id when --scope novel")
    p_ps.add_argument("--language", default=None)
    p_ps.add_argument("--session-habit", choices=["recommended", "per_stage", "freeform"], default=None)
    p_ps.add_argument("--lang-prof", action="append", default=[])
    p_ps.add_argument("--host-environment", default=None)
    p_ps.add_argument("--external-ai-assist", choices=["on", "off"], default=None)
    p_ps.add_argument("--external-ai-tools", nargs="*", default=None)
    p_ps.add_argument("--onboarding-env-captured", action="store_true")
    p_ps.add_argument("--tool-decision", action="append", default=[], help="Durable tool decision: <tool>=<allow|global_never|project_only:id|defer[:trigger]>")
    p_ps.add_argument("--default-w3-lane", choices=["external_adapter", "agent_direct", ""], default=None)
    p_ps.add_argument("--default-w3-adapter", choices=["tbl", "ainiee", "linguagacha", "galtransl", "generic_csv_md", "custom", "agent_direct", ""], default=None)
    p_ps.add_argument("--default-independent-qa", choices=["on", "off"], default=None)
    p_ps.add_argument("--no-ask-lane", choices=["on", "off"], default=None)
    p_ps.add_argument("--no-ask-qa", choices=["on", "off"], default=None)
    p_ps.add_argument("--update-reminder", choices=["on", "off"], default=None)
    p_ps.add_argument("--update-reminder-days", type=int, default=None)
    p_ps.add_argument("--mark-update-checked", action="store_true")
    p_ps.add_argument("--today", default=None)

    p_ur = sub.add_parser("check-update-reminder")
    p_ur.add_argument("--today", default=None)
    p_ur.add_argument("--seed-only", action="store_true")
    p_ur.add_argument("--mark-checked", action="store_true")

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
    p_cl.add_argument("--novel", required=True)
    p_cl.add_argument("--source", required=True)
    p_cl.add_argument("--edition", default=None)
    p_cl.add_argument("--source-encoding", default=None)
    p_cl.add_argument("--out", default=None)
    p_cl.add_argument("--dry-run", action="store_true")
    p_cl.add_argument("--apply", action="store_true")
    p_cl.add_argument("--plan-sha", default=None)
    p_cl.add_argument("--allow-above-posted-only", action="store_true")

    p_gq = sub.add_parser("glossary-query")
    p_gq.add_argument("--novel", required=True)
    p_gq.add_argument("--query", default=None)
    p_gq.add_argument("--text-file", default=None)
    p_gq.add_argument("--category", default=None)
    p_gq.add_argument("--scope", default="all", choices=["all", "global", "contextual"])
    p_gq.add_argument("--limit", type=int, default=50)
    p_gq.add_argument("--cursor", default=None)
    p_gq.add_argument("--expected-authority-sha", default=None)

    p_est = sub.add_parser("estimate")
    p_est.add_argument("--novel", required=True)
    p_est.add_argument("--source", required=True)

    p_rng = sub.add_parser("parse-range")
    p_rng.add_argument("--expr", required=True)

    p_st = sub.add_parser("start")
    p_st.add_argument("--novel", required=True)
    p_st.add_argument("--range", required=True)
    p_st.add_argument("--edition", default=None)
    p_st.add_argument("--session", required=True)
    p_st.add_argument("--allow-unresolved-source", action="store_true")
    p_st.add_argument("--reason", default=None)
    p_st.add_argument("--w3-lane", default=None, choices=["external_adapter", "agent_direct"])
    p_st.add_argument("--w3-adapter", default=None, choices=["tbl", "ainiee", "linguagacha", "galtransl", "generic_csv_md", "agent_direct", "custom"])
    p_st.add_argument("--qa-mode", default=None, choices=["full_mode", "light_mode"])
    p_st.add_argument("--review-scope", default=None, choices=["all", "flagged_only"])
    p_st.add_argument("--independent-qa", default="auto", choices=["on", "off", "auto"], help="Enable/disable 1 Independent QA for W4+W6 (light_mode always enforces off)")

    p_swl = sub.add_parser("switch-w3-lane")
    p_swl.add_argument("--novel", required=True)
    p_swl.add_argument("--batch", required=True)
    p_swl.add_argument("--lane", required=True, choices=["external_adapter", "agent_direct"])
    p_swl.add_argument("--adapter", default=None, choices=["tbl", "ainiee", "linguagacha", "galtransl", "generic_csv_md", "agent_direct", "custom"])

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
    p_clo.add_argument("--early-close-reason", default=None)
    p_clo.add_argument("--ceo-force-session-takeover", default=None)

    p_cs = sub.add_parser("check-source")
    p_cs.add_argument("--novel", required=True)
    p_cs.add_argument("--batch", required=True)
    p_cs.add_argument("--source", required=True)
    p_cs.add_argument("--source-encoding", default=None)
    p_cs.add_argument("--build-map", action="store_true")
    p_cs.add_argument("--exclude-chapters", default=None)
    p_cs.add_argument("--reason", default=None)
    p_cs.add_argument("--title-only-evidence-receipt", default=None)

    p_pt = sub.add_parser("pending-terms")
    p_pt.add_argument("--novel", required=True)
    p_pt.add_argument("--batch", required=True)
    p_pt.add_argument("--source-clean", required=True)
    p_pt.add_argument("--out", required=True)

    p_wp = sub.add_parser("w3-plan")
    p_wp.add_argument("--novel", required=True)
    p_wp.add_argument("--batch", required=True)
    p_wp.add_argument("--chunk-size", type=int, default=None)
    p_wp.add_argument("--target-chars", type=int, default=None)
    p_wp.add_argument("--max-chapter-chars", type=int, default=None)
    p_wp.add_argument("--mode", default="sequential", choices=["sequential", "wave", "continuous_work_order"])
    p_wp.add_argument("--work-order-id", default=None)

    p_wn = sub.add_parser("w3-next")
    p_wn.add_argument("--novel", required=True)
    p_wn.add_argument("--batch", required=True)
    p_wn.add_argument("--chunk", default=None)
    p_wn.add_argument("--mode", default=None, choices=["sequential", "wave", "continuous_work_order"])
    p_wn.add_argument("--attach-session", action="store_true", help="Attach --session-ref to all claimed chunks atomically")
    p_wn.add_argument("--max-chunks", type=int, default=None)
    p_wn.add_argument("--work-order-id", default=None)
    p_wn.add_argument("--attempt-id", type=int, default=None)
    p_wn.add_argument("--reclaim", action="store_true")
    p_wn.add_argument("--force-reclaim", action="store_true")
    p_wn.add_argument("--session-ref", default=None)

    p_wr = sub.add_parser("w3-record")
    p_wr.add_argument("--novel", required=True)
    p_wr.add_argument("--batch", required=True)
    p_wr.add_argument("--chunk", required=True)
    p_wr.add_argument("--attempt-id", type=int, required=True)
    p_wr.add_argument("--lane-generation", type=int, required=True)
    p_wr.add_argument("--status", required=True, choices=["validated", "failed"])
    p_wr.add_argument("--input-pack-sha", default=None)
    p_wr.add_argument("--output-sha", default=None)
    p_wr.add_argument("--task-result", default=None)
    p_wr.add_argument("--session-ref", default=None)

    p_sw = sub.add_parser("slice-window")
    p_sw.add_argument("--novel", required=True)
    p_sw.add_argument("--batch", required=True)
    p_sw.add_argument("--chapters", default=None)
    p_sw.add_argument("--chunk", default=None)
    p_sw.add_argument("--mode", required=True, choices=["w2-source", "w3-direct", "w4-semantic", "w4-blind-reader"])
    p_sw.add_argument("--out-dir", required=True)
    p_sw.add_argument("--shared-global", action="store_true")
    p_sw.add_argument("--provisional", default=None, help="Read-only prior-wave provisional JSON (w2-source only; forbidden in blind modes)")
    p_sw.add_argument("--wave-hints", default=None, help="Read-only prior-wave family hints JSON (w4-semantic only; forbidden in blind modes)")
    p_sw.add_argument("--radar", default=None, help="Read-only canonical radar.jsonl to emit radar_window_index.json (w4-semantic only; forbidden in blind modes)")

    p_rsg = sub.add_parser("reduce-staging")
    p_rsg.add_argument("--novel", required=True)
    p_rsg.add_argument("--batch", required=True)
    p_rsg.add_argument("--stage", required=True, choices=["w2", "w4", "w4-qa"])
    p_rsg.add_argument("--inputs", nargs="+", required=True)
    p_rsg.add_argument("--out", default=None)
    p_rsg.add_argument("--egress-binding", default=None)
    p_rsg.add_argument("--check-only", action="store_true", help="Read-only schema/pin/scope/TASK_RESULT/tool_obligations verification (0 disk writes; --out optional and never written)")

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
    p_mh.add_argument("--reason", required=True)

    p_uh = sub.add_parser("unhold")
    p_uh.add_argument("--novel", required=True)
    p_uh.add_argument("--batch", required=True)
    p_uh.add_argument("--chapters", required=True)
    p_uh.add_argument("--reason", required=True)

    p_rg = sub.add_parser("render-gate-report")
    p_rg.add_argument("--novel", required=True)
    p_rg.add_argument("--batch", default=None)
    p_rg.add_argument("--input", required=True)
    p_rg.add_argument("--out-md", required=True)
    p_rg.add_argument("--out-manifest", default=None)
    p_rg.add_argument("--title", default=None)

    p_brp = sub.add_parser("build-review-pkg")
    p_brp.add_argument("--novel", required=True)
    p_brp.add_argument("--batch", required=True)
    p_brp.add_argument("--items", required=True)
    p_brp.add_argument("--out-dir", required=True)
    p_brp.add_argument("--max-concurrent", type=int, default=1)
    p_brp.add_argument("--wave-max-items", type=int, default=120)
    p_brp.add_argument("--wave-max-bytes", type=int, default=180000)
    p_brp.add_argument("--scene-radius", type=int, default=2)
    p_brp.add_argument("--authority-scope", choices=["scene", "chapter"], default="scene")
    p_brp.add_argument("--review-topology", choices=["auto", "single", "serial", "disjoint", "redteam"], default="auto")
    p_brp.add_argument("--expected-reviewers", type=int, choices=[1, 2], default=None)
    p_brp.add_argument("--qa2-scope-mode", choices=["adaptive", "all"], default="adaptive")
    p_brp.add_argument("--qa2-max-sentinel-items", type=int, default=20)
    p_brp.add_argument("--negative-space-chapters", default=None)

    p_tld = sub.add_parser("term-locus-delta")
    p_tld.add_argument("--novel", required=True)
    p_tld.add_argument("--batch", required=True)
    p_tld.add_argument("--old-pattern", action="append", required=True)
    p_tld.add_argument("--candidate-pattern", action="append", required=True)
    p_tld.add_argument("--max-evidence", type=int, default=50)

    p_mp = sub.add_parser("mark-posted")
    p_mp.add_argument("--novel", required=True)
    p_mp.add_argument("--batch", required=True)
    p_mp.add_argument("--range", default=None)
    p_mp.add_argument("--chapters", default=None, help="Discrete/mixed chapter selection e.g. 102,107,144")
    p_mp.add_argument("--reader", required=True)
    p_mp.add_argument("--ceo-override", action="store_true")
    p_mp.add_argument("--ceo-override-posted", action="store_true")
    p_mp.add_argument("--reason", default=None, help="Explicit owner reason for POSTED override")

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)

    is_readonly_probe = args.subcmd == "reduce-staging" and bool(getattr(args, "check_only", False))
    if is_readonly_probe:
        journal_path = workspace / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
        if journal_path.exists():
            raise c.UNTWError(
                c.EXIT_LOCK_BUSY,
                "TIER3_RECOVERY_PENDING",
                "Incomplete Tier-3 swap journal detected; run 'integrity.py system-recover' first.",
            )
        res = cmd_reduce_staging(args, workspace)
        if journal_path.exists():
            raise c.UNTWError(
                c.EXIT_LOCK_BUSY,
                "TIER3_RECOVERY_PENDING",
                "Tier-3 swap journal appeared during read-only probe; retry after Tier-3 completes or recovers.",
            )
        return c.EXIT_OK, res, bool(args.json)

    with c.helper_lease(workspace, op=f"batch:{args.subcmd}"):
        if args.subcmd == "parse-range":
            s, e = c.parse_range_expr(args.expr)
            res = {"status": "OK", "canonical": f"C{s}_{e}", "start": s, "end": e}
        elif args.subcmd == "init-novel":
            res = cmd_init_novel(args, workspace)
        elif args.subcmd == "init-preset-snapshot":
            res = cmd_init_preset_snapshot(args, workspace)
        elif args.subcmd == "preset-list":
            res = cmd_preset_list(args, workspace)
        elif args.subcmd == "preset-scaffold":
            res = cmd_preset_scaffold(args, workspace)
        elif args.subcmd == "scan-adoption-inputs":
            res = cmd_scan_adoption_inputs(args, workspace)
        elif args.subcmd in {"prefs-get", "prefs-set"}:
            res = cmd_prefs(args, workspace)
        elif args.subcmd == "check-update-reminder":
            res = cmd_check_update_reminder(args, workspace)
        elif args.subcmd == "probe-source":
            res = cmd_probe_source(args, workspace)
        elif args.subcmd == "convert-source":
            res = cmd_convert_source(args, workspace)
        elif args.subcmd == "split-source":
            res = cmd_split_source(args, workspace)
        elif args.subcmd == "clean-source":
            res = cmd_clean_source(args, workspace)
        elif args.subcmd == "glossary-query":
            res = cmd_glossary_query(args, workspace)
        elif args.subcmd == "estimate":
            res = cmd_estimate(args, workspace)
        elif args.subcmd == "start":
            res = cmd_start(args, workspace)
        elif args.subcmd == "switch-w3-lane":
            res = cmd_switch_w3_lane(args, workspace)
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
        elif args.subcmd == "w3-record":
            res = cmd_w3_record(args, workspace)
        elif args.subcmd == "slice-window":
            res = cmd_slice_window(args, workspace)
        elif args.subcmd == "reduce-staging":
            res = cmd_reduce_staging(args, workspace)
        elif args.subcmd == "diff-master":
            res = cmd_diff_master(args, workspace)
        elif args.subcmd == "mark-reviewed":
            res = cmd_mark_reviewed(args, workspace)
        elif args.subcmd == "mark-hold":
            res = cmd_mark_hold(args, workspace)
        elif args.subcmd == "unhold":
            res = cmd_unhold(args, workspace)
        elif args.subcmd == "render-gate-report":
            res = cmd_render_gate_report(args, workspace)
        elif args.subcmd == "build-review-pkg":
            res = cmd_build_review_pkg(args, workspace)
        elif args.subcmd == "term-locus-delta":
            res = cmd_term_locus_delta(args, workspace)
        elif args.subcmd == "mark-posted":
            res = cmd_mark_posted(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

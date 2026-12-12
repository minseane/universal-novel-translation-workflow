#!/usr/bin/env python3
"""UNTW Guarded Reader Patching, E_reverts_fix, Tier-2 7-File Commits, /save-edits, Rollback & Compaction."""

from __future__ import annotations

import contextlib
import copy
import csv
import difflib
import io
import json
import os
import re
import shutil
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

# P1-8: Prevent .pyc writes during --check-only read-only dry-runs even without `python -B`
if "--check-only" in sys.argv:
    sys.dont_write_bytecode = True

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

PROTECTED_ACTORS = frozenset({"user_manual_edit", "ceo_lock", "INDEPENDENT"})
ROLLOVER_THRESHOLD = 100


# ---------------------------------------------------------------------------
# Provenance & E_reverts_fix Guard Helpers
# ---------------------------------------------------------------------------

def _load_provenance(bd: Path) -> list[dict[str, Any]]:
    pfile = bd / "history" / "provenance.jsonl"
    if not pfile.is_file():
        return []
    out: list[dict[str, Any]] = []
    for ln in c.read_utf8_strict(pfile).splitlines():
        if ln.strip():
            out.append(vs.strict_json_loads(ln))
    return out


def _load_negative_keep(nd: Path) -> list[dict[str, Any]]:
    nk = nd / "NEGATIVE_KEEP.jsonl"
    if not nk.is_file():
        return []
    out: list[dict[str, Any]] = []
    for ln in c.read_utf8_strict(nk).splitlines():
        if ln.strip():
            out.append(vs.strict_json_loads(ln))
    return out


def _format_jsonl_bytes(items: list[dict[str, Any]]) -> bytes:
    if not items:
        return b""
    return ("\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n").encode("utf-8")


def _load_archived_issue_ids(nd: Path) -> set[str]:
    arch = nd / "history" / "ISSUES_AND_LESSONS_ARCHIVE.csv"
    if not arch.exists():
        return set()
    c.assert_no_junction_escape(arch, nd / "history")
    if c.is_reparse_or_symlink(arch) or not arch.is_file():
        raise c.UNTWError(c.EXIT_IO, "INVALID_ISSUES_ARCHIVE", f"Invalid archive path: {arch}")
    rows, errs = vs.validate_issues_csv_text(c.read_utf8_strict(arch))
    if errs:
        raise c.UNTWError(c.EXIT_IO, "INVALID_ISSUES_ARCHIVE", f"Corrupt archive CSV: {errs[0]}")
    return {r["issue_id"] for r in rows}


def _normalize_adopted_term(term: dict[str, Any], idx: int) -> dict[str, Any]:
    """Deterministically normalize a legacy adopted glossary entry to full MASTER_GLOSSARY schema."""
    out = copy.deepcopy(term) if isinstance(term, dict) else {}
    src = str(out.get("source", "")).strip()
    dst = str(out.get("target", "")).strip()
    out["canonical_id"] = str(out.get("canonical_id") or f"ADOPT_{idx + 1:04d}")
    out["source"] = src
    out["source_variants"] = [str(v).strip() for v in (out.get("source_variants") or []) if str(v).strip()]
    out["target"] = dst
    cat = str(out.get("category") or "term.general").strip()
    if "." not in cat:
        cat = f"{cat}.general"
    out["category"] = cat
    out.setdefault("subcategory", "")
    if not out.get("senses"):
        out["senses"] = [{"sense_id": "s1", "meaning": dst or src, "usage_type": "proper_noun"}]
    out.setdefault("gender", "unknown")
    out.setdefault("scope", "global")
    lock = str(out.get("target_lock") or "open")
    out["target_lock"] = lock
    out.setdefault("authority_tier", "ceo_locked" if lock == "ceo_lock" else "approved")
    out.setdefault("decision_status", "approved")
    out.setdefault("owner", "JOB2_TERMINOLOGY")
    out.setdefault("first_use", None)
    out.setdefault("occurrences_by_batch", {})
    out.setdefault("witness", "")
    out.setdefault("source_context_short", "")
    out.setdefault("negative_guards", [])
    out.setdefault("deprecated_targets", [])
    out.setdefault("source_version", "adopted")
    prov = str(out.get("provenance") or "adopted_legacy").strip()
    if not prov.lower().startswith("adopted_"):
        prov = f"adopted_{prov}"
    out["provenance"] = prov
    out.setdefault("version", 1)
    out.setdefault("change_history", [])
    out.setdefault("remark", "")
    return out


def _verify_posted_row_byte_proof(nd: Path, profile: dict[str, Any], row: dict[str, Any]) -> None:
    """Verify local chapter byte SHA proof for posted=true rows (or validate ADOPTED_EXTERNAL_POSTED contract)."""
    status = str(row.get("status", "")).strip()
    sha_val = str(row.get("chapter_byte_sha256", "")).strip()
    rel_val = str(row.get("posted_reader_relpath", "")).strip()
    ch = int(row["canonical_chapter"])
    if status == "ADOPTED_EXTERNAL_POSTED":
        if sha_val != "":
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_ADOPTED_EXTERNAL_POSTED",
                f"ADOPTED_EXTERNAL_POSTED chapter {ch} MUST have empty chapter_byte_sha256.",
            )
        if not str(row.get("notes", "")).strip().startswith("adopted_external:"):
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_ADOPTED_EXTERNAL_POSTED",
                f"ADOPTED_EXTERNAL_POSTED chapter {ch} requires notes starting with 'adopted_external:'.",
            )
        return
    if not vs.HEX64_RE.fullmatch(sha_val):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_POSTED_SHA", f"posted=true chapter {ch} requires 64-hex chapter_byte_sha256.")
    if not rel_val:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "POSTED_BYTE_PROOF_REQUIRED",
            f"posted=true chapter {ch} requires posted_reader_relpath pointing to a local file inside novel directory.",
        )
    reader_p = c.assert_no_junction_escape(nd / rel_val, nd)
    if not reader_p.is_file():
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "POSTED_BYTE_PROOF_FAILED",
            f"posted_reader_relpath {rel_val!r} does not exist for chapter {ch}.",
        )
    spans = {
        s.chapter_num: s
        for s in c.parse_chapters_from_bytes(
            c.read_bytes_strict(reader_p),
            c.get_target_heading_regex(profile),
            false_heading_guards=profile.get("false_heading_guards", []),
            dialogue_openers=c.get_dialogue_openers(profile),
            target_number_regex=c.get_target_number_regex(profile),
        )
    }
    if ch not in spans or spans[ch].byte_sha256 != sha_val:
        raise c.UNTWError(
            c.EXIT_CONFLICT,
            "POSTED_BYTE_PROOF_FAILED",
            f"Chapter {ch} byte SHA in {rel_val!r} does not match claimed chapter_byte_sha256.",
        )


def compute_preset_snapshot_sha256(snap_dir: Path, manifest_files: dict[str, dict[str, Any]]) -> str:
    """Compute canonical SHA-256 across all files in seeded_preset_snapshot/."""
    records: list[list[Any]] = []
    for rel in sorted(manifest_files):
        fp = c.assert_no_junction_escape(snap_dir / rel, snap_dir)
        if not fp.is_file():
            raise c.UNTWError(c.EXIT_CONFLICT, "PRESET_SNAPSHOT_DRIFT", f"Missing snapshot file: {rel!r}")
        live_bytes = c.read_bytes_strict(fp)
        live_sha = c.sha256_bytes(live_bytes)
        if live_sha != manifest_files[rel].get("sha256"):
            raise c.UNTWError(c.EXIT_CONFLICT, "PRESET_SNAPSHOT_DRIFT", f"Snapshot file SHA drifted for {rel!r}.")
        records.append([rel, live_sha, len(live_bytes)])
    return c.sha256_bytes(json.dumps(records, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _require_ceo_override(
    args: Any,
    *,
    code: str = "CEO_OVERRIDE_REQUIRED",
    message: str = "Protected target requires explicit --ceo-override (or --ceo-override-posted) with non-empty --reason.",
) -> str:
    """Unified owner-override check replacing manual chat-receipt JSON files (Adaptive Harness D1)."""
    flag = bool(getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False))
    reason = str(getattr(args, "reason", None) or "").strip()
    if not flag or not reason:
        raise c.UNTWError(c.EXIT_CONFLICT, code, message)
    return reason


def _anchor_line_matches(
    nk: dict[str, Any],
    *,
    overlapped_rel_lines: set[int],
    span_start_line: int,
    line_nonempty_map: list[int],
    orig_region: str,
) -> bool:
    scope = str(nk.get("scope", "chapter"))
    if scope != "line":
        return True
    mode = str(nk.get("coord_mode", ""))
    ref = str(nk.get("anchor_ref", "")).strip()
    if mode == "absolute_line":
        m = re.search(r"(\d+)", ref)
        if not m:
            return False
        target_abs = int(m.group(1))
        return any((span_start_line + rel_ln - 1) == target_abs for rel_ln in overlapped_rel_lines)
    if mode == "nonempty_index":
        m = re.search(r"(\d+)", ref)
        if not m:
            return False
        target_ne = int(m.group(1))
        return any(
            1 <= rel_ln <= len(line_nonempty_map) and line_nonempty_map[rel_ln - 1] == target_ne
            for rel_ln in overlapped_rel_lines
        )
    if mode == "anchor_quote":
        return bool(ref) and (ref in orig_region)
    return False


# ---------------------------------------------------------------------------
# Subcommand: apply-reader (with E_reverts_fix + NEGATIVE_KEEP + POSTED guards)
# ---------------------------------------------------------------------------

def cmd_apply_reader(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    patch_path = c.check_input_path(args.patch_file, workspace, novel_id=args.novel, allowed_root=nd)
    patch_doc = vs.strict_json_loads(c.read_utf8_strict(patch_path))

    with c.novel_commit_lock(nd, op="apply_reader"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)
        nk_items = _load_negative_keep(nd)
        prov_items = _load_provenance(bd)
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")

        rdr_path = bd / "Reader_CURRENT.txt"
        raw_bytes = c.read_bytes_strict(rdr_path)
        live_sha = c.sha256_bytes(raw_bytes)
        pinned_rdr_sha = bstate.get("reader_current_sha")
        if isinstance(pinned_rdr_sha, str) and vs.HEX64_RE.fullmatch(pinned_rdr_sha) and pinned_rdr_sha != live_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "UNSYNCED_MANUAL_EDIT",
                f"Reader_CURRENT.txt SHA ({live_sha}) drifted from BATCH_STATE reader_current_sha ({pinned_rdr_sha}). "
                "Run guarded_patch.py sync-manual-edit (/save-edits) before apply-reader so manual edits are tracked.",
                {"pinned_reader_current_sha": pinned_rdr_sha, "live_reader_sha": live_sha},
            )
        expected_sha = patch_doc.get("expected_before_sha")
        if expected_sha and expected_sha != live_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "EXPECTED_BEFORE_SHA_MISMATCH",
                f"Reader_CURRENT.txt SHA mismatch: expected {expected_sha}, live {live_sha}.",
            )

        posted_chapters = set(c.posted_chapters_for_edition(cmap, bstate["edition_id"]))
        ceo_locked_targets = sorted(
            {t["target"] for t in mg.get("terms", []) if t.get("target_lock") == "ceo_lock" and t.get("target")},
            key=len,
            reverse=True,
        )

        actor = str(patch_doc.get("actor", "w4_reviewer"))
        hunks = patch_doc.get("hunks", [])
        if not isinstance(hunks, list) or not hunks:
            raise c.UNTWError(c.EXIT_USAGE, "EMPTY_PATCH_HUNKS", "Patch file must contain non-empty hunks[].")

        heading_re = c.get_target_heading_regex(profile)
        openers = c.get_dialogue_openers(profile)
        num_re = c.get_target_number_regex(profile)
        orig_ch_order = [
            (s.chapter_num, s.heading_line)
            for s in c.parse_chapters_from_bytes(raw_bytes, heading_re, dialogue_openers=openers, target_number_regex=num_re)
        ]
        allowed_heading_edits: set[int] = set()
        override_reason = str(getattr(args, "reason", None) or "").strip()
        buf = bytearray(raw_bytes)
        new_prov: list[dict[str, Any]] = []
        receipt_edits: list[dict[str, Any]] = []
        reindexed_nk_warnings: list[dict[str, Any]] = []

        for idx, h in enumerate(hunks):
            ch = int(h["chapter_id"])
            if bool(h.get("allow_heading_edit", False)):
                allowed_heading_edits.add(ch)
            before = str(h["expected_before"])
            after = str(h["after"])
            if not before:
                raise c.UNTWError(c.EXIT_USAGE, "EMPTY_EXPECTED_BEFORE", f"Hunk {idx} requires non-empty expected_before.")
            allow_split_raw = h.get("allow_paragraph_split")
            if allow_split_raw is not None and not isinstance(allow_split_raw, bool):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_HUNK_FIELD", f"Hunk {idx} allow_paragraph_split must be boolean.")
            if allow_split_raw is False and ("\n" in after or "\r" in after) and ("\n" not in before and "\r" not in before):
                raise c.UNTWError(
                    c.EXIT_USAGE,
                    "MULTILINE_REPLACEMENT_UNSUPPORTED",
                    f"Hunk {idx} introduces paragraph split while allow_paragraph_split=false.",
                )
            if ch in posted_chapters:
                if not args.ceo_override_posted:
                    raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_CHAPTER_PROTECTED", f"Chapter {ch} is POSTED; --ceo-override-posted --reason \"...\" required.")
                if not override_reason:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_OVERRIDE_REASON_REQUIRED",
                        f"Chapter {ch} is POSTED; bare --ceo-override-posted is rejected — pass --reason \"...\" to authorize atomic backup & CHAPTER_MAP.csv update.",
                    )
            spans = {
                s.chapter_num: s
                for s in c.parse_chapters_from_bytes(bytes(buf), heading_re, dialogue_openers=openers, target_number_regex=num_re)
            }
            if ch not in spans:
                raise c.UNTWError(c.EXIT_IO, "CHAPTER_NOT_FOUND", f"Chapter {ch} not found in Reader_CURRENT.txt.")

            span = spans[ch]
            ch_raw_str = bytes(buf[span.start_byte:span.end_byte]).decode("utf-8", errors="strict")
            ch_eol = "\r\n" if "\r\n" in ch_raw_str else "\n"
            before_applied = before

            def _find_all(haystack: str, needle: str) -> list[int]:
                out: list[int] = []
                start_scan = 0
                while True:
                    hit = haystack.find(needle, start_scan)
                    if hit < 0:
                        break
                    out.append(hit)
                    start_scan = hit + max(1, len(needle))
                return out

            positions = _find_all(ch_raw_str, before_applied)
            if not positions and ("\n" in before or "\r" in before):
                before_eol = before.replace("\r\n", "\n").replace("\n", ch_eol)
                positions = _find_all(ch_raw_str, before_eol)
                if positions:
                    before_applied = before_eol
            if not positions:
                raise c.UNTWError(c.EXIT_CONFLICT, "EXPECTED_BEFORE_NOT_FOUND", f"Hunk {idx} expected_before not found in chapter {ch}.")

            ch_lines = ch_raw_str.splitlines()
            line_nonempty_map: list[int] = []
            ne_cur = 0
            for ln_txt in ch_lines:
                if ln_txt.strip():
                    ne_cur += 1
                    line_nonempty_map.append(ne_cur)
                else:
                    line_nonempty_map.append(0)

            filtered_positions = list(positions)
            if h.get("occurrence_index") is not None:
                occ = int(h["occurrence_index"])
                if occ < 1 or occ > len(positions):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "HUNK_LOCUS_MISMATCH",
                        f"Hunk {idx} occurrence_index {occ} out of range 1..{len(positions)} on chapter {ch}.",
                    )
                filtered_positions = [positions[occ - 1]]

            req_line_idx = h.get("line_index")
            req_abs_line = h.get("abs_line")
            req_nonempty_idx = h.get("nonempty_idx")
            if req_line_idx is not None or req_abs_line is not None or req_nonempty_idx is not None:
                narrowed: list[int] = []
                for pos in filtered_positions:
                    rel_ln = ch_raw_str[:pos].count("\n") + 1
                    abs_ln = span.start_line + rel_ln - 1
                    ne_ln = line_nonempty_map[rel_ln - 1] if 1 <= rel_ln <= len(line_nonempty_map) else 0
                    if req_line_idx is not None and rel_ln != int(req_line_idx):
                        continue
                    if req_abs_line is not None and abs_ln != int(req_abs_line):
                        continue
                    if req_nonempty_idx is not None and ne_ln != int(req_nonempty_idx):
                        continue
                    narrowed.append(pos)
                filtered_positions = narrowed

            if not filtered_positions:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "HUNK_LOCUS_MISMATCH",
                    f"Hunk {idx} expected_before matched chapter {ch}, but none matched requested locus coordinate.",
                )
            if len(filtered_positions) > 1:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "AMBIGUOUS_HUNK_LOCUS",
                    f"Hunk {idx} expected_before matched {len(filtered_positions)} times in chapter {ch}; supply unique context or line_index/abs_line/nonempty_idx/occurrence_index.",
                )

            match_pos = filtered_positions[0]
            after_applied = after.replace("\r\n", "\n").replace("\n", ch_eol) if ("\n" in after or "\r" in after) else after
            new_ch_str = ch_raw_str[:match_pos] + after_applied + ch_raw_str[match_pos + len(before_applied):]

            # Heading integrity guard
            old_first_line = ch_lines[0].rstrip("\r") if ch_lines else ""
            new_lines = new_ch_str.splitlines()
            new_first_line = new_lines[0].rstrip("\r") if new_lines else ""
            if new_first_line != old_first_line and not bool(h.get("allow_heading_edit", False)):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "HEADING_CORRUPTION_BLOCKED",
                    f"Hunk {idx} alters protected chapter {ch} heading line {old_first_line!r}.",
                )
            reparsed = c.parse_chapters_from_bytes(
                new_ch_str.encode("utf-8"),
                heading_re,
                dialogue_openers=openers,
                target_number_regex=num_re,
            )
            if len(reparsed) != 1 or reparsed[0].chapter_num != ch:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "HEADING_CORRUPTION_BLOCKED",
                    f"Hunk {idx} splits, drops, or corrupts chapter {ch} heading structure.",
                )

            # Extract exact overlapping line region(s) before vs after in this chapter
            line_start = ch_raw_str.rfind("\n", 0, match_pos)
            line_start = 0 if line_start < 0 else line_start + 1
            end_orig = match_pos + len(before_applied)
            line_end_orig = ch_raw_str.find("\n", end_orig)
            line_end_orig = len(ch_raw_str) if line_end_orig < 0 else line_end_orig
            orig_region = ch_raw_str[line_start:line_end_orig]
            region_delta = len(after_applied) - len(before_applied)
            new_region = new_ch_str[line_start : line_end_orig + region_delta]
            touched_lines = [ln.rstrip("\r") for ln in orig_region.splitlines()]

            start_rel_line = ch_raw_str[:match_pos].count("\n") + 1
            end_offset_pos = max(match_pos, end_orig - 1) if before_applied else match_pos
            end_rel_line = ch_raw_str[:end_offset_pos].count("\n") + 1
            overlapped_rel_lines = set(range(start_rel_line, end_rel_line + 1))

            orig_reg_sha = c.sha256_bytes(orig_region.encode("utf-8"))
            new_reg_sha = c.sha256_bytes(new_region.encode("utf-8"))

            # NEGATIVE_KEEP guard across 4 scopes + 3 coord_modes on prospective counts (line-scoped checks exact lines!)
            new_region_lines = [ln.rstrip("\r") for ln in new_region.splitlines()]
            for nk in nk_items:
                if nk["chapter_id"] is not None and int(nk["chapter_id"]) != ch:
                    continue
                if not _anchor_line_matches(
                    nk,
                    overlapped_rel_lines=overlapped_rel_lines,
                    span_start_line=span.start_line,
                    line_nonempty_map=line_nonempty_map,
                    orig_region=orig_region,
                ):
                    continue
                nk_scope = str(nk.get("scope", "chapter"))
                orig_chk, new_chk = orig_region, new_region
                if nk_scope == "line":
                    nk_mode = str(nk.get("coord_mode", ""))
                    nk_ref = str(nk.get("anchor_ref", "")).strip()
                    matched_orig: list[str] = []
                    matched_new: list[str] = []
                    if nk_mode == "absolute_line":
                        m_abs = re.search(r"(\d+)", nk_ref)
                        if m_abs:
                            t_abs = int(m_abs.group(1))
                            for off_i, r_ln in enumerate(sorted(overlapped_rel_lines)):
                                if (span.start_line + r_ln - 1) == t_abs and off_i < len(touched_lines):
                                    matched_orig.append(touched_lines[off_i])
                                    if off_i < len(new_region_lines):
                                        matched_new.append(new_region_lines[off_i])
                    elif nk_mode == "nonempty_index":
                        m_ne = re.search(r"(\d+)", nk_ref)
                        if m_ne:
                            t_ne = int(m_ne.group(1))
                            for off_i, r_ln in enumerate(sorted(overlapped_rel_lines)):
                                if 1 <= r_ln <= len(line_nonempty_map) and line_nonempty_map[r_ln - 1] == t_ne and off_i < len(touched_lines):
                                    matched_orig.append(touched_lines[off_i])
                                    if off_i < len(new_region_lines):
                                        matched_new.append(new_region_lines[off_i])
                    elif nk_mode == "anchor_quote" and nk_ref:
                        for off_i, ln_t in enumerate(touched_lines):
                            if nk_ref in ln_t:
                                matched_orig.append(ln_t)
                                if off_i < len(new_region_lines):
                                    matched_new.append(new_region_lines[off_i])
                    if matched_orig:
                        orig_chk = "\n".join(matched_orig)
                        new_chk = "\n".join(matched_new)
                for protected_tok in (nk.get("source_exact", ""), nk.get("chosen_target", "")):
                    ptok = str(protected_tok)
                    if ptok and new_chk.count(ptok) < orig_chk.count(ptok):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "NEGATIVE_KEEP_VIOLATION",
                            f"Hunk {idx} alters NEGATIVE_KEEP protected span {ptok!r} ({nk['keep_id']}).",
                        )

            # ceo_lock guard on prospective overlapping lines (catches partial-token edits!)
            for locked_t in ceo_locked_targets:
                if new_region.count(locked_t) < orig_region.count(locked_t):
                    if getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False):
                        _require_ceo_override(
                            args,
                            code="CEO_OVERRIDE_REASON_REQUIRED",
                            message=f"Hunk {idx} alters ceo_lock target {locked_t!r}; pass --ceo-override --reason.",
                        )
                    else:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "CEO_LOCK_VIOLATION",
                            f"Hunk {idx} alters ceo_lock target {locked_t!r}.",
                        )

            # E_reverts_fix provenance regression guard (full-span, sub-span of ANY length, and deleted-line tombstones)
            if not args.override_protected_provenance and before_applied != after_applied:
                for p in prov_items:
                    if int(p.get("chapter_id", -1)) == ch and p.get("actor") in PROTECTED_ACTORS:
                        if p.get("action") == "delete":
                            del_before = str(p.get("before", "")).strip()
                            if del_before and del_before not in orig_region and del_before in new_region:
                                raise c.UNTWError(
                                    c.EXIT_CONFLICT,
                                    "E_REVERTS_FIX",
                                    f"Hunk {idx} on chapter {ch} reintroduces line deleted by {p.get('actor')!r} ({del_before[:80]!r}).",
                                )
                            continue
                        protected_after = str(p.get("after", ""))
                        if not protected_after:
                            continue
                        line_hit = any(
                            tl == protected_after or protected_after in tl or (tl and tl in protected_after)
                            for tl in touched_lines
                        )
                        if (protected_after in before_applied and protected_after not in after_applied) or line_hit:
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "E_REVERTS_FIX",
                                f"Hunk {idx} on chapter {ch} reverts protected fix by {p.get('actor')!r} ({protected_after[:80]!r}).",
                            )

            new_ch_str = ch_raw_str[:match_pos] + after_applied + ch_raw_str[match_pos + len(before_applied):]
            buf[span.start_byte:span.end_byte] = new_ch_str.encode("utf-8")
            if before_applied != after_applied and str(ch) in bstate.get("chapters", {}):
                if bstate["chapters"][str(ch)].get("state") in {"verified", "spot_checked"}:
                    bstate["chapters"][str(ch)]["state"] = "stale"
                    bstate["lifecycle_flags"]["release_ready"] = False
                    bstate["lifecycle_flags"]["semantic_verified"] = False
            line_delta = after_applied.count("\n") - before_applied.count("\n")
            orig_ne_cnt = sum(1 for ln in orig_region.splitlines() if ln.strip())
            new_ne_cnt = sum(1 for ln in new_region.splitlines() if ln.strip())
            nonempty_delta = new_ne_cnt - orig_ne_cnt
            line_count_changed = (line_delta != 0) or (nonempty_delta != 0)
            if line_delta != 0 or nonempty_delta != 0:
                split_abs_line = span.start_line + end_rel_line - 1
                split_ne_idx = line_nonempty_map[end_rel_line - 1] if 1 <= end_rel_line <= len(line_nonempty_map) else 0
                if split_ne_idx == 0:
                    # Filled/cleared blank line: locate previous non-empty index before end_rel_line
                    for prev_i in range(min(end_rel_line, len(line_nonempty_map)) - 1, -1, -1):
                        if line_nonempty_map[prev_i] > 0:
                            split_ne_idx = line_nonempty_map[prev_i]
                            break
                for nk in nk_items:
                    nk_ch = nk.get("chapter_id")
                    nk_mode = str(nk.get("coord_mode") or "")
                    nk_ref = str(nk.get("anchor_ref") or "").strip()
                    if line_delta != 0 and nk_mode == "absolute_line":
                        m_abs = re.search(r"(\d+)", nk_ref)
                        if m_abs and int(m_abs.group(1)) > split_abs_line:
                            reindexed_nk_warnings.append(
                                {
                                    "keep_id": nk.get("keep_id"),
                                    "chapter_id": nk_ch,
                                    "coord_mode": nk_mode,
                                    "anchor_ref": nk_ref,
                                    "line_delta": line_delta,
                                    "edit_chapter_id": ch,
                                }
                            )
                    elif nonempty_delta != 0 and nk_mode == "nonempty_index" and nk_ch is not None and int(nk_ch) == ch:
                        m_ne = re.search(r"(\d+)", nk_ref)
                        if m_ne and int(m_ne.group(1)) > split_ne_idx:
                            reindexed_nk_warnings.append(
                                {
                                    "keep_id": nk.get("keep_id"),
                                    "chapter_id": nk_ch,
                                    "coord_mode": nk_mode,
                                    "anchor_ref": nk_ref,
                                    "nonempty_delta": nonempty_delta,
                                    "edit_chapter_id": ch,
                                }
                            )

            entry = {
                "chapter_id": ch,
                "actor": actor,
                "match_pos": match_pos,
                "before": before_applied,
                "after": after_applied,
                "line_count_changed": line_count_changed,
                "reason": str(h.get("reason", "")),
                "timestamp": c.utc_now_iso(),
            }
            new_prov.append(entry)
            receipt_edits.append(entry)

        # Verify full prospective Reader chapter boundaries before committing WAL (prevents trailing-newline swallow!)
        full_reparsed = c.parse_chapters_from_bytes(bytes(buf), heading_re, dialogue_openers=openers, target_number_regex=num_re)
        if len(full_reparsed) != len(orig_ch_order) or [x[0] for x in [(s.chapter_num, s.heading_line) for s in full_reparsed]] != [x[0] for x in orig_ch_order]:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "HEADING_CORRUPTION_BLOCKED",
                "Patched Reader altered full-document chapter boundaries or dropped a subsequent chapter heading.",
            )
        for (o_ch, o_hd), (n_ch, n_hd) in zip(orig_ch_order, [(s.chapter_num, s.heading_line) for s in full_reparsed]):
            if o_hd != n_hd and n_ch not in allowed_heading_edits:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "HEADING_CORRUPTION_BLOCKED",
                    f"Patched Reader altered protected chapter {o_ch} heading line.",
                )

        new_bytes = bytes(buf)
        new_sha = c.sha256_bytes(new_bytes)
        delta_id = f"rdr_{uuid.uuid4().hex[:10]}"
        now_ts = c.utc_now_iso()
        bstate["reader_current_sha"] = new_sha
        bstate["updated_at"] = now_ts

        touched_posted_chs = sorted({int(e["chapter_id"]) for e in receipt_edits if int(e["chapter_id"]) in posted_chapters})
        override_reason = str(getattr(args, "reason", None) or "").strip()
        posted_backup_rel: str | None = None
        updated_posted_chs: list[int] = []
        wal_targets: list[tuple[Path, bytes]] = [
            (rdr_path, new_bytes),
            (bd / "history" / "Reader_LAST_COMMITTED.txt", new_bytes),
        ]

        if touched_posted_chs and bool(getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False)):
            ts_compact = now_ts.replace("-", "").replace(":", "").replace("T", "_").split(".")[0].rstrip("Z")
            bak_name = f"{args.batch}_PRE_ERRATA_{ts_compact}_{live_sha[:8]}.txt"
            bak_dir = nd / "history" / "posted_readers"
            bak_dir.mkdir(parents=True, exist_ok=True)
            bak_p = c.assert_no_junction_escape(bak_dir / bak_name, nd)
            posted_backup_rel = bak_p.relative_to(Path(os.path.realpath(nd))).as_posix()
            wal_targets.append((bak_p, raw_bytes))
            if override_reason:
                new_spans_by_ch = {s.chapter_num: s for s in full_reparsed}
                ed_id = bstate["edition_id"]
                cmap_mutated = False
                for row in cmap:
                    if row.get("edition_id") == ed_id and row.get("posted", "").strip().lower() == "true":
                        rch = int(row["canonical_chapter"])
                        if rch in touched_posted_chs and rch in new_spans_by_ch:
                            row["chapter_byte_sha256"] = new_spans_by_ch[rch].byte_sha256
                            row["posted_reader_relpath"] = f"batches/{args.batch}/Reader_CURRENT.txt"
                            if row.get("status") == "ADOPTED_EXTERNAL_POSTED":
                                row["status"] = "NORMAL"
                                if not str(row.get("notes", "")).startswith("adopted_external:"):
                                    row["notes"] = f"adopted_external: {row.get('notes', '')}".strip()
                            updated_posted_chs.append(rch)
                            cmap_mutated = True
                if cmap_mutated:
                    wal_targets.append((nd / "CHAPTER_MAP.csv", c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)))

        all_prov = prov_items + new_prov
        delta_rec: dict[str, Any] = {
            "schema_version": 1,
            "delta_id": delta_id,
            "kind": "reader_patch",
            "batch_id": args.batch,
            "before_sha": live_sha,
            "after_sha": new_sha,
            "hunks": receipt_edits,
            "timestamp": now_ts,
        }
        if posted_backup_rel:
            delta_rec["posted_backup_relpath"] = posted_backup_rel
        if override_reason:
            delta_rec["ceo_override_reason"] = override_reason
        if updated_posted_chs:
            delta_rec["updated_posted_chapters"] = sorted(updated_posted_chs)

        wal_targets.extend(
            [
                (bd / "history" / "provenance.jsonl", _format_jsonl_bytes(all_prov)),
                (bd / "history" / f"delta_{delta_id}.json", (json.dumps(delta_rec, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ]
        )

        c.run_wal_transaction(
            nd,
            bd / "history",
            wal_targets,
            op_name="apply_reader",
        )
    res_out: dict[str, Any] = {"status": "OK", "delta_id": delta_id, "before_sha": live_sha, "after_sha": new_sha, "edits": receipt_edits}
    if reindexed_nk_warnings:
        res_out["reindexed_negative_keep_warnings"] = reindexed_nk_warnings
    if posted_backup_rel:
        res_out["posted_backup_relpath"] = posted_backup_rel
    if override_reason:
        res_out["ceo_override_reason"] = override_reason
    if updated_posted_chs:
        res_out["updated_posted_chapters"] = sorted(updated_posted_chs)
    return res_out


# ---------------------------------------------------------------------------
# Subcommand: sync-manual-edit (/save-edits)
# ---------------------------------------------------------------------------

def cmd_sync_manual_edit(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="sync_manual_edit"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)

        rdr_path = bd / "Reader_CURRENT.txt"
        live_bytes = c.read_bytes_strict(rdr_path)
        live_sha = c.sha256_bytes(live_bytes)
        rdr_real = os.path.normcase(os.path.realpath(rdr_path))
        expected_committed_sha = bstate.get("reader_current_sha")
        if args.baseline:
            base_path = c.check_input_path(args.baseline, workspace, novel_id=args.novel, allowed_root=nd)
            if os.path.normcase(os.path.realpath(base_path)) == rdr_real:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "SELF_BASELINE_FORBIDDEN",
                    "--baseline cannot reference Reader_CURRENT.txt itself.",
                )
            if not base_path.is_file():
                raise c.UNTWError(c.EXIT_IO, "BASELINE_NOT_FOUND", f"Specified --baseline file not found: {base_path}")
        else:
            base_path = bd / "history" / "Reader_LAST_COMMITTED.txt"
            if not base_path.is_file():
                base_path = bd / "RAW0.txt"
            if not base_path.is_file():
                raise c.UNTWError(c.EXIT_IO, "BASELINE_NOT_FOUND", "No trusted baseline snapshot (Reader_LAST_COMMITTED.txt or RAW0.txt) found.")
        base_bytes = c.read_bytes_strict(base_path)
        base_sha = c.sha256_bytes(base_bytes)
        if isinstance(expected_committed_sha, str) and vs.HEX64_RE.fullmatch(expected_committed_sha):
            if base_sha != expected_committed_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "UNTRUSTED_BASELINE",
                    f"Baseline SHA {base_sha} does not match committed BATCH_STATE reader_current_sha {expected_committed_sha}.",
                )
        else:
            # When reader_current_sha is null, ONLY independently pinned raw0_sha is trusted
            # (never self-asserted Reader_LAST_COMMITTED.txt bytes).
            trusted_shas = set()
            if isinstance(bstate.get("raw0_sha"), str) and vs.HEX64_RE.fullmatch(bstate["raw0_sha"]):
                trusted_shas.add(bstate["raw0_sha"])
            if not trusted_shas or base_sha not in trusted_shas:
                raise c.UNTWError(c.EXIT_CONFLICT, "UNTRUSTED_BASELINE", "Baseline does not match any independently pinned snapshot (raw0_sha).")

        if live_bytes == base_bytes and expected_committed_sha == live_sha:
            return {
                "status": "NOOP",
                "reader_current_sha": live_sha,
                "changed_chapters": [],
                "whitespace_or_eol_only_chapters": [],
                "byte_only_change": False,
            }

        openers = c.get_dialogue_openers(profile)
        num_re = c.get_target_number_regex(profile)
        base_list = c.parse_chapters_from_bytes(base_bytes, c.get_target_heading_regex(profile), dialogue_openers=openers, target_number_regex=num_re)
        live_list = c.parse_chapters_from_bytes(live_bytes, c.get_target_heading_regex(profile), dialogue_openers=openers, target_number_regex=num_re)
        base_spans = {s.chapter_num: s for s in base_list}
        live_spans = {s.chapter_num: s for s in live_list}

        if [(s.chapter_num, s.heading_line) for s in base_list] != [(s.chapter_num, s.heading_line) for s in live_list]:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "HEADING_STRUCTURE_CHANGED",
                f"Manual edit altered chapter headings or order: baseline {[s.chapter_num for s in base_list]} vs live {[s.chapter_num for s in live_list]}.",
            )

        posted_rows = c.posted_chapters_for_edition(cmap, bstate["edition_id"])
        ceo_override_any = bool(getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False))
        override_reason = str(getattr(args, "reason", None) or "").strip()
        if ceo_override_any and not override_reason:
            raise c.UNTWError(c.EXIT_USAGE, "CEO_OVERRIDE_REASON_REQUIRED", "--ceo-override / --ceo-override-posted requires non-empty --reason.")
        scoped_chs = set(c.parse_chapter_selection(args.chapters)) if getattr(args, "chapters", None) else None

        prov_items = _load_provenance(bd)
        changed_chs: list[int] = []
        byte_only_changed_chs: list[int] = []
        overridden_posted_chs: list[int] = []
        now = c.utc_now_iso()
        for ch in sorted(live_spans):
            if scoped_chs is not None and ch not in scoped_chs and live_spans[ch].byte_sha256 != base_spans[ch].byte_sha256:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "OUT_OF_SCOPE_MANUAL_EDIT",
                    f"Manual edit modified chapter {ch} outside requested --chapters scope {sorted(scoped_chs)}.",
                )
            if ch in posted_rows:
                prow = posted_rows[ch]
                is_adopted_no_sha = prow.get("status") == "ADOPTED_EXTERNAL_POSTED" and not prow.get("chapter_byte_sha256")
                modified_posted = (
                    (live_spans[ch].normalized_text != base_spans[ch].normalized_text)
                    if is_adopted_no_sha
                    else (live_spans[ch].byte_sha256 != prow["chapter_byte_sha256"])
                )
                if modified_posted:
                    if not (ceo_override_any and override_reason):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "POSTED_CHAPTER_MODIFIED",
                            f"Manual edit modified {'ADOPTED_EXTERNAL_POSTED' if is_adopted_no_sha else 'POSTED'} chapter {ch}; refusing to sync without --ceo-override --reason.",
                        )
                    overridden_posted_chs.append(ch)
            if live_spans[ch].normalized_text == base_spans[ch].normalized_text and live_spans[ch].byte_sha256 != base_spans[ch].byte_sha256:
                byte_only_changed_chs.append(ch)
            if live_spans[ch].normalized_text != base_spans[ch].normalized_text:
                changed_chs.append(ch)
                b_lines = base_spans[ch].normalized_text.splitlines()
                l_lines = live_spans[ch].normalized_text.splitlines()
                sm = difflib.SequenceMatcher(None, b_lines, l_lines)
                for tag, i1, i2, j1, j2 in sm.get_opcodes():
                    if tag == "equal":
                        continue
                    if tag == "delete":
                        for bl in b_lines[i1:i2]:
                            if bl.strip():
                                prov_items.append(
                                    {
                                        "chapter_id": ch,
                                        "actor": "user_manual_edit",
                                        "action": "delete",
                                        "before": bl,
                                        "after": "",
                                        "reason": "Synced manual user edit via /save-edits",
                                        "timestamp": now,
                                    }
                                )
                    elif tag == "insert":
                        for ll in l_lines[j1:j2]:
                            if ll.strip():
                                prov_items.append(
                                    {
                                        "chapter_id": ch,
                                        "actor": "user_manual_edit",
                                        "action": "edit",
                                        "before": "",
                                        "after": ll,
                                        "reason": "Synced manual user edit via /save-edits",
                                        "timestamp": now,
                                    }
                                )
                    elif tag == "replace":
                        b_seg = b_lines[i1:i2]
                        l_seg = l_lines[j1:j2]
                        paired = min(len(b_seg), len(l_seg))
                        for k in range(paired):
                            bl, ll = b_seg[k], l_seg[k]
                            if bl != ll and (ll.strip() or bl.strip()):
                                prov_items.append(
                                    {
                                        "chapter_id": ch,
                                        "actor": "user_manual_edit",
                                        "action": "delete" if not ll.strip() else "edit",
                                        "before": bl,
                                        "after": ll,
                                        "reason": "Synced manual user edit via /save-edits",
                                        "timestamp": now,
                                    }
                                )
                        for bl in b_seg[paired:]:
                            if bl.strip():
                                prov_items.append(
                                    {
                                        "chapter_id": ch,
                                        "actor": "user_manual_edit",
                                        "action": "delete",
                                        "before": bl,
                                        "after": "",
                                        "reason": "Synced manual user edit via /save-edits",
                                        "timestamp": now,
                                    }
                                )
                        for ll in l_seg[paired:]:
                            if ll.strip():
                                prov_items.append(
                                    {
                                        "chapter_id": ch,
                                        "actor": "user_manual_edit",
                                        "action": "edit",
                                        "before": "",
                                        "after": ll,
                                        "reason": "Synced manual user edit via /save-edits",
                                        "timestamp": now,
                                    }
                                )

        byte_only_change = bool(live_bytes != base_bytes and not changed_chs)
        stale_targets = sorted(set(changed_chs) | set(byte_only_changed_chs))
        if byte_only_change and not stale_targets:
            # Preamble / BOM / inter-chapter whitespace changed bytes without altering any parsed span
            stale_targets = sorted(live_spans.keys())
        if stale_targets or live_sha != expected_committed_sha:
            for ch in stale_targets:
                if str(ch) in bstate.get("chapters", {}):
                    bstate["chapters"][str(ch)]["state"] = "stale"
                    bstate["chapters"][str(ch)]["input_sha256"] = live_sha
            bstate["lifecycle_flags"]["release_ready"] = False
            bstate["lifecycle_flags"]["semantic_verified"] = False

        bstate["reader_current_sha"] = live_sha
        bstate["updated_at"] = now
        wal_targets: list[tuple[Path, bytes]] = [
            (bd / "history" / "Reader_LAST_COMMITTED.txt", live_bytes),
            (bd / "history" / "provenance.jsonl", _format_jsonl_bytes(prov_items)),
            (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
        ]
        posted_backup_rel: str | None = None
        if overridden_posted_chs:
            ts_compact = now.replace("-", "").replace(":", "").replace("T", "_").split(".")[0].rstrip("Z")
            bak_dir = nd / "history" / "posted_readers"
            bak_dir.mkdir(parents=True, exist_ok=True)
            bak_p = c.assert_no_junction_escape(bak_dir / f"{args.batch}_PRE_MANUAL_{ts_compact}_{base_sha[:8]}.txt", nd)
            posted_backup_rel = bak_p.relative_to(Path(os.path.realpath(nd))).as_posix()
            wal_targets.append((bak_p, base_bytes))
            ed_id = bstate["edition_id"]
            for row in cmap:
                if row.get("edition_id") == ed_id and row.get("posted", "").strip().lower() == "true":
                    rch = int(row["canonical_chapter"])
                    if rch in overridden_posted_chs and rch in live_spans:
                        row["chapter_byte_sha256"] = live_spans[rch].byte_sha256
                        row["posted_reader_relpath"] = f"batches/{args.batch}/Reader_CURRENT.txt"
                        if row.get("status") == "ADOPTED_EXTERNAL_POSTED":
                            row["status"] = "NORMAL"
                            if not str(row.get("notes", "")).startswith("adopted_external:"):
                                row["notes"] = f"adopted_external: {row.get('notes', '')}".strip()
            wal_targets.append((nd / "CHAPTER_MAP.csv", c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)))

        # Note: intentionally does NOT modify NEGATIVE_KEEP.jsonl
        c.run_wal_transaction(
            nd,
            bd / "history",
            wal_targets,
            op_name="sync_manual_edit",
        )
    res_sm: dict[str, Any] = {
        "status": "OK",
        "reader_current_sha": live_sha,
        "changed_chapters": changed_chs,
        "whitespace_or_eol_only_chapters": byte_only_changed_chs,
        "byte_only_change": byte_only_change,
        "provenance_actor": "user_manual_edit",
        "negative_keep_untouched": True,
    }
    if overridden_posted_chs:
        res_sm["overridden_posted_chapters"] = sorted(overridden_posted_chs)
        res_sm["posted_backup_relpath"] = posted_backup_rel
        res_sm["ceo_override_reason"] = override_reason
    return res_sm


def _load_bulk_replace_rules(workspace: Path, novel_id: str, args: Any) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    if getattr(args, "rules_file", None):
        nd = c.get_novel_dir(workspace, novel_id)
        rp = c.check_input_path(args.rules_file, workspace, novel_id=novel_id, allowed_roots=(nd, workspace / "user_config"))
        doc = vs.strict_json_loads(c.read_utf8_strict(rp))
        items = doc.get("rules") if isinstance(doc, dict) else doc
        if not isinstance(items, list) or not items:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "rules-file must contain a non-empty list of {find, replace} objects.")
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("find"), str) or not item["find"] or not isinstance(item.get("replace"), str):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", f"Invalid bulk-replace rule entry: {item!r}")
            rules.append(
                {
                    "find": item["find"],
                    "replace": item["replace"],
                    "regex": bool(item.get("regex", False)),
                    "case_sensitive": bool(item.get("case_sensitive", True)),
                    "reason": str(item.get("reason") or "").strip(),
                }
            )
    if getattr(args, "find", None) is not None:
        if getattr(args, "replace", None) is None:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "--find requires --replace.")
        if not args.find:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "--find must be non-empty.")
        rules.append(
            {
                "find": args.find,
                "replace": args.replace,
                "regex": bool(getattr(args, "regex", False)),
                "case_sensitive": not bool(getattr(args, "ignore_case", False)),
                "reason": str(getattr(args, "reason", None) or "").strip(),
            }
        )
    if not rules:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "Provide --find/--replace or --rules-file.")
    return rules


def cmd_bulk_replace(args: Any, workspace: Path) -> dict[str, Any]:
    """Intentional Replace All executed deterministically in Python with WAL, SHA sync, POSTED backup & rollback."""
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    rules = _load_bulk_replace_rules(workspace, args.novel, args)
    compiled: list[tuple[re.Pattern[str] | None, dict[str, Any]]] = []
    for r in rules:
        if r["regex"] or not r["case_sensitive"]:
            flags = 0 if r["case_sensitive"] else re.IGNORECASE
            pat_s = r["find"] if r["regex"] else re.escape(r["find"])
            try:
                compiled.append((re.compile(pat_s, flags), r))
            except re.error as exc:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_REGEX", f"Invalid regex {r['find']!r}: {exc}") from exc
        else:
            compiled.append((None, r))

    ceo_override_any = bool(getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False))
    override_reason = str(getattr(args, "reason", None) or "").strip()
    if ceo_override_any and not override_reason:
        raise c.UNTWError(c.EXIT_USAGE, "CEO_OVERRIDE_REASON_REQUIRED", "--ceo-override requires non-empty --reason.")
    check_only = bool(getattr(args, "check_only", False))
    allow_heading_edit = bool(getattr(args, "allow_heading_edit", False))
    scoped_chs = set(c.parse_chapter_selection(args.chapters)) if getattr(args, "chapters", None) else None

    lock_ctx = contextlib.nullcontext([]) if check_only else c.novel_commit_lock(nd, op="bulk_replace")
    with lock_ctx:
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)
        rdr_path = bd / "Reader_CURRENT.txt"
        before_bytes = c.read_bytes_strict(rdr_path)
        live_sha = c.sha256_bytes(before_bytes)
        pinned_sha = bstate.get("reader_current_sha")
        if isinstance(pinned_sha, str) and vs.HEX64_RE.fullmatch(pinned_sha) and pinned_sha != live_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "UNSYNCED_MANUAL_EDIT",
                "Reader_CURRENT.txt drifted from BATCH_STATE.json; run sync-manual-edit before bulk-replace.",
            )

        openers = c.get_dialogue_openers(profile)
        num_re = c.get_target_number_regex(profile)
        h_re = c.get_target_heading_regex(profile)
        spans = c.parse_chapters_from_bytes(before_bytes, h_re, dialogue_openers=openers, target_number_regex=num_re)
        posted_rows = c.posted_chapters_for_edition(cmap, bstate["edition_id"])
        nk_items = _load_negative_keep(nd)
        ceo_locked_targets: list[str] = []
        mg_p = nd / "MASTER_GLOSSARY.json"
        if mg_p.is_file():
            mg_doc = vs.strict_json_loads(c.read_utf8_strict(mg_p))
            for term in mg_doc.get("terms") or []:
                if isinstance(term, dict) and term.get("ceo_lock") is True and term.get("decision_status") != "deprecated":
                    tgt = str(term.get("target") or "").strip()
                    if tgt:
                        ceo_locked_targets.append(tgt)

        buf = bytearray()
        prev_end = 0
        affected_chs: list[int] = []
        touched_posted_chs: list[int] = []
        total_replacements = 0
        matched_lines = 0
        hunks: list[dict[str, Any]] = []
        new_prov: list[dict[str, Any]] = []
        now_ts = c.utc_now_iso()

        for sp in spans:
            if sp.start_byte > prev_end:
                buf.extend(before_bytes[prev_end : sp.start_byte])
            ch_raw = before_bytes[sp.start_byte : sp.end_byte]
            if scoped_chs is not None and sp.chapter_num not in scoped_chs:
                buf.extend(ch_raw)
                prev_end = sp.end_byte
                continue
            ch_text = ch_raw.decode("utf-8", errors="strict")
            lines_keep = ch_text.splitlines(keepends=True)
            ch_changed = False
            out_lines: list[str] = []
            for idx_l, raw_ln in enumerate(lines_keep):
                eol = "\r\n" if raw_ln.endswith("\r\n") else ("\n" if raw_ln.endswith("\n") else ("\r" if raw_ln.endswith("\r") else ""))
                body_ln = raw_ln[: len(raw_ln) - len(eol)] if eol else raw_ln
                if idx_l == 0 and not allow_heading_edit:
                    out_lines.append(raw_ln)
                    continue
                cur = body_ln
                hits_here = 0
                for pat, r in compiled:
                    if pat is None:
                        cnt = cur.count(r["find"])
                        if cnt:
                            cur = cur.replace(r["find"], r["replace"])
                            hits_here += cnt
                    else:
                        if r["regex"]:
                            cur, cnt = pat.subn(r["replace"], cur)
                        else:
                            cur, cnt = pat.subn(lambda _m, rep=r["replace"]: rep, cur)
                        hits_here += cnt
                if cur != body_ln:
                    if "\n" in cur or "\r" in cur:
                        raise c.UNTWError(c.EXIT_USAGE, "INVALID_BULK_REPLACE_NEWLINE", f"bulk-replace at ch {sp.chapter_num} cannot introduce raw newlines.")
                    # Guard NEGATIVE_KEEP (exact occurrence count!) and MASTER_GLOSSARY ceo_lock terms unless --ceo-override --reason
                    if not (ceo_override_any and override_reason):
                        for nk in nk_items:
                            if int(nk.get("chapter_id", -1)) == sp.chapter_num:
                                src_ex = str(nk.get("source_exact") or "")
                                if src_ex and body_ln.count(src_ex) > cur.count(src_ex):
                                    raise c.UNTWError(
                                        c.EXIT_CONFLICT,
                                        "NEGATIVE_KEEP_VIOLATION",
                                        f"bulk-replace would alter NEGATIVE_KEEP entry {src_ex!r} in ch {sp.chapter_num}; pass --ceo-override --reason.",
                                    )
                        for locked_tgt in ceo_locked_targets:
                            if body_ln.count(locked_tgt) > cur.count(locked_tgt):
                                raise c.UNTWError(
                                    c.EXIT_CONFLICT,
                                    "CEO_LOCK_TERM_VIOLATION",
                                    f"bulk-replace would alter ceo_lock glossary term {locked_tgt!r} in ch {sp.chapter_num}; pass --ceo-override --reason.",
                                )
                    ch_changed = True
                    matched_lines += 1
                    total_replacements += hits_here
                    hunks.append(
                        {
                            "chapter_id": sp.chapter_num,
                            "before": body_ln,
                            "after": cur,
                            "reason": override_reason or "Intentional bulk-replace",
                        }
                    )
                    new_prov.append(
                        {
                            "chapter_id": sp.chapter_num,
                            "actor": "bulk_replace",
                            "action": "edit",
                            "before": body_ln,
                            "after": cur,
                            "reason": override_reason or "Intentional bulk-replace",
                            "timestamp": now_ts,
                        }
                    )
                    out_lines.append(cur + eol)
                else:
                    out_lines.append(raw_ln)
            new_ch_bytes = "".join(out_lines).encode("utf-8")
            if ch_changed:
                if sp.chapter_num in posted_rows and not (ceo_override_any and override_reason):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_CHAPTER_MODIFIED",
                        f"bulk-replace touches POSTED chapter {sp.chapter_num}; pass --ceo-override --reason.",
                    )
                affected_chs.append(sp.chapter_num)
                if sp.chapter_num in posted_rows:
                    touched_posted_chs.append(sp.chapter_num)
            buf.extend(new_ch_bytes)
            prev_end = sp.end_byte
        if prev_end < len(before_bytes):
            buf.extend(before_bytes[prev_end:])

        if not affected_chs:
            return {
                "status": "NOOP",
                "operation": "guarded_patch.bulk-replace",
                "novel_id": args.novel,
                "batch_id": args.batch,
                "check_only": check_only,
                "reader_current_sha": live_sha,
                "matched_lines": 0,
                "total_replacements": 0,
                "affected_chapters": [],
            }

        new_bytes = bytes(buf)
        new_sha = c.sha256_bytes(new_bytes)
        if check_only:
            return {
                "status": "OK",
                "operation": "guarded_patch.bulk-replace",
                "novel_id": args.novel,
                "batch_id": args.batch,
                "check_only": True,
                "before_sha": live_sha,
                "after_sha": new_sha,
                "matched_lines": matched_lines,
                "total_replacements": total_replacements,
                "affected_chapters": sorted(affected_chs),
                "touched_posted_chapters": sorted(touched_posted_chs),
            }

        new_spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(new_bytes, h_re, dialogue_openers=openers, target_number_regex=num_re)
        }
        delta_id = f"bulk_{uuid.uuid4().hex[:10]}"
        for ch in affected_chs:
            if str(ch) in bstate.get("chapters", {}):
                bstate["chapters"][str(ch)]["state"] = "stale"
                bstate["chapters"][str(ch)]["input_sha256"] = new_sha
        bstate["reader_current_sha"] = new_sha
        bstate["lifecycle_flags"]["release_ready"] = False
        bstate["lifecycle_flags"]["semantic_verified"] = False
        bstate["updated_at"] = now_ts

        wal_targets: list[tuple[Path, bytes]] = [
            (rdr_path, new_bytes),
            (bd / "history" / "Reader_LAST_COMMITTED.txt", new_bytes),
        ]
        posted_backup_rel: str | None = None
        if touched_posted_chs:
            ts_compact = now_ts.replace("-", "").replace(":", "").replace("T", "_").split(".")[0].rstrip("Z")
            bak_dir = nd / "history" / "posted_readers"
            bak_dir.mkdir(parents=True, exist_ok=True)
            bak_p = c.assert_no_junction_escape(bak_dir / f"{args.batch}_PRE_BULK_{ts_compact}_{live_sha[:8]}.txt", nd)
            posted_backup_rel = bak_p.relative_to(Path(os.path.realpath(nd))).as_posix()
            wal_targets.append((bak_p, before_bytes))
            ed_id = bstate["edition_id"]
            for row in cmap:
                if row.get("edition_id") == ed_id and row.get("posted", "").strip().lower() == "true":
                    rch = int(row["canonical_chapter"])
                    if rch in touched_posted_chs and rch in new_spans:
                        row["chapter_byte_sha256"] = new_spans[rch].byte_sha256
                        row["posted_reader_relpath"] = f"batches/{args.batch}/Reader_CURRENT.txt"
                        if row.get("status") == "ADOPTED_EXTERNAL_POSTED":
                            row["status"] = "NORMAL"
                            if not str(row.get("notes", "")).startswith("adopted_external:"):
                                row["notes"] = f"adopted_external: {row.get('notes', '')}".strip()
            wal_targets.append((nd / "CHAPTER_MAP.csv", c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)))

        prov_items = _load_provenance(bd) + new_prov
        # Compute rollback-compatible hunks (reverse replace)
        delta_rec: dict[str, Any] = {
            "schema_version": 1,
            "delta_id": delta_id,
            "kind": "reader_patch",
            "operation": "bulk_replace",
            "batch_id": args.batch,
            "before_sha": live_sha,
            "after_sha": new_sha,
            "hunks": hunks,
            "before_snapshot_relpath": f"history/bulk_before_{delta_id}.txt",
            "timestamp": now_ts,
        }
        if posted_backup_rel:
            delta_rec["posted_backup_relpath"] = posted_backup_rel
        if override_reason:
            delta_rec["ceo_override_reason"] = override_reason
        wal_targets.extend(
            [
                (bd / "history" / f"bulk_before_{delta_id}.txt", before_bytes),
                (bd / "history" / "provenance.jsonl", _format_jsonl_bytes(prov_items)),
                (bd / "history" / f"delta_{delta_id}.json", (json.dumps(delta_rec, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ]
        )
        c.run_wal_transaction(nd, bd / "history", wal_targets, op_name="bulk_replace")

    res_br: dict[str, Any] = {
        "status": "OK",
        "operation": "guarded_patch.bulk-replace",
        "delta_id": delta_id,
        "before_sha": live_sha,
        "after_sha": new_sha,
        "matched_lines": matched_lines,
        "total_replacements": total_replacements,
        "affected_chapters": sorted(affected_chs),
    }
    if touched_posted_chs:
        res_br["updated_posted_chapters"] = sorted(touched_posted_chs)
        res_br["posted_backup_relpath"] = posted_backup_rel
    return res_br


# ---------------------------------------------------------------------------
# Subcommand: commit-deltas (7 Tier-2 Files + P0-3 W4/W6 Boundary + Self-Pruning)
# ---------------------------------------------------------------------------

def cmd_commit_deltas(args: Any, workspace: Path) -> dict[str, Any]:
    check_only = bool(getattr(args, "check_only", False))
    if check_only:
        # P1-8 + Astra P2-1: Check pending Tier-3 swap journal BEFORE NOOP early returns
        journal_ro = workspace / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
        if journal_ro.exists():
            raise c.UNTWError(
                c.EXIT_LOCK_BUSY,
                "TIER3_RECOVERY_PENDING",
                "Incomplete Tier-3 swap journal detected; run 'integrity.py system-recover' before committing deltas.",
            )
    nd = c.get_novel_dir(workspace, args.novel)
    if args.no_promotion:
        return {"status": "NOOP", "no_promotion": True, "check_only": check_only, "mutated_files": []}
    if not args.deltas:
        raise c.UNTWError(c.EXIT_USAGE, "DELTAS_REQUIRED", "--deltas is required unless --no-promotion is set.")

    deltas_path = c.check_input_path(args.deltas, workspace, novel_id=args.novel, allowed_roots=(nd, workspace / "user_config"))
    raw_deltas_bytes = c.read_bytes_strict(deltas_path)
    deltas_sha = c.sha256_bytes(raw_deltas_bytes)
    raw_lines = [ln for ln in raw_deltas_bytes.decode("utf-8", errors="strict").splitlines() if ln.strip()]
    proposals = [vs.strict_json_loads(ln) for ln in raw_lines]

    lock_ctx = contextlib.nullcontext() if check_only else c.novel_commit_lock(nd, op="commit_deltas")
    with lock_ctx:
        ab = c.load_active_batches(nd)
        active = [b["batch_id"] for b in ab["active_batches"] if b["status"] == "in_progress"]
        stage_allowed_files = {
            "w1": {"CHAPTER_MAP.csv", "NOVEL_PROFILE.json"},
            "w2": {"MASTER_GLOSSARY.json", "NEGATIVE_KEEP.jsonl", "CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md", "NOVEL_PROFILE.json"},
            "w4": set(c.TIER2_FILES),
            "w6": set(c.TIER2_FILES),
            "maintenance": set(c.TIER2_FILES),
            "new-adoption": set(c.TIER2_FILES),
            "preset-refresh": {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md", "NOVEL_PROFILE.json"},
        }
        live_ver = c.get_live_authority_version(nd)

        # P0 Idempotent Replay NOOP & CAS expected_authority_version check (evaluated BEFORE empty-payload NOOP!)
        req_delta_id = str(getattr(args, "delta_id", None) or "").strip()
        if req_delta_id:
            req_delta_id = c.validate_safe_id(req_delta_id, "delta_id")
            existing_delta_p = nd / "history" / f"delta_{req_delta_id}.json"
            if existing_delta_p.is_file():
                prev_d = vs.strict_json_loads(c.read_utf8_strict(existing_delta_p))
                if isinstance(prev_d, dict) and prev_d.get("deltas_sha256") == deltas_sha:
                    return {
                        "status": "NOOP",
                        "already_committed": True,
                        "delta_id": req_delta_id,
                        "authority_version": live_ver,
                        "mutated_files": [],
                    }
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "DELTA_ID_CONFLICT",
                    f"delta_id {req_delta_id!r} already committed with different payload SHA.",
                )
        exp_ver = getattr(args, "expected_authority_version", None)
        if exp_ver is not None and int(exp_ver) != int(live_ver):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "AUTHORITY_VERSION_CONFLICT",
                f"CAS mismatch: expected authority_version={exp_ver}, live={live_ver}.",
                {"expected_authority_version": int(exp_ver), "live_authority_version": int(live_ver)},
            )
        if not proposals:
            return {"status": "NOOP", "check_only": check_only, "authority_version": live_ver, "mutated_files": []}

        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")

        adoption_receipt_obj: dict[str, Any] | None = None
        preset_refresh_snap_dir: Path | None = None
        preset_refresh_before_manifest: dict[str, Any] | None = None
        preset_refresh_before_files: dict[str, str] = {}
        preset_refresh_snap_updates: dict[str, tuple[bytes, str]] = {}

        if args.stage_context == "w6":
            if active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W6_REQUIRES_BATCH_CLOSED",
                    f"W6 global promotion requires batch.py close first; active batches: {active}",
                )
        elif args.stage_context == "new-adoption":
            if not getattr(args, "adoption_receipt", None):
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "ADOPTION_RECEIPT_REQUIRED",
                    "new-adoption requires --adoption-receipt <adoption_manifest.json>.",
                )
            rcpt_p = c.check_input_path(
                args.adoption_receipt, workspace, novel_id=args.novel, allowed_roots=(nd, workspace / "user_config")
            )
            rcpt = vs.strict_json_loads(c.read_utf8_strict(rcpt_p))
            if (
                not isinstance(rcpt, dict)
                or rcpt.get("approved") is not True
                or rcpt.get("novel_id") != args.novel
                or rcpt.get("primary_edition_id") != profile["primary_edition_id"]
                or rcpt.get("initial_authority_version") != 1
                or not vs.HEX64_RE.fullmatch(str(rcpt.get("input_manifest_sha256", "")))
                or not vs.HEX64_RE.fullmatch(str(rcpt.get("deltas_sha256", "")))
                or str(rcpt.get("deltas_sha256", "")).lower() != deltas_sha.lower()
            ):
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "INVALID_ADOPTION_RECEIPT",
                    "adoption_manifest.json must be approved=true and bind (novel_id, primary_edition_id, initial_authority_version=1, 64-hex input_manifest_sha256, matching 64-hex deltas_sha256).",
                )
            consumed_path = nd / "history" / "adoption_consumed.json"
            if consumed_path.is_file():
                prev_cons = vs.strict_json_loads(c.read_utf8_strict(consumed_path))
                if (
                    prev_cons.get("input_manifest_sha256") == rcpt["input_manifest_sha256"]
                    and prev_cons.get("deltas_sha256") == deltas_sha
                ):
                    return {"status": "NOOP", "already_consumed": True, "authority_version": live_ver, "mutated_files": []}
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "ADOPTION_ALREADY_CONSUMED",
                    f"Novel {args.novel!r} already consumed its one-time new-adoption window.",
                )
            existing_deltas = list((nd / "history").glob("delta_*.json"))
            if active or live_ver != 1 or existing_deltas:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "ADOPTION_WINDOW_CLOSED",
                    f"new-adoption is permitted ONLY immediately after init-novel (active={active}, authority_version={live_ver}, prior_deltas={len(existing_deltas)}).",
                )
            adoption_receipt_obj = rcpt
        elif args.stage_context == "preset-refresh":
            if active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "PRESET_REFRESH_REQUIRES_QUIESCENCE",
                    f"preset-refresh requires ACTIVE_BATCHES == []; active batches: {active}",
                )
            snap_dir = nd / "staging" / "seeded_preset_snapshot"
            snap_manifest_p = snap_dir / "snapshot_manifest.json"
            eff = profile.get("effective_config", {})
            expected_snap_sha = eff.get("preset_snapshot_sha256") or (eff.get("seeded_from") or {}).get("preset_snapshot_sha256")
            if not snap_dir.is_dir() or not snap_manifest_p.is_file() or not expected_snap_sha:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "MISSING_PRESET_SNAPSHOT_BASELINE",
                    "Missing staging/seeded_preset_snapshot/ or preset_snapshot_sha256; run 'batch.py init-preset-snapshot --novel <id>' first for legacy novels.",
                )
            snap_manifest = vs.strict_json_loads(c.read_utf8_strict(snap_manifest_p))
            manifest_files = snap_manifest.get("files") if isinstance(snap_manifest, dict) else None
            if not isinstance(manifest_files, dict) or not manifest_files:
                raise c.UNTWError(c.EXIT_CONFLICT, "PRESET_SNAPSHOT_DRIFT", "Corrupt or empty snapshot_manifest.json.")
            live_snap_sha = compute_preset_snapshot_sha256(snap_dir, manifest_files)
            if live_snap_sha != expected_snap_sha:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "PRESET_SNAPSHOT_DRIFT",
                    f"On-disk seeded_preset_snapshot SHA ({live_snap_sha}) != NOVEL_PROFILE preset_snapshot_sha256 ({expected_snap_sha}).",
                )
            preset_refresh_snap_dir = snap_dir
            preset_refresh_before_manifest = copy.deepcopy(snap_manifest)
            for rel_s in sorted(manifest_files):
                preset_refresh_before_files[rel_s] = c.read_utf8_strict(c.assert_no_junction_escape(snap_dir / rel_s, snap_dir))
        elif args.stage_context == "w4":
            if not args.gate1_approved:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W4_GATE1_APPROVAL_REQUIRED",
                    "W4 Tier-2 commit requires explicit Gate 1 approval (--gate1-approved).",
                )
            if not active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W4_REQUIRES_ACTIVE_BATCH",
                    "W4 Tier-2 commit requires an active in_progress batch.",
                )
            if args.batch and args.batch not in active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W4_BATCH_NOT_ACTIVE",
                    f"W4 Tier-2 commit batch {args.batch!r} is not in_progress (active: {active}).",
                )
        elif args.stage_context in {"w1", "w2"}:
            if not active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "STAGE_REQUIRES_ACTIVE_BATCH",
                    f"{args.stage_context.upper()} Tier-2 commit requires an active in_progress batch.",
                )
            if args.batch and args.batch not in active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "STAGE_BATCH_NOT_ACTIVE",
                    f"{args.stage_context.upper()} batch {args.batch!r} is not in_progress (active: {active}).",
                )

        archived_issue_ids = _load_archived_issue_ids(nd)
        now = c.utc_now_iso()
        delta_id = req_delta_id or f"t2_{uuid.uuid4().hex[:10]}"

        # Load all 7 Tier-2 files inside lock
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        mg_prev_updated_at = mg.get("updated_at")
        nk = _load_negative_keep(nd)
        issues = c.load_issues_csv(nd)
        cmap = c.load_chapter_map(nd)
        style_md = c.read_utf8_strict(nd / "CANON_STYLE.md")
        domain_md = c.read_utf8_strict(nd / "DOMAIN_ERRORS_AND_LORE.md")

        file_before_snapshots: dict[str, str] = {}
        touched_files: set[str] = set()
        change_log: list[dict[str, Any]] = []
        inverse_ops: list[dict[str, Any]] = []

        for p_idx, p in enumerate(proposals):
            tfile = str(p.get("target_file", ""))
            op = str(p.get("op", "upsert"))
            prune_action = str(p.get("prune_action", "")).upper()

            if tfile not in c.TIER2_FILES:
                raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_TIER2_FILE", f"Invalid Tier-2 file: {tfile!r}")
            if tfile not in stage_allowed_files[args.stage_context]:
                err_code = "PRESET_REFRESH_FORBIDDEN_TARGET" if args.stage_context == "preset-refresh" else "STAGE_TIER2_WRITE_FORBIDDEN"
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    err_code,
                    f"Stage {args.stage_context!r} is not permitted to mutate {tfile!r}.",
                )

            if args.stage_context == "preset-refresh":
                if p.get("operator_approved") is not True:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "PRESET_REFRESH_APPROVAL_REQUIRED",
                        "Every preset-refresh delta item requires operator_approved=true.",
                    )
                r_act = str(p.get("rule_action", "")).strip()
                if r_act not in {"additive_rule", "replace_future_config"}:
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_PRESET_REFRESH_ACTION",
                        f"preset-refresh rule_action must be 'additive_rule' or 'replace_future_config', got {r_act!r}.",
                    )
                if tfile == "NOVEL_PROFILE.json" and r_act != "replace_future_config":
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_PRESET_REFRESH_ACTION",
                        "NOVEL_PROFILE.json preset-refresh requires rule_action='replace_future_config'.",
                    )
                p_rel = str(p.get("preset_relpath", "")).replace("\\", "/").strip()
                new_psha = str(p.get("new_sha256", "")).strip()
                old_psha = p.get("old_sha256")
                if not p_rel or not vs.HEX64_RE.fullmatch(new_psha):
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_PRESET_REFRESH_PROVENANCE",
                        "preset-refresh item requires preset_relpath and 64-hex new_sha256.",
                    )
                if old_psha is not None and not vs.HEX64_RE.fullmatch(str(old_psha)):
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_PRESET_REFRESH_PROVENANCE", "old_sha256 must be 64-hex or null.")
                if not (p_rel.startswith("presets/") or p_rel.startswith("user_config/presets/")):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "PRESET_REFRESH_OUTSIDE_PRESETS",
                        f"preset_relpath {p_rel!r} must lie inside presets/ or user_config/presets/.",
                    )
                src_preset_p = c.assert_no_junction_escape(workspace / p_rel, workspace)
                if not src_preset_p.is_file():
                    raise c.UNTWError(c.EXIT_IO, "PRESET_SOURCE_MISSING", f"Preset file not found: {p_rel!r}")
                live_pbytes = c.read_bytes_strict(src_preset_p)
                if c.sha256_bytes(live_pbytes) != new_psha:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "PRESET_SOURCE_SHA_MISMATCH",
                        f"Preset {p_rel!r} SHA does not match declared new_sha256.",
                    )
                if preset_refresh_before_manifest is not None:
                    snap_files_map = preset_refresh_before_manifest.get("files") or {}
                    expected_old_sha = (snap_files_map.get(p_rel) or {}).get("sha256")
                    if expected_old_sha is not None and old_psha != expected_old_sha:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "PRESET_SNAPSHOT_DRIFT",
                            f"preset-refresh old_sha256 {old_psha!r} != snapshot SHA {expected_old_sha!r} for {p_rel!r}.",
                        )
                    if expected_old_sha is None and old_psha is not None:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "PRESET_SNAPSHOT_DRIFT",
                            f"preset-refresh old_sha256 must be null for new preset {p_rel!r} not in snapshot.",
                        )
                preset_refresh_snap_updates[p_rel] = (live_pbytes, new_psha)

            if tfile not in file_before_snapshots:
                file_before_snapshots[tfile] = c.read_utf8_strict(nd / tfile)

            if tfile == "MASTER_GLOSSARY.json":
                term = _normalize_adopted_term(p.get("term", {}), p_idx) if args.stage_context == "new-adoption" else p.get("term", {})
                key_src = str(term.get("source", p.get("source", ""))).strip()
                key_scope = str(term.get("scope", p.get("scope", "global")))
                existing_idx = next(
                    (i for i, t in enumerate(mg["terms"]) if t["source"].strip().lower() == key_src.lower() and t["scope"] == key_scope),
                    None,
                )
                if prune_action == "KEEP":
                    continue
                if prune_action == "RETIRE" or op == "delete":
                    if existing_idx is None:
                        continue
                    old_t = mg["terms"][existing_idx]
                    is_non_prunable = (
                        p.get("pruning_tier") == "NON_PRUNABLE"
                        or old_t.get("authority_tier") == "ceo_locked"
                        or old_t.get("target_lock") == "ceo_lock"
                    )
                    if is_non_prunable:
                        if getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False):
                            _require_ceo_override(args, code="CEO_OVERRIDE_REASON_REQUIRED", message=f"Overriding NON_PRUNABLE/ceo_lock term {key_src!r} requires --ceo-override --reason.")
                        else:
                            err_c = "CEO_LOCK_PRUNE_FORBIDDEN" if old_t.get("target_lock") == "ceo_lock" else "NON_PRUNABLE_LOCKED"
                            raise c.UNTWError(c.EXIT_CONFLICT, err_c, f"Cannot retire protected/NON_PRUNABLE term {key_src!r}.")
                    inverse_ops.append({"target_file": tfile, "op": "restore_term", "term": copy.deepcopy(old_t)})
                    old_aliases = [str(old_t["source"])] + [str(v) for v in old_t.get("source_variants", []) if v]
                    if prune_action == "RETIRE":
                        old_t["decision_status"] = "deprecated"
                        old_t["version"] = int(old_t["version"]) + 1
                    else:
                        mg["terms"].pop(existing_idx)
                    touched_files.add(tfile)
                    change_log.append(
                        {
                            "target_file": tfile,
                            "source": key_src,
                            "aliases": sorted({a.strip() for a in old_aliases if a.strip()}),
                            "action": prune_action or op,
                        }
                    )
                else:
                    # Upsert / MERGE / REPLACE
                    term_norm = vs.apply_legacy_defaults("MASTER_GLOSSARY", {"terms": [term]})["terms"][0]
                    if existing_idx is not None:
                        old_t = mg["terms"][existing_idx]
                        lock_downgrade = old_t.get("target_lock") == "ceo_lock" and term_norm.get("target_lock") != "ceo_lock"
                        target_changed = old_t.get("target_lock") == "ceo_lock" and old_t["target"] != term_norm["target"]
                        soft_retired = (
                            old_t.get("target_lock") == "ceo_lock"
                            and old_t.get("decision_status") != "deprecated"
                            and term_norm.get("decision_status") == "deprecated"
                        )
                        if lock_downgrade or target_changed or soft_retired:
                            if getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False):
                                _require_ceo_override(args, code="CEO_OVERRIDE_REASON_REQUIRED", message=f"Overriding ceo_lock term {key_src!r} requires --ceo-override --reason.")
                            else:
                                msg = (
                                    f"Cannot downgrade ceo_lock on term {key_src!r}."
                                    if lock_downgrade
                                    else (
                                        f"Cannot retire NON_PRUNABLE ceo_lock term {key_src!r}."
                                        if soft_retired
                                        else f"Cannot overwrite ceo_lock term {key_src!r}."
                                    )
                                )
                                raise c.UNTWError(c.EXIT_CONFLICT, "CEO_LOCK_VIOLATION", msg)
                        if term_norm.get("decision_status") != "deprecated":
                            new_aliases = {term_norm["source"].strip().lower()} | {str(v).strip().lower() for v in term_norm.get("source_variants", []) if v}
                            for ot_i, ot in enumerate(mg["terms"]):
                                if ot_i == existing_idx or ot.get("decision_status") == "deprecated":
                                    continue
                                ot_aliases = {ot["source"].strip().lower()} | {str(v).strip().lower() for v in ot.get("source_variants", []) if v}
                                if new_aliases.intersection(ot_aliases) and ot["target"] != term_norm["target"]:
                                    raise c.UNTWError(c.EXIT_CONFLICT, "ALIAS_COLLISION", f"Alias collision on {new_aliases.intersection(ot_aliases)}")
                        changed_aliases = {old_t["source"], term_norm["source"]} | {
                            str(v) for v in list(old_t.get("source_variants", [])) + list(term_norm.get("source_variants", [])) if v
                        }
                        inverse_ops.append({"target_file": tfile, "op": "restore_term", "term": copy.deepcopy(old_t)})
                        mg["terms"][existing_idx] = term_norm
                    else:
                        changed_aliases = {term_norm["source"]} | {str(v) for v in term_norm.get("source_variants", []) if v}
                        # Global alias collision check
                        if term_norm.get("decision_status") != "deprecated":
                            new_aliases = {term_norm["source"].strip().lower()} | {str(v).strip().lower() for v in term_norm.get("source_variants", []) if v}
                            for ot in mg["terms"]:
                                if ot.get("decision_status") == "deprecated":
                                    continue
                                ot_aliases = {ot["source"].strip().lower()} | {str(v).strip().lower() for v in ot.get("source_variants", []) if v}
                                if new_aliases.intersection(ot_aliases) and ot["target"] != term_norm["target"]:
                                    raise c.UNTWError(c.EXIT_CONFLICT, "ALIAS_COLLISION", f"Alias collision on {new_aliases.intersection(ot_aliases)}")
                        inverse_ops.append({"target_file": tfile, "op": "remove_term", "source": key_src, "scope": key_scope})
                        mg["terms"].append(term_norm)
                    touched_files.add(tfile)
                    change_log.append(
                        {
                            "target_file": tfile,
                            "source": key_src,
                            "aliases": sorted({a.strip() for a in changed_aliases if a.strip()}),
                            "action": prune_action or op,
                        }
                    )
                mg["updated_at"] = now

            elif tfile == "NEGATIVE_KEEP.jsonl":
                if prune_action == "RETIRE" or op == "delete":
                    raise c.UNTWError(c.EXIT_CONFLICT, "NEGATIVE_KEEP_LOCKED", "Controlled Self-Pruning forbids retiring NEGATIVE_KEEP guards.")
                item = p["entry"]
                errs = vs.validate_document("NEGATIVE_KEEP", item)
                if errs:
                    raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0])
                kidx = next((i for i, x in enumerate(nk) if x["keep_id"] == item["keep_id"]), None)
                locus_key = (
                    item["chapter_id"],
                    str(item["scope"]),
                    str(item["coord_mode"]),
                    str(item["anchor_ref"]),
                    str(item["source_exact"]),
                )
                for i, x in enumerate(nk):
                    if i != kidx:
                        x_locus = (x["chapter_id"], str(x["scope"]), str(x["coord_mode"]), str(x["anchor_ref"]), str(x["source_exact"]))
                        if x_locus == locus_key:
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "DUPLICATE_NEGATIVE_KEEP_LOCUS",
                                f"Duplicate NEGATIVE_KEEP locus {locus_key!r} already protected by keep_id {x['keep_id']!r}.",
                            )
                if kidx is not None:
                    inverse_ops.append({"target_file": tfile, "op": "restore_nk", "entry": copy.deepcopy(nk[kidx])})
                    nk[kidx] = item
                else:
                    inverse_ops.append({"target_file": tfile, "op": "remove_nk", "keep_id": item["keep_id"]})
                    nk.append(item)
                touched_files.add(tfile)
                change_log.append(
                    {
                        "target_file": tfile,
                        "keep_id": item["keep_id"],
                        "chapter_id": item["chapter_id"],
                        "scope": str(item.get("scope", "chapter")),
                    }
                )

            elif tfile == "ISSUES_AND_LESSONS.csv":
                row = p["row"]
                iid = str(row["issue_id"]).strip()
                if iid in archived_issue_ids:
                    raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_ARCHIVED_ISSUE_ID", f"issue_id {iid!r} already exists in ISSUES_AND_LESSONS_ARCHIVE.csv.")
                iidx = next((i for i, r in enumerate(issues) if r["issue_id"] == iid), None)
                if prune_action == "RETIRE" or op == "delete":
                    if p.get("pruning_tier") == "NON_PRUNABLE" or (
                        iidx is not None and (issues[iidx].get("status") == "CEO_LOCK" or "NON_PRUNABLE" in issues[iidx].get("notes", ""))
                    ):
                        raise c.UNTWError(c.EXIT_CONFLICT, "NON_PRUNABLE_LOCKED", f"Cannot retire or delete NON_PRUNABLE issue {iid!r}.")
                    if iidx is not None:
                        inverse_ops.append({"target_file": tfile, "op": "restore_issue", "row": copy.deepcopy(issues[iidx])})
                        issues.pop(iidx)
                        touched_files.add(tfile)
                        change_log.append({"target_file": tfile, "issue_id": iid, "action": prune_action or "delete"})
                else:
                    if iidx is not None:
                        inverse_ops.append({"target_file": tfile, "op": "restore_issue", "row": copy.deepcopy(issues[iidx])})
                        issues[iidx] = row
                    else:
                        inverse_ops.append({"target_file": tfile, "op": "remove_issue", "issue_id": iid})
                        issues.append(row)
                    touched_files.add(tfile)
                    change_log.append({"target_file": tfile, "issue_id": iid, "action": "upsert"})

            elif tfile == "CHAPTER_MAP.csv":
                row = p["row"]
                ed = str(row["edition_id"])
                ch = int(row["canonical_chapter"])
                new_posted = str(row.get("posted", "false")).strip().lower() == "true"
                cidx = next((i for i, r in enumerate(cmap) if r["edition_id"] == ed and int(r["canonical_chapter"]) == ch), None)
                if cidx is not None:
                    old_r = cmap[cidx]
                    old_posted = old_r["posted"].lower() == "true"
                    if old_posted and not args.ceo_override_posted:
                        for col in ("posted", "posted_reader_relpath", "chapter_byte_sha256"):
                            if row.get(col, "") != old_r.get(col, ""):
                                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_ROW_IMMUTABLE", f"Cannot mutate POSTED row ({ed}, {ch}) col {col!r}.")
                    if new_posted and not old_posted and not args.ceo_override_posted:
                        _verify_posted_row_byte_proof(nd, profile, row)
                    inverse_ops.append({"target_file": tfile, "op": "restore_cmap", "row": copy.deepcopy(old_r)})
                    cmap[cidx] = row
                else:
                    if new_posted and not args.ceo_override_posted:
                        _verify_posted_row_byte_proof(nd, profile, row)
                    inverse_ops.append({"target_file": tfile, "op": "remove_cmap", "edition_id": ed, "canonical_chapter": ch})
                    cmap.append(row)
                touched_files.add(tfile)
                change_log.append({"target_file": tfile, "edition_id": ed, "canonical_chapter": ch})

            elif tfile in {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md"}:
                cur_text = style_md if tfile == "CANON_STYLE.md" else domain_md
                if p.get("base_sha256") and c.sha256_bytes(cur_text.encode("utf-8")) != p["base_sha256"]:
                    raise c.UNTWError(c.EXIT_CONFLICT, "BASE_SHA_MISMATCH", f"base_sha256 mismatch for {tfile}")
                if "append_rule" in p:
                    rule_text = str(p["append_rule"]).rstrip() + "\n"
                    updated = cur_text.rstrip() + "\n" + rule_text
                elif "full_text" in p:
                    updated = str(p["full_text"])
                else:
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_MD_DELTA", f"Provide base_sha256+full_text or append_rule for {tfile}")
                if tfile not in touched_files:
                    inverse_ops.append({"target_file": tfile, "op": "restore_full", "full_text": file_before_snapshots[tfile]})
                if tfile == "CANON_STYLE.md":
                    style_md = updated
                else:
                    domain_md = updated
                touched_files.add(tfile)
                ch_rec: dict[str, Any] = {"target_file": tfile, "action": "update_md"}
                if args.stage_context == "preset-refresh":
                    ch_rec.update(
                        {
                            "preset_relpath": p["preset_relpath"],
                            "old_sha256": p.get("old_sha256"),
                            "new_sha256": p["new_sha256"],
                            "rule_action": p["rule_action"],
                            "operator_approved": True,
                        }
                    )
                change_log.append(ch_rec)

            elif tfile == "NOVEL_PROFILE.json":
                if p.get("base_sha256") and c.sha256_file(nd / tfile) != p["base_sha256"]:
                    raise c.UNTWError(c.EXIT_CONFLICT, "BASE_SHA_MISMATCH", "base_sha256 mismatch for NOVEL_PROFILE.json")
                updates = p.get("updates", {})
                if not isinstance(updates, dict) or not updates:
                    raise c.UNTWError(c.EXIT_USAGE, "INVALID_PROFILE_UPDATES", "NOVEL_PROFILE.json delta requires non-empty updates object.")
                if args.stage_context == "preset-refresh":
                    if set(updates.keys()) != {"effective_config"} or not isinstance(updates.get("effective_config"), dict):
                        raise c.UNTWError(
                            c.EXIT_GATE_BLOCKED,
                            "PRESET_REFRESH_PROFILE_SCOPE",
                            "preset-refresh on NOVEL_PROFILE.json may ONLY update effective_config sub-keys.",
                        )
                    old_vals = {"effective_config": copy.deepcopy(profile.get("effective_config"))}
                    missing_keys: list[str] = []
                    merged_eff = copy.deepcopy(profile.get("effective_config", {}))
                    for ek, ev in updates["effective_config"].items():
                        merged_eff[ek] = ev
                    profile["effective_config"] = merged_eff
                else:
                    old_vals = {k: copy.deepcopy(profile[k]) for k in updates if k in profile}
                    missing_keys = [k for k in updates if k not in profile]
                    profile.update(updates)
                errs = vs.validate_document("NOVEL_PROFILE", profile)
                if errs:
                    raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0])
                inverse_ops.append({"target_file": tfile, "op": "restore_profile_keys", "old_vals": old_vals, "missing_keys": missing_keys})
                touched_files.add(tfile)
                ch_rec = {"target_file": tfile, "keys": sorted(updates)}
                if args.stage_context == "preset-refresh":
                    ch_rec.update(
                        {
                            "preset_relpath": p["preset_relpath"],
                            "old_sha256": p.get("old_sha256"),
                            "new_sha256": p["new_sha256"],
                            "rule_action": p["rule_action"],
                            "operator_approved": True,
                        }
                    )
                change_log.append(ch_rec)

        if not touched_files:
            return {"status": "NOOP", "authority_version": live_ver, "mutated_files": []}

        # Atomically sync seeded_preset_snapshot/ + preset_snapshot_sha256 on preset-refresh!
        snap_writes: list[tuple[Path, bytes]] = []
        preset_refresh_after_sha: str | None = None
        if args.stage_context == "preset-refresh" and preset_refresh_snap_dir is not None and preset_refresh_before_manifest is not None:
            if "NOVEL_PROFILE.json" not in file_before_snapshots:
                file_before_snapshots["NOVEL_PROFILE.json"] = c.read_utf8_strict(nd / "NOVEL_PROFILE.json")
            if "NOVEL_PROFILE.json" not in touched_files:
                inverse_ops.append(
                    {
                        "target_file": "NOVEL_PROFILE.json",
                        "op": "restore_profile_keys",
                        "old_vals": {"effective_config": copy.deepcopy(profile.get("effective_config"))},
                        "missing_keys": [],
                    }
                )
                touched_files.add("NOVEL_PROFILE.json")
            new_manifest = copy.deepcopy(preset_refresh_before_manifest)
            new_manifest_files = dict(new_manifest.get("files", {}))
            for p_rel, (p_bytes, p_sha) in sorted(preset_refresh_snap_updates.items()):
                snap_dest = c.assert_no_junction_escape(preset_refresh_snap_dir / p_rel, preset_refresh_snap_dir)
                snap_writes.append((snap_dest, p_bytes))
                new_manifest_files[p_rel] = {"sha256": p_sha, "bytes": len(p_bytes)}
            # Compute deterministic new snapshot SHA using updated file bytes/SHAs
            records = []
            for rel_k in sorted(new_manifest_files):
                if rel_k in preset_refresh_snap_updates:
                    pb, psha = preset_refresh_snap_updates[rel_k]
                    records.append([rel_k, psha, len(pb)])
                else:
                    records.append([rel_k, new_manifest_files[rel_k]["sha256"], int(new_manifest_files[rel_k]["bytes"])])
            preset_refresh_after_sha = c.sha256_bytes(json.dumps(records, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
            new_manifest["files"] = new_manifest_files
            new_manifest["preset_snapshot_sha256"] = preset_refresh_after_sha
            new_manifest["updated_at"] = now
            snap_writes.append(
                (
                    preset_refresh_snap_dir / "snapshot_manifest.json",
                    (json.dumps(new_manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                )
            )
            profile["effective_config"]["preset_snapshot_sha256"] = preset_refresh_after_sha
            if isinstance(profile["effective_config"].get("seeded_from"), dict):
                profile["effective_config"]["seeded_from"]["preset_snapshot_sha256"] = preset_refresh_after_sha
            p_errs = vs.validate_document("NOVEL_PROFILE", profile)
            if p_errs:
                raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", p_errs[0])

        # Validate updated structured docs before writing
        mg_errs = vs.validate_document("MASTER_GLOSSARY", mg)
        if mg_errs:
            raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", mg_errs[0])
        iss_bytes = c.format_csv_bytes(vs.ISSUES_CSV_HEADER, issues)
        _r, ierrs = vs.validate_issues_csv_text(iss_bytes.decode("utf-8"))
        if ierrs:
            raise c.UNTWError(c.EXIT_USAGE, "ISSUES_CSV_INVALID", ierrs[0])
        cmap_bytes = c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)
        _cr, cerrs = vs.validate_chapter_map_csv_text(cmap_bytes.decode("utf-8"))
        if cerrs:
            raise c.UNTWError(c.EXIT_USAGE, "CHAPTER_MAP_INVALID", cerrs[0])

        new_ver = live_ver + 1
        writes: list[tuple[Path, bytes]] = []
        file_after_sha256: dict[str, str] = {}
        if "MASTER_GLOSSARY.json" in touched_files:
            b = (json.dumps(mg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            file_after_sha256["MASTER_GLOSSARY.json"] = c.sha256_bytes(b)
            writes.append((nd / "MASTER_GLOSSARY.json", b))
        if "NEGATIVE_KEEP.jsonl" in touched_files:
            b = _format_jsonl_bytes(nk)
            file_after_sha256["NEGATIVE_KEEP.jsonl"] = c.sha256_bytes(b)
            writes.append((nd / "NEGATIVE_KEEP.jsonl", b))
        if "ISSUES_AND_LESSONS.csv" in touched_files:
            file_after_sha256["ISSUES_AND_LESSONS.csv"] = c.sha256_bytes(iss_bytes)
            writes.append((nd / "ISSUES_AND_LESSONS.csv", iss_bytes))
        if "CHAPTER_MAP.csv" in touched_files:
            file_after_sha256["CHAPTER_MAP.csv"] = c.sha256_bytes(cmap_bytes)
            writes.append((nd / "CHAPTER_MAP.csv", cmap_bytes))
        if "CANON_STYLE.md" in touched_files:
            b = style_md.encode("utf-8")
            file_after_sha256["CANON_STYLE.md"] = c.sha256_bytes(b)
            writes.append((nd / "CANON_STYLE.md", b))
        if "DOMAIN_ERRORS_AND_LORE.md" in touched_files:
            b = domain_md.encode("utf-8")
            file_after_sha256["DOMAIN_ERRORS_AND_LORE.md"] = c.sha256_bytes(b)
            writes.append((nd / "DOMAIN_ERRORS_AND_LORE.md", b))
        if "NOVEL_PROFILE.json" in touched_files:
            b = (json.dumps(profile, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            file_after_sha256["NOVEL_PROFILE.json"] = c.sha256_bytes(b)
            writes.append((nd / "NOVEL_PROFILE.json", b))
        delta_rec: dict[str, Any] = {
            "schema_version": 1,
            "delta_id": delta_id,
            "kind": "tier2_commit",
            "deltas_sha256": deltas_sha,
            "authority_version": new_ver,
            "stage_context": args.stage_context,
            "changes": change_log,
            "inverse_ops": inverse_ops,
            "file_before_snapshots": file_before_snapshots,
            "file_after_sha256": file_after_sha256,
            "mg_prev_updated_at": mg_prev_updated_at,
            "timestamp": now,
        }
        if args.stage_context == "preset-refresh" and preset_refresh_before_manifest is not None:
            delta_rec["preset_refresh_before_manifest"] = preset_refresh_before_manifest
            delta_rec["preset_refresh_before_files"] = preset_refresh_before_files
            delta_rec["preset_refresh_added_files"] = sorted(
                k for k in preset_refresh_snap_updates if k not in preset_refresh_before_files
            )
            delta_rec["preset_refresh_after_sha256"] = preset_refresh_after_sha
            writes.extend(snap_writes)
        if args.stage_context == "new-adoption" and adoption_receipt_obj is not None:
            consumed_doc = {
                "schema_version": 1,
                "novel_id": args.novel,
                "delta_id": delta_id,
                "input_manifest_sha256": adoption_receipt_obj["input_manifest_sha256"],
                "deltas_sha256": deltas_sha,
                "consumed_at": now,
            }
            writes.append((nd / "history" / "adoption_consumed.json", (json.dumps(consumed_doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        writes.append((nd / "history" / "authority_version.json", (json.dumps({"authority_version": new_ver, "updated_at": now}, indent=2) + "\n").encode("utf-8")))
        writes.append((nd / "history" / f"delta_{delta_id}.json", (json.dumps(delta_rec, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))

        if check_only:
            res_chk: dict[str, Any] = {
                "status": "OK",
                "check_only": True,
                "delta_id": delta_id,
                "deltas_sha256": deltas_sha,
                "live_authority_version": live_ver,
                "would_bump_authority_version_to": new_ver,
                "would_modify_files": sorted(touched_files),
                "change_count": len(change_log),
            }
            if "MASTER_GLOSSARY.json" in touched_files:
                changed_srcs = {
                    str(ch.get("source", "")).strip()
                    for ch in change_log
                    if ch.get("target_file") == "MASTER_GLOSSARY.json" and ch.get("action") not in {"RETIRE", "delete"}
                }
                rel_cands = _find_related_compound_review_candidates(mg.get("terms", []), {s for s in changed_srcs if s})
                if rel_cands:
                    res_chk["related_compound_review_candidates"] = rel_cands
            return res_chk

        c.run_wal_transaction(nd, nd / "history", writes, op_name="commit_deltas")
    res_out: dict[str, Any] = {"status": "OK", "delta_id": delta_id, "authority_version": new_ver, "mutated_files": sorted(touched_files)}
    if preset_refresh_after_sha:
        res_out["preset_snapshot_sha256"] = preset_refresh_after_sha
    if "MASTER_GLOSSARY.json" in touched_files:
        changed_srcs = {
            str(ch.get("source", "")).strip()
            for ch in change_log
            if ch.get("target_file") == "MASTER_GLOSSARY.json" and ch.get("action") not in {"RETIRE", "delete"}
        }
        rel_cands = _find_related_compound_review_candidates(mg.get("terms", []), {s for s in changed_srcs if s})
        if rel_cands:
            res_out["related_compound_review_candidates"] = rel_cands
    return res_out


def _find_related_compound_review_candidates(
    mg_terms: list[dict[str, Any]],
    changed_sources: set[str],
    *,
    cap: int = 50,
) -> list[dict[str, Any]]:
    """E04 advisory-only check: surface active compound terms containing an updated root source whose target differs."""
    if not changed_sources:
        return []
    changed_roots = [
        t
        for t in mg_terms
        if isinstance(t, dict)
        and str(t.get("source", "")).strip() in changed_sources
        and len(str(t.get("source", "")).strip()) >= 2
        and t.get("decision_status", "approved") not in {"deprecated", "branch_c_watchlist"}
        and str(t.get("target", "")).strip()
    ]
    if not changed_roots:
        return []
    out: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for root in changed_roots:
        r_cid = str(root.get("canonical_id", ""))
        r_src = str(root["source"]).strip()
        r_tgt = str(root["target"]).strip()
        r_tgt_cf = r_tgt.casefold()
        for other in mg_terms:
            if not isinstance(other, dict) or other.get("decision_status") == "deprecated":
                continue
            o_cid = str(other.get("canonical_id", ""))
            o_src = str(other.get("source", "")).strip()
            o_tgt = str(other.get("target", "")).strip()
            if not o_src or not o_tgt or o_cid == r_cid or o_src == r_src:
                continue
            o_aliases = [o_src] + [str(v).strip() for v in (other.get("source_variants") or []) if isinstance(v, str) and v.strip()]
            if not any(r_src in al and al != r_src for al in o_aliases):
                continue
            if r_tgt_cf in o_tgt.casefold():
                continue
            pair_k = (r_cid or r_src, o_cid or o_src)
            if pair_k in seen_pairs:
                continue
            seen_pairs.add(pair_k)
            out.append(
                {
                    "advisory": True,
                    "root_canonical_id": r_cid,
                    "root_source": r_src,
                    "root_target": r_tgt,
                    "compound_canonical_id": o_cid,
                    "compound_source": o_src,
                    "compound_target": o_tgt,
                    "compound_lock": other.get("target_lock", "open"),
                    "note": "Review whether this compound should align with the updated root term or stay a valid contextual/distinct-entity exception (never auto-edited).",
                }
            )
            if len(out) >= cap:
                return out
    return out


# ---------------------------------------------------------------------------
# Subcommand: rollback
# ---------------------------------------------------------------------------

def cmd_rollback(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    delta_id = c.validate_safe_id(args.delta_id, "delta_id")
    with c.novel_commit_lock(nd, op="rollback"):
        if args.batch:
            bd = c.get_batch_dir(nd, args.batch)
            b_dfile = c.assert_no_junction_escape(bd / "history" / f"delta_{delta_id}.json", bd / "history")
            if b_dfile.is_file():
                rec = vs.strict_json_loads(c.read_utf8_strict(b_dfile))
                if rec.get("kind") == "reader_patch":
                    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
                    bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
                    cmap = c.load_chapter_map(nd)
                    posted_chs = {
                        int(r["canonical_chapter"])
                        for r in cmap
                        if r["edition_id"] == bstate["edition_id"] and r["posted"].lower() == "true"
                    }
                    rdr_path = bd / "Reader_CURRENT.txt"
                    heading_re = c.get_target_heading_regex(profile)
                    live_rdr_bytes = c.read_bytes_strict(rdr_path)
                    expected_after_sha = rec.get("after_sha")
                    if expected_after_sha and c.sha256_bytes(live_rdr_bytes) != expected_after_sha:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "ROLLBACK_HUNK_OVERWRITTEN",
                            f"Cannot roll back {delta_id!r}: Reader_CURRENT.txt was modified after this delta.",
                        )
                    if rec.get("operation") == "bulk_replace" and rec.get("before_snapshot_relpath"):
                        snap_p = c.assert_no_junction_escape(bd / str(rec["before_snapshot_relpath"]), bd)
                        if not snap_p.is_file():
                            raise c.UNTWError(c.EXIT_IO, "ROLLBACK_SNAPSHOT_MISSING", f"Missing bulk-replace rollback snapshot {snap_p.name}.")
                        for h in rec.get("hunks", []):
                            ch = int(h["chapter_id"])
                            if ch in posted_chs and not (getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False)):
                                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_CHAPTER_PROTECTED", f"Cannot roll back POSTED chapter {ch}.")
                        new_bytes = c.read_bytes_strict(snap_p)
                        if rec.get("before_sha") and c.sha256_bytes(new_bytes) != rec["before_sha"]:
                            raise c.UNTWError(c.EXIT_CONFLICT, "ROLLBACK_SNAPSHOT_DRIFT", "Bulk-replace rollback snapshot SHA mismatch.")
                    else:
                        buf = bytearray(live_rdr_bytes)
                        for h in reversed(rec.get("hunks", [])):
                            ch = int(h["chapter_id"])
                            if ch in posted_chs and not (getattr(args, "ceo_override", False) or getattr(args, "ceo_override_posted", False)):
                                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_CHAPTER_PROTECTED", f"Cannot roll back POSTED chapter {ch}.")
                            spans = {
                                s.chapter_num: s
                                for s in c.parse_chapters_from_bytes(
                                    bytes(buf),
                                    heading_re,
                                    dialogue_openers=c.get_dialogue_openers(profile),
                                    target_number_regex=c.get_target_number_regex(profile),
                                )
                            }
                            if ch not in spans:
                                raise c.UNTWError(c.EXIT_CONFLICT, "ROLLBACK_HUNK_OVERWRITTEN", f"Chapter {ch} missing during rollback.")
                            span = spans[ch]
                            ch_raw_str = bytes(buf[span.start_byte:span.end_byte]).decode("utf-8", errors="strict")
                            after_s, before_s = str(h["after"]), str(h["before"])
                            if isinstance(h.get("match_pos"), int):
                                pos = int(h["match_pos"])
                                if pos < 0 or pos + len(after_s) > len(ch_raw_str) or ch_raw_str[pos:pos + len(after_s)] != after_s:
                                    raise c.UNTWError(c.EXIT_CONFLICT, "ROLLBACK_HUNK_OVERWRITTEN", f"Cannot revert modified hunk at offset {pos} on chapter {ch}.")
                            else:
                                if not after_s or ch_raw_str.count(after_s) != 1:
                                    raise c.UNTWError(c.EXIT_CONFLICT, "ROLLBACK_HUNK_OVERWRITTEN", f"Cannot unambiguously revert legacy hunk on chapter {ch}.")
                                pos = ch_raw_str.find(after_s)
                            new_ch = ch_raw_str[:pos] + before_s + ch_raw_str[pos + len(after_s):]
                            buf[span.start_byte:span.end_byte] = new_ch.encode("utf-8")
                        new_bytes = bytes(buf)
                    new_sha = c.sha256_bytes(new_bytes)
                    expected_before_sha = rec.get("before_sha")
                    if expected_before_sha and new_sha != expected_before_sha:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "ROLLBACK_SHA_MISMATCH",
                            f"Rollback result SHA ({new_sha}) does not match recorded before_sha ({expected_before_sha}).",
                        )
                    bstate["reader_current_sha"] = new_sha
                    for h in rec.get("hunks", []):
                        h_ch = str(h["chapter_id"])
                        if h_ch in bstate.get("chapters", {}):
                            bstate["chapters"][h_ch]["state"] = "stale"
                    bstate["lifecycle_flags"]["release_ready"] = False
                    bstate["lifecycle_flags"]["semantic_verified"] = False
                    bstate["updated_at"] = c.utc_now_iso()
                    c.run_wal_transaction(
                        nd,
                        bd / "history",
                        [
                            (rdr_path, new_bytes),
                            (bd / "history" / "Reader_LAST_COMMITTED.txt", new_bytes),
                            (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                        ],
                        op_name="rollback_reader",
                    )
                    return {"status": "OK", "rolled_back_delta_id": delta_id, "reader_current_sha": bstate["reader_current_sha"], "touched_files": ["Reader_CURRENT.txt"]}

        dfile = c.assert_no_junction_escape(nd / "history" / f"delta_{delta_id}.json", nd / "history")
        if not dfile.is_file():
            raise c.UNTWError(c.EXIT_IO, "DELTA_NOT_FOUND", f"Delta record not found: {delta_id}")
        rec = vs.strict_json_loads(c.read_utf8_strict(dfile))
        if rec.get("kind") == "tier2_rollover":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "ROLLOVER_NOT_ROLLBACKABLE", f"Delta {delta_id} is a tier2_rollover and cannot be rolled back.")

        archived_ids = _load_archived_issue_ids(nd)
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        nk = _load_negative_keep(nd)
        issues = c.load_issues_csv(nd)
        cmap = c.load_chapter_map(nd)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        touched: set[str] = set()

        for inv in reversed(rec.get("inverse_ops", [])):
            tf = inv["target_file"]
            op = inv["op"]
            if tf == "MASTER_GLOSSARY.json":
                if op == "remove_term":
                    inv_src_low = str(inv["source"]).strip().lower()
                    mg["terms"] = [
                        t
                        for t in mg["terms"]
                        if not (t["source"].strip().lower() == inv_src_low and t["scope"] == inv["scope"])
                    ]
                elif op == "restore_term":
                    term = inv["term"]
                    t_src_low = str(term["source"]).strip().lower()
                    mg["terms"] = [
                        t
                        for t in mg["terms"]
                        if not (t["source"].strip().lower() == t_src_low and t["scope"] == term["scope"])
                    ]
                    if term.get("decision_status") != "deprecated":
                        new_aliases = {t_src_low} | {str(v).strip().lower() for v in term.get("source_variants", []) if v}
                        for ot in mg["terms"]:
                            if ot.get("decision_status") == "deprecated":
                                continue
                            ot_aliases = {ot["source"].strip().lower()} | {str(v).strip().lower() for v in ot.get("source_variants", []) if v}
                            if new_aliases.intersection(ot_aliases) and ot["target"] != term["target"]:
                                raise c.UNTWError(
                                    c.EXIT_CONFLICT,
                                    "ALIAS_COLLISION",
                                    f"Rollback alias collision on {new_aliases.intersection(ot_aliases)}",
                                )
                    mg["terms"].append(term)
                touched.add(tf)
            elif tf == "NEGATIVE_KEEP.jsonl":
                if op == "remove_nk":
                    nk = [x for x in nk if x["keep_id"] != inv["keep_id"]]
                elif op == "restore_nk":
                    ent = inv["entry"]
                    nk = [x for x in nk if x["keep_id"] != ent["keep_id"]] + [ent]
                touched.add(tf)
            elif tf == "ISSUES_AND_LESSONS.csv":
                if op == "remove_issue":
                    issues = [r for r in issues if r["issue_id"] != inv["issue_id"]]
                elif op == "restore_issue":
                    row = inv["row"]
                    if row["issue_id"] in archived_ids:
                        raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_ARCHIVED_ISSUE_ID", f"Cannot restore archived issue_id {row['issue_id']!r}.")
                    issues = [r for r in issues if r["issue_id"] != row["issue_id"]] + [row]
                touched.add(tf)
            elif tf == "CHAPTER_MAP.csv":
                if op == "restore_cmap":
                    row = inv["row"]
                    cidx = next((i for i, r in enumerate(cmap) if r["edition_id"] == row["edition_id"] and int(r["canonical_chapter"]) == int(row["canonical_chapter"])), None)
                    if cidx is not None and cmap[cidx]["posted"].lower() == "true" and not args.ceo_override_posted:
                        raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_ROW_IMMUTABLE", "Cannot roll back POSTED chapter row.")
                    if cidx is not None:
                        cmap[cidx] = row
                    else:
                        cmap.append(row)
                elif op == "remove_cmap":
                    cidx = next((i for i, r in enumerate(cmap) if r["edition_id"] == inv["edition_id"] and int(r["canonical_chapter"]) == int(inv["canonical_chapter"])), None)
                    if cidx is not None and cmap[cidx]["posted"].lower() == "true" and not args.ceo_override_posted:
                        raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_ROW_IMMUTABLE", "Cannot roll back POSTED chapter row.")
                    if cidx is not None:
                        cmap.pop(cidx)
                touched.add(tf)
            elif tf == "NOVEL_PROFILE.json" and op == "restore_profile_keys":
                for mk in inv.get("missing_keys", []):
                    profile.pop(mk, None)
                profile.update(inv.get("old_vals", {}))
                touched.add(tf)
            elif tf in {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md"} and op == "restore_full":
                if rec.get("file_before_snapshots") is None:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "DELTA_SNAPSHOT_COMPACTED", "Snapshot compacted; cannot full-file restore.")
                expected_after = (rec.get("file_after_sha256") or {}).get(tf)
                if expected_after and c.sha256_file(nd / tf) != expected_after:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "ROLLBACK_SUPERSEDED_BY_NEWER_DELTA",
                        f"Cannot restore {tf!r}: newer edits exist (live SHA differs from delta's after_sha256).",
                    )
                touched.add(tf)

        file_after_map = rec.get("file_after_sha256") or {}
        for tf in sorted(touched):
            expected_after = file_after_map.get(tf)
            if expected_after and c.sha256_file(nd / tf) != expected_after:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "ROLLBACK_SUPERSEDED_BY_NEWER_DELTA",
                    f"Cannot roll back {tf!r}: newer edits exist (live SHA differs from delta's after_sha256).",
                )

        # Validate ALL mutated structured documents BEFORE writing rollback!
        if "MASTER_GLOSSARY.json" in touched:
            mg["updated_at"] = rec.get("mg_prev_updated_at") or c.utc_now_iso()
            mg_errs = vs.validate_document("MASTER_GLOSSARY", mg)
            if mg_errs:
                raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"Rollback MASTER_GLOSSARY invalid: {mg_errs[0]}")
        if "NOVEL_PROFILE.json" in touched:
            prof_errs = vs.validate_document("NOVEL_PROFILE", profile)
            if prof_errs:
                raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", f"Rollback NOVEL_PROFILE invalid: {prof_errs[0]}")
        iss_rb_bytes = c.format_csv_bytes(vs.ISSUES_CSV_HEADER, issues)
        if "ISSUES_AND_LESSONS.csv" in touched:
            _ir, ierrs = vs.validate_issues_csv_text(iss_rb_bytes.decode("utf-8"))
            if ierrs:
                raise c.UNTWError(c.EXIT_USAGE, "ISSUES_CSV_INVALID", f"Rollback ISSUES_AND_LESSONS invalid: {ierrs[0]}")
        cmap_rb_bytes = c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)
        if "CHAPTER_MAP.csv" in touched:
            _cr, cerrs = vs.validate_chapter_map_csv_text(cmap_rb_bytes.decode("utf-8"))
            if cerrs:
                raise c.UNTWError(c.EXIT_USAGE, "CHAPTER_MAP_INVALID", f"Rollback CHAPTER_MAP invalid: {cerrs[0]}")

        live_ver = c.get_live_authority_version(nd) + 1
        now = c.utc_now_iso()
        writes: list[tuple[Path, bytes]] = []
        if "MASTER_GLOSSARY.json" in touched:
            writes.append((nd / "MASTER_GLOSSARY.json", (json.dumps(mg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        if "NEGATIVE_KEEP.jsonl" in touched:
            writes.append((nd / "NEGATIVE_KEEP.jsonl", _format_jsonl_bytes(nk)))
        if "ISSUES_AND_LESSONS.csv" in touched:
            writes.append((nd / "ISSUES_AND_LESSONS.csv", iss_rb_bytes))
        if "CHAPTER_MAP.csv" in touched:
            writes.append((nd / "CHAPTER_MAP.csv", cmap_rb_bytes))
        if "NOVEL_PROFILE.json" in touched:
            writes.append((nd / "NOVEL_PROFILE.json", (json.dumps(profile, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        restored_md: set[str] = set()
        for inv in rec.get("inverse_ops", []):
            tf = inv["target_file"]
            if tf in {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md"} and inv["op"] == "restore_full" and tf not in restored_md:
                restored_md.add(tf)
                writes.append((nd / tf, str(inv["full_text"]).encode("utf-8")))

        # Restore seeded_preset_snapshot/ atomically if rolling back a preset-refresh delta
        unlink_after_wal: list[Path] = []
        if rec.get("stage_context") == "preset-refresh" and isinstance(rec.get("preset_refresh_before_manifest"), dict):
            snap_dir = nd / "staging" / "seeded_preset_snapshot"
            before_mf = rec["preset_refresh_before_manifest"]
            before_files = rec.get("preset_refresh_before_files") or {}
            for rel_s, content_s in sorted(before_files.items()):
                writes.append((c.assert_no_junction_escape(snap_dir / rel_s, snap_dir), str(content_s).encode("utf-8")))
            writes.append(
                (
                    snap_dir / "snapshot_manifest.json",
                    (json.dumps(before_mf, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                )
            )
            for added_rel in rec.get("preset_refresh_added_files") or []:
                ap = c.assert_no_junction_escape(snap_dir / str(added_rel), snap_dir)
                if ap.is_file():
                    unlink_after_wal.append(ap)

        rb_delta_id = f"rb_{uuid.uuid4().hex[:10]}"
        rb_changes: list[dict[str, Any]] = []
        cmap_rb_chs: set[int] = set()
        mg_rb_sources: set[str] = set()
        for inv in rec.get("inverse_ops", []):
            if inv.get("target_file") == "CHAPTER_MAP.csv":
                row_ch = (inv.get("row") or {}).get("canonical_chapter", inv.get("canonical_chapter"))
                if row_ch is not None:
                    cmap_rb_chs.add(int(row_ch))
            elif inv.get("target_file") == "MASTER_GLOSSARY.json":
                src_v = (inv.get("term") or {}).get("source") or inv.get("source")
                if src_v:
                    mg_rb_sources.add(str(src_v))
        for tf in sorted(touched):
            if tf == "CHAPTER_MAP.csv" and cmap_rb_chs:
                for ch_num in sorted(cmap_rb_chs):
                    rb_changes.append({"target_file": tf, "canonical_chapter": ch_num, "action": "rollback"})
            elif tf == "MASTER_GLOSSARY.json" and mg_rb_sources:
                for src_v in sorted(mg_rb_sources):
                    rb_changes.append({"target_file": tf, "source": src_v, "action": "rollback"})
            else:
                rb_changes.append({"target_file": tf, "action": "rollback"})
        rb_delta = {
            "schema_version": 1,
            "delta_id": rb_delta_id,
            "kind": "tier2_rollback",
            "rolled_back_delta_id": delta_id,
            "authority_version": live_ver,
            "changes": rb_changes,
            "file_before_snapshots": None,
            "timestamp": now,
        }
        writes.append((nd / "history" / "authority_version.json", (json.dumps({"authority_version": live_ver, "updated_at": now}, indent=2) + "\n").encode("utf-8")))
        writes.append((nd / "history" / f"delta_{rb_delta_id}.json", (json.dumps(rb_delta, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        c.run_wal_transaction(nd, nd / "history", writes, op_name="rollback")
        for ap in unlink_after_wal:
            try:
                if ap.is_file():
                    ap.unlink()
            except OSError as exc:
                raise c.UNTWError(
                    c.EXIT_IO,
                    "ROLLBACK_CLEANUP_FAILED",
                    f"Rollback restored authority files but failed to remove added snapshot file {ap.name!r}: {exc}",
                ) from exc
    return {"status": "OK", "rolled_back_delta_id": delta_id, "authority_version": live_ver, "touched_files": sorted(touched)}


# ---------------------------------------------------------------------------
# Subcommand: compact-history (Union-Find >100 Feedback + >100 Issues Rollover)
# ---------------------------------------------------------------------------

def _plan_feedback_rollover(qpath: Path, arch_path: Path, novel_dir: Path, scope_prefix: str) -> tuple[list[str], bytes | None, bytes | None]:
    if not qpath.is_file():
        return [], None, None
    c.assert_no_junction_escape(qpath, novel_dir)
    if c.is_reparse_or_symlink(qpath):
        raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink queue forbidden: {qpath}")
    raw_bytes = c.read_bytes_strict(qpath)
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"BOM forbidden in feedback queue: {qpath}")
    try:
        decoded_all = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"Invalid UTF-8 in {qpath}: {exc}") from exc
    if "\ufffd" in decoded_all:
        raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"U+FFFD in {qpath}")

    raw_lines = raw_bytes.splitlines(keepends=True)
    # Parse each non-blank line; build Union-Find across item_id & ack_of / related_ids
    parsed_lines: list[tuple[int, bytes, dict[str, Any] | None]] = []
    latest_status: dict[tuple[str, str], str] = {}
    first_seen_order: dict[str, int] = {}
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return parent.setdefault(x, x)

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for idx, rline in enumerate(raw_lines):
        if not rline.strip():
            parsed_lines.append((idx, rline, None))
            continue
        try:
            obj = vs.strict_json_loads(rline.decode("utf-8", errors="strict"))
        except Exception as exc:
            raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"Corrupt JSONL line {idx+1} in {qpath}: {exc}") from exc
        if not isinstance(obj, dict) or not obj.get("item_id"):
            raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_QUEUE", f"Missing item_id on line {idx+1} in {qpath}")
        iid = str(obj["item_id"])
        stg = str(obj.get("target_stage", "ANY"))
        find(iid)
        first_seen_order.setdefault(iid, idx)
        latest_status[(stg, iid)] = str(obj.get("status", "PENDING"))
        for link_k in ("ack_of", "parent_item_id"):
            if obj.get(link_k):
                union(iid, str(obj[link_k]))
        for rel in obj.get("related_item_ids", []) or []:
            union(iid, str(rel))
        parsed_lines.append((idx, rline, obj))

    unique_keys = list(latest_status.keys())
    if len(unique_keys) <= ROLLOVER_THRESHOLD:
        return [], None, None

    # Validate existing archive if present
    existing_arch_bytes = b""
    if arch_path.exists():
        c.assert_no_junction_escape(arch_path, novel_dir)
        if c.is_reparse_or_symlink(arch_path) or not arch_path.is_file():
            raise c.UNTWError(c.EXIT_IO, "INVALID_FEEDBACK_ARCHIVE", f"Invalid feedback archive: {arch_path}")
        existing_arch_bytes = c.read_bytes_strict(arch_path)
        for ln in existing_arch_bytes.decode("utf-8", errors="strict").splitlines():
            if ln.strip():
                vs.strict_json_loads(ln)

    # Group keys by Union-Find component
    comp_keys: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for stg, iid in unique_keys:
        comp_keys[find(iid)].append((stg, iid))

    # Eligible components: EVERY key in component has terminal status in {DONE, NO_PROMOTION}
    eligible_comps: list[tuple[int, str, list[tuple[str, str]]]] = []
    for root_id, keys in comp_keys.items():
        if all(latest_status[k] in {"DONE", "NO_PROMOTION"} for k in keys):
            oldest_pos = min(first_seen_order[iid] for _stg, iid in keys)
            eligible_comps.append((oldest_pos, root_id, keys))
    eligible_comps.sort(key=lambda x: (x[0], x[1]))

    need_to_remove = len(unique_keys) - ROLLOVER_THRESHOLD
    archive_roots: set[str] = set()
    archived_labels: list[str] = []
    removed_keys = 0
    for _pos, root_id, keys in eligible_comps:
        if removed_keys >= need_to_remove:
            break
        archive_roots.add(root_id)
        for stg, iid in sorted(keys):
            archived_labels.append(f"{scope_prefix}:{stg}:{iid}")
        removed_keys += len(keys)

    if not archive_roots:
        return [], None, None

    kept_chunks: list[bytes] = []
    archived_chunks: list[bytes] = []
    for _idx, rline, obj in parsed_lines:
        if obj is None:
            kept_chunks.append(rline)
        elif find(str(obj["item_id"])) in archive_roots:
            archived_chunks.append(rline if rline.endswith(b"\n") else rline + b"\n")
        else:
            kept_chunks.append(rline)

    new_arch_bytes = existing_arch_bytes
    if new_arch_bytes and not new_arch_bytes.endswith(b"\n"):
        new_arch_bytes += b"\n"
    new_arch_bytes += b"".join(archived_chunks)
    return archived_labels, b"".join(kept_chunks), new_arch_bytes


def cmd_compact_history(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    keep_recent = max(1, int(args.keep_recent))

    def _execute() -> dict[str, Any]:
        ab = c.load_active_batches(nd)
        active_ids = {b["batch_id"] for b in ab["active_batches"] if b["status"] == "in_progress"}
        is_quiescent = len(active_ids) == 0

        writes: list[tuple[Path, bytes]] = []
        compacted_deltas: list[str] = []
        issues_rolled_over: list[str] = []
        feedback_rolled_over: list[str] = []

        # 1. Strip bulky file_before_snapshots older than keep_recent chronologically (excluding tier2_rollover slots)
        non_rollover_deltas: list[tuple[Path, dict[str, Any]]] = []
        for df in sorted((nd / "history").glob("delta_*.json")):
            obj = vs.strict_json_loads(c.read_utf8_strict(df))
            if obj.get("kind") != "tier2_rollover":
                non_rollover_deltas.append((df, obj))
        non_rollover_deltas.sort(
            key=lambda pair: (
                str(pair[1].get("timestamp", "")),
                int(pair[1].get("authority_version", 0)),
                pair[0].name,
            )
        )
        if len(non_rollover_deltas) > keep_recent:
            for df, obj in non_rollover_deltas[:-keep_recent]:
                if obj.get("file_before_snapshots") is not None:
                    obj["file_before_snapshots"] = None
                    compacted_deltas.append(obj["delta_id"])
                    writes.append((df, (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))

        # 2. >100 ISSUES_AND_LESSONS.csv rollover (quiescent only, oldest (created_at, idx), terminal CLOSED/RETIRED with non-empty rule_or_guard_ref)
        issues = c.load_issues_csv(nd)
        if is_quiescent and len(issues) > ROLLOVER_THRESHOLD:
            arch_path = nd / "history" / "ISSUES_AND_LESSONS_ARCHIVE.csv"
            arch_rows: list[dict[str, str]] = []
            if arch_path.exists():
                c.assert_no_junction_escape(arch_path, nd / "history")
                if c.is_reparse_or_symlink(arch_path) or not arch_path.is_file():
                    raise c.UNTWError(c.EXIT_IO, "INVALID_ISSUES_ARCHIVE", f"Invalid archive path: {arch_path}")
                arch_rows, aerrs = vs.validate_issues_csv_text(c.read_utf8_strict(arch_path))
                if aerrs:
                    raise c.UNTWError(c.EXIT_IO, "INVALID_ISSUES_ARCHIVE", aerrs[0])
            arch_ids = {r["issue_id"] for r in arch_rows}

            eligible = [
                (r["created_at"], idx, r)
                for idx, r in enumerate(issues)
                if r["status"] in {"CLOSED", "RETIRED"} and r["rule_or_guard_ref"].strip()
            ]
            eligible.sort(key=lambda x: (x[0], x[1]))
            need = len(issues) - ROLLOVER_THRESHOLD
            to_archive = eligible[:need]
            to_archive_ids: set[str] = set()
            for _ts, _idx, r in to_archive:
                if r["issue_id"] in arch_ids:
                    raise c.UNTWError(c.EXIT_CONFLICT, "ISSUES_ARCHIVE_ID_CONFLICT", f"Issue {r['issue_id']!r} already archived.")
                to_archive_ids.add(r["issue_id"])
                issues_rolled_over.append(r["issue_id"])
                arch_rows.append(r)

            if to_archive_ids:
                kept_issues = [r for r in issues if r["issue_id"] not in to_archive_ids]
                new_ver = c.get_live_authority_version(nd) + 1
                now = c.utc_now_iso()
                r_delta_id = f"rollover_{uuid.uuid4().hex[:8]}"
                r_delta = {
                    "schema_version": 1,
                    "delta_id": r_delta_id,
                    "kind": "tier2_rollover",
                    "authority_version": new_ver,
                    "changes": [{"target_file": "ISSUES_AND_LESSONS.csv", "action": "rollover"}],
                    "archived_issue_ids": issues_rolled_over,
                    "file_before_snapshots": None,
                    "timestamp": now,
                }
                writes.append((nd / "ISSUES_AND_LESSONS.csv", c.format_csv_bytes(vs.ISSUES_CSV_HEADER, kept_issues)))
                writes.append((arch_path, c.format_csv_bytes(vs.ISSUES_CSV_HEADER, arch_rows)))
                writes.append((nd / "history" / "authority_version.json", (json.dumps({"authority_version": new_ver, "updated_at": now}, indent=2) + "\n").encode("utf-8")))
                writes.append((nd / "history" / f"delta_{r_delta_id}.json", (json.dumps(r_delta, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))

        # 3. >100 WORKFLOW_FEEDBACK_QUEUE.jsonl rollover (novel queue when quiescent + closed batches)
        if is_quiescent:
            labels, kept_b, arch_b = _plan_feedback_rollover(
                nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl",
                nd / "history" / "WORKFLOW_FEEDBACK_QUEUE_ARCHIVE.jsonl",
                nd,
                "novel",
            )
            if labels and kept_b is not None and arch_b is not None:
                feedback_rolled_over.extend(labels)
                writes.append((nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl", kept_b))
                writes.append((nd / "history" / "WORKFLOW_FEEDBACK_QUEUE_ARCHIVE.jsonl", arch_b))

        batches_dir = nd / "batches"
        if batches_dir.is_dir():
            for bd in sorted(batches_dir.iterdir()):
                if not bd.is_dir() or bd.name in active_ids or c.is_reparse_or_symlink(bd):
                    continue
                labels, kept_b, arch_b = _plan_feedback_rollover(
                    bd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl",
                    bd / "history" / "WORKFLOW_FEEDBACK_QUEUE_ARCHIVE.jsonl",
                    nd,
                    f"batch:{bd.name}",
                )
                if labels and kept_b is not None and arch_b is not None:
                    feedback_rolled_over.extend(labels)
                    writes.append((bd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl", kept_b))
                    writes.append((bd / "history" / "WORKFLOW_FEEDBACK_QUEUE_ARCHIVE.jsonl", arch_b))

        # Two-phase plan-before-mutate: validate ALL ledgers, evidence refs, frozen manifests,
        # and prune targets BEFORE executing WAL rollover or deleting any file/dir.
        pruned_staging: list[str] = []
        protected_staging_skipped: list[str] = []
        pruned_exports: list[str] = []
        planned_staging_deletes: list[Path] = []
        planned_export_deletes: list[Path] = []
        cmap_rows = c.load_chapter_map(nd)
        posted_refs = {r.get("posted_reader_relpath", "").replace("\\", "/") for r in cmap_rows if r["posted"].lower() == "true" and r.get("posted_reader_relpath")}

        def _norm_key(p: Path) -> str:
            return os.path.normcase(os.path.realpath(p))

        def _collect_evidence_refs(qpath: Path, base_roots: tuple[Path, ...], *, pending_only: bool) -> set[str]:
            out: set[str] = set()
            if not (qpath.exists() or os.path.islink(qpath)):
                return out
            if c.is_reparse_or_symlink(qpath):
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink/junction forbidden on evidence ledger: {qpath}")
            records: list[dict[str, Any]] = []
            for ln in c.read_utf8_strict(qpath).splitlines():
                if not ln.strip():
                    continue
                try:
                    obj = vs.strict_json_loads(ln)
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_EVIDENCE_LEDGER", f"Cannot parse {qpath.name}: {exc}") from exc
                if not isinstance(obj, dict):
                    raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_EVIDENCE_LEDGER", f"Non-object JSONL record in {qpath.name}.")
                records.append(obj)
            active_keys: set[tuple[str, str]] = set()
            if pending_only:
                latest_st: dict[tuple[str, str], str] = {}
                for r_idx, rec in enumerate(records, 1):
                    stg = str(rec.get("target_stage") or "ANY").strip().upper()
                    iid = str(rec.get("item_id") or rec.get("feedback_id") or rec.get("id") or f"L{r_idx}").strip()
                    st = str(rec.get("status") or "PENDING").strip().upper()
                    latest_st[(stg, iid)] = st
                active_keys = {k for k, v in latest_st.items() if v in {"PENDING", "DEFERRED"}}
            for r_idx, rec in enumerate(records, 1):
                if pending_only:
                    stg = str(rec.get("target_stage") or "ANY").strip().upper()
                    iid = str(rec.get("item_id") or rec.get("feedback_id") or rec.get("id") or f"L{r_idx}").strip()
                    if (stg, iid) not in active_keys:
                        continue
                ev_raw = rec.get("evidence_ref")
                ev_list = [ev_raw] if isinstance(ev_raw, str) else (ev_raw if isinstance(ev_raw, list) else [])
                for ev in ev_list:
                    if isinstance(ev, str) and ev.strip():
                        ev_norm = ev.strip().replace("\\", "/")
                        for br in base_roots:
                            with contextlib.suppress(OSError):
                                out.add(_norm_key(br / ev_norm))
            return out

        novel_fb_prot = _collect_evidence_refs(nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl", (nd, nd / "staging"), pending_only=True)

        if batches_dir.is_dir():
            for bd in sorted(batches_dir.iterdir()):
                if not bd.is_dir() or bd.name in active_ids or c.is_reparse_or_symlink(bd):
                    continue
                st_dir = bd / "staging"
                batch_prot_norms = set(novel_fb_prot)
                if args.prune_closed_staging or args.prune_old_exports:
                    batch_prot_norms |= _collect_evidence_refs(st_dir / "WORKFLOW_FEEDBACK_QUEUE.jsonl", (bd, st_dir, nd), pending_only=True)
                    batch_prot_norms |= _collect_evidence_refs(bd / "QA_LEDGER.jsonl", (bd, st_dir, nd), pending_only=False)
                    batch_prot_norms |= _collect_evidence_refs(st_dir / "QA_LEDGER.jsonl", (bd, st_dir, nd), pending_only=False)
                if args.prune_closed_staging and st_dir.is_dir():
                    c.assert_no_junction_escape(st_dir, nd)
                    keep_names = {"QA_LEDGER.jsonl", "WORKFLOW_FEEDBACK_QUEUE.jsonl", "egress_consent.json"}
                    prot_norms = batch_prot_norms
                    for item in sorted(st_dir.iterdir()):
                        if item.name in keep_names:
                            continue
                        if c.is_reparse_or_symlink(item):
                            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink/junction forbidden in staging: {item}")
                        rel_item = item.relative_to(nd).as_posix()
                        ink = _norm_key(item)
                        if (
                            any(ref == rel_item or ref.startswith(rel_item + "/") for ref in posted_refs)
                            or ink in prot_norms
                            or (item.is_dir() and any(pk.startswith(ink + os.sep) for pk in prot_norms))
                        ):
                            protected_staging_skipped.append(rel_item)
                            continue
                        c.assert_no_junction_escape(item, nd)
                        pruned_staging.append(rel_item)
                        planned_staging_deletes.append(item)
                if args.prune_old_exports and (bd / "exports").is_dir():
                    exp_root = bd / "exports"
                    c.assert_no_junction_escape(exp_root, nd)
                    frozen_names: set[str] = set()
                    freg = exp_root / ".frozen_exports.json"
                    if freg.exists() or os.path.islink(freg):
                        if c.is_reparse_or_symlink(freg) or not freg.is_file():
                            raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_FROZEN_MANIFEST", f".frozen_exports.json is not a regular file: {freg}")
                        c.assert_no_junction_escape(freg, exp_root)
                        try:
                            fdoc = vs.strict_json_loads(c.read_utf8_strict(freg))
                        except Exception as exc:
                            raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_FROZEN_MANIFEST", f"Corrupt .frozen_exports.json in {exp_root}: {exc}") from exc
                        if (
                            not isinstance(fdoc, dict)
                            or not isinstance(fdoc.get("frozen_dirs"), list)
                            or not all(isinstance(x, str) for x in fdoc["frozen_dirs"])
                        ):
                            raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_FROZEN_MANIFEST", f"Malformed .frozen_exports.json in {exp_root}: expected string list 'frozen_dirs'.")
                        frozen_names = set(fdoc["frozen_dirs"])
                    exp_dirs = sorted(
                        [d for d in exp_root.iterdir() if d.is_dir() and not c.is_reparse_or_symlink(d)],
                        key=lambda p: (p.stat().st_mtime, p.name),
                    )
                    # Always preserve newest export, frozen exports, POSTED refs, and active evidence_ref targets
                    for d in exp_dirs[:-1]:
                        if d.name in frozen_names or (d / ".frozen_export.json").is_file():
                            continue
                        d_rel = d.relative_to(nd).as_posix()
                        d_ink = _norm_key(d)
                        if (
                            any(ref == d_rel or ref.startswith(d_rel + "/") for ref in posted_refs)
                            or d_ink in batch_prot_norms
                            or any(pk.startswith(d_ink + os.sep) for pk in batch_prot_norms)
                        ):
                            protected_staging_skipped.append(d_rel)
                            continue
                        c.assert_no_junction_escape(d, nd)
                        pruned_exports.append(d_rel)
                        planned_export_deletes.append(d)

        # Phase 2: All validations passed — apply WAL writes and planned deletes cleanly.
        if args.apply:
            if writes:
                c.run_wal_transaction(nd, nd / "history", writes, op_name="compact_history")
            for item in planned_staging_deletes:
                c.assert_no_junction_escape(item, nd)
                if item.is_dir():
                    shutil.rmtree(item)
                elif item.exists():
                    item.unlink()
            for d in planned_export_deletes:
                c.assert_no_junction_escape(d, nd)
                if d.is_dir():
                    shutil.rmtree(d)

        return {
            "status": "OK",
            "mode": "apply" if args.apply else "dry_run",
            "compacted_deltas": compacted_deltas,
            "issues_rolled_over": issues_rolled_over,
            "feedback_items_rolled_over": feedback_rolled_over,
            "pruned_closed_staging": pruned_staging,
            "protected_staging_skipped": protected_staging_skipped,
            "pruned_old_exports": pruned_exports,
        }

    if args.apply:
        with c.novel_commit_lock(nd, op="compact_history"):
            return _execute()
    return _execute()


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="guarded_patch.py", description="UNTW Guarded Patching & Tier-2 Compaction")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_ar = sub.add_parser("apply-reader")
    p_ar.add_argument("--novel", required=True)
    p_ar.add_argument("--batch", required=True)
    p_ar.add_argument("--patch-file", required=True)
    p_ar.add_argument("--ceo-override", action="store_true", help="Unified owner override for POSTED/ceo_lock/NEGATIVE_KEEP (requires --reason)")
    p_ar.add_argument("--ceo-override-posted", action="store_true")
    p_ar.add_argument("--reason", default=None, help="Explicit owner reason for override")
    p_ar.add_argument("--override-protected-provenance", action="store_true")

    p_sm = sub.add_parser("sync-manual-edit")
    p_sm.add_argument("--novel", required=True)
    p_sm.add_argument("--batch", required=True)
    p_sm.add_argument("--baseline", default=None)
    p_sm.add_argument("--chapters", default=None)
    p_sm.add_argument("--ceo-override", action="store_true")
    p_sm.add_argument("--ceo-override-posted", action="store_true")
    p_sm.add_argument("--reason", default=None)

    p_br = sub.add_parser("bulk-replace", help="Deterministic Python Intentional Replace All with WAL, SHA sync & rollback")
    p_br.add_argument("--novel", required=True)
    p_br.add_argument("--batch", required=True)
    p_br.add_argument("--find", default=None)
    p_br.add_argument("--replace", default=None)
    p_br.add_argument("--rules-file", default=None)
    p_br.add_argument("--chapters", default=None)
    p_br.add_argument("--regex", action="store_true")
    p_br.add_argument("--ignore-case", action="store_true")
    p_br.add_argument("--allow-heading-edit", action="store_true")
    p_br.add_argument("--check-only", action="store_true")
    p_br.add_argument("--ceo-override", action="store_true")
    p_br.add_argument("--ceo-override-posted", action="store_true")
    p_br.add_argument("--reason", default=None)

    p_cd = sub.add_parser("commit-deltas")
    p_cd.add_argument("--novel", required=True)
    p_cd.add_argument("--batch", default=None)
    p_cd.add_argument("--deltas", default=None)
    p_cd.add_argument("--stage-context", default="w4", choices=["w1", "w2", "w4", "w6", "maintenance", "new-adoption", "preset-refresh"])
    p_cd.add_argument("--adoption-receipt", default=None)
    p_cd.add_argument("--gate1-approved", action="store_true")
    p_cd.add_argument("--no-promotion", action="store_true")
    p_cd.add_argument("--ceo-override", action="store_true")
    p_cd.add_argument("--ceo-override-posted", action="store_true")
    p_cd.add_argument("--reason", default=None)
    p_cd.add_argument("--expected-authority-version", type=int, default=None, help="CAS expected authority_version")
    p_cd.add_argument("--delta-id", default=None, help="Optional idempotent delta_id for crash-safe replay NOOP")
    p_cd.add_argument("--check-only", action="store_true", help="Read-only full validation dry-run (0 disk writes, no commit lock/lease)")

    p_rb = sub.add_parser("rollback")
    p_rb.add_argument("--novel", required=True)
    p_rb.add_argument("--batch", default=None)
    p_rb.add_argument("--delta-id", required=True)
    p_rb.add_argument("--ceo-override", action="store_true")
    p_rb.add_argument("--ceo-override-posted", action="store_true")
    p_rb.add_argument("--reason", default=None)

    p_ch = sub.add_parser("compact-history")
    p_ch.add_argument("--novel", required=True)
    p_ch.add_argument("--keep-recent", type=int, default=20)
    p_ch.add_argument("--prune-closed-staging", action="store_true")
    p_ch.add_argument("--prune-old-exports", action="store_true")
    p_ch.add_argument("--apply", action="store_true")

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    is_readonly_gp = (
        (args.subcmd == "compact-history" and not bool(getattr(args, "apply", False)))
        or (args.subcmd in {"commit-deltas", "bulk-replace"} and bool(getattr(args, "check_only", False)))
    )
    lease_ctx = contextlib.nullcontext() if is_readonly_gp else c.helper_lease(workspace, op=f"patch:{args.subcmd}")
    with lease_ctx:
        if args.subcmd == "apply-reader":
            res = cmd_apply_reader(args, workspace)
        elif args.subcmd == "sync-manual-edit":
            res = cmd_sync_manual_edit(args, workspace)
        elif args.subcmd == "bulk-replace":
            res = cmd_bulk_replace(args, workspace)
        elif args.subcmd == "commit-deltas":
            res = cmd_commit_deltas(args, workspace)
        elif args.subcmd == "rollback":
            res = cmd_rollback(args, workspace)
        elif args.subcmd == "compact-history":
            res = cmd_compact_history(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

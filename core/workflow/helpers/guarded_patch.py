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
import shutil
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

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


# ---------------------------------------------------------------------------
# Subcommand: apply-reader (with E_reverts_fix + NEGATIVE_KEEP + POSTED guards)
# ---------------------------------------------------------------------------

def cmd_apply_reader(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    patch_doc = vs.strict_json_loads(c.read_utf8_strict(Path(args.patch_file).resolve()))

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
        expected_sha = patch_doc.get("expected_before_sha")
        if expected_sha and expected_sha != live_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "EXPECTED_BEFORE_SHA_MISMATCH",
                f"Reader_CURRENT.txt SHA mismatch: expected {expected_sha}, live {live_sha}.",
            )

        posted_chapters = {
            int(r["canonical_chapter"])
            for r in cmap
            if r["edition_id"] == bstate["edition_id"] and r["posted"].lower() == "true"
        }
        ceo_locked_targets = {t["target"] for t in mg.get("terms", []) if t.get("target_lock") == "ceo_lock"}

        actor = str(patch_doc.get("actor", "w4_reviewer"))
        hunks = patch_doc.get("hunks", [])
        if not isinstance(hunks, list) or not hunks:
            raise c.UNTWError(c.EXIT_USAGE, "EMPTY_PATCH_HUNKS", "Patch file must contain non-empty hunks[].")

        heading_re = c.get_target_heading_regex(profile)
        buf = bytearray(raw_bytes)
        new_prov: list[dict[str, Any]] = []
        receipt_edits: list[dict[str, Any]] = []

        for idx, h in enumerate(hunks):
            ch = int(h["chapter_id"])
            before = str(h["expected_before"])
            after = str(h["after"])
            if ch in posted_chapters and not args.ceo_override_posted:
                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_CHAPTER_PROTECTED", f"Chapter {ch} is POSTED; --ceo-override-posted required.")
            spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(bytes(buf), heading_re)}
            if ch not in spans:
                raise c.UNTWError(c.EXIT_IO, "CHAPTER_NOT_FOUND", f"Chapter {ch} not found in Reader_CURRENT.txt.")

            # NEGATIVE_KEEP guard
            for nk in nk_items:
                if (nk["chapter_id"] is None or int(nk["chapter_id"]) == ch) and nk["source_exact"] in before and nk["source_exact"] not in after:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "NEGATIVE_KEEP_VIOLATION",
                        f"Hunk {idx} alters NEGATIVE_KEEP protected span {nk['source_exact']!r} ({nk['keep_id']}).",
                    )

            # ceo_lock guard
            for locked_t in ceo_locked_targets:
                if locked_t in before and locked_t not in after and not args.ceo_override_posted:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "CEO_LOCK_VIOLATION",
                        f"Hunk {idx} alters ceo_lock target {locked_t!r}.",
                    )

            span = spans[ch]
            ch_raw_str = bytes(buf[span.start_byte:span.end_byte]).decode("utf-8", errors="strict")
            ch_eol = "\r\n" if "\r\n" in ch_raw_str else "\n"
            before_applied = before
            match_pos = ch_raw_str.find(before_applied)
            if match_pos < 0 and ("\n" in before or "\r" in before):
                before_eol = before.replace("\r\n", "\n").replace("\n", ch_eol)
                match_pos = ch_raw_str.find(before_eol)
                if match_pos >= 0:
                    before_applied = before_eol
            if match_pos < 0:
                raise c.UNTWError(c.EXIT_CONFLICT, "EXPECTED_BEFORE_NOT_FOUND", f"Hunk {idx} expected_before not found in chapter {ch}.")
            after_applied = after.replace("\r\n", "\n").replace("\n", ch_eol) if ("\n" in after or "\r" in after) else after

            # Extract exact line(s) overlapped by the hunk in this chapter (catches even 1-char edits!)
            line_start = ch_raw_str.rfind("\n", 0, match_pos)
            line_start = 0 if line_start < 0 else line_start + 1
            line_end = ch_raw_str.find("\n", match_pos + len(before_applied))
            line_end = len(ch_raw_str) if line_end < 0 else line_end
            touched_lines = [ln.rstrip("\r") for ln in ch_raw_str[line_start:line_end].splitlines()]

            # E_reverts_fix provenance regression guard (full-span, sub-span of ANY length, and deleted-line tombstones)
            if not args.override_protected_provenance and before_applied != after_applied:
                for p in prov_items:
                    if int(p.get("chapter_id", -1)) == ch and p.get("actor") in PROTECTED_ACTORS:
                        if p.get("action") == "delete":
                            del_before = str(p.get("before", "")).strip()
                            if del_before and del_before not in before_applied and del_before in after_applied:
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
            entry = {
                "chapter_id": ch,
                "actor": actor,
                "match_pos": match_pos,
                "before": before_applied,
                "after": after_applied,
                "reason": str(h.get("reason", "")),
                "timestamp": c.utc_now_iso(),
            }
            new_prov.append(entry)
            receipt_edits.append(entry)

        new_bytes = bytes(buf)
        new_sha = c.sha256_bytes(new_bytes)
        delta_id = f"rdr_{uuid.uuid4().hex[:10]}"
        bstate["reader_current_sha"] = new_sha
        bstate["updated_at"] = c.utc_now_iso()

        all_prov = prov_items + new_prov
        delta_rec = {
            "schema_version": 1,
            "delta_id": delta_id,
            "kind": "reader_patch",
            "batch_id": args.batch,
            "before_sha": live_sha,
            "after_sha": new_sha,
            "hunks": receipt_edits,
            "timestamp": bstate["updated_at"],
        }

        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (rdr_path, new_bytes),
                (bd / "history" / "Reader_LAST_COMMITTED.txt", new_bytes),
                (bd / "history" / "provenance.jsonl", _format_jsonl_bytes(all_prov)),
                (bd / "history" / f"delta_{delta_id}.json", (json.dumps(delta_rec, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="apply_reader",
        )
    return {"status": "OK", "delta_id": delta_id, "before_sha": live_sha, "after_sha": new_sha, "edits": receipt_edits}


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
        base_path = Path(args.baseline).resolve() if args.baseline else (bd / "history" / "Reader_LAST_COMMITTED.txt")
        if not base_path.is_file():
            base_path = bd / "RAW0.txt"
        base_bytes = c.read_bytes_strict(base_path)

        if live_bytes == base_bytes and bstate.get("reader_current_sha") == live_sha:
            return {"status": "NOOP", "reader_current_sha": live_sha, "changed_chapters": []}

        base_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(base_bytes, c.get_target_heading_regex(profile))}
        live_spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(live_bytes, c.get_target_heading_regex(profile))}

        if set(base_spans.keys()) != set(live_spans.keys()):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "HEADING_STRUCTURE_CHANGED",
                f"Manual edit altered chapter headings: baseline {sorted(base_spans)} vs live {sorted(live_spans)}.",
            )

        posted_shas = {
            int(r["canonical_chapter"]): r["chapter_byte_sha256"]
            for r in cmap
            if r["edition_id"] == bstate["edition_id"] and r["posted"].lower() == "true"
        }

        prov_items = _load_provenance(bd)
        changed_chs: list[int] = []
        now = c.utc_now_iso()
        for ch in sorted(live_spans):
            if ch in posted_shas and live_spans[ch].byte_sha256 != posted_shas[ch]:
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "POSTED_CHAPTER_MODIFIED",
                    f"Manual edit modified POSTED chapter {ch}; refusing to sync without override.",
                )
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

        if changed_chs:
            for ch in changed_chs:
                if str(ch) in bstate.get("chapters", {}):
                    bstate["chapters"][str(ch)]["state"] = "stale"
                    bstate["chapters"][str(ch)]["input_sha256"] = live_sha
            bstate["lifecycle_flags"]["release_ready"] = False
            bstate["lifecycle_flags"]["semantic_verified"] = False

        bstate["reader_current_sha"] = live_sha
        bstate["updated_at"] = now
        # Note: intentionally does NOT modify NEGATIVE_KEEP.jsonl
        c.run_wal_transaction(
            nd,
            bd / "history",
            [
                (bd / "history" / "Reader_LAST_COMMITTED.txt", live_bytes),
                (bd / "history" / "provenance.jsonl", _format_jsonl_bytes(prov_items)),
                (bd / "BATCH_STATE.json", (json.dumps(bstate, ensure_ascii=False, indent=2) + "\n").encode("utf-8")),
            ],
            op_name="sync_manual_edit",
        )
    return {
        "status": "OK",
        "reader_current_sha": live_sha,
        "changed_chapters": changed_chs,
        "provenance_actor": "user_manual_edit",
        "negative_keep_untouched": True,
    }


# ---------------------------------------------------------------------------
# Subcommand: commit-deltas (7 Tier-2 Files + P0-3 W4/W6 Boundary + Self-Pruning)
# ---------------------------------------------------------------------------

def cmd_commit_deltas(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    if args.no_promotion:
        return {"status": "NOOP", "no_promotion": True, "mutated_files": []}

    deltas_path = Path(args.deltas).resolve()
    raw_lines = [ln for ln in c.read_utf8_strict(deltas_path).splitlines() if ln.strip()]
    if not raw_lines:
        return {"status": "NOOP", "mutated_files": []}
    proposals = [vs.strict_json_loads(ln) for ln in raw_lines]

    with c.novel_commit_lock(nd, op="commit_deltas"):
        ab = c.load_active_batches(nd)
        active = [b["batch_id"] for b in ab["active_batches"] if b["status"] == "in_progress"]
        stage_allowed_files = {
            "w1": {"CHAPTER_MAP.csv", "NOVEL_PROFILE.json"},
            "w2": {"MASTER_GLOSSARY.json", "NEGATIVE_KEEP.jsonl", "CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md", "NOVEL_PROFILE.json"},
            "w4": set(c.TIER2_FILES),
            "w6": set(c.TIER2_FILES),
        }
        if args.stage_context == "w6":
            if active:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "W6_REQUIRES_BATCH_CLOSED",
                    f"W6 global promotion requires batch.py close first; active batches: {active}",
                )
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

        live_ver = c.get_live_authority_version(nd)
        archived_issue_ids = _load_archived_issue_ids(nd)
        now = c.utc_now_iso()
        delta_id = f"t2_{uuid.uuid4().hex[:10]}"

        # Load all 7 Tier-2 files inside lock
        mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
        mg_prev_updated_at = mg.get("updated_at")
        nk = _load_negative_keep(nd)
        issues = c.load_issues_csv(nd)
        cmap = c.load_chapter_map(nd)
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        style_md = c.read_utf8_strict(nd / "CANON_STYLE.md")
        domain_md = c.read_utf8_strict(nd / "DOMAIN_ERRORS_AND_LORE.md")

        file_before_snapshots: dict[str, str] = {}
        touched_files: set[str] = set()
        change_log: list[dict[str, Any]] = []
        inverse_ops: list[dict[str, Any]] = []

        for p in proposals:
            tfile = str(p.get("target_file", ""))
            op = str(p.get("op", "upsert"))
            prune_action = str(p.get("prune_action", "")).upper()

            if tfile not in c.TIER2_FILES:
                raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_TIER2_FILE", f"Invalid Tier-2 file: {tfile!r}")
            if tfile not in stage_allowed_files[args.stage_context]:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "STAGE_TIER2_WRITE_FORBIDDEN",
                    f"Stage {args.stage_context!r} is not permitted to mutate {tfile!r}.",
                )

            if tfile not in file_before_snapshots:
                file_before_snapshots[tfile] = c.read_utf8_strict(nd / tfile)

            if tfile == "MASTER_GLOSSARY.json":
                term = p.get("term", {})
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
                    if old_t.get("target_lock") == "ceo_lock" and not args.ceo_override_posted:
                        raise c.UNTWError(c.EXIT_CONFLICT, "CEO_LOCK_PRUNE_FORBIDDEN", f"Cannot retire ceo_lock term {key_src!r}.")
                    inverse_ops.append({"target_file": tfile, "op": "restore_term", "term": copy.deepcopy(old_t)})
                    if prune_action == "RETIRE":
                        old_t["decision_status"] = "deprecated"
                        old_t["version"] = int(old_t["version"]) + 1
                    else:
                        mg["terms"].pop(existing_idx)
                    touched_files.add(tfile)
                    change_log.append({"target_file": tfile, "source": key_src, "action": prune_action or op})
                else:
                    # Upsert / MERGE / REPLACE
                    term_norm = vs.apply_legacy_defaults("MASTER_GLOSSARY", {"terms": [term]})["terms"][0]
                    if existing_idx is not None:
                        old_t = mg["terms"][existing_idx]
                        if old_t.get("target_lock") == "ceo_lock" and old_t["target"] != term_norm["target"] and not args.ceo_override_posted:
                            raise c.UNTWError(c.EXIT_CONFLICT, "CEO_LOCK_VIOLATION", f"Cannot overwrite ceo_lock term {key_src!r}.")
                        inverse_ops.append({"target_file": tfile, "op": "restore_term", "term": copy.deepcopy(old_t)})
                        mg["terms"][existing_idx] = term_norm
                    else:
                        # Global alias collision check
                        new_aliases = {term_norm["source"].lower()} | {v.lower() for v in term_norm.get("source_variants", [])}
                        for ot in mg["terms"]:
                            if ot.get("decision_status") == "deprecated":
                                continue
                            ot_aliases = {ot["source"].lower()} | {v.lower() for v in ot.get("source_variants", [])}
                            if new_aliases.intersection(ot_aliases) and ot["target"] != term_norm["target"]:
                                raise c.UNTWError(c.EXIT_CONFLICT, "ALIAS_COLLISION", f"Alias collision on {new_aliases.intersection(ot_aliases)}")
                        inverse_ops.append({"target_file": tfile, "op": "remove_term", "source": key_src, "scope": key_scope})
                        mg["terms"].append(term_norm)
                    touched_files.add(tfile)
                    change_log.append({"target_file": tfile, "source": key_src, "action": prune_action or op})
                mg["updated_at"] = now

            elif tfile == "NEGATIVE_KEEP.jsonl":
                if prune_action == "RETIRE" or op == "delete":
                    raise c.UNTWError(c.EXIT_CONFLICT, "NEGATIVE_KEEP_LOCKED", "Controlled Self-Pruning forbids retiring NEGATIVE_KEEP guards.")
                item = p["entry"]
                errs = vs.validate_document("NEGATIVE_KEEP", item)
                if errs:
                    raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0])
                kidx = next((i for i, x in enumerate(nk) if x["chapter_id"] == item["chapter_id"] and x["source_exact"] == item["source_exact"]), None)
                if kidx is not None:
                    inverse_ops.append({"target_file": tfile, "op": "restore_nk", "entry": copy.deepcopy(nk[kidx])})
                    nk[kidx] = item
                else:
                    inverse_ops.append({"target_file": tfile, "op": "remove_nk", "keep_id": item["keep_id"]})
                    nk.append(item)
                touched_files.add(tfile)
                change_log.append({"target_file": tfile, "keep_id": item["keep_id"]})

            elif tfile == "ISSUES_AND_LESSONS.csv":
                row = p["row"]
                iid = str(row["issue_id"]).strip()
                if iid in archived_issue_ids:
                    raise c.UNTWError(c.EXIT_CONFLICT, "DUPLICATE_ARCHIVED_ISSUE_ID", f"issue_id {iid!r} already exists in ISSUES_AND_LESSONS_ARCHIVE.csv.")
                iidx = next((i for i, r in enumerate(issues) if r["issue_id"] == iid), None)
                if op == "delete":
                    if iidx is not None:
                        inverse_ops.append({"target_file": tfile, "op": "restore_issue", "row": copy.deepcopy(issues[iidx])})
                        issues.pop(iidx)
                        touched_files.add(tfile)
                        change_log.append({"target_file": tfile, "issue_id": iid, "action": "delete"})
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
                cidx = next((i for i, r in enumerate(cmap) if r["edition_id"] == ed and int(r["canonical_chapter"]) == ch), None)
                if cidx is not None:
                    old_r = cmap[cidx]
                    if old_r["posted"].lower() == "true" and not args.ceo_override_posted:
                        for col in ("posted", "posted_reader_relpath", "chapter_byte_sha256"):
                            if row.get(col, "") != old_r.get(col, ""):
                                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_ROW_IMMUTABLE", f"Cannot mutate POSTED row ({ed}, {ch}) col {col!r}.")
                    inverse_ops.append({"target_file": tfile, "op": "restore_cmap", "row": copy.deepcopy(old_r)})
                    cmap[cidx] = row
                else:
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
                change_log.append({"target_file": tfile, "action": "update_md"})

            elif tfile == "NOVEL_PROFILE.json":
                if p.get("base_sha256") and c.sha256_file(nd / tfile) != p["base_sha256"]:
                    raise c.UNTWError(c.EXIT_CONFLICT, "BASE_SHA_MISMATCH", "base_sha256 mismatch for NOVEL_PROFILE.json")
                updates = p.get("updates", {})
                old_vals = {k: copy.deepcopy(profile.get(k)) for k in updates}
                profile.update(updates)
                errs = vs.validate_document("NOVEL_PROFILE", profile)
                if errs:
                    raise c.UNTWError(c.EXIT_USAGE, "SCHEMA_ERROR", errs[0])
                inverse_ops.append({"target_file": tfile, "op": "restore_profile_keys", "old_vals": old_vals})
                touched_files.add(tfile)
                change_log.append({"target_file": tfile, "keys": sorted(updates)})

        if not touched_files:
            return {"status": "NOOP", "authority_version": live_ver, "mutated_files": []}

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
        delta_rec = {
            "schema_version": 1,
            "delta_id": delta_id,
            "kind": "tier2_commit",
            "authority_version": new_ver,
            "stage_context": args.stage_context,
            "changes": change_log,
            "inverse_ops": inverse_ops,
            "file_before_snapshots": file_before_snapshots,
            "file_after_sha256": file_after_sha256,
            "mg_prev_updated_at": mg_prev_updated_at,
            "timestamp": now,
        }
        writes.append((nd / "history" / "authority_version.json", (json.dumps({"authority_version": new_ver, "updated_at": now}, indent=2) + "\n").encode("utf-8")))
        writes.append((nd / "history" / f"delta_{delta_id}.json", (json.dumps(delta_rec, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))

        c.run_wal_transaction(nd, nd / "history", writes, op_name="commit_deltas")
    return {"status": "OK", "delta_id": delta_id, "authority_version": new_ver, "mutated_files": sorted(touched_files)}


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
                    buf = bytearray(live_rdr_bytes)
                    for h in reversed(rec.get("hunks", [])):
                        ch = int(h["chapter_id"])
                        if ch in posted_chs and not args.ceo_override_posted:
                            raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_CHAPTER_PROTECTED", f"Cannot roll back POSTED chapter {ch}.")
                        spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(bytes(buf), heading_re)}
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
                    mg["terms"] = [t for t in mg["terms"] if not (t["source"] == inv["source"] and t["scope"] == inv["scope"])]
                elif op == "restore_term":
                    term = inv["term"]
                    mg["terms"] = [t for t in mg["terms"] if not (t["source"] == term["source"] and t["scope"] == term["scope"])]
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

        live_ver = c.get_live_authority_version(nd) + 1
        now = c.utc_now_iso()
        writes: list[tuple[Path, bytes]] = []
        if "MASTER_GLOSSARY.json" in touched:
            mg["updated_at"] = rec.get("mg_prev_updated_at") or now
            writes.append((nd / "MASTER_GLOSSARY.json", (json.dumps(mg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        if "NEGATIVE_KEEP.jsonl" in touched:
            writes.append((nd / "NEGATIVE_KEEP.jsonl", _format_jsonl_bytes(nk)))
        if "ISSUES_AND_LESSONS.csv" in touched:
            writes.append((nd / "ISSUES_AND_LESSONS.csv", c.format_csv_bytes(vs.ISSUES_CSV_HEADER, issues)))
        if "CHAPTER_MAP.csv" in touched:
            writes.append((nd / "CHAPTER_MAP.csv", c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap)))
        if "NOVEL_PROFILE.json" in touched:
            writes.append((nd / "NOVEL_PROFILE.json", (json.dumps(profile, ensure_ascii=False, indent=2) + "\n").encode("utf-8")))
        restored_md: set[str] = set()
        for inv in rec.get("inverse_ops", []):
            tf = inv["target_file"]
            if tf in {"CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md"} and inv["op"] == "restore_full" and tf not in restored_md:
                restored_md.add(tf)
                writes.append((nd / tf, str(inv["full_text"]).encode("utf-8")))
        rb_delta_id = f"rb_{uuid.uuid4().hex[:10]}"
        rb_changes: list[dict[str, Any]] = []
        cmap_rb_chs: set[int] = set()
        for inv in rec.get("inverse_ops", []):
            if inv.get("target_file") == "CHAPTER_MAP.csv":
                row_ch = (inv.get("row") or {}).get("canonical_chapter", inv.get("canonical_chapter"))
                if row_ch is not None:
                    cmap_rb_chs.add(int(row_ch))
        for tf in sorted(touched):
            if tf == "CHAPTER_MAP.csv" and cmap_rb_chs:
                for ch_num in sorted(cmap_rb_chs):
                    rb_changes.append({"target_file": tf, "canonical_chapter": ch_num, "action": "rollback"})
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

        if args.apply and writes:
            c.run_wal_transaction(nd, nd / "history", writes, op_name="compact_history")

        pruned_staging: list[str] = []
        pruned_exports: list[str] = []
        cmap_rows = c.load_chapter_map(nd)
        posted_refs = {r.get("posted_reader_relpath", "").replace("\\", "/") for r in cmap_rows if r["posted"].lower() == "true" and r.get("posted_reader_relpath")}

        if batches_dir.is_dir():
            for bd in sorted(batches_dir.iterdir()):
                if not bd.is_dir() or bd.name in active_ids or c.is_reparse_or_symlink(bd):
                    continue
                if args.prune_closed_staging and (bd / "staging").is_dir():
                    st_dir = bd / "staging"
                    c.assert_no_junction_escape(st_dir, nd)
                    keep_names = {"QA_LEDGER.jsonl", "WORKFLOW_FEEDBACK_QUEUE.jsonl", "egress_consent.json"}
                    for item in sorted(st_dir.iterdir()):
                        if item.name in keep_names:
                            continue
                        if c.is_reparse_or_symlink(item):
                            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Symlink/junction forbidden in staging: {item}")
                        rel_item = item.relative_to(nd).as_posix()
                        pruned_staging.append(rel_item)
                        if args.apply:
                            c.assert_no_junction_escape(item, nd)
                            if item.is_dir():
                                shutil.rmtree(item)
                            else:
                                item.unlink()
                if args.prune_old_exports and (bd / "exports").is_dir():
                    exp_root = bd / "exports"
                    c.assert_no_junction_escape(exp_root, nd)
                    frozen_names: set[str] = set()
                    freg = exp_root / ".frozen_exports.json"
                    if freg.is_file():
                        with contextlib.suppress(Exception):
                            frozen_names = set(vs.strict_json_loads(c.read_utf8_strict(freg)).get("frozen_dirs", []))
                    exp_dirs = sorted(
                        [d for d in exp_root.iterdir() if d.is_dir() and not c.is_reparse_or_symlink(d)],
                        key=lambda p: (p.stat().st_mtime, p.name),
                    )
                    # Always preserve newest export, all frozen exports, and any export referenced by POSTED CHAPTER_MAP rows
                    for d in exp_dirs[:-1]:
                        if d.name in frozen_names or (d / ".frozen_export.json").is_file():
                            continue
                        d_rel = d.relative_to(nd).as_posix()
                        if any(ref == d_rel or ref.startswith(d_rel + "/") for ref in posted_refs):
                            continue
                        pruned_exports.append(d_rel)
                        if args.apply:
                            c.assert_no_junction_escape(d, nd)
                            shutil.rmtree(d)

        return {
            "status": "OK",
            "mode": "apply" if args.apply else "dry_run",
            "compacted_deltas": compacted_deltas,
            "issues_rolled_over": issues_rolled_over,
            "feedback_items_rolled_over": feedback_rolled_over,
            "pruned_closed_staging": pruned_staging,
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
    p_ar.add_argument("--ceo-override-posted", action="store_true")
    p_ar.add_argument("--override-protected-provenance", action="store_true")

    p_sm = sub.add_parser("sync-manual-edit")
    p_sm.add_argument("--novel", required=True)
    p_sm.add_argument("--batch", required=True)
    p_sm.add_argument("--baseline", default=None)

    p_cd = sub.add_parser("commit-deltas")
    p_cd.add_argument("--novel", required=True)
    p_cd.add_argument("--batch", default=None)
    p_cd.add_argument("--deltas", required=True)
    p_cd.add_argument("--stage-context", default="w4", choices=["w1", "w2", "w4", "w6"])
    p_cd.add_argument("--gate1-approved", action="store_true")
    p_cd.add_argument("--no-promotion", action="store_true")
    p_cd.add_argument("--ceo-override-posted", action="store_true")

    p_rb = sub.add_parser("rollback")
    p_rb.add_argument("--novel", required=True)
    p_rb.add_argument("--batch", default=None)
    p_rb.add_argument("--delta-id", required=True)
    p_rb.add_argument("--ceo-override-posted", action="store_true")

    p_ch = sub.add_parser("compact-history")
    p_ch.add_argument("--novel", required=True)
    p_ch.add_argument("--keep-recent", type=int, default=20)
    p_ch.add_argument("--prune-closed-staging", action="store_true")
    p_ch.add_argument("--prune-old-exports", action="store_true")
    p_ch.add_argument("--apply", action="store_true")

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    with c.helper_lease(workspace, op=f"patch:{args.subcmd}"):
        if args.subcmd == "apply-reader":
            res = cmd_apply_reader(args, workspace)
        elif args.subcmd == "sync-manual-edit":
            res = cmd_sync_manual_edit(args, workspace)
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

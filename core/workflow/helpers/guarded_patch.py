"""Project edits with exact text checks and transactional writes."""
from __future__ import annotations
import argparse
import copy
import difflib
import json
from bisect import bisect_right
import unicodedata
import re
import sys
import os
import contextlib
from pathlib import Path
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from pathlib import Path
from typing import Any

from core.workflow.helpers import _common as cm
from core.workflow.tests import validate_schemas as vs
from core.workflow.helpers.review import changes, export_warnings, patch_signals, sample_hits
from core.workflow.helpers.terms import DIMENSIONS, has_workflow_note, has_audit_log_remark, has_unresolved_remark, w2_open_note, next_id, set_use, live_glossary, sync_name, validate_master, sparse, overlap, load_cast

def _split_lines_keep_eol(text: str) -> list[tuple[str, str]]:
    """Split text into [(content_without_eol, eol)] strictly on ASCII CR/LF (matching bytes.splitlines)."""
    result: list[tuple[str, str]] = []
    for raw_b in text.encode("utf-8").splitlines(keepends=True):
        raw = raw_b.decode("utf-8")
        if raw.endswith("\r\n"):
            result.append((raw[:-2], "\r\n"))
        elif raw.endswith("\n"):
            result.append((raw[:-1], "\n"))
        elif raw.endswith("\r"):
            result.append((raw[:-1], "\r"))
        else:
            result.append((raw, ""))
    return result


def _find_owner_chapter(line_num_1based: int, slices: list[cm.ChapterSlice]) -> int | None:
    for sl in slices:
        if sl.start_line <= line_num_1based <= sl.end_line:
            return sl.chapter_num
    return None


def check(ok, code, detail):
    if not ok:
        raise cm.UNTWError(cm.EXIT_CONFLICT, code, detail)


def _check_adjacent(after, changed):
    """Compare affected lines in their final chapters, ignoring headings and blanks."""
    positions = sorted(changed)
    for chapter in after.values():
        first = chapter.start_line
        pos = bisect_right(positions, first)
        if pos == len(positions) or positions[pos] > chapter.end_line:
            continue
        lines = [(first+i, " ".join(unicodedata.normalize("NFC", line).split()))
                 for i, (line, _) in enumerate(_split_lines_keep_eol(chapter.raw_bytes.decode())) if i and line.strip()]
        for i, (pos, new) in enumerate(lines):
            if pos not in changed:
                continue
            before = changed[pos]
            old = " ".join(unicodedata.normalize("NFC", before).split())
            if old == new:
                continue
            for other, near in lines[max(0, i-2):i+3]:
                if pos == other or len("".join(near.split())) < 12:
                    continue
                match = difflib.SequenceMatcher(None, new, near, autojunk=False)
                if match.real_quick_ratio() < .95 or match.quick_ratio() < .95 or match.ratio() < .95:
                    continue
                if difflib.SequenceMatcher(None, old, near, autojunk=False).ratio() < .50:
                    check(False, "ADJACENT_DUPLICATE",
                          f"C{chapter.chapter_num} L{pos}: {before!r} -> {new!r} matches L{other}: {near!r}. "
                          "Compare source. For intended repetition confirm_adjacent_duplicate: true on that single edit.")


def edited_bytes(original, parts, patch, changed=None):
    lines = _split_lines_keep_eol(original.decode())
    body = [s for s, _ in lines]
    nonempty = [i for i,s in enumerate(body) if s.strip()]
    mode = patch.get("coord_mode")
    edits = patch.get("edits", [patch])
    check(isinstance(edits,list) and edits, "INVALID_PATCH_FILE", "Expected edits")
    replacements = []
    for item in edits:
        before = item.get("expected_before")
        delete = item.get("delete_line") is True
        after = "" if delete else item.get("replacement")
        check(isinstance(before,str) and isinstance(after,str) and "\r" not in before+after,
              "INVALID_EDIT_ITEM", "Specify LF-separated expected_before and replacement")
        target = item.get("chapter_id")
        coord = mode or ("absolute_line" if "line" in item else "anchor_quote")
        if coord == "anchor_quote":
            anchor = item.get("anchor") or before.partition("\n")[0]
            check(anchor, "EMPTY_ANCHOR", "Specify a line")
            positions = [i for i,s in enumerate(body) if anchor in s and before in "\n".join(body[i:i+1+before.count("\n")]) and
                         (item.get("previous") is None or i and body[i-1]==item["previous"]) and
                         (item.get("next") is None or body[i+before.count("\n")+1:i+before.count("\n")+2]==[item["next"]]) and
                         (target is None or _find_owner_chapter(i+1, parts.values()) == target)]
            check(len(positions) == 1, "AMBIGUOUS_OR_MISSING_ANCHOR", anchor)
            start = positions[0]
        elif coord == "nonempty_index":
            pos = item.get("nonempty_index")
            check(type(pos) is int and 1 <= pos <= len(nonempty), "NONEMPTY_INDEX_OUT_OF_RANGE", str(pos))
            start = nonempty[pos-1]
        else:
            pos = item.get("line")
            check(coord == "absolute_line" and type(pos) is int and 1 <= pos <= len(lines),
                  "LINE_OUT_OF_RANGE", str(pos))
            start = pos-1
        end = start + before.count("\n")+1
        owner = _find_owner_chapter(start+1, parts.values())
        check(owner in parts and target in (None, owner) and end <= parts[owner].end_line,
              "CHAPTER_ID_MISMATCH", f"L{start+1}")
        old = "\n".join(body[start:end])
        if old != before:
            check(not delete and before and old.count(before)==1, "EXPECTED_BEFORE_MISMATCH", f"L{start+1}")
            after = old.replace(before, after, 1)
        if item.get("previous") is not None:
            check(start and body[start-1]==item["previous"], "CONTEXT_CHANGED", f"L{start}")
        if item.get("next") is not None:
            check(end<len(body) and body[end]==item["next"], "CONTEXT_CHANGED", f"L{end+1}")
        eol = lines[start][1] or (lines[start-1][1] if start else "") or "\n"
        if delete and start and end < len(body) and not body[start-1].strip() and not body[end].strip():
            end += 1
        new = "" if delete else after.replace("\n",eol)+lines[end-1][1]
        confirmed = item.get("confirm_adjacent_duplicate", False)
        check(type(confirmed) is bool and not (confirmed and (delete or start+1 != end or "\n" in after)),
              "INVALID_EDIT_ITEM", "Confirm only a single replacement line")
        replacements.append((start,end,new,confirmed))
    if changed is not None:
        shift = 0
        for start, end, new, confirmed in sorted(replacements):
            replacement = [text for text, _ in _split_lines_keep_eol(new)]
            if not confirmed and len(replacement) == end-start:
                for offset, line in enumerate(replacement):
                    if line != body[start+offset]:
                        changed[start+offset+shift+1] = body[start+offset]
            shift += len(replacement) - (end-start)
    output = [s+e for s,e in lines]
    limit = len(lines)
    for start,end,new,_ in sorted(replacements,reverse=True):
        check(end<=limit, "DUPLICATE_TARGET_LINE", f"L{start+1}")
        output[start:end] = [new]
        limit = start
    return "".join(output).encode()


def _bulk_line(line, patterns, locus=""):
    """Match the original line once. At the same start prefer the whole phrase."""
    hits = [(m.start(), -m.end(), i, m) for i, (rx, _, _) in enumerate(patterns)
            for m in rx.finditer(line)]
    out, pos, previous = [], 0, None
    for start, neg_end, i, match in sorted(hits, key=lambda hit: hit[:3]):
        end = -neg_end
        if start < pos and end <= pos and (start, end) != previous:
            continue  # A shorter component of a selected whole phrase.
        _, replacement, expand = patterns[i]
        value = match.expand(replacement) if expand else replacement
        if (start, end) == previous and value == out[-1]:
            continue
        if start < pos or (start, end) == previous:
            check(False, "OVERLAPPING_EDITS",
                  f"{locus} {line[previous[0]:end]!r}: conflicting edits. Use one exact phrase or edit this occurrence separately.")
        out.extend((line[pos:start], value))
        previous, pos = (start, end), end
    return "".join(out) + line[pos:]


def _load_bulk_replace_rules(workspace: Path, novel_id: str, args: argparse.Namespace) -> list[dict[str, Any]]:
    """Parse replacement rules from --find/--replace or --rules-file."""
    rules: list[dict[str, Any]] = []
    rules_file = getattr(args, "rules_file", None)
    if rules_file:
        rpath = cm.check_input_path(rules_file, workspace, novel_id=novel_id)
        doc = cm.read_json_file(rpath)
        raw_list = doc.get("replacements") if isinstance(doc, dict) else doc
        if not isinstance(raw_list, list) or not raw_list:
            raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "rules-file must be a non-empty list or {\"replacements\": [...]}")
        for idx, item in enumerate(raw_list, 1):
            if not isinstance(item, dict) or not isinstance(item.get("find"), str) or not item["find"]:
                raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", f"Rule #{idx} requires non-empty string 'find'")
            if not isinstance(item.get("replace"), str):
                raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", f"Rule #{idx} requires string 'replace'")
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
        if not args.find:
            raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "--find cannot be empty")
        if getattr(args, "replace", None) is None:
            raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "--find requires --replace")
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
        raise cm.UNTWError(cm.EXIT_USAGE, "INVALID_BULK_REPLACE_RULES", "Supply --find/--replace or --rules-file")
    return rules


def read_input(args, workspace, nd):
    if args.stdin:
        check(not args.patch_file, "ONE_INPUT", "Use --stdin or --patch-file")
        return vs.strict_json_loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    if args.patch_file:
        path = cm.check_input_path(args.patch_file,workspace,novel_id=args.novel,allow_external=bool(getattr(args,"reader",None)))
        if path.suffix.lower()==".jsonl":
            return [vs.strict_json_loads(line) for line in cm.read_utf8_strict(path).splitlines() if line.strip()]
        return cm.read_json_file(path)
    return None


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
    out.setdefault("gender", "unknown")
    out.setdefault("scope", "global")
    out.setdefault("decision_status", "approved")
    out.setdefault("first_use", None)
    out.setdefault("witness", "")
    out.setdefault("source_context_short", "")
    out.setdefault("negative_guards", [])
    out.setdefault("deprecated_targets", [])
    out["provenance"] = str(out.get("provenance") or "").strip() or "manual_patch"
    out.setdefault("remark", "")
    return out


def _find_related_compound_review_candidates(
    mg_terms: list[dict[str, Any]],
    changed_sources: set[str],
    *,
    cap: int | None = None,
) -> list[dict[str, Any]]:
    """Advisory-only check: surface active compound terms containing an updated root source whose target differs."""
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
            o_aliases = [o_src] + [
                str(v).strip() for v in (other.get("source_variants") or []) if isinstance(v, str) and v.strip()
            ]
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
                    "note": "Review whether this compound should align with the updated root term or stay a valid contextual/distinct-entity exception (never auto-edited).",
                }
            )
            if cap is not None and len(out) >= cap:
                return out
    return out


def _meanings(term):
    return {(str(s.get("usage_type","")).strip(),str(s["meaning"]).strip())
            for s in term.get("senses") or [] if isinstance(s,dict) and s.get("meaning")}


_PROPOSAL_META_KEYS = frozenset({
    "dropped_variants", "branch", "research_status", "research_evidence", "source_form", "preview_title", "source_error",
    "qa_id", "pack", "proposal_pack", "proposal_file", "proposal_source", "proposal_row",
    "decision", "resolution", "merged_into", "merge_into", "discard_reason",
    "override_target", "override_reason", "old_target", "current_target",
})
_NON_WRITE_DECISIONS = frozenset({"discard", "drop", "reject", "merge", "merged", "skip", "keep"})
_NON_CHAR_CAT_PREFIXES = frozenset({
    "location", "place", "object", "item", "mechanic", "skill", "lore", "realm", "event",
    "organization", "faction", "ui", "media", "language", "artifact", "technique",
})
_CHARACTER_REL_CAT_PREFIXES = frozenset({"character", "person", "creature", "title", "role"})


def _norm_target_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    stripped = "".join(ch for ch in decomposed if not unicodedata.category(ch).startswith("M"))
    return " ".join(stripped.casefold().split())


def _is_near_duplicate_target(a: str, b: str) -> bool:
    if not a or not b or a == b:
        return False
    na, nb = _norm_target_key(a), _norm_target_key(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if min(len(na), len(nb)) >= 4:
        return difflib.SequenceMatcher(None, na, nb, autojunk=False).ratio() >= 0.85
    return False


def _load_proposals(workspace, nd, proposal_paths, *, for_qa=False, presentation=None):
    by_key = {}
    by_qa = {}
    pack_aliases = {}
    for raw_path in proposal_paths or []:
        path = cm.check_input_path(raw_path, workspace, novel_id=nd.name)
        if path.suffix.lower() == ".jsonl":
            rows = [vs.strict_json_loads(line) for line in cm.read_utf8_strict(path).splitlines() if line.strip()]
        else:
            loaded = cm.read_json_file(path)
            rows = loaded if isinstance(loaded, list) else [loaded]
        check(isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows),
              "INVALID_PROPOSAL", f"{path.name}: expected non-empty JSON/JSONL objects")
        for idx, prop in enumerate(rows, 1):
            inner = cm.normalize_proposal(prop, path.name)
            pack, qa_id = prop["pack"], prop["qa_id"]
            src = str(inner.get("source") or inner.get("term_source") or inner.get("term_cn")
                      or prop.get("source") or prop.get("term_source") or prop.get("term_cn") or "").strip()
            check(src, "INVALID_PROPOSAL", f"{pack} {qa_id}: missing source")
            key = (pack, qa_id)
            check(key not in by_key, "PROPOSAL_DUPLICATE_QA_ID", f"Duplicate proposal key {key}")
            entry = {
                "pack": pack,
                "file_name": path.name,
                "file_stem": path.stem,
                "row_index": idx,
                "qa_id": qa_id,
                "source": src,
                "canonical_id": str(inner.get("canonical_id") or prop.get("canonical_id") or "").strip() or None,
                "old_target": inner.get("old_target") or prop.get("old_target") or inner.get("current_target") or prop.get("current_target"),
                "target": inner.get("target") or inner.get("proposed_target") or inner.get("expected_target")
                          or prop.get("target") or prop.get("proposed_target") or prop.get("expected_target"),
                "op": str(prop.get("op") or inner.get("op") or "").strip().lower() or None,
                "source_variants": inner.get("source_variants", prop.get("source_variants")) or [],
                "meaning": inner.get("meaning") or prop.get("meaning"),
                "scope": {k: (inner.get(k) if k in inner else prop.get(k))
                          for k in (*DIMENSIONS, "from_chapter", "through_chapter")
                          if (inner.get(k) if k in inner else prop.get(k)) is not None},
            }
            for field in ("branch", "decision_status"):
                if field in prop or field in inner:
                    entry[field] = _prefer_inner(inner, prop, field)
            if _branch_conflict(prop):
                entry["branch_conflict"] = True
            if for_qa:
                for field in ("anchor_quote", "chapters"):
                    if field in inner or field in prop:
                        entry[field] = inner.get(field, prop.get(field))
            if presentation is not None:
                merged = {**prop, **inner}
                for field in ("branch", "decision_status"):
                    if field in entry:
                        merged[field] = entry[field]
                presentation[key] = merged
            by_key[key] = entry
            by_qa.setdefault(qa_id, []).append(key)
            for alias in (pack, path.name, path.stem):
                pack_aliases.setdefault(alias, set()).add(pack)
    return by_key, by_qa, pack_aliases


def _fmt_relation_side(who, by_cid, edge_id):
    parts = []
    name = str(who.get("name") or "").strip()
    if name:
        parts.append(f"name: {name}")
    for cid in who.get("ids", []):
        t = by_cid.get(cid)
        if t:
            entry = f"{cid} · {t['source']} → {t['target']} ({t.get('category', '')})"
            gender = str(t.get("gender") or "").strip()
            if gender and gender not in ("unknown", "not_applicable"):
                entry += f" · {gender}"
            rem = " ".join(str(t.get("remark") or "").split())
            if rem:
                entry += " · " + (rem[:79].rstrip() + "…" if len(rem) > 80 else rem)
            parts.append(entry)
        else:
            parts.append(cid)
    triggers = [str(x).strip() for x in who.get("triggers", []) if str(x).strip()]
    if triggers:
        parts.append("triggers: " + ", ".join(triggers))
    if not parts and edge_id.casefold().startswith(("narrator_", "narration_")):
        return "narrator"
    return "; ".join(parts) or "narrator"


def cmd_relation(workspace, args):
    from core.workflow.helpers.batch import _dump_one_record_per_line_json_bytes
    nd = cm.get_novel_dir(workspace,args.novel)
    payload = read_input(args,workspace,nd)
    rows = payload if isinstance(payload,list) else [payload]
    check(rows and all(isinstance(r,dict) and isinstance(r.get("id"),str) for r in rows)
          and len({r["id"] for r in rows})==len(rows),"INVALID_RELATION","Supply unique relation IDs")
    check(all(isinstance(r.get("from"),dict) and isinstance(r.get("to"),dict)
              and isinstance(r.get("from_ch"),int) and not isinstance(r.get("from_ch"),bool)
              for r in rows),"INVALID_RELATION","Each relation requires dict from/to and integer from_ch")
    def _valid_side(side):
        return (("ids" not in side or (isinstance(side["ids"], list) and all(isinstance(x, str) for x in side["ids"])))
                and ("triggers" not in side or (isinstance(side["triggers"], list) and all(isinstance(x, str) for x in side["triggers"]))))
    check(all(_valid_side(r["from"]) and _valid_side(r["to"]) for r in rows),
          "INVALID_RELATION","Relation ids and triggers must be string lists")
    filter_ids = set(getattr(args, "filter_ids", None) or [])
    with cm.novel_commit_lock(nd):
        path = cm.assert_no_junction_escape(nd/"CAST_RELATIONS.json",nd)
        master = cm.read_json_file(nd/"MASTER_GLOSSARY.json")
        check(master.get("schema_version")==2,"MIGRATE_FIRST",nd.name)
        sha = cm.sha256_file(path)
        doc = cm.read_json_file(path)
        errors = validate_master(workspace,nd,master,cast=doc)
        check(not errors,"INVALID_RELATION",str(errors[:3]))
        by_cid = {t["canonical_id"]: t for t in master["terms"]}
        by_id = {r["id"]:r for r in doc["relations"]}
        old = [by_id.get(row["id"]) for row in rows]
        added_ids, updated_ids, unchanged_ids = [], [], []
        rel_warnings, rel_views = [], []
        for before, row in zip(old, rows):
            if before is None:
                status = "add"
                added_ids.append(row["id"])
            elif before == row:
                status = "unchanged"
                unchanged_ids.append(row["id"])
            else:
                status = "update"
                updated_ids.append(row["id"])
                for side in ("from", "to"):
                    lost = set(before[side].get("ids", [])) - set(row[side].get("ids", []))
                    for cid in sorted(lost):
                        t = by_cid.get(cid)
                        label = f"{cid} · {t['source']} → {t['target']}" if t else cid
                        rel_warnings.append(f"{row['id']} ({side}): removed {label}")
                for field in ("self", "call", "condition", "note", "pin"):
                    if before.get(field) and not row.get(field):
                        rel_warnings.append(f"{row['id']}: dropped {field} (was {before[field]!r})")
            from_disp = _fmt_relation_side(row["from"], by_cid, row["id"])
            to_disp = _fmt_relation_side(row["to"], by_cid, row["id"])
            milestone = f"C{row['from_ch']}–{row.get('through_ch') or '∞'}"
            if row.get("edition_id"):
                milestone += f" ({row['edition_id']})"
            rel_views.append(dict(id=row["id"], status=status, from_display=from_disp, to_display=to_disp,
                                  direction=f"{from_disp} → {to_disp}", milestone=milestone))
            for side in ("from", "to"):
                for cid in row[side].get("ids", []):
                    t = by_cid.get(cid)
                    if not t:
                        continue
                    cat_raw = str(t.get("category") or "")
                    cat_prefix = cat_raw.strip().lower().removeprefix("entity.").split(".", 1)[0]
                    if cat_prefix and cat_prefix not in _CHARACTER_REL_CAT_PREFIXES:
                        rel_warnings.append(
                            f"{row['id']} ({side}): {cid} · {t['source']} → {t['target']} ({cat_raw}) "
                            "is non-character; verify scene (organizations/personified objects allowed)"
                        )
        noop = not added_ids and not updated_ids
        by_id.update((r["id"],r) for r in rows)
        doc["relations"] = list(by_id.values())
        errors = validate_master(workspace,nd,master,cast=doc)
        check(not errors,"INVALID_RELATION",str(errors[:3]))
        touched = set(added_ids + updated_ids)
        groups = {}
        for edge in doc["relations"]:
            pair = tuple(frozenset(edge[side].get(field, []))
                         for side in ("from", "to") for field in ("ids", "triggers"))
            key = (pair, edge.get("condition") or "", edge.get("edition_id") or "")
            prior = groups.setdefault(key, [])
            for other in prior:
                if edge["id"] not in touched and other["id"] not in touched:
                    continue
                end = min(x["through_ch"] or float("inf") for x in (edge, other))
                if end > max(edge["from_ch"], other["from_ch"]):
                    rel_warnings.append(f"cast_interval_overlap: {other['id']} / {edge['id']}")
            prior.append(edge)
        data = _dump_one_record_per_line_json_bytes(doc)
        if not args.check_only and not noop:
            cm.commit_files(nd,nd/"history",operation="relation",targets=[(path,data)],expected_before={path:sha})
            check(cm.read_bytes_strict(path)==data,"READBACK_FAILED",str(path))
        result = dict(written=(not args.check_only and not noop), noop=noop, warning_count=len(set(rel_warnings)), ids=[r["id"] for r in rows],
                      added_ids=added_ids, updated_ids=updated_ids, unchanged_ids=unchanged_ids,
                      warnings=list(dict.fromkeys(rel_warnings)),
                      before_sha=sha, after_sha=sha if noop else cm.sha256_bytes(data))
        if args.check_only:
            full_preview = [dict(id=row["id"], before=before, after=row)
                            for before, row in zip(old, rows)]
            if filter_ids:
                result["preview"] = [p for p in full_preview if p["id"] in filter_ids]
                result["relation_views"] = [v for v in rel_views if v["id"] in filter_ids]
            else:
                result["preview"] = full_preview
                result["relation_views"] = rel_views
        return result


def _ambiguous_owners(terms):
    """Report only incompatible pairs, allowing distinct senses and guarded homographs."""
    owners = {}
    for t in terms:
        if t.get("decision_status")=="deprecated":
            continue
        for name in dict.fromkeys([t["source"], *t.get("source_variants",[])]):
            group = owners.setdefault(name, [])
            for other in group:
                if name == t["source"] == other["source"]:
                    a, b = _meanings(t), _meanings(other)
                    if a and b and a.isdisjoint(b):
                        continue
                elif (name not in (t["source"], other["source"]) and t["source"]!=other["source"]
                      and t.get("decision_status")==other.get("decision_status")=="branch_c_watchlist"
                      and t.get("negative_guards") and other.get("negative_guards")
                      and t["negative_guards"]!=other["negative_guards"]):
                    continue
                yield name, other["canonical_id"], t["canonical_id"]
            group.append(t)


_STATUS = {"A": "approved", "B": "branch_b_watchlist", "C": "branch_c_watchlist"}


def _prefer_inner(inner, outer, key):
    val = inner.get(key)
    return outer.get(key) if val is None else val


def _branch_conflict(item):
    values = {str(obj[key]) if key == "decision_status" else _STATUS.get(str(obj[key]), str(obj[key]))
              for obj in (item, item.get("term", {})) for key in ("branch", "decision_status") if obj.get(key)}
    return len(values) > 1


def branch_issue(item, prop, before):
    """Only an explicit final status can supersede the proposal."""
    inner = item.get("term", item)
    status = _prefer_inner(inner, item, "decision_status")
    expected = prop.get("decision_status") or _STATUS.get(str(prop.get("branch")))
    declared = _STATUS.get(str(_prefer_inner(inner, item, "branch")))
    if _branch_conflict(item) or prop.get("branch_conflict"):
        return "contradictory branch / decision_status"
    if not status and (declared or expected) in _STATUS.values():
        if (before or {}).get("decision_status", "approved") != (declared or expected):
            return f"set decision_status explicitly (proposed {declared or expected})"
    return None


def source_collisions(existing, incoming):
    """Suggest pairs only. Keep case, punctuation with meaning and original spellings."""
    import unicodedata
    groups, seen = {}, set()
    for check_row, records in ((False, existing), (True, incoming)):
        for term in records:
            if term.get("decision_status") == "deprecated":
                continue
            for name in [term.get("source"), *(term.get("source_variants") or [])]:
                if not isinstance(name, str) or not name:
                    continue
                key = re.sub(r"(?<=[^\W\d_])[・·＝= ‐‑-]+(?=[^\W\d_])", "", unicodedata.normalize("NFC", name))
                bucket = groups.setdefault(key, {})
                if check_row:
                    for other, entries in bucket.items():
                        pair = tuple(sorted((name, other)))
                        if name == other or pair in seen:
                            continue
                        for prior in entries:
                            if term.get("canonical_id") and term["canonical_id"] == prior.get("canonical_id"):
                                continue
                            if any(term.get(f) and prior.get(f) and term[f] != prior[f]
                                   for f in ("meaning", "sense_id", "edition_id", "condition")):
                                continue
                            def scoped(t):
                                if t.get("uses"):
                                    return t
                                return dict(scope="arc", uses=[t])
                            if overlap(scoped(term), scoped(prior)):
                                seen.add(pair)
                                yield f"NORM_SOURCE_COLLISION_WARNING: {pair[0]} / {pair[1]}"
                                break
                bucket.setdefault(name, []).append(term)


def _proposal_source(workspace, nd, paths, batch=None):
    owners = set()
    for raw in paths:
        path = cm.check_input_path(raw, workspace, novel_id=nd.name)
        if path.is_relative_to(nd / "batches"):
            parts = path.relative_to(nd / "batches").parts
            if len(parts) >= 3 and parts[1] == "staging":
                owners.add(parts[0])
    if batch:
        owners.add(batch)
    check(len(owners) <= 1, "BATCH_CONFLICT", f"Conflicting batches: {sorted(owners)}")
    if not owners:
        return None
    bid = owners.pop()
    bd = cm.get_batch_dir(nd, bid, must_exist=False)
    source = cm.assert_no_junction_escape(bd / "SOURCE_CLEAN.txt", nd)
    state = cm.assert_no_junction_escape(bd / "BATCH_STATE.json", nd)
    if not source.is_file() or not state.is_file():
        return None
    info = cm.read_json_file(state)
    check(info.get("novel_id", nd.name) == nd.name and info.get("batch_id", bid) == bid,
          "BATCH_CONFLICT", bid)
    raw = cm.read_bytes_strict(source)
    if info.get("source_clean_sha") == cm.sha256_bytes(raw):
        return raw.decode("utf-8-sig"), info


def _before_fields(before, after, raw=None):
    raw = before if raw is None else raw
    missing = object()
    return {key: (dict(value=raw[key]) if key in raw else dict(absent=True))
            for key in sorted(before.keys() | after.keys()) if before.get(key, missing) != after.get(key, missing)}


def cmd_term(workspace, args):
    nd = cm.get_novel_dir(workspace,args.novel)
    path = cm.assert_no_junction_escape(nd/"MASTER_GLOSSARY.json",nd)
    clear = getattr(args, "clear_source_variants", False)
    if clear:
        check(args.update and not (args.patch_file or args.stdin or args.source_variants or args.replace_source_variants)
              and all(getattr(args,k,None) is None for k in (*DIMENSIONS,"from_chapter","through_chapter")),
              "INVALID_TERMS", "Clear aliases only on a single unscoped --update without other alias flags")
    proposal_paths = getattr(args, "proposal", None) or []
    proposals, proposals_by_qa, pack_aliases = _load_proposals(workspace, nd, proposal_paths) if proposal_paths else ({}, {}, {})
    payload = read_input(args,workspace,nd)
    if payload is None:
        payload = {k:v for k,v in vars(args).items() if k in (
            "canonical_id","source","target","category","source_variants","replace_source_variants","gender","remark","decision_status",
            "from_chapter","through_chapter","edition_id","sense_id","condition","witness") and v is not None}
    if clear:
        payload.update(source_variants=[], replace_source_variants=True)
    rows = payload if isinstance(payload,list) else [payload]
    check(rows and all(isinstance(r,dict) for r in rows),"INVALID_TERMS","Expected object or list")
    with cm.novel_commit_lock(nd):
        sha = cm.sha256_file(path)
        doc = cm.read_json_file(path)
        check(doc["novel_id"]==nd.name,"WRONG_PROJECT",str(path))
        cast = load_cast(nd) if doc.get("schema_version")==2 else None
        errors = validate_master(workspace,nd,doc,cast=cast)
        check(not errors,"INVALID_GLOSSARY",str(errors[:3]))
        v2 = doc.get("schema_version")==2
        terms = doc["terms"]
        profile = cm.load_novel_profile(workspace,nd)
        changed, warnings, renamed = [], [], {}
        originals = {}
        variant_checks = []
        original_ids = {t["canonical_id"] for t in terms}
        from core.workflow.helpers.terms import term_matches_in_text as present
        removals, draft_names = {}, {}
        accounted, discarded_items, merged_items, skipped_items = {}, [], [], []
        existing_conflicts = set(_ambiguous_owners(terms))
        active_before = {t["canonical_id"] for t in terms if t.get("decision_status")!="deprecated"}
        for number,item in enumerate(rows,1):
            check(isinstance(item.get("term",item),dict),"INVALID_TERMS",f"Row {number}")
            row = cm.normalize_term_fields(item).copy()
            qa_id = str(item.get("qa_id") or row.get("qa_id") or "").strip() or None
            pack_ref = str(item.get("pack") or item.get("proposal_pack") or row.get("pack") or row.get("proposal_pack") or "").strip() or None
            decision = str(item.get("decision") or item.get("resolution") or row.get("decision") or row.get("resolution") or "").strip().lower()
            merged_into = item.get("merged_into") or item.get("merge_into") or row.get("merged_into") or row.get("merge_into")
            override_target = bool(item.get("override_target") or row.get("override_target") or item.get("override_reason") or row.get("override_reason"))
            expected_old_target = item.get("old_target") or item.get("current_target") or row.get("old_target") or row.get("current_target")
            removed = item.get("dropped_variants", row.get("dropped_variants", []))
            check(isinstance(removed, list) and all(isinstance(x, str) and x.strip() for x in removed),
                  "INVALID_PROPOSAL", f"Row {number}: invalid dropped_variants")
            for mk in _PROPOSAL_META_KEYS:
                row.pop(mk, None)
            prop = None
            prop_key = None
            if proposals:
                check(qa_id, "PROPOSAL_MISMATCH", f"Row {number}: missing qa_id required by --proposal")
                if pack_ref:
                    cand_packs = pack_aliases.get(pack_ref, {pack_ref})
                    found_keys = [(p, qa_id) for p in cand_packs if (p, qa_id) in proposals]
                    check(len(found_keys) == 1, "PROPOSAL_MISMATCH",
                          f"Row {number}: ({pack_ref}, {qa_id}) not found in proposals; available for {qa_id}: {proposals_by_qa.get(qa_id, [])}")
                    prop_key = found_keys[0]
                else:
                    found_keys = proposals_by_qa.get(qa_id, [])
                    check(bool(found_keys), "PROPOSAL_MISMATCH",
                          f"Row {number}: qa_id {qa_id!r} not found in any --proposal file")
                    check(len(found_keys) == 1, "PROPOSAL_AMBIGUOUS_QA_ID",
                          f"Row {number}: qa_id {qa_id!r} exists in multiple proposal packs {[proposals[k] for k in found_keys]}; specify 'pack'")
                    prop_key = found_keys[0]
                check(prop_key not in accounted, "PROPOSAL_DUPLICATE_QA_ID",
                      f"Row {number}: duplicate decision for {prop_key}")
                prop = proposals[prop_key]
            raw_op = str(item.get("op") or row.get("op") or "").strip().lower()
            if removed:
                action = decision or raw_op
                check(prop_key and action not in _NON_WRITE_DECISIONS - {"merge","merged"},
                      "PROPOSAL_MISMATCH", f"Row {number}: dropped_variants requires an applied or merged proposal")
                removals[prop_key] = set(removed)
            if raw_op in _NON_WRITE_DECISIONS or decision in _NON_WRITE_DECISIONS:
                disp = decision or raw_op
                patch_src = str(row.get("source") or item.get("source") or "").strip() or None
                patch_cid = str(row.get("canonical_id") or item.get("canonical_id") or "").strip() or None
                if prop is not None:
                    if patch_src and patch_src != prop["source"]:
                        check(False, "PROPOSAL_MISMATCH",
                              f"Row {number}: source mismatch on {disp} — proposal={prop} vs patch={dict(qa_id=qa_id, pack=pack_ref, source=patch_src)}")
                    if prop["canonical_id"] and patch_cid and patch_cid != prop["canonical_id"]:
                        check(False, "PROPOSAL_MISMATCH",
                              f"Row {number}: canonical_id mismatch on {disp} — proposal={prop} vs patch={dict(qa_id=qa_id, canonical_id=patch_cid)}")
                record = dict(pack=prop["pack"] if prop else pack_ref, qa_id=qa_id,
                              source=patch_src or (prop["source"] if prop else None), decision=disp)
                if disp in ("merge", "merged"):
                    target_ref = merged_into or patch_cid or row.get("target")
                    check(bool(target_ref), "INVALID_MERGE_DECISION", f"Row {number} ({qa_id}): merge decision requires merged_into")
                    record["merged_into"] = target_ref
                    merged_items.append(record)
                elif disp in ("discard", "drop", "reject"):
                    discarded_items.append(record)
                else:
                    skipped_items.append(record)
                if prop_key is not None:
                    accounted[prop_key] = record
                continue
            if "decision_status" in item and row.get("decision_status") is None:
                row["decision_status"] = item["decision_status"]
            flags = (item.get("needs_research", False), row.pop("needs_research", False))
            check(all(type(v) is bool for v in flags), "INVALID_TERMS", f"Row {number}: needs_research must be boolean")
            for k in ("owner","authority_tier","target_lock","version","occurrences_by_batch","change_history"):
                row.pop(k,None)
            explicit_gender = "gender" in row and row.get("gender") is not None
            notes = [(k,row.get(k)) for k in ("remark","usage_note")]
            if isinstance(row.get("uses"),list):
                notes.extend((f"uses[{i}].usage_note",u.get("usage_note"))
                             for i,u in enumerate(row["uses"]) if isinstance(u,dict))
            workflow_notes = [k for k in ("remark", "usage_note") if has_workflow_note(row.get(k))]
            if "remark" in row and row.get("remark") is not None:
                check(not has_audit_log_remark(row["remark"]), "AUDIT_LOG_IN_REMARK",
                      f"Row {number}: do not write QA/audit log stamps into Master remark")
            op = row.pop("op", "add" if args.add else "update" if args.update else None)
            op = item.get("op") or op
            if op == "upsert" and args.add:
                op = "add"
            if op == "new_term":
                op = "add"
            elif op in ("adjust_master", "master_adjustment"):
                op = "update"
            replace = item.get("replace_source_variants",row.pop("replace_source_variants",False))
            check(type(replace) is bool,"INVALID_TERMS","Expected boolean replace_source_variants")
            if replace:
                check(op=="update" and "source_variants" in row,"INVALID_TERMS","Supply source_variants on update")
            variants = row.get("source_variants",[])
            check(isinstance(variants,list) and all(isinstance(v,str) and v.strip() for v in variants),
                  "INVALID_TERMS",f"Row {number}: expected source_variants list")
            key, source = row.pop("canonical_id",None), row.pop("source",None)
            matches = [t for t in terms if (t["canonical_id"]==key if key else
                       t.get("decision_status")!="deprecated" and source in [t["source"], *t.get("source_variants",[])])]
            proposed_target = row.get("target")
            uses_changed = False
            scope = {k:row.pop(k) for k in (*DIMENSIONS,"from_chapter","through_chapter") if k in row}
            if scope.get("edition_id"):
                check(scope["edition_id"] in {ed["edition_id"] for ed in profile["editions"]},"UNKNOWN_EDITION",scope["edition_id"])
            if prop is not None:
                if source is not None and source != prop["source"]:
                    check(False, "PROPOSAL_MISMATCH",
                          f"Row {number}: source mismatch — proposal=({prop['pack']}, {prop['qa_id']}, source={prop['source']!r}, target={prop['target']!r}) vs patch=(source={source!r}, target={proposed_target!r})")
                if prop["canonical_id"] and key and key != prop["canonical_id"]:
                    check(False, "PROPOSAL_MISMATCH",
                          f"Row {number}: canonical_id mismatch — proposal=({prop['pack']}, {prop['qa_id']}, id={prop['canonical_id']!r}) vs patch=(id={key!r})")
                if prop["op"] in ("new_term", "add") and op != "add":
                    check(False, "PROPOSAL_OP_MISMATCH",
                          f"Row {number}: op mismatch — proposal=({prop['pack']}, {prop['qa_id']}, op={prop['op']!r}) vs patch=(op={op!r})")
                if prop["op"] in ("adjust_master", "master_adjustment", "update") and op != "update":
                    check(False, "PROPOSAL_OP_MISMATCH",
                          f"Row {number}: op mismatch — proposal=({prop['pack']}, {prop['qa_id']}, op={prop['op']!r}) vs patch=(op={op!r})")
                for sk, sv in prop["scope"].items():
                    pv = scope.get(sk)
                    if pv is None and isinstance(row.get("uses"), list) and len(row["uses"]) == 1:
                        pv = row["uses"][0].get(sk)
                    check(pv == sv, "PROPOSAL_SCOPE_MISMATCH",
                          f"Row {number}: scope {sk!r} mismatch — proposal=({prop['pack']}, {prop['qa_id']}, {sk}={sv!r}) vs patch=({sk}={pv!r})")
                if prop["target"] and proposed_target and proposed_target != prop["target"] and not override_target:
                    resembles = [
                        (opk, other["source"], other["target"])
                        for opk, other in proposals.items()
                        if opk != prop_key and other["target"] and (
                            other["target"] == proposed_target or _is_near_duplicate_target(other["target"], proposed_target)
                        )
                    ]
                    extra = f" (matches/resembles other proposal {resembles[:2]})" if resembles else ""
                    check(False, "PROPOSAL_TARGET_MISMATCH",
                          f"Row {number}: target mismatch{extra} — proposal=({prop['pack']}, {prop['qa_id']}, source={prop['source']!r}, target={prop['target']!r}) vs patch=(source={source or prop['source']!r}, target={proposed_target!r})")
            if v2:
                issue = branch_issue(item, prop or {}, matches[0] if op == "update" and len(matches) == 1 else None)
                check(not issue, "BRANCH_STATUS_MISMATCH", f"Row {number}: {source or key}: {issue}")
            if op=="add":
                if isinstance(row.get("uses"), list):
                    workflow_notes.extend(f"uses[{i}].usage_note" for i, use in enumerate(row["uses"])
                                          if isinstance(use, dict) and has_workflow_note(use.get("usage_note")))
                if scope and v2:
                    check("uses" not in row and row.get("target"),"INVALID_SCOPE","Supply one interval or uses")
                    scope.setdefault("from_chapter", 1)
                    check("senses" not in row,"INVALID_SCOPE","Do not replace senses with a scoped change")
                    row["uses"] = [dict(scope,target=row["target"])]
                    if "usage_note" in row:
                        row["uses"][0]["usage_note"] = row.pop("usage_note")
                    row.setdefault("scope","chapter" if scope.get("from_chapter") and scope.get("from_chapter")==scope.get("through_chapter") else "arc")
                else:
                    check(not scope, "SCOPE_NOT_ALLOWED_ON_ADD", f"Row {number}: add first, then update the interval by ID")
                check(isinstance(source, str) and source.strip(), "MISSING_SOURCE", f"Row {number}: source required")
                row["provenance"] = str(row.get("provenance") or "").strip() or "manual_patch"
                check(not (key and matches),"CHECK_NEW_TERM",f"Row {number}: {source} {key}, existing IDs {sorted({t['canonical_id'] for t in matches})}. Update by ID or disambiguate the sense.")
                term = dict(canonical_id=key or next_id(terms,nd.name),source=source,source_variants=[],
                            gender="unknown",decision_status="approved",scope="global",category="term.general")
                terms.append(term)
            else:
                if op != "update" or len(matches) != 1:
                    reason = ("Choose --add or --update, or specify op in --patch-file" if op != "update"
                              else "No match. Verify canonical_id or use --add for a new term" if not matches
                              else "Multiple matches. Use --update with one canonical_id")
                    candidates = [(t["canonical_id"], t["source"], t["target"]) for t in matches]
                    check(False, "SELECT_ONE_TERM", f"Row {number}: {reason}. Candidates: {candidates}")
                term=matches[0]
                if args.check_only and term["canonical_id"] not in originals and term["canonical_id"] not in changed:
                    originals[term["canonical_id"]] = copy.deepcopy(term)
                check(not (term.get("locked") or term.get("authority_tier")=="ceo_locked"
                           or term.get("target_lock")=="ceo_lock"),"LOCKED_TERM",term["canonical_id"])
                if key and source:
                    check(source in [term["source"],*term.get("source_variants",[])],"SOURCE_MISMATCH",source)
                if prop is not None:
                    check(prop["source"] in [term["source"], *term.get("source_variants", [])], "PROPOSAL_MISMATCH",
                          f"Row {number}: ID {term['canonical_id']!r} belongs to {term['source']!r}, not proposal ({prop['pack']}, {prop['qa_id']}, source={prop['source']!r})")
                    if prop["canonical_id"]:
                        check(term["canonical_id"] == prop["canonical_id"], "PROPOSAL_MISMATCH",
                              f"Row {number}: resolved ID {term['canonical_id']!r} != proposal ID {prop['canonical_id']!r}")
                check_old = expected_old_target or (prop["old_target"] if prop is not None else None)
                if check_old is not None:
                    check(term.get("target") == check_old, "OLD_TARGET_MISMATCH",
                          f"Row {number} ({term['canonical_id']}): current target {term.get('target')!r} != expected old_target {check_old!r}")
                if scope:
                    allowed = {"target","usage_note","remark","source_variants"} if v2 else {"target"}
                    check("target" in row and set(row)<=allowed and not replace,
                          "SCOPED_TARGET","Scope target/usage_note. Only remark and merged aliases are global.")
                    change = {k:row.pop(k) for k in ("target","usage_note") if k in row}
                    previous_uses = term.get("uses", [])
                    set_use(term,dict(scope,**change))
                    uses_changed = previous_uses != term["uses"]
                    if uses_changed:
                        for u in previous_uses:
                            if u not in term["uses"]:
                                renamed[term["canonical_id"],u["target"]] = term
            check(v2 and op=="add" or "uses" not in row,"USE_INTERVAL","Set one interval per instruction")
            check(not any(x is None for x in scope.values()),"INVALID_SCOPE","Omit unused bounds")
            if op=="add" and "senses" not in row:
                row=_normalize_adopted_term({**row,"source":source,"canonical_id":term["canonical_id"]},len(terms)-1)
            if row.get("category")=="place":
                row["category"]="location.general"
            elif row.get("category")=="character":
                row["category"]="character.name"
            if op=="add" and not explicit_gender:
                cat_eff = str(row.get("category") or term.get("category") or "").strip().lower()
                cat_prefix = cat_eff.removeprefix("entity.").split(".", 1)[0]
                if cat_eff not in ("entity.term", "term.general") and cat_prefix in _NON_CHAR_CAT_PREFIXES:
                    row["gender"] = "not_applicable"
            cid = term["canonical_id"]
            previous = term.get("target")
            if op == "add":
                variant_checks.append((cid, source, scope, "source"))
            if "source_variants" in row:
                for alias in variants:
                    if alias == term["source"]:
                        warnings.append(f"{cid}: source_variants repeats source")
                    elif alias not in term.get("source_variants", []):
                        variant_checks.append((cid, alias, scope, "source_variant"))
            if op=="update" and "source_variants" in row and not replace:
                if not variants and term.get("source_variants"):
                    warnings.append(f"{cid}: empty source_variants merges, use replace_source_variants=true to clear")
                row["source_variants"] = list(dict.fromkeys([*term.get("source_variants",[]),*variants]))
            if "source_variants" in row:
                row["source_variants"] = list(dict.fromkeys(v for v in row["source_variants"] if v != term["source"]))
            old_note = str(term.get("remark") or "").strip()
            if v2 and op=="update" and old_note and old_note==str(term.get("usage_note") or "").strip():
                for edited_key,other in (("usage_note","remark"),("remark","usage_note")):
                    if edited_key in row and other not in row and str(row[edited_key] or "").strip()!=old_note:
                        warnings.append(f"{cid}: {edited_key} changed. Check {other}, which still holds the previous text.")
            term.update(row)
            if v2 and op=="add" and term.get("decision_status") in ("branch_b_watchlist","branch_c_watchlist"):
                note = str(term.get("remark") or "").strip()
                if (note and note==str(term.get("usage_note") or "").strip() and not has_unresolved_remark(note)
                        and not any(flags) and not workflow_notes and not term.get("negative_guards")
                        and not term.get("uses") and not term.get("locked") and term.get("target_lock")!="ceo_lock"
                        and term.get("authority_tier")!="ceo_locked" and term.get("scope","global") in ("global","contextual")):
                    term.pop("remark")
                    notes = [(key,value) for key,value in notes if key!="remark"]
            for field, value in notes:
                if isinstance(value,str) and len(value) > 300:
                    warnings.append(f"{cid}: long {field} ({len(value)} characters, >300)")
            for field in workflow_notes:
                warnings.append(f"{cid}: check workflow note in {field} before carrying into translation")
            if term.get("decision_status", "approved") == "approved":
                check(not any(flags), "NEEDS_RESEARCH", f"Row {number} ({cid}): resolve research before approval")
                touched = "remark" in row or "decision_status" in row or uses_changed or previous != term.get("target")
                if touched and w2_open_note(term.get("remark")):
                    warnings.append(f"{cid}: check possible open research in remark")
                rem_txt = str(term.get("remark") or "")
                if touched and rem_txt:
                    if re.search(r"\b(?:deprecated|do not use|không dùng nữa|đã bỏ(?!\s+chạy\b))\b", rem_txt, re.I):
                        warnings.append(f"{cid}: check conflicting remark vs approved status")
                    for dep in term.get("deprecated_targets") or []:
                        dep_str = dep.get("stale_target") if isinstance(dep, dict) else dep
                        if isinstance(dep_str, str) and dep_str.strip() and dep_str in rem_txt:
                            warnings.append(f"{cid}: remark still mentions deprecated target {dep_str!r}")
            if any(re.search(
                    r"[(（][^()（）]*(?:\bnick(?:name)?\b|source typo|biệt danh|tinh hồn|ghi chú|fan name)[^()（）]*[)）]",
                    str(label), re.I) for label in (proposed_target, term.get("target"))):
                warnings.append(f"{cid}: check possible editorial note in target (meta_in_target)")
            if op == "add" and prop and isinstance(prop["target"], str) and prop["target"] and prop["target"] != term["target"]:
                draft_names[cid, prop["target"]] = term
            if previous and previous != term["target"]:
                renamed[cid,previous] = term
                if "senses" not in row:
                    sync_name(term,previous)
            if any(re.search(r"(?<!\d)/(?!\d)", str(label)) for label in (term.get("target"), proposed_target)):
                warnings.append(f"{cid}: check alternatives in target")
            check(isinstance(term.get("target"),str) and term["target"].strip(),"EMPTY_TARGET","Research before approval")
            changed.append(term["canonical_id"])
            if prop_key is not None:
                accounted[prop_key] = dict(pack=prop["pack"], qa_id=prop["qa_id"], source=term["source"],
                                           canonical_id=cid, target=term["target"], decision="applied")
        if proposals:
            dropped = [proposals[k] for k in proposals if k not in accounted]
            check(not dropped, "DROPPED_PROPOSAL_ITEMS",
                  f"Unaccounted proposal item(s): {[(d['pack'], d['qa_id'], d['source']) for d in dropped]}")
            # Check the final state, including changes from later rows and cross-pack merges.
            by_id = {t["canonical_id"]: t for t in terms}
            owners = None
            for key, result in accounted.items():
                decision = result["decision"]
                if decision not in ("applied", "merge", "merged"):
                    continue
                cid = result.get("canonical_id")
                if decision != "applied":
                    ref = str(result["merged_into"]).strip()
                    pack, sep, qid = ref.rpartition(":")
                    keys = [(pack, qid)] if sep else proposals_by_qa.get(ref, [])
                    ids = [accounted.get(k, {}).get("canonical_id") for k in keys]
                    if ref in by_id:
                        ids.append(ref)
                    check(len(ids) == 1 and ids[0] in by_id, "INVALID_MERGE_DECISION",
                          f"{key}: use an existing canonical_id or a unique applied pack:qa_id for {ref}")
                    cid = ids[0]
                dest = by_id[cid]
                declared = proposals[key]["source_variants"]
                check(isinstance(declared, list) and all(isinstance(x, str) for x in declared),
                      "INVALID_PROPOSAL", f"{key}: source_variants must be a list of strings")
                primary = proposals[key]["source"]
                missing = {primary, *declared} - {dest["source"], *dest.get("source_variants", [])}
                removed = removals.get(key, set())
                check(removed <= missing - {primary}, "PROPOSAL_MISMATCH", f"{key}: invalid dropped_variants")
                missing -= removed
                if missing and owners is None:
                    owners = {}
                    for other in terms:
                        if other.get("decision_status") != "deprecated":
                            for form in {other["source"], *other.get("source_variants", [])}:
                                owners.setdefault(form, []).append(other)
                for form in sorted(missing - {primary}):
                    matches = [t["canonical_id"] for t in owners.get(form, []) if overlap(t, dest)]
                    if matches:
                        missing.remove(form)
                        if len(matches) > 1:
                            warnings.append(f"{cid}: split variant {form!r} has multiple owners {matches}")
                check(not missing, "PROPOSAL_MISMATCH", f"{key}: missing source forms on {cid}: {sorted(missing)}")
        check(len({t["canonical_id"] for t in terms})==len(terms),"DUPLICATE_ID",str(path))
        doc["updated_at"]=cm.utc_now_iso()
        errors = validate_master(workspace,nd,doc,cast=cast)
        check(not errors,"INVALID_GLOSSARY",str(errors[:3]))
        conflicts = set(_ambiguous_owners(terms)) - existing_conflicts
        check(not conflicts,"CHECK_NEW_TERM",f"Conflicting active source forms: {sorted(conflicts)[:5]}")
        retired = active_before - {t["canonical_id"] for t in terms if t.get("decision_status")!="deprecated"}
        if retired and cast:
            for edge in cast["relations"]:
                for side in ("from","to"):
                    for cid in sorted(retired.intersection(edge[side].get("ids",[]))):
                        warnings.append(f"{edge['id']} ({side}): CAST still references retired {cid}")
        changed_ids = set(changed)
        stored = doc
        if v2:
            from core.workflow.helpers.batch import _dump_one_record_per_line_json_bytes
            stored = dict(doc,terms=[sparse(t) for t in terms])
            current = changed_ids
            groups = {}
            active_list = [t for t in terms if t["decision_status"]!="deprecated"]
            for t in active_list:
                groups.setdefault(t["target"],[]).append(t)
            for t in active_list:
                cid = t["canonical_id"]
                if cid in current:
                    for other in groups[t["target"]]:
                        if other is not t and overlap(t,other):
                            warnings.append(f"DUPLICATE_TARGET_WARNING {cid} / {other['canonical_id']}")
                    for other in active_list:
                        if other is not t and other["target"] != t["target"] and overlap(t, other) and _is_near_duplicate_target(t["target"], other["target"]):
                            warnings.append(f"NEAR_DUPLICATE_TARGET_WARNING {cid} ({t['target']}) / {other['canonical_id']} ({other['target']})")
            data = _dump_one_record_per_line_json_bytes(stored)
        else:
            data = cm.dump_json_bytes(doc)
        related = _find_related_compound_review_candidates(terms,{t["source"] for t in terms if t["canonical_id"] in changed})
        edited = [t for t in terms if t["canonical_id"] in changed_ids] if draft_names else []
        for (cid,old),owner in (draft_names | renamed).items():
            draft_only = (cid, old) not in renamed
            target = owner["target"]
            if old==target and not owner.get("uses"):
                continue
            def mentions(value):
                value = str(value)
                return old in value if old.casefold()==target.casefold() else old.casefold() in value.casefold()
            keys = ("senses","remark","usage_note","uses")
            if not draft_only:
                keys += ("source_context_short","target")
            for t in edited if draft_only else terms:
                fields = [k for k in keys
                          if mentions(t.get(k,""))]
                if not draft_only and t["canonical_id"]==cid and t.get("decision_status","").startswith("branch_"):
                    fields.append("decision_status")
                if fields:
                    warnings.append(f"{cid} ({old}) → {t['canonical_id']} {t['source']}: check {', '.join(fields)}")
        batch_source = _proposal_source(workspace, nd, [*proposal_paths, *([args.patch_file] if args.patch_file else [])],
                                        getattr(args, "batch", None)) if variant_checks or getattr(args, "batch", None) else None
        if batch_source:
            source_text, state = batch_source
            span = state.get("chapter_range", {})
            for cid, alias, scope, field in variant_checks:
                if ((scope.get("edition_id") and scope["edition_id"] != state.get("edition_id"))
                        or scope.get("from_chapter", 1) > span.get("end", float("inf"))
                        or (scope.get("through_chapter") or float("inf")) < span.get("start", 1)):
                    warnings.append(f"{cid}: {field} outside batch scope, not checked: {alias}")
                elif not present(alias, source_text):
                    warnings.append(f"{cid}: {field} 0-hit in this batch: {alias}")
        warnings.extend(source_collisions((t for t in terms if t["canonical_id"] not in changed_ids),
                                          (t for t in terms if t["canonical_id"] in changed_ids)))
        before_diff = {}
        for term in stored["terms"]:
            cid = term["canonical_id"]
            if cid not in changed_ids:
                continue
            uses = term.get("uses") or []
            if (term.get("scope","global") == "global" and uses
                    and all(u.get("from_chapter",1)>1 and u["target"]==term["target"] for u in uses)):
                start = min(u["from_chapter"] for u in uses)
                warnings.append(f"{cid}: global target also applies before C{start}. Check arc scope.")
            if cid in originals:
                old = sparse(originals[cid]) if v2 else originals[cid]
                fields = _before_fields(old, term, originals[cid])
                if fields:
                    before_diff[cid] = fields
        did_write = bool(changed) and not args.check_only
        if did_write:
            cm.commit_files(nd,nd/"history",operation="term",targets=[(path,data)],expected_before={path:sha})
            check(cm.read_json_file(path)==stored,"READBACK_FAILED",str(path))
        out = dict(warning_count=len(set(warnings)),changed_count=len(changed_ids),related_count=len(related),
                   warnings=list(dict.fromkeys(warnings)),written=did_write,related=related,
                   terms=[t for t in terms if t["canonical_id"] in changed_ids])
        if variant_checks:
            out["source_check"] = "checked" if batch_source else "not checked: supply --batch with a verified SOURCE_CLEAN.txt"
        out["added_ids"] = sorted(changed_ids - original_ids)
        out["updated_ids"] = sorted(changed_ids & original_ids)
        if args.check_only and originals:
            out["before_diff"] = before_diff
        if proposals:
            out["proposal_audit"] = dict(
                proposals_checked=len(proposals),
                applied=len([v for v in accounted.values() if v.get("decision") == "applied"]),
                discarded=discarded_items,
                merged=merged_items,
                skipped=skipped_items,
            )
        return out


def _check_detached_out_path(out_path: Path, reader_path: Path, workspace: Path, nd: Path | None) -> Path:
    if Path(os.path.realpath(out_path)) == Path(os.path.realpath(reader_path)):
        raise cm.UNTWError(
            cm.EXIT_CONFLICT,
            "CANNOT_OVERWRITE_READER_IN_PLACE",
            "--out must be distinct from --reader to preserve the original file.",
        )
    if out_path.is_dir():
        raise cm.UNTWError(cm.EXIT_CONFLICT, "FORBIDDEN_OUTPUT_PATH", f"Output path is a directory: {out_path}")
    ws_real = Path(os.path.realpath(workspace))
    out_real = Path(os.path.realpath(out_path))
    in_ws = False
    try:
        out_real.relative_to(ws_real)
        in_ws = True
    except ValueError:
        in_ws = False
    if in_ws:
        if nd is None:
            raise cm.UNTWError(
                cm.EXIT_CONFLICT,
                "FORBIDDEN_OUTPUT_PATH",
                f"Detached --out without --novel cannot write inside UNTW workspace: {out_path}",
            )
        nd_real = Path(os.path.realpath(nd))
        try:
            out_real.relative_to(nd_real)
        except ValueError as exc:
            raise cm.UNTWError(
                cm.EXIT_CONFLICT,
                "FORBIDDEN_OUTPUT_PATH",
                f"Workspace --out must reside inside novel {nd.name!r} staging/exports, not Core or another novel: {out_path}",
            ) from exc
        return cm.assert_safe_report_output(out_path, nd, forbidden_paths=(reader_path,))
    return out_path


def cmd_apply_reader(workspace,args):
    if args.reader and not args.out:
        raise cm.UNTWError(cm.EXIT_USAGE,"OUT_REQUIRED_WITH_READER","Specify a new file")
    check(args.novel or args.reader,"MISSING_NOVEL","Specify novel")
    nd = cm.get_novel_dir(workspace,args.novel) if args.novel else None
    profile = cm.load_novel_profile(workspace,nd) if nd else {}
    with cm.novel_commit_lock(nd) if nd else contextlib.nullcontext():
        edits = {}
        patch = {}
        if args.subcommand=="apply-reader":
            patch=read_input(args,workspace,nd)
            if patch is None:
                patch=dict(chapter_id=args.chapter,before=args.before,after=args.after,
                           previous=args.previous,next=args.next,delete_line=args.delete_line)
            if isinstance(patch,list):
                patch={"edits":patch}
            check(isinstance(patch,dict),"INVALID_PATCH_FILE","Expected object")
            check("confirm_adjacent_duplicate" not in patch or not ("edits" in patch or "hunks" in patch),
                  "INVALID_EDIT_ITEM", "Confirm only a single edit")
            rows = patch.get("edits",patch.get("hunks",[patch]))
            check(isinstance(rows,list) and rows,"EMPTY_PATCH","Supply edits")
            for row in rows:
                check(isinstance(row,dict),"INVALID_EDIT_ITEM","Expected object")
                if "abs_line" in row:
                    row["line"]=row["abs_line"]
                for key,alias in (("expected_before","before"),("replacement","after")):
                    if alias in row:
                        check(key not in row or row[key]==row[alias],"INVALID_EDIT_ITEM",f"Conflicting {key}/{alias}")
                        row[key] = row[alias]
                num=row.get("chapter_id",row.get("chapter"))
                check(type(num) is int or num is None and args.batch,"CHAPTER_REQUIRED","Specify the chapter")
                row["chapter_id"]=num
                edits.setdefault(num,[]).append(row)
            wanted = None if None in edits else sorted(edits)
        else:
            rules = _load_bulk_replace_rules(workspace,nd.name,args)
            patterns = [(re.compile(r["find"] if r["regex"] else re.escape(r["find"]),
                                    0 if r["case_sensitive"] else re.I), r["replace"], r["regex"])
                        for r in rules]
            wanted = cm.parse_chapter_selection(args.chapters) if args.chapters else None
        files = {}
        if args.draft or args.reader:
            check((args.batch or args.reader) and not (args.draft and args.reader),"BATCH_REQUIRED","Specify one draft or detached file")
            if args.draft:
                bd=cm.get_batch_dir(nd,args.batch)
                check((bd/"staging/W4.txt").is_file(),"W4_DRAFT_MISSING",str(bd))
                meta=cm.read_json_file(cm.assert_no_junction_escape(bd/"staging/W4.json",nd))
                base=bd/"Reader_CURRENT.txt"
                if not base.exists():
                    base=bd/"RAW0.txt"
                check(base.name==meta.get("base") and cm.sha256_file(base)==meta.get("sha") and
                      cm.sha256_file(bd/"SOURCE_CLEAN.txt")==meta.get("source_sha"),"W4_BASE_CHANGED","Compare and reopen")
                files[cm.w4_target(bd)] = set(meta["chapters"])
            else:
                check(args.out,"OUTPUT_REQUIRED","Use --out in staging")
                reader=cm.check_input_path(args.reader,workspace,novel_id=args.novel,allow_external=True)
                out=_check_detached_out_path(cm.check_input_path(args.out,workspace,novel_id=args.novel,allow_external=True),reader,workspace,nd)
                files[reader]=None
        else:
            origins={}
            cm.reader_chapters(nd,profile,wanted,edition_id=args.edition,batch_id=args.batch,origins_out=origins)
            for num,path in origins.items():
                files.setdefault(path,set()).add(num)
        check(not args.out or args.reader,"INVALID_OUTPUT","Use --out only with --reader")
        expected,targets,changeset = {},[],[]
        signals,remaining = [],[]
        changed_readers = {}
        skipped_headings = []
        for path,scope in files.items():
            offset = len(changeset)
            data=cm.read_bytes_strict(path)
            expected[path]=cm.sha256_bytes(data)
            check(patch.get("expected_before_sha",expected[path])==expected[path],"BEFORE_SHA_MISMATCH",str(path))
            parts=cm.indexed_chapters(data,profile)
            if scope is None:
                scope=set(parts)
            if args.draft or args.reader:
                check(wanted is None or set(wanted)<=scope,"OUTSIDE_SCOPE",str(wanted))
                if wanted:
                    scope=set(wanted)
            check(scope and scope<=parts.keys(),"CHAPTER_NOT_IN_BATCH",str(scope))
            changed = {}
            if edits:
                selected=[e for k,items in edits.items() if k in scope or k is None for e in items]
                result=edited_bytes(data,parts,dict(patch,edits=selected),changed)
            else:
                lines=_split_lines_keep_eol(data.decode())
                for num in scope:
                    part=parts[num]
                    if not args.allow_heading_edit and any(
                            rx.search(lines[part.start_line-1][0]) for rx, _, _ in patterns):
                        skipped_headings.append(num)
                    for i in range(part.start_line-int(args.allow_heading_edit),part.end_line):
                        line,eol=lines[i]
                        line = _bulk_line(line, patterns, f"C{num} line {i+1}")
                        check(not ("\r" in line or "\n" in line),"MULTILINE_BULK","Use apply-reader")
                        if line != lines[i][0]:
                            changed[i+1] = lines[i][0]
                        lines[i]=(line,eol)
                result="".join(x+y for x,y in lines).encode()
            after=cm.indexed_chapters(result,profile)
            check(list(parts)==list(after),"CHAPTER_PARITY_MISMATCH",str(path))
            if changed:
                _check_adjacent(after, changed)
            for num,old in parts.items():
                if old.raw_bytes!=after[num].raw_bytes:
                    check(num in scope,"OUTSIDE_SCOPE",str(num))
                    check(not old.body_text.strip() or after[num].body_text.strip(),"EMPTY_CHAPTER",str(num))
                    if not args.draft:
                        cm.check_editorial(after[num].raw_bytes.decode(), chapter=num)
                    changeset.extend(changes(old,after[num]))
                    if not (args.draft or args.reader or args.check_only):
                        changed_readers.setdefault(path.parent, set()).add(num)
            if len(changeset)>offset:
                warnings,hits = patch_signals(changeset[offset:],after)
                signals.extend(warnings)
                remaining.extend(hits)
            if args.reader:
                path=out
                check(not path.exists(),"OUTPUT_EXISTS",str(path))
                expected[path]=None
            if result!=data or args.reader:
                targets.append((path,result))
        if targets and not args.check_only:
            if args.reader:
                check(cm.sha256_file(reader)==expected[reader],"BEFORE_SHA_MISMATCH",str(reader))
                cm.atomic_write_bytes(out,result,expected_before=None,allowed_root=out.parent)
            else:
                cm.commit_files(nd,nd/"history",operation=args.subcommand,targets=targets,expected_before=expected)
            for path,result in targets:
                check(cm.read_bytes_strict(path)==result,"READBACK_FAILED",str(path))
        alerts = export_warnings(nd, changed_readers)
        if skipped_headings:
            ids = ", ".join(f"C{k}" for k in sorted(skipped_headings))
            alerts.setdefault("warnings", []).append(
                f"Skipped {len(skipped_headings)} matching headings ({ids}). Use --allow-heading-edit to include them.")
        return dict(after_sha=cm.sha256_bytes(result) if len(files)==1 else None,draft=bool(args.draft),changes=len(changeset),affected_chapters=sorted({e["chapter_id"] for e in changeset}),
                    outputs=[str(p) for p,_ in targets],written=bool(targets and not args.check_only),
                    patch_signals=signals, batch_remaining_hits=remaining,
                    preview=changeset if args.check_only else [], **alerts)


def build_parser():
    p=cm.UNTWArgumentParser(prog="patch",description="Update one project or edit current chapters")
    p.add_argument("--workspace")
    p.add_argument("--json",action="store_true")
    sub=p.add_subparsers(dest="subcommand",required=True)
    for name in ("term","relation","apply-reader","bulk-replace"):
        sp=sub.add_parser(name)
        sp.add_argument("--json",action="store_true",default=argparse.SUPPRESS)
        sp.add_argument("--novel",required=name in ("term","relation"))
        sp.add_argument("--check-only",action="store_true",help="Preview without writing content")
        sp.add_argument("--full-output",action="store_true",help="Return complete JSON instead of the 32 KiB summary")
        if name!="bulk-replace":
            help_text = {
                "term": "Approved JSON/JSONL. op add or update (new_term, adjust_master). Use source, target, category and gender. Aliases merge unless replace_source_variants is true.",
                "relation": "JSON/JSONL with id, from, to, from_ch, through_ch. No op.",
                "apply-reader": "Reader edits in JSON/JSONL inside the workspace.",
            }
            sp.add_argument("--patch-file", help=help_text[name])
            sp.add_argument("--stdin",action="store_true",help="UTF-8 JSON object or list")
        if name=="relation":
            sp.add_argument("--id",dest="filter_ids",action="append",default=[],help="Filter --check-only by relation ID (use --full-output for large rows)")
            continue
        if name=="term":
            sp.add_argument("--batch", help="Verify new names against this batch source")
            sp.add_argument("--proposal",action="append",default=[],help="Source proposal JSON/JSONL file(s) to cross-check (pack, qa_id, source) against the patch")
            op=sp.add_mutually_exclusive_group()
            op.add_argument("--add",action="store_true")
            op.add_argument("--update",action="store_true")
            for field in ("source","target","category","gender","remark","witness","decision-status","canonical-id","edition-id","sense-id","condition"):
                sp.add_argument("--"+field, help=(
                    "Scope a target in uses[]. To edit senses[], supply the complete list by canonical_id "
                    "via --patch-file or --stdin without scope flags." if field=="sense-id" else None))
            sp.add_argument("--alias","--source-variants",dest="source_variants",action="append",help="Repeat per variant. Merge by default.")
            sp.add_argument("--clear-source-variants",action="store_true",help="Clear all aliases for a single --update")
            sp.add_argument("--replace-source-variants",action="store_true",default=None,help="Replace aliases on update instead of merging.")
            for field in ("from-chapter","through-chapter"):
                sp.add_argument("--"+field,type=int)
        else:
            for field in ("batch","edition","reader","out"):
                sp.add_argument("--"+field)
            sp.add_argument("--draft",action="store_true")
            if name=="apply-reader":
                sp.add_argument("--chapter",type=int)
                for field in ("before","after","previous","next"):
                    sp.add_argument("--"+field)
                sp.add_argument("--delete-line",action="store_true")
            else:
                for field in ("chapters","find","replace","rules-file"):
                    sp.add_argument("--"+field)
                for field in ("regex","ignore-case","allow-heading-edit"):
                    sp.add_argument("--"+field,action="store_true")
    return p


def _dispatch(argv):
    args=build_parser().parse_args(argv)
    workspace=cm.resolve_workspace(args.workspace)
    with cm.helper_lease(workspace,op="patch"):
        try:
            result=({"term":cmd_term,"relation":cmd_relation}.get(args.subcommand,cmd_apply_reader))(workspace,args)
        except (ValueError, re.error) as exc:
            raise cm.UNTWError(cm.EXIT_USAGE,"INVALID_INPUT",str(exc)) from exc
    return cm.EXIT_OK, result, True


def patch_json(result, full=False):
    """Project only the CLI response. Never mutate the transaction or the review evidence."""
    def encode(row):
        return json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"

    if full:
        return encode(result)
    priority = ("status", "exit_code", "code", "after_sha", "written", "noop", "changes",
                "changed_count", "warning_count")
    head = {k: result[k] for k in priority if k in result}
    body = {k: result[k] for k in ("affected_chapters", "warnings", "patch_signals") if k in result}
    body.update((k, v) for k, v in result.items() if k not in head)
    for kind in ("negation", "new repetition"):
        signals = [s for s in result.get("patch_signals") or [] if isinstance(s, dict) and s.get("check") == kind]
        if signals:
            head.setdefault("signal_summary", {})[kind] = dict(count=len(signals), first={
                key: signals[0][key] for key in ("chapter_id", "line") if key in signals[0]})
    hits = body.get("batch_remaining_hits")
    if hits:
        body["batch_remaining_hits"] = [sample_hits(hit) for hit in hits]
        if any(len(hit["lines"]) > 25 for hit in hits):
            head["hits_sampled"] = True
    omitted = {}
    def render():
        meta = dict(omitted=omitted, full_output_flag="--full-output") if omitted else {}
        text = encode({**head, **meta, **body})
        return text if len(text.encode("utf-8")) + len(os.linesep) - 1 <= 32768 else None

    text = render()
    # Protect warnings and signals until last. Count only omitted entries.
    for key in ("preview", "terms", "before_diff", "batch_remaining_hits", "related", "relation_views",
                "proposal_audit", "outputs", "ids", "added_ids", "updated_ids", "unchanged_ids",
                "details", "message", "affected_chapters", "patch_signals", "warnings"):
        if text:
            return text
        if not body.get(key):
            continue
        value = body.pop(key)
        omitted[key] = len(value) if isinstance(value, (list,dict)) else 1
        if key in ("preview", "terms"):
            head[key+"_omitted"] = True
            head[key+"_count"] = len(value)
        if key in ("warnings", "patch_signals"):
            for count in range(min(3,len(value)-1),0,-1):
                body[key] = value[:count]
                omitted[key] = len(value)-count
                text = render()
                if text:
                    return text
            body.pop(key,None)
            omitted[key] = len(value)
        text = render()
    return text or encode(dict(head, output_omitted=True, full_output_flag="--full-output"))


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    return cm.run_cli_main(_dispatch, args, json_output=lambda data: patch_json(data, "--full-output" in args))


if __name__=="__main__":
    raise SystemExit(main())

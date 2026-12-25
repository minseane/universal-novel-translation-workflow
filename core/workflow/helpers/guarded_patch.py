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
from core.workflow.helpers.review import changes, export_warnings
from core.workflow.helpers.terms import DIMENSIONS, has_unresolved_remark, next_id, set_use, live_glossary, sync_name, validate_master, sparse, overlap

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


def cmd_relation(workspace, args):
    from core.workflow.helpers.batch import _dump_one_record_per_line_json_bytes
    nd = cm.get_novel_dir(workspace,args.novel)
    payload = read_input(args,workspace,nd)
    rows = payload if isinstance(payload,list) else [payload]
    check(rows and all(isinstance(r,dict) and isinstance(r.get("id"),str) for r in rows)
          and len({r["id"] for r in rows})==len(rows),"INVALID_RELATION","Supply unique relation IDs")
    with cm.novel_commit_lock(nd):
        path = cm.assert_no_junction_escape(nd/"CAST_RELATIONS.json",nd)
        master = cm.read_json_file(nd/"MASTER_GLOSSARY.json")
        check(master.get("schema_version")==2,"MIGRATE_FIRST",nd.name)
        sha = cm.sha256_file(path)
        doc = cm.read_json_file(path)
        errors = validate_master(workspace,nd,master,cast=doc)
        check(not errors,"INVALID_RELATION",str(errors[:3]))
        by_id = {r["id"]:r for r in doc["relations"]}
        old = [by_id.get(row["id"]) for row in rows] if args.check_only else None
        by_id.update((r["id"],r) for r in rows)
        doc["relations"] = list(by_id.values())
        errors = validate_master(workspace,nd,master,cast=doc)
        check(not errors,"INVALID_RELATION",str(errors[:3]))
        data = _dump_one_record_per_line_json_bytes(doc)
        if not args.check_only:
            cm.commit_files(nd,nd/"history",operation="relation",targets=[(path,data)],expected_before={path:sha})
            check(cm.read_bytes_strict(path)==data,"READBACK_FAILED",str(path))
        result = dict(written=not args.check_only, ids=[r["id"] for r in rows],
                      before_sha=sha, after_sha=cm.sha256_bytes(data))
        if args.check_only:
            result["preview"] = [dict(id=row["id"], before=before, after=row)
                                 for before, row in zip(old, rows)]
            rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
            if len(rendered.replace("\n", os.linesep).encode("utf-8")) > 32 * 1024:
                del result["preview"]
                result.update(preview_omitted=True, preview_count=len(rows))
        return result


def cmd_term(workspace, args):
    nd = cm.get_novel_dir(workspace,args.novel)
    path = cm.assert_no_junction_escape(nd/"MASTER_GLOSSARY.json",nd)
    clear = getattr(args, "clear_source_variants", False)
    if clear:
        check(args.update and not (args.patch_file or args.stdin or args.source_variants or args.replace_source_variants)
              and all(getattr(args,k,None) is None for k in (*DIMENSIONS,"from_chapter","through_chapter")),
              "INVALID_TERMS", "Clear aliases only on a single unscoped --update without other alias flags")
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
        errors = validate_master(workspace,nd,doc)
        check(not errors,"INVALID_GLOSSARY",str(errors[:3]))
        v2 = doc.get("schema_version")==2
        terms = doc["terms"]
        profile = cm.load_novel_profile(workspace,nd)
        changed, warnings, renamed = [], [], {}
        owners = {}
        for t in terms:
            for name in [t["source"], *t.get("source_variants",[])]:
                owners.setdefault(name, set()).add(t["canonical_id"])
        for number,item in enumerate(rows,1):
            check(isinstance(item.get("term",item),dict),"INVALID_TERMS",f"Row {number}")
            row = item.get("term",item).copy()
            flags = (item.get("needs_research", False), row.pop("needs_research", False))
            check(all(type(v) is bool for v in flags), "INVALID_TERMS", f"Row {number}: needs_research must be boolean")
            for k in ("owner","authority_tier","target_lock","version","occurrences_by_batch","change_history"):
                row.pop(k,None)
            op = row.pop("op", "add" if args.add else "update" if args.update else None)
            op = item.get("op") or op
            if op == "upsert" and args.add:
                op = "add"
            replace = item.get("replace_source_variants",row.pop("replace_source_variants",False))
            check(type(replace) is bool,"INVALID_TERMS","Expected boolean replace_source_variants")
            if replace:
                check(op=="update" and "source_variants" in row,"INVALID_TERMS","Supply source_variants on update")
            variants = row.get("source_variants",[])
            check(isinstance(variants,list) and all(isinstance(v,str) and v.strip() for v in variants),
                  "INVALID_TERMS",f"Row {number}: expected source_variants list")
            key, source = row.pop("canonical_id",None), row.pop("source",None)
            matches = [t for t in terms if (t["canonical_id"]==key if key else
                       source in [t["source"], *t.get("source_variants",[])])]
            proposed_target = row.get("target")
            uses_changed = False
            scope = {k:row.pop(k) for k in (*DIMENSIONS,"from_chapter","through_chapter") if k in row}
            if scope.get("edition_id"):
                check(scope["edition_id"] in {ed["edition_id"] for ed in profile["editions"]},"UNKNOWN_EDITION",scope["edition_id"])
            if op=="add":
                if scope and v2:
                    check("uses" not in row and row.get("target"),"INVALID_SCOPE","Supply one interval or uses")
                    scope.setdefault("from_chapter", 1)
                    row["uses"] = [dict(scope,target=row["target"])]
                    row.setdefault("scope","chapter" if scope.get("from_chapter") and scope.get("from_chapter")==scope.get("through_chapter") else "arc")
                else:
                    check(not scope, "SCOPE_NOT_ALLOWED_ON_ADD", f"Row {number}: add first, then update the interval by ID")
                check(isinstance(source, str) and source.strip(), "MISSING_SOURCE", f"Row {number}: source required")
                row["provenance"] = str(row.get("provenance") or "").strip() or "manual_patch"
                check(not matches,"CHECK_NEW_TERM",f"Row {number}: {source} {key}, existing IDs {sorted(owners.get(source,set()) | {t['canonical_id'] for t in matches})}. Update by ID or disambiguate the sense.")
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
                check(not (term.get("locked") or term.get("authority_tier")=="ceo_locked"
                           or term.get("target_lock")=="ceo_lock"),"LOCKED_TERM",term["canonical_id"])
                if key and source:
                    check(source in [term["source"],*term.get("source_variants",[])],"SOURCE_MISMATCH",source)
                if scope:
                    check(set(row)=={"target"} or v2 and set(row)=={"target","usage_note"},
                          "SCOPED_TARGET","Supply the scoped target and optionally its v2 usage_note")
                    previous_uses = term.get("uses", [])
                    set_use(term,dict(scope,**row))
                    row.clear()
                    uses_changed = previous_uses != term["uses"]
            check(v2 and op=="add" or "uses" not in row,"USE_INTERVAL","Set one interval per instruction")
            check(not any(x is None for x in scope.values()),"INVALID_SCOPE","Omit unused bounds")
            if op=="add" and "senses" not in row:
                row=_normalize_adopted_term({**row,"source":source,"canonical_id":term["canonical_id"]},len(terms)-1)
            if row.get("category")=="place":
                row["category"]="location.general"
            elif row.get("category")=="character":
                row["category"]="character.name"
            cid = term["canonical_id"]
            previous = term.get("target")
            if op=="update" and "source_variants" in row and not replace:
                row["source_variants"] = list(dict.fromkeys([*term.get("source_variants",[]),*variants]))
            if "source_variants" in row:
                row["source_variants"] = [v for v in row["source_variants"] if v != term["source"]]
            if replace:
                for alias in term.get("source_variants",[]):
                    if alias not in variants and alias != term["source"]:
                        owners[alias].discard(cid)
            for alias in [term["source"], *row.get("source_variants",term.get("source_variants",[]))]:
                ids = owners.setdefault(alias,set())
                if cid not in ids and ids:
                    others = [t for t in terms if t["canonical_id"] in ids]
                    meanings = _meanings(row)
                    distinct = key and meanings and all(t["source"]==alias==source and _meanings(t)
                                                        and meanings.isdisjoint(_meanings(t)) for t in others)
                    if key and alias != source and row.get("decision_status")=="branch_c_watchlist" and row.get("negative_guards"):
                        distinct = all(t["source"] not in (alias,source) and t.get("decision_status")=="branch_c_watchlist"
                                       and t.get("negative_guards") and t["negative_guards"]!=row["negative_guards"] for t in others)
                    check(distinct,"CHECK_NEW_TERM",f"Row {number}: {alias} in {sorted(ids)}. Update by ID or separate meanings.")
                ids.add(cid)
            term.update(row)
            if term.get("decision_status", "approved") == "approved":
                check(not any(flags), "NEEDS_RESEARCH", f"Row {number} ({cid}): resolve research before approval")
                touched = "remark" in row or "decision_status" in row or uses_changed or previous != term.get("target")
                if touched and has_unresolved_remark(term.get("remark")):
                    warnings.append(f"{cid}: check possible open research in remark")
            if proposed_target is not None and re.search(
                    r"[(（][^()（）]*(?:\bnick(?:name)?\b|source typo|biệt danh|tinh hồn|ghi chú|fan name)[^()（）]*[)）]",
                    str(proposed_target), re.I):
                warnings.append(f"{cid}: check possible editorial note in target")
            if previous and previous != term["target"]:
                renamed[cid] = previous
                if "senses" not in row:
                    sync_name(term,previous)
            if any(re.search(r"(?<!\d)/(?!\d)", str(label)) for label in (term.get("target"), proposed_target)):
                warnings.append(f"{cid}: check alternatives in target")
            check(isinstance(term.get("target"),str) and term["target"].strip(),"EMPTY_TARGET","Research before approval")
            changed.append(term["canonical_id"])
        check(len({t["canonical_id"] for t in terms})==len(terms),"DUPLICATE_ID",str(path))
        doc["updated_at"]=cm.utc_now_iso()
        errors = validate_master(workspace,nd,doc)
        check(not errors,"INVALID_GLOSSARY",str(errors[:3]))
        stored = doc
        if v2:
            from core.workflow.helpers.batch import _dump_one_record_per_line_json_bytes
            stored = dict(doc,terms=[sparse(t) for t in terms])
            current = set(changed)
            groups = {}
            for t in terms:
                if t["decision_status"]!="deprecated":
                    groups.setdefault(t["target"],[]).append(t)
            for t in terms:
                cid = t["canonical_id"]
                if cid in current and t["decision_status"]!="deprecated":
                    for other in groups[t["target"]]:
                        if other is not t and overlap(t,other):
                            warnings.append(f"DUPLICATE_TARGET_WARNING {cid} / {other['canonical_id']}")
            data = _dump_one_record_per_line_json_bytes(stored)
        else:
            data = cm.dump_json_bytes(doc)
        if not args.check_only:
            cm.commit_files(nd,nd/"history",operation="term",targets=[(path,data)],expected_before={path:sha})
            check(cm.read_json_file(path)==stored,"READBACK_FAILED",str(path))
        related = _find_related_compound_review_candidates(terms,{t["source"] for t in terms if t["canonical_id"] in changed})
        for cid,old in renamed.items():
            for t in terms:
                fields = [k for k in ("senses","remark","source_context_short","target","uses")
                          if old in str(t.get(k,""))]
                if t["canonical_id"]==cid and t.get("decision_status","").startswith("branch_"):
                    fields.append("decision_status")
                if fields:
                    warnings.append(f"{cid} → {t['canonical_id']} {t['source']}: check {', '.join(fields)}")
        return dict(warning_count=len(set(warnings)),changed_count=len(set(changed)),related_count=len(related),warnings=list(dict.fromkeys(warnings)),written=not args.check_only,related=related,terms=[t for t in terms if t["canonical_id"] in changed])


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
                if "after" in row:
                    row.setdefault("replacement",row["after"])
                if "before" in row:
                    row.update(expected_before=row["before"],replacement=row.get("after"))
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
        changed_readers = {}
        for path,scope in files.items():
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
                    changeset.extend(changes(old,after[num]))
                    if not (args.draft or args.reader or args.check_only):
                        changed_readers.setdefault(path.parent, set()).add(num)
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
        return dict(after_sha=cm.sha256_bytes(result) if len(files)==1 else None,draft=bool(args.draft),changes=len(changeset),affected_chapters=sorted({e["chapter_id"] for e in changeset}),
                    outputs=[str(p) for p,_ in targets],written=bool(targets and not args.check_only),
                    preview=changeset if args.check_only else [], **export_warnings(nd, changed_readers))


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
        if name!="bulk-replace":
            sp.add_argument("--patch-file",help="Approved JSON/JSONL. term: new_term → add, adjust_master → update. Use source, target, category and gender. Aliases merge unless replace_source_variants is true.")
            sp.add_argument("--stdin",action="store_true",help="UTF-8 JSON object or list")
        if name=="relation":
            continue
        if name=="term":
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
    return cm.EXIT_OK, result, bool(args.json)


def main(argv=None):
    return cm.run_cli_main(_dispatch,argv)


if __name__=="__main__":
    raise SystemExit(main())

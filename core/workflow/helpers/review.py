"""Review actual text. Human decisions and independent reading take place in conversation."""
from __future__ import annotations

from core.workflow.helpers.terms import compact_term, review_terms, old_names, target_context
from core.workflow.adapters._base import term_matches_in_text
import re
import difflib
import json
from uuid import uuid4
from core.workflow.helpers import _common as cm


from core.workflow.helpers.terms import scoped_notes, relations_for, validate_master, _fold_for_lang

def require(ok, detail):
    if not ok:
        raise cm.UNTWError(cm.EXIT_CONFLICT, "REVIEW_CONFLICT", detail)


def export_warnings(nd, changed):
    """Advise once after a real Reader write, including cross-batch exports."""
    if not changed:
        return {}
    def present(root):
        try:
            folder = cm.assert_no_junction_escape(root/"exports", root)
            return folder.is_dir() and any(p.name.lower() not in {".gitkeep", "desktop.ini", ".ds_store"}
                                           for p in folder.iterdir())
        except (OSError, cm.UNTWError):
            return True  # A committed edit must not fail on unreadable export metadata.
    from itertools import groupby
    def ranges(nums):
        for _, group in groupby(enumerate(sorted(nums)), lambda pair: pair[1] - pair[0]):
            ids = [i for _, i in group]
            yield f"C{ids[0]}" if len(ids) == 1 else f"C{ids[0]}–{ids[-1]}"
    shared = present(nd)
    affected = [f"{bd.name} " + ", ".join(ranges(nums))
                for bd, nums in changed.items() if shared or present(bd)]
    return {"warnings": ["Exports may be stale. Re-export before sharing: " + " / ".join(affected)]} if affected else {}


def changes(old, new):
    """Use whole physical lines, including line endings and empty lines."""
    a, b = [[line.decode() for line in part.raw_bytes.splitlines(True)] for part in (old, new)]
    for tag, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            yield dict(chapter_id=old.chapter_num, before="".join(a[i:j]), after="".join(b[k:m]),
                       before_line=old.start_line+i, after_line=new.start_line+k)


def _sliced_chapters(scenes):
    return sorted(num for num, scene in scenes.items() if scene.get("source_sliced") or scene.get("target_sliced"))


def compact_scene(scene, changes):
    """Keep one continuous envelope. Exact coordinates always refer to the original files."""
    import bisect, math
    if sum(len(scene[k].encode()) for k in ("source","target")) <= 16*1024:
        return
    src, dst = [scene[k].splitlines(True) for k in ("source","target")]
    si, di = [[i for i,line in enumerate(lines) if line.strip()] for lines in (src,dst)]
    if not di or not si:
        return
    positions = set()
    for change in changes:
        first = change.get("after_line",change.get("line")) - scene["target_line"]
        count = max(1,len(change.get("after","").splitlines()))
        positions.update(range(first,first+count))
    if not positions or len(positions.intersection(di)) >= .6*len(di):
        return
    lo = min(len(di)-1,bisect.bisect_left(di,min(positions)))
    hi = min(len(di)-1,bisect.bisect_left(di,max(positions)))
    pad = max(15, math.ceil(len(si)*.2))
    scale = len(si)/len(di)
    for key,lines,idx,start,end in (
        ("source",src,si,int(lo*scale)-pad,math.ceil((hi+1)*scale)+pad),
        ("target",dst,di,lo-6,hi+6)):
        first = idx[start] if start>0 else 0
        stop = idx[end+1] if end+1<len(idx) else len(lines)
        scene[key] = "".join(lines[first:stop])
        scene[key+"_line"] += first
        line = scene[key+"_line"]
        scene[key+"_line_range"] = [line,line+stop-first-1]
        scene[key+"_sliced"] = first>0 or stop<len(lines)



def _reading_sources(items, scenes, before, evidence=None):
    """Anchor to the unsliced chapter. Never infer a precise translation after a split."""
    import bisect
    shifted = {x["chapter_id"] for x in items if "before" in x and
               len(x["before"].splitlines()) != len(x["after"].splitlines())}
    views = {}
    for n, scene in scenes.items():
        src, dst = (scene[k].splitlines() for k in ("source","target"))
        a,b = ([i for i,x in enumerate(ls) if x.strip()] for ls in (src,dst))
        views[n] = src, a, b, len(src)==len(dst) and a==b and len(dst)==len(before[n].raw_bytes.splitlines())
    out = []
    for item in items:
        n = item["chapter_id"]
        scene = scenes[n]
        src,a,b,aligned = views[n]
        k = item.get("after_line",item.get("line")) - scene["target_line"]
        value = item.get("keep",item.get("after",""))
        width = max(1,len(value.splitlines()))
        exact = (aligned and n not in shifted and 0<=k<len(src) and src[k].strip() and value.strip()
                 and (("keep" in item) or (item["before_line"]-before[n].start_line==k
                 and len(item["before"].splitlines())==width and item["before"].strip())))
        if exact and max(len(value),len(src[k])) <= 12*max(1,min(len(value),len(src[k]))):
            if evidence is not None:
                evidence.setdefault(n, []).extend(src[k:k+width])
            out.append("Source [L%d]: "%(scene["source_line"]+k)+"\n".join(src[k:k+width]))
        else:
            rank = int(bisect.bisect_left(b,k)*len(a)/max(1,len(b)))
            near = a[max(0,rank-2):rank+width+2]
            if evidence is not None:
                evidence.setdefault(n, []).extend(src[j] for j in near)
            out.append("[ESTIMATED SOURCE] "+" ".join(f"[L{scene['source_line']+j}] {src[j]}" for j in near))
    return out


def review_text(packet, sources=None):
    """Keep the ordered material, including repeated anchors and real blank lines."""
    rows = []
    for item in packet["items"]:
        n = item["chapter_id"]
        if "keep" in item:
            text = item["keep"]
            require("line" in item and isinstance(text,str) and text != "", "Missing KEEP anchor or text")
            rows.append(f"[KEEP C{n} L{item['line']}]\n"+(text if text.strip() else "[EMPTY LINE]"+text))
        else:
            require(all(k in item for k in ("before","after","before_line","after_line")), "Incomplete review item")
            rows.append(f"[CHANGE C{n} L{item['before_line']} -> L{item['after_line']}]\n"
                        + "Before: " + (item["before"] or "[INSERTION]") + "\nAfter: " + (item["after"] or "[DELETED]"))
    # Compare the actual ordered rendering, including duplicate physical anchors.
    expected = [f"[KEEP C{x['chapter_id']} L{x['line']}]\n"
                + ("" if x["keep"].strip() else "[EMPTY LINE]") + x["keep"]
                for x in packet["items"] if "keep" in x]
    require([row for row in rows if row.startswith("[KEEP ")] == expected, "Incomplete KEEP review")
    if sources is not None:
        rows = [row+"\n"+anchor for row,anchor in zip(rows,sources,strict=True)]
        packet = dict(packet,chapters={n:{k:v for k,v in scene.items() if k not in ("source","target")}
                                      for n,scene in packet["chapters"].items()})
    return "\n".join(rows)+"\n"+cm.scene_text(packet)


def qa_term(term):
    keys = ("canonical_id","source","source_variants","target","uses","past_clues","gender","decision_status",
            "senses","remark","negative_guards","pronouns","address_notes","exceptions","ordinary_senses_note",
            "condition","context_condition","source_context_short","nicknames","voice","usage_note","locked")
    result = {k:term[k] for k in keys if term.get(k)}
    # Keep unrelated clauses and flag mixed evidence for a clean source check.
    remark = result.get("remark")
    if isinstance(remark, str) and "[deep qa]" in remark.casefold():
        result["remark"] = re.sub(r"\[Deep QA\][^|\r\n]*", "[check neutral source] ", remark, flags=re.I).rstrip()
    if result.get("gender") in ("unknown","not_applicable"):
        result.pop("gender")
    if result.get("decision_status")=="approved":
        result.pop("decision_status")
    senses = result.get("senses",[])
    if (len(senses)==1 and senses[0].get("meaning")==term["target"] and senses[0].get("usage_type") in ("proper","proper_noun")
            and not (term.get("uses") or term.get("usage_note") or term.get("locked") or term.get("voice"))):
        result.pop("senses")
    return result


def _prepare_scenes(nd, master, state, profile, items, scenes, before, notes, evidence, source=None):
    """Select against the delivered scene and real evidence, never the formatted anchor labels."""
    from collections import defaultdict
    rows = defaultdict(list)
    for item in items:
        rows[item["chapter_id"]].append(item)
    terms, edition = master["terms"], state.get("edition_id")
    shared, indices = [], {}
    for num, scene in scenes.items():
        scene["exceptions"] = scoped_notes(notes, state, [num])
        scene["baseline_line"] = before[num].start_line
        changes = rows[num]
        # Match CAST on the complete chapter. Compact only the material delivered to QA.
        full_source, full_target = scene["source"], scene["target"]
        if evidence is not None:
            compact_scene(scene, changes)
        src = "\n".join([scene["source"], *(evidence or {}).get(num, [])])
        dst = "\n".join([scene["target"], *(x[k] for x in changes for k in ("before","after","keep") if k in x)])
        linked = set()
        if master.get("schema_version") == 2:
            previous = (source or {}).get(num-1)
            tail = previous.raw_bytes.decode()[-1600:] if previous else ""
            relations = relations_for(nd, terms, edition, [num], full_source+"\n"+full_target+"\n"+dst, tail)
            if relations:
                scene["relations"] = relations
                linked = {cid for edge in relations for side in ("from","to") for cid in edge[side].get("ids",[])}
        active = list(review_terms(terms, edition, num))
        names = target_context(active, dst, profile)
        refs = []
        for term in active:
            bound = term.get("canonical_id") in linked
            if not (bound or any(term_matches_in_text(v, src) for v in [term["source"], *term.get("source_variants",[])] if v)
                    or any(term_matches_in_text(_fold_for_lang(v, names[1]), names[0]) for v in [term["target"], *(u["target"] for u in term.get("uses",[]))] if v)
                    or any(old_names(term, dst, names))):
                continue
            row = qa_term(compact_term(term, linked=bound))
            key = json.dumps(row, ensure_ascii=False, sort_keys=True)
            if key not in indices:
                indices[key] = len(shared)
                shared.append(row)
            refs.append(indices[key])
        scene["terms"] = refs
    return shared


QA_ITEMS = 250
QA_READING_BYTES = 320_000


def _review_groups(packet, sources):
    """Greedy whole chapters. Measure exactly what is rendered, including shared terms and KEEP."""
    chapters, items = packet["chapters"], packet["items"]
    if not chapters:
        return [(packet, sources)]
    if sources is not None:
        require(len(sources) == len(items), "Missing review evidence")
    def subset(selected):
        indexes = [i for i, item in enumerate(items) if item["chapter_id"] in selected]
        return (dict(packet, chapters=selected, items=[items[i] for i in indexes]),
                None if sources is None else [sources[i] for i in indexes])
    groups, current = [], {}
    for num, scene in chapters.items():
        trial = {**current, num: scene}
        if current:
            view, anchors = subset(trial)
            if len(view["items"]) > QA_ITEMS or len(review_text(view, anchors).encode()) > QA_READING_BYTES:
                groups.append(subset(current))
                trial = {num: scene}
        current = trial
    groups.append(subset(current))
    return groups


def _write_review(out, packet, sources):
    groups = _review_groups(packet, sources)
    summary, files = [], []
    for i, (view, anchors) in enumerate(groups, 1):
        folder = out if len(groups)==1 else out / f"qa_{i:03d}"
        if folder != out:
            folder.mkdir()
        body = review_text(view, anchors).encode()
        paths = cm.read_parts(folder, body)
        files.extend(paths)
        count = len(view["items"])
        summary.append(dict(chapters=list(view["chapters"]), items=count, reading_bytes=len(body),
                            oversized_chapter=count>QA_ITEMS or len(body)>QA_READING_BYTES,
                            read_parts=paths))
    return files, summary


def independent_items(before, after, source, scope, keep):
    require(list(before) == list(after), "Reader chapter order or coverage changed")
    require(all(n in before and n in source for n in scope), "Missing Reader/source chapter")
    items, scenes = [], {}
    for n, old in before.items():
        new = after[n]
        if n not in scope:
            require(old.raw_bytes == new.raw_bytes, f"Change outside scope C{n}")
            continue
        require(not old.body_text.strip() or new.body_text.strip(), f"Missing body C{n}")
        items.extend(changes(old, new))
    for row in keep:
        require(isinstance(row,dict) and type(row.get("chapter_id")) is int and type(row.get("line")) is int, "KEEP needs chapter_id and physical line")
        n = row["chapter_id"]
        require(n in scope, f"KEEP outside scope C{n}")
        sl = after[n]
        lines = [line.decode() for line in sl.raw_bytes.splitlines(True)]
        idx = row["line"] - sl.start_line
        if "text" in row and (not 0<=idx<len(lines) or lines[idx].rstrip("\r\n")!=row["text"]):
            matches = [i for i,line in enumerate(lines) if line.rstrip("\r\n")==row["text"] and line.strip()]
            require(len(matches)==1, f"Ambiguous or missing KEEP at C{n}")
            idx = matches[0]
        require(0 <= idx < len(lines) and lines[idx].rstrip("\r\n") == row.get("text", lines[idx].rstrip("\r\n")),
                f"Reopen KEEP at C{n} L{row['line']}")
        # Only coordinates and original material cross the review boundary.
        items.append(dict(chapter_id=n, line=sl.start_line+idx, keep=lines[idx]))
    for item in items:
        n = item["chapter_id"]
        if n not in scenes:
            scenes[n] = dict(source=source[n].raw_bytes.decode(), source_line=source[n].start_line,
                             target=after[n].raw_bytes.decode(), target_line=after[n].start_line)
    return items, scenes





def run(workspace, args):
    nd = cm.get_novel_dir(workspace, args.novel)
    bd = cm.get_batch_dir(nd, args.batch)
    with cm.novel_commit_lock(nd):
        return process(workspace, args, nd, bd)


def process(workspace, args, nd, bd):
    def path(name):
        return cm.assert_no_junction_escape(bd / name, nd)

    profile = cm.load_novel_profile(workspace, nd)
    bp = path("BATCH_STATE.json")
    state_sha = cm.sha256_file(bp) if bp.exists() else None
    state = cm.read_json_file(bp) if state_sha else {}
    require(state.get("novel_id", nd.name)==nd.name and state.get("batch_id", bd.name)==bd.name, "Wrong project or batch")
    cur, raw, src = path("Reader_CURRENT.txt"), path("RAW0.txt"), path("SOURCE_CLEAN.txt")
    draft, meta = path("staging/W4.txt"), path("staging/W4.json")
    if not cur.exists() and cm.reader_interrupted(bd, state):
        raise cm.UNTWError(cm.EXIT_CONFLICT, "READER_MISSING", f"Check Drive copies before using RAW0: {cur}")
    base = cur if cur.exists() else raw
    original = cm.read_bytes_strict(base)
    before = cm.indexed_chapters(original, profile)
    source_data = cm.read_bytes_strict(src)
    source = cm.indexed_chapters(source_data, profile, "source")
    basis = dict(base=base.name, sha=cm.sha256_bytes(original), source_sha=cm.sha256_bytes(source_data))
    if args.subcommand == "begin-w4":
        resume = getattr(args, "reopen", False)
        retained, expected, previous = [], {draft:None, meta:None}, {}
        if resume:
            # Keep both files together so the user can reconcile the old draft.
            archive = path(f"staging/interrupted_{uuid4().hex}")
            for existing in (draft, meta):
                data = cm.read_bytes_strict(existing)
                saved = archive / existing.name
                expected.update({existing:cm.sha256_bytes(data), saved:None})
                retained.append((saved, data))
            previous = cm.read_json_file(meta)
        else:
            require(not (draft.exists() or meta.exists()), "Resume staging/W4.txt or use --reopen after comparing the changed basis")
        scope = cm.parse_chapter_selection(args.chapters) if args.chapters else previous.get("chapters",list(before))
        require(scope and all(n in before and n in source for n in scope), "Missing chapter in source or Reader")
        require(base == cur or set(scope) == set(before), "First Reader requires the full received scope")
        cm.commit_files(nd, bd / "history", operation="begin-w4",
            batch_id=bd.name, targets=retained+[(draft, original), (meta, cm.dump_json_bytes(dict(**basis, chapters=scope)))],
            create_only=not resume, expected_before={**expected, bp:state_sha, base: basis["sha"], src: basis["source_sha"]})
        return {"draft": str(draft), "must_read": [base.name, src.name, "staging/W4.txt"], "chapters": scope, "base": base.name, "earlier_draft":str(archive) if resume else None}
    meta_sha = cm.sha256_file(meta)
    info = cm.read_json_file(meta)
    require(all(info[key] == value for key, value in basis.items()),
            "Reader or source changed. Preserve draft, compare intervening changes and reopen from the current text.")
    scope = info["chapters"]
    candidate = cm.read_bytes_strict(draft)
    digest = cm.sha256_bytes(candidate)
    after = cm.indexed_chapters(candidate, profile)
    require(original[:next(iter(before.values())).start_byte] == candidate[:next(iter(after.values())).start_byte],
            "Unexpected change before first heading")
    keeps = cm.read_json_file(cm.check_input_path(args.keep, workspace, novel_id=nd.name)) if getattr(args, "keep", None) else []
    require(isinstance(keeps,list), "--keep expects a JSON array")
    items, scenes = independent_items(before, after, source, scope, keeps)
    if args.subcommand == "build-review-pkg":
        # Filter only after validating the entire draft and all KEEP entries.
        required = sorted(scenes)
        if getattr(args,"chapters",None):
            selected = set(cm.parse_chapter_selection(args.chapters))
            require(selected and selected.issubset(scope), "Review selection outside scope")
            items = [row for row in items if row["chapter_id"] in selected]
            scenes = {n:v for n,v in scenes.items() if n in selected}
        evidence = None if getattr(args, "full_scenes", False) else {}
        sources = None if evidence is None else _reading_sources(items, scenes, before, evidence)
        out = cm.new_output(args.out_dir, bd / "staging", workspace, novel_id=nd.name)
        require(not out.exists(), "Use a fresh review output directory")
        master_path = cm.assert_no_junction_escape(nd/"MASTER_GLOSSARY.json", nd)
        master = cm.read_json_file(master_path) if master_path.exists() else {"terms":[]}
        names = ["MASTER_GLOSSARY.json","CANON_STYLE.md","DOMAIN_ERRORS_AND_LORE.md","NEGATIVE_KEEP.jsonl"]
        if master.get("schema_version")==2:
            errors = validate_master(workspace, nd, master)
            require(not errors, str(errors[:1]))
            names.append("CAST_RELATIONS.json")
        knowledge = [str(nd / name) for name in names if (nd/name).is_file()]
        notes = scoped_notes(cm.read_negative_keep(workspace,nd),state,scenes.keys())
        shared = _prepare_scenes(nd, master, state, profile, items, scenes, before, notes, evidence, source)
        packet = dict(items=items, chapters=scenes, shared_terms=shared, knowledge=knowledge,
                      source=str(src), target=str(draft), baseline=str(base),
                      profile=str(nd/"NOVEL_PROFILE.json"), edition=state.get("edition_id"))
        if state.get("sample_guidance"):
            packet["sample_guidance"] = state["sample_guidance"]
        if raw.exists():
            packet["raw0"] = str(raw)
        text = json.dumps(packet,ensure_ascii=False,separators=(",",":"),allow_nan=False)
        data = text.encode()
        out.mkdir(parents=True)
        cm.atomic_write_bytes(out / "independent.json", data, expected_before=None)
        files, groups = _write_review(out, packet, sources)
        if not getattr(args,"json",True):
            for item in items[:5]:
                if "after" not in item:
                    continue
                a,b = item["before"],item["after"]
                i = next((k for k,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
                print(f'C{item["chapter_id"]} L{item["after_line"]}', a[max(i-20,0):i+50].strip(), "→", b[max(i-20,0):i+50].strip())
        spacing = cm.paragraph_spacing(profile, (
            (num, source[num].raw_bytes.decode(), after[num].raw_bytes.decode()) for num in scope))
        return {**spacing, "output":str(out), "size_bytes":len(data), "text_chars":len(text), "changes":sum("after" in x for x in items),
                "keep":sum("keep" in x for x in items), "required_chapters":required,
                "sliced_chapters":_sliced_chapters(scenes),
                "included_chapters":sorted(scenes), "remaining_chapters":sorted(set(required)-set(scenes)),
                "candidate_sha":digest,"qa_input_rule":"Delta only: candidate_sha and chapter/line list. Review the neutral packet.",
                "read_parts":files,"review_groups":groups,"independent_work_needed":bool(required)}
    require(args.accept == digest, "Draft changed since presentation. Review affected text and ask about the new result.")
    targets = []
    if state:
        if base == raw or state.get("reader_status") == "draft":
            require(set(scope)==set(before), "First Reader requires the full draft")
        state.pop("reader_status",None)
        state["stage"]="W5"
        state["updated_at"]=cm.utc_now_iso()
        targets.append((bp, cm.dump_json_bytes(state)))
    if base != cur or candidate != original:
        targets.append((cur, candidate))
    targets.extend([(draft, None), (meta, None)])
    cm.commit_files(nd, bd/"history", operation="accept-w4", batch_id=bd.name,
        targets=targets, expected_before={bp:state_sha, meta:meta_sha, cur:basis["sha"] if base==cur else None, base:basis["sha"],
                                        draft:digest, src:basis["source_sha"]})
    require(cm.read_bytes_strict(cur) == candidate, "Check Reader after write")
    alerts = {}
    if base == cur and candidate != original:
        alerts = export_warnings(nd, {bd: {i["chapter_id"] for i in items if "after" in i}})
    if getattr(args, "reason", None):
        alerts.setdefault("warnings", []).append("--reason ignored. Only the reviewed draft SHA was accepted.")
    return {"reader":str(cur), "chapters":scope, "changes":len(items), **alerts}

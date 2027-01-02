"""Review actual text. Human decisions and independent reading take place in conversation."""
from __future__ import annotations

from core.workflow.helpers.terms import compact_term, review_terms, old_names, target_context
from core.workflow.helpers.terms import term_matches_in_text
import re
import difflib
import json
import unicodedata
from uuid import uuid4
from core.workflow.helpers.terms import load_cast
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
            return folder.is_dir() and any(p.suffix.lower() in {".txt",".epub",".zip",".md"} and p.is_file()
                                           for p in folder.rglob("*"))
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



def _reading_sources(items, scenes, before, evidence=None, *, verify=False):
    """Anchor to the unsliced chapter. Never infer a precise translation after a split."""
    import bisect
    shifted = {x["chapter_id"] for x in items if "before" in x and
               len(x["before"].splitlines()) != len(x["after"].splitlines())}
    views = {}
    for n, scene in scenes.items():
        src, dst = (scene[k].splitlines() for k in ("source","target"))
        a,b = ([i for i,x in enumerate(ls) if x.strip()] for ls in (src,dst))
        views[n] = src, a, b, len(src)==len(dst) and a==b and len(dst)==len(before[n].raw_bytes.splitlines())
    from collections import Counter
    repeats = Counter((x["before"],x["after"]) for x in items if "before" in x)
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
            if verify:
                excerpt = context_lines(src, [(k,width)], scene["source_line"], 2)
                out.append("Source " + " ".join(f"[L{i}] {v}" for i,v in excerpt))
                continue
            excerpt = context_lines(src, [(k,width)], scene["source_line"], 2)
            if evidence is not None:
                evidence.setdefault(n, []).extend(v for _, v in excerpt)
            start = scene["source_line"]+k
            anchor = f"Source [L{start}]: " + "\n".join(src[k:k+width])
            if "keep" in item or repeats[item["before"],item["after"]] == 1:
                nearby = " ".join(f"[L{i}] {v}" for i,v in excerpt if not start <= i < start+width)
                if nearby:
                    anchor += "\nContext: " + nearby
            out.append(anchor)
        else:
            rank = int(bisect.bisect_left(b,k)*len(a)/max(1,len(b)))
            near = a[max(0,rank-5):rank+width+5]
            if evidence is not None:
                evidence.setdefault(n, []).extend(src[j] for j in near)
                out.append([(scene["source_line"]+j,src[j]) for j in near])
                continue
            out.append("[ESTIMATED SOURCE] "+" ".join(f"[L{scene['source_line']+j}] {src[j]}" for j in near))
    return out


def sample_hits(hit):
    lines = hit["lines"]
    if len(lines) <= 25:
        return hit
    mid = len(lines)//2
    return dict(before=hit["before"], after=hit["after"], total_hits=len(lines),
                sample_lines=lines[:3]+lines[mid-2:mid+2]+lines[-3:])


def review_text(packet, sources=None):
    """Keep the ordered material, including repeated anchors and real blank lines."""
    from collections import Counter
    mech_counts = Counter((item["before"], item["after"]) for item in packet["items"]
                          if "keep" not in item and "before" in item and "after" in item)
    mech_grouped = {k: [] for k, cnt in mech_counts.items() if cnt >= 2}
    rows, rendered_keeps, shown = [], [], set()
    if "candidate_sha" in packet:
        packet = packet.copy()
        rows.append("candidate_sha: " + packet.pop("candidate_sha"))
    estimated = {}
    if re.fullmatch(r"[0-9a-f]{64}", str(packet.get("baseline",""))):
        rows.append("Delta baseline = prior candidate SHA. Net report and mark use original text. "
                    "Unchanged KEEP stays on the mark unless reopened. Family hits match exact edits, not all senses.")
    for idx, item in enumerate(packet["items"]):
        n = item["chapter_id"]
        anchor = None if sources is None else sources[idx]
        if isinstance(anchor, list):
            estimated.setdefault(n, {}).update(anchor)
            span = f"L{anchor[0][0]}–L{anchor[-1][0]}" if anchor else "empty"
            anchor = f"[ESTIMATED SOURCE] C{n} {span}"
        if "keep" in item:
            shown.add((n, item["line"]))
        elif "after" in item and "after_line" in item:
            shown.update((n, item["after_line"]+i) for i in range(len(item["after"].encode().splitlines())))
        if item.get("checks"):
            rows.append(f"C{n} L{item['after_line']} · " + ", ".join(item["checks"]))
        if "keep" in item:
            text = item["keep"]
            require("line" in item and isinstance(text,str) and text != "", "Missing KEEP anchor or text")
            row = f"[KEEP C{n} L{item['line']}]\n"+(text if text.strip() else "[EMPTY LINE]"+text)
            rendered_keeps.append(row)
            rows.append(row + ("\n" + anchor if anchor is not None else ""))
        else:
            require(all(k in item for k in ("before","after","before_line","after_line")), "Incomplete review item")
            key = (item["before"], item["after"])
            if key in mech_grouped:
                mech_grouped[key].append((f"C{n} L{item['before_line']} -> L{item['after_line']}", anchor))
            else:
                row = (f"[CHANGE C{n} L{item['before_line']} -> L{item['after_line']}]\n"
                       + "Before: " + (item["before"] or "[INSERTION]") + "\nAfter: " + (item["after"] or "[DELETED]"))
                rows.append(row + ("\n" + anchor if anchor is not None else ""))
    for (before_txt, after_txt), entries in mech_grouped.items():
        if not entries:
            continue
        coords = ", ".join(c for c, _ in entries)
        block = (f"[CHANGE x{len(entries)} · {coords}]\n"
                 + "Before: " + (before_txt or "[INSERTION]") + "\nAfter: " + (after_txt or "[DELETED]"))
        if sources is not None:
            block += "\n" + "\n".join(f"{c}: {a}" for c, a in entries if a is not None)
        rows.append(block)
    for n, lines in estimated.items():
        rows.append(f"C{n} · estimated source ranges")
        rows.extend(f"[L{i}] {text}" for i,text in sorted(lines.items()))
    # Compare the actual ordered rendering, including duplicate physical anchors.
    expected = [f"[KEEP C{x['chapter_id']} L{x['line']}]\n"
                + ("" if x["keep"].strip() else "[EMPTY LINE]") + x["keep"]
                for x in packet["items"] if "keep" in x]
    require(rendered_keeps == expected, "Incomplete KEEP review")
    if sources is not None:
        packet = dict(packet,chapters={n:{k:v for k,v in scene.items() if k not in ("source","target")}
                                      for n,scene in packet["chapters"].items()})
    # The chapter set here is the actual independent group. Render shared edges once.
    links = {}
    for n, scene in packet["chapters"].items():
        for edge in scene.get("relations",[]):
            key = json.dumps(edge, ensure_ascii=False, separators=(",",":"), sort_keys=True)
            links.setdefault(key, []).append(str(n))
    rows.extend("C"+",".join(ns)+" · "+edge for edge,ns in links.items())
    packet = dict(packet, chapters={n:{k:v for k,v in scene.items() if k!="relations"} for n,scene in packet["chapters"].items()})
    for n, scene in packet["chapters"].items():
        if isinstance(scene.get("target_context"),list):
            scene["target_context"] = "\n".join(line for line in scene["target_context"]
                if not ((m := re.match(r"\[L(\d+)\]", line)) and (n,int(m[1])) in shown))
    # Only flatten genuinely simple terms. Other fields retain their explicit names.
    def brief(t):
        if (isinstance(t,dict) and t.get("source") and t.get("target")
                and t.keys() <= {"canonical_id","source","target","source_variants","locked","gender"}):
            labels = " / ".join([t["source"], *t.get("source_variants",[])])
            return " · ".join(filter(None,[t.get("canonical_id"), labels+" → "+t["target"],
                                          t.get("gender"), "locked" if t.get("locked") else ""]))
        return t
    if packet.get("shared_terms"):
        packet["shared_terms"] = [brief(t) for t in packet["shared_terms"]]
    # Keep full coordinates in independent.json. Show one family per line.
    families = packet.pop("remaining_in_batch",[])
    if families:
        rows.append("remaining_in_batch:")
        grouped = {}
        for hit in families:
            key=(hit.get("first_chapter"), hit["before"], tuple(map(tuple,hit["lines"])))
            row=grouped.setdefault(key,dict(hit,after=[]))
            if hit["after"] not in row["after"]:
                row["after"].append(hit["after"])
        def common_word(hit):
            return len(hit["lines"])>50 and bool(re.fullmatch(
                r"[A-Za-zÀ-ÖØ-öø-ÿĀ-žƠơƯưẠ-ỹ]+",unicodedata.normalize("NFC",hit["before"]).strip(" \t.,!?;:…“”‘’«»()[]\"\'")))
        for hit in sorted(grouped.values(),key=common_word):
            targets=hit["after"]
            after = targets[0] if len(targets)==1 else targets
            if common_word(hit):
                hit = dict(before=hit["before"], after=after, total_hits=len(hit["lines"]),
                           sample_lines=hit["lines"][:1])
            else:
                hit = sample_hits(dict(hit,after=after))
            rows.append(json.dumps({k:v for k,v in hit.items() if k!="first_chapter"},ensure_ascii=False,separators=(",",":")))
    return "\n".join(rows)+"\n"+cm.scene_text(packet)


def qa_term(term):
    keys = ("canonical_id","source","source_variants","target","uses","past_clues","gender","decision_status",
            "senses","remark","negative_guards","pronouns","address_notes","exceptions","ordinary_senses_note",
            "condition","context_condition","source_context_short","nicknames","voice","usage_note","locked")
    result = {k:term[k] for k in keys if term.get(k)}
    # Keep unrelated clauses and flag mixed evidence for a clean source check.
    for key in ("remark","usage_note"):
        note = result.get(key)
        if isinstance(note, str) and "[deep qa]" in note.casefold():
            result[key] = re.sub(r"\[Deep QA\][^|\r\n]*", "[check neutral source] ", note, flags=re.I).rstrip()
    if result.get("gender") in ("unknown","not_applicable"):
        result.pop("gender")
    if result.get("decision_status")=="approved":
        result.pop("decision_status")
    senses = result.get("senses",[])
    if (len(senses)==1 and senses[0].get("meaning")==term["target"] and senses[0].get("usage_type") in ("proper","proper_noun")
            and senses[0].keys() <= {"sense_id","meaning","usage_type"} and not term.get("uses")):
        result.pop("senses")
    return result


def _prepare_scenes(nd, master, state, profile, items, scenes, before, notes, evidence, source=None, cast=None, anchors=None):
    """Select against the delivered scene and real evidence, never the formatted anchor labels."""
    from collections import defaultdict
    rows = defaultdict(list)
    for item in items:
        rows[item["chapter_id"]].append(item)
    estimated = {id(x) for x,a in zip(items, anchors or ()) if isinstance(a,list)}
    terms, edition = master["terms"], state.get("edition_id")
    shared, indices = [], {}
    for num, scene in scenes.items():
        scene["exceptions"] = scoped_notes(notes, state, [num])
        scene["baseline_line"] = before[num].start_line
        changes = rows[num]
        # Match CAST on the complete chapter. Compact only the material delivered to QA.
        full_source, full_target = scene["source"], scene["target"]
        selected = full_target
        if evidence is not None:
            starts = [(x.get("after_line",x.get("line"))-scene["target_line"],
                       len(x.get("after",x.get("keep","")).splitlines())) for x in changes]
            lines = full_target.splitlines()
            context = context_lines(lines, starts, scene["target_line"], 2)
            wide = [pair for pair,x in zip(starts,changes) if id(x) in estimated]
            if wide:
                context = sorted(set(context + context_lines(lines, wide, scene["target_line"], 4)))
            scene["target_context"] = [f"[L{i}] {text}" for i,text in context]
            selected = "\n".join(text for _,text in context)
            compact_scene(scene, changes)
        src = full_source if evidence is None else "\n".join(evidence.get(num, []))
        dst = "\n".join([selected, *(x[k] for x in changes for k in ("before","after","keep") if k in x)])
        linked = set()
        if master.get("schema_version") == 2:
            previous = (source or {}).get(num-1)
            tail = previous.raw_bytes.decode()[-1600:] if previous else ""
            relations = relations_for(nd, terms, edition, [num], full_source+"\n"+full_target+"\n"+dst, tail, cast=cast)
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
        families = [h for h in packet.get("remaining_in_batch",[]) if h["first_chapter"] in selected]
        return (dict(packet, chapters=selected, items=[items[i] for i in indexes], remaining_in_batch=families),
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


def independent_items(before, after, source, scope, keep, *, delta=False):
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
    resolved = set()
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
        if not delta or (n, idx) not in resolved:
            resolved.add((n, idx))
            items.append(dict(chapter_id=n, line=sl.start_line+idx, keep=lines[idx]))
    for item in items:
        n = item["chapter_id"]
        if n not in scenes:
            scenes[n] = dict(source=source[n].raw_bytes.decode(), source_line=source[n].start_line,
                             target=after[n].raw_bytes.decode(), target_line=after[n].start_line)
    return items, scenes





NEGATION = r'\b(?:not|never|no|không|chưa|chẳng|đừng|jamais|nicht|nunca)\b|[不没未无]'

def _handoff(bd, state):
    from collections import Counter
    stage = cm.assert_no_junction_escape(bd/"staging", bd)
    docs, open_rows = [], []
    manual = state.get("raw0_origin") == "manual"
    for root in (bd, stage):
        if not root.is_dir():
            continue
        for path in sorted(root.iterdir()):
            if "handoff" not in path.name.casefold() and path.name != "W1_NOTES.md":
                continue
            if manual and "w3" in path.name.casefold():
                continue
            if not cm.assert_no_junction_escape(path, bd).is_file():
                continue
            docs.append(str(path))
            if path.suffix.lower() in {".txt",".md"}:
                for number, row in enumerate(cm.read_bytes_strict(path).decode("utf-8-sig", "replace").splitlines(),1):
                    if re.search(r"^\s*[-*]\s*\[ \]|\b(?:open question|unresolved|pending|chưa chốt|còn mở)\b",row,re.I):
                        open_rows.append(dict(file=path.name,line=number,text=row.strip()[:240]))
    kinds = Counter()
    merged = stage/"w3_newterms_merged.json"
    if not manual and state.get("w3_merged_sha") and cm.assert_no_junction_escape(merged,bd).is_file():
        docs.append(str(merged))
        data = cm.read_json_file(merged)
        if isinstance(data,dict):
            for t in data.get("terms",[]) or []:
                kind = t.get("category") or t.get("type") or t.get("kind") if isinstance(t,dict) else None
                kinds[str(kind or "other")] += 1
            for issue in data.get("check",[]) or []:
                if isinstance(issue,dict):
                    for x in issue.get("signals",[]) or []:
                        if isinstance(x,dict):
                            kinds["check/"+str(x.get("check","other"))] += 1
    return dict(handoff_files=docs, w3_newterms_summary=dict(kinds), open_questions=open_rows)


def _reconstruct(original, info, sha, profile):
    """Replay physical-line edits backwards, including exact CRLF and empty lines."""
    mark = info.get("review_mark") or {}
    require(mark.get("sha")==sha and isinstance(mark.get("hunks"),list),
            "Missing or changed review checkpoint. Rebuild the full review.")
    data = original.splitlines(True)
    for item in reversed(mark["hunks"]):
        start = item["before_line"]-1
        end = start+len(item["before"].encode().splitlines(True))
        require(0 <= start <= len(data) and end <= len(data) and b"".join(data[start:end])==item["before"].encode(),
                "Invalid checkpoint hunk")
        data[start:end] = item["after"].encode().splitlines(True)
    restored = b"".join(data)
    require(cm.sha256_bytes(restored)==sha, "Checkpoint mismatch. Rebuild the full review.")
    return cm.indexed_chapters(restored,profile)


def _carry_keeps(before, after, saved):
    """An equal opcode moves a KEEP. A changed or deleted line is now a CHANGE."""
    maps, result = {}, {}
    for row in saved:
        n, line = row["chapter_id"], row["line"]
        require(n in before and type(line) is int, "Invalid KEEP checkpoint")
        if n not in maps:
            a,b = (sl.raw_bytes.splitlines(True) for sl in (before[n],after[n]))
            maps[n] = a,b,difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes()
        a,b,ops = maps[n]
        pos = line-before[n].start_line
        require(0 <= pos < len(a) and a[pos].decode().rstrip("\r\n")==row["text"], f"Stale KEEP C{n} L{line}")
        for tag,i,j,k,m in ops:
            if not i <= pos < j:
                continue
            if tag == "equal":
                at = k+pos-i
                require(not (a.count(a[pos])!=b.count(a[pos]) and
                             ((pos==i and pos and a[pos-1]==a[pos]) or
                              (pos==j-1 and j<len(a) and a[j]==a[pos]))),
                        f"Ambiguous KEEP C{n} L{line}. Rebuild full review.")
                new = after[n].start_line+at
                result[n,new] = dict(chapter_id=n,line=new,keep=b[at].decode())
            break
    return result


def context_lines(lines, starts, origin, pad):
    """Merge overlapping context while retaining physical line coordinates."""
    import bisect
    real = [i for i,t in enumerate(lines) if t.strip()]
    wanted = set()
    for pos,width in starts:
        left = bisect.bisect_left(real,pos)
        right = bisect.bisect_left(real,pos+width)
        wanted.update(real[max(0,left-pad):right+pad])
    return [(origin+i,lines[i]) for i in sorted(wanted)]


def verify_slice(src,target,num,lines):
    s,t = src[num],target[num]
    text = t.raw_bytes.decode().splitlines()
    require(lines and all(t.start_line<=line<t.start_line+len(text) for line in lines), "Line outside requested chapter")
    scene = dict(source=s.raw_bytes.decode(),source_line=s.start_line,target=t.raw_bytes.decode(),target_line=t.start_line)
    anchors = [dict(chapter_id=num,line=line,keep=text[line-t.start_line]) for line in lines]
    excerpts = _reading_sources(anchors,{num:scene},target,verify=True)
    pad = 5 if any(x.startswith("[ESTIMATED") for x in excerpts) else 2
    rows = context_lines(text,[(x-t.start_line,1) for x in lines],t.start_line,pad)
    return dict(chapters={num:dict(source_evidence=excerpts,
                                 target_context=[f"[L{i}] {t}" for i,t in rows])})


def _edit_pairs(items):
    """Observe the combined edit once. All matches need a reader's judgement."""
    from collections import Counter, defaultdict
    pairs, signals = defaultdict(set), []
    for row in items:
        if "before" not in row:
            continue
        n,line = row["chapter_id"], row["after_line"]
        old,new = row["before"],row["after"]
        def flag(kind):
            signals.append(dict(chapter_id=n,line=line,check=kind))
        if re.findall(r"\d+(?:[.,]\d+)*\s*\w*",old)!=re.findall(r"\d+(?:[.,]\d+)*\s*\w*",new):
            flag("numbers or units")
        if re.findall(r'[“”‘’«»「」『』()【】\[\]{}"]',old)!=re.findall(r'[“”‘’«»「」『』()【】\[\]{}"]',new):
            flag("quotes or brackets")
        if len(old.splitlines())!=len(new.splitlines()):
            flag("layout")
        if re.findall(NEGATION,old,re.I)!=re.findall(NEGATION,new,re.I):
            flag("negation")
        # Token-level edits expose dropped phrases even inside a long line or adjacent to a replacement.
        tokenize = lambda s: re.findall(r"[\u3400-\u9fff]|[^\W\u3400-\u9fff]+|\s+|[^\w\s]|_",s)
        a,b = tokenize(old),tokenize(new)
        merged_ops = []
        for tag,i,j,k,m in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
            if tag == "equal":
                seg = "".join(a[i:j])
                if merged_ops and merged_ops[-1][0] != "equal" and not seg.strip() and "\n" not in seg and "\r" not in seg:
                    merged_ops.append(("ws", i, j, k, m))
                else:
                    merged_ops.append(("equal", i, j, k, m))
            elif len(merged_ops) >= 2 and merged_ops[-1][0] == "ws":
                _, pi, _, pk, _ = merged_ops[-2]
                merged_ops[-2:] = [("replace", pi, j, pk, m)]
            else:
                merged_ops.append((tag, i, j, k, m))
        for tag,i,j,k,m in merged_ops:
            if tag in ("equal", "ws"):
                continue
            x,y = "".join(a[i:j]).strip(),"".join(b[k:m]).strip()
            x_toks = [t for t in a[i:j] if any(c.isalnum() for c in t)]
            y_toks = [t for t in b[k:m] if any(c.isalnum() for c in t)]
            if x_toks and (not y_toks or (len(x_toks) >= len(y_toks) + 2 and len(x_toks) >= 2 * len(y_toks))):
                flag("deleted phrase")
            if x and x.casefold()!=y.casefold() and any(c.isalpha() for c in x):
                pairs[x,y].add((n,line))
            elif tag == "insert" and not x and y_toks and len(y_toks) <= 2:
                raw_y = "".join(b[k:m])
                if "\n" not in raw_y and "\r" not in raw_y:
                    if raw_y.endswith((" ", "\t")) and j < len(a) and any(c.isalpha() for c in a[j]):
                        pairs[a[j], (raw_y + a[j]).strip()].add((n, line))
                    elif raw_y.startswith((" ", "\t")) and i > 0 and any(c.isalpha() for c in a[i - 1]):
                        pairs[a[i - 1], (a[i - 1] + raw_y).strip()].add((n, line))
        dup = r"(?i)(?<!\w)(\w+(?:\s+\w+){0,5})\s+\1(?!\w)"
        if Counter(re.findall(dup,new))-Counter(re.findall(dup,old)):
            flag("new repetition")
    return signals, pairs


def patch_signals(items, after, *, review=False, prior=()):
    """Keep apply-reader's shape. A review family belongs to its first triggering chapter."""
    from collections import defaultdict
    signals, pairs = _edit_pairs(items)
    if prior and items:
        # Recheck the old direction on a revert, or a family explicitly reopened
        # at another occurrence. Never send the entire historical hit list.
        _, previous = _edit_pairs(prior)
        for row in items:
            n = row["chapter_id"]
            line = row.get("after_line",row.get("line"))
            if "keep" in row:
                material = row["keep"].casefold()
                for x,y in previous:
                    if any(t and re.search(r"(?<!\w)"+re.escape(t.casefold())+r"(?!\w)",material) for t in (x,y)):
                        pairs[x,y].add((n,line))
            else:
                start = row["before_line"]
                end = start + len(row["before"].encode().splitlines(True))
                touched = [p for p in prior if p["chapter_id"]==n and
                           p["after_line"] < max(end,start+1) and start < p["after_line"]+
                           max(1,len(p["after"].encode().splitlines(True)))]
                for key in _edit_pairs(touched)[1]:
                    pairs[key].add((n,line))
        # A previously reported form may have been edited at a different occurrence.
        for (x,y),where in list(pairs.items()):
            for a,b in previous:
                if x in (a,b) or y==a:
                    pairs[a,b].update(where)
    if not pairs:
        return signals,[]
    # Index first tokens for a single scan of all chapters, including unchanged ones.
    needles = defaultdict(list)
    token = re.compile(r"[\u3400-\u9fff]|[^\W\u3400-\u9fff]+")
    def _is_latin_word_char(ch):
        return (ch.isalnum() or ch == "_") and not ("\u3400" <= ch <= "\u9fff")
    noise = {"the","a","an","and","or","of","to","in","is","was","và","của","là","đã","đang","mà","thì","ở","với"}
    for old,new in pairs:
        if old.casefold() in noise:
            continue
        first = token.search(old)
        if first:
            needles[first[0].casefold()].append((old,new,first.start()))
    hits = defaultdict(set)
    for n,p in after.items():
        for number,text in enumerate(p.raw_bytes.decode().splitlines(),p.start_line):
            text = text.casefold()
            for m in token.finditer(text):
                for old,new,offset in needles.get(m[0],()):
                    old_cf, new_cf = old.casefold(), new.casefold()
                    pos = m.start() - offset
                    end = pos + len(old_cf)
                    if pos < 0 or not text.startswith(old_cf, pos):
                        continue
                    if _is_latin_word_char(old_cf[0]) and pos > 0 and _is_latin_word_char(text[pos - 1]):
                        continue
                    if _is_latin_word_char(old_cf[-1]) and end < len(text) and _is_latin_word_char(text[end]):
                        continue
                    if new_cf and old_cf in new_cf:
                        # Skip occurrences already embedded inside the replacement phrase.
                        shift = new_cf.find(old_cf)
                        embedded = False
                        while shift != -1:
                            if pos >= shift and text.startswith(new_cf, pos - shift):
                                embedded = True
                                break
                            shift = new_cf.find(old_cf, shift + 1)
                        if embedded:
                            continue
                    hits[old,new].add((n,number))
    result = [dict(before=x,after=y,lines=sorted(v)) for (x,y),v in hits.items()]
    if review:
        for hit in result:
            hit["first_chapter"] = min(pairs[hit["before"],hit["after"]])[0]
    return signals,result


def _safe_snippet(text, pos, before=20, after=50):
    """Slice around pos without cutting inside a word, combining mark, or 《ruby》 block."""
    if not text:
        return ""
    n = len(text)
    lo = max(0, min(pos - before, n))
    hi = max(lo, min(pos + after, n))
    def _is_word(ch):
        return (ch.isalnum() or ch == "_") and not ("\u3400" <= ch <= "\u9fff")
    while lo > 0 and unicodedata.combining(text[lo]):
        lo -= 1
    while lo > 0 and _is_word(text[lo - 1]) and _is_word(text[lo]):
        lo -= 1
    while hi < n and unicodedata.combining(text[hi]):
        hi += 1
    while hi < n and _is_word(text[hi - 1]) and _is_word(text[hi]):
        hi += 1
    for rm in re.finditer(r"｜[^《》\r\n]{1,24}《[^》\r\n]+》|[\u3400-\u9fff]+《[^》\r\n]+》", text):
        if rm.start() < lo < rm.end():
            lo = rm.start()
        if rm.start() < hi < rm.end():
            hi = rm.end()
    return text[lo:hi].strip()



_REPORT_FIELDS = ("chapter_id", "before_line", "after_line")


def _report_key(row):
    key = tuple(row.get(field) for field in _REPORT_FIELDS)
    require(all(type(n) is int and n>0 for n in key), "Use physical line keys from render-report")
    return key


def _reason_index(rows, doc):
    from collections import defaultdict
    pairs = defaultdict(list)
    for key, row in rows.items():
        pairs[row["before"],row["after"]].append(key)
    reasons = {}
    for field in ("notes","group_notes"):
        entries = doc.get(field,[])
        require(isinstance(entries,list), f"{field} must be a list")
        for note in entries:
            require(isinstance(note,dict) and all(isinstance(note.get(k),str) and note[k].strip()
                    for k in ("group","reason")), "Supply a group and a reason")
            if field=="group_notes":
                require(all(isinstance(note.get(k),str) for k in ("before","after")),
                        "Group notes require the exact before/after text")
                keys = pairs.get((note["before"],note["after"]),[])
                require(len(keys)>=2, "Mechanical group requires at least two identical edits")
            else:
                keys = [_report_key(note)]
            for key in keys:
                require(key in rows and key not in reasons, "Unknown or repeated report key")
                require(type(note.get("heavy",False)) is bool, "heavy must be true or false")
                reasons[key] = (note["group"].strip(),note["reason"].strip(),note.get("heavy",False))
    return reasons


def _markdown(text):
    import html
    text = html.escape(text,quote=False)
    return re.sub(r"([\\|*_\x60\[\]])", r"\\\1", text).replace("\r\n","\n").replace("\n","<br>")


def _display_pair(before, after):
    """Align complete words and ruby, then merge overlapping windows in each text."""
    import difflib
    a,b = before.rstrip("\r\n"),after.rstrip("\r\n")
    if a==b:
        return _markdown(a), _markdown(b)
    if not a or not b:
        return tuple("**"+_markdown(t)+"**" if t.strip() else "∅" for t in (a,b))
    token = re.compile(r"[|｜][^|｜《》\n]+《[^》\n]+》|[\u3400-\u9fff]+《[^》\n]+》|[\u3400-\u9fff]|[^\W\u3400-\u9fff]+(?:[\u0300-\u036f]+\w*)*|\s+|.",re.S)
    left,right = token.findall(a),token.findall(b)
    ops = [op for op in difflib.SequenceMatcher(None,left,right,autojunk=False).get_opcodes() if op[0]!="equal"]
    whole = "\n" in a or "\n" in b

    def render(words, side):
        offsets = [0]
        for w in words:
            offsets.append(offsets[-1]+len(w))
        ranges, highlights = [], {}
        for op in ops:
            i,j = op[side:side+2]
            if i<j:
                highlights[i]=j
            if whole or offsets[-1]<=180:
                continue
            lo,hi = i,j
            while lo and offsets[i]-offsets[lo]<60:
                lo-=1
            while hi<len(words) and offsets[hi]-offsets[j]<60:
                hi+=1
            if ranges and lo<=ranges[-1][1]:
                ranges[-1]=(ranges[-1][0],max(hi,ranges[-1][1]))
            else:
                ranges.append((lo,hi))
        parts=[]
        for lo,hi in ranges or [(0,len(words))]:
            if lo:
                parts.append("...")
            i=lo
            while i<hi:
                j=highlights.get(i,i+1)
                value=_markdown("".join(words[i:j]))
                if i in highlights and value.strip():
                    value=re.sub(r"^(\s*)(.*?)(\s*)$",r"\1**\2**\3",value)
                parts.append(value)
                i=j
        if ranges and ranges[-1][1]<len(words):
            parts.append("...")
        return "".join(parts)
    return render(left,1),render(right,3)


def _keep_index(items, notes):
    require(isinstance(notes, list), "keep_notes must be a list")
    anchors = {(x["chapter_id"], x["line"]) for x in items if "keep" in x}
    reasons = {}
    for note in notes:
        require(isinstance(note, dict) and isinstance(note.get("reason"), str) and note["reason"].strip(),
                "Supply a KEEP reason")
        key = note.get("chapter_id"), note.get("line")
        require(all(type(n) is int for n in key) and key in anchors and key not in reasons,
                f"Unknown, moved or repeated KEEP {key}")
        reasons[key] = note["reason"].strip()
    return reasons


def diff_report(items, scope, reasons=None, *, keeps=None, labels=None, vi=False):
    from collections import Counter, defaultdict
    reasons, keeps = reasons or {}, keeps or {}
    require(labels is None or (isinstance(labels, dict) and all(isinstance(s,str) and s.strip()
            for s in labels.values())), "Expected text labels")
    def label(key, vn, en):
        return (labels or {}).get(key, vn if vi else en)
    groups, counts, kept = defaultdict(list), Counter(), []
    heavy = 0
    for item in items:
        n = item["chapter_id"]
        if "keep" in item:
            why = keeps.get((n, item["line"]))
            kept.append(f"- KEEP C{n} · " + _markdown(item["keep"].rstrip("\r\n")) +
                        f" (L{item['line']})" + (" · " + _markdown(why) if why else ""))
            continue
        counts[n] += 1
        note = reasons.get(_report_key(item))
        if note and len(note) > 2 and note[2]:
            heavy += 1
        groups[item["before"],item["after"],note].append((n,item["before_line"],item["after_line"]))
    unchanged = ", ".join(f"C{n}" for n in sorted(set(scope)-counts.keys())) or "—"
    total = sum(counts.values())
    short = total+len(kept)<=25 and all(len(s.replace("\r","").replace("\n","")) < 120
                                        for a,b,_ in groups for s in (a,b))
    chapter = label("chapter","Chương","Chapter")
    headline = (f"Khối sửa ròng · {total} · Số chương sửa · {len(counts)}" if vi else
                f"Net edits · {total} · Chapters · {len(counts)}")
    lines = ["# "+label("title","Bản soát","Review"), "", headline,
             label("reply","Anh có thể nói “đồng ý” hoặc ghi chương và chỗ muốn đổi.",
                   "Approve or name the chapter and the change you want.")]
    if heavy:
        lines.append("⚠️ " + label("heavy","Nặng","Major") + f" · {heavy}")
    if not short:
        lines.extend(f"- {_markdown(name)} · {count}" for name,count in
                     Counter(v[0] for v in reasons.values()).items())
        lines += ["", "## "+label("decisions","Quyết định và KEEP","Decisions and KEEP")]
    lines += kept
    lines += ["", label("unchanged","Chương không đổi","Unchanged chapters")+" · "+unchanged, ""]
    if not total:
        return "\n".join(lines)+"\n"
    before, after = label("before","Trước","Before"), label("after","Sau","After")
    if short:
        why = label("reason","Lý do","Reason")
        lines += [f"| {chapter} | {before} | {after} | {why} |","|---|---|---|---|"]
    details = defaultdict(list)
    for (a,b,note),coords in groups.items():
        old,new = _display_pair(a,b)
        reason = _markdown(" · ".join(note[:2])) if note else "—"
        if note and len(note)>2 and note[2]:
            reason = "**⚠️ "+label("heavy","Nặng","Major")+"** · "+reason
        for batch in [coords] if note else ([xyz] for xyz in coords):
            n = batch[0][0]
            ref = ", ".join(f"C{c} L{i}→{j}" for c,i,j in batch)
            if len(batch)>1:
                ref += f" × {len(batch)}"
            if short:
                lines.append(f"| {ref} | {old} | {new} | {reason} |")
            else:
                details[n].append(f"- {ref} · {reason}\n  - {before} · {old}\n  - {after} · {new}")
                for k in sorted({c for c,_,_ in batch}-{n}):
                    details[k].append(f"- [C{k} → C{n}](#{chapter.lower()}-{n})")
    if not short:
        lines += ["","## "+label("contents","Mục lục","Contents"),
                  *(f"- [C{n} · {counts[n]}](#{chapter.lower()}-{n})" for n in sorted(counts)),
                  "","## "+label("details","Chi tiết","Details")]
        for n in sorted(counts):
            lines += ["",f"### {chapter} {n}",*details[n]]
    return "\n".join(lines)+"\n"


def _render_report(workspace,args,nd,bd,items,scope,basis,digest,paths,vi):
    rows={_report_key(x):x for x in items if "after" in x}
    require(len(rows)==sum("after" in x for x in items),"Ambiguous report coordinates")
    result=dict(basis_sha=basis["sha"],candidate_sha=digest,changes=len(rows))
    require(bool(args.report_notes)==bool(args.out_dir),"Supply both --report-notes and --out-dir")
    if not args.report_notes:
        return dict(result, keys=[{k:row[k] for k in (*_REPORT_FIELDS,"before","after")} for row in rows.values()],
                    keep_keys=[dict(chapter_id=x["chapter_id"],line=x["line"]) for x in items if "keep" in x])
    stage=cm.assert_no_junction_escape(bd/"staging",bd)
    note=cm.check_input_path(args.report_notes,workspace,novel_id=nd.name,allowed_root=stage)
    require(note.is_relative_to(stage),"Notes must be in this batch staging area")
    out=cm.new_output(args.out_dir,stage,workspace,novel_id=nd.name)
    require(not out.exists(),"Choose a new report folder")
    for parent in (note.parent,out.parent):
        while parent!=stage:
            require(parent.is_relative_to(stage) and not (parent/"independent.json").exists()
                    and not (parent/"w4_diff_report.md").exists() and not any(parent.glob("read_part*.md")),
                    "Keep notes and reports outside QA packets")
            parent=parent.parent
    doc=cm.read_json_file(note)
    require(isinstance(doc,dict) and all(doc.get(k)==result[k] for k in ("basis_sha","candidate_sha")),
            "Wrong report baseline or draft")
    reasons=_reason_index(rows,doc)
    missing=[dict(zip(_REPORT_FIELDS,key)) for key in rows if key not in reasons]
    keeps = _keep_index(items, doc.get("keep_notes", []))
    data = diff_report(items, scope, reasons, keeps=keeps, labels=doc.get("labels"), vi=vi).encode()
    require(all(cm.sha256_file(p)==sha for p,sha in paths),"Review files changed during render")
    report=out/"w4_diff_report.md"
    out.mkdir(parents=True)
    cm.atomic_write_bytes(report,data,expected_before=None)
    return dict(result,diff_report=str(report),report_sha=cm.sha256_bytes(data),missing_keys=missing)


def run(workspace, args):
    nd = cm.get_novel_dir(workspace, args.novel)
    bd = cm.get_batch_dir(nd, args.batch)
    with cm.novel_commit_lock(nd):
        return process(workspace, args, nd, bd)


def process(workspace, args, nd, bd):
    def path(name):
        return cm.assert_no_junction_escape(bd / name, nd)

    profile = cm.load_novel_profile(workspace, nd)
    vi = profile.get("target_language", "").lower().split("-")[0] == "vi"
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
        return {**_handoff(bd,state), "draft": str(draft), "must_read": [base.name, src.name, "staging/W4.txt"], "chapters": scope, "base": base.name, "earlier_draft":str(archive) if resume else None}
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
    if args.subcommand == "render-report":
        mark = info.get("review_mark")
        if mark:
            prior = _reconstruct(original,info,mark["sha"],profile)
            items.extend(_carry_keeps(prior,after,mark.get("keep",[])).values())
        return _render_report(workspace,args,nd,bd,items,scope,basis,digest,
            [(meta,meta_sha),(draft,digest),(base,basis["sha"]),(src,basis["source_sha"])], vi)
    if args.subcommand == "build-review-pkg":
        from core.workflow.helpers.batch import resolve_guide_paths
        guide_warnings = []
        guides = resolve_guide_paths(workspace, profile, guide_warnings)
        # Only a complete, non-debug package can advance the checkpoint.
        prior = ()
        final_items = items
        delta = getattr(args,"delta_from",None)
        debug = getattr(args,"debug_json",False)
        if delta:
            require(not getattr(args,"chapters",None), "A Delta must cover the whole draft")
            before = _reconstruct(original,info,delta,profile)
            mark = info["review_mark"]
            prior = mark["hunks"]
            carried = _carry_keeps(before,after,mark.get("keep",[]))
            items, scenes = independent_items(before,after,source,scope,keeps,delta=True)
            carried.update({(x["chapter_id"],x["line"]):x for x in items if "keep" in x})
            final_items = [x for x in final_items if "before" in x]+list(carried.values())
        signals, remaining = patch_signals(items,after,review=True,prior=prior)
        checks = {}
        for signal in signals:
            checks.setdefault((signal["chapter_id"],signal["line"]),{})[signal["check"]] = None
        for row in items:
            if "after" in row and (key := (row["chapter_id"],row["after_line"])) in checks:
                row["checks"] = list(checks[key])
        required = sorted(scenes)
        if getattr(args,"chapters",None):
            selected = set(cm.parse_chapter_selection(args.chapters))
            require(selected and selected.issubset(scope), "Review selection outside scope")
            items = [row for row in items if row["chapter_id"] in selected]
            scenes = {n:v for n,v in scenes.items() if n in selected}
        unassigned = [h for h in remaining if h["first_chapter"] not in scenes]
        remaining = [h for h in remaining if h["first_chapter"] in scenes]
        evidence = None if getattr(args, "full_scenes", False) else {}
        sources = None if evidence is None else _reading_sources(items, scenes, before, evidence)
        out = cm.new_output(args.out_dir, bd / "staging", workspace, novel_id=nd.name)
        require(not out.exists(), "Use a fresh review output directory")
        master_path = cm.assert_no_junction_escape(nd/"MASTER_GLOSSARY.json", nd)
        master = cm.read_json_file(master_path) if master_path.exists() else {"terms":[]}
        names = ["MASTER_GLOSSARY.json","CANON_STYLE.md","DOMAIN_ERRORS_AND_LORE.md","NEGATIVE_KEEP.jsonl"]
        if master.get("schema_version")==2:
            cast = load_cast(nd)
            errors = validate_master(workspace, nd, master, cast=cast)
            require(not errors, str(errors[:1]))
            names.append("CAST_RELATIONS.json")
        knowledge = [str(nd / name) for name in names if (nd/name).is_file()]
        notes = scoped_notes(cm.read_negative_keep(workspace,nd),state,scenes.keys())
        shared = _prepare_scenes(nd, master, state, profile, items, scenes, before, notes, evidence, source, cast if master.get("schema_version")==2 else None, sources)
        packet = dict(items=items, chapters=scenes, shared_terms=shared, knowledge=knowledge,
                      source=str(src), target=str(draft), baseline=str(base),
                      profile=str(nd/"NOVEL_PROFILE.json"), edition=state.get("edition_id"))
        if delta:
            packet["baseline"] = delta
        if remaining:
            packet["remaining_in_batch"] = remaining
        if raw.exists():
            packet["raw0"] = str(raw)
        packet["candidate_sha"] = digest
        text = json.dumps(packet,ensure_ascii=False,separators=(",",":"),allow_nan=False) if debug else ""
        data = text.encode()
        out.mkdir(parents=True)
        if debug:
            cm.atomic_write_bytes(out / "independent.json", data, expected_before=None)
        files, groups = _write_review(out, packet, sources)
        report = out / "w4_diff_report.md"
        cm.atomic_write_bytes(report,diff_report(final_items,scope,vi=vi).encode(),expected_before=None)
        if not debug and not getattr(args,"chapters",None):
            info["review_mark"] = dict(sha=digest,hunks=[{k:v for k,v in x.items() if k!="checks"} for x in final_items if "after" in x],
                keep=[dict(chapter_id=x["chapter_id"],line=x["line"],text=x["keep"].rstrip("\r\n")) for x in final_items if "keep" in x])
            require(cm.sha256_file(meta)==meta_sha and cm.sha256_file(draft)==digest, "Draft changed while building review")
            cm.atomic_write_json(meta,info)
        if not getattr(args,"json",True):
            for item in items[:5]:
                if "after" not in item:
                    continue
                a,b = item["before"],item["after"]
                i = next((k for k,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)))
                print(f'C{item["chapter_id"]} L{item["after_line"]}', _safe_snippet(a, i), "→", _safe_snippet(b, i))
        spacing = cm.paragraph_spacing(profile, (
            (num, source[num].raw_bytes.decode(), after[num].raw_bytes.decode()) for num in scope))
        return {"guide_paths": guides, "warnings": guide_warnings, "read_parts":files, **spacing, "output":str(out), "diff_report":str(report),
                "reading_bytes":sum(g["reading_bytes"] for g in groups), "json_bytes":len(data),
                "remaining_in_batch":len(remaining), "unassigned_remaining_in_batch":unassigned,
                "delta_from":delta, "size_bytes":len(data), "text_chars":len(text), "changes":sum("after" in x for x in items),
                "keep":sum("keep" in x for x in items), "required_chapters":required,
                "sliced_chapters":_sliced_chapters(scenes),
                "included_chapters":sorted(scenes), "remaining_chapters":sorted(set(required)-set(scenes)),
                "candidate_sha":digest,"qa_input_rule":"Give each peer neutral paths to the role card, both language guides and CANON_STYLE.md. Review every read_part. Delta: latest complete non-debug candidate SHA. Omit carried KEEP unless reopening it. A package is not proof of reading.",
                "review_groups":groups,"independent_work_needed":bool(required)}
    require(args.subcommand=="accept-w4", "Unknown W4 operation")
    cm.check_editorial(candidate.decode("utf8"))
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
    # After the last package, user edits can invalidate the linked net diff. Preserve
    # the reviewed snapshot and publish the corrected report with the Reader.
    mark = info.get("review_mark")
    report = None
    if mark and mark.get("sha") != digest:
        prior = _reconstruct(original, info, mark.get("sha"), profile)
        kept = _carry_keeps(prior, after, mark.get("keep", []))
        report = path(f"staging/accepted_{uuid4().hex}/w4_diff_report.md")
        targets.append((report, diff_report(items + list(kept.values()), scope, vi=vi).encode()))
    targets.extend([(draft, None), (meta, None)])
    cm.commit_files(nd, bd/"history", operation="accept-w4", batch_id=bd.name,
        targets=targets, expected_before={bp:state_sha, meta:meta_sha, cur:basis["sha"] if base==cur else None, base:basis["sha"],
                                        draft:digest, src:basis["source_sha"], **({report:None} if report else {})})
    require(cm.read_bytes_strict(cur) == candidate, "Check Reader after write")
    alerts = {}
    if base == cur and candidate != original:
        alerts = export_warnings(nd, {bd: {i["chapter_id"] for i in items if "after" in i}})
    if report:
        alerts["diff_report"] = str(report)
        if candidate != original:
            alerts.setdefault("warnings", []).append("Fallback diff lacks reasons. Share the reasoned report for the accepted SHA.")
    if getattr(args, "reason", None):
        alerts.setdefault("warnings", []).append("--reason ignored. Only the reviewed draft SHA was accepted.")
    return {"reader":str(cur), "chapters":scope, "changes":len(items), **alerts}

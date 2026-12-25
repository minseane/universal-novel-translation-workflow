"""Live meanings and chapter-specific renderings. Intervals are inclusive."""
from __future__ import annotations
import re
import unicodedata

DIMENSIONS = ("edition_id", "sense_id", "condition")


def has_unresolved_remark(text):
    """Flag possible open research, including legacy Vietnamese notes. Never decide approval."""
    return bool(re.search(
        r"\b(?:verify|needs? research|cần (?:xác nhận|xác minh|kiểm chứng|kiểm tra|đối chiếu|tra(?: cứu)?)|chưa xác nhận|tạm dịch)\b",
        str(text or ""), re.I))


def interval(row):
    lo, hi = row.get("from_chapter", 1), row.get("through_chapter")
    if type(lo) is not int or lo < 1 or hi is not None and (type(hi) is not int or hi < lo):
        raise ValueError("Invalid chapter interval")
    return lo, hi


def set_use(term, rule):
    """Replace just the intersection on this edition, sense and condition."""
    lo, hi = interval(rule)
    if not str(rule.get("target") or "").strip():
        raise ValueError("Missing target")
    if rule.get("sense_id") and rule["sense_id"] not in {s["sense_id"] for s in term.get("senses",[])}:
        raise ValueError("Unknown sense")
    keep = []
    for old in term.get("uses", []):
        a, b = interval(old)
        if (any(old.get(k) != rule.get(k) for k in DIMENSIONS)
                or b is not None and b < lo or hi is not None and a > hi):
            keep.append(old)
            continue
        if a < lo:
            keep.append(dict(old, through_chapter=lo - 1))
        if hi is not None and (b is None or hi < b):
            keep.append(dict(old, from_chapter=hi + 1))
    term["uses"] = sorted(keep + [rule], key=lambda r: interval(r)[0])


def single_name(term):
    senses = term.get("senses") or []
    return len(senses)==1 and senses[0].get("usage_type") in ("proper","proper_noun")


def sync_name(term, previous):
    if single_name(term) and term["senses"][0]["meaning"] == previous:
        term["senses"] = [dict(term["senses"][0], meaning=term["target"])]


def mismatches(terms):
    return [t["canonical_id"] for t in terms if single_name(t)
            and t.get("scope","global")=="global" and t.get("decision_status","approved")=="approved"
            and t["senses"][0]["meaning"]!=t["target"]]


def project(terms, edition=None, chapters=None, *, include_deprecated=False, texts=None):
    """Return copies. Conditional or mixed mappings belong in notes, never a flat table."""
    numbers = tuple(chapters or ())
    result = []
    for term in terms:
        if term.get("decision_status") == "deprecated":
            if include_deprecated:
                result.append(term)
            continue
        restricted = term.get("scope") in ("chapter","arc","batch")
        # v1 arc rows without intervals used the legacy default. v2 rejects these on load.
        if not term.get("uses"):
            result.append(term)
            continue
        rules = [r for r in term["uses"] if not edition or r.get("edition_id",edition)==edition]
        active, labels = [], set()
        covered = set()
        for number in numbers or (None,):
            if number and texts is not None:
                body = texts.get(number,"")
                from core.workflow.adapters._base import term_matches_in_text
                if not any(term_matches_in_text(word,body) for word in [term["source"], *term.get("source_variants",[])] if word):
                    continue
            matches = [r for r in rules if number is None or
                       r.get("from_chapter",1) <= number and (r.get("through_chapter") is None or number <= r["through_chapter"])]
            if number and edition:
                matches = [r for r in matches if r.get("edition_id") or not any(
                    x.get("edition_id") and all(r.get(k)==x.get(k) for k in DIMENSIONS[1:]) for x in matches)]
            if number and restricted and not matches:
                continue
            covered.add(number)
            if not restricted and (not number or not any(not (r.get("condition") or r.get("sense_id")) for r in matches)):
                labels.add(term["target"])
            for r in matches:
                labels.add(r["target"])
                if r not in active:
                    active.append(r)
        if numbers and not covered:
            continue
        t = dict(term, uses=active)
        if len(labels)==1 and not (restricted and (not numbers or set(numbers)!=covered)):
            t["target"] = next(iter(labels))
            if t["target"] != term["target"]:
                if term.get("senses"):
                    from copy import deepcopy
                    t["senses"] = deepcopy(term["senses"])
                sync_name(t, term["target"])
        else:
            t["decision_status"] = "branch_c_watchlist"
            if labels and term["target"] not in labels:
                t["target"] = " / ".join(sorted(labels))
        notes = [f"C{r.get('from_chapter',1)}–{r.get('through_chapter') or '∞'} "
                 + " ".join(str(r[k]) for k in DIMENSIONS if r.get(k)) + " → " + r["target"] + (" · "+r["usage_note"] if r.get("usage_note") else "") for r in active]
        if notes:
            t["remark"] = " · ".join(filter(None,[term.get("remark"), *notes]))
        result.append(t)
    return result


def next_id(terms, novel):
    used = {t["canonical_id"] for t in terms}
    ids = [m.groups() for k in used if (m := re.fullmatch(r"(.+?_TERM_)(\d+)",k))]
    prefixes = {x for x,_ in ids}
    if len(prefixes)>1:
        raise ValueError("Mixed ID prefixes. Supply canonical_id for the new term.")
    prefix = next(iter(prefixes), novel + "_TERM_")
    return prefix + str(max((int(i) for _,i in ids),default=0)+1).zfill(max([4]+[len(i) for _,i in ids]))


def scoped_notes(records, state, numbers=None):
    return [r for r in records
            if (not r.get("edition_id") or r["edition_id"]==state.get("edition_id"))
            and (not r.get("batch_id") or r["batch_id"]==state.get("batch_id"))
            and (r.get("scope")!="batch" or r.get("batch_id") or r.get("chapter_id") in state.get("active_chapters",[]))
            and (not numbers or r.get("scope") in {"global","batch"} or r.get("chapter_id") in numbers)]


def live_glossary(doc):
    """Read pre-upgrade projects without rewriting or losing their archive."""
    if isinstance(doc,dict) and doc.get("schema_version")==2:
        return doc
    retired = {"target_lock","authority_tier","version","owner","occurrences_by_batch","change_history"}
    if isinstance(doc,dict) and isinstance(doc.get("terms"),list):
        return dict(doc,terms=[{k:v for k,v in row.items() if k not in retired} if isinstance(row,dict) else row for row in doc["terms"]])
    return doc


def normalize_watch(rows, *, strict=False):
    """Read old spellings without changing the meaning of an explicit empty list."""
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("w4_watchlist must be a list of objects")
    result = []
    seen = {}
    for row in rows:
        item = dict(row)
        if strict:
            for key in ("source","term_source","term_cn","expected_target","target","ordinary_senses_note","condition","context_condition"):
                if key in item and not isinstance(item[key], str):
                    raise ValueError(f"Row {len(result)+1}: invalid {key}")
            if "target" in item and item.setdefault("expected_target",item["target"]) != item.pop("target"):
                raise ValueError("Conflicting watch targets")
            if not item.get("ordinary_senses_note"):
                item["ordinary_senses_note"] = item.get("condition") or item.get("context_condition")
            if (item.get("branch") not in ("B","C") or not (item.get("expected_target") or "").strip()
                    or not (item.get("ordinary_senses_note") or "").strip()):
                raise ValueError(f"Row {len(result)+1}: supply branch B/C, expected_target, ordinary_senses_note")
            variants = item.get("source_variants",[])
            if not isinstance(variants,list) or any(not isinstance(x,str) or not x.strip() for x in variants):
                raise ValueError("Invalid source_variants")
        names = {str(item.pop(k) or "").strip() for k in ("source","term_source","term_cn") if k in item} - {""}
        if len(names) != 1:
            raise ValueError("Conflicting or missing watch source")
        item["term_source"] = names.pop()
        if strict:
            key = (item["term_source"],item["ordinary_senses_note"],item.get("condition"),item.get("context_condition"))
            value = (item["branch"],item["expected_target"])
            if seen.setdefault(key,value)!=value:
                raise ValueError("Conflicting watch decisions for "+item["term_source"])
        result.append(item)
    return result


def review_terms(terms, edition, number):
    """Project first. Inactive names are search clues only."""
    for raw in live_glossary({"terms": terms})["terms"]:
        for term in project([raw], edition, [number]):
            labels = [raw["target"]]
            labels.extend(u["target"] for u in raw.get("uses", []) if u.get("edition_id",edition)==edition and u.get("from_chapter",1)<=number)
            labels.extend(v.get("stale_target") if isinstance(v,dict) else v for v in raw.get("deprecated_targets",[]))
            active = {term["target"], *(u["target"] for u in term.get("uses",[]))}
            past = sorted({v for v in labels if isinstance(v,str) and v.strip()} - active)
            yield dict(term, past_clues=past) if past else term


def _fold_for_lang(text: str, lang_tag: str) -> str:
    nfc = unicodedata.normalize("NFC", text)
    base = lang_tag.split("-", 1)[0].lower()
    if base == "tr":
        nfc = nfc.replace("İ", "i").replace("I", "ı")
    return nfc.casefold()


def current_labels(term):
    yield term.get("target", "")
    for use in term.get("uses", []):
        yield use["target"]


def target_context(terms, text, profile):
    lang = profile.get("target_language", "")
    folded = _fold_for_lang(text, lang)
    labels = {_fold_for_lang(label, lang) for t in terms for label in current_labels(t) if label}
    return folded, lang, [s for s in labels if s in folded]


def uncovered(token, text, labels):
    """At least one whole occurrence outside longer active names, on either side."""
    if not token or token not in text:
        return False
    from core.workflow.adapters._base import _has_valid_boundaries, _leading_boundary_class, _trailing_boundary_class

    def spans(word):
        left, right = _leading_boundary_class(word), _trailing_boundary_class(word)
        pos = text.find(word)
        while pos >= 0:
            end = pos + len(word)
            if _has_valid_boundaries(text, pos, end, left, right):
                yield pos, end
            pos = text.find(word, pos + 1)

    covers = [(i, j) for w in labels if len(w) > len(token) and token in w for i, j in spans(w)]
    return any(not any(i <= start and end <= j for i, j in covers) for start, end in spans(token))


def old_names(term, text, context=None):
    if not term.get("past_clues"):
        return
    body, lang, labels = context or target_context([term], text, {})
    current = {_fold_for_lang(x, lang) for x in current_labels(term) if x}
    for old in term["past_clues"]:
        token = _fold_for_lang(old, lang)
        if token not in current and uncovered(token, body, labels):
            yield old

def compact_term(term, *, linked=False):
    """Project current authority without copying migration logs into the reading view."""
    if linked or term.get("decision_status","approved") != "approved" or term.get("scope")=="contextual" or any(
            term.get(k) for k in ("uses","condition","context_condition")):
        return term
    row = term.copy()
    note = str(row.get("remark") or "")
    if note.startswith("Migrated from historical milestones:"):
        history, _, rest = note.partition("|")
        if not has_unresolved_remark(history):
            note = rest.lstrip()
    if term.get("locked") or term.get("target_lock")=="ceo_lock" or term.get("authority_tier")=="ceo_locked":
        note = "CEO_LOCK " + note
    row["remark"] = note.strip()
    if not has_unresolved_remark(note) and not term.get("negative_guards") and len(term.get("senses") or []) <= 1:
        row.pop("source_context_short",None)
    return row


def sparse(term):
    """Remove only representations with the same default. Validate before trimming."""
    row = dict(term)
    if row.get("gender") == "unknown":
        row.pop("gender")
    if row.get("scope") == "global":
        row.pop("scope")
    if row.get("source_variants"):
        row["source_variants"] = [x for x in row["source_variants"] if x != row["source"]]
    return {k: v for k,v in row.items() if v not in (None, "", [])}


def term_issues(doc, editions):
    seen = set()
    for t in doc["terms"]:
        cid = t["canonical_id"]
        if cid in seen or any(not t[k].strip() for k in ("canonical_id","source","target","category")):
            yield f"{cid}: duplicate ID or empty field"
        seen.add(cid)
        if t["decision_status"].startswith("branch_") and not t.get("usage_note","").strip():
            yield f"{cid}: B/C requires usage_note"
        scope = t.get("scope","global")
        uses = t.get("uses",[])
        if scope in ("arc","chapter","batch") and not uses:
            yield f"{cid}: missing scoped uses"
        prior = {}
        for use in sorted(uses, key=lambda r: r.get("from_chapter",1)):
            lo, hi = use.get("from_chapter",1), use.get("through_chapter")
            if (hi is not None and hi < lo or scope == "chapter" and hi != lo or
                    scope == "batch" and hi is None or
                    scope in ("arc","chapter","batch") and ("from_chapter" not in use or
                    len(editions)>1 and "edition_id" not in use)):
                yield f"{cid}: invalid {scope} interval or missing edition"
            if "edition_id" in use and use["edition_id"] not in editions:
                yield f"{cid}: unknown edition"
            if use.get("sense_id") and use["sense_id"] not in {s["sense_id"] for s in t.get("senses",[])}:
                yield f"{cid}: unknown sense"
            key = tuple(use.get(k) for k in DIMENSIONS)
            if prior.get(key,0) >= lo:
                yield f"{cid}: overlapping intervals"
            prior[key] = hi or float("inf")


def _schema_errors(workspace, kind, doc):
    from core.workflow.tests import validate_schemas as vs
    return vs.validate_document(kind,doc)


def cast_issues(workspace, doc, master, editions):
    errors = _schema_errors(workspace, "CAST_RELATIONS", doc)
    if errors:
        return errors
    if doc["novel_id"] != master["novel_id"]:
        return ["CAST belongs to another novel"]
    ids = {t["canonical_id"] for t in master["terms"]}
    seen = set()
    for edge in doc["relations"]:
        key = edge["id"]
        if key in seen or not key.strip():
            errors.append(f"{key}: invalid relation ID")
        seen.add(key)
        if edge["through_ch"] is not None and edge["through_ch"] < edge["from_ch"]:
            errors.append(f"{key}: invalid range")
        if edge.get("edition_id") and edge["edition_id"] not in editions:
            errors.append(f"{key}: unknown edition")
        if not any(edge.get(k,"").strip() for k in ("self","call","note")):
            errors.append(f"{key}: missing address rule")
        for side in ("from","to"):
            who = edge[side]
            if not (who.get("ids") or who.get("triggers")) or set(who.get("ids",[])) - ids:
                errors.append(f"{key}: unknown {side} or missing triggers")
    return errors


def validate_master(workspace, nd, doc, *, cast=None):
    from core.workflow.helpers import _common as cm
    errors = _schema_errors(workspace, "MASTER_GLOSSARY", live_glossary(doc))
    if errors or doc.get("schema_version") != 2:
        return errors
    if doc["novel_id"] != nd.name:
        return ["Master belongs to another novel"]
    editions = {e["edition_id"] for e in cm.load_novel_profile(workspace,nd)["editions"]}
    errors.extend(term_issues(doc, editions))
    if cast is None:
        path = cm.assert_no_junction_escape(nd/"CAST_RELATIONS.json",nd)
        if not path.is_file():
            return ["Missing CAST_RELATIONS.json"]
        cast = cm.read_json_file(path)
    return errors + cast_issues(workspace, cast, doc, editions)


def relations_for(novel_dir, terms, edition, chapters, text="", prev_tail=""):
    """Select only active directed rules. A pinned rule still respects its interval."""
    from core.workflow.helpers import _common as cm
    path = cm.assert_no_junction_escape(novel_dir/"CAST_RELATIONS.json",novel_dir)
    if not path.is_file():
        if cm.read_json_file(novel_dir/"MASTER_GLOSSARY.json").get("schema_version")==2:
            raise ValueError("Missing CAST_RELATIONS.json")
        return []
    data = cm.read_bytes_strict(path)
    from core.workflow.tests.validate_schemas import strict_json_loads
    doc = strict_json_loads(data.decode("utf-8"))
    if doc.get("novel_id") != novel_dir.name or doc.get("schema_version") != 1:
        raise ValueError("Invalid CAST identity")
    if not doc["relations"]:
        return []
    refs = {t["canonical_id"]:t for t in terms}
    from core.workflow.adapters._base import term_matches_in_text
    scene = prev_tail[-1600:] + "\n" + text
    def present(who):
        words = list(who.get("triggers",[]))
        for cid in who.get("ids",[]):
            t = refs.get(cid)
            if not t:
                raise ValueError("Unknown CAST reference: "+cid)
            words.extend([t["source"],t["target"],*t.get("source_variants",[])])
            if t.get("uses"):
                for active in project([t], edition, chapters):
                    words.extend(rule["target"] for rule in active["uses"])
        return any(term_matches_in_text(word,scene) for word in words if word)
    def matches_scene(edge):
        speaker = edge["from"]
        narrator = not speaker.get("ids") and (
            edge["id"].casefold().startswith(("narrator_", "narration_"))
            or not speaker.get("triggers")
        )
        return (narrator or present(speaker)) and present(edge["to"])

    return [edge for edge in doc["relations"] if
            edge.get("edition_id",edition) == edition and
            any(edge["from_ch"] <= n and (edge["through_ch"] is None or n <= edge["through_ch"]) for n in chapters)
            and (len(data)<=4096 or edge.get("pin") or matches_scene(edge))]

def watch_rows(projected):
    """Legacy reader shape, computed only from active Master decisions."""
    return [{"term_source":t["source"],"canonical_id":t["canonical_id"],
             "source_variants":t.get("source_variants",[]),"expected_target":t["target"],
             "branch":t["decision_status"][7].upper(),
             "ordinary_senses_note":t.get("usage_note") or t.get("remark","")}
            for t in projected if t.get("decision_status","").startswith("branch_")]


def overlap(a,b):
    def ranges(t):
        return t["uses"] if t.get("scope") in ("chapter","arc","batch") else [{}]
    return any((not x.get("edition_id") or not y.get("edition_id") or x["edition_id"]==y["edition_id"])
               and (x.get("through_chapter") or float("inf"))>=y.get("from_chapter",1)
               and (y.get("through_chapter") or float("inf"))>=x.get("from_chapter",1)
               for x in ranges(a) for y in ranges(b))

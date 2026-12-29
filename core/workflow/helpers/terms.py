"""Live meanings and chapter-specific renderings. Intervals are inclusive."""
from __future__ import annotations
import re
from typing import Any
import unicodedata

DIMENSIONS = ("edition_id", "sense_id", "condition")


def has_workflow_note(text):
    """Flag review bookkeeping for the writer, never erase narrative context."""
    return bool(re.search(
        r"\b(?:(?:gate|cổng)\s+(?:mẫu\s+)?W[23]|W[23]\s+(?:sample\s+)?gate|(?:verified|checked|kiểm chứng)\s+(?:by\s+)?2B)\b",
        str(text or ""), re.I))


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
        rules = [r for r in term["uses"] if not edition or (r.get("edition_id") or edition)==edition]
        active, labels = [], set()
        covered = set()
        for number in numbers or (None,):
            if number and texts is not None:
                body = texts.get(number,"")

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
                 + " ".join(str(r[k]) for k in DIMENSIONS if r.get(k)) + " → " + r["target"] + (" · "+usage if (usage:=reading_note(r.get("usage_note"), target=r["target"])) else "") for r in active]
        if notes:
            t["remark"] = " · ".join(filter(None,[reading_note(term.get("remark"), target=t["target"]), *notes]))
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

_AUDIT_META_TOKENS = (
    r"(?:PASS|OK|FAIL|verified|approved|checked|accepted|reviewed|recorded|closed|"
    r"đạt|đã\s+duyệt|đã\s+kiểm|xác\s+nhận|independent|qa|audit|review|verdict|status|"
    r"result|by|on|at|for|in|batch|range|round|run|sha|worker|reviewer|main|w[1-6]|"
    r"c\d+(?:[-_–]\d+)?|q\d+(?:[-_–]\d+)?|[0-9a-f]{7,64}|\d{4}[-/.]\d{2}[-/.]\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)"
)
_PURE_AUDIT_RE = re.compile(
    r"^(?:"
    r"(?:Prior:\s*)?Migrated from historical milestones:\s*(?:C\d+(?:[_-]C?\d+)?(?:_APPROVED)?(?:\s+audited in batch v[\d.]+(?:\s*\(ref R\d+, unchanged across \d+ passes, zero collisions detected\))?)?|obsolete)"
    r"|\[(?:QA|audit|review|independent[- ]?qa)\](?:[\s:.,;/#@()\-–—]+" + _AUDIT_META_TOKENS + r")*[\s:.,;/#@()\-–—]*"
    r"|(?:(?:independent|W[1-6])\s+)?(?:QA|audit|review)\s+(?:PASS|OK|verified|approved|checked|verdict|log|record|report|đạt)"
    r"(?:[\s:.,;/#@()\-–—]+" + _AUDIT_META_TOKENS + r")*[\s:.,;/#@()\-–—]*"
    r"|(?:biên bản|nhật ký)\s+(?:QA|audit|kiểm(?:\s+độc lập)?)"
    r"(?:[\s:.,;/#@()\-–—]+" + _AUDIT_META_TOKENS + r")*[\s:.,;/#@()\-–—]*"
    r")$",
    re.I,
)
_AUDIT_HEADER_RE = re.compile(
    r"^(?:\[(?:QA|audit|review|independent[- ]?qa)\]|(?:independent\s+)?(?:QA|audit)\s+(?:PASS|verdict|log|record|report)\b|"
    r"(?:biên bản|nhật ký)\s+(?:QA|audit|kiểm(?:\s+độc lập)?)\b|(?:Prior:\s*)?Migrated from historical milestones:)",
    re.I,
)


def _is_pure_audit_fragment(text: str) -> bool:
    s = str(text or "").strip()
    return bool(s) and not has_unresolved_remark(s) and bool(_PURE_AUDIT_RE.fullmatch(s))


def has_audit_log_remark(text: Any) -> bool:
    """Detect audit/QA log stamps so new Master remarks cannot store audit transcripts."""
    raw = str(text or "").strip()
    if not raw:
        return False
    for line in raw.splitlines():
        for part in line.split("|"):
            for sub in part.split(";"):
                s = sub.strip()
                if not s:
                    continue
                if _is_pure_audit_fragment(s) or _AUDIT_HEADER_RE.match(s):
                    return True
    return False


def reading_note(note, *, target=None):
    """Drop complete audit stamps and exact repetitions of the effective translation only."""
    text = str(note or "")
    if not text:
        return ""
    def redundant(part):
        if _is_pure_audit_fragment(part) or re.fullmatch(
                r"(?:Prior:\s*)?Migrated from historical milestones[.…]*", part, re.I):
            return True
        if not target or "historical milestones:" not in part.casefold() or has_unresolved_remark(part):
            return False
        stamp = re.fullmatch(r"(?:Prior:\s*)?Migrated from historical milestones:\s*(.+)", part, re.I)
        if not stamp:
            return False
        return all((value := re.fullmatch(r"C\d[\w-]*:\s*(.+)", entry.strip()))
                   and value[1] == target for entry in re.split(r"\s+->\s+", stamp[1]))
    # Preserve the boundaries of mixed notes, even when projected usage follows a stamp.
    out, sep = [], ""
    for bit in re.split(r"(\s*\|\s*|\s*;\s*|\s*·\s*|\r?\n)", text):
        if bit.strip() in ("|", ";", "·") or "\n" in bit:
            sep = bit
        elif bit.strip() and not redundant(bit.strip()):
            if out:
                out.append(sep)
            out.append(bit)
    return "".join(out).strip()


def compact_term(term, *, linked=False):
    """Project current authority without copying migration/audit logs into the reading view."""
    row = term.copy()
    note = reading_note(row.get("remark"), target=row.get("target"))
    locked = term.get("locked") or term.get("target_lock")=="ceo_lock" or term.get("authority_tier")=="ceo_locked"
    if locked and "CEO_LOCK" not in note:
        note = ("CEO_LOCK " + note).strip()
    usage = reading_note(row.get("usage_note"), target=row.get("target"))
    if usage and usage != note:
        row["usage_note"] = usage
    else:
        row.pop("usage_note",None)
    row["remark"] = note
    if linked or term.get("decision_status","approved") != "approved" or term.get("scope")=="contextual" or any(
            term.get(k) for k in ("uses","condition","context_condition")):
        return row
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


def load_cast(novel_dir):
    """Read once per operation. Reuse this exact snapshot for validation and selection."""
    from core.workflow.helpers import _common as cm
    path = cm.assert_no_junction_escape(novel_dir/"CAST_RELATIONS.json",novel_dir)
    if not path.is_file():
        return None
    return cm.read_json_file(path)


_NARRATOR_TRIGGERS = frozenset({"narrator", "narration", "người kể chuyện", "người kể", "dẫn chuyện", "旁白", "語り手"})


def relations_for(novel_dir, terms, edition, chapters, text="", prev_tail="", *, cast=None):
    """Select directed rules by scene, edition and inclusive cutover, independent of JSON size."""
    doc = cast if cast is not None else load_cast(novel_dir)
    if doc is None:
        from core.workflow.helpers import _common as cm
        if cm.read_json_file(novel_dir/"MASTER_GLOSSARY.json").get("schema_version")==2:
            raise ValueError("Missing CAST_RELATIONS.json")
        return []
    if doc.get("novel_id") != novel_dir.name or doc.get("schema_version") != 1:
        raise ValueError("Invalid CAST identity")
    if not doc["relations"]:
        return []
    refs = {t["canonical_id"]:t for t in terms}

    scene = prev_tail[-1600:] + "\n" + text
    def side_present(who):
        words = list(who.get("triggers",[]))
        for cid in who.get("ids",[]):
            t = refs.get(cid)
            if not t:
                raise ValueError("Unknown CAST reference: "+cid)
            for active in project([t], edition, chapters):
                words.extend(forms(active))
                words.append(active["target"])
                words.extend(rule["target"] for rule in active.get("uses",[]))
                nick = active.get("nicknames")
                if isinstance(nick, str) and nick.strip():
                    words.append(nick.strip())
                elif isinstance(nick, list):
                    words.extend(x.strip() for x in nick if isinstance(x, str) and x.strip())
        return any(term_matches_in_text(word, scene) for word in words if word)
    def matches_scene(edge):
        speaker = edge["from"]
        sp_triggers = [str(x).strip().casefold() for x in speaker.get("triggers", []) if str(x).strip()]
        narrator = not speaker.get("ids") and (
            edge["id"].casefold().startswith(("narrator_", "narration_"))
            or not sp_triggers
            or all(tok in _NARRATOR_TRIGGERS for tok in sp_triggers)
        )
        return (narrator or side_present(speaker)) and side_present(edge["to"])

    return [edge for edge in doc["relations"] if
            (not edition or not edge.get("edition_id") or edge["edition_id"] == edition) and
            any(edge["from_ch"] <= n and (edge["through_ch"] is None or n <= edge["through_ch"]) for n in chapters)
            and (edge.get("pin") or matches_scene(edge))]

def watch_rows(projected):
    """Legacy reader shape, computed only from active Master decisions."""
    return [{"term_source":t["source"],"canonical_id":t["canonical_id"],
             "source_variants":t.get("source_variants",[]),"expected_target":t["target"],
             "branch":t["decision_status"][7].upper(),
             "ordinary_senses_note":reading_note(t.get("usage_note"),target=t.get("target")) or reading_note(t.get("remark"),target=t.get("target"))}
            for t in projected if t.get("decision_status","").startswith("branch_")]


def overlap(a,b):
    def ranges(t):
        return t["uses"] if t.get("scope") in ("chapter","arc","batch") else [{}]
    return any((not x.get("edition_id") or not y.get("edition_id") or x["edition_id"]==y["edition_id"])
               and (x.get("through_chapter") or float("inf"))>=y.get("from_chapter",1)
               and (y.get("through_chapter") or float("inf"))>=x.get("from_chapter",1)
               for x in ranges(a) for y in ranges(b))


# Match aliases in the actual source and project the cues for local translation.
_CJK_MAGNITUDE_SOURCES = frozenset({"zh", "ja", "ko"})


def watch_matches_term(watch_item: dict, term: dict) -> bool:
    """A pinned ID must agree with the supplied names. Legacy rows match by name."""
    names = set(forms(watch_item))
    wid = str(watch_item.get("canonical_id") or "").strip()
    tid = str(term.get("canonical_id") or "").strip()
    if wid and tid:
        return wid == tid and (not names or bool(names.intersection(forms(term))))
    return bool(names.intersection(forms(term)))


def forms(item):
    return _term_aliases({**item, "source": item.get("source") or item.get("term_source") or item.get("term_cn")})


def _term_aliases(term: dict[str, Any]) -> list[str]:
    """Return verbatim deduplicated [source, *source_variants], handling null/malformed variants safely."""
    out: list[str] = []
    raw_src = term.get("source")
    if isinstance(raw_src, str):
        src = raw_src.strip()
        if src:
            out.append(src)
    raw_variants = term.get("source_variants")
    if isinstance(raw_variants, (list, tuple)):
        for v in raw_variants:
            if isinstance(v, str):
                vs = v.strip()
                if vs and vs not in out:
                    out.append(vs)
    return out


def _is_combining_mark(ch: str) -> bool:
    return unicodedata.category(ch).startswith("M")


def _word_boundary_class(ch: str) -> str | None:
    """Return script family requiring word boundaries, or None for unspaced/punctuation/separator chars."""
    code = ord(ch)
    if (
        (0x0041 <= code <= 0x005A)
        or (0x0061 <= code <= 0x007A)
        or (0x0030 <= code <= 0x0039)
        or (0x00C0 <= code <= 0x02AF)
        or (0x1E00 <= code <= 0x1EFF)
    ):
        return "latin_num"
    if 0x0400 <= code <= 0x052F:
        return "cyrillic"
    if 0x0370 <= code <= 0x03FF:
        return "greek"
    if 0x0590 <= code <= 0x05FF:
        return "hebrew"
    if ((0x0600 <= code <= 0x06FF) or (0x0750 <= code <= 0x077F) or (0x08A0 <= code <= 0x08FF)) and ch.isalpha():
        return "arabic"
    if (0x0900 <= code <= 0x097F) and ch.isalpha():
        return "devanagari"
    return None


def _leading_boundary_class(token: str) -> str | None:
    return _word_boundary_class(token[0]) if token else None


def _trailing_boundary_class(token: str) -> str | None:
    for idx in range(len(token) - 1, -1, -1):
        ch = token[idx]
        if _is_combining_mark(ch):
            continue
        return _word_boundary_class(ch)
    return None


def _has_valid_boundaries(
    text: str,
    start: int,
    end: int,
    lead_cls: str | None,
    trail_cls: str | None,
) -> bool:
    if lead_cls is not None and start > 0:
        j = start - 1
        while j >= 0 and _is_combining_mark(text[j]):
            j -= 1
        if j >= 0 and _word_boundary_class(text[j]) == lead_cls:
            return False
    if trail_cls is not None and end < len(text):
        nxt = text[end]
        if _is_combining_mark(nxt):
            return False
        if _word_boundary_class(nxt) == trail_cls:
            return False
    return True


def reading_text(text: str) -> str:
    """Aozora readings are transparent for lookup only, never for edits."""
    if "《" not in text:
        return text
    out = re.sub(r"[|｜]([^|｜\r\n《》]{1,40})《[ぁ-ゖァ-ヺー・]+》(?!》)", r"\1", text)
    return re.sub(r"(?<!《)([一-鿿々ヶ]+)《[ぁ-ゖァ-ヺー・]+》(?!》)", r"\1", out)


def term_text(token: str, text: str) -> str:
    """Preserve explicit readings. Plain labels still see the base characters."""
    return text if "《" in token and re.search(r"《[^《》\r\n]+》", token) else reading_text(text)


def count_term_matches(token: str, text: str) -> int:
    """Count exact verbatim, script-aware boundary-safe occurrences of token in text."""
    if not token or not text:
        return 0
    text = term_text(token, text)
    lead_cls = _leading_boundary_class(token)
    trail_cls = _trailing_boundary_class(token)
    tlen = len(token)
    count = 0
    pos = 0
    while True:
        idx = text.find(token, pos)
        if idx < 0:
            break
        end = idx + tlen
        if _has_valid_boundaries(text, idx, end, lead_cls, trail_cls):
            count += 1
            pos = end
        else:
            pos = idx + 1
    return count


def term_matches_in_text(token: str, text: str) -> bool:
    """Return True if token occurs verbatim in text with script-aware word boundaries."""
    if not token or not text:
        return False
    return _matches(token, term_text(token, text))


def _matches(token, text):
    lead_cls = _leading_boundary_class(token)
    trail_cls = _trailing_boundary_class(token)
    tlen = len(token)
    pos = 0
    while True:
        idx = text.find(token, pos)
        if idx < 0:
            return False
        end = idx + tlen
        if _has_valid_boundaries(text, idx, end, lead_cls, trail_cls):
            return True
        pos = idx + 1


def _format_extra_value(val: Any) -> str:
    """Format an optional string, list, or dict metadata field into a concise single-line string."""
    if val is None:
        return ""
    if isinstance(val, str):
        return " ".join(val.split())
    if isinstance(val, (list, tuple)):
        parts = [" ".join(str(x).split()) for x in val if isinstance(x, str) and x.strip()]
        return ", ".join(dict.fromkeys(parts))
    if isinstance(val, dict):
        bits = [
            f"{str(k).strip()}: {' '.join(str(v).split())}"
            for k, v in val.items()
            if str(k).strip() and str(v).strip()
        ]
        return "; ".join(bits)
    return ""


def sense_notes(term: dict[str, Any]):
    """Conditions shared by the Direct brief and scene window."""
    target_str = str(term.get("target") or "").strip()
    senses = [s for s in (term.get("senses") or []) if isinstance(s, dict)]
    for sense in senses:
        meaning = str(sense.get("meaning") or "").strip()
        if not meaning:
            continue
        if len(senses) == 1 and meaning == target_str and sense.get("usage_type") in {"proper", "proper_noun"}:
            continue
        yield f"{sense.get('sense_id', '')} {sense.get('usage_type', 'Sense')}: {meaning}".strip()
    guards = [str(g).strip() for g in (term.get("negative_guards") or []) if isinstance(g, str) and g.strip()]
    if guards:
        yield "Avoid: " + "; ".join(guards)
    exceptions = _format_extra_value(term.get("exceptions"))
    if exceptions:
        yield "Exceptions: " + exceptions
    pronouns = _format_extra_value(term.get("pronouns") or term.get("address_notes"))
    if pronouns:
        yield "Pronouns: " + pronouns
    scene_ctx = _format_extra_value(term.get("source_context_short") or term.get("scene_note"))
    if scene_ctx:
        yield "Scene: " + scene_ctx


def active_projected_terms(
    master_terms: list[dict[str, Any]],
    *,
    source_text: str | None = None,
    include_branch_c: bool = False,
) -> list[dict[str, Any]]:
    """Filter active non-deprecated terms (omitting Branch C short forms by default for flat app replacement tables)."""
    selected: list[dict[str, Any]] = []
    # Strip Japanese readings once for a large batch. Preserve explicit ruby keys.
    plain = reading_text(source_text) if source_text is not None else ""
    for term in master_terms or []:
        if not isinstance(term, dict):
            continue
        status = term.get("decision_status", "approved")
        if status == "deprecated":
            continue
        if status == "branch_c_watchlist" and not include_branch_c:
            continue
        aliases = _term_aliases(term)
        if not aliases:
            continue
        if source_text is not None:
            if not any(_matches(al, term_text(al, source_text) if "《" in al else plain) for al in aliases):
                continue
        selected.append(term)
    selected.sort(key=lambda t: (-len(str(t.get("source", ""))), str(t.get("canonical_id", "")), str(t.get("source", ""))))
    return selected


def _lookup_proper_noun_strategy(strategy_map: dict[str, Any], source_lang: str, src_base: str) -> list[str]:
    if not strategy_map or not source_lang:
        return []
    candidates = [source_lang, source_lang.lower(), src_base]
    val: Any = None
    for key in candidates:
        if key in strategy_map:
            val = strategy_map[key]
            break
    if val is None:
        low_map = {str(k).lower(): v for k, v in strategy_map.items()}
        val = low_map.get(source_lang.lower()) or low_map.get(src_base)
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    if isinstance(val, (list, tuple)):
        return [str(x).strip() for x in val if isinstance(x, str) and x.strip()]
    return []


def magnitude_config(eff, dst_base):
    """Read either frozen key without modifying a book's stored preset."""
    cfg = eff.get("magnitude_false_friends")
    if not isinstance(cfg, dict):
        cfg = eff.get("target_magnitude_false_friends")
    if not isinstance(cfg, dict):
        return None
    if dst_base != "vi":
        return cfg
    return {**cfg, **{key: [s for s in cfg[key] if str(s).strip().casefold() not in obsolete]
                     for key, obsolete in (("yi_false_friends", {"ty"}), ("yi_valid_multipliers", {"triệu"}),
                                           ("wan_false_friends", {"nghìn", "ngàn"}))
                     if isinstance(cfg.get(key), list)}}


def build_target_language_guidance(novel_profile: dict[str, Any] | None) -> str:
    """Build deterministic, language-accurate guidance for Direct translation without forcing VI conventions."""
    if not isinstance(novel_profile, dict) or not novel_profile:
        return ""
    eff = novel_profile.get("effective_config")
    if not isinstance(eff, dict):
        eff = {}
    if not eff and not any(
        novel_profile.get(k) for k in ("source_language", "target_language", "ruby_policy", "profanity_policy")
    ):
        return ""

    seeded = eff.get("seeded_from") if isinstance(eff.get("seeded_from"), dict) else {}
    source_lang = str(novel_profile.get("source_language") or seeded.get("source_language") or "").strip()
    target_lang = str(novel_profile.get("target_language") or seeded.get("target_language") or "").strip()
    src_base = source_lang.split("-", 1)[0].lower()
    dst_base = target_lang.split("-", 1)[0].lower()
    dst_subtags = [part.lower() for part in target_lang.split("-")[1:] if part]

    hints: list[str] = []

    if source_lang and target_lang:
        hints.append(f"Language pair: {source_lang} -> {target_lang}.")
    elif target_lang:
        hints.append(f"Target language: {target_lang}.")

    if "hant" in dst_subtags:
        hints.append(
            f"Script variant ({target_lang}): output Traditional Chinese characters and orthography consistently (never substitute Simplified Chinese forms)."
        )
    elif "hans" in dst_subtags:
        hints.append(
            f"Script variant ({target_lang}): output Simplified Chinese characters and orthography consistently (never substitute Traditional Chinese forms)."
        )
    elif dst_subtags:
        hints.append(f"Locale/script variant: preserve {target_lang} orthography and regional conventions.")

    if eff.get("target_inflected"):
        hints.append(
            "Inflected target language: inflect glossary nouns, titles, and declinable names grammatically to fit sentence case."
        )
    if eff.get("target_rtl"):
        hints.append(
            "RTL target language (dir=rtl): preserve right-to-left script direction, native punctuation, and clean bidi isolation for Latin/numeric tags."
        )

    pns = eff.get("proper_noun_strategy_by_source")
    if isinstance(pns, dict):
        strats = _lookup_proper_noun_strategy(pns, source_lang, src_base)
        if strats:
            pair_lbl = f"{source_lang} -> {target_lang}" if target_lang else source_lang
            hints.append(f"Proper noun strategy ({pair_lbl}): {', '.join(strats)}.")

    mff = magnitude_config(eff, dst_base)
    if isinstance(mff, dict) and src_base in _CJK_MAGNITUDE_SOURCES:
        yi_ff = [str(x).strip() for x in (mff.get("yi_false_friends") or []) if isinstance(x, str) and x.strip()]
        yi_ok = [str(x).strip() for x in (mff.get("yi_valid_multipliers") or []) if isinstance(x, str) and x.strip()]
        wan_ff = [str(x).strip() for x in (mff.get("wan_false_friends") or []) if isinstance(x, str) and x.strip()]
        wan_ok = [str(x).strip() for x in (mff.get("wan_valid_multipliers") or []) if isinstance(x, str) and x.strip()]
        if yi_ff:
            valid_part = f" (use: {', '.join(yi_ok)})" if yi_ok else ""
            hints.append(f"Magnitude check (10^8 亿/億/억): preserve the full value. One unit is not {', '.join(yi_ff)}{valid_part}.")
        if wan_ff:
            valid_part = f" (use: {', '.join(wan_ok)})" if wan_ok else ""
            hints.append(f"Magnitude check (10^4 万/萬/만): preserve the full value. One unit is not {', '.join(wan_ff)}{valid_part}.")

    pp = eff.get("punctuation_policy")
    if isinstance(pp, dict):
        qstyle = str(pp.get("dialogue_quote_style") or "").strip()
        cldr = pp.get("cldr_delimiters")
        if not isinstance(cldr, dict):
            cldr = eff.get("target_cldr_delimiters") if isinstance(eff.get("target_cldr_delimiters"), dict) else {}
        q_start = str(cldr.get("quotation_start") or "").strip()
        q_end = str(cldr.get("quotation_end") or "").strip()
        if qstyle:
            if q_start and q_end:
                hints.append(f"Dialogue punctuation style: {qstyle} ({q_start}...{q_end}).")
            else:
                hints.append(f"Dialogue punctuation style: {qstyle}.")
        if pp.get("allow_nbsp"):
            hints.append("Preserve required non-breaking spaces (U+00A0 / U+202F) around guillemets and double punctuation.")
        if pp.get("allow_space_before_exclamation_question"):
            hints.append("Preserve target spacing before exclamation and question marks as configured.")
        if pp.get("omit_period_before_closing_bracket") is True:
            hints.append("Omit sentence-final period immediately before closing Japanese dialogue bracket (」).")
        if pp.get("flag_fullwidth_cjk_punct") is True and src_base in _CJK_MAGNITUDE_SOURCES and dst_base not in {"zh", "ja"}:
            hints.append("Convert fullwidth CJK punctuation to native target punctuation.")

    if novel_profile.get("preserve_fullwidth_lenticular_brackets") is True:
        hints.append("Preserve fullwidth lenticular brackets (【...】) for system or status tags.")

    cap = eff.get("capitalization_policy")
    if isinstance(cap, dict) and cap.get("enabled") is True:
        cap_bits: list[str] = []
        if cap.get("enforce_sentence_start"):
            cap_bits.append("capitalize sentence starts")
        if cap.get("lowercase_prefix_mid_sentence") is True:
            cap_bits.append("keep generic title/location prefixes lowercase mid-sentence unless part of a locked proper noun")
        elif cap.get("lowercase_prefix_mid_sentence") is False:
            cap_bits.append("preserve target-language mid-sentence noun/title capitalization without forced lowercasing")
        if cap_bits:
            hints.append("Capitalization policy: " + "; ".join(cap_bits) + ".")

    if eff.get("requires_pairwise_pronoun_matrix") is True:
        hints.append(
            "Pronoun & address discipline: preserve speaker-to-listener direction (A -> B vs B -> A), self-reference, and register shifts per scene."
        )

    ruby = str(novel_profile.get("ruby_policy") or "").strip().lower()
    if ruby and (src_base == "ja" or ruby == "preserve_dual_warning"):
        ruby_messages = {
            "strip": "Ruby/furigana policy (strip): furigana readings were stripped from source; verify irregular Kanji readings from glossary and context.",
            "keep_paren": "Ruby/furigana policy (keep_paren): parenthetical readings like Kanji(reading) are source cues; translate the intended sense naturally without echoing raw furigana unless needed.",
            "preserve_dual_warning": "Ruby/furigana policy (preserve_dual_warning): dual-meaning ruby carries intentional subtext; convey both the surface term and glossed reading/nuance rather than flattening silently.",
        }
        if ruby in ruby_messages:
            hints.append(ruby_messages[ruby])

    eff_prof = eff.get("profanity_policy") if isinstance(eff.get("profanity_policy"), dict) else {}
    top_prof = novel_profile.get("profanity_policy") if isinstance(novel_profile.get("profanity_policy"), dict) else {}
    merged_prof = {**eff_prof, **top_prof}
    if merged_prof and merged_prof.get("enabled") is True:
        strategy = str(merged_prof.get("strategy") or "").strip()
        if merged_prof.get("uppercase_explicit") is True and not strategy:
            strategy = "uppercase_explicit"
        prof_bits: list[str] = []
        if strategy:
            prof_bits.append(f"strategy={strategy}")
        if merged_prof.get("uppercase_explicit") is True and strategy != "uppercase_explicit":
            prof_bits.append("uppercase_explicit=true")
        safe_c = [
            str(x).strip()
            for x in (list(merged_prof.get("safe_compounds") or []) + list(merged_prof.get("extra_safe_compounds") or []))
            if isinstance(x, str) and x.strip()
        ]
        poly_c = [str(x).strip() for x in (merged_prof.get("polysemy_terms") or []) if isinstance(x, str) and x.strip()]
        allow_c = [str(x).strip() for x in (merged_prof.get("allowlist_terms") or []) if isinstance(x, str) and x.strip()]
        if safe_c or poly_c or allow_c:
            prof_bits.append("do not censor ordinary safe compounds or polysemous words out of context")
        if prof_bits:
            hints.append("Profanity policy: " + "; ".join(prof_bits) + ".")

    return "\n".join(hints)


CAST_GENDER_LIMIT = 80
VALID_CAST_GENDERS = frozenset({"male", "female", "neutral"})
_CHARACTER_CATEGORY_PREFIXES = frozenset({"character", "person"})


def _is_cast_character(term: dict[str, Any]) -> tuple[bool, str]:
    """Return (include_in_cast, display_gender). Keeps real characters even without confirmed gender or in Branch C."""
    if term.get("decision_status") == "deprecated":
        return False, ""
    gender = str(term.get("gender") or "").strip().lower()
    if gender == "not_applicable":
        return False, ""
    cat_prefix = str(term.get("category") or "").strip().lower().removeprefix("entity.").split(".", 1)[0]
    if cat_prefix and cat_prefix not in _CHARACTER_CATEGORY_PREFIXES:
        return False, ""
    if gender in VALID_CAST_GENDERS:
        return True, gender
    if cat_prefix and gender in {"", "unknown"}:
        return True, "unknown"
    return False, ""


def _format_cast_line(term: dict[str, Any], src: str, dst: str, gender: str) -> str:
    line = f"- {dst} ({src}): {gender}"
    extras: list[str] = []
    variants = _term_aliases(term)[1:]
    if variants:
        extras.append("aliases: " + ", ".join(variants))
    nicknames = _format_extra_value(term.get("nicknames"))
    if nicknames:
        extras.append("nicknames: " + nicknames)
    pronouns = _format_extra_value(term.get("pronouns") or term.get("address_notes"))
    if pronouns:
        extras.append("pronouns: " + pronouns)
    if term.get("decision_status") == "branch_c_watchlist":
        extras.append("context-only (do not force-replace)")
    if extras:
        line += " · " + " · ".join(extras)
    return line


def build_cast_block(
    terms: list[dict[str, Any]],
    *,
    limit: int | None = None,
    source_text: str | None = None,
) -> str:
    """Build a deterministic `# CAST - CHARACTER GENDERS` block from real characters in the scene."""
    eligible: list[tuple[int, str, str, str, str, dict[str, Any]]] = []
    for term in terms or []:
        if not isinstance(term, dict):
            continue
        ok_cast, display_gender = _is_cast_character(term)
        if not ok_cast:
            continue
        cid = str(term.get("canonical_id") or "")
        aliases = _term_aliases(term)
        src = aliases[0] if aliases else ""
        dst = str(term.get("target") or "").strip()
        if not (src and dst):
            continue
        if source_text is not None:
            hits = sum(count_term_matches(al, source_text) for al in aliases)
            if hits <= 0:
                continue
            eligible.append((hits, cid, src, dst, display_gender, term))
        else:
            eligible.append((0, cid, src, dst, display_gender, term))

    if not eligible:
        return ""

    overflow: list[tuple[int, str, str, str, str, dict[str, Any]]] = []
    if limit is not None:
        cap = max(0, int(limit))
        if cap == 0:
            return ""
        if source_text is not None and len(eligible) > cap:
            eligible.sort(key=lambda item: (-item[0], item[1], item[2], item[3], item[4]))
            selected = sorted(eligible[:cap], key=lambda item: (item[1], item[2], item[3], item[4]))
            overflow = eligible[cap:]
        else:
            eligible.sort(key=lambda item: (item[1], item[2], item[3], item[4]))
            selected = eligible[:cap]
            overflow = eligible[cap:]
    else:
        eligible.sort(key=lambda item: (item[1], item[2], item[3], item[4]))
        selected = eligible

    lines = ["# CAST - CHARACTER GENDERS"]
    for _hits, _cid, src, dst, gender, term in selected:
        lines.append(_format_cast_line(term, src, dst, gender))
    if overflow:
        overflow_names = ", ".join(f"{o[3]} ({o[2]})" for o in overflow[:20])
        if len(overflow) > 20:
            overflow_names += " ..."
        lines.append(
            f"Note: {len(overflow)} additional speaker(s) exceeded app cap ({limit}); route to scene briefs: {overflow_names}"
        )
    return "\n".join(lines) + "\n"


def always_inject_cast_gender_block(
    terms: list[dict[str, Any]],
    *,
    limit: int | None = CAST_GENDER_LIMIT,
    source_text: str | None = None,
) -> str:
    """Backward-compatible wrapper around `build_cast_block` (defaults to CAST_GENDER_LIMIT)."""
    return build_cast_block(terms, limit=limit, source_text=source_text)


def _app_remark(text, source, target):
    """Remove only whole administrative fragments. Projected usage follows ' · '."""
    redundant = {target, f"{source} → {target}", f"{source} -> {target}", f"{source} = {target}"}
    admin = (r"(?:chờ Main tra|pending (?:Main )?review|[\w.-]+_TERM_\d+|"
             r"(?:auto[- ]?)?(?:imported|migrated)(?: from (?:legacy|v\d+(?:\.\d+)*|MASTER_GLOSSARY(?:\.json)?))?|"
             r"(?:nhập|di chuyển) từ (?:bản cũ|v\d+(?:\.\d+)*))[.!]?")
    notes = []
    for fragment in text.split(" · "):
        part = reading_note(fragment, target=target)
        if part and part not in redundant and not re.fullmatch(admin, part, re.I):
            notes.append(part)
    return " · ".join(notes)


def display_note(row):
    return " · ".join(dict.fromkeys(str(row[key]).strip() for key in ("remark","usage_note")
                                    if row.get(key) and str(row[key]).strip()))


def window_term(term):
    """Render only. Leave authority, conflicts and contextual uses intact."""
    row = compact_term(term)
    if row.get("gender") == "not_applicable":
        row.pop("gender")
    if (row.get("decision_status","approved") == "approved" and not row.get("needs_research")
            and row.get("scope","global") == "global" and len(row.get("senses") or []) <= 1
            and not any(row.get(k) for k in ("uses","negative_guards","condition","context_condition"))
            and not has_unresolved_remark(row.get("remark"))):
        note = _app_remark(row.get("remark",""), row["source"], row["target"])
        # A batch label may precede a real variant or OCR correction.
        row["remark"] = re.sub(r"(?i)(^| · )W2 C\d+[-_]C?\d+(?:\s*[:·]\s*|$)", r"\1", note).removesuffix(" · ")
    return row


def contextual_notes(terms):
    """Keep actual distinctions (including Branch C, aliases, nicknames, pronouns, exceptions, scene cues) without forcing flat replacements."""
    for term in terms or []:
        if not isinstance(term, dict):
            continue
        aliases = _term_aliases(term)
        src = aliases[0] if aliases else ""
        dst = str(term.get("target") or "").strip()
        if not (src and dst):
            continue
        details = list(sense_notes(term))
        nicknames = _format_extra_value(term.get("nicknames"))
        if nicknames:
            details.append("Nicknames: " + nicknames)
        details = [" ".join(note.split()) for note in details if note and note.strip()]
        status = str(term.get("decision_status") or "approved")
        scope = str(term.get("scope") or "global")
        if status == "branch_c_watchlist":
            details.insert(
                0,
                f"Branch C (context-only, do not force-replace; scope={scope}): apply only when scene context fits.",
            )
        elif scope != "global" or status == "branch_b_watchlist":
            details.insert(0, f"Check the intended sense ({scope}) before using this translation.")
        usage = reading_note(term.get("usage_note"),target=term.get("target"))
        if usage:
            details.append("Usage: " + usage)
        if not details and not term.get("uses"):
            continue
        variants = aliases[1:]
        if variants:
            details.append("Aliases: " + ", ".join(variants))
        remark = _app_remark(_format_extra_value(term.get("remark")), src, dst)
        if remark and remark != usage:
            details.append("Reference (may be outdated): " + " ".join(remark.split()))
        if details:
            yield f"- {src} → {dst} · " + " · ".join(details)


def scene_readable_terms(
    master_terms: list[dict[str, Any]],
    *,
    source_text: str | None = None,
) -> list[dict[str, Any]]:
    """Select active terms for scene/brief reading (includes Branch A, Branch B, and Branch C)."""
    return active_projected_terms(master_terms, source_text=source_text, include_branch_c=True)

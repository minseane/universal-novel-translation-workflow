"""Base contract for Dual-W3 translation adapters (100% Python stdlib)."""

from __future__ import annotations

from core.workflow.helpers.terms import normalize_watch
import abc
import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable, Iterable

CAST_GENDER_LIMIT = 80
VALID_CAST_GENDERS = frozenset({"male", "female", "neutral"})
_CHARACTER_CATEGORY_PREFIXES = frozenset({"character", "person"})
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
    return re.sub(r"｜?([一-鿿々ヶ]+)《[ぁ-ゖァ-ヺー・]+》",r"\1",text)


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


def _is_cast_character(term: dict[str, Any]) -> tuple[bool, str]:
    """Return (include_in_cast, display_gender). Keeps real characters even without confirmed gender or in Branch C."""
    if term.get("decision_status") == "deprecated":
        return False, ""
    gender = str(term.get("gender") or "").strip().lower()
    if gender == "not_applicable":
        return False, ""
    cat_prefix = str(term.get("category") or "").strip().lower().removeprefix("entity.").split(".",1)[0]
    if cat_prefix and cat_prefix not in _CHARACTER_CATEGORY_PREFIXES:
        return False, ""
    if gender in VALID_CAST_GENDERS:
        return True, gender
    if cat_prefix and gender in {"","unknown"}:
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
    """Build a deterministic `# CAST - CHARACTER GENDERS` block from real characters in the scene.

    - Preserves real characters even when gender is unconfirmed (`unknown`) or the name overlaps
      an ordinary word (`branch_c_watchlist`).
    - Uses exact script-aware boundary matching so substring ghosts (e.g. `Manmon` inside `Akmanmon`
      or `Art` inside `Artist`) are never fabricated.
    - Never silently truncates speakers when `limit` is None; when an app imposes an explicit cap,
      prioritizes active speakers and surfaces overflow names for scene-level routing.
    """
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


def sense_notes(term: dict[str, Any]):
    """Conditions shared by the external brief, Direct brief, and scene window."""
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


def _app_remark(text, source, target):
    """Remove only whole administrative fragments. Projected usage follows ' · '."""
    redundant = {target, f"{source} → {target}", f"{source} -> {target}", f"{source} = {target}"}
    admin = (r"(?:chờ Main tra|pending (?:Main )?review|[\w.-]+_TERM_\d+|"
             r"(?:auto[- ]?)?(?:imported|migrated)(?: from (?:legacy|v\d+(?:\.\d+)*|MASTER_GLOSSARY(?:\.json)?))?|"
             r"(?:nhập|di chuyển) từ (?:bản cũ|v\d+(?:\.\d+)*))[.!]?")
    notes = []
    for fragment in text.split(" · "):
        part = re.sub(r"(?i)(?:^|\s*\|\s*)(?:prior:\s*)?migrated from historical milestones\b[^|]*",
                      "", fragment).strip(" |")
        if part and part not in redundant and not re.fullmatch(admin, part, re.I):
            notes.append(part)
    return " · ".join(notes)


def contextual_notes(terms: Iterable[dict[str, Any]]):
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
        if not details and not term.get("uses"):
            continue
        variants = aliases[1:]
        if variants:
            details.append("Aliases: " + ", ".join(variants))
        remark = _app_remark(_format_extra_value(term.get("remark")), src, dst)
        if remark:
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



def app_terms(glossary, source):
    """Split once by resolution. A shared alias cannot become a global replacement."""
    active = active_projected_terms(glossary.get("terms", []), source_text=source, include_branch_c=True)
    if glossary.get("schema_version") != 2:
        return [t for t in active if t.get("decision_status") != "branch_c_watchlist"], active
    from collections import Counter
    owners = Counter(name for t in active for name in forms(t))
    flat, readable = [], []
    for term in active:
        ambiguous = any(owners[name] > 1 for name in forms(term))
        conditional = (term.get("decision_status") != "approved" or ambiguous
                       or term.get("scope", "global") != "global" or term.get("uses")
                       or term.get("condition") or term.get("negative_guards") or len(term.get("senses") or []) > 1)
        if not conditional:
            flat.append(term)
        readable.append(dict(term, _context_only=bool(conditional), _homonym=ambiguous))
    return flat, readable


def _line(value):
    if isinstance(value, (tuple, list)):
        return ", ".join(_line(x) for x in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}={_line(v)}" for k, v in value.items() if v)
    return " ".join(str(value or "").split())


def _relation_line(edge, names):
    def endpoint(side):
        labels = [names.get(cid, cid) for cid in side.get("ids", [])]
        labels += [side.get("name"), *(side.get("triggers") or [])]
        return " / ".join(dict.fromkeys(_line(label) for label in labels if label))
    start, end = edge["from_ch"], edge.get("through_ch")
    span = f"C{start}" if end == start else f"C{start}–{end or '∞'}"
    rule = [f"{key}={_line(edge[key])}" for key in ("self", "call", "condition", "note") if edge.get(key)]
    return f"- {span} · {endpoint(edge['from'])} → {endpoint(edge['to'])} · " + " · ".join(rule)


def _app_note_text(value):
    """Keep chapter evidence in place of private staging links. The Master retains the original."""
    text = _line(value)
    return re.sub(r"\bw2_windows[/\\]C(\d+)_(\d+)[/\\]read_part_\d+\.md(?:\s*&\s*read_part_\d+\.md)*",
                  r"C\1–\2", text)


def _app_notes(terms):
    for term in terms:
        details = []
        if term["_context_only"]:
            details.append("Context only")
        if term["_homonym"]:
            details.append(term["canonical_id"])
        if term.get("locked"):
            details.append("Locked")
        details.extend(term.get(k) for k in ("usage_note", "condition"))
        for s in term.get("senses") or []:
            if s.get("meaning") == term["target"] and len(term["senses"]) == 1 and not s.get("condition"):
                continue
            details.append(" ".join(_line(s.get(k)) for k in ("sense_id", "usage_type", "meaning", "condition") if s.get(k)))
        if term.get("negative_guards"):
            details.append("Avoid " + _line(term["negative_guards"]))
        details.extend(term.get(k) for k in ("exceptions", "source_context_short", "scene_note"))
        details.append(_app_remark(term.get("remark") or "", term["source"], term["target"]))
        details = list(dict.fromkeys(_app_note_text(d) for d in details if d))
        if details:
            # The flat table already conveys unambiguous approved targets and aliases.
            if term["_context_only"]:
                label = " | ".join(forms(term)) + " → " + term["target"]
            else:
                label = term["source"]
            yield f"- {label} · " + " · ".join(details)


def app_guidance(glossary, source, *, gender_column=True):
    """Use only actual app fields. Keep v1 brief output stable for pinned deliveries."""
    flat, readable = app_terms(glossary, source)
    if glossary.get("schema_version") != 2:
        return flat, list(contextual_notes(readable)), build_cast_block(glossary.get("terms", []), source_text=source)
    notes = ["Check the source for omissions, negation, uncertainty, numbers, units and longer matching expressions. Preserve speaker direction and use target-language punctuation. Output only the translation.", *_app_notes(readable)]
    rows = []
    for t in readable:
        attrs = []
        if t.get("gender") in VALID_CAST_GENDERS and (t["_context_only"] or not gender_column):
            attrs.append(t["gender"])
        for key in ("voice", "nicknames", "pronouns", "address_notes"):
            if t.get(key):
                attrs.append(key + "=" + _line(t[key]))
        if attrs:
            name = f"{t['target']} ({t['source']})"
            if t["_context_only"]:
                attrs.append("Context only")
            if t["_homonym"]:
                attrs.append(t["canonical_id"])
            rows.append(f"- {name} · " + " · ".join(attrs))
    names = {t["canonical_id"]: t["target"] for t in readable}
    names.update(glossary.get("relation_names", {}))
    rows.extend(_relation_line(edge, names) for edge in glossary.get("relations", []))
    cast = "# CAST & RELATIONS\n" + "\n".join(rows) + "\n" if rows else ""
    return flat, notes, cast


def verify_app_gender(glossary, source, rows, *, normalize=str):
    """Check parsed flat columns before relying on them to omit gender from CAST."""
    if glossary.get("schema_version") != 2:
        return []
    expected = {normalize(name): t["gender"] for t in app_terms(glossary, source)[0]
                if t.get("gender") in VALID_CAST_GENDERS for name in forms(t)}
    actual = {}
    for name, gender in rows:
        actual.setdefault(name, set()).add(gender)
    return [f"W2_CAST_MISSING: {name} ({gender})" for name, gender in expected.items()
            if actual.get(name) != {gender}]


def verify_app_cast(path, glossary, source, *, gender_column=True):
    block = app_guidance(glossary, source, gender_column=gender_column)[2]
    if not block:
        return []
    if not path.is_file():
        return ["W2_CAST_MISSING: select a delivery with a channel for voice and relations"]
    actual = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    return [f"W2_CAST_MISSING: {row}" for row in block.splitlines() if row.strip() and row.strip() not in actual]


def verify_context(path: Path, glossary: dict[str, Any], source: str) -> list[str]:
    """Verify all scene-relevant contextual notes (including Branch C, guards, aliases, scene cues) reached the brief/STYLE."""
    if glossary.get("schema_version") == 2:
        notes = app_guidance(glossary, source)[1]
    else:
        terms = scene_readable_terms(glossary.get("terms") or [], source_text=source)
        notes = list(contextual_notes(terms))
    if not notes:
        return []
    if not path.is_file():
        return ["W2_CONTEXT_MISSING: select a delivery with a translator brief for conditional terms"]
    actual = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    return [f"W2_CONTEXT_MISSING: {line.split(' → ')[0]}" for line in notes if line.strip() and line.strip() not in actual]


def verify_target_language_guidance(path: Path, novel_profile: dict[str, Any] | None) -> list[str]:
    """Verify projected target-language guidance lines actually arrived in the brief/STYLE."""
    expected = build_target_language_guidance(novel_profile)
    expected_lines = [ln.strip() for ln in expected.splitlines() if ln.strip()]
    if not expected_lines:
        return []
    if not path.is_file():
        return ["W2_GUIDANCE_MISSING: translator brief/style file missing for target-language guidance"]
    actual = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    return [f"W2_GUIDANCE_MISSING: {ln}" for ln in expected_lines if ln not in actual]


def verify_cast_block(
    path: Path,
    glossary: dict[str, Any],
    source: str,
    *,
    limit: int | None = None,
    gender_column: bool = True,
) -> list[str]:
    """Verify active scene characters actually arrived in the cast/brief delivery."""
    if glossary.get("schema_version") == 2:
        return verify_app_cast(path, glossary, source, gender_column=gender_column)
    expected_cast = build_cast_block(glossary.get("terms") or [], limit=limit, source_text=source)
    expected_lines = [ln.strip() for ln in expected_cast.splitlines() if ln.strip().startswith("- ")]
    if not expected_lines:
        return []
    if not path.is_file():
        return ["W2_CAST_MISSING: cast/brief file missing for active scene characters"]
    actual = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()}
    return [f"W2_CAST_MISSING: {ln}" for ln in expected_lines if ln not in actual]


def verify_projected_glossary_semantics(
    *,
    projected_pairs: Iterable[tuple[str, str]],
    master_glossary: dict[str, Any],
    source_text: str | None,
    artifact_label: str,
    w2_decisions: dict[str, Any] | None = None,
    expected_source_sha: str | None = None,
    source_bytes: bytes | None = None,
    check_pairs: bool = True,
    normalize_token: Callable[[str], str] | None = None,
) -> list[str]:
    """Single shared W2 glossary semantic validator across all adapters & Lane B (R05-02).

    Enforces:
    1. Optional ``source_clean_sha`` parity when ``expected_source_sha`` is provided.
    2. Target collision rejection (one source alias mapped to >1 distinct target).
    3. ``branch_c_watchlist`` strict omission from flat replacement tables (canonical source + all ``source_variants``).
    4. ``current`` preservation & presence for every alias matching ``source_text`` with script-aware boundaries.
    5. ``w2_decisions`` watchlist completeness for active Branch B/C terms (reading both ``term_source`` and legacy ``term_cn``).
    """
    errors: list[str] = []
    if expected_source_sha:
        if source_bytes is not None:
            raw_b = source_bytes
        elif source_text is not None:
            raw_b = source_text.encode("utf-8")
        else:
            raw_b = None
        if raw_b is not None:
            actual_sha = hashlib.sha256(raw_b).hexdigest()
            if actual_sha != expected_source_sha:
                errors.append(
                    f"{artifact_label}: SOURCE_CLEAN.txt SHA ({actual_sha}) does not match locked source_clean_sha ({expected_source_sha})"
                )

    norm = normalize_token or (lambda s: s)
    terms = [t for t in (master_glossary.get("terms") or []) if isinstance(t, dict)]
    if master_glossary.get("schema_version") == 2:
        if w2_decisions is not None:
            errors.append("W2_MASTER_ONLY: v2 decisions belong in Master")
        if not check_pairs:
            return errors
        terms = app_terms(master_glossary, source_text)[0]
        expected_pairs = {(norm(name), norm(t["target"])) for t in terms for name in forms(t)}
        projected_pairs = list(projected_pairs)
        actual_pairs = set(projected_pairs)
        if actual_pairs != expected_pairs or len(actual_pairs) != len(projected_pairs):
            errors.append(f"W2_FLAT_DRIFT: {artifact_label} contains missing, unexpected or duplicate mappings")
        # v2 compares the entire mapping including every alias, unlike the legacy subset check.
        if len({s for s, _ in actual_pairs}) != len(actual_pairs) or any(not s.strip() or not d.strip() for s, d in actual_pairs):
            errors.append(f"W2_FLAT_DRIFT: {artifact_label} contains ambiguous or empty mappings")
        return errors
    by_src: dict[str, set[str]] = {}

    if check_pairs:
        by_src = {}
        for idx, (raw_s, raw_d) in enumerate(projected_pairs):
            s = str(raw_s)
            d = str(raw_d)
            if not s.strip() or not d.strip():
                errors.append(f"{artifact_label}: entry #{idx} has empty source or target")
                continue
            by_src.setdefault(s, set()).add(d)

        for alias in sorted(by_src):
            targets = by_src[alias]
            if len(targets) > 1:
                errors.append(f"{artifact_label}: conflicting targets for alias {alias!r}: {sorted(targets)!r}")

        for term in terms:
            seen_aliases = _term_aliases(term)
            src = seen_aliases[0] if seen_aliases else str(term.get("source") or "")
            status = term.get("decision_status", "approved")
            if status == "deprecated":
                continue
            if status == "branch_c_watchlist":
                for al in seen_aliases:
                    al_key = norm(al)
                    if al_key in by_src:
                        errors.append(f"Branch C short term/variant {al!r} MUST be omitted from {artifact_label}")
                continue
            if any(term_matches_in_text(v,source_text) for v in seen_aliases):
                expected_t = norm(str(term.get("target", "")))
                for al in seen_aliases:
                    al_key = norm(al)
                    if source_text is not None and term_matches_in_text(al, source_text) and al_key not in by_src:
                        errors.append(
                            f"current term/alias {al!r} (canonical {src!r}) appears in SOURCE_CLEAN.txt but is missing from {artifact_label}"
                        )
                    if al_key in by_src and by_src[al_key] != {expected_t}:
                        errors.append(
                            f"current target mismatch for {al!r} in {artifact_label}: expected {expected_t!r}, got {sorted(by_src[al_key])!r}"
                        )
    else:
        # Lane B (agent_direct): verify active current aliases have no conflicting targets in master glossary.
        alias_targets: dict[str, set[str]] = {}
        for term in terms:
            if term.get("decision_status", "approved") in {"deprecated", "branch_c_watchlist"}:
                continue
            tgt = norm(str(term.get("target", "")))
            for al in _term_aliases(term):
                if source_text is None or term_matches_in_text(al, source_text):
                    alias_targets.setdefault(norm(al), set()).add(tgt)
        for al in sorted(alias_targets):
            if len(alias_targets[al]) > 1:
                errors.append(f"{artifact_label}: conflicting master current targets for {al!r}: {sorted(alias_targets[al])!r}")

    if w2_decisions is not None:
        watchlist_rows = normalize_watch(w2_decisions.get("w4_watchlist") or [])
        branch_c_from_w2 = {norm(name) for w in watchlist_rows if str(w.get("branch", "")).strip().upper() == "C"
                            for name in forms(w)}
        if check_pairs and branch_c_from_w2:
            for bc_tok in sorted(branch_c_from_w2):
                if bc_tok in by_src:
                    errors.append(f"Branch C term from w2_decisions {bc_tok!r} MUST be omitted from {artifact_label}")
        for term in terms:
            if term.get("decision_status") in {"branch_b_watchlist", "branch_c_watchlist"}:
                if any(term_matches_in_text(v,source_text) for v in _term_aliases(term)) and not any(watch_matches_term(w, term) for w in watchlist_rows):
                    errors.append(f"Branch B/C term {term.get('source')!r} missing from w4_watchlist")
    return errors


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


def build_target_language_guidance(novel_profile: dict[str, Any] | None) -> str:
    """Build deterministic, language-accurate guidance shared by all 7 adapters without forcing VI conventions."""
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

    mff = eff.get("magnitude_false_friends")
    if not isinstance(mff, dict):
        mff = eff.get("target_magnitude_false_friends")
    if isinstance(mff, dict) and src_base in _CJK_MAGNITUDE_SOURCES:
        yi_ff = [str(x).strip() for x in (mff.get("yi_false_friends") or []) if isinstance(x, str) and x.strip()]
        yi_ok = [str(x).strip() for x in (mff.get("yi_valid_multipliers") or []) if isinstance(x, str) and x.strip()]
        wan_ff = [str(x).strip() for x in (mff.get("wan_false_friends") or []) if isinstance(x, str) and x.strip()]
        wan_ok = [str(x).strip() for x in (mff.get("wan_valid_multipliers") or []) if isinstance(x, str) and x.strip()]
        if yi_ff:
            valid_part = f" (use: {', '.join(yi_ok)})" if yi_ok else ""
            hints.append(f"Magnitude check (10^8 亿/億/억): do NOT mistranslate as {', '.join(yi_ff)}{valid_part}.")
        if wan_ff:
            valid_part = f" (use: {', '.join(wan_ok)})" if wan_ok else ""
            hints.append(f"Magnitude check (10^4 万/萬/만): do NOT confuse with {', '.join(wan_ff)}{valid_part}.")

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


class BaseAdapter(abc.ABC):
    """Thin file-contract serializer & delivery verifier for W3 tools."""

    adapter_id: str = ""
    lane: str = "external_adapter"

    @abc.abstractmethod
    def serialize_delivery(
        self,
        *,
        out_dir: Path,
        source_clean_path: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        style_text: str,
        batch_id: str,
        adapter_config: dict[str, Any] | None = None,
    ) -> dict[str, Path]:
        """Write adapter-specific W2 delivery files into out_dir and return {logical_name: path}."""

    @abc.abstractmethod
    def verify_delivery(
        self,
        *,
        delivery_dir: Path,
        master_glossary: dict[str, Any],
        novel_profile: dict[str, Any],
        w2_decisions: dict[str, Any] | None = None,
        expected_source_sha: str | None = None,
    ) -> list[str]:
        """Return list of validation errors (empty list == PASS)."""

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        """Return deterministic list of declared filenames owned by this adapter inside delivery_dir."""
        from core.workflow.helpers._common import work_members
        return sorted(p.name for p in work_members(delivery_dir) if p.is_file())

def retention_tokens_for(glossary, source):
    """Expected literal tokens from the projected master, independent of the delivered files."""
    terms = app_terms(glossary, source)[0]
    return {s for t in terms for s in _term_aliases(t) if s and s == t["target"]}


def post_targets(glossary, normalize=str):
    return sorted({normalize(t["target"]) for t in glossary.get("terms", [])
            if isinstance(t, dict) and t.get("target")
            and (t.get("decision_status", "approved") in {"approved", "branch_b_watchlist"}
                 or glossary.get("schema_version") == 2 and t.get("decision_status") != "deprecated")})


def post_conflict(targets, old, new):
    if old and old != new:
        return next((target for target in targets if old in target), None)
    return None

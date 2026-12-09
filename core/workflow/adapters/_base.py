"""Base contract for Dual-W3 translation adapters (100% Python stdlib)."""

from __future__ import annotations

import abc
import hashlib
from pathlib import Path
from typing import Any, Callable, Iterable

CAST_GENDER_LIMIT = 80
VALID_CAST_GENDERS = frozenset({"male", "female", "neutral"})


def always_inject_cast_gender_block(
    terms: list[dict[str, Any]],
    *,
    limit: int = CAST_GENDER_LIMIT,
    source_text: str | None = None,
) -> str:
    """Build a deterministic, KV-cache-friendly `# CAST - CHARACTER GENDERS` block (<=80 entries).

    When ``source_text`` is provided (pass the full batch SOURCE_CLEAN.txt so prompt prefixes
    stay byte-identical across chunks), prioritizes characters that actually appear in the
    current batch instead of truncating blindly to the first 80 terms by canonical_id.
    """
    eligible: list[tuple[int, str, str, str, str]] = []
    for term in terms:
        if not isinstance(term, dict):
            continue
        if term.get("decision_status") in {"deprecated", "branch_c_watchlist"}:
            continue
        gender = str(term.get("gender", "")).strip().lower()
        if gender not in VALID_CAST_GENDERS:
            continue
        cid = str(term.get("canonical_id", ""))
        src = str(term.get("source", "")).strip()
        dst = str(term.get("target", "")).strip()
        if not (src and dst):
            continue
        if source_text is not None:
            variants = [str(v).strip() for v in (term.get("source_variants") or []) if isinstance(v, str) and v.strip()]
            seen_aliases = dict.fromkeys([src, *variants])
            hits = sum(source_text.count(al) for al in seen_aliases if al in source_text)
            if hits <= 0:
                continue
            eligible.append((hits, cid, src, dst, gender))
        else:
            eligible.append((0, cid, src, dst, gender))

    capped_limit = min(CAST_GENDER_LIMIT, max(0, int(limit)))
    if capped_limit == 0 or not eligible:
        return ""
    if source_text is not None and len(eligible) > capped_limit:
        eligible.sort(key=lambda item: (-item[0], item[1], item[2], item[3], item[4]))
        selected = sorted(eligible[:capped_limit], key=lambda item: (item[1], item[2], item[3], item[4]))
    else:
        eligible.sort(key=lambda item: (item[1], item[2], item[3], item[4]))
        selected = eligible[:capped_limit]
    lines = ["# CAST - CHARACTER GENDERS"]
    for _hits, _cid, src, dst, gender in selected:
        lines.append(f"- {dst} ({src}): {gender}")
    return "\n".join(lines) + "\n"


def verify_projected_glossary_semantics(
    *,
    projected_pairs: Iterable[tuple[str, str]],
    master_glossary: dict[str, Any],
    source_text: str,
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
    3. ``branch_c_watchlist`` strict omission (canonical source + all ``source_variants``).
    4. ``ceo_lock`` preservation & presence for every alias appearing in ``source_text``.
    5. ``w2_decisions`` watchlist completeness for active Branch B/C terms.
    """
    errors: list[str] = []
    if expected_source_sha:
        raw_b = source_bytes if source_bytes is not None else source_text.encode("utf-8")
        actual_sha = hashlib.sha256(raw_b).hexdigest()
        if actual_sha != expected_source_sha:
            errors.append(
                f"{artifact_label}: SOURCE_CLEAN.txt SHA ({actual_sha}) does not match locked source_clean_sha ({expected_source_sha})"
            )

    norm = normalize_token or (lambda s: s)
    terms = [t for t in (master_glossary.get("terms") or []) if isinstance(t, dict)]
    by_src: dict[str, set[str]] = {}

    if check_pairs:
        by_src: dict[str, set[str]] = {}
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
            src = str(term.get("source", ""))
            aliases = [src] + [str(v) for v in (term.get("source_variants") or []) if isinstance(v, str) and v]
            seen_aliases = [al for al in dict.fromkeys(aliases) if al]
            status = term.get("decision_status", "approved")
            if status == "deprecated":
                continue
            if status == "branch_c_watchlist":
                for al in seen_aliases:
                    al_key = norm(al)
                    if al_key in by_src:
                        errors.append(f"Branch C short term/variant {al!r} MUST be omitted from {artifact_label}")
                continue
            if term.get("target_lock") == "ceo_lock":
                expected_t = norm(str(term.get("target", "")))
                for al in seen_aliases:
                    al_key = norm(al)
                    if al in source_text and al_key not in by_src:
                        errors.append(
                            f"ceo_lock term/alias {al!r} (canonical {src!r}) appears in SOURCE_CLEAN.txt but is missing from {artifact_label}"
                        )
                    if al_key in by_src and by_src[al_key] != {expected_t}:
                        errors.append(
                            f"ceo_lock target mismatch for {al!r} in {artifact_label}: expected {expected_t!r}, got {sorted(by_src[al_key])!r}"
                        )
    else:
        # Lane B (agent_direct): verify active ceo_lock aliases in source_text have no conflicting targets in master glossary.
        lock_map: dict[str, set[str]] = {}
        for term in terms:
            if term.get("decision_status", "approved") in {"deprecated", "branch_c_watchlist"}:
                continue
            if term.get("target_lock") != "ceo_lock":
                continue
            tgt = norm(str(term.get("target", "")))
            aliases = [str(term.get("source", ""))] + [
                str(v) for v in (term.get("source_variants") or []) if isinstance(v, str) and v
            ]
            for al in dict.fromkeys(a for a in aliases if a):
                if al in source_text:
                    lock_map.setdefault(norm(al), set()).add(tgt)
        for al in sorted(lock_map):
            if len(lock_map[al]) > 1:
                errors.append(f"{artifact_label}: conflicting master ceo_lock targets for {al!r}: {sorted(lock_map[al])!r}")

    if w2_decisions is not None:
        watchlist_rows = [w for w in (w2_decisions.get("w4_watchlist") or []) if isinstance(w, dict)]
        watchlist_terms = {w.get("term_source") for w in watchlist_rows}
        branch_c_from_w2 = {
            norm(str(w.get("term_source") or ""))
            for w in watchlist_rows
            if str(w.get("branch", "")).strip().upper() == "C" and str(w.get("term_source") or "").strip()
        }
        if check_pairs and branch_c_from_w2:
            for bc_tok in sorted(branch_c_from_w2):
                if bc_tok in by_src:
                    errors.append(f"Branch C term from w2_decisions {bc_tok!r} MUST be omitted from {artifact_label}")
        for term in terms:
            if term.get("decision_status") in {"branch_b_watchlist", "branch_c_watchlist"}:
                if term.get("source") not in watchlist_terms:
                    errors.append(f"Branch B/C term {term.get('source')!r} missing from w4_watchlist")
    return errors


def active_projected_terms(
    master_terms: list[dict[str, Any]],
    *,
    source_text: str | None = None,
    include_branch_c: bool = False,
) -> list[dict[str, Any]]:
    """Filter active non-deprecated terms (omitting Branch C short forms by default)."""
    selected: list[dict[str, Any]] = []
    for term in master_terms:
        if not isinstance(term, dict):
            continue
        status = term.get("decision_status", "approved")
        if status == "deprecated":
            continue
        if status == "branch_c_watchlist" and not include_branch_c:
            continue
        if source_text is not None:
            candidates = [term.get("source", "")] + list(term.get("source_variants", []))
            if not any(c and c in source_text for c in candidates):
                continue
        selected.append(term)
    selected.sort(key=lambda t: (-len(str(t.get("source", ""))), str(t.get("canonical_id", "")), str(t.get("source", ""))))
    return selected


def build_target_language_guidance(novel_profile: dict[str, Any] | None) -> str:
    """Build deterministic target-language grammar/RTL/punctuation guidance shared by all 7 adapters and Lane B."""
    if not isinstance(novel_profile, dict):
        return ""
    eff = novel_profile.get("effective_config")
    if not isinstance(eff, dict):
        return ""
    hints: list[str] = []
    if eff.get("target_inflected"):
        hints.append(
            "Inflected target language: inflect glossary nouns, titles, and declinable names grammatically to fit sentence case."
        )
    if eff.get("target_rtl"):
        hints.append(
            "RTL target language (dir=rtl): preserve right-to-left script direction, native punctuation, and clean bidi isolation for Latin/numeric tags."
        )
    pp = eff.get("punctuation_policy")
    if isinstance(pp, dict):
        qstyle = str(pp.get("dialogue_quote_style") or "").strip()
        if qstyle:
            hints.append(f"Dialogue punctuation style: {qstyle}.")
        if pp.get("allow_nbsp"):
            hints.append("Preserve required non-breaking spaces (U+00A0 / U+202F) around guillemets and double punctuation.")
        if pp.get("omit_period_before_closing_bracket") is True:
            hints.append("Omit sentence-final period immediately before closing Japanese dialogue bracket (」).")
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
        return sorted(p.name for p in delivery_dir.iterdir() if p.is_file())

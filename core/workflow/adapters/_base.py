"""Base contract for Dual-W3 translation adapters (100% Python stdlib)."""

from __future__ import annotations

import abc
from pathlib import Path
from typing import Any

CAST_GENDER_LIMIT = 80
VALID_CAST_GENDERS = frozenset({"male", "female", "neutral"})


def always_inject_cast_gender_block(terms: list[dict[str, Any]], *, limit: int = CAST_GENDER_LIMIT) -> str:
    """Build a deterministic, KV-cache-friendly `# CAST - CHARACTER GENDERS` block (<=80 entries).

    Sorted deterministically by (canonical_id, source, target) so prompt prefixes
    stay byte-identical across chunks and maximize provider prompt caching.
    """
    eligible: list[tuple[str, str, str, str]] = []
    for term in terms:
        if not isinstance(term, dict):
            continue
        if term.get("decision_status") in {"deprecated", "branch_c_watchlist"}:
            continue
        gender = str(term.get("gender", "")).strip().lower()
        if gender not in VALID_CAST_GENDERS:
            continue
        cat = str(term.get("category", "")).strip().lower()
        if not (cat.startswith("character") or cat.startswith("person") or cat.startswith("cast") or gender in VALID_CAST_GENDERS):
            continue
        cid = str(term.get("canonical_id", ""))
        src = str(term.get("source", "")).strip()
        dst = str(term.get("target", "")).strip()
        if src and dst:
            eligible.append((cid, src, dst, gender))

    eligible.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    capped_limit = min(CAST_GENDER_LIMIT, max(0, int(limit)))
    selected = eligible[:capped_limit]
    if not selected:
        return ""
    lines = ["# CAST - CHARACTER GENDERS"]
    for _cid, src, dst, gender in selected:
        lines.append(f"- {dst} ({src}): {gender}")
    return "\n".join(lines) + "\n"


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
    ) -> list[str]:
        """Return list of validation errors (empty list == PASS)."""

    def expected_delivery_files(self, delivery_dir: Path) -> list[str]:
        """Return deterministic list of declared filenames owned by this adapter inside delivery_dir."""
        return sorted(p.name for p in delivery_dir.iterdir() if p.is_file())

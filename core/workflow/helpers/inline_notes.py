"""Universal Inline Notes parser, validator, radar mask, and multi-format renderer (UNTW).

100% clean-room Python 3.11-3.15 standard library (AGPL-3.0-only, dependencies = []).
Canonical syntax: [[note: <note text>]]
- Supports nested parentheses (...) and nested brackets [...] plus \\] escape.
- Fails closed on unclosed [[note: or empty [[note: ]].
- Never hardcodes platform character caps globally (max_note_chars is opt-in per adapter).
- Radar masking exempts ONLY short original-script glosses inside translated notes,
  NEVER exempting predominantly untranslated note bodies or surrounding story prose.
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass
from typing import Any

OPEN_MARKER = "[[note:"
CLOSE_MARKER = "]]"

_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_NON_WS_RE = re.compile(r"\S")
_INLINE_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_INLINE_ITALIC_RE = re.compile(r"(?<![\\*])\*(?![\s*])([^*\n]+?)(?<![\s\\])\*(?!\*)")


class InlineNoteError(ValueError):
    """Structured fail-closed error for malformed or policy-violating inline notes."""

    def __init__(self, code: str, message: str, *, line: int | None = None, offset: int | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.line = line
        self.offset = offset


@dataclass(frozen=True)
class InlineNoteSpan:
    index: int
    start: int
    end: int
    raw_marker: str
    raw_body: str
    plain_text: str
    note_sha256: str
    line: int


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _strip_markdown_inline(s: str) -> str:
    out = _INLINE_BOLD_RE.sub(r"\1", s)
    out = _INLINE_ITALIC_RE.sub(r"\1", out)
    return out


def normalize_note_text(raw_body: str) -> str:
    """Unescape \\] and normalize internal whitespace while preserving meaningful prose."""
    unescaped = raw_body.replace(r"\]", "]").replace(r"\[", "[")
    return re.sub(r"[ \t]+", " ", unescaped).strip()


def parse_inline_notes(text: str) -> list[InlineNoteSpan]:
    """Parse all canonical [[note: ...]] spans deterministically with nested (...) and [...] support."""
    spans: list[InlineNoteSpan] = []
    n = len(text)
    pos = 0
    note_idx = 0

    while pos < n:
        open_pos = text.find(OPEN_MARKER, pos)
        if open_pos == -1:
            break
        line_no = _line_of_offset(text, open_pos)
        i = open_pos + len(OPEN_MARKER)
        bracket_depth = 0
        paren_depth = 0
        close_pos = -1

        while i < n:
            ch = text[i]
            if ch == "\\" and i + 1 < n and text[i + 1] in {"[", "]", "(", ")", "\\"}:
                i += 2
                continue
            if ch == "(":
                paren_depth += 1
                i += 1
                continue
            if ch == ")":
                if paren_depth > 0:
                    paren_depth -= 1
                i += 1
                continue
            if ch == "[":
                if text.startswith(OPEN_MARKER, i):
                    raise InlineNoteError(
                        "INLINE_NOTE_NESTED_OPEN",
                        f"Nested '{OPEN_MARKER}' detected inside unclosed note at line {line_no}.",
                        line=line_no,
                        offset=i,
                    )
                bracket_depth += 1
                i += 1
                continue
            if ch == "]":
                if bracket_depth > 0:
                    bracket_depth -= 1
                    i += 1
                    continue
                if i + 1 < n and text[i + 1] == "]" and paren_depth == 0:
                    close_pos = i
                    break
                i += 1
                continue
            i += 1

        if close_pos == -1:
            raise InlineNoteError(
                "INLINE_NOTE_UNCLOSED",
                f"Unclosed '{OPEN_MARKER}' starting at line {line_no}.",
                line=line_no,
                offset=open_pos,
            )

        raw_body = text[open_pos + len(OPEN_MARKER) : close_pos]
        norm_body = normalize_note_text(raw_body)
        if not norm_body:
            raise InlineNoteError(
                "INLINE_NOTE_EMPTY",
                f"Empty inline note '[[note: ]]' at line {line_no}.",
                line=line_no,
                offset=open_pos,
            )

        plain = _strip_markdown_inline(norm_body)
        note_idx += 1
        end_pos = close_pos + len(CLOSE_MARKER)
        spans.append(
            InlineNoteSpan(
                index=note_idx,
                start=open_pos,
                end=end_pos,
                raw_marker=text[open_pos:end_pos],
                raw_body=norm_body,
                plain_text=plain,
                note_sha256=hashlib.sha256(plain.encode("utf-8")).hexdigest(),
                line=line_no,
            )
        )
        pos = end_pos

    return spans


def validate_inline_notes(
    text: str,
    *,
    max_note_chars: int | None = None,
    chapter_id: int | None = None,
) -> list[InlineNoteSpan]:
    """Validate syntax and optional adapter-configured max_note_chars (never truncates)."""
    spans = parse_inline_notes(text)
    if max_note_chars is not None:
        if max_note_chars <= 0:
            raise InlineNoteError("INVALID_MAX_NOTE_CHARS", f"max_note_chars must be > 0, got {max_note_chars!r}")
        for sp in spans:
            if len(sp.plain_text) > max_note_chars:
                ch_prefix = f"Chapter {chapter_id} " if chapter_id is not None else ""
                raise InlineNoteError(
                    "INLINE_NOTE_TOO_LONG",
                    f"{ch_prefix}line {sp.line} note #{sp.index} length {len(sp.plain_text)} exceeds configured limit {max_note_chars}.",
                    line=sp.line,
                    offset=sp.start,
                )
    return spans


def _is_valid_short_original_gloss_note(
    plain_text: str,
    source_script_re: re.Pattern[str],
    *,
    max_gloss_chars: int = 16,
    max_source_ratio: float = 0.35,
) -> bool:
    """Return True iff source-script characters in the note are a short original gloss inside target explanation.

    Works across all 16 UNTW target scripts (Latin, Cyrillic, Arabic, Thai, Devanagari, etc.).
    Predominantly untranslated source-script notes return False so radar QA still catches them!
    """
    src_chars = source_script_re.findall(plain_text)
    if not src_chars:
        return True
    non_ws = len(_NON_WS_RE.findall(plain_text))
    if non_ws == 0:
        return False
    # Count matched characters (not regex runs!) so a single 60-Han-char run counts as 60, not 1.
    src_count = sum(len(m) for m in src_chars)
    stripped = source_script_re.sub("", plain_text)
    target_letters = sum(1 for ch in stripped if ch.isalpha())
    if target_letters < max(4, src_count):
        return False
    if src_count > max_gloss_chars:
        return False
    if (src_count / non_ws) > max_source_ratio:
        return False
    return True


def normalize_multiline_inline_notes(text: str) -> str:
    """Collapse internal newlines inside valid [[note: ...]] spans so line/paragraph splitting never breaks them."""
    if OPEN_MARKER not in text:
        return text
    spans = parse_inline_notes(text)
    if not spans:
        return text
    parts: list[str] = []
    last = 0
    for sp in spans:
        parts.append(text[last : sp.start])
        single_line_body = re.sub(r"\s*\r?\n\s*", " ", sp.raw_body).strip()
        parts.append(f"{OPEN_MARKER} {single_line_body}{CLOSE_MARKER}")
        last = sp.end
    parts.append(text[last:])
    return "".join(parts)


def strip_markup_outside_inline_notes(text: str, markup_re: re.Pattern[str]) -> str:
    """Apply markup stripping strictly OUTSIDE remaining [[note: ...]] spans so untranslated notes are NEVER stripped."""
    if OPEN_MARKER not in text:
        return markup_re.sub(" ", text)
    try:
        spans = parse_inline_notes(text)
    except InlineNoteError:
        return text
    if not spans:
        return markup_re.sub(" ", text)
    parts: list[str] = []
    last = 0
    for sp in spans:
        parts.append(markup_re.sub(" ", text[last : sp.start]))
        parts.append(" " + sp.plain_text + " ")
        last = sp.end
    parts.append(markup_re.sub(" ", text[last:]))
    return "".join(parts)


def without_note_markup(text: str, *, body=False) -> str:
    """Hide only parsed markers. Preserve columns and line numbers."""
    if OPEN_MARKER not in text:
        return text
    try:
        spans = parse_inline_notes(text)
    except InlineNoteError:
        return text
    chars = list(text)
    for sp in spans:
        ranges = [(sp.start, sp.end)] if body else [
            (sp.start,sp.start+len(OPEN_MARKER)), (sp.end-len(CLOSE_MARKER),sp.end)]
        for lo,hi in ranges:
            for i in range(lo,hi):
                if chars[i] not in "\r\n":
                    chars[i] = " "
    return "".join(chars)


def mask_inline_notes_for_radar(
    text: str,
    *,
    source_script_re: re.Pattern[str] = _HAN_RE,
) -> tuple[str, list[dict[str, Any]]]:
    """Mask ONLY valid short original-script glosses inside [[note: ...]] for leftover-script radar.

    - Story prose outside [[note: ...]] is NEVER masked.
    - Untranslated or source-heavy notes are NOT masked so radar catches untranslated footnotes.
    - Returns (masked_text, syntax_errors).
    """
    if OPEN_MARKER not in text:
        return text, []
    try:
        spans = parse_inline_notes(text)
    except InlineNoteError as exc:
        return text, [{"code": exc.code, "message": exc.message, "line": exc.line}]
    if not spans:
        return text, []

    parts: list[str] = []
    last = 0
    for sp in spans:
        parts.append(text[last : sp.start])
        if _is_valid_short_original_gloss_note(sp.plain_text, source_script_re):
            parts.append("".join("\n" if ch == "\n" else " " for ch in sp.raw_marker))
        else:
            parts.append(sp.raw_marker)
        last = sp.end
    parts.append(text[last:])
    return "".join(parts), []


def render_notes_for_text(
    text: str,
    *,
    mode: str = "keep",
    endnotes_heading: str = "Notes",
) -> tuple[str, list[InlineNoteSpan]]:
    """Render [[note: ...]] for TXT/Markdown export (`keep` | `endnotes` | `strip`)."""
    if mode not in {"keep", "endnotes", "strip"}:
        raise InlineNoteError("INVALID_NOTE_MODE", f"Unsupported note mode {mode!r}; expected keep|endnotes|strip.")
    spans = parse_inline_notes(text)
    if not spans or mode == "keep":
        return text, spans

    parts: list[str] = []
    last = 0
    for sp in spans:
        segment = text[last:sp.start]
        if mode=="strip" and parts and parts[-1].endswith((" ", "\t")):
            segment = segment.lstrip(" \t")
        if segment:
            parts.append(segment)
        if mode == "endnotes":
            parts.append(f"[{sp.index}]")
        last = sp.end
    tail = text[last:]
    if mode=="strip" and parts and parts[-1].endswith((" ", "\t")):
        tail = tail.lstrip(" \t")
    body = "".join(parts)+tail
    if mode == "strip":
        return body, spans

    note_lines = [f"[{sp.index}] {sp.plain_text}" for sp in spans]
    rendered = body.rstrip() + f"\n\n---\n{endnotes_heading}:\n" + "\n".join(note_lines) + "\n"
    return rendered, spans


def _inline_md_to_xhtml(s: str) -> str:
    def render(part):
        esc = html.escape(part, quote=False)
        esc = _INLINE_BOLD_RE.sub(r"<strong>\1</strong>", esc)
        return _INLINE_ITALIC_RE.sub(r"<em>\1</em>", esc)
    parts = re.split(r"(\x60[^\x60\n]*\x60)",s)
    return "".join(html.escape(t,quote=False) if i%2 else render(t) for i,t in enumerate(parts))


def render_paragraph_for_epub_xhtml(
    para_text: str,
    *,
    chapter_num: int,
    start_index: int = 1,
) -> tuple[str, list[tuple[int, str]], int]:
    """Convert one paragraph containing [[note: ...]] into EPUB 3 XHTML with epub:type='noteref'."""
    spans = parse_inline_notes(para_text)
    if not spans:
        return _inline_md_to_xhtml(para_text), [], start_index

    parts: list[str] = []
    asides: list[tuple[int, str]] = []
    last = 0
    cur_idx = start_index
    for sp in spans:
        parts.append(_inline_md_to_xhtml(para_text[last : sp.start]))
        fn_id = f"fn-c{chapter_num}-{cur_idx}"
        ref_id = f"ref-c{chapter_num}-{cur_idx}"
        parts.append(
            f'<a epub:type="noteref" id="{ref_id}" href="#{fn_id}" class="noteref">[{cur_idx}]</a>'
        )
        asides.append((cur_idx, _inline_md_to_xhtml(sp.raw_body)))
        cur_idx += 1
        last = sp.end
    parts.append(_inline_md_to_xhtml(para_text[last:]))
    return "".join(parts), asides, cur_idx


def build_epub_footnotes_section(chapter_num: int, asides: list[tuple[int, str]]) -> str:
    """Build valid EPUB 3 <section epub:type='footnotes'> with <aside epub:type='footnote'> items."""
    if not asides:
        return ""
    rows = ['<section epub:type="footnotes" class="footnotes"><hr/>']
    for idx, body_xhtml in asides:
        fn_id = f"fn-c{chapter_num}-{idx}"
        ref_id = f"ref-c{chapter_num}-{idx}"
        rows.append(
            f'<aside id="{fn_id}" epub:type="footnote"><p>'
            f'<a href="#{ref_id}">[{idx}]</a> {body_xhtml}</p></aside>'
        )
    rows.append("</section>")
    return "\n".join(rows)


def extract_chapter_note_manifest(
    chapter_num: int,
    chapter_title: str,
    chapter_text: str,
    *,
    max_note_chars: int | None = None,
) -> dict[str, Any]:
    """Validate and extract machine-readable note metadata for export_manifest.json."""
    spans = validate_inline_notes(chapter_text, max_note_chars=max_note_chars, chapter_id=chapter_num)
    return {
        "chapter": chapter_num,
        "title": chapter_title,
        "content_sha256": hashlib.sha256(chapter_text.encode("utf-8")).hexdigest(),
        "note_count": len(spans),
        "max_note_chars_observed": max((len(sp.plain_text) for sp in spans), default=0),
        "notes": [
            {
                "index": sp.index,
                "line": sp.line,
                "char_len": len(sp.plain_text),
                "note_sha256": sp.note_sha256,
                "plain_text": sp.plain_text,
            }
            for sp in spans
        ],
    }

#!/usr/bin/env python3
"""UNTW W5 Multi-Format & EPUB 3 Export Helper."""

from __future__ import annotations

import html
import io
import os
import re
import string
import sys
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.helpers import inline_notes  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402

EPUB_CSS = """/* UNTW Dark/Sepia-Safe EPUB 3 Stylesheet */
body {
  line-height: 1.65;
  margin: 1.2em;
  font-family: "Noto Serif", "Times New Roman", Cambria, serif;
}
html[dir="rtl"] body {
  direction: rtl;
  text-align: right;
}
h1, h2 {
  text-align: center;
  margin: 1.4em 0 1em 0;
  line-height: 1.3;
}
p {
  text-indent: 1.5em;
  margin: 0.45em 0;
}
hr.scene-break {
  border: 0;
  border-top: 1px solid currentColor;
  opacity: 0.35;
  width: 36%;
  margin: 1.5em auto;
}
"""

TOC_TITLE_BY_LANG = {
    "vi": "Mục Lục",
    "en": "Table of Contents",
    "zh": "目录",
    "ja": "目次",
    "ko": "목차",
    "es": "Índice",
    "id": "Daftar Isi",
    "pt": "Sumário",
    "ru": "Содержание",
    "th": "สารบัญ",
    "fr": "Table des matières",
    "de": "Inhaltsverzeichnis",
    "ar": "فهرس الفصول",
    "tr": "İçindekiler",
    "it": "Indice",
    "hi": "विषय-सूची",
}

SCENE_BREAK_RE = re.compile(r"^\s*(?:\*{3,}|-{3,}|\*\s+\*\s+\*|＊\s*＊\s*＊)\s*$")
_DIVIDER_LINE_RE = re.compile(
    r"^\s*(?:[-_=~*＊—–―─━•·・]{3,}|(?:\*\s+){2,}\*|(?:\＊\s+){2,}\＊|(?:-\s+){2,}-)\s*$"
)
_DASH_RULE_DIVIDER_RE = re.compile(r"^\s*(?:[-_=~—–―─━]{3,}|(?:-\s+){2,}-)\s*$")
_AUTHOR_NOTE_LABEL_RE = re.compile(
    r"^\s*(?:[\[(（【*]*\s*)?"
    r"(?:"
    r"(?:Author|Editor)[’']?s?\s+Notes?(?:\s*[:：\-—–]|$)"
    r"|A/N(?:\s*[:：\-—–]|$)"
    r"|From\s+the\s+Author(?:\s*[:：\-—–]|$)"
    r"|Afterword(?:\s*[:：\-—–]|$)"
    r"|P\.?S\.?\s*[:：]"
    r"|Ghi\s+chú\s+(?:của\s+)?tác\s+giả(?:\s*[:：\-—–]|$)"
    r"|Lời\s+tác\s+giả(?:\s*[:：\-—–]|$)"
    r"|Tác\s+giả\s+(?:nói|nhắn|ghi\s+chú|lời)(?:\s*[:：\-—–]|$)"
    r"|T/G\s*[:：]"
    r"|Tái\s+bút\s*[:：]"
    r"|Hậu\s+ký(?:\s*[:：\-—–]|$)"
    r"|作者(?:的话|的話|有话说|有話說|菌|留言|寄语|寄語)"
    r"|作话(?:\s*[:：\-—–]|$)"
    r"|本章完"
    r"|あとがき(?:\s*[:：\-—–]|$)"
    r"|作者(?:より|コメント|の一言)"
    r"|작가의\s*말(?:\s*[:：\-—–]|$)"
    r"|작가\s*후기(?:\s*[:：\-—–]|$)"
    r")",
    re.IGNORECASE,
)

_HEADING_SUBTITLE_SPLIT_RE = re.compile(
    r"^(?:\*{0,3}\s*)?(?:(?:Chapter|Ch\.|Chương|Chuong|Hồi|Hoi|Chapitre|Capítulo|Capitulo|Kapitel|Глава|Bab|Bölüm|Bolum|Capitolo|ตอนที่|บทที่|الفصل|अध्याय)\s*[0-9\uff10-\uff19\u0660-\u0669\u06f0-\u06f9\u0966-\u096f\u0e50-\u0e59IVXLCDM]+(?:\.[0-9]+)?"
    r"|第[0-9\uff10-\uff19一二三四五六七八九十百千万萬两兩零〇]+[章话話回节節卷集幕部編]"
    r"|(?:제\s*)?[0-9\uff10-\uff19]+\s*[화장話])"
    r"\s*(?:[:：.\-—–|]|\u3000|\s+)\s*(.+)$",
    re.IGNORECASE,
)

ALLOWED_SPLIT_MODES = frozenset({"single_file", "per_chapter", "every_n_chapters"})
_SAFE_FORMAT_SPEC_RE = re.compile(r"^[0-9]*[dxX]?$")


def _safe_format_template(tpl: str, values: dict[str, Any], allowed_fields: frozenset[str], *, label: str) -> str:
    """Safely render declarative format templates using string.Formatter (blocks ./[/!/unknown fields)."""
    out: list[str] = []
    formatter = string.Formatter()
    try:
        parsed = list(formatter.parse(tpl))
    except ValueError as exc:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_SYNTAX", f"Invalid {label} template {tpl!r}: {exc}") from exc
    for literal_text, field_name, format_spec, conversion in parsed:
        out.append(literal_text)
        if field_name is None:
            continue
        if conversion is not None:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_FIELD", f"{label} template forbids conversion '!{conversion}' in {tpl!r}.")
        if not field_name or "." in field_name or "[" in field_name or "]" in field_name:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_TEMPLATE_FIELD",
                f"{label} template forbids positional/attribute/subscript placeholder {{{field_name}}}; allowed: {sorted(allowed_fields)}.",
            )
        if field_name not in allowed_fields:
            raise c.UNTWError(
                c.EXIT_USAGE,
                "INVALID_TEMPLATE_FIELD",
                f"{label} template placeholder {{{field_name}}} not in allowlist {sorted(allowed_fields)}.",
            )
        spec = format_spec or ""
        if spec:
            if not _SAFE_FORMAT_SPEC_RE.fullmatch(spec):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_SPEC", f"{label} template uses disallowed format spec {spec!r}.")
            width_nums = [int(n) for n in re.findall(r"\d+", spec)]
            if any(w > 12 for w in width_nums):
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_SPEC", f"{label} template format spec width exceeds cap (12): {spec!r}.")
        try:
            rendered_val = format(values[field_name], spec)
        except (KeyError, ValueError, TypeError) as exc:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_SYNTAX", f"{label} formatting error: {exc}") from exc
        if len(rendered_val) > 512:
            raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_SPEC", f"{label} rendered placeholder {{{field_name}}} exceeds safe length.")
        out.append(rendered_val)
    return "".join(out)


def _extract_heading_subtitle(heading: str) -> str:
    s = heading.strip()
    m = _HEADING_SUBTITLE_SPLIT_RE.match(s)
    if m:
        return m.group(1).strip()
    for sep in (":", "：", "—", "–", "\u3000"):
        if sep in s:
            return s.split(sep, 1)[1].strip()
    return ""


def _line_outside_inline_notes(line: str) -> str | None:
    """Return text outside [[note: ...]] spans so translator notes are never mistaken for author notes."""
    if inline_notes.OPEN_MARKER not in line:
        return line
    try:
        spans = inline_notes.parse_inline_notes(line)
    except inline_notes.InlineNoteError:
        return None
    if not spans:
        return line
    parts: list[str] = []
    last = 0
    for sp in spans:
        parts.append(line[last : sp.start])
        last = sp.end
    parts.append(line[last:])
    return " ".join(parts)


def process_author_notes(
    text: str,
    policy: dict[str, Any] | None,
    *,
    chapter_num: int | None = None,
    strip_override: bool | None = None,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep author notes by default; when stripping is enabled, remove real author-note blocks only.

    Preserves scene breaks, main prose following an author-note block, and translator inline notes.
    Ambiguous dividers without an explicit author-note label are kept and reported in warnings.
    """
    pol = policy if isinstance(policy, dict) else {}
    should_strip = bool(strip_override) if strip_override is not None else bool(pol.get("strip_in_publish", False))
    if not should_strip:
        return text, [], []

    policy_pats: list[re.Pattern[str]] = []
    for raw_pat in pol.get("separator_patterns") or []:
        if isinstance(raw_pat, str) and raw_pat.strip():
            try:
                # Only the old bundled EN pattern treated ordinary "An ..." as a note.
                if raw_pat == r"^\s*(?:Author'?s?\s+Note|A/N|AN[:\s]|Before\s+the\s+Chapter|After\s+the\s+Chapter|Editor'?s?\s+Note)\b":
                    raw_pat = r"^\s*(?:(?-i:AN)|(?:Before|After)\s+the\s+Chapter)\s*(?:[:：\-—–]|$)"
                policy_pats.append(re.compile(raw_pat, re.IGNORECASE))
            except re.error as exc:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_AUTHOR_NOTE_PATTERN", f"Invalid author note regex {raw_pat!r}: {exc}") from exc

    def _is_divider(ln: str) -> bool:
        return bool(_DIVIDER_LINE_RE.match(ln))

    def _matches_policy_divider(ln: str) -> bool:
        return _is_divider(ln) and any(p.search(ln) for p in policy_pats)

    def _is_explicit_author_label(ln: str, *, framed=False) -> bool:
        if _is_divider(ln):
            return False
        outside = _line_outside_inline_notes(ln)
        if outside is None:
            return False
        s = outside.strip()
        if not s:
            return False
        # A postscript embedded in prose is not an author block by itself.
        if not framed and re.match(r"(?i)^P\.?S\.?\s*[:：]", s):
            return False
        if re.match(r"(?i)^Author'?s?\s+Note\b", s) and not _AUTHOR_NOTE_LABEL_RE.search(s):
            return False
        if _AUTHOR_NOTE_LABEL_RE.search(s):
            return True
        return any(p.search(s) for p in policy_pats)

    def _is_author_note_section_header(ln: str) -> bool:
        outside = _line_outside_inline_notes(ln)
        if outside is None:
            return False
        s = outside.strip()
        if not s or (len(s) >= 2 and s[0] in "([【（《「『" and s[-1] in ")]】）》」』"):
            return False
        m = _AUTHOR_NOTE_LABEL_RE.match(s)
        if not m:
            return False
        rest = s[m.end() :].lstrip(" :：-—–").strip()
        if not rest:
            return True
        if len(s) > 90 or len(rest) > 75:
            return False
        if re.search(r"(?:[.!?。！？…](?:\s|$)|[,，;；])", rest):
            return False
        if re.match(r"^(?:cảm\s+ơn|đa\s+tạ|cầu\s+|xin\s+|thanks?\b|thank\s+you\b)", rest, re.I):
            return False
        return True

    if inline_notes.OPEN_MARKER in text:
        try:
            text_for_scan = inline_notes.normalize_multiline_inline_notes(text)
        except inline_notes.InlineNoteError:
            text_for_scan = text
    else:
        text_for_scan = text
    lines = text_for_scan.splitlines()
    n = len(lines)
    if n <= 1:
        return text, [], []

    def _next_nonempty(start: int) -> int | None:
        for k in range(start, n):
            if lines[k].strip():
                return k
        return None

    def _prev_nonempty(end_excl: int) -> int | None:
        for k in range(end_excl - 1, 0, -1):
            if lines[k].strip():
                return k
        return None

    def _find_closing_divider(note_start: int) -> int | None:
        """Return closing divider index for a framed author-note block if prose resumes after it."""
        para_count = 0
        nonempty_lines = 0
        total_chars = 0
        in_para = False
        for k in range(note_start, n):
            s = lines[k].strip()
            if not s:
                in_para = False
                continue
            if _is_divider(lines[k]):
                if _next_nonempty(k + 1) is not None and para_count <= 4 and nonempty_lines <= 8 and total_chars <= 1500:
                    return k
                return None
            if not in_para:
                para_count += 1
                in_para = True
            nonempty_lines += 1
            total_chars += len(s)
            if para_count > 4 or nonempty_lines > 8 or total_chars > 1500:
                return None
        return None

    def continued(start):
        for j in range(start+1,n):
            if _is_divider(lines[j]):
                break
            if re.match(r"""^\s*[“‘「『"«—–]""",lines[j]) or "[[note:" in lines[j]:
                if any(line.strip() for line in lines[start+1:j]):
                    warnings.append(dict(chapter=chapter_num,line=start+1,reason="ambiguous_tail_kept",preview=lines[start][:80]))
                return True
        return False

    kept: list[str] = [lines[0]]
    stripped_blocks: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    i = 1
    while i < n:
        ln = lines[i]
        if not ln.strip():
            if stripped_blocks and stripped_blocks[-1]["end_line"]==i and kept and not kept[-1].strip():
                i += 1
                continue
            kept.append(ln)
            i += 1
            continue

        if _is_divider(ln):
            nxt = _next_nonempty(i + 1)
            if nxt is None:
                if _matches_policy_divider(ln):
                    warnings.append({
                        "chapter": chapter_num,
                        "line": i + 1,
                        "text": ln.strip(),
                        "reason": "ambiguous_divider_kept",
                    })
                kept.append(ln)
                i += 1
                continue

            if _is_explicit_author_label(lines[nxt], framed=True):
                closing_div = _find_closing_divider(nxt + 1)
                if closing_div is not None:
                    stripped_blocks.append({
                        "chapter": chapter_num,
                        "start_line": i + 1,
                        "end_line": closing_div + 1,
                        "preview": lines[nxt].strip()[:80],
                    })
                    i = closing_div + 1
                    continue
                j = nxt+1
                if not continued(nxt):
                    if (
                        _prev_nonempty(i) is not None
                        and not any(_is_divider(lines[k]) for k in range(nxt + 1, n))
                        and _is_author_note_section_header(lines[nxt])
                    ):
                        j = n
                    else:
                        while j<n and lines[j].strip() and not _is_divider(lines[j]):
                            j += 1
                stripped_blocks.append({
                    "chapter": chapter_num,
                    "start_line": i + 1,
                    "end_line": j,
                    "preview": lines[nxt].strip()[:80],
                })
                i = j
                continue

            # Bare divider NOT followed by an explicit author-note label: NEVER truncate; warn if ambiguous.
            is_ambiguous = _matches_policy_divider(ln)
            if not is_ambiguous and _DASH_RULE_DIVIDER_RE.match(ln) and _prev_nonempty(i) is not None:
                tail_nonempty = [lines[k].strip() for k in range(nxt, n) if lines[k].strip()]
                has_later_divider = any(_is_divider(lines[k]) for k in range(nxt, n))
                if not has_later_divider and 1 <= len(tail_nonempty) <= 3 and sum(len(x) for x in tail_nonempty) <= 280:
                    is_ambiguous = True
            if is_ambiguous:
                warnings.append({
                    "chapter": chapter_num,
                    "line": i + 1,
                    "text": ln.strip(),
                    "reason": "ambiguous_divider_kept",
                })
            kept.append(ln)
            i += 1
            continue

        if _is_explicit_author_label(ln):
            j = i+1
            if not continued(i):
                while j < n and lines[j].strip() and not _is_divider(lines[j]):
                    j += 1
            nxt = _next_nonempty(j)
            if nxt is not None and _is_divider(lines[nxt]) and _prev_nonempty(i) is None:
                stripped_blocks.append({
                    "chapter": chapter_num,
                    "start_line": i + 1,
                    "end_line": nxt + 1,
                    "preview": ln.strip()[:80],
                })
                i = nxt + 1
                continue
            stripped_blocks.append({
                "chapter": chapter_num,
                "start_line": i + 1,
                "end_line": j,
                "preview": ln.strip()[:80],
            })
            i = j
            continue

        kept.append(ln)
        i += 1

    if not stripped_blocks:
        return text, [], warnings

    def first_prose(rows):
        return next((i for i,line in enumerate(rows) if i and not _is_divider(line)
                     and (_line_outside_inline_notes(line) or "").strip()),None)
    first = first_prose(lines)
    if first is not None and first_prose(kept) is None:
        warnings.append(dict(chapter=chapter_num,line=first+1,reason="ambiguous_whole_chapter_kept",
                             separator="",preview=lines[first][:80]))
        return text, [], warnings
    cleaned_lines = kept
    return "\n".join(cleaned_lines).rstrip() + "\n", stripped_blocks, warnings


def cover_options(args, novel_dir):
    """Read an optional local cover once. Detect media type from bytes."""
    author = getattr(args,"author",None)
    if author is not None and (not author.strip() or re.search(r"[\x00-\x1f]",author)):
        raise c.UNTWError(c.EXIT_USAGE,"INVALID_AUTHOR","Provide a non-empty name")
    cover = None
    if getattr(args,"cover",None):
        root = c.assert_no_junction_escape(novel_dir/"assets",novel_dir)
        source = Path(args.cover)
        if not source.is_absolute():
            source = source.absolute() if source.is_file() else root/source
        path = c.assert_no_junction_escape(source,root)
        data = c.read_bytes_strict(path)
        if data.startswith(b"\x89PNG\r\n\x1a\n") and path.suffix.lower()==".png":
            cover = ("png","image/png",data)
        elif data.startswith(b"\xff\xd8\xff") and path.suffix.lower() in {".jpg",".jpeg"}:
            cover = ("jpg","image/jpeg",data)
        else:
            raise c.UNTWError(c.EXIT_USAGE,"INVALID_COVER","Use a PNG or JPEG file matching its extension")
    return dict(cover=cover,author=author)


def _build_epub3_bytes(
    *,
    title: str,
    lang: str,
    book_uuid: str,
    chapters: list[tuple[int, str, str]],
    toc_title: str | None = None,
    rtl: bool = False,
    note_mode: str = "keep",
    cover: tuple[str,str,bytes] | None = None,
    author: str | None = None,
) -> bytes:
    """Build valid EPUB 3 archive (uncompressed mimetype first, OPF, nav.xhtml, toc.ncx, EPUB 3 footnotes, RTL support, dark-safe CSS)."""
    resolved_toc = (toc_title or "").strip() or TOC_TITLE_BY_LANG.get(lang.split("-", 1)[0].lower(), "Table of Contents")
    dir_attr = ' dir="rtl"' if rtl else ""
    spine_dir_attr = ' page-progression-direction="rtl"' if rtl else ""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        # 1. mimetype MUST be first, uncompressed ZIP_STORED, no extra field
        mi = zipfile.ZipInfo("mimetype")
        mi.compress_type = zipfile.ZIP_STORED
        zf.writestr(mi, b"application/epub+zip")

        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
            '  <rootfiles>\n'
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
            '  </rootfiles>\n'
            '</container>\n',
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr("OEBPS/style.css", EPUB_CSS.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

        manifest_items = [
            '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
            '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
            '    <item id="css" href="style.css" media-type="text/css"/>',
        ]
        extra_metadata = f'    <dc:creator>{html.escape(author)}</dc:creator>\n' if author else ""
        if cover:
            ext,media,content = cover
            filename = f"cover.{ext}"
            zf.writestr("OEBPS/"+filename,content)
            manifest_items.append(f'    <item id="cover-image" href="{filename}" media-type="{media}" properties="cover-image"/>')
            extra_metadata += '    <meta name="cover" content="cover-image"/>\n'
        spine_items: list[str] = []
        nav_lis: list[str] = []
        ncx_points: list[str] = []

        for idx, (ch_num, heading, body_text) in enumerate(chapters, start=1):
            cid = f"ch{idx:04d}"
            fname = f"{cid}.xhtml"
            manifest_items.append(f'    <item id="{cid}" href="{fname}" media-type="application/xhtml+xml"/>')
            spine_items.append(f'    <itemref idref="{cid}"/>')
            esc_h = html.escape(heading)
            nav_lis.append(f'      <li><a href="{fname}">{esc_h}</a></li>')
            ncx_points.append(
                f'    <navPoint id="np-{idx}" playOrder="{idx}">'
                f'<navLabel><text>{esc_h}</text></navLabel><content src="{fname}"/></navPoint>'
            )
            eff_body = body_text
            if note_mode == "strip":
                eff_body, _ = inline_notes.render_notes_for_text(eff_body, mode="strip")
            else:
                eff_body = inline_notes.normalize_multiline_inline_notes(eff_body)
            para_html: list[str] = []
            ch_asides: list[tuple[int, str]] = []
            fn_cursor = 1
            in_quote = False
            for ln in c.trim_orphan_scene("\n".join(eff_body.splitlines()[1:])).splitlines():
                s = ln.strip()
                quote = bool(re.match(r"^>(?:\s|$)",s))
                if quote != in_quote:
                    para_html.append("  <blockquote>" if quote else "  </blockquote>")
                    in_quote = quote
                if quote:
                    s = s[1:].strip()
                if not s:
                    continue
                if not quote and SCENE_BREAK_RE.match(s):
                    para_html.append('  <hr class="scene-break" />')
                    continue
                p_xhtml, p_asides, fn_cursor = inline_notes.render_paragraph_for_epub_xhtml(
                    s, chapter_num=ch_num, start_index=fn_cursor)
                ch_asides.extend(p_asides)
                para_html.append(f"  <p>{p_xhtml}</p>")
            if in_quote:
                para_html.append("  </blockquote>")
            footnotes_block = inline_notes.build_epub_footnotes_section(ch_num, ch_asides)
            if footnotes_block:
                para_html.append(footnotes_block)
            ch_xhtml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE html>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{html.escape(lang)}" lang="{html.escape(lang)}"{dir_attr}>\n'
                f'<head><meta charset="utf-8"/><title>{esc_h}</title>'
                '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
                f'<body>\n  <h1>{esc_h}</h1>\n'
                + "\n".join(para_html)
                + "\n</body>\n</html>\n"
            )
            zf.writestr(f"OEBPS/{fname}", ch_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

        nav_xhtml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE html>\n'
            f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{html.escape(lang)}" lang="{html.escape(lang)}"{dir_attr}>\n'
            f'<head><meta charset="utf-8"/><title>{html.escape(resolved_toc)}</title></head>\n'
            f'<body><nav epub:type="toc" id="toc"><h1>{html.escape(resolved_toc)}</h1><ol>\n'
            + "\n".join(nav_lis)
            + "\n</ol></nav></body>\n</html>\n"
        )
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

        toc_ncx = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
            f'  <head><meta name="dtb:uid" content="{html.escape(book_uuid)}"/></head>\n'
            f'  <docTitle><text>{html.escape(title)}</text></docTitle>\n'
            '  <navMap>\n'
            + "\n".join(ncx_points)
            + "\n  </navMap>\n</ncx>\n"
        )
        zf.writestr("OEBPS/toc.ncx", toc_ncx.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

        content_opf = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">\n'
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
            f'    <dc:identifier id="bookid">{html.escape(book_uuid)}</dc:identifier>\n'
            f'    <dc:title>{html.escape(title)}</dc:title>\n'
            f'    <dc:language>{html.escape(lang)}</dc:language>\n'
            f'    <meta property="dcterms:modified">{c.utc_now_iso()}</meta>\n'
            f'{extra_metadata}  </metadata>\n'
            '  <manifest>\n'
            + "\n".join(manifest_items)
            + "\n  </manifest>\n"
            f'  <spine toc="ncx"{spine_dir_attr}>\n'
            + "\n".join(spine_items)
            + "\n  </spine>\n"
            '</package>\n'
        )
        zf.writestr("OEBPS/content.opf", content_opf.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def verify_epub3_export_gate(
    epub_bytes: bytes,
    expected_lang: str,
    expected_chapter_count: int,
    expected_chapters: list[tuple[int, str, str]] | None = None,
    *,
    expected_rtl: bool = False,
    expected_note_mode: str = "keep",
) -> None:
    """EPUB 3 readback verifier: mimetype, OPF/nav/ncx 1:1 spine parity, xml:lang/dir/RTL, ordered text & note links."""
    with zipfile.ZipFile(io.BytesIO(epub_bytes), "r") as zf:
        if zf.testzip() is not None:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_CRC_INVALID", "EPUB 3 archive failed ZIP CRC check.")
        infos = zf.infolist()
        if not infos or infos[0].filename != "mimetype" or infos[0].compress_type != zipfile.ZIP_STORED:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_MIMETYPE_INVALID", "mimetype must be first uncompressed ZIP_STORED entry.")
        if zf.read("mimetype") != b"application/epub+zip":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_MIMETYPE_INVALID", "Invalid mimetype payload.")
        names = set(zf.namelist())
        for req in ("META-INF/container.xml", "OEBPS/content.opf", "OEBPS/nav.xhtml", "OEBPS/toc.ncx", "OEBPS/style.css"):
            if req not in names:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_MISSING_MEMBER", f"Missing {req}")

        opf = ET.fromstring(zf.read("OEBPS/content.opf"))
        lang_elems = [e.text for e in opf.iter() if e.tag.endswith("language") and e.text]
        if expected_lang not in lang_elems:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_LANG_MISMATCH", f"OPF dc:language {lang_elems} != {expected_lang}")

        spine_elem = next((e for e in opf.iter() if e.tag.endswith("spine")), None)
        spine_ppd = spine_elem.attrib.get("page-progression-direction") if spine_elem is not None else None
        if expected_rtl:
            if spine_ppd != "rtl":
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "EPUB3_RTL_SPINE_MISSING",
                    "RTL EPUB 3 requires page-progression-direction='rtl' on <spine>.",
                )
        elif spine_ppd == "rtl":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_UNEXPECTED_RTL_SPINE", "LTR EPUB 3 must not declare page-progression-direction='rtl'.")

        manifest_hrefs: dict[str, str] = {}
        for elem in opf.iter():
            if elem.tag.endswith("item") and elem.attrib.get("id") and elem.attrib.get("href"):
                manifest_hrefs[elem.attrib["id"]] = elem.attrib["href"]

        spine_refs = [e.attrib.get("idref", "") for e in opf.iter() if e.tag.endswith("itemref")]
        if len(spine_refs) != expected_chapter_count:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_SPINE_MISMATCH", f"Spine count {len(spine_refs)} != {expected_chapter_count}")
        if len(set(spine_refs)) != len(spine_refs):
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_SPINE_DUPLICATE", f"Duplicate spine idref detected: {spine_refs}")

        spine_hrefs: list[str] = []
        for idref in spine_refs:
            href = manifest_hrefs.get(idref)
            if not href or f"OEBPS/{href}" not in names:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_SPINE_BROKEN_REF", f"Spine idref {idref!r} -> {href!r} missing from archive")
            spine_hrefs.append(href)

        nav_root = ET.fromstring(zf.read("OEBPS/nav.xhtml"))
        xml_lang = nav_root.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") or nav_root.attrib.get("lang")
        if xml_lang != expected_lang:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_NAV_LANG_MISMATCH", f"nav.xhtml xml:lang {xml_lang!r} != {expected_lang!r}")
        if expected_rtl and nav_root.attrib.get("dir") != "rtl":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_RTL_NAV_MISSING", "RTL EPUB 3 requires dir='rtl' on nav.xhtml <html>.")
        if not expected_rtl and nav_root.attrib.get("dir") == "rtl":
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_UNEXPECTED_RTL_NAV", "LTR EPUB 3 must not declare dir='rtl' on nav.xhtml.")
        nav_hrefs = [a.attrib.get("href", "") for a in nav_root.iter() if a.tag.endswith("}a") or a.tag == "a"]
        if nav_hrefs != spine_hrefs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_NAV_SPINE_MISMATCH", f"nav.xhtml links {nav_hrefs} != spine {spine_hrefs}")

        ncx = ET.fromstring(zf.read("OEBPS/toc.ncx"))
        ncx_srcs = [e.attrib.get("src", "") for e in ncx.iter() if e.tag.endswith("content")]
        if ncx_srcs != spine_hrefs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_NCX_MISMATCH", f"toc.ncx targets {ncx_srcs} != spine {spine_hrefs}")

        for idx, href in enumerate(spine_hrefs):
            xhtml_raw = zf.read(f"OEBPS/{href}").decode("utf-8")
            root = ET.fromstring(xhtml_raw)
            ch_lang = root.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") or root.attrib.get("lang")
            if ch_lang != expected_lang:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "EPUB3_CHAPTER_LANG_MISMATCH",
                    f"{href} xml:lang {ch_lang!r} != {expected_lang!r}",
                )
            if expected_rtl and root.attrib.get("dir") != "rtl":
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "EPUB3_RTL_CHAPTER_MISSING",
                    f"RTL EPUB 3 requires dir='rtl' on chapter {href} <html>.",
                )
            if not expected_rtl and root.attrib.get("dir") == "rtl":
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "EPUB3_UNEXPECTED_RTL_CHAPTER",
                    f"LTR EPUB 3 must not declare dir='rtl' on chapter {href}.",
                )

            # Verify bidirectional noteref <-> footnote link integrity unconditionally
            noteref_elems = [
                e for e in root.iter()
                if e.attrib.get("{http://www.idpf.org/2007/ops}type") == "noteref"
            ]
            footnote_elems = [
                e for e in root.iter()
                if e.attrib.get("{http://www.idpf.org/2007/ops}type") == "footnote"
            ]
            noteref_ids = {e.attrib.get("id", "") for e in noteref_elems if e.attrib.get("id")}
            footnote_ids = {e.attrib.get("id", "") for e in footnote_elems if e.attrib.get("id")}
            for nr in noteref_elems:
                nr_href = nr.attrib.get("href", "")
                if not nr_href.startswith("#") or nr_href[1:] not in footnote_ids:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EPUB3_FOOTNOTE_LINK_BROKEN",
                        f"Broken noteref link {nr_href!r} in {href}",
                    )
            for fn in footnote_elems:
                backlinks = [
                    a.attrib.get("href", "")
                    for a in fn.iter()
                    if (a.tag.endswith("}a") or a.tag == "a") and a.attrib.get("href", "").startswith("#")
                ]
                if not any(bl[1:] in noteref_ids for bl in backlinks):
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EPUB3_FOOTNOTE_BACKLINK_BROKEN",
                        f"Missing or broken footnote backlink for {fn.attrib.get('id', '')!r} in {href}",
                    )

            if expected_chapters:
                _ch, heading, body_text = expected_chapters[idx]
                h1s = ["".join(e.itertext()) for e in root.iter() if e.tag.endswith("}h1") or e.tag == "h1"]
                if len(h1s) != 1 or h1s[0] != heading:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_READBACK_MISMATCH", f"Heading mismatch in {href} readback")
                body_el = next((e for e in root if e.tag.endswith("}body") or e.tag == "body"), root)
                def visible(s):
                    return "".join(ET.fromstring("<p>"+inline_notes._inline_md_to_xhtml(s)+"</p>").itertext())
                got_paras, got_quotes = [], []
                for block in body_el:
                    quoted = block.tag.split("}")[-1] == "blockquote"
                    for el in (list(block) if quoted else [block]):
                        if el.tag.split("}")[-1] == "p":
                            got_paras.append("".join(el.itertext()))
                            got_quotes.append(quoted)
                norm_body = inline_notes.normalize_multiline_inline_notes(body_text)
                if expected_note_mode == "strip":
                    norm_body = inline_notes.render_notes_for_text(norm_body,mode="strip")[0]
                want_paras_raw, want_quotes = [], []
                for ln in c.trim_orphan_scene("\n".join(norm_body.splitlines()[1:])).splitlines():
                    s = ln.strip()
                    quoted = bool(re.match(r"^>(?:\s|$)",s))
                    if quoted:
                        s = s[1:].strip()
                    if s and (quoted or not SCENE_BREAK_RE.match(s)):
                        want_paras_raw.append(s)
                        want_quotes.append(quoted)
                if got_quotes != want_quotes:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED,"EPUB3_READBACK_MISMATCH","Paragraph or quotation structure changed")
                has_inline_notes = any(inline_notes.OPEN_MARKER in p for p in want_paras_raw)
                if has_inline_notes:
                    want_transformed_paras: list[str] = []
                    want_fn_map: dict[str, str] = {}
                    fn_cursor = 1
                    for p_raw in want_paras_raw:
                        if inline_notes.OPEN_MARKER in p_raw:
                            p_xhtml, p_asides, fn_cursor = inline_notes.render_paragraph_for_epub_xhtml(
                                p_raw, chapter_num=_ch, start_index=fn_cursor
                            )
                            p_node = ET.fromstring(f'<p xmlns:epub="http://www.idpf.org/2007/ops">{p_xhtml}</p>')
                            want_transformed_paras.append("".join(p_node.itertext()))
                            for fn_i, body_x in p_asides:
                                f_node = ET.fromstring(f"<p>{body_x}</p>")
                                want_fn_map[f"fn-c{_ch}-{fn_i}"] = f"[{fn_i}] " + "".join(f_node.itertext())
                        else:
                            want_transformed_paras.append(visible(p_raw))
                    want_stripped_paras = [
                        visible(stripped_p)
                        for p_raw in want_paras_raw
                        if (stripped_p := inline_notes.render_notes_for_text(p_raw, mode="strip")[0].strip())
                    ]
                    if (
                        expected_note_mode == "strip"
                        and got_paras == want_stripped_paras
                        and not noteref_elems
                        and not footnote_elems
                    ):
                        pass
                    else:
                        if got_paras != want_transformed_paras:
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "EPUB3_READBACK_MISMATCH",
                                f"Ordered inline-note paragraph readback mismatch in {href}",
                            )
                        got_noterefs = [e.attrib.get("href", "").lstrip("#") for e in noteref_elems]
                        got_footnotes = {
                            e.attrib.get("id", ""): "".join(e.itertext()).strip()
                            for e in footnote_elems
                        }
                        if got_noterefs != list(want_fn_map.keys()) or got_footnotes != want_fn_map:
                            raise c.UNTWError(
                                c.EXIT_GATE_BLOCKED,
                                "EPUB3_FOOTNOTE_READBACK_MISMATCH",
                                f"EPUB 3 noteref/footnote content mismatch in {href}",
                            )
                elif got_paras != [visible(p) for p in want_paras_raw]:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EPUB3_READBACK_MISMATCH",
                        f"Ordered paragraph readback mismatch in {href}: got {len(got_paras)} vs expected {len(want_paras_raw)}",
                    )


def _heading(ch, heading):
    return re.sub(rf"\s*<!-- §{ch} -->\s*$","",heading)


_TXT_INLINE = re.compile(
    r"(?<![\w*_`\\])(?P<mark>\*\*|__|`)(?P<body>[^\W\d_]+(?:[ \t]+[^\W\d_]+)*)"
    r"(?P=mark)(?![\w*_`])"
)


def _plain_txt_chapter(text: str) -> str:
    """Unwrap plain prose only, preserving heading, code, escapes and note bytes."""
    head, sep, body = text.partition("\n")
    if not sep or "```" in body or "~~~" in body:
        return text
    pieces = [head, sep]
    start = 0
    for note in inline_notes.parse_inline_notes(body):
        pieces.extend((_TXT_INLINE.sub(r"\g<body>", body[start:note.start]), note.raw_marker))
        start = note.end
    pieces.append(_TXT_INLINE.sub(r"\g<body>", body[start:]))
    return "".join(pieces)


def _stitch_reader_bytes(spans: list[c.ChapterSpan], policy="preserve", note_mode="keep") -> bytes:
    def render(span):
        text = _plain_txt_chapter(span.raw_bytes.decode("utf-8"))
        if note_mode != "keep":
            text = inline_notes.render_notes_for_text(text, mode=note_mode)[0]
        return text.encode("utf-8")
    chunks = [render(s) for s in spans]
    chunks[1:] = [chunk.removeprefix(b"\xef\xbb\xbf") for chunk in chunks[1:]]
    for i in range(len(chunks)-1):
        raw = chunks[i]
        tail = raw[len(raw.rstrip(b"\r\n")):]
        gap = 2 if policy == "single_blank_between_paragraphs" else 1
        if policy == "preserve" and spans[i+1].start_line <= spans[i].start_line:
            # Infer only at a batch boundary from intact adjacent separators.
            neighbours = [chunks[j] for j in (i-1,i+1) if 0 <= j < len(chunks)-1]
            if neighbours and all(x[-4:].replace(b"\r\n",b"\n").endswith(b"\n\n") for x in neighbours):
                gap = 2
        eol = b"\r\n" if raw.endswith(b"\r\n") or (b"\r\n" in raw and not tail) else b"\n"
        chunks[i] += eol * max(0,gap-len(tail.splitlines()))
    return b"".join(chunks)


def _validate_output_filename(raw_fname: str, *, label: str) -> str:
    fname = Path(raw_fname).name
    stem = fname.split(".", 1)[0].rstrip(" ").upper()
    if (
        not fname
        or fname != raw_fname
        or fname.startswith(".")
        or ".." in fname
        or "/" in raw_fname
        or "\\" in raw_fname
        or stem in vs.WIN_RESERVED_NAMES
    ):
        raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_FILENAME_INVALID", f"Invalid {label} filename: {raw_fname!r}")
    return fname


def _render_markdown_chapters(tuples: list[tuple[int, str, str]]) -> bytes:
    md_blocks: list[str] = []
    for _ch, heading, body in tuples:
        lines = body.splitlines()
        parts = []
        quoted = False
        for ln in lines[1:]:
            s = ln.strip()
            if not s:
                quoted = False
                continue
            quote = bool(re.match(r"^>(?:\s|$)",s))
            if parts:
                parts.append("\n" if quoted and quote else "\n\n")
            parts.append(s)
            quoted = quote
        rest = "".join(parts)
        md_blocks.append(f"# {heading}\n\n{rest}" if rest else f"# {heading}")
    return ("\n\n---\n\n".join(md_blocks) + "\n").encode("utf-8")


def _load_custom_template(
    tpl_rel: str,
    workspace: Path,
    nd: Path,
    novel_id: str,
) -> dict[str, Any]:
    tpl_p = c.check_input_path(
        tpl_rel,
        workspace,
        novel_id=novel_id,
        allowed_roots=(nd, workspace / "user_config", workspace / "presets", workspace / "novels" / "_template"),
    )
    if tpl_p.suffix.lower() != ".json":
        raise c.UNTWError(c.EXIT_CONFLICT, "CUSTOM_TEMPLATE_JSON_ONLY", "Declarative custom export template must be .json (executable scripts forbidden).")
    tpl = vs.strict_json_loads(c.read_utf8_strict(tpl_p))
    if not isinstance(tpl, dict):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_CUSTOM_TEMPLATE", "Declarative custom export template must be a JSON object.")
    split_mode = tpl.get("split_mode", "single_file")
    if not isinstance(split_mode, str) or split_mode not in ALLOWED_SPLIT_MODES:
        raise c.UNTWError(
            c.EXIT_USAGE,
            "INVALID_SPLIT_MODE",
            f"Unsupported custom template split_mode {split_mode!r}; allowed: {sorted(ALLOWED_SPLIT_MODES)}.",
        )
    if "strip_author_notes" in tpl and tpl["strip_author_notes"] is not None and not isinstance(tpl["strip_author_notes"], bool):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_CUSTOM_TEMPLATE", "custom template strip_author_notes must be boolean or null.")
    ext = str(tpl.get("file_extension", ".txt"))
    if not ext.startswith(".") or len(ext) < 2 or "/" in ext or "\\" in ext or ".." in ext or ext.lower() == ".py":
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_EXT", f"Invalid extension {ext!r}")
    return tpl


def _verify_text_notes_contract(text: str, *, note_mode: str, expected_note_count: int, label: str) -> None:
    if note_mode == "strip":
        if inline_notes.OPEN_MARKER in text:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EXPORT_READBACK_NOTE_MISMATCH", f"Raw inline note marker remained in stripped output {label}.")
    elif note_mode == "endnotes":
        if inline_notes.OPEN_MARKER in text:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EXPORT_READBACK_NOTE_MISMATCH", f"Raw inline note marker remained in endnotes output {label}.")
        if expected_note_count > 0 and ("Notes:" not in text or "[1]" not in text):
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EXPORT_READBACK_NOTE_MISMATCH", f"Missing rendered endnotes section in {label}.")
    else:
        parsed = inline_notes.parse_inline_notes(text)
        if len(parsed) != expected_note_count:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "EXPORT_READBACK_NOTE_MISMATCH",
                f"Inline note count mismatch in {label}: got {len(parsed)} vs expected {expected_note_count}.",
            )


def _verify_written_outputs(
    *,
    out_dir: Path,
    profile: dict[str, Any],
    selected_chapters: list[int],
    written_meta: list[dict[str, Any]],
    planned_writes: list[tuple[str, bytes]],
    zpath: Path | None,
    rtl: bool,
) -> dict[str, Any]:
    """Reopen every written file and ZIP from disk to verify SHA, UTF-8 encoding, chapter order, boundaries, TOC, notes, and RTL."""
    expected_shas = {fname: c.sha256_bytes(payload) for fname, payload in planned_writes}
    checked_files: list[str] = []
    epub_checked = False
    zip_checked = False

    for item in written_meta:
        fname = item["filename"]
        fpath = out_dir / fname
        if c.is_reparse_or_symlink(fpath) or not fpath.is_file():
            raise c.UNTWError(c.EXIT_IO, "EXPORT_READBACK_MISSING", f"Written export file missing: {fname}")
        if c.sha256_file(fpath) != expected_shas[fname]:
            raise c.UNTWError(c.EXIT_IO, "EXPORT_READBACK_SHA_MISMATCH", f"On-disk SHA mismatch for {fname}")

        kind = item["kind"]
        if kind == "txt":
            text = c.read_utf8_strict(fpath)
            reopened = c.indexed_chapters(fpath, profile, source=False)
            exp_chs = item["chapters"]
            if list(reopened.keys()) != exp_chs:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "EXPORT_READBACK_ORDER_MISMATCH",
                    f"Chapter order/boundary mismatch in {fname}: got {list(reopened.keys())} vs expected {exp_chs}",
                )
            for ch_num, exp_heading in zip(exp_chs, item["headings"]):
                if reopened[ch_num].heading_line != exp_heading:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EXPORT_READBACK_BOUNDARY_MISMATCH",
                        f"Heading mismatch for chapter {ch_num} in {fname}.",
                    )
            _verify_text_notes_contract(
                text,
                note_mode=item["note_mode"],
                expected_note_count=item["note_count"],
                label=fname,
            )
        elif kind == "markdown":
            text = c.read_utf8_strict(fpath)
            got_headings = [ln[2:] for ln in text.splitlines() if ln.startswith("# ")]
            if got_headings != item["headings"]:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "EXPORT_READBACK_ORDER_MISMATCH",
                    f"Markdown chapter headings mismatch in {fname}: got {len(got_headings)} vs expected {len(item['headings'])}",
                )
            _verify_text_notes_contract(
                text,
                note_mode=item["note_mode"],
                expected_note_count=item["note_count"],
                label=fname,
            )
        elif kind == "epub":
            raw_epub = c.read_bytes_strict(fpath)
            verify_epub3_export_gate(
                raw_epub,
                profile["target_language"],
                len(item["tuples"]),
                expected_chapters=item["tuples"],
                expected_rtl=rtl,
                expected_note_mode=item["note_mode"],
            )
            epub_checked = True
        elif kind == "custom":
            text = c.read_utf8_strict(fpath)
            pos = 0
            for hdr in item["headers"]:
                found = text.find(hdr, pos)
                if found < 0:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EXPORT_READBACK_ORDER_MISMATCH",
                        f"Custom export header {hdr!r} missing or out of order in {fname}.",
                    )
                pos = found + len(hdr)
            _verify_text_notes_contract(
                text,
                note_mode=item["note_mode"],
                expected_note_count=item["note_count"],
                label=fname,
            )
        checked_files.append(fname)

    if zpath is not None:
        if c.is_reparse_or_symlink(zpath) or not zpath.is_file():
            raise c.UNTWError(c.EXIT_IO, "EXPORT_READBACK_MISSING", f"Written ZIP missing: {zpath.name}")
        with zipfile.ZipFile(zpath, "r") as zf:
            if zf.testzip() is not None:
                raise c.UNTWError(c.EXIT_IO, "ZIP_CRC_FAIL", f"Reopened ZIP failed CRC check: {zpath.name}")
            got_names = sorted(zf.namelist())
            exp_names = sorted(expected_shas.keys())
            if got_names != exp_names:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "ZIP_READBACK_MEMBERS_MISMATCH",
                    f"ZIP members {got_names} != expected {exp_names}",
                )
            for name in exp_names:
                if c.sha256_bytes(zf.read(name)) != expected_shas[name]:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "ZIP_READBACK_SHA_MISMATCH",
                        f"ZIP member {name!r} SHA mismatch on readback.",
                    )
        zip_checked = True

    return {
        "files_checked": checked_files,
        "chapter_count": len(selected_chapters),
        "order_and_boundaries": True,
        "encoding": "utf-8",
        "epub_toc_and_note_links": epub_checked,
        "rtl": rtl,
        "zip_checked": zip_checked,
    }


def _resolve_export_roots(nd: Path, batch_id: str | None) -> tuple[Path | None, tuple[Path, ...]]:
    novel_exports = nd / "exports"
    if batch_id:
        bd = c.get_batch_dir(nd, batch_id)
        batch_exports = bd / "exports"
        batch_exports.mkdir(parents=True, exist_ok=True)
        return bd, (batch_exports, novel_exports)
    novel_exports.mkdir(parents=True, exist_ok=True)
    return None, (novel_exports,)


def _containing_root(target: Path, roots: tuple[Path, ...]) -> Path:
    t_real = Path(os.path.realpath(target))
    for root in roots:
        r_real = Path(os.path.realpath(root))
        try:
            t_real.relative_to(r_real)
            return root
        except ValueError:
            continue
    raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Path {target} is outside allowed export roots.")


def _display_chapters(parts, rows, edition):
    """Make display copies only after canonical chapter resolution."""
    import dataclasses
    import re
    index = {int(row["canonical_chapter"]): int(row["publish_index"])
             for row in rows if row["edition_id"] == edition}
    labels = [index.get(part.chapter_num,0) for part in parts]
    if not labels or min(labels)<1 or labels != sorted(set(labels)):
        raise c.UNTWError(c.EXIT_CONFLICT, "DISPLAY_SCOPE", "Check missing, duplicate or out-of-order display labels")
    result = []
    for part, label in zip(parts,labels):
        if label == part.chapter_num:
            result.append(part)
            continue
        raw = part.raw_bytes.decode("utf-8")
        line, _, rest = raw.partition("\n")
        number = re.search(r"[0-9]+",line)
        if not number or int(number.group()) != part.chapter_num:
            raise c.UNTWError(c.EXIT_CONFLICT,"DISPLAY_HEADING","Check chapter numbering before exporting")
        heading = line[:number.start()] + str(label) + line[number.end():]
        text = heading + raw[len(line):]
        result.append(dataclasses.replace(part,chapter_num=label,heading_line=heading.strip(),
                                          raw_bytes=text.encode(),normalized_text=text.replace("\r\n","\n")))
    return result


def cmd_w5_export(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    epub_options = cover_options(args,nd)
    batch_id = getattr(args, "batch", None)
    edition_arg = getattr(args, "edition", None)
    if edition_arg is not None:
        c.validate_safe_id(edition_arg, "edition_id", max_len=40)
    reader_file_arg = getattr(args, "reader_file", None)
    publish_only = bool(getattr(args, "publish_only", False))
    reader_only = bool(getattr(args, "reader_only", False))
    author_notes_arg = getattr(args, "author_notes", None)

    if publish_only and reader_only:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_EXPORT_MODE", "Cannot combine --publish-only and --reader-only.")
    if batch_id and reader_file_arg:
        raise c.UNTWError(c.EXIT_USAGE, "AMBIGUOUS_INPUT_SOURCE", "Specify either --batch or --reader-file, not both.")
    if reader_only and author_notes_arg == "strip":
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_READER_OPTION", "Reader export preserves author notes; --author-notes strip applies only to publish outputs.")

    bd, export_roots = _resolve_export_roots(nd, batch_id)
    out_dir = c.check_input_path(args.out_dir, workspace, novel_id=args.novel, allowed_roots=export_roots)
    eff_exports_root = _containing_root(out_dir, export_roots)
    eff_exports_root.mkdir(parents=True, exist_ok=True)
    out_rel = Path(os.path.realpath(out_dir)).relative_to(Path(os.path.realpath(eff_exports_root)))
    if len(out_rel.parts) > 1:
        raise c.UNTWError(
            c.EXIT_USAGE,
            "EXPORT_DIR_DEPTH_EXCEEDED",
            f"--out-dir must be exports/ or a direct child directory under exports/: got {out_rel.as_posix()!r}.",
        )

    raw_range = getattr(args, "publish_range", None)
    raw_chs = getattr(args, "chapters", None)
    if raw_range and raw_chs:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PUBLISH_SCOPE", "Specify at most one of --publish-range or --chapters.")
    if not raw_range and not raw_chs and not reader_file_arg and not batch_id:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PUBLISH_SCOPE", "Select a batch, a Reader file or a chapter range.")

    requested_chapters: list[int] | None = None
    if raw_chs:
        requested_chapters = c.parse_chapter_selection(raw_chs)
    elif raw_range:
        s_ch, e_ch = c.parse_range_expr(raw_range)
        requested_chapters = list(range(s_ch, e_ch + 1))

    explicit_note_mode = getattr(args, "note_mode", None)
    note_mode = str(explicit_note_mode or "keep").strip() or "keep"
    if note_mode not in {"keep", "endnotes", "strip"}:
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_NOTE_MODE", f"--note-mode must be keep|endnotes|strip, got {note_mode!r}")

    reader_file_path: Path | None = None
    if reader_file_arg:
        reader_file_path = c.check_input_path(reader_file_arg, workspace, novel_id=args.novel, allow_external=True)
        if not reader_file_path.is_file():
            raise c.UNTWError(c.EXIT_IO, "READER_FILE_NOT_FOUND", f"Reader file not found: {reader_file_path}")

    with c.novel_commit_lock(nd, op="w5_export"):
        profile_path = nd / "NOVEL_PROFILE.json"
        profile_sha = c.sha256_file(profile_path)
        profile = c.load_json_validated(profile_path, "NOVEL_PROFILE")

        known_editions = {e["edition_id"] for e in profile.get("editions", []) if isinstance(e, dict) and e.get("edition_id")}
        if edition_arg and known_editions and edition_arg not in known_editions:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "UNKNOWN_EDITION",
                f"Unknown edition {edition_arg!r} for novel {args.novel!r}; known: {sorted(known_editions)}.",
            )

        batch_edition: str | None = None
        if bd is not None:
            bs_path = bd / "BATCH_STATE.json"
            if bs_path.is_file():
                bstate = c.load_batch_state(workspace,bd)
                batch_edition = bstate.get("edition_id")
                if edition_arg and batch_edition and edition_arg != batch_edition:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "EDITION_MISMATCH",
                        f"Requested edition {edition_arg!r} does not match batch {batch_id!r} edition {batch_edition!r}.",
                    )

        resolved_edition_id = edition_arg or batch_edition or profile.get("primary_edition_id")

        reader_file_sha: str | None = None
        if reader_file_path is not None:
            reader_file_sha = c.sha256_file(reader_file_path)
            indexed = c.indexed_chapters(reader_file_path, profile, source=False)
            if not indexed:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EMPTY_READER", f"No chapters parsed from {reader_file_path.name}.")
            if requested_chapters is None:
                selected_chapters = list(indexed.keys())
                ordered_spans = list(indexed.values())
            else:
                missing = [ch for ch in requested_chapters if ch not in indexed]
                if missing:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "MISSING_CHAPTER",
                        f"Missing requested chapter(s) in {reader_file_path.name}: {missing}.",
                    )
                selected_chapters = list(requested_chapters)
                ordered_spans = [indexed[ch] for ch in selected_chapters]
        else:
            spans_list = c.reader_chapters(
                nd,
                profile,
                requested_chapters,
                edition_id=edition_arg or batch_edition,
                batch_id=batch_id,
            )
            selected_chapters = requested_chapters or [sp.chapter_num for sp in spans_list]
            spans_by_ch: dict[int, c.ChapterSpan] = {}
            for sp in spans_list:
                if sp.chapter_num in spans_by_ch:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "AMBIGUOUS_CHAPTER",
                        f"Duplicate chapter {sp.chapter_num} returned for export.",
                    )
                spans_by_ch[sp.chapter_num] = sp
            missing = [ch for ch in selected_chapters if ch not in spans_by_ch]
            if missing:
                raise c.UNTWError(
                    c.EXIT_GATE_BLOCKED,
                    "MISSING_CHAPTER",
                    f"Missing requested chapter(s): {missing}.",
                )
            ordered_spans = [spans_by_ch[ch] for ch in selected_chapters]

        for span in ordered_spans:
            c.check_editorial(span.raw_bytes.decode(), chapter=span.chapter_num)
        if getattr(args,"use_publish_index",False):
            ordered_spans = _display_chapters(ordered_spans,c.load_chapter_map(nd),resolved_edition_id)
            selected_chapters = [s.chapter_num for s in ordered_spans]
        want_publish = not reader_only
        want_reader = not publish_only
        export_mode = "publish_only" if publish_only else ("reader_only" if reader_only else "both")

        pub_fmt: str | None = None
        custom_tpl: dict[str, Any] | None = None
        if want_publish:
            pub_fmt = args.publish_format or profile["export_profile"]["publish_format"]
            if pub_fmt == "custom":
                tpl_rel = args.custom_template or profile["export_profile"].get("custom_template_path")
                if not tpl_rel:
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "CUSTOM_TEMPLATE_REQUIRED",
                        "publish_format='custom' requires --custom-template or export_profile.custom_template_path.",
                    )
                custom_tpl = _load_custom_template(tpl_rel, workspace, nd, args.novel)

        split = getattr(args,"split_chapters",None)
        if split is not None and (pub_fmt!="hako-txt" or split<1):
            raise c.UNTWError(c.EXIT_USAGE,"INVALID_HAKO_SPLIT","Use --split-chapters N (N >= 1) with hako-txt.")
        if pub_fmt=="hako-txt":
            custom_tpl = {"file_extension":".txt","paragraph_separator":"\n\n"}
            if split:
                custom_tpl.update(split_mode="every_n_chapters",split_chapters=split)
        rdr_fmt: str | None = None
        if want_reader:
            rdr_fmt = args.reader_format or profile["export_profile"].get("full_reader_format", "plain_txt")

        eff = profile.get("effective_config", {})
        toc_title = eff.get("target_toc_title")
        rtl = bool(eff.get("target_rtl", False))
        scope_tag = batch_id or f"{resolved_edition_id or 'main'}.c{selected_chapters[0]}-{selected_chapters[-1]}"

        strip_override: bool | None = None
        if author_notes_arg == "keep":
            strip_override = False
        elif author_notes_arg == "strip":
            strip_override = True
        elif custom_tpl is not None and isinstance(custom_tpl.get("strip_author_notes"), bool):
            strip_override = custom_tpl["strip_author_notes"]

        author_policy = profile.get("author_note_policy") or {}
        effective_strip_author_notes = (
            bool(strip_override)
            if strip_override is not None
            else bool(author_policy.get("strip_in_publish", False))
        )

        planned_writes: list[tuple[str, bytes]] = []
        written_meta: list[dict[str, Any]] = []
        seen_lower: set[str] = set()

        def _stage_write(fname: str, payload: bytes, meta: dict[str, Any]) -> None:
            safe_name = _validate_output_filename(fname, label="export")
            low = safe_name.lower()
            if low in seen_lower:
                raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_FILENAME_COLLISION", f"Export filename collision: {safe_name!r}")
            seen_lower.add(low)
            planned_writes.append((safe_name, payload))
            written_meta.append({"filename": safe_name, **meta})

        author_notes_stripped: list[dict[str, Any]] = []
        author_note_warnings: list[dict[str, Any]] = []
        raw_note_chapters: list[dict[str, Any]] = []
        pub_tuples: list[tuple[int, str, str]] = []
        pub_note_counts: dict[int, int] = {}

        if want_publish:
            assert pub_fmt is not None
            for sp in ordered_spans:
                try:
                    norm_src = inline_notes.normalize_multiline_inline_notes(sp.normalized_text)
                except inline_notes.InlineNoteError as exc:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc
                cleaned, stripped_blk, warn_blk = process_author_notes(
                    norm_src,
                    author_policy,
                    chapter_num=sp.chapter_num,
                    strip_override=strip_override,
                )
                author_notes_stripped.extend(stripped_blk)
                author_note_warnings.extend(warn_blk)
                try:
                    ch_note_info = inline_notes.extract_chapter_note_manifest(
                        sp.chapter_num,
                        sp.heading_line,
                        cleaned,
                        max_note_chars=None,
                    )
                    raw_note_chapters.append(ch_note_info)
                    pub_note_counts[sp.chapter_num] = ch_note_info["note_count"]
                    if pub_fmt == "plain_txt":
                        cleaned = _plain_txt_chapter(cleaned)
                    rendered_cleaned, _ = inline_notes.render_notes_for_text(
                        cleaned,
                        mode=("keep" if pub_fmt == "epub" else note_mode),
                    )
                except inline_notes.InlineNoteError as exc:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc
                pub_tuples.append((sp.chapter_num, _heading(sp.chapter_num,sp.heading_line) if pub_fmt in ("markdown","epub") else sp.heading_line, rendered_cleaned))

            total_pub_notes = sum(pub_note_counts.values())
            if pub_fmt == "plain_txt":
                pub_bytes = (("\n" if profile.get("blank_line_policy") in ("compact", "zero_blank_lines") else "\n\n").join(t[2].strip() for t in pub_tuples) + "\n").encode("utf-8")
                _stage_write(
                    "PUBLISH.txt",
                    pub_bytes,
                    {
                        "kind": "txt",
                        "chapters": [t[0] for t in pub_tuples],
                        "headings": [t[1] for t in pub_tuples],
                        "note_mode": note_mode,
                        "note_count": total_pub_notes,
                    },
                )
            elif pub_fmt == "markdown":
                pub_bytes = _render_markdown_chapters(pub_tuples)
                _stage_write(
                    "PUBLISH.md",
                    pub_bytes,
                    {
                        "kind": "markdown",
                        "chapters": [t[0] for t in pub_tuples],
                        "headings": [t[1] for t in pub_tuples],
                        "note_mode": note_mode,
                        "note_count": total_pub_notes,
                    },
                )
            elif pub_fmt == "epub":
                book_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'untw.{args.novel}.{scope_tag}')}"
                epub_bytes = _build_epub3_bytes(
                    title=profile["display_title"],
                    lang=profile["target_language"],
                    book_uuid=book_uid,
                    chapters=pub_tuples,
                    toc_title=toc_title,
                    rtl=rtl,
                    note_mode=note_mode,
                    **epub_options,
                )
                verify_epub3_export_gate(
                    epub_bytes,
                    profile["target_language"],
                    len(pub_tuples),
                    expected_chapters=pub_tuples,
                    expected_rtl=rtl,
                    expected_note_mode=note_mode,
                )
                _stage_write(
                    "PUBLISH.epub",
                    epub_bytes,
                    {
                        "kind": "epub",
                        "tuples": pub_tuples,
                        "note_mode": note_mode,
                    },
                )
            elif pub_fmt in ("custom","hako-txt"):
                assert custom_tpl is not None
                split_mode = custom_tpl.get("split_mode", "single_file")
                default_ch_label = str(eff.get("target_chapter_label") or "Chapter")
                hdr_tpl = str(custom_tpl.get("chapter_header_template", f"{default_ch_label} {{chapter}}: {{title}}"))
                hdr_no_title_tpl = str(custom_tpl.get("chapter_header_no_title_template", f"{default_ch_label} {{chapter}}"))
                sb_repl = str(custom_tpl.get("scene_break_replacement", "* * *"))
                p_sep = str(custom_tpl.get("paragraph_separator", "\n\n"))
                ext = str(custom_tpl.get("file_extension", ".txt"))
                _safe_format_template(hdr_tpl, {"chapter": 1, "title": "t"}, frozenset({"chapter", "title"}), label="chapter_header_template")
                _safe_format_template(hdr_no_title_tpl, {"chapter": 1, "title": ""}, frozenset({"chapter", "title"}), label="chapter_header_no_title_template")

                rendered_list: list[tuple[int, str, str, int]] = []
                for ch, heading, body in pub_tuples:
                    title_part = _extract_heading_subtitle(heading)
                    if title_part:
                        header_line = _safe_format_template(hdr_tpl, {"chapter": ch, "title": title_part}, frozenset({"chapter", "title"}), label="chapter_header_template")
                    else:
                        header_line = _safe_format_template(hdr_no_title_tpl, {"chapter": ch, "title": ""}, frozenset({"chapter", "title"}), label="chapter_header_no_title_template")
                    if pub_fmt=="hako-txt":
                        header_line = "*** " + re.sub(r"^\*{3}\s+","",heading.strip())
                    prose = "\n".join(body.splitlines()[1:])
                    if header_line.lstrip().startswith("***"):
                        prose = c.format_hako_body(c.trim_orphan_scene(prose))
                    body_lines = [sb_repl if SCENE_BREAK_RE.match(ln) else ln.strip() for ln in prose.splitlines() if ln.strip()]
                    rendered = header_line + p_sep + p_sep.join(body_lines) + "\n"
                    rendered_list.append((ch, header_line, rendered, pub_note_counts[ch]))

                if any(header.lstrip().startswith("***") for _,header,_,_ in rendered_list):
                    for ch, header, content, _ in rendered_list:
                        if not header.lstrip().startswith("***"):
                            raise c.UNTWError(c.EXIT_CONFLICT,"AMBIGUOUS_CHAPTER_PREFIX",f"C{ch}: mixed chapter prefixes.")
                        for number,line in enumerate(content.splitlines()[1:],2):
                            if line.lstrip().startswith("***"):
                                raise c.UNTWError(c.EXIT_CONFLICT,"AMBIGUOUS_CHAPTER_PREFIX",
                                                  f"C{ch} L{number}: reserved *** in body. Use individual chapters.")

                if split_mode == "per_chapter":
                    fn_tpl = str(custom_tpl.get("chapter_filename_template", "Chapter_{chapter:04d}" + ext))
                    if "{chapter" not in fn_tpl:
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "INVALID_TEMPLATE_FILENAME",
                            f"per_chapter chapter_filename_template {fn_tpl!r} must include a {{chapter}} placeholder.",
                        )
                    for ch, header_line, content, ch_nc in rendered_list:
                        raw_fname = _safe_format_template(fn_tpl, {"chapter": ch}, frozenset({"chapter"}), label="chapter_filename_template")
                        fname = _validate_output_filename(raw_fname, label="chapter_filename_template")
                        if fname.lower() in {"full_reader.txt", "full_reader.md", "full_reader.epub"}:
                            raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_FILENAME_COLLISION", f"Template filename {fname!r} collides with Reader output.")
                        _stage_write(
                            fname,
                            content.encode("utf-8"),
                            {"kind": "custom", "headers": [header_line], "note_mode": note_mode, "note_count": ch_nc},
                        )
                elif split_mode == "every_n_chapters":
                    raw_n = custom_tpl.get("split_chapters")
                    if not vs.is_strict_int(raw_n) or raw_n < 1:
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "INVALID_SPLIT_CHAPTERS",
                            f"every_n_chapters requires positive integer split_chapters >= 1, got {raw_n!r}.",
                        )
                    fn_tpl = str(custom_tpl.get("batch_filename_template", "Chapters_{start:04d}_{end:04d}" + ext))
                    for part_idx, off in enumerate(range(0, len(rendered_list), raw_n), start=1):
                        group = rendered_list[off : off + raw_n]
                        g_start = group[0][0]
                        g_end = group[-1][0]
                        raw_fname = _safe_format_template(
                            fn_tpl,
                            {"start": g_start, "end": g_end, "index": part_idx},
                            frozenset({"start", "end", "index"}),
                            label="batch_filename_template",
                        )
                        if pub_fmt=="hako-txt":
                            nums = [part[0] for part in group]
                            label = str(g_start) if len(nums)==1 else f"{g_start}_{g_end}"
                            if g_end-g_start+1 != len(nums):
                                label = "_".join(map(str,nums)) if len(nums)<=5 else f"{g_start}_{g_end}_sel{len(nums)}"
                            stem = f"{args.novel}_{batch_id}" if batch_id else args.novel
                            raw_fname = f"{stem}_Hako_C{label}.txt"
                        fname = _validate_output_filename(raw_fname, label="batch_filename_template")
                        if fname.lower() in {"full_reader.txt", "full_reader.md", "full_reader.epub"}:
                            raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_FILENAME_COLLISION", f"Template filename {fname!r} collides with Reader output.")
                        _stage_write(
                            fname,
                            "\n".join(x[2] for x in group).encode("utf-8"),
                            {
                                "kind": "custom",
                                "headers": [x[1] for x in group],
                                "note_mode": note_mode,
                                "note_count": sum(x[3] for x in group),
                            },
                        )
                else:
                    fname = f"PUBLISH{ext}"
                    _stage_write(
                        fname,
                        "\n".join(x[2] for x in rendered_list).encode("utf-8"),
                        {
                            "kind": "custom",
                            "headers": [x[1] for x in rendered_list],
                            "note_mode": note_mode,
                            "note_count": sum(x[3] for x in rendered_list),
                        },
                    )

        if want_reader:
            assert rdr_fmt is not None
            reader_note_chapters: list[dict[str, Any]] = []
            reader_norm_tuples: list[tuple[int, str, str]] = []
            for sp in ordered_spans:
                try:
                    norm_txt = inline_notes.normalize_multiline_inline_notes(sp.normalized_text)
                    ch_note_info = inline_notes.extract_chapter_note_manifest(
                        sp.chapter_num,
                        sp.heading_line,
                        norm_txt,
                        max_note_chars=None,
                    )
                except inline_notes.InlineNoteError as exc:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc
                reader_note_chapters.append(ch_note_info)
                reader_norm_tuples.append((sp.chapter_num, _heading(sp.chapter_num,sp.heading_line), norm_txt))
            if not raw_note_chapters:
                raw_note_chapters = reader_note_chapters
            total_reader_notes = sum(item["note_count"] for item in reader_note_chapters)

            # In reader_only mode, emit ONLY the requested reader format; in both mode, keep plain FULL_Reader.txt + companion format.
            if rdr_fmt == "plain_txt" or not reader_only:
                txt_mode = note_mode if reader_only else "keep"
                full_rdr_bytes = _stitch_reader_bytes(ordered_spans, profile.get("blank_line_policy","preserve"), txt_mode)
                _stage_write(
                    "FULL_Reader.txt",
                    full_rdr_bytes,
                    {
                        "kind": "txt",
                        "chapters": [sp.chapter_num for sp in ordered_spans],
                        "headings": [sp.heading_line for sp in ordered_spans],
                        "note_mode": txt_mode,
                        "note_count": total_reader_notes,
                    },
                )
            if rdr_fmt == "markdown":
                md_note_mode = note_mode
                md_tuples: list[tuple[int, str, str]] = []
                for ch, heading, norm_txt in reader_norm_tuples:
                    rendered_md, _ = inline_notes.render_notes_for_text(norm_txt, mode=md_note_mode)
                    md_tuples.append((ch, heading, rendered_md))
                _stage_write(
                    "FULL_Reader.md",
                    _render_markdown_chapters(md_tuples),
                    {
                        "kind": "markdown",
                        "chapters": [t[0] for t in md_tuples],
                        "headings": [t[1] for t in md_tuples],
                        "note_mode": md_note_mode,
                        "note_count": total_reader_notes,
                    },
                )
            elif rdr_fmt == "epub":
                f_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'untw.{args.novel}.{scope_tag}.full')}"
                f_epub = _build_epub3_bytes(
                    title=f"{profile['display_title']}",
                    lang=profile["target_language"],
                    book_uuid=f_uid,
                    chapters=reader_norm_tuples,
                    toc_title=toc_title,
                    rtl=rtl,
                    note_mode=note_mode,
                    **epub_options,
                )
                verify_epub3_export_gate(
                    f_epub,
                    profile["target_language"],
                    len(reader_norm_tuples),
                    expected_chapters=reader_norm_tuples,
                    expected_rtl=rtl,
                    expected_note_mode=note_mode,
                )
                _stage_write(
                    "FULL_Reader.epub",
                    f_epub,
                    {
                        "kind": "epub",
                        "tuples": reader_norm_tuples,
                        "note_mode": note_mode,
                    },
                )

        if out_dir.exists() and (c.is_reparse_or_symlink(out_dir) or not out_dir.is_dir()):
            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Export target directory is invalid or symlink/junction: {out_dir}")
        if out_dir.is_dir() and any(c.work_members(out_dir)):
            raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_DIR_NOT_EMPTY", "Choose an empty export directory.")

        zpath: Path | None = None
        zip_bytes: bytes | None = None
        zip_sha: str | None = None
        if args.out_zip:
            zip_roots = (eff_exports_root,) + tuple(r for r in export_roots if r != eff_exports_root)
            zpath = c.check_input_path(args.out_zip, workspace, novel_id=args.novel, allowed_roots=zip_roots)
            if (zpath.exists() or os.path.islink(zpath)) and c.is_reparse_or_symlink(zpath):
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Cannot overwrite symlink/junction ZIP: {zpath}")
            if zpath.exists():
                raise c.UNTWError(c.EXIT_CONFLICT, "OUTPUT_EXISTS", f"Refusing to modify existing ZIP: {zpath.name}")
            out_res = out_dir.resolve()
            z_res = zpath.resolve()
            conflict_paths = {(out_dir / fn).resolve() for fn, _ in planned_writes}
            zip_collides = (
                zpath.is_dir()
                or z_res == out_res
                or z_res in out_res.parents
                or any(z_res == cp or z_res in cp.parents or cp in z_res.parents for cp in conflict_paths)
            )
            if zip_collides:
                raise c.UNTWError(c.EXIT_CONFLICT, "ZIP_ALIAS_COLLISION", "--out-zip collides with export directory or payload file.")
            zip_bytes, zip_sha = c.build_zip_bytes([(fn, payload) for fn, payload in sorted(planned_writes, key=lambda x: x[0])])

        # Non-blocking pre-export profanity advisory on publish outputs (never alters text)
        explicit_profanity_hits_doc: dict[str, Any] | None = None
        if want_publish:
            prof_pol_exp = c.resolve_profanity_policy(profile, workspace=workspace)
            exp_prof_samples: list[dict[str, Any]] = []
            exp_prof_chs: set[int] = set()
            exp_prof_total = 0
            prof_advisory_err: str | None = None
            try:
                if prof_pol_exp.get("enabled", False):
                    for ch_e, _hdg_e, cleaned_e in pub_tuples:
                        for ph in c.scan_explicit_profanity(cleaned_e, prof_pol_exp):
                            exp_prof_total += 1
                            exp_prof_chs.add(ch_e)
                            if len(exp_prof_samples) < 20:
                                exp_prof_samples.append({
                                    "chapter": ch_e,
                                    "term": ph["term"],
                                    "matched_text": ph["matched_text"],
                                    "matcher_mode": ph["matcher_mode"],
                                    **({"is_polysemy": True} if ph.get("is_polysemy") else {}),
                                })
            except Exception as exc_prof:
                prof_advisory_err = f"{type(exc_prof).__name__}: {exc_prof}"
            explicit_profanity_hits_doc = {
                "total_hits": exp_prof_total,
                "chapters_with_hits": sorted(exp_prof_chs),
                "sample_hits": exp_prof_samples,
                "matcher_mode": prof_pol_exp.get("matcher_mode"),
                "strategy": prof_pol_exp.get("strategy"),
                "uppercase_explicit": bool(prof_pol_exp.get("uppercase_explicit", False)),
                "platform_filter_disclaimer": prof_pol_exp.get("platform_filter_disclaimer"),
                "policy_warnings": list(prof_pol_exp.get("policy_warnings") or []),
                "advisory_error": prof_advisory_err,
                "non_blocking": True,
            }

        wal_writes: list[tuple[Path, bytes]] = [(out_dir / fname, payload) for fname, payload in planned_writes]
        if zpath is not None and zip_bytes is not None:
            wal_writes.append((zpath, zip_bytes))

        pins: dict[Path, str] = {profile_path: profile_sha}
        if reader_file_path is not None and reader_file_sha is not None:
            if c.sha256_file(reader_file_path) != reader_file_sha:
                raise c.UNTWError(c.EXIT_CONFLICT, "READER_DRIFT", f"Reader file changed during export: {reader_file_path.name}")
            nd_real = Path(os.path.realpath(nd))
            try:
                Path(os.path.realpath(reader_file_path)).relative_to(nd_real)
                pins[reader_file_path] = reader_file_sha
            except ValueError:
                pass

        intent_dir = (bd / "history") if bd is not None else (nd / "history")
        intent_dir.mkdir(parents=True, exist_ok=True)
        c.run_wal_transaction(nd, intent_dir, wal_writes, create_only=True, expected_before=pins, op_name="w5_export")

        verified_readback = _verify_written_outputs(
            out_dir=out_dir,
            profile=profile,
            selected_chapters=selected_chapters,
            written_meta=written_meta,
            planned_writes=planned_writes,
            zpath=zpath,
            rtl=rtl,
        )

    written_files = {fname: c.sha256_bytes(payload) for fname, payload in planned_writes}
    total_inline_notes = sum(item["note_count"] for item in raw_note_chapters)
    out_rel_novel = Path(os.path.realpath(out_dir)).relative_to(Path(os.path.realpath(nd))).as_posix()
    zip_rel_novel = Path(os.path.realpath(zpath)).relative_to(Path(os.path.realpath(nd))).as_posix() if zpath else None

    result: dict[str, Any] = {
        "status": "OK",
        "novel_id": args.novel,
        "edition_id": resolved_edition_id,
        "batch_id": batch_id,
        "reader_file": reader_file_path.name if reader_file_path is not None else None,
        "export_mode": export_mode,
        "chapters": selected_chapters,
        "publish_format": pub_fmt,
        "reader_format": rdr_fmt,
        "note_mode": note_mode,
        "total_inline_notes": total_inline_notes,
        "note_manifest": raw_note_chapters,
        "strip_author_notes": effective_strip_author_notes if want_publish else False,
        "author_notes_stripped": author_notes_stripped,
        "author_note_warnings": author_note_warnings,
        "files": written_files,
        "exported_files": {name: {"path": (out_dir/name).as_posix(), "sha256": digest}
                           for name,digest in written_files.items()},
        "publish_authorized": False,
        "out_dir": out_rel_novel,
        "zip_relpath": zip_rel_novel,
        "zip_sha256": zip_sha,
        "verified_readback": verified_readback,
        "exported_at": c.utc_now_iso(),
    }
    if explicit_profanity_hits_doc is not None:
        result["explicit_profanity_hits"] = explicit_profanity_hits_doc
    return result


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="export.py", description="UNTW W5 Multi-Format & EPUB 3 Export Helper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_exp = sub.add_parser("w5-export")
    p_exp.add_argument("--novel", required=True)
    p_exp.add_argument("--batch", default=None, help="Optional single-batch ID (omit for novel-level / multi-batch export)")
    p_exp.add_argument("--use-publish-index", action="store_true", help="Use confirmed edition display numbers in local output only")
    p_exp.add_argument("--edition", default=None, help="Optional edition ID (defaults to batch edition or primary_edition_id)")
    p_exp.add_argument("--reader-file", default=None, help="Optional standalone Reader file path (read-only)")
    p_exp.add_argument("--publish-range", default=None)
    p_exp.add_argument("--chapters", default=None, help="Discrete/mixed chapter selection e.g. 590-610 or 102,107,144")
    p_exp.add_argument("--publish-only", action="store_true", help="Emit publish output(s) only")
    p_exp.add_argument("--reader-only", action="store_true", help="Emit Reader output(s) only (no publish output)")
    p_exp.add_argument("--out-dir", required=True)
    p_exp.add_argument("--out-zip", default=None)
    p_exp.add_argument("--publish-format", default=None,
                       type=lambda value: "hako-txt" if value.replace("_", "-") == "hako-txt" else value,
                       choices=["plain_txt", "markdown", "epub", "custom", "hako-txt"])
    p_exp.add_argument("--reader-format", default=None, choices=["plain_txt", "markdown", "epub"])
    p_exp.add_argument("--cover", help="EPUB cover PNG or JPEG in this novel’s assets directory")
    p_exp.add_argument("--author", help="EPUB author name")
    p_exp.add_argument("--note-mode", default=None, choices=["keep", "endnotes", "strip"], help="Render requested formats. Dual export retains the underlying Reader TXT. EPUB uses linked notes unless stripped.")
    p_exp.add_argument("--author-notes", default=None, choices=["keep", "strip"], help="Override author-note policy for publish output")
    p_exp.add_argument("--custom-template", default=None)
    p_exp.add_argument("--split-chapters","--hako-split-chapters",type=int,help="Chapters per Hako TXT part")

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    with c.helper_lease(workspace, op=f"export:{args.subcmd}"):
        if args.subcmd == "w5-export":
            res = cmd_w5_export(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""UNTW W5 Multi-Format & EPUB 3 Export Gate, Level-3 Freeze & Spoiler-Free /wiki Export."""

from __future__ import annotations

import html
import io
import json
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
from core.workflow.tests import validate_schemas as vs  # noqa: E402

EPUB_CSS = """/* UNTW Dark/Sepia-Safe EPUB 3 Stylesheet */
body {
  line-height: 1.65;
  margin: 1.2em;
  font-family: Georgia, "Times New Roman", serif;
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
    """Safely render declarative format templates using string.Formatter (blocks ./[/!/unknown fields; NEW-10)."""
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


def _md_escape_cell(val: Any) -> str:
    return (
        str(val)
        .replace("\r\n", " ")
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("|", "\\|")
        .strip()
    )


def _extract_heading_subtitle(heading: str) -> str:
    s = heading.strip()
    m = _HEADING_SUBTITLE_SPLIT_RE.match(s)
    if m:
        return m.group(1).strip()
    for sep in (":", "：", "—", "–", "\u3000"):
        if sep in s:
            return s.split(sep, 1)[1].strip()
    return ""


def _strip_author_notes(text: str, policy: dict[str, Any]) -> str:
    if not policy.get("strip_in_publish", True):
        return text
    pats = [re.compile(p, re.IGNORECASE) for p in policy.get("separator_patterns", []) if p]
    if not pats:
        return text
    out_lines: list[str] = []
    for ln in text.splitlines():
        if any(p.search(ln) for p in pats):
            break
        out_lines.append(ln)
    return "\n".join(out_lines).rstrip() + "\n"


def _build_epub3_bytes(
    *,
    title: str,
    lang: str,
    book_uuid: str,
    chapters: list[tuple[int, str, str]],
    toc_title: str | None = None,
    rtl: bool = False,
) -> bytes:
    """Build valid EPUB 3 archive (uncompressed mimetype first, OPF, nav.xhtml, toc.ncx, RTL support, dark-safe CSS)."""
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
            para_html: list[str] = []
            for ln in body_text.splitlines()[1:]:
                s = ln.strip()
                if not s:
                    continue
                if SCENE_BREAK_RE.match(s):
                    para_html.append('  <hr class="scene-break" />')
                else:
                    para_html.append(f"  <p>{html.escape(s)}</p>")
            ch_xhtml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE html>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{html.escape(lang)}" lang="{html.escape(lang)}"{dir_attr}>\n'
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
            '  </metadata>\n'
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
) -> None:
    """EPUB 3 Export Gate verifying mimetype position/storage, OPF/nav/ncx 1:1 spine parity, xml:lang/dir/RTL on all XHTMLs & ordered readback."""
    with zipfile.ZipFile(io.BytesIO(epub_bytes), "r") as zf:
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

        # Always verify xml:lang & dir on EVERY chapter XHTML (plus ordered readback when expected_chapters supplied)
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
            if expected_chapters:
                _ch, heading, body_text = expected_chapters[idx]
                h1s = ["".join(e.itertext()) for e in root.iter() if e.tag.endswith("}h1") or e.tag == "h1"]
                if len(h1s) != 1 or h1s[0] != heading:
                    raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_READBACK_MISMATCH", f"Heading mismatch in {href} readback")
                got_paras = ["".join(e.itertext()) for e in root.iter() if e.tag.endswith("}p") or e.tag == "p"]
                want_paras = [
                    ln.strip()
                    for ln in body_text.splitlines()[1:]
                    if ln.strip() and not SCENE_BREAK_RE.match(ln.strip())
                ]
                if got_paras != want_paras:
                    raise c.UNTWError(
                        c.EXIT_GATE_BLOCKED,
                        "EPUB3_READBACK_MISMATCH",
                        f"Ordered paragraph readback mismatch in {href}: got {len(got_paras)} vs expected {len(want_paras)}",
                    )


def _load_frozen_registry(exports_dir: Path) -> set[str]:
    freg = exports_dir / ".frozen_exports.json"
    if not freg.is_file():
        return set()
    obj = vs.strict_json_loads(c.read_utf8_strict(freg))
    return set(obj.get("frozen_dirs", []))


def _freeze_existing_exports(exports_dir: Path, nd: Path, reason: str) -> list[str]:
    exports_dir.mkdir(parents=True, exist_ok=True)
    frozen = _load_frozen_registry(exports_dir)
    newly_frozen: list[str] = []
    for sub in sorted(exports_dir.iterdir()):
        if sub.is_dir() and (sub / "export_receipt.json").is_file():
            if sub.name not in frozen:
                frozen.add(sub.name)
                newly_frozen.append(sub.name)
                c.atomic_write_json(
                    sub / ".frozen_export.json",
                    {"frozen": True, "reason": reason, "frozen_at": c.utc_now_iso()},
                    allowed_root=nd,
                )
    c.atomic_write_json(
        exports_dir / ".frozen_exports.json",
        {"schema_version": 1, "frozen_dirs": sorted(frozen), "updated_at": c.utc_now_iso()},
        allowed_root=nd,
    )
    return sorted(frozen)


def _is_frozen_export_path(target_path: Path, exports_root: Path, frozen_dirs: set[str]) -> bool:
    """Return True if target_path is or lies inside any frozen export directory."""
    er_real = Path(os.path.realpath(exports_root))
    tp_real = Path(os.path.realpath(target_path))
    try:
        rel = tp_real.relative_to(er_real)
    except ValueError:
        return False
    parts = rel.parts
    if parts and parts[0] in frozen_dirs:
        return True
    cur = tp_real
    while True:
        if (cur / ".frozen_export.json").is_file():
            return True
        if cur == er_real or cur.parent == cur:
            break
        cur = cur.parent
    return False


def cmd_freeze_exports(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    with c.novel_commit_lock(nd, op="freeze_exports"):
        frozen = _freeze_existing_exports(bd / "exports", nd, args.reason or "Level-3 canon_revision freeze")
    return {"status": "OK", "frozen_exports": frozen}


RESERVED_EXPORT_META_LOWER = frozenset({"export_receipt.json", ".frozen_export.json", ".frozen_exports.json"})


def cmd_w5_export(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    exports_root = bd / "exports"
    exports_root.mkdir(parents=True, exist_ok=True)
    out_dir = c.check_input_path(args.out_dir, workspace, novel_id=args.novel, allowed_root=exports_root)
    out_rel = Path(os.path.realpath(out_dir)).relative_to(Path(os.path.realpath(exports_root)))
    if len(out_rel.parts) > 1:
        raise c.UNTWError(
            c.EXIT_USAGE,
            "EXPORT_DIR_DEPTH_EXCEEDED",
            f"--out-dir must be exports/ or a direct child directory under exports/: got {out_rel.as_posix()!r}.",
        )
    raw_range = getattr(args, "publish_range", None)
    raw_chs = getattr(args, "chapters", None)
    if bool(raw_range) == bool(raw_chs):
        raise c.UNTWError(c.EXIT_USAGE, "INVALID_PUBLISH_SCOPE", "Specify exactly one of --publish-range or --chapters.")
    if raw_chs:
        pub_chapters = c.parse_chapter_selection(raw_chs)
    else:
        s_ch, e_ch = c.parse_range_expr(raw_range)
        pub_chapters = list(range(s_ch, e_ch + 1))
    publish_only = bool(getattr(args, "publish_only", False))
    override_reason = str(getattr(args, "reason", None) or "").strip()

    with c.novel_commit_lock(nd, op="w5_export"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)

        frozen_dirs = _load_frozen_registry(exports_root)
        planned_freeze_subs: list[Path] = []
        if args.maintenance_tier == "canon_revision":
            for sub in sorted(exports_root.iterdir()):
                if (
                    sub.is_dir()
                    and not c.is_reparse_or_symlink(sub)
                    and (sub / "export_receipt.json").is_file()
                    and sub.name not in frozen_dirs
                ):
                    planned_freeze_subs.append(sub)
        effective_frozen_dirs = frozen_dirs | {sub.name for sub in planned_freeze_subs}
        if _is_frozen_export_path(out_dir, exports_root, effective_frozen_dirs):
            raise c.UNTWError(c.EXIT_CONFLICT, "FROZEN_EXPORT_IMMUTABLE", f"Export bundle {out_dir.name!r} is frozen.")
        if args.out_zip:
            zpath_pre = c.check_input_path(args.out_zip, workspace, novel_id=args.novel, allowed_root=exports_root)
            if _is_frozen_export_path(zpath_pre, exports_root, effective_frozen_dirs):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "FROZEN_EXPORT_IMMUTABLE",
                    f"--out-zip target {zpath_pre.name!r} lies inside a frozen export bundle.",
                )

        if not bstate["lifecycle_flags"]["release_ready"]:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "A51_NOT_PASSED", "Pass integrity.py check-a51 before w5-export.")

        rdr_path = bd / "Reader_CURRENT.txt"
        if not rdr_path.is_file():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", f"Missing Reader_CURRENT.txt in batch {args.batch!r}.")
        rdr_bytes = c.read_bytes_strict(rdr_path)
        live_rdr_sha = c.sha256_bytes(rdr_bytes)
        c.assert_release_ready_binding(nd, bstate, live_rdr_sha, caller="w5-export")

        spans = {
            s.chapter_num: s
            for s in c.parse_chapters_from_bytes(
                rdr_bytes,
                c.get_target_heading_regex(profile),
                dialogue_openers=c.get_dialogue_openers(profile),
                target_number_regex=c.get_target_number_regex(profile),
            )
        }
        posted_rows = c.posted_chapters_for_edition(cmap, bstate["edition_id"])

        republish_chapter_map: dict[int, str] | None = None
        if args.ceo_republish_receipt:
            _, republish_chapter_map, _, _ = c.verify_republish_receipt_shared(
                workspace,
                nd,
                args.novel,
                bstate["edition_id"],
                args.batch,
                args.ceo_republish_receipt,
            )

        # Verify POSTED chapter_byte_sha256 in FULL_Reader (fail closed if active POSTED chapter vanishes!)
        active_set = set(bstate["active_chapters"])
        for ch, row in posted_rows.items():
            if row.get("status") == "ADOPTED_EXTERNAL_POSTED" and not row.get("chapter_byte_sha256"):
                continue
            if ch not in spans:
                if ch in active_set:
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_SHA_DRIFT",
                        f"POSTED chapter {ch} vanished from Reader_CURRENT.txt; cannot satisfy expected_new_sha binding.",
                    )
                continue
            if spans[ch].byte_sha256 != row["chapter_byte_sha256"]:
                receipt_ok = bool(args.ceo_override_posted and republish_chapter_map is not None and republish_chapter_map.get(ch) == spans[ch].byte_sha256)
                direct_ok = bool(args.ceo_override_posted and override_reason)
                if not (receipt_ok or direct_ok):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_SHA_DRIFT",
                        f"POSTED chapter {ch} byte SHA drifted; requires --ceo-override-posted with either --reason \"...\" or matching --ceo-republish-receipt.",
                    )

        releasable_set = set(bstate["releasable_chapters"])
        for ch in pub_chapters:
            if ch not in releasable_set:
                raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HOLD_OR_EXCLUDED_CHAPTER", f"Chapter {ch} is HOLD or not releasable.")
            if ch in posted_rows and not args.ceo_override_posted:
                raise c.UNTWError(c.EXIT_CONFLICT, "POSTED_REEXPORT_BLOCKED", f"Chapter {ch} already POSTED; --ceo-override-posted required.")

        pub_fmt = args.publish_format or profile["export_profile"]["publish_format"]
        pub_tuples: list[tuple[int, str, str]] = []
        for ch in pub_chapters:
            sp = spans[ch]
            cleaned = _strip_author_notes(sp.normalized_text, profile["author_note_policy"])
            pub_tuples.append((ch, sp.heading_line, cleaned))

        # Truthful verification level (never over-claim on mixed batches!)
        all_sem_verified = (
            bstate["lifecycle_flags"]["semantic_verified"]
            and not bstate["spot_checked"]
            and all(bstate["chapters"][str(ch)]["state"] == "verified" for ch in pub_chapters)
        )
        verification_level = "SEMANTIC_VERIFIED" if all_sem_verified else "SPOT_CHECKED"

        hold_set = {int(hch) for hch in bstate.get("chapters_hold", [])}
        full_reader_chs = [ch for ch in sorted(spans) if ch not in hold_set]
        if not full_reader_chs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "HOLD_EXCLUDED_ALL_CHAPTERS", "All chapters in Reader_CURRENT.txt are excluded by HOLD.")
        full_rdr_bytes = b"".join(spans[ch].raw_bytes for ch in full_reader_chs) if hold_set else rdr_bytes

        # Build and validate ALL export payloads & paths in memory BEFORE modifying/unlinking out_dir
        reserved_lower = RESERVED_EXPORT_META_LOWER
        planned_writes: list[tuple[str, bytes]] = [] if publish_only else [("FULL_Reader.txt", full_rdr_bytes)]
        seen_lower: set[str] = set() if publish_only else {"full_reader.txt"}

        def _stage_write(fname: str, payload: bytes) -> None:
            low = fname.lower()
            if not fname or low in seen_lower or low in reserved_lower:
                raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_FILENAME_COLLISION", f"Export filename collision or reserved name: {fname!r}")
            seen_lower.add(low)
            planned_writes.append((fname, payload))

        if pub_fmt == "plain_txt":
            pub_bytes = ("\n\n".join(t[2].strip() for t in pub_tuples) + "\n").encode("utf-8")
            _stage_write("PUBLISH.txt", pub_bytes)
        elif pub_fmt == "markdown":
            md_blocks: list[str] = []
            for _ch, heading, body in pub_tuples:
                lines = body.splitlines()
                rest = "\n\n".join(ln.strip() for ln in lines[1:] if ln.strip())
                md_blocks.append(f"# {heading}\n\n{rest}")
            pub_bytes = ("\n\n---\n\n".join(md_blocks) + "\n").encode("utf-8")
            _stage_write("PUBLISH.md", pub_bytes)
        elif pub_fmt == "epub":
            eff = profile.get("effective_config", {})
            toc_title = eff.get("target_toc_title")
            rtl = bool(eff.get("target_rtl", False))
            book_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'untw.{args.novel}.{args.batch}')}"
            epub_bytes = _build_epub3_bytes(
                title=profile["display_title"],
                lang=profile["target_language"],
                book_uuid=book_uid,
                chapters=pub_tuples,
                toc_title=toc_title,
                rtl=rtl,
            )
            verify_epub3_export_gate(epub_bytes, profile["target_language"], len(pub_tuples), expected_chapters=pub_tuples, expected_rtl=rtl)
            _stage_write("PUBLISH.epub", epub_bytes)
        elif pub_fmt == "custom":
            tpl_rel = args.custom_template or profile["export_profile"].get("custom_template_path")
            if not tpl_rel:
                raise c.UNTWError(c.EXIT_USAGE, "CUSTOM_TEMPLATE_REQUIRED", "publish_format='custom' requires --custom-template or export_profile.custom_template_path.")
            tpl_p = c.check_input_path(
                tpl_rel,
                workspace,
                novel_id=args.novel,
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
            eff = profile.get("effective_config", {})
            default_ch_label = str(eff.get("target_chapter_label") or "Chapter")
            hdr_tpl = str(tpl.get("chapter_header_template", f"{default_ch_label} {{chapter}}: {{title}}"))
            hdr_no_title_tpl = str(tpl.get("chapter_header_no_title_template", f"{default_ch_label} {{chapter}}"))
            sb_repl = str(tpl.get("scene_break_replacement", "* * *"))
            p_sep = str(tpl.get("paragraph_separator", "\n\n"))
            ext = str(tpl.get("file_extension", ".txt"))
            if not ext.startswith(".") or len(ext) < 2 or "/" in ext or "\\" in ext or ".." in ext or ext.lower() == ".py":
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_EXT", f"Invalid extension {ext!r}")
            # Validate both header templates up front (even when a batch has all titled or all untitled chapters)
            _safe_format_template(hdr_tpl, {"chapter": 1, "title": "t"}, frozenset({"chapter", "title"}), label="chapter_header_template")
            _safe_format_template(hdr_no_title_tpl, {"chapter": 1, "title": ""}, frozenset({"chapter", "title"}), label="chapter_header_no_title_template")
            rendered_list: list[tuple[int, str]] = []
            for ch, heading, body in pub_tuples:
                title_part = _extract_heading_subtitle(heading)
                if title_part:
                    header_line = _safe_format_template(hdr_tpl, {"chapter": ch, "title": title_part}, frozenset({"chapter", "title"}), label="chapter_header_template")
                else:
                    header_line = _safe_format_template(hdr_no_title_tpl, {"chapter": ch, "title": ""}, frozenset({"chapter", "title"}), label="chapter_header_no_title_template")
                body_lines = [sb_repl if SCENE_BREAK_RE.match(ln) else ln.strip() for ln in body.splitlines()[1:] if ln.strip()]
                rendered_list.append((ch, header_line + p_sep + p_sep.join(body_lines) + "\n"))
            if split_mode == "per_chapter":
                fn_tpl = str(tpl.get("chapter_filename_template", "Chapter_{chapter:04d}" + ext))
                if "{chapter" not in fn_tpl:
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_TEMPLATE_FILENAME",
                        f"per_chapter chapter_filename_template {fn_tpl!r} must include a {{chapter}} placeholder.",
                    )
                for ch, content in rendered_list:
                    raw_fname = _safe_format_template(fn_tpl, {"chapter": ch}, frozenset({"chapter"}), label="chapter_filename_template")
                    fname = Path(raw_fname).name
                    if not fname or fname != raw_fname or ".." in fname or fname.lower() in seen_lower or fname.lower() in reserved_lower or fname.lower() in {"full_reader.md", "full_reader.epub"}:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "EXPORT_FILENAME_COLLISION",
                            f"per_chapter template filename {fname!r} collides with an existing or reserved export file.",
                        )
                    _stage_write(fname, content.encode("utf-8"))
            elif split_mode == "every_n_chapters":
                raw_n = tpl.get("split_chapters")
                if not vs.is_strict_int(raw_n) or raw_n < 1:
                    raise c.UNTWError(
                        c.EXIT_USAGE,
                        "INVALID_SPLIT_CHAPTERS",
                        f"every_n_chapters requires positive integer split_chapters >= 1, got {raw_n!r}.",
                    )
                fn_tpl = str(tpl.get("batch_filename_template", "Chapters_{start:04d}_{end:04d}" + ext))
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
                    fname = Path(raw_fname).name
                    if not fname or fname != raw_fname or ".." in fname or fname.lower() in seen_lower or fname.lower() in reserved_lower or fname.lower() in {"full_reader.md", "full_reader.epub"}:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "EXPORT_FILENAME_COLLISION",
                            f"every_n_chapters template filename {fname!r} collides with an existing or reserved export file.",
                        )
                    _stage_write(fname, "\n\n".join(x[1] for x in group).encode("utf-8"))
            else:
                fname = f"PUBLISH{ext}"
                _stage_write(fname, "\n\n".join(x[1] for x in rendered_list).encode("utf-8"))

        # Optional 3rd companion FULL_Reader (.md or .epub) filtered by HOLD (skipped when --publish-only)
        rdr_fmt = args.reader_format or profile["export_profile"].get("full_reader_format", "plain_txt")
        if not publish_only and rdr_fmt == "markdown":
            full_md_blocks = [f"# {spans[ch].heading_line}\n\n" + "\n\n".join(ln.strip() for ln in spans[ch].normalized_text.splitlines()[1:] if ln.strip()) for ch in full_reader_chs]
            _stage_write("FULL_Reader.md", ("\n\n---\n\n".join(full_md_blocks) + "\n").encode("utf-8"))
        elif not publish_only and rdr_fmt == "epub":
            eff = profile.get("effective_config", {})
            toc_title = eff.get("target_toc_title")
            rtl = bool(eff.get("target_rtl", False))
            full_tuples = [(ch, spans[ch].heading_line, spans[ch].normalized_text) for ch in full_reader_chs]
            f_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'untw.{args.novel}.{args.batch}.full')}"
            f_epub = _build_epub3_bytes(
                title=f"{profile['display_title']} (Full Reader)",
                lang=profile["target_language"],
                book_uuid=f_uid,
                chapters=full_tuples,
                toc_title=toc_title,
                rtl=rtl,
            )
            verify_epub3_export_gate(f_epub, profile["target_language"], len(full_tuples), expected_chapters=full_tuples, expected_rtl=rtl)
            _stage_write("FULL_Reader.epub", f_epub)

        if out_dir.exists() and (c.is_reparse_or_symlink(out_dir) or not out_dir.is_dir()):
            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Export target directory is invalid or symlink/junction: {out_dir}")

        freeze_wal_writes: list[tuple[Path, bytes]] = []
        if args.maintenance_tier == "canon_revision":
            freeze_ts = c.utc_now_iso()
            freeze_payload = (
                json.dumps(
                    {"frozen": True, "reason": "Auto-freeze on Level-3 canon_revision", "frozen_at": freeze_ts},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            ).encode("utf-8")
            for sub in planned_freeze_subs:
                freeze_wal_writes.append((sub / ".frozen_export.json", freeze_payload))
            freg_payload = (
                json.dumps(
                    {"schema_version": 1, "frozen_dirs": sorted(effective_frozen_dirs), "updated_at": freeze_ts},
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            ).encode("utf-8")
            freeze_wal_writes.append((exports_root / ".frozen_exports.json", freg_payload))

        zpath: Path | None = None
        zip_bytes: bytes | None = None
        zip_sha: str | None = None
        if args.out_zip:
            zpath = c.check_input_path(args.out_zip, workspace, novel_id=args.novel, allowed_root=exports_root)
            if (zpath.exists() or os.path.islink(zpath)) and c.is_reparse_or_symlink(zpath):
                raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Cannot overwrite symlink/junction ZIP: {zpath}")
            out_res = out_dir.resolve()
            z_res = zpath.resolve()
            conflict_paths = (
                {(out_dir / fn).resolve() for fn, _ in planned_writes}
                | {p.resolve() for p, _ in freeze_wal_writes}
                | {
                    (out_dir / "export_receipt.json").resolve(),
                    (out_dir / ".frozen_export.json").resolve(),
                    (out_dir / ".frozen_exports.json").resolve(),
                    (exports_root / ".frozen_exports.json").resolve(),
                }
            )
            zip_collides = (
                zpath.is_dir()
                or z_res == out_res
                or z_res in out_res.parents
                or any(z_res == cp or z_res in cp.parents or cp in z_res.parents for cp in conflict_paths)
            )
            if zip_collides:
                raise c.UNTWError(c.EXIT_CONFLICT, "ZIP_ALIAS_COLLISION", "--out-zip collides with export directory, payload file, or receipt.")
            zip_bytes, zip_sha = c.build_zip_bytes([(fn, payload) for fn, payload in sorted(planned_writes, key=lambda x: x[0])])

        written_files = {fname: c.sha256_bytes(payload) for fname, payload in planned_writes}
        receipt = {
            "schema_version": 1,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "publish_format": pub_fmt,
            "publish_chapters": pub_chapters,
            "publish_only": publish_only,
            "full_reader_omitted": publish_only,
            "source_reader_relpath": f"batches/{args.batch}/Reader_CURRENT.txt",
            "verification_level": verification_level,
            "semantic_verified": all_sem_verified,
            "audited_chapters": list(bstate.get("audited_chapters", [])),
            "reader_current_sha": live_rdr_sha,
            "excluded_hold_chapters": sorted(ch for ch in hold_set if ch in spans),
            "ceo_override_posted": bool(args.ceo_override_posted),
            "ceo_override_reason": override_reason or None,
            "files": written_files,
            "zip_sha256": zip_sha,
            "exported_at": c.utc_now_iso(),
        }
        receipt_bytes = (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

        wal_writes: list[tuple[Path, bytes]] = list(freeze_wal_writes)
        wal_writes.extend((out_dir / fname, payload) for fname, payload in planned_writes)
        if zpath is not None and zip_bytes is not None:
            wal_writes.append((zpath, zip_bytes))
        wal_writes.append((out_dir / "export_receipt.json", receipt_bytes))

        new_resolved = {p.resolve() for p, _payload in wal_writes}
        protected_posted_paths: set[Path] = set()
        posted_chs_by_path: dict[Path, set[int]] = {}
        for r in cmap:
            if str(r.get("posted", "")).strip().lower() == "true":
                prel = str(r.get("posted_reader_relpath") or "").strip()
                if prel:
                    try:
                        rp_p = Path(os.path.realpath(nd / prel))
                        protected_posted_paths.add(rp_p)
                        posted_chs_by_path.setdefault(rp_p, set()).add(int(r["canonical_chapter"]))
                    except (OSError, ValueError):
                        pass
        # Guard EVERY write target (payload files, ZIP, receipt) against mutating a registered POSTED snapshot
        for wp, new_payload in wal_writes:
            wp_real = Path(os.path.realpath(wp))
            if wp_real in protected_posted_paths and wp.is_file():
                if c.read_bytes_strict(wp) != new_payload:
                    linked_chs = sorted(posted_chs_by_path.get(wp_real, set()))
                    can_override_all = bool(args.ceo_override_posted) and (
                        bool(override_reason)
                        or (bool(linked_chs) and all(ch in repub_map for ch in linked_chs))
                    ) and all(ch in sel_chs for ch in linked_chs)
                    if not can_override_all:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "POSTED_EXPORT_OVERWRITE_BLOCKED",
                            f"Refusing to overwrite registered POSTED snapshot {wp.name!r} referenced by CHAPTER_MAP.csv for chapter(s) {linked_chs}. Export to a new directory.",
                        )
        stale_deletes: list[Path] = []
        if out_dir.is_dir():
            prev_rcpt_p = out_dir / "export_receipt.json"
            if prev_rcpt_p.exists() or os.path.islink(prev_rcpt_p):
                if c.is_reparse_or_symlink(prev_rcpt_p) or not prev_rcpt_p.is_file():
                    raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Prior export_receipt.json is invalid or symlink/junction: {prev_rcpt_p}")
                try:
                    prev_rcpt = vs.strict_json_loads(c.read_utf8_strict(prev_rcpt_p))
                except Exception as exc:
                    raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_PRIOR_EXPORT_RECEIPT", f"Cannot parse prior export_receipt.json cleanly: {exc}") from exc
                if not isinstance(prev_rcpt, dict) or not isinstance(prev_rcpt.get("files"), dict):
                    raise c.UNTWError(c.EXIT_CONFLICT, "INVALID_PRIOR_EXPORT_RECEIPT", "Prior export_receipt.json must be an object with files{}.")
                hex64_re = re.compile(r"^[0-9a-f]{64}$")
                for stale_fname, expected_sha in prev_rcpt["files"].items():
                    if (
                        not isinstance(stale_fname, str)
                        or not stale_fname
                        or "/" in stale_fname
                        or "\\" in stale_fname
                        or stale_fname in {".", ".."}
                        or stale_fname.lower() in RESERVED_EXPORT_META_LOWER
                    ):
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "INVALID_PRIOR_EXPORT_RECEIPT",
                            f"Invalid or reserved file key in prior export_receipt.json: {stale_fname!r}",
                        )
                    sp_old = c.assert_no_junction_escape(out_dir / stale_fname, out_dir)
                    if sp_old.resolve() in new_resolved or Path(os.path.realpath(sp_old)) in protected_posted_paths:
                        continue
                    if sp_old.exists() or os.path.islink(sp_old):
                        if c.is_reparse_or_symlink(sp_old) or not sp_old.is_file():
                            raise c.UNTWError(c.EXIT_CONFLICT, "PATH_CONTAINMENT_VIOLATION", f"Prior export artifact is invalid or symlink/junction: {sp_old}")
                        if not isinstance(expected_sha, str) or not hex64_re.fullmatch(expected_sha) or c.sha256_file(sp_old) != expected_sha:
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "EXPORT_STALE_ARTIFACT_MODIFIED",
                                f"Refusing to delete modified prior export artifact {stale_fname!r} in {out_dir.name!r}.",
                            )
                        stale_deletes.append(sp_old)

        # Single atomic WAL transaction: stage 100% -> commit intent -> write payloads/ZIP/receipt/freeze -> unlink verified stale files
        c.run_wal_transaction(nd, bd / "history", wal_writes, deletes=stale_deletes, op_name="w5_export")
    return {"status": "OK", **receipt}


def cmd_glossary_export(args: Any, workspace: Path) -> dict[str, Any]:
    """Spoiler-free /wiki export: strict public allowlist, fail-closed on null/ambiguous first_use."""
    nd = c.get_novel_dir(workspace, args.novel)
    profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    cmap = c.load_chapter_map(nd)
    eff_edition = getattr(args, "edition", None) or profile["primary_edition_id"]
    omit_summaries = bool(getattr(args, "omit_summaries", False))

    posted_chapter_set: set[int] | None = None
    if args.up_to_chapter is not None:
        cutoff = int(args.up_to_chapter)
    else:
        posted_chapter_set = {
            int(r["canonical_chapter"])
            for r in cmap
            if r.get("posted", "").lower() == "true" and (not r.get("edition_id") or r.get("edition_id") == eff_edition)
        }
        cutoff = max(posted_chapter_set, default=0)

    public_entries: list[dict[str, Any]] = []
    legacy_missing_first_use: list[dict[str, Any]] = []
    for t in mg.get("terms", []):
        if t.get("decision_status") == "deprecated":
            continue
        fu = t.get("first_use")
        prov_str = str(t.get("provenance", "")).strip().lower()
        is_adopted_legacy = prov_str.startswith("adopted_") or str(t.get("remark", "")).strip().lower().startswith("adopted_from:")
        if fu is None or not vs.is_strict_int(fu) or fu < 1:
            if is_adopted_legacy:
                legacy_missing_first_use.append(
                    {
                        "source": t["source"],
                        "target": t["target"],
                        "category": t["category"],
                        "canonical_id": t["canonical_id"],
                    }
                )
                continue
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "AMBIGUOUS_FIRST_USE",
                f"Active glossary term {t.get('canonical_id')!r} ({t.get('source')!r}) has null/ambiguous first_use; failing closed to prevent spoilers.",
            )
        if posted_chapter_set is not None:
            if fu not in posted_chapter_set:
                continue
        elif fu > cutoff:
            continue
        # Strict public allowlist ONLY (strips remark, negative_guards, change_history, provenance & future-chapter senses!)
        eligible_senses: list[dict[str, Any]] = []
        for s in t.get("senses") or []:
            if not isinstance(s, dict):
                continue
            s_fu = s.get("first_use")
            if s_fu is not None and vs.is_strict_int(s_fu):
                if posted_chapter_set is not None:
                    if s_fu not in posted_chapter_set:
                        continue
                elif s_fu > cutoff:
                    continue
            meaning = str(s.get("meaning", ""))
            # Strip any spoiler-tagged clauses (including multiline spoilers)
            if re.search(r"(?i)\[\s*spoiler", meaning):
                meaning = re.sub(r"(?is)\[\s*spoiler[^\]]*\].*$", "", meaning).strip()
            eligible_senses.append({**s, "meaning": meaning})
        summary = eligible_senses[0]["meaning"] if eligible_senses else ""
        public_entries.append(
            {
                "source": t["source"],
                "target": t["target"],
                "category": t["category"],
                "summary": summary,
                "first_use": fu,
            }
        )
    public_entries.sort(key=lambda x: (x["first_use"], x["category"], x["target"]))

    if args.format == "md":
        if omit_summaries:
            lines = [f"# Glossary & Cast Wiki (Up to Chapter {cutoff})", "", "| Term | Original | Category | First Appearance |", "|---|---|---|---|"]
            for e in public_entries:
                lines.append(f"| {_md_escape_cell(e['target'])} | {_md_escape_cell(e['source'])} | `{_md_escape_cell(e['category'])}` | Ch. {e['first_use']} |")
        else:
            lines = [f"# Glossary & Cast Wiki (Up to Chapter {cutoff})", "", "| Term | Original | Category | First Appearance | Summary |", "|---|---|---|---|---|"]
            for e in public_entries:
                lines.append(
                    f"| {_md_escape_cell(e['target'])} | {_md_escape_cell(e['source'])} | `{_md_escape_cell(e['category'])}` | Ch. {e['first_use']} | {_md_escape_cell(e['summary'])} |"
                )
        rendered = "\n".join(lines) + "\n"
    else:
        lines = [f"Glossary & Cast Wiki (Up to Chapter {cutoff})", ""]
        for e in public_entries:
            if omit_summaries:
                lines.append(f"- {e['target']} ({e['source']}) [{e['category']}, Ch. {e['first_use']}]")
            else:
                lines.append(f"- {e['target']} ({e['source']}) [{e['category']}, Ch. {e['first_use']}]: {e['summary']}")
        rendered = "\n".join(lines) + "\n"

    if legacy_missing_first_use and getattr(args, "include_legacy_unnumbered", False):
        if args.format == "md":
            rendered += "\n## Adopted Legacy Terms (First Appearance Unassigned)\n\n| Term | Original | Category |\n|---|---|---|\n"
            for e in sorted(legacy_missing_first_use, key=lambda x: (x["category"], x["target"])):
                rendered += f"| {_md_escape_cell(e['target'])} | {_md_escape_cell(e['source'])} | `{_md_escape_cell(e['category'])}` |\n"
        else:
            rendered += "\nAdopted Legacy Terms (First Appearance Unassigned)\n"
            for e in sorted(legacy_missing_first_use, key=lambda x: (x["category"], x["target"])):
                rendered += f"- {e['target']} ({e['source']}) [{e['category']}]\n"

    out_str: str | None = None
    if args.out:
        out_p = c.assert_safe_report_output(
            c.check_input_path(args.out, workspace, novel_id=args.novel, allowed_root=nd),
            nd,
        )
        rel_out = out_p.relative_to(Path(os.path.realpath(nd))).as_posix()
        rel_cf = rel_out.casefold()
        if rel_cf.startswith(("batches/", "source/", "history/")):
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "FORBIDDEN_OUTPUT_PATH",
                f"glossary-export cannot overwrite protected batch/source/authority path: {rel_out}",
            )
        out_real = Path(os.path.realpath(out_p))
        for r in cmap:
            if str(r.get("posted", "")).strip().lower() == "true":
                prel = str(r.get("posted_reader_relpath") or "").strip()
                if prel:
                    try:
                        if Path(os.path.realpath(nd / prel)) == out_real:
                            raise c.UNTWError(
                                c.EXIT_CONFLICT,
                                "FORBIDDEN_OUTPUT_PATH",
                                f"glossary-export cannot overwrite POSTED snapshot: {prel}",
                            )
                    except OSError:
                        pass
        c.atomic_write_bytes(out_p, rendered.encode("utf-8"), allowed_root=nd)
        out_str = str(out_p)
    return {
        "status": "OK",
        "edition_id": eff_edition,
        "omit_summaries": omit_summaries,
        "up_to_chapter": cutoff,
        "exported_terms": len(public_entries),
        "legacy_terms_missing_first_use": len(legacy_missing_first_use),
        "out_path": out_str,
        "content": rendered,
    }


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="export.py", description="UNTW W5 Export, Freeze & Spoiler-Free Wiki Helper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_exp = sub.add_parser("w5-export")
    p_exp.add_argument("--novel", required=True)
    p_exp.add_argument("--batch", required=True)
    p_exp.add_argument("--publish-range", default=None)
    p_exp.add_argument("--chapters", default=None, help="Discrete/mixed chapter selection e.g. 102,107,144")
    p_exp.add_argument("--publish-only", action="store_true", help="Omit FULL_Reader copy (records canonical Reader_CURRENT.txt SHA in receipt)")
    p_exp.add_argument("--out-dir", required=True)
    p_exp.add_argument("--out-zip", default=None)
    p_exp.add_argument("--publish-format", default=None, choices=["plain_txt", "markdown", "epub", "custom"])
    p_exp.add_argument("--reader-format", default=None, choices=["plain_txt", "markdown", "epub"])
    p_exp.add_argument("--custom-template", default=None)
    p_exp.add_argument("--maintenance-tier", default="micro_fix", choices=["micro_fix", "batch_patch", "canon_revision"])
    p_exp.add_argument("--ceo-override-posted", action="store_true")
    p_exp.add_argument("--reason", default=None, help="Explicit CEO/user errata reason (no manual JSON receipt required)")
    p_exp.add_argument("--ceo-republish-receipt", default=None)

    p_fr = sub.add_parser("freeze-exports")
    p_fr.add_argument("--novel", required=True)
    p_fr.add_argument("--batch", required=True)
    p_fr.add_argument("--reason", default=None)

    p_gl = sub.add_parser("glossary-export")
    p_gl.add_argument("--novel", required=True)
    p_gl.add_argument("--edition", default=None)
    p_gl.add_argument("--up-to-chapter", type=int, default=None)
    p_gl.add_argument("--format", default="md", choices=["md", "txt"])
    p_gl.add_argument("--out", default=None)
    p_gl.add_argument("--omit-summaries", action="store_true")
    p_gl.add_argument("--include-legacy-unnumbered", action="store_true")

    args = parser.parse_args(argv)
    workspace = c.resolve_workspace(args.workspace)
    with c.helper_lease(workspace, op=f"export:{args.subcmd}"):
        if args.subcmd == "w5-export":
            res = cmd_w5_export(args, workspace)
        elif args.subcmd == "freeze-exports":
            res = cmd_freeze_exports(args, workspace)
        elif args.subcmd == "glossary-export":
            res = cmd_glossary_export(args, workspace)
        else:
            raise c.UNTWError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown subcommand {args.subcmd}")
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    raise SystemExit(main())

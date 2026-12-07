#!/usr/bin/env python3
"""UNTW W5 Multi-Format & EPUB 3 Export Gate, Level-3 Freeze & Spoiler-Free /wiki Export."""

from __future__ import annotations

import html
import io
import json
import os
import re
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

TOC_TITLE_BY_LANG = {"vi": "Mục Lục", "en": "Table of Contents", "zh": "目录", "ja": "目次", "ko": "목차"}
SCENE_BREAK_RE = re.compile(r"^\s*(?:\*{3,}|-{3,}|\*\s+\*\s+\*|＊\s*＊\s*＊)\s*$")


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
) -> bytes:
    """Build valid EPUB 3 archive (uncompressed mimetype first, OPF, nav.xhtml, toc.ncx, dark-safe CSS)."""
    toc_title = TOC_TITLE_BY_LANG.get(lang.split("-", 1)[0].lower(), "Table of Contents")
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
                f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{html.escape(lang)}" lang="{html.escape(lang)}">\n'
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
            f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{html.escape(lang)}" lang="{html.escape(lang)}">\n'
            f'<head><meta charset="utf-8"/><title>{html.escape(toc_title)}</title></head>\n'
            f'<body><nav epub:type="toc" id="toc"><h1>{html.escape(toc_title)}</h1><ol>\n'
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
            '  <spine toc="ncx">\n'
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
) -> None:
    """EPUB 3 Export Gate verifying mimetype position/storage, OPF/nav/ncx 1:1 unique spine parity, xml:lang, CSS & ordered readback."""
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
        nav_hrefs = [a.attrib.get("href", "") for a in nav_root.iter() if a.tag.endswith("}a") or a.tag == "a"]
        if nav_hrefs != spine_hrefs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_NAV_SPINE_MISMATCH", f"nav.xhtml links {nav_hrefs} != spine {spine_hrefs}")

        ncx = ET.fromstring(zf.read("OEBPS/toc.ncx"))
        ncx_srcs = [e.attrib.get("src", "") for e in ncx.iter() if e.tag.endswith("content")]
        if ncx_srcs != spine_hrefs:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "EPUB3_NCX_MISMATCH", f"toc.ncx targets {ncx_srcs} != spine {spine_hrefs}")

        if expected_chapters:
            for href, (_ch, heading, body_text) in zip(spine_hrefs, expected_chapters):
                xhtml_raw = zf.read(f"OEBPS/{href}").decode("utf-8")
                root = ET.fromstring(xhtml_raw)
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


def cmd_w5_export(args: Any, workspace: Path) -> dict[str, Any]:
    nd = c.get_novel_dir(workspace, args.novel)
    bd = c.get_batch_dir(nd, args.batch)
    exports_root = bd / "exports"
    exports_root.mkdir(parents=True, exist_ok=True)
    out_dir = c.assert_no_junction_escape(Path(args.out_dir).resolve(), exports_root)
    s_ch, e_ch = c.parse_range_expr(args.publish_range)

    with c.novel_commit_lock(nd, op="w5_export"):
        profile = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
        bstate = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        cmap = c.load_chapter_map(nd)

        if args.maintenance_tier == "canon_revision":
            _freeze_existing_exports(exports_root, nd, "Auto-freeze on Level-3 canon_revision")

        frozen_dirs = _load_frozen_registry(exports_root)
        if _is_frozen_export_path(out_dir, exports_root, frozen_dirs):
            raise c.UNTWError(c.EXIT_CONFLICT, "FROZEN_EXPORT_IMMUTABLE", f"Export bundle {out_dir.name!r} is frozen.")
        if args.out_zip:
            zpath_pre = c.assert_no_junction_escape(Path(args.out_zip).resolve(), exports_root)
            if _is_frozen_export_path(zpath_pre, exports_root, frozen_dirs):
                raise c.UNTWError(
                    c.EXIT_CONFLICT,
                    "FROZEN_EXPORT_IMMUTABLE",
                    f"--out-zip target {zpath_pre.name!r} lies inside a frozen export bundle.",
                )

        if not bstate["lifecycle_flags"]["release_ready"]:
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "A51_NOT_PASSED", "Pass integrity.py check-a51 before w5-export.")

        rdr_bytes = c.read_bytes_strict(bd / "Reader_CURRENT.txt")
        live_rdr_sha = c.sha256_bytes(rdr_bytes)
        if bstate.get("reader_current_sha") and bstate["reader_current_sha"] != live_rdr_sha:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "UNSYNCED_MANUAL_EDIT",
                "Reader_CURRENT.txt SHA differs from BATCH_STATE.json; run 'guarded_patch.py sync-manual-edit' (/save-edits) first.",
            )

        spans = {s.chapter_num: s for s in c.parse_chapters_from_bytes(rdr_bytes, c.get_target_heading_regex(profile))}
        posted_rows = {
            int(r["canonical_chapter"]): r
            for r in cmap
            if r["edition_id"] == bstate["edition_id"] and r["posted"].lower() == "true"
        }

        republish_ok = False
        if args.ceo_republish_receipt:
            rr = vs.strict_json_loads(c.read_utf8_strict(Path(args.ceo_republish_receipt).resolve()))
            if rr.get("approved") is True and rr.get("batch_id") == args.batch:
                republish_ok = True

        # Verify POSTED chapter_byte_sha256 in FULL_Reader
        for ch, row in posted_rows.items():
            if ch in spans and spans[ch].byte_sha256 != row["chapter_byte_sha256"]:
                if not (args.ceo_override_posted and republish_ok):
                    raise c.UNTWError(
                        c.EXIT_CONFLICT,
                        "POSTED_SHA_DRIFT",
                        f"POSTED chapter {ch} byte SHA drifted; requires BOTH --ceo-override-posted AND --ceo-republish-receipt.",
                    )

        pub_chapters = list(range(s_ch, e_ch + 1))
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

        out_dir.mkdir(parents=True, exist_ok=True)
        written_files: dict[str, str] = {}
        written_files["FULL_Reader.txt"] = c.atomic_write_bytes(out_dir / "FULL_Reader.txt", rdr_bytes, allowed_root=nd)

        if pub_fmt == "plain_txt":
            pub_bytes = ("\n\n".join(t[2].strip() for t in pub_tuples) + "\n").encode("utf-8")
            written_files["PUBLISH.txt"] = c.atomic_write_bytes(out_dir / "PUBLISH.txt", pub_bytes, allowed_root=nd)
        elif pub_fmt == "markdown":
            md_blocks: list[str] = []
            for _ch, heading, body in pub_tuples:
                lines = body.splitlines()
                rest = "\n\n".join(ln.strip() for ln in lines[1:] if ln.strip())
                md_blocks.append(f"# {heading}\n\n{rest}")
            pub_bytes = ("\n\n---\n\n".join(md_blocks) + "\n").encode("utf-8")
            written_files["PUBLISH.md"] = c.atomic_write_bytes(out_dir / "PUBLISH.md", pub_bytes, allowed_root=nd)
        elif pub_fmt == "epub":
            book_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'untw.{args.novel}.{args.batch}')}"
            epub_bytes = _build_epub3_bytes(
                title=profile["display_title"],
                lang=profile["target_language"],
                book_uuid=book_uid,
                chapters=pub_tuples,
            )
            verify_epub3_export_gate(epub_bytes, profile["target_language"], len(pub_tuples), expected_chapters=pub_tuples)
            written_files["PUBLISH.epub"] = c.atomic_write_bytes(out_dir / "PUBLISH.epub", epub_bytes, allowed_root=nd)
        elif pub_fmt == "custom":
            tpl_rel = args.custom_template or profile["export_profile"].get("custom_template_path")
            if not tpl_rel:
                raise c.UNTWError(c.EXIT_USAGE, "CUSTOM_TEMPLATE_REQUIRED", "publish_format='custom' requires --custom-template or export_profile.custom_template_path.")
            tpl_p = c.assert_no_junction_escape(Path(tpl_rel) if Path(tpl_rel).is_absolute() else (workspace / tpl_rel), workspace)
            if tpl_p.suffix.lower() != ".json":
                raise c.UNTWError(c.EXIT_CONFLICT, "CUSTOM_TEMPLATE_JSON_ONLY", "Declarative custom export template must be .json (executable scripts forbidden).")
            tpl = vs.strict_json_loads(c.read_utf8_strict(tpl_p))
            split_mode = tpl.get("split_mode", "single_file")
            hdr_tpl = str(tpl.get("chapter_header_template", "Chapter {chapter}: {title}"))
            hdr_no_title_tpl = str(tpl.get("chapter_header_no_title_template", "Chapter {chapter}"))
            sb_repl = str(tpl.get("scene_break_replacement", "* * *"))
            p_sep = str(tpl.get("paragraph_separator", "\n\n"))
            ext = str(tpl.get("file_extension", ".txt"))
            if not ext.startswith(".") or "/" in ext or "\\" in ext:
                raise c.UNTWError(c.EXIT_USAGE, "INVALID_TEMPLATE_EXT", f"Invalid extension {ext!r}")
            rendered_list: list[tuple[int, str]] = []
            for ch, heading, body in pub_tuples:
                title_part = heading.split(":", 1)[1].strip() if ":" in heading else ""
                header_line = hdr_tpl.format(chapter=ch, title=title_part) if title_part else hdr_no_title_tpl.format(chapter=ch)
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
                reserved_lower = {"full_reader.txt", "full_reader.md", "full_reader.epub", "export_receipt.json", ".frozen_export.json"}
                planned_files: list[tuple[str, bytes]] = []
                seen_lower: set[str] = {k.lower() for k in written_files}
                for ch, content in rendered_list:
                    try:
                        raw_fname = fn_tpl.format(chapter=ch)
                    except (KeyError, ValueError, IndexError) as exc:
                        raise c.UNTWError(
                            c.EXIT_USAGE,
                            "INVALID_TEMPLATE_FILENAME",
                            f"Invalid per_chapter chapter_filename_template {fn_tpl!r}: {exc}",
                        ) from exc
                    fname = Path(raw_fname).name
                    if not fname or fname.lower() in seen_lower or fname.lower() in reserved_lower:
                        raise c.UNTWError(
                            c.EXIT_CONFLICT,
                            "EXPORT_FILENAME_COLLISION",
                            f"per_chapter template filename {fname!r} collides with an existing or reserved export file.",
                        )
                    seen_lower.add(fname.lower())
                    planned_files.append((fname, content.encode("utf-8")))
                for fname, payload in planned_files:
                    written_files[fname] = c.atomic_write_bytes(out_dir / fname, payload, allowed_root=nd)
            else:
                fname = f"PUBLISH{ext}"
                if fname in written_files:
                    raise c.UNTWError(c.EXIT_CONFLICT, "EXPORT_FILENAME_COLLISION", f"Export filename collision: {fname!r}")
                written_files[fname] = c.atomic_write_bytes(out_dir / fname, "\n\n".join(x[1] for x in rendered_list).encode("utf-8"), allowed_root=nd)

        # Optional 3rd companion FULL_Reader (.md or .epub)
        rdr_fmt = args.reader_format or profile["export_profile"].get("full_reader_format", "plain_txt")
        if rdr_fmt == "markdown":
            full_md_blocks = [f"# {spans[ch].heading_line}\n\n" + "\n\n".join(ln.strip() for ln in spans[ch].normalized_text.splitlines()[1:] if ln.strip()) for ch in sorted(spans)]
            written_files["FULL_Reader.md"] = c.atomic_write_bytes(out_dir / "FULL_Reader.md", ("\n\n---\n\n".join(full_md_blocks) + "\n").encode("utf-8"), allowed_root=nd)
        elif rdr_fmt == "epub":
            full_tuples = [(ch, spans[ch].heading_line, spans[ch].normalized_text) for ch in sorted(spans)]
            f_uid = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'untw.{args.novel}.{args.batch}.full')}"
            f_epub = _build_epub3_bytes(title=f"{profile['display_title']} (Full Reader)", lang=profile["target_language"], book_uuid=f_uid, chapters=full_tuples)
            verify_epub3_export_gate(f_epub, profile["target_language"], len(full_tuples), expected_chapters=full_tuples)
            written_files["FULL_Reader.epub"] = c.atomic_write_bytes(out_dir / "FULL_Reader.epub", f_epub, allowed_root=nd)

        zip_sha: str | None = None
        if args.out_zip:
            zpath = c.assert_no_junction_escape(Path(args.out_zip).resolve(), exports_root)
            if zpath.resolve() in {(out_dir / fn).resolve() for fn in written_files}:
                raise c.UNTWError(c.EXIT_CONFLICT, "ZIP_ALIAS_COLLISION", "--out-zip cannot alias an exported file.")
            tmp_z = zpath.parent / f".{zpath.name}.{os.getpid()}.tmp"
            with zipfile.ZipFile(tmp_z, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for fn in sorted(written_files):
                    zf.write(out_dir / fn, arcname=fn)
            with zipfile.ZipFile(tmp_z, "r") as zf:
                if zf.testzip() is not None:
                    raise c.UNTWError(c.EXIT_IO, "ZIP_CRC_FAIL", "Export ZIP CRC verification failed.")
            c.atomic_replace(tmp_z, zpath)
            zip_sha = c.sha256_file(zpath)

        receipt = {
            "schema_version": 1,
            "novel_id": args.novel,
            "batch_id": args.batch,
            "publish_format": pub_fmt,
            "publish_chapters": pub_chapters,
            "verification_level": verification_level,
            "semantic_verified": all_sem_verified,
            "audited_chapters": list(bstate.get("audited_chapters", [])),
            "files": written_files,
            "zip_sha256": zip_sha,
            "exported_at": c.utc_now_iso(),
        }
        c.atomic_write_json(out_dir / "export_receipt.json", receipt, allowed_root=nd)
    return {"status": "OK", **receipt}


def cmd_glossary_export(args: Any, workspace: Path) -> dict[str, Any]:
    """Spoiler-free /wiki export: strict public allowlist, fail-closed on null/ambiguous first_use."""
    nd = c.get_novel_dir(workspace, args.novel)
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    cmap = c.load_chapter_map(nd)

    if args.up_to_chapter is not None:
        cutoff = int(args.up_to_chapter)
    else:
        cutoff = max((int(r["canonical_chapter"]) for r in cmap if r["posted"].lower() == "true"), default=0)

    public_entries: list[dict[str, Any]] = []
    for t in mg.get("terms", []):
        if t.get("decision_status") == "deprecated":
            continue
        fu = t.get("first_use")
        if fu is None or not vs.is_strict_int(fu) or fu < 1:
            raise c.UNTWError(
                c.EXIT_GATE_BLOCKED,
                "AMBIGUOUS_FIRST_USE",
                f"Active glossary term {t.get('canonical_id')!r} ({t.get('source')!r}) has null/ambiguous first_use; failing closed to prevent spoilers.",
            )
        if fu > cutoff:
            continue
        # Strict public allowlist ONLY (strips remark, negative_guards, change_history, provenance & future-chapter senses!)
        eligible_senses: list[dict[str, Any]] = []
        for s in t.get("senses") or []:
            if not isinstance(s, dict):
                continue
            s_fu = s.get("first_use")
            if s_fu is not None and vs.is_strict_int(s_fu) and s_fu > cutoff:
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
        lines = [f"# Glossary & Cast Wiki (Up to Chapter {cutoff})", "", "| Term | Original | Category | First Appearance | Summary |", "|---|---|---|---|---|"]
        for e in public_entries:
            lines.append(f"| {e['target']} | {e['source']} | `{e['category']}` | Ch. {e['first_use']} | {e['summary']} |")
        rendered = "\n".join(lines) + "\n"
    else:
        lines = [f"Glossary & Cast Wiki (Up to Chapter {cutoff})", ""]
        for e in public_entries:
            lines.append(f"- {e['target']} ({e['source']}) [{e['category']}, Ch. {e['first_use']}]: {e['summary']}")
        rendered = "\n".join(lines) + "\n"

    out_str: str | None = None
    if args.out:
        out_p = c.assert_no_junction_escape(Path(args.out).resolve(), nd)
        rel_out = out_p.relative_to(Path(os.path.realpath(nd))).as_posix()
        protected_names = set(c.TIER2_FILES) | {"ACTIVE_BATCHES.json", "BATCH_STATE.json", "RAW0.txt", "Reader_CURRENT.txt", "SOURCE_CLEAN.txt", "QA_LEDGER.jsonl"}
        if rel_out.startswith(("batches/", "SOURCE/", "history/")) or out_p.name in protected_names:
            raise c.UNTWError(
                c.EXIT_CONFLICT,
                "FORBIDDEN_OUTPUT_PATH",
                f"glossary-export cannot overwrite protected batch/source/authority path: {rel_out}",
            )
        c.atomic_write_bytes(out_p, rendered.encode("utf-8"), allowed_root=nd)
        out_str = str(out_p)
    return {"status": "OK", "up_to_chapter": cutoff, "exported_terms": len(public_entries), "out_path": out_str, "content": rendered}


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = c.UNTWArgumentParser(prog="export.py", description="UNTW W5 Export, Freeze & Spoiler-Free Wiki Helper")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="subcmd", required=True)

    p_exp = sub.add_parser("w5-export")
    p_exp.add_argument("--novel", required=True)
    p_exp.add_argument("--batch", required=True)
    p_exp.add_argument("--publish-range", required=True)
    p_exp.add_argument("--out-dir", required=True)
    p_exp.add_argument("--out-zip", default=None)
    p_exp.add_argument("--publish-format", default=None, choices=["plain_txt", "markdown", "epub", "custom"])
    p_exp.add_argument("--reader-format", default=None, choices=["plain_txt", "markdown", "epub"])
    p_exp.add_argument("--custom-template", default=None)
    p_exp.add_argument("--maintenance-tier", default="micro_fix", choices=["micro_fix", "batch_patch", "canon_revision"])
    p_exp.add_argument("--ceo-override-posted", action="store_true")
    p_exp.add_argument("--ceo-republish-receipt", default=None)

    p_fr = sub.add_parser("freeze-exports")
    p_fr.add_argument("--novel", required=True)
    p_fr.add_argument("--batch", required=True)
    p_fr.add_argument("--reason", default=None)

    p_gl = sub.add_parser("glossary-export")
    p_gl.add_argument("--novel", required=True)
    p_gl.add_argument("--up-to-chapter", type=int, default=None)
    p_gl.add_argument("--format", default="md", choices=["md", "txt"])
    p_gl.add_argument("--out", default=None)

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

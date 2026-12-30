"""Offline self-falsification tests for Universal Inline Notes, RTL EPUB 3 footnotes & Pluggable Hako Adapters (UNTW)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.helpers import export as exp_mod  # noqa: E402
from core.workflow.helpers import inline_notes  # noqa: E402
from core.workflow.publishers import hako as hako_pub  # noqa: E402


SAMPLE_TOC_HTML = """
<html><body>
  <span class="series-name"><a href="/truyen/888-untw-demo">Demo Novel</a></span>
  <section class="volume-list">
    <span class="sect-title">Vol 1</span>
    <a href="/truyen/888-untw-demo/t201-vol-1"></a>
    <ul class="list-chapters">
      <li class="chapter-name"><a href="/truyen/888-untw-demo/c6001-ch-1">Chapter 1: Dawn</a></li>
      <li class="chapter-name"><a href="/truyen/888-untw-demo/c6002-ch-2">Chapter 2: Noon</a></li>
    </ul>
  </section>
</body></html>
"""

class TestInlineNotesAndHakoUNTW(unittest.TestCase):
    def test_contents(self):
        toc = hako_pub._Contents("https://docln.sbs")
        toc.feed(SAMPLE_TOC_HTML)
        self.assertTrue(toc.rows)

    def test_no_silent_loss_in_editor(self):
        site = "https://docln.sbs"
        action = "/action/chapter/update"
        for content in ("<p>hello<img src='x'></p>", "&lt;p&gt;hello&lt;img src='x'&gt;&lt;/p&gt;"):
            form = hako_pub._HakoForm(f'<form action="{action}" method="post"><textarea name="content">{content}</textarea></form>', site, action)
            self.assertEqual(form.one("content"), "<p>hello<img src='x'></p>")

    def test_batch_wire_format(self):
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub.batch_txt([])
        for n in (1, 2, 20):
            payload = hako_pub.batch_txt([(str(i), "Việt\r\nNam") for i in range(n)])
            self.assertEqual(payload.count(b"*** "), n)
            self.assertIn("Việt\nNam".encode(), payload)
        for rows in ([("X", "a"), ("X", "b")], [("Y", "*** z")], [("Y", "\ufeffbody")],
                     [(str(i), "x") for i in range(21)], [("A", "x"*5000000)]):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.batch_txt(rows)

    def test_retry_after_stops_without_replay(self):
        from types import SimpleNamespace
        for value in ("30", "Fri, 21 Dec 2029 07:28:00 GMT", "unspecified"):
            with self.assertRaises(hako_pub.HakoPublishError) as stopped:
                hako_pub._checked_response(SimpleNamespace(status=429, headers={"retry-after": value}))
            self.assertEqual(stopped.exception.code, "HAKO_RATE_LIMIT")
            self.assertIn("unknown" if value == "unspecified" else "+00:00", str(stopped.exception))

    def test_inline_notes_parser_optional_cap_and_rtl_arabic_epub3_footnotes(self) -> None:
        sample = "Paragraph[[note: Explanation (with nested [brackets] and \\] escape)]] and [[note: " + ("x" * 540) + "]]."
        spans = inline_notes.validate_inline_notes(sample, max_note_chars=None)
        self.assertEqual(len(spans), 2)
        self.assertEqual(len(spans[1].plain_text), 540)

        with self.assertRaises(inline_notes.InlineNoteError) as ctx:
            inline_notes.validate_inline_notes(sample, max_note_chars=500, chapter_id=1)
        self.assertEqual(ctx.exception.code, "INLINE_NOTE_TOO_LONG")

        # Radar masking: short gloss masked, untranslated note NOT masked, prose NEVER masked
        m_good, _ = inline_notes.mask_inline_notes_for_radar("Translated text[[note: Original term: 魔法 (magic)]] end.")
        self.assertNotIn("魔", m_good)
        m_bad, _ = inline_notes.mask_inline_notes_for_radar("Translated text[[note: 这是一段完全没有翻译的中文长注释]] end.")
        self.assertIn("这", m_bad)
        m_prose, _ = inline_notes.mask_inline_notes_for_radar("Leftover 魔法 outside[[note: Clean English note]].")
        self.assertIn("魔", m_prose)

        # RTL Arabic EPUB 3 with inline notes must pass strict verify_epub3_export_gate!
        ar_heading = "الفصل 1: البداية"
        ar_body = f"{ar_heading}\n\nسارت البطلة في الممر[[note: مصطلح سحري قديم (توضيح)]].\n"
        ar_chapters = [(1, ar_heading, ar_body)]
        epub_bytes = exp_mod._build_epub3_bytes(
            title="رواية تجريبية",
            lang="ar",
            book_uuid="urn:uuid:untw-rtl-note-test",
            chapters=ar_chapters,
            rtl=True,
            note_mode="keep",
        )
        exp_mod.verify_epub3_export_gate(epub_bytes, "ar", 1, expected_chapters=ar_chapters, expected_rtl=True)
        with zipfile.ZipFile(io.BytesIO(epub_bytes), "r") as zf:
            ch_xml = zf.read("OEBPS/ch0001.xhtml").decode("utf-8")
            ET.fromstring(ch_xml)
            self.assertIn('dir="rtl"', ch_xml)
            self.assertIn('epub:type="noteref"', ch_xml)
            self.assertIn('epub:type="footnote"', ch_xml)

    def test_zero_playwright(self):
            with mock.patch.object(hako_pub, "check_playwright_available", return_value=False):
                with self.assertRaises(hako_pub.HakoPublishError) as pctx:
                    hako_pub.require_playwright_or_fail()
                self.assertEqual(pctx.exception.code, "OPTIONAL_DEPENDENCY_MISSING")
                self.assertEqual(pctx.exception.exit_code, c.EXIT_USAGE)

    def test_qa_hardening_regressions(self) -> None:
        import tomllib
        import zipfile

        # 1. pyproject.toml classifiers must parse under [project]
        pyproj = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertIsInstance(pyproj["project"].get("classifiers"), list)
        self.assertGreater(len(pyproj["project"]["classifiers"]), 0)
        self.assertIn("hako", pyproj["project"].get("optional-dependencies", {}))

        # 2. 60 consecutive Han chars in a note MUST NOT be masked, and UNTW markup stripping preserves untranslated notes
        import re as _re
        from core.workflow.helpers import radar as radar_mod
        long_han_note = "Prose[[note: " + ("汉" * 60) + "]] tail."
        masked, mask_errs = inline_notes.mask_inline_notes_for_radar(
            long_han_note, source_script_re=_re.compile(r"[\u4e00-\u9fff]+")
        )
        self.assertEqual(mask_errs, [])
        self.assertIn("汉" * 60, masked)
        stripped = inline_notes.strip_markup_outside_inline_notes(masked, radar_mod.MARKUP_RE)
        self.assertIn("汉" * 60, stripped)

        # 3. Multiline [[note: ...]] passes EPUB 3 gate on RTL Arabic, and tampered footnote text FAILS the gate
        ml_ar = "الفصل 1\n\nنص عربي[[note: ملاحظة أولى\nملاحظة ثانية]] نهاية.\n"
        ar_chs = [(1, "الفصل 1", ml_ar)]
        epub_bytes = exp_mod._build_epub3_bytes(
            title="RTL Multiline",
            lang="ar",
            book_uuid="urn:uuid:untw-rtl-ml-test",
            chapters=ar_chs,
            rtl=True,
            note_mode="keep",
        )
        exp_mod.verify_epub3_export_gate(epub_bytes, "ar", 1, expected_chapters=ar_chs, expected_rtl=True)

        tampered_buf = io.BytesIO()
        tampered_applied = False
        with zipfile.ZipFile(io.BytesIO(epub_bytes), "r") as zin, zipfile.ZipFile(tampered_buf, "w") as zout:
            for info in zin.infolist():
                raw = zin.read(info.filename)
                if info.filename == "OEBPS/ch0001.xhtml":
                    raw_s = raw.decode("utf-8")
                    self.assertIn("ملاحظة ثانية", raw_s)
                    raw = raw_s.replace("ملاحظة ثانية", "TAMPERED").encode("utf-8")
                    tampered_applied = True
                zout.writestr(info, raw)
        self.assertTrue(tampered_applied)
        with self.assertRaises(c.UNTWError) as gctx:
            exp_mod.verify_epub3_export_gate(
                tampered_buf.getvalue(),
                "ar",
                1,
                expected_chapters=ar_chs,
                expected_rtl=True,
            )
        self.assertEqual(gctx.exception.code, "EPUB3_FOOTNOTE_READBACK_MISMATCH")

        # Stripped EPUB MUST FAIL gate when expected_note_mode='keep', and PASS when expected_note_mode='strip'
        stripped_epub = exp_mod._build_epub3_bytes(
            title="RTL Stripped",
            lang="ar",
            book_uuid="urn:uuid:untw-rtl-strip-test",
            chapters=ar_chs,
            rtl=True,
            note_mode="strip",
        )
        with self.assertRaises(c.UNTWError):
            exp_mod.verify_epub3_export_gate(
                stripped_epub, "ar", 1, expected_chapters=ar_chs, expected_rtl=True, expected_note_mode="keep"
            )
        exp_mod.verify_epub3_export_gate(
            stripped_epub, "ar", 1, expected_chapters=ar_chs, expected_rtl=True, expected_note_mode="strip"
        )


if __name__ == "__main__":
    unittest.main()

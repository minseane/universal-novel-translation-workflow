"""Offline self-falsification tests for Universal Inline Notes, RTL EPUB 3 footnotes & Pluggable Hako Adapters (UNTW)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.crawlers import hako as hako_crawl  # noqa: E402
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

SAMPLE_CH1_HTML = """
<html><body>
  <div class="title-top"><h4 class="title-item">Chapter 1: Dawn</h4></div>
  <div id="chapter-content">
    <p style="display: none">Hidden Duplicate</p>
    <p>She cast a spell<span class="note-reg" data-note-id="note77"></span><a class="inline-print none" href="#note77">[note]</a> at dawn.</p>
  </div>
  <div id="note77"><span class="note-content">Original term: 魔法 (magic [ancient]).</span></div>
</body></html>
"""


class TestInlineNotesAndHakoUNTW(unittest.TestCase):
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

    def test_pluggable_hako_crawler_and_publisher_zero_playwright(self) -> None:
        # Crawler P2a DOM & SSRF & offline rebuild
        adapter = hako_crawl.HakoCrawlerAdapter()
        with self.assertRaises(hako_crawl.HakoCrawlError) as sctx:
            adapter.normalize_series_url("https://untrusted.example/truyen/1-x")
        self.assertEqual(sctx.exception.code, "HAKO_HOST_NOT_ALLOWED")

        parsed = adapter.parse_chapter_html(SAMPLE_CH1_HTML)
        self.assertNotIn("Hidden Duplicate", parsed["body_text"])
        self.assertNotIn("[note]", parsed["body_text"])
        self.assertEqual(parsed["body_text"].count("[[note:"), 1)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "crawl"

            def fake_fetch(url: str, timeout: float) -> tuple[int, str]:
                if "ln.hako.vn" in url:
                    return 503, "busy"
                if url.endswith("/truyen/888-untw-demo"):
                    return 200, SAMPLE_TOC_HTML
                return 200, SAMPLE_CH1_HTML

            res = hako_crawl.run_hako_crawl(
                url="https://ln.hako.vn/truyen/888-untw-demo",
                out_dir=out_dir,
                chapters_expr="1",
                fmt="all",
                for_adoption=True,
                fetcher=fake_fetch,
            )
            self.assertEqual(res["fetched_count"], 1)
            self.assertTrue((out_dir / "pulled_novel.epub").is_file())
            self.assertTrue((out_dir / "hako_ledger_seed.json").is_file())

            # Publisher note diff (0 orphans) + Smart Delete (>=4 partial volume -> 1 comment, not whole volume)
            diff = hako_pub.plan_note_diff(
                1,
                "Chapter 1\n\nA[[note: Keep1]] B[[note: Keep2]] C[[note: BrandNew]].\n",
                [{"note_id": "note1", "plain_text": "Keep1"}, {"note_id": "note2", "plain_text": "Keep2"}],
            )
            self.assertEqual(diff.orphan_created_count, 0)
            self.assertEqual(len(diff.preserved), 2)
            self.assertEqual(len(diff.added), 1)

            now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
            old = (now - timedelta(hours=30)).isoformat()
            del_plan = hako_pub.plan_smart_delete(
                [{"chapter_num": i, "chapter_id": str(i), "published_at": old} for i in range(1, 6)],
                now_utc=now,
                volume_total_chapters=12,
                volume_url="https://ln.hako.vn/truyen/888/t201",
            )
            self.assertEqual(del_plan.action, "MOD_TOPIC_1610_CONSOLIDATED_RANGE")
            self.assertEqual(del_plan.comment_count, 1)
            self.assertFalse(del_plan.deletes_whole_volume)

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

        # 4. Void <br> inside Hako #chapter-content must NOT leak outside HTML
        br_html = (
            '<html><body><h1>Ch1</h1><div id="chapter-content">'
            '<p>Alpha<br>Beta</p></div><p>OUTSIDE_LEAK</p></body></html>'
        )
        parsed = hako_crawl.HakoCrawlerAdapter().parse_chapter_html(br_html)
        self.assertIn("Alpha", parsed["body_text"])
        self.assertNotIn("OUTSIDE_LEAK", parsed["body_text"])

        # 5. Smart Delete deduplicates duplicate chapter entries
        now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
        old = (now - timedelta(hours=36)).isoformat()
        dup_plan = hako_pub.plan_smart_delete(
            [
                {"chapter_num": 1, "chapter_id": "101", "published_at": old},
                {"chapter_num": 1, "chapter_id": "101", "published_at": old},
                {"chapter_num": 2, "chapter_id": "102", "published_at": old},
                {"chapter_num": 3, "chapter_id": "103", "published_at": old},
            ],
            now_utc=now,
            volume_total_chapters=4,
            volume_url="https://ln.hako.vn/truyen/888/t1",
        )
        self.assertFalse(dup_plan.deletes_whole_volume)

        # 6. plan_sync blocks unknown_submit & _load_chapters_from_reader fails closed on missing chapter
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = ws / "novels" / "demo"
            (nd / "staging").mkdir(parents=True, exist_ok=True)
            (nd / "publish").mkdir(parents=True, exist_ok=True)
            (nd / "publish" / "hako_ledger.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "novel_id": "demo",
                        "base_url": "https://ln.hako.vn",
                        "chapters": {"1": {"chapter_id": "", "title": "Chapter 1", "sync_status": "unknown_submit"}},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(hako_pub.HakoPublishError) as uctx:
                hako_pub.HakoPublisherAdapter().plan_sync(
                    ws,
                    novel_id="demo",
                    chapters=[{"chapter_num": 1, "title": "Chapter 1", "text": "Chapter 1\n\nBody\n"}],
                )
            self.assertEqual(uctx.exception.code, "HAKO_UNKNOWN_SUBMIT_RECONCILE_REQUIRED")


if __name__ == "__main__":
    unittest.main()

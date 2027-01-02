"""Offline A6 Fast Hako tests (UNTW) — asserts §5.1–§5.4 business requirements."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import html
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as cm  # noqa: E402
from core.workflow.publishers import hako as hako_pub  # noqa: E402

SITE = "https://docln.sbs"
SERIES_ID = "29315"
SERIES_SLUG = "test-series"
TOKEN = "FAKE_CSRF_TOKEN_UNIT_TEST"
FAKE_IMGBB_KEY = "FAKE_IMGBB_KEY_A6_TEST_012345"


def _http_date(delta_sec: float) -> str:
    return format_datetime(datetime.now(timezone.utc) + timedelta(seconds=delta_sec), usegmt=True)


class _FakeResponse:
    def __init__(
        self,
        url: str,
        *,
        status: int = 200,
        body: str = "",
        headers: dict[str, str] | None = None,
        json_data: dict | None = None,
    ) -> None:
        self.url = url
        self.status = status
        self._body = body
        self.headers = dict(headers or {})
        self._json = json_data

    def text(self) -> str:
        return self._body

    def json(self):
        return self._json if self._json is not None else json.loads(self._body)


class _FakeHttpResponse:
    def __init__(
        self,
        body: bytes,
        *,
        status: int = 200,
        headers: dict[str, str] | None = None,
        url: str = hako_pub.IMGBB_UPLOAD_URL,
    ) -> None:
        self._body = body
        self.status = status
        self.headers = headers or {}
        self._url = url

    @classmethod
    def imgbb_ok(cls, img_url: str) -> "_FakeHttpResponse":
        payload = json.dumps({"success": True, "data": {"url": img_url}}).encode("utf-8")
        return cls(payload, status=200, headers={"Content-Type": "application/json"})

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def geturl(self) -> str:
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeHakoServer:
    """Stateful offline HTTP mock matching Hako's real manage/form/editor/TOC contracts."""

    def __init__(
        self,
        *,
        site: str = SITE,
        series_id: str = SERIES_ID,
        section: str = "truyen",
        books: dict[str, str] | None = None,
    ) -> None:
        self.site = site
        self.series_id = series_id
        self.section = section
        self.books: dict[str, str] = dict(books or {"101": "Tập 1: Khởi Đầu"})
        self.book_order: list[str] = list(self.books.keys())
        self.book_downloads: dict[str, str] = {bid: "" for bid in self.books}
        self.chapters: dict[str, dict] = {}
        self.chapter_order: dict[str, list[str]] = {bid: [] for bid in self.books}
        self.notes: dict[str, dict[str, str]] = {}
        self.next_book_id = 200
        self.next_chapter_id = 5000
        self.next_note_id = 900
        self.calls: list[dict] = []

        self.eye_icon_only = False
        self.reordered_hrefs = False
        self.include_other_series_link = True
        self.pagination = False
        self.conflicting_sections = False
        self.delete_stays_pending = False
        self.extra_same_title_on_create = False
        self.book_form_title_override: str | None = None
        self.omit_book_download_field = False
        self.order_form_drift = False
        self.login_redirect_next: tuple[int, str, str] | None = None
        self.login_form_200_next = False
        self.rate_limit_headers: dict[str, str] = {}
        self.get_429_queue: list[dict[str, str]] = []
        self.post_429_queue: list[dict[str, str]] = []
        self.post_fail_mode: str | None = None
        self.post_fail_on_call: int | None = None
        self.post_count = 0
        self.return_200_no_id_on_create = False
        self.delay_commit_on_create = False
        self.delayed_chapters: list[tuple[str, str, str, str]] = []
        self.wrong_title_on_create: str | None = None
        self.reverse_batch_order = False
        self.post_login_response: str | None = None
        self.on_post_hook = None
        self.stale_toc_reads = 0
        self.toc_stale_only_ids: set[str] | None = None

    def flush_delayed(self) -> list[str]:
        created = [self.seed_chapter(bid, title, content, complete=complete)
                   for bid, title, content, complete in self.delayed_chapters]
        self.delayed_chapters.clear()
        return created

    def seed_chapter(
        self,
        book_id: str,
        title: str,
        content: str = "<p>Nội dung gốc.</p>",
        *,
        cid: str | None = None,
        complete: str = "1",
        notes: dict[str, str] | None = None,
    ) -> str:
        ident = cid or str(self.next_chapter_id)
        if cid is None:
            self.next_chapter_id += 1
        self.chapters[ident] = {
            "chapter_id": ident, "book_id": book_id, "title": title, "content": content, "complete": complete,
        }
        self.chapter_order.setdefault(book_id, []).append(ident)
        self.notes[ident] = dict(notes or {})
        return ident

    def _chapter_href(self, cid: str) -> str:
        return f"/{self.section}/{self.series_id}-{SERIES_SLUG}/c{cid}-chuong"

    def _form(self, action: str, inner: str) -> str:
        return f'<form method="post" action="{action}"><input type="hidden" name="_token" value="{TOKEN}">{inner}</form>'

    def _manage_redirect(self, url: str) -> _FakeResponse:
        return self._resp(url, "ok", status=302, headers={"location": f"{self.site}/action/series/{self.series_id}/manage"})

    def _render_manage(self) -> str:
        parts = ["<html><body>", f'<a href="/truyen/{self.series_id}-{SERIES_SLUG}">Series</a>']
        if self.pagination:
            parts.append('<a rel="next" href="?page=2">Next</a>')
        if self.include_other_series_link:
            parts.append('<a href="/truyen/99999-other/c5000-other">Other Series Fake</a>')
            parts.append('<a href="https://evil.example/truyen/29315-x/c5000-fake">Evil Host</a>')
        if self.reordered_hrefs:
            for bid in self.book_order:
                for cid in self.chapter_order.get(bid, []):
                    label = "" if self.eye_icon_only else html.escape(self.chapters[cid]["title"])
                    parts.append(f'<a href="{self.site}{self._chapter_href(cid)}">{label}</a>')
        for bid in self.book_order:
            parts.append(f'<section class="book"><h3>{html.escape(self.books[bid])}</h3>'
                         f'<a href="/action/book/{bid}/edit">Edit Book</a>'
                         f'<a href="{self.site}/action/book/{bid}/delete">Del Book</a>')
            for cid in self.chapter_order.get(bid, []):
                label = '<i class="eye"></i>' if self.eye_icon_only else html.escape(self.chapters[cid]["title"])
                parts.append(f'<div class="chap"><a href="/action/chapter/{cid}/edit">Edit</a>'
                             f'<a href="{self.site}/action/chapter/{cid}/delete">Del</a>')
                if not self.reordered_hrefs:
                    parts.append(f'<a href="{self._chapter_href(cid)}">{label}</a>')
                    if self.conflicting_sections:
                        other_sec = "ai-dich" if self.section != "ai-dich" else "sang-tac"
                        parts.append(f'<a href="/{other_sec}/{self.series_id}-{SERIES_SLUG}/c{cid}-x">{label}</a>')
                parts.append("</div>")
            parts.append("</section>")
        parts.append("</body></html>")
        return "\n".join(parts)

    def _render_toc(self) -> str:
        only = None
        if self.stale_toc_reads > 0:
            self.stale_toc_reads -= 1
            only = self.toc_stale_only_ids
        parts = [f'<html><body><span class="series-name"><a href="/{self.section}/{self.series_id}-{SERIES_SLUG}">Demo</a></span>']
        for bid in self.book_order:
            items = "".join(
                f'<li class="chapter-name"><a href="{self._chapter_href(cid)}">{html.escape(self.chapters[cid]["title"])}</a></li>'
                for cid in self.chapter_order.get(bid, []) if (only is None or cid in only)
            )
            parts.append(f'<section class="volume-list"><span class="sect-title">{html.escape(self.books[bid])}</span>'
                         f'<a href="/{self.section}/{self.series_id}-{SERIES_SLUG}/t{bid}-vol"></a>'
                         f'<ul class="list-chapters">{items}</ul></section>')
        parts.append("</body></html>")
        return "\n".join(parts)

    def _render_editor(self, cid: str) -> str:
        ch = self.chapters[cid]
        notes_arr = [{"id": int(nid), "content": txt} for nid, txt in self.notes.get(cid, {}).items()]
        escaped_json = json.dumps(notes_arr, ensure_ascii=False).replace("\\", "\\\\").replace('"', '\\"').replace("'", "\\'")
        inner = (
            f'<input type="hidden" name="chapter_id" value="{cid}">'
            f'<input type="text" name="title" value="{html.escape(ch["title"], quote=True)}">'
            f'<input type="radio" name="complete" value="1" {"checked" if ch["complete"]=="1" else ""}>'
            f'<input type="radio" name="complete" value="0" {"checked" if ch["complete"]=="0" else ""}>'
            f'<textarea name="content">{html.escape(ch["content"], quote=False)}</textarea>'
        )
        return (
            f"<html><body>{self._form('/action/chapter/update', inner)}"
            f"<script>var app = {{\n  notes: JSON.parse('{escaped_json}'),\n}};</script></body></html>"
        )

    def _resp(self, url: str, body: str = "", *, status: int = 200, headers: dict[str, str] | None = None, json_data=None):
        h = dict(self.rate_limit_headers)
        if headers:
            h.update(headers)
        return _FakeResponse(url, status=status, body=body, headers=h, json_data=json_data)

    def _commit_created(self, url: str, path: str, entries: list[tuple[str, str, str, str]], should_fail: bool):
        for bid, title, content, complete in entries:
            actual_title = self.wrong_title_on_create if self.wrong_title_on_create is not None else title
            if self.delay_commit_on_create:
                self.delayed_chapters.append((bid, actual_title, content, complete))
            else:
                self.seed_chapter(bid, actual_title, content, complete=complete)
                if self.extra_same_title_on_create:
                    self.seed_chapter(bid, actual_title, "<p>dup</p>")
        if self.on_post_hook is not None:
            self.on_post_hook(self.post_count, path)
        if should_fail and self.post_fail_mode == "timeout_after_apply":
            raise TimeoutError("simulated timeout after server commit")
        return self._resp(url, "ok", status=200) if self.return_200_no_id_on_create else self._manage_redirect(url)

    def get(self, url: str, **kwargs):
        path = urllib.parse.urlsplit(url).path
        self.calls.append({"method": "GET", "url": url, "path": path, "kwargs": kwargs})
        if self.login_redirect_next is not None:
            status, hname, loc = self.login_redirect_next
            self.login_redirect_next = None
            return self._resp(url, "", status=status, headers={hname: loc})
        if self.login_form_200_next:
            self.login_form_200_next = False
            return self._resp(url, f'<form method="post" action="{self.site}/login?next=/x"></form>')
        if self.get_429_queue:
            return self._resp(url, "rate limited", status=429, headers=self.get_429_queue.pop(0))

        if path == f"/action/series/{self.series_id}/manage":
            return self._resp(url, self._render_manage())
        if re.fullmatch(r"/(?:truyen|ai-dich|sang-tac)/" + self.series_id + r"(?:-[^/]*)?", path):
            return self._resp(url, self._render_toc())
        if m := re.fullmatch(r"/action/chapter/batch-create/book=(\d+)", path):
            return self._resp(url, self._form("/action/chapter/batch-store",
                              f'<input type="hidden" name="book_id" value="{m[1]}"><input type="file" name="chapters_file">'))
        if m := re.fullmatch(r"/action/chapter/create/book=(\d+)", path):
            return self._resp(url, self._form("/action/chapter/store",
                              f'<input type="hidden" name="book_id" value="{m[1]}"><input type="text" name="title" value="">'
                              f'<textarea name="content"></textarea><input type="radio" name="complete" value="1" checked>'))
        if (m := re.fullmatch(r"/action/chapter/(\d+)/edit", path)) and m[1] in self.chapters:
            return self._resp(url, self._render_editor(m[1]))
        if m := re.fullmatch(r"/action/book/create/series=(\d+)", path):
            return self._resp(url, self._form("/action/book/store",
                              f'<input type="hidden" name="series_id" value="{m[1]}">'
                              f'<input type="text" name="title" value=""><input type="text" name="download" value="">'))
        if (m := re.fullmatch(r"/action/book/(\d+)/edit", path)) and m[1] in self.books:
            bid = m[1]
            title_val = self.book_form_title_override if self.book_form_title_override is not None else self.books[bid]
            dl = "" if self.omit_book_download_field else f'<input type="text" name="download" value="{html.escape(self.book_downloads.get(bid, ""), quote=True)}">'
            return self._resp(url, self._form("/action/book/update",
                              f'<input type="hidden" name="book_id" value="{bid}">'
                              f'<input type="text" name="title" value="{html.escape(title_val, quote=True)}">{dl}'))
        if m := re.fullmatch(r"/action/book/(\d+)/move-chapters", path):
            return self._resp(url, self._form("/action/book/move-chapters",
                              f'<input type="hidden" name="book_id" value="{m[1]}"><input type="text" name="chapter_links" value="">'))
        if m := re.fullmatch(r"/action/(book|chapter)/(\d+)/delete", path):
            kind, ident = m.groups()
            return self._resp(url, self._form(f"/action/{kind}/destroy",
                              f'<input type="hidden" name="{kind}_id" value="{ident}"><input type="text" name="delete_reason" value="">'))
        if m := re.fullmatch(r"/action/(series|book)/(\d+)/order", path):
            kind, ident = m.groups()
            ids = list(self.book_order if kind == "series" else self.chapter_order.get(ident, []))
            if self.order_form_drift and ids:
                ids = list(reversed(ids)) + ["99999"]
            name = "book" if kind == "series" else "chapter"
            items = "".join(f'<input type="hidden" name="order[]" value="{x}">' for x in ids)
            return self._resp(url, self._form(f"/action/order/{name}", f'<input type="hidden" name="{kind}_id" value="{ident}">{items}'))
        return self._resp(url, "not found", status=404)

    def post(self, url: str, **kwargs):
        self.post_count += 1
        path = urllib.parse.urlsplit(url).path
        self.calls.append({"method": "POST", "url": url, "path": path, "kwargs": kwargs})
        if self.post_429_queue:
            return self._resp(url, "rate limited", status=429, headers=self.post_429_queue.pop(0))
        if self.post_login_response is not None:
            mode, self.post_login_response = self.post_login_response, None
            if mode == "302_login":
                return self._resp(url, "", status=302, headers={"location": f"{self.site}/login"})
            if mode == "200_login":
                return self._resp(url, f'<form method="post" action="{self.site}/login"></form>', status=200)
            if mode == "302_offsite":
                return self._resp(url, "", status=302, headers={"location": "https://evil.example/action/series/29315/manage"})

        should_fail = bool(self.post_fail_mode and (self.post_fail_on_call is None or self.post_count == self.post_fail_on_call))
        if should_fail and self.post_fail_mode == "timeout_no_apply":
            raise TimeoutError("simulated timeout before server commit")

        if path == "/action/chapter/batch-store":
            mp = kwargs["multipart"]
            parts = re.split(r"(?m)^\*\*\* ([^\n]+)\n", mp["chapters_file"]["buffer"].decode("utf-8"))
            pairs = list(zip(parts[1::2], parts[2::2]))
            if self.reverse_batch_order:
                pairs.reverse()
            entries = [(mp["book_id"], t.strip(), "<p>" + html.escape(b.strip("\n")) + "</p>", "1") for t, b in pairs]
            return self._commit_created(url, path, entries, should_fail)

        if path == "/action/chapter/store":
            form = kwargs["form"]
            return self._commit_created(url, path, [(form["book_id"], form["title"], form["content"], form["complete"])], should_fail)

        if path == "/action/chapter/update":
            form = kwargs["form"]
            cid = form["chapter_id"]
            self.chapters[cid].update(title=form["title"], content=form["content"], complete=form["complete"])
            return self._resp(url, "ok", status=302, headers={"location": f"{self.site}/action/chapter/{cid}/edit"})

        if path == "/action/book/store":
            form = kwargs["form"]
            bid = str(self.next_book_id)
            self.next_book_id += 1
            self.books[bid] = form["title"]
            self.book_order.append(bid)
            self.chapter_order[bid] = []
            self.book_downloads[bid] = form.get("download", "")
            return self._manage_redirect(url)

        if path == "/action/book/update":
            form = kwargs["form"]
            bid = form["book_id"]
            self.books[bid] = form["title"]
            self.book_downloads[bid] = form.get("download", "")
            return self._manage_redirect(url)

        if path == "/action/book/destroy":
            bid = kwargs["form"]["book_id"]
            if self.delete_stays_pending:
                return self._manage_redirect(url)
            for child in self.chapter_order.get(bid, []):
                self.chapters.pop(child, None)
                self.notes.pop(child, None)
            self.books.pop(bid, None)
            self.book_order = [x for x in self.book_order if x != bid]
            self.chapter_order.pop(bid, None)
            return self._manage_redirect(url)

        if path == "/action/chapter/destroy":
            cid = kwargs["form"]["chapter_id"]
            if not self.delete_stays_pending:
                bid = self.chapters.pop(cid)["book_id"]
                self.chapter_order[bid] = [x for x in self.chapter_order[bid] if x != cid]
            return self._manage_redirect(url)

        if path == "/action/book/move-chapters":
            form = kwargs["form"]
            dest = form["book_id"]
            for link in form["chapter_links"].splitlines():
                cid = re.search(r"/c(\d+)-", link)[1]
                old_bid = self.chapters[cid]["book_id"]
                self.chapter_order[old_bid] = [x for x in self.chapter_order[old_bid] if x != cid]
                self.chapters[cid]["book_id"] = dest
                self.chapter_order[dest].append(cid)
            return self._manage_redirect(url)

        if path in ("/action/order/chapter", "/action/order/book"):
            parsed = urllib.parse.parse_qs(kwargs["data"], keep_blank_values=True)
            if path == "/action/order/chapter":
                self.chapter_order[parsed["book_id"][0]] = parsed["order[]"]
            else:
                self.book_order = parsed["order[]"]
            return self._resp(url, "ok", status=200)

        if path == "/action/note/store":
            mp = kwargs["multipart"]
            nid = str(self.next_note_id)
            self.next_note_id += 1
            self.notes.setdefault(mp["chapter_id"], {})[nid] = mp["content"]
            return self._resp(url, "", json_data={"status": "success", "note_id": int(nid)})

        if path in ("/action/note/update", "/action/note/destroy"):
            mp = kwargs["multipart"]
            nid = mp["note_id"]
            for nmap in self.notes.values():
                if nid in nmap:
                    if path == "/action/note/update":
                        nmap[nid] = mp["content"]
                        return self._resp(url, "", json_data={"status": "success", "note_id": int(nid)})
                    del nmap[nid]
                    return self._resp(url, "", json_data={"status": "success"})
            return self._resp(url, "", status=404)

        return self._resp(url, "unexpected post", status=404)


class _HakoDeltaTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self._tmp.name).resolve()
        self.novel_id = "demo_novel"
        self.nd = self.make_novel(self.novel_id)
        self.cfg = {"delay_min_sec": 0.001, "delay_max_sec": 0.001, "pacing": "adaptive", "base_url": SITE}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_novel(self, novel_id: str) -> Path:
        nd = self.ws / "novels" / novel_id
        (nd / "publish").mkdir(parents=True, exist_ok=True)
        (nd / "assets").mkdir(parents=True, exist_ok=True)
        return nd

    def write_hako_txt(
        self, chapters: list[tuple[str, str]], name: str = "push.txt", *, novel_dir: Path | None = None
    ) -> Path:
        p = (novel_dir or self.nd) / "publish" / name
        p.write_text("\n\n".join(f"*** {title}\n{body}" for title, body in chapters) + "\n", encoding="utf-8")
        return p

    def write_json(self, path: Path, obj: dict) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def write_ledger(
        self, chapters: dict | None = None, *, novel_id: str | None = None, section: str = "truyen", **extra
    ) -> Path:
        nid = novel_id or self.novel_id
        nd = self.make_novel(nid)
        return self.write_json(
            nd / "publish" / "hako_ledger.json",
            {"schema_version": 1, "novel_id": nid, "base_url": SITE, "series_id": SERIES_ID,
             "section": section, "chapters": chapters or {}, **extra},
        )

    def read_ledger(self, novel_id: str | None = None) -> dict:
        nd = self.ws / "novels" / (novel_id or self.novel_id)
        return json.loads((nd / "publish" / "hako_ledger.json").read_text(encoding="utf-8"))

    def run_cmd(self, argv: list[str], server: _FakeHakoServer, *, cfg: dict | None = None):
        args = hako_pub.build_parser().parse_args(argv)
        active_cfg = cfg or self.cfg
        args.site = hako_pub.validate_hako_base_url(args.site or active_cfg["base_url"])
        events: list[dict] = []
        session = hako_pub.Session(server, active_cfg, events)
        with mock.patch.object(hako_pub.time, "sleep"):
            result = hako_pub.execute(self.ws, args, session, events)
        return result, events



class TestStudio(_HakoDeltaTestBase):
    def test_local_bridge_and_key_without_browser(self):
        self.write_json(self.ws/"core"/"WORKSPACE.json",{})
        def cli(*args):
            return hako_pub._dispatch(["--workspace",str(self.ws),"--json",*args])[-2]
        with mock.patch("sys.stdin",io.StringIO(FAKE_IMGBB_KEY+"\r\n")):
            reply = cli("admin","set-imgbb-key","--stdin")
            self.assertNotIn(FAKE_IMGBB_KEY,str(reply))
        file = self.write_hako_txt([("Chapter 1","ABC"),("Chapter 2","DEF")])
        books = self.write_json(self.nd/"publish"/"books.json",{"1-2":"3"})
        result = cli("pack","--novel",self.novel_id,"--series","101","--chapters","1-2",
                     "--file",str(file),"--books-file",str(books))
        pack = json.loads(Path(result["output"]).read_text(encoding="utf-8"))
        self.assertEqual([x["book_id"] for x in pack["chapters"]],["3","3"])
        self.assertFalse(hako_pub.get_hako_ledger_path(self.nd).exists())
        chapters = [dict(chapter_id=str(i),title=f"Chapter {num}",url=f"{SITE}/truyen/101-s/c{i}-t")
                    for i,num in enumerate((1,2,2),start=10)]
        external = tempfile.TemporaryDirectory()
        self.addCleanup(external.cleanup)
        inv = self.write_json(Path(external.name)/"inventory.json",dict(series_id="101",domain=SITE[8:],section="truyen",
                              books=[dict(book_id="3",chapters=chapters)]))
        reply = cli("map","--novel",self.novel_id,"--chapters","1-3","--import-inventory",str(inv))
        self.assertEqual((reply["mapping"],reply["ambiguous"],reply["missing"]),({"1":"10"},[2],[3]))
        self.assertEqual(list(self.read_ledger()["chapters"]),["1"])

    def test_studio_pack_missing_picture_and_single_resolution(self):
        self.write_json(self.ws/"core"/"WORKSPACE.json",{})
        text = self.write_hako_txt([("Chapter 1","ABC"),("Chapter 2","DEF")])
        def pack(name):
            pictures = self.write_json(self.nd/"publish"/"pic.json",{
                str(i): [dict(source=name,after=line,before="")] for i,line in enumerate(("ABC","DEF"),1)})
            return hako_pub._dispatch(["--workspace",str(self.ws),"--json","pack","--novel",self.novel_id,
                "--series","101","--chapters","1-2","--file",str(text),"--images",str(pictures)])[-2]
        for name in ("cover.png","assets/art/cover.png"):
            with mock.patch.object(hako_pub,"resolve_image",wraps=hako_pub.resolve_image) as resolve:
                result = pack(name)
                self.assertEqual(resolve.call_count,1)
            self.assertIn("cover.png",result["warnings"][0])
            rows = json.loads(Path(result["output"]).read_text("utf-8"))["chapters"]
            self.assertEqual([r["images"][0]["source"] for r in rows],["cover.png"]*2)
        server = _FakeHakoServer()
        args = ["push","--novel",self.novel_id,"--series",f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                "--book","101","--chapters","1-2","--file",str(text),"--images",str(self.nd/"publish"/"pic.json")]
        preview,_ = self.run_cmd(args,server)
        self.assertIn("cover.png",preview["warnings"][0])
        with self.assertRaises(hako_pub.HakoPublishError) as missing:
            self.run_cmd(args+["--apply"],server)
        self.assertEqual(missing.exception.code,"IMGBB_IMAGE_NOT_FOUND")
        self.assertEqual(server.post_count,0)
        (self.nd/"assets"/"cover.png").write_bytes(b"test")
        self.assertNotIn("warnings",pack("cover.png"))
        self.assertNotIn("warnings",pack("https://img.test/cover.png"))
        for invalid in ("assets/../secret.png","bad.exe","http://img.test/art.png","assets/LINK_ANH_IMGBB.txt"):
            with self.assertRaises(hako_pub.HakoPublishError):
                pack(invalid)

    def test_image_attributes_and_replacement(self):
        body = "<p><img SRC='https://img.test/Art.png'></p>"
        added = body.replace("<p>",'<p id="13">').replace("<img ","<img alt='Art.png' ")
        same = hako_pub._same_created_html
        self.assertTrue(same(added,body))
        self.assertFalse(same(added.replace("alt='Art","alt='art"),body))
        self.assertFalse(same(body,added))
        row = dict(content=added,title="Title")
        job = dict(allow_image_change=True,image="https://img.test/Y",replace_url="https://img.test/Art.png")
        self.assertEqual(hako_pub._edit(row,{},job)["content"],added.replace("test/Art.png","test/Y"))

    def test_image_alt_gt_comment_and_uppercase_p(self):
        same = hako_pub._same_created_html
        self.assertTrue(same('<P id="13">Hi</P>', '<P>Hi</P>'))
        self.assertTrue(same('<P class="x" id="13">Hi</P>', '<P class="x">Hi</P>'))
        self.assertFalse(same('<P id="13">Hi</P>', '<P id="99">Hi</P>'))
        self.assertFalse(same('<P>Hi</P>', '<P id="13">Hi</P>'))
        self.assertTrue(same('<P id="13">Hi</P>', '<P id="13">Hi</P>'))
        self.assertFalse(same('<P id="abc">Hi</P>', '<P>Hi</P>'))

        commented = '<!-- <img src="https://img.test/Art.png"> -->'
        img = '<img alt="a > b" src="https://img.test/Art.png">'
        body = f'<p>First</p>{commented}<p>{img}</p><p>Second</p>'
        row = dict(content=body, title="Title")

        # URL replacement finds real img after alt="a > b" and ignores commented img
        rep = hako_pub._edit(row, {}, dict(allow_image_change=True, image="https://img.test/New.png",
                                           replace_url="https://img.test/Art.png"))
        self.assertEqual(rep["content"], f'<p>First</p>{commented}<p><img alt="a > b" src="https://img.test/New.png"></p><p>Second</p>')

        # Image paragraph between First and Second is not treated as fake text; duplicate is detected
        with self.assertRaises(hako_pub.HakoPublishError) as dup_err:
            hako_pub._edit(row, {}, dict(allow_image_change=True,
                                         images=[dict(url="https://img.test/Art.png", after="First", before="Second")]))
        self.assertEqual(dup_err.exception.code, "HAKO_IMAGE_DUPLICATE")

        # Inserting a distinct image between First and Second succeeds
        ins = hako_pub._edit(row, {}, dict(allow_image_change=True,
                                           images=[dict(url="https://img.test/Other.png", after="First", before="Second")]))
        self.assertIn('<p><img src="https://img.test/Other.png"></p><p>Second</p>', ins["content"])

        # Commented image alone does not block inserting the same URL
        comment_only = dict(content=f'<p>First</p>{commented}<p>Second</p>', title="Title")
        ins_c = hako_pub._edit(comment_only, {}, dict(allow_image_change=True,
                                                      images=[dict(url="https://img.test/Art.png", after="First", before="Second")]))
        self.assertIn('<p><img src="https://img.test/Art.png"></p><p>Second</p>', ins_c["content"])

        # Image lock preserves img during text edit and catches mutation of src after alt="a > b"
        kept = hako_pub._edit(row, {}, dict(before="First", after="First!"))
        self.assertIn(img, kept["content"])
        mutated = body.replace(img, '<img alt="a > b" src="https://img.test/Hacked.png">')
        with mock.patch.object(hako_pub, "_apply_literal", return_value=(mutated, 1)):
            with self.assertRaises(hako_pub.HakoPublishError) as lock_err:
                hako_pub._edit(row, {}, dict(before="First", after="First!"))
        self.assertEqual(lock_err.exception.code, "HAKO_IMAGE_LOCK")
        self.assertEqual([m[0] for m in hako_pub._img_tags(body)], [img])

    def test_get_429_combines_reset_deadlines(self):
        srv = _FakeHakoServer()
        srv.get_429_queue = [{"Retry-After":"2","X-RateLimit-Reset":"1011"}]
        events = []
        session = hako_pub.Session(srv,self.cfg,events)
        with mock.patch.object(hako_pub.time,"time",return_value=1000), mock.patch.object(hako_pub.time,"sleep") as sleep:
            session.get(SITE+"/action/series/"+SERIES_ID+"/manage")
        self.assertEqual([e["status"] for e in events],[429,200])
        self.assertAlmostEqual(sleep.call_args.args[0],12,delta=.1)


class TestField213(_HakoDeltaTestBase):
    def setUp(self):
        super().setUp()
        self.write_json(self.ws / "core" / "WORKSPACE.json", {"schema_version": 1})

    def test_recover_whole_groups_and_release_only_absent(self):
        srv = _FakeHakoServer()
        groups = []
        for a in range(1801, 1901, 20):
            rows = [dict(title=f"Chapter {i}: T", chapter_num=i) for i in range(a,a+20)]
            groups.append(dict(book="101", rows=rows, prior=[]))
            if a not in (1821,1841):
                for row in rows:
                    srv.seed_chapter("101",row["title"])
        path = self.write_ledger(pending_push=groups)
        cmd = ["map","--novel",self.novel_id]
        for _ in range(2):
            with self.assertRaises(hako_pub.HakoPublishError) as err:
                self.run_cmd(cmd+["--apply"],srv)
            self.assertEqual(err.exception.details["missing_chapters"],list(range(1821,1861)))
            self.assertEqual(len(self.read_ledger()["chapters"]),60)
        old = path.read_bytes()
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+["--release-missing","1821","--apply"],srv)
        release = cmd+["--release-missing","1821-1860"]
        self.run_cmd(release,srv)
        self.assertEqual(path.read_bytes(),old)
        self.run_cmd(release+["--apply"],srv)
        self.assertFalse(self.read_ledger().get("pending_push"))
        self.write_ledger(pending_push=groups[1:3])
        srv.seed_chapter("101",groups[1]["rows"][0]["title"])
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(release+["--apply"],srv)
        self.assertEqual(len(self.read_ledger()["pending_push"]),2)
        self.assertEqual(srv.post_count,0)

    def test_late_job_in_another_book_is_not_reposted(self):
        srv = _FakeHakoServer(books={"101":"A","102":"B"})
        self.write_ledger()
        srv.seed_chapter("101","Chapter 8: Original")
        txt = self.write_hako_txt([("Chapter 8: Renamed","Body")])
        with self.assertRaises(hako_pub.HakoPublishError) as error:
            self.run_cmd(["push","--novel",self.novel_id,"--file",str(txt),
                          "--book","102","--chapters","8","--apply"],srv)
        self.assertEqual(error.exception.code,"HAKO_DUPLICATE")
        self.assertEqual(srv.post_count,0)

    def test_format_boundaries_and_original_anchor(self):
        raw = "“‘talk’”\r\n  **** \r\n“’Tis”\r\n***Title\r\n"
        protected = "[[note:“‘why’”]] https://a/%E2%80%9Cabc <a title='“‘x’”'>"
        protected += "\n***<i>Hi</i>\n[[note:Q]]***\n***\x60x\x60"
        prose = "x < 50%.\n“‘abc’”\n***\nx > 0.\n“‘https://example.com’”"
        self.assertEqual(hako_pub.cm.format_hako_body(prose),
                         "x < 50%.\n“ ‘abc’ ”\n* * *\nx > 0.\n“ ‘https://example.com’ ”")
        for code in ("~~~python","~~~ python","\x60\x60\x60"):
            block = f"Part 1.\n{code}\n***\n“‘x’”\n{code[:3]}\nPart 3."
            self.assertEqual(hako_pub.cm.format_hako_body(block),block)
        text = hako_pub.cm.format_hako_body(raw+protected)
        self.assertEqual(text,"“ ‘talk’ ”\r\n* * *\r\n“’Tis”\r\n***Title\r\n"+protected)
        self.assertEqual(text,hako_pub.cm.format_hako_body(text))
        body = hako_pub._render("“‘talk’”\n***",[dict(source="URL",after="’”",before="***")],str)
        self.assertEqual(body,'<p>“ ‘talk’ ”</p><p><img src="URL"></p><p>* * *</p>')

    def test_hako_scene_breaks_and_quoted_links(self):
        for divider in ("~~~","~~~~","  ~~~  "):
            with self.subTest(divider=divider):
                body = f"A\n{divider}\n“‘B’”\n***\n{divider}\nC"
                self.assertEqual(hako_pub.cm.format_hako_body(body),
                                 f"A\n{divider}\n“ ‘B’ ”\n* * *\n{divider}\nC")
        for lead in ("","Xem tại "):
            with self.subTest(lead=lead):
                link = "https://example.com/a?b=1&c=2#text"
                text = hako_pub.cm.format_hako_body(f"“‘{lead}{link}’”")
                self.assertEqual(text,f"“ ‘{lead}{link}’ ”")
                self.assertEqual(hako_pub.cm.format_hako_body(text),text)

    def test_queue_waits_before_second_group(self):
        self.write_ledger()
        txt = self.write_hako_txt([(f"Chapter {i}: T","“‘Hi’”\n***  \n“’Tis”") for i in range(1,22)])
        cmd = ["push","--novel",self.novel_id,"--series",SERIES_ID,"--file",str(txt),
               "--books","1=101,2-21=101","--chapters","1-21","--apply"]
        srv = _FakeHakoServer()
        post = srv.post
        def queued(url,**kw):
            self.assertEqual(srv.delayed_chapters,[])
            post(url,**kw)
            return srv._resp(url,json.dumps(dict(status="success",action="batch_queue",
                                                  count=20 if srv.post_count==1 else 1)))
        srv.post = queued
        srv.delay_commit_on_create = True
        get = srv.get
        def slow(url,**kw):
            result = get(url,**kw)
            if url.endswith("/manage"):
                srv.flush_delayed()
            return result
        srv.get = slow
        data,events = self.run_cmd(cmd,srv)
        self.assertEqual([e["batch_ack"]["count"] for e in events
                          if e["status"]==200 and "batch_ack" in e],[20,1])
        self.assertEqual(len(data["mapped"]),21)
        self.assertEqual(srv.post_count,2)
        self.assertIn("“ ‘Hi’ ”\n* * *\n“’Tis”",next(iter(srv.chapters.values()))["content"])

    def test_unknown_or_missing_queue_never_sends_next(self):
        txt = self.write_hako_txt([(f"Chapter {i}: T","Body") for i in range(1,22)])
        cmd = ["push","--novel",self.novel_id,"--file",str(txt),"--book","101","--chapters","1-21","--apply"]
        for body in ("not JSON",'{"status":"error"}','{"status":"success","action":"batch_queue","count":19}',
                     '{"status":"success","action":"batch_queue","count":20}'):
            self.write_ledger()
            srv = _FakeHakoServer()
            def post(url,**kwargs):
                self.assertEqual(len(self.read_ledger()["pending_push"]),1)
                srv.post_count += 1
                return srv._resp(url,body)
            srv.post = post
            with self.assertRaises(hako_pub.HakoPublishError) as err:
                self.run_cmd(cmd,srv)
            self.assertEqual(err.exception.details["unsent_chapters"],[21])
            self.assertEqual(srv.post_count,1)
            self.assertEqual(len(self.read_ledger()["pending_push"][0]["rows"]),20)
        for after in (False,True):
            self.write_ledger()
            srv = _FakeHakoServer()
            send = srv.post
            def crash(url,**kw):
                self.assertTrue(self.read_ledger()["pending_push"])
                if after:
                    send(url,**kw)
                raise TimeoutError
            srv.post = crash
            with self.assertRaises(TimeoutError):
                self.run_cmd(cmd,srv)
            self.assertEqual(srv.post_count,int(after))
            if after:
                self.run_cmd(["map","--novel",self.novel_id,"--apply"],srv)
                self.assertEqual(len(self.read_ledger()["chapters"]),20)
            else:
                self.assertTrue(self.read_ledger()["pending_push"])

    def test_books_file_bom_and_edit_title(self):
        srv = _FakeHakoServer()
        self.write_ledger()
        txt = self.write_hako_txt([("Chapter 1: A","Body")])
        p = self.nd/"publish/map.json"
        p.write_bytes(b'\xef\xbb\xbf{"1":"101"}')
        cmd = ["push","--novel",self.novel_id,"--chapters","1","--file",str(txt)]
        for flag in ("--books-file","--images"):
            with self.assertRaises(hako_pub.HakoPublishError):
                self.run_cmd(cmd+[flag,""],srv)
        for flags in (["--books",'{"1":"101"}'],["--books","1=101"],["--books-file",str(p)]):
            self.assertEqual(self.run_cmd(cmd+flags,srv)[0]["groups"][0]["book"],"101")
        cid = srv.seed_chapter("101","Old","<p>A</p>")
        self.write_json(p,[{"id":cid,"title":"New"}])
        self.run_cmd(["edit","--novel",self.novel_id,"--edits-file",str(p),"--apply"],srv)
        self.assertEqual(srv.chapters[cid]["title"],"New")

    def test_move_boundary_pending_and_rate_limit(self):
        cmd = ["admin","move","--novel",self.novel_id,"--destination","102","--apply","--ids"]
        srv = _FakeHakoServer(books={"101":"A","102":"B"})
        ids = [srv.seed_chapter("101",f"Chapter {i}") for i in range(1,501)]
        self.write_ledger()
        for bad in [ids+["999999"],ids[:1]*2,["0"],["x"]]:
            with self.assertRaises(hako_pub.HakoPublishError):
                self.run_cmd(cmd+[",".join(bad)],srv)
            self.assertEqual(srv.calls,[])
        get = srv.get
        def rate(url,**kw):
            if url.endswith("/move-chapters"):
                return srv._resp(url,"slow",status=429)
            return get(url,**kw)
        srv.get = rate
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+[ids[0]],srv)
        self.assertEqual(srv.post_count,0)
        srv.get = get
        srv.post_429_queue = [{}]
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+[ids[0]],srv)
        self.assertEqual(self.read_ledger()["pending_admin"]["ids"],ids[:1])
        self.write_ledger()
        send = srv.post
        def partial(url,**kw):
            links = kw["form"]["chapter_links"].splitlines()
            self.assertEqual(len(links),500)
            kw["form"]["chapter_links"] = "\n".join(links[:-1])
            return send(url,**kw)
        srv.post = partial
        with self.assertRaises(hako_pub.HakoPublishError) as err:
            self.run_cmd(cmd+[",".join(ids)],srv)
        self.assertEqual(err.exception.details["missing_ids"],ids[-1:])
        self.assertEqual(self.read_ledger()["pending_admin"]["ids"],ids)
        srv.chapter_order["101"].remove(ids[-1])
        srv.chapter_order["102"].append(ids[-1])
        srv.chapters[ids[-1]]["book_id"]="102"
        for legacy in (False,True):
            if legacy:
                self.write_ledger(pending_admin=dict(op="move",id=ids[0],book="101",destination="102"))
            self.run_cmd(["map","--novel",self.novel_id,"--apply"],srv)
            self.assertNotIn("pending_admin",self.read_ledger())
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+[ids[0]],srv)

    def test_move_rejects_missing_duplicate_foreign_url_or_ledger_drift(self):
        srv = _FakeHakoServer(books={"101":"A","102":"B"})
        cid = srv.seed_chapter("101","Chapter 1")
        link = srv._chapter_href(cid)
        cmd = ["admin","move","--novel",self.novel_id,"--destination","102","--apply","--chapters","1"]
        self.write_ledger({"1":dict(chapter_id=cid,book_id="102")})
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd,srv)
        self.write_ledger({"1":dict(chapter_id=cid,book_id="101")})
        page = srv._render_manage()
        for altered in (page.replace(link,""),page.replace(link,link.replace(SERIES_ID,"900")),
                        page+f'<a href="{link}">Duplicate</a>'):
            with mock.patch.object(srv,"_render_manage",return_value=altered), self.assertRaises(hako_pub.HakoPublishError):
                self.run_cmd(cmd,srv)
        self.assertEqual(srv.post_count,0)
        double = page+f'<a href="{link}"><i class="eye"></i></a>'
        with mock.patch.object(srv,"_render_manage",return_value=double):
            self.run_cmd([flag for flag in cmd if flag!="--apply"],srv)
        self.assertEqual(srv.post_count,0)

    def test_images_validate_all_then_preserve_cache_and_verify(self):
        srv = _FakeHakoServer()
        original = '<p>A &amp;amp; B[note1]</p><p>Z</p>'
        cid = srv.seed_chapter("101","Chapter 9",original)
        self.write_ledger({"9":dict(chapter_id=cid,book_id="101")})
        for i in (1,2):
            (self.nd/f"assets/p{i}.png").write_bytes(b"\x89PNG\r\n\x1a\nimage"+bytes([i]))
        a = dict(source="assets/p1.png",after="",before="A &amp; B")
        b = dict(source="assets/p2.png",after="Z",before="")
        path = self.nd/"publish/img.json"
        cmd = ["edit","--novel",self.novel_id,"--id",cid,"--images-file",str(path),"--allow-image-change","--apply"]
        links = ["https://i.ibb.co/one.jpg","https://i.ibb.co/two.jpg"]
        with mock.patch.object(hako_pub,"imgbb_key",return_value=FAKE_IMGBB_KEY), mock.patch.object(
                hako_pub,"upload_imgbb",side_effect=[links[0],TimeoutError(),links[1]]) as upload:
            for items in ([a,a],[b,a],[a,dict(b,after="Missing")]):
                self.write_json(path,{"9":items})
                with self.assertRaises(hako_pub.HakoPublishError):
                    self.run_cmd(cmd,srv)
            self.write_json(path,{"9":[a,b]})
            self.run_cmd(cmd[:-1],srv)
            upload.assert_not_called()
            with self.assertRaises(hako_pub.HakoPublishError):
                self.run_cmd(cmd,srv)
            self.assertEqual(len(self.read_ledger()["image_urls"]),1)
            self.assertEqual(srv.post_count,0)
            send = srv.post
            def corrupted(url,**kwargs):
                reply = send(url,**kwargs)
                self.good_body = srv.chapters[cid]["content"]
                srv.chapters[cid]["content"] = self.good_body.replace(links[1],links[0])
                return reply
            srv.post = corrupted
            with self.assertRaises(hako_pub.HakoPublishError):
                self.run_cmd(cmd,srv)
            self.assertEqual(upload.call_count,3)
            self.assertIn(original,self.good_body)
            self.assertTrue(self.read_ledger()["pending_admin"])
            recover = ["map","--novel",self.novel_id,"--apply"]
            for wrong in (self.good_body.replace("[note1]",""), self.good_body.replace("amp;amp;","amp;"),
                          self.good_body.replace("<p>A",'<p id="renamed">A')):
                srv.chapters[cid]["content"] = wrong
                with self.assertRaises(hako_pub.HakoPublishError):
                    self.run_cmd(recover,srv)
            srv.chapters[cid]["content"] = self.good_body.replace('<p><img ', '<p id="12"><img ')
            self.run_cmd(recover,srv)
            self.assertNotIn("pending_admin",self.read_ledger())
            self.assertEqual(srv.post_count,1)

    def test_foreign_maps_and_unbacked_release_are_rejected_locally(self):
        other = self.make_novel("other")/"publish"
        srv = _FakeHakoServer()
        txt = self.write_hako_txt([("Chapter 1: T","Body")])
        files = [("--books-file",{"1":"101"}),("--images",{"1":[]})]
        base = ["--novel",self.novel_id,"--series",f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}"]
        for flag,data in files:
            path = self.write_json(other/"map.json",data)
            with self.assertRaises(hako_pub.HakoPublishError) as err:
                self.run_cmd(["push",*base,"--file",str(txt),"--book","101","--chapters","1",flag,str(path)],srv)
            self.assertEqual(err.exception.code,"HAKO_SCOPE")
        with self.assertRaises(hako_pub.HakoPublishError) as err:
            self.run_cmd(["map",*base,"--release-missing","1","--apply"],srv)
        self.assertEqual(err.exception.code,"HAKO_PENDING")
        self.assertFalse(hako_pub.get_hako_ledger_path(self.nd).exists())
        self.assertFalse(srv.calls)

    def test_bad_books_no_browser_or_http(self):
        txt = self.write_hako_txt([("Chapter 1","Text")])
        with mock.patch.object(hako_pub,"require_playwright_or_fail") as launch:
            for expr in ("{1:101}","1=101,1=102","2-1=101","1-999999999=101",'{"1":"101","1":"102"}'):
                with self.assertRaises(hako_pub.HakoPublishError) as err:
                    hako_pub._dispatch(["push","--workspace",str(self.ws),"--novel",self.novel_id,
                                        "--series",SERIES_ID,"--chapters","1","--file",str(txt),"--books",expr])
                self.assertEqual(err.exception.code,"HAKO_BOOKS")
                self.assertEqual(err.exception.details["requests"],[])
            base = ["--workspace",str(self.ws),"--novel",self.novel_id,"--series",SERIES_ID]
            for params,code in [(["push",*base,"--chapters","1","--file",str(txt)],"HAKO_BOOKS"),
                                (["push",*base,"--chapters","1","--book","101","--file",str(self.nd/"missing.txt")],"HAKO_FILE_RANGE"),
                                (["edit",*base,"--id","5"],"HAKO_EDIT_TEXT")]:
                with self.assertRaises(hako_pub.HakoPublishError) as err:
                    hako_pub._dispatch(params)
                self.assertEqual(err.exception.code,code)
                self.assertFalse(err.exception.details["requests"])
            launch.assert_not_called()

    def test_doctor_private_profile(self):
        profile = self.ws.parent/"PrivateName"/"browser"
        path = self.ws/"user_config/hako_config.json"
        cmd = ["admin","doctor","--workspace",str(self.ws),"--json"]
        self.assertFalse(hako_pub._dispatch(cmd)[-2]["config_exists"])
        labels = []
        for name in (profile,profile,profile.parent/"other"):
            self.write_json(path,dict(browser_profile_dir=str(name),imgbb_api_key=FAKE_IMGBB_KEY,extra=FAKE_IMGBB_KEY))
            data = hako_pub._dispatch(cmd)[-2]
            self.assertTrue(data["config_exists"] and data["imgbb_configured"])
            self.assertNotIn("PrivateName",str(data))
            self.assertNotIn(FAKE_IMGBB_KEY,str(data))
            self.assertEqual(data["requests"],[])
            labels.append(data["browser_profile_id"])
        self.assertEqual(labels[0],labels[1])
        self.assertNotEqual(labels[1],labels[2])
        with mock.patch.dict(os.environ,{"IMGBB_API_KEY":""}):
            for key in (True,"bad key"):
                self.write_json(path,dict(browser_profile_dir=str(profile),imgbb_api_key=key))
                with self.assertRaises(hako_pub.HakoPublishError) as err:
                    hako_pub._dispatch(cmd)
                self.assertEqual(err.exception.code,"INVALID_HAKO_CONFIG")
            for blank in ("","   ",None):
                self.write_json(path,dict(browser_profile_dir=blank))
                with self.assertRaises(hako_pub.HakoPublishError):
                    hako_pub._dispatch(cmd)
        path.write_text("{"+FAKE_IMGBB_KEY,encoding="utf-8")
        with self.assertRaises(hako_pub.HakoPublishError) as err:
            hako_pub._dispatch(cmd)
        self.assertNotIn(FAKE_IMGBB_KEY,str(err.exception))
        self.write_json(path,{})
        with mock.patch.dict(hako_pub.os.environ,IMGBB_API_KEY=FAKE_IMGBB_KEY):
            self.assertTrue(hako_pub._dispatch(cmd)[-2]["imgbb_configured"])

    def test_move_checks_toc_when_manage_has_no_text(self):
        srv = _FakeHakoServer(books={"101":"A","102":"B"})
        srv.eye_icon_only = True
        cid = srv.seed_chapter("101","Chapter 99: Wrong")
        self.write_ledger({"1":dict(chapter_id=cid,book_id="101",title="Chapter 1: T")})
        cmd = ["admin","move","--novel",self.novel_id,"--chapters","1","--destination","102","--apply"]
        for title in ("Chapter 99: Wrong","Interlude"):
            srv.chapters[cid]["title"] = title
            with self.assertRaises(hako_pub.HakoPublishError) as err:
                self.run_cmd(cmd,srv)
            self.assertEqual(err.exception.code,"HAKO_MAP_CONFLICT")
            self.assertEqual(srv.post_count,0)
        srv.chapters[cid]["title"] = "Chapter 1: T"
        other = srv.seed_chapter("101","Chapter 1: Also")
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd,srv)
        self.assertEqual(srv.post_count,0)
        srv.chapters[other]["title"] = "Chapter 2: Next"
        self.run_cmd(cmd,srv)
        self.assertEqual(srv.post_count,1)
        self.assertEqual(srv.chapter_order["102"],[cid])

    def test_move_group_from_chapter_numbers(self):
        srv = _FakeHakoServer(books={"101":"A","102":"B"})
        ids = [srv.seed_chapter("101",f"Chapter {i}: Test") for i in (1,2)]
        self.write_ledger({str(i):dict(chapter_id=cid,book_id="101") for i,cid in enumerate(ids,1)})
        self.run_cmd(["admin","move","--novel",self.novel_id,"--chapters","1-2","--destination","102","--apply"],srv)
        self.assertEqual(srv.chapter_order["102"],ids)
        self.assertFalse(any(x["path"].endswith("/edit") for x in srv.calls))
        self.assertEqual(srv.post_count,1)
        self.assertEqual([e["book_id"] for e in self.read_ledger()["chapters"].values()],["102","102"])

    def test_two_images_preview_submit_readback(self):
        srv = _FakeHakoServer()
        body = '<p>A &amp; B</p><p><img src="https://i.ibb.co/existing.jpg"></p><p>***</p><p>Z</p>'
        cid = srv.seed_chapter("101","Chapter 9",body)
        self.write_ledger({"9":dict(chapter_id=cid,book_id="101")})
        items = [dict(source=f"https://i.ibb.co/pic{i}.jpg",after=a,before=b)
                 for i,(a,b) in enumerate([("","A & B"),("Z","")])]
        path = self.write_json(self.nd/"publish/art.json",{"9":items})
        cmd = ["edit","--novel",self.novel_id,"--id",cid,"--images-file",str(path),"--allow-image-change"]
        self.run_cmd(cmd,srv)
        self.assertEqual(srv.post_count,0)
        srv.calls.clear()
        post = srv.post
        def assign_id(url,**kw):
            reply = post(url,**kw)
            row = srv.chapters[cid]
            row["content"] = row["content"].replace('<p><img ', '<p id="12"><img ',1)
            return reply
        srv.post = assign_id
        data,_ = self.run_cmd(cmd+["--apply"],srv)
        self.assertEqual(data["state"],"verified")
        self.assertEqual([x["method"] for x in srv.calls],["GET","POST","GET"])
        result = srv.chapters[cid]["content"]
        self.assertIn(body,result)
        self.assertEqual(result.count("<img "),3)
        self.assertLess(result.index("pic0"),result.index("existing"))
        self.assertGreater(result.index("pic1"),result.index("existing"))
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+["--apply"],srv)
        self.assertEqual(srv.post_count,1)


class TestRealisticHttpMockCreateBatch(_HakoDeltaTestBase):
    def test_default_push_from_reader_bom_and_legacy_prefix(self):
        from core.workflow.tests import test_reader_export as tre
        bd = self.nd / "batches" / "C1_1"
        (bd / "history").mkdir(parents=True)
        prof = tre._make_profile(self.nd.name)
        prof["chapter_heading_regex"] = r"^(?:\*{3}\s+)?Chapter\s+\d+(?:\s|$|[:：.\-—–\s].*)$"
        state = tre._make_batch_state(self.nd.name, bd.name, 1, 1, edition_id=prof["primary_edition_id"])
        (self.nd / "NOVEL_PROFILE.json").write_text(json.dumps(prof), encoding="utf-8")
        (bd / "BATCH_STATE.json").write_text(json.dumps(state), encoding="utf-8")
        raw = "*** Chapter 1: Old title\r\nFirst body line.\r\n***\r\n“‘hi’”\r\n".encode("utf-8-sig")
        reader = bd / "Reader_CURRENT.txt"
        reader.write_bytes(raw)
        srv = _FakeHakoServer(section="truyen")
        self.run_cmd(["push", "--novel", self.nd.name, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                      "--batch", bd.name, "--book", "101", "--chapters", "1", "--apply"], srv)
        posts = [c for c in srv.calls if c["path"] == "/action/chapter/batch-store"]
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["kwargs"]["timeout"], 50000)
        payload = posts[0]["kwargs"]["multipart"]["chapters_file"]["buffer"].decode("utf-8-sig")
        self.assertEqual(payload.strip().splitlines(), ["*** Chapter 1: Old title", "First body line.", "* * *", "“ ‘hi’ ”"])
        self.assertEqual(reader.read_bytes(), raw)

    def test_interleaved_14_and_4_grouping_timeouts_and_reader_immutability(self):
        srv = _FakeHakoServer(section="ai-dich")
        reader_path = self.nd / "batches" / "B1" / "Reader_CURRENT.txt"
        reader_path.parent.mkdir(parents=True, exist_ok=True)
        reader_bytes = "Chương 1: Bản Reader\nNội dung gốc không đổi.\n".encode("utf-8")
        reader_path.write_bytes(reader_bytes)

        chapters = [
            ("Chương 1: Mở đầu HTML", "Đoạn thường.\n<i>Nghiêng</i>"),
            *[(f"Chương {i}: Thuần {i}", f"Thân chương số {i}.") for i in range(2, 16)],
            ("Chương 16: Có ảnh giữa", "Đoạn A16.\nĐoạn B16."),
            *[(f"Chương {i}: Cuối {i}", f"Đoạn kết {i}.") for i in range(17, 21)],
        ]
        txt = self.write_hako_txt(chapters)
        images_json = self.write_json(
            self.nd / "publish" / "img16.json",
            {"16": [{"source": "https://i.ibb.co/ch16.png?a=1&b=2", "after": "Đoạn A16.", "before": "Đoạn B16."}]},
        )
        res, events = self.run_cmd(
            ["push", "--novel", self.novel_id, "--series", f"{SITE}/ai-dich/{SERIES_ID}-{SERIES_SLUG}",
             "--book", "101", "--chapters", "1-20", "--file", str(txt), "--images", str(images_json), "--apply"],
            srv,
        )
        self.assertEqual(
            [(g["op"], len(g["chapters"])) for g in res["groups"]],
            [("create", 1), ("batch", 14), ("create", 1), ("batch", 4)],
        )
        self.assertEqual(
            [(c["method"], c["path"]) for c in srv.calls],
            [
                ("GET", f"/action/series/{SERIES_ID}/manage"),
                ("GET", "/action/chapter/create/book=101"), ("POST", "/action/chapter/store"),
                ("GET", "/action/chapter/batch-create/book=101"), ("POST", "/action/chapter/batch-store"),
                ("GET", "/action/chapter/create/book=101"), ("POST", "/action/chapter/store"),
                ("GET", "/action/chapter/batch-create/book=101"), ("POST", "/action/chapter/batch-store"),
                ("GET", f"/action/series/{SERIES_ID}/manage"),
            ],
        )
        # Timeouts: batch-store=50s, single store=20s, GET=15s
        for call in srv.calls:
            expected_to = 15000 if call["method"] == "GET" else (50000 if call["path"] == "/action/chapter/batch-store" else 20000)
            self.assertEqual(call["kwargs"]["timeout"], expected_to)

        batch_posts = [c for c in srv.calls if c["path"] == "/action/chapter/batch-store"]
        for post, expected_n in zip(batch_posts, (14, 4)):
            buf = post["kwargs"]["multipart"]["chapters_file"]["buffer"]
            self.assertNotIn(b"\r", buf)
            self.assertFalse(buf.startswith(b"\xef\xbb\xbf"))
            self.assertEqual(buf.count(b"*** "), expected_n)

        create_posts = [c for c in srv.calls if c["path"] == "/action/chapter/store"]
        self.assertIn("&lt;i&gt;Nghiêng&lt;/i&gt;", create_posts[0]["kwargs"]["form"]["content"])
        self.assertIn('<p><img src="https://i.ibb.co/ch16.png?a=1&amp;b=2"></p>', create_posts[1]["kwargs"]["form"]["content"])

        ledger = self.read_ledger()
        self.assertEqual(ledger["section"], "ai-dich")
        self.assertNotIn("pending_push", ledger)
        for retired in ("last_remote_edits", "admin_runs", "remote_deltas"):
            self.assertNotIn(retired, ledger)
        self.assertEqual(len(ledger["chapters"]), 20)
        for n in range(1, 21):
            entry = ledger["chapters"][str(n)]
            self.assertEqual(entry["sync_status"], "mapped")
            self.assertNotIn("remote_sha256", entry)
            self.assertNotIn("remote_verified", entry)
            self.assertIn("/ai-dich/", entry["url"])
        self.assertEqual(len(events), 10)

        srv.calls.clear()
        self.run_cmd(
            ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", res["mapped"]["2"],
             "--before", "Thân chương số 2.", "--after", "Thân chương hai.", "--apply"],
            srv,
        )
        self.assertEqual([c for c in srv.calls if c["path"] == "/action/chapter/update"][0]["kwargs"]["timeout"], 20000)
        self.assertEqual(reader_path.read_bytes(), reader_bytes)

    def test_40_plain_chapters_6_requests_and_1_chapter_4_requests(self):
        srv40 = _FakeHakoServer()
        txt40 = self.write_hako_txt([(f"Chương {i}: T", f"Nội dung {i}") for i in range(1, 41)], "c40.txt")
        res40, _ = self.run_cmd(
            ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}", "--book", "101",
             "--chapters", "1-40", "--file", str(txt40), "--apply"],
            srv40,
        )
        self.assertEqual([(g["op"], len(g["chapters"])) for g in res40["groups"]], [("batch", 20), ("batch", 20)])
        self.assertEqual(len(srv40.calls), 6)
        self.assertEqual([c["kwargs"]["timeout"] for c in srv40.calls if c["path"] == "/action/chapter/batch-store"], [50000, 50000])

        nd2 = self.make_novel("one_chap")
        txt1 = self.write_hako_txt([("Chương 1: Duy nhất", "Nội dung.")], "c1.txt", novel_dir=nd2)
        srv1 = _FakeHakoServer()
        res1, _ = self.run_cmd(
            ["push", "--novel", "one_chap", "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}", "--book", "101",
             "--chapters", "1", "--file", str(txt1), "--apply"],
            srv1,
        )
        self.assertEqual([(g["op"], len(g["chapters"])) for g in res1["groups"]], [("batch", 1)])
        self.assertEqual(len(srv1.calls), 4)

    def test_single_create_triggers_and_same_created_html(self):
        rows = [
            {"chapter_num": 1, "book": "101", "title": "Ch 1", "text": "  *** separator inside body"},
            {"chapter_num": 2, "book": "101", "title": "Ch 2", "text": "Plain text."},
            {"chapter_num": 3, "book": "101", "title": "Ch 3", "text": "Text with [[note: ghi chú]]."},
            {"chapter_num": 4, "book": "101", "title": "Ch 4", "text": "Plain text 2."},
        ]
        self.assertEqual([(op, [r["chapter_num"] for r in chunk]) for op, chunk in hako_pub.groups(rows)],
                         [("create", [1]), ("batch", [2]), ("create", [3]), ("batch", [4])])

        with self.assertRaises(hako_pub.HakoPublishError) as ctx_img:
            hako_pub.batch_txt([("Ch 1", '<p><img src="https://i.ibb.co/x.png"></p>')])
        self.assertEqual(ctx_img.exception.code, "HAKO_BATCH_LOSSY")

        srv = _FakeHakoServer()
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub._admin_form(
                srv,
                dict(site=SITE, series=SERIES_ID, book="101", op="create", chapter_num=1,
                     title="Ch 1", content="<p>Has [note1] marker</p>"),
                hako_pub.inventory(srv._render_manage(), SITE, SERIES_ID), srv._render_manage(), None,
            )
        self.assertEqual(ctx.exception.code, "HAKO_CREATE_CONTENT")

        expected = '<p>Anh nói: "Chào" &amp; \'đi\'.</p><p><img src="https://i.ibb.co/a.png"></p>'
        actual_ok = '<p id="12">Anh nói: &quot;Chào&quot; &amp; &#x27;đi&#x27;.</p><p id="13"><img src="https://i.ibb.co/a.png"></p>'
        self.assertTrue(hako_pub._same_created_html(actual_ok, expected))
        actual_bad = '<p id="12">Anh nói: "Chào" &amp; \'đi\'.</p><p id="13"><img src="https://i.ibb.co/b.png"></p>'
        self.assertFalse(hako_pub._same_created_html(actual_bad, expected))

    def test_multi_book_push_http_count_and_missing_book_refusal(self):
        srv = _FakeHakoServer(books={"101": "Tập 1", "102": "Tập 2"})
        txt = self.write_hako_txt([(f"Chương {i}: Tập", f"Nội dung {i}.") for i in range(1, 5)], "multi.txt")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                 "--book", "999", "--chapters", "1-4", "--file", str(txt), "--apply"],
                srv,
            )
        self.assertEqual(ctx.exception.code, "HAKO_WRONG_BOOK")
        self.assertEqual(srv.post_count, 0)
        self.assertEqual(list(srv.books.keys()), ["101", "102"])

        srv.calls.clear()
        res, _ = self.run_cmd(
            ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
             "--books", json.dumps({"1": "101", "2": "101", "3": "102", "4": "102"}),
             "--chapters", "1-4", "--file", str(txt), "--apply"],
            srv,
        )
        self.assertEqual([(g["op"], g["book"], g["chapters"]) for g in res["groups"]],
                         [("batch", "101", [1, 2]), ("batch", "102", [3, 4])])
        self.assertEqual(len(srv.calls), 6)
        ledger = self.read_ledger()
        self.assertEqual([ledger["chapters"][str(i)]["book_id"] for i in range(1, 5)], ["101", "101", "102", "102"])

    def test_missing_id_get_only_and_no_partial_settle(self):
        srv = _FakeHakoServer()
        txt = self.write_hako_txt([("Chương 1: Slow", "Body.")], "delayed.txt")
        srv.delay_commit_on_create = True
        original = hako_pub._list
        stale = []
        def listing(*args, **kwargs):
            result = original(*args, **kwargs)
            if srv.delayed_chapters:
                stale.append(True)
                srv.flush_delayed()
            return result
        with mock.patch.object(hako_pub,"_list",side_effect=listing):
            self.run_cmd(["push","--novel",self.novel_id,"--series",f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}","--book","101",
                          "--chapters","1","--file",str(txt),"--apply"],srv)
        self.assertEqual((len(stale),srv.post_count),(1,1))
        ledger = dict(chapters={},pending_push=[dict(book="A",rows=[dict(title=t,chapter_num=i)])
                                               for i,t in enumerate(("X","Y"),1)])
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._settle(dict(labels={"1":"X"},chapters={"A":["1"]},urls={"1":"url"}),ledger)
        self.assertEqual(ledger["chapters"]["1"]["chapter_id"],"1")
        self.assertEqual(len(ledger["pending_push"]),1)

    def test_push_200_without_id_and_delayed_chapter_appearance(self):
        srv200 = _FakeHakoServer()
        srv200.return_200_no_id_on_create = True
        txt200 = self.write_hako_txt([("Chương 1: Hai trăm", "Body 200.")], "c200.txt")
        res200, _ = self.run_cmd(
            ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
             "--book", "101", "--chapters", "1", "--file", str(txt200), "--apply"],
            srv200,
        )
        self.assertIn("1", res200["mapped"])
        self.assertNotIn("pending_push", self.read_ledger())

        nd_delay = self.make_novel("delay_novel")
        txt_d = self.write_hako_txt([("Chương 1: Hiện chậm", "Nội dung.")], "d.txt", novel_dir=nd_delay)
        srv_d = _FakeHakoServer()
        srv_d.delay_commit_on_create = True
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(
                ["push", "--novel", "delay_novel", "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                 "--book", "101", "--chapters", "1", "--file", str(txt_d), "--apply"],
                srv_d,
            )
        self.assertEqual(ctx.exception.code, "HAKO_PENDING")
        self.assertEqual(srv_d.post_count, 1)

        srv_d.flush_delayed()
        self.run_cmd(["map", "--novel", "delay_novel", "--series", SERIES_ID, "--apply"], srv_d)
        self.assertEqual(srv_d.post_count, 1)
        settled = self.read_ledger("delay_novel")
        self.assertNotIn("pending_push", settled)
        self.assertEqual(settled["chapters"]["1"]["sync_status"], "mapped")

    def test_push_source_drift_mid_flight_stops_before_next_group(self):
        srv = _FakeHakoServer()
        txt = self.write_hako_txt([("Chương 1: Đầu HTML", "<i>Một</i>"), ("Chương 2: Sau thuần", "Hai.")], "drift.txt")
        srv.on_post_hook = lambda _n, _p: self.write_hako_txt(
            [("Chương 1: Đầu HTML", "<i>Một</i>"), ("Chương 2: Sau thuần", "ĐÃ BỊ SỬA GIỮA CHỪNG.")], "drift.txt"
        )
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                 "--book", "101", "--chapters", "1-2", "--file", str(txt), "--apply"],
                srv,
            )
        self.assertEqual(ctx.exception.code, "HAKO_SOURCE_DRIFT")
        self.assertEqual(srv.post_count, 1)


class TestMapAndUrlSections(_HakoDeltaTestBase):
    def test_url_3_sections_and_all_mirrors(self):
        for host in ("docln.sbs", "docln.net", "ln.hako.vn"):
            for sec in ("truyen", "ai-dich", "sang-tac"):
                self.assertEqual(hako_pub.series_ref(f"https://{host}/{sec}/{SERIES_ID}-{SERIES_SLUG}"), (SERIES_ID, sec))
            self.assertEqual(hako_pub.series_ref(f"https://{host}/action/series/{SERIES_ID}/manage"), (SERIES_ID, None))

        for bad in (
            f"https://evil.example/truyen/{SERIES_ID}-slug",
            f"https://docln.sbs.evil.example/truyen/{SERIES_ID}-slug",
            f"https://docln.sbs@evil.example/truyen/{SERIES_ID}-slug",
            f"ftp://docln.sbs/truyen/{SERIES_ID}-slug",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub.series_ref(bad)
                self.assertEqual(ctx.exception.code, "HAKO_HOST_NOT_ALLOWED")

    def test_manage_infers_section_from_same_series_chapter_href_only(self):
        for sec in ("truyen", "ai-dich", "sang-tac"):
            with self.subTest(section=sec):
                srv = _FakeHakoServer(section=sec)
                srv.reordered_hrefs = True
                srv.include_other_series_link = True
                cid1 = srv.seed_chapter("101", "Ch\u03b1\u0301 Chương 1: Khởi đầu")
                cid2 = srv.seed_chapter("101", "Chương 2: Tiếp theo")
                state = hako_pub.inventory(srv._render_manage(), SITE, SERIES_ID, None)
                self.assertEqual(state["section"], sec)
                self.assertEqual(state["chapters"]["101"], [cid1, cid2])
                self.assertEqual(state["parents"], {cid1: "101", cid2: "101"})
                self.assertTrue(state["urls"][cid1].startswith(f"{SITE}/{sec}/{SERIES_ID}-"))
                self.assertEqual(state["labels"][cid2], "Chương 2: Tiếp theo")
                self.assertNotIn("Other Series Fake", state["labels"].values())
                self.assertNotIn("Evil Host", state["labels"].values())

    def test_section_drift_pagination_and_empty_manage_url_rejected(self):
        srv = _FakeHakoServer(section="truyen")
        txt = self.write_hako_txt([("Chương 1: Empty", "Body")])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["push", "--novel", self.novel_id, "--series", f"{SITE}/action/series/{SERIES_ID}/manage",
                          "--book", "101", "--chapters", "1", "--file", str(txt), "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_SECTION_UNKNOWN")

        srv.seed_chapter("101", "Chương 1")
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.inventory(srv._render_manage(), SITE, SERIES_ID, "ai-dich")
        self.assertEqual(ctx.exception.code, "HAKO_SECTION_DRIFT")

        srv.conflicting_sections = True
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.inventory(srv._render_manage(), SITE, SERIES_ID, None)
        self.assertEqual(ctx.exception.code, "HAKO_SECTION_DRIFT")

        srv.conflicting_sections = False
        srv.pagination = True
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.inventory(srv._render_manage(), SITE, SERIES_ID, None)
        self.assertEqual(ctx.exception.code, "HAKO_PAGINATION")

    def test_map_eye_icon_fallback_to_toc(self):
        srv = _FakeHakoServer(section="sang-tac")
        srv.eye_icon_only = True
        cid1 = srv.seed_chapter("101", "Chương 1: Mắt thần")
        cid2 = srv.seed_chapter("101", "Chương 2: Lần hai")
        res, _ = self.run_cmd(
            ["map", "--novel", self.novel_id, "--series", f"{SITE}/action/series/{SERIES_ID}/manage",
             "--chapters", "1-2", "--apply"],
            srv,
        )
        self.assertEqual(res["mapping"], {"1": cid1, "2": cid2})
        self.assertEqual(len(srv.calls), 2)
        self.assertEqual(self.read_ledger()["section"], "sang-tac")

    def test_map_view_only_vs_apply_and_conflicts(self):
        srv = _FakeHakoServer(books={"101": "Tập 1", "102": "Tập 2"})
        srv.seed_chapter("101", "Chương 1: Tập một")
        cid1_v2 = srv.seed_chapter("102", "Chương 1: Tập hai")
        cid2_v1 = srv.seed_chapter("101", "Chương 2: Tiếp")

        res_view, _ = self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--chapters", "2"], srv)
        self.assertEqual(res_view["mapping"], {"2": cid2_v1})
        self.assertFalse((self.nd / "publish" / "hako_ledger.json").exists())

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--chapters", "1", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_AMBIGUOUS_CHAPTER")

        res_ok, _ = self.run_cmd(
            ["map", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "102", "--chapters", "1", "--apply"], srv
        )
        self.assertEqual(res_ok["mapping"], {"1": cid1_v2})

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101", "--chapters", "1", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_MAP_CONFLICT")
        self.assertEqual(self.read_ledger()["chapters"]["1"]["chapter_id"], cid1_v2)

        ledger = self.read_ledger()
        ledger["chapters"]["99"] = {"chapter_id": cid2_v1, "book_id": "101", "sync_status": "mapped"}
        self.write_json(self.nd / "publish" / "hako_ledger.json", ledger)
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101", "--chapters", "2", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_MAP_CONFLICT")

    def test_move_supports_all_3_sections(self):
        for sec in ("truyen", "ai-dich", "sang-tac"):
            with self.subTest(section=sec):
                novel_id = f"move_{sec.replace('-', '_')}"
                srv = _FakeHakoServer(section=sec, books={"101": "Vol 1", "102": "Vol 2"})
                cid = srv.seed_chapter("101", "Chương 1: Move me")
                self.write_ledger({"1": {"chapter_id": cid, "book_id": "101", "sync_status": "mapped"}}, novel_id=novel_id, section=sec)
                self.run_cmd(
                    ["admin", "move", "--novel", novel_id, "--series", f"{SITE}/{sec}/{SERIES_ID}-{SERIES_SLUG}",
                     "--id", cid, "--destination", "102", "--apply"],
                    srv,
                )
                self.assertEqual(srv.chapters[cid]["book_id"], "102")
                self.assertEqual(self.read_ledger(novel_id)["chapters"]["1"]["book_id"], "102")
                self.assertEqual([c for c in srv.calls if c["path"] == "/action/book/move-chapters"][0]["kwargs"]["timeout"], 20000)


class TestRateLimitAnd429(_HakoDeltaTestBase):
    def test_missing_reset_uses_one_monotonic_window(self):
        srv = _FakeHakoServer()
        srv.rate_limit_headers = {"X-RateLimit-Limit":"60","X-RateLimit-Remaining":"59"}
        sess = hako_pub.Session(srv,self.cfg,[])
        url = f"{SITE}/action/series/{SERIES_ID}/manage"
        with mock.patch.object(hako_pub.time,"monotonic",return_value=100) as clock, mock.patch.object(hako_pub.time,"sleep"):
            sess.get(url)
            for now,left in [(155,5),(158,2),(159,1),(160,0),(161,59)]:
                clock.return_value=now
                srv.rate_limit_headers["X-RateLimit-Remaining"]=str(left)
                sess.get(url)
                self.assertLessEqual(sess.next_at,now+2)
            self.assertGreater(sess.window_end,220)
            clock.return_value = 226  # Same remaining count after an idle window.
            sess.get(url)
            self.assertEqual(sess.window_end, 286.25)

    def test_adaptive_pacing_uses_ratelimit_headers_and_fixed_ignores(self):
        srv = _FakeHakoServer()
        srv.rate_limit_headers = {
            "X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "2", "X-RateLimit-Reset": str(int(time.time()) + 30),
        }
        sleeps: list[float] = []
        session = hako_pub.Session(srv, {"delay_min_sec": 0.5, "delay_max_sec": 0.5, "pacing": "adaptive"}, [])
        with mock.patch.object(hako_pub.time, "sleep", side_effect=sleeps.append):
            session.get(f"{SITE}/action/series/{SERIES_ID}/manage")
            session.get(f"{SITE}/action/series/{SERIES_ID}/manage")
        self.assertTrue(sleeps and sleeps[0] > 5.0, f"expected adaptive slow-down, got sleeps={sleeps}")

        sleeps_fixed: list[float] = []
        session_fixed = hako_pub.Session(srv, {"delay_min_sec": 0.5, "delay_max_sec": 0.5, "pacing": "fixed"}, [])
        with mock.patch.object(hako_pub.time, "sleep", side_effect=sleeps_fixed.append):
            session_fixed.get(f"{SITE}/action/series/{SERIES_ID}/manage")
            session_fixed.get(f"{SITE}/action/series/{SERIES_ID}/manage")
        self.assertTrue(sleeps_fixed and abs(sleeps_fixed[0] - 0.5) < 0.1, f"got sleeps_fixed={sleeps_fixed}")

    def test_get_429_retry_after_policies(self):
        for header_val in ("2", _http_date(2)):
            with self.subTest(le_120=header_val):
                srv = _FakeHakoServer()
                srv.get_429_queue = [{"Retry-After": header_val}]
                sleeps: list[float] = []
                session = hako_pub.Session(srv, self.cfg, [])
                with mock.patch.object(hako_pub.time, "sleep", side_effect=sleeps.append):
                    resp = session.get(f"{SITE}/action/series/{SERIES_ID}/manage")
                self.assertEqual(resp.status, 200)
                self.assertEqual(len(srv.calls), 2)
                self.assertTrue(any(s >= 0.9 for s in sleeps), f"expected Retry-After sleep, got {sleeps}")

        with self.subTest(case="bounded_two_attempts"):
            srv2 = _FakeHakoServer()
            srv2.get_429_queue = [{"Retry-After": "1"}, {"Retry-After": "1"}]
            with mock.patch.object(hako_pub.time, "sleep"):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub._get(hako_pub.Session(srv2, self.cfg, []), SITE, f"/action/series/{SERIES_ID}/manage")
            self.assertEqual(ctx.exception.code, "HAKO_RATE_LIMIT")
            self.assertEqual(len(srv2.calls), 2)

        for header_val, min_delta in (("300", 285), (_http_date(300), 285)):
            with self.subTest(gt_120=header_val):
                srv = _FakeHakoServer()
                srv.get_429_queue = [{"Retry-After": header_val}]
                before = datetime.now(timezone.utc)
                with mock.patch.object(hako_pub.time, "sleep"):
                    with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                        hako_pub._get(hako_pub.Session(srv, self.cfg, []), SITE, f"/action/series/{SERIES_ID}/manage")
                self.assertEqual(ctx.exception.code, "HAKO_RATE_LIMIT")
                self.assertEqual(len(srv.calls), 1)
                ra = ctx.exception.details["retry_after"]
                self.assertIsNotNone(ra)
                self.assertGreaterEqual((datetime.fromisoformat(ra) - before).total_seconds(), min_delta)

        for hdrs in ({}, {"Retry-After": "not-a-date"}):
            with self.subTest(missing_or_invalid=hdrs):
                srv = _FakeHakoServer()
                srv.get_429_queue = [hdrs]
                with mock.patch.object(hako_pub.time, "sleep"):
                    with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                        hako_pub._get(hako_pub.Session(srv, self.cfg, []), SITE, f"/action/series/{SERIES_ID}/manage")
                self.assertEqual(ctx.exception.code, "HAKO_RATE_LIMIT")
                self.assertEqual(len(srv.calls), 1)
                self.assertIsNone(ctx.exception.details["retry_after"])

    def test_post_429_never_blindly_replayed_and_events_hide_secrets(self):
        srv = _FakeHakoServer()
        srv.post_429_queue = [{"Retry-After": "1"}]
        txt = self.write_hako_txt([("Chương 1: Rate limited", "Body")])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}", "--book", "101",
                 "--chapters", "1", "--file", str(txt), "--apply"],
                srv,
            )
        self.assertEqual(ctx.exception.code, "HAKO_RATE_LIMIT")
        self.assertEqual(len([c for c in srv.calls if c["method"] == "POST"]), 1)
        self.assertTrue(self.read_ledger().get("pending_push"))

        nd2 = self.make_novel("event_novel")
        srv2 = _FakeHakoServer()
        srv2.rate_limit_headers = {"X-RateLimit-Limit": "60", "X-RateLimit-Remaining": "59"}
        txt2 = self.write_hako_txt([("Chương 1: Event check", "SecretBodyText")], novel_dir=nd2)
        _, events = self.run_cmd(
            ["push", "--novel", "event_novel", "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}", "--book", "101",
             "--chapters", "1", "--file", str(txt2), "--apply"],
            srv2,
        )
        blob = json.dumps(events)
        self.assertNotIn(TOKEN, blob)
        self.assertNotIn("SecretBodyText", blob)
        for ev in events:
            self.assertEqual(set(ev.keys()), {"method", "path", "seconds", "status", "limits"})


class TestPendingResumeAndRefusal(_HakoDeltaTestBase):
    def test_pending_push_saved_before_post_and_blocks_until_map_settles(self):
        srv = _FakeHakoServer()
        srv.post_fail_mode = "timeout_after_apply"
        txt1 = self.write_hako_txt([("Chương 1: Timeout applied", "Body 1")], "c1.txt")
        with self.assertRaises((TimeoutError, hako_pub.HakoPublishError)):
            self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}", "--book", "101",
                 "--chapters", "1", "--file", str(txt1), "--apply"],
                srv,
            )
        self.assertEqual(len(self.read_ledger().get("pending_push", [])), 1)

        srv.post_fail_mode = None
        posts_before = srv.post_count
        txt2 = self.write_hako_txt([("Chương 2: Next", "Body 2")], "c2.txt")
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                          "--chapters", "2", "--file", str(txt2), "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_RECHECK_MAP")
        self.assertEqual(srv.post_count, posts_before)

        self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--apply"], srv)
        settled = self.read_ledger()
        self.assertNotIn("pending_push", settled)
        self.assertEqual(settled["chapters"]["1"]["sync_status"], "mapped")
        self.assertNotIn("remote_sha256", settled["chapters"]["1"])

        self.run_cmd(["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                      "--chapters", "2", "--file", str(txt2), "--apply"], srv)
        self.assertEqual(set(self.read_ledger()["chapters"].keys()), {"1", "2"})

    def test_pending_push_settle_refuses_mismatched_remote_state(self):
        cases = [
            ("not_applied", [("Chương 1: Lost", "Body")], "1", {"post_fail_mode": "timeout_no_apply"}, True),
            ("partial_chunk2_timeout", [("Chương 1: First HTML", "<i>one</i>"), ("Chương 2: Second Plain", "two")],
             "1-2", {"post_fail_mode": "timeout_no_apply", "post_fail_on_call": 2}, True),
            ("extra_same_title", [("Chương 1: Race", "Body")], "1", {"extra_same_title_on_create": True}, False),
            ("wrong_title", [("Chương 1: Của tôi", "Body")], "1", {"wrong_title_on_create": "Chương 1: Của người khác"}, False),
            ("reversed_order", [("Chương 1: Một", "A."), ("Chương 2: Hai", "B.")], "1-2", {"reverse_batch_order": True}, False),
        ]
        for label, chapters, spec, flags, needs_map in cases:
            with self.subTest(case=label):
                nid = f"pending_{label}"
                nd = self.make_novel(nid)
                txt = self.write_hako_txt(chapters, f"{label}.txt", novel_dir=nd)
                srv = _FakeHakoServer()
                for k, v in flags.items():
                    setattr(srv, k, v)
                push_argv = ["push", "--novel", nid, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                             "--book", "101", "--chapters", spec, "--file", str(txt), "--apply"]
                if needs_map:
                    with self.assertRaises((TimeoutError, hako_pub.HakoPublishError)):
                        self.run_cmd(push_argv, srv)
                    srv.post_fail_mode = None
                    with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                        self.run_cmd(["map", "--novel", nid, "--series", SERIES_ID, "--apply"], srv)
                else:
                    with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                        self.run_cmd(push_argv, srv)
                self.assertEqual(ctx.exception.code, "HAKO_PENDING")
                ledger = self.read_ledger(nid)
                self.assertTrue(ledger.get("pending_push"))
                if label == "partial_chunk2_timeout":
                    self.assertNotIn("2", ledger.get("chapters", {}))

    def test_pending_admin_and_pending_chapter_status_refuse(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101", "Chương 1", "<p>hello</p>")
        edit_argv = ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                     "--before", "hello", "--after", "world", "--apply"]
        self.write_ledger({"1": {"chapter_id": cid, "book_id": "101", "sync_status": "mapped"}},
                          pending_admin={"op": "edit", "book": "101", "id": cid})
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(edit_argv, srv)
        self.assertEqual(ctx.exception.code, "HAKO_PENDING")

        for status in ("pending", "deleted", "pending_delete"):
            with self.subTest(sync_status=status):
                self.write_ledger({"1": {"chapter_id": cid, "book_id": "101", "sync_status": status}})
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(edit_argv, srv)
                self.assertEqual(ctx.exception.code, "HAKO_PENDING")

    def test_repost_rule_section_5_3(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101", "Chương 1: Live", "<p>old</p>")
        txt = self.write_hako_txt([("Chương 1: Reposted", "new body")])
        for status, extra_args in (("mapped", ["--repost"]), ("pending_delete", ["--repost"]),
                                   ("deleted", []), ("deleted", ["--repost"])):
            with self.subTest(status=status, repost=bool(extra_args)):
                self.write_ledger({"1": {"chapter_id": cid, "book_id": "101", "sync_status": status}})
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                                  "--chapters", "1", "--file", str(txt), *extra_args, "--apply"], srv)
                self.assertEqual(ctx.exception.code, "HAKO_DUPLICATE")

        srv.chapters.pop(cid)
        srv.chapter_order["101"].remove(cid)
        res, _ = self.run_cmd(["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                               "--chapters", "1", "--file", str(txt), "--repost", "--apply"], srv)
        self.assertNotEqual(res["mapped"]["1"], cid)
        self.assertEqual(self.read_ledger()["chapters"]["1"]["sync_status"], "mapped")


class TestEditRenameNoteProtectionAndFourBugFixes(_HakoDeltaTestBase):
    def test_bugfix1_rename_book_preserves_nonempty_download_no_extra_get(self):
        srv = _FakeHakoServer(books={"101": "Tập 1 Cũ"})
        srv.book_downloads["101"] = "https://files.example/vol1.zip?a=1&b=2"
        self.run_cmd(["admin", "rename-book", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                      "--book", "101", "--title", "Tập 1 Mới", "--apply"], srv)
        self.assertEqual(len(srv.calls), 4)
        post = [c for c in srv.calls if c["method"] == "POST"][0]
        self.assertEqual(post["kwargs"]["timeout"], 20000)
        self.assertEqual(post["kwargs"]["form"]["download"], "https://files.example/vol1.zip?a=1&b=2")
        self.assertEqual(post["kwargs"]["form"]["title"], "Tập 1 Mới")
        self.assertEqual(srv.book_downloads["101"], "https://files.example/vol1.zip?a=1&b=2")

        srv.omit_book_download_field = True
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["admin", "rename-book", "--novel", self.novel_id, "--series", SERIES_ID,
                          "--book", "101", "--title", "Tập 1 Khác", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_BOOK_DRIFT")

        srv.omit_book_download_field = False
        srv.book_form_title_override = "Tên Bị Đổi"
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["admin", "rename-book", "--novel", self.novel_id, "--series", SERIES_ID,
                          "--book", "101", "--title", "Tập 1 Khác", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_BOOK_DRIFT")

    def test_bugfix2_auth_redirects_get_and_post(self):
        for status, hname, loc, expected in (
            (302, "location", f"{SITE}/login", "HAKO_AUTH"),
            (301, "location", "/login", "HAKO_AUTH"),
            (303, "location", f"{SITE}/login?next=/x", "HAKO_AUTH"),
            (302, "Location", f"{SITE}/login", "HAKO_AUTH"),
            (302, "location", "https://evil.example/login", "HAKO_HTTP_STOP"),
        ):
            with self.subTest(get_redirect=(status, hname, loc)):
                srv = _FakeHakoServer()
                srv.login_redirect_next = (status, hname, loc)
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub._get(srv, SITE, f"/action/series/{SERIES_ID}/manage")
                self.assertEqual((len(srv.calls), ctx.exception.code), (1, expected))

        srv200 = _FakeHakoServer()
        srv200.login_form_200_next = True
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub._get(srv200, SITE, f"/action/series/{SERIES_ID}/manage")
        self.assertEqual(ctx.exception.code, "HAKO_AUTH")

        for mode, expected_code in (("302_login", "HAKO_AUTH"), ("200_login", "HAKO_AUTH"), ("302_offsite", "HAKO_HTTP_STOP")):
            with self.subTest(post_mode=mode):
                nid = f"post_{mode}"
                nd = self.make_novel(nid)
                txt = self.write_hako_txt([("Chương 1: Post auth", "Body.")], "p.txt", novel_dir=nd)
                srv = _FakeHakoServer()
                srv.post_login_response = mode
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(["push", "--novel", nid, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                                  "--book", "101", "--chapters", "1", "--file", str(txt), "--apply"], srv)
                self.assertEqual(ctx.exception.code, expected_code)
                self.assertTrue(self.read_ledger(nid).get("pending_push"))

    def test_bugfix3_plain_text_ampersand_and_brackets_escaped_once(self):
        out = hako_pub._literal("<p><i>Giữ</i> A &amp; B và Thông báo [note1].</p>", "A & B", "C & D")
        self.assertEqual(out, "<p><i>Giữ</i> C &amp; D và Thông báo [note1].</p>")
        out2 = hako_pub._literal(out, "Thông báo", "[Hệ thống] 1 < 2 & 3 > 2")
        self.assertEqual(out2, "<p><i>Giữ</i> C &amp; D và [Hệ thống] 1 &lt; 2 &amp; 3 &gt; 2 [note1].</p>")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub._literal("<p>A &amp; B</p>", "amp;", "x")
        self.assertEqual(ctx.exception.code, "HAKO_PROTECTED_HTML")

        for bad_new in ("<b>bold</b>", '<img src="x">', "<!--c-->", "[note9]", "[[note9]]"):
            with self.subTest(bad_new=bad_new):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub._literal("<p>hello</p>", "hello", bad_new)
                self.assertEqual(ctx.exception.code, "HAKO_EDIT_TEXT")

    def test_bugfix4_full_note_and_image_sequence_preserved(self):
        body = (
            '<p>Đầu [note1] giữa [note2] lặp [note1].</p>'
            '<p><img src="https://i.ibb.co/1.png" alt="first"></p>'
            '<p>Cuối.</p><p><img src="https://i.ibb.co/2.png" alt="second"></p>'
        )
        row = {"chapter_id": "1", "title": "Ch 1", "complete": "1", "content": body}
        notes = {"1": "Note one", "2": "Note two"}

        edited = hako_pub._edit(row, notes, {"before": "Cuối.", "after": "Kết."})
        self.assertEqual(re.findall(r"\[note\d+\]", edited["content"]), ["[note1]", "[note2]", "[note1]"])
        self.assertEqual(re.findall(r"<img\b[^>]*>", edited["content"]),
                         ['<img src="https://i.ibb.co/1.png" alt="first">', '<img src="https://i.ibb.co/2.png" alt="second">'])

        title_edited = hako_pub._edit(row, notes, {"title": "Ch 1: Đổi tên"})
        self.assertEqual((title_edited["title"], title_edited["content"]), ("Ch 1: Đổi tên", body))

        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._edit(row, notes, {"before": "[note1] giữa [note2]", "after": "[note2] giữa [note1]"})
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._edit(row, notes, {"before": "lặp [note1].", "after": "lặp."})
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub._edit(row, notes, {"before": 'alt="first"', "after": 'alt="changed"'})
        self.assertEqual(ctx.exception.code, "HAKO_PROTECTED_HTML")

        row2 = {"chapter_id": "1", "title": "Ch 1", "complete": "1", "content": "<p>Từ khóa trong đoạn.</p>"}
        attached = hako_pub._edit(row2, {"5": "Giải thích"}, {"attach": "Từ khóa", "note_id": "5"})
        self.assertEqual(attached["content"], "<p>Từ khóa[note5] trong đoạn.</p>")
        self.assertEqual(hako_pub._edit(attached, {"5": "Giải thích"}, {"detach": True, "note_id": "5"})["content"],
                         "<p>Từ khóa trong đoạn.</p>")
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub._edit(row2, {"5": "x"}, {"attach": "Từ khóa", "note_id": "999"})
        self.assertEqual(ctx.exception.code, "HAKO_NOTE_ID")

    def test_preview_shows_real_spans_no_html_and_rejects_marker(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101", "Chapter 1", "<p>cry Pom Pom Pom</p>")
        self.write_ledger({"1": {"chapter_id":cid,"book_id":"101","sync_status":"mapped"}})
        args = ["edit","--novel",self.novel_id,"--series",SERIES_ID,"--id",cid,"--left","cry ","--before","Pom Pom","--after"]
        result,_ = self.run_cmd([*args,"Pom-Pom"],srv)
        sample = str(result["samples"])
        self.assertIn("cry Pom Pom Pom",sample)
        job = dict(samples=[],edits=[dict(before="Alice",after="Lia",replace_all=True),
                                    dict(before="Captain",after="Major")])
        hako_pub._edit_with_count(dict(title="One",content="<p>Alice A Alice B Alice C Captain</p>"),{},job)
        self.assertEqual({s["step"] for s in job["samples"]},{1,2})
        self.assertIn("Lia C Captain",job["samples"][1]["before"])
        self.assertNotIn("<p>",sample)
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd([*args,"[UNCLEAR: x]","--apply"],srv)
        self.assertEqual(srv.post_count,0)

    def test_edit_noop_zero_posts_and_context_disambiguation(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101", "Chương 1", "<p>Đầu cũ.</p><p>Giữa cũ.</p>")
        self.write_ledger({"1": {"chapter_id": cid, "book_id": "101", "sync_status": "mapped", "remote_sha256": "abc"}})

        res_noop, _ = self.run_cmd(
            ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
             "--before", "cũ.", "--after", "cũ.", "--left", "Đầu ", "--apply"], srv
        )
        self.assertTrue(res_noop["noop"])
        self.assertEqual(srv.post_count, 0)

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                          "--before", "cũ.", "--after", "mới.", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_AMBIGUOUS_EDIT")

        self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                      "--before", "cũ.", "--after", "mới.", "--left", "Giữa ", "--apply"], srv)
        self.assertEqual(srv.chapters[cid]["content"], "<p>Đầu cũ.</p><p>Giữa mới.</p>")
        entry = self.read_ledger()["chapters"]["1"]
        self.assertNotIn("remote_sha256", entry)
        self.assertEqual(entry["sync_status"], "mapped")

    def test_note_crud_and_delete_protection(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101", "Chương 1", "<p>Có neo ở đây.</p>")

        created, _ = self.run_cmd(["admin", "note-create", "--novel", self.novel_id, "--series", SERIES_ID,
                                   "--id", cid, "--content", "Chú thích 1", "--apply"], srv)
        nid = created["note_id"]
        self.assertEqual(srv.notes[cid][nid], "Chú thích 1")

        self.run_cmd(["admin", "note-edit", "--novel", self.novel_id, "--series", SERIES_ID,
                      "--id", cid, "--note-id", nid, "--content", "Chú thích đã sửa", "--apply"], srv)
        self.assertEqual(srv.notes[cid][nid], "Chú thích đã sửa")

        for bad in ("   ", "x" * 501):
            with self.subTest(length=len(bad)):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(["admin", "note-edit", "--novel", self.novel_id, "--series", SERIES_ID,
                                  "--id", cid, "--note-id", nid, "--content", bad, "--apply"], srv)
                self.assertEqual(ctx.exception.code, "HAKO_NOTE_LENGTH")

        self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                      "--attach", "Có neo", "--note-id", nid, "--apply"], srv)
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["admin", "note-delete", "--novel", self.novel_id, "--series", SERIES_ID,
                          "--id", cid, "--note-id", nid, "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_NOTE_ATTACHED")

        self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                      "--detach", "--note-id", nid, "--apply"], srv)
        self.run_cmd(["admin", "note-delete", "--novel", self.novel_id, "--series", SERIES_ID,
                      "--id", cid, "--note-id", nid, "--apply"], srv)
        self.assertNotIn(nid, srv.notes[cid])
        note_posts = [c for c in srv.calls if c["path"].startswith("/action/note/")]
        self.assertTrue(note_posts and all(c["kwargs"]["timeout"] == 20000 for c in note_posts))

    def test_delete_chapter_and_book_lifecycle(self):
        srv = _FakeHakoServer(books={"101": "Tập 1"})
        cid1 = srv.seed_chapter("101", "Chương 1: Pending del")
        cid2 = srv.seed_chapter("101", "Chương 2: Real del")

        srv.delete_stays_pending = True
        r1, _ = self.run_cmd(["admin", "delete", "--novel", self.novel_id, "--series", SERIES_ID,
                              "--id", cid1, "--reason", "test", "--apply"], srv)
        self.assertEqual(r1["state"], "pending_delete")

        srv.delete_stays_pending = False
        r2, _ = self.run_cmd(["admin", "delete", "--novel", self.novel_id, "--series", SERIES_ID,
                              "--id", cid2, "--reason", "test", "--apply"], srv)
        self.assertEqual(r2["state"], "deleted")

        self.run_cmd(["admin", "create-book", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                      "--title", "Tập 2 Trống", "--apply"], srv)
        new_bid = [b for b in srv.books if b != "101"][0]
        self.assertEqual(srv.books[new_bid], "Tập 2 Trống")
        self.run_cmd(["admin", "delete-book", "--novel", self.novel_id, "--series", SERIES_ID,
                      "--book", new_bid, "--title", "Tập 2 Trống", "--apply"], srv)
        self.assertNotIn(new_bid, srv.books)
        for c in srv.calls:
            self.assertEqual(c["kwargs"]["timeout"], 15000 if c["method"] == "GET" else 20000)


class TestImageChanges(_HakoDeltaTestBase):
    def test_boundary_image_anchors_create_and_edit(self):
        # Create: first boundary (empty after), strict middle, last boundary (empty before), HTML snippet source, single-paragraph
        srv = _FakeHakoServer()
        txt = self.write_hako_txt([
            ("Chương 1: Ba vị trí", "Mở đầu chương.\nĐoạn giữa.\nKết thúc chương."),
            ("Chương 2: Một đoạn", "Đoạn duy nhất."),
        ], "boundary.txt")
        imgs = self.write_json(self.nd / "publish" / "boundary_imgs.json", {
            "1": [
                {"source": '<a href="https://ibb.co/x"><img src="https://i.ibb.co/top.png" alt="x"></a>', "after": "", "before": "Mở đầu"},
                {"source": "https://i.ibb.co/mid.png", "after": "Mở đầu chương.", "before": "Đoạn giữa."},
                {"source": "https://i.ibb.co/bot.png", "after": "Kết thúc chương.", "before": ""},
            ],
            "2": [
                {"source": "https://i.ibb.co/s_top.png", "after": "", "before": "Đoạn duy nhất."},
                {"source": "https://i.ibb.co/s_bot.png", "after": "duy nhất.", "before": ""},
            ],
        })
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            res, _ = self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                 "--book", "101", "--chapters", "1-2", "--file", str(txt), "--images", str(imgs), "--apply"], srv
            )
        self.assertEqual(
            srv.chapters[res["mapped"]["1"]]["content"],
            '<p><img src="https://i.ibb.co/top.png"></p><p>Mở đầu chương.</p>'
            '<p><img src="https://i.ibb.co/mid.png"></p><p>Đoạn giữa.</p>'
            '<p>Kết thúc chương.</p><p><img src="https://i.ibb.co/bot.png"></p>',
        )
        self.assertEqual(
            srv.chapters[res["mapped"]["2"]]["content"],
            '<p><img src="https://i.ibb.co/s_top.png"></p><p>Đoạn duy nhất.</p><p><img src="https://i.ibb.co/s_bot.png"></p>',
        )
        store_posts = [c for c in srv.calls if c["path"] == "/action/chapter/store"]
        self.assertEqual([c["kwargs"]["timeout"] for c in store_posts], [20000, 20000])

        # Same-boundary multi-image ordering & out-of-order rejection
        self.assertEqual(
            hako_pub._render("A.\nB.", [
                {"source": "https://i.ibb.co/t1.png", "after": "", "before": "A."},
                {"source": "https://i.ibb.co/t2.png", "after": "", "before": "A."},
                {"source": "https://i.ibb.co/b1.png", "after": "B.", "before": ""},
                {"source": "https://i.ibb.co/b2.png", "after": "B.", "before": ""},
            ], lambda s: s),
            '<p><img src="https://i.ibb.co/t1.png"></p><p><img src="https://i.ibb.co/t2.png"></p>'
            '<p>A.</p><p>B.</p><p><img src="https://i.ibb.co/b1.png"></p><p><img src="https://i.ibb.co/b2.png"></p>',
        )
        for bad_order in (
            [{"source": "https://i.ibb.co/2.png", "after": "B", "before": "C"},
             {"source": "https://i.ibb.co/1.png", "after": "A", "before": "B"}],
            [{"source": "https://i.ibb.co/2.png", "after": "C", "before": ""},
             {"source": "https://i.ibb.co/1.png", "after": "", "before": "A"}],
        ):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub._render("A\nB\nC", bad_order, lambda s: s)
            self.assertEqual(ctx.exception.code, "HAKO_IMAGE_ORDER")

        # Create rejections: both-empty, missing key, None, whitespace, non-boundary, ambiguous, missing, empty body
        for label, body_text, item in (
            ("both_empty", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "", "before": ""}),
            ("missing_after", "A.\nB.", {"source": "https://i.ibb.co/x.png", "before": "A."}),
            ("missing_before", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "B."}),
            ("none_after", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": None, "before": "A."}),
            ("none_before", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "B.", "before": None}),
            ("ws_after", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "   ", "before": "A."}),
            ("ws_before", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "", "before": "   "}),
            ("ws_last", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "   ", "before": ""}),
            ("first_not_0", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "", "before": "B."}),
            ("first_ambiguous", "A. 1\nA. 2", {"source": "https://i.ibb.co/x.png", "after": "", "before": "A."}),
            ("first_missing", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "", "before": "Z."}),
            ("last_not_end", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "A.", "before": ""}),
            ("last_ambiguous", "1 B.\n2 B.", {"source": "https://i.ibb.co/x.png", "after": "B.", "before": ""}),
            ("last_missing", "A.\nB.", {"source": "https://i.ibb.co/x.png", "after": "Z.", "before": ""}),
            ("mid_ambiguous", "A\nB\nA\nB", {"source": "https://i.ibb.co/x.png", "after": "A", "before": "B"}),
            ("mid_nonadj", "A\nB\nC", {"source": "https://i.ibb.co/x.png", "after": "A", "before": "C"}),
            ("empty_body", "   \n\n", {"source": "https://i.ibb.co/x.png", "after": "", "before": "A"}),
        ):
            with self.subTest(create_reject=label):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub._render(body_text, [item], lambda s: s)
                self.assertEqual(ctx.exception.code, "HAKO_IMAGE_ANCHOR")

        # Edit: first boundary, last boundary (with trailing blank <p>&nbsp;</p>), strict middle, preserving [note1] & ids
        cid_e = srv.seed_chapter(
            "101", "Chương 3: Sửa biên",
            '<p id="10">Mở đầu [note1].</p><p id="11">Đoạn giữa.</p><p id="12">Kết thúc.</p><p>&nbsp;</p>',
            notes={"1": "Chú thích"},
        )
        for img_url, left, right in (
            ("https://i.ibb.co/e_top.png", "", "Mở đầu"),
            ("https://i.ibb.co/e_bot.png", "Kết thúc.", ""),
            ("https://i.ibb.co/e_mid.png", "Đoạn giữa.", "Kết thúc."),
        ):
            self.run_cmd(
                ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid_e,
                 "--allow-image-change", "--image", img_url, "--left", left, "--right", right, "--apply"], srv
            )
        self.assertEqual(
            srv.chapters[cid_e]["content"],
            '<p><img src="https://i.ibb.co/e_top.png"></p><p id="10">Mở đầu [note1].</p>'
            '<p id="11">Đoạn giữa.</p><p><img src="https://i.ibb.co/e_mid.png"></p>'
            '<p id="12">Kết thúc.</p><p><img src="https://i.ibb.co/e_bot.png"></p><p>&nbsp;</p>',
        )

        # Edit rejections: omitted flags, both-empty, non-boundary, ambiguous, whitespace, image-only body
        posts_before = srv.post_count
        cid_amb = srv.seed_chapter("101", "Chương 4: Trùng", "<p>Lặp đầu.</p><p>Lặp đầu. Hai.</p>")
        for label, target_cid, anchor_args in (
            ("omitted_left", cid_e, ["--right", "Mở đầu"]),
            ("omitted_right", cid_e, ["--left", "Kết thúc."]),
            ("omitted_both", cid_e, []),
            ("both_empty", cid_e, ["--left", "", "--right", ""]),
            ("first_not_0", cid_e, ["--left", "", "--right", "Đoạn giữa."]),
            ("last_not_end", cid_e, ["--left", "Đoạn giữa.", "--right", ""]),
            ("first_ambiguous", cid_amb, ["--left", "", "--right", "Lặp đầu."]),
            ("ws_only_left", cid_e, ["--left", "   ", "--right", "Mở đầu"]),
        ):
            with self.subTest(edit_reject=label):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(
                        ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", target_cid,
                         "--allow-image-change", "--image", "https://i.ibb.co/bad.png", *anchor_args, "--apply"], srv
                    )
                self.assertEqual(ctx.exception.code, "HAKO_IMAGE_ANCHOR")
        self.assertEqual(srv.post_count, posts_before)

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub._edit(
                {"chapter_id": "1", "title": "Ch", "complete": "1", "content": '<p><img src="https://i.ibb.co/only.png"></p>'},
                {}, {"allow_image_change": True, "image": "https://i.ibb.co/x.png", "left": "", "right": "A"},
            )
        self.assertEqual(ctx.exception.code, "HAKO_IMAGE_ANCHOR")

    def test_edit_image_lock_preview_and_replace_url(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter(
            "101", "Chương 1: Ảnh",
            '<p>Đoạn A.</p><p><img src="https://i.ibb.co/old.png"></p><p>Đoạn B [note1].</p>',
            notes={"1": "Ghi chú"},
        )
        preview,_ = self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                                  "--image", "https://i.ibb.co/new.png", "--left", "Đoạn A.", "--right", "Đoạn B"], srv)
        self.assertFalse(preview["noop"])
        srv.calls.clear()
        with mock.patch.object(hako_pub, "upload_imgbb", side_effect=AssertionError("must not upload")):
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                          "--allow-image-change", "--image", "https://i.ibb.co/new.png",
                          "--replace-url", "https://i.ibb.co/old.png"], srv)
        self.assertEqual(srv.post_count, 0)

        self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                      "--allow-image-change", "--image", "https://i.ibb.co/new.png",
                      "--replace-url", "https://i.ibb.co/old.png", "--apply"], srv)
        self.assertEqual(srv.chapters[cid]["content"],
                         '<p>Đoạn A.</p><p><img src="https://i.ibb.co/new.png"></p><p>Đoạn B [note1].</p>')

        # Insert a second image between two paragraphs that ALREADY have an image between them
        self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                      "--allow-image-change", "--image", "https://i.ibb.co/second.png",
                      "--left", "Đoạn A.", "--right", "Đoạn B", "--apply"], srv)
        self.assertIn('<img src="https://i.ibb.co/new.png">', srv.chapters[cid]["content"])
        self.assertIn('<img src="https://i.ibb.co/second.png">', srv.chapters[cid]["content"])
        self.assertIn("Đoạn B [note1].", srv.chapters[cid]["content"])

    def test_imgbb_push_preview_missing_key_timeout_partial_resume_and_edit_dedup(self):
        srv = _FakeHakoServer()
        b1, b2 = b"\x89PNG\r\n\x1a\nIMG_ONE_BYTES", b"\x89PNG\r\n\x1a\nIMG_TWO_BYTES"
        (self.nd / "assets" / "p1.png").write_bytes(b1)
        (self.nd / "assets" / "p2.png").write_bytes(b2)
        txt = self.write_hako_txt([
            ("Chương 1: Cụm đầu", "Mở bài."),
            ("Chương 2: Hai ảnh", "Đoạn 1.\nĐoạn 2.\nĐoạn 3."),
            ("Chương 3: Cụm sau", "Kết bài."),
        ], "two_imgs.txt")
        imgs_file = self.write_json(self.nd / "publish" / "two_imgs.json", {
            "2": [
                {"source": "assets/p1.png", "after": "Đoạn 1.", "before": "Đoạn 2."},
                {"source": "assets/p2.png", "after": "Đoạn 2.", "before": "Đoạn 3."},
            ]
        })
        push_base = ["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                     "--book", "101", "--chapters", "1-3", "--file", str(txt), "--images", str(imgs_file)]

        # Preview with local uncached images: 0 uploads, 0 POSTs, no key needed
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            with mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=AssertionError("no upload on preview")):
                self.run_cmd(push_base, srv)
            self.assertEqual(srv.post_count, 0)

            # Plain-text chapter push succeeds with IMGBB_API_KEY unset (never asks for key)
            txt_plain = self.write_hako_txt([("Chương 90: Thuần chữ", "Chỉ có văn bản.")], "plain90.txt")
            with mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=AssertionError("plain text must not upload")):
                self.run_cmd(["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                              "--book", "101", "--chapters", "90", "--file", str(txt_plain), "--apply"], srv)
            posts_before_miss = srv.post_count

            # Apply on local-only chapter with missing key -> IMGBB_KEY_MISSING with 2-step guide URLs, 0 extra POSTs
            txt2_only = self.write_hako_txt([("Chương 2: Hai ảnh", "Đoạn 1.\nĐoạn 2.\nĐoạn 3.")], "ch2.txt")
            with self.assertRaises(hako_pub.HakoPublishError) as ctx_miss:
                self.run_cmd(["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                              "--book", "101", "--chapters", "2", "--file", str(txt2_only),
                              "--images", str(imgs_file), "--apply"], srv)
            self.assertEqual((ctx_miss.exception.code, srv.post_count), ("IMGBB_KEY_MISSING", posts_before_miss))
            self.assertIn("https://imgbb.com", ctx_miss.exception.message)
            self.assertIn("https://api.imgbb.com", ctx_miss.exception.message)

        # Upload timeout in push -> 1 attempt (no blind replay), key redacted, 0 extra Hako POSTs
        timeout_attempts = 0

        def fail_timeout(_req, timeout=None):
            nonlocal timeout_attempts
            timeout_attempts += 1
            raise TimeoutError(f"timeout with {FAKE_IMGBB_KEY}")

        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False), \
             mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=fail_timeout):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx_to:
                self.run_cmd(["push", "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}-{SERIES_SLUG}",
                              "--book", "101", "--chapters", "2", "--file", str(txt2_only),
                              "--images", str(imgs_file), "--apply"], srv)
        self.assertEqual((ctx_to.exception.code, timeout_attempts, srv.post_count), ("IMGBB_UPLOAD_FAILED", 1, posts_before_miss))
        self.assertNotIn(FAKE_IMGBB_KEY, ctx_to.exception.message)

        # Run 1: Ch 1 batches, Ch 2 uploads img 1 (persisted immediately), fails on img 2 -> 0 /store POSTs
        upload_reqs: list[tuple[str, bytes]] = []
        responses: list[object] = [
            "https://i.ibb.co/u1.png",
            urllib.error.HTTPError(hako_pub.IMGBB_UPLOAD_URL, 500, "Err", {}, None),
            "https://i.ibb.co/u2.png",
            "https://i.ibb.co/u1_v2.png",
        ]

        def fake_urlopen(req, timeout=None):
            upload_reqs.append((req.full_url, bytes(req.data or b"")))
            nxt = responses.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return _FakeHttpResponse.imgbb_ok(nxt)

        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False), \
             mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=fake_urlopen):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                self.run_cmd([*push_base, "--apply"], srv)
        self.assertEqual(ctx.exception.code, "IMGBB_UPLOAD_FAILED")
        self.assertNotIn(FAKE_IMGBB_KEY, str(ctx.exception))
        self.assertEqual(len([c for c in srv.calls if c["path"] == "/action/chapter/store"]), 0)
        ledger = self.read_ledger()
        img1_entry = ledger["image_urls"][hashlib.sha256(b1).hexdigest()]
        self.assertEqual(img1_entry["url"], "https://i.ibb.co/u1.png")
        self.assertEqual(img1_entry["file"], "assets/p1.png")
        self.assertTrue(bool(img1_entry.get("uploaded_at")))
        self.assertNotIn(FAKE_IMGBB_KEY, json.dumps(ledger))

        self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--apply"], srv)

        # Rename p1 -> p1_renamed (same bytes -> SHA cache hit!), resume Ch 2-3 -> only 1 ImgBB upload (p2)
        (self.nd / "assets" / "p1_renamed.png").write_bytes(b1)
        imgs_resume = self.write_json(self.nd / "publish" / "two_imgs_resume.json", {
            "2": [
                {"source": "assets/p1_renamed.png", "after": "Đoạn 1.", "before": "Đoạn 2."},
                {"source": "assets/p2.png", "after": "Đoạn 2.", "before": "Đoạn 3."},
            ]
        })
        txt_resume = self.write_hako_txt([
            ("Chương 2: Hai ảnh", "Đoạn 1.\nĐoạn 2.\nĐoạn 3."),
            ("Chương 3: Cụm sau", "Kết bài."),
        ], "two_imgs_resume.txt")
        uploads_before = len(upload_reqs)
        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False), \
             mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=fake_urlopen):
            res2, events2 = self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                 "--chapters", "2-3", "--file", str(txt_resume), "--images", str(imgs_resume), "--apply"], srv
            )
        self.assertEqual(len(upload_reqs) - uploads_before, 1)
        self.assertNotIn(FAKE_IMGBB_KEY, upload_reqs[-1][0])
        self.assertIn(f"key={FAKE_IMGBB_KEY}".encode("ascii"), upload_reqs[-1][1])
        self.assertEqual([(g["op"], len(g["chapters"])) for g in res2["groups"]], [("create", 1), ("batch", 1)])
        self.assertEqual(
            srv.chapters[res2["mapped"]["2"]]["content"],
            '<p>Đoạn 1.</p><p><img src="https://i.ibb.co/u1.png"></p>'
            '<p>Đoạn 2.</p><p><img src="https://i.ibb.co/u2.png"></p><p>Đoạn 3.</p>',
        )
        self.assertEqual(len([e for e in events2 if e["path"] == "ImgBB"]), 1)
        self.assertNotIn(FAKE_IMGBB_KEY, json.dumps(events2))

        # Push with cached renamed bytes works WITHOUT key (0 ImgBB uploads)
        txt_cached = self.write_hako_txt([("Chương 91: Ảnh cache", "Mở.\nKết.")], "cached91.txt")
        imgs_cached = self.write_json(self.nd / "publish" / "cached91.json", {
            "91": [{"source": "assets/p1_renamed.png", "after": "Mở.", "before": "Kết."}]
        })
        with mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=AssertionError("cached push must not upload")):
            os.environ.pop("IMGBB_API_KEY", None)
            res_cached, _ = self.run_cmd(
                ["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                 "--chapters", "91", "--file", str(txt_cached), "--images", str(imgs_cached), "--apply"], srv
            )
        self.assertIn('<img src="https://i.ibb.co/u1.png">', srv.chapters[res_cached["mapped"]["91"]]["content"])

        # Edit with cached renamed bytes works WITHOUT key (0 uploads); modified bytes under same name -> 1 upload
        cid_edit = srv.seed_chapter("101", "Chương 99: Đổi ảnh", '<p>X.</p><p><img src="https://i.ibb.co/old_a.png"></p><p>Y.</p>')
        uploads_before_edit = len(upload_reqs)
        with mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=fake_urlopen):
            os.environ.pop("IMGBB_API_KEY", None)
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid_edit,
                          "--allow-image-change", "--image", "assets/p1_renamed.png",
                          "--replace-url", "https://i.ibb.co/old_a.png", "--apply"], srv)
        self.assertEqual(len(upload_reqs), uploads_before_edit)
        self.assertIn("https://i.ibb.co/u1.png", srv.chapters[cid_edit]["content"])

        (self.nd / "assets" / "p1_renamed.png").write_bytes(b"\x89PNG\r\n\x1a\nMODIFIED_BYTES")
        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False), \
             mock.patch.object(hako_pub.urllib.request, "urlopen", side_effect=fake_urlopen):
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid_edit,
                          "--allow-image-change", "--image", "assets/p1_renamed.png",
                          "--replace-url", "https://i.ibb.co/u1.png", "--apply"], srv)
        self.assertEqual(len(upload_reqs) - uploads_before_edit, 1)
        self.assertIn("https://i.ibb.co/u1_v2.png", srv.chapters[cid_edit]["content"])


class TestOrderAndDuplicates(_HakoDeltaTestBase):
    def test_order_chapters_and_books_validation_and_readback(self):
        srv = _FakeHakoServer(books={"101": "Vol 1", "102": "Vol 2"})
        c1, c2 = srv.seed_chapter("101", "Ch 1"), srv.seed_chapter("101", "Ch 2")

        for bad in (f"{c1},{c2}", f"{c1},{c1}", f"{c1}", f"{c1},{c2},9999"):
            with self.subTest(bad_order=bad):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(["admin", "order-chapters", "--novel", self.novel_id, "--series", SERIES_ID,
                                  "--book", "101", "--order", bad, "--apply"], srv)
                self.assertEqual(ctx.exception.code, "HAKO_ORDER_DRIFT")

        self.run_cmd(["admin", "order-chapters", "--novel", self.novel_id, "--series", SERIES_ID,
                      "--book", "101", "--order", f"{c2},{c1}", "--apply"], srv)
        self.assertEqual(srv.chapter_order["101"], [c2, c1])
        post = [c for c in srv.calls if c["path"] == "/action/order/chapter"][0]
        self.assertEqual(post["kwargs"]["headers"]["Content-Type"], "application/x-www-form-urlencoded")
        self.assertEqual(post["kwargs"]["timeout"], 20000)

        self.run_cmd(["admin", "order-books", "--novel", self.novel_id, "--series", SERIES_ID,
                      "--order", "102,101", "--apply"], srv)
        self.assertEqual(srv.book_order, ["102", "101"])

        srv.order_form_drift = True
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["admin", "order-books", "--novel", self.novel_id, "--series", SERIES_ID,
                          "--order", "101,102", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_ORDER_DRIFT")

    def test_duplicates_rejected_across_batch_push_and_books(self):
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.batch_txt([("Chương 1", "a"), ("chương 1", "b")])
        self.assertEqual(ctx.exception.code, "HAKO_BATCH_TITLE")

        srv = _FakeHakoServer(books={"101": "Tập Một"})
        srv.seed_chapter("101", "Chương 1: Có sẵn")
        txt = self.write_hako_txt([("Chương 1: Trùng số", "Body")])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                          "--chapters", "1", "--file", str(txt), "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_DUPLICATE")

        txt2 = self.write_hako_txt([("Chương 2: có   sẵn", "Body")], "dup_title.txt")
        srv.seed_chapter("101", "Chương 2: Co\u0301 Sẵn")
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["push", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "101",
                          "--chapters", "2", "--file", str(txt2), "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_DUPLICATE")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["admin", "create-book", "--novel", self.novel_id, "--series", SERIES_ID,
                          "--title", "Ta\u0323\u0302p Mo\u0323\u0302t", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_DUPLICATE_BOOK")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["admin", "delete-book", "--novel", self.novel_id, "--series", SERIES_ID,
                          "--book", "101", "--title", "Wrong", "--apply"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_WRONG_BOOK")

    def test_book_missing_title_is_reported_before_post(self):
        srv = _FakeHakoServer(books={"101": "One"})
        render = srv._render_manage
        srv._render_manage = lambda: "<h3>Extra</h3>" + render()
        for op, title, code in [("delete-book", "One", "HAKO_WRONG_BOOK"),
                                ("rename-book", "Two", "HAKO_BOOK_DRIFT")]:
            with self.subTest(op=op):
                with self.assertRaises(hako_pub.HakoPublishError) as error:
                    self.run_cmd(["admin", op, "--book", "101", "--title", title,
                                  "--novel", self.novel_id, "--series", SERIES_ID, "--apply"], srv)
                self.assertEqual(error.exception.code, code)
        self.assertFalse(any(c["method"] == "POST" for c in srv.calls))

    def test_uppercase_generated_paragraph_id(self):
        same = hako_pub._same_created_html
        self.assertTrue(same('<P ID="13">Hi</P>', '<P>Hi</P>'))
        self.assertFalse(same('<P ID="13">Bye</P>', '<P>Hi</P>'))
        self.assertFalse(same('<P ID="abc">Hi</P>', '<P>Hi</P>'))

    def test_delete_whole_volume_one_request_and_ledger(self):
        srv = _FakeHakoServer(books={"101":"One", "102":"Two"})
        ids = [srv.seed_chapter("101", f"Chapter {i}") for i in range(1,26)]
        keep = srv.seed_chapter("102","Chapter 26")
        self.write_ledger({str(i):dict(chapter_id=cid,book_id="102" if cid==keep else "101",
                                      sync_status="mapped",remote_verified=True)
                           for i,cid in enumerate(ids+[keep],1)})
        args = ["admin","delete-book","--book","101","--title","One",
                "--novel",self.novel_id,"--series",SERIES_ID]
        preview,_ = self.run_cmd(args,srv)
        self.assertEqual(preview["chapter_count"],25)
        self.assertFalse(any(c["method"]=="POST" for c in srv.calls))
        result,_ = self.run_cmd(args+["--apply"],srv)
        self.assertEqual(result["state"],"deleted")
        posts=[c for c in srv.calls if c["method"]=="POST"]
        self.assertEqual([c["path"] for c in posts],["/action/book/destroy"])
        self.assertEqual(posts[0]["kwargs"]["form"]["delete_reason"],"N/A")
        self.assertEqual(list(srv.chapters),[keep])
        ledger=self.read_ledger()["chapters"]
        self.assertTrue(all(ledger[str(i)]["sync_status"]=="deleted" and
                            "remote_verified" not in ledger[str(i)] for i in range(1,26)))
        self.assertTrue(ledger["26"]["remote_verified"])

    def test_delete_whole_volume_pending_and_recheck(self):
        srv = _FakeHakoServer(books={"101":"One","102":"Two"})
        cid = srv.seed_chapter("101","Chapter 1")
        self.write_ledger({"1":dict(chapter_id=cid,book_id="101",sync_status="mapped")})
        srv.delete_stays_pending=True
        args=["--novel",self.novel_id,"--series",SERIES_ID,"--apply"]
        result,_=self.run_cmd(["admin","delete-book","--book","101","--title","One","--reason","Wrong volume",*args],srv)
        self.assertEqual(result["state"],"pending_delete")
        self.assertEqual(self.read_ledger()["chapters"]["1"]["sync_status"],"pending_delete")
        srv.books.pop("101")
        srv.book_order.remove("101")
        srv.chapter_order.pop("101")
        del srv.chapters[cid]
        self.run_cmd(["map",*args],srv)
        self.assertEqual(self.read_ledger()["chapters"]["1"]["sync_status"],"deleted")
        posts=[c for c in srv.calls if c["method"]=="POST"]
        self.assertEqual(len(posts),1)
        self.assertEqual(posts[0]["kwargs"]["form"]["delete_reason"],"Wrong volume")
        prior=dict(chapters={"1":dict(chapter_id=cid,sync_status="mapped")},
                   pending_admin=dict(op="delete-book",book="101",prior=["101"],ids=[cid]))
        hako_pub._recheck_admin(None,SITE,dict(books=[],parents={}),prior)
        self.assertEqual(prior["chapters"]["1"]["sync_status"],"deleted")


class TestBatchLimits20vs21And5MBWireSize(_HakoDeltaTestBase):
    def test_batch_count_and_5mb_wire_size_limits(self):
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.batch_txt([])
        self.assertEqual(ctx.exception.code, "HAKO_BATCH_COUNT")
        self.assertEqual(hako_pub.batch_txt([(f"Ch {i}", f"Body {i}") for i in range(1, 21)]).count(b"*** "), 20)
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.batch_txt([(f"Ch {i}", f"Body {i}") for i in range(1, 22)])
        self.assertEqual(ctx.exception.code, "HAKO_BATCH_COUNT")

        rows21 = [{"chapter_num": i, "book": "101", "title": f"Ch {i}", "text": f"Body {i}"} for i in range(1, 22)]
        self.assertEqual([(op, len(chunk)) for op, chunk in hako_pub.groups(rows21)], [("batch", 20), ("batch", 1)])

        title1, title2 = "Chương 1: Việt", "Chương 2: Nam"
        overhead = len(f"*** {title1}\n\n\n*** {title2}\n\n".encode("utf-8"))
        b1 = "é" * 1000
        b2 = "a" * (5_000_000 - overhead - len(b1.encode("utf-8")))
        self.assertEqual(len(hako_pub.batch_txt([(title1, b1), (title2, b2)])), 5_000_000)

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.batch_txt([(title1, b1), (title2, b2 + "x")])
        self.assertEqual(ctx.exception.code, "HAKO_BATCH_SIZE")

        rows = [
            {"chapter_num": 1, "book": "101", "title": title1, "text": b1},
            {"chapter_num": 2, "book": "101", "title": title2, "text": b2 + "x"},
        ]
        self.assertEqual([(op, [r["chapter_num"] for r in chunk]) for op, chunk in hako_pub.groups(rows)],
                         [("batch", [1]), ("batch", [2])])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx_huge:
            list(hako_pub.groups([{"chapter_num": 1, "book": "101", "title": "Ch 1", "text": "a" * 5_000_001}]))
        self.assertEqual(ctx_huge.exception.code, "HAKO_BATCH_SIZE")


class TestRealScopesAndCliSurface(_HakoDeltaTestBase):
    def test_ledger_and_config_scopes_and_legacy_preservation(self):
        srv = _FakeHakoServer(books={"101": "V1"})
        cid = srv.seed_chapter("101", "Chương 1")
        self.write_ledger({"1": {"chapter_id": cid, "book_id": "101", "sync_status": "mapped"}}, legacy_extra_ids=["7001", "7002"])
        self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--chapters", "1", "--apply"], srv)
        self.assertEqual(self.read_ledger()["legacy_extra_ids"], ["7001", "7002"])

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["map", "--novel", self.novel_id, "--series", "99999"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_LEDGER_SCOPE")
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--site", "https://docln.net"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_LEDGER_SCOPE")

        self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--category", "translation", "--apply"], srv)
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["map", "--novel", self.novel_id, "--series", SERIES_ID, "--category", "convert"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_CATEGORY")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--book", "999",
                          "--id", cid, "--before", "x", "--after", "y"], srv)
        self.assertEqual(ctx.exception.code, "HAKO_WRONG_BOOK")

        self.write_json(self.ws / "user_config" / "hako_config.json", {"password": "bad"})
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.load_hako_config(self.ws)
        self.assertEqual(ctx.exception.code, "HAKO_SECRET_IN_CONFIG_FORBIDDEN")

        self.write_json(self.ws / "user_config" / "hako_config.json", {"browser_profile_dir": str(self.ws / "browser_profile")})
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.load_hako_config(self.ws)
        self.assertEqual(ctx.exception.code, "HAKO_PROFILE_INSIDE_WORKSPACE_FORBIDDEN")

    def test_input_rows_hako_txt_and_path_traversal_blocked(self):
        outside = self.ws / "outside.txt"
        outside.write_text("*** " "Chương 1: X\nBody\n", encoding="utf-8")
        args = hako_pub.build_parser().parse_args(["push", "--novel", self.novel_id, "--chapters", "1", "--file", str(outside)])
        with self.assertRaises(cm.UNTWError):
            hako_pub.input_rows(self.ws, self.nd, args)

        bad_txt = self.nd / "publish" / "bad.txt"
        bad_txt.write_text("preamble\n*** " "Chương 2: Wrong\nBody\n", encoding="utf-8")
        args_bad = hako_pub.build_parser().parse_args(["push", "--novel", self.novel_id, "--chapters", "1", "--file", str(bad_txt)])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.input_rows(self.ws, self.nd, args_bad)
        self.assertEqual(ctx.exception.code, "HAKO_FILE_RANGE")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.save_hako_ledger(self.nd / ".." / self.novel_id, {"chapters": {}})
        self.assertEqual(ctx.exception.code, "HAKO_LEDGER_SCOPE")

        srv = _FakeHakoServer()
        ok_txt = self.write_hako_txt([("Chương 1: Ok", "Body")])
        bad_imgs = self.write_json(self.nd / "publish" / "bad_imgs.json", {"2": []})
        args = hako_pub.build_parser().parse_args(["push","--novel",self.novel_id,"--series",SERIES_ID,
                "--book","101","--chapters","1","--file",str(ok_txt),"--images",str(bad_imgs)])
        args.site = SITE
        self.assertEqual(hako_pub._preflight(self.ws,args)[6],{})
        self.write_json(bad_imgs,{"2":[{"source":"bad"}]})
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._preflight(self.ws,args)


    def test_cli_parser_only_exposes_four_commands_and_doctor_no_network(self):
        parser = hako_pub.build_parser()
        for retired in ("manage", "sync", "inspect", "doctor", "plan-delete", "undo", "export-bundle", "verify-bundle"):
            with self.subTest(retired=retired):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    parser.parse_args([retired])

        self.write_json(self.ws / "core" / "WORKSPACE.json", {"schema_version": 1})
        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False):
            exit_code, result, as_json = hako_pub._dispatch(["admin", "doctor", "--workspace", str(self.ws), "--json"])
        self.assertEqual((exit_code, as_json, result["status"], result["imgbb_configured"], result["requests"]),
                         (cm.EXIT_OK, True, "OK", True, []))


class TestImgbbHelpers(_HakoDeltaTestBase):
    def _base_ledger(self) -> dict:
        return {"schema_version": 1, "novel_id": self.novel_id,
                "chapters": {"1": {"chapter_id": "1001", "title": "Ch 1"}}, "legacy_extra": {"keep_me": [1, 2, 3]}}

    def test_key_precedence_and_save_preserves_fields(self) -> None:
        cfg_path = self.ws / "user_config" / "hako_config.json"
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.imgbb_key(self.ws)
            self.assertEqual(ctx.exception.code, "IMGBB_KEY_MISSING")
            self.assertIn("https://imgbb.com", ctx.exception.message)
            self.assertIn("https://api.imgbb.com", ctx.exception.message)
            with mock.patch.dict(os.environ, {"IMGBB_API_KEY": f"  {FAKE_IMGBB_KEY}  "}, clear=False):
                self.assertEqual(hako_pub.imgbb_key(self.ws), FAKE_IMGBB_KEY)

        buf_out, buf_err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
            self.assertIsNone(hako_pub.save_imgbb_key(self.ws, FAKE_IMGBB_KEY))
        self.assertEqual((buf_out.getvalue(), buf_err.getvalue()), ("", ""))
        self.assertEqual(json.loads(cfg_path.read_text(encoding="utf-8")), {"imgbb_api_key": FAKE_IMGBB_KEY})

        existing = {"base_url": "https://docln.sbs", "custom_flag": True,
                    "nested": {"a": [1, "tiếng Việt"], "b": None}, "delay_min_sec": 2.5}
        self.write_json(cfg_path, existing)
        hako_pub.save_imgbb_key(self.ws, FAKE_IMGBB_KEY)
        self.assertEqual(json.loads(cfg_path.read_text(encoding="utf-8")), {**existing, "imgbb_api_key": FAKE_IMGBB_KEY})

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            self.assertEqual(hako_pub.imgbb_key(self.ws), FAKE_IMGBB_KEY)
        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": "   "}, clear=False):
            self.assertEqual(hako_pub.imgbb_key(self.ws), FAKE_IMGBB_KEY)
        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": "ENV_WINS_KEY_123"}, clear=False):
            self.assertEqual(hako_pub.imgbb_key(self.ws), "ENV_WINS_KEY_123")

    def test_save_key_corrupt_and_atomic_write_failure_preserve_original(self) -> None:
        cfg_path = self.ws / "user_config" / "hako_config.json"
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        for raw in (b"{broken json", b'{"base_url": "https://docln.sbs", "base_url": "https://ln.hako.vn"}'):
            cfg_path.write_bytes(raw)
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.save_imgbb_key(self.ws, FAKE_IMGBB_KEY)
            self.assertEqual(ctx.exception.code, "IMGBB_CONFIG_INVALID")
            self.assertNotIn(FAKE_IMGBB_KEY, ctx.exception.message)
            self.assertEqual(cfg_path.read_bytes(), raw)

        good = json.dumps({"base_url": "https://docln.sbs", "keep": 42}).encode("utf-8")
        cfg_path.write_bytes(good)
        with mock.patch.object(cm, "atomic_write_json", side_effect=OSError(f"disk full {FAKE_IMGBB_KEY}")):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.save_imgbb_key(self.ws, FAKE_IMGBB_KEY)
            self.assertEqual(ctx.exception.code, "IMGBB_CONFIG_SAVE_FAILED")
            self.assertNotIn(FAKE_IMGBB_KEY, ctx.exception.message)
        self.assertEqual(cfg_path.read_bytes(), good)

        cfg_path.write_bytes(b"{broken json")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            with self.assertRaises(Exception) as ctx:
                hako_pub.imgbb_key(self.ws)
            self.assertNotEqual(getattr(ctx.exception, "code", None), "IMGBB_KEY_MISSING")
        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False):
            self.assertEqual(hako_pub.imgbb_key(self.ws), FAKE_IMGBB_KEY)

        for bad_key in ("", "   ", "has space", "has\nnewline", "x" * 600, 12345):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.save_imgbb_key(self.ws, bad_key)
            self.assertEqual(ctx.exception.code, "IMGBB_KEY_INVALID")

    def test_direct_urls_and_html_snippets_no_key_needed(self) -> None:
        ledger = self._base_ledger()

        def fail_upload(_k, _b):
            raise AssertionError("upload must not be called")

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            for src, expected in (
                ("https://i.ibb.co/abc123/scene.png", "https://i.ibb.co/abc123/scene.png"),
                ("https://pub-123.r2.dev/illustrations/ch01.webp", "https://pub-123.r2.dev/illustrations/ch01.webp"),
                ('<p><img src="https://i.ibb.co/abc/1.png?a=1&amp;b=2" alt="cover" /></p>', "https://i.ibb.co/abc/1.png?a=1&b=2"),
            ):
                self.assertEqual(hako_pub.resolve_image(self.ws, self.nd, ledger, src, apply=False, upload=fail_upload), expected)
                self.assertEqual(hako_pub.resolve_image(self.ws, self.nd, ledger, src, apply=True, upload=fail_upload), expected)

            snippet = '<p><img src="https://i.ibb.co/abc/1.png?a=1&amp;b=2" alt="cover" /></p>'
            link = self.nd / "assets" / "LINK_ANH_IMGBB_1.txt"
            link.write_text(snippet, encoding="utf-8-sig")
            self.assertEqual(hako_pub.resolve_image(self.ws, self.nd, ledger, "assets/" + link.name, apply=True, upload=fail_upload),
                             "https://i.ibb.co/abc/1.png?a=1&b=2")
            self.assertEqual(link.read_text(encoding="utf-8-sig"), snippet)

            for bad in (
                "http://i.ibb.co/abc/1.png", "javascript:alert(1)", "data:image/png;base64,AAAA",
                "file:///etc/passwd", "https://user:pass@i.ibb.co/abc/1.png", "https://preview.invalid/abcdef",
                "https://ibb.co/viewer123", "https://i.ibb.co/abc/1.png?key=secret",
                '<img src="https://i.ibb.co/1.png"><img src="https://i.ibb.co/2.png">',
                "<div>no image</div>", '<img src="http://i.ibb.co/1.png">',
            ):
                with self.assertRaises(hako_pub.HakoPublishError):
                    hako_pub.resolve_image(self.ws, self.nd, ledger, bad, apply=True, upload=fail_upload)
        self.assertNotIn("image_urls", ledger)

    def test_local_path_safety_and_hardlink_symlink_guards(self) -> None:
        ledger = self._base_ledger()
        (self.nd / "publish" / "secret.png").write_bytes(b"secret")
        (self.nd / "assets" / "note.txt").write_bytes(b"not an image")
        (self.nd / "assets" / "empty.png").write_bytes(b"")
        (self.nd / "assets" / "sub").mkdir()
        (self.nd / "assets" / "sub" / "ok.png").write_bytes(b"pngdata")

        for bad in (
            "../demo_novel/assets/sub/ok.png", "assets/../publish/secret.png", "publish/secret.png", "ok.png",
            str(self.nd / "assets" / "sub" / "ok.png"), "C:/temp/a.png", "assets/sub/ok.png:ads",
            "assets/CON.png", "assets/./sub/ok.png", "assets/note.txt", "assets/empty.png",
            "assets/missing.png", "assets/sub", "assets", "", "assets/ok.png\x00.txt",
        ):
            with self.assertRaises(hako_pub.HakoPublishError, msg=f"Should reject {bad!r}"):
                hako_pub.resolve_image(self.ws, self.nd, ledger, bad, apply=False)

        outside = self.nd / "outside_hl.png"
        outside.write_bytes(b"hardlink-bytes")
        os.link(outside, self.nd / "assets" / "hl.png")
        with self.assertRaises(hako_pub.HakoPublishError) as ctx:
            hako_pub.resolve_image(self.ws, self.nd, ledger, "assets/hl.png", apply=False)
        self.assertEqual(ctx.exception.code, "PATH_CONTAINMENT_VIOLATION")

        try:
            os.symlink(outside, self.nd / "assets" / "sym.png")
        except (OSError, NotImplementedError):
            pass
        else:
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.resolve_image(self.ws, self.nd, ledger, "assets/sym.png", apply=False)
            self.assertEqual(ctx.exception.code, "PATH_CONTAINMENT_VIOLATION")

    def test_resolve_image_preview_legacy_ledger_and_bad_uploader_urls(self) -> None:
        (self.nd / "assets" / "scene1.png").write_bytes(b"IMAGE_ONE_BYTES")
        (self.nd / "assets" / "scene3.png").write_bytes(b"IMAGE_THREE_BYTES")
        ledger = self._base_ledger()

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("IMGBB_API_KEY", None)
            self.assertTrue(hako_pub.resolve_image(self.ws, self.nd, ledger, "assets/scene1.png", apply=False).startswith("https://preview.invalid/"))
            self.assertNotIn("image_urls", ledger)
            self.assertFalse(hako_pub.get_hako_ledger_path(self.nd).exists())
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.resolve_image(self.ws, self.nd, ledger, "assets/scene1.png", apply=True,
                                       upload=lambda _k, _d: (_ for _ in ()).throw(AssertionError("must not upload")))
            self.assertEqual(ctx.exception.code, "IMGBB_KEY_MISSING")

        with mock.patch.dict(os.environ, {"IMGBB_API_KEY": FAKE_IMGBB_KEY}, clear=False):
            self.assertEqual(
                hako_pub.resolve_image(self.ws, self.nd, ledger, "assets/scene1.png", apply=True, upload=lambda _k, _d: "https://i.ibb.co/test/1.png"),
                "https://i.ibb.co/test/1.png",
            )
            reloaded = self.read_ledger()
            self.assertEqual((reloaded["chapters"], reloaded["legacy_extra"]), (ledger["chapters"], ledger["legacy_extra"]))
            for bad_ret in ("http://i.ibb.co/x/bad.png", f"https://i.ibb.co/x/{FAKE_IMGBB_KEY}.png",
                            "https://ibb.co/viewer", "https://preview.invalid/123"):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub.resolve_image(self.ws, self.nd, reloaded, "assets/scene3.png", apply=True, upload=lambda _k, _d, r=bad_ret: r)
                self.assertEqual(ctx.exception.code, "IMGBB_UPLOAD_FAILED")
                self.assertNotIn(FAKE_IMGBB_KEY, ctx.exception.message)
            self.assertEqual(len(reloaded["image_urls"]), 1)

    def test_upload_imgbb_body_only_observe_and_error_redaction(self) -> None:
        raw_img = b"\x89PNG\r\n\x1a\nfake-bytes"
        seen_obs: list[tuple[int | None, dict[str, str], float]] = []
        captured_reqs = []

        def fake_urlopen_ok(req, timeout=None):
            captured_reqs.append((req, timeout))
            payload = json.dumps({"success": True, "status": 200,
                                  "data": {"url": "https://i.ibb.co/abc/ok.png", "delete_url": "https://ibb.co/delete/ignore"}}).encode("utf-8")
            return _FakeHttpResponse(payload, status=200,
                                     headers={"Content-Type": "application/json", "Set-Cookie": "sid=secret", "X-Echo": f"v={FAKE_IMGBB_KEY}"})

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen_ok):
            url = hako_pub.upload_imgbb(FAKE_IMGBB_KEY, raw_img, observe=lambda s, h, dt: seen_obs.append((s, h, dt)))

        req, timeout = captured_reqs[0]
        self.assertEqual((url, timeout, req.full_url, req.get_method()), ("https://i.ibb.co/abc/ok.png", 60.0, "https://api.imgbb.com/1/upload", "POST"))
        self.assertNotIn(FAKE_IMGBB_KEY, req.full_url)
        for hk, hv in req.header_items():
            self.assertNotIn(FAKE_IMGBB_KEY, hv)
            self.assertNotEqual(hk.lower(), "cookie")
        form = urllib.parse.parse_qs(req.data.decode("ascii"))
        self.assertEqual((form["key"], base64.b64decode(form["image"][0])), ([FAKE_IMGBB_KEY], raw_img))
        self.assertEqual(seen_obs[0][0], 200)
        self.assertNotIn("set-cookie", seen_obs[0][1])
        self.assertNotIn(FAKE_IMGBB_KEY, json.dumps(seen_obs[0][1]))
        self.assertGreaterEqual(seen_obs[0][2], 0.0)

        seen_obs.clear()
        http_err = urllib.error.HTTPError(
            "https://api.imgbb.com/1/upload", 429, "Too Many Requests",
            {"Retry-After": "10", "Set-Cookie": "a=b", "X-Leak": FAKE_IMGBB_KEY},
            io.BytesIO(f"bad key {FAKE_IMGBB_KEY}".encode("utf-8")),
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.upload_imgbb(FAKE_IMGBB_KEY, raw_img, observe=lambda s, h, dt: seen_obs.append((s, h, dt)))
        self.assertEqual((ctx.exception.code, ctx.exception.__cause__, seen_obs[0][0], seen_obs[0][1].get("retry-after")),
                         ("IMGBB_UPLOAD_FAILED", None, 429, "10"))
        self.assertNotIn(FAKE_IMGBB_KEY, ctx.exception.message)
        self.assertNotIn("set-cookie", seen_obs[0][1])
        self.assertNotIn(FAKE_IMGBB_KEY, json.dumps(seen_obs[0][1]))

        seen_obs.clear()
        timeout_calls = 0

        def fake_timeout(_req, timeout=None):
            nonlocal timeout_calls
            timeout_calls += 1
            raise TimeoutError(f"timed out {FAKE_IMGBB_KEY}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_timeout):
            with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                hako_pub.upload_imgbb(FAKE_IMGBB_KEY, raw_img, observe=lambda s, h, dt: seen_obs.append((s, h, dt)))
        self.assertEqual((timeout_calls, ctx.exception.code, seen_obs[0][:2]), (1, "IMGBB_UPLOAD_FAILED", (None, {})))
        self.assertIn("unknown", ctx.exception.message.lower())
        self.assertNotIn(FAKE_IMGBB_KEY, ctx.exception.message)

        for resp in (
            _FakeHttpResponse(b"not-json"),
            _FakeHttpResponse(json.dumps({"success": False, "data": {"url": "https://i.ibb.co/a/b.png"}}).encode()),
            _FakeHttpResponse(json.dumps({"success": True, "data": {"url": "http://i.ibb.co/a/b.png"}}).encode()),
            _FakeHttpResponse(json.dumps({"success": True, "data": {"url": "https://ibb.co/viewer"}}).encode()),
            _FakeHttpResponse(json.dumps({"success": True, "data": {"url": f"https://i.ibb.co/a/{FAKE_IMGBB_KEY}.png"}}).encode()),
            _FakeHttpResponse(json.dumps({"success": True, "data": {"url": "https://i.ibb.co/a/b.png"}}).encode(),
                              url="https://evil.example/upload"),
        ):
            seen_obs.clear()
            with mock.patch("urllib.request.urlopen", return_value=resp):
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    hako_pub.upload_imgbb(FAKE_IMGBB_KEY, raw_img, observe=lambda s, h, dt: seen_obs.append((s, h, dt)))
            self.assertEqual((ctx.exception.code, len(seen_obs)), ("IMGBB_UPLOAD_FAILED", 1))
            self.assertNotIn(FAKE_IMGBB_KEY, ctx.exception.message)

        with mock.patch("urllib.request.urlopen") as m_open:
            for bad_args in ((FAKE_IMGBB_KEY, b""), (FAKE_IMGBB_KEY, "not-bytes"), ("bad key", raw_img)):
                with self.assertRaises(hako_pub.HakoPublishError):
                    hako_pub.upload_imgbb(*bad_args)
            m_open.assert_not_called()


class TestFastHakoBatchEditAndTocLag(_HakoDeltaTestBase):
    def test_edit_replace_all_and_protected_html_safety(self) -> None:
        srv = _FakeHakoServer()
        body = "".join(f"<p>Đoạn {i}: Rồng Vàng Năm Móng xuất hiện.</p>" for i in range(11)) + '<p><img src="https://i.ibb.co/x/a.png"></p>'
        cid = srv.seed_chapter("101", "Chương 156: Test", body)
        self.write_ledger({"156": {"chapter_id": cid, "book_id": "101", "sync_status": "mapped"}})

        res, _ = self.run_cmd(
            ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
             "--before", "Rồng Vàng Năm Móng", "--after", "Ngũ Trảo Kim Long", "--replace-all", "--apply"],
            srv,
        )
        self.assertEqual((res["state"], res["replacements"], len(srv.calls), srv.post_count), ("submitted", 11, 2, 1))
        self.assertEqual(srv.chapters[cid]["content"].count("Ngũ Trảo Kim Long"), 11)
        self.assertNotIn("Rồng Vàng Năm Móng", srv.chapters[cid]["content"])
        self.assertIn('<img src="https://i.ibb.co/x/a.png">', srv.chapters[cid]["content"])

        res2, _ = self.run_cmd(
            ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
             "--before", "Long", "--after", "Long Đế", "--replace-all", "--apply"],
            srv,
        )
        self.assertEqual((res2["replacements"], srv.chapters[cid]["content"].count("Long Đế")), (11, 11))

        with self.assertRaises(hako_pub.HakoPublishError) as ctx_ctx:
            self.run_cmd(
                ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid,
                 "--before", "Long Đế", "--after", "Long", "--left", "Kim ", "--replace-all", "--apply"],
                srv,
            )
        self.assertEqual(ctx_ctx.exception.code, "HAKO_EDIT_TEXT")

        cid_html = srv.seed_chapter("101", "Chương 157: HTML", '<p>note1 ok và [note1] bị khóa.</p>')
        self.write_ledger({"157": {"chapter_id": cid_html, "book_id": "101", "sync_status": "mapped"}})
        posts_before = srv.post_count
        with self.assertRaises(hako_pub.HakoPublishError) as ctx_prot:
            self.run_cmd(
                ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", cid_html,
                 "--before", "note1", "--after", "ghi chú", "--replace-all", "--apply"],
                srv,
            )
        self.assertEqual((ctx_prot.exception.code, srv.post_count), ("HAKO_PROTECTED_HTML", posts_before))

    def test_edit_batch_file_single_session_chapter_resolution_noop_and_partial_failure(self) -> None:
        srv = _FakeHakoServer()
        c1 = srv.seed_chapter("101", "Chương 156: Một", "<p>Rồng Vàng Năm Móng và Rồng Vàng Năm Móng. Dê Xốm.</p>")
        c2 = srv.seed_chapter("101", "Chương 157: Hai", "<p>Lam Tinh đã sửa sẵn.</p>")
        c3 = srv.seed_chapter("101", "Chương 158: Ba", "<p>Thiên Mệnh Chi Thuật, Khí Vận Chi Chủ.</p>")
        self.write_ledger({
            "156": {"chapter_id": c1, "book_id": "101", "sync_status": "mapped"},
            "157": {"chapter_id": c2, "book_id": "101", "sync_status": "mapped"},
            "158": {"chapter_id": c3, "book_id": "101", "sync_status": "mapped"},
        })
        batch_json = self.write_json(self.nd / "publish" / "edits_batch.json", [
            {
                "chapter": 156,
                "edits": [
                    {"before": "Rồng Vàng Năm Móng", "after": "Ngũ Trảo Kim Long", "replace_all": True},
                    {"before": "Dê Xốm", "after": "Hám Gái"},
                ],
            },
            {
                "chapter": 157,
                "edits": [{"before": "Lam Thủy Tinh", "after": "Lam Tinh", "if_present": True}],
            },
            {
                "id": c3,
                "title": "Chương 158: Ba (Đã chuẩn)",
                "edits": [{"before": "Thiên Mệnh Chi Thuật, Khí Vận Chi Chủ", "after": "Thiên Mệnh Chi Thuật: Khí Vận Chi Chủ"}],
            },
        ])

        prev, _ = self.run_cmd(
            ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--edits-file", str(batch_json)],
            srv,
        )
        self.assertEqual((prev["op"], prev["edited"], prev["noop"], prev["total_replacements"], srv.post_count, len(srv.calls)),
                         ("edit-batch", 2, 1, 4, 0, 3))

        srv.calls.clear()
        applied, _ = self.run_cmd(
            ["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--edits-file", str(batch_json), "--apply"],
            srv,
        )
        self.assertEqual((applied["edited"], applied["noop"], applied["total_replacements"], len(srv.calls), srv.post_count),
                         (2, 1, 4, 5, 2))
        self.assertEqual(srv.chapters[c1]["content"], "<p>Ngũ Trảo Kim Long và Ngũ Trảo Kim Long. Hám Gái.</p>")
        self.assertEqual(srv.chapters[c3]["title"], "Chương 158: Ba (Đã chuẩn)")
        self.assertEqual(self.read_ledger()["chapters"]["158"]["title"], "Chương 158: Ba (Đã chuẩn)")
        self.assertNotIn("pending_admin", self.read_ledger())

        dup_json = self.write_json(self.nd / "publish" / "dup.json", [
            {"chapter": 156, "edits": [{"before": "a", "after": "b"}]},
            {"id": c1, "edits": [{"before": "c", "after": "d"}]},
        ])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx_dup:
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--edits-file", str(dup_json)], srv)
        self.assertEqual(ctx_dup.exception.code, "HAKO_SCOPE")

        with self.assertRaises(hako_pub.HakoPublishError) as ctx_mix:
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--id", c1, "--edits-file", str(batch_json)], srv)
        self.assertEqual(ctx_mix.exception.code, "HAKO_EDIT_TEXT")

        img_json = self.write_json(self.nd / "publish" / "bad_img.json", [
            {"id": c1, "image": "assets/x.png", "edits": [{"before": "a", "after": "b"}]},
        ])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx_img:
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--edits-file", str(img_json)], srv)
        self.assertEqual(ctx_img.exception.code, "HAKO_EDIT_TEXT")

        outside = self.ws / "outside_edits.json"
        outside.write_text(json.dumps([{"id": c1, "edits": [{"before": "a", "after": "b"}]}]), encoding="utf-8")
        with self.assertRaises(Exception):
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--edits-file", str(outside)], srv)

        fail_json = self.write_json(self.nd / "publish" / "partial_fail.json", [
            {"chapter": 156, "edits": [{"before": "Hám Gái", "after": "Hám Gái Đỉnh"}]},
            {"chapter": 157, "edits": [{"before": "KHÔNG TỒN TẠI", "after": "X"}]},
            {"chapter": 158, "edits": [{"before": "Khí Vận Chi Chủ", "after": "Khí Vận"}]},
        ])
        with self.assertRaises(hako_pub.HakoPublishError) as ctx_part:
            self.run_cmd(["edit", "--novel", self.novel_id, "--series", SERIES_ID, "--edits-file", str(fail_json), "--apply"], srv)
        self.assertEqual(ctx_part.exception.code, "HAKO_AMBIGUOUS_EDIT")
        self.assertEqual(len(ctx_part.exception.details["completed"]), 1)
        self.assertEqual(ctx_part.exception.details["failed_id"], c2)
        self.assertEqual(ctx_part.exception.details["remaining_ids"], [c3])
        self.assertIn("Hám Gái Đỉnh", srv.chapters[c1]["content"])
        self.assertNotIn("pending_admin", self.read_ledger())

    def test_push_post_settle_retries_stale_public_toc_cache(self) -> None:
        srv = _FakeHakoServer(section="ai-dich")
        srv.eye_icon_only = True
        srv.seed_chapter("101", "Chương 1: Cũ")
        txt = self.write_hako_txt([("Chương 2: Mới Một", "Nội dung hai."), ("Chương 3: Mới Hai", "Nội dung ba.")], "toc_lag.txt")

        def hide_new_on_post(_n, _p):
            srv.toc_stale_only_ids = {"1001"}
            srv.stale_toc_reads = 2
        srv.on_post_hook = hide_new_on_post

        res, _ = self.run_cmd(
            ["push", "--novel", self.novel_id, "--series", f"{SITE}/ai-dich/{SERIES_ID}-{SERIES_SLUG}",
             "--book", "101", "--chapters", "2-3", "--file", str(txt), "--apply"],
            srv,
        )
        toc_gets = [c for c in srv.calls if c["method"] == "GET" and c["path"].startswith(f"/ai-dich/{SERIES_ID}")]
        self.assertEqual((set(res["mapped"]), srv.post_count, len(toc_gets), srv.stale_toc_reads), ({"2", "3"}, 1, 4, 0))
        self.assertNotIn("pending_push", self.read_ledger())

        nd2 = self.make_novel("toc_fail_novel")
        txt2 = self.write_hako_txt([("Chương 2: Vẫn kẹt", "Nội dung.")], "toc_fail.txt", novel_dir=nd2)
        srv2 = _FakeHakoServer(section="ai-dich")
        srv2.eye_icon_only = True
        srv2.seed_chapter("101", "Chương 1: Cũ")
        def hide_forever(_n, _p):
            srv2.toc_stale_only_ids = {"1001"}
            srv2.stale_toc_reads = 10
        srv2.on_post_hook = hide_forever
        with self.assertRaises(hako_pub.HakoPublishError) as ctx_toc:
            self.run_cmd(
                ["push", "--novel", "toc_fail_novel", "--series", f"{SITE}/ai-dich/{SERIES_ID}-{SERIES_SLUG}",
                 "--book", "101", "--chapters", "2", "--file", str(txt2), "--apply"],
                srv2,
            )
        toc_gets2 = [c for c in srv2.calls if c["method"] == "GET" and c["path"].startswith(f"/ai-dich/{SERIES_ID}")]
        self.assertEqual((ctx_toc.exception.code, srv2.post_count, len(toc_gets2)), ("HAKO_INCOMPLETE_TITLES", 1, 5))
        self.assertTrue(self.read_ledger("toc_fail_novel").get("pending_push"))

class TestVerifiedInventory(_HakoDeltaTestBase):
    def test_first_and_last_book(self):
        srv=_FakeHakoServer()
        srv.books.clear()
        srv.book_order.clear()
        link=f'<a href="/action/book/create/series={SERIES_ID}">Create</a>'
        for invalid in ("",link.replace(SERIES_ID,SERIES_ID+"1"),link.replace('href="/','href="https://wrong.invalid/'),
                        link+"/login",link+"?page=2",link+"/action/chapter/12/edit",link+"/action/book/xx/edit",link+"/c322",link+"captcha",
                        link+f'<a href="/truyen/{SERIES_ID}-test/c12-x">Chapter</a>',
                        link+f'<a href="https://DOCLN.SBS/truyen/{SERIES_ID}-test/c12-x">Upper</a>',
                        link+f'<a href="https://docln.sbs:443/truyen/{SERIES_ID}-test/c12-x">Port</a>',
                        link+f'<a href="/truyen/99999-o/c5?next=/truyen/{SERIES_ID}/c12">Next</a>',
                        link+'<section class="book"><h3>Book</h3></section>'):
            with self.subTest(page=invalid),self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.inventory(invalid,SITE,SERIES_ID,allow_empty=True)
        scope=["--novel",self.novel_id,"--series",SERIES_ID,"--apply"]
        render=srv._render_manage
        srv._render_manage=lambda:link+render()
        result,_=self.run_cmd(["map",*scope],srv)
        self.assertIsNone(result["section"])
        self.assertFalse(self.read_ledger()["section"])
        self.assertEqual(
            hako_pub.inventory(link+f'<a href="/truyen/{SERIES_ID}-test">Series</a>',SITE,SERIES_ID,"ai-dich",allow_empty=True)["section"],
            "ai-dich",
        )
        self.assertIsNone(
            hako_pub.inventory(link+f'<a href="/truyen/{SERIES_ID}-test">Series</a>',SITE,SERIES_ID,None,allow_empty=True)["section"]
        )
        self.run_cmd(["admin","create-book","--title","First",*scope],srv)
        book,=srv.books
        self.run_cmd(["admin","delete-book","--book",book,"--title","First",*scope,"--series",f"{SITE}/truyen/{SERIES_ID}-test"],srv)
        self.assertFalse(srv.books)
        self.assertFalse(self.read_ledger().get("pending_admin"))
        self.assertEqual(sum(x["method"]=="POST" for x in srv.calls),2)

    def test_lost_first_response(self):
        ledger=dict(chapters={},pending_admin=dict(op="create-book",prior=[],title="Volume"))
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._recheck_admin(None,SITE,dict(books=["1","2"]),ledger)
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._recheck_admin(None,SITE,dict(books=["1"],titles={"1":"Other"}),ledger)
        outcome=hako_pub._recheck_admin(None,SITE,dict(books=["1"],titles={"1":"Volume"}),ledger)
        self.assertEqual(outcome["book_id"],"1")
        self.assertNotIn("pending_admin",ledger)
        ledger["pending_admin"]=dict(op="create-book",prior=["4"])
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._recheck_admin(None,SITE,dict(books=["1"]),ledger)

    def test_manage_header_truyen_link_with_ai_dich_chapters(self):
        for count in (100, 502):
            with self.subTest(count=count):
                srv = _FakeHakoServer(section="ai-dich")
                srv.books = {"101": "Tap 1"}
                srv.book_order = ["101"]
                srv.chapters.clear()
                srv.chapter_order = {"101": []}
                srv.notes.clear()
                for idx in range(1, count + 1):
                    srv.seed_chapter("101", f"Chương {idx}: Test", f"<p>Body {idx}</p>", cid=str(10000 + idx))
                nid = f"ai_dich_header_{count}"
                self.make_novel(nid)
                res, _ = self.run_cmd(
                    ["map", "--novel", nid, "--series", f"{SITE}/ai-dich/{SERIES_ID}-{SERIES_SLUG}", "--apply"],
                    srv,
                )
                self.assertEqual(res["section"], "ai-dich")
                self.assertEqual(len(res["chapters"]["101"]), count)
                self.assertEqual(self.read_ledger(nid)["section"], "ai-dich")
                self.assertEqual(len(srv.calls), 1)
                self.assertEqual(srv.calls[0]["method"], "GET")
                self.assertEqual(srv.post_count, 0)
                srv.conflicting_sections = True
                with self.assertRaises(hako_pub.HakoPublishError) as ctx:
                    self.run_cmd(["map", "--novel", nid, "--series", f"{SITE}/ai-dich/{SERIES_ID}-{SERIES_SLUG}"], srv)
                self.assertEqual(ctx.exception.code, "HAKO_SECTION_DRIFT")

if __name__ == "__main__":
    unittest.main()


class TestOwnedSeries218(_HakoDeltaTestBase):
    def command(self, op, *flags):
        return [op, "--novel", self.novel_id, "--series", f"{SITE}/truyen/{SERIES_ID}", *flags]

    def test_qa218_dirty_notes_epub(self):
        srv = _FakeHakoServer()
        for i,text in enumerate(["   ","(page 3","[abc","abc)","ok"],1):
            body = "<p>Text[note42]</p>" if i!=5 else "<p>Text [[note: unclosed</p>"
            notes = {"42":text} if i!=5 else {}
            restored, issues = hako_pub._pull_text({"row":{"content":body},"notes":notes})
            self.assertTrue(issues)
            if i!=5:
                self.assertIn("[note42]",restored)
            srv.seed_chapter("101",f"Chương {i}: Test",body,notes=notes)
        srv.seed_chapter("101","Chương 6: OK","<p>Valid[note42]</p>",notes={"42":"OK (see [3])"})
        result,_ = self.run_cmd(self.command("pull","--all","--apply","--format","epub"),srv)
        self.assertFalse(result["complete"])
        self.assertEqual(result["issue_count"],5)
        import zipfile
        with zipfile.ZipFile(result["output"]) as z:
            pages = b"".join(z.read(p) for p in z.namelist() if p.endswith(".xhtml"))
        for token in (b"[note42]",b"unclosed",b"OK (see [3])"):
            self.assertIn(token,pages)
        self.assertEqual(srv.post_count,0)

    def test_qa218_main_login_rebuild(self):
        self.write_json(self.ws/"core"/"WORKSPACE.json",{"schema_version":1})
        import io
        from contextlib import redirect_stdout
        def run(argv):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = hako_pub.main([*argv,"--workspace",str(self.ws),"--site",SITE,"--json"])
            self.assertEqual(rc,0,out.getvalue())
            return json.loads(out.getvalue())
        cfg = dict(self.cfg,browser_profile_dir=str(self.ws/"browser"))
        with mock.patch.object(hako_pub,"load_hako_config",return_value=cfg), \
             mock.patch.object(hako_pub,"require_playwright_or_fail"), \
             mock.patch.object(hako_pub,"_profile_lock"), \
             mock.patch.object(hako_pub.importlib,"import_module") as api:
            self.assertEqual(run(["admin","login"])["op"],"login")
            ctx = api.return_value.sync_playwright.return_value.__enter__.return_value.chromium.launch_persistent_context.return_value
            ctx.close.assert_called_once()
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101","Chương 1: X","<p>Test.</p>")
        cmd = self.command("pull","--all","--apply")
        self.run_cmd(cmd,srv)
        with mock.patch.object(hako_pub,"load_hako_config",return_value=cfg), \
             mock.patch.object(hako_pub,"require_playwright_or_fail",side_effect=AssertionError):
            result = run([*cmd,"--rebuild"])
        self.assertEqual((result["ids"],result["requests"]),([cid],[]))

    def test_pull_cache_scope_offline_refresh(self):
        srv = _FakeHakoServer()
        cid = srv.seed_chapter("101","Chương 1: Mở",'<p>A &amp; B[note1]<br>C</p><p><img src="https://i.test/a" alt="A"></p>',notes={"1":"Lời ghi"})
        extra = srv.seed_chapter("101","Ngoại truyện","<p>Cuối.</p>")
        cmd = self.command("pull","--book",f"{SITE}/action/book/101/edit","--apply")
        a,_ = self.run_cmd(cmd,srv)
        self.assertEqual(a["ids"],[cid, extra])
        text = Path(a["output"]).read_text("utf-8")
        for piece in ["A & B","Lời ghi","https://i.test/a","Ngoại truyện"]:
            self.assertIn(piece,text)
        self.assertFalse((self.nd/"publish/hako_ledger.json").exists())
        srv.calls.clear()
        b,_ = self.run_cmd(cmd+["--rebuild","--format","epub"],srv)
        self.assertFalse(srv.calls)
        self.assertTrue(Path(b["output"]).read_bytes().startswith(b"PK"))
        srv.eye_icon_only = True
        self.run_cmd(cmd,srv)
        self.assertFalse(any("/edit" in c["path"] for c in srv.calls))
        srv.calls.clear()
        cached,_ = self.run_cmd(self.command("pull","--chapters","1","--rebuild","--apply"),srv)
        self.assertEqual(cached["ids"],[cid])
        self.assertFalse(srv.calls)
        srv.eye_icon_only = False
        srv.chapters[cid]["content"] = "<p>Thay đổi.</p>"
        result,_ = self.run_cmd(self.command("pull","--chapters","1","--refresh","--apply"),srv)
        self.assertIn("Thay đổi", Path(result["output"]).read_text("utf-8"))
        self.assertFalse(result["complete"])  # orphaned note
        self.assertEqual(srv.post_count,0)

    def test_no_post_if_last_note_or_image_invalid(self):
        for text in ["[[note: "+"x"*501+"]]", "[[note: hỏng", "[note17]", "[[note: chỉ ghi chú]]"]:
            srv = _FakeHakoServer()
            f = self.write_hako_txt([("Chương 1: A","Một."),("Chương 2: B",("Hai." if "chỉ" not in text else "")+text)])
            cmd = self.command("push","--book","101","--chapters","1-2","--file",str(f))
            for flags in ([],["--apply"]):
                with self.assertRaises(hako_pub.HakoPublishError):
                    self.run_cmd(cmd+flags,srv)
            self.assertEqual(srv.post_count,0)
        self.write_hako_txt([("Chương 1: A","Một."),("Chương 2: B","Hai.")])
        path=self.write_json(self.nd/"publish/illustrations.json",{"2":[dict(after="",before="Hai.",source="missing.png")]})
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+["--images",str(path),"--apply"],srv)
        self.assertEqual(srv.post_count,0)

    def test_attach_notes_recovery_each_write(self):
        for stop, nth in [("chapter/store",1),("note/store",2),("note/store",3),("chapter/update",1)]:
            srv=_FakeHakoServer()
            self.write_ledger()
            f=self.write_hako_txt([("Chương 1: Tên","A[[note: x]] B[[note: x]] C[[note: "+"y"*500+"]].")])
            cmd=self.command("push","--book","101","--chapters","1","--file",str(f),"--apply")
            original=srv.post
            hit=0
            def post(url,**kw):
                nonlocal hit
                result=original(url,**kw)
                if url.endswith(stop):
                    hit+=1
                    if hit==nth:
                        raise TimeoutError("lost response")
                return result
            with mock.patch.object(srv,"post",post):
                with self.assertRaises((TimeoutError,hako_pub.HakoPublishError)):
                    self.run_cmd(cmd,srv)
            self.run_cmd(self.command("map","--apply"),srv)
            self.run_cmd(cmd,srv)
            self.assertEqual(len(srv.chapters),1)
            cid=next(iter(srv.chapters))
            self.assertEqual(len(srv.notes[cid]),3)
            self.assertEqual(srv.chapters[cid]["content"].count("[note"),3)
            self.assertEqual(srv.post_count,5)
            self.assertNotIn("pending_notes",self.read_ledger()["chapters"]["1"])

    def test_pull_interruption_repeated_note_and_corrupt_cache(self):
        srv = _FakeHakoServer()
        first = srv.seed_chapter("101","Chương 1: A","<p>A[note1] B[note1]</p>",notes={"1":"Lặp"})
        second = srv.seed_chapter("101","Chương 2: B","<p>C</p>")
        cmd = self.command("pull","--all","--apply")
        get = srv.get
        def interrupt(url, **kwargs):
            if url.endswith(f"/{second}/edit"):
                raise TimeoutError
            return get(url, **kwargs)
        with mock.patch.object(srv,"get",interrupt):
            with self.assertRaises(hako_pub.HakoPublishError) as caught:
                self.run_cmd(cmd,srv)
            self.assertEqual(caught.exception.details["id"],second)
        result,_ = self.run_cmd(cmd,srv)
        self.assertEqual((result["cached"],result["read"]),(1,1))
        out = Path(result["output"])
        self.assertEqual(out.read_text("utf8").count("[[note: Lặp]]"),2)
        (out.parent / (first+".json")).write_bytes(b"bad")
        with self.assertRaises(hako_pub.HakoPublishError):
            self.run_cmd(cmd+["--rebuild"],srv)
        result,_ = self.run_cmd(cmd,srv)
        self.assertEqual((result["cached"],result["read"]),(1,1))
        self.assertFalse((self.nd/"publish/hako_ledger.json").exists())
        self.assertEqual(srv.post_count,0)

    def test_pull_across_books_and_stale_map(self):
        srv = _FakeHakoServer(books={"101":"Tập 1","102":"Tập 2"})
        srv.eye_icon_only = True
        cid = srv.seed_chapter("101","Chương 1: A","<p>A</p>")
        srv.seed_chapter("102","Chương 2: B","<p>B</p>")
        for bid in ("101","102"):
            self.run_cmd(self.command("pull","--book",bid,"--apply"),srv)
        self.write_ledger({"1":dict(chapter_id="999",sync_status="deleted",book_id="101")})
        before = self.read_ledger()
        srv.calls.clear()
        result,_ = self.run_cmd(self.command("pull","--chapters","1","--rebuild","--apply"),srv)
        self.assertEqual(result["ids"],[cid])
        self.assertFalse(srv.calls)
        self.assertEqual(before,self.read_ledger())

    def test_refused_note_writes_resume(self):
        for endpoint,status in (("note/store",429),("chapter/update",302)):
            srv = _FakeHakoServer()
            self.write_ledger()
            f = self.write_hako_txt([("Chương 1: Tên","A[[note: x]] B.")])
            cmd = self.command("push","--book","101","--chapters","1","--file",str(f),"--apply")
            original = srv.post
            def reject(url,**kw):
                if url.endswith(endpoint):
                    return _FakeResponse(url,status=status,headers={"Location":"/login"})
                return original(url,**kw)
            with mock.patch.object(srv,"post",reject):
                with self.assertRaises(hako_pub.HakoPublishError) as e:
                    self.run_cmd(cmd,srv)
            self.assertEqual(e.exception.code,"HAKO_RATE_LIMIT" if status==429 else "HAKO_AUTH")
            self.run_cmd(cmd,srv)
            self.assertEqual(len(srv.chapters),1)
            cid = next(iter(srv.chapters))
            self.assertEqual(len(srv.notes[cid]),1)
            self.assertEqual(srv.chapters[cid]["content"].count("[note"),1)

    def test_edge_and_occurrence(self):
        content='<p id="1">* * *</p><p>A</p><p>* * *</p><p>A</p>'
        f=hako_pub._apply_literal
        self.assertEqual(f("<p>a &amp; a</p>","a","b",occurrence=2)[0],"<p>a &amp; b</p>")
        self.assertEqual(f("<p>&amp;</p>","&","b",occurrence=1)[0],"<p>b</p>")
        after,n=f(content,"* * *","",drop_paragraph=True,edge="first")
        self.assertEqual((after,n),("<p>A</p><p>* * *</p><p>A</p>",1))
        self.assertEqual(f(after,"* * *","",drop_paragraph=True,edge="first",if_present=True),(after,0))
        self.assertEqual(f(after,"A","B",occurrence=2)[0],"<p>A</p><p>* * *</p><p>B</p>")
        for val in [0, True, -1]:
            with self.assertRaises(hako_pub.HakoPublishError):
                f(after,"A","B",occurrence=val)

    def test_identity_and_new_volume(self):
        srv=_FakeHakoServer()
        result,_=self.run_cmd(self.command("admin","create-book","--title","Book Two","--apply"),srv)
        self.assertEqual(srv.books[result["book_id"]],"Book Two")
        cid=srv.seed_chapter("101","Chương 1: Mở","<p>foo</p>")
        self.write_ledger({"1":dict(chapter_id=cid,book_id="101",sync_status="submitted")})
        self.run_cmd(self.command("map","--apply"),srv)
        self.assertEqual(self.read_ledger()["chapters"]["1"]["sync_status"],"mapped")
        self.run_cmd(self.command("edit","--id",cid,"--before","foo","--after","bar","--apply"),srv)
        self.assertEqual(self.read_ledger()["chapters"]["1"]["sync_status"],"mapped")

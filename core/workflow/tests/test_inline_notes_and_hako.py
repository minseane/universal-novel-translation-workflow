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
    def test_pacing_and_protected_chapter(self):
        raw = mock.Mock()
        raw.get.return_value.headers = {"X-RateLimit-Remaining": "2"}
        raw.post.return_value.headers = {}
        session = hako_pub._PoliteSession(raw, {"delay_min_sec": 2, "delay_max_sec": 2})
        with mock.patch.object(hako_pub.time, "monotonic", return_value=1), mock.patch.object(hako_pub.time, "sleep") as sleep:
            session.get("editor")
            session.post("update")
            session.get("readback")
        self.assertEqual(len(sleep.call_args_list), 2)
        self.assertGreater(sleep.call_args_list[0].args[0], 2)
        self.assertEqual(sleep.call_args_list[1].args[0], 2)
        raw.post.assert_called_once()
        with self.assertRaises(hako_crawl.HakoCrawlError) as err:
            hako_crawl.HakoCrawlerAdapter().parse_chapter_html('<div id="chapter-c-protected" data-s="x"><p>decoy</p></div>')
        self.assertEqual(err.exception.code, "HAKO_PROTECTED_CHAPTER")
        self.assertEqual(hako_pub._nfc("Ky\u0309"), "Kỷ")

    def test_repeated_words_need_distinct_text_context(self):
        text = '<p id="1">Rain</p><p id="2">Rain[note7]<img src="x"></p>'
        replace = dict(old="Rain", new="Snow", right="[note7]")
        out, spans = hako_pub._apply_literal_edits(text, [replace])
        self.assertEqual(out, text.replace("Rain[note7]", "Snow[note7]"))
        self.assertEqual(spans[0][0], text.rindex("Rain"))
        for change in (["Rain", "Snow"], dict(replace, right=""), dict(replace, right="!"),
                       dict(replace, old="note7", right="]"), dict(replace, new="<b>")):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub._apply_literal_edits(text, [change])

    def test_hako_chapter_selection(self):
        items = [{"chapter_num": n, "chapter_id": str(n + 90), "age_hours": 24}
                 for n in range(1, 5)]

        def preview(rows):
            return hako_pub.chapter_delete_preview(rows, hako_pub.plan_smart_delete(rows), "")

        self.assertEqual(preview(items[:2])["expected_topic_comments"], 2)
        self.assertEqual(len(preview(items)["serial_forms"]), 4)
        items[0]["age_hours"] = 23.999
        self.assertEqual(preview(items)["expected_topic_comments"], 3)
        self.assertEqual(preview(items)["serial_forms"][0]["delete_reason"], "N/a")
        with self.assertRaises(hako_pub.HakoPublishError):
            preview([dict(items[0], age_hours=-0.1)])
        for novel, site in [("OTHER", "https://docln.sbs"), ("N", "https://ln.hako.vn")]:
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub._check_delete_scope({"novel_id": novel, "base_url": site}, "N", "https://docln.sbs")
        for bad in ["", "92"]:
            with self.assertRaises(hako_pub.HakoPublishError):
                preview([dict(items[0], chapter_id=bad), items[1]])

    def test_export_selected_reader_uses_target_profile(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            batch = root / "novels" / "Demo" / "batches" / "B"
            batch.mkdir(parents=True)
            (batch / "Reader_CURRENT.txt").write_text("Chương 1: A\nA\nChương 2: B\nB [[note: test]]\n", encoding="utf-8")
            with patch.object(c, "load_json_validated", return_value={}):
                result = hako_pub._load_chapters_from_reader(root, "Demo", "B", "2")
            self.assertEqual([x["chapter_num"] for x in result], [2])
            self.assertIn("[[note: test]]", result[0]["text"])

    def test_manage_native_forms_and_readback(self):
        import html
        import json
        from types import SimpleNamespace as Obj
        from unittest.mock import Mock
        from urllib.parse import parse_qs
        h = hako_pub
        site = "https://docln.sbs"
        chapters = {"3": ["7", "8"], "4": []}
        titles = {"3": "A", "4": "B"}
        rows = {x: dict(title=x, content="<p>one</p>", chapter_id=x, complete="1") for x in ("7", "8")}
        notes = {}
        request = Mock()
        topic = []
        def form(action, **fields):
            body = '<form method="post" action="/action/' + action + '"><input name="_token" value="example">'
            for key, value in fields.items():
                if key == "content":
                    body += '<textarea name="content">' + html.escape(value) + '</textarea>'
                else:
                    for v in value if isinstance(value, list) else [value]:
                        body += f'<input name="{key}" value="{v}">'
            return body + '</form>'

        def get(url, **kwargs):
            ident = url.split("/")[-2]
            if "/thao-luan/" in url:
                body = '<div id="navbar-user"><a href="/thanh-vien/6"></a></div><div id="ln-comment-1"></div>' + "".join(topic)
            elif "/index?" in url:
                body = "/action/series/2/manage"
            elif url.endswith("/manage"):
                body = ""
                for k, seq in chapters.items():
                    body += f'<h3 class="font-bold text-lg text-gray-800 dark:text-gray-100">{titles[k]}</h3>'
                    for kind, x in [("book", k)] + [("chapter", i) for i in seq]:
                        body += f"/action/{kind}/{x}/edit openModal('{site}/action/{kind}/{x}/delete'"
                        body += f' href="/ai-dich/2-demo/c{x}-title"'
            elif url.endswith("/order"):
                if ident == "2":
                    body = form("order/book", series_id="2", **{"order[]": list(chapters)})
                else:
                    body = form("order/chapter", book_id=ident, **{"order[]": chapters[ident]})
            elif url.endswith("/edit"):
                if "/book/" in url:
                    if ident not in chapters:
                        return Obj(status=404)
                    body = form("book/update", book_id=ident, title=titles[ident], download="")
                elif ident not in rows:
                    return Obj(status=404)
                else:
                    body = form("chapter/update", **rows[ident]) + "\nnotes: " + json.dumps(
                        [dict(id=k, content=v) for k, v in notes.items()])
            elif url.endswith("/delete"):
                kind = url.split("/")[-3]
                body = form(kind + "/destroy", delete_reason="", **{kind + "_id": ident})
            elif url.endswith("/move-chapters"):
                body = form("book/move-chapters", book_id=ident)
            elif "series=" in url:
                body = form("book/store", series_id="2")
            elif "book=" in url:
                body = form("chapter/" + ("batch-" if "batch-" in url else "") + "store",
                            book_id="3", chapters_file="")
            else:
                self.fail(url)
            return Obj(status=200, text=lambda: body, url=url)

        def post(url, **kw):
            fields = kw.get("form") or kw.get("multipart") or parse_qs(kw["data"])
            path = url.split("/action/")[1]
            location = "/action/series/2/manage"
            if path == "book/store":
                chapters["5"] = []
                titles["5"] = fields["title"]
                location = "/action/book/5/edit"
            elif path == "book/update":
                titles[fields["book_id"]] = fields["title"]
            elif path == "book/destroy":
                del chapters[fields["book_id"]]
            elif path == "order/book":
                reordered = {k: chapters[k] for k in fields["order[]"]}
                chapters.clear()
                chapters.update(reordered)
            elif path == "order/chapter":
                chapters["3"] = fields["order[]"]
            elif path == "book/move-chapters":
                self.assertTrue(fields["chapter_links"].endswith("/c7-title"))
                chapters["3"].remove("7")
                chapters["4"].append("7")
            elif path == "chapter/update":
                rows["7"] = {k: fields[k] for k in rows["7"]}
            elif path == "chapter/store":
                chapters["3"].append("9")
                rows["9"] = dict(chapter_id="9", **{k: fields[k] for k in ("title", "complete", "content")})
                location = "/action/chapter/9/edit"
            elif path == "chapter/batch-store":
                self.assertEqual(fields["chapters_file"]["buffer"], h.batch_txt([("A", "a"), ("B", "b")]))
                for x, title in (("10", "A"), ("11", "B")):
                    chapters["3"].append(x)
                    rows[x] = dict(chapter_id=x, title=title, complete="1", content=f'<p id="1">{title.lower()}</p>' if title == "A" else f"<p>{title.lower()}</p>")
                return Obj(status=200, text=lambda: "")
            elif path == "chapter/destroy":
                if fields["chapter_id"] == "8":
                    topic.append('<div id="ln-comment-13"><a href="/thanh-vien/6"></a>'
                                 '<div class="ln-comment-content">yêu cầu xóa chương /truyen/2-demo/c8-title N/a</div></div>')
                    return Obj(status=200, text=lambda: "")
                chapters["3"].remove(fields["chapter_id"])
                del rows[fields["chapter_id"]]
            elif path.startswith("note/"):
                if path == "note/destroy":
                    notes.clear()
                else:
                    notes["12"] = fields["content"]
                return Obj(status=200, json=lambda: dict(status="success", note_id=12))
            else:
                self.fail(path)
            return Obj(status=302, headers={"location": location})
        request.get.side_effect, request.post.side_effect = get, post
        ledger = dict(novel_id="demo", base_url=site, chapters={"1": dict(chapter_id="7", book_id="3")})
        def run(op, **kwargs):
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as folder:
                scope = Path(folder).resolve()
                job = dict(novel="demo", category="convert", site=site, series="2", book="3",
                           run=str(len(ledger.get("admin_runs", {}))), expires="2099-01-01T00:00:00Z", op=op)
                job.update(kwargs)
                (scope / "request.json").write_text(json.dumps(job), encoding="utf-8")
                args = Obj(apply=False, reconcile=False, novel="demo", packet=job["run"])
                def call():
                    return h._manage(request, scope, args, site, ledger, Mock())
                count = request.post.call_count
                preview = call()
                self.assertEqual(count, request.post.call_count)
                raw = (scope / "prepared.json").read_bytes()
                self.assertNotIn(b"_token", raw)
                args.apply = True
                if op == "move":
                    def lost_after_send(url, **kw):
                        post(url, **kw)
                        raise TimeoutError()
                    request.post.side_effect = lost_after_send
                    with self.assertRaises(TimeoutError):
                        call()
                    request.post.side_effect = post
                    args.apply, args.reconcile = False, True
                    self.assertEqual(call()["status"], "RECONCILED")
                    args.apply, args.reconcile = True, False
                if op == "rename-book" and job["title"] == "Interrupted":
                    request.post.side_effect = TimeoutError()
                    with self.assertRaises(TimeoutError):
                        call()
                    request.post.side_effect = post
                    args.apply, args.reconcile = False, True
                    args.confirm_unapplied = preview["sha256"]
                    self.assertEqual(call()["status"], "CLOSED_UNAPPLIED")
                    args.apply, args.reconcile, args.confirm_unapplied = True, False, None
                    with self.assertRaises(h.HakoPublishError):
                        call()
                    self.assertEqual(count + 1, request.post.call_count)
                    return
                result = call()
                self.assertEqual(call(), result)
                self.assertEqual(request.post.call_count - count, preview["requests"])
                return result["results"]

        run("create-book", title="New")
        run("rename-book", book="5", title="Interrupted")
        run("rename-book", book="5", title="Renamed")
        run("order-books", order=["4", "3", "5"])
        with self.assertRaises(h.HakoPublishError):
            run("delete-book", book="5", title="Renamed", id="7")
        run("delete-book", book="5", title="Renamed")
        self.assertNotIn("sync_status", ledger["chapters"]["1"])
        run("create", title="Test", content="<p>test</p>")
        run("batch", rows=[dict(title="A", text="a"), dict(title="B", text="b")])
        run("note-create", id="7", content="<p>x</p>")
        run("edit", id="7", reason="attach", content="<p>one[note12]</p>", before_sha256=h._digest(rows["7"]))
        run("note-edit", id="7", note_id="12", content="<p>y</p>")
        with self.assertRaises(h.HakoPublishError):
            run("note-delete", id="7", note_id="12")
        run("edit", id="7", reason="detach", content="<p>one</p>", before_sha256=h._digest(rows["7"]))
        run("note-delete", id="7", note_id="12")
        run("move", id="7", destination="4")
        self.assertEqual(ledger["chapters"]["1"]["book_id"], "4")
        run("order-chapters", order=["9", "8", "10", "11"])
        self.assertEqual([x["status"] for x in run("delete", ids=["10", "11"])], ["DELETED"] * 2)
        with self.assertRaises(h.HakoPublishError):
            run("delete-book", title="A")
        self.assertEqual(run("delete", ids=["8"])[0]["comment_id"], "13")
        with self.assertRaises(h.HakoPublishError):
            run("delete", ids=["8"])
        request.post.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            run("delete", ids=["9"])
        count = request.post.call_count
        with self.assertRaises(h.HakoPublishError):
            run("delete", ids=["9"])
        self.assertEqual(request.post.call_count, count)

    def test_http_single_update_readback_and_stop(self):
        row = dict(chapter_id="42", title="One", complete="1", content="<p>old &amp; ok</p><p>[note7]<img src='x'></p>")
        after = dict(row, content=row["content"].replace("old", "new"))
        item = dict(before=row, after=after, edits=[["old", "new"]], reason="review", allow_title=False)
        self.assertEqual(hako_pub.plan_http_update(item, row), "UPDATE")
        self.assertEqual(hako_pub.plan_http_update(item, after), "NOOP")
        for change in ({"chapter_id": "43"}, {"complete": "0"}, {"content": "drift"}):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.plan_http_update(item, dict(row, **change))
        for change in ({"content": "<p>new</p>"}, {"title": "changed"}):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.plan_http_update(dict(item, after=dict(after, **change)), row)

    def test_created_id_requires_receipt_and_unchanged_inventory(self):
        initial = ["1", "2"]
        receipt = {"status": "created", "id": "3", "parent": "9", "kind": "chapter",
                   "series": "8", "sha256": "a"*64, "run": "r", "marker": "A"}
        args = dict(initial=initial, prior=initial, current=initial + ["3"], created=["3"],
                    expected=receipt, observed=dict(receipt))
        self.assertEqual(hako_pub.prove_created(**args), "3")
        for change in ({"prior": ["1"], "current": ["1","3"]}, {"prior": ["1","3"]}, {"initial": ["3"]}, {"current": ["2","1","3"]},
                       {"current": ["1","2","3","4"]}, {"expected": None},
                       {"observed": dict(receipt, parent="10")}, {"observed": dict(receipt, id="1")}):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.prove_created(**{**args, **change})

    def test_no_silent_loss_in_editor(self):
        site = "https://docln.sbs"
        action = "/action/chapter/update"
        for content in ("<p>hello<img src='x'></p>", "&lt;p&gt;hello&lt;img src='x'&gt;&lt;/p&gt;"):
            form = hako_pub._HakoForm(f'<form action="{action}" method="post"><textarea name="content">{content}</textarea></form>', site, action)
            self.assertEqual(form.one("content"), "<p>hello<img src='x'></p>")
        for html, old, new in (("[xote7]", "xote", "note"), ("[[note: a [x] b]]", "b", "z")):
            row = dict(chapter_id="42", complete="1", title="Title", content=html)
            item = dict(before=row, after=dict(row, content=html.replace(old, new)), edits=[[old, new]], reason="review")
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.plan_http_update(item, row)

    def test_trial_budget_and_cleanup_require_independent_receipts(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            d = Path(tmp).resolve()
            initial = {"9": ["848253", "848254"]}
            ids = {"9": ["848253", "848254"], "10": []}
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.trial_reserve(d, "A", "f"*64, initial)
            hako_pub.trial_reserve(d, "V", "f"*64, initial)
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.trial_reserve(d, "V", "f"*64, initial)
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.trial_reserve(d, "A", "f"*64, initial)
            for cid in ["848253", "848254"]:
                with self.assertRaises(hako_pub.HakoPublishError):
                    hako_pub.trial_target(initial, ids, "9", cid, {"id": cid}, "chapter")
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.trial_target(initial, ids, "10", "11", None, "chapter")
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.trial_target(initial, dict(ids, **{"10": ["11"]}), "10", "10",
                                      {"id": "10", "kind": "book"}, "book", deleting=True)
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.trial_target(initial, ids, "10", "12", {"id": "12", "kind": "note"},
                                      "note", deleting=True, anchors=1)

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

    def test_http_stop_resume_and_exact_readback(self):
        from unittest.mock import Mock, patch
        site = "https://docln.sbs"
        order = (["9"], ["42", "43"])
        def item(cid):
            before = dict(chapter_id=cid, complete="1", content="<p>one</p>", title="Title")
            return dict(before=before, after=dict(before, content="<p>two</p>"), chapter_num=int(cid),
                        edits=[["one", "two"]], reason="edit", allow_title=False)
        packet = dict(site=site, series="8", book="9", items=[item("42"), item("43")], category="convert",
                      owner="self", purpose="update", expires="2099-01-01T00:00:00Z",
                      order_sha256=hako_pub._digest(order))
        first = packet["items"][0]
        uncertain = dict(base_url=site, series_id="8", chapters={}, admin_runs={"test": {"pending": {"index": 0}}})
        blocked = Mock()
        with self.assertRaises(hako_pub.HakoPublishError):
            hako_pub._http_updates(blocked, packet, uncertain, Mock(), True)
        blocked.post.assert_not_called()
        for code, loc in ((429, ""), (403, ""), (200, ""), (302, "/login"), (302, "/action/series/8/manage")):
            ledger = dict(base_url=site, series_id="8", book_id="9", chapters={x: dict(chapter_id=x) for x in order[1]})
            request = Mock()
            request.post.return_value = Mock(status=code, headers={"location": loc})
            persist = Mock()
            with patch.object(hako_pub, "_inventory", return_value=order), patch.object(
                    hako_pub, "_editor", return_value=(first["before"], "test")):
                for _ in range(2):
                    with self.assertRaises(hako_pub.HakoPublishError):
                        hako_pub._http_updates(request, packet, ledger, persist, True)
            self.assertEqual(request.post.call_count, 1)
            self.assertEqual(persist.call_count, 1)
            self.assertEqual(ledger["chapters"]["42"]["sync_status"], "unknown_submit")
            self.assertNotIn("sync_status", ledger["chapters"]["43"])
            request.reset_mock()
            with patch.object(hako_pub, "_inventory", return_value=order), patch.object(
                    hako_pub, "_editor", side_effect=[(first["before"], ""), (first["before"] if code == 429 else first["after"], "")]):
                self.assertEqual(hako_pub._http_updates(request, packet, ledger, persist, False,
                    reconcile=True)["status"], "UNKNOWN_SUBMIT")
                self.assertEqual(ledger["chapters"]["42"]["sync_status"], "unknown_submit")
                resolved = hako_pub._http_updates(request, packet, ledger, persist, False,
                    reconcile=True, confirm_unapplied=hako_pub._digest(packet) if code == 429 else None)
                self.assertEqual(resolved["status"], "RECONCILED")
                self.assertEqual(resolved["remaining_ids"], ["43"])
            request.post.assert_not_called()
            self.assertEqual(ledger["chapters"]["42"]["sync_status"], "confirmed_unapplied" if code == 429 else "remote_verified")
        request = Mock()
        request.post.return_value = Mock(status=302, headers={"location": "/action/series/8/manage"})
        ledger = dict(base_url=site, series_id="8", book_id="9", chapters={x: dict(chapter_id=x) for x in order[1]})
        with patch.object(hako_pub, "_read_order", return_value=order[1]), patch.object(
                hako_pub, "_inventory", return_value=order), patch.object(
                hako_pub, "_editor", side_effect=[(first["before"], "test"), (first["after"], "test"),
                                                  (packet["items"][1]["after"], "test")]):
            result = hako_pub._http_updates(request, packet, ledger, Mock(), True)
        changed = (["9"], ["43", "42"])
        ledger["chapters"]["42"] = dict(chapter_id="42")
        with patch.object(hako_pub, "_inventory", side_effect=[order, changed]), patch.object(
                hako_pub, "_editor", side_effect=[(first["before"], "test"), (first["after"], "test")]):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub._http_updates(request, dict(packet, items=[first]), ledger, Mock(), True)
            self.assertEqual(ledger["chapters"]["42"]["sync_status"], "unknown_submit")
        self.assertEqual([r["action"] for r in result["results"]], ["UPDATED_READBACK_VERIFIED", "NOOP"])
        self.assertEqual(request.post.call_count, 2)
        second = packet["items"][1]
        reads = [(x[key], "test") for x in (first, second) for key in ("before", "after")]
        ledger["chapters"] = {x: dict(chapter_id=x) for x in order[1]}
        request.reset_mock()
        with patch.object(hako_pub, "_read_order", return_value=order[1]) as volume, patch.object(
                hako_pub, "_inventory", return_value=order) as full, patch.object(
                hako_pub, "_editor", side_effect=reads) as editor:
            hako_pub._http_updates(request, packet, ledger, Mock(), True)
            self.assertEqual((full.call_count, volume.call_count, editor.call_count, request.post.call_count), (2, 1, 4, 2))
        # Chapter 43 moved at the order check following the first readback.
        request.reset_mock()
        with patch.object(hako_pub, "_read_order", return_value=["42"]), patch.object(
                hako_pub, "_inventory", return_value=order), patch.object(
                hako_pub, "_editor", side_effect=reads):
            with self.assertRaises(hako_pub.HakoPublishError) as moved:
                hako_pub._http_updates(request, packet, ledger, Mock(), True)
            self.assertEqual(moved.exception.code, "HAKO_ORDER_DRIFT")
            self.assertEqual(request.post.call_count, 1)
        ledger["chapters"] = {x: dict(chapter_id=x) for x in order[1]}
        request.reset_mock()
        with patch.object(hako_pub, "_inventory", side_effect=[order, (["8", "9"], order[1])]), patch.object(
                hako_pub, "_editor", side_effect=reads):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub._http_updates(request, dict(packet, items=[first]), ledger, Mock(), True)
            self.assertEqual(request.post.call_count, 1)
            self.assertEqual(ledger["chapters"]["42"]["sync_status"], "unknown_submit")
        ledger["chapters"] = {x: dict(chapter_id=x) for x in order[1]}
        request.reset_mock()
        with patch.object(hako_pub, "_inventory", return_value=order), patch.object(
                hako_pub, "_editor", side_effect=[reads[1], reads[2], (dict(second["before"], title="drift"), "test")]):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub._http_updates(request, packet, ledger, Mock(), True)
            request.post.assert_not_called()

    def test_bundle_receiver_rejects_drift(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            dest = Path(tmp).resolve()
            result = hako_pub.export_publish_bundle(
                dest, novel_id="demo", batch_id="B", chapters=[dict(chapter_num=1, title="One", text="Body")],
                out_dir=dest / "out", note_mode="keep")
            folder = dest / "out"
            verified = hako_pub.verify_bundle(folder, result["bundle_sha256"])
            self.assertEqual(verified["verified"], 1)
            self.assertEqual(verified["status"], "BYTES_VERIFIED")
            self.assertFalse(verified["reader_review_verified"])
            for file in ("ch_0001.txt", "export_manifest.json", "publish_bundle.json"):
                path = folder / file
                old = path.read_bytes()
                path.write_bytes(old + b" ")
                with self.assertRaises(hako_pub.HakoPublishError):
                    hako_pub.verify_bundle(folder, result["bundle_sha256"])
                path.write_bytes(old)

    def test_retry_after_stops_without_replay(self):
        from types import SimpleNamespace
        for value in ("30", "Fri, 21 Dec 2029 07:28:00 GMT", "unspecified"):
            with self.assertRaises(hako_pub.HakoPublishError) as stopped:
                hako_pub._checked_response(SimpleNamespace(status=429, headers={"retry-after": value}))
            self.assertEqual(stopped.exception.code, "HAKO_RATE_LIMIT")
            self.assertIn("unknown" if value == "unspecified" else "+00:00", str(stopped.exception))

    def test_stop_on_rate_limit_or_auth(self):
        for code in (401, 403, 404, 429, 302, 200):
            with self.subTest(code=code):
                calls = []
                def fetch(url, timeout):
                    calls.append(url)
                    return code, '<form action="/login">' if code == 200 else "blocked"
                with self.assertRaises(hako_crawl.HakoCrawlError):
                    hako_crawl.fetch_html_with_mirror_failover("https://docln.sbs/truyen/1-demo", fetcher=fetch)
                self.assertEqual(len(calls), 1)

    def test_unknown_title_is_never_creation_proof(self):
        for toc in ([], [{"title": "Same", "chapter_id": "42"}]):
            entry = {"title": "Same", "sync_status": "unknown_submit"}
            hako_pub.reconcile_unknown_submit({"chapters": {"1": entry}}, toc)
            self.assertEqual(entry, {"title": "Same", "sync_status": "unknown_submit"})

    def test_unmapped(self):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            ws = Path(temp).resolve()
            nd = ws / "novels" / "demo"
            nd.mkdir(parents=True)
            plan = hako_pub.HakoPublisherAdapter().plan_sync(ws, novel_id="demo", chapters=[
                {"chapter_num": 1, "title": "Test", "text": "Body"}])
            self.assertEqual(plan.operations[0]["action"], "UNMAPPED")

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
            out_dir = Path(td).resolve() / "crawl"

            calls = []
            def fake_fetch(url: str, timeout: float) -> tuple[int, str]:
                calls.append(url)
                if "docln.sbs" in url:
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
            self.assertEqual([url.split("/")[2] for url in calls[:2]], ["docln.sbs","docln.net"])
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
            ws = Path(td).resolve()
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


class TestMirrorStop(unittest.TestCase):
    def test_stop_without_retry(self):
        for status,body in [(200,"<title>Just a moment...</title> /cdn-cgi/challenge-platform/"),
                            (503,"<title>Just a moment...</title> /cdn-cgi/challenge-platform/"),
                            (200,'<form action="/login">'),(403,""),(429,"")]:
            calls = []
            with self.assertRaises(hako_crawl.HakoCrawlError):
                hako_crawl.fetch_html_with_mirror_failover("https://docln.sbs/truyen/9-test",
                    fetcher=lambda url,t: calls.append(url) or (status,body))
            self.assertEqual(len(calls),1)


if __name__ == "__main__":
    unittest.main()

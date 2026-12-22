"""Offline unit tests for Hako remote edit delta, surgical undo, pending/reconcile, cleanup & real egress consent."""

from __future__ import annotations

import ast
import hashlib
import html
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj
from unittest.mock import Mock
from urllib.parse import parse_qs

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.publishers import base as pub_base  # noqa: E402
from core.workflow.publishers import hako as hako_pub  # noqa: E402

SITE = "https://docln.sbs"
FUTURE_EXPIRY = "2099-01-01T00:00:00+00:00"



class _FakeHakoServer:
    """In-memory fake Hako HTTP surface supporting forms, editor HTML, notes, order, delete, and failure injection."""

    def __init__(self, *, series_id: str = "8", books: dict[str, list[str]], titles: dict[str, str], rows: dict[str, dict[str, str]], notes: dict[str, dict[str, str]] | None = None) -> None:
        self.site = SITE
        self.series_id = series_id
        self.books = {k: list(v) for k, v in books.items()}
        self.titles = dict(titles)
        self.rows = {k: dict(v) for k, v in rows.items()}
        self.notes = {k: dict(v) for k, v in (notes or {}).items()}
        self.topic: list[str] = []
        self.post_hook = None
        self.request = Mock()
        self.request.get.side_effect = self._get
        self.request.post.side_effect = self._post

    @staticmethod
    def _form(action: str, **fields) -> str:
        body = '<form method="post" action="/action/' + action + '"><input name="_token" value="tok123">'
        for key, value in fields.items():
            if key == "content":
                body += '<textarea name="content">' + html.escape(str(value)) + "</textarea>"
            else:
                seq = value if isinstance(value, list) else [value]
                for v in seq:
                    body += f'<input name="{key}" value="{html.escape(str(v), quote=True)}">'
        return body + "</form>"

    def _get(self, url: str, **kwargs):
        ident = url.split("/")[-2]
        if "/thao-luan/" in url:
            body = '<div id="navbar-user"><a href="/thanh-vien/6"></a></div><div id="ln-comment-1"></div>' + "".join(self.topic)
        elif "/index?" in url:
            body = f"/action/series/{self.series_id}/manage"
        elif url.endswith("/manage"):
            parts: list[str] = []
            for bk, seq in self.books.items():
                parts.append(f'<h3 class="font-bold text-lg text-gray-800 dark:text-gray-100">{html.escape(self.titles[bk])}</h3>')
                for kind, item_id in [("book", bk)] + [("chapter", cid) for cid in seq]:
                    parts.append(f"/action/{kind}/{item_id}/edit openModal('{self.site}/action/{kind}/{item_id}/delete'")
                    parts.append(f' href="/ai-dich/{self.series_id}-demo/c{item_id}-title"')
            body = "".join(parts)
        elif url.endswith("/order"):
            if ident == self.series_id:
                body = self._form("order/book", series_id=self.series_id, **{"order[]": list(self.books)})
            else:
                body = self._form("order/chapter", book_id=ident, **{"order[]": self.books[ident]})
        elif url.endswith("/edit"):
            if "/book/" in url:
                if ident not in self.books:
                    return Obj(status=404, headers={}, url=url, text=lambda: "")
                body = self._form("book/update", book_id=ident, title=self.titles[ident], download="")
            elif ident not in self.rows:
                return Obj(status=404, headers={}, url=url, text=lambda: "")
            else:
                ch_notes = self.notes.get(ident, {})
                body = self._form("chapter/update", **self.rows[ident]) + "\nnotes: " + json.dumps(
                    [{"id": nid, "content": txt} for nid, txt in ch_notes.items()], ensure_ascii=False
                )
        elif url.endswith("/delete"):
            kind = url.split("/")[-3]
            body = self._form(kind + "/destroy", delete_reason="", **{kind + "_id": ident})
        elif url.endswith("/move-chapters"):
            body = self._form("book/move-chapters", book_id=ident)
        elif "series=" in url:
            body = self._form("book/store", series_id=self.series_id)
        elif "book=" in url:
            bk_id = url.split("book=")[1]
            body = self._form("chapter/" + ("batch-" if "batch-" in url else "") + "store", book_id=bk_id, chapters_file="")
        else:
            raise AssertionError(f"Unexpected GET URL: {url}")
        return Obj(status=200, headers={}, url=url, text=lambda b=body: b)

    def _post(self, url: str, **kwargs):
        if self.post_hook is not None:
            hook_res = self.post_hook(url, kwargs, self._apply_post)
            if hook_res is not None:
                return hook_res
        return self._apply_post(url, kwargs)

    def _apply_post(self, url: str, kwargs: dict):
        fields = kwargs.get("form") or kwargs.get("multipart") or parse_qs(kwargs["data"])
        path = url.split("/action/")[1]
        location = f"/action/series/{self.series_id}/manage"
        if path == "chapter/update":
            cid = fields["chapter_id"]
            self.rows[cid] = {k: fields[k] for k in ("chapter_id", "title", "complete", "content")}
            location = f"/action/chapter/{cid}/edit"
        elif path == "book/move-chapters":
            dest = fields["book_id"]
            link = fields["chapter_links"]
            cid = link.split("/c", 1)[1].split("-", 1)[0]
            for bk, seq in self.books.items():
                if cid in seq:
                    seq.remove(cid)
                    break
            self.books[dest].append(cid)
        elif path == "chapter/destroy":
            cid = fields["chapter_id"]
            for seq in self.books.values():
                if cid in seq:
                    seq.remove(cid)
                    break
            self.rows.pop(cid, None)
            self.notes.pop(cid, None)
        elif path.startswith("note/"):
            return Obj(status=200, headers={}, json=lambda: {"status": "success", "note_id": 99})
        else:
            raise AssertionError(f"Unexpected POST path: {path}")
        return Obj(status=302, headers={"location": location}, url=url, text=lambda: "")


class TestHakoDeltaAndReconcile(unittest.TestCase):
    def test_inspect_infers_only_unambiguous_scope_and_never_adopts(self):
        parser = hako_pub.build_parser()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            def scope(*flags):
                return hako_pub._inspect_scope(root, parser.parse_args(["inspect", *flags]))
            expected = (SITE, "8", "9", "translation")
            self.assertEqual(scope("--site", SITE, "--series", "8", "--book", "9",
                                   "--category", "translation"), expected)
            path = root / "novels" / "demo" / "publish" / "hako_ledger.json"
            path.parent.mkdir(parents=True)
            ledger = dict(novel_id="demo", base_url=SITE, series_id=8, section="truyen",
                          chapters={"1": {"book_id": 9}})
            def check(*flags, missing=None):
                before = json.dumps(ledger).encode()
                path.write_bytes(before)
                if missing:
                    with self.assertRaisesRegex(hako_pub.HakoPublishError, missing):
                        scope("--novel", "demo", *flags)
                else:
                    self.assertEqual(scope("--novel", "demo", *flags), expected)
                self.assertEqual(path.read_bytes(), before)
            check(missing="--category")
            check("--category", "translation")
            ledger["category"] = "translation"
            check()
            ledger["book_id"] = "9"
            ledger["chapters"]["2"] = {"book_id": "10"}
            check(missing="--book")
            check("--book", "9")
            with self.assertRaises(hako_pub.HakoPublishError):
                scope("--novel", "demo", "--series", "7", "--book", "9")
            ledger.update(book_id=None, chapters={})
            check(missing="--book")

    def _long_chapter_html(self, mid_word: str = "kiếm cũ", tail_word: str = "lỗi hai") -> str:
        filler_a = "<p>" + ("Đoạn mở đầu dài giữ nguyên hoàn toàn nội dung chương truyện. " * 8) + "</p>"
        para_mid = f"<p>Hắn rút thanh {mid_word} rồi nhìn thẳng về phía cổng thành[note7].</p>"
        filler_b = "<p><img src='art.png'>Đoạn giữa mô tả phong cảnh yên tĩnh không hề thay đổi.</p>"
        para_tail = f"<p>Người gác cổng khẽ nhắc lại câu {tail_word} trong bóng tối.</p>"
        filler_c = "<p>" + ("Đoạn kết thúc giữ nguyên mạch văn và định dạng vốn có. " * 6) + "</p>"
        return filler_a + para_mid + filler_b + para_tail + filler_c

    def test_sync_packet_records_remote_delta_verifies_passages_and_scrubs_full_text(self) -> None:
        before_html = self._long_chapter_html("kiếm cũ")
        after_html = before_html.replace("kiếm cũ", "kiếm mới", 1)
        row_before = {"chapter_id": "42", "title": "Chương 1: Khởi đầu", "complete": "1", "content": before_html}
        row_after = dict(row_before, content=after_html)
        server = _FakeHakoServer(
            series_id="8",
            books={"9": ["42"]},
            titles={"9": "Tập 1"},
            rows={"42": row_before},
            notes={"42": {"7": "Chú thích cũ"}},
        )
        order_sha = hako_pub._digest([["9"], ["42"]])
        packet = {
            "run": "sync_01",
            "novel": "demo",
            "batch": "C1_1",
            "site": SITE,
            "series": "8",
            "book": "9",
            "category": "convert",
            "owner": "self",
            "purpose": "update",
            "expires": FUTURE_EXPIRY,
            "order_sha256": order_sha,
            "items": [
                {
                    "chapter_num": 1,
                    "before": row_before,
                    "after": row_after,
                    "edits": [["kiếm cũ", "kiếm mới"]],
                    "reason": "Sửa từ sai",
                    "allow_title": False,
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            scope = Path(td).resolve() / "sync_01"
            scope.mkdir()
            pkt_path = scope / "update.json"
            raw = json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            pkt_path.write_bytes(raw)
            pkt_file_sha = hashlib.sha256(raw).hexdigest()

            ledger = {
                "schema_version": 1,
                "novel_id": "demo",
                "base_url": SITE,
                "series_id": "8",
                "book_id": "9",
                "chapters": {
                    "1": {
                        "chapter_id": "42",
                        "book_id": "9",
                        "remote_before": {"content": "LEGACY_FULL_TEXT_MUST_DIE"},
                        "remote_backups": {"old": {"content": "LEGACY_BACKUP_MUST_DIE"}},
                    }
                },
                "remote_deltas": {},
            }
            persisted: list[dict] = []

            def persist():
                hako_pub.prune_verified_full_text(ledger)
                persisted.append(json.loads(json.dumps(ledger)))

            # Dry-run leaves update.json unscrubbed and makes 0 POSTs
            dry_args = Obj(novel="demo", batch="C1_1", apply=False, reconcile=False, confirm_unapplied=None)
            dry_res = hako_pub._run_sync_packet(server.request, scope, dry_args, SITE, ledger, persist)
            self.assertEqual(dry_res["status"], "DRY_RUN")
            self.assertNotIn("category", ledger)
            self.assertEqual(server.request.post.call_count, 0)
            self.assertIn("kiếm cũ", pkt_path.read_text(encoding="utf-8"))

            # Apply executes update, verifies readback passages, saves minimal remote delta, scrubs full text
            apply_args = Obj(novel="demo", batch="C1_1", apply=True, reconcile=False, confirm_unapplied=None)
            res = hako_pub._run_sync_packet(server.request, scope, apply_args, SITE, ledger, persist)
            self.assertEqual(res["status"], "OK")
            self.assertEqual(persisted[-1]["category"], "convert")
            self.assertEqual(res["results"][0]["action"], "UPDATED_READBACK_VERIFIED")
            self.assertEqual(len(res["results"][0]["verified_passages"]), 1)
            self.assertIn("kiếm mới", res["results"][0]["verified_passages"][0]["excerpt"])
            self.assertEqual(server.rows["42"]["content"], after_html)
            self.assertIn("[note7]", server.rows["42"]["content"])
            self.assertIn("<img src='art.png'>", server.rows["42"]["content"])

            # Ledger keeps compact remote delta only; zero full text, zero remote_before/remote_backups
            ch1 = ledger["chapters"]["1"]
            self.assertEqual(ch1["sync_status"], "remote_verified")
            self.assertNotIn("remote_before", ch1)
            self.assertNotIn("remote_backups", ch1)
            self.assertNotIn("pending_submit", ch1)
            delta = hako_pub.get_last_remote_delta(ledger, chapter_id="42")
            self.assertIsNotNone(delta)
            self.assertEqual(delta["source_op"], "sync")
            self.assertEqual(delta["book_id"], "9")
            self.assertEqual(len(delta["hunks"]), 1)
            self.assertEqual(delta["hunks"][0]["before"], "kiếm cũ")
            self.assertEqual(delta["hunks"][0]["after"], "kiếm mới")
            self.assertTrue(delta["hunks"][0]["local_context_unique"])
            ledger_dump = json.dumps(ledger, ensure_ascii=False)
            self.assertNotIn("LEGACY_FULL_TEXT_MUST_DIE", ledger_dump)
            self.assertNotIn("LEGACY_BACKUP_MUST_DIE", ledger_dump)
            self.assertNotIn("Đoạn mở đầu dài", ledger_dump)
            self.assertNotIn("Đoạn kết thúc giữ nguyên", ledger_dump)

            # Packet on disk is scrubbed of all full chapter HTML
            scrubbed = json.loads(pkt_path.read_text(encoding="utf-8"))
            self.assertTrue(scrubbed["_scrubbed"])
            self.assertEqual(scrubbed["status"], "COMPLETED")
            self.assertNotIn("Đoạn mở đầu dài", json.dumps(scrubbed, ensure_ascii=False))

            # Re-applying scrubbed packet fails closed with 0 extra POSTs
            post_count = server.request.post.call_count
            with self.assertRaises(hako_pub.HakoPublishError) as err:
                hako_pub._run_sync_packet(server.request, scope, apply_args, SITE, ledger, persist)
            self.assertEqual(err.exception.code, "HAKO_SPENT")
            self.assertEqual(server.request.post.call_count, post_count)

    def test_noop_never_overwrites_useful_remote_delta(self) -> None:
        before_html = self._long_chapter_html("kiếm cũ")
        after_html = before_html.replace("kiếm cũ", "kiếm mới", 1)
        row_before = {"chapter_id": "42", "title": "Ch 1", "complete": "1", "content": before_html}
        row_after = dict(row_before, content=after_html)
        server = _FakeHakoServer(
            series_id="8",
            books={"9": ["42"]},
            titles={"9": "Vol 1"},
            rows={"42": row_after},
            notes={"42": {"7": "Note 7"}},
        )
        initial_delta = hako_pub.build_remote_edit_delta(
            site=SITE,
            series_id="8",
            book_id="9",
            chapter_id="42",
            chapter_num=1,
            category="convert",
            before_row=row_before,
            after_row=row_after,
            edits=[["kiếm cũ", "kiếm mới"]],
            source_op="sync",
            reason="Original fix",
        ).to_dict()
        ledger = {
            "schema_version": 1,
            "novel_id": "demo",
            "base_url": SITE,
            "series_id": "8",
            "book_id": "9",
            "chapters": {"1": {"chapter_id": "42", "book_id": "9"}},
            "remote_deltas": {"42": json.loads(json.dumps(initial_delta))},
        }
        order_sha = hako_pub._digest([["9"], ["42"]])
        # 1. Sync NOOP must NOT overwrite useful delta
        noop_packet = {
            "site": SITE,
            "series": "8",
            "book": "9",
            "category": "convert",
            "owner": "self",
            "purpose": "update",
            "expires": FUTURE_EXPIRY,
            "order_sha256": order_sha,
            "items": [
                {
                    "chapter_num": 1,
                    "before": row_before,
                    "after": row_after,
                    "edits": [["kiếm cũ", "kiếm mới"]],
                    "reason": "Retry already applied",
                    "allow_title": False,
                }
            ],
        }
        res_sync = hako_pub._http_updates(server.request, noop_packet, ledger, Mock(), True)
        self.assertEqual(res_sync["results"][0]["action"], "NOOP")
        self.assertEqual(server.request.post.call_count, 0)
        self.assertEqual(ledger["remote_deltas"]["42"], initial_delta)

        # 2. Manage edit NOOP must NOT POST and must NOT overwrite useful delta
        with tempfile.TemporaryDirectory() as td:
            scope = Path(td).resolve()
            job = {
                "run": "noop_edit",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "8",
                "book": "9",
                "op": "edit",
                "id": "42",
                "reason": "No actual change",
                "before_sha256": hako_pub._digest(row_after),
                "content": after_html,
                "expires": FUTURE_EXPIRY,
            }
            (scope / "request.json").write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
            prev_args = Obj(novel="demo", packet="noop_edit", apply=False, reconcile=False, confirm_unapplied=None)
            preview = hako_pub._manage(server.request, scope, prev_args, SITE, ledger, Mock())
            self.assertEqual(preview["requests"], 0)
            self.assertTrue(preview.get("noop"))
            app_args = Obj(novel="demo", packet="noop_edit", apply=True, reconcile=False, confirm_unapplied=None)
            applied = hako_pub._manage(server.request, scope, app_args, SITE, ledger, Mock())
            self.assertEqual(applied["results"][0]["status"], "NOOP")
            self.assertEqual(server.request.post.call_count, 0)
            self.assertEqual(ledger["remote_deltas"]["42"], initial_delta)

    def test_editor_body_preserves_unrelated_markup_and_notes(self):
        before = "<p>First[note1]</p><p><em>Second</em></p>"
        good = before.replace("First", "Fixed")
        self.assertEqual(hako_pub._checked_editor_content(before, good), good)
        for bad in ("<p>Fixed</p>", good.replace("[note1]", ""), good.replace("Second", "Missing")):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub._checked_editor_content(before, bad)

    def test_manage_edit_records_delta_scrubs_request_and_prepared_and_supports_surgical_edits(self) -> None:
        before_html = self._long_chapter_html("kiếm cũ")
        row_before = {"chapter_id": "7", "title": "Ch 7", "complete": "1", "content": before_html}
        server = _FakeHakoServer(
            series_id="2",
            books={"3": ["7"], "4": []},
            titles={"3": "Vol 1", "4": "Vol 2"},
            rows={"7": row_before},
            notes={"7": {"7": "Note 7", "12": "Note 12"}},
        )
        ledger = {
            "schema_version": 1,
            "novel_id": "demo",
            "base_url": SITE,
            "series_id": "2",
            "book_id": "3",
            "chapters": {"1": {"chapter_id": "7", "book_id": "3"}},
            "remote_deltas": {},
        }
        with tempfile.TemporaryDirectory() as td:
            # 1. Surgical manage edit using `edits`
            scope1 = Path(td).resolve() / "edit_surgical"
            scope1.mkdir()
            job1 = {
                "run": "edit_surgical",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "2",
                "book": "3",
                "op": "edit",
                "id": "7",
                "reason": "Fix typo surgically",
                "before_sha256": hako_pub._digest(row_before),
                "edits": [["kiếm cũ", "kiếm mới"]],
                "expires": FUTURE_EXPIRY,
            }
            (scope1 / "request.json").write_text(json.dumps(job1, ensure_ascii=False), encoding="utf-8")
            prev1 = hako_pub._manage(
                server.request, scope1, Obj(novel="demo", packet="edit_surgical", apply=False, reconcile=False), SITE, ledger, Mock()
            )
            self.assertNotIn("category", ledger)
            res1 = hako_pub._manage(
                server.request, scope1, Obj(novel="demo", packet="edit_surgical", apply=True, reconcile=False), SITE, ledger, Mock()
            )
            self.assertEqual(res1["status"], "OK")
            self.assertEqual(ledger["category"], "convert")
            self.assertEqual(len(res1["results"][0]["verified_passages"]), 1)
            self.assertIn("kiếm mới", server.rows["7"]["content"])
            self.assertEqual(ledger["remote_deltas"]["7"]["source_op"], "manage:edit")
            self.assertEqual(ledger["remote_deltas"]["7"]["hunks"][0]["before"], "kiếm cũ")
            self.assertEqual(ledger["remote_deltas"]["7"]["hunks"][0]["after"], "kiếm mới")
            # Both prepared.json and request.json scrubbed; ledger admin_runs has zero full text
            self.assertTrue(json.loads((scope1 / "prepared.json").read_text(encoding="utf-8"))["_scrubbed"])
            self.assertTrue(json.loads((scope1 / "request.json").read_text(encoding="utf-8"))["_scrubbed"])
            self.assertNotIn("Đoạn mở đầu dài", (scope1 / "prepared.json").read_text(encoding="utf-8"))
            self.assertNotIn("Đoạn mở đầu dài", json.dumps(ledger["admin_runs"], ensure_ascii=False))
            # Idempotent re-apply on real scrubbed prepared.json returns OK with 0 new POSTs
            post_cnt = server.request.post.call_count
            res1_again = hako_pub._manage(
                server.request, scope1, Obj(novel="demo", packet="edit_surgical", apply=True, reconcile=False), SITE, ledger, Mock()
            )
            self.assertEqual(res1_again, res1)
            self.assertEqual(server.request.post.call_count, post_cnt)

            # 2. Full-content manage edit attaching [note12] records minimal token hunk + scrubs request.json content
            cur_row = dict(server.rows["7"])
            with_note12 = cur_row["content"].replace("cổng thành[note7].", "cổng thành[note7][note12].", 1)
            scope2 = Path(td).resolve() / "edit_attach"
            scope2.mkdir()
            job2 = {
                "run": "edit_attach",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "2",
                "book": "3",
                "op": "edit",
                "id": "7",
                "reason": "Attach note 12",
                "before_sha256": hako_pub._digest(cur_row),
                "content": with_note12,
                "expires": FUTURE_EXPIRY,
            }
            (scope2 / "request.json").write_text(json.dumps(job2, ensure_ascii=False), encoding="utf-8")
            prev2 = hako_pub._manage(
                server.request, scope2, Obj(novel="demo", packet="edit_attach", apply=False, reconcile=False), SITE, ledger, Mock()
            )
            hako_pub._manage(
                server.request, scope2, Obj(novel="demo", packet="edit_attach", apply=True, reconcile=False), SITE, ledger, Mock()
            )
            delta2 = ledger["remote_deltas"]["7"]
            self.assertEqual(len(delta2["hunks"]), 1)
            self.assertEqual(delta2["hunks"][0]["before"], "")
            self.assertEqual(delta2["hunks"][0]["after"], "[note12]")
            req2_scrubbed = json.loads((scope2 / "request.json").read_text(encoding="utf-8"))
            self.assertTrue(req2_scrubbed["_scrubbed"])
            self.assertNotIn("content", req2_scrubbed)
            self.assertNotIn("Đoạn mở đầu dài", (scope2 / "request.json").read_text(encoding="utf-8"))

            # 3. Move updates delta book_id; delete removes delta (no rescue of deleted chapters)
            scope3 = Path(td).resolve() / "move_ch"
            scope3.mkdir()
            job3 = {
                "run": "move_ch",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "2",
                "book": "3",
                "op": "move",
                "id": "7",
                "destination": "4",
                "expires": FUTURE_EXPIRY,
            }
            (scope3 / "request.json").write_text(json.dumps(job3, ensure_ascii=False), encoding="utf-8")
            prev3 = hako_pub._manage(
                server.request, scope3, Obj(novel="demo", packet="move_ch", apply=False, reconcile=False), SITE, ledger, Mock()
            )
            hako_pub._manage(
                server.request, scope3, Obj(novel="demo", packet="move_ch", apply=True, reconcile=False), SITE, ledger, Mock()
            )
            self.assertEqual(ledger["remote_deltas"]["7"]["book_id"], "4")

            scope4 = Path(td).resolve() / "del_ch"
            scope4.mkdir()
            job4 = {
                "run": "del_ch",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "2",
                "book": "4",
                "op": "delete",
                "ids": ["7"],
                "expected_titles": {"7": "Ch 7"},
                "reason": "Dọn chương trùng",
                "expires": FUTURE_EXPIRY,
            }
            (scope4 / "request.json").write_text(json.dumps(job4, ensure_ascii=False), encoding="utf-8")
            prev4 = hako_pub._manage(
                server.request, scope4, Obj(novel="demo", packet="del_ch", apply=False, reconcile=False), SITE, ledger, Mock()
            )
            hako_pub._manage(
                server.request, scope4, Obj(novel="demo", packet="del_ch", apply=True, reconcile=False), SITE, ledger, Mock()
            )
            self.assertNotIn("7", ledger["remote_deltas"])

    def test_undo_preserves_notes_and_intervening_edits_and_scrubs(self) -> None:
        before_html = self._long_chapter_html("kiếm cũ")
        after_html = before_html.replace("kiếm cũ", "kiếm mới", 1)
        row_before = {"chapter_id": "42", "title": "Ch 1", "complete": "1", "content": before_html}
        row_after = dict(row_before, content=after_html)
        # Human later edits paragraph 1 and adds [note9] in the final paragraph!
        human_html = after_html.replace("Đoạn mở đầu dài", "Đoạn mở đầu người dịch vừa sửa", 1).replace(
            "mạch văn và định dạng vốn có.", "mạch văn và định dạng vốn có[note9].", 1
        )
        row_live = dict(row_after, content=human_html)
        server = _FakeHakoServer(
            series_id="8",
            books={"9": ["42"]},
            titles={"9": "Vol 1"},
            rows={"42": row_live},
            notes={"42": {"7": "Note 7", "9": "Note mới của người dịch"}},
        )
        delta = hako_pub.build_remote_edit_delta(
            site=SITE,
            series_id="8",
            book_id="9",
            chapter_id="42",
            chapter_num=1,
            category="convert",
            before_row=row_before,
            after_row=row_after,
            edits=[["kiếm cũ", "kiếm mới"]],
            source_op="sync",
            reason="Fix sword term",
        )
        ledger = {
            "schema_version": 1,
            "novel_id": "demo",
            "base_url": SITE,
            "series_id": "8",
            "book_id": "9",
            "chapters": {"1": {"chapter_id": "42", "book_id": "9"}},
            "remote_deltas": {"42": delta.to_dict()},
        }
        with tempfile.TemporaryDirectory() as td:
            scope = Path(td).resolve() / "undo_01"
            scope.mkdir()
            prev_args = Obj(
                novel="demo",
                packet="undo_01",
                chapter_id="42",
                chapter_num=None,
                category="convert",
                reason="Hoàn tác phần AI sửa",
                expires=FUTURE_EXPIRY,
                allow_partial=False,
                hunks=None,
                apply=False,
                reconcile=False,
                confirm_unapplied=None,
            )
            prev = hako_pub._http_undo(server.request, scope, prev_args, SITE, ledger, Mock())
            self.assertEqual(prev["status"], "DRY_RUN")
            self.assertEqual(prev["undo_status"], "READY")
            self.assertTrue(prev["plan"]["preserved_intervening_edits"])
            self.assertIn(prev["plan"]["reversible_hunks"][0]["match_mode"], {"local_context","exact_context"})

            app_args = Obj(
                novel="demo",
                packet="undo_01",
                apply=True,
                reconcile=False,
                confirm_unapplied=None,
            )
            done = hako_pub._http_undo(server.request, scope, app_args, SITE, ledger, Mock())
            self.assertEqual(done["status"], "OK")
            self.assertEqual(done["action"], "UNDONE_READBACK_VERIFIED")
            self.assertFalse(done["delta_remaining"])
            final_html = server.rows["42"]["content"]
            self.assertIn("thanh kiếm cũ rồi nhìn thẳng", final_html)
            self.assertNotIn("thanh kiếm mới", final_html)
            self.assertIn("Đoạn mở đầu người dịch vừa sửa", final_html)
            self.assertIn("[note7]", final_html)
            self.assertIn("[note9]", final_html)
            self.assertIn("<img src='art.png'>", final_html)
            self.assertNotIn("42", ledger["remote_deltas"])
            # undo_prepared.json scrubbed of full chapter text
            scrubbed = json.loads((scope / "undo_prepared.json").read_text(encoding="utf-8"))
            self.assertTrue(scrubbed["_scrubbed"])
            self.assertNotIn("Đoạn mở đầu người dịch", json.dumps(scrubbed, ensure_ascii=False))

            # Calling plan_remote_undo directly on already-undone text reports ALREADY_UNDONE
            again = hako_pub.plan_remote_undo(delta, server.rows["42"], live_notes=server.notes["42"])
            self.assertEqual(again.status, "ALREADY_UNDONE")

    def test_undo_conflicts_modified_ambiguous_short_paragraph_trap_and_partial_undo(self) -> None:
        # 1. Two-hunk edit where hunk 1 is further edited by human -> PARTIAL_NEEDS_CONFIRMATION + real excerpt
        before_html = self._long_chapter_html("kiếm cũ", "lỗi hai")
        after_html = before_html.replace("kiếm cũ", "kiếm mới", 1).replace("lỗi hai", "sửa hai", 1)
        row_before = {"chapter_id": "42", "title": "Ch 1", "complete": "1", "content": before_html}
        row_after = dict(row_before, content=after_html)
        delta = hako_pub.build_remote_edit_delta(
            site=SITE,
            series_id="8",
            book_id="9",
            chapter_id="42",
            chapter_num=1,
            category="convert",
            before_row=row_before,
            after_row=row_after,
            edits=[["kiếm cũ", "kiếm mới"], ["lỗi hai", "sửa hai"]],
            source_op="sync",
            reason="Two fixes",
        )
        human_modified = after_html.replace("câu sửa hai trong bóng tối", "câu sửa hai rất kỹ trong đêm tối", 1)
        live_row = dict(row_after, content=human_modified)
        plan = hako_pub.plan_remote_undo(delta, live_row)
        self.assertEqual(plan.status, "PARTIAL_NEEDS_CONFIRMATION")
        self.assertEqual([h["hunk_index"] for h in plan.reversible_hunks], [0])
        self.assertEqual([h["hunk_index"] for h in plan.modified_hunks], [1])
        self.assertTrue(any("sửa hai rất kỹ" in ex for ex in plan.modified_hunks[0]["live_excerpts"]))

        # Preview without allow_partial stops cleanly without writing undo_prepared.json
        server = _FakeHakoServer(
            series_id="8",
            books={"9": ["42"]},
            titles={"9": "Vol 1"},
            rows={"42": live_row},
            notes={"42": {"7": "Note 7"}},
        )
        ledger = {
            "schema_version": 1,
            "novel_id": "demo",
            "base_url": SITE,
            "series_id": "8",
            "book_id": "9",
            "chapters": {"1": {"chapter_id": "42", "book_id": "9"}},
            "remote_deltas": {"42": delta.to_dict()},
        }
        with tempfile.TemporaryDirectory() as td:
            scope = Path(td).resolve() / "undo_partial"
            scope.mkdir()
            stop_res = hako_pub._http_undo(
                server.request,
                scope,
                Obj(novel="demo", packet="undo_partial", chapter_id="42", category="convert", allow_partial=False, apply=False, reconcile=False),
                SITE,
                ledger,
                Mock(),
            )
            self.assertEqual(stop_res["status"], "PARTIAL_NEEDS_CONFIRMATION")
            self.assertFalse((scope / "undo_prepared.json").exists())

            # With allow_partial=True, only hunk 0 is reverted and hunk 1 remains untouched & tracked
            prev = hako_pub._http_undo(
                server.request,
                scope,
                Obj(novel="demo", packet="undo_partial", chapter_id="42", category="convert", allow_partial=True, expires=FUTURE_EXPIRY, apply=False, reconcile=False),
                SITE,
                ledger,
                Mock(),
            )
            self.assertEqual(prev["status"], "DRY_RUN")
            done = hako_pub._http_undo(
                server.request,
                scope,
                Obj(novel="demo", packet="undo_partial", apply=True, reconcile=False),
                SITE,
                ledger,
                Mock(),
            )
            self.assertEqual(done["status"], "OK")
            self.assertTrue(done["delta_remaining"])
            self.assertIn("thanh kiếm cũ", server.rows["42"]["content"])
            self.assertIn("sửa hai rất kỹ", server.rows["42"]["content"])
            self.assertEqual(len(ledger["remote_deltas"]["42"]["hunks"]), 1)
            self.assertEqual(ledger["remote_deltas"]["42"]["hunks"][0]["before"], "lỗi hai")

        # 2. Duplicate indistinguishable sentences -> AMBIGUOUS with real live excerpts
        dup_para = "<p>Hắn rút thanh kiếm mới rồi nhìn thẳng về phía cổng thành[note7].</p>"
        dup_live = dict(row_after, content=after_html + dup_para)
        dup_plan = hako_pub.plan_remote_undo(
            hako_pub.build_remote_edit_delta(
                site=SITE,
                series_id="8",
                book_id="9",
                chapter_id="42",
                before_row=row_before,
                after_row=dict(row_before, content=before_html.replace("kiếm cũ", "kiếm mới", 1)),
                edits=[["kiếm cũ", "kiếm mới"]],
            ),
            dup_live,
        )
        # Note: full context around first copy is still unique if unchanged, so test when surrounding paragraphs also changed!
        dup_changed_ctx = dict(
            row_after,
            content="<p>Đoạn đầu khác rồi.</p>" + dup_para + "<p>Giữa khác.</p>" + dup_para + "<p>Cuối khác.</p>",
        )
        dup_plan2 = hako_pub.plan_remote_undo(
            hako_pub.build_remote_edit_delta(
                site=SITE,
                series_id="8",
                book_id="9",
                chapter_id="42",
                before_row=row_before,
                after_row=dict(row_before, content=before_html.replace("kiếm cũ", "kiếm mới", 1)),
                edits=[["kiếm cũ", "kiếm mới"]],
            ),
            dup_changed_ctx,
        )
        self.assertEqual(dup_plan2.status, "NEEDS_CONFIRMATION")
        self.assertEqual(len(dup_plan2.ambiguous_hunks), 1)
        self.assertEqual(dup_plan2.ambiguous_hunks[0]["match_count"], 2)
        self.assertEqual(len(dup_plan2.ambiguous_hunks[0]["live_excerpts"]), 2)
        self.assertEqual(dup_plan.status, "READY")

        # 3. Short whole-paragraph edit trap: deleting edited copy must NEVER touch unrelated identical paragraph
        trap_before = {"chapter_id": "50", "title": "T", "complete": "1", "content": "<p>A nói.</p><p>Sai.</p><p>B nói.</p><p>Ổn.</p>"}
        trap_after = dict(trap_before, content="<p>A nói.</p><p>Ổn.</p><p>B nói.</p><p>Ổn.</p>")
        trap_delta = hako_pub.build_remote_edit_delta(
            site=SITE, series_id="8", book_id="9", chapter_id="50", before_row=trap_before, after_row=trap_after
        )
        self.assertFalse(trap_delta.hunks[0]["local_context_unique"])
        trap_live = dict(trap_after, content="<p>A nói.</p><p>B nói.</p><p>Ổn.</p>")
        trap_plan = hako_pub.plan_remote_undo(trap_delta, trap_live)
        self.assertEqual(trap_plan.status, "NEEDS_CONFIRMATION")
        self.assertEqual(trap_plan.reversible_hunks, [])

        # 4. Restoring a detached [note12] whose note was deleted on remote must block instead of creating dangling anchor
        note_before = {"chapter_id": "51", "title": "T", "complete": "1", "content": "<p>Đoạn văn dài có ghi chú[note12] ở giữa câu này.</p>"}
        note_after = dict(note_before, content="<p>Đoạn văn dài có ghi chú ở giữa câu này.</p>")
        note_delta = hako_pub.build_remote_edit_delta(
            site=SITE, series_id="8", book_id="9", chapter_id="51", before_row=note_before, after_row=note_after
        )
        note_plan = hako_pub.plan_remote_undo(note_delta, note_after, live_notes={})
        self.assertEqual(note_plan.status, "NEEDS_CONFIRMATION")
        self.assertEqual(note_plan.modified_hunks[0]["reason"], "restored_note_deleted_on_remote")

    def test_intervening_edit_blocks_apply_and_delete_title_order_mismatch_stops(self) -> None:
        base_html = self._long_chapter_html("kiếm cũ")
        row_before = {"chapter_id": "42", "title": "Ch 1", "complete": "1", "content": base_html}
        row_after = dict(row_before, content=base_html.replace("kiếm cũ", "kiếm mới", 1))
        server = _FakeHakoServer(
            series_id="8",
            books={"9": ["42"]},
            titles={"9": "Vol 1"},
            rows={"42": row_after},
            notes={"42": {"7": "Note 7"}},
        )
        delta = hako_pub.build_remote_edit_delta(
            site=SITE,
            series_id="8",
            book_id="9",
            chapter_id="42",
            chapter_num=1,
            category="convert",
            before_row=row_before,
            after_row=row_after,
            edits=[["kiếm cũ", "kiếm mới"]],
        )
        ledger = {
            "schema_version": 1,
            "novel_id": "demo",
            "base_url": SITE,
            "series_id": "8",
            "book_id": "9",
            "chapters": {"1": {"chapter_id": "42", "book_id": "9"}},
            "remote_deltas": {"42": delta.to_dict()},
        }
        with tempfile.TemporaryDirectory() as td:
            # 1. Intervening edit between undo preview and undo apply -> HAKO_REMOTE_DRIFT, 0 POSTs
            scope_u = Path(td).resolve() / "undo_drift"
            scope_u.mkdir()
            prev_u = hako_pub._http_undo(
                server.request,
                scope_u,
                Obj(novel="demo", packet="undo_drift", chapter_id="42", category="convert", expires=FUTURE_EXPIRY, apply=False, reconcile=False),
                SITE,
                ledger,
                Mock(),
            )
            # Someone edits remote right before apply!
            server.rows["42"]["content"] = server.rows["42"]["content"].replace("Đoạn giữa", "Đoạn giữa vừa bị sửa xen", 1)
            with self.assertRaises(hako_pub.HakoPublishError) as err_u:
                hako_pub._http_undo(
                    server.request,
                    scope_u,
                    Obj(novel="demo", packet="undo_drift", apply=True, reconcile=False),
                    SITE,
                    ledger,
                    Mock(),
                )
            self.assertEqual(err_u.exception.code, "HAKO_REMOTE_DRIFT")
            self.assertEqual(server.request.post.call_count, 0)

            # 2. Intervening edit between manage preview and apply -> HAKO_REPLAN, 0 POSTs
            scope_m = Path(td).resolve() / "edit_drift"
            scope_m.mkdir()
            cur = dict(server.rows["42"])
            job_m = {
                "run": "edit_drift",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "8",
                "book": "9",
                "op": "edit",
                "id": "42",
                "reason": "Edit test",
                "before_sha256": hako_pub._digest(cur),
                "edits": [["kiếm mới", "kiếm thép"]],
                "expires": FUTURE_EXPIRY,
            }
            (scope_m / "request.json").write_text(json.dumps(job_m, ensure_ascii=False), encoding="utf-8")
            prev_m = hako_pub._manage(
                server.request, scope_m, Obj(novel="demo", packet="edit_drift", apply=False, reconcile=False), SITE, ledger, Mock()
            )
            server.notes["42"]["88"] = "Note xen giữa"
            with self.assertRaises(hako_pub.HakoPublishError) as err_m:
                hako_pub._manage(
                    server.request, scope_m, Obj(novel="demo", packet="edit_drift", apply=True, reconcile=False), SITE, ledger, Mock()
                )
            self.assertEqual(err_m.exception.code, "HAKO_REPLAN")
            self.assertEqual(server.request.post.call_count, 0)

            # 3. Manage delete stops on expected_titles or expected_order mismatch
            scope_d = Path(td).resolve() / "del_mismatch"
            scope_d.mkdir()
            job_d = {
                "run": "del_mismatch",
                "novel": "demo",
                "category": "convert",
                "site": SITE,
                "series": "8",
                "book": "9",
                "op": "delete",
                "ids": ["42"],
                "expected_titles": {"42": "Tên Chương Khác"},
                "expires": FUTURE_EXPIRY,
            }
            (scope_d / "request.json").write_text(json.dumps(job_d, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(hako_pub.HakoPublishError) as err_d:
                hako_pub._manage(
                    server.request, scope_d, Obj(novel="demo", packet="del_mismatch", apply=False, reconcile=False), SITE, ledger, Mock()
                )
            self.assertEqual(err_d.exception.code, "HAKO_TITLE_MISMATCH")
            self.assertEqual(server.request.post.call_count, 0)

    def test_pending_reconcile_partial_429_undo_reconcile_and_scrub_timing(self) -> None:
        html42_b = self._long_chapter_html("cũ 42")
        html42_a = html42_b.replace("cũ 42", "mới 42", 1)
        html43_b = self._long_chapter_html("cũ 43")
        html43_a = html43_b.replace("cũ 43", "mới 43", 1)
        r42_b = {"chapter_id": "42", "title": "Ch 42", "complete": "1", "content": html42_b}
        r42_a = dict(r42_b, content=html42_a)
        r43_b = {"chapter_id": "43", "title": "Ch 43", "complete": "1", "content": html43_b}
        r43_a = dict(r43_b, content=html43_a)
        server = _FakeHakoServer(
            series_id="8",
            books={"9": ["42", "43"]},
            titles={"9": "Vol 1"},
            rows={"42": r42_b, "43": r43_b},
            notes={"42": {"7": "N7"}, "43": {"7": "N7"}},
        )
        # First POST (42) succeeds; second POST (43) hits 429 Retry-After: 45
        post_seen = []

        def hook_429(url, kw, real_apply):
            post_seen.append(kw["form"]["chapter_id"])
            if kw["form"]["chapter_id"] == "43":
                return Obj(status=429, headers={"Retry-After": "45"}, url=url, text=lambda: "")
            return real_apply(url, kw)

        server.post_hook = hook_429
        order_sha = hako_pub._digest([["9"], ["42", "43"]])
        packet = {
            "run": "sync_multi",
            "novel": "demo",
            "batch": "C42_43",
            "site": SITE,
            "series": "8",
            "book": "9",
            "category": "convert",
            "owner": "self",
            "purpose": "update",
            "expires": FUTURE_EXPIRY,
            "order_sha256": order_sha,
            "items": [
                {"chapter_num": 42, "before": r42_b, "after": r42_a, "edits": [["cũ 42", "mới 42"]], "reason": "r42", "allow_title": False},
                {"chapter_num": 43, "before": r43_b, "after": r43_a, "edits": [["cũ 43", "mới 43"]], "reason": "r43", "allow_title": False},
            ],
        }
        prior_delta_43 = {"chapter_id": "43", "hunks": [{"before": "x", "after": "y"}]}
        ledger = {
            "schema_version": 1,
            "novel_id": "demo",
            "base_url": SITE,
            "series_id": "8",
            "book_id": "9",
            "chapters": {"42": {"chapter_id": "42", "book_id": "9"}, "43": {"chapter_id": "43", "book_id": "9"}},
            "remote_deltas": {"43": json.loads(json.dumps(prior_delta_43))},
        }
        with tempfile.TemporaryDirectory() as td:
            scope = Path(td).resolve() / "sync_multi"
            scope.mkdir()
            pkt_path = scope / "update.json"
            raw = json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            pkt_path.write_bytes(raw)

            apply_args = Obj(novel="demo", batch="C42_43", apply=True, reconcile=False, confirm_unapplied=None)
            with self.assertRaises(hako_pub.HakoPublishError) as rl:
                hako_pub._run_sync_packet(server.request, scope, apply_args, SITE, ledger, Mock())
            self.assertEqual(rl.exception.code, "HAKO_RATE_LIMIT")
            # 42 is verified with delta; 43 is pending with NO full text in ledger; update.json NOT scrubbed yet!
            self.assertEqual(ledger["chapters"]["42"]["sync_status"], "remote_verified")
            self.assertNotIn("category", ledger)
            self.assertIn("42", ledger["remote_deltas"])
            self.assertEqual(ledger["chapters"]["43"]["sync_status"], "unknown_submit")
            self.assertNotIn("remote_backups", ledger["chapters"]["43"])
            self.assertNotIn("remote_before", ledger["chapters"]["43"])
            self.assertFalse(json.loads(pkt_path.read_text(encoding="utf-8")).get("_scrubbed", False))

            # Blind retry blocked
            with self.assertRaises(hako_pub.HakoPublishError) as blk:
                hako_pub._run_sync_packet(server.request, scope, apply_args, SITE, ledger, Mock())
            self.assertEqual(blk.exception.code, "HAKO_UNKNOWN_SUBMIT")

            # Reconcile observes BEFORE_OBSERVED -> stays pending & keeps update.json
            rec_args = Obj(novel="demo", batch="C42_43", apply=False, reconcile=True, confirm_unapplied=None)
            rec1 = hako_pub._run_sync_packet(server.request, scope, rec_args, SITE, ledger, Mock())
            self.assertEqual(rec1["status"], "UNKNOWN_SUBMIT")
            self.assertEqual(rec1["results"][0]["action"], "BEFORE_OBSERVED")
            self.assertFalse(json.loads(pkt_path.read_text(encoding="utf-8")).get("_scrubbed", False))

            # If remote 43 drifted unexpectedly, reconcile reports UNKNOWN + intervening_drift
            server.rows["43"]["content"] = html43_b + "<p>Xen giữa</p>"
            rec_drift = hako_pub._run_sync_packet(server.request, scope, rec_args, SITE, ledger, Mock())
            self.assertEqual(rec_drift["status"], "UNKNOWN_SUBMIT")
            self.assertEqual(rec_drift["results"][0]["action"], "UNKNOWN")
            self.assertTrue(rec_drift["results"][0]["intervening_drift"])

            # Restore 43 to before and close via confirm_unapplied -> preserves prior delta on 43 & scrubs update.json!
            server.rows["43"]["content"] = html43_b
            rec_close = hako_pub._run_sync_packet(
                server.request,
                scope,
                Obj(novel="demo", batch="C42_43", apply=False, reconcile=True, confirm_unapplied=rec1["packet_sha256"]),
                SITE,
                ledger,
                Mock(),
            )
            self.assertEqual(rec_close["status"], "RECONCILED")
            self.assertEqual(ledger["chapters"]["43"]["sync_status"], "confirmed_unapplied")
            self.assertEqual(ledger["remote_deltas"]["43"], prior_delta_43)
            self.assertTrue(json.loads(pkt_path.read_text(encoding="utf-8"))["_scrubbed"])

            # Undo interrupted after remote commit -> blocks new writes until reconcile verifies AFTER_VERIFIED & scrubs!
            server.post_hook = None
            scope_u = Path(td).resolve() / "undo_rec"
            scope_u.mkdir()
            prev_u = hako_pub._http_undo(
                server.request,
                scope_u,
                Obj(novel="demo", packet="undo_rec", chapter_id="42", category="convert", expires=FUTURE_EXPIRY, apply=False, reconcile=False),
                SITE,
                ledger,
                Mock(),
            )

            def lost_after_commit(url, kw, real_apply):
                real_apply(url, kw)
                raise TimeoutError("lost response")

            server.post_hook = lost_after_commit
            with self.assertRaises(TimeoutError):
                hako_pub._http_undo(
                    server.request, scope_u, Obj(novel="demo", packet="undo_rec", apply=True, reconcile=False), SITE, ledger, Mock()
                )
            server.post_hook = None
            self.assertIsNotNone(ledger["undo_runs"]["undo_rec"]["pending"])
            self.assertNotIn("Đoạn mở đầu dài", json.dumps(ledger["undo_runs"], ensure_ascii=False))
            self.assertFalse(json.loads((scope_u / "undo_prepared.json").read_text(encoding="utf-8")).get("_scrubbed", False))

            # Reconcile undo resolves AFTER_VERIFIED, removes delta 42, scrubs undo_prepared.json
            rec_u = hako_pub._http_undo(
                server.request,
                scope_u,
                Obj(novel="demo", packet="undo_rec", apply=False, reconcile=True, confirm_unapplied=None),
                SITE,
                ledger,
                Mock(),
            )
            self.assertEqual(rec_u["status"], "RECONCILED")
            self.assertEqual(rec_u["action"], "AFTER_VERIFIED")
            self.assertNotIn("42", ledger["remote_deltas"])
            self.assertTrue(json.loads((scope_u / "undo_prepared.json").read_text(encoding="utf-8"))["_scrubbed"])

    def test_cross_batch_reader_chapters_export_bundle_and_no_retired_imports(self) -> None:
        # Static AST verification: hako.py and base.py must NOT import retired review/integrity/egress modules
        for rel in ("core/workflow/publishers/base.py", "core/workflow/publishers/hako.py"):
            src = (_REPO_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel, feature_version=(3, 11))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    names = [a.name for a in node.names]
                    self.assertFalse(mod.endswith((".review", ".integrity", ".egress")), f"{rel} imports {mod}")
                    self.assertFalse(any(n in {"review", "integrity", "egress"} for n in names), f"{rel} imports {names}")
                elif isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertFalse(a.name.endswith((".review", ".integrity", ".egress")), f"{rel} imports {a.name}")

        # Cross-batch reader resolution via cm.reader_chapters + hold enforcement + bundle without review binding
        tpl_profile = json.loads((_REPO_ROOT / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
        tpl_profile["novel_id"] = "demo"
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            (ws / "core").mkdir()
            (ws / "core" / "WORKSPACE.json").write_text(
                json.dumps({"schema_version": 1, "workspace_id": "untw-universal-workspace"}), encoding="utf-8"
            )
            nd = ws / "novels" / "demo"
            b1 = nd / "batches" / "C1_2"
            b2 = nd / "batches" / "C3_4"
            b1.mkdir(parents=True)
            b2.mkdir(parents=True)
            (nd / "NOVEL_PROFILE.json").write_text(json.dumps(tpl_profile, ensure_ascii=False), encoding="utf-8")
            (b1 / "BATCH_STATE.json").write_text(
                json.dumps({"novel_id": "demo", "batch_id": "C1_2", "edition_id": "main", "stage": "W5", "chapters_hold": []}),
                encoding="utf-8",
            )
            (b2 / "BATCH_STATE.json").write_text(
                json.dumps({"novel_id": "demo", "batch_id": "C3_4", "edition_id": "main", "stage": "W5", "chapters_hold": [4]}),
                encoding="utf-8",
            )
            (b1 / "Reader_CURRENT.txt").write_text("Chapter 1: One\nBody 1\n\nChapter 2: Two\nBody 2[[note: note two]]\n", encoding="utf-8")
            (b2 / "Reader_CURRENT.txt").write_text("Chapter 3: Three\nBody 3\n\nChapter 4: Four\nHeld body\n", encoding="utf-8")

            # Cross-batch chapters 2-3 resolves cleanly across C1_2 and C3_4
            chs = hako_pub._load_chapters_from_reader(ws, "demo", None, "2-3")
            self.assertEqual([x["chapter_num"] for x in chs], [2, 3])
            self.assertIn("[[note: note two]]", chs[0]["text"])

            self.assertEqual(len(hako_pub._load_chapters_from_reader(ws,"demo",None,"3-4")),2)

            # export-bundle writes zero review binding and verify-bundle validates bytes strictly
            out_dir = ws / "bundle_out"
            rc, res, _ = hako_pub._dispatch(
                ["--workspace", str(ws), "export-bundle", "--novel", "demo", "--chapters", "2-3", "--out-dir", str(out_dir)]
            )
            self.assertEqual(rc, c.EXIT_OK)
            bundle_doc = json.loads((out_dir / "publish_bundle.json").read_text(encoding="utf-8"))
            self.assertNotIn("review", bundle_doc)
            self.assertEqual([x["chapter_num"] for x in bundle_doc["chapters"]], [2, 3])
            ver = hako_pub.verify_bundle(out_dir, res["bundle_sha256"], workspace=ws)
            self.assertEqual(ver["status"], "BYTES_VERIFIED")
            self.assertEqual(ver["verified"], 2)
            self.assertFalse(ver["remote_authorized"])

    def test_base_dataclasses_roundtrip(self) -> None:
        hunk = pub_base.RemoteEditHunk(
            before="old",
            after="new",
            before_context="<p>pre ",
            after_context=" post</p>",
            local_left_len=7,
            local_right_len=9,
            local_context_unique=True,
        )
        self.assertEqual(pub_base.RemoteEditHunk.from_dict(hunk.to_dict()), hunk)
        delta = pub_base.RemoteEditDelta(
            adapter_name="hako",
            site=SITE,
            series_id="8",
            book_id="9",
            chapter_id="42",
            chapter_num=1,
            category="convert",
            source_op="sync",
            run_id="r1",
            reason="fix",
            before_sha256="a" * 64,
            after_sha256="b" * 64,
            hunks=[hunk.to_dict()],
            recorded_at="2026-12-16T00:00:00Z",
        )
        self.assertEqual(pub_base.RemoteEditDelta.from_dict(delta.to_dict()), delta)
        uplan = pub_base.RemoteUndoPlan(
            adapter_name="hako",
            chapter_id="42",
            status="READY",
            live_sha256="b" * 64,
            delta_after_sha256="b" * 64,
            preserved_intervening_edits=False,
            candidate_row={"chapter_id": "42", "content": "SECRET_FULL_BODY"},
            candidate_sha256="c" * 64,
        )
        self.assertNotIn("SECRET_FULL_BODY", json.dumps(uplan.to_dict()))
        self.assertEqual(uplan.to_dict()["candidate_sha256"], "c" * 64)


if __name__ == "__main__":
    unittest.main()


class TestPacketChain(unittest.TestCase):
    def setUp(self):
        from unittest.mock import MagicMock, patch
        from contextlib import ExitStack
        h = hako_pub
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        nd = self.nd = self.root / "novels/demo"
        nd.mkdir(parents=True)
        self.jobs = dict(novel="demo", site=SITE, category="convert", series="2", book="3",
                         expires="2099-01-01T00:00:00+00:00")
        books, titles = {"3": ["7","8"], "4": []}, {"3":"One","4":"Two"}
        content = "<p>" + "A long opening paragraph. " * 10 + "</p><p>The old word stays here.</p>"
        rows = {cid:dict(chapter_id=cid,title="Title "+cid,content=content,complete="1") for cid in books["3"]}
        server=_FakeHakoServer(series_id="2",books=books,titles=titles,rows=rows)
        self.books,self.rows=server.books,server.rows
        request,old_get,old_post=server.request,server._get,server._post
        ledger = h.load_hako_ledger(nd, novel_id="demo", base_url=SITE)
        ledger.update(series_id="2", book_id="3", chapters={x:dict(chapter_id=x,book_id="3") for x in ("7","8")})
        h.save_hako_ledger(nd,ledger)
        self.request = request
        self.posts = []
        def get(*a,**kw):
            r=old_get(*a,**kw)
            if not hasattr(r,"headers"):
                r.headers={}
            return r
        def post(url,**kw):
            self.posts.append(url.split("/")[-1])
            if url.endswith("/store") or url.endswith("/batch-store"):
                cid = str(90+len(self.posts))
                self.books["3"].append(cid)
                if url.endswith("/batch-store"):
                    title, body = kw["multipart"]["chapters_file"]["buffer"].decode().strip().splitlines()
                    self.rows[cid] = dict(chapter_id=cid, title=title[4:], complete="1", content=f"<p>{body}</p>")
                    return Obj(status=200,headers={},text=lambda:"")
                fields=kw["form"]
                self.rows[cid] = dict(chapter_id=cid,title=fields["title"],complete="1",content=fields["content"])
                return Obj(status=302,headers={"location":f"/action/chapter/{cid}/edit"})
            return old_post(url,**kw)
        request.get.side_effect=get
        request.post.side_effect=post
        browser=MagicMock()
        self.launch=browser.chromium.launch_persistent_context
        self.launch.return_value.request=request
        module=MagicMock()
        module.sync_playwright.return_value.__enter__.return_value=browser
        stack.enter_context(patch.object(h,"importlib",Obj(import_module=lambda name: module)))
        stack.enter_context(patch.object(h,"require_playwright_or_fail"))
        stack.enter_context(patch.object(h,"load_hako_config",return_value=dict(
            base_url=SITE,browser_profile_dir=str(self.root),delay_min_sec=.001,delay_max_sec=.001)))
        self.sleep=stack.enter_context(patch.object(h.time,"sleep"))
        stack.enter_context(patch.object(h.c,"get_novel_dir",return_value=nd))
        stack.enter_context(patch.object(h.c,"novel_commit_lock",return_value=MagicMock()))
        stack.enter_context(patch.object(h,"_profile_lock",return_value=MagicMock()))

    def write(self,name,**kw):
        path=self.nd/"staging"/name/("update.json" if "items" in kw else "request.json")
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(json.dumps({**self.jobs,"run":name,**kw}).encode())
        return path

    def call(self,*names,apply=False,sync=False):
        flags=["sync" if sync else "manage","--novel","demo","--site",SITE]
        for name in names:
            flags.extend(["--packet",name])
        if apply:
            flags.append("--apply")
        return hako_pub._run_http(self.root,hako_pub.build_parser().parse_args(flags))

    def prepare(self):
        for name in ("a","b"):
            self.write(name,op="batch",rows=[dict(title=name,text="Body "+name)])
        self.write("c",op="create",title="c",content='<p>Text <img src="https://example.org/a.png"></p>')
        self.call("a","b","c")
        self.assertEqual(self.posts,[])
        self.launch.reset_mock()

    def test_append_chain_and_inspect(self):
        h=hako_pub
        args=h.build_parser().parse_args(["inspect","--site",SITE,"--series","2","--category","convert"])
        self.assertEqual(h._run_http(self.root,args),dict(status="OK",books=["3","4"]))
        self.prepare()
        result=self.call("a","b","c",apply=True)
        self.assertEqual(self.launch.call_count,1)
        self.assertEqual(self.posts,["batch-store","batch-store","store"])
        self.assertEqual([r["status"] for r in result["packets"]],["OK"]*3)
        self.assertEqual(self.books["3"],["7","8","91","92","93"])
        with self.assertRaises(h.HakoPublishError):
            self.call("a","b","c",apply=True)
        self.assertEqual(len(self.posts),3)

    def test_edit_chain(self):
        for cid,row in self.rows.items():
            self.write(cid,op="edit",id=cid,before_sha256=hako_pub._digest(row),
                       edits=[["old word","new word"]],reason="fix")
        self.call("7","8")
        self.launch.reset_mock()
        self.call("7","8",apply=True)
        self.assertEqual((self.launch.call_count,self.posts),(1,["update","update"]))

    def test_update_then_noop_rechecks_membership(self):
        from unittest.mock import patch
        items = []
        for cid in ("7", "8"):
            row = dict(self.rows[cid])
            after = dict(row, content=row["content"].replace("old word", "new word"))
            items.append(dict(chapter_num=int(cid), before=row, after=after, edits=[["old word","new word"]],
                              reason="fix", allow_title=False))
        self.rows["8"].update(items[1]["after"])
        self.write("mixed", items=items, purpose="update", owner="self",
                   order_sha256=hako_pub._digest([["3","4"],["7","8"]]))
        with patch.object(hako_pub, "_inventory", wraps=hako_pub._inventory) as inventory:
            self.call("mixed", sync=True, apply=True)
        self.assertEqual(self.posts, ["update"])
        self.assertGreaterEqual(inventory.call_count, 2)

    def test_sync_chain(self):
        for cid,row in self.rows.items():
            item=dict(chapter_num=int(cid),before=row,after=dict(row,content=row["content"].replace("old word","new word")),
                      edits=[["old word","new word"]],reason="fix",allow_title=False)
            self.write(cid,items=[item],purpose="update",owner="self",order_sha256=hako_pub._digest([["3","4"],["7","8"]]))
        self.call("7","8",sync=True,apply=True)
        self.assertEqual((self.launch.call_count,self.posts),(1,["update","update"]))

    def test_drift_and_preflight(self):
        self.prepare()
        path=self.nd/"staging/b/prepared.json"
        doc=json.loads(path.read_bytes())
        for key,value in [("book","4"),("expires","2000-01-01T00:00:00+00:00"),("op","delete")]:
            path.write_bytes(json.dumps(dict(doc,request={**doc["request"],key:value})).encode())
            with self.assertRaises(hako_pub.HakoPublishError):
                self.call("a","b",apply=True)
        path.write_bytes(json.dumps(doc).encode())
        self.books["3"].reverse()
        with self.assertRaises(hako_pub.HakoPublishError):
            self.call("a","b",apply=True)
        self.assertEqual(self.posts,[])

    def test_lagged_read_and_changed_next_packet(self):
        from unittest.mock import patch
        h=hako_pub
        self.prepare()
        original=h._admin_snapshot
        snapshots=[]
        def lag(*args):
            if self.posts and not snapshots:
                snapshots.append(True)
                path=self.nd/"staging/b/prepared.json"
                path.write_bytes(path.read_bytes()+b" ")
                return json.loads((self.nd/"staging/a/prepared.json").read_bytes())["state"],""
            return original(*args)
        with patch.object(h,"_admin_snapshot",lag), self.assertRaises(h.HakoPublishError) as caught:
            self.call("a","b","c",apply=True)
        self.sleep.assert_any_call(2)
        self.assertEqual(caught.exception.code,"HAKO_PACKET_CHANGED")
        self.assertEqual([p["status"] for p in caught.exception.details["packets"]],["OK","NOT_RUN","NOT_RUN"])
        self.assertEqual(self.posts,["batch-store"])

    def test_uncertain_write_stays_pending(self):
        self.prepare()
        original=self.request.post.side_effect
        def lost(*args,**kw):
            original(*args,**kw)
            raise TimeoutError()
        self.request.post.side_effect=lost
        for _ in range(2):
            with self.assertRaises(hako_pub.HakoPublishError):
                self.call("a","b",apply=True)
        self.assertTrue(hako_pub.load_hako_ledger(self.nd,novel_id="demo")["admin_runs"]["a"]["pending"])
        self.assertEqual(len(self.posts),1)

    def test_html_text_only_and_safe_paths(self):
        same=hako_pub._same_created_html
        self.assertTrue(same('<p id="1">&quot;don&#x27;t&quot;</p>',"""<p>"don&apos;t"</p>"""))
        for raw,expected in [("&amp;#x27;","'"),('<img alt="&apos;">',"""<img alt="'">"""),("a","b"),("<p>a</p>","a")]:
            self.assertFalse(same(raw,expected))
        for text in ("   *** Chapter","[note7]",'<img src="X">'):
            with self.assertRaises(hako_pub.HakoPublishError):
                hako_pub.batch_txt([("Title",text)])

        for bad in ("novels/demo/publish/hako_ledger.json","../outside"):
            with self.assertRaises(c.UNTWError):
                c.assert_no_junction_escape(Path(bad),self.nd)
        for good in ("publish/hako_ledger.json","novels/demo_extra/ledger.json"):
            self.assertEqual(c.assert_no_junction_escape(Path(good),self.nd),self.nd/good)
            self.assertEqual(c.assert_no_junction_escape(self.nd/good,self.nd),self.nd/good)

    def test_cleanup_failure_never_replays(self):
        from unittest.mock import patch
        h=hako_pub
        self.prepare()
        with patch.object(h, "_scrub_manage_files", side_effect=OSError()), self.assertRaises(h.HakoPublishError) as err:
            self.call("a","b",apply=True)
        self.assertTrue(err.exception.details["verified_saved"])
        self.assertEqual(err.exception.details["packets"][0]["status"],"VERIFIED_CLEANUP_FAILED")
        with self.assertRaises(h.HakoPublishError):
            self.call("a","b",apply=True)
        self.assertEqual(self.posts,["batch-store"])

    def test_outside_append_duplicate_and_no_replay(self):
        from unittest.mock import patch
        h=hako_pub
        self.write("first",op="create",title="same",content="<p>A</p>")
        self.write("second",op="create",title="same",content="<p>B</p>")
        with self.assertRaises(h.HakoPublishError):
            self.call("first","second")
        self.prepare()
        orig=h._verify_admin
        def outside(*a):
            result=orig(*a)
            self.books["3"].append("8877")
            return result
        with patch.object(h,"_verify_admin",outside), self.assertRaises(h.HakoPublishError) as caught:
            self.call("a","b",apply=True)
        self.assertEqual(caught.exception.code,"HAKO_ORDER_DRIFT")
        self.assertEqual(len(self.posts),1)

    def test_429_on_batch_stops(self):
        self.prepare()
        self.request.post.side_effect=lambda *a,**kw: Obj(status=429,headers={"retry-after":"120"})
        with self.assertRaises(hako_pub.HakoPublishError) as caught:
            self.call("a","b",apply=True)
        self.assertEqual(self.request.post.call_count,1)
        from datetime import datetime, timezone
        self.assertEqual(caught.exception.code,"HAKO_RATE_LIMIT")
        when=datetime.fromisoformat(caught.exception.details["retry_after"])
        self.assertAlmostEqual((when-datetime.now(timezone.utc)).total_seconds(),120,delta=5)
        self.assertIn("Retry-After",str(caught.exception))

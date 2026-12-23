"""Release regressions. No network or private workspace required."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import patch

from core.workflow.helpers import _common as cm, review, terms, export, batch
from core.workflow.publishers import hako as h
from core.workflow.crawlers import hako as crawler


class ReleaseChecks(unittest.TestCase):
    def test_scope_disjoint_and_no_master_mutation(self):
        t = dict(source="安",target="An",canonical_id="T1",senses=[dict(usage_type="proper",meaning="An")])
        terms.set_use(t, dict(target="Anna",from_chapter=101,edition_id="e"))
        seen = terms.project([t],"e",[101])[0]
        self.assertEqual(seen["senses"][0]["meaning"],"Anna")
        self.assertEqual(t["senses"][0]["meaning"],"An")
        self.assertEqual(terms.project([t],"e",[100])[0]["target"],"An")
        self.assertEqual(terms.project([t],"other",[101])[0]["target"],"An")
        self.assertEqual(terms.mismatches([dict(t,target="Ann")]),["T1"])
        self.assertFalse(terms.mismatches([dict(t,target="Ann",senses=t["senses"]*2)]))
        with self.assertRaises(ValueError):
            terms.normalize_watch([dict(term_source="A",source="B",branch="C",target="Anna",condition="name")],strict=True)

    def test_sparse_keep_and_dense(self):
        story="".join(f"{n} "+("x"*120)+"\n\n" for n in range(120))
        full=dict(source=story,target=story,source_line=1,target_line=1)
        scene=full.copy()
        review.compact_scene(scene,[dict(after_line=121,after="X"),dict(line=123,keep="Y")])
        self.assertIn("67 ",scene["target"])
        self.assertNotIn("68 ",scene["target"])
        self.assertTrue(scene["source_sliced"])
        self.assertIn("36 ",scene["source"])
        dense=full.copy()
        review.compact_scene(dense,[dict(after_line=1,after=story)])
        self.assertEqual(dense,full)

    def test_blank_lines_and_resumed_dialogue(self):
        text="Chapter 1\nA\n\n\nB\n---\nLời tác giả: Cảm ơn.\n\n“Go!”\n[[note: X]]"
        out=export.process_author_notes(text,{},chapter_num=1,strip_override=True)[0]
        self.assertIn("A\n\n\nB",out)
        self.assertIn("“Go!”",out)
        self.assertIn("[[note: X]]",out)
        self.assertNotIn("Cảm ơn",out)

    def test_unclosed_note_with_unspaced_dialogue(self):
        for lead in ("", "Story.\n"):
            for scene in ("“Go!”","He turned.\n“Go!”","Text[[note: X]]"):
                text="Chapter 1\n"+lead+"---\nLời tác giả: Cảm ơn.\n"+scene
                out=export.process_author_notes(text,{},chapter_num=1,strip_override=True)[0]
                self.assertIn(scene,out)
                self.assertNotIn("Cảm ơn",out)

    def test_link_identity_deadline_and_owned_metadata(self):
        import os
        import stat
        def sample(links, inode=42, attrs=0):
            return NS(st_mode=stat.S_IFREG, st_nlink=links, st_dev=1, st_ino=inode,
                      st_file_attributes=attrs)
        one, two = sample(1), sample(2)
        with patch.object(cm.os, "name", "nt"), patch.object(cm.time, "sleep") as wait:
            from unittest.mock import Mock
            path = Mock()
            path.lstat.return_value = path.stat.return_value = one
            self.assertTrue(cm.unique_link(path))
            wait.assert_not_called()
            for last in [sample(1, 43), sample(1, attrs=1024), sample(0)]:
                path.lstat.side_effect = path.stat.side_effect = [two, last]
                self.assertFalse(cm.unique_link(path))
            path.lstat.side_effect = [two, two, two, two, two, one]
            with patch.object(cm.time, "monotonic", return_value=1):
                self.assertTrue(cm.unique_link(path))
            self.assertEqual([v.args[0] for v in wait.call_args_list], [.025, .05, .1, .15])
            with patch.object(cm.time, "monotonic", return_value=1):
                for last, accepted in [(one, True), (two, False), (sample(1, 43), False)]:
                    wait.reset_mock()
                    path.lstat.side_effect = [two] * 21 + [last] * 4
                    self.assertEqual(cm.unique_link(path), accepted)
                    waited = sum(c.args[0] for c in wait.call_args_list)
                    self.assertGreaterEqual(waited, 8)
                    self.assertLessEqual(waited, 10)
            path.lstat.side_effect = [two, two, one]
            with patch.object(cm.time, "monotonic", side_effect=[0, 10.1, 10.1, 10.1]):
                self.assertFalse(cm.unique_link(path))
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            stage = root / "stage"
            stage.mkdir()
            ini = stage / "Desktop.INI"
            ini.write_bytes(b"ini")
            other = root / "other"
            os.link(ini, other)
            self.assertFalse(cm.os_metadata(ini))
            with self.assertRaises(OSError):
                cm._rmdir_owned(root, stage)
            self.assertTrue(ini.exists())
            other.unlink()
            extra = stage / "Thumbs.db"
            extra.touch()
            with self.assertRaises(OSError):
                cm._rmdir_owned(root, stage)
            self.assertTrue(ini.exists())
            extra.unlink()
            cm._rmdir_owned(root, stage)
            self.assertFalse(stage.exists())

    def test_windows_readonly_owned_stage(self):
        import os
        import stat
        if os.name != "nt":
            self.skipTest("Windows file attributes")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            stage = root / ".intent_stage_qa"
            stage.mkdir()
            ini = stage / "desktop.ini"
            ini.write_bytes(b"ini")
            for path in (ini, stage):
                path.chmod(stat.S_IREAD)
                self.assertTrue(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
            self.assertEqual(stage.lstat().st_file_attributes & 0x11, 0x11)
            other = root / "alias"
            os.link(ini, other)
            try:
                with self.assertRaises(OSError):
                    cm._rmdir_owned(root, stage)
                for path in (ini, stage):
                    self.assertTrue(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
                other.chmod(stat.S_IWRITE)
                other.unlink()
                ini.chmod(stat.S_IREAD)
                cm._rmdir_owned(root, stage)
                self.assertFalse(stage.exists())
            finally:
                for path in (other, ini, stage):
                    if path.exists():
                        path.chmod(stat.S_IWRITE)

    def test_recover_matches_only_discovered_intent(self):
        from contextlib import contextmanager
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            name = "intent_abc.json"
            for rel in ("history/" + name, "batches/C1_1/history/" + name):
                p = root / rel
                p.parent.mkdir(parents=True)
                p.write_bytes(b"{}")

                @contextmanager
                def locked(folder, *, recover, authorize_recovery):
                    self.assertTrue(recover)
                    self.assertFalse(authorize_recovery(folder, {"changed": True}))
                    yield authorize_recovery(folder, {})

                def allowed(value):
                    return batch.cmd_recover(root, NS(novel="demo", intent=value))["recovered"]
                with patch.object(cm, "get_novel_dir", return_value=root), patch.object(cm, "novel_commit_lock", locked):
                    for good in (name, rel, rel.replace("/", "\\")):
                        self.assertTrue(allowed(good), good)
                    for bad in ("../" + name, "history/../" + name, "history//" + name,
                                str(p), "other/" + name, "history\\" + name + ":stream", "intent_x.json"):
                        self.assertFalse(allowed(bad), bad)
                    if rel.startswith("batches/"):
                        self.assertFalse(allowed("history/" + name))
                    (p.parent / "intent_second.json").write_bytes(b"{}")
                    self.assertFalse(allowed(rel))
                    (p.parent / "intent_second.json").unlink()
                p.unlink()

    def test_init_asset_folders(self):
        for folder in ("covers", "banners", "illustrations"):
            p = Path(__file__).resolve().parents[3] / "novels/_template/assets" / folder
            self.assertEqual((p / ".gitkeep").read_bytes(), b"# keep\n")

    def test_os_noise_and_stage_guidance(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td).resolve()
            (d/"desktop.ini").write_text("ini")
            (d/"Thumbs.db").mkdir()
            self.assertEqual(list(cm.work_members(d)),[d/"Thumbs.db"])
        root=Path(__file__).resolve().parents[3]
        rules=(root/"AGENTS.md").read_text(encoding="utf8")
        for key in ("429","inherit","open_questions","uncertain_items","/compact"):
            self.assertIn(key,rules)
        self.assertIn("w4-native",(Path(batch.__file__).parents[1]/"stages/W4_READER_QA.md").read_text(encoding="utf8"))
        guide=(root/"docs/GEMINI_TASK_USER_SKILL.md").read_text(encoding="utf8")
        for key in ("_drive_superseded","application/octet-stream","hydrate --zip","export-bundle"):
            self.assertIn(key,guide)

    def test_crawl_range_via_parser(self):
        plan=NS(all_chapters=lambda:[NS(chapter_id=str(n),global_index=n) for n in (1,2,3,4)])
        def offline(**kw):
            return crawler._select_chapters(plan,**{k:kw[k] for k in ("all_flag","volumes_expr","range_expr","chapters_expr")})
        with patch.object(crawler,"run_hako_crawl",side_effect=offline):
            _,rows,_=crawler._dispatch(["hako","--range","2-3"])
        self.assertEqual([x.global_index for x in rows],[2,3])

    def test_verified_create_and_exact_markup(self):
        self.assertTrue(h._same_created_html('<p class="x" id="1">','<p class="x">'))
        self.assertFalse(h._same_created_html('<p class="x" id="1">','<p class="y">'))
        self.assertFalse(h._same_created_html('<p id="1">','<p id="2">'))
        self.assertTrue(h._same_created_html('<p id="1">','<p id="1">'))
        before=dict(books=["1"],chapters={"1":[]},titles={"1":"Book"})
        after=dict(before,chapters={"1":["51"]})
        job=dict(op="create",site="https://example.com",book="1",series="8",chapter_num=2,title="Title")
        fields=dict(title="Title",content="<p>Hi</p>")
        observed=dict(row=dict(fields,complete="1",content='<p id="81">Hi</p>'),notes=[])
        with patch.object(h,"_admin_snapshot",return_value=(after,None)),patch.object(h,"_admin_editor",return_value=(observed,None)):
            def verify():
                return h._verify_admin(None,job,before,None,dict(fields=fields,before=None),"/action/chapter/51/edit")[2]
            result=verify()
            observed["row"]["content"]='<p id="81"><i>Hi</i></p>'
            with self.assertRaises(h.HakoPublishError):
                verify()
        for status in ("deleted","pending_request","unknown_submit","remote_verified"):
            ledger=dict(chapters={"2":dict(sync_status=status,chapter_id="40",remote_notes=["old"])})
            h._finish_admin(ledger,dict(results=[]),job,None,after,result.copy())
            row=ledger["chapters"]["2"]
            if status=="deleted":
                self.assertEqual(row["chapter_id"],"51")
                self.assertTrue(row["url"].endswith("/truyen/8/c51"))
                self.assertNotIn("remote_notes",row)
            else:
                self.assertEqual(row["chapter_id"],"40")
        req=dict(op="delete",ids=["51","52"],expected_order=["51","52","53"])
        run=dict(results=[dict(id="51",status="DELETED"),dict(id="52",status="PENDING_REQUEST")])
        self.assertEqual(h._remaining(req,run)["expected_order"],["52","53"])
        self.assertEqual(len(req["expected_order"]),3)

    def test_edition_and_multi_delete_scope(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td).resolve()
            b=d/"batches"/"B"
            b.mkdir(parents=True)
            (b/"BATCH_STATE.json").write_text('{"edition_id":"b"}')
            with patch.object(cm,"load_novel_profile",return_value=dict(editions=[dict(edition_id=k) for k in "ab"])):
                self.assertEqual(h._bundle_edition(d,d,"B",None),"b")
                with self.assertRaises(h.HakoPublishError):
                    h._bundle_edition(d,d,None,None)
                with self.assertRaises(h.HakoPublishError):
                    h._bundle_edition(d,d,"B","a")
        job=dict(op="delete",ids=["1","2"],expected_order=["1","2","3"])
        pending=dict(results=[dict(status="PENDING_REQUEST",id="1")])
        self.assertEqual(h._remaining(job,pending)["expected_order"],job["expected_order"])

    def test_preferences_and_lane_priority(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td).resolve()
            (d/"user_config").mkdir()
            (d/"user_config"/"USER_PREFERENCES.json").write_text('{"default_w3_lane":"agent_direct"}')
            self.assertEqual(cm.lane_defaults(d,"A",None,None,{},"external_adapter"),("agent_direct","agent_direct"))
            self.assertEqual(cm.lane_defaults(d,"A",None,None,dict(default_w3_lane="external_adapter"),"agent_direct")[0],"external_adapter")
            self.assertEqual(cm.lane_defaults(d,"A","agent_direct",None,dict(default_w3_lane="external_adapter"),"external_adapter")[0],"agent_direct")

    def test_lock_and_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            args=NS(subcommand="inspect",series="1")
            with h._profile_lock(td,args):
                with self.assertRaises(h.HakoPublishError) as exc:
                    with h._profile_lock(Path(td).resolve()/".",args):
                        self.fail("contended lock")
                self.assertEqual(exc.exception.code,"HAKO_BUSY")
            with h._profile_lock(td,args):
                pass
        a,b=["https://"+x for x in sorted(h.ALLOWED_HAKO_HOSTS)[:2]]
        req=dict(site=a,series="8",url=a+"/truyen/8-book/c1?x=2")
        self.assertEqual(h._preview_site(req,b)["url"],b+"/truyen/8-book/c1?x=2")
        self.assertEqual(req["site"],a)
        self.assertEqual(h._preview_site(dict(req,site=b),b)["url"],b+"/truyen/8-book/c1?x=2")
        with self.assertRaises(h.HakoPublishError):
            h._preview_site(dict(req,id="10"),b)
        with self.assertRaises(h.HakoPublishError):
            h._preview_site(dict(req,series="80"),b)

    def test_empty_book_and_http_stop(self):
        site="https://example.com"
        req=NS(get=lambda *a,**kw:NS(status=403,url=site+"/p?x=1#f"))
        with self.assertRaises(h.HakoPublishError) as e:
            h._get(req,site,"/p?x=1#f")
        self.assertEqual(e.exception.details,dict(status=403,url=site+"/p"))
        with patch.object(h,"_get",return_value="/action/series/2/manage"),patch.object(h,"_read_order",side_effect=[["3"],[]]) as read:
            self.assertEqual(h._inventory(None,site,"2","3","translation","self",allow_empty=True),(["3"],[]))
            self.assertTrue(read.call_args.kwargs["allow_empty"])

    def test_trailing_titled_multi_para_author_note_stripped(self):
        for header in ("Lời tác giả: Về Kỷ Nguyên Thứ Ba và xin nghỉ phép", "Lời tác giả:"):
            text = (
                "Chương 731: Khép lại\n\nÁnh chiều tà dần tắt.\n\n---\n"
                + header
                + "\n\nKỷ Nguyên Thứ Hai đã khép lại rồi, viết được hơn bốn triệu chữ.\n\n"
                "Mình xin nghỉ phép vài ngày để chuẩn bị đại cương cho phần sau.\n\n"
                "Hẹn gặp lại mọi người vào thứ Sáu nhé.\n"
            )
            cleaned, stripped, warnings = export.process_author_notes(text, {"strip_in_publish": True}, chapter_num=731)
            self.assertTrue(stripped)
            self.assertEqual(warnings, [])
            self.assertIn("Ánh chiều tà dần tắt.", cleaned)
            self.assertNotIn("Kỷ Nguyên Thứ Hai", cleaned)
            self.assertNotIn("thứ Sáu", cleaned)

    def test_short_sentence_author_note_preserves_dialogue_free_narrative(self):
        prose1 = "Hắn bước ra khỏi cửa, trời đổ mưa tầm tã suốt dọc con phố vắng không một bóng người. Màn sương lạnh len lỏi qua từng khe áo, khiến bước chân hắn chùng xuống đôi chút."
        prose2 = "Phía cuối ngõ, ánh đèn dầu hắt ra một vệt sáng mờ nhạt trên nền đá ướt đẫm, báo hiệu đêm nay sẽ chẳng hề yên ả."
        for header in ("Lời tác giả: Cảm ơn mọi người đã đọc!", "Lời tác giả: Chương này tác giả sửa nhẹ một câu."):
            text = f"Chương 10: Mưa đêm\n\nĐoạn mở đầu.\n\n---\n{header}\n\n{prose1}\n\n{prose2}\n"
            cleaned, _, _ = export.process_author_notes(text, {"strip_in_publish": True}, chapter_num=10)
            self.assertNotIn("Lời tác giả", cleaned)
            self.assertIn(prose1, cleaned)
            self.assertIn(prose2, cleaned)
        top_text = f"Chương 10: Mưa đêm\n\n---\nLời tác giả: Về chương này\n\n{prose1}\n\n{prose2}\n"
        top_cleaned, _, _ = export.process_author_notes(top_text, {"strip_in_publish": True}, chapter_num=10)
        self.assertIn(prose1, top_cleaned)
        self.assertIn(prose2, top_cleaned)

# Release 13 cases
import unittest

class TestRevision13(unittest.TestCase):
    def test_release_digest_and_weekly_check(self):
        import tempfile,json
        from pathlib import Path
        from unittest.mock import patch
        from core.workflow.helpers import integrity as i
        with tempfile.TemporaryDirectory() as d:
            path = Path(d).resolve()
            (path/"user_config").mkdir()
            (path/"core/shared/system_patches").mkdir(parents=True)
            f = path/"user_config/USER_PREFERENCES.json"
            f.write_text('{"preserve":"ok"}',encoding="utf8")
            tag = "v1.8.1"
            with patch.object(i,"_latest_release",return_value=({"tag_name":tag},True)) as request:
                self.assertEqual(i._check_reminder(path,preview=True),{"due":True})
                request.assert_not_called()
                self.assertTrue(i._check_reminder(path)["available"])
                self.assertFalse(i._check_reminder(path)["due"])
                request.assert_called_once()
            self.assertEqual(json.loads(f.read_text(encoding="utf8"))["preserve"],"ok")
            name = i._PRODUCT+"-1.8.1-source.zip"
            data = {"SHA256SUMS.txt":("0"*64+"  "+name).encode(),name:b"abc"}
            info = dict(tag_name=tag,assets=[dict(name=k,size=len(v),browser_download_url=i._RELEASE+tag+"/"+k) for k,v in data.items()])
            with patch.object(i,"_latest_release",return_value=(info,True)), patch.object(i,"_fetch_release",side_effect=lambda url,n:data[url.split("/")[-1]]):
                with self.assertRaisesRegex(ValueError,"SHA-256"):
                    i._download_release(path,path)
                self.assertFalse((path/name).exists())


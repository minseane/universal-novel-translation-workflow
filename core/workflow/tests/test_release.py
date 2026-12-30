"""Release regressions. No network or private workspace required."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import patch

from core.workflow.helpers import _common as cm, review, terms, export, batch
from core.workflow.publishers import hako as h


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
            for release, accepted in [(12, True), (16, False)]:
                clock = [0.0]
                wait.side_effect = lambda dt: clock.__setitem__(0, clock[0]+dt)
                path.lstat.side_effect = lambda: one if clock[0] >= release else two
                with patch.object(cm.time, "monotonic", side_effect=lambda: clock[0]):
                    self.assertEqual(cm.unique_link(path), accepted)
                self.assertGreaterEqual(clock[0], min(release, 15))
                self.assertLessEqual(clock[0], 15)
            wait.side_effect = None
            path.lstat.side_effect = [two, two, one]
            with patch.object(cm.time, "monotonic", side_effect=[0, 15.1, 15.1, 15.1]):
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

    def test_owned_stage_short_windows_lock_and_foreign_data(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            stage = root/"stage"
            stage.mkdir()
            src = stage/"payload"
            src.write_bytes(b"abc")
            digest = cm.sha256_file(src)
            def locked(fn, victim, count):
                def attempt(p):
                    nonlocal count
                    if p == victim and count:
                        count -= 1
                        raise PermissionError()
                    return fn(p)
                return attempt
            with patch.object(Path,"unlink",locked(Path.unlink,src,2)), patch.object(
                    Path,"rmdir",locked(Path.rmdir,stage,1)), patch.object(cm.time,"sleep"):
                cm._release_owned(root,stage,[(src,digest)])
            self.assertFalse(stage.exists())
            stage.mkdir()
            src.write_bytes(b"other")
            cm._release_owned(root,stage,[(src,digest)])
            self.assertEqual(src.read_bytes(),b"other")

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
        for key in ("429","mid-tier","Zero-Shell","--delta-from","open_questions","uncertain_items","/compact"):
            self.assertIn(key,rules)
        for retired in ("subagents/qa/","export-bundle","verify-bundle"):
            self.assertNotIn(retired,rules)
        self.assertIn("w4-native",(Path(batch.__file__).parents[1]/"stages/W4_READER_QA.md").read_text(encoding="utf8"))
        guide=(root/"docs/GEMINI_TASK_USER_SKILL.md").read_text(encoding="utf8")
        for key in ("_drive_superseded","application/octet-stream","hydrate --zip","w5-export","--delta-from","Zero-Shell"):
            self.assertIn(key,guide)
        self.assertNotIn("export-bundle",guide)

    def test_standalone_clean(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from core.workflow.helpers import batch
        ws = Path(batch.__file__).resolve().parents[3]
        with TemporaryDirectory() as tmp:
            src = Path(tmp)/"raw.txt"
            dest = Path(tmp)/"clean.txt"
            def clean(**kwargs):
                a = SimpleNamespace(**(dict(source=str(src), novel=None, edition=None, apply=False,
                    source_encoding=None, source_lang="zh", heading_regex=r"^001 ",out=str(dest)) | kwargs))
                return batch.cmd_clean_source(a,ws)
            text = "序\r\n001 二合一\r\n  正文  \r\n\r\n求月票\r\nPS：今天的故事是真事。  "
            raw = text.encode("utf-8-sig")
            src.write_bytes(raw)
            data = clean()
            self.assertEqual(data["preserved_preamble_bytes"],5)
            self.assertEqual(data["removed_lines"],1)
            with self.assertRaises(Exception):
                clean(apply=True,plan_sha=data["plan_sha256"],heading_regex="^001")
            self.assertFalse(dest.exists())
            for path in (src,ws/"novels"/"bad.txt",ws/"tools"/"bad.txt"):
                with self.assertRaises(Exception):
                    clean(apply=True,plan_sha=data["plan_sha256"],out=str(path))
            clean(apply=True,plan_sha=data["plan_sha256"])
            self.assertEqual(dest.read_bytes(),text.replace("求月票\r\n","").encode())
            self.assertEqual(src.read_bytes(),raw)
            with self.assertRaises(Exception):
                clean(apply=True,plan_sha=data["plan_sha256"])
            with self.assertRaises(Exception):
                clean(heading_regex="[")

    def test_standalone_unicode_and_output_paths(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from core.workflow.helpers import batch
        ws = Path(batch.__file__).resolve().parents[3]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root/"source.txt"
            out = root/"new.txt"
            intro = "前言\u2028第二段\r\n"
            text = intro+"第1章 开端\n第一段\u2029第二段。\n第2章 继续\n正文\u0085不能删。\n求月票！\n"
            src.write_bytes(text.encode())
            args = SimpleNamespace(source=str(src), novel=None, edition=None, apply=False,
                                   source_encoding=None,source_lang="zh",out=str(out))
            def clean():
                return batch.cmd_clean_source(args,ws)
            preview = clean()
            self.assertEqual(preview["preserved_preamble_bytes"],len(intro.encode()))
            self.assertEqual([x["line"] for x in preview["removed_preview"]],[6])
            args.apply, args.plan_sha = True, preview["plan_sha256"]
            clean()
            self.assertEqual(out.read_bytes(),text.removesuffix("求月票！\n").encode())
            for leaf in [".git/a.txt", "new2.txt.", "new3.txt "]:
                with self.assertRaises(batch.c.UNTWError):
                    batch._standalone_out(root/leaf,ws)

    def test_proposal_keys_before_qa(self):
        from core.workflow.helpers import _common as cm
        a = dict(term_cn="星",proposed_target="Sao",variants=["星星"],chapters=[2])
        b = dict(source="星",target="Sao",chapters=[3])
        for row in (a,b):
            cm.normalize_proposal(row,"p")
        self.assertEqual(a["qa_id"],b["qa_id"])
        self.assertEqual(a["source_variants"],["星星"])
        with self.assertRaises(cm.UNTWError):
            cm.normalize_proposal(dict(source="星",term_source="木"),"p")
        with self.assertRaises(cm.UNTWError):
            cm.normalize_proposal(dict(target="Sao",proposed_target="Khác"),"p")

    def test_qa218_wide_cr(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from core.workflow.helpers import batch
        ws = Path(batch.__file__).resolve().parents[3]
        with TemporaryDirectory() as tmp:
            intro = "Intro\rLine2\r\n"
            text = intro+"第1話 開始\r\n本文一行目。\r\nブックマークお願いします\r\n本文二行目。\r第2話 次\n終。"
            for enc in ("utf-16-le","utf-16-be","utf-32-le","utf-32-be","utf-16","utf-32"):
                with self.subTest(enc=enc):
                    src = Path(tmp)/"source.txt"
                    dest = Path(tmp)/(enc+".txt")
                    src.write_bytes(text.encode(enc))
                    args = SimpleNamespace(source=str(src),novel=None,edition=None,apply=False,
                                           source_encoding=enc,source_lang="ja",out=str(dest))
                    data = batch.cmd_clean_source(args,ws)
                    self.assertEqual(data["preserved_preamble_bytes"],len(intro.encode()))
                    args.apply,args.plan_sha = True,data["plan_sha256"]
                    batch.cmd_clean_source(args,ws)
                    self.assertEqual(dest.read_bytes(),text.replace("ブックマークお願いします\r\n","").encode())

    def test_standalone_afterwords(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from core.workflow.helpers import batch
        ws = Path(batch.__file__).resolve().parents[3]
        with TemporaryDirectory() as tmp:
            for lang, enc, intro, tail, noise in [
                ("ja","cp932","物語","あとがき","評価お願いします"),
                ("ko","cp949","이야기","작가의 말","무단 전재 금지")]:
                src = Path(tmp)/lang
                out = src.with_suffix(".txt")
                lines = [intro,"001 A",intro,tail,noise]
                src.write_bytes(("\n".join(lines)+"\n").encode(enc))
                a = SimpleNamespace(novel=None,source=str(src),source_lang=lang,
                    source_encoding=enc,apply=False,out=str(out),heading_regex=r"^001 ")
                res=batch.cmd_clean_source(a,ws)
                self.assertEqual(res["removed_lines"],1)
                a.apply,a.plan_sha=True,res["plan_sha256"]
                batch.cmd_clean_source(a,ws)
                self.assertEqual(out.read_bytes(),("\n".join(lines[:-1])+"\n").encode())

    def test_own_story_range(self):
        args = h.build_parser().parse_args(["pull","--novel","Demo","--chapters","2-3"])
        self.assertEqual((args.chapters, args.apply), ("2-3", False))

    def test_same_created_html(self):
        self.assertTrue(h._same_created_html('<p class="x" id="1">','<p class="x">'))
        self.assertFalse(h._same_created_html('<p class="x" id="1">','<p class="y">'))
        self.assertFalse(h._same_created_html('<p id="1">','<p id="2">'))
        self.assertTrue(h._same_created_html('<p id="1">','<p id="1">'))

    def test_preferences_and_lane_priority(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td).resolve()
            (d/"user_config").mkdir()
            (d/"user_config"/"USER_PREFERENCES.json").write_text(
                '{"default_w3_lane":"external_adapter","address_style":"friendly","lang_proficiency":{"zh":"basic"}}',
                encoding="utf-8",
            )
            self.assertFalse(hasattr(cm, "lane_defaults"))
            prefs = batch._resume_prefs(d)
            self.assertEqual(prefs.get("address_style"), "friendly")
            self.assertEqual(prefs.get("language_proficiency"), {"zh": "basic"})
            self.assertNotIn("default_w3_lane", prefs)

    def test_profile_lock(self):
        with tempfile.TemporaryDirectory() as td:
            args=NS(subcommand="inspect",series="1")
            with h._profile_lock(td,args):
                with self.assertRaises(h.HakoPublishError) as exc:
                    with h._profile_lock(Path(td).resolve()/".",args):
                        self.fail("contended lock")
                self.assertEqual(exc.exception.code,"HAKO_BUSY")
            with h._profile_lock(td,args):
                pass

    def test_http_stop_strips_query_and_fragment(self):
        site="https://example.com"
        req=NS(get=lambda *a,**kw:NS(status=403,url=site+"/p?x=1#f"))
        with self.assertRaises(h.HakoPublishError) as e:
            h._get(req,site,"/p?x=1#f")
        self.assertEqual(e.exception.details,dict(status=403,url=site+"/p"))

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


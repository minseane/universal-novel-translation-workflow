"""P0.2 / §3 W3 / §4 / §8 A4 & A5 coverage for UNTW: radar, reader, delta-from, family scan, spacing/quotes, export."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

from core.workflow.helpers import _common as cm
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar, review

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _ns(**kw):
    return Namespace(**kw)


def _init_novel(ws: Path, novel_id: str = "P02_DEMO",
                *, blank_line_policy: str = "single_blank_between_paragraphs") -> Path:
    if not (ws / "core" / "workflow" / "schemas").is_dir():
        shutil.copytree(_REPO_ROOT / "core" / "workflow" / "schemas", ws / "core" / "workflow" / "schemas")
    if not (ws / "presets").is_dir():
        shutil.copytree(_REPO_ROOT / "presets", ws / "presets")
    if not (ws / "novels" / "_template").is_dir():
        shutil.copytree(_REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    if not (ws / "core" / "WORKSPACE.json").is_file():
        shutil.copy2(_REPO_ROOT / "core" / "WORKSPACE.json", ws / "core" / "WORKSPACE.json")
    batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", novel_id,
                     "--source-lang", "zh", "--target-lang", "en"])
    nd = ws / "novels" / novel_id
    prof = cm.read_json_file(nd / "NOVEL_PROFILE.json")
    prof["blank_line_policy"] = blank_line_policy
    prof["source_eol"] = "LF"
    prof["trailing_eol"] = True
    cm.atomic_write_json(nd / "NOVEL_PROFILE.json", prof)
    return nd


def _init_batch(nd: Path, batch_id: str, chapters: list[int], source: str, raw0: str,
                *, reader: str | None = None, origin: str = "w3_direct",
                w3_merged_sha: str | None = "a" * 64) -> Path:
    bd = nd / "batches" / batch_id
    for sub in ("staging", "history", "exports"):
        (bd / sub).mkdir(parents=True, exist_ok=True)
    src_bytes = source.encode("utf-8")
    raw_bytes = raw0.encode("utf-8")
    (bd / "SOURCE_CLEAN.txt").write_bytes(src_bytes)
    (bd / "RAW0.txt").write_bytes(raw_bytes)
    if reader is not None:
        (bd / "Reader_CURRENT.txt").write_bytes(reader.encode("utf-8"))
    prof = cm.read_json_file(nd / "NOVEL_PROFILE.json")
    state = {
        "schema_version": 1,
        "novel_id": nd.name,
        "batch_id": batch_id,
        "edition_id": prof["primary_edition_id"],
        "stage": "W4",
        "chapter_range": {"start": chapters[0], "end": chapters[-1]},
        "active_chapters": chapters,
        "excluded_chapters": [],
        "title_only": [],
        "source_clean_sha": cm.sha256_bytes(src_bytes),
        "raw0_origin": origin,
        "updated_at": "2026-01-01T00:00:00Z",
    }
    if w3_merged_sha:
        state["w3_merged_sha"] = w3_merged_sha
    cm.atomic_write_json(bd / "BATCH_STATE.json", state)
    return bd


class TestP02ReviewRadarExportUNTW(unittest.TestCase):
    def test_estimate_union_is_local_to_each_group(self):
        from unittest.mock import patch
        items = [dict(chapter_id=c,line=i,keep=f"text {i}") for c in [1,2] for i in [1,2]]
        scenes = {c:dict(target_context=["[L1] text 1","[L2] text 2","[L3] reply"]) for c in [1,2]}
        packet = dict(items=items,chapters=scenes)
        anchors = [[(10,"common line"),(11,"answer")],[(11,"answer"),(12,"next")]]*2
        with patch.object(review,"QA_ITEMS",2):
            groups = review._review_groups(packet,anchors)
        self.assertEqual(len(groups),2)
        for view,refs in groups:
            body = review.review_text(view,refs)
            self.assertEqual(body.count("[ESTIMATED SOURCE]"),2)
            for clue in ("[L10] common line","[L11] answer","[L12] next","[L3] reply","text 1","text 2"):
                self.assertEqual(body.count(clue),1)

    def test_watchlist_coordinates_are_relative(self):
        hit = dict(check="w4_watchlist_hit",chapter_id=9,detail="B T4 → Moon (unaligned)",
                   source_chapter_lines=[2,4,6],severity="warning")
        text = cm._reading_radar(hit)
        self.assertIn("in-chapter source line(s): 2,4,6",text)
        self.assertIn(hit["detail"],text)
        protected = dict(hit, check_exceptions=[dict(line=4, text="Moon")])
        self.assertEqual(cm._reading_radar(protected), protected)
        hit.pop("source_chapter_lines")
        self.assertEqual(cm._reading_radar(hit),hit)

    def test_visible_markers_and_game_tags(self):
        for tag in ("[UNCLEAR: 暗杀]", "[đoạn này nguồn OCR hỏng nặng]", "【原文缺失】",
                    "［原文判読不能］", "[원문 판독 불가]", "[thiếu nguồn]", "[corrupted source]"):
            self.assertTrue(cm.find_editorial_placeholders("Title\n" + tag), tag)
        self.assertFalse(cm.find_editorial_placeholders(
            "[OCR enabled] [Hệ thống: đã mở khóa OCR] 【原文阅读奖励】［OCRスキル獲得］ [원문 보기]"))

    def test_direct_blocks_manual_warns_even_on_noop(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws)
            text = "Chapter 1: One\n\n[UNCLEAR: ...] The woman stood by the door and waited for her friend to arrive.\n"
            bd = _init_batch(nd, "C1", [1], "第1章 一\n她在门口等朋友。\n", text,
                             origin="manual", w3_merged_sha=None)
            incoming = bd/"staging/incoming.txt"
            (bd/"RAW0.txt").rename(incoming)
            args = _ns(novel=nd.name,batch=bd.name,origin="w3_direct",raw0=str(incoming))
            with self.assertRaisesRegex(cm.UNTWError,"EDITORIAL_PLACEHOLDER"):
                integrity.cmd_intake_raw0(ws,args)
            args.origin = "manual"
            for _ in range(2):
                result = integrity.cmd_intake_raw0(ws,args)
                self.assertEqual(result["warnings"][0]["line_samples"],[3])
            self.assertEqual(result["status"],"NOOP")
            self.assertEqual((bd/"RAW0.txt").read_bytes(),incoming.read_bytes())

    def test_direct_reader_and_accept_cannot_publish_markers(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws)
            text = "Chapter 1: One\nAlpha.\n"
            bd = _init_batch(nd, "C1", [1], "第1章 一\n内容。\n", text, reader=text)
            args = dict(novel=nd.name, batch=bd.name)
            patch = bd / "staging" / "bad.json"
            bad = "[UNCLEAR: 猫]"
            patch.write_text(json.dumps({"edits":[dict(chapter_id=1,line=2,before="Alpha.",after=bad)]}),encoding="utf8")
            for preview in (True, False):
                with self.assertRaisesRegex(cm.UNTWError, "EDITORIAL_PLACEHOLDER"):
                    guarded_patch.cmd_apply_reader(ws, _ns(**args, subcommand="apply-reader", chapters=None,
                        draft=False, reader=None, out=None, edition=None, patch_file=str(patch),
                        stdin=False, check_only=preview, chapter=None, before=None, after=None,
                        previous=None, next=None, delete_line=False))
            review.run(ws, _ns(**args,subcommand="begin-w4",reopen=False,chapters=None))
            draft = bd / "staging/W4.txt"
            draft.write_bytes(text.replace("Alpha.",bad).encode())
            with self.assertRaisesRegex(cm.UNTWError, "EDITORIAL_PLACEHOLDER"):
                review.run(ws, _ns(**args,subcommand="accept-w4",accept=cm.sha256_file(draft)))
            self.assertEqual((bd / "Reader_CURRENT.txt").read_bytes(),text.encode())

    def test_rolling_checkpoint_revert_and_reopened_family(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws)
            text = "Chapter 1: One\r\nMajor here.\r\nEnd.\r\nMajor here.\r\n"
            bd = _init_batch(nd,"C1",[1],"第1章 一\n少校。\n结束。\n少校。\n",text,reader=text)
            args = dict(novel=nd.name,batch=bd.name)
            review.run(ws, _ns(**args,subcommand="begin-w4",reopen=False,chapters=None))
            d = bd / "staging"
            draft, meta, keep = d/"W4.txt", d/"W4.json", d/"keep.json"
            def build(name, sha=None, lines=(), chapters=None):
                keep.write_text(json.dumps([dict(chapter_id=1,line=n) for n in lines]),encoding="utf8")
                return review.run(ws,_ns(**args,subcommand="build-review-pkg",delta_from=sha,
                    keep=str(keep),debug_json=False,full_scenes=False,out_dir=str(d/name),chapters=chapters,json=True))
            first = build("full",lines=[2,4])
            draft.write_bytes(text.replace("Major","Captain",1).encode())
            second = build("d1",first["candidate_sha"])
            self.assertEqual(second["changes"],1)
            self.assertIn("Delta baseline = prior candidate SHA",Path(second["read_parts"][0]).read_text("utf8"))
            self.assertIn("Unchanged chapters · C1",Path(first["diff_report"]).read_text("utf8"))
            self.assertEqual(second["keep"],0)
            mark = cm.read_json_file(meta)["review_mark"]
            self.assertEqual([k["line"] for k in mark["keep"]],[4])
            self.assertEqual(mark["sha"],second["candidate_sha"])
            self.assertEqual(build("reopen",mark["sha"],[4])["remaining_in_batch"],1)
            draft.write_bytes(text.encode())
            third = build("d2",mark["sha"])
            self.assertEqual(third["remaining_in_batch"],1)
            self.assertEqual(cm.read_json_file(meta)["review_mark"]["hunks"],[])
            self.assertEqual(build("nochange",third["candidate_sha"])["changes"],0)
            # A user edit after the last QA must not leave a stale report.
            draft.write_bytes(text.replace("Major","General",1).encode())
            frozen = {f:f.read_bytes() for f in (draft,meta,bd/"Reader_CURRENT.txt",bd/"BATCH_STATE.json") if f.exists()}
            def render(notes=None,out=None):
                return review.run(ws,_ns(**args,subcommand="render-report",report_notes=notes,out_dir=out))
            data=render()
            note=d/"reason.json"
            key=data.pop("keys")[0]
            key.update(group="Editing",reason="PRIVATE217")
            for bad in [dict(data,basis_sha="f"*64),dict(data,candidate_sha="f"*64),
                        dict(data,notes=[key,key]),dict(data,notes=[dict(key,chapter_id=99)])]:
                note.write_text(json.dumps(bad),encoding="utf8")
                with self.assertRaises(cm.UNTWError):
                    render(str(note),str(d/"bad"))
                self.assertFalse((d/"bad").exists())
            note.write_text(json.dumps(data),encoding="utf8")
            self.assertEqual(len(render(str(note),str(d/"partial"))["missing_keys"]),1)
            note.write_text(json.dumps(dict(data,notes=[key])),encoding="utf8")
            for folder in [d/"full"/"out",bd/"outside",d/"partial"]:
                with self.assertRaises(cm.UNTWError):
                    render(str(note),str(folder))
            out=render(str(note),str(d/"human"))
            self.assertFalse(out["missing_keys"])
            self.assertIn("PRIVATE217",Path(out["diff_report"]).read_text("utf8"))
            self.assertEqual(frozen,{f:f.read_bytes() for f in frozen})
            # Exercise a later blind package without advancing the last reviewed mark.
            review.run(ws,_ns(**args,subcommand="build-review-pkg",delta_from=None,
                       keep=None,debug_json=True,full_scenes=False,out_dir=str(d/"later"),chapters=None,json=True))
            self.assertEqual(meta.read_bytes(), frozen[meta])
            self.assertNotIn(b"PRIVATE217",meta.read_bytes())
            for name in ("full","d1","later"):
                for file in (d/name).rglob("*"):
                    if file.is_file():
                        self.assertNotIn(b"PRIVATE217",file.read_bytes())
            result=review.run(ws,_ns(**args,subcommand="accept-w4",accept=cm.sha256_file(draft)))
            report=Path(result["diff_report"]).read_text("utf8")
            self.assertIn("**General** here.",report)
            self.assertIn("KEEP C1 · Major here.",report)
            self.assertNotIn("General",Path(third["diff_report"]).read_text("utf8"))
            self.assertEqual((bd/"Reader_CURRENT.txt").read_bytes(),text.replace("Major","General",1).encode())

    def test_family_owner_keeps_outside_hits_and_flat_context(self):
        from unittest.mock import patch
        items = [dict(chapter_id=n,before="Blue\n",after="Red\n",before_line=n,after_line=n) for n in (2,3)]
        packet = dict(items=items,chapters={n:dict(target_context=[f"[L{n}] Red",f"[L{n+1}] Red"]) for n in (2,3)},
                      remaining_in_batch=[dict(first_chapter=2,before="Blue",after="Red",lines=[(1,1)])])
        with patch.object(review,"QA_ITEMS",1):
            views = review._review_groups(packet,["a","b"])
        self.assertEqual([len(v.get("remaining_in_batch",[])) for v,_ in views],[1,0])
        body = review.review_text(*views[0])
        self.assertEqual(body,review.review_text(*views[0]))
        self.assertNotIn("[L2] Red",body)
        self.assertIn("[L3] Red",body)
        self.assertEqual(len(packet["chapters"][2]["target_context"]),2)

    def test_delta_keeps_short_address_without_flooding_reader(self):
        from types import SimpleNamespace
        changes = [dict(chapter_id=1,after_line=i,before=x,after=y)
                   for i,(x,y) in enumerate([("the","radio"),("and","not"),("ngài","cô")],1)]
        _,hits = review.patch_signals(changes,{2:SimpleNamespace(start_line=9,raw_bytes=("the and ngài\n"*420).encode())})
        self.assertEqual([h["before"] for h in hits],["ngài"])
        text = review.review_text(dict(chapters={},items=[],remaining_in_batch=hits))
        self.assertIn('"total_hits":420',text)
        self.assertLess(max(map(len,text.splitlines())),500)
        self.assertEqual(hits[0]["lines"][-1],(2,428))

    def test_delta_from_two_pass_keep_relocation_net_family_and_errors(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws)
            src = (
                "第1章 一\n小队出发。\n小队队长点头。\n"
                "第2章 二\n少校说不行。\n保持原句。\n少校离开。\n少校回头。\n"
                "第3章 三\n小队抵达。\n普通句子。\n"
            )
            rdr = (
                "Chapter 1: One\nSquad set out.\nSquad leader nodded.\n"
                "Chapter 2: Two\nMajor said no.\nKeep this line intact.\nMajor left.\nMajor looked back.\n"
                "Chapter 3: Three\nSquad arrived.\nOrdinary line.\n"
            )
            bd = _init_batch(nd, "C1_3", [1, 2, 3], src, rdr, reader=rdr)
            (bd / "staging" / "W3_HANDOFF.md").write_text("- [ ] Verify Major title\n", encoding="utf-8")
            (bd / "staging" / "w3_newterms_merged.json").write_text(
                json.dumps({"terms": [{"source": "小队", "target": "Platoon", "category": "org"}],
                            "check": [{"signals": [{"check": "unbalanced quotes"}]}]}),
                encoding="utf-8",
            )

            # begin-w4 returns handoff_files, w3_newterms_summary, open_questions
            b_res = review.run(ws, _ns(subcommand="begin-w4", novel=nd.name, batch=bd.name, reopen=False, chapters=None))
            self.assertTrue(any("W3_HANDOFF.md" in p for p in b_res["handoff_files"]))
            self.assertEqual(b_res["w3_newterms_summary"].get("org"), 1)
            self.assertEqual(b_res["w3_newterms_summary"].get("check/unbalanced quotes"), 1)
            self.assertTrue(any("Major" in q["text"] for q in b_res["open_questions"]))

            # Pass 1: patch C3 ("Squad" -> "Platoon") via apply-reader; preview == write signals & reverse hit in C1!
            patch1 = bd / "staging" / "p1.json"
            patch1.write_text(json.dumps({
                "edits": [{"chapter_id": 3, "line": 10, "before": "Squad arrived.", "after": "Platoon arrived."}]
            }), encoding="utf-8")
            args_p1 = _ns(subcommand="apply-reader", novel=nd.name, batch=bd.name, draft=True, reader=None, out=None,
                          edition=None, patch_file=str(patch1), stdin=False, check_only=True,
                          chapter=None, before=None, after=None, previous=None, next=None, delete_line=False)
            prev1 = guarded_patch.cmd_apply_reader(ws, args_p1)
            args_p1.check_only = False
            wri1 = guarded_patch.cmd_apply_reader(ws, args_p1)
            self.assertEqual(prev1["batch_remaining_hits"], wri1["batch_remaining_hits"])
            rem_lines = {tuple(x) for h in wri1["batch_remaining_hits"] for x in h["lines"]}
            self.assertIn((1, 2), rem_lines)
            self.assertIn((1, 3), rem_lines)

            # Full review #1 with KEEP on C2 line 6 (KEEP-only chapter included!)
            keep_file = bd / "staging" / "keep.json"
            keep_file.write_text(json.dumps([{"chapter_id": 2, "line": 6, "text": "Keep this line intact."}]), encoding="utf-8")
            pkg1 = review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                                      out_dir=str(bd / "staging" / "pkg1"), keep=str(keep_file),
                                      delta_from=None, debug_json=False, full_scenes=False, chapters=None, json=True))
            self.assertEqual(pkg1["json_bytes"], 0)
            self.assertGreater(pkg1["reading_bytes"], 0)
            self.assertFalse((bd / "staging" / "pkg1" / "independent.json").exists())
            self.assertTrue((bd / "staging" / "pkg1" / "w4_diff_report.md").is_file())
            self.assertEqual(pkg1["required_chapters"], [2, 3])
            self.assertGreaterEqual(pkg1["remaining_in_batch"], 1)
            sha1 = pkg1["candidate_sha"]
            sliced = review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                out_dir=str(bd / "staging" / "part"), keep=str(keep_file), delta_from=None,
                debug_json=False, full_scenes=False, chapters="2", json=True))
            self.assertEqual(sliced["remaining_in_batch"],0)
            self.assertEqual(sliced["unassigned_remaining_in_batch"][0]["first_chapter"],3)
            self.assertIn((1,2),sliced["unassigned_remaining_in_batch"][0]["lines"])


            # Debug build does NOT overwrite review_mark
            _ = review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                                   out_dir=str(bd / "staging" / "pkg1_dbg"), keep=str(keep_file),
                                   delta_from=None, debug_json=True, full_scenes=False, chapters=None, json=True))
            self.assertTrue((bd / "staging" / "pkg1_dbg" / "independent.json").is_file())
            self.assertEqual(cm.read_json_file(bd / "staging" / "W4.json")["review_mark"]["sha"], sha1)

            # Pass 2: insert line in C2 (shifting KEEP L6 -> L7!) + change first "Major" -> "Captain"
            draft = bd / "staging" / "W4.txt"
            d_txt = draft.read_bytes().decode("utf-8")
            d_txt = d_txt.replace("Major said no.\n", "Inserted line.\nCaptain said no.\n", 1)
            draft.write_bytes(d_txt.encode("utf-8"))

            # Delta review from sha1
            # Relocated saved L6 and the explicit current L7 without text refer to the same KEEP.
            keep_file.write_text(json.dumps([{"chapter_id": 2, "line": 7}]), encoding="utf-8")
            pkg2 = review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                                      out_dir=str(bd / "staging" / "pkg2_delta"), keep=str(keep_file),
                                      delta_from=sha1, debug_json=True, full_scenes=False, chapters=None, json=True))
            self.assertEqual(pkg2["delta_from"], sha1)
            self.assertEqual(pkg1["guide_paths"], pkg2["guide_paths"])
            self.assertEqual(pkg1["guide_paths"], sliced["guide_paths"])
            self.assertEqual(pkg2["keep"], 1)
            pkt2 = cm.read_json_file(bd / "staging" / "pkg2_delta" / "independent.json")
            self.assertEqual(sorted({x["chapter_id"] for x in pkt2["items"]}), [2])
            keep_item = [x for x in pkt2["items"] if "keep" in x][0]
            self.assertEqual(keep_item["line"], 7)
            rem2 = {tuple(pt) for h in pkt2["remaining_in_batch"] for pt in h["lines"]}
            self.assertNotIn((1, 2), rem2)
            self.assertIn((2, 8), rem2)
            self.assertIn((2, 9), rem2)
            rep_txt = Path(pkg2["diff_report"]).read_text(encoding="utf-8")
            self.assertIn("C3", rep_txt)
            self.assertIn("C2", rep_txt)
            self.assertIn("Net edits · 2 · Chapters · 2", rep_txt)

            # Wrong delta-from SHA fails
            with self.assertRaises(cm.UNTWError):
                review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                                   out_dir=str(bd / "staging" / "pkg_bad_sha"), keep=None,
                                   delta_from="0" * 64, debug_json=False, full_scenes=False, chapters=None, json=True))

            # Tampered checkpoint hunk bounds fail closed
            bad_info = {"review_mark": {"sha": sha1, "hunks": [{"before_line": 0, "before": "", "after": "X\n"}]}}
            with self.assertRaises(cm.UNTWError):
                review._reconstruct(rdr.encode("utf-8"), bad_info, sha1, cm.load_novel_profile(ws, nd))

            # Ambiguous KEEP fails closed
            dup_keep = bd / "staging" / "dup_keep.json"
            dup_keep.write_text(json.dumps([{"chapter_id": 2, "line": 6, "text": "Keep this line intact."}]), encoding="utf-8")
            draft.write_bytes(d_txt.replace("Major looked back.\n", "Keep this line intact.\nMajor looked back.\n", 1).encode("utf-8"))
            with self.assertRaises(cm.UNTWError):
                review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                                   out_dir=str(bd / "staging" / "pkg_ambig"), keep=str(dup_keep),
                                   delta_from=None, debug_json=False, full_scenes=False, chapters=None, json=True))

            # 1-byte tamper -> accept-w4 fails
            draft.write_bytes((d_txt + " ").encode("utf-8"))
            with self.assertRaises(cm.UNTWError):
                review.run(ws, _ns(subcommand="accept-w4", novel=nd.name, batch=bd.name,
                                   accept=pkg2["candidate_sha"], reason=None))

            # Exact SHA -> accept-w4 succeeds
            draft.write_bytes(d_txt.encode("utf-8"))
            acc = review.run(ws, _ns(subcommand="accept-w4", novel=nd.name, batch=bd.name,
                                     accept=pkg2["candidate_sha"], reason=None))
            self.assertEqual(Path(acc["reader"]).read_bytes().decode("utf-8"), d_txt)

    def test_patch_signals_boundaries_cast_distant_and_mech_grouping(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws)
            filler_src = "".join(f"旁白第{i}行。\n" for i in range(1, 51))
            filler_dst = "".join(f"Narration line {i}.\n" for i in range(1, 51))
            src = f"第1章 远距\n田岛看向赫利俄斯。\n{filler_src}赫利俄斯说不行。\n"
            rdr = f"Chapter 1: Far\nTajima looked at Helios.\n{filler_dst}Helios said no.\n"
            bd = _init_batch(nd, "C1_1", [1], src, rdr, reader=rdr)
            cm.atomic_write_json(nd / "MASTER_GLOSSARY.json", {
                "schema_version": 2, "updated_at": "2026-01-01T00:00:00Z", "novel_id": nd.name,
                "terms": [
                    {"canonical_id": "T1", "source": "田岛", "target": "Tajima", "category": "entity.character", "decision_status": "approved"},
                    {"canonical_id": "T2", "source": "赫利俄斯", "target": "Helios", "category": "entity.character", "decision_status": "approved"},
                ],
            })
            edge = {"id": "e_th", "from": {"ids": ["T1"]}, "to": {"ids": ["T2"]}, "from_ch": 1, "through_ch": 1, "call": "Brother"}
            cm.atomic_write_json(nd / "CAST_RELATIONS.json", {"schema_version": 1, "novel_id": nd.name, "relations": [edge]})

            review.run(ws, _ns(subcommand="begin-w4", novel=nd.name, batch=bd.name, reopen=False, chapters=None))
            draft = bd / "staging" / "W4.txt"
            draft.write_bytes(rdr.replace("Helios said no.", "Helios said yes.").encode("utf-8"))
            review.run(ws, _ns(subcommand="build-review-pkg", novel=nd.name, batch=bd.name,
                               out_dir=str(bd / "staging" / "pkg_cast"), keep=None,
                               delta_from=None, debug_json=True, full_scenes=False, chapters=None, json=True))
            pkt = cm.read_json_file(bd / "staging" / "pkg_cast" / "independent.json")
            self.assertEqual(pkt["chapters"]["1"]["relations"], [edge])

            after_map = {
                1: SimpleNamespace(start_line=1, raw_bytes=(
                    "Chapter 1: Test\nAlpha Squadron moved.\nElite Squad ready.\nAlpha Squad held.\n"
                ).encode("utf-8"))
            }
            items = [
                {"chapter_id": 1, "before_line": 2, "after_line": 2,
                 "before": "Alpha Squad ran 10 km very fast forward and never stopped \"here\".\n",
                 "after": "Beta Team ran 20 km forward and the the stopped here.\n"},
                {"chapter_id": 1, "before_line": 3, "after_line": 3,
                 "before": "Squad ready.\n",
                 "after": "Elite Squad ready.\n"},
            ]
            sigs, rem = review.patch_signals(items, after_map)
            kinds = {s["check"] for s in sigs}
            for expected in ("numbers or units", "quotes or brackets", "negation", "deleted phrase", "new repetition"):
                self.assertIn(expected, kinds)
            alpha_hits = [h["lines"] for h in rem if h["before"] == "Alpha Squad"]
            self.assertEqual(alpha_hits, [[(1, 4)]])
            squad_hits = [h["lines"] for h in rem if h["before"] == "Squad"]
            # L3 is "Elite Squad" (skipped!), L4 is "Alpha Squad" (valid remaining hit!)
            self.assertEqual(squad_hits, [[(1, 4)]])

            # Adjacent dropped phrase merged with a changed number still flags 'deleted phrase'
            adj_sigs, _ = review.patch_signals([
                {"chapter_id": 1, "before_line": 2, "after_line": 2,
                 "before": "They ran very fast down the hill 10 km.\n",
                 "after": "They ran 20 km.\n"}
            ], after_map)
            self.assertIn("deleted phrase", {s["check"] for s in adj_sigs})

            # >=5 identical mechanical edits grouped
            mech_items = [{"chapter_id": 1, "before": "Old\n", "after": "New\n", "before_line": i, "after_line": i}
                          for i in range(2, 7)]
            mech_packet = {"items": mech_items, "chapters": {1: {"target_context": ["[L2] New"]}}, "shared_terms": []}
            mech_sources = [f"Source [L{i}]: 旧" for i in range(2, 7)]
            rendered = review.review_text(mech_packet, mech_sources)
            self.assertIn("[CHANGE x5 · C1 L2 -> L2, C1 L3 -> L3, C1 L4 -> L4, C1 L5 -> L5, C1 L6 -> L6]", rendered)

            # _safe_snippet never cuts inside words, combining marks, or 《ruby》 blocks
            ruby_line = "prefix ｜聖遺物《いぶつ》 middle text e\u0301 endword"
            snip = review._safe_snippet(ruby_line, pos=13, before=3, after=3)
            self.assertIn("｜聖遺物《いぶつ》", snip)
            snip_comb = review._safe_snippet("ab e\u0301 cd", pos=3, before=0, after=1)
            self.assertIn("e\u0301", snip_comb)

    def test_w4_verify_radar_exempt_and_quotes(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws)
            src = "第1章 A\n“甲。”\n第一行。\n第二行。\n第三行。\n第四行。\n"
            rdr = "Chapter 1: A\n“Alpha “\nLine one.\nLine two.\nLine three.\nLine four.\n"
            bd = _init_batch(nd, "C1_1", [1], src, rdr, reader=rdr)
            review.run(ws, _ns(subcommand="begin-w4", novel=nd.name, batch=bd.name, reopen=False, chapters=None))
            draft_sha = cm.sha256_file(bd / "staging" / "W4.txt")

            v_ok = batch.cmd_slice_window(ws, _ns(novel=nd.name, batch=bd.name, chapters="1", mode="w4-verify",
                                                  out_dir=str(bd / "staging" / "v_ok"), radar=None, lines="4",
                                                  draft_sha=draft_sha, debug_json=False))
            self.assertEqual(v_ok["json_bytes"], 0)
            self.assertEqual(v_ok["out"], v_ok["read_parts"][0])
            self.assertFalse((bd / "staging" / "v_ok" / "window.json").exists())
            self.assertIn("Source [L2]", Path(v_ok["read_parts"][0]).read_text(encoding="utf-8"))

            with self.assertRaises(cm.UNTWError):
                batch.cmd_slice_window(ws, _ns(novel=nd.name, batch=bd.name, chapters="1", mode="w4-verify",
                                               out_dir=str(bd / "staging" / "v_bad"), radar=None, lines="4",
                                               draft_sha="0" * 64, debug_json=False))

            # Radar boundary-checked exemption: "Arc" does NOT strip inside "Archon", while uses[].target IS exempted!
            terms = [{"target": "Arc", "uses": [{"target": "剑"}], "decision_status": "branch_b_watchlist"}]
            cleaned = radar._strip_exemptions_for_strays("Archon held Arc and 剑.", terms)
            self.assertIn("Archon", cleaned)
            self.assertNotIn(" 剑", cleaned)
            # Integrity exemption also respects uses[].target
            self.assertNotIn("剑", integrity._strip_exemptions("Hold 剑.", terms))

            # Quote balance catches wrong closing quote (““) and crossed nested quotes (“‘”’)
            self.assertTrue(integrity._bad_quote_balance("““"))
            self.assertTrue(integrity._bad_quote_balance("“‘”’"))
            self.assertFalse(integrity._bad_quote_balance("“‘’”"))
            q_warns = integrity._intake_quote_warnings([(1, src, rdr)])
            self.assertTrue(any(w["check"] == "unbalanced quotes" and w["paragraphs"] == [2] for w in q_warns))

    def test_export_a5_custom_hako_20_plus_1_and_scene_breaks(self):
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            nd = _init_novel(ws, "EXP_U21")
            txt_21 = "".join(f"Chapter {i}: Title {i}\n\nBody {i}.\n\n***\n\nEnd {i}.\n\n" for i in range(1, 22))
            src_21 = "".join(f"第{i}章 {i}\n文\n" for i in range(1, 22))
            bd = _init_batch(nd, "C1_21", list(range(1, 22)), src_21, txt_21, reader=txt_21)
            tpl = nd / "hako20.json"
            tpl.write_text(json.dumps({
                "split_mode": "every_n_chapters",
                "split_chapters": 20,
                "chapter_header_template": "*** Chapter {chapter}: {title}",
                "chapter_header_no_title_template": "*** Chapter {chapter}",
                "batch_filename_template": "Hako_{start:04d}_{end:04d}.txt",
            }), encoding="utf-8")
            rc, res, _ = export._dispatch([
                "--workspace", str(ws), "--json", "w5-export", "--novel", nd.name,
                "--chapters", "1-21", "--publish-only", "--publish-format", "custom",
                "--custom-template", str(tpl), "--out-dir", "h21",
            ])
            self.assertEqual(rc, cm.EXIT_OK, res)
            files = res["exported_files"]
            self.assertEqual(len(files), 2)
            p1 = Path(files["Hako_0001_0020.txt"]["path"]).read_text(encoding="utf-8")
            self.assertEqual(p1.count("\n\n*** Chapter "), 19)
            self.assertNotIn("\n\n\n*** Chapter ", p1)
            self.assertIn("*** Chapter 1: Title 1", p1)
            self.assertIn("* * *", p1)
            self.assertNotIn("\n***\n", p1)

class TestUserReport(unittest.TestCase):
    def test_report_counts_text_only(self):
        from types import SimpleNamespace
        for ending in ("\n","\r\n"):
            for width in (119,120):
                def part(char):
                    return SimpleNamespace(raw_bytes=(char*width+ending).encode(),chapter_num=1,start_line=1)
                before,after=part("a"),part("b")
                report=review.diff_report(review.changes(before,after),[1])
                self.assertEqual("|---|" in report,width<120)
            for text in ("a"*59+ending+"a"*59,ending+"a"*119):
                entry=dict(chapter_id=1,before_line=2,after_line=2,before=text+ending,after="b"*119+ending)
                self.assertIn("|---|",review.diff_report([entry],[1]))

    def test_reader_keep_and_heavy(self):
        item = dict(chapter_id=1, line=7, keep="Two")
        why = dict(chapter_id=1, line=7, reason="Intentional")
        notes = review._keep_index([item], [why])
        for bad in ([why, why], [dict(why, line=6)], [dict(why, reason="")]):
            with self.assertRaises(cm.UNTWError):
                review._keep_index([item], bad)
        row = dict(chapter_id=1, before_line=2, after_line=2, before="-5", after="5")
        note = dict(row, group="Meaning", reason="Wrong sign", heavy=True)
        idx = review._reason_index({(1,2,2):row}, dict(notes=[note]))
        report = review.diff_report([item, row], [1], idx, keeps=notes, vi=True)
        for expected in ("Nặng", "L2→2", "Wrong sign", "Intentional"):
            self.assertIn(expected, report)

    def test_boundaries(self):
        rows={(n,2,2):dict(chapter_id=n,before_line=2,after_line=2,before="a|b",after="a|c") for n in range(1,27)}
        for size,width,short in [(25,119,True),(26,1,False),(1,120,False)]:
            report=review.diff_report([dict(row,before="q"*width) for row in list(rows.values())[:size]],range(1,27))
            self.assertEqual("|---|" in report,short)
            self.assertIn(r"\|",report)
        note=dict(group_notes=[dict(before="a|b",after="a|c",group="Case",reason="Standardize")])
        with self.assertRaises(cm.UNTWError):
            review._reason_index(dict(list(rows.items())[:1]),note)
        pair = dict(list(rows.items())[:2])
        self.assertIn("× 2",review.diff_report(pair.values(),[1,2],review._reason_index(pair,note)))
        self.assertNotIn("|---|",review.diff_report([],[]))
        five=dict(list(rows.items())[:5])
        idx=review._reason_index(five,note)
        self.assertIn("× 5",review.diff_report(five.values(),range(1,6),idx))
        for n in [180,181]:
            a="x "+"a " * ((n-2)//2)+(" " if n%2 else "")
            old,new=review._display_pair(a,"z"+a[1:])
            self.assertEqual("..." in old,n>180)
        a="First "+"あ "*101+"｜森《もり》 a\u0301 "+"あ "*101+"last"
        old,new=review._display_pair(a,a.replace("First","Start").replace("last","end").replace("a\u0301","e"))
        for value in ("First","last","森《もり》","a\u0301"):
            self.assertIn(value,old)
        self.assertIn("<br>",review._display_pair("","a\nb")[1])

    def test_group_before_sampling(self):
        def family(word,target,n):
            return dict(first_chapter=1,before=word,after=target,lines=[[1,i] for i in range(n)])
        rows=[family("old","A",51),family("old","B",51),family("雪","Y",51),family("word","X",50),
              family("old","C",51),family("old","D",51)]
        rows[-1]["lines"][6]=[1,100]
        rows[-2]["first_chapter"]=2
        rows.extend([family("như","B",51), family("Nơi","C",51),family("nhu\u031b","E",51),family("một nơi","D",51)])
        packet=dict(items=[],chapters={},remaining_in_batch=rows)
        out=review.review_text(packet)
        self.assertIn('["A","B"]',out)
        self.assertEqual(out.count('"before":"old"'),3)
        self.assertLess(out.index("雪"),out.index("old"))
        self.assertLess(out.index("word"),out.index("old"))
        for word in ("như","Nơi","nhu\u031b"):
            self.assertLess(out.index("một nơi"),out.index(word))
        self.assertEqual(len(rows[0]["lines"]),51)
        import json
        def samples(word, n, *targets):
            pkt=dict(packet,remaining_in_batch=[family(word,t,n) for t in targets])
            line=next(x for x in review.review_text(pkt).splitlines() if x.startswith('{"before":'))
            return json.loads(line)
        self.assertEqual(samples("old",51,"A","B"),dict(before="old",after=["A","B"],total_hits=51,sample_lines=[[1,0]]))
        self.assertEqual(samples("nhu\u031b",51,"")["after"],"")
        self.assertEqual(len(samples("nhu\u031b",51,"")["sample_lines"]),1)
        self.assertEqual(len(samples("old",25,"a")["lines"]),25)
        for word,size in [("old",26),("old",50),("雪",51),("a b",51)]:
            self.assertEqual(len(samples(word,size,"Y")["sample_lines"]),10)
        for size in (26,51):
            sliced=rows[:2]
            sliced[0]=family("old","A",size)
            sliced[1]=family("old","B",size)
            sliced[1]["lines"][6]=[1,201]
            self.assertEqual(review.review_text(dict(packet,remaining_in_batch=sliced)).count('"before":"old"'),2)
        for size,width in [(251,5),(3,110000)]:
            packet=dict(items=[dict(chapter_id=i,line=1,keep="x"*width) for i in range(size)],
                        chapters={i:{} for i in range(size)})
            self.assertGreater(len(review._review_groups(packet,None)),1)

if __name__ == "__main__":
    unittest.main()

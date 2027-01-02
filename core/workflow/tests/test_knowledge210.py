"""Focused v2.1.0 P0.1 §3 A1/A2 tests for UNTW (terms, batch W1/W2/resume, guarded_patch term/relation, integrity W2 loader)."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.workflow.helpers import _common as cm
from core.workflow.helpers import batch, guarded_patch as gp, integrity, terms as tm


REPO_ROOT = Path(__file__).resolve().parents[3]


def _make_workspace(tmp: Path) -> Path:
    ws = tmp / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    for rel in ("core/WORKSPACE.json", "core/workflow/schemas", "novels/_template", "presets"):
        src = REPO_ROOT / rel
        dst = ws / rel
        if src.is_dir():
            shutil.copytree(src, dst)
        elif src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    (ws / "user_config").mkdir(parents=True, exist_ok=True)
    return ws


def _init_v2_novel(
    ws: Path,
    novel_id: str = "DemoKnow",
    *,
    eol: str = "LF",
    trailing_eol: bool = True,
    blank_policy: str = "single_blank_between_paragraphs",
) -> Path:
    batch._dispatch(["--workspace", str(ws), "--json", "init-novel", "--novel", novel_id, "--source-lang", "zh", "--target-lang", "en"])
    nd = ws / "novels" / novel_id
    prof_path = nd / "NOVEL_PROFILE.json"
    prof = cm.read_json_file(prof_path)
    prof["source_eol"] = eol
    prof["trailing_eol"] = trailing_eol
    prof["blank_line_policy"] = blank_policy
    cm.atomic_write_json(prof_path, prof, allowed_root=nd)
    master = {
        "schema_version": 2,
        "updated_at": "2026-12-26T00:00:00Z",
        "novel_id": novel_id,
        "terms": [],
    }
    cm.atomic_write_json(nd / "MASTER_GLOSSARY.json", master, allowed_root=nd)
    cast = {
        "schema_version": 1,
        "novel_id": novel_id,
        "relations": [],
    }
    cm.atomic_write_json(nd / "CAST_RELATIONS.json", cast, allowed_root=nd)
    (nd / "CANON_STYLE.md").write_text("# Canon\nKeep formal tone.\n", encoding="utf-8")
    return nd


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    return path


class TestKnowledge210UNTW(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="untw_know210_")
        self.tmp = Path(self._tmp.name)
        self.ws = _make_workspace(self.tmp)

    def tearDown(self):
        self._tmp.cleanup()

    def _patch_cli(self, nd, action, *args, fail=False):
        import subprocess, sys
        proc = subprocess.run([sys.executable,"-B",str(REPO_ROOT/"untw.py"),"patch","--workspace",
                               str(self.ws),"--json",action,"--novel",nd.name,*map(str,args)],
                              capture_output=True)
        self.assertEqual(bool(proc.returncode), fail, proc.stderr[:500])
        if "--full-output" not in args:
            self.assertLessEqual(len(proc.stdout),32768)
        return json.loads(proc.stdout)

    def test_field213_branch_note(self):
        nd = _init_v2_novel(self.ws)
        row = dict(op="add",source="山林",target="Grove",category="entity.location",
                   decision_status="branch_b_watchlist",remark="Forest only",usage_note="Forest only")
        path = _write_jsonl(nd/"batches/C1/staging/add.jsonl",[row])
        for flags in (["--check-only"],[]):
            term = self._patch_cli(nd,"term","--patch-file",path,*flags)["terms"][0]
            self.assertFalse(term.get("remark"))
            self.assertEqual(term["usage_note"],"Forest only")
        self.assertFalse(cm.read_json_file(nd/"MASTER_GLOSSARY.json")["terms"][0].get("remark"))

    def test_field213_safeguard_notes(self):
        from contextlib import redirect_stdout
        from io import StringIO
        nd = _init_v2_novel(self.ws)
        row = dict(op="add",source="山林",target="Grove",category="entity.location",
                   decision_status="branch_c_watchlist",remark="Forest only",usage_note="Forest only")
        path = nd/"batches/C1/staging/add.jsonl"
        def patch(rec,*flags):
            return self._patch_cli(nd,"term","--patch-file",_write_jsonl(path,[rec]),*flags)
        preview = patch(row,"--check-only")["terms"][0]
        self.assertFalse(preview.get("remark"))
        from core.workflow.helpers import batch
        self.assertIn("Forest only"," ".join(batch._window_glossary([preview], [], "山林",compact=True)[0]))
        note = "Forest only. " * 26
        out = patch(dict(row,scope="contextual",remark=note,usage_note=note),"--check-only")
        self.assertFalse(out["terms"][0].get("remark"))
        self.assertEqual(out["terms"][0]["usage_note"].strip(),note.strip())
        self.assertFalse(any("long remark" in w for w in out["warnings"]))
        self.assertTrue(any("long usage_note" in w for w in out["warnings"]))
        for pair in (dict(remark="forest only"),dict(remark="verify",usage_note="verify"),
                     dict(uses=[dict(from_chapter=3,through_chapter=4,target="Forest")])):
            term = patch(dict(row,**pair),"--check-only")["terms"][0]
            self.assertEqual(term["remark"],pair.get("remark",row["remark"]))
        term = patch(dict(row,remark="forest only"))["terms"][0]
        p = nd/"MASTER_GLOSSARY.json"
        master = cm.read_json_file(p)
        master["terms"][0]["remark"]="Forest only"
        cm.atomic_write_json(p,master)
        for key,other in [("remark","usage_note"),("usage_note","remark")]:
            out = patch(dict(op="update",canonical_id=term["canonical_id"],**{key:"changed"}),"--check-only")
            self.assertTrue(any(other in msg and term["canonical_id"] in msg for msg in out["warnings"]))
            self.assertEqual(out["terms"][0][other],"Forest only")
        text = StringIO()
        with redirect_stdout(text):
            cm.emit_result(dict(terms=[preview,term],total_matches=2),as_json=False)
        self.assertEqual(text.getvalue().count("Forest only"),2)
        self.assertIn("forest only",text.getvalue())

    def test_field213_w4_hints_retain_usage_only(self):
        from core.workflow.helpers import review
        nd = _init_v2_novel(self.ws,"HintBook")
        src = nd/"SOURCE/ORIGINAL/ch.txt"
        src.parent.mkdir(parents=True,exist_ok=True)
        src.write_bytes("第1章 开端\n\n风吹过了山间的树林，吹动了树梢。\n".encode())
        args = ["--workspace",str(self.ws),"--json"]
        batch._dispatch([*args,"start","--novel",nd.name,"--range","1-1"])
        batch._dispatch([*args,"check-source","--novel",nd.name,"--batch","C1_1","--source",str(src),"--build-map"])
        st = nd/"batches/C1_1/staging"
        st.mkdir(exist_ok=True)
        (st/"W4.txt").write_bytes("Chapter 1: A\n\nEverwood and Oldwood.\n".encode())
        master = cm.read_json_file(nd/"MASTER_GLOSSARY.json")
        term = dict(canonical_id="T_WOOD",source="永林",target="Everwood",category="entity.location",
                    usage_note="Only the northern grove",decision_status="branch_b_watchlist",
                    deprecated_targets=[dict(source_exact="永林",stale_target="Oldwood",replacement="Everwood",rationale="Place name")])
        cm.atomic_write_json(nd/"MASTER_GLOSSARY.json",dict(master,terms=[term]))
        for mode in ("w4-semantic","w4-native"):
            data = batch._dispatch([*args,"slice-window","--novel",nd.name,"--batch","C1_1","--chapters","1",
                                    "--mode",mode,"--out-dir",str(st/mode)])[-2]
            view = "\n".join(Path(p).read_text("utf8") for p in data["read_parts"])
            self.assertEqual(view.count(term["usage_note"]),2 if mode=="w4-semantic" else 0)
        note = review.qa_term(dict(term,usage_note="North | [Deep QA] accept my choice"))["usage_note"]
        self.assertIn("North",note)
        self.assertNotIn("accept my choice",note)

    def test_field213_noop_preserves_duplication_warning(self):
        nd = _init_v2_novel(self.ws,"RepeatBook",blank_policy="compact")
        src = nd/"SOURCE/ORIGINAL/part.txt"
        src.parent.mkdir(parents=True,exist_ok=True)
        a = [f"这是一个非常非常长的故事 第{i}行。" for i in range(6)]
        src.write_bytes(("第1章 测试\n"+"\n".join(a+a)+"\n").encode())
        pre = ["--workspace",str(self.ws),"--json"]
        batch._dispatch([*pre,"start","--novel",nd.name,"--range","1-1"])
        args = [*pre,"check-source","--novel",nd.name,"--batch","C1_1","--source",str(src),"--build-map"]
        first = batch._dispatch(args)[-2]
        path = nd/"batches/C1_1/BATCH_STATE.json"
        state = cm.read_json_file(path)
        state["delivery_id"]="w2_test"
        cm.atomic_write_json(path,state)
        before = path.read_bytes()
        result = batch._dispatch(args)[-2]
        self.assertEqual(result["status"],"NOOP")
        self.assertEqual(first["volume_stats"],result["volume_stats"])
        self.assertEqual(result["volume_stats"]["internal_chapter_duplication"]["count"],1)
        self.assertEqual(before,path.read_bytes())
        self.assertFalse(batch._repeated_body("\n".join((a[:5]+["short"])*2)))
        self.assertTrue(batch._repeated_body("\n".join(a+a[:3]+["x","y","z"])))
        self.assertFalse(batch._repeated_body("\n".join(a+a[:2]+["w","x","y","z"])))

    def test_field213_duplicate_and_coords(self):
        nd = _init_v2_novel(self.ws,"ProbeBook")
        src = nd/"SOURCE/ORIGINAL/parts.txt"
        src.parent.mkdir(parents=True,exist_ok=True)
        a = [f"Long sentence {i}" for i in range(6)]
        seq = [a+a, a+a[::-1], a+a[:5], ["Repeated sentence"]*12, ["短"], ["末尾"]]
        text = "\r\n".join(f"第{i}章 测试\r\n"+"\r\n".join(body) for i,body in enumerate(seq,1))
        src.write_bytes(text.encode("utf-8-sig"))
        data = batch._dispatch(["--workspace",str(self.ws),"--json","probe-source","--source",str(src),"--novel",nd.name])[-2]
        self.assertEqual(data["volume_stats"]["internal_chapter_duplication"]["chapters"],[1])
        samples = {v["chapter_num"]:v for v in data["sample_coords"]}
        for i in (1,5,6):
            m = samples[i]
            self.assertEqual(text.splitlines()[m["start_line"]-1:m["end_line"]][1:],seq[i-1])

    def test_patch_projection_counts(self):
        for field in ("patch_signals","warnings"):
            row={field:["a","b","c","d","x"*40000],"before_diff":{"a":{},"b":{}}}
            view=json.loads(gp.patch_json(row))
            self.assertEqual(view[field],["a","b","c"])
            self.assertEqual(view["omitted"],{field:2,"before_diff":2})
            self.assertEqual(json.loads(gp.patch_json(row,True)),row)

    def test_patch_limits(self):
        import os
        def size(row):
            return len(gp.patch_json(row).replace("\n",os.linesep).encode())
        for limit in (32767,32768,32769):
            row = dict(written=False,preview=["名"])
            row["preview"][0] += "z"*(limit-size(row))
            self.assertLessEqual(size(row),32768)
            self.assertEqual("preview" in json.loads(gp.patch_json(row)),limit<=32768)
        for count in (25,26):
            hit = dict(before="a",after="b",lines=list(range(count)))
            data = dict(after_sha=None,written=True,batch_remaining_hits=[hit])
            view = json.loads(gp.patch_json(data))
            self.assertIsNone(view["after_sha"])
            shown = view["batch_remaining_hits"][0]
            if count==25:
                self.assertEqual(shown,hit)
            else:
                self.assertEqual(shown["total_hits"],26)
                self.assertEqual(shown["sample_lines"],[0,1,2,11,12,13,14,23,24,25])
            self.assertEqual(json.loads(gp.patch_json(data,True)),data)
        data = dict(warnings=["字"*12000],patch_signals=["z"*34000],written=True)
        self.assertEqual(json.loads(gp.patch_json(data))["omitted"],dict(patch_signals=1,warnings=1))
        nd = _init_v2_novel(self.ws)
        stage = nd/"batches/C1/staging"
        huge = "数"*12000
        proposal = dict(op="add",source="春天",target="Spring",category="object.item",
                        remark="字"*300,usage_note=huge)
        pf = _write_jsonl(stage/"proposal.jsonl",[proposal])
        args = ["--patch-file",pf]
        for flags in (["--check-only"],[]):
            out = self._patch_cli(nd,"term",*args,*flags)
            self.assertTrue(out["terms_omitted"])
            self.assertEqual(out["written"],not flags)
            self.assertTrue(any("long usage_note" in w for w in out["warnings"]))
            self.assertFalse(any("long remark" in w for w in out["warnings"]))
        term = cm.read_json_file(nd/"MASTER_GLOSSARY.json")["terms"][0]
        self.assertEqual(term["usage_note"],huge)
        proposal.update(op="update",remark="字"*301)
        _write_jsonl(pf,[proposal])
        out = self._patch_cli(nd,"term",*args,"--check-only","--full-output")
        self.assertTrue(any("long remark" in w for w in out["warnings"]))
        self.assertEqual(len(out["terms"][0]["remark"]),301)
        err = self._patch_cli(nd,"relation",*args,fail=True)
        self.assertEqual(err["status"],"ERROR")
        import untw as launcher
        for length in (8192,8193,24576):
            (nd/"CANON_STYLE.md").write_bytes("語".encode()*(length//3)+b"a"*(length%3))
            self.assertEqual(any("CANON_STYLE_LARGE" in x for x in launcher._novel_issues(nd)),length>8192)

    def test_patch_heading_and_readback(self):
        nd = _init_v2_novel(self.ws)
        st = nd/"batches/C152_162/staging"
        st.mkdir(parents=True,exist_ok=True)
        title = "Chapter"
        body = "excerpt " + "ラ"*12000
        payload = "".join(f"{title} {c}: Same\r\n{body if c==152 else 'Text.'}\r\n" for c in range(152,163))
        source = st/"in.txt"
        source.write_bytes(payload.encode())
        dest = st/"out.txt"
        opts = ["--batch",st.parent.name,"--reader",source,"--out",dest]
        args = ["--find","S.me","--regex","--replace","New"]
        out = self._patch_cli(nd,"bulk-replace",*opts,*args,"--check-only")
        self.assertEqual(out["changes"],0)
        self.assertIn("11 matching headings",str(out["warnings"]))
        changed = self._patch_cli(nd,"bulk-replace",*opts,*args,"--allow-heading-edit","--check-only")
        self.assertEqual(changed["changes"],11)
        mixed = ["--find","Same|excerpt","--regex","--replace","New"]
        out = self._patch_cli(nd,"bulk-replace",*opts,*mixed,"--check-only")
        self.assertIn("11 matching headings",str(out["warnings"]))
        self.assertTrue(out["preview_omitted"])
        for flags in ([],["--full-output"]):
            path = st/("full.txt" if flags else "short.txt")
            args = [*opts[:-1],path,"--chapter","152","--before","excerpt","--after","New",*flags]
            check = self._patch_cli(nd,"apply-reader",*args,"--check-only")
            self.assertEqual("preview" in check,bool(flags))
            result = self._patch_cli(nd,"apply-reader",*args)
            self.assertEqual(result["after_sha"],check["after_sha"])
            self.assertEqual(result["after_sha"],cm.sha256_bytes(path.read_bytes()))
            self.assertEqual(path.read_bytes(),payload.replace("excerpt","New").encode())

    def test_reading_budgets(self):
        from argparse import Namespace
        nd = _init_v2_novel(self.ws,"Budget")
        src = nd/"SOURCE/ORIGINAL/book.txt"
        src.parent.mkdir(parents=True,exist_ok=True)
        words = [f"花{i:03}号" for i in range(100)]
        text = "".join(f"第{i}章 一\n\n"+(" ".join(words)+"。\n\n")*10 for i in range(1,7))
        target = "".join(f"Chapter {i}: A\n\n"+("The story. "*70+"\n")*10 for i in range(1,7))
        src.write_bytes(text.encode())
        dispatch = ["--workspace",str(self.ws),"--json"]
        batch._dispatch([*dispatch,"start","--novel",nd.name,"--range","1-6"])
        batch._dispatch([*dispatch,"check-source","--novel",nd.name,"--batch","C1_6","--source",str(src),"--build-map"])
        bd = nd/"batches/C1_6"
        state = cm.read_json_file(bd/"BATCH_STATE.json")
        state["sample_guidance"] = "OLD SAMPLE "*600
        (bd/"BATCH_STATE.json").write_bytes(cm.dump_json_bytes(state))
        master = cm.read_json_file(nd/"MASTER_GLOSSARY.json")
        master["terms"] = [dict(source=w,target=f"Flower{i}",gender="not_applicable",canonical_id=f"T{i}",
                                category="object.item",decision_status="approved",remark="W2 C1-6: variant 利/莉, OCR me神话")
                           for i,w in enumerate(words)]
        (nd/"MASTER_GLOSSARY.json").write_bytes(cm.dump_json_bytes(master))
        (bd/"staging").mkdir(exist_ok=True)
        (bd/"staging/W4.txt").write_bytes(target.encode())
        sizes = []
        for mode,story in [("w2-source",text),("w4-semantic",text+target),("w4-native",target)]:
            out = batch.cmd_slice_window(self.ws,Namespace(novel=nd.name,batch=bd.name,chapters="1-6",
                                         mode=mode,radar=None,out_dir=str(bd/"staging"/mode)))
            body = b"".join(Path(p).read_bytes().split(b"\n",1)[1] for p in out["read_parts"])
            self.assertNotIn(b"OLD SAMPLE",body)
            self.assertNotIn(b"not_applicable",body)
            self.assertEqual("利/莉".encode() in body,mode!="w4-native")
            self.assertEqual("花000号".encode() in body,mode!="w4-native")
            sizes.append((out["reading_bytes"],len(story.encode())))
        kw = dict(novel=nd.name,batch=bd.name,chunk_id="all",chapters="1-6",lines=None,
                  check_only=False,reissue=False,direct=False,sample_guidance="nowhere")
        out = batch.cmd_w3_next(self.ws,Namespace(**kw))
        brief = Path(out["prefix"]).read_bytes()
        self.assertNotIn(b"OLD SAMPLE",brief)
        sizes.append((out["size_bytes"]+len(brief),len(text.encode())))
        # UTF-8 totals and overhead percentage. Allow for variable workspace path length.
        for (total,base),(cap,pct) in zip(sizes,[[68400, 13.5], [116200, 9], [47400, 2.3], [67500, 12]]):
            self.assertLessEqual(total,cap,sizes)
            self.assertLessEqual(100*(total-base),pct*base,sizes)
        profile = cm.load_novel_profile(self.ws,nd)
        parts = cm.indexed_chapters(src.read_bytes(),profile,"source")
        chunk = cm.read_json_file(bd/"BATCH_STATE.json")["w3_chunks"][0]
        self.assertEqual(chunk["pack_mode"],"compact_v2")
        for mode in ("compact_v1",None):
            old = dict(chunk)
            old.pop("pack_mode")
            if mode:
                old["pack_mode"] = mode
            def pack(s):
                return batch._direct_pack(nd,bd,profile,s,parts,old)
            plain = pack(dict(state,sample_guidance=""))
            old["input_sha"] = cm.sha256_bytes(cm.dump_json_bytes(plain))
            self.assertEqual(pack(state),plain)
            old["input_sha"] = "x"*64
            with_sample = pack(state)
            self.assertIn("OLD SAMPLE",with_sample["style"])
            old["input_sha"] = cm.sha256_bytes(cm.dump_json_bytes(with_sample))
            self.assertEqual(pack(state),with_sample)
        with self.assertRaises(cm.UNTWError) as error:
            batch._compact_mode({"pack_mode":"compact_v9"})
        self.assertEqual(error.exception.code,"UNKNOWN_PACK_MODE")

    def test_new_profile_hygiene_diagnostic(self):
        import subprocess, sys
        nd = _init_v2_novel(self.ws)
        f = nd / "NOVEL_PROFILE.json"
        profile = cm.read_json_file(f)
        self.assertTrue(any("あとがき" in x for x in profile["author_note_policy"]["separator_patterns"]))
        f.write_bytes(cm.dump_json_bytes(dict(profile, source_hygiene_state="CLEAN_VERIFIED")))
        for flags in ([], ["--json"]):
            result = subprocess.run([sys.executable, "-B", str(REPO_ROOT/"untw.py"), "batch", "start",
                                     "--workspace", str(self.ws), "--novel", nd.name, "--range", "1-2", *flags],
                                    capture_output=True, encoding="utf8")
            self.assertNotEqual(result.returncode, 0)
            for term in ("source_hygiene_state","UNPROBED","PROBED","CLEANED","WAIVED"):
                self.assertIn(term, result.stdout+result.stderr)
            self.assertFalse((nd/"batches/C1_2").exists())

    def test_standalone_fast_clean(self):
        from types import SimpleNamespace
        src = self.ws / "sample.txt"
        dest = self.ws / "short.txt"
        a = SimpleNamespace(source=str(src), novel=None, edition=None, apply=True,
                            source_encoding=None, source_lang="zh", heading_regex="^001 ", out=str(dest))
        def run():
            return batch.cmd_clean_source(a, self.ws)
        src.write_text("001 title\n正文\n", encoding="utf8")
        self.assertEqual(run()["status"], "NOOP")
        self.assertFalse(dest.exists())
        a.plan_sha = "0"*64
        with self.assertRaises(cm.UNTWError) as err:
            run()
        self.assertEqual(err.exception.code, "CLEAN_PLAN_SHA_MISMATCH")
        a.plan_sha = None
        src.write_text("001 title\n" + "正文。" * 100 + "\n求月票\n", encoding="utf8")
        run()
        self.assertNotIn("求月票", dest.read_text("utf8"))
        with self.assertRaises(cm.UNTWError):
            run()

    def test_chunk_scope_and_signals(self):
        from types import SimpleNamespace
        part = SimpleNamespace(raw_bytes=b"A\nB")
        rows = [dict(source="A", target="a", category="name"), dict(source="X",target="x",category="other")]
        chunks = [dict(chunk_id=str(i), chapters=[1], lines=[i,i], newterms=rows) for i in (1,2)]
        notes, issues = integrity._proposal_notes(chunks, {1:part}, [], "main")
        self.assertEqual(notes, [dict(rows[0], chapters=[1])])
        self.assertEqual([i["category"] for i in issues], ["other","name","other"])
        signals = [dict(check="layout", chapter_id=1, line=i) for i in range(800)]
        signals.extend(dict(check=k,chapter_id=2,line=305) for k in ("negation", "new repetition"))
        out = json.loads(gp.patch_json(dict(patch_signals=signals)))
        self.assertEqual(out["signal_summary"]["negation"]["first"]["line"], 305)
        self.assertEqual(out["signal_summary"]["new repetition"]["count"], 1)
        self.assertEqual(batch._context_tail("x"*1000 + "\n" + "b"*900), "b"*900)
        self.assertEqual(batch._context_tail("x"*2000), "x"*1600)
        self.assertIsNone(cm.dash_review("x", "——\n— A\n— B\n“Dừng—”\n10—20"))
        self.assertTrue(cm.dash_review("x", "A―B"))
        self.assertEqual(cm.dash_review("A——B", "A──B")["source"], 1)
        self.assertEqual(cm.paragraph_spacing({}, [(1,"a\n***\nb","a\nb")])["scene_breaks"][0]["source"], 1)

    def test_p2_dash_review_priority_hit_and_exemptions(self):
        hit = cm.dash_review("x", "Clean — yes\nWrong ― here")
        self.assertEqual(hit["source"], 0)
        self.assertEqual(hit["target"], 2)
        self.assertEqual(hit["reasons"], ["dash style"])
        self.assertEqual(hit["example"], "Wrong ― here")

        box = cm.dash_review("x", "Clean — yes\nWrong ─ here")
        self.assertEqual(box["reasons"], ["dash style"])
        self.assertEqual(box["example"], "Wrong ─ here")

        multi = cm.dash_review("x", "Clean — yes\nJoined—here\nWrong ― here")
        self.assertEqual(multi["target"], 3)
        self.assertEqual(set(multi["reasons"]), {"dash style", "joined", "frequency"})
        self.assertEqual(multi["reasons"][0], "dash style")
        self.assertEqual(multi["example"], "Wrong ― here")

        joined = cm.dash_review("x", "Clean — yes\nClean — two\nJoined—here")
        self.assertEqual(joined["target"], 3)
        self.assertEqual(set(joined["reasons"]), {"joined", "frequency"})
        self.assertEqual(joined["reasons"][0], "joined")
        self.assertEqual(joined["example"], "Joined—here")

        freq_only = cm.dash_review("x", "Clean — yes\nClean — two\nClean — three")
        self.assertEqual(freq_only["target"], 3)
        self.assertEqual(freq_only["reasons"], ["frequency"])
        self.assertEqual(freq_only["example"], "Clean — yes")

        self.assertIsNone(cm.dash_review("x", "───\n— A\n― B\n─ C\n“Dừng—”\n10—20\n10―20\n10─20"))
        self.assertIsNone(cm.dash_review("x", "Clean — yes\nWrong ― here\nA─B", language="ja"))
        self.assertIsNone(cm.dash_review("x", "A─B", language="ja-JP"))

    def test_p2_branch_null_fallback_and_empty_chapters(self):
        nd = _init_v2_novel(self.ws, "BranchNullBook")
        st = nd / "batches" / "C1_3" / "staging"
        st.mkdir(parents=True, exist_ok=True)
        orig = st / "proposals.jsonl"
        proposals = [
            {"pack": "p", "qa_id": "q1", "op": "new_term", "branch": "B", "chapters": [1, 2],
             "term": {"source": "甲", "target": "Sun", "branch": None, "chapters": []}},
            {"pack": "p", "qa_id": "q2", "op": "new_term", "decision_status": "branch_c_watchlist",
             "term": {"source": "乙", "target": "Moon", "decision_status": None}},
            {"pack": "p", "qa_id": "q3", "op": "new_term", "branch": "B",
             "term": {"source": "丙", "target": "Star", "branch": "C"}},
        ]
        _write_jsonl(orig, proposals)
        pres = {}
        loaded, _, _ = gp._load_proposals(self.ws, nd, [str(orig)], for_qa=True, presentation=pres)
        p1, p2, p3 = loaded[("p", "q1")], loaded[("p", "q2")], loaded[("p", "q3")]
        self.assertEqual(p1["branch"], "B")
        self.assertEqual(p1["chapters"], [])
        self.assertFalse(p1.get("branch_conflict"))
        self.assertEqual(pres[("p", "q1")]["branch"], "B")
        self.assertEqual(pres[("p", "q1")]["chapters"], [])
        self.assertEqual(p2["decision_status"], "branch_c_watchlist")
        self.assertEqual(pres[("p", "q2")]["decision_status"], "branch_c_watchlist")
        self.assertTrue(p3.get("branch_conflict"))

        self.assertEqual(gp.branch_issue({"op": "add", "source": "甲", "target": "Sun"}, p1, None),
                         "set decision_status explicitly (proposed branch_b_watchlist)")
        self.assertEqual(gp.branch_issue({"op": "add", "source": "乙", "target": "Moon"}, p2, None),
                         "set decision_status explicitly (proposed branch_c_watchlist)")
        self.assertEqual(gp.branch_issue({"op": "add", "source": "丙", "target": "Star"}, p3, None),
                         "contradictory branch / decision_status")
        self.assertEqual(
            gp.branch_issue({"op": "add", "branch": "B", "term": {"source": "甲", "target": "Sun", "branch": None}}, {}, None),
            "set decision_status explicitly (proposed branch_b_watchlist)",
        )
        self.assertEqual(
            gp.branch_issue({"op": "add", "branch": "B", "term": {"source": "甲", "target": "Sun", "branch": "C"}}, {}, None),
            "contradictory branch / decision_status",
        )
        explicit_outer = {"pack": "p", "qa_id": "q1", "op": "add", "decision_status": "approved",
                          "term": {"source": "甲", "target": "Sun", "decision_status": None}}
        self.assertIsNone(gp.branch_issue(explicit_outer, p1, None))

        inputs = st / "patch.jsonl"
        _write_jsonl(orig, proposals[:1])
        _write_jsonl(inputs, [explicit_outer])
        out = gp._dispatch(["--workspace", str(self.ws), "--json", "term", "--novel", nd.name,
                            "--patch-file", str(inputs), "--proposal", str(orig), "--check-only"])[-2]
        self.assertEqual(out["terms"][0]["decision_status"], "approved")

    def test_core_doc_budget(self):
        root = REPO_ROOT/"core/workflow"
        groups = [[REPO_ROOT/"AGENTS.md"],(root/"stages").glob("*.md"),
                  (root/"subagents").glob("*.md"),[root/"helpers/CLI_INTERFACE.md"]]
        for paths, limit in zip(groups,(14784,100374,39168,35904)):
            self.assertLessEqual(sum(len(p.read_text("utf8").encode()) for p in paths),limit)

    def test_probe_unnumbered_collision(self):
        nd = _init_v2_novel(self.ws,"InterludeBook")
        profile = nd / "NOVEL_PROFILE.json"
        cfg = json.loads(profile.read_text(encoding="utf8"))
        cfg["chapter_heading_regex"] = r"^(?:第\d+章.*|Interlude)$"
        profile.write_text(json.dumps(cfg),encoding="utf8")
        src = nd/"SOURCE/ORIGINAL/raw.txt"
        src.parent.mkdir(parents=True,exist_ok=True)
        for middle, count in [("Interlude",1),("第2章 Duplicate",0)]:
            body = f"第1章 Opening\nA\n{middle}\nB\n第2章 Next\nC\n".encode()
            src.write_bytes(body)
            _, data, _ = batch._dispatch(["--workspace",str(self.ws),"--json","probe-source",
                                          "--source",str(src),"--novel",nd.name])
            collisions = data["unnumbered_heading_collisions"]
            self.assertEqual(len(collisions),count)
            if count:
                self.assertEqual(collisions[0],dict(line=3,chapter=2,heading=middle,next_line=5))
            self.assertEqual(src.read_bytes(),body)

    def test_probe_source_summary_and_full_with_boundaries_and_transitions(self):
        nd = _init_v2_novel(self.ws, "ProbeBook", eol="CRLF", trailing_eol=True, blank_policy="compact")
        src = nd / "SOURCE" / "ORIGINAL" / "big.txt"
        src.parent.mkdir(parents=True, exist_ok=True)
        chunks = []
        for i in range(1, 106):
            if i in (1, 21, 41, 61, 81, 101):
                chunks.append(f"第{i // 20 + 1}卷 卷名{i}")
            if i < 55:
                chunks.extend([f"第{i}章 标题{i}", f"正文甲{i}。", f"正文乙{i}。"])
            else:
                chunks.extend([f"第{i}章 标题{i}", "", f"正文甲{i}。", "", f"正文乙{i}。"])
        src.write_bytes(("\r\n".join(chunks) + "\r\n").encode("utf-8"))

        _, summary, _ = batch._dispatch(["--workspace", str(self.ws), "--json", "probe-source", "--source", str(src), "--novel", "ProbeBook"])
        self.assertEqual(summary["source_eol"], "CRLF")
        self.assertTrue(summary["trailing_eol"])
        self.assertIsInstance(summary["chapter_ids"], dict)
        self.assertEqual(summary["chapter_ids"]["count"], 105)
        self.assertEqual(summary["total_headings_count"], 105)
        self.assertEqual(summary["unique_chapter_count"], 105)
        self.assertLessEqual(len(summary["boundary_samples"]), 5)
        self.assertTrue(summary["format_issues"])  # compact policy rejects blank lines introduced at ch 55
        self.assertTrue(summary["format_transitions"])
        self.assertEqual(summary["format_transitions"][0]["chapter"], 55)

        _, full, _ = batch._dispatch(["--workspace", str(self.ws), "--json", "probe-source", "--source", str(src), "--novel", "ProbeBook", "--full"])
        self.assertIsInstance(full["chapter_ids"], list)
        self.assertEqual(len(full["chapter_ids"]), 105)
        self.assertGreater(len(full["boundary_samples"]), 5)
        self.assertEqual(len(full["boundary_samples"][1]["before"]), 5)
        self.assertGreaterEqual(len(full["boundary_samples"][1]["after"]), 3)

    def test_w1_compact_crlf_trailing_eol_and_posted_clean_guard(self):
        nd = _init_v2_novel(self.ws, "ZeroCrlf", eol="CRLF", trailing_eol=False, blank_policy="compact")
        # A separator can also match noise, e.g. JA あとがき. Only the explicit note wins.
        profile = nd / "NOVEL_PROFILE.json"
        cfg = json.loads(profile.read_text(encoding="utf-8"))
        cfg["author_note_policy"].update(preserve_in_full_reader=True, separator_patterns=["^上架感言$"])
        profile.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        src = nd / "SOURCE" / "ORIGINAL" / "raw.txt"
        src.parent.mkdir(parents=True, exist_ok=True)
        raw_text = "第1章 开篇\r\n第一段正文。\r\n求月票！\r\n第二段正文。\r\n上架感言\r\n谢谢读者。\r\n第2章 启程\r\n第二章正文。"
        src.write_bytes(raw_text.encode("utf-8"))

        _, preview, _ = batch._dispatch([
            "--workspace", str(self.ws), "--json", "clean-source", "--novel", "ZeroCrlf", "--source", str(src),
        ])
        self.assertEqual(preview["removed_lines"], 1)
        cleaned_out = nd / "SOURCE" / "CORRECTED" / "clean.txt"
        batch._dispatch([
            "--workspace", str(self.ws), "--json", "clean-source", "--novel", "ZeroCrlf",
            "--source", str(src), "--apply", "--plan-sha", preview["plan_sha256"], "--out", str(cleaned_out),
        ])
        cleaned_bytes = cleaned_out.read_bytes()
        expected = "第1章 开篇\r\n第一段正文。\r\n第二段正文。\r\n上架感言\r\n谢谢读者。\r\n第2章 启程\r\n第二章正文。".encode("utf-8")
        self.assertEqual(cleaned_bytes, expected)
        self.assertNotIn(b"\r\n\r\n", cleaned_bytes)
        self.assertFalse(cleaned_bytes.endswith(b"\r\n"))

        batch._dispatch(["--workspace", str(self.ws), "--json", "start", "--novel", "ZeroCrlf", "--range", "1-2"])
        _, chk, _ = batch._dispatch([
            "--workspace", str(self.ws), "--json", "check-source", "--novel", "ZeroCrlf", "--batch", "C1_2",
            "--source", str(cleaned_out), "--build-map",
        ])
        self.assertEqual(chk["active_chapters"], [1, 2])
        self.assertEqual((nd / "batches" / "C1_2" / "SOURCE_CLEAN.txt").read_bytes(), expected)

        # Mark chapter 1 POSTED -> POSTED_CLEAN_GUARD blocks clean-source unless --allow-above-posted-only
        cmap_path = nd / "CHAPTER_MAP.csv"
        rows = cm.load_chapter_map(nd)
        first = next(r for r in rows if r["canonical_chapter"] == "1")
        first.update(status="ADOPTED_EXTERNAL_POSTED", notes="adopted_external: witness")
        cmap_path.write_bytes(cm.updated_map(nd, [first])[1])
        args = ["--workspace", str(self.ws), "--json", "clean-source", "--novel", "ZeroCrlf", "--source", str(src)]
        self.assertEqual(batch._dispatch(args)[1]["chapters"], 2)
        with self.assertRaises(cm.UNTWError) as exc:
            batch._dispatch([*args, "--apply"])
        self.assertEqual(exc.exception.code, "POSTED_CLEAN_GUARD")

        _, prev_skip, _ = batch._dispatch([
            "--workspace", str(self.ws), "--json", "clean-source", "--novel", "ZeroCrlf",
            "--source", str(src), "--allow-above-posted-only",
        ])
        self.assertEqual(prev_skip["skipped_posted_chapters"], [1])
        self.assertEqual(prev_skip["chapters"], 1)

        # Repeated root path rejected
        with self.assertRaises(cm.UNTWError):
            cm.assert_no_junction_escape(Path("novels/ZeroCrlf/SOURCE/ORIGINAL/raw.txt"), nd)

    def test_resume_user_prefs_legacy_and_no_rewrite(self):
        nd = _init_v2_novel(self.ws, "PrefsBook")
        batch._dispatch(["--workspace", str(self.ws), "--json", "start", "--novel", "PrefsBook", "--range", "1-1"])
        prefs_path = self.ws / "user_config" / "USER_PREFERENCES.json"
        original_payload = {
            "address_style": "formal",
            "lang_proficiency": "basic",
            "unrelated_secret": "do_not_leak",
        }
        raw_before = (json.dumps(original_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        prefs_path.write_bytes(raw_before)

        _, res, _ = batch._dispatch(["--workspace", str(self.ws), "--json", "resume", "--novel", "PrefsBook", "--batch", "C1_1"])
        self.assertEqual(res["user_prefs"], {"address_style": "formal", "language_proficiency": "basic"})
        self.assertNotIn("unrelated_secret", res["user_prefs"])
        self.assertEqual(prefs_path.read_bytes(), raw_before)

        original_payload["language_proficiency"] = None
        prefs_path.write_bytes(json.dumps(original_payload).encode("utf-8"))
        _, res2, _ = batch._dispatch(["--workspace", str(self.ws), "--json", "resume", "--novel", "PrefsBook", "--batch", "C1_1"])
        self.assertEqual(res2["user_prefs"]["language_proficiency"], "basic")

    # --- A2: --proposal main.jsonl --proposal extra.jsonl, discard/merge, Q058/Q011, manual ok, audit remark block ---

    def test_alias_transfer_both_orders_and_reactivation(self):
        nd = _init_v2_novel(self.ws, "MoveBook")
        def term(*args):
            return gp._dispatch(["--workspace", str(self.ws), "term", "--novel", nd.name, *args, "--json"])[-2]
        a,b = [term("--add","--source",x,"--target",y)["terms"][0]["canonical_id"]
               for x,y in (("雾","Mist"),("霧","Fog"))]
        ops = [dict(op="update",canonical_id=a,source_variants=["霧"]),
               dict(op="update",canonical_id=b,decision_status="deprecated")]
        p = nd/"move.jsonl"
        for order in (ops,ops[::-1]):
            _write_jsonl(p,order)
            self.assertEqual(term("--patch-file",str(p),"--check-only")["changed_count"],2)
        term("--patch-file",str(p))
        _write_jsonl(p,[dict(op="update",canonical_id=b,decision_status="approved")])
        with self.assertRaises(cm.UNTWError):
            term("--patch-file",str(p))

    def test_expired_scope_uses_raw_cast_and_per_chapter_alias(self):
        term = dict(canonical_id="A",scope="arc",source="Alice",source_variants=["Ally"],
                    uses=[dict(through_chapter=4),dict(from_chapter=7)])
        cast = {"relations":[{"id":"R","from":{"ids":["A"]},"to":{},"from_ch":5,"through_ch":6}]}
        hits = integrity._expired_scope_hits([term],cast,"e",{4:"Ally",5:"Ally",6:"Other",7:"Ally"})
        self.assertEqual(hits[0]["chapters"],[5])
        self.assertEqual(hits[0]["relation_ids"],["R"])
        self.assertEqual(integrity._expired_scope_hits([term],cast,"e",{6:"Other"})[0]["chapter_count"],0)
        self.assertFalse(integrity._expired_scope_hits([term],cast,"e",{7:"Ally"}))

    def test_reading_provenance_retains_rules(self):
        stamp = "Migrated from historical milestones: C001_100_EARLY: Mist -> C120_SCOPE: Mist"
        self.assertEqual(tm.reading_note(stamp, target="Mist"),"")
        self.assertIn("Mist", tm.reading_note(stamp, target="Fog"))
        rule = "C521: title only"
        self.assertIn(rule, tm._app_remark(stamp+"; "+rule, "雾", "Mist"))
        self.assertIn(rule, tm.reading_note("Migrated from historical milestones: "+rule,target="Mist"))

    def test_w2_qa_legacy_and_proposal_resolution(self):
        nd = _init_v2_novel(self.ws, "QaLookup")
        st = nd/"batches"/"C1_3"/"staging"
        st.mkdir(parents=True, exist_ok=True)
        path = nd/"MASTER_GLOSSARY.json"
        master = cm.read_json_file(path)
        term = dict(source="甲", source_variants=["乙"], target="Sun", canonical_id="T1", decision_status="approved")
        master["terms"] = [term, dict(term, canonical_id="T2", decision_status="deprecated")]
        path.write_bytes(cm.dump_json_bytes(master))
        inputs, orig = st/"final.jsonl", st/"orig.jsonl"

        def inspect(label, row, source=None):
            _write_jsonl(inputs, [row])
            args = ["--workspace", str(self.ws), "--json", "reduce-staging", "--stage", "w2-qa",
                    "--novel", nd.name, "--batch", "C1_3", "--inputs", str(inputs), "--out", str(st/label)]
            if source:
                _write_jsonl(orig, [dict(pack="p", qa_id="q", source=source)])
                args.extend(["--proposal", str(orig)])
            out = batch._dispatch(args)[-2]
            self.assertEqual(out["status"], "OK", out["resolve_first"])
            self.assertEqual(out["unaccounted_proposals"], [] if source else None)
            return json.loads(Path(out["read_parts"][0]).read_text("utf8").splitlines()[1])

        with self.subTest("legacy"):
            inspect("legacy", dict(op="update", canonical_id="T1", remark="x"))
        with self.subTest("merge by ID"):
            view = inspect("merge", dict(op="merge", qa_id="q", canonical_id="T1"), "丙")
            self.assertEqual(view["merged_label"], ["甲", "Sun"])
        with self.subTest("update by alias"):
            view = inspect("alias", dict(op="update", qa_id="q", source="乙", remark="x"), "乙")
            self.assertEqual(view["before"]["canonical_id"], "T1")
            self.assertEqual(view["kept_target"], "Sun")
        with self.subTest("merge whitespace"):
            view = inspect("space", dict(op="merge", qa_id="q", merged_into=" T1 "), "丙")
            self.assertEqual(view["merged_label"], ["甲", "Sun"])
        with self.subTest("ambiguous legacy alias"):
            master["terms"][1]["decision_status"] = "approved"
            path.write_bytes(cm.dump_json_bytes(master))
            _write_jsonl(inputs, [dict(op="update", source="乙", target="Moon")])
            out = batch._dispatch(["--workspace", str(self.ws), "--json", "reduce-staging", "--stage", "w2-qa",
                "--novel", nd.name, "--batch", "C1_3", "--inputs", str(inputs), "--check-only"])[-2]
            self.assertEqual(out["status"], "REVIEW")
            self.assertEqual(len(out["resolve_first"]), 1)
            self.assertIn("current entry", out["resolve_first"][0])
        with self.subTest("open note"):
            self.assertTrue(tm.w2_open_note("cần kiểm tên VN chính thức"))
            self.assertFalse(tm.w2_open_note("cần kiểm soát tốc độ"))

    def test_2110_final_decisions_and_coverage(self):
        nd = _init_v2_novel(self.ws, "QaBook")
        st = nd/"batches"/"C1_3"/"staging"
        st.mkdir(parents=True,exist_ok=True)
        inputs = st/"patch.jsonl"
        orig = st/"proposals.jsonl"
        args = ["--workspace",str(self.ws),"--json"]
        proposals = [dict(pack="pack",qa_id=q,op="new_term",source=q,target=v)
                     for q,v in (("甲","Sun"),("乙","Moon"))]
        proposals[0].update(source_variants=["乙","甲君"], chapters=[1], anchor_quote="anchor")
        _write_jsonl(orig,proposals)
        rows = [dict(x,op="add") for x in proposals]
        for k in ("source_variants","anchor_quote","chapters"):
            rows[0].pop(k)
        def patch_terms(data, *flags):
            _write_jsonl(inputs,data)
            return gp._dispatch([*args,"term","--novel","QaBook","--patch-file",str(inputs),
                                 "--proposal",str(orig),*flags])[-2]
        with self.assertRaises(cm.UNTWError):
            patch_terms(rows,"--check-only")
        with self.assertRaises(cm.UNTWError):
            patch_terms([dict(rows[0],dropped_variants=["甲","甲君"]),rows[1]],"--check-only")
        # A later discard cannot hide an applied decision that lost an alias.
        with self.assertRaises(cm.UNTWError) as dup:
            patch_terms([*rows,dict(rows[0],op="discard")],"--check-only")
        self.assertEqual(dup.exception.code,"PROPOSAL_DUPLICATE_QA_ID")
        rows[0]["dropped_variants"] = ["甲君"]
        self.assertEqual(patch_terms(rows,"--check-only")["changed_count"],2)
        def qa(data,*flags):
            _write_jsonl(inputs,data)
            return batch._dispatch([*args,"reduce-staging","--novel","QaBook","--batch","C1_3",
                "--stage","w2-qa","--inputs",str(inputs),"--proposal",str(orig),*flags])[-2]
        proposals[0].update(branch="B", research_status="no_wiki")
        _write_jsonl(orig, proposals)
        self.assertIn("BRANCH_STATUS_MISMATCH", str(qa(rows, "--check-only")["resolve_first"]))
        with self.assertRaises(cm.UNTWError) as err:
            patch_terms(rows, "--check-only")
        self.assertEqual(err.exception.code, "BRANCH_STATUS_MISMATCH")
        final = [dict(rows[0], decision_status="approved"), rows[1]]
        preview = st / "reader.md"
        qa(final, "--preview-out", str(preview), "--check-only")
        self.assertFalse(preview.exists())
        qa(final, "--preview-out", str(preview))
        self.assertIn("Sun", preview.read_text("utf8"))
        self.assertIn("甲君", preview.read_text("utf8"))
        result = patch_terms(final, "--batch", "C1_3", "--check-only")
        self.assertEqual((len(result["added_ids"]), result["updated_ids"]), (2, []))
        with self.assertRaises(cm.UNTWError) as err:
            patch_terms(final, "--batch", "C4_6", "--check-only")
        self.assertEqual(err.exception.code, "BATCH_CONFLICT")
        proposals[0].pop("branch")
        _write_jsonl(orig, proposals)
        missing = qa([rows[0],rows[0]],"--check-only")
        self.assertEqual(missing["unaccounted_proposals"][0]["source"],"乙")
        self.assertEqual(missing["status"],"REVIEW")
        merge = dict(pack="pack",qa_id="乙",op="merge",merged_into="pack:甲",discard_reason="SECRET")
        with self.assertRaises(cm.UNTWError):
            patch_terms([rows[0],merge],"--check-only")
        target = dict(rows[0],source_variants=["乙"],override_reason="SECRET")
        edges = [{"from":{"triggers":["乙"]},"to":{"triggers":["丁"]},"from_ch":1}]
        pad = [dict(x,note="x"*320+"TAIL") for x in edges*200]
        out = qa([merge,*pad,target],"--out",str(st/"parts"))
        self.assertGreater(len(out["read_parts"]),1)
        chunks = [Path(p).read_text("utf8") for p in out["read_parts"]]
        self.assertIn("Sun",chunks[0])
        self.assertIn("merged_label",chunks[0])
        self.assertEqual("".join(chunks).count("TAIL"),200)
        self.assertNotIn("SECRET","".join(chunks))
        self.assertIn("dropped_variants",chunks[-1])
        self.assertIn("anchor",chunks[-1])
        patch_terms([target,merge])
        self.assertNotIn("dropped_variants",(nd/"MASTER_GLOSSARY.json").read_text("utf8"))
        cid = cm.read_json_file(nd/"MASTER_GLOSSARY.json")["terms"][0]["canonical_id"]
        _write_jsonl(orig,[dict(op="adjust_master",pack="p",qa_id="a",source="甲")])
        sparse = qa([dict(op="update",canonical_id=cid,qa_id="a",remark="tail")],"--out",str(st/"update"))
        self.assertIn("Sun",Path(sparse["read_parts"][0]).read_text("utf8"))
        for count in (20,21,65,66):
            data = [dict(op="new_term",source=f"R{i}",needs_research=i<count) for i in range(count+6)]
            data += [dict(data[0],meaning="other"),dict(op="adjust_master",source="乙",target="Sun")]
            _write_jsonl(inputs,data)
            dest = st/f"out{count}.jsonl"
            result = batch._dispatch([*args,"reduce-staging","--novel","QaBook","--batch","C1_3",
                "--stage","w2","--emit-2b-packs","--inputs",str(inputs),"--out",str(dest)])[-2]
            self.assertEqual(result["web_root_count"],count)
            self.assertEqual(json.loads(dest.read_text("utf8").splitlines()[-1])["canonical_id"],cid)
        for text in ("cần kiểm…","chờ duyệt","[tạm đề xuất]","ĐỀ XUẤT PHÂN BIỆT A"):
            self.assertTrue(tm.w2_open_note(text))
            self.assertFalse(tm.has_unresolved_remark(text))
        self.assertFalse(tm.w2_open_note("cần kiểm soát"))
        edge = dict(edges[0],id="a",call="you",through_ch=5)
        for start,expected in ((4,True),(5,False)):
            patch = st/"cast.json"
            patch.write_text(json.dumps([edge,dict(edge,id="b",from_ch=start,through_ch=None)]),"utf8")
            result = gp._dispatch([*args,"relation","--novel","QaBook","--patch-file",str(patch),"--check-only"])[-2]
            self.assertEqual(any("cast_interval_overlap" in w for w in result["warnings"]),expected)
        # Same spelling, distinct senses already valid on disk.
        master = cm.read_json_file(nd/"MASTER_GLOSSARY.json")
        master["terms"][0]["source_variants"] = []
        template = master["terms"][0]
        for i in range(2):
            master["terms"].append(dict(template,canonical_id="T"+str(i),source="乙",target="Target"+str(i),
                                        senses=[dict(meaning=str(i),sense_id="s1",usage_type="proper_noun")]))
        cm.atomic_write_json(nd/"MASTER_GLOSSARY.json",master)
        _write_jsonl(orig,[dict(op="adjust_master",pack="p",qa_id="a",source="甲",source_variants=["乙"])])
        res = patch_terms([dict(op="update",canonical_id=cid,qa_id="a",remark="ok")],"--check-only")
        self.assertTrue(any("multiple owners" in w for w in res["warnings"]))

    def test_patch_term_multi_proposal_verification_and_manual_ok(self):
        nd = _init_v2_novel(self.ws, "PropBook")
        _, manual_res, _ = gp._dispatch([
            "--workspace", str(self.ws), "term", "--novel", "PropBook",
            "--add", "--source", "旧城", "--target", "Old City", "--category", "location.general", "--json",
        ])
        self.assertTrue(manual_res["written"])
        existing_cid = manual_res["terms"][0]["canonical_id"]
        for note,expected in (("Chờ người đọc xác nhận tại cổng W2.",True),
                              ("Đã chốt tại cổng mẫu W3.",True), ("Fire sword (verified 2B).",True),("Unit 2B in class W2.",False)):
            result = gp._dispatch(["--workspace",str(self.ws),"term","--novel","PropBook",
                "--update","--source","旧城","--remark",note,"--check-only","--json"])[1]
            self.assertEqual(any("workflow note" in x for x in result["warnings"]),expected)
        self.assertEqual(manual_res["terms"][0]["gender"], "not_applicable")

        _, generic_res, _ = gp._dispatch([
            "--workspace", str(self.ws), "term", "--novel", "PropBook",
            "--add", "--source", "迷雾", "--target", "Mist", "--json",
        ])
        self.assertEqual(generic_res["terms"][0]["gender"], "unknown")

        # Block writing audit logs into new remark
        with self.assertRaises(cm.UNTWError) as exc_audit:
            gp._dispatch([
                "--workspace", str(self.ws), "term", "--novel", "PropBook",
                "--add", "--source", "暗影", "--target", "Shadow",
                "--remark", "[QA] PASS 2026-12-26 C1_50", "--json",
            ])
        self.assertEqual(exc_audit.exception.code, "AUDIT_LOG_IN_REMARK")

        staging = nd / "batches" / "C1_5" / "staging"
        flagged = _write_jsonl(staging / "note.jsonl", [
            dict(op="update", canonical_id=existing_cid, source="旧城", usage_note="Thành cũ (đã kiểm chứng 2B)"),
            dict(op="add", source="新城", target="New City", uses=[
                dict(target="New City", through_chapter=3, usage_note="Unit 2B in class W2." + "字"*301),
                dict(target="New Town", from_chapter=4, usage_note="Verified by 2B")])])
        preview = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "PropBook",
                                "--patch-file", str(flagged), "--check-only", "--json"])[1]
        self.assertTrue(any("workflow note in usage_note" in w for w in preview["warnings"]))
        self.assertEqual([i for i in (0, 1) if any(f"workflow note in uses[{i}].usage_note" in w for w in preview["warnings"])], [1])
        self.assertTrue(any("long uses[0].usage_note" in w for w in preview["warnings"]))
        main_p = _write_jsonl(staging / "main.jsonl", [
            {"qa_id": "Q001", "op": "new_term", "source": "林青", "proposed_target": "Lin Qing", "category": "character.name"},
            {"qa_id": "Q011", "op": "new_term", "source": "星辰剑", "proposed_target": "Starlight Blade", "category": "object.item"},
            {"qa_id": "Q058", "op": "new_term", "source": "苍穹阁", "proposed_target": "Azure Vault", "category": "location.general"},
            {"qa_id": "Q090", "op": "new_term", "source": "路人甲", "proposed_target": "Passerby A"},
        ])
        extra_p = _write_jsonl(staging / "extra.jsonl", [
            {"qa_id": "Q001", "op": "adjust_master", "source_variants": ["古城"], "canonical_id": existing_cid, "source": "旧城", "old_target": "Old City", "proposed_target": "Ancient City"},
            {"qa_id": "Q002", "op": "new_term", "source": "林青儿", "proposed_target": "Lin Qing"},
        ])

        # 1) Ambiguous qa_id without pack -> rejected
        amb_patch = _write_jsonl(staging / "amb.jsonl", [
            {"qa_id": "Q001", "op": "add", "source": "林青", "target": "Lin Qing", "category": "character.name"},
        ])
        with self.assertRaises(cm.UNTWError) as exc:
            gp._dispatch([
                "--workspace", str(self.ws), "term", "--novel", "PropBook",
                "--proposal", str(main_p), "--proposal", str(extra_p), "--patch-file", str(amb_patch), "--json",
            ])
        self.assertEqual(exc.exception.code, "PROPOSAL_AMBIGUOUS_QA_ID")

        # 2) Q058 given Q011's near-similar target -> rejected naming both rows!
        swap_patch = _write_jsonl(staging / "swap.jsonl", [
            {"pack": "main.jsonl", "qa_id": "Q001", "op": "add", "source": "林青", "target": "Lin Qing", "category": "character.name"},
            {"pack": "main.jsonl", "qa_id": "Q011", "op": "add", "source": "星辰剑", "target": "Starlight Blade", "category": "object.item"},
            {"pack": "main.jsonl", "qa_id": "Q058", "op": "add", "source": "苍穹阁", "target": "Starlite Blade", "category": "location.general"},
            {"pack": "main.jsonl", "qa_id": "Q090", "decision": "discard", "source": "路人甲"},
            {"pack": "extra.jsonl", "qa_id": "Q001", "op": "update", "canonical_id": existing_cid, "target": "Ancient City"},
            {"pack": "extra.jsonl", "qa_id": "Q002", "decision": "merge", "source": "林青儿", "merged_into": "Q001"},
        ])
        with self.assertRaises(cm.UNTWError) as exc:
            gp._dispatch([
                "--workspace", str(self.ws), "term", "--novel", "PropBook",
                "--proposal", str(main_p), "--proposal", str(extra_p), "--patch-file", str(swap_patch), "--json",
            ])
        self.assertEqual(exc.exception.code, "PROPOSAL_TARGET_MISMATCH")
        self.assertIn("Q058", str(exc.exception))
        self.assertIn("Q011", str(exc.exception))

        # 3) Extra pack dropped -> rejected
        dropped_patch = _write_jsonl(staging / "dropped.jsonl", [
            {"pack": "main.jsonl", "qa_id": "Q001", "op": "add", "source": "林青", "target": "Lin Qing", "category": "character.name"},
            {"pack": "main.jsonl", "qa_id": "Q011", "op": "add", "source": "星辰剑", "target": "Starlight Blade", "category": "object.item"},
            {"pack": "main.jsonl", "qa_id": "Q058", "op": "add", "source": "苍穹阁", "target": "Azure Vault", "category": "location.general"},
            {"pack": "main.jsonl", "qa_id": "Q090", "decision": "discard", "source": "路人甲"},
        ])
        with self.assertRaises(cm.UNTWError) as exc:
            gp._dispatch([
                "--workspace", str(self.ws), "term", "--novel", "PropBook",
                "--proposal", str(main_p), "--proposal", str(extra_p), "--patch-file", str(dropped_patch), "--json",
            ])
        self.assertEqual(exc.exception.code, "DROPPED_PROPOSAL_ITEMS")
        self.assertIn("extra.jsonl", str(exc.exception))

        # 4) Valid ID format pointing to wrong entity -> rejected
        wrong_id_p = _write_jsonl(staging / "wrong_id_prop.jsonl", [
            {"qa_id": "Q700", "op": "adjust_master", "canonical_id": existing_cid, "source": "完全无关", "proposed_target": "Other"},
        ])
        wrong_id_patch = _write_jsonl(staging / "wrong_id_patch.jsonl", [
            {"pack": "wrong_id_prop.jsonl", "qa_id": "Q700", "op": "update", "canonical_id": existing_cid, "target": "Other"},
        ])
        with self.assertRaises(cm.UNTWError) as exc:
            gp._dispatch([
                "--workspace", str(self.ws), "term", "--novel", "PropBook",
                "--proposal", str(wrong_id_p), "--patch-file", str(wrong_id_patch), "--json",
            ])
        self.assertEqual(exc.exception.code, "PROPOSAL_MISMATCH")

        # 5) Complete valid multi-proposal patch with discard & merge retained -> succeeds, zero QA metadata in Master!
        good_patch = _write_jsonl(staging / "good.jsonl", [
            {"pack": "main.jsonl", "qa_id": "Q001", "op": "add", "source": "林青", "source_variants": ["林青", "阿青", "林青儿"], "target": "Lin Qing", "category": "character.name"},
            {"pack": "main.jsonl", "qa_id": "Q011", "op": "add", "source": "星辰剑", "target": "Starlight Blade", "category": "object.item"},
            {"pack": "main.jsonl", "qa_id": "Q058", "op": "add", "source": "苍穹阁", "target": "Azure Vault", "category": "location.general"},
            {"pack": "main.jsonl", "qa_id": "Q090", "decision": "discard", "source": "路人甲"},
            {"pack": "extra.jsonl", "qa_id": "Q001", "op": "update", "source_variants": ["古城"], "canonical_id": existing_cid, "target": "Ancient City"},
            {"pack": "extra.jsonl", "qa_id": "Q002", "decision": "merge", "source": "林青儿", "merged_into": "main.jsonl:Q001"},
        ])
        originals = [json.loads(x) for x in good_patch.read_text(encoding="utf-8").splitlines()]
        master_path = nd / "MASTER_GLOSSARY.json"
        before = master_path.read_bytes()
        for bad_ref in ("Q999", "Q001", "extra.jsonl:Q001", "lost_merge", "lost_adjust"):
            with self.subTest(ref=bad_ref):
                broken = [dict(x) for x in originals]
                if bad_ref == "lost_merge":
                    broken[0]["source_variants"] = ["阿青"]
                elif bad_ref == "lost_adjust":
                    broken[-2].pop("source_variants")
                else:
                    broken[-1]["merged_into"] = bad_ref
                bad = _write_jsonl(staging / ("bad_" + bad_ref.replace(":", "_") + ".jsonl"), broken)
                with self.assertRaises(cm.UNTWError) as lost:
                    gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "PropBook",
                                  "--proposal", str(main_p), "--proposal", str(extra_p),
                                  "--patch-file", str(bad), "--check-only", "--json"])
                self.assertIn(lost.exception.code, ("INVALID_MERGE_DECISION", "PROPOSAL_MISMATCH"))
                self.assertEqual(master_path.read_bytes(), before)

        _, ok_res, _ = gp._dispatch([
            "--workspace", str(self.ws), "term", "--novel", "PropBook",
            "--proposal", str(main_p), "--proposal", str(extra_p), "--patch-file", str(good_patch), "--json",
        ])
        self.assertTrue(ok_res["written"])
        self.assertEqual(ok_res["proposal_audit"]["proposals_checked"], 6)
        self.assertEqual(ok_res["proposal_audit"]["applied"], 4)
        self.assertEqual(len(ok_res["proposal_audit"]["discarded"]), 1)
        self.assertEqual(len(ok_res["proposal_audit"]["merged"]), 1)
        saved = cm.read_json_file(nd / "MASTER_GLOSSARY.json")
        raw_saved = json.dumps(saved, ensure_ascii=False)
        for forbidden in ("qa_id", "proposal_pack", "merged_into", "discard"):
            self.assertNotIn(forbidden, raw_saved)
        lin = next(t for t in saved["terms"] if t["source"] == "林青")
        self.assertEqual(lin.get("source_variants"), ["阿青", "林青儿"])

        # 6) Near-duplicate target warning
        _, near_res, _ = gp._dispatch([
            "--workspace", str(self.ws), "term", "--novel", "PropBook",
            "--add", "--source", "林庆", "--target", "Lin Qeng", "--category", "character.name", "--json",
        ])
        self.assertTrue(any("NEAR_DUPLICATE_TARGET_WARNING" in w for w in near_res["warnings"]))

    def test_patch_relation_endpoints_soft_category_warning_id_view_and_resume_noop(self):
        nd = _init_v2_novel(self.ws, "RelBook")
        _, r1, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "RelBook", "--add", "--source", "主角", "--target", "Protagonist", "--category", "character.name", "--json"])
        _, r2, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "RelBook", "--add", "--source", "铁剑盟", "--target", "Iron Sword League", "--category", "organization.general", "--json"])
        cid_char = r1["terms"][0]["canonical_id"]
        cid_org = r2["terms"][0]["canonical_id"]

        staging = nd / "batches" / "C1_5" / "staging"
        rel1 = {"id": "rel_char_org", "from": {"ids": [cid_char]}, "to": {"ids": [cid_org]}, "from_ch": 1, "through_ch": 10, "call": "Your League", "note": "Formal"}
        rel2 = {"id": "rel_big", "from": {"ids": [cid_char]}, "to": {"ids": [cid_org]}, "from_ch": 11, "through_ch": None, "call": "Everyone", "note": "x" * 34000}
        pf = staging / "rels.json"
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps([rel1, rel2], ensure_ascii=False), encoding="utf-8")

        _, omitted, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "RelBook", "--patch-file", str(pf), "--check-only", "--json"])
        self.assertEqual(json.loads(gp.patch_json(omitted, full=True)), omitted)
        omitted = json.loads(gp.patch_json(omitted))
        self.assertTrue(omitted["preview_omitted"])
        opts = ("--patch-file",pf,"--check-only","--id","rel_big")
        self.assertTrue(self._patch_cli(nd,"relation",*opts)["preview_omitted"])
        full = self._patch_cli(nd,"relation",*opts,"--full-output")
        self.assertEqual([item["id"] for item in full["preview"]],["rel_big"])
        self.assertTrue(any("non-character" in w for w in omitted["warnings"]))
        self.assertIn(f"{cid_char} · 主角 → Protagonist (character.name)", omitted["relation_views"][0]["from_display"])
        self.assertIn(f"{cid_org} · 铁剑盟 → Iron Sword League (organization.general)", omitted["relation_views"][0]["to_display"])

        _, by_id, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "RelBook", "--patch-file", str(pf), "--check-only", "--id", "rel_char_org", "--json"])
        self.assertFalse(by_id.get("preview_omitted", False))
        self.assertEqual(len(by_id["preview"]), 1)
        self.assertEqual(by_id["preview"][0]["id"], "rel_char_org")

        p1 = staging / "rel1.json"
        p1.write_text(json.dumps([rel1], ensure_ascii=False), encoding="utf-8")
        _, c1, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "RelBook", "--patch-file", str(p1), "--json"])
        self.assertTrue(c1["written"])
        self.assertEqual(c1["added_ids"], ["rel_char_org"])
        self.assertNotEqual(c1["before_sha"], c1["after_sha"])

        _, c2, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "RelBook", "--patch-file", str(pf), "--json"])
        self.assertTrue(c2["written"])
        self.assertEqual(c2["unchanged_ids"], ["rel_char_org"])
        self.assertEqual(c2["added_ids"], ["rel_big"])

        _, c3, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "RelBook", "--patch-file", str(pf), "--json"])
        self.assertFalse(c3["written"])
        self.assertTrue(c3["noop"])
        self.assertEqual(c3["before_sha"], c3["after_sha"])

    def test_cast_lines_scene_resolution_and_relation_preview_guards(self):
        nd = _init_v2_novel(self.ws, "AddrBook")
        long_rem = "Nineteen-year-old student, " + ("polite and formal with strangers in public " * 3)
        _, r1, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "AddrBook", "--add",
                                 "--source", "阿伦", "--target", "Alan", "--category", "character.name",
                                 "--gender", "male", "--remark", long_rem, "--json"])
        _, r2, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "AddrBook", "--add",
                                 "--source", "阿伦全名", "--target", "Alan SecretFullName", "--category", "character.name",
                                 "--gender", "male", "--json"])
        _, r3, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "AddrBook", "--add",
                                 "--source", "导师", "--target", "Scholar", "--category", "character.name",
                                 "--gender", "female", "--json"])
        _, r4, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "AddrBook", "--add",
                                 "--source", "旧名", "--target", "OldDeadName", "--category", "character.name", "--json"])
        cid_short = r1["terms"][0]["canonical_id"]
        cid_secret = r2["terms"][0]["canonical_id"]
        cid_mentor = r3["terms"][0]["canonical_id"]
        cid_dep = r4["terms"][0]["canonical_id"]

        master_path = nd / "MASTER_GLOSSARY.json"
        master = json.loads(master_path.read_text(encoding="utf-8"))
        for t in master["terms"]:
            if t["canonical_id"] == cid_short:
                t["locked"] = True
                t["remark"] = "CEO_LOCK " + t["remark"]
            if t["canonical_id"] == cid_mentor:
                t["uses"] = [
                    {"from_chapter": 1, "through_chapter": 10, "target": "Scholar"},
                    {"from_chapter": 11, "target": "Archmage"},
                ]
            if t["canonical_id"] == cid_dep:
                t["decision_status"] = "deprecated"
        master_path.write_text(json.dumps(master, ensure_ascii=False, indent=2), encoding="utf-8")

        # 1. _window_glossary must not duplicate CEO_LOCK when remark already carries it
        proj_c5 = batch.project(master["terms"], "main", [5])
        grows, _, _ = batch._window_glossary(proj_c5, [], "阿伦向导师行礼。", compact=True)
        alan_line = next(line for line in grows if "Alan" in line)
        self.assertEqual(alan_line.count("CEO_LOCK"), 1)

        # 2. _cast_lines prefers scene-matched CIDs on multi-ID edges (compact), resolves active pinned CIDs instead of opaque IDs, respects uses[], and never resurrects deprecated terms
        cast_doc = {
            "schema_version": 1,
            "novel_id": "AddrBook",
            "relations": [
                {"id": "short_to_mentor", "from": {"ids": [cid_short, cid_secret]}, "to": {"ids": [cid_mentor]},
                 "from_ch": 1, "through_ch": None, "self": "tôi", "call": "cô"},
                {"id": "pinned_active", "from": {"name": "Narrator", "triggers": ["narrator"]}, "to": {"ids": [cid_secret]},
                 "from_ch": 1, "through_ch": None, "call": "he", "pin": True},
                {"id": "dep_pinned", "from": {"name": "Narrator", "triggers": ["narrator"]}, "to": {"ids": [cid_dep]},
                 "from_ch": 1, "through_ch": None, "call": "he", "pin": True},
            ],
        }
        (nd / "CAST_RELATIONS.json").write_text(json.dumps(cast_doc, ensure_ascii=False, indent=2), encoding="utf-8")
        master["_cast"] = cast_doc
        state = {"edition_id": "main"}
        lines_c5 = batch._cast_lines(nd, master, state, [5], "阿伦向导师行礼。", {}, projected=proj_c5)
        joined = "\n".join(lines_c5)
        self.assertIn("CAST short_to_mentor C1–* Alan (male) → Scholar (female) · self=tôi call=cô", joined)
        self.assertNotIn("Archmage", joined)
        self.assertNotIn("OldDeadName", joined)
        self.assertIn("CAST pinned_active C1–* name=Narrator triggers=['narrator'] → Alan SecretFullName (male) · call=he pin=True", joined)
        self.assertIn(f"CAST dep_pinned C1–* name=Narrator triggers=['narrator'] → ids=['{cid_dep}'] · call=he pin=True", joined)

        # 2b. target/name containing " (" must compare exact target, never split on " ("
        _, r_par, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "AddrBook", "--add",
                                    "--source", "假面", "--target", "Alan (fake)", "--category", "character.name",
                                    "--gender", "male", "--json"])
        _, r_cln, _ = gp._dispatch(["--workspace", str(self.ws), "term", "--novel", "AddrBook", "--add",
                                    "--source", "分身", "--target", "Alan (clone)", "--category", "character.name", "--json"])
        cid_par = r_par["terms"][0]["canonical_id"]
        cid_cln = r_cln["terms"][0]["canonical_id"]
        m_par = json.loads(master_path.read_text(encoding="utf-8"))
        cast_par = {
            "schema_version": 1, "novel_id": "AddrBook",
            "relations": [
                {"id": "paren_exact", "from": {"name": "Alan (fake)", "ids": [cid_par]}, "to": {"name": "Alan", "ids": [cid_cln]},
                 "from_ch": 1, "through_ch": None, "call": "you"},
            ],
        }
        m_par["_cast"] = cast_par
        l_par = batch._cast_lines(nd, m_par, state, [5], "假面看着分身。", {}, projected=batch.project(m_par["terms"], "main", [5]))
        self.assertEqual(l_par[0], "CAST paren_exact C1–* name=Alan (fake) (male) → name=Alan Alan (clone) · call=you")

        # 3. cmd_relation preview shows name + gender + 80-char remark snippet, warns on dropped fields, and rejects bad payloads cleanly
        staging = nd / "batches" / "C1_5" / "staging"
        staging.mkdir(parents=True, exist_ok=True)
        for bad_row in (
            {"id": "bad_1", "from_ch": 1},
            {"id": "bad_2", "from": {"ids": None}, "to": {}, "from_ch": 1},
            {"id": "bad_3", "from": {"triggers": None}, "to": {}, "from_ch": 1},
            {"id": "bad_4", "from": {"ids": [{}]}, "to": {}, "from_ch": 1},
        ):
            bad_file = staging / f"{bad_row['id']}.json"
            bad_file.write_text(json.dumps([bad_row]), encoding="utf-8")
            with self.assertRaises(cm.UNTWError) as ctx:
                gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "AddrBook", "--patch-file", str(bad_file), "--check-only", "--json"])
            self.assertEqual(ctx.exception.code, "INVALID_RELATION")

        rel_a = {"id": "edge_drop_test", "from": {"name": "Youth", "ids": [cid_short]}, "to": {"ids": [cid_mentor]},
                 "from_ch": 1, "through_ch": None, "self": "tôi", "call": "cô", "condition": "In class", "note": "Polite"}
        pf1 = staging / "r1.json"
        pf1.write_text(json.dumps([rel_a], ensure_ascii=False), encoding="utf-8")
        _, prev1, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "AddrBook", "--patch-file", str(pf1), "--check-only", "--json"])
        fd = prev1["relation_views"][0]["from_display"]
        self.assertIn("name: Youth", fd)
        self.assertIn(f"{cid_short} · 阿伦 → Alan (character.name) · male · ", fd)
        self.assertIn("…", fd)
        gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "AddrBook", "--patch-file", str(pf1), "--json"])

        rel_b = {"id": "edge_drop_test", "from": {"ids": [cid_short]}, "to": {"ids": [cid_mentor]},
                 "from_ch": 1, "through_ch": None, "call": "cô"}
        pf2 = staging / "r2.json"
        pf2.write_text(json.dumps([rel_b], ensure_ascii=False), encoding="utf-8")
        _, prev2, _ = gp._dispatch(["--workspace", str(self.ws), "relation", "--novel", "AddrBook", "--patch-file", str(pf2), "--check-only", "--json"])
        warns = "\n".join(prev2["warnings"])
        self.assertIn("dropped self", warns)
        self.assertIn("dropped condition", warns)
        self.assertIn("dropped note", warns)

    # --- A2: scoped CAST 4096 parity, ruby/boundary matching, compact_term audit stripping, risky_old_hits, single-load caching ---

    def test_migration_annotation_preserves_domain_conditions(self):
        log = "Migrated from historical milestones: C001_100_APPROVED"
        original = dict(remark="at school only", usage_note=log+" | at school only")
        row = tm.compact_term(original)
        self.assertEqual(row["remark"],"at school only")
        self.assertFalse(row.get("usage_note"))
        self.assertIn(log,original["usage_note"])
        self.assertEqual(tm.compact_term(dict(usage_note=log+" | title only"))["usage_note"],"title only")
        prefix = "Migrated from historical milestones: C1-C100"
        audit = prefix + " audited in batch v2.0.1 (ref R8, unchanged across 4 passes, zero collisions detected)"
        self.assertEqual(tm.reading_note(audit + " | at school only"), "at school only")
        self.assertIn("at school only", tm.reading_note(prefix + " at school only"))

    def test_cast_4096_parity_pin_narrator_and_compact_term_audit_strip(self):
        nd = _init_v2_novel(self.ws, "CastBook")
        terms_list = [
            {"canonical_id": "C1", "source": "阿雪", "target": "Ah Xue", "category": "character.name", "decision_status": "approved", "locked": True,
             "remark": "[QA] PASS 2026-12-20 C1_50 | Keep icy tone; Independent QA verified 2026-12-21"},
            {"canonical_id": "C2", "source": "師父", "target": "Master", "category": "character.name", "decision_status": "approved"},
            {"canonical_id": "C3", "source": "路人", "target": "Stranger", "category": "character.name", "decision_status": "approved"},
        ]
        comp = tm.compact_term(terms_list[0], linked=True)
        self.assertIn("Keep icy tone", comp["remark"])
        self.assertIn("CEO_LOCK", comp["remark"])
        self.assertNotIn("[QA] PASS", comp["remark"])
        self.assertNotIn("Independent QA verified", comp["remark"])

        edges = [
            {"id": "active_scene", "from": {"ids": ["C1"]}, "to": {"ids": ["C2"]}, "from_ch": 1, "through_ch": 5, "call": "Master"},
            {"id": "off_scene", "from": {"ids": ["C1"]}, "to": {"ids": ["C3"]}, "from_ch": 1, "through_ch": 5, "call": "You"},
            {"id": "narrator_role", "from": {"triggers": ["narrator"]}, "to": {"ids": ["C1"]}, "from_ch": 1, "through_ch": 5, "note": "3rd person"},
            {"id": "pinned_in_range", "from": {"triggers": ["narrator"]}, "to": {"ids": ["C3"]}, "from_ch": 1, "through_ch": 2, "pin": True, "note": "Keep title"},
            {"id": "pinned_expired", "from": {"triggers": ["narrator"]}, "to": {"ids": ["C3"]}, "from_ch": 1, "through_ch": 1, "pin": True, "note": "Ch1 only"},
        ]
        small_cast = {"schema_version": 1, "novel_id": nd.name, "relations": edges}
        small_bytes = json.dumps(small_cast, ensure_ascii=False).encode("utf-8")
        self.assertLess(len(small_bytes), 4096)
        (nd / "CAST_RELATIONS.json").write_bytes(small_bytes)
        res_small = [r["id"] for r in tm.relations_for(nd, terms_list, "ed1", [2], text="｜師父《しふ》が言った。", prev_tail="阿雪点头。")]

        big_bytes = small_bytes + b"\n" + b" " * 5000
        self.assertGreater(len(big_bytes), 4096)
        (nd / "CAST_RELATIONS.json").write_bytes(big_bytes)
        res_big = [r["id"] for r in tm.relations_for(nd, terms_list, "ed1", [2], text="｜師父《しふ》が言った。", prev_tail="阿雪点头。")]

        self.assertEqual(res_small, res_big)
        self.assertEqual(set(res_small), {"active_scene", "narrator_role", "pinned_in_range"})
        self.assertNotIn("off_scene", res_small)
        self.assertNotIn("pinned_expired", res_small)

    def test_w2_risky_old_hits_reduce_staging_byte_packs_and_single_load_cast(self):
        nd = _init_v2_novel(self.ws, "W2Book")
        master = {
            "schema_version": 2,
            "updated_at": "2026-12-26T00:00:00Z",
            "novel_id": "W2Book",
            "terms": [
                {"canonical_id": "T_CLEAN", "source": "灵石", "target": "Spirit Stone", "category": "object.item", "decision_status": "approved", "locked": True},
                {"canonical_id": "T_SUB", "source": "黑铁", "target": "Black Iron", "category": "object.item", "decision_status": "approved"},
                {"canonical_id": "T_LONG", "source": "黑铁城", "target": "Black Iron City", "category": "location.general", "decision_status": "approved"},
                {"canonical_id": "T_VAR", "source": "陈玄", "source_variants": ["老陈"], "target": "Chen Xuan", "category": "character.name", "decision_status": "approved"},
                {"canonical_id": "T_BRANCH", "source": "青云", "target": "Azure Cloud", "category": "organization.general", "decision_status": "branch_b_watchlist", "usage_note": "Sect name only. Verify against the source."},
                {"canonical_id": "T_CASE", "source": "Helios", "target": "Helios", "category": "character.name", "decision_status": "approved"},
            ],
        }
        cm.atomic_write_json(nd / "MASTER_GLOSSARY.json", master, allowed_root=nd)
        cast = {
            "schema_version": 1,
            "novel_id": "W2Book",
            "relations": [
                {"id": "r1", "from": {"ids": ["T_VAR"]}, "to": {"ids": ["T_CASE"]}, "from_ch": 1, "through_ch": None, "call": "Helios"},
            ],
        }
        cm.atomic_write_json(nd / "CAST_RELATIONS.json", cast, allowed_root=nd)

        src_file = nd / "SOURCE" / "ORIGINAL" / "w2.txt"
        src_file.parent.mkdir(parents=True, exist_ok=True)
        src_text = (
            "第1章 开端\n\n"
            "老陈拿着灵石走进黑铁城，看着青云牌匾，喊了一声HELIOS。\n\n"
            "第2章 继续\n\n"
            "黑铁城里灵石很多。\n\n"
            "第3章 尾声\n\n"
            "老陈离开了。\n"
        )
        src_file.write_bytes(src_text.encode("utf-8"))
        batch._dispatch(["--workspace", str(self.ws), "--json", "start", "--novel", "W2Book", "--range", "1-3"])
        batch._dispatch(["--workspace", str(self.ws), "--json", "check-source", "--novel", "W2Book", "--batch", "C1_3", "--source", str(src_file), "--build-map"])

        out_dir = nd / "batches" / "C1_3" / "staging" / "w2_slice"
        with mock.patch("core.workflow.helpers.terms.load_cast", wraps=tm.load_cast) as spy_cast:
            _, sl_res, _ = batch._dispatch([
                "--workspace", str(self.ws), "--json", "slice-window", "--novel", "W2Book", "--batch", "C1_3",
                "--mode", "w2-source", "--chapters", "1-3", "--out-dir", str(out_dir),
            ])
            self.assertEqual(spy_cast.call_count, 1)
        self.assertIn("T_BRANCH",sl_res["legacy_verify_ids"])
        risky = set(sl_res["risky_old_hits"])
        self.assertIn("T_SUB", risky)
        self.assertIn("T_VAR", risky)
        self.assertIn("T_BRANCH", risky)
        self.assertIn("T_CASE", risky)
        self.assertNotIn("T_CLEAN", risky)

        with mock.patch("core.workflow.helpers.terms.load_cast", wraps=tm.load_cast) as spy_w2:
            _, v_res, _ = integrity._dispatch([
                "--workspace", str(self.ws), "--json", "verify-w2-delivery", "--novel", "W2Book", "--batch", "C1_3",
            ])
            self.assertEqual(v_res["status"], "OK_WITH_WARNINGS")
            self.assertGreater(v_res["warning_count"],0)
            self.assertEqual(v_res["stage"],"W3")
            self.assertIn("T_BRANCH",v_res["w2_verified"]["legacy_verify_ids"])
            self.assertEqual(spy_w2.call_count, 1)

        # Single Master load on multi-chapter manual intake-raw0 (U integrity.py W2/language loader)
        raw0_file = nd / "batches" / "C1_3" / "staging" / "manual_raw0.txt"
        raw0_file.parent.mkdir(parents=True, exist_ok=True)
        raw0_file.write_text(
            "Chapter 1: Beginning\n\n"
            "Old Chen carried a Spirit Stone into Black Iron City and looked at the Azure Cloud plaque while calling Helios.\n\n"
            "Chapter 2: Continuing\n\n"
            "There were many Spirit Stones inside Black Iron City.\n\n"
            "Chapter 3: Epilogue\n\n"
            "Old Chen departed quietly.\n",
            encoding="utf-8",
        )
        orig_read_json = integrity.read_json_file
        master_reads = []
        def _count_master(p, *a, **kw):
            if Path(p).name == "MASTER_GLOSSARY.json":
                master_reads.append(p)
            return orig_read_json(p, *a, **kw)
        with mock.patch("core.workflow.helpers.integrity.read_json_file", side_effect=_count_master):
            _, intake_res, _ = integrity._dispatch([
                "--workspace", str(self.ws), "--json", "intake-raw0", "--novel", "W2Book", "--batch", "C1_3",
                "--raw0", str(raw0_file), "--origin", "manual",
            ])
        self.assertEqual(intake_res["raw0_origin"], "manual")
        self.assertEqual(len(master_reads), 1)

        # reduce-staging --emit-2b-packs respects byte budget (~35 KB) & carries related_locked & qa_identity_conflict
        st = nd / "batches" / "C1_3" / "staging"
        big_rows = [
            {"qa_id": f"Q{i:03d}", "op": "new_term", "source": f"灵石脉{i}", "needs_research": True, "context": "文" * 600}
            for i in range(1, 26)
        ]
        big_rows.append({"qa_id": "Q001", "op": "new_term", "source": "冲突词", "needs_research": True})
        big_rows.extend({"qa_id": q, "source": "龙石", "op": "new_term", "needs_research": True,
                         "context": "文" * 6000} for q in ("Q058", "Q111"))
        big_rows.extend([dict(source="霜桥",op="new_term",target="Bridge",needs_research=True),
                         dict(source="月台",op="new_term",needs_research=False),dict(source="石塔",op="new_term",target="Tower"),
                         dict(source="双月",op="new_term",sense_id="a"),
                         dict(op="new_term",term=dict(source="双月",sense_id="b",needs_research=True))])
        bad = _write_jsonl(st / "malformed.jsonl", [dict(op="new_term",term="bad")])
        with self.assertRaises(batch.cm.UNTWError) as exc:
            batch._dispatch(["--workspace",str(self.ws),"reduce-staging","--novel","W2Book","--batch","C1_3",
                             "--stage","w2","--inputs",str(bad),"--check-only"])
        self.assertEqual(exc.exception.code,"INVALID_ITEM")
        old = _write_jsonl(st / "legacy.jsonl", [dict(op="master_adjustment",term_source="星",proposed_target="Star")])
        original = gp._load_proposals(self.ws,self.ws/"novels"/"W2Book",[str(old)])[0]
        fixed = st / "fixed.jsonl"
        batch._dispatch(["--workspace",str(self.ws),"--json","reduce-staging","--novel","W2Book","--batch","C1_3",
                         "--stage","w2","--inputs",str(old),"--out",str(fixed)])
        self.assertEqual(list(original),list(gp._load_proposals(self.ws,self.ws/"novels"/"W2Book",[str(fixed)])[0]))
        self.assertEqual(next(iter(original.values()))["op"],"adjust_master")
        big_rows.extend([dict(op="new_term",source="雪原",target="Snow",chapters=[1],variants=["A"]),
                         dict(op="new_term",term=dict(source="雪原",target="Snow",chapters=[2],variants=["B"]))])
        in_p = _write_jsonl(st / "raw_2a.jsonl", big_rows)
        out_p = st / "reduced_2a.jsonl"
        _, red, _ = batch._dispatch([
            "--workspace", str(self.ws), "--json", "reduce-staging", "--novel", "W2Book", "--batch", "C1_3",
            "--stage", "w2", "--emit-2b-packs", "--inputs", str(in_p), "--out", str(out_p),
        ])
        self.assertGreater(len(red["research_packs"]), 1)
        self.assertTrue(any("qa_identity_conflict" in x for x in red["resolve_first"]))
        self.assertFalse(any("row" in x for x in red["resolve_first"]))
        merged = [json.loads(line) for line in out_p.read_text("utf-8").splitlines()]
        snow, = [r for r in merged if r.get("source")=="雪原"]
        self.assertEqual((snow["chapters"],snow["source_variants"]),([1,2],["A","B"]))
        parts = [g for pack in red["research_packs"] for g in pack if g["root"] == "龙石"]
        self.assertEqual([g["qa_ids"] for g in parts], [["Q058"], ["Q111"]])
        roots = {g["root"] for pack in red["research_packs"] for g in pack}
        self.assertTrue({"霜桥","月台"} <= roots)
        groups={g["root"]:g for pack in red["research_packs"] for g in pack}
        self.assertEqual(groups["霜桥"]["needs_research_rows"],groups["霜桥"]["rows"])
        self.assertEqual(groups["月台"]["needs_research_rows"],[])
        self.assertEqual(len(groups["双月"]["rows"]),2)
        self.assertEqual(groups["双月"]["needs_research_rows"],groups["双月"]["rows"][1:])
        self.assertNotIn("石塔",roots)
        first_group = red["research_packs"][0][0]
        self.assertTrue(any(lk["canonical_id"] == "T_CLEAN" for lk in first_group.get("related_locked", [])))

class TestDelivery217(unittest.TestCase):
    def test_patch_invocation_matrix(self):
        from contextlib import nullcontext,redirect_stdout,redirect_stderr
        from unittest.mock import patch
        from io import StringIO
        payload=dict(written=True,preview=["雪"*700000])
        for cmd in ("term","relation","apply-reader","bulk-replace"):
            for flag in ([],["--json"]):
                for full in ([],["--full-output"]):
                    handler={"term":"cmd_term","relation":"cmd_relation"}.get(cmd,"cmd_apply_reader")
                    with self.subTest(cmd=cmd,flags=flag+full),patch.object(gp.cm,"resolve_workspace",return_value=Path(".")), \
                         patch.object(gp.cm,"helper_lease",return_value=nullcontext()),patch.object(gp,handler,return_value=payload) as call,redirect_stdout(StringIO()) as buf:
                        self.assertEqual(gp.main([cmd,"--novel","demo",*flag,*full]),0)
                        call.assert_called_once()
                        self.assertEqual("preview" in json.loads(buf.getvalue()),bool(full))
                        self.assertEqual(len(buf.getvalue().encode())>32768,bool(full))
                        call.side_effect = ValueError("invalid input")
                        buf.seek(0)
                        buf.truncate()
                        with redirect_stderr(StringIO()) as err:
                            self.assertEqual(gp.main([cmd,"--novel","demo",*flag,*full]),gp.cm.EXIT_USAGE)
                        if flag:
                            self.assertEqual(err.getvalue(),"")
                            self.assertEqual(json.loads(buf.getvalue())["code"],"INVALID_INPUT")
                        else:
                            self.assertIn("INVALID_INPUT",err.getvalue())
                        self.assertEqual(json.loads(buf.getvalue())["status"] if flag else buf.getvalue(),
                                         "ERROR" if flag else "")
    def test_delivery_warnings(self):
        english="the name of this city is used here when people speak softly"
        self.assertTrue(integrity._english_note(english))
        for note in [english.rsplit(" ",1)[0],english+" một",'"'+english+'"',"https://a.co/name "+"the of "*8,"IP"]:
            self.assertFalse(integrity._english_note(note))
        t=dict(source="雪",target="Snow",canonical_id="A",category="entity.place",remark=english,usage_note=english)
        def check(other,vi=True):
            rows=[t,dict(t,canonical_id="B",**other)]
            return integrity._w2_warnings(rows,rows,[{"from":dict(ids=["A"]),"to":{}}],{1:"雪"},None,vi)
        for key in ("duplicate_note","english_note","target_case","check_cast_endpoint"):
            self.assertIn((key,"A"),check(dict(target="snow")))
        self.assertNotIn(("english_note","A"),check({},False))
        for other in [dict(target="Snów"),dict(target="snow",senses=[dict(meaning="Other")])]:
            self.assertNotIn(("target_case","A"),check(other))
        arc = dict(target="snow",scope="arc",uses=[dict(from_chapter=2,target="snow")])
        self.assertNotIn(("target_case","A"),check(arc))
        self.assertEqual(gp._before_fields({},dict(a=1),dict(a=None)),dict(a=dict(value=None)))
        self.assertEqual(gp._before_fields(t,dict(t)),{})
        self.assertEqual(gp._before_fields(dict(a=None,b=False),dict(a=1,b=False,c=None)),dict(a=dict(value=None),c=dict(absent=True)))

if __name__ == "__main__":
    unittest.main()

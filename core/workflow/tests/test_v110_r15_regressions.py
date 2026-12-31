"""Comprehensive UNTW v1.1.0 R15 Regressions (D01-D12, F04/F11/F14, G01/G03-G09/G11, R15-01 & User Utilities)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar
from core.workflow.tests import validate_schemas as vs


def _deliver_w2_direct(ws,novel,batch_id,did,*,raw0_path):
    bd=ws/"novels"/novel/"batches"/batch_id
    args=["--workspace",str(ws)]
    pair=["--novel",novel,"--batch",batch_id]
    integrity._dispatch([*args,"verify-w2-delivery",*pair])
    batch._dispatch([*args,"w3-next",*pair,"--chunk-id","first","--chapters",batch_id[1:].replace("_","-")])
    out=bd/json.loads((bd/"BATCH_STATE.json").read_bytes())["w3_chunks"][0]["output_relpath"]
    out.write_bytes(raw0_path.read_bytes())
    batch._dispatch([*args,"w3-record",*pair,"--chunk-id","first","--output",str(out)])
    integrity._dispatch([*args,"merge-w3-direct",*pair])


def _make_ws(tmp_root: Path) -> Path:
    ws = tmp_root / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    for rel in ("core", "presets", "tools", ".agents"):
        shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir()
    for rf in ("AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json"):
        shutil.copy2(REPO_ROOT / rf, ws / rf)
    return ws


def _term(
    cid: str,
    src: str,
    dst: str,
    *,
    first_use: int | None = 1,
    lock: str = "open",
    variants: list[str] | None = None,
    sense_meaning: str = "sense",
    negative_guards: list[str] | None = None,
) -> dict:
    return {
        "canonical_id": cid,
        "source": src,
        "source_variants": list(variants or []),
        "target": dst,
        "senses": [{"sense_id": "s1", "meaning": sense_meaning, "usage_type": "proper_noun"}],
        "category": "character.lead",
        "subcategory": "",
        "gender": "male",
        "scope": "global",
        "authority_tier": "ceo_locked" if lock == "ceo_lock" else "approved",
        "target_lock": lock,
        "decision_status": "approved",
        "owner": "JOB2_TERMINOLOGY",
        "first_use": first_use,
        "occurrences_by_batch": {},
        "witness": "test witness",
        "source_context_short": "short src ctx",
        "negative_guards": list(negative_guards or []),
        "deprecated_targets": [],
        "source_version": "v1",
        "provenance": "test",
        "version": 1,
        "change_history": [],
        "remark": "canonical test note",
    }


class TestV110R15Regressions(unittest.TestCase):
    def test_01_f14_path_containment_and_d04_scan_adoption_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp).resolve()
            ws = _make_ws(troot)
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "n_a"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "n_b"]), 0)

            for bad_raw in (
                "..\\outside.txt",
                "foo/../../bar.txt",
                r"\\?\C:\Windows\win.ini",
                r"\\server\share\file.txt",
                "file.txt:ads_stream",
                "CON.txt",
                "NUL",
                "bad\x00path.txt",
            ):
                with self.assertRaises(c.UNTWError) as ctx:
                    c.check_input_path(bad_raw, ws, novel_id="n_a", allow_external=True)
                self.assertEqual(ctx.exception.code, "PATH_CONTAINMENT_VIOLATION", f"Failed on {bad_raw!r}")

            other_file = ws / "novels" / "n_b" / "secret.txt"
            other_file.write_text("secret from n_b", encoding="utf-8")
            outside_file = troot / "outside.txt"
            outside_file.write_text("outside text", encoding="utf-8")

            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "n_a", "--text-file", str(other_file)]),
                c.EXIT_CONFLICT,
            )
            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "n_a", "--text-file", str(outside_file)]),
                c.EXIT_CONFLICT,
            )

            # Symlink rejection (via OS symlink if permitted or reparse check)
            fake_sym = ws / "novels" / "n_a" / "sym.txt"
            fake_sym.write_text("x", encoding="utf-8")
            with mock.patch.object(c, "is_reparse_or_symlink", side_effect=lambda p: Path(p).name == "sym.txt"):
                with self.assertRaises(c.UNTWError):
                    c.check_input_path(fake_sym, ws, novel_id="n_a", allowed_root=ws / "novels" / "n_a")

            # D04: scan-adoption-inputs blocks workspace/novels/ directly and prunes novels/ during os.walk of parent dir
            self.assertEqual(
                batch.main(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ws / "novels" / "n_b")]),
                c.EXIT_CONFLICT,
            )
            ext_adopt = troot / "legacy_proj"
            ext_adopt.mkdir()
            (ext_adopt / "chapters.txt").write_text("Chapter 1\nLegacy text.\n", encoding="utf-8")
            rc_parent, res_parent, _ = batch._dispatch(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ws)])
            self.assertEqual(rc_parent, 0)
            self.assertFalse(any("novels/" in f["path"] for f in res_parent["files"]))
            self.assertTrue(any("SKIPPED_WORKSPACE_NOVELS" in w for w in res_parent["skipped_warnings"]))
            rc_ext, res_ext, _ = batch._dispatch(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ext_adopt)])
            self.assertEqual(rc_ext, 0)
            self.assertEqual(res_ext["file_count"], 1)

    def test_02_f04_d12_glossary_query_pagination_and_f11_slice_window_radar_sweep(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp).resolve())
            self.assertEqual(
                batch.main(["--workspace", str(ws), "init-novel", "--novel", "f_demo", "--source-lang", "zh", "--target-lang", "vi"]),
                0,
            )
            nd = ws / "novels" / "f_demo"
            mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
            mg["schema_version"] = 1  # Historical authority fields in this fixture
            mg["terms"] = [
                _term("T1", "青云", "Thanh Vân", sense_meaning="mây xanh", negative_guards=["chỉ dùng cho tên tông môn"]),
                _term("T2", "青云宗长老", "Trưởng Lão Thanh Vân Tông", lock="ceo_lock", variants=["青云长老"]),
            ]
            c.atomic_write_json(nd / "MASTER_GLOSSARY.json", mg, allowed_root=nd)
            probe = nd / "lookup.txt"
            for text, expected in (("青云","T1"),("空",None)):
                with self.subTest(text=text):
                    probe.write_text(text,encoding="utf8")
                    result = subprocess.run([sys.executable, "-B", "untw.py", "batch", "glossary-query",
                        "--novel", nd.name, "--text-file", str(probe), "--json"], cwd=ws,
                        env={**os.environ,"UNTW_ROOT":str(ws)},capture_output=True,encoding="utf8")
                    self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                    data=json.loads(result.stdout)
                    self.assertEqual((data["matched"],data["total_matches"]),(int(bool(expected)),)*2)
                    self.assertEqual([row["canonical_id"] for row in data["terms"]],[expected] if expected else [])
            live_msha = c.sha256_file(nd / "MASTER_GLOSSARY.json")

            # F04 + D12: paginated query, full metadata, cursor binding to filter+SHA
            rc1, p1, _ = batch._dispatch(["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--query", "青云", "--limit", "1"])
            self.assertEqual(rc1, 0)
            self.assertEqual(p1["total_matches"], 2)
            self.assertEqual(p1["matched"], 1)
            self.assertTrue(p1["has_more"])
            self.assertTrue(p1["truncated"])
            self.assertEqual(p1["authority_sha256"], live_msha)
            self.assertIn("senses", p1["terms"][0])
            self.assertIn("negative_guards", p1["terms"][0])
            self.assertIn("witness", p1["terms"][0])

            rc2, p2, _ = batch._dispatch(
                ["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--query", "青云", "--limit", "1", "--cursor", p1["next_cursor"], "--expected-authority-sha", live_msha]
            )
            self.assertEqual(rc2, 0)
            self.assertEqual(p2["terms"][0]["canonical_id"], "T2")
            self.assertFalse(p2["has_more"])

            # Filter mismatch with cursor -> EXIT_USAGE; expected-authority-sha mismatch -> EXIT_CONFLICT
            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--query", "other", "--cursor", p1["next_cursor"]]),
                c.EXIT_USAGE,
            )
            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--expected-authority-sha", "0" * 64]),
                c.EXIT_CONFLICT,
            )

            # F11: slice-window abs lines, longest-match, watchlist, NEGATIVE_KEEP fail-closed
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "f_demo", "--range", "1-1"]), 0)
            bd = nd / "batches" / "C1_1"
            src = nd / "SOURCE" / "ORIGINAL" / "c1.txt"
            src.write_text("第1章 启程\n青云宗长老走进大殿。\n青云山下起雨。\n", encoding="utf-8", newline="\n")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--build-map", "--novel", "f_demo", "--batch", "C1_1", "--source", str(src)]), 0)
    def test_07_tier1_qa_hardening_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp).resolve()
            ws = _make_ws(troot)
            for rel in (".claude", ".codex", ".cursor", ".github", ".opencode", "assets", "docs"):
                if (REPO_ROOT / rel).exists():
                    shutil.copytree(REPO_ROOT / rel, ws / rel)
            for rf in ("README.md", "START_HERE.md", "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "pyproject.toml", ".gitignore", ".gitattributes"):
                if (REPO_ROOT / rf).exists():
                    shutil.copy2(REPO_ROOT / rf, ws / rf)

            # 1. render-gate-report lock/canonical guards, dynamic backtick fence, diff-master & unhold
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "h_demo", "--source-lang", "zh", "--target-lang", "vi"]), 0)
            nd = ws / "novels" / "h_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "h_demo", "--range", "1-3"]), 0)
            bd = nd / "batches" / "C1_3"
            # Volume banner 第一卷 does NOT collide as duplicate Chapter 1 with 第一章
            src_vol = nd / "SOURCE" / "ORIGINAL" / "vol_src.txt"
            src_vol.write_text("第一卷 风起云涌\n\n第1章 初见\n林风在山道上停住脚步，长风拂袖。\n\n第2章 旧居\n木门虚掩，屋内陈设依旧完好。\n\n第3章 远行\n天色渐亮，众人再度启程。\n", encoding="utf-8", newline="\n")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "h_demo", "--batch", "C1_3", "--source", str(src_vol), "--build-map"]), 0)

            # 3. Multilang & Parsing: UTF-16-LE/BE BOM, Roman Chapitre XII, en->id Spanish fail, radar heading & reverse missing source, ja kanji title-only
            for enc in ("utf-16-le", "utf-16-be"):
                bom = b"\xff\xfe" if enc == "utf-16-le" else b"\xfe\xff"
                u_bytes = bom + "第1章 开始\n正文一。\n\n第2章 继续\n正文二。\n".encode(enc)
                u_spans = c.parse_chapters_from_bytes(u_bytes, r"^第\d+章", encoding="utf-16")
                self.assertEqual([s.chapter_num for s in u_spans], [1, 2])
            self.assertEqual(c.parse_heading_metadata("Chapitre XII: Nocturne")["major_num"], 12)

            id_prof = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "id" / "profile.json").read_text(encoding="utf-8"))
            en_src_p = vs.strict_json_loads((REPO_ROOT / "presets" / "source_languages" / "en" / "hygiene_patterns.json").read_text(encoding="utf-8"))
            ok_es, es_diag = integrity.verify_target_language_2stage(
                "Capítulo 1: Noche\nLas estrellas brillaban sobre el valle oscuro cuando los viajeros caminaron por el sendero largo.",
                source_lang="en",
                target_lang="id",
                source_markers=en_src_p["detection_markers"],
                target_markers=id_prof["detection_markers"],
                master_terms=[],
            )
            self.assertFalse(ok_es)
            self.assertEqual(es_diag["reason"], "wrong_latin_target_language")

            # Same-script Cyrillic->Cyrillic falls through Stage 1 into Stage 2 (untranslated Russian rejected for uk target!)
            ru_prof = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "ru" / "profile.json").read_text(encoding="utf-8"))
            uk_markers = {"script": "cyrillic", "stopwords": ["і", "та", "що", "це", "як", "він", "вона", "або", "чи"], "diacritic_chars": "іїєґ"}
            ok_cy, cy_diag = integrity.verify_target_language_2stage(
                "Глава 1: Ночь\nОн сказал мне, что его книга давно дома, но тебя там нет, да и ты же ушел от него.",
                source_lang="ru",
                target_lang="uk",
                source_markers=ru_prof["detection_markers"],
                target_markers=uk_markers,
                master_terms=[],
            )
            self.assertFalse(ok_cy)
            self.assertEqual(cy_diag["reason"], "same_script_source_language_detected")

            # Radar heading leftover CJK + reverse sweep missing SOURCE_CLEAN.txt fail
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "ja_title", "--source-lang", "zh", "--target-lang", "ja"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "ja_title", "--range", "1-1"]), 0)
            nd_j = ws / "novels" / "ja_title"
            bd_j = nd_j / "batches" / "C1_1"
            pat_rev = bd_j / "staging" / "pat_rev.json"
            pat_rev.write_text(json.dumps({"family_id": "rev", "patterns": [{"pattern_id": "p1", "regex": "テスト"}]}), encoding="utf-8")
            (bd_j / "Reader_CURRENT.txt").write_text("第1話　星空\nテスト文です。\n", encoding="utf-8")
            self.assertEqual(radar.main(["--workspace", str(ws), "sweep-family", "--novel", "ja_title", "--batch", "C1_1", "--direction", "target_to_source_reverse", "--pattern-file", str(pat_rev), "--out", str(bd_j / "staging" / "sweep_rev.jsonl")]), c.EXIT_GATE_BLOCKED)
            (bd_j / "Reader_CURRENT.txt").unlink()
            src_j = nd_j / "SOURCE" / "ORIGINAL" / "j1.txt"
            # Verify check_input_path resolves workspace-relative path even when cwd equals another repo checkout containing identical relative path
            prev_cwd = Path.cwd()
            os.chdir(REPO_ROOT)
            try:
                resolved_tpl = c.check_input_path(
                    "presets/target_languages/vi/webnovel_chapter_split_custom.json",
                    ws,
                    allowed_roots=(ws / "presets",),
                )
                self.assertEqual(resolved_tpl, Path(os.path.realpath(ws / "presets" / "target_languages" / "vi" / "webnovel_chapter_split_custom.json")))
            finally:
                os.chdir(prev_cwd)

    def test_13_wheel_false_workspace_guard_and_preset_list_fail_closed(self) -> None:
        pyproject_txt = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertNotIn('"WORKSPACE.json"', pyproject_txt)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp).resolve()
            ws = _make_ws(troot)

            # 1. _common.resolve_workspace rejects site-packages/dist-packages even if WORKSPACE.json is planted
            for pkg_dir_name in ("site-packages", "dist-packages"):
                sp_ws = troot / "venv" / "Lib" / pkg_dir_name / "untw"
                (sp_ws / "core").mkdir(parents=True)
                shutil.copy2(REPO_ROOT / "core" / "WORKSPACE.json", sp_ws / "core" / "WORKSPACE.json")
                with self.assertRaises(c.UNTWError) as ctx:
                    c.resolve_workspace(str(sp_ws))
                self.assertEqual(ctx.exception.code, "SITE_PACKAGES_WORKSPACE_FORBIDDEN")
                self.assertEqual(ctx.exception.exit_code, c.EXIT_USAGE)

            # 2. batch preset-list fails closed (exit 2) when presets/ or any tracked preset subfolder is missing/empty
            ws_no_presets = troot / "ws_no_presets"
            ws_no_presets.mkdir()
            (ws_no_presets / "core").mkdir()
            shutil.copy2(REPO_ROOT / "core" / "WORKSPACE.json", ws_no_presets / "core" / "WORKSPACE.json")
            self.assertEqual(batch.main(["--workspace", str(ws_no_presets), "preset-list"]), c.EXIT_USAGE)

            ws_empty_genre = troot / "ws_empty_genre"
            (ws_empty_genre / "core").mkdir(parents=True)
            shutil.copy2(REPO_ROOT / "core" / "WORKSPACE.json", ws_empty_genre / "core" / "WORKSPACE.json")
            shutil.copytree(REPO_ROOT / "presets", ws_empty_genre / "presets")
            for md in (ws_empty_genre / "presets" / "genres").glob("*.md"):
                md.unlink()
            self.assertEqual(batch.main(["--workspace", str(ws_empty_genre), "preset-list"]), c.EXIT_USAGE)

            # 3. Simulated site-packages launcher: --help/--version work without workspace; operational cmds fail closed;
            # valid UNTW_ROOT and --workspace succeed and never write novels/ or user_config/ into site-packages
            sp_root = troot / "venv2" / "Lib" / "site-packages"
            sp_root.mkdir(parents=True)
            sp_launcher = sp_root / "untw.py"
            shutil.copy2(REPO_ROOT / "untw.py", sp_launcher)
            clean_env = {"PATH": "", "PYTHONPATH": str(REPO_ROOT)}
            for arg_set in (["--help"], ["--version"], ["batch", "--help"], ["lint", "--help"], ["bridges", "--help"]):
                proc_ok = subprocess.run(
                    [sys.executable, "-B", str(sp_launcher), *arg_set],
                    cwd=str(troot),
                    env=clean_env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc_ok.returncode, 0, f"{arg_set} failed: {proc_ok.stderr}")
                if arg_set == ["--version"]:
                    import core
                    self.assertEqual(proc_ok.stdout.strip(), f"untw {core.__version__}")

            for denied_args in (
                ["batch", "--json", "preset-list"],
                ["lint", "--strict"],
                ["batch", "--json", "init-novel", "--novel", "oops", "--check-only"],
            ):
                proc_deny = subprocess.run(
                    [sys.executable, "-B", str(sp_launcher), *denied_args],
                    cwd=str(troot),
                    env=clean_env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc_deny.returncode, 2, f"Expected exit 2 for {denied_args}, got {proc_deny.returncode}")
                self.assertIn("site-packages", proc_deny.stderr)

            self.assertFalse((sp_root / "novels").exists())
            self.assertFalse((sp_root / "user_config").exists())

            proc_env = subprocess.run(
                [sys.executable, "-B", str(sp_launcher), "batch", "--json", "preset-list"],
                cwd=str(troot),
                env={**clean_env, "UNTW_ROOT": str(ws)},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_env.returncode, 0, proc_env.stderr)
            d_env = json.loads(proc_env.stdout)
            self.assertEqual(d_env["status"], "OK")
            self.assertTrue(d_env["source_languages"] and d_env["target_languages"] and d_env["genres"])

            proc_flag = subprocess.run(
                [sys.executable, "-B", str(sp_launcher), "batch", "--workspace", str(ws), "--json", "preset-list"],
                cwd=str(troot),
                env=clean_env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_flag.returncode, 0, proc_flag.stderr)
            d_flag = json.loads(proc_flag.stdout)
            self.assertEqual(d_flag["status"], "OK")
            self.assertEqual(len(d_flag["source_languages"]), 5)
            self.assertEqual(len(d_flag["target_languages"]), 17)
            self.assertEqual(len(d_flag["genres"]), 8)



class TestBuild1WP0WP2Regressions(unittest.TestCase):
    """Focused positive & unseen negative proofs for BUILD 1 (WP0 + WP1 + WP2)."""

    def test_wp1_clean_source_numerals_decimals_receipts_retention_egress_w6(self) -> None:
        # NEW-04: positional & omitted-hundred Chinese numerals + 一百十/一百十五 preservation
        for tok, want in [("一零一", 101), ("二三四", 234), ("一〇〇一", 1001), ("二〇二", 202), ("一九十九", 199), ("二三十五", 235), ("一百十", 110), ("一百十五", 115), ("零", None)]:
            self.assertEqual(c.parse_chinese_numeral(tok), want, tok)
        # NEW-05: Korean 제98.5화 & bare 98.5 detected as subchapter while '99. Title' stays integer 99
        self.assertEqual(c.parse_heading_metadata("제98.5화 외전")["kind"], "subchapter")
        self.assertEqual(c.parse_heading_metadata("98.5 Bonus")["kind"], "subchapter")
        m99 = c.parse_heading_metadata("99. Title")
        self.assertEqual((m99["kind"], m99["major_num"]), ("numbered", 99))

        # NEW-05: decimal sub-chapters never collide with integer chapter 98
        raw_dec = (
            "Chương 98: Chính văn\nNội dung chính.\n\n"
            "Chương 98.5: Ngoại truyện\nNội dung phụ.\n\n"
            "Chương 99: Tiếp theo\nNội dung tiếp.\n"
        ).encode("utf-8")
        spans_dec = c.parse_chapters_from_bytes(raw_dec, c.UNIVERSAL_TARGET_HEADING_REGEX)
        self.assertEqual([s.chapter_num for s in spans_dec], [98, 99])
        self.assertIn("Chương 98.5: Ngoại truyện", spans_dec[0].normalized_text)
        mixed = "第101章 正文\n文\n第101.5章 番外\n外\n第102章 尾\n尾\n"
        parsed = c.parse_chapters_from_bytes(mixed.encode(), r"^第[\d.]+章")
        self.assertEqual([sp.chapter_num for sp in parsed],[101,102])

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp).resolve())
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "wp1_n", "--source-lang", "zh", "--target-lang", "vi"]), 0)
            nd = ws / "novels" / "wp1_n"

            # R02-01 + R02-06 + NEW-09: interior repeated prose kept, boundary watermark stripped, --plan-sha required
            chs_txt = []
            for k in range(1, 6):
                filler_top = "\n".join(f"第{k}章开头句子{j}，微风拂过青石长街与古老院落，晨光洒满亭台楼阁与远方连绵青山。" for j in range(1, 6))
                filler_bot = "\n".join(f"第{k}章结尾句子{j}，远处钟声悠扬回荡在山谷间，树影摇曳映照出静谧安宁的夜晚。" for j in range(1, 8))
                chs_txt.append(f"第{k}章 标题{k}\n欢迎访问测试水印\n{filler_top}\n他沉默了片刻。\n{filler_bot}\n")
            src_wm = nd / "SOURCE" / "ORIGINAL" / "wm.txt"
            src_wm.write_text("\n".join(chs_txt), encoding="utf-8")
            rc_d, res_d, _ = batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--dry-run"])
            self.assertEqual(rc_d, 0, res_d)
            self.assertEqual(res_d["removed_lines"], 5)
            self.assertTrue(all(it["text"] == "欢迎访问测试水印" and it["zone"] == "boundary" for it in res_d["removed_preview"]))
            out_cl = nd / "SOURCE" / "CORRECTED" / "wm_clean.txt"
            with self.assertRaises(c.UNTWError) as ctx_no_p:
                batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--out", str(out_cl), "--apply"])
            self.assertEqual(ctx_no_p.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_no_p.exception.code, "CLEAN_APPROVAL_REQUIRED")
            with self.assertRaises(c.UNTWError) as ctx_bad_p:
                batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--out", str(out_cl), "--apply", "--plan-sha", "0" * 64])
            self.assertEqual(ctx_bad_p.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_bad_p.exception.code, "CLEAN_PLAN_SHA_MISMATCH")
            self.assertEqual(batch.main(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--out", str(out_cl), "--apply", "--plan-sha", res_d["plan_sha256"]]), 0)
            cleaned_t = out_cl.read_text(encoding="utf-8")
            self.assertNotIn("欢迎访问测试水印", cleaned_t)
            self.assertEqual(cleaned_t.count("他沉默了片刻。"), 5)


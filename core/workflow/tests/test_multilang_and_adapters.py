"""Dual-W3 Adapters, Lane B Attempt Reclaim, Bidirectional Switch & Multilang Fixture Tests."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.adapters.ainiee import AiNieeAdapter
from core.workflow.adapters.agent_direct import AgentDirectAdapter
from core.workflow.adapters.custom import CustomDeclarativeAdapter, validate_custom_adapter_config
from core.workflow.adapters.galtransl import GalTranslAdapter
from core.workflow.adapters.generic_csv_md import GenericCsvMdAdapter
from core.workflow.adapters.linguagacha import LinguaGachaAdapter
from core.workflow.adapters.tbl import TBLAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, integrity, radar
from core.workflow.tests import validate_schemas as vs

FIXTURES_DIR = REPO_ROOT / "core" / "workflow" / "tests" / "fixtures" / "multilang"


def _ws(tmp_root: Path) -> Path:
    ws = tmp_root / "ws"
    ws.mkdir()
    shutil.copytree(REPO_ROOT / "core", ws / "core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(REPO_ROOT / "presets", ws / "presets")
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir()
    return ws


def _term(cid: str, src: str, dst: str, gender: str = "male", deprecated: list | None = None) -> dict:
    return {
        "canonical_id": cid,
        "source": src,
        "source_variants": [],
        "target": dst,
        "senses": [{"sense_id": "s1", "meaning": "term", "usage_type": "proper_noun"}],
        "category": "character.lead",
        "subcategory": "",
        "gender": gender,
        "scope": "global",
        "authority_tier": "approved",
        "target_lock": "open",
        "decision_status": "approved",
        "owner": "JOB2_TERMINOLOGY",
        "first_use": 1,
        "occurrences_by_batch": {},
        "witness": "",
        "source_context_short": "",
        "negative_guards": ["例外"],
        "deprecated_targets": deprecated or [],
        "source_version": "v1",
        "provenance": "test",
        "version": 1,
        "change_history": [],
        "remark": "",
    }


class TestMultilangAndAdapters(unittest.TestCase):
    def test_live_retention_and_post_conflicts(self):
        import hashlib
        from core.workflow.adapters.galtransl import _format_warnings
        from core.workflow.adapters.linguagacha import _literal

        self.assertEqual(_literal("A.B C++-字/🍎[1]\\"), "A\\.B C\\+\\+-字/🍎\\[1\\]\\\\")
        warnings = list(_format_warnings(["A#B\tZ", "A->B#C\tZ", "^^x\tZ"], [],
                                         ["mono\tX", "A    B\tZ", "1^X\tY", r"a\n" + "\tb"]))
        self.assertEqual(len(warnings), 6)
        terms = [dict(source="玉", target="Đá quý", deprecated_targets=[
            dict(source_exact="玉", stale_target=old, replacement="Đá quý", rationale="obsolete")
            for old in ("Ngọc", "Đá cũ")]),
            dict(source="白玉", target="Bạch Ngọc"), dict(source="A.B", target="A.B")]
        for i, term in enumerate(terms):
            term.update(canonical_id=f"T{i}", category="object.weapon", decision_status="approved")
        data = dict(master_glossary={"terms": terms}, novel_profile=dict(
            novel_id="demo", source_language="zh", target_language="vi", effective_config={}))
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            src = root / "source.txt"
            src.write_bytes("第1章 石\n玉 A.B".encode())
            for adapter, name in [(AiNieeAdapter(), "ainiee"), (GalTranslAdapter(), "galtransl"),
                                  (LinguaGachaAdapter(), "linguagacha")]:
                folder = root / name
                adapter.serialize_delivery(out_dir=folder, source_clean_path=src, style_text="Crisp.",
                                           batch_id="demo", **data)
                def verify():
                    return adapter.verify_delivery(delivery_dir=folder, expected_source_sha=hashlib.sha256(
                        src.read_bytes()).hexdigest(), w2_decisions={}, **data)
                self.assertEqual(verify(), [])
                if name != "linguagacha":
                    post = folder / ("postDict.txt" if name == "galtransl" else "post_translation.json")
                    self.assertIn("Đá cũ", post.read_text(encoding="utf8"))
                    self.assertNotIn("Ngọc", post.read_text(encoding="utf8"))
                    self.assertIn("Bạch Ngọc", (folder / "TRANSLATOR_BRIEF.md").read_text(encoding="utf8"))
                    original = post.read_bytes()
                    post.write_bytes(("Ngọc\tĐá quý\n" if name == "galtransl" else
                                      json.dumps([dict(src="Ngọc", dst="Đá quý")])).encode())
                    self.assertIn("would mutate", str(verify()))
                    post.write_bytes(original)
                if name != "galtransl":
                    path = folder / ("exclusion_list.json" if name == "ainiee" else "text_preserve.json")
                    key, value = ("markers", "A.B") if name == "ainiee" else ("src", r"A\.B")
                    self.assertEqual(json.loads(path.read_bytes())[0][key], value)
                    for bad in [[], [{"src":"A.B","info":""}], [{key:".*","info":""}]]:
                        path.write_bytes(json.dumps(bad).encode())
                        self.assertTrue(verify())

    def test_uncovered_stale_names(self):
        from core.workflow.helpers.radar import scan_chapter_pair
        from core.workflow.helpers.terms import review_terms
        def hits(source, target, new="Đá quý", old="Ngọc", lang="vi", other="Bạch Ngọc"):
            terms = [dict(source="玉", target=new, deprecated_targets=[
                dict(source_exact="玉", stale_target=old, replacement=new)]),
                dict(source="白玉", target=other)]
            rows = list(review_terms(terms, "main", 1))
            findings = scan_chapter_pair(chapter_id=1, source_text="第1章 石\n"+source,
                reader_text="Chapter 1\n"+target, raw0_text=None, master_terms=rows, watchlist=[],
                profile=dict(source_language="zh", target_language=lang,
                             effective_config=dict(min_ratio_chars=80, punctuation_policy={})))
            return [x["severity"] for x in findings if x["check"] == "deprecated_target_resurfaced"]
        for source, expected in [("白玉", []), ("玉", ["blocking"]), ("白玉和玉", ["blocking"])]:
            self.assertEqual(hits(source, "Ngọc", other="Ngọc"), expected)
        self.assertEqual(hits("玉", "Bạch Ngọc và NgọcLan"), [])
        self.assertEqual(hits("玉", "Bạch Ngọc và Ngọc"), ["blocking"])
        self.assertEqual(hits("玉\n白玉", "Bạch Ngọc\nNgọc"), [])
        self.assertEqual(hits("玉\n白玉", "Ngọc"), ["warning"])
        self.assertEqual(hits("玉", "他看见青龙剑。", "青龙剑", "龙", "zh"), [])
        self.assertEqual(hits("玉", "青龙剑与龙", "青龙剑", "龙", "zh"), ["blocking"])
        self.assertEqual(hits("玉", "İstanbul", "İstanbul", "istanbul", "tr-TR"), [])
        self.assertEqual(hits("玉", "Işık", "Işık", "ışık", "tr"), [])

    def test_untranslated_source_is_not_exempt_by_glossary_membership(self):
        for src,dst,term,target in [("ja","en","怪物","monster"),("ja","en","マンション","apartment"),
                                    ("ko","zh","화산파","华山派")]:
            profile = dict(source_language=src,target_language=dst,effective_config={})
            def residue(value):
                terms = [_term("A",term,value)]
                signals = radar.scan_chapter_pair(chapter_id=1,source_text="1\n"+term,
                    reader_text="1\n"+term,raw0_text=None,profile=profile,master_terms=terms,watchlist=[])
                return any(row["check"]=="leftover_source_script" for row in signals)
            self.assertTrue(residue(target))
            self.assertFalse(residue(term))
            self.assertIn(term, integrity._strip_exemptions(term, [_term("A",term,target)]))
        shared = radar.scan_chapter_pair(chapter_id=2,source_text="2\n怪物",reader_text="2\n怪物",
            raw0_text=None,profile=dict(source_language="ja",target_language="zh",effective_config={}),
            master_terms=[],watchlist=[])
        self.assertFalse(any(row["check"]=="leftover_source_script" for row in shared))

    def test_all_six_adapters_plus_declarative_custom_and_rce_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp).resolve()
            src = tdir / "src.txt"
            src.write_text("第1章 开端\n林风拔出长剑，走向青云宗。\n", encoding="utf-8")
            profile = vs.strict_json_loads((REPO_ROOT / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            mg = {
                "schema_version": 1,
                "novel_id": "demo",
                "updated_at": c.utc_now_iso(),
                "terms": [_term("T1", "林风", "Lin Feng", "male"), _term("T2", "青云宗", "Azure Cloud Sect", "not_applicable")],
            }

            for adapter in (
                TBLAdapter(),
                AiNieeAdapter(),
                LinguaGachaAdapter(),
                GalTranslAdapter(),
                GenericCsvMdAdapter(),
                AgentDirectAdapter(),
            ):
                od = tdir / f"out_{adapter.adapter_id}"
                adapter.serialize_delivery(
                    out_dir=od,
                    source_clean_path=src,
                    master_glossary=mg,
                    novel_profile=profile,
                    style_text="Translate faithfully.",
                    batch_id="C1_1",
                )
                errs = adapter.verify_delivery(delivery_dir=od, master_glossary=mg, novel_profile=profile)
                self.assertEqual(errs, [], f"{adapter.adapter_id} failed: {errs}")

            # Declarative custom JSON adapter succeeds
            custom_cfg = {
                "schema_version": 1,
                "adapter_name": "my_tsv",
                "format": "tsv",
                "filename": "custom_terms.tsv",
                "include_header": True,
                "columns": [{"header": "SRC", "field": "source"}, {"header": "DST", "field": "target"}],
                "include_style_md": True,
                "include_cast_gender_md": True,
            }
            cod = tdir / "out_custom"
            CustomDeclarativeAdapter().serialize_delivery(
                out_dir=cod,
                source_clean_path=src,
                master_glossary=mg,
                novel_profile=profile,
                style_text="Stay crisp.",
                batch_id="C1_1",
                adapter_config=custom_cfg,
            )
            self.assertEqual(CustomDeclarativeAdapter().verify_delivery(delivery_dir=cod, master_glossary=mg, novel_profile=profile), [])

            # Unsafe RCE / executable custom config MUST be rejected!
            bad_rce = dict(custom_cfg)
            bad_rce["python"] = "import os; os.system('echo pwn')"
            self.assertTrue(any("SECURITY" in e for e in validate_custom_adapter_config(bad_rce)))
            bad_py_file = dict(custom_cfg)
            bad_py_file["filename"] = "evil.py"
            self.assertTrue(validate_custom_adapter_config(bad_py_file))

    def test_wp0_dirty_multilang_fixtures_probe_convert_clean_verifier_and_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp).resolve())
            # 1. GB18030 2-in-1 probe & clean-source preserves 2-in-1 & strips noise
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "zh_fix", "--source-lang", "zh", "--target-lang", "vi"]), 0)
            out_clean = ws / "novels" / "zh_fix" / "SOURCE" / "CORRECTED" / "clean.txt"
            rc_dry, res_dry, _ = batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "zh_fix", "--source", str(FIXTURES_DIR / "zh_gb18030_2in1.txt"), "--dry-run"])
            self.assertEqual(rc_dry, 0, res_dry)
            self.assertEqual(batch.main(["--workspace", str(ws), "clean-source", "--novel", "zh_fix", "--source", str(FIXTURES_DIR / "zh_gb18030_2in1.txt"), "--out", str(out_clean), "--apply", "--plan-sha", res_dry["plan_sha256"]]), 0)
            clean_txt = out_clean.read_text(encoding="utf-8")
            self.assertIn("第1章 开端（二合一）", clean_txt)
            self.assertNotIn("（本章完）", clean_txt)
            self.assertNotIn("求月票", clean_txt)

            # 2. JA CP932 Ruby convert-source (strip vs keep_paren vs preserve_dual_warning)
            ja_out = ws / "user_config" / "ja_conv.txt"
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(FIXTURES_DIR / "ja_cp932_ruby.txt"), "--out", str(ja_out), "--source-lang", "ja", "--ruby-policy", "keep_paren"]), 0)
            ja_txt = ja_out.read_text(encoding="utf-8")
            self.assertIn("怪物(ともだち)", ja_txt)
            self.assertIn("聖剣(エクスカリバー)", ja_txt)

            # 3. KO CP949 probe-source
            ko_out = ws / "user_config" / "ko_conv.txt"
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(FIXTURES_DIR / "ko_cp949_system.txt"), "--out", str(ko_out), "--source-lang", "ko"]), 0)
            self.assertIn("[시스템 알림:", ko_out.read_text(encoding="utf-8"))

            # 4. Dirty LitRPG EPUB import (--preview-scope skips Patreon, preserves <hr/> -> *** & <table>)
            epub_out = ws / "user_config" / "en_epub.txt"
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(FIXTURES_DIR / "en_litrpg_dirty.epub"), "--out", str(epub_out), "--preview-scope"]), 0)
            epub_txt = epub_out.read_text(encoding="utf-8")
            self.assertNotIn("Patreon", epub_txt)
            self.assertIn("Chapter 1: The Bronze Gate", epub_txt)
            self.assertIn("***", epub_txt)
            self.assertIn("| STR | 18 |", epub_txt)

            # 5. PUA obfuscated stops with EXIT_GATE_BLOCKED (exit 3)
            pua_out = ws / "user_config" / "pua_out.txt"
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(FIXTURES_DIR / "zh_pua_obfuscated.txt"), "--out", str(pua_out), "--source-lang", "zh"]), c.EXIT_GATE_BLOCKED)

            # 6. Mixed EOL + BOM probe detects MIXED + has_bom=True
            probe_res = batch.cmd_probe_source(
                type("A", (), {"source": str(FIXTURES_DIR / "mixed_eol_bom.txt"), "novel": None, "source_lang": "en", "source_encoding": None, "known_sha": None})(),
                ws,
            )
            self.assertTrue(probe_res["has_bom"])
            self.assertEqual(probe_res["source_eol"], "MIXED")

            # 7. Bilingual pairs: 2-Stage Verifier (zh->ja Kanji+Kana PASS, en->vi glossary+[...] exemption PASS, untranslated FAIL, ko->en PASS) + Radar (punct/cap/magnitude/deprecated_targets/short_para)
            pairs = vs.strict_json_loads((FIXTURES_DIR / "bilingual_pairs.json").read_text(encoding="utf-8"))["pairs"]

            # zh -> ja (Kanji valid when Kana present!)
            zh_ja = pairs["zh_ja"]
            ok_ja, _ = integrity.verify_target_language_2stage(
                zh_ja["good_target"],
                source_lang="zh",
                target_lang="ja",
                source_markers={"script": "cjk_han", "stopwords": ["的", "了"]},
                target_markers=zh_ja["target_profile_override"]["detection_markers"],
                master_terms=[],
            )
            self.assertTrue(ok_ja)
            ok_ja_bad, _ = integrity.verify_target_language_2stage(
                zh_ja["untranslated_target"],
                source_lang="zh",
                target_lang="ja",
                source_markers={"script": "cjk_han", "stopwords": ["的", "了"]},
                target_markers=zh_ja["target_profile_override"]["detection_markers"],
                master_terms=[],
            )
            self.assertFalse(ok_ja_bad)

            # en -> vi (same-script: exempts MASTER_GLOSSARY + [...], rejects untranslated English)
            en_vi = pairs["en_vi"]
            vi_prof = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "vi" / "profile.json").read_text(encoding="utf-8"))
            en_prof = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "en" / "profile.json").read_text(encoding="utf-8"))
            ok_envi, _ = integrity.verify_target_language_2stage(
                en_vi["good_target"],
                source_lang="en",
                target_lang="vi",
                source_markers=en_prof["detection_markers"],
                target_markers=vi_prof["detection_markers"],
                master_terms=en_vi["glossary_terms"],
            )
            self.assertTrue(ok_envi)
            ok_envi_bad, _ = integrity.verify_target_language_2stage(
                en_vi["untranslated_target"],
                source_lang="en",
                target_lang="vi",
                source_markers=en_prof["detection_markers"],
                target_markers=vi_prof["detection_markers"],
                master_terms=en_vi["glossary_terms"],
            )
            self.assertFalse(ok_envi_bad)

            # ko -> en
            ko_en = pairs["ko_en"]
            ok_koen, _ = integrity.verify_target_language_2stage(
                ko_en["good_target"],
                source_lang="ko",
                target_lang="en",
                source_markers={"script": "hangul", "stopwords": []},
                target_markers=en_prof["detection_markers"],
                master_terms=[],
            )
            self.assertTrue(ok_koen)
            ok_koen_bad, _ = integrity.verify_target_language_2stage(
                ko_en["untranslated_target"],
                source_lang="ko",
                target_lang="en",
                source_markers={"script": "hangul", "stopwords": []},
                target_markers=en_prof["detection_markers"],
                master_terms=[],
            )
            self.assertFalse(ok_koen_bad)

            # Radar checks: magnitude 亿->tỷ, punctuation+cap+empty_parens+em_dash, deprecated_targets vs SOURCE-EXPLICIT EXCEPTION, short_para exemption
            zh_vi_prof = c.load_json_validated(ws / "novels" / "zh_fix" / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            zh_vi = pairs["zh_vi"]
            f_mag = radar.scan_chapter_pair(
                chapter_id=1, source_text=zh_vi["source"], reader_text=zh_vi["bad_magnitude_target"],
                raw0_text=None, profile=zh_vi_prof, master_terms=[], watchlist=[],
            )
            self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" for f in f_mag))

            f_punct = radar.scan_chapter_pair(
                chapter_id=1, source_text=zh_vi["source"], reader_text=zh_vi["bad_punct_and_cap_target"],
                raw0_text=None, profile=zh_vi_prof, master_terms=[], watchlist=[],
            )
            checks = {f["check"] for f in f_punct}
            self.assertTrue({"fullwidth_bracket_spacing", "fullwidth_ellipsis", "empty_parens_artifact", "em_dash_overuse", "latin_capitalization_check"}.issubset(checks))

            dep_terms = [_term("D1", "长剑", "trường kiếm", deprecated=[{"source_exact": "长剑", "stale_target": "bảo kiếm cũ", "replacement": "trường kiếm", "rationale": "outdated"}])]
            f_dep_hit = radar.scan_chapter_pair(
                chapter_id=1, source_text=zh_vi["source"], reader_text=zh_vi["deprecated_pair_hit_target"],
                raw0_text=None, profile=zh_vi_prof, master_terms=dep_terms, watchlist=[],
            )
            self.assertTrue(any(f["check"] == "deprecated_target_resurfaced" for f in f_dep_hit))
            f_dep_exc = radar.scan_chapter_pair(
                chapter_id=1, source_text=zh_vi["deprecated_explicit_exception_source"], reader_text=zh_vi["deprecated_explicit_exception_target"],
                raw0_text=None, profile=zh_vi_prof, master_terms=dep_terms, watchlist=[],
            )
            self.assertTrue(any(f["check"] == "SOURCE_EXPLICIT_EXCEPTION" for f in f_dep_exc))
            self.assertFalse(any(f["check"] == "deprecated_target_resurfaced" for f in f_dep_exc))

            # Short paragraph (< min_ratio_chars) MUST NOT trigger length_ratio_too_long!
            sp = pairs["short_para_exemption"]
            f_short = radar.scan_chapter_pair(
                chapter_id=1, source_text=sp["source"], reader_text=sp["good_target"],
                raw0_text=None, profile=zh_vi_prof, master_terms=[], watchlist=[],
            )
            self.assertFalse(any(f["check"].startswith("length_ratio") for f in f_short))

    def test_wp3_shared_semantic_validator_ainiee_galtransl_and_cast_priority(self) -> None:
        """WP3 (R05-02, NEW-01, NEW-02, R02-11): shared lock validator across all 6 adapters + Lane B."""
        from core.workflow.adapters._base import always_inject_cast_gender_block

        # R02-11: prioritize characters appearing in source_text instead of blind [:80] canonical_id slice
        big_cast = [
            _term(f"C{i:03d}", f"角色{i:03d}", f"Char {i}", "male" if i % 2 == 0 else "female")
            for i in range(1, 101)
        ]
        batch_src = "第1章\n角色095和角色098走进大殿。\n"
        cast_md = always_inject_cast_gender_block(big_cast, limit=80, source_text=batch_src)
        self.assertIn("Char 95 (角色095): female", cast_md)
        self.assertIn("Char 98 (角色098): male", cast_md)
        self.assertNotIn("Char 1 (角色001)", cast_md)
        self.assertEqual(len([ln for ln in cast_md.splitlines() if ln.startswith("- ")]), 2)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp).resolve()
            src = tdir / "src.txt"
            src_text = "第1章\n老魔与林风来到AI塔，提起短称。\n"
            src.write_text(src_text, encoding="utf-8")
            profile = vs.strict_json_loads((REPO_ROOT / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))

            t_locked = _term("T1", "魔尊", "Demon Lord", "male", deprecated=[{"stale_target": "Old\r\nBad\tTerm", "replacement": "New\nGood\tTerm"}])
            t_locked["source_variants"] = ["老魔"]
            t_locked["target_lock"] = "ceo_lock"
            t_locked["negative_guards"] = ["普通魔物"]

            t_keep = _term("T2", "AI", "AI", "not_applicable")
            t_keep["negative_guards"] = []

            t_bc = _term("T3", "短称", "Short", "not_applicable")
            t_bc["decision_status"] = "branch_c_watchlist"
            t_bc["negative_guards"] = []

            mg = {"schema_version": 1, "novel_id": "demo", "updated_at": c.utc_now_iso(), "terms": [t_locked, t_keep, t_bc]}
            w2d_ok = {"w4_watchlist": [{"term_source": "短称"}]}
            w2d_miss = {"w4_watchlist": []}
            src_sha = c.sha256_bytes(src.read_bytes())

            # 1. NEW-01 (AiNiee): only source==target in exclusion_list.json; negative_guards in info & brief
            ai_dir = tdir / "ainiee"
            AiNieeAdapter().serialize_delivery(out_dir=ai_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1")
            ex = json.loads((ai_dir / "exclusion_list.json").read_text(encoding="utf-8"))
            self.assertEqual([r["markers"] for r in ex], ["AI"])
            brief = (ai_dir / "TRANSLATOR_BRIEF.md").read_text(encoding="utf-8")
            self.assertIn("普通魔物", brief)
            pd_rows = json.loads((ai_dir / "prompt_dictionary.json").read_text(encoding="utf-8"))
            self.assertTrue(any("普通魔物" in r["info"] for r in pd_rows))
            self.assertEqual(AiNieeAdapter().verify_delivery(delivery_dir=ai_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            # Tamper exclusion_list with negative_guard -> rejected
            (ai_dir / "exclusion_list.json").write_text(json.dumps([{"markers": "普通魔物", "info": "bad"}]), encoding="utf-8")
            self.assertTrue(any("negative_guard" in e for e in AiNieeAdapter().verify_delivery(delivery_dir=ai_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))
            (ai_dir / "exclusion_list.json").write_text(json.dumps(ex), encoding="utf-8")
            # Tamper ceo_lock target -> rejected
            bad_pd = [dict(r, dst="Wrong") if r["src"] == "老魔" else r for r in pd_rows]
            (ai_dir / "prompt_dictionary.json").write_text(json.dumps(bad_pd, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(any("current" in e for e in AiNieeAdapter().verify_delivery(delivery_dir=ai_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))

            # 2. NEW-02 (GalTransl): CR/LF/TAB sanitized in GPT字典.txt & postDict.txt + global replace warning
            gt_dir = tdir / "galtransl"
            GalTranslAdapter().serialize_delivery(out_dir=gt_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1")
            post_raw = (gt_dir / "postDict.txt").read_bytes().decode("utf-8")
            self.assertNotIn("\r", post_raw)
            self.assertEqual(len([ln for ln in post_raw.split("\n") if ln.strip()]), 1)
            self.assertIn("Old Bad Term\tNew Good Term", post_raw)
            self.assertIn("global unconditional substring replacement", (gt_dir / "TRANSLATOR_BRIEF.md").read_text(encoding="utf-8").lower())
            self.assertEqual(GalTranslAdapter().verify_delivery(delivery_dir=gt_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            # Tamper branch_c into GPT字典.txt -> rejected; raw CR also rejected
            base_gpt = (gt_dir / "GPT字典.txt").read_bytes().decode("utf-8")
            (gt_dir / "GPT字典.txt").write_text(base_gpt.replace("\n", "\r\n"), encoding="utf-8", newline="")
            self.assertTrue(any("CR" in e for e in GalTranslAdapter().verify_delivery(delivery_dir=gt_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))
            (gt_dir / "GPT字典.txt").write_text(base_gpt + "短称\tShort\tterm\n", encoding="utf-8", newline="\n")
            self.assertTrue(any("Branch C" in e for e in GalTranslAdapter().verify_delivery(delivery_dir=gt_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))

            # 3. LinguaGacha, GenericCsvMd, Custom (without variants col -> auto-expands aliases!), AgentDirect: verify lock/SHA/watchlist/collision
            lg_dir = tdir / "lg"
            LinguaGachaAdapter().serialize_delivery(out_dir=lg_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1")
            self.assertEqual(LinguaGachaAdapter().verify_delivery(delivery_dir=lg_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            self.assertTrue(any("w4_watchlist" in e for e in LinguaGachaAdapter().verify_delivery(delivery_dir=lg_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_miss)))
            self.assertTrue(any("SHA" in e for e in LinguaGachaAdapter().verify_delivery(delivery_dir=lg_dir, master_glossary=mg, novel_profile=profile, expected_source_sha="0" * 64)))

            csv_dir = tdir / "csv"
            GenericCsvMdAdapter().serialize_delivery(out_dir=csv_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1")
            self.assertEqual(GenericCsvMdAdapter().verify_delivery(delivery_dir=csv_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok), [])
            (csv_dir / "glossary.csv").write_text((csv_dir / "glossary.csv").read_text(encoding="utf-8") + "AI,Other,term,unknown,\n", encoding="utf-8")
            self.assertTrue(any("conflicting targets" in e for e in GenericCsvMdAdapter().verify_delivery(delivery_dir=csv_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))

            cust_cfg = {"format": "tsv", "filename": "terms.tsv", "columns": [{"header": "S", "field": "source"}, {"header": "T", "field": "target"}]}
            cu_dir = tdir / "cust"
            CustomDeclarativeAdapter().serialize_delivery(out_dir=cu_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1", adapter_config=cust_cfg)
            self.assertEqual(CustomDeclarativeAdapter().verify_delivery(delivery_dir=cu_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            # Dropping alias row triggers missing ceo_lock alias
            tsv_lines = [ln for ln in (cu_dir / "terms.tsv").read_text(encoding="utf-8").splitlines() if not ln.startswith("老魔\t")]
            (cu_dir / "terms.tsv").write_text("\n".join(tsv_lines) + "\n", encoding="utf-8")
            self.assertTrue(any("老魔" in e for e in CustomDeclarativeAdapter().verify_delivery(delivery_dir=cu_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))

            ad_dir = tdir / "deliveries" / "direct"
            (tdir/"SOURCE_CLEAN.txt").write_bytes(src.read_bytes())
            AgentDirectAdapter().serialize_delivery(out_dir=ad_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1")
            self.assertEqual(AgentDirectAdapter().verify_delivery(delivery_dir=ad_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            self.assertTrue(any("w4_watchlist" in e for e in AgentDirectAdapter().verify_delivery(delivery_dir=ad_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_miss)))


    def test_master_v2_direct_and_real_tbl_handoff(self):
        import hashlib
        with tempfile.TemporaryDirectory() as temp:
            ws = _ws(Path(temp).resolve())
            prefix = ["--workspace", str(ws)]
            novel = ["--novel", "LaneV2"]
            flags = [*novel, "--batch", "C1_2"]
            batch._dispatch([*prefix, "init-novel", *novel, "--source-lang", "zh", "--target-lang", "en",
                             "--w3-lane", "agent_direct"])
            nd = ws/"novels"/"LaneV2"
            bd = nd/"batches"/"C1_2"
            batch._dispatch([*prefix, "start", *novel, "--range", "1-2", "--w3-lane", "agent_direct"])
            src = nd/"SOURCE"/"ORIGINAL"/"book.txt"
            src.write_bytes("第1章 约定\n星守看着月亮。\n第2章 雪\n星守挥手。\n".encode())
            batch._dispatch([*prefix, "check-source", *flags, "--source", str(src), "--build-map"])
            master = nd/"MASTER_GLOSSARY.json"
            doc = json.loads(master.read_bytes())
            self.assertEqual(doc["schema_version"], 2)
            row = dict(category="entity.character", decision_status="approved")
            doc["terms"] = [
                dict(row, canonical_id="T1", source="星守", target="Warden", voice="Short replies"),
                dict(row, canonical_id="T2", source="雪", target="Snow", decision_status="branch_c_watchlist"),
                dict(row, canonical_id="T3", source="月", target="Moon", scope="chapter",
                     uses=[dict(from_chapter=2, through_chapter=2, target="OFF_SCENE")])]
            state = bd/"BATCH_STATE.json"
            before = state.read_bytes()
            verify = [*prefix, "verify-w2-delivery", *flags]
            master.write_bytes(json.dumps(doc).encode())
            with self.assertRaises(c.UNTWError) as bad:
                integrity._dispatch(verify)
            self.assertIn("T2", str(bad.exception))
            self.assertEqual(before, state.read_bytes())
            doc["terms"][1]["usage_note"] = "The courier only"
            master.write_bytes(json.dumps(doc).encode())
            stale = bd/"staging"/"w2_decisions.json"
            stale.write_bytes(b"{malformed legacy decision")
            with self.assertRaises(c.UNTWError) as rejected:
                integrity._dispatch([*verify, "--w2-decisions", str(stale)])
            self.assertEqual(rejected.exception.code, "W2_MASTER_ONLY")
            self.assertEqual(before, state.read_bytes())
            integrity._dispatch(verify)
            actual = json.loads(state.read_bytes())
            self.assertEqual(actual["stage"], "W3")
            for key in ("delivery_id", "delivery_files", "w4_watchlist"):
                self.assertNotIn(key, actual)
            self.assertFalse(list((bd/"deliveries").glob("**/W3_DIRECT_BRIEF.md")))
            for key, path in (("master_sha256", master), ("cast_sha256", nd/"CAST_RELATIONS.json"),
                              ("source_clean_sha", bd/"SOURCE_CLEAN.txt")):
                self.assertEqual(actual["w2_verified"][key], hashlib.sha256(path.read_bytes()).hexdigest())
            batch._dispatch([*prefix, "switch-w3-lane", *flags, "--lane", "external_adapter", "--adapter", "tbl"])
            folder = bd/"deliveries"/"table"
            integrity._dispatch([*prefix, "project-w2-delivery", *flags, "--out-dir", str(folder)])
            integrity._dispatch([*verify, "--out-dir", str(folder)])
            self.assertEqual(json.loads((folder/"BATCH_GLOSSARY.json").read_bytes())["terms"],
                             [dict(category="character", source="星守", target="Warden")])
            style = (folder/"STYLE.yaml").read_text(encoding="utf8")
            self.assertNotIn("OFF_SCENE", style)
            self.assertIn("The courier only", style)
            self.assertIn("Short replies", style)
            self.assertNotIn("w4_watchlist", json.loads(state.read_bytes()))


if __name__ == "__main__":
    unittest.main()

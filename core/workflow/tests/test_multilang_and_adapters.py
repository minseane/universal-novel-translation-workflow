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
from core.workflow.helpers import batch, export, integrity, radar
from core.workflow.tests import validate_schemas as vs

FIXTURES_DIR = REPO_ROOT / "core" / "workflow" / "tests" / "fixtures" / "multilang"


def _deliver_w2_direct(ws: Path, novel: str, batch_id: str, did: str) -> None:
    nd = ws / "novels" / novel
    bd = nd / "batches" / batch_id
    prof = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    ddir = bd / "deliveries" / did
    AgentDirectAdapter().serialize_delivery(out_dir=ddir, source_clean_path=bd / "SOURCE_CLEAN.txt", master_glossary=mg, novel_profile=prof, style_text="Keep tone natural.", batch_id=batch_id)
    w2d = bd / "staging" / f"_w2d_{did}.json"
    w2d.write_text(json.dumps({"schema_version": 1, "w4_watchlist": [], "canon_style_rules": []}), encoding="utf-8")
    rcp = bd / "deliveries" / f"_rcp_{did}.json"
    rcp.write_text(json.dumps({"delivery_id": did, "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json")}), encoding="utf-8")
    rc = integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", novel, "--batch", batch_id, "--out-dir", str(ddir), "--delivery-receipt", str(rcp), "--w2-decisions", str(w2d)])
    assert rc == 0, f"verify-w2-delivery failed for {novel}/{batch_id}: rc={rc}"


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
    def test_all_six_adapters_plus_declarative_custom_and_rce_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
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

    def test_lane_b_attempt_reclaim_late_worker_newterms_conflict_and_bidirectional_lane_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp))
            self.assertEqual(
                batch.main(["--workspace", str(ws), "init-novel", "--novel", "dual_demo", "--source-lang", "zh", "--target-lang", "en", "--w3-lane", "agent_direct"]),
                0,
            )
            nd = ws / "novels" / "dual_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "dual_demo", "--range", "1-2", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_2"
            src = nd / "SOURCE" / "ORIGINAL" / "ch1_2.txt"
            src.write_text("第1章 启程\n林风推开城门。\n\n第2章 交锋\n远方传来钟声。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "dual_demo", "--batch", "C1_2", "--source", str(src)]), 0)
            _deliver_w2_direct(ws, "dual_demo", "C1_2", "w3_direct_C1_2")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "dual_demo", "--batch", "C1_2", "--chunk-size", "1", "--mode", "wave"]), 0)

            # Claim chunk_001 (attempt 1), then reclaim (attempt 2) -> late attempt 1 MUST be rejected!
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_001"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_001", "--reclaim"]), 0)

            w3_dir = bd / "staging" / "w3_chunks"
            (w3_dir / "chunk_001_1.txt").write_text("Chapter 1: Departure\nLin Feng pushed open the city gate.\n", encoding="utf-8")
            rc_late = integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_001", "--attempt-id", "1"])
            self.assertEqual(rc_late, c.EXIT_CONFLICT)

            # Slice bundle + valid attempt 2 succeeds
            self.assertEqual(batch.main(["--workspace", str(ws), "slice-window", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_001", "--mode", "w3-direct", "--out-dir", str(w3_dir)]), 0)
            self.assertTrue((w3_dir / "bundle_chunk_001_a2.md").is_file())
            (w3_dir / "chunk_001_2.txt").write_text("Chapter 1: Departure\nLin Feng pushed open the heavy stone gate.\n", encoding="utf-8")
            (w3_dir / "newterms_chunk_001_2.tsv").write_text("玄石\tMystic Stone\titem.mineral\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_001", "--attempt-id", "2"]), 0)

            # Merge fails before chunk_002 is validated (missing chunk gate)
            self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", "dual_demo", "--batch", "C1_2"]), c.EXIT_GATE_BLOCKED)

            # Claim chunk_002 with conflicting newterms -> merge fails with EXIT_CONFLICT!
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_002"]), 0)
            (w3_dir / "chunk_002_1.txt").write_text("Chapter 2: Clash\nThe distant bell rang across the valley.\n", encoding="utf-8")
            (w3_dir / "newterms_chunk_002_1.tsv").write_text("玄石\tDark Crystal\titem.mineral\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_002", "--attempt-id", "1"]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", "dual_demo", "--batch", "C1_2"]), c.EXIT_CONFLICT)

            # Editing newterms TSV after validation without re-validating MUST fail closed (NEWTERMS_SHA_DRIFT)!
            (w3_dir / "newterms_chunk_002_1.tsv").write_text("玄石\tMystic Stone\titem.mineral\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", "dual_demo", "--batch", "C1_2"]), c.EXIT_CONFLICT)

            # Re-validate chunk_002 -> merge succeeds -> intake-raw0 succeeds
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "dual_demo", "--batch", "C1_2", "--chunk", "chunk_002", "--attempt-id", "1"]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", "dual_demo", "--batch", "C1_2"]), 0)
            # Re-running w3-plan after active claims MUST be rejected (prevents attempt_id recycle)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "dual_demo", "--batch", "C1_2", "--chunk-size", "1"]), c.EXIT_CONFLICT)
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "dual_demo", "--batch", "C1_2", "--raw0", str(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt"), "--delivery-id", "w3_direct_C1_2"]),
                0,
            )

            # Bidirectional lane switch: open Batch 2 on SAME novel using external_adapter (ainiee)!
            self.assertEqual(
                batch.main(["--workspace", str(ws), "start", "--novel", "dual_demo", "--range", "3-4", "--session", "s2", "--w3-lane", "external_adapter", "--w3-adapter", "ainiee"]),
                0,
            )
            bs2 = c.load_json_validated(nd / "batches" / "C3_4" / "BATCH_STATE.json", "BATCH_STATE")
            self.assertEqual(bs2["w3_lane"], "external_adapter")
            self.assertEqual(bs2["w3_adapter"], "ainiee")

    def test_wp0_dirty_multilang_fixtures_probe_convert_clean_verifier_and_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp))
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

    def test_interrupted_dispatch_resume_first_reconciliation_and_guards(self) -> None:
        """Verify RESUME FIRST — RE-DISPATCH LAST guards, session-handle attachment, and 3-layer resume reconciliation."""
        # 1. TASK_RESULT schema accepts both legacy payload and Resume-First session_handle + covered_scope
        base_tr = {
            "schema_version": 1,
            "work_order_id": "WO_W4_C1_2_01",
            "role": "independent-qa-reviewer",
            "status": "DONE",
            "staging_outputs": [],
            "summary_lines": 5,
            "blocking_count": 0,
            "non_blocking_count": 0,
            "escalate_reason": None,
        }
        self.assertEqual(vs.validate_document("TASK_RESULT", base_tr), [])
        self.assertEqual(
            vs.validate_document(
                "TASK_RESULT",
                {**base_tr, "session_handle": "sess_readonly_qa_01", "covered_scope": ["ch1", "ch2"]},
            ),
            [],
        )

        # 2. Lane B interrupted dispatch: attach session-ref, block blind --reclaim on resumable session OR existing output,
        # surface exact reconciliation breakdown in batch.py resume, and allow explicit --force-reclaim only when needed.
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "rec_demo", "--source-lang", "zh", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            nd = ws / "novels" / "rec_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "rec_demo", "--range", "1-3", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_3"
            src = nd / "SOURCE" / "ORIGINAL" / "ch1_3.txt"
            src.write_text("第1章 甲\n正文一。\n\n第2章 乙\n正文二。\n\n第3章 丙\n正文三。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "rec_demo", "--batch", "C1_3", "--source", str(src)]), 0)
            _deliver_w2_direct(ws, "rec_demo", "C1_3", "d_rec")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "rec_demo", "--batch", "C1_3", "--chunk-size", "1", "--mode", "wave"]), 0)

            # Claim chunk_001 -> attach native session handle without bumping attempt_id!
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_001"]), 0)
            rc_att, res_att, _ = batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_001", "--session-ref", "subagent_conv_001"])
            self.assertEqual(rc_att, 0)
            self.assertEqual(res_att["action"], "attached_session_ref")
            self.assertEqual(res_att["chunk"]["attempt_id"], 1)
            self.assertEqual(res_att["chunk"]["worker_session_ref"], "subagent_conv_001")

            # Blind --reclaim on chunk_001 MUST fail closed (CHUNK_HAS_RESUMABLE_SESSION)
            with self.assertRaises(c.UNTWError) as cm_sess:
                batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_001", "--reclaim"])
            self.assertEqual(cm_sess.exception.code, "CHUNK_HAS_RESUMABLE_SESSION")
            self.assertEqual(cm_sess.exception.details["worker_session_ref"], "subagent_conv_001")

            # Claim chunk_002, worker finishes writing chunk_002_1.txt before 429/compaction -> blind --reclaim MUST fail closed (CHUNK_OUTPUT_EXISTS_VALIDATE_FIRST)!
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_002"]), 0)
            w3_dir = bd / "staging" / "w3_chunks"
            (w3_dir / "chunk_002_1.txt").write_text("Chapter 2: Beta\nCompleted translation written before quota pause.\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as cm_out:
                batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_002", "--reclaim"])
            self.assertEqual(cm_out.exception.code, "CHUNK_OUTPUT_EXISTS_VALIDATE_FIRST")

            # Seed Reader_CURRENT.txt + separate QA_LEDGER review_mode streams (PASS vs OPEN vs CLOSED vs stale SHA) -> batch.py resume reports ONLY verified live-SHA PASS streams and still-open findings!
            (bd / "Reader_CURRENT.txt").write_text("Chapter 1: Alpha\nLine one.\n", encoding="utf-8")
            live_rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            (bd / "QA_LEDGER.jsonl").write_text(
                json.dumps({"chapter_id": 1, "review_mode": "RADAR", "state": "radar_done", "action_status": "FIX", "verdict": "PASS", "input_sha256": live_rsha}) + "\n"
                + json.dumps({"chapter_id": 1, "review_mode": "BLIND_READER", "state": "verified", "action_status": "FIX", "verdict": "PASS", "input_sha256": live_rsha}) + "\n"
                + json.dumps({"chapter_id": 1, "review_mode": "INDEPENDENT", "state": "verified", "action_status": "OPEN", "verdict": "FAIL", "finding_id": "F_CLOSED_1", "input_sha256": live_rsha}) + "\n"
                + json.dumps({"chapter_id": 1, "review_mode": "INDEPENDENT", "state": "verified", "action_status": "FIXED", "verdict": "PASS", "finding_id": "F_CLOSED_1", "input_sha256": live_rsha}) + "\n"
                + json.dumps({"chapter_id": 3, "review_mode": "INDEPENDENT", "state": "verified", "action_status": "FIX", "verdict": "PASS", "input_sha256": "0" * 64}) + "\n"
                + json.dumps({"chapter_id": 2, "review_mode": "INDEPENDENT", "state": "verified", "action_status": "OPEN", "verdict": "FAIL", "finding_id": "F_OPEN_2", "input_sha256": live_rsha}) + "\n",
                encoding="utf-8",
            )
            rc_res, res_res, _ = batch._dispatch(["--workspace", str(ws), "resume", "--novel", "rec_demo", "--batch", "C1_3", "--session", "s2", "--from-session", "s1"])
            self.assertEqual(rc_res, 0)
            rec = res_res["reconciliation"]
            self.assertEqual(rec["policy"], "RESUME_FIRST_REDISPATCH_LAST")
            self.assertEqual(rec["order"], ["1_native_runtime_sessions", "2_readonly_transcripts", "3_disk_state_and_receipts"])
            self.assertEqual(len(rec["w3_chunks"]["claimed_resumable"]), 1)
            self.assertEqual(rec["w3_chunks"]["claimed_resumable"][0]["worker_session_ref"], "subagent_conv_001")
            self.assertEqual(len(rec["w3_chunks"]["claimed_with_output_validate_first"]), 1)
            self.assertEqual(rec["w3_chunks"]["claimed_with_output_validate_first"][0]["chunk_id"], "chunk_002")
            self.assertEqual(rec["w3_chunks"]["pending"], ["chunk_003"])
            self.assertEqual(rec["qa_ledger_streams_by_mode"], {"BLIND_READER": [1], "INDEPENDENT": [1], "RADAR": [1]})
            self.assertEqual(rec["open_findings_by_chapter"], {"2": ["F_OPEN_2"]})

            # Validate existing chunk_002 output directly (0 re-translation!) and verify --force-reclaim + stale-attempt guards
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_002", "--attempt-id", "1"]), 0)
            rc_frc, res_frc, _ = batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_001", "--reclaim", "--force-reclaim"])
            self.assertEqual(rc_frc, 0)
            self.assertEqual(res_frc["chunk"]["attempt_id"], 2)
            # Late attempt-1 session-ref callback without --attempt-id MUST fail closed on attempt >= 2!
            with self.assertRaises(c.UNTWError) as cm_req:
                batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_001", "--session-ref", "late_att1_sess"])
            self.assertEqual(cm_req.exception.code, "ATTEMPT_ID_REQUIRED_TO_REPLACE_SESSION")
            # Late --reclaim --attempt-id 1 MUST fail closed (STALE_ATTEMPT_REJECTED) without bumping attempt 2 -> 3!
            with self.assertRaises(c.UNTWError) as cm_stale_rc:
                batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "rec_demo", "--batch", "C1_3", "--chunk", "chunk_001", "--reclaim", "--attempt-id", "1"])
            self.assertEqual(cm_stale_rc.exception.code, "STALE_ATTEMPT_REJECTED")

            # Radar multi-number same-paragraph accuracy: 1亿和2亿 -> 1 billion and 200 million MUST flag blocking, while 10亿和2亿 -> 1 billion and 200 million MUST pass!
            prof_zh_en = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            f_bad_multi = radar.scan_chapter_pair(
                chapter_id=1, source_text="第1章 财\n他花了1亿和2亿。", reader_text="Chapter 1: Wealth\nHe spent 1 billion and 200 million.",
                raw0_text=None, profile=prof_zh_en, master_terms=[], watchlist=[],
            )
            self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" and f["severity"] == "blocking" for f in f_bad_multi), f_bad_multi)
            f_good_multi = radar.scan_chapter_pair(
                chapter_id=1, source_text="第1章 财\n他花了10亿和2亿。", reader_text="Chapter 1: Wealth\nHe spent 1 billion and 200 million.",
                raw0_text=None, profile=prof_zh_en, master_terms=[], watchlist=[],
            )
            self.assertFalse(any(f["check"] == "cjk_magnitude_mismatch" for f in f_good_multi), f_good_multi)

            # Custom TSV unquoted quote character (inch symbol ") MUST pass while truncated quoted field MUST fail!
            from core.workflow.adapters.custom import CustomDeclarativeAdapter

            cust_ad = CustomDeclarativeAdapter()
            manifest_obj = {"filename": "gloss.tsv", "format": "tsv", "include_header": False, "headers": ["source", "target"]}
            ddir_ok = bd / "deliveries" / "cust_inch_ok"
            ddir_ok.mkdir(parents=True, exist_ok=True)
            (ddir_ok / "SOURCE_CLEAN.txt").write_text("第1章\n寸\n", encoding="utf-8")
            (ddir_ok / "custom_adapter_manifest.json").write_text(json.dumps(manifest_obj), encoding="utf-8")
            (ddir_ok / "gloss.tsv").write_text('寸\tinch (")\n', encoding="utf-8")
            self.assertEqual(cust_ad.verify_delivery(delivery_dir=ddir_ok, master_glossary={"terms": []}, novel_profile=prof_zh_en), [])
            ddir_bad = bd / "deliveries" / "cust_inch_bad"
            ddir_bad.mkdir(parents=True, exist_ok=True)
            (ddir_bad / "SOURCE_CLEAN.txt").write_text("第1章\n寸\n", encoding="utf-8")
            (ddir_bad / "custom_adapter_manifest.json").write_text(json.dumps(manifest_obj), encoding="utf-8")
            (ddir_bad / "gloss.tsv").write_text('寸\t"unclosed quote\n', encoding="utf-8")
            bad_errs = cust_ad.verify_delivery(delivery_dir=ddir_bad, master_glossary={"terms": []}, novel_profile=prof_zh_en)
            self.assertTrue(any("unclosed quoted field" in e for e in bad_errs), bad_errs)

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
            tdir = Path(tmp)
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
            self.assertEqual([r["src"] for r in ex], ["AI"])
            brief = (ai_dir / "TRANSLATOR_BRIEF.md").read_text(encoding="utf-8")
            self.assertIn("普通魔物", brief)
            pd_rows = json.loads((ai_dir / "prompt_dictionary.json").read_text(encoding="utf-8"))
            self.assertTrue(any("普通魔物" in r["info"] for r in pd_rows))
            self.assertEqual(AiNieeAdapter().verify_delivery(delivery_dir=ai_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            # Tamper exclusion_list with negative_guard -> rejected
            (ai_dir / "exclusion_list.json").write_text(json.dumps([{"src": "普通魔物", "info": "bad"}]), encoding="utf-8")
            self.assertTrue(any("negative_guard" in e for e in AiNieeAdapter().verify_delivery(delivery_dir=ai_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))
            (ai_dir / "exclusion_list.json").write_text(json.dumps(ex), encoding="utf-8")
            # Tamper ceo_lock target -> rejected
            bad_pd = [dict(r, dst="Wrong") if r["src"] == "老魔" else r for r in pd_rows]
            (ai_dir / "prompt_dictionary.json").write_text(json.dumps(bad_pd, ensure_ascii=False), encoding="utf-8")
            self.assertTrue(any("ceo_lock" in e for e in AiNieeAdapter().verify_delivery(delivery_dir=ai_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok)))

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

            ad_dir = tdir / "direct"
            AgentDirectAdapter().serialize_delivery(out_dir=ad_dir, source_clean_path=src, master_glossary=mg, novel_profile=profile, style_text="Crisp.", batch_id="C1_1")
            self.assertEqual(AgentDirectAdapter().verify_delivery(delivery_dir=ad_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_ok, expected_source_sha=src_sha), [])
            self.assertTrue(any("w4_watchlist" in e for e in AgentDirectAdapter().verify_delivery(delivery_dir=ad_dir, master_glossary=mg, novel_profile=profile, w2_decisions=w2d_miss)))


if __name__ == "__main__":
    unittest.main()

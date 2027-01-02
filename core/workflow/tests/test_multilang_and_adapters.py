"""Direct/Manual v2.1 Lifecycle, CAST Priority, Ruby Lookup & Multilang Fixture Tests."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, integrity, radar, terms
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
    def test_uncovered_stale_names(self):
        from core.workflow.helpers.radar import scan_chapter_pair
        from core.workflow.helpers.terms import review_terms

        def hits(source, target, new="Đá quý", old="Ngọc", lang="vi", other="Bạch Ngọc"):
            term_rows = [
                dict(
                    source="玉",
                    target=new,
                    deprecated_targets=[dict(source_exact="玉", stale_target=old, replacement=new)],
                ),
                dict(source="白玉", target=other),
            ]
            rows = list(review_terms(term_rows, "main", 1))
            findings = scan_chapter_pair(
                chapter_id=1,
                source_text="第1章 石\n" + source,
                reader_text="Chapter 1\n" + target,
                raw0_text=None,
                master_terms=rows,
                watchlist=[],
                profile=dict(
                    source_language="zh",
                    target_language=lang,
                    effective_config=dict(min_ratio_chars=80, punctuation_policy={}),
                ),
            )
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
        for src, dst, term, target in [
            ("ja", "en", "怪物", "monster"),
            ("ja", "en", "マンション", "apartment"),
            ("ko", "zh", "화산파", "华山派"),
        ]:
            profile = dict(source_language=src, target_language=dst, effective_config={})

            def residue(value):
                term_rows = [_term("A", term, value)]
                signals = radar.scan_chapter_pair(
                    chapter_id=1,
                    source_text="1\n" + term,
                    reader_text="1\n" + term,
                    raw0_text=None,
                    profile=profile,
                    master_terms=term_rows,
                    watchlist=[],
                )
                return any(row["check"] == "leftover_source_script" for row in signals)

            self.assertTrue(residue(target))
            self.assertFalse(residue(term))
            self.assertIn(term, integrity._strip_exemptions(term, [_term("A", term, target)]))
        shared = radar.scan_chapter_pair(
            chapter_id=2,
            source_text="2\n怪物",
            reader_text="2\n怪物",
            raw0_text=None,
            profile=dict(source_language="ja", target_language="zh", effective_config={}),
            master_terms=[],
            watchlist=[],
        )
        self.assertFalse(any(row["check"] == "leftover_source_script" for row in shared))

    def test_wp0_dirty_multilang_fixtures_probe_convert_clean_verifier_and_radar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp).resolve())
            # 1. GB18030 2-in-1 probe & clean-source preserves 2-in-1 & strips noise
            self.assertEqual(
                batch.main(["--workspace", str(ws), "init-novel", "--novel", "zh_fix", "--source-lang", "zh", "--target-lang", "vi"]),
                0,
            )
            out_clean = ws / "novels" / "zh_fix" / "SOURCE" / "CORRECTED" / "clean.txt"
            rc_dry, res_dry, _ = batch._dispatch(
                ["--workspace", str(ws), "clean-source", "--novel", "zh_fix", "--source", str(FIXTURES_DIR / "zh_gb18030_2in1.txt"), "--dry-run"]
            )
            self.assertEqual(rc_dry, 0, res_dry)
            self.assertEqual(
                batch.main(
                    [
                        "--workspace",
                        str(ws),
                        "clean-source",
                        "--novel",
                        "zh_fix",
                        "--source",
                        str(FIXTURES_DIR / "zh_gb18030_2in1.txt"),
                        "--out",
                        str(out_clean),
                        "--apply",
                        "--plan-sha",
                        res_dry["plan_sha256"],
                    ]
                ),
                0,
            )
            clean_txt = out_clean.read_text(encoding="utf-8")
            self.assertIn("第1章 开端（二合一）", clean_txt)
            self.assertNotIn("（本章完）", clean_txt)
            self.assertNotIn("求月票", clean_txt)

            # 2. JA CP932 Ruby convert-source (strip vs keep_paren vs preserve_dual_warning)
            ja_out = ws / "user_config" / "ja_conv.txt"
            self.assertEqual(
                batch.main(
                    [
                        "--workspace",
                        str(ws),
                        "convert-source",
                        "--input",
                        str(FIXTURES_DIR / "ja_cp932_ruby.txt"),
                        "--out",
                        str(ja_out),
                        "--source-lang",
                        "ja",
                        "--ruby-policy",
                        "keep_paren",
                    ]
                ),
                0,
            )
            ja_txt = ja_out.read_text(encoding="utf-8")
            self.assertIn("怪物(ともだち)", ja_txt)
            self.assertIn("聖剣(エクスカリバー)", ja_txt)

            # JA afterword and ZH end-of-chapter both match noise + separator.
            # The former introduces prose, the latter above only a vote plea.
            prefix = ["--workspace", str(ws)]
            batch._dispatch([*prefix, "init-novel", "--novel", "ja_fix", "--source-lang", "ja", "--target-lang", "en"])
            ja_root = ws / "novels" / "ja_fix" / "SOURCE"
            raw = ja_root / "ORIGINAL" / "notes.txt"
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_text("第6話　階段\n灰塔の内部には古い煤の匂いがした。\nあとがき\nいつも読んでいただきありがとうございます。\n", encoding="utf-8")
            clean = ja_root / "CORRECTED" / "after.txt"
            cmd = [*prefix, "clean-source", "--novel", "ja_fix", "--source", str(raw)]
            _, plan, _ = batch._dispatch([*cmd, "--dry-run"])
            batch._dispatch([*cmd, "--apply", "--out", str(clean), "--plan-sha", plan["plan_sha256"]])
            self.assertIn("あとがき\nいつも読んで", clean.read_text(encoding="utf-8"))

            # 3. KO CP949 probe-source
            ko_out = ws / "user_config" / "ko_conv.txt"
            self.assertEqual(
                batch.main(
                    [
                        "--workspace",
                        str(ws),
                        "convert-source",
                        "--input",
                        str(FIXTURES_DIR / "ko_cp949_system.txt"),
                        "--out",
                        str(ko_out),
                        "--source-lang",
                        "ko",
                    ]
                ),
                0,
            )
            self.assertIn("[시스템 알림:", ko_out.read_text(encoding="utf-8"))

            # 4. Dirty LitRPG EPUB import (--preview-scope skips Patreon, preserves <hr/> -> *** & <table>)
            epub_out = ws / "user_config" / "en_epub.txt"
            self.assertEqual(
                batch.main(
                    [
                        "--workspace",
                        str(ws),
                        "convert-source",
                        "--input",
                        str(FIXTURES_DIR / "en_litrpg_dirty.epub"),
                        "--out",
                        str(epub_out),
                        "--preview-scope",
                    ]
                ),
                0,
            )
            epub_txt = epub_out.read_text(encoding="utf-8")
            self.assertNotIn("Patreon", epub_txt)
            self.assertIn("Chapter 1: The Bronze Gate", epub_txt)
            self.assertIn("***", epub_txt)
            self.assertIn("| STR | 18 |", epub_txt)

            # 5. PUA obfuscated stops with EXIT_GATE_BLOCKED (exit 3)
            pua_out = ws / "user_config" / "pua_out.txt"
            self.assertEqual(
                batch.main(
                    [
                        "--workspace",
                        str(ws),
                        "convert-source",
                        "--input",
                        str(FIXTURES_DIR / "zh_pua_obfuscated.txt"),
                        "--out",
                        str(pua_out),
                        "--source-lang",
                        "zh",
                    ]
                ),
                c.EXIT_GATE_BLOCKED,
            )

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
            for src,dst,expected in (("零点五亿","50 triệu",False),("一点零亿","100 triệu",False),
                                     ("3,5 亿","350 triệu",False),("三亿","0,03 tỷ",True)):
                self.assertEqual(radar._check_yi_pair(src,dst,["tỷ"],True,True),expected)
            f_mag = radar.scan_chapter_pair(
                chapter_id=1,
                source_text=zh_vi["source"],
                reader_text=zh_vi["bad_magnitude_target"],
                raw0_text=None,
                profile=zh_vi_prof,
                master_terms=[],
                watchlist=[],
            )
            self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" for f in f_mag))

            f_punct = radar.scan_chapter_pair(
                chapter_id=1,
                source_text=zh_vi["source"],
                reader_text=zh_vi["bad_punct_and_cap_target"],
                raw0_text=None,
                profile=zh_vi_prof,
                master_terms=[],
                watchlist=[],
            )
            checks = {f["check"] for f in f_punct}
            self.assertTrue(
                {"fullwidth_bracket_spacing", "fullwidth_ellipsis", "empty_parens_artifact", "em_dash_overuse", "latin_capitalization_check"}.issubset(
                    checks
                )
            )

            dep_terms = [
                _term(
                    "D1",
                    "长剑",
                    "trường kiếm",
                    deprecated=[{"source_exact": "长剑", "stale_target": "bảo kiếm cũ", "replacement": "trường kiếm", "rationale": "outdated"}],
                )
            ]
            f_dep_hit = radar.scan_chapter_pair(
                chapter_id=1,
                source_text=zh_vi["source"],
                reader_text=zh_vi["deprecated_pair_hit_target"],
                raw0_text=None,
                profile=zh_vi_prof,
                master_terms=dep_terms,
                watchlist=[],
            )
            self.assertTrue(any(f["check"] == "deprecated_target_resurfaced" for f in f_dep_hit))
            f_dep_exc = radar.scan_chapter_pair(
                chapter_id=1,
                source_text=zh_vi["deprecated_explicit_exception_source"],
                reader_text=zh_vi["deprecated_explicit_exception_target"],
                raw0_text=None,
                profile=zh_vi_prof,
                master_terms=dep_terms,
                watchlist=[],
            )
            self.assertTrue(any(f["check"] == "SOURCE_EXPLICIT_EXCEPTION" for f in f_dep_exc))
            self.assertFalse(any(f["check"] == "deprecated_target_resurfaced" for f in f_dep_exc))

            # Short paragraph (< min_ratio_chars) MUST NOT trigger length_ratio_too_long!
            sp = pairs["short_para_exemption"]
            f_short = radar.scan_chapter_pair(
                chapter_id=1,
                source_text=sp["source"],
                reader_text=sp["good_target"],
                raw0_text=None,
                profile=zh_vi_prof,
                master_terms=[],
                watchlist=[],
            )
            self.assertFalse(any(f["check"].startswith("length_ratio") for f in f_short))

    def test_cast_priority_and_ruby_lookup_boundaries(self) -> None:
        """CAST block prioritizes speakers present in source_text, and ruby lookup stays transparent."""
        big_cast = [
            _term(f"C{i:03d}", f"角色{i:03d}", f"Char {i}", "male" if i % 2 == 0 else "female")
            for i in range(1, 101)
        ]
        batch_src = "第1章\n角色095和角色098走进大殿。\n"
        from core.workflow.helpers.batch import _window_glossary
        rows, hits, _ = _window_glossary(big_cast, [], batch_src)
        self.assertEqual(hits, 2)
        for name, gender in (("Char 95", "female"), ("Char 98", "male")):
            self.assertTrue(any(name in row and gender in row for row in rows))

        # Aozora ruby readings are transparent to plain base lookup while explicit ruby keys stay exact
        ruby_line = "彼は｜怪物《ともだち》と｜聖剣《エクスカリバー》を見つめた。"
        self.assertTrue(terms.term_matches_in_text("怪物", ruby_line))
        self.assertTrue(terms.term_matches_in_text("聖剣", ruby_line))
        self.assertTrue(terms.term_matches_in_text("｜怪物《ともだち》", ruby_line))
        self.assertFalse(terms.term_matches_in_text("｜怪物《かいぶつ》", ruby_line))

    def test_master_v2_direct_and_manual_intake(self) -> None:
        """Direct v2.1 flow + --origin manual contract + retired Lane A CLI rejection (§7.1)."""
        with tempfile.TemporaryDirectory() as temp:
            ws = _ws(Path(temp).resolve())
            prefix = ["--workspace", str(ws)]
            novel = ["--novel", "LaneV2"]
            flags = [*novel, "--batch", "C1_2"]

            # Retired Lane A flags/subcommands fail closed with EXIT_USAGE
            self.assertEqual(
                batch.main([*prefix, "init-novel", *novel, "--source-lang", "zh", "--target-lang", "en", "--w3-lane", "agent_direct"]),
                c.EXIT_USAGE,
            )
            self.assertEqual(batch.main([*prefix, "switch-w3-lane", *flags, "--lane", "external_adapter"]), c.EXIT_USAGE)
            self.assertEqual(integrity.main([*prefix, "project-w2-delivery", *flags]), c.EXIT_USAGE)

            # Direct init-novel + start (no lane/adapter fields emitted)
            self.assertEqual(batch.main([*prefix, "init-novel", *novel, "--source-lang", "zh", "--target-lang", "en"]), 0)
            nd = ws / "novels" / "LaneV2"
            bd = nd / "batches" / "C1_2"
            self.assertEqual(batch.main([*prefix, "start", *novel, "--range", "1-2"]), 0)
            src = nd / "SOURCE" / "ORIGINAL" / "book.txt"
            src.write_bytes("第1章 约定\n星守看着月亮。\n第2章 雪\n星守挥手，看着雪和月。\n".encode())
            self.assertEqual(batch.main([*prefix, "check-source", *flags, "--source", str(src), "--build-map"]), 0)

            master = nd / "MASTER_GLOSSARY.json"
            doc = json.loads(master.read_bytes())
            self.assertEqual(doc["schema_version"], 2)
            row = dict(category="entity.character", decision_status="approved")
            doc["terms"] = [
                dict(row, canonical_id="T1", source="星守", target="Warden", voice="Short replies"),
                dict(row, canonical_id="T2", source="雪", target="Snow", decision_status="branch_c_watchlist"),
                dict(
                    row,
                    canonical_id="T3",
                    source="月",
                    target="Moon",
                    scope="chapter",
                    uses=[dict(from_chapter=2, through_chapter=2, target="OFF_SCENE")],
                ),
            ]
            state = bd / "BATCH_STATE.json"
            before = state.read_bytes()
            verify = [*prefix, "verify-w2-delivery", *flags]

            # Branch C missing usage_note fails closed without mutating BATCH_STATE.json
            master.write_bytes(json.dumps(doc).encode())
            with self.assertRaises(c.UNTWError) as bad:
                integrity._dispatch(verify)
            self.assertIn("T2", str(bad.exception))
            self.assertEqual(before, state.read_bytes())

            # Retired --w2-decisions flag is rejected
            doc["terms"][1]["usage_note"] = "The courier only"
            master.write_bytes(json.dumps(doc).encode())
            self.assertEqual(integrity.main([*verify, "--w2-decisions", str(bd / "staging" / "w2_decisions.json")]), c.EXIT_USAGE)
            self.assertEqual(before, state.read_bytes())

            # Clean verify-w2-delivery writes w2_verified and NO lane/adapter/brief artifacts
            rc_v, res_v, _ = integrity._dispatch(verify)
            self.assertEqual(rc_v, 0, res_v)
            actual = json.loads(state.read_bytes())
            self.assertEqual(actual["stage"], "W3")
            for key in ("w3_lane", "w3_adapter", "delivery_id", "delivery_files", "w4_watchlist"):
                self.assertNotIn(key, actual)
            self.assertFalse(list((bd / "deliveries").glob("**/W3_DIRECT_BRIEF.md")))
            for key, path in (
                ("master_sha256", master),
                ("cast_sha256", nd / "CAST_RELATIONS.json"),
                ("source_clean_sha", bd / "SOURCE_CLEAN.txt"),
            ):
                self.assertEqual(actual["w2_verified"][key], hashlib.sha256(path.read_bytes()).hexdigest())

            # Direct w3-next packs chapter 1 (excludes chapter-2-only OFF_SCENE) and chapter 2 (includes OFF_SCENE + Branch C note)
            rc_p1, pack1, _ = batch._dispatch([*prefix, "w3-next", *flags, "--chapters", "1", "--chunk-id", "ch1"])
            self.assertEqual(rc_p1, 0, pack1)
            p1_txt = Path(pack1["pack"]).read_text(encoding="utf-8")
            b1_txt = Path(pack1["prefix"]).read_text(encoding="utf-8")
            self.assertIn("Warden", p1_txt)
            self.assertIn("Short replies", p1_txt)
            self.assertNotIn("OFF_SCENE", p1_txt)
            self.assertIn("Language pair: zh -> en.", b1_txt)

            rc_p2, pack2, _ = batch._dispatch([*prefix, "w3-next", *flags, "--chapters", "2", "--chunk-id", "ch2"])
            self.assertEqual(rc_p2, 0, pack2)
            p2_txt = Path(pack2["pack"]).read_text(encoding="utf-8")
            self.assertIn("OFF_SCENE", p2_txt)
            self.assertIn("The courier only", p2_txt)

            # Validate, record, merge, then verify strict Direct intake-raw0 contract
            t1 = "Chapter 1: Promise\nWarden watched the quiet moon over the sleeping harbor.\n"
            t2 = "Chapter 2: Snow\nWarden waved in the falling snow while the moon rose high.\n"
            for cid, pack, body in (("ch1", pack1, t1), ("ch2", pack2, t2)):
                out_p = Path(pack["output"])
                out_p.write_text(body, encoding="utf-8", newline="\n")
                self.assertEqual(integrity.main([*prefix, "validate-w3-chunk", *flags, "--chunk-id", cid, "--output", str(out_p)]), 0)
                self.assertEqual(batch.main([*prefix, "w3-record", *flags, "--chunk-id", cid, "--output", str(out_p)]), 0)
            self.assertEqual(integrity.main([*prefix, "merge-w3-direct", *flags]), 0)
            merged = next((bd / "staging").glob("merged_*.txt"))

            # Wrong SHA fails closed under default w3_direct (no fallback to manual)
            wrong = bd / "staging" / "wrong_direct.txt"
            wrong.write_text(t1 + t2 + "\n", encoding="utf-8", newline="\n")
            with self.assertRaises(c.UNTWError) as bad_sha:
                integrity._dispatch([*prefix, "intake-raw0", *flags, "--raw0", str(wrong)])
            self.assertEqual(bad_sha.exception.code, "CHECK_MERGED_TRANSLATION")

            # Manual intake rejected while Direct merge/chunks exist
            with self.assertRaises(c.UNTWError) as bad_man:
                integrity._dispatch([*prefix, "intake-raw0", *flags, "--raw0", str(merged), "--origin", "manual"])
            self.assertEqual(bad_man.exception.code, "DIRECT_IN_PROGRESS")

            # Exact merged output binds RAW0 as w3_direct
            rc_in, res_in, _ = integrity._dispatch([*prefix, "intake-raw0", *flags, "--raw0", str(merged)])
            self.assertEqual(rc_in, 0, res_in)
            self.assertEqual(res_in["raw0_origin"], "w3_direct")
            self.assertTrue(res_in["reader_unchanged"])

            # Same bytes + same origin -> NOOP; relabel -> RAW0_ORIGIN_MISMATCH; different bytes -> RAW0_IMMUTABLE
            rc_noop, res_noop, _ = integrity._dispatch([*prefix, "intake-raw0", *flags, "--raw0", str(merged)])
            self.assertEqual(rc_noop, 0)
            self.assertEqual(res_noop["status"], "NOOP")
            self.assertEqual(res_noop["raw0_origin"], "w3_direct")
            with self.assertRaises(c.UNTWError) as relabel:
                integrity._dispatch([*prefix, "intake-raw0", *flags, "--raw0", str(merged), "--origin", "manual"])
            self.assertEqual(relabel.exception.code, "RAW0_ORIGIN_MISMATCH")
            with self.assertRaises(c.UNTWError) as immut:
                integrity._dispatch([*prefix, "intake-raw0", *flags, "--raw0", str(wrong)])
            self.assertEqual(immut.exception.code, "RAW0_IMMUTABLE")

            # Separate batch: explicit --origin manual accepts pre-translated input without w3-next
            mflags = [*novel, "--batch", "C3_4"]
            self.assertEqual(batch.main([*prefix, "start", *novel, "--range", "3-4"]), 0)
            src2 = nd / "SOURCE" / "ORIGINAL" / "book_3_4.txt"
            src2.write_bytes("第3章 远行\n星守踏上北方的雪路。\n第4章 归途\n风雪渐歇，灯火初明。\n".encode())
            self.assertEqual(batch.main([*prefix, "check-source", *mflags, "--source", str(src2), "--build-map"]), 0)
            self.assertEqual(integrity.main([*prefix, "verify-w2-delivery", *mflags]), 0)
            manual_in = nd / "batches" / "C3_4" / "staging" / "manual_raw0.txt"
            manual_in.write_text(
                "Chapter 3: Departure\nWarden stepped onto the northern snow road before dawn.\n"
                "Chapter 4: Return\nThe storm faded as warm lanterns glowed across the harbor.\n",
                encoding="utf-8",
                newline="\n",
            )
            rc_m, res_m, _ = integrity._dispatch([*prefix, "intake-raw0", *mflags, "--raw0", str(manual_in), "--origin", "manual"])
            self.assertEqual(rc_m, 0, res_m)
            self.assertEqual(res_m["raw0_origin"], "manual")
            self.assertTrue(res_m["reader_unchanged"])
            mstate = json.loads((nd / "batches" / "C3_4" / "BATCH_STATE.json").read_bytes())
            self.assertEqual(mstate["stage"], "W4")
            self.assertEqual(mstate["raw0_origin"], "manual")
            self.assertNotIn("w3_lane", mstate)
            # Manual NOOP + relabel guard
            rc_mn, res_mn, _ = integrity._dispatch([*prefix, "intake-raw0", *mflags, "--raw0", str(manual_in), "--origin", "manual"])
            self.assertEqual(rc_mn, 0)
            self.assertEqual(res_mn["status"], "NOOP")
            with self.assertRaises(c.UNTWError) as m_relabel:
                integrity._dispatch([*prefix, "intake-raw0", *mflags, "--raw0", str(manual_in), "--origin", "w3_direct"])
            self.assertEqual(m_relabel.exception.code, "RAW0_ORIGIN_MISMATCH")


if __name__ == "__main__":
    unittest.main()

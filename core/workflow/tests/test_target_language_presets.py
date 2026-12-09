"""Comprehensive 4-Source x 16-Target x 7-Genre Preset Verification Suite (UNTW v1.1.0)."""

from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unicodedata
import unittest
import zipfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.adapters.agent_direct import AgentDirectAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, export, integrity, radar
from core.workflow.tests import validate_schemas as vs

FIXTURES_DIR = REPO_ROOT / "core" / "workflow" / "tests" / "fixtures" / "multilang"


def _deliver_w2_direct(ws: Path, novel: str, batch_id: str, did: str, *, raw0_path: Path | None = None) -> None:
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
    if raw0_path is not None:
        bs2 = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        bs2["w3_merged_raw0_sha"] = c.sha256_file(raw0_path)
        c.atomic_write_json(bd / "BATCH_STATE.json", bs2, allowed_root=nd)
SCHOLAR_TERMS_RE = re.compile(r"(?i)\b(?:umberto\s+eco|venuti|grossman|rabassa|newmark|iso\s*17100|alta|pen\s+america)\b")

SOURCE_LANGS = ("zh", "ja", "ko", "en")
TARGET_LANGS = ("en", "vi", "zh", "ja", "ko", "es", "id", "pt", "ru", "th", "fr", "de", "ar", "tr", "it", "hi")
LATIN_TARGETS = ("en", "vi", "es", "id", "pt", "fr", "de", "tr", "it")
GENRES = (
    "fantasy_xianxia_xuanhuan",
    "generic_prose",
    "historical_military",
    "light_novel_isekai_litrpg",
    "mythology_horror_supernatural",
    "scifi_mystery_thriller",
    "urban_modern_romance_sliceoflife",
)


class TestTargetLanguagePresets(unittest.TestCase):
    def test_01_all_preset_schemas_redos_before_fixtures_and_substance_markers(self) -> None:
        presets_dir = REPO_ROOT / "presets"
        # Strictly 3 dimensions (no 4th pairs/ explosion!)
        self.assertFalse((presets_dir / "pairs").exists(), "Forbidden 4th preset dimension presets/pairs/ found!")

        regex_items: list[tuple[str, str]] = []
        # 4 flagship source presets + _template
        for lang in (*SOURCE_LANGS, "_template"):
            pdir = presets_dir / "source_languages" / lang
            hp_path = pdir / "hygiene_patterns.json"
            qa_path = pdir / "qa_guide.md"
            self.assertTrue(hp_path.is_file(), f"Missing {hp_path}")
            self.assertTrue(qa_path.is_file(), f"Missing {qa_path}")
            hp = vs.strict_json_loads(hp_path.read_text(encoding="utf-8"))
            errs = vs.validate_document("PRESET_SOURCE_LANGUAGE", hp, apply_defaults=False)
            self.assertEqual(errs, [], f"Source preset {lang} schema errors: {errs}")
            regex_items.append((f"src:{lang}:heading", hp["heading_regex"]))
            for idx, pat in enumerate(hp.get("noise_line_patterns", [])):
                regex_items.append((f"src:{lang}:noise[{idx}]", pat))
            for idx, pat in enumerate(hp.get("author_note_patterns", [])):
                regex_items.append((f"src:{lang}:author[{idx}]", pat))
            qa_txt = qa_path.read_text(encoding="utf-8")
            self.assertIsNone(SCHOLAR_TERMS_RE.search(qa_txt), f"Scholar leak in {qa_path}")
            if lang != "_template":
                for marker in ("[HARD]", "[DEFAULT]", "[EXCEPTION]"):
                    self.assertIn(marker, qa_txt, f"Missing tier marker {marker} in {qa_path}")

        # 16 deep target presets + _template
        for lang in (*TARGET_LANGS, "_template"):
            pdir = presets_dir / "target_languages" / lang
            pr_path = pdir / "profile.json"
            sg_path = pdir / "style_guide.md"
            self.assertTrue(pr_path.is_file(), f"Missing {pr_path}")
            self.assertTrue(sg_path.is_file(), f"Missing {sg_path}")
            pr = vs.strict_json_loads(pr_path.read_text(encoding="utf-8"))
            errs = vs.validate_document("PRESET_TARGET_LANGUAGE", pr, apply_defaults=False)
            self.assertEqual(errs, [], f"Target preset {lang} schema errors: {errs}")
            regex_items.append((f"dst:{lang}:heading", pr["chapter_heading_regex"]))
            regex_items.append((f"dst:{lang}:num", pr["chapter_number_regex"]))
            cp = pr.get("capitalization_policy", {})
            if cp.get("mid_sentence_prefix_regex"):
                regex_items.append((f"dst:{lang}:mid_prefix", cp["mid_sentence_prefix_regex"]))
            sg_txt = sg_path.read_text(encoding="utf-8")
            self.assertIsNone(SCHOLAR_TERMS_RE.search(sg_txt), f"Scholar leak in {sg_path}")
            if lang != "_template":
                for marker in ("[HARD]", "[DEFAULT]"):
                    self.assertIn(marker, sg_txt, f"Missing substance section {marker} in {sg_path}")
                self.assertRegex(
                    sg_txt,
                    r"(?m)^##\s+(?:\d+\.\s+)?Source-Specific Pitfalls",
                    f"Missing Source-Specific Pitfalls section in {sg_path}",
                )

        # 7 real language-neutral genre presets + _template
        for genre in (*GENRES, "_template"):
            gp = presets_dir / "genres" / f"{genre}.md"
            self.assertTrue(gp.is_file(), f"Missing genre preset {gp}")
            gtxt = gp.read_text(encoding="utf-8")
            self.assertIsNone(SCHOLAR_TERMS_RE.search(gtxt), f"Scholar leak in {gp}")
            if genre != "_template":
                for marker in ("[HARD]", "[DEFAULT]", "[EXCEPTION]"):
                    self.assertIn(marker, gtxt, f"Missing tier marker {marker} in {gp}")

        # OS-enforced Anti-ReDoS subprocess gate MUST run BEFORE corpus tests!
        redos_errs = c.run_regex_redos_gate(regex_items, timeout_s=15.0, per_probe_ms=50.0)
        self.assertEqual(redos_errs, [], f"Anti-ReDoS gate failed: {redos_errs}")

    def test_02_source_retention_zero_fp_headings_and_positional_guard(self) -> None:
        fixtures = vs.strict_json_loads((FIXTURES_DIR / "source_retention_fixtures.json").read_text(encoding="utf-8"))["languages"]
        for lang in SOURCE_LANGS:
            hp = vs.strict_json_loads((REPO_ROOT / "presets" / "source_languages" / lang / "hygiene_patterns.json").read_text(encoding="utf-8"))
            hre = re.compile(hp["heading_regex"], re.IGNORECASE)
            openers = tuple(hp["dialogue_quote_openers"])
            noise_res = [re.compile(p) for p in hp["noise_line_patterns"]]
            author_res = [re.compile(p) for p in hp["author_note_patterns"]]
            lang_fix = fixtures[lang]

            for h in lang_fix["expected_headings"]:
                self.assertIsNotNone(hre.match(h), f"[{lang}] expected heading did not match: {h!r}")
            for meta_case in lang_fix["expected_heading_metadata"]:
                got = c.parse_heading_metadata(meta_case["line"], heading_rx=hre)
                self.assertIsNotNone(got, f"[{lang}] parse_heading_metadata returned None for {meta_case['line']!r}")
                assert got is not None
                self.assertEqual(got["kind"], meta_case["kind"], f"[{lang}] kind mismatch on {meta_case['line']!r}")
                self.assertEqual(got["major_num"], meta_case["major_num"], f"[{lang}] major_num mismatch on {meta_case['line']!r}")
                self.assertEqual(got["sub_part"], meta_case["sub_part"], f"[{lang}] sub_part mismatch on {meta_case['line']!r}")

            for fh in lang_fix["false_headings_must_not_match"]:
                starts_quote = any(fh.strip().startswith(op) for op in openers)
                matched = (not starts_quote) and bool(hre.match(fh.strip()))
                self.assertFalse(matched, f"[{lang}] false heading matched: {fh!r}")

            for nl in lang_fix["expected_noise_lines"]:
                self.assertTrue(
                    any(r.search(nl) for r in noise_res + author_res),
                    f"[{lang}] expected noise/author line missed: {nl!r}",
                )

            # 0% False Positive Retention on clean prose!
            for prose in lang_fix["clean_prose_must_not_match_noise_or_author"]:
                if not c.is_hygiene_candidate_line(prose, openers, position_zone="boundary"):
                    continue
                for r in noise_res + author_res:
                    self.assertIsNone(r.search(prose.strip()), f"[{lang}] Retention FP: {r.pattern!r} matched {prose!r}")

        # Positional + length guard direct assertions
        self.assertFalse(c.is_hygiene_candidate_line("求月票" + "啊" * 210, ("“",), position_zone="boundary"))
        self.assertFalse(c.is_hygiene_candidate_line("求月票", ("“",), position_zone="interior", has_metadata_context=False))
        self.assertTrue(c.is_hygiene_candidate_line("求月票", ("“",), position_zone="boundary"))
        self.assertFalse(c.is_hygiene_candidate_line("“求月票”他说。", ("“",), position_zone="boundary"))

    def test_03_16_target_languages_verifier_nfc_nfd_inconclusive_and_9_latin_matrix(self) -> None:
        fixtures = vs.strict_json_loads((FIXTURES_DIR / "target_language_fixtures.json").read_text(encoding="utf-8"))["languages"]
        zh_hp = vs.strict_json_loads((REPO_ROOT / "presets" / "source_languages" / "zh" / "hygiene_patterns.json").read_text(encoding="utf-8"))
        en_hp = vs.strict_json_loads((REPO_ROOT / "presets" / "source_languages" / "en" / "hygiene_patterns.json").read_text(encoding="utf-8"))

        latin_profiles: dict[str, dict[str, Any]] = {}
        for lang in TARGET_LANGS:
            pr = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / lang / "profile.json").read_text(encoding="utf-8"))
            fix = fixtures[lang]
            self.assertEqual(pr["detection_markers"]["script"], fix["expected_script"])
            self.assertEqual(pr["rtl"], fix["expected_rtl"])
            if lang in LATIN_TARGETS:
                latin_profiles[lang] = pr["detection_markers"]

            # Heading match & number extraction (including Arabic-Indic, Devanagari, Thai, Fullwidth, and specials -> None)
            hre = re.compile(pr["chapter_heading_regex"], re.IGNORECASE)
            nre = re.compile(pr["chapter_number_regex"], re.IGNORECASE)
            for hs in fix["heading_samples"]:
                self.assertIsNotNone(hre.match(hs["line"]), f"[{lang}] target heading regex missed {hs['line']!r}")
                meta = c.parse_heading_metadata(hs["line"], heading_rx=hre, number_rx=nre)
                self.assertIsNotNone(meta)
                assert meta is not None
                self.assertEqual(meta["major_num"], hs["expected_num"], f"[{lang}] heading num mismatch on {hs['line']!r}")

            # 2-Stage Verifier PASS on clean NFC AND NFD decomposed text!
            clean_nfc = fix["clean_passage"]
            clean_nfd = unicodedata.normalize("NFD", clean_nfc)
            for form_label, sample in (("NFC", clean_nfc), ("NFD", clean_nfd)):
                ok_from_zh, diag_zh = integrity.verify_target_language_2stage(
                    sample,
                    source_lang="zh",
                    target_lang=lang,
                    source_markers=zh_hp["detection_markers"],
                    target_markers=pr["detection_markers"],
                    master_terms=[],
                )
                self.assertTrue(ok_from_zh, f"[{lang}] ({form_label}) failed zh->{lang} check: {diag_zh}")
                self.assertEqual(diag_zh.get("verdict"), "PASS", f"[{lang}] ({form_label}) expected PASS, got {diag_zh}")

                if lang != "en":
                    ok_from_en, diag_en = integrity.verify_target_language_2stage(
                        sample,
                        source_lang="en",
                        target_lang=lang,
                        source_markers=en_hp["detection_markers"],
                        target_markers=pr["detection_markers"],
                        master_terms=[],
                    )
                    self.assertTrue(ok_from_en, f"[{lang}] ({form_label}) failed en->{lang} check: {diag_en}")

            # Wrong-script / untranslated source rejection
            if lang != "zh":
                ok_bad, _ = integrity.verify_target_language_2stage(
                    "第12章 寂静的港口\n\n细雨敲打着瞭望塔狭窄的窗棂，潮水正悄然漫过低处的石阶。他摇了摇头，望向漆黑的海港。",
                    source_lang="zh",
                    target_lang=lang,
                    source_markers=zh_hp["detection_markers"],
                    target_markers=pr["detection_markers"],
                    master_terms=[],
                )
                self.assertFalse(ok_bad, f"[{lang}] failed to reject untranslated zh text")

        # Korean agglutinative particle suffix matching
        ko_pr = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "ko" / "profile.json").read_text(encoding="utf-8"))
        ko_hits = integrity._stopword_hits("그는 검을 뽑고 성으로 걸어갔다.", ko_pr["detection_markers"], lang="ko")
        self.assertGreaterEqual(ko_hits, 3, f"Expected >=3 Korean agglutinative particle hits, got {ko_hits}")

        # INCONCLUSIVE contract on short same-script text
        vi_pr = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "vi" / "profile.json").read_text(encoding="utf-8"))
        ok_inc, diag_inc = integrity.verify_target_language_2stage(
            "Hi Bob.",
            source_lang="en",
            target_lang="vi",
            source_markers=en_hp["detection_markers"],
            target_markers=vi_pr["detection_markers"],
            master_terms=[],
        )
        self.assertTrue(ok_inc)
        self.assertEqual(diag_inc.get("verdict"), "INCONCLUSIVE")

        # 9-Latin language discrimination matrix (9/9 = 100%)
        for lang in LATIN_TARGETS:
            res = integrity.discriminate_latin_target(fixtures[lang]["clean_passage"], latin_profiles)
            self.assertEqual(
                res["predicted"],
                lang,
                f"Latin discrimination failed for {lang!r}: predicted {res['predicted']!r}, scores={res['scores']}",
            )

    def test_04_16_target_languages_radar_zero_fp_traps_magnitude_counts_and_turkish(self) -> None:
        fixtures = vs.strict_json_loads((FIXTURES_DIR / "target_language_fixtures.json").read_text(encoding="utf-8"))["languages"]
        zh_clean_src = (
            "第12章 寂静的港口\n\n"
            "细雨敲打着瞭望塔狭窄的窗棂，潮水正悄然漫过低处的石阶。"
            "林清站在木桌旁，低头端详着长老在黎明前留下的泛黄地图。"
            "“你觉得他们今晚会翻过山脊吗？”她轻声问道，手指搭在冰冷的剑柄上。"
            "他摇了摇头，望向漆黑的海港，水面上连一盏灯火也没有晃动。"
            "那枚丹药已经花去两亿灵石，天亮之前，他们谁都承受不起新的失误。"
        )
        zh_trap_src = "第12章 寂静的港口\n\n那枚丹药花费了三亿灵石，他脸色骤变。"

        trap_to_check = {
            "fullwidth_cjk_punct": {"fullwidth_cjk_punct"},
            "magnitude_false_friend_yi": {"cjk_magnitude_mismatch"},
            "space_before_punct": {"fullwidth_bracket_spacing", "unusual_whitespace"},
            "empty_parens": {"empty_parens_artifact"},
            "ja_period_before_closing_bracket": {"ja_period_before_closing_bracket"},
            "arabic_latin_question_mark": {"arabic_latin_question_mark"},
            "hindi_ascii_period": {"hindi_ascii_period"},
        }

        for lang in TARGET_LANGS:
            eff, heading_re = batch.build_effective_config(
                REPO_ROOT,
                source_lang="zh",
                target_lang=lang,
                primary_genre="generic_prose",
                secondary_mixins=[],
            )
            profile = {
                "source_language": "zh",
                "target_language": lang,
                "chapter_heading_regex": heading_re,
                "preserve_fullwidth_lenticular_brackets": False,
                "effective_config": eff,
            }
            # 1. ZERO false positives on clean idiomatic passage across all 16 languages!
            clean_findings = radar.scan_chapter_pair(
                chapter_id=12,
                source_text=zh_clean_src,
                reader_text=fixtures[lang]["clean_passage"],
                raw0_text=None,
                profile=profile,
                master_terms=[],
                watchlist=[],
            )
            non_info = [f for f in clean_findings if f.get("severity") != "info"]
            self.assertEqual(non_info, [], f"[{lang}] Unexpected radar FP on clean passage: {non_info}")

            # 2. Catch EVERY declared trap on trap_passage!
            trap_findings = radar.scan_chapter_pair(
                chapter_id=12,
                source_text=zh_trap_src,
                reader_text=fixtures[lang]["trap_passage"],
                raw0_text=None,
                profile=profile,
                master_terms=[],
                watchlist=[],
            )
            got_checks = {f["check"] for f in trap_findings}
            for tk in fixtures[lang]["expected_trap_kinds"]:
                expected_any = trap_to_check[tk]
                self.assertTrue(
                    bool(got_checks.intersection(expected_any)),
                    f"[{lang}] Missed trap {tk!r} (expected one of {expected_any}, got {got_checks})",
                )

        # 3. Japanese configurable omit_period_before_closing_bracket [STYLE_OPTION]
        ja_eff, ja_hre = batch.build_effective_config(
            REPO_ROOT, source_lang="zh", target_lang="ja", primary_genre="generic_prose", secondary_mixins=[]
        )
        ja_eff["punctuation_policy"]["omit_period_before_closing_bracket"] = False
        ja_prof_off = {"source_language": "zh", "target_language": "ja", "chapter_heading_regex": ja_hre, "effective_config": ja_eff}
        ja_f_off = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 测试\n他说。", reader_text="第1話 テスト\n「本当に大丈夫か。」と呟いた。",
            raw0_text=None, profile=ja_prof_off, master_terms=[], watchlist=[],
        )
        self.assertFalse(any(f["check"] == "ja_period_before_closing_bracket" for f in ja_f_off))

        # 4. Count-aware & clause-aligned yi/wan magnitude logic (Astra P1-4)
        en_eff, en_hre = batch.build_effective_config(
            REPO_ROOT, source_lang="zh", target_lang="en", primary_genre="generic_prose", secondary_mixins=[]
        )
        en_prof = {"source_language": "zh", "target_language": "en", "chapter_heading_regex": en_hre, "effective_config": en_eff}
        # 10亿 -> 1 billion = 0 FP
        f_ten_yi = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 财\n帝国共有十亿灵石。", reader_text="Chapter 1: Wealth\nThe empire holds one billion spirit stones.",
            raw0_text=None, profile=en_prof, master_terms=[], watchlist=[],
        )
        self.assertFalse(any(f["check"] == "cjk_magnitude_mismatch" for f in f_ten_yi))
        # Mixed valid: 甲一亿，乙二十一亿 -> 100 million & 2.1 billion = 0 FP
        f_mix_ok = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 财\n甲一亿，乙二十一亿。", reader_text="Chapter 1: Wealth\nAlpha has 100 million, Beta has 2.1 billion.",
            raw0_text=None, profile=en_prof, master_terms=[], watchlist=[],
        )
        self.assertFalse(any(f["check"] == "cjk_magnitude_mismatch" for f in f_mix_ok))
        # Mixed error: 甲一亿，乙十亿 -> 2x billion = CAUGHT!
        f_mix_bad = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 财\n甲一亿，乙十亿。", reader_text="Chapter 1: Wealth\nAlpha has 1 billion, Beta has 1 billion.",
            raw0_text=None, profile=en_prof, master_terms=[], watchlist=[],
        )
        self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" for f in f_mix_bad))
        # Swapped clauses: 甲十亿，乙一亿 -> 2x billion = CAUGHT!
        f_swap_bad = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 财\n甲十亿，乙一亿。", reader_text="Chapter 1: Wealth\nAlpha has 1 billion, Beta has 1 billion.",
            raw0_text=None, profile=en_prof, master_terms=[], watchlist=[],
        )
        self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" for f in f_swap_bad))
        # 万 false friend: 三万 -> three million = CAUGHT; 三百万 -> three million = 0 FP
        f_wan_bad = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 军\n大军三万。", reader_text="Chapter 1: Army\nAn army of three million soldiers.",
            raw0_text=None, profile=en_prof, master_terms=[], watchlist=[],
        )
        self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" for f in f_wan_bad))
        f_wan_ok = radar.scan_chapter_pair(
            chapter_id=1, source_text="第1章 军\n大军三百万。", reader_text="Chapter 1: Army\nAn army of three million soldiers.",
            raw0_text=None, profile=en_prof, master_terms=[], watchlist=[],
        )
        self.assertFalse(any(f["check"] == "cjk_magnitude_mismatch" for f in f_wan_ok))

        # 5. Turkish İ/ı glossary fold (0 FP) + target_inflected=True info downgrade
        tr_eff, tr_hre = batch.build_effective_config(
            REPO_ROOT, source_lang="zh", target_lang="tr", primary_genre="generic_prose", secondary_mixins=[]
        )
        tr_prof = {"source_language": "zh", "target_language": "tr", "chapter_heading_regex": tr_hre, "effective_config": tr_eff}
        tr_ok = radar.scan_chapter_pair(
            chapter_id=1,
            source_text="第1章 城\n他来到伊斯坦布尔。",
            reader_text="Bölüm 1: Şehir\nİstanbul şehrine ulaştı.",
            raw0_text=None,
            profile=tr_prof,
            master_terms=[{"source": "伊斯坦布尔", "target": "istanbul", "target_lock": "ceo_lock", "decision_status": "approved"}],
            watchlist=[],
        )
        self.assertFalse(any(f["check"] == "locked_glossary_term_missing" for f in tr_ok))

        tr_inflected = radar.scan_chapter_pair(
            chapter_id=1,
            source_text="第1章 剑\n他拔出长剑。",
            reader_text="Bölüm 1: Kılıç\nEski kılıcını çekti.",
            raw0_text=None,
            profile=tr_prof,
            master_terms=[{"source": "长剑", "target": "Kılıç", "target_lock": "ceo_lock", "decision_status": "approved"}],
            watchlist=[],
        )
        locked_hits = [f for f in tr_inflected if f["check"] == "locked_glossary_term_missing"]
        self.assertEqual(len(locked_hits), 1)
        self.assertEqual(locked_hits[0]["severity"], "info")

    def test_05_epub3_rtl_arabic_16_toc_titles_and_diff_view_rtl(self) -> None:
        # All 16 target presets expose localized toc_title matching export.TOC_TITLE_BY_LANG
        for lang in TARGET_LANGS:
            pr = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / lang / "profile.json").read_text(encoding="utf-8"))
            self.assertEqual(pr["toc_title"], export.TOC_TITLE_BY_LANG[lang], f"TOC title mismatch for {lang}")

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            ws = troot / "ws"
            ws.mkdir()
            for rel in ("core", "presets"):
                shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
            (ws / "user_config").mkdir()
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "ar_demo", "--source-lang", "zh", "--target-lang", "ar", "--w3-lane", "agent_direct", "--publish-format", "epub"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "ar_demo", "--range", "1-1", "--session", "s1"]), 0)
            bd = ws / "novels" / "ar_demo" / "batches" / "C1_1"
            src_f = ws / "novels" / "ar_demo" / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src_f.write_text("第1章 港口\n细雨敲打着狭窄的窗户，港口沉睡在薄雾中。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "ar_demo", "--batch", "C1_1", "--source", str(src_f)]), 0)

            rdr_txt = "الفصل 1: الميناء الصامت\nانهمر المطر على النوافذ الضيقة في الميناء الهادئ.\n"
            raw0_f = bd / "staging" / "ar_raw0.txt"
            raw0_f.write_text(rdr_txt, encoding="utf-8")
            _deliver_w2_direct(ws, "ar_demo", "C1_1", "ar_d1", raw0_path=raw0_f)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "ar_demo", "--batch", "C1_1", "--raw0", str(raw0_f), "--delivery-id", "ar_d1"]), 0)
            self.assertEqual(radar.main(["--workspace", str(ws), "scan", "--novel", "ar_demo", "--batch", "C1_1", "--out", str(bd / "staging" / "radar.jsonl")]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "ar_demo", "--batch", "C1_1"]), 0)
            rdr_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "ar_demo", "--batch", "C1_1", "--chapters", "1-1", "--input-sha", rdr_sha]), 0)
            ledger_rows = [
                {
                    "operation_id": "op1", "pass_id": "p1", "chapter_id": 1, "state": "radar_done", "input_sha256": rdr_sha,
                    "coord_mode": "nonempty_index", "action": "radar", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "QA_LEDGER.jsonl", "action_status": "KEEP",
                    "review_mode": "RADAR", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                },
                {
                    "operation_id": "op2", "pass_id": "p1", "chapter_id": 1, "state": "semantic_reviewed", "input_sha256": rdr_sha,
                    "coord_mode": "nonempty_index", "action": "review", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "QA_LEDGER.jsonl", "action_status": "KEEP",
                    "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                },
                {
                    "operation_id": "op3", "pass_id": "sum", "chapter_id": None, "state": "summary", "input_sha256": rdr_sha,
                    "coord_mode": "nonempty_index", "action": "summary", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "QA_LEDGER.jsonl", "action_status": "SUMMARY",
                    "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                },
            ]
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in ledger_rows) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "ar_demo", "--batch", "C1_1"]), 0)

            exp_dir = bd / "exports" / "ar_v1"
            self.assertEqual(
                export.main(
                    [
                        "--workspace", str(ws), "w5-export", "--novel", "ar_demo", "--batch", "C1_1",
                        "--publish-range", "1-1", "--publish-format", "epub", "--reader-format", "epub",
                        "--out-dir", str(exp_dir),
                    ]
                ),
                0,
            )
            pub_epub = exp_dir / "PUBLISH.epub"
            full_epub = exp_dir / "FULL_Reader.epub"
            self.assertTrue(pub_epub.is_file() and full_epub.is_file())
            epub_bytes = pub_epub.read_bytes()
            export.verify_epub3_export_gate(epub_bytes, "ar", 1, expected_rtl=True)
            with zipfile.ZipFile(pub_epub, "r") as zf:
                opf = zf.read("OEBPS/content.opf").decode("utf-8")
                nav = zf.read("OEBPS/nav.xhtml").decode("utf-8")
                ch_files = [n for n in zf.namelist() if n.startswith("OEBPS/") and n.endswith(".xhtml") and n != "OEBPS/nav.xhtml"]
                self.assertEqual(len(ch_files), 1)
                ch_name = ch_files[0]
                ch1 = zf.read(ch_name).decode("utf-8")
            self.assertIn('page-progression-direction="rtl"', opf)
            self.assertIn("فهرس الفصول", nav)
            self.assertIn('dir="rtl"', nav)
            self.assertIn('dir="rtl"', ch1)
            self.assertIn('xml:lang="ar"', ch1)

            # Corrupt chapter dir="rtl" -> verify_epub3_export_gate MUST fail closed!
            import io
            bad_buf = io.BytesIO()
            with zipfile.ZipFile(pub_epub, "r") as zin, zipfile.ZipFile(bad_buf, "w") as zout:
                for item in zin.infolist():
                    data = zin.read(item)
                    if item.filename == ch_name:
                        data = data.replace(b'dir="rtl"', b'dir="ltr"')
                    zout.writestr(item, data)
            with self.assertRaises(c.UNTWError) as ctx_rtl:
                export.verify_epub3_export_gate(bad_buf.getvalue(), "ar", 1, expected_rtl=True)
            self.assertEqual(ctx_rtl.exception.code, "EPUB3_RTL_CHAPTER_MISSING")

            # Verify diff-view HTML emits lang='ar' and dir='rtl'
            diff_html = bd / "staging" / "ar_diff.html"
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-view", "--novel", "ar_demo", "--batch", "C1_1", "--chapters", "1-1", "--layout", "html", "--out", str(diff_html)]), 0)
            htxt = diff_html.read_text(encoding="utf-8")
            self.assertIn("lang='ar'", htxt)
            self.assertIn("dir='rtl'", htxt)

    def test_06_eight_script_consumer_pipeline_and_cross_script_latin_matrix(self) -> None:
        fixtures = vs.strict_json_loads((FIXTURES_DIR / "target_language_fixtures.json").read_text(encoding="utf-8"))["languages"]
        en_long = fixtures["en"]["clean_passage"]
        zh_src_body = (
            "细雨敲打着瞭望塔狭窄的窗棂，潮水正悄然漫过低处的石阶。"
            "林清站在木桌旁，低头端详着长老在黎明前留下的泛黄地图。"
        )
        # 1. Cross-script Latin negative control: long English prose MUST fail non-English Latin targets (D09)
        zh_hp = vs.strict_json_loads((REPO_ROOT / "presets" / "source_languages" / "zh" / "hygiene_patterns.json").read_text(encoding="utf-8"))
        for lang in LATIN_TARGETS:
            if lang == "en":
                continue
            pr = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / lang / "profile.json").read_text(encoding="utf-8"))
            ok_neg, diag_neg = integrity.verify_target_language_2stage(
                en_long,
                source_lang="zh",
                target_lang=lang,
                source_markers=zh_hp["detection_markers"],
                target_markers=pr["detection_markers"],
                master_terms=[],
            )
            self.assertFalse(ok_neg, f"[{lang}] Long English negative control was not rejected: {diag_neg}")
            self.assertEqual(diag_neg.get("reason"), "wrong_latin_target_language")

            # Short loanword/proper-noun snippet (<15 Latin tokens) MUST return INCONCLUSIVE
            ok_short, diag_short = integrity.verify_target_language_2stage(
                "Arthur Nova Terra.",
                source_lang="zh",
                target_lang=lang,
                source_markers=zh_hp["detection_markers"],
                target_markers=pr["detection_markers"],
                master_terms=[],
            )
            self.assertTrue(ok_short)
            self.assertEqual(diag_short.get("verdict"), "INCONCLUSIVE")

        # 2. Real-consumer init-novel -> w3-plan -> w3-next -> validate-w3-chunk -> merge -> intake-raw0 -> radar across 8 scripts
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            for rel in ("core", "presets"):
                shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
            (ws / "user_config").mkdir()

            sample_pairs = [
                ("zh", "vi", zh_src_body),
                ("zh", "en", zh_src_body),
                ("zh", "ar", zh_src_body),
                ("zh", "ru", zh_src_body),
                ("zh", "th", zh_src_body),
                ("zh", "hi", zh_src_body),
                ("ja", "en", "細雨打つ狭い窓辺で、彼は古い地図を静かに見下ろした。"),
                ("ko", "vi", "가는 비가 좁은 창문을 두드리며 조용히 항구를 적셨다."),
            ]
            src_h_sample = {"zh": "第12章 港口", "ja": "第12話 港", "ko": "12화: 항구"}
            for idx, (slang, tlang, sbody) in enumerate(sample_pairs, start=1):
                nid = f"p8_{slang}_{tlang}_{idx}"
                self.assertEqual(
                    batch.main(["--workspace", str(ws), "init-novel", "--novel", nid, "--source-lang", slang, "--target-lang", tlang, "--w3-lane", "agent_direct"]),
                    0,
                )
                self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", nid, "--range", "12-12", "--session", "s1"]), 0)
                nd = ws / "novels" / nid
                bd = nd / "batches" / "C12_12"
                src_f = nd / "SOURCE" / "ORIGINAL" / "ch12.txt"
                src_f.write_text(f"{src_h_sample[slang]}\n{sbody}\n", encoding="utf-8")
                self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", nid, "--batch", "C12_12", "--source", str(src_f)]), 0)
                _deliver_w2_direct(ws, nid, "C12_12", f"d_{idx}")
                self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", nid, "--batch", "C12_12", "--chunk-size", "1"]), 0)
                self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", nid, "--batch", "C12_12"]), 0)
                dst_h = fixtures[tlang]["heading_samples"][0]["line"]
                dst_clean = "\n".join(fixtures[tlang]["clean_passage"].splitlines()[1:])
                (bd / "staging" / "w3_chunks" / "chunk_001_1.txt").write_text(f"{dst_h}\n{dst_clean}\n", encoding="utf-8")
                self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", nid, "--batch", "C12_12", "--chunk", "chunk_001", "--attempt-id", "1"]), 0)
                self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", nid, "--batch", "C12_12"]), 0)
                self.assertEqual(
                    integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", nid, "--batch", "C12_12", "--raw0", str(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt"), "--delivery-id", f"d_{idx}"]),
                    0,
                )
                self.assertEqual(radar.main(["--workspace", str(ws), "scan", "--novel", nid, "--batch", "C12_12", "--out", str(bd / "staging" / "radar.jsonl")]), 0)
                rad_rows = [json.loads(x) for x in (bd / "staging" / "radar.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
                non_info = [r for r in rad_rows if r.get("severity") != "info"]
                self.assertEqual(non_info, [], f"[{slang}->{tlang}] Unexpected real-consumer radar findings: {non_info}")


if __name__ == "__main__":
    unittest.main()

"""Tests for UNTW v2.1 Direct projection, multilingual guidance, Branch C, Cast, Ruby & CAST_RELATIONS."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import batch, integrity
from core.workflow.helpers.terms import (
    active_projected_terms,
    always_inject_cast_gender_block,
    build_cast_block,
    build_target_language_guidance,
    compact_term,
    contextual_notes,
    reading_note,
    relations_for,
    scene_readable_terms,
    term_matches_in_text,
)
from core.workflow.tests import validate_schemas as vs


def _ws(tmp_root: Path) -> Path:
    ws = tmp_root / "ws"
    ws.mkdir()
    shutil.copytree(REPO_ROOT / "core", ws / "core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(REPO_ROOT / "presets", ws / "presets")
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir()
    return ws


def _load_target_preset(lang_base: str) -> dict[str, Any]:
    path = REPO_ROOT / "presets" / "target_languages" / lang_base / "profile.json"
    return vs.strict_json_loads(path.read_text(encoding="utf-8"))


def _make_profile(
    source_lang: str,
    target_lang: str,
    *,
    ruby_policy: str = "keep_paren",
    profanity_override: dict[str, Any] | None = None,
    use_legacy_magnitude_key: bool = False,
) -> dict[str, Any]:
    dst_base = target_lang.split("-", 1)[0].lower()
    preset = _load_target_preset(dst_base)
    eff: dict[str, Any] = {
        "seeded_from": {
            "source_language": source_lang,
            "target_language": target_lang,
            "primary_genre": "generic_prose",
            "secondary_mixins": [],
        },
        "source_density_factor": 0.6,
        "target_density_factor": float(preset["density_factor"]),
        "target_inflected": bool(preset["inflected"]),
        "target_rtl": bool(preset["rtl"]),
        "target_word_spaced": bool(preset["word_spaced"]),
        "min_ratio_chars": int(preset["min_ratio_chars"]),
        "source_detection_markers": {"script": "latin", "stopwords": []},
        "target_detection_markers": dict(preset["detection_markers"]),
        "encoding_fallbacks": ["utf-8-sig", "utf-8"],
        "punctuation_policy": dict(preset["punctuation_policy"]),
        "capitalization_policy": dict(preset["capitalization_policy"]),
        "proper_noun_strategy_by_source": dict(preset["proper_noun_strategy_by_source"]),
        "profanity_policy": dict(preset["profanity_policy"]),
        "requires_pairwise_pronoun_matrix": bool(preset.get("requires_pairwise_pronoun_matrix", False)),
        "hygiene_patterns": {"heading_regex": "^Chapter\\s+\\d+", "noise_line_patterns": []},
    }
    if use_legacy_magnitude_key:
        eff["target_magnitude_false_friends"] = dict(preset["magnitude_false_friends"])
    else:
        eff["magnitude_false_friends"] = dict(preset["magnitude_false_friends"])

    profile: dict[str, Any] = {
        "schema_version": 1,
        "novel_id": f"demo_{source_lang}_{target_lang}".replace("-", "_"),
        "display_title": "Projected Guidance Demo",
        "source_language": source_lang,
        "target_language": target_lang,
        "ruby_policy": ruby_policy,
        "preserve_fullwidth_lenticular_brackets": False,
        "effective_config": eff,
    }
    if profanity_override is not None:
        profile["profanity_policy"] = profanity_override
    return profile


def _make_term(
    cid: str,
    src: str,
    dst: str,
    *,
    variants: list[str] | None = None,
    category: str = "character.lead",
    gender: str = "male",
    status: str = "approved",
    scope: str = "global",
    lock: str = "open",
    senses: list[dict[str, str]] | None = None,
    guards: list[str] | None = None,
    scene: str = "",
    remark: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    term: dict[str, Any] = {
        "canonical_id": cid,
        "source": src,
        "source_variants": variants,
        "target": dst,
        "senses": senses or [{"sense_id": "s1", "meaning": dst, "usage_type": "proper_noun"}],
        "category": category,
        "subcategory": "",
        "gender": gender,
        "scope": scope,
        "authority_tier": "ceo_locked" if lock == "ceo_lock" else "approved",
        "target_lock": lock,
        "decision_status": status,
        "owner": "JOB2_TERMINOLOGY",
        "first_use": 1,
        "occurrences_by_batch": {},
        "witness": "",
        "source_context_short": scene,
        "negative_guards": list(guards or []),
        "deprecated_targets": [],
        "source_version": "v1",
        "provenance": "test",
        "version": 1,
        "change_history": [],
        "remark": remark,
    }
    if extra:
        term.update(extra)
    return term


class TestProjectedGuidanceAndAdapters(unittest.TestCase):
    def test_frozen_magnitude_key_precedence(self):
        from core.workflow.helpers.terms import magnitude_config
        old = {"wan_false_friends": ["nghìn", "ngàn", "triệu"]}
        new = {"yi_false_friends": ["ty", "tỷ"]}
        for cfg, expected in (
            ({}, None),
            ({"target_magnitude_false_friends": old}, {"wan_false_friends": ["triệu"]}),
            ({"magnitude_false_friends": new}, {"yi_false_friends": ["tỷ"]}),
            ({"magnitude_false_friends": new, "target_magnitude_false_friends": old},
             {"yi_false_friends": ["tỷ"]}),
        ):
            before = json.dumps(cfg)
            self.assertEqual(magnitude_config(cfg, "vi"), expected)
            self.assertEqual(json.dumps(cfg), before)

    def test_resolved_guides_and_workspace_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp).resolve())
            profile = dict(source_language="en-GB", target_language="vi-VN", primary_genre="generic_prose")
            warnings = []
            paths = batch.resolve_guide_paths(ws, profile, warnings)
            self.assertEqual(warnings, [])
            self.assertEqual(Path(paths[0]), ws / "presets/source_languages/en/qa_guide.md")
            self.assertEqual(Path(paths[1]), ws / "presets/target_languages/vi/style_guide.md")
            fallback = batch.resolve_guide_paths(ws, dict(profile, source_language="fi"), warnings)
            self.assertIn("_template", Path(fallback[0]).parts)
            custom = ws / "user_config/presets/source_languages/en-GB/qa_guide.md"
            custom.parent.mkdir(parents=True)
            custom.write_text("local", encoding="utf8")
            self.assertEqual(Path(batch.resolve_guide_paths(ws, profile, warnings)[0]), custom)
            with patch.object(batch, "_resolve_lang_preset_dir", return_value=(ws / "novels", "tracked", "en")):
                with self.assertRaises(batch.cm.UNTWError):
                    batch.resolve_guide_paths(ws, profile, warnings)

    def test_live_target_presets_make_valid_direct_briefs(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp).resolve())
            targets = sorted(p.parent.name for p in (ws/"presets/target_languages").glob("*/profile.json")
                             if p.parent.name != "_template")
            self.assertEqual(len(targets), 16)
            for dst in targets:
                with self.subTest(dst=dst):
                    name = "matrix_" + dst
                    src = "ja" if dst == "ko" else "ko"
                    rc, info, _ = batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", name,
                                                  "--source-lang", src, "--target-lang", dst])
                    self.assertEqual(rc, 0, info)
                    nd = ws/"novels"/name
                    book = json.loads((nd/"NOVEL_PROFILE.json").read_text("utf8"))
                    eff = book["effective_config"]
                    self.assertEqual(vs.validate_document("NOVEL_PROFILE", book), [])
                    expected = dst not in {"zh", "en"}
                    self.assertIs(eff.get("requires_pairwise_pronoun_matrix"), expected)
                    inputs = batch._direct_pack(nd, nd/"batches"/"C1_1", book,
                                                {"w4_watchlist": [], "active_chapters": [1]},
                                                {1: SimpleNamespace(raw_bytes=b"text")}, {"chapters": [1]},
                                                master={"terms": []})
                    self.assertIn(build_target_language_guidance(book), inputs["style"])
                    self.assertEqual("Pronoun & address discipline:" in inputs["style"], expected)
                    if dst == "vi":
                        self.assertIn("verified_western_for_rofan", inputs["style"])
                        self.assertNotIn("nghìn, ngàn, triệu", inputs["style"])
                    eff["requires_pairwise_pronoun_matrix"] = "yes"
                    self.assertTrue(vs.validate_document("NOVEL_PROFILE", book))
                    del eff["requires_pairwise_pronoun_matrix"]
                    self.assertEqual(vs.validate_document("NOVEL_PROFILE", book), [])
                    self.assertNotIn("Pronoun & address discipline:", build_target_language_guidance(book))

    def test_word_boundaries_script_safety_and_null_variants(self) -> None:
        # Latin boundaries: Art must NOT match Artist; Manmon must NOT match Akmanmon/AkManmon
        self.assertFalse(term_matches_in_text("Art", "The Artist entered the hall."))
        self.assertTrue(term_matches_in_text("Art", "Art's sword shone; Art bowed."))
        self.assertFalse(term_matches_in_text("Manmon", "Akmanmon and AkManmon stood guard."))
        self.assertTrue(term_matches_in_text("Manmon", "Manmon stepped forward."))
        # Exact case and no NFKC folding
        self.assertFalse(term_matches_in_text("art", "Art stepped forward."))
        self.assertFalse(term_matches_in_text("ＡＩ", "AI system online."))
        # Mixed CJK + Latin/digits remain matchable
        self.assertTrue(term_matches_in_text("AI", "老魔与林风来到AI塔。"))
        self.assertTrue(term_matches_in_text("角色095", "角色095和角色098走进大殿。"))
        self.assertFalse(term_matches_in_text("角色095", "角色0950走进大殿。"))
        # Cyrillic and Arabic boundaries
        self.assertFalse(term_matches_in_text("Арт", "Артист вышел на сцену."))
        self.assertTrue(term_matches_in_text("Арт", "Арт вышел на сцену."))
        self.assertFalse(term_matches_in_text("فن", "فنان مشهور"))
        self.assertTrue(term_matches_in_text("فن", "هذا فن جميل"))
        # Korean agglutinative particles remain matchable
        self.assertTrue(term_matches_in_text("김독자", "김독자는 화산파로 향했다."))
        self.assertTrue(term_matches_in_text("화산파", "김독자는 화산파로 향했다."))

        # Null source_variants never crash active_projected_terms or build_cast_block
        terms = [
            _make_term("T_ART", "Art", "Art", variants=None, gender="male"),
            _make_term("T_MAN", "Manmon", "Manmon", variants=None, gender="male"),
            _make_term("T_AK", "Akmanmon", "Akmanmon", variants=None, gender="male"),
        ]
        src = "The Artist met Akmanmon in the courtyard."
        projected = active_projected_terms(terms, source_text=src)
        self.assertEqual([t["canonical_id"] for t in projected], ["T_AK"])
        cast_md = build_cast_block(terms, source_text=src)
        self.assertIn("Akmanmon (Akmanmon): male", cast_md)
        self.assertNotIn("Manmon (Manmon)", cast_md)
        self.assertNotIn("Art (Art)", cast_md)

    def test_cast_block_keeps_unknown_gender_branch_c_and_no_silent_drop(self) -> None:
        # Tiêu (Branch C + unknown gender) must NOT be dropped; >80 speakers preserved by build_cast_block
        t_tieu = _make_term(
            "C_TIEU",
            "肖",
            "Tiêu",
            variants=["老肖"],
            category="character.side",
            gender="unknown",
            status="branch_c_watchlist",
            extra={"nicknames": ["Lão Tiêu"], "pronouns": "A->B: huynh / đệ"},
        )
        many_chars = [
            _make_term(f"C{i:03d}", f"角色{i:03d}", f"Nhân Vật {i}", gender="male" if i % 2 else "female")
            for i in range(1, 91)
        ]
        all_terms = [t_tieu, *many_chars]
        src = "肖笑了笑。\n" + "".join(f"角色{i:03d}开口。" for i in range(1, 91))

        # Default build_cast_block has NO 80-item truncation -> all 91 speakers kept
        full_cast = build_cast_block(all_terms, source_text=src)
        bullets = [ln for ln in full_cast.splitlines() if ln.startswith("- ")]
        self.assertEqual(len(bullets), 91)
        self.assertIn("Tiêu (肖): unknown", full_cast)
        self.assertIn("aliases: 老肖", full_cast)
        self.assertIn("nicknames: Lão Tiêu", full_cast)
        self.assertIn("pronouns: A->B: huynh / đệ", full_cast)
        self.assertIn("context-only (do not force-replace)", full_cast)

        # Explicit app cap via always_inject_cast_gender_block(limit=80) keeps 80 bullets + overflow note
        capped_cast = always_inject_cast_gender_block(all_terms, limit=80, source_text=src)
        capped_bullets = [ln for ln in capped_cast.splitlines() if ln.startswith("- ")]
        self.assertEqual(len(capped_bullets), 80)
        self.assertIn("11 additional speaker(s) exceeded app cap (80)", capped_cast)

    def test_multilingual_target_language_guidance_no_vi_projection_leak(self) -> None:
        # 1. ja -> en (with ruby_policy)
        ja_en = _make_profile("ja", "en", ruby_policy="preserve_dual_warning")
        g_ja_en = build_target_language_guidance(ja_en)
        self.assertIn("Language pair: ja -> en.", g_ja_en)
        self.assertIn("hepburn_romanization", g_ja_en)
        self.assertIn("billion, billions", g_ja_en)
        self.assertIn("ten thousand", g_ja_en)
        self.assertIn("Capitalization policy:", g_ja_en)
        self.assertIn("Ruby/furigana policy (preserve_dual_warning):", g_ja_en)
        self.assertIn("Profanity policy: strategy=equivalent_intensity", g_ja_en)
        # Must NEVER impose VI, RTL, or inflected conventions on ja -> en
        for forbidden in ("sino_vietnamese", "tỷ", "vạn", "trăm triệu", "dir=rtl", "Inflected target language"):
            self.assertNotIn(forbidden, g_ja_en)

        # 2. ko -> zh-Hant (BCP47 script subtag preserved, caseless, no myriad false friends, no JA ruby)
        ko_zht = _make_profile("ko", "zh-Hant", ruby_policy="keep_paren")
        g_ko_zht = build_target_language_guidance(ko_zht)
        self.assertIn("Language pair: ko -> zh-Hant.", g_ko_zht)
        self.assertIn("Traditional Chinese", g_ko_zht)
        self.assertIn("restore_verified_hanja_or_transliterate", g_ko_zht)
        self.assertNotIn("Capitalization policy:", g_ko_zht)
        self.assertNotIn("Magnitude check", g_ko_zht)
        self.assertNotIn("Ruby/furigana policy", g_ko_zht)
        self.assertNotIn("sino_vietnamese", g_ko_zht)
        self.assertNotIn("dir=rtl", g_ko_zht)

        # 3. zh -> vi (authentic VI conventions + legacy target_magnitude_false_friends fallback + profanity override)
        zh_vi = _make_profile(
            "zh",
            "vi",
            profanity_override={"enabled": True, "strategy": "euphemism_or_pun", "safe_compounds": ["ngồi phịch"]},
            use_legacy_magnitude_key=True,
        )
        g_zh_vi = build_target_language_guidance(zh_vi)
        self.assertIn("Language pair: zh -> vi.", g_zh_vi)
        self.assertIn("sino_vietnamese", g_zh_vi)
        self.assertIn("tỷ, tỉ", g_zh_vi)
        self.assertNotIn("tỷ, tỉ, ty", g_zh_vi)
        self.assertIn("vạn", g_zh_vi)
        self.assertIn("Pronoun & address discipline:", g_zh_vi)
        self.assertIn("strategy=euphemism_or_pun", g_zh_vi)
        self.assertNotIn("Ruby/furigana policy", g_zh_vi)
        self.assertNotIn("Inflected target language", g_zh_vi)
        self.assertNotIn("dir=rtl", g_zh_vi)

        # 4. Inflected targets: zh -> ru, ja -> de, zh -> fr
        g_ru = build_target_language_guidance(_make_profile("zh", "ru"))
        self.assertIn("Inflected target language:", g_ru)
        self.assertIn("palladius_cyrillic_standard", g_ru)
        self.assertIn("миллиард", g_ru)
        self.assertNotIn("sino_vietnamese", g_ru)

        g_de = build_target_language_guidance(_make_profile("ja", "de", ruby_policy="keep_paren"))
        self.assertIn("Inflected target language:", g_de)
        self.assertIn("„...“", g_de)
        self.assertIn("without forced lowercasing", g_de)
        self.assertIn("Ruby/furigana policy (keep_paren):", g_de)

        g_fr = build_target_language_guidance(_make_profile("zh", "fr"))
        self.assertIn("Inflected target language:", g_fr)
        self.assertIn("non-breaking spaces", g_fr)
        self.assertIn("«...»", g_fr)

        # 5. RTL target: zh -> ar (RTL + inflected + caseless + Arabic phonetic pinyin + Arabic magnitude)
        g_ar = build_target_language_guidance(_make_profile("zh", "ar"))
        self.assertIn("Language pair: zh -> ar.", g_ar)
        self.assertIn("RTL target language (dir=rtl):", g_ar)
        self.assertIn("Inflected target language:", g_ar)
        self.assertIn("arabic_phonetic_pinyin", g_ar)
        self.assertIn("مليار", g_ar)
        self.assertNotIn("Capitalization policy:", g_ar)
        self.assertNotIn("sino_vietnamese", g_ar)

    def test_direct_pack_projects_guidance_branch_c_and_cast_without_brief_file(self) -> None:
        """Direct v2.1 pack projects CANON + language guidance in brief_<sha>.md and Branch C/senses in input.md."""
        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp).resolve())
            prefix = ["--workspace", str(ws)]
            flags = ["--novel", "zh_vi_direct", "--batch", "C1_1"]
            self.assertEqual(batch.main([*prefix, "init-novel", "--novel", "zh_vi_direct", "--source-lang", "zh", "--target-lang", "vi"]), 0)
            self.assertEqual(batch.main([*prefix, "start", "--novel", "zh_vi_direct", "--range", "1-1"]), 0)
            nd = ws / "novels" / "zh_vi_direct"
            bd = nd / "batches" / "C1_1"
            (nd / "CANON_STYLE.md").write_text("# Canon Style\n- Giữ nhịp đối thoại gọn, tự nhiên.\n", encoding="utf-8")
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src_text = "第1章 酒馆\n风少与肖在窗边低语，画廊里的Artist抬头看了一眼。\n"
            src.write_text(src_text, encoding="utf-8", newline="\n")
            self.assertEqual(batch.main([*prefix, "check-source", *flags, "--source", str(src), "--build-map"]), 0)

            master_path = nd / "MASTER_GLOSSARY.json"
            mg = json.loads(master_path.read_text(encoding="utf-8"))
            mg["terms"] = [
                {
                    "canonical_id": "T1",
                    "source": "林风",
                    "source_variants": ["风少"],
                    "target": "Lâm Phong",
                    "category": "character.lead",
                    "gender": "male",
                    "decision_status": "approved",
                    "locked": True,
                    "voice": "với khách: tại hạ / các hạ",
                    "usage_note": "giữ xưng hô công khai trước khi khách rời đi",
                    "remark": "Phong Thiếu · không dùng trong câu tục ngữ",
                },
                {
                    "canonical_id": "T2",
                    "source": "肖",
                    "target": "Tiêu",
                    "category": "character.side",
                    "decision_status": "branch_c_watchlist",
                    "usage_note": "chỉ dịch họ Tiêu khi gọi tên ở tửu quán",
                    "senses": [
                        {"sense_id": "s1", "meaning": "họ Tiêu (nhân vật)", "usage_type": "proper_noun"},
                        {"sense_id": "s2", "meaning": "giống (nghĩa thường)", "usage_type": "ordinary_word"},
                    ],
                    "negative_guards": ["không thay khi mang nghĩa giống/hệt"],
                },
                {
                    "canonical_id": "T3",
                    "source": "Art",
                    "target": "Art",
                    "category": "character.side",
                    "gender": "male",
                    "decision_status": "approved",
                },
            ]
            master_path.write_text(json.dumps(mg, ensure_ascii=False, indent=2), encoding="utf-8")

            self.assertEqual(integrity.main([*prefix, "verify-w2-delivery", *flags]), 0)
            self.assertFalse(list((bd / "deliveries").glob("**/W3_DIRECT_BRIEF.md")))

            args = [*prefix, "w3-next", *flags, "--chapters", "1", "--chunk-id", "c1"]
            state_path = bd / "BATCH_STATE.json"
            before = state_path.read_bytes()
            with patch.object(batch, "_resolve_lang_preset_dir", return_value=(ws.parent, "tracked", "zh")):
                with self.assertRaises(batch.cm.UNTWError):
                    batch._dispatch(args)
            self.assertEqual(before, state_path.read_bytes())
            self.assertFalse((bd / "staging/w3_chunks").exists())
            rc, preview, _ = batch._dispatch([*args, "--check-only"])
            self.assertEqual(rc, 0, preview)
            rc, pack, _ = batch._dispatch(args)
            self.assertEqual(rc, 0, pack)
            brief_txt = Path(pack["prefix"]).read_text(encoding="utf-8")
            input_txt = Path(pack["pack"]).read_text(encoding="utf-8")

            rc, resumed, _ = batch._dispatch([*prefix, "--json", "resume", *flags])
            self.assertEqual(rc, 0, resumed)
            self.assertEqual(preview["guide_paths"], pack["guide_paths"])
            self.assertEqual(resumed["guide_paths"], pack["guide_paths"])
            self.assertTrue(any(p.endswith("style_guide.md") for p in pack["guide_paths"]))
            self.assertNotIn("guide_paths", brief_txt + input_txt)
            def issued_hash():
                return json.loads(state_path.read_text(encoding="utf8"))["w3_chunks"][0]["input_sha"]
            original_hash = issued_hash()
            override = ws / "user_config/presets/source_languages/zh/qa_guide.md"
            override.parent.mkdir(parents=True)
            override.write_text("local", encoding="utf8")
            rc, again, _ = batch._dispatch([*args, "--reissue"])
            self.assertEqual(rc, 0, again)
            self.assertEqual(Path(again["guide_paths"][0]), override)
            self.assertEqual(issued_hash(), original_hash)
            self.assertIn("Pronoun & address discipline:", brief_txt)
            # Shared brief carries CANON + authentic zh->vi guidance
            self.assertIn("Giữ nhịp đối thoại gọn, tự nhiên.", brief_txt)
            self.assertIn("Language pair: zh -> vi.", brief_txt)
            self.assertIn("sino_vietnamese", brief_txt)
            self.assertNotIn("Ruby/furigana policy", brief_txt)

            # Scene glossary carries Branch C, senses, guards, voice, usage_note, and omits substring ghost Art
            self.assertIn("branch_c_watchlist", input_txt)
            self.assertIn("Tiêu", input_txt)
            self.assertIn("giống (nghĩa thường)", input_txt)
            self.assertIn("không thay khi mang nghĩa giống/hệt", input_txt)
            self.assertIn("chỉ dịch họ Tiêu khi gọi tên ở tửu quán", input_txt)
            self.assertIn("Phong Thiếu", input_txt)
            self.assertIn("tại hạ / các hạ", input_txt)
            self.assertIn("giữ xưng hô công khai trước khi khách rời đi", input_txt)
            self.assertIn("CEO_LOCK", input_txt)
            self.assertNotIn("Art → Art", input_txt)

            # Cast block carries unknown-gender Branch C Tiêu and excludes Art
            cast_md = build_cast_block(mg["terms"], source_text=src_text)
            self.assertIn("Tiêu (肖): unknown", cast_md)
            self.assertNotIn("Art (Art)", cast_md)

    def test_ja_en_ruby_branch_c_projection_and_direct_pack(self) -> None:
        """Direct projection preserves JA ruby lookup, Branch C contextual notes, cast gender, and ja->en guidance."""
        profile = _make_profile("ja", "en", ruby_policy="keep_paren")
        t_a = _make_term(
            "T_A",
            "黒崎",
            "Kurosaki",
            variants=["クロ"],
            gender="male",
            lock="ceo_lock",
            scene="public address uses Kurosaki-san",
            extra={"nicknames": ["Kuro"], "pronouns": "I/you informal with allies"},
        )
        t_ruby = _make_term("T_R", "怪物", "Monster", variants=None, category="term.general", gender="not_applicable")
        t_c = _make_term(
            "T_C",
            "影",
            "Shadow",
            variants=None,
            category="character.side",
            gender="unknown",
            status="branch_c_watchlist",
            senses=[
                {"sense_id": "s1", "meaning": "codename Shadow", "usage_type": "proper_noun"},
                {"sense_id": "s2", "meaning": "ordinary shadow", "usage_type": "ordinary_word"},
            ],
            guards=["ordinary shadow cast on the floor"],
            scene="codename only during guild meeting",
        )
        t_art = _make_term("T_ART", "Art", "Art", variants=None, gender="male")
        src_text = "第1話 闇\nクロは｜怪物《ともだち》と影を見つめ、Artistの絵を手に取った。\n"
        all_terms = [t_a, t_ruby, t_c, t_art]

        # Flat active projection excludes Branch C and substring ghost Art, matches alias クロ and ruby base 怪物
        flat = active_projected_terms(all_terms, source_text=src_text)
        self.assertEqual({t["canonical_id"] for t in flat}, {"T_A", "T_R"})

        # Scene readable + contextual_notes keep Branch C, nicknames, pronouns, guards, scene cues
        readable = scene_readable_terms(all_terms, source_text=src_text)
        self.assertEqual({t["canonical_id"] for t in readable}, {"T_A", "T_R", "T_C"})
        notes_text = "\n".join(contextual_notes(readable))
        self.assertIn("影 → Shadow", notes_text)
        self.assertIn("Branch C (context-only, do not force-replace", notes_text)
        self.assertIn("Kuro", notes_text)
        self.assertIn("I/you informal with allies", notes_text)
        self.assertIn("ordinary shadow cast on the floor", notes_text)
        self.assertNotIn("Art → Art", notes_text)

        # Guidance carries ja->en ruby policy without VI leakage
        guidance = build_target_language_guidance(profile)
        self.assertIn("hepburn_romanization", guidance)
        self.assertIn("Ruby/furigana policy (keep_paren):", guidance)
        self.assertNotIn("sino_vietnamese", guidance)

        # Cast block carries Kurosaki and unknown-gender Branch C Shadow, without Art
        cast_text = build_cast_block(all_terms, source_text=src_text)
        self.assertIn("Kurosaki (黒崎): male", cast_text)
        self.assertIn("Shadow (影): unknown", cast_text)
        self.assertNotIn("Art (Art)", cast_text)

        # Scene window rows preserve Branch C and ruby match without false substring Art
        rows, hits, _ = batch._window_glossary(all_terms, [{"term_source": "影", "branch": "C"}], src_text)
        self.assertEqual(hits, 3)
        joined = "\n".join(rows)
        self.assertIn("Monster", joined)
        self.assertIn("only in the intended sense → Shadow", joined)
        self.assertNotIn("Art → Art", joined)

    def test_scene_readable_terms_separates_reading_from_flat_projection(self) -> None:
        terms = [
            _make_term("T1", "화산파", "華山派", variants=None, category="organization.sect", gender="not_applicable"),
            _make_term("T2", "검", "劍", variants=None, category="item.weapon", gender="not_applicable", status="branch_c_watchlist"),
            _make_term("T3", "구식", "舊式", variants=None, category="term.general", gender="not_applicable", status="deprecated"),
        ]
        src = "김독자는 화산파의 검을 들었다."
        flat = active_projected_terms(terms, source_text=src)
        readable = scene_readable_terms(terms, source_text=src)
        self.assertEqual([t["canonical_id"] for t in flat], ["T1"])
        self.assertEqual([t["canonical_id"] for t in readable], ["T1", "T2"])
        notes = list(contextual_notes(readable))
        self.assertTrue(any("검 → 劍" in n and "Branch C" in n for n in notes), notes)

    def test_direct_preserves_bcp47_and_null_variants(self) -> None:
        """Direct projection and guidance preserve BCP-47 subtags (ko -> zh-Hant) and handle null source_variants."""
        profile = _make_profile("ko", "zh-Hant")
        terms = [_make_term("T1", "화산파", "華山派", variants=None, category="organization.sect", gender="not_applicable")]
        src_text = "1화: 시작\n김독자는 검을 고쳐 쥐고 안개가 자욱한 화산파로 천천히 향했다.\n"
        guidance = build_target_language_guidance(profile)
        self.assertIn("Language pair: ko -> zh-Hant.", guidance)
        self.assertIn("Traditional Chinese", guidance)
        rows, hits, _ = batch._window_glossary(terms, [], src_text)
        self.assertEqual(hits, 1)
        self.assertIn("화산파 → 華山派", rows[0])

        with tempfile.TemporaryDirectory() as tmp:
            ws = _ws(Path(tmp).resolve())
            prefix = ["--workspace", str(ws)]
            flags = ["--novel", "ko_zht", "--batch", "C1_1"]
            self.assertEqual(batch.main([*prefix, "init-novel", "--novel", "ko_zht", "--source-lang", "ko", "--target-lang", "zh-Hant"]), 0)
            self.assertEqual(batch.main([*prefix, "start", "--novel", "ko_zht", "--range", "1-1"]), 0)
            nd = ws / "novels" / "ko_zht"
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src.write_text(src_text, encoding="utf-8", newline="\n")
            self.assertEqual(batch.main([*prefix, "check-source", *flags, "--source", str(src), "--build-map"]), 0)
            self.assertEqual(integrity.main([*prefix, "verify-w2-delivery", *flags]), 0)
            args = [*prefix, "w3-next", *flags, "--chapters", "1", "--chunk-id", "c1"]
            rc, preview, _ = batch._dispatch([*args, "--check-only"])
            self.assertEqual(rc, 0, preview)
            rc, pack, _ = batch._dispatch(args)
            self.assertEqual(rc, 0, pack)
            brief_txt = Path(pack["prefix"]).read_text(encoding="utf-8")
            self.assertIn("Language pair: ko -> zh-Hant.", brief_txt)
            self.assertIn("Traditional Chinese", brief_txt)

    def test_v2_direct_pack_relations_uses_and_audit_stripping(self) -> None:
        """Direct v2.1 pack projects chapter-scoped uses, CAST_RELATIONS (size-independent), Branch B/C, and strips pure audit stamps."""
        with tempfile.TemporaryDirectory() as temp:
            ws = _ws(Path(temp).resolve())
            prefix = ["--workspace", str(ws)]
            flags = ["--novel", "v2_direct", "--batch", "C1_2"]
            self.assertEqual(batch.main([*prefix, "init-novel", "--novel", "v2_direct", "--source-lang", "zh", "--target-lang", "en"]), 0)
            self.assertEqual(batch.main([*prefix, "start", "--novel", "v2_direct", "--range", "1-2"]), 0)
            nd = ws / "novels" / "v2_direct"
            (nd / "CANON_STYLE.md").write_text("# Canon\n- Never omit dialogue.\n", encoding="utf-8")
            src = nd / "SOURCE" / "ORIGINAL" / "book.txt"
            src.write_bytes("第1章 雪\n星卫望向林中。\n第2章 月\n星卫对雪说话，风起。\n".encode())
            self.assertEqual(batch.main([*prefix, "check-source", *flags, "--source", str(src), "--build-map"]), 0)

            row = dict(category="title.rank", decision_status="approved")
            master = dict(
                schema_version=2,
                novel_id="v2_direct",
                updated_at="2026-12-26T00:00:00Z",
                terms=[
                    dict(
                        row,
                        canonical_id="T1",
                        source="星守",
                        source_variants=["星卫"],
                        target="Warden",
                        gender="female",
                        voice="Measured and dry",
                        locked=True,
                        remark="Keep rank formal | QA PASS W2 C1-2 2026-12-20",
                    ),
                    dict(
                        row,
                        canonical_id="T2",
                        source="雪",
                        target="Snow",
                        decision_status="branch_b_watchlist",
                        usage_note="Only for the courier",
                        gender="neutral",
                    ),
                    dict(
                        row,
                        canonical_id="T3",
                        source="林",
                        target="Lin",
                        decision_status="branch_c_watchlist",
                        usage_note="Family name only",
                    ),
                    dict(
                        row,
                        canonical_id="T4",
                        source="月",
                        target="Moon",
                        scope="chapter",
                        uses=[dict(from_chapter=2, through_chapter=2, target="Moon")],
                        remark="C2–2 → Moon",
                    ),
                    dict(row, canonical_id="T5", source="风", target="Wind", usage_note="A safehouse"),
                    dict(row, canonical_id="T6", source="风", target="Feng", usage_note="A surname"),
                ],
            )
            cast_doc = {
                "schema_version": 1,
                "novel_id": "v2_direct",
                "relations": [
                    {
                        "id": "R1",
                        "from": {"ids": ["T1"]},
                        "to": {"ids": ["T2"]},
                        "from_ch": 2,
                        "through_ch": None,
                        "self": "I",
                        "call": "Captain",
                    },
                    {
                        "id": "R_OFF",
                        "from": {"triggers": ["AbsentSpeaker"]},
                        "to": {"triggers": ["AbsentListener"]},
                        "from_ch": 1,
                        "through_ch": None,
                        "self": "I",
                        "call": "Stranger",
                    },
                ],
            }
            (nd / "MASTER_GLOSSARY.json").write_text(json.dumps(master, ensure_ascii=False, indent=2), encoding="utf-8")
            (nd / "CAST_RELATIONS.json").write_text(json.dumps(cast_doc, ensure_ascii=False, indent=2), encoding="utf-8")

            self.assertEqual(integrity.main([*prefix, "verify-w2-delivery", *flags]), 0)

            # Chapter 1 pack: T1, T2, T3 present; T4 (ch2-only) and R1 (from_ch=2) absent; pure audit stamp stripped while condition kept
            rc1, p1, _ = batch._dispatch([*prefix, "w3-next", *flags, "--chapters", "1", "--chunk-id", "c1"])
            self.assertEqual(rc1, 0, p1)
            txt1 = Path(p1["pack"]).read_text(encoding="utf-8")
            brief1 = Path(p1["prefix"]).read_text(encoding="utf-8")
            self.assertIn("Never omit dialogue.", brief1)
            for clue in ("Warden", "Measured and dry", "CEO_LOCK", "Keep rank formal", "Only for the courier", "Family name only"):
                self.assertIn(clue, txt1)
            self.assertNotIn("QA PASS W2", txt1)
            self.assertNotIn("C2–2", txt1)
            self.assertNotIn('CAST R1 C2–*', txt1)
            self.assertNotIn('CAST R_OFF ', txt1)

            # Chapter 2 pack: T4, T5/T6 disambiguation, and R1 relation present
            rc2, p2, _ = batch._dispatch([*prefix, "w3-next", *flags, "--chapters", "2", "--chunk-id", "c2"])
            self.assertEqual(rc2, 0, p2)
            txt2 = Path(p2["pack"]).read_text(encoding="utf-8")
            for clue in ("Moon", "A safehouse", "A surname", 'CAST R1 C2–*', "ids=['T1'] → ids=['T2']", "call=Captain"):
                self.assertIn(clue, txt2)
            self.assertNotIn('CAST R_OFF ', txt2)

            # Audit-stamp stripping preserves mixed craft rules while dropping standalone audit fragments
            self.assertEqual(reading_note("Keep rank formal | QA PASS W2 C1-2 2026-12-20"), "Keep rank formal")
            self.assertEqual(reading_note("Prior: Migrated from historical milestones: C1_100"), "")
            self.assertIn("CEO_LOCK", compact_term(master["terms"][0])["remark"])

            # CAST relations selection is identical on both sides of the old 4096 B JSON threshold (§3.5 / A2)
            small_rels = relations_for(nd, master["terms"], "main", [2], "星卫对雪说话", cast=cast_doc)
            padded_cast = dict(
                cast_doc,
                relations=[
                    *cast_doc["relations"],
                    *[
                        {
                            "id": f"R_PAD_{i}",
                            "from": {"triggers": [f"UnusedA_{i}"]},
                            "to": {"triggers": [f"UnusedB_{i}"]},
                            "from_ch": 1,
                            "through_ch": None,
                            "note": "x" * 120,
                        }
                        for i in range(30)
                    ],
                ],
            )
            self.assertGreater(len(json.dumps(padded_cast)), 4096)
            large_rels = relations_for(nd, master["terms"], "main", [2], "星卫对雪说话", cast=padded_cast)
            self.assertEqual([r["id"] for r in small_rels], ["R1"])
            self.assertEqual([r["id"] for r in large_rels], ["R1"])


if __name__ == "__main__":
    unittest.main()

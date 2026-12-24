"""Tests for UNTW 7-adapter W2 projection, multilingual guidance, Branch C, Cast, and real delivery verification."""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.adapters._base import (
    active_projected_terms,
    always_inject_cast_gender_block,
    build_cast_block,
    build_target_language_guidance,
    contextual_notes,
    scene_readable_terms,
    term_matches_in_text,
)
from core.workflow.adapters.agent_direct import AgentDirectAdapter
from core.workflow.adapters.ainiee import AiNieeAdapter
from core.workflow.adapters.custom import CustomDeclarativeAdapter
from core.workflow.adapters.galtransl import GalTranslAdapter
from core.workflow.adapters.generic_csv_md import GenericCsvMdAdapter
from core.workflow.adapters.linguagacha import LinguaGachaAdapter
from core.workflow.adapters.tbl import TBLAdapter
from core.workflow.tests import validate_schemas as vs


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
        self.assertIn("tỷ, tỉ, ty", g_zh_vi)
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

    def test_agent_direct_emits_only_brief_and_verifies_real_content(self) -> None:
        profile = _make_profile("zh", "vi")
        t_lead = _make_term(
            "T1",
            "林风",
            "Lâm Phong",
            variants=["风少"],
            gender="male",
            lock="ceo_lock",
            scene="giữ xưng hô công khai trước khi khách rời đi",
            extra={"nicknames": ["Phong Thiếu"], "pronouns": "với khách: tại hạ / các hạ", "exceptions": ["không dùng trong câu tục ngữ"]},
        )
        t_bc = _make_term(
            "T2",
            "肖",
            "Tiêu",
            variants=None,
            category="character.side",
            gender="unknown",
            status="branch_c_watchlist",
            senses=[
                {"sense_id": "s1", "meaning": "họ Tiêu (nhân vật)", "usage_type": "proper_noun"},
                {"sense_id": "s2", "meaning": "giống (nghĩa thường)", "usage_type": "ordinary_word"},
            ],
            guards=["không thay khi mang nghĩa giống/hệt"],
            scene="chỉ dịch họ Tiêu khi gọi tên ở tửu quán",
        )
        t_art = _make_term("T3", "Art", "Art", variants=None, gender="male")
        mg = {"schema_version": 1, "novel_id": profile["novel_id"], "updated_at": "2026-12-16T00:00:00Z", "terms": [t_lead, t_bc, t_art]}
        w2_dec_legacy = {"w4_watchlist": [{"term_cn": "肖", "branch": "C"}]}

        with tempfile.TemporaryDirectory() as tmp:
            bd = Path(tmp).resolve() / "batches" / "C1_1"
            ddir = bd / "deliveries" / "d_direct"
            bd.mkdir(parents=True, exist_ok=True)
            src_path = bd / "SOURCE_CLEAN.txt"
            src_text = "第1章 酒馆\n风少与肖在窗边低语，画廊里的Artist抬头看了一眼。\n"
            src_path.write_text(src_text, encoding="utf-8", newline="\n")

            ad = AgentDirectAdapter()
            written = ad.serialize_delivery(
                out_dir=ddir,
                source_clean_path=src_path,
                master_glossary=mg,
                novel_profile=profile,
                style_text="Giữ nhịp đối thoại gọn, tự nhiên.",
                batch_id="C1_1",
            )
            # Strictly ONLY W3_DIRECT_BRIEF.md is written
            self.assertEqual(set(written.keys()), {"brief"})
            self.assertEqual(sorted(p.name for p in ddir.iterdir()), ["W3_DIRECT_BRIEF.md"])
            self.assertEqual(ad.expected_delivery_files(ddir), ["W3_DIRECT_BRIEF.md"])
            self.assertFalse((ddir / "lane_b_contract.json").exists())
            self.assertFalse((ddir / "SOURCE_CLEAN.txt").exists())

            brief_txt = (ddir / "W3_DIRECT_BRIEF.md").read_text(encoding="utf-8")
            from core.workflow.helpers.batch import _window_glossary
            scene = str(_window_glossary(mg["terms"],[],src_text)[0])
            self.assertNotIn("SCENE GLOSSARY",brief_txt)
            self.assertIn("branch_c_watchlist",scene)
            self.assertIn("Tiêu",scene)
            self.assertIn("Tiêu (肖): unknown", brief_txt)
            self.assertIn("Phong Thiếu", brief_txt)
            self.assertIn("tại hạ / các hạ", brief_txt)
            self.assertIn("không dùng trong câu tục ngữ",scene)
            self.assertIn("giữ xưng hô công khai trước khi khách rời đi",scene)
            self.assertIn("sino_vietnamese", brief_txt)
            # Substring ghost Art inside Artist must NOT appear
            self.assertNotIn("Art (Art)", brief_txt)

            # Real verification passes (including legacy term_cn in w2_decisions)
            self.assertEqual(
                ad.verify_delivery(
                    delivery_dir=ddir,
                    master_glossary=mg,
                    novel_profile=profile,
                    w2_decisions=w2_dec_legacy,
                ),
                [],
            )

            self.assertIn("giống (nghĩa thường)",scene)
            self.assertIn("không thay khi mang nghĩa giống/hệt",scene)

            # Tamper 2: drop target guidance -> caught!
            (ddir / "W3_DIRECT_BRIEF.md").write_text(
                "\n".join(ln for ln in brief_txt.splitlines() if "Proper noun strategy" not in ln) + "\n",
                encoding="utf-8",
            )
            errs_g = ad.verify_delivery(delivery_dir=ddir, master_glossary=mg, novel_profile=profile, w2_decisions=w2_dec_legacy)
            self.assertTrue(any("W2_GUIDANCE_MISSING" in e for e in errs_g), errs_g)

            # Tamper 3: drop cast speaker -> caught!
            (ddir / "W3_DIRECT_BRIEF.md").write_text(
                "\n".join(ln for ln in brief_txt.splitlines() if "Tiêu (肖): unknown" not in ln) + "\n",
                encoding="utf-8",
            )
            errs_cast = ad.verify_delivery(delivery_dir=ddir, master_glossary=mg, novel_profile=profile, w2_decisions=w2_dec_legacy)
            self.assertTrue(any("W2_CAST_MISSING" in e and "Tiêu" in e for e in errs_cast), errs_cast)

            # Tamper 4: wrong expected_source_sha -> caught!
            (ddir / "W3_DIRECT_BRIEF.md").write_text(brief_txt, encoding="utf-8")
            errs_sha = ad.verify_delivery(
                delivery_dir=ddir,
                master_glossary=mg,
                novel_profile=profile,
                w2_decisions=w2_dec_legacy,
                expected_source_sha="0" * 64,
            )
            self.assertTrue(any("SOURCE_CLEAN.txt SHA" in e for e in errs_sha), errs_sha)

    def test_all_six_external_adapters_project_branch_c_to_brief_never_flat_table(self) -> None:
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
        mg = {"schema_version": 1, "novel_id": profile["novel_id"], "updated_at": "2026-12-16T00:00:00Z", "terms": [t_a, t_c, t_art]}
        w2_dec = {"w4_watchlist": [{"term_source": "影", "branch": "C"}]}

        custom_cfg = {
            "schema_version": 1,
            "adapter_name": "proj_tsv",
            "format": "tsv",
            "filename": "terms.tsv",
            "include_header": True,
            "columns": [
                {"header": "SRC", "field": "source"},
                {"header": "DST", "field": "target"},
                {"header": "VAR", "field": "variants"},
            ],
            "include_style_md": True,
            "include_cast_gender_md": True,
        }

        adapters: list[tuple[Any, dict[str, Any] | None, str, str, str]] = [
            (TBLAdapter(), None, "BATCH_GLOSSARY.json", "STYLE.yaml", "STYLE.yaml"),
            (AiNieeAdapter(), None, "prompt_dictionary.json", "TRANSLATOR_BRIEF.md", "TRANSLATOR_BRIEF.md"),
            (LinguaGachaAdapter(), None, "glossary.json", "TRANSLATOR_BRIEF.md", "TRANSLATOR_BRIEF.md"),
            (GalTranslAdapter(), None, "GPT字典.txt", "TRANSLATOR_BRIEF.md", "TRANSLATOR_BRIEF.md"),
            (GenericCsvMdAdapter(), None, "glossary.csv", "style_brief.md", "cast_gender.md"),
            (CustomDeclarativeAdapter(), custom_cfg, "terms.tsv", "style_brief.md", "cast_gender.md"),
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp).resolve()
            src_path = tdir / "src_ja.txt"
            src_path.write_text(
                "第1話 闇\nクロは｜怪物《ともだち》と影を見つめ、Artistの絵を手に取った。\n",
                encoding="utf-8",
                newline="\n",
            )
            for adapter, cfg, flat_file, brief_file, cast_file in adapters:
                od = tdir / f"out_{adapter.adapter_id}"
                adapter.serialize_delivery(
                    out_dir=od,
                    source_clean_path=src_path,
                    master_glossary=mg,
                    novel_profile=profile,
                    style_text="Keep dialogue crisp.",
                    batch_id="C1_1",
                    adapter_config=cfg,
                )
                self.assertEqual(
                    adapter.verify_delivery(
                        delivery_dir=od,
                        master_glossary=mg,
                        novel_profile=profile,
                        w2_decisions=w2_dec,
                    ),
                    [],
                    f"{adapter.adapter_id} failed clean verification",
                )

                # Branch C MUST NOT appear in flat replacement table
                flat_text = (od / flat_file).read_text(encoding="utf-8")
                self.assertNotIn("影", flat_text, f"{adapter.adapter_id} leaked Branch C into {flat_file}")
                self.assertIn("黒崎", flat_text)
                self.assertIn("クロ", flat_text)
                self.assertNotIn("Art", flat_text, f"{adapter.adapter_id} falsely matched Art in Artist")

                # Branch C, nicknames, pronouns, guards, scene cues, ruby & ja->en guidance MUST arrive in brief/STYLE
                brief_text = (od / brief_file).read_text(encoding="utf-8")
                self.assertIn("影 → Shadow", brief_text, f"{adapter.adapter_id} omitted Branch C from {brief_file}")
                self.assertIn("Branch C (context-only, do not force-replace", brief_text)
                self.assertIn("Kuro", brief_text)
                self.assertIn("I/you informal with allies", brief_text)
                self.assertIn("ordinary shadow cast on the floor", brief_text)
                self.assertIn("hepburn_romanization", brief_text)
                self.assertIn("Ruby/furigana policy (keep_paren):", brief_text)
                self.assertNotIn("sino_vietnamese", brief_text)

                # Cast file carries both Kurosaki and unknown-gender Branch C character Shadow, without Art
                cast_text = (od / cast_file).read_text(encoding="utf-8")
                self.assertIn("Kurosaki (黒崎): male", cast_text)
                self.assertIn("Shadow (影): unknown", cast_text)
                self.assertNotIn("Art (Art)", cast_text)

                # Real verification rejects tampered brief missing Branch C guidance
                orig_brief = (od / brief_file).read_bytes()
                (od / brief_file).write_text(
                    "\n".join(ln for ln in brief_text.splitlines() if "影 → Shadow" not in ln) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
                tamper_errs = adapter.verify_delivery(
                    delivery_dir=od,
                    master_glossary=mg,
                    novel_profile=profile,
                    w2_decisions=w2_dec,
                )
                self.assertTrue(any("W2_CONTEXT_MISSING" in e for e in tamper_errs), (adapter.adapter_id, tamper_errs))
                (od / brief_file).write_bytes(orig_brief)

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

    def test_generic_csv_and_tbl_preserve_bcp47_and_null_variants(self) -> None:
        profile = _make_profile("ko", "zh-Hant")
        terms = [_make_term("T1", "화산파", "華山派", variants=None, category="organization.sect", gender="not_applicable")]
        mg = {"schema_version": 1, "novel_id": profile["novel_id"], "updated_at": "2026-12-16T00:00:00Z", "terms": terms}
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp).resolve()
            src = tdir / "ko.txt"
            src.write_text("1화 시작\n화산파로 향했다.\n", encoding="utf-8", newline="\n")

            tbl_dir = tdir / "tbl_zht"
            TBLAdapter().serialize_delivery(
                out_dir=tbl_dir,
                source_clean_path=src,
                master_glossary=mg,
                novel_profile=profile,
                style_text="保持繁體武俠語氣。",
                batch_id="C1_1",
            )
            bg = json.loads((tbl_dir / "BATCH_GLOSSARY.json").read_text(encoding="utf-8"))
            self.assertEqual(bg["source_lang"], "ko")
            self.assertEqual(bg["target_lang"], "zh-Hant")
            self.assertEqual(TBLAdapter().verify_delivery(delivery_dir=tbl_dir, master_glossary=mg, novel_profile=profile), [])

            csv_dir = tdir / "csv_zht"
            GenericCsvMdAdapter().serialize_delivery(
                out_dir=csv_dir,
                source_clean_path=src,
                master_glossary=mg,
                novel_profile=profile,
                style_text="保持繁體武俠語氣。",
                batch_id="C1_1",
            )
            rows = list(csv.reader(io.StringIO((csv_dir / "glossary.csv").read_text(encoding="utf-8"))))
            self.assertEqual(rows[1], ["화산파", "華山派", "organization.sect", "not_applicable", ""])
            self.assertEqual(GenericCsvMdAdapter().verify_delivery(delivery_dir=csv_dir, master_glossary=mg, novel_profile=profile), [])


    def test_v2_app_columns_relations_and_context_are_the_delivery(self):
        profile = _make_profile("zh", "en")
        row = dict(category="title.rank", decision_status="approved")
        master = dict(schema_version=2, novel_id=profile["novel_id"], terms=[
            dict(row, canonical_id="T1", source="星守", source_variants=["星卫"], target="Warden",
                 gender="female", voice="Measured and dry", locked=True,
                 remark="Confirmed in C1 (w2_windows/C1_2/read_part_03.md)."),
            dict(row, canonical_id="T2", source="雪", target="Snow", decision_status="branch_b_watchlist",
                 usage_note="Only for the courier", gender="neutral"),
            dict(row, canonical_id="T3", source="林", target="Lin", decision_status="branch_c_watchlist",
                 usage_note="Family name only"),
            dict(row, canonical_id="T4", source="月", target="Moon", scope="chapter",
                 uses=[dict(from_chapter=2, through_chapter=2, target="Moon")], remark="C2–2 → Moon"),
            dict(row, canonical_id="T5", source="风", target="Wind", usage_note="A safehouse"),
            dict(row, canonical_id="T6", source="风", target="Feng", usage_note="A surname")],
            relations=[{"id": "R1", "from": {"ids": ["T1"]}, "to": {"ids": ["T2"]},
                        "from_ch": 2, "through_ch": None, "self": "I", "call": "Captain"}])
        config = dict(format="csv", filename="mapped.csv", columns=[
            dict(header=h, field=h) for h in ("source", "target", "info", "variants")])
        channels = [
            (TBLAdapter(), None, "BATCH_GLOSSARY.json", "STYLE.yaml", "STYLE.yaml"),
            (AiNieeAdapter(), None, "prompt_dictionary.json", "TRANSLATOR_BRIEF.md", "TRANSLATOR_BRIEF.md"),
            (LinguaGachaAdapter(), None, "glossary.json", "TRANSLATOR_BRIEF.md", "TRANSLATOR_BRIEF.md"),
            (GalTranslAdapter(), None, "GPT字典.txt", "TRANSLATOR_BRIEF.md", "TRANSLATOR_BRIEF.md"),
            (GenericCsvMdAdapter(), None, "glossary.csv", "style_brief.md", "cast_gender.md"),
            (CustomDeclarativeAdapter(), config, "mapped.csv", "style_brief.md", "cast_gender.md"),
            (CustomDeclarativeAdapter(), dict(config, include_style_md=False),
             "mapped.csv", "cast_gender.md", "cast_gender.md"),
            (CustomDeclarativeAdapter(), dict(config, include_cast_gender_md=False),
             "mapped.csv", "style_brief.md", "style_brief.md"),
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "source.txt"
            src.write_bytes("第1章 雪\n星卫望向林中。\n第2章 月\n风。\n".encode())
            for i, (adapter, cfg, table_file, brief_file, cast_file) in enumerate(channels):
                with self.subTest(adapter=adapter.adapter_id, index=i):
                    folder = root / str(i)
                    args = dict(master_glossary=master, novel_profile=profile)
                    adapter.serialize_delivery(out_dir=folder, source_clean_path=src, style_text="Never omit dialogue.",
                                               batch_id="C1_2", adapter_config=cfg, **args)
                    def verify():
                        return adapter.verify_delivery(delivery_dir=folder, **args)
                    self.assertEqual(verify(), [])
                    self.assertEqual((folder/"SOURCE_CLEAN.txt").read_bytes(), src.read_bytes())
                    flat = (folder/table_file).read_text(encoding="utf8")
                    self.assertIn("female", flat)
                    self.assertIn("星卫", flat)
                    for word in ("雪", "林", "月", "风"):
                        self.assertNotIn(word, flat)
                    brief = (folder/brief_file).read_text(encoding="utf8")
                    cast = (folder/cast_file).read_text(encoding="utf8")
                    if table_file == "BATCH_GLOSSARY.json":
                        self.assertEqual(brief.splitlines()[0], "translation: |-")
                        self.assertTrue(all(line.startswith("  ") or not line for line in brief.splitlines()[1:]))
                        self.assertEqual(json.loads(flat)["terms"], [
                            dict(category="title", source="星守|星卫", target="Warden", gender="female")])
                    for clue in ("Only for the courier", "Family name only", "C2–2", "A surname",
                                 "A safehouse", "Locked", "Never omit dialogue."):
                        self.assertIn(clue, brief)
                    for clue in ("# CAST & RELATIONS", "C2–∞", "Warden → Snow", "Captain", "Measured and dry", "neutral"):
                        self.assertIn(clue, cast)
                    self.assertNotIn("female", cast)
                    self.assertIn("Confirmed in C1 (C1–2).", brief)
                    self.assertNotIn("w2_windows/", brief)
                    if cfg and i > 5:
                        self.assertEqual({p.name for p in folder.iterdir()},
                                         {"SOURCE_CLEAN.txt", "mapped.csv", brief_file, "custom_adapter_manifest.json"})
                    for name, token, error in ((brief_file, "Only for the courier", "W2_CONTEXT_MISSING"),
                                                (cast_file, "Captain", "W2_CAST_MISSING"),
                                                (cast_file, "Measured and dry", "W2_CAST_MISSING"),
                                                (table_file, "female", "W2_CAST_MISSING")):
                        p = folder / name
                        original = p.read_bytes()
                        p.write_bytes(original.replace(token.encode(), b"male"))
                        self.assertTrue(any(error in item for item in verify()), token)
                        p.write_bytes(original)


if __name__ == "__main__":
    unittest.main()

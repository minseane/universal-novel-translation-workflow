"""E05 Selective System Evolution & W3_DIRECT 2x Static Prefix Fix Tests (UNTW v1.2.1)."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any

from core.workflow.adapters.agent_direct import AgentDirectAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import batch

REPO_ROOT = Path(__file__).resolve().parents[3]


def _make_ws(tmp: Path) -> Path:
    ws = tmp / "ws"
    ws.mkdir()
    for d in ("core", "presets", ".agents", "tools"):
        shutil.copytree(REPO_ROOT / d, ws / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (ws / "novels").mkdir()
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir()
    for f in ("AGENTS.md", "pyproject.toml", "untw.py", "harness_surfaces.json"):
        if (REPO_ROOT / f).is_file():
            shutil.copy2(REPO_ROOT / f, ws / f)
    return ws


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _make_term(
    cid: str,
    source: str,
    target: str,
    *,
    category: str = "entity.person",
    gender: str = "male",
    scope: str = "global",
    variants: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "canonical_id": cid,
        "source": source,
        "source_variants": variants or [],
        "target": target,
        "senses": [{"sense_id": "s1", "meaning": "proper noun", "usage_type": "proper_noun"}],
        "category": category,
        "subcategory": "",
        "gender": gender,
        "scope": scope,
        "authority_tier": "approved",
        "target_lock": "open",
        "decision_status": "approved",
        "owner": "JOB2_TERMINOLOGY",
        "first_use": 1,
        "occurrences_by_batch": {"C1_3": [1, 2]},
        "witness": f"Long witness context for {source} " * 12,
        "source_context_short": f"Verbose context note for {source} " * 10,
        "negative_guards": [],
        "deprecated_targets": [],
        "source_version": "v1",
        "provenance": "unit_test",
        "version": 1,
        "change_history": [],
        "remark": "Verbose editorial note " * 15,
    }


def _seed_batch(
    ws: Path,
    novel_id: str,
    chapters_text: list[tuple[int, str, str]],
    *,
    terms: list[dict[str, Any]] | None = None,
    source_lang: str = "zh",
    target_lang: str = "en",
) -> tuple[Path, Path, str]:
    batch._dispatch([
        "--workspace", str(ws), "init-novel", "--novel", novel_id,
        "--source-lang", source_lang, "--target-lang", target_lang,
        "--w3-lane", "agent_direct", "--w3-adapter", "agent_direct",
    ])
    nd = ws / "novels" / novel_id
    prof = json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
    prof["source_authority_state"] = "PINNED_PRIMARY"
    prof["editions"] = [{"edition_id": "ed1", "label": "Primary", "source_relpath": "SOURCE/ORIGINAL/raw.txt", "status": "primary"}]
    prof["primary_edition_id"] = "ed1"
    _write_json(nd / "NOVEL_PROFILE.json", prof)

    mg = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
    mg["schema_version"] = 1  # Historical authority fields in this fixture
    mg["terms"] = terms if terms is not None else [
        _make_term("T1", "林青", "Lin Qing", gender="male", scope="global"),
        _make_term("T2", "星澜殿", "Starwave Hall", category="entity.location", gender="unknown", scope="arc"),
    ]
    _write_json(nd / "MASTER_GLOSSARY.json", mg)

    src_lines = [f"第{ch_no}章 {title}\n\n{body}\n" for ch_no, title, body in chapters_text]
    src_raw = "\n".join(src_lines).encode("utf-8")
    raw_p = nd / "SOURCE" / "ORIGINAL" / "raw.txt"
    raw_p.parent.mkdir(parents=True, exist_ok=True)
    raw_p.write_bytes(src_raw)

    _, res_st, _ = batch._dispatch([
        "--workspace", str(ws), "start", "--novel", novel_id,
        "--range", f"{chapters_text[0][0]}-{chapters_text[-1][0]}",
        "--edition", "ed1",
        "--w3-lane", "agent_direct", "--w3-adapter", "agent_direct",
    ])
    bid = res_st["batch_id"]
    bd = nd / "batches" / bid
    batch._dispatch([
        "--workspace", str(ws), "check-source", "--build-map", "--novel", novel_id, "--batch", bid, "--source", str(raw_p),
    ])
    return nd, bd, bid


class TestE05EvolutionUNTW(unittest.TestCase):
    def test_absent_optional_sidecar_is_not_a_junction(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(c.is_reparse_or_symlink(Path(d).resolve() / "absent.jsonl"))

    def test_unresolved_window_identity(self):
        from core.workflow.helpers.batch import _window_glossary
        def line(cid, note):
            return dict(canonical_id=cid, source="光", target="Light", remark=note,
                        decision_status="approved", scope="global")
        for note in ("verify exact official", "Verify if official", "cần kiểm tra", "cần xác minh",
                     "cần đối chiếu", "chưa xác nhận", "tạm dịch", "needs research", "cần tra cứu",
                     "cần kiểm chứng", "cần xác nhận", "verify spelling. Verified unrelated title"):
            with self.subTest(note=note):
                rows = _window_glossary([line("T1", note), line("T2", "Verified title"),
                                         line("T3", "Named by the author")], [], "光")[0]
                self.assertIn("T1", rows[0])
                self.assertIn(note, rows[0])
                self.assertNotIn("T2", rows[1])
                self.assertNotIn("T3", rows[2])

    def test_pending_terms_masking_and_multilang_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp).resolve())
            nd, bd, bid = _seed_batch(
                ws,
                "e05_pt",
                [
                    (1, "One", "我們看著星瀾殿，說道這裡有蒼穹劍與 Silver Crown。蒼穹劍很亮。"),
                    (2, "Two", "我們看著星瀾殿，說道那裡也有 Silver Crown 和蒼穹劍。"),
                ],
                terms=[_make_term("T1", "星瀾殿", "Starwave Hall", category="entity.location", gender="unknown")],
            )
            out_p = bd / "staging" / "pending_terms.json"
            _, res, _ = batch._dispatch([
                "--workspace", str(ws), "pending-terms", "--novel", "e05_pt", "--batch", bid,
                "--source-clean", str(bd / "SOURCE_CLEAN.txt"), "--out", str(out_p),
            ])
            cands = {item["term"] for item in res["candidates"]}
            self.assertNotIn("星瀾", cands)
            self.assertNotIn("瀾殿", cands)
            self.assertNotIn("我們", cands)
            self.assertNotIn("說道", cands)
            self.assertIn("蒼穹劍", cands)
            self.assertIn("Silver Crown", cands)

    def test_tier1_blind_qa_regressions_untw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp).resolve())
            nd, bd, bid = _seed_batch(
                ws,
                "e05_t1",
                [
                    (1, "One", "青龙走进青龙殿，看着星澜殿。Old Ann Town had Old Ann Town gates. 青龙殿很高。"),
                    (2, "Two", "青龙离开青龙殿，回到星澜殿。Old Ann Town stayed quiet."),
                ],
                terms=[
                    _make_term("T1", "青龙", "Azure Dragon", category="entity.character", gender="male", scope="global"),
                    _make_term("T2", "星澜殿", "Starwave Hall", category="entity.location", gender="unknown", scope="batch"),
                    _make_term("T3", "Ann", "Ann", category="entity.character", gender="female", scope="batch"),
                ],
            )
            # 1. CJK span-based masking keeps 青龙殿; Latin word-boundary + [ \t]+ prevents 'Old \n Town' bridging
            pt_out = bd / "staging" / "pt_t1.json"
            _, pt_res, _ = batch._dispatch([
                "--workspace", str(ws), "pending-terms", "--novel", "e05_t1", "--batch", bid,
                "--source-clean", str(bd / "SOURCE_CLEAN.txt"), "--out", str(pt_out),
            ])
            cands = {item["term"] for item in pt_res["candidates"]}
            self.assertIn("青龙殿", cands)
            self.assertNotIn("星澜", cands)
            self.assertFalse(any("\n" in cand for cand in cands))

    def test_tier2_astra_blind_qa_regressions_untw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp).resolve())
            nd, bd, bid = _seed_batch(
                ws,
                "e05_t2",
                [
                    (1, "One", "甲乙丙丁在甲乙丙丁出现。"),
                    (2, "Two", "再次见到甲乙丙丁。"),
                ],
                terms=[
                    _make_term("T1", "甲乙", "Alpha Beta", category="entity.character", gender="male", scope="global"),
                    _make_term("T2", "丙丁", "Gamma Delta", category="entity.location", gender="unknown", scope="batch"),
                ],
            )
            # 1. pending-terms preserves boundary-spanning compound 甲乙丙丁 when 甲乙 and 丙丁 are adjacent known terms
            pt_out = bd / "staging" / "pt_t2.json"
            _, pt_res, _ = batch._dispatch([
                "--workspace", str(ws), "pending-terms", "--novel", "e05_t2", "--batch", bid,
                "--source-clean", str(bd / "SOURCE_CLEAN.txt"), "--out", str(pt_out),
            ])
            self.assertIn("甲乙丙丁", {item["term"] for item in pt_res["candidates"]})

            # 2. 4-space indented code line '# CAST - CHARACTER GENDERS' MUST NOT suppress Cast injection
            indented_style = "Rule:\n    # CAST - CHARACTER GENDERS\n    - fake\n"
            ddir = bd / "deliveries" / "DEL_INDENT"
            AgentDirectAdapter().serialize_delivery(
                out_dir=ddir,
                source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8")),
                novel_profile=json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8")),
                style_text=indented_style,
                batch_id=bid,
            )
            brief_txt = (ddir / "W3_DIRECT_BRIEF.md").read_text(encoding="utf-8")
            self.assertIn("\n# CAST - CHARACTER GENDERS\n", brief_txt)
            self.assertIn("Alpha Beta", brief_txt)

    def test_adoption_json_xml_diagnose_and_recurring_newterms(self) -> None:
        import untw as untw_cli
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp).resolve())
            # 1. Arbitrary JSON & XML glossary + continuity adoption scan (and XXE rejection)
            ad_dir = Path(tmp).resolve() / "legacy_drop"
            ad_dir.mkdir(parents=True, exist_ok=True)
            (ad_dir / "export_data.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?><termbase><entry><source>青云宗</source><target>Azure Cloud Sect</target></entry></termbase>',
                encoding="utf-8",
            )
            (ad_dir / "world_state.json").write_text(
                json.dumps({"characters": [{"name": "Lin Feng"}], "relationships": [{"speaker": "A", "addressee": "B", "chapter_range": "C1-C100", "pronoun": "ta/ngươi"}]}),
                encoding="utf-8",
            )
            (ad_dir / "evil_xxe.xml").write_text(
                '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><root>&xxe;</root>',
                encoding="utf-8",
            )
            (ad_dir / "glossary.json").write_text("{broken json", encoding="utf-8")
            _, scan_res, _ = batch._dispatch(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ad_dir)])
            by_name = {Path(f["path"]).name: f for f in scan_res["files"]}
            self.assertEqual(by_name["export_data.xml"]["kind_hint"], "glossary_xml")
            self.assertIn("MASTER_GLOSSARY.json", by_name["export_data.xml"]["mapping_targets"])
            self.assertEqual(by_name["world_state.json"]["kind_hint"], "continuity_json")
            self.assertIn("CANON_STYLE.md", by_name["world_state.json"]["mapping_targets"])
            self.assertIn("DOMAIN_ERRORS_AND_LORE.md", by_name["world_state.json"]["mapping_targets"])
            self.assertEqual(by_name["evil_xxe.xml"]["kind_hint"], "xml_unsafe_dtd")
            self.assertIn("XML_DOCTYPE_OR_ENTITY_REJECTED", by_name["evil_xxe.xml"]["warnings"])
            # Tier-2 P2-9: Malformed glossary.json keeps json_needs_review instead of filename override
            self.assertEqual(by_name["glossary.json"]["kind_hint"], "json_needs_review")

            # 2. Read-only untw.py diagnose on clean workspace and with pending WAL intent
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_ok = untw_cli.main(["diagnose", "--workspace", str(ws), "--json"])
            self.assertEqual(rc_ok, 0)
            diag_ok = json.loads(buf.getvalue())
            self.assertEqual(diag_ok["status"], "OK")
            self.assertTrue(diag_ok["read_only"])

            nd, bd, bid = _seed_batch(ws, "u13_diag", [(1, "One", "林风出发。"), (2, "Two", "林风归来。")])
            meta = bd.parent / "Desktop.ini"
            meta.touch()
            check = io.StringIO()
            with redirect_stdout(check):
                untw_cli.main(["diagnose", "--workspace", str(ws), "--novel", "u13_diag", "--json"])
            self.assertEqual(json.loads(check.getvalue())["status"], "OK")
            self.assertTrue(meta.exists())
            (bd / "history" / "intent_test_1.json").write_text("{}", encoding="utf-8")
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_warn = untw_cli.main(["diagnose", "--workspace", str(ws), "--novel", "u13_diag", "--json"])
            self.assertEqual(rc_warn, 0)
            diag_warn = json.loads(buf2.getvalue())
            self.assertEqual(diag_warn["status"], "WARN")
            self.assertTrue(any("PENDING_WAL_INTENTS:u13_diag:1" in x for x in diag_warn["issues"]))
            (bd / "history" / "intent_test_1.json").unlink()

    def test_schema_hints_and_profanity(self):
            from core.workflow.tests import validate_schemas as _vs
            # 5. validate_schemas 1-line example hint on top-level error (len unchanged)
            errs = _vs.validate_against_schema({"bad_only": True}, _vs.load_schema("BATCH_STATE"))
            self.assertTrue(any("| example:" in e for e in errs), errs)

            # 6. WP-4 True Multilingual Profanity across word_boundary (vi/en/ru/ar) & substring_with_exclusions (ja/zh/ko/th)
            # 6a. All 15 Vietnamese safe trap cases -> 0% FP!
            vi_prof = json.loads((REPO_ROOT / "presets" / "target_languages" / "vi" / "profile.json").read_text(encoding="utf-8"))["profanity_policy"]
            vi_safe_traps = [
                "Hắn ngồi phịch xuống ghế đá.",
                "Nàng bệt phịch ngay giữa sân.",
                "Cái túi rơi phịch xuống đất.",
                "Lão ta ngã phịch một cú đau điếng.",
                "Chiếc hộp đánh phịch tiếng nặng nề.",
                "Đôi dái tai của vị lão tăng rất dày.",
                "Hắn đá vào đít con ngựa cho nó chạy.",
                "Đệt, sao hôm nay trời mưa to thế!",
                "Đm thật chứ, ai lại đi làm vậy.",
                "Ta đéo quan tâm bọn chúng nghĩ gì.",
                "Hắn đếch thèm ngoái đầu lại.",
                "Đù, chiêu kiếm này mạnh ngoài sức tưởng tượng.",
                "Chiêu thức này ảo vãi luôn.",
                "Đệch, suýt nữa thì hụt chân.",
                "Mẹ kiếp, lại gặp phục kích nữa rồi!",
            ]
            for sent in vi_safe_traps:
                self.assertEqual(c.scan_explicit_profanity(sent, vi_prof), [], f"False positive on trap: {sent}")
            # Explicit VI terms ARE detected, and uppercase_explicit=True skips ALL-CAPS only
            self.assertTrue(len(c.scan_explicit_profanity("Hắn chửi thề: địt cụ nhà ngươi!", vi_prof)) >= 1)
            vi_prof_up = dict(vi_prof, uppercase_explicit=True)
            self.assertEqual(c.scan_explicit_profanity("Hắn gầm lên: ĐỊT CỤ!", vi_prof_up), [])
            self.assertTrue(len(c.scan_explicit_profanity("Hắn nói nhỏ: địt cụ!", vi_prof_up)) >= 1)
            self.assertIn("NOT guaranteed", vi_prof["platform_filter_disclaimer"])

            # 6b. Multilingual presets: word_boundary (en/ru/ar) + substring_with_exclusions (ja/zh/ko/th)
            for lang_code, expected_mode in (("en", "word_boundary"), ("ru", "word_boundary"), ("ar", "word_boundary"), ("ja", "substring_with_exclusions"), ("zh", "substring_with_exclusions"), ("ko", "substring_with_exclusions"), ("th", "substring_with_exclusions")):
                pol = json.loads((REPO_ROOT / "presets" / "target_languages" / lang_code / "profile.json").read_text(encoding="utf-8"))["profanity_policy"]
                self.assertEqual(pol["matcher_mode"], expected_mode, lang_code)
                self.assertTrue(pol["explicit_terms"], lang_code)
                sample_explicit = f"abc {pol['explicit_terms'][0]} xyz" if expected_mode == "word_boundary" else f"テスト{pol['explicit_terms'][0]}テスト"
                self.assertTrue(len(c.scan_explicit_profanity(sample_explicit, pol)) >= 1, f"{lang_code} missed explicit term")
                if pol.get("safe_compounds"):
                    safe_txt = f"ctx {pol['safe_compounds'][0]} ctx"
                    self.assertEqual(c.scan_explicit_profanity(safe_txt, pol), [], f"{lang_code} FP on safe compound")

# Release 13 cases
import unittest

class TestRevision13(unittest.TestCase):
    def test_related_and_watch_coverage(self):
        from core.workflow.helpers import guarded_patch as g, integrity as i
        root = dict(source="Ax",target="New",canonical_id="R")
        rows = [dict(source=f"Ax{k}",target="Old",canonical_id=str(k)) for k in range(51)]
        terms = [root,*rows,rows[-1],dict(rows[0],canonical_id="other",decision_status="deprecated")]
        self.assertEqual(len(g._find_related_compound_review_candidates(terms, {"Ax"})),51)
        item = dict(root,decision_status="branch_b_watchlist",source_variants=["Alias"])
        w = dict(term_source="Alias",branch="B",expected_target="New")
        self.assertEqual(i._watch_issues([item],[w],"Alias"),([],[]))
        self.assertEqual(i._watch_issues([item],[dict(w,branch="C")],"Ax"),(["R"],[]))
        self.assertEqual(i._watch_issues([item],[],"none"),([],[]))
        self.assertEqual(i._watch_issues([dict(item,uses=[{}])],[],"Ax"),([],["R"]))


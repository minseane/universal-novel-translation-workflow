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
from core.workflow.helpers import batch, integrity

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
        "--edition", "ed1", "--session", "S_E05",
        "--w3-lane", "agent_direct", "--w3-adapter", "agent_direct",
    ])
    bid = res_st["batch_id"]
    bd = nd / "batches" / bid
    batch._dispatch([
        "--workspace", str(ws), "check-source", "--novel", novel_id, "--batch", bid, "--source", str(raw_p),
    ])
    return nd, bd, bid


class TestE05EvolutionUNTW(unittest.TestCase):
    def test_w3_direct_no_2x_prefix_duplication_and_crlf_norm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            nd, bd, bid = _seed_batch(
                ws,
                "e05_prefix",
                [(1, "Start", "林青走进星澜殿。"), (2, "Next", "林青离开星澜殿。")],
            )
            mg = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            prof = json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            canon_txt = (nd / "CANON_STYLE.md").read_text(encoding="utf-8")

            # Case A: Brief embeds full CANON_STYLE.md (with CRLF) + target_guidance + cast_block
            ddir = bd / "deliveries" / "DEL_A"
            AgentDirectAdapter().serialize_delivery(
                out_dir=ddir,
                source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=mg,
                novel_profile=prof,
                style_text=canon_txt.replace("\n", "\r\n"),
                batch_id=bid,
            )
            brief_bytes = (ddir / "W3_DIRECT_BRIEF.md").read_bytes()
            self.assertNotIn(b"\r", brief_bytes)

            w2d = bd / "staging" / "w2d.json"
            _write_json(w2d, {"decisions": []})
            rcpt = bd / "deliveries" / "DEL_A_receipt.json"
            _write_json(rcpt, {
                "novel_id": "e05_prefix",
                "edition_id": "ed1",
                "batch_id": bid,
                "delivery_id": "DEL_A",
                "lineage_proven": True,
                "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json"),
            })
            integrity._dispatch([
                "--workspace", str(ws), "verify-w2-delivery", "--novel", "e05_prefix", "--batch", bid,
                "--out-dir", str(ddir), "--delivery-receipt", str(rcpt), "--w2-decisions", str(w2d),
            ])
            batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", "e05_prefix", "--batch", bid, "--chunk-size", "1"])
            batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "e05_prefix", "--batch", bid])

            w3_dir = bd / "staging" / "w3_chunks"
            _, sw_res, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_prefix", "--batch", bid,
                "--chunk", "chunk_001", "--mode", "w3-direct", "--shared-global", "--out-dir", str(w3_dir),
            ])
            sg_files = [k for k in sw_res["files"] if k.startswith("global_static_prefix_")]
            self.assertEqual(len(sg_files), 1)
            prefix_txt = (w3_dir / sg_files[0]).read_text(encoding="utf-8")
            self.assertEqual(prefix_txt.count("# CAST - CHARACTER GENDERS"), 1)
            self.assertEqual(prefix_txt.count("# Lane B W3_DIRECT Brief"), 1)
            from core.workflow.adapters._base import build_target_language_guidance
            expected_guidance = build_target_language_guidance(prof).strip()
            self.assertTrue(expected_guidance)
            self.assertEqual(prefix_txt.count(expected_guidance), 1)
            # CANON_STYLE heading appears exactly once (not duplicated!)
            first_canon_line = next(ln.strip() for ln in canon_txt.splitlines() if ln.strip().startswith("#"))
            self.assertEqual(prefix_txt.count(first_canon_line), 1)

    def test_w3_provisional_newterms_filtering_and_seam_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            nd, bd, bid = _seed_batch(
                ws,
                "e05_w3prov",
                [
                    (1, "One", "林青来到玄墨谷，找到青霜老祖与赤炎令牌。"),
                    (2, "Two", "林青走过白雾桥，又提到玄墨谷。"),
                    (3, "Three", "林青拿着青霜老祖的符箓离开。"),
                ],
            )
            mg = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            prof = json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            ddir = bd / "deliveries" / "DEL_P"
            AgentDirectAdapter().serialize_delivery(
                out_dir=ddir, source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=mg, novel_profile=prof, style_text="Keep tone crisp.", batch_id=bid,
            )
            w2d = bd / "staging" / "w2d.json"
            _write_json(w2d, {"decisions": []})
            rcpt = bd / "deliveries" / "DEL_P_receipt.json"
            _write_json(rcpt, {
                "novel_id": "e05_w3prov", "edition_id": "ed1", "batch_id": bid,
                "delivery_id": "DEL_P", "lineage_proven": True,
                "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json"),
            })
            integrity._dispatch([
                "--workspace", str(ws), "verify-w2-delivery", "--novel", "e05_w3prov", "--batch", bid,
                "--out-dir", str(ddir), "--delivery-receipt", str(rcpt), "--w2-decisions", str(w2d),
            ])
            batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", "e05_w3prov", "--batch", bid, "--chunk-size", "1"])

            w3_dir = bd / "staging" / "w3_chunks"
            # Claim & record chunk 1 (coins A=玄墨谷, B=青霜老祖, D=赤炎令牌)
            batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "e05_w3prov", "--batch", bid])
            batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "e05_w3prov", "--batch", bid, "--chunk", "chunk_001", "--mode", "w3-direct", "--out-dir", str(w3_dir)])
            (w3_dir / "chunk_001_1.txt").write_text("Chapter 1: One\n\nLin Qing entered Darkink Valley.\n", encoding="utf-8")
            (w3_dir / "newterms_chunk_001_1.tsv").write_text(
                "source\ttarget\tcategory\n玄墨谷\tDarkink Valley\tlocation\n青霜老祖\tElder Frost\tcharacter\n赤炎令牌\tCrimson Token\titem\n",
                encoding="utf-8",
            )
            batch._dispatch([
                "--workspace", str(ws), "w3-record", "--novel", "e05_w3prov", "--batch", bid,
                "--chunk", "chunk_001", "--attempt-id", "1", "--lane-generation", "1", "--status", "validated",
            ])

            # Claim & record chunk 2 (coins C=白雾桥 and re-emits A=玄墨谷!)
            batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "e05_w3prov", "--batch", bid])
            batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "e05_w3prov", "--batch", bid, "--chunk", "chunk_002", "--mode", "w3-direct", "--out-dir", str(w3_dir)])
            (w3_dir / "chunk_002_1.txt").write_text("Chapter 2: Two\n\nLin Qing crossed White Mist Bridge.\n", encoding="utf-8")
            (w3_dir / "newterms_chunk_002_1.tsv").write_text(
                "source\ttarget\tcategory\n白雾桥\tWhite Mist Bridge\tlocation\n玄墨谷\tDarkink Valley\tlocation\n",
                encoding="utf-8",
            )
            batch._dispatch([
                "--workspace", str(ws), "w3-record", "--novel", "e05_w3prov", "--batch", bid,
                "--chunk", "chunk_002", "--attempt-id", "1", "--lane-generation", "1", "--status", "validated",
            ])

            # Slice chunk 3: renders A (prev chunk re-emit), B (in Ch3), C (prev chunk); omits D; pins both chunks!
            batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "e05_w3prov", "--batch", bid])
            _, sw3, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_w3prov", "--batch", bid,
                "--chunk", "chunk_003", "--mode", "w3-direct", "--out-dir", str(w3_dir),
            ])
            b3_txt = (w3_dir / "bundle_chunk_003_a1.md").read_text(encoding="utf-8")
            self.assertEqual(sw3["provisional_newterms_count"], 3)
            self.assertEqual(sw3["provisional_newterms_total"], 4)
            self.assertEqual(len(sw3["provisional_newterms_digest_sha256"]), 64)
            self.assertEqual(sw3["provisional_newterms_pinned_up_to"], "chunk_002")
            self.assertEqual(sw3["provisional_newterms_pinned_count"], 2)
            self.assertNotIn("provisional_newterms_pins", sw3)
            self.assertIn("玄墨谷", b3_txt)
            self.assertIn("青霜老祖", b3_txt)
            self.assertIn("白雾桥", b3_txt)
            self.assertNotIn("赤炎令牌", b3_txt)

    def test_pending_terms_masking_and_multilang_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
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

    def test_w2_compact_w4_raw0_dedup_reduce_staging_and_blind_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            nd, bd, bid = _seed_batch(
                ws,
                "e05_w24",
                [
                    (1, "One", "林青走进星澜殿，看到云舟阁主。"),
                    (2, "Two", "林青与云舟阁主同行。"),
                ],
            )
            # W2 reduce-staging + compact slice-window + --provisional
            w2_a = bd / "staging" / "w2_a.jsonl"
            w2_b = bd / "staging" / "w2_b.jsonl"
            w2_a.write_text(
                "\n".join([
                    json.dumps({"record_type": "finding", "finding_id": "A1", "op": "new_term", "term_source": "云舟阁主", "proposed_target": "Cloudboat Master", "branch": "A", "chapters": [1]}),
                    json.dumps({"record_type": "finding", "finding_id": "A2", "op": "new_term", "term_source": "未定名", "proposed_target": "", "branch": "HOLD", "needs_research": True, "chapters": [1]}),
                    json.dumps({"schema_version": 1, "work_order_id": "W1", "role": "w2-glossary-miner", "status": "DONE", "covered_scope": [1]}),
                ]) + "\n",
                encoding="utf-8",
            )
            w2_b.write_text(
                "\n".join([
                    json.dumps({"record_type": "finding", "finding_id": "B1", "op": "new_term", "term_source": "云舟阁主", "proposed_target": "Cloudboat Master", "branch": "A", "chapters": [2]}),
                    json.dumps({"schema_version": 1, "work_order_id": "W2", "role": "w2-glossary-miner", "status": "DONE", "covered_scope": [2]}),
                ]) + "\n",
                encoding="utf-8",
            )
            w2_red = bd / "staging" / "w2_reduced.json"
            _, r2, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "e05_w24", "--batch", bid,
                "--stage", "w2", "--inputs", str(w2_a), str(w2_a), str(w2_b), "--out", str(w2_red),
            ])
            self.assertEqual(r2["summary"]["total_finding_rows"], 3)
            self.assertEqual(r2["summary"]["multi_window_agreed_count"], 1)
            self.assertEqual(r2["summary"]["needs_research_count"], 1)
            self.assertEqual(r2["covered_scope"], [1, 2])

            w2_dir = bd / "staging" / "w2_win"
            _, sw2, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_w24", "--batch", bid,
                "--chapters", "2-2", "--mode", "w2-source", "--shared-global",
                "--provisional", str(w2_red), "--out-dir", str(w2_dir),
            ])
            self.assertTrue(sw2["glossary_metrics"]["compact_projection"])
            self.assertLess(
                (w2_dir / "MASTER_GLOSSARY_slice.json").stat().st_size + (bd / sw2["shared_global_relpath"]).stat().st_size,
                (nd / "MASTER_GLOSSARY.json").stat().st_size * 0.5,
            )
            prov_sl = json.loads((w2_dir / "PROVISIONAL_WAVE_TERMS_slice.json").read_text(encoding="utf-8"))
            self.assertEqual([t["term_source"] for t in prov_sl["terms"]], ["云舟阁主"])

            # W4 reduce-staging (with chapter_done + radar_keep + directional pronoun families) + RAW0 dedup + blind guard
            rdr_txt = "Chapter 1: One\n\nLin Qing entered Starwave Hall.\n\nChapter 2: Two\n\nLin Qing walked with Cloudboat Master.\n"
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            w4_j = bd / "staging" / "w4_01.jsonl"
            w4_j.write_text(
                "\n".join([
                    json.dumps({"record_type": "finding", "finding_id": "F1", "chapter_id": 1, "anchor": "L3", "blocking_level": "B", "family_id": "PRONOUN_ALICE_BOB", "before_line": "a", "after_line": "b", "reason": "A->B"}),
                    json.dumps({"record_type": "finding", "finding_id": "F2", "chapter_id": 2, "anchor": "L7", "blocking_level": "B", "family_id": "FAM_PRONOUN_BOB_ALICE", "before_line": "c", "after_line": "d", "reason": "B->A"}),
                    json.dumps({"record_type": "radar_keep", "chapter_id": 1, "verdict": "KEEP", "reason": "ok"}),
                    json.dumps({"record_type": "chapter_done", "chapter_id": 1, "state": "semantic_reviewed", "covered_100pct": True}),
                    json.dumps({"record_type": "chapter_done", "chapter_id": 2, "state": "semantic_reviewed", "covered_100pct": True}),
                ]) + "\n",
                encoding="utf-8",
            )
            w4_red = bd / "staging" / "w4_reduced.json"
            _, r4, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "e05_w24", "--batch", bid,
                "--stage", "w4", "--inputs", str(w4_j), "--out", str(w4_red),
            ])
            self.assertEqual(r4["summary"]["total_findings"], 2)
            self.assertEqual(r4["summary"]["chapter_done_count"], 2)
            self.assertEqual(r4["summary"]["radar_keep_count"], 1)
            r4_doc = json.loads(w4_red.read_text(encoding="utf-8"))
            self.assertEqual(len(r4_doc["families"]), 2)
            self.assertEqual(len(r4_doc["possible_family_alias_clusters"]), 1)
            self.assertTrue(r4_doc["possible_family_alias_clusters"][0]["advisory_only_never_auto_merge"])

            w4_dir = bd / "staging" / "w4_win"
            _, sw4, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_w24", "--batch", bid,
                "--chapters", "1-2", "--mode", "w4-semantic", "--wave-hints", str(w4_red), "--out-dir", str(w4_dir),
            ])
            self.assertTrue(sw4["raw0_identical_to_reader"])
            self.assertFalse((w4_dir / "raw0_slice.txt").exists())
            self.assertTrue((w4_dir / "WAVE_DIAGNOSIS_HINTS.json").is_file())

            (bd / "Reader_CURRENT.txt").write_text(rdr_txt.replace("Starwave Hall", "Starlight Hall"), encoding="utf-8", newline="\n")
            _, sw4_diff, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_w24", "--batch", bid,
                "--chapters", "1-2", "--mode", "w4-semantic", "--out-dir", str(w4_dir),
            ])
            self.assertFalse(sw4_diff["raw0_identical_to_reader"])
            self.assertTrue((w4_dir / "raw0_slice.txt").is_file())
            self.assertFalse((w4_dir / "WAVE_DIAGNOSIS_HINTS.json").exists())

            # Blind mode rejects --wave-hints and --provisional fail-closed!
            for fl in ("--wave-hints", "--provisional"):
                with self.assertRaises(c.UNTWError) as ctx_b:
                    batch._dispatch([
                        "--workspace", str(ws), "slice-window", "--novel", "e05_w24", "--batch", bid,
                        "--chapters", "1-2", "--mode", "w4-blind-reader", fl, str(w4_red),
                        "--out-dir", str(bd / "staging" / "w4_blind"),
                    ])
                self.assertEqual(ctx_b.exception.code, "BLIND_CONTEXT_CONTAMINATED")
                self.assertEqual(ctx_b.exception.exit_code, c.EXIT_CONFLICT)

            # Wrong-stage artifact rejected fail-closed with 0 files created
            bad_out = bd / "staging" / "w2_wrong_stage"
            with self.assertRaises(c.UNTWError) as ctx_ws:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_w24", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w2-source", "--provisional", str(w4_red), "--out-dir", str(bad_out),
                ])
            self.assertEqual(ctx_ws.exception.code, "INVALID_PROVISIONAL_FORMAT")
            self.assertFalse(bad_out.exists())

    def test_tier1_blind_qa_regressions_untw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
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

            # 2. --shared-global excludes global terms from MASTER_GLOSSARY_slice.json
            w2_dir = bd / "staging" / "w2_sg_t1"
            _, sw_sg, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                "--chapters", "1-2", "--mode", "w2-source", "--shared-global", "--out-dir", str(w2_dir),
            ])
            mg_sl_src = {t["source"] for t in json.loads((w2_dir / "MASTER_GLOSSARY_slice.json").read_text(encoding="utf-8"))["terms"]}
            sg_src = {t["source"] for t in json.loads((bd / sw_sg["shared_global_relpath"]).read_text(encoding="utf-8"))["terms"]}
            self.assertIn("青龙", sg_src)
            self.assertNotIn("青龙", mg_sl_src)
            self.assertIn("星澜殿", mg_sl_src)

            # 3. Malformed --provisional element (variants: 42) rejected before creating out_dir
            mg_sha = c.sha256_file(nd / "MASTER_GLOSSARY.json")
            bad_prov = bd / "staging" / "bad_prov.json"
            _write_json(bad_prov, {"novel_id": "e05_t1", "batch_id": bid, "authority_sha256": mg_sha, "terms": [{"term_source": "青龙殿", "variants": 42}]})
            bad_prov_dir = bd / "staging" / "bad_prov_dir"
            with self.assertRaises(c.UNTWError) as ctx_bp:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w2-source", "--provisional", str(bad_prov), "--out-dir", str(bad_prov_dir),
                ])
            self.assertEqual(ctx_bp.exception.code, "INVALID_PROVISIONAL_FORMAT")
            self.assertFalse(bad_prov_dir.exists())

            # 4. w4-semantic fails closed when RAW0.txt is missing; w4-blind-reader rejects dirty semantic dir & protects its own dir
            rdr_txt = "Chapter 1: One\n\nAzure Dragon entered.\n\nChapter 2: Two\n\nAzure Dragon left.\n"
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            missing_raw0_dir = bd / "staging" / "w4_no_raw0"
            with self.assertRaises(c.UNTWError) as ctx_nr:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w4-semantic", "--out-dir", str(missing_raw0_dir),
                ])
            self.assertEqual(ctx_nr.exception.code, "MISSING_REQUIRED_FILE")
            self.assertFalse(missing_raw0_dir.exists())

            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            sem_dir = bd / "staging" / "w4_sem_t1"
            batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                "--chapters", "1-2", "--mode", "w4-semantic", "--out-dir", str(sem_dir),
            ])
            # Running w4-blind-reader into dirty semantic dir MUST fail closed with BLIND_DIR_NOT_EMPTY
            with self.assertRaises(c.UNTWError) as ctx_dirty:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w4-blind-reader", "--out-dir", str(sem_dir),
                ])
            self.assertEqual(ctx_dirty.exception.code, "BLIND_DIR_NOT_EMPTY")

            # Fresh blind dir succeeds with Reader-only ranges and blocks subsequent w4-semantic overwrite
            blind_ok = bd / "staging" / "w4_blind_ok"
            _, bl_res, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                "--chapters", "1-2", "--mode", "w4-blind-reader", "--out-dir", str(blind_ok),
            ])
            self.assertEqual({p.name for p in blind_ok.iterdir()}, {"reader_blind_slice.txt", "slice_manifest.json"})
            self.assertEqual(len(bl_res["chapter_line_ranges"]), 2)
            with self.assertRaises(c.UNTWError) as ctx_prot:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w4-semantic", "--out-dir", str(blind_ok),
                ])
            self.assertEqual(ctx_prot.exception.code, "BLIND_DIR_PROTECTED")

            # 5. reduce-staging: 2-char CJK alias cluster, full coords/before/after, staging-relative out,
            #    stale sibling manifest rejection, and stale reader_sha256 rejection on --wave-hints
            w4_sub = bd / "staging" / "w4_sub"
            w4_sub.mkdir(parents=True, exist_ok=True)
            w4_j = w4_sub / "w4_t1.jsonl"
            w4_j.write_text(
                "\n".join([
                    json.dumps({"record_type": "finding", "finding_id": "F1", "chapter_id": 1, "coord_mode": "absolute_line", "line": 3, "anchor": "dup", "before_line": "a", "after_line": "b", "family_id": "PRONOUN_林青_早期", "reason": "r1"}),
                    json.dumps({"record_type": "finding", "finding_id": "F2", "chapter_id": 1, "coord_mode": "absolute_line", "line": 9, "anchor": "dup", "before_line": "a", "after_line": "b", "family_id": "PRONOUN_林青_晚期", "reason": "r2"}),
                ]) + "\n",
                encoding="utf-8",
            )
            w4_red = bd / "staging" / "w4_t1_red.json"
            _, r4, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "e05_t1", "--batch", bid,
                "--stage", "w4", "--inputs", str(w4_j), "--out", str(w4_red),
            ])
            self.assertEqual(r4["out"], "w4_t1_red.json")
            self.assertEqual(r4["summary"]["distinct_loci_count"], 2)
            r4_doc = json.loads(w4_red.read_text(encoding="utf-8"))
            self.assertEqual(r4_doc["possible_family_alias_clusters"][0]["shared_token"], "林青")
            self.assertEqual(r4_doc["families"][0]["loci"][0]["before"], "a")

            _write_json(w4_sub / "slice_manifest.json", {"authority_version": 999})
            with self.assertRaises(c.UNTWError) as ctx_st:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "e05_t1", "--batch", bid,
                    "--stage", "w4", "--inputs", str(w4_j), "--out", str(w4_red),
                ])
            self.assertEqual(ctx_st.exception.code, "STAGING_AUTHORITY_STALE")

            (bd / "Reader_CURRENT.txt").write_text(rdr_txt.replace("entered", "stepped in"), encoding="utf-8", newline="\n")
            stale_dir = bd / "staging" / "w4_stale_rdr"
            with self.assertRaises(c.UNTWError) as ctx_rs:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w4-semantic", "--wave-hints", str(w4_red), "--out-dir", str(stale_dir),
                ])
            self.assertEqual(ctx_rs.exception.code, "WAVE_HINTS_READER_STALE")
            self.assertFalse(stale_dir.exists())

            # 6. W3 NEWTERMS_SHA_DRIFT & pinned empty brief fails closed without fallback
            ddir = bd / "deliveries" / "DEL_T1"
            AgentDirectAdapter().serialize_delivery(
                out_dir=ddir,
                source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8")),
                novel_profile=json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8")),
                style_text=(nd / "CANON_STYLE.md").read_text(encoding="utf-8"),
                batch_id=bid,
            )
            w2d = bd / "staging" / "w2d_t1.json"
            _write_json(w2d, {"decisions": []})
            rcpt = bd / "deliveries" / "DEL_T1_receipt.json"
            _write_json(rcpt, {
                "novel_id": "e05_t1", "edition_id": "ed1", "batch_id": bid,
                "delivery_id": "DEL_T1", "lineage_proven": True,
                "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json"),
            })
            integrity._dispatch([
                "--workspace", str(ws), "verify-w2-delivery", "--novel", "e05_t1", "--batch", bid,
                "--out-dir", str(ddir), "--delivery-receipt", str(rcpt), "--w2-decisions", str(w2d),
            ])
            batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", "e05_t1", "--batch", bid, "--chunk-size", "1"])
            batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "e05_t1", "--batch", bid])
            w3_dir = bd / "staging" / "w3_chunks"
            batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid, "--chunk", "chunk_001", "--mode", "w3-direct", "--out-dir", str(w3_dir)])
            (w3_dir / "chunk_001_1.txt").write_text("Chapter 1: One\n\nAzure Dragon entered.\n", encoding="utf-8", newline="\n")
            nt_p = w3_dir / "newterms_chunk_001_1.tsv"
            nt_p.write_text("source\ttarget\tcategory\n青龙殿\tAzure Hall\tlocation\n", encoding="utf-8", newline="\n")
            batch._dispatch([
                "--workspace", str(ws), "w3-record", "--novel", "e05_t1", "--batch", bid,
                "--chunk", "chunk_001", "--attempt-id", "1", "--lane-generation", "1", "--status", "validated",
            ])
            batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "e05_t1", "--batch", bid])
            # Tamper newterms TSV after validation -> chunk_002 slice-window MUST fail with NEWTERMS_SHA_DRIFT
            nt_p.write_text("source\ttarget\tcategory\n青龙殿\tTAMPERED\tlocation\n", encoding="utf-8", newline="\n")
            with self.assertRaises(c.UNTWError) as ctx_nt:
                batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "e05_t1", "--batch", bid, "--chunk", "chunk_002", "--mode", "w3-direct", "--out-dir", str(w3_dir)])
            self.assertEqual(ctx_nt.exception.code, "NEWTERMS_SHA_DRIFT")

            # Empty pinned delivery brief MUST raise DELIVERY_STYLE_DRIFT (no fallback!)
            deliv_dir = bd / "deliveries" / "d_empty"
            deliv_dir.mkdir(parents=True, exist_ok=True)
            empty_brief = deliv_dir / "W3_DIRECT_BRIEF.md"
            empty_brief.write_text("   \n", encoding="utf-8", newline="\n")
            bs = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs["delivery_dir_relpath"] = "deliveries/d_empty"
            bs["style_projection_filename"] = "W3_DIRECT_BRIEF.md"
            bs["style_projection_sha"] = c.sha256_file(empty_brief)
            with self.assertRaises(c.UNTWError) as ctx_eb:
                batch._clean_style_for_w3_prefix("Canon style", bd, json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8")), bs)
            self.assertEqual(ctx_eb.exception.code, "DELIVERY_STYLE_DRIFT")

    def test_tier2_astra_blind_qa_regressions_untw(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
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

            # 3. --provisional path-aliasing out_dir/PROVISIONAL_WAVE_TERMS_slice.json fails closed BEFORE mutating input
            mg_sha = c.sha256_file(nd / "MASTER_GLOSSARY.json")
            w2_alias_dir = bd / "staging" / "w2_alias"
            w2_alias_dir.mkdir(parents=True, exist_ok=True)
            prov_alias = w2_alias_dir / "PROVISIONAL_WAVE_TERMS_slice.json"
            orig_prov = {"novel_id": "e05_t2", "batch_id": bid, "authority_sha256": mg_sha, "terms": [{"term_source": "甲乙丙丁", "target": "ABCD"}]}
            _write_json(prov_alias, orig_prov)
            orig_bytes = prov_alias.read_bytes()
            with self.assertRaises(c.UNTWError) as ctx_pa:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t2", "--batch", bid,
                    "--chapters", "1", "--mode", "w2-source", "--provisional", str(prov_alias), "--out-dir", str(w2_alias_dir),
                ])
            self.assertEqual(ctx_pa.exception.code, "PATH_ALIAS_CONFLICT")
            self.assertEqual(prov_alias.read_bytes(), orig_bytes)

            # 4. Blind dir protection on reduce-staging, reserved slice_manifest.json, corrupt manifest, same-window dedup, partial pin
            rdr_txt = "Chapter 1: One\n\nAlpha Beta appeared.\n\nChapter 2: Two\n\nAlpha Beta left.\n"
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            blind_dir = bd / "staging" / "blind_t2"
            batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "e05_t2", "--batch", bid,
                "--chapters", "1-2", "--mode", "w4-blind-reader", "--out-dir", str(blind_dir),
            ])
            same_win = bd / "staging" / "win_01"
            same_win.mkdir(parents=True, exist_ok=True)
            j1 = same_win / "a.jsonl"
            j2 = same_win / "b.jsonl"
            row_w2 = json.dumps({"record_type": "finding", "op": "new_term", "term_source": "甲乙丙丁", "proposed_target": "ABCD", "branch": "A", "chapters": [1]}) + "\n"
            j1.write_text(row_w2, encoding="utf-8")
            j2.write_text(row_w2, encoding="utf-8")
            w2_red = bd / "staging" / "w2_same_win.json"
            _, res_sw, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "e05_t2", "--batch", bid,
                "--stage", "w2", "--inputs", str(j1), str(j2), "--out", str(w2_red),
            ])
            self.assertEqual(res_sw["summary"]["multi_window_agreed_count"], 0)
            self.assertEqual(res_sw["summary"]["single_window_count"], 1)

            with self.assertRaises(c.UNTWError) as ctx_rsv:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "e05_t2", "--batch", bid,
                    "--stage", "w2", "--inputs", str(j1), "--out", str(blind_dir / "slice_manifest.json"),
                ])
            self.assertEqual(ctx_rsv.exception.code, "RESERVED_MANIFEST_FILENAME")

            with self.assertRaises(c.UNTWError) as ctx_bd:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "e05_t2", "--batch", bid,
                    "--stage", "w2", "--inputs", str(j1), "--out", str(blind_dir / "report.json"),
                ])
            self.assertEqual(ctx_bd.exception.code, "BLIND_DIR_PROTECTED")

            # Partial W4 pin -> live_snapshot_unpinned_inputs
            w4_part = bd / "staging" / "w4_partial.jsonl"
            w4_part.write_text(
                json.dumps({"record_type": "finding", "finding_id": "F1", "chapter_id": 1, "authority_version": c.get_live_authority_version(nd), "anchor": "a"}) + "\n",
                encoding="utf-8",
            )
            _, res_pp, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "e05_t2", "--batch", bid,
                "--stage", "w4", "--inputs", str(w4_part), "--out", str(bd / "staging" / "w4_partial_out.json"),
            ])
            self.assertEqual(res_pp["pin_provenance"], "live_snapshot_unpinned_inputs")

            # Corrupt manifest MUST block w4-semantic fail-closed
            (blind_dir / "slice_manifest.json").write_text("{corrupt", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_cor:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "e05_t2", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w4-semantic", "--out-dir", str(blind_dir),
                ])
            self.assertEqual(ctx_cor.exception.code, "BLIND_DIR_PROTECTED")


class TestUNTWv130ParityAndHardening(unittest.TestCase):
    def _ledger_rec(
        self,
        op_id: str,
        ch: int | None,
        state: str,
        *,
        input_sha: str | None = None,
        reader_sha: str | None = None,
        finding_id: str | None = None,
        action_status: str = "FIX",
        review_mode: str = "INDEPENDENT",
        verdict: str = "PASS",
        blocking_level: str = "NONE",
        session_id: str = "S_QA1",
        review_pkg_sha: str | None = None,
        evidence_ref: str | None = None,
        adjudication_receipt_ref: str | None = None,
    ) -> dict:
        rec = {
            "operation_id": op_id,
            "pass_id": "P1",
            "chapter_id": ch,
            "state": state,
            "input_sha256": input_sha,
            "coord_mode": "anchor_quote",
            "action": "verify",
            "family_id": None,
            "finding_id": finding_id,
            "root_issue_id": None,
            "candidate_key": None,
            "owner_job": "JOB3_REVIEW_ONLY",
            "consumer": "check_a51",
            "action_status": action_status,
            "review_mode": review_mode,
            "verdict": verdict,
            "review_package_sha256": review_pkg_sha,
            "reader_readback_sha": reader_sha,
            "blocking_level": blocking_level,
            "fix_loop_count": 0,
            "scope_expansion_reason": None,
            "evidence_ref": evidence_ref,
            "readback_sha": reader_sha,
            "session_id": session_id,
            "timestamp": "2026-12-10T00:00:00Z",
        }
        if adjudication_receipt_ref is not None:
            rec["adjudication_receipt_ref"] = adjudication_receipt_ref
        return rec

    def _seed_w4_ready_batch(self, ws: Path, novel_id: str) -> tuple[Path, Path, str, str]:
        nd, bd, bid = _seed_batch(
            ws,
            novel_id,
            [
                (1, "Start", "林风来到青云城。\n\n他在城门口停下。\n\n远处的玄冰塔闪耀着寒光。\n\n林风默默记下此事。\n\n天色渐晚。\n\n街上行人稀少。\n\n最后他走进了黑石客栈。"),
            ],
            terms=[
                _make_term("T1", "青云城", "Azure Cloud City", category="entity.location", gender="unknown"),
                _make_term("T2", "玄冰塔", "Frostspire Tower", category="entity.location", gender="unknown"),
                _make_term("T3", "黑石客栈", "Blackstone Inn", category="entity.location", gender="unknown"),
            ],
        )
        mg_p = nd / "MASTER_GLOSSARY.json"
        mg = json.loads(mg_p.read_text(encoding="utf-8"))
        mg["terms"][2]["target_lock"] = "ceo_lock"
        mg["terms"][2]["authority_tier"] = "ceo_locked"
        mg_p.write_text(json.dumps(mg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        prof = json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
        ddir = bd / "deliveries" / "DEL_1"
        AgentDirectAdapter().serialize_delivery(
            out_dir=ddir,
            source_clean_path=bd / "SOURCE_CLEAN.txt",
            master_glossary=mg,
            novel_profile=prof,
            style_text="Keep tone crisp.",
            batch_id=bid,
        )
        w2d = bd / "staging" / "w2d.json"
        _write_json(w2d, {"decisions": []})
        rcpt = bd / "deliveries" / "DEL_1_receipt.json"
        _write_json(
            rcpt,
            {
                "novel_id": novel_id,
                "edition_id": "ed1",
                "batch_id": bid,
                "delivery_id": "DEL_1",
                "lineage_proven": True,
                "master_sha256": c.sha256_file(mg_p),
                "source_clean_sha": c.sha256_file(bd / "SOURCE_CLEAN.txt"),
            },
        )
        integrity._dispatch([
            "--workspace", str(ws), "verify-w2-delivery", "--novel", novel_id, "--batch", bid,
            "--out-dir", str(ddir), "--delivery-receipt", str(rcpt), "--w2-decisions", str(w2d),
        ])
        batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", novel_id, "--batch", bid, "--chunk-size", "1"])
        batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", novel_id, "--batch", bid])
        w3_dir = bd / "staging" / "w3_chunks"
        rdr_txt = (
            "Chapter 1: Start\n\n"
            "Lin Feng arrived at Azure Cloud City.\n\n"
            "He stopped at the city gate.\n\n"
            "In the distance, Frostspire Tower gleamed coldly.\n\n"
            "Lin Feng quietly remembered this.\n\n"
            "Night gradually fell.\n\n"
            "Few pedestrians walked the street.\n\n"
            "At last he entered Blackstone Inn.\n"
        )
        (w3_dir / "chunk_001_1.txt").write_text(rdr_txt, encoding="utf-8")
        integrity._dispatch(["--workspace", str(ws), "validate-w3-chunk", "--novel", novel_id, "--batch", bid, "--chunk", "chunk_001"])
        integrity._dispatch(["--workspace", str(ws), "merge-w3-direct", "--novel", novel_id, "--batch", bid])
        integrity._dispatch([
            "--workspace", str(ws), "intake-raw0", "--novel", novel_id, "--batch", bid,
            "--raw0", str(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt"), "--delivery-id", "DEL_1",
        ])
        live_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
        batch._dispatch(["--workspace", str(ws), "diff-master", "--novel", novel_id, "--batch", bid])
        batch._dispatch([
            "--workspace", str(ws), "mark-reviewed", "--novel", novel_id, "--batch", bid,
            "--chapters", "1-1", "--input-sha", live_sha,
        ])
        return nd, bd, bid, live_sha

    def test_f02_redteam_adjudication_expected_reviewers_and_delivery_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            nd, bd, bid, live_sha = self._seed_w4_ready_batch(ws, "u13_a51")
            ledger_p = bd / "QA_LEDGER.jsonl"

            def _write_ledger(entries: list[dict]) -> None:
                ledger_p.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries) + "\n", encoding="utf-8")

            base = [
                self._ledger_rec("op_r", 1, "radar_done", input_sha=live_sha, reader_sha=live_sha, review_mode="RADAR", verdict="PASS", action_status="FIX", session_id="S_RAD"),
                self._ledger_rec("op_s", 1, "semantic_reviewed", input_sha=live_sha, reader_sha=live_sha, review_mode="INDEPENDENT", verdict="PASS", action_status="FIX", session_id="S_QA1"),
                self._ledger_rec("op_sum", None, "summary", action_status="SUMMARY", review_mode="SELF_REVIEW", verdict="INFO", session_id="S_MAIN"),
            ]

            # 1. F02: session 1 rsha=None HOLD on blocking finding MUST NOT be masked by session 2 INDEPENDENT PASS
            _write_ledger(base + [
                self._ledger_rec("f_hold", 1, "hold", input_sha=live_sha, reader_sha=None, finding_id="F_01", action_status="UNRESOLVED", review_mode="INDEPENDENT", verdict="HOLD", blocking_level="A", session_id="S_QA2"),
                self._ledger_rec("f_pass", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_f02:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_f02.exception.code, "INDEPENDENT_PASS_REQUIRED")

            # 2. REDTEAM_CHALLENGE cannot self-certify verified/FIX
            _write_ledger(base + [
                self._ledger_rec("rt_bad", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_02", action_status="FIX", review_mode="REDTEAM_CHALLENGE", verdict="PASS", blocking_level="A", session_id="S_QA2"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_rt:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_rt.exception.code, "REDTEAM_SELF_CLOSE_FORBIDDEN")

            # 3. Q1 adjudication_receipt anti-waiver: fails without live QA 1 INDEPENDENT PASS, passes with valid QA 1 PASS + bound receipt
            adj_p = bd / "staging" / "adj_F01.json"
            _write_json(adj_p, {
                "ceo_approved": True,
                "novel_id": "u13_a51",
                "batch_id": bid,
                "chapter_id": 1,
                "finding_id": "F_01",
                "live_reader_sha": live_sha,
                "disputing_sessions": ["S_QA1", "S_QA2"],
                "primary_evidence_summary": "SOURCE_CLEAN confirms Azure Cloud City matches canonical locked term.",
                "decision_basis": "primary_source_and_glossary",
            })
            # Without QA 1 PASS -> blocked (OPEN blocked as OPEN_WARNING_REMAINS; UNRESOLVED blocked as INDEPENDENT_PASS_REQUIRED)
            _write_ledger(base + [
                self._ledger_rec("f_fail_only", 1, "patched", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="UNRESOLVED", review_mode="REDTEAM_CHALLENGE", verdict="FAIL", blocking_level="A", session_id="S_QA2", adjudication_receipt_ref="staging/adj_F01.json"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_no_qa1:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_no_qa1.exception.code, "INDEPENDENT_PASS_REQUIRED")

            # With valid QA 1 INDEPENDENT PASS + preserved QA 2 REDTEAM_CHALLENGE FAIL + bound receipt -> PASS
            _write_ledger(base + [
                self._ledger_rec("f_qa1_pass", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", adjudication_receipt_ref="staging/adj_F01.json"),
                self._ledger_rec("f_qa2_fail", 1, "patched", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="OPEN", review_mode="REDTEAM_CHALLENGE", verdict="FAIL", blocking_level="A", session_id="S_QA2"),
            ])
            rc, res_adj, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(rc, 0)
            self.assertEqual(res_adj["gate"], "A51_PASS")
            self.assertEqual(len(res_adj["adjudicated_findings"]), 1)

            # 4. Delivery file tamper MUST fail closed in check-a51
            brief_p = bd / "deliveries" / "DEL_1" / "W3_DIRECT_BRIEF.md"
            orig_brief = brief_p.read_bytes()
            brief_p.write_bytes(orig_brief + b"\nTAMPERED\n")
            with self.assertRaises(c.UNTWError) as ctx_del:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_del.exception.code, "DELIVERY_RECEIPT_DRIFT")
            brief_p.write_bytes(orig_brief)

            # 5. RAW0.txt tamper MUST fail closed in check-a51
            raw0_p = bd / "RAW0.txt"
            orig_raw0 = raw0_p.read_bytes()
            raw0_p.write_bytes(orig_raw0 + b"\nTAMPER\n")
            with self.assertRaises(c.UNTWError) as ctx_r0:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_r0.exception.code, "RAW0_SHA_MISMATCH")
            raw0_p.write_bytes(orig_raw0)

            # 6. build-review-pkg --review-topology redteam rejects --expected-reviewers 1; accepts 2 + enforces evidence-bound session_id
            items_p = bd / "staging" / "rt_items.json"
            _write_json(items_p, [{"finding_id": "F_01", "chapter_id": 1, "line": 3, "blocking_level": "A", "reader": "Lin Feng arrived at Azure Cloud City."}])
            with self.assertRaises(c.UNTWError) as ctx_er:
                batch._dispatch([
                    "--workspace", str(ws), "build-review-pkg", "--novel", "u13_a51", "--batch", bid,
                    "--items", str(items_p), "--out-dir", str(bd / "staging" / "pkg_bad"),
                    "--review-topology", "redteam", "--expected-reviewers", "1",
                ])
            self.assertEqual(ctx_er.exception.code, "INVALID_EXPECTED_REVIEWERS")

            pkg_dir = bd / "staging" / "pkg_rt"
            _, pkg_res, _ = batch._dispatch([
                "--workspace", str(ws), "build-review-pkg", "--novel", "u13_a51", "--batch", bid,
                "--items", str(items_p), "--out-dir", str(pkg_dir),
                "--authority-scope", "scene", "--scene-radius", "1", "--review-topology", "redteam",
            ])
            self.assertEqual(pkg_res["recommended_topology"], "2_PRIMARY_PLUS_REDTEAM")
            self.assertEqual(pkg_res["expected_reviewers"], 2)
            self.assertEqual(pkg_res["authority_scope_effective"], "scene")
            sauth = json.loads((pkg_dir / "shared_authority_compact.json").read_text(encoding="utf-8"))
            term_srcs = {t["source"] for t in sauth["terms"]}
            self.assertIn("青云城", term_srcs)
            # ceo_lock term Blackstone Inn is retained via chapter SOURCE safety net!
            self.assertIn("黑石客栈", term_srcs)

            # Missing line coordinates auto-falls back to chapter scope
            items_noln = bd / "staging" / "noln_items.json"
            _write_json(items_noln, [{"finding_id": "F_02", "chapter_id": 1, "reader": "Azure Cloud City"}])
            _, pkg_fb, _ = batch._dispatch([
                "--workspace", str(ws), "build-review-pkg", "--novel", "u13_a51", "--batch", bid,
                "--items", str(items_noln), "--out-dir", str(bd / "staging" / "pkg_fb"),
                "--authority-scope", "scene",
            ])
            self.assertEqual(pkg_fb["authority_scope_effective"], "chapter")
            self.assertEqual(pkg_fb["authority_scope_fallback_reason"], "missing_item_line_coordinates")

            # Tier-1 P1-5: Tampering shared_authority_compact.json MUST fail closed in check-a51
            sa_p = pkg_dir / "shared_authority_compact.json"
            orig_sa = sa_p.read_bytes()
            sa_p.write_bytes(orig_sa + b"\n")
            with self.assertRaises(c.UNTWError) as ctx_sa:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_sa.exception.code, "REVIEW_PACKAGE_SHA_MISMATCH")
            sa_p.write_bytes(orig_sa)

            # Tier-1 P1-3/P1-4: Trimmed session_id ("S_QA1" vs " S_QA1 ") cannot count as 2 reviewers;
            # and unverified QA2 FAIL without evidence_ref cannot satisfy expected_reviewers=2 even with adjudication!
            w1_sha = pkg_res["waves"][0]["review_package_sha256"]
            ev1 = bd / "staging" / "ev_qa1.jsonl"
            ev1.write_text(json.dumps({"finding_id": "F_01", "chapter_id": 1, "session_id": "S_QA1", "review_mode": "INDEPENDENT", "reader_readback_sha": live_sha, "verdict": "PASS"}) + "\n", encoding="utf-8")
            _write_ledger(base + [
                self._ledger_rec("f_q1", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_q1_dup", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id=" S_QA1 ", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_dup:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_dup.exception.code, "INSUFFICIENT_DISTINCT_REVIEWERS")

            # Tier-2 P1: On new redteam manifests (require_phase2a_independent=True), receipt missing explicit review_mode="INDEPENDENT" is rejected!
            ev2_no_mode = bd / "staging" / "ev_qa2_nomode.jsonl"
            ev2_no_mode.write_text(json.dumps({"finding_id": "F_01", "chapter_id": 1, "session_id": "S_QA2", "reader_readback_sha": live_sha, "verdict": "PASS"}) + "\n", encoding="utf-8")
            _write_ledger(base + [
                self._ledger_rec("f_q1", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_q2_nm", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA2", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa2_nomode.jsonl"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_nm:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_nm.exception.code, "INSUFFICIENT_DISTINCT_REVIEWERS")

            # With 2 distinct evidence-bound reviewers (explicit Phase 2a INDEPENDENT receipts) -> PASS
            ev2 = bd / "staging" / "ev_qa2.jsonl"
            ev2.write_text(json.dumps({"finding_id": "F_01", "chapter_id": 1, "session_id": "S_QA2", "review_mode": "INDEPENDENT", "reader_readback_sha": live_sha, "verdict": "PASS"}) + "\n", encoding="utf-8")
            ev2_rt = bd / "staging" / "ev_qa2_rt.jsonl"
            ev2_rt.write_text(json.dumps({"finding_id": "F_01", "chapter_id": 1, "session_id": "S_QA2", "review_mode": "REDTEAM_CHALLENGE", "reader_readback_sha": live_sha, "verdict": "PASS"}) + "\n", encoding="utf-8")
            _write_ledger(base + [
                self._ledger_rec("f_q1", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_q2", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA2", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa2.jsonl"),
            ])
            rc_2r, res_2r, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(rc_2r, 0)
            self.assertEqual(res_2r["gate"], "A51_PASS")

            # Tier-2 P1-4: KEEP-closed finding in scope STILL enforces expected_reviewers=2 (and rejects non-INDEPENDENT receipt)
            _write_ledger(base + [
                self._ledger_rec("f_keep_1", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="KEEP", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_keep_2_bad", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="KEEP", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA2", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa2_rt.jsonl"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_keep1:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_keep1.exception.code, "INSUFFICIENT_DISTINCT_REVIEWERS")

            # Q2 (F08): On new redteam manifests (require_phase2a_independent=True), withdrawn REDTEAM_CHALLENGE alone
            # CANNOT self-certify as reviewer #2 without a Phase 2a INDEPENDENT receipt!
            _write_ledger(base + [
                self._ledger_rec("f_q1_rt", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_q2_rt", 1, "patched", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="UNRESOLVED", review_mode="REDTEAM_CHALLENGE", verdict="PASS", blocking_level="A", session_id="S_QA2", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa2_rt.jsonl"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_q2:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_q2.exception.code, "INSUFFICIENT_DISTINCT_REVIEWERS")

            # Q2 Legacy Compat: Legacy manifests without require_phase2a_independent STILL accept evidence-bound withdrawn REDTEAM_CHALLENGE
            man_p_q2 = pkg_dir / "review_pkg_manifest.json"
            orig_man_q2 = man_p_q2.read_bytes()
            legacy_man = json.loads(orig_man_q2.decode("utf-8"))
            legacy_man.pop("require_phase2a_independent", None)
            if isinstance(legacy_man.get("dual_review_scope"), dict):
                legacy_man["dual_review_scope"].pop("require_phase2a_independent", None)
            _write_json(man_p_q2, legacy_man)
            rc_rt_wd, res_rt_wd, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(rc_rt_wd, 0)
            self.assertEqual(res_rt_wd["gate"], "A51_PASS")
            man_p_q2.write_bytes(orig_man_q2)

            # Tier-2 P1-2: When review_pkg_manifest.json exists, evidence_ref SHA alone CANNOT substitute for wave review_package_sha256
            ev1_sha = c.sha256_file(ev1)
            _write_ledger(base + [
                self._ledger_rec("f_q1_sub", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=ev1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_q2_sub", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA2", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa2.jsonl"),
            ])
            with self.assertRaises(c.UNTWError) as ctx_sub:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_sub.exception.code, "REVIEW_PACKAGE_SHA_MISMATCH")

            # Tier-2 P1-6: Corrupt wave JSON fails closed even if its SHA matches review_pkg_manifest.json
            _write_ledger(base + [
                self._ledger_rec("f_q1", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA1", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa1.jsonl"),
                self._ledger_rec("f_q2", 1, "verified", input_sha=live_sha, reader_sha=live_sha, finding_id="F_01", action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", session_id="S_QA2", review_pkg_sha=w1_sha, evidence_ref="staging/ev_qa2.jsonl"),
            ])
            w1_p = pkg_dir / pkg_res["waves"][0]["relpath"]
            man_p = pkg_dir / "review_pkg_manifest.json"
            orig_w1_bytes = w1_p.read_bytes()
            orig_man_bytes = man_p.read_bytes()
            bad_w1_bytes = b"{not valid json"
            w1_p.write_bytes(bad_w1_bytes)
            man_doc = json.loads(orig_man_bytes.decode("utf-8"))
            man_doc["waves"][0]["review_package_sha256"] = c.sha256_bytes(bad_w1_bytes)
            _write_json(man_p, man_doc)
            with self.assertRaises(c.UNTWError) as ctx_corrupt_w:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_corrupt_w.exception.code, "INVALID_REVIEW_PKG_MANIFEST")
            w1_p.write_bytes(orig_w1_bytes)
            man_p.write_bytes(orig_man_bytes)

            # Tier-2 P1-1: Omitting pinned style_projection from delivery receipt file_shas MUST still fail closed in check-a51
            rcpt_p = bd / "deliveries" / "DEL_1_receipt.json"
            orig_rcpt = rcpt_p.read_bytes()
            rcpt_mod = json.loads(orig_rcpt.decode("utf-8"))
            rcpt_mod["file_shas"].pop("W3_DIRECT_BRIEF.md", None)
            _write_json(rcpt_p, rcpt_mod)
            with self.assertRaises(c.UNTWError) as ctx_st_omit:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u13_a51", "--batch", bid])
            self.assertEqual(ctx_st_omit.exception.code, "DELIVERY_RECEIPT_DRIFT")
            rcpt_p.write_bytes(orig_rcpt)

    def test_adoption_json_xml_diagnose_and_recurring_newterms(self) -> None:
        import untw as untw_cli
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            # 1. Arbitrary JSON & XML glossary + continuity adoption scan (and XXE rejection)
            ad_dir = Path(tmp) / "legacy_drop"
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
            (bd / "history" / "intent_test_1.json").write_text("{}", encoding="utf-8")
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc_warn = untw_cli.main(["diagnose", "--workspace", str(ws), "--novel", "u13_diag", "--json"])
            self.assertEqual(rc_warn, 0)
            diag_warn = json.loads(buf2.getvalue())
            self.assertEqual(diag_warn["status"], "WARN")
            self.assertTrue(any("PENDING_WAL_INTENTS:u13_diag:1" in x for x in diag_warn["issues"]))
            (bd / "history" / "intent_test_1.json").unlink()

            # 3. merge-w3-direct emits recurring_or_conflicting_newterms across >= 2 chunks
            mg = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            prof = json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            ddir = bd / "deliveries" / "DEL_M"
            AgentDirectAdapter().serialize_delivery(out_dir=ddir, source_clean_path=bd / "SOURCE_CLEAN.txt", master_glossary=mg, novel_profile=prof, style_text="Neutral.", batch_id=bid)
            w2d = bd / "staging" / "w2d.json"
            _write_json(w2d, {"decisions": []})
            rcpt = bd / "deliveries" / "DEL_M_receipt.json"
            _write_json(rcpt, {"novel_id": "u13_diag", "edition_id": "ed1", "batch_id": bid, "delivery_id": "DEL_M", "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json")})
            integrity._dispatch(["--workspace", str(ws), "verify-w2-delivery", "--novel", "u13_diag", "--batch", bid, "--out-dir", str(ddir), "--delivery-receipt", str(rcpt), "--w2-decisions", str(w2d)])
            batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", "u13_diag", "--batch", bid, "--chunk-size", "1"])
            w3_dir = bd / "staging" / "w3_chunks"
            for cid, ch_txt in [("chunk_001", "Chapter 1: One\n\nLin Feng departed for Starfall Peak.\n"), ("chunk_002", "Chapter 2: Two\n\nLin Feng returned from Starfall Peak.\n")]:
                batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "u13_diag", "--batch", bid])
                (w3_dir / f"{cid}_1.txt").write_text(ch_txt, encoding="utf-8")
                (w3_dir / f"newterms_{cid}_1.tsv").write_text("source\ttarget\tcategory\n星陨峰\tStarfall Peak\tlocation\n", encoding="utf-8")
                integrity._dispatch(["--workspace", str(ws), "validate-w3-chunk", "--novel", "u13_diag", "--batch", bid, "--chunk", cid])
            _, m_res, _ = integrity._dispatch(["--workspace", str(ws), "merge-w3-direct", "--novel", "u13_diag", "--batch", bid])
            rec_nts = m_res["recurring_or_conflicting_newterms"]
            self.assertEqual(len(rec_nts), 1)
            self.assertEqual(rec_nts[0]["source"], "星陨峰")
            self.assertEqual(rec_nts[0]["chunk_count"], 2)
            self.assertFalse(rec_nts[0]["conflicting"])

            # 4. Multiline split emits reindexed_negative_keep_warnings when numeric NEGATIVE_KEEP sits below split line
            integrity._dispatch(["--workspace", str(ws), "intake-raw0", "--novel", "u13_diag", "--batch", bid, "--raw0", str(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt"), "--delivery-id", "DEL_M"])
            from core.workflow.helpers import guarded_patch
            nk_p = nd / "NEGATIVE_KEEP.jsonl"
            nk_p.write_text(json.dumps({"keep_id": "NK_1", "chapter_id": 2, "scope": "line", "coord_mode": "absolute_line", "anchor_ref": "L6", "source_exact": "Starfall Peak", "verdict_tag": "INTENTIONAL_KEEP", "reason": "test"}) + "\n", encoding="utf-8")
            pf = bd / "staging" / "split_patch.json"
            _write_json(pf, {
                "expected_before_sha": c.sha256_file(bd / "Reader_CURRENT.txt"),
                "actor": "w4_patch",
                "hunks": [{"chapter_id": 1, "expected_before": "Lin Feng departed for Starfall Peak.", "after": "Lin Feng departed.\nHe headed for Starfall Peak.", "reason": "split paragraph"}],
            })
            _, gp_res, _ = guarded_patch._dispatch(["--workspace", str(ws), "apply-reader", "--novel", "u13_diag", "--batch", bid, "--patch-file", str(pf)])
            self.assertTrue(gp_res["edits"][0]["line_count_changed"])
            self.assertEqual(len(gp_res["reindexed_negative_keep_warnings"]), 1)
            self.assertEqual(gp_res["reindexed_negative_keep_warnings"][0]["keep_id"], "NK_1")

    def test_w5_b2_alt_radar_window_index_and_b3_reduce_staging_check_only(self):
        """Track B2-Alt (slice-window --radar) & Track B3 (reduce-staging --check-only) UNTW schema parity."""
        with tempfile.TemporaryDirectory() as td:
            ws = _make_ws(Path(td))
            nd, bd, bid = _seed_batch(
                ws,
                "u_w5_b23",
                [
                    (1, "One", "林风出发。"),
                    (2, "Two", "林风驻足。"),
                    (3, "Three", "林风归来。"),
                ],
                terms=[_make_term("T1", "林风", "Lin Feng")],
            )
            reader_txt = (
                "Chapter 1: One\n"
                "Lin Feng departed.\n"
                "Line with stray token here.\n"
                "\n"
                "Chapter 2: Two\n"
                "Lin Feng paused.\n"
                "\n"
                "Chapter 3: Three\n"
                "Lin Feng returned.\n"
                "Final line of chapter three with long prose " + ("very long " * 20) + ".\n"
            )
            (bd / "RAW0.txt").write_text(reader_txt, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(reader_txt, encoding="utf-8", newline="\n")
            rdr_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            live_auth = c.get_live_authority_version(nd)

            radar_p = bd / "staging" / "radar.jsonl"
            radar_rows = [
                {"candidate_id": "RAD_0001", "kind": "watchlist_hit", "chapter_id": 1, "coord_mode": "absolute_line", "anchor": "L2",
                 "context_sentences": ["Chapter 1: One", "Lin Feng departed.", "Line with stray token here."],
                 "detail": {"term_source": "风", "branch": "C", "expected_target": "Feng", "ordinary_senses_note": "Ordinary wind kept as wind.", "guard": "keep_ordinary"},
                 "semantic_verdict": None},
                {"candidate_id": "RAD_0002", "kind": "strays", "chapter_id": 1, "coord_mode": "absolute_line", "anchor": "L3",
                 "context_sentences": ["Lin Feng departed.", "Line with stray token here.", ""],
                 "detail": {"line_text": "Line with stray token here."},
                 "semantic_verdict": None},
                {"candidate_id": "RAD_0003", "kind": "terms", "chapter_id": 1, "coord_mode": "nonempty_index", "anchor": "P2",
                 "context_sentences": ["Lin Feng departed."],
                 "detail": {"target": "Lin Feng", "source_context_sentences": ["林风出发。"]},
                 "semantic_verdict": None},
                {"candidate_id": "RAD_0004", "kind": "strays", "chapter_id": 2, "coord_mode": "absolute_line", "anchor": "L6",
                 "context_sentences": ["Lin Feng paused."],
                 "detail": {},
                 "semantic_verdict": None},
                {"candidate_id": "RAD_0005", "kind": "chapter_boundary_anomaly", "chapter_id": 3, "coord_mode": "absolute_line", "anchor": "L9",
                 "context_sentences": ["第3章 Three"],
                 "detail": {"file": "SOURCE_CLEAN.txt", "anomaly": "prefix_attached", "line_text": "第3章 Three"},
                 "semantic_verdict": None},
                {"candidate_id": "RAD_0006", "kind": "number_mismatch", "chapter_id": 3, "coord_mode": "absolute_line", "anchor": "L10",
                 "context_sentences": ["Final line of chapter three with long prose " + ("very long " * 20) + "."],
                 "detail": {"missing_from_reader": ["99"]},
                 "semantic_verdict": None},
                {"candidate_id": "RAD_0007", "kind": "watchlist_hit", "chapter_id": 3, "coord_mode": "anchor_quote", "anchor": "Lin Feng returned.",
                 "context_sentences": ["Lin Feng returned."],
                 "detail": {"term_source": "风", "branch": "C", "expected_target": "Feng", "ordinary_senses_note": "Custom exception note ch3."},
                 "semantic_verdict": None},
            ]
            radar_p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in radar_rows) + "\n", encoding="utf-8")
            radar_sha_before = c.sha256_file(radar_p)

            # 1. Hard mode guards
            with self.assertRaises(c.UNTWError) as ctx_bl:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w4-blind-reader", "--out-dir", str(bd / "staging" / "blind_rad"),
                    "--radar", str(radar_p),
                ])
            self.assertEqual(ctx_bl.exception.code, "BLIND_CONTEXT_CONTAMINATED")

            with self.assertRaises(c.UNTWError) as ctx_w2:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                    "--chapters", "1-2", "--mode", "w2-source", "--out-dir", str(bd / "staging" / "w2_rad"),
                    "--radar", str(radar_p),
                ])
            self.assertEqual(ctx_w2.exception.code, "INVALID_FLAG_FOR_MODE")

            # 2. Non-contiguous 1,3 window with --radar
            out_nc = bd / "staging" / "w4_nc_1_3"
            _, res_nc, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                "--chapters", "1,3", "--mode", "w4-semantic", "--out-dir", str(out_nc),
                "--radar", str(radar_p),
            ])
            self.assertEqual(c.sha256_file(radar_p), radar_sha_before)
            self.assertIn("radar_window_index", res_nc)
            idx_doc = json.loads((out_nc / "radar_window_index.json").read_text(encoding="utf-8"))
            self.assertEqual(
                set(idx_doc.keys()),
                {
                    "schema_version", "semantic_evidence_notice", "provenance_mode", "novel_id", "batch_id",
                    "radar_source_relpath", "radar_source_sha256", "live_reader_sha256", "live_source_sha256",
                    "unverified_anchor_count", "window_chapters", "total_hits", "counts_by_kind",
                    "watchlist_notes", "hits",
                },
            )
            self.assertEqual(idx_doc["semantic_evidence_notice"], "INDEX_ONLY_NOT_SEMANTIC_SUBSTITUTE")
            self.assertEqual(idx_doc["total_hits"], 6)
            by_cid = {h["candidate_id"]: h for h in idx_doc["hits"]}
            self.assertEqual(by_cid["RAD_0001"]["reader_slice_line"], 2)
            self.assertEqual(by_cid["RAD_0002"]["reader_slice_line"], 3)
            self.assertIsNone(by_cid["RAD_0003"]["reader_slice_line"])
            self.assertIsNone(by_cid["RAD_0005"]["reader_slice_line"])
            slice_lines = (out_nc / "reader_slice.txt").read_text(encoding="utf-8").splitlines()
            r6_line = by_cid["RAD_0006"]["reader_slice_line"]
            self.assertIsNotNone(r6_line)
            self.assertIn("Final line of chapter three", slice_lines[r6_line - 1])
            self.assertLessEqual(len(by_cid["RAD_0006"]["reader_snippet"]), 100)
            self.assertIsNone(by_cid["RAD_0007"]["reader_slice_line"])
            self.assertEqual(by_cid["RAD_0007"]["detail"]["ordinary_senses_note"], "Custom exception note ch3.")

            # 3. Track B3: reduce-staging --check-only (0 disk writes!)
            ev_art = bd / "staging" / "ev_receipt.txt"
            ev_art.write_text("verified untw evidence\n", encoding="utf-8")
            ev_sha = c.sha256_file(ev_art)
            w4_in = bd / "staging" / "w4_chk.jsonl"
            w4_in.write_text("\n".join([
                json.dumps({"record_type": "chapter_done", "chapter_id": 1, "state": "clean", "covered_100pct": True, "authority_version": live_auth, "reader_sha256": rdr_sha}),
                json.dumps({"finding_id": "F1", "chapter_id": 1, "family_id": "FAM_A", "blocking_level": "blocking", "reason": "test", "authority_version": live_auth, "reader_sha256": rdr_sha}),
                json.dumps({
                    "record_type": "task_result", "work_order_id": "WO1", "role": "w4-chunk-semantic-reviewer", "status": "DONE",
                    "covered_scope": [1, 2], "authority_version": live_auth, "reader_sha256": rdr_sha,
                    "selected_tools": [{"tool_id": "rg", "capability": "search", "scope": "staging/", "expected_evidence": "receipt"}],
                    "tool_receipts": [{"tool_id": "ripgrep", "status": "EXECUTED", "locator": "staging/ev_receipt.txt", "exit_code": 0, "output_sha256": ev_sha}],
                }),
            ]) + "\n", encoding="utf-8")

            for lf in (
                nd / ".novel_commit.lock",
                ws / "core" / "shared" / "system_patches" / ".system.lock",
                ws / "core" / "shared" / "system_patches" / "active_helpers.json",
            ):
                if lf.exists():
                    lf.unlink()
            before_files = {p.relative_to(ws).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in ws.rglob("*") if p.is_file()}
            unused_out = bd / "staging" / "must_not_be_created.json"

            _, chk_res, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "u_w5_b23", "--batch", bid,
                "--stage", "w4", "--inputs", str(w4_in), "--out", str(unused_out), "--check-only",
            ])
            after_files = {p.relative_to(ws).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in ws.rglob("*") if p.is_file()}
            self.assertEqual(before_files, after_files)  # 0 disk writes across entire workspace (incl. helper leases)!
            self.assertFalse(unused_out.exists())
            self.assertEqual(chk_res["status"], "OK")
            self.assertTrue(chk_res["check_only"])
            self.assertEqual(chk_res["verification_level"], "SCHEMA_AND_STRUCTURAL_ONLY_NOT_SEMANTIC_PASS")
            self.assertEqual(chk_res["findings_count"], 1)
            self.assertEqual(chk_res["chapter_done_count"], 1)
            self.assertEqual(chk_res["covered_scope_count"], 2)
            self.assertEqual(chk_res["task_result_count"], 1)
            self.assertEqual(chk_res["tool_obligations_checked"], 1)

            # Blind QA P1 #2: incomplete / non-terminal TASK_RESULT & invalid/out-of-active covered_scope MUST fail closed!
            w4_empty_tr = bd / "staging" / "w4_empty_tr.jsonl"
            w4_empty_tr.write_text(json.dumps({"record_type": "task_result"}) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_etr:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "u_w5_b23", "--batch", bid,
                    "--stage", "w4", "--inputs", str(w4_empty_tr), "--check-only",
                ])
            self.assertEqual(ctx_etr.exception.code, "INVALID_TASK_RESULT")

            w4_running_tr = bd / "staging" / "w4_running_tr.jsonl"
            w4_running_tr.write_text(
                "\n".join([
                    json.dumps({"record_type": "chapter_done", "chapter_id": 1, "authority_version": live_auth, "reader_sha256": rdr_sha}),
                    json.dumps({"record_type": "task_result", "work_order_id": "WO1", "role": "w4-chunk-semantic-reviewer", "status": "RUNNING", "covered_scope": [999, -1], "authority_version": live_auth, "reader_sha256": rdr_sha}),
                ]) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(c.UNTWError) as ctx_run:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "u_w5_b23", "--batch", bid,
                    "--stage", "w4", "--inputs", str(w4_running_tr), "--check-only",
                ])
            self.assertEqual(ctx_run.exception.code, "INVALID_TASK_RESULT")

            w4_oob_scope = bd / "staging" / "w4_oob_scope.jsonl"
            w4_oob_scope.write_text(
                json.dumps({"record_type": "task_result", "work_order_id": "WO1", "role": "w4-chunk-semantic-reviewer", "status": "DONE", "covered_scope": [999, -1], "authority_version": live_auth, "reader_sha256": rdr_sha}) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(c.UNTWError) as ctx_oob:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "u_w5_b23", "--batch", bid,
                    "--stage", "w4", "--inputs", str(w4_oob_scope), "--check-only",
                ])
            self.assertEqual(ctx_oob.exception.code, "INVALID_COVERED_SCOPE")

            # Blind QA P2 #6: stale radar MUST fail closed (legacy line shift + provenance sidecar)
            shifted_reader = reader_txt.replace("Lin Feng departed.\n", "Lin Feng departed.\nInserted extra line before locus.\n", 1)
            (bd / "Reader_CURRENT.txt").write_text(shifted_reader, encoding="utf-8", newline="\n")
            with self.assertRaises(c.UNTWError) as ctx_stale_rad:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                    "--chapters", "1", "--mode", "w4-semantic", "--out-dir", str(bd / "staging" / "w4_stale_rad"),
                    "--radar", str(radar_p),
                ])
            self.assertEqual(ctx_stale_rad.exception.code, "STALE_RADAR_INPUT")

            (bd / "Reader_CURRENT.txt").write_text(reader_txt, encoding="utf-8", newline="\n")
            scan_rad = bd / "staging" / "radar_scanned.jsonl"
            from core.workflow.helpers import radar as _radar_mod  # noqa: PLC0415
            _radar_mod._dispatch([
                "--workspace", str(ws), "scan", "--novel", "u_w5_b23", "--batch", bid,
                "--out", str(scan_rad),
            ])
            self.assertTrue(scan_rad.with_name(scan_rad.name + ".provenance.json").is_file())
            (bd / "Reader_CURRENT.txt").write_text(reader_txt.replace("departed", "set out"), encoding="utf-8", newline="\n")
            with self.assertRaises(c.UNTWError) as ctx_prov:
                batch._dispatch([
                    "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                    "--chapters", "1", "--mode", "w4-semantic", "--out-dir", str(bd / "staging" / "w4_stale_prov"),
                    "--radar", str(scan_rad),
                ])
            self.assertEqual(ctx_prov.exception.code, "STALE_RADAR_INPUT")
            (bd / "Reader_CURRENT.txt").write_text(reader_txt, encoding="utf-8", newline="\n")

            with self.assertRaises(c.UNTWError) as ctx_no_out:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "u_w5_b23", "--batch", bid,
                    "--stage", "w4", "--inputs", str(w4_in),
                ])
            self.assertEqual(ctx_no_out.exception.code, "MISSING_REQUIRED_OUT")

            w4_bad_to = bd / "staging" / "w4_badto.jsonl"
            w4_bad_to.write_text(json.dumps({
                "record_type": "task_result", "work_order_id": "WO1", "role": "w4-chunk-semantic-reviewer", "status": "DONE",
                "covered_scope": [1], "authority_version": live_auth, "reader_sha256": rdr_sha,
                "selected_tools": [{"tool_id": "rg", "capability": "search", "scope": "staging/", "expected_evidence": "receipt"}],
                "tool_receipts": [{"tool_id": "ripgrep", "status": "EXECUTED", "locator": "staging/missing.txt", "exit_code": 0, "output_sha256": "0" * 64}],
            }) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_badto:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "u_w5_b23", "--batch", bid,
                    "--stage", "w4", "--inputs", str(w4_bad_to), "--check-only",
                ])
            self.assertEqual(ctx_badto.exception.code, "INVALID_TOOL_OBLIGATIONS")


if __name__ == "__main__":
    unittest.main()

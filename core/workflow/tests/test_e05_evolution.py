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

            # 6. F08: build-review-pkg retires redteam/disjoint/expected_reviewers=2; single-reviewer scene scope works;
            # archived legacy QA2 manifests remain 100% read-only compatible in check-a51!
            items_p = bd / "staging" / "rt_items.json"
            _write_json(items_p, [{"finding_id": "F_01", "chapter_id": 1, "line": 3, "blocking_level": "A", "reader": "Lin Feng arrived at Azure Cloud City."}])
            with self.assertRaises(c.UNTWError) as ctx_er:
                batch._dispatch([
                    "--workspace", str(ws), "build-review-pkg", "--novel", "u13_a51", "--batch", bid,
                    "--items", str(items_p), "--out-dir", str(bd / "staging" / "pkg_bad"),
                    "--review-topology", "redteam", "--expected-reviewers", "1",
                ])
            self.assertEqual(ctx_er.exception.code, "QA2_RETIRED")

            pkg_dir = bd / "staging" / "pkg_rt"
            _, pkg_res, _ = batch._dispatch([
                "--workspace", str(ws), "build-review-pkg", "--novel", "u13_a51", "--batch", bid,
                "--items", str(items_p), "--out-dir", str(pkg_dir),
                "--authority-scope", "scene", "--scene-radius", "1", "--review-topology", "single",
            ])
            self.assertEqual(pkg_res["recommended_topology"], "1_SINGLE")
            self.assertEqual(pkg_res["expected_reviewers"], 1)
            self.assertEqual(pkg_res["authority_scope_effective"], "scene")
            # Simulate archived legacy v1.4.x 2_PRIMARY_PLUS_REDTEAM manifest on disk to verify read-only compat in check-a51
            man_rt_p = pkg_dir / "review_pkg_manifest.json"
            man_rt_doc = json.loads(man_rt_p.read_text(encoding="utf-8"))
            man_rt_doc["recommended_topology"] = "2_PRIMARY_PLUS_REDTEAM"
            man_rt_doc["expected_reviewers"] = 2
            man_rt_doc["require_phase2a_independent"] = True
            man_rt_doc["dual_review_scope"] = {
                "scope_version": 2,
                "finding_ids": ["F_01"],
                "require_phase2a_independent": True,
            }
            man_rt_doc["qa2_waves"] = list(pkg_res["waves"])
            _write_json(man_rt_p, man_rt_doc)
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
            bad_w1_sha = c.sha256_bytes(bad_w1_bytes)
            man_doc["waves"][0]["review_package_sha256"] = bad_w1_sha
            if man_doc.get("qa2_waves"):
                man_doc["qa2_waves"][0]["review_package_sha256"] = bad_w1_sha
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
            # F01: without provenance sidecar or detail.line_text, legacy context_sentences-only rows
            # MUST NOT certify exact reader_slice_line (anchor_unverified=True), while detail.line_text DOES certify!
            self.assertIsNone(by_cid["RAD_0001"]["reader_slice_line"])
            self.assertTrue(by_cid["RAD_0001"]["anchor_unverified"])
            self.assertEqual(by_cid["RAD_0002"]["reader_slice_line"], 3)
            self.assertFalse(by_cid["RAD_0002"].get("anchor_unverified", False))
            self.assertIsNone(by_cid["RAD_0003"]["reader_slice_line"])
            self.assertIsNone(by_cid["RAD_0005"]["reader_slice_line"])
            self.assertIsNone(by_cid["RAD_0006"]["reader_slice_line"])
            self.assertTrue(by_cid["RAD_0006"]["anchor_unverified"])
            self.assertLessEqual(len(by_cid["RAD_0006"]["reader_snippet"]), 100)
            self.assertIsNone(by_cid["RAD_0007"]["reader_slice_line"])
            self.assertEqual(idx_doc["unverified_anchor_count"], 2)

            # With valid provenance sidecar (fresh radar.py scan), ALL absolute_line anchors certify exact slice_line!
            prov_p = radar_p.with_name(radar_p.name + ".provenance.json")
            _write_json(prov_p, {
                "schema_version": 1,
                "novel_id": "u_w5_b23",
                "batch_id": bid,
                "radar_sha256": radar_sha_before,
                "reader_sha256": rdr_sha,
                "source_sha256": c.sha256_file(bd / "SOURCE_CLEAN.txt"),
            })
            out_nc_prov = bd / "staging" / "w4_nc_1_3_prov"
            batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                "--chapters", "1,3", "--mode", "w4-semantic", "--out-dir", str(out_nc_prov),
                "--radar", str(radar_p),
            ])
            idx_prov = json.loads((out_nc_prov / "radar_window_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_prov["unverified_anchor_count"], 0)
            by_cid_p = {h["candidate_id"]: h for h in idx_prov["hits"]}
            self.assertEqual(by_cid_p["RAD_0001"]["reader_slice_line"], 2)
            self.assertEqual(by_cid_p["RAD_0002"]["reader_slice_line"], 3)
            slice_lines = (out_nc_prov / "reader_slice.txt").read_text(encoding="utf-8").splitlines()
            r6_line = by_cid_p["RAD_0006"]["reader_slice_line"]
            self.assertIsNotNone(r6_line)
            self.assertIn("Final line of chapter three", slice_lines[r6_line - 1])
            prov_p.unlink()

            # F01 exact regression test: inserting a non-empty line at L2 shifts real L3 -> L4,
            # leaving neighboring sentence ("Lin Feng departed.") at L3; legacy context_sentences MUST NOT certify L3!
            f01_rad = bd / "staging" / "radar_f01_l2_insert.jsonl"
            f01_rad.write_text(
                json.dumps({
                    "candidate_id": "RAD_F01", "kind": "watchlist_hit", "chapter_id": 1,
                    "coord_mode": "absolute_line", "anchor": "L3",
                    "context_sentences": ["Lin Feng departed.", "Line with stray token here."],
                    "detail": {"term_source": "风", "branch": "C", "expected_target": "Feng"},
                }, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            f01_shifted = reader_txt.replace("Chapter 1: One\n", "Chapter 1: One\nInserted non-empty line at L2.\n", 1)
            (bd / "Reader_CURRENT.txt").write_text(f01_shifted, encoding="utf-8", newline="\n")
            f01_out = bd / "staging" / "w4_f01_out"
            batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "u_w5_b23", "--batch", bid,
                "--chapters", "1", "--mode", "w4-semantic", "--out-dir", str(f01_out),
                "--radar", str(f01_rad),
            ])
            f01_idx = json.loads((f01_out / "radar_window_index.json").read_text(encoding="utf-8"))
            self.assertEqual(f01_idx["unverified_anchor_count"], 1)
            self.assertIsNone(f01_idx["hits"][0]["reader_slice_line"])
            self.assertTrue(f01_idx["hits"][0]["anchor_unverified"])
            self.assertEqual(f01_idx["hits"][0]["anchor"], "L3")
            self.assertEqual(f01_idx["hits"][0]["candidate_id"], "RAD_F01")
            (bd / "Reader_CURRENT.txt").write_text(reader_txt, encoding="utf-8", newline="\n")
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


class TestW5PipelineOptF08ProfanityUNTW(unittest.TestCase):
    """Comprehensive AC-9..AC-14 coverage for UNTW: F08+Q2, WP-2 optimizations, F06/F07, WP-4 multilingual profanity."""

    def _seed_batch(
        self,
        ws: Path,
        novel: str,
        *,
        target_lang: str = "vi",
        qa_mode: str = "full_mode",
        review_scope: str = "all",
        independent_qa: str = "auto",
    ) -> tuple[Path, Path, str, str]:
        batch._dispatch([
            "--workspace", str(ws), "init-novel", "--novel", novel,
            "--source-lang", "zh", "--target-lang", target_lang,
            "--w3-lane", "agent_direct", "--qa-mode", qa_mode, "--review-scope", review_scope,
        ])
        nd = ws / "novels" / novel
        src = nd / "SOURCE" / "ORIGINAL" / "ch1_2.txt"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(
            "第1章 起步\n林风走进青云城。\n他回头看了一眼。\n\n"
            "第2章 前行\n青云城外风雪交加。\n众人沉默前行。\n",
            encoding="utf-8",
            newline="\n",
        )
        _, res_s, _ = batch._dispatch([
            "--workspace", str(ws), "start", "--novel", novel, "--range", "1-2",
            "--session", "s_main", "--independent-qa", independent_qa,
        ])
        bid = res_s["batch_id"]
        bd = nd / "batches" / bid
        _, res_cs, _ = batch._dispatch([
            "--workspace", str(ws), "check-source", "--novel", novel, "--batch", bid,
            "--source", str(src), "--build-map",
        ])
        self.assertIn("volume_stats", res_cs)
        self.assertEqual(res_cs["volume_stats"]["chapter_count"], 2)
        self.assertIn("chapter_char_stats", res_cs["volume_stats"])
        (bd / "Reader_CURRENT.txt").write_text(
            "Chương 1: Khởi bước\nLâm Phong bước vào Thanh Vân Thành.\nHắn quay đầu nhìn một cái.\n\n"
            "Chương 2: Tiến bước\nNgoài Thanh Vân Thành gió tuyết mịt mù.\nMọi người lặng lẽ bước đi.\n",
            encoding="utf-8",
            newline="\n",
        )
        (bd / "RAW0.txt").write_bytes((bd / "Reader_CURRENT.txt").read_bytes())
        live_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
        bs = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
        bs["source_clean_sha"] = c.sha256_file(bd / "SOURCE_CLEAN.txt")
        bs["raw0_sha"] = live_sha
        bs["reader_current_sha"] = live_sha
        bs["lifecycle_flags"]["file_ready"] = True
        bs["lifecycle_flags"]["batch_effective"] = True
        for ch_k in ("1", "2"):
            bs.setdefault("chapters", {}).setdefault(ch_k, {})
            bs["chapters"][ch_k]["state"] = "verified"
            bs["chapters"][ch_k]["input_sha256"] = live_sha
            bs["chapters"][ch_k]["reviewed_authority_version"] = bs.get("authority_version", 1)
        bs["last_diffed_authority_version"] = bs.get("authority_version", 1)
        _write_json(bd / "BATCH_STATE.json", bs)
        return nd, bd, bid, live_sha

    def _base_ledger(self, live_sha: str, *, session_id: str = "s_w4") -> list[dict[str, Any]]:
        def _mk(op_id: str, ch: int | None, state: str, *, pass_id: str = "P1", action_status: str = "SUMMARY", rmode: str = "RADAR") -> dict[str, Any]:
            return {
                "operation_id": op_id, "pass_id": pass_id, "chapter_id": ch,
                "state": state, "input_sha256": live_sha, "coord_mode": "anchor_quote",
                "action": "verify", "family_id": None, "finding_id": None,
                "root_issue_id": None, "candidate_key": None,
                "owner_job": "JOB3_REVIEW_ONLY", "consumer": "check_a51",
                "action_status": action_status, "review_mode": rmode, "verdict": "PASS",
                "review_package_sha256": None, "reader_readback_sha": live_sha,
                "blocking_level": "NONE", "fix_loop_count": 0,
                "scope_expansion_reason": None, "evidence_ref": None,
                "readback_sha": live_sha, "session_id": session_id,
                "timestamp": "2026-12-11T00:00:00Z",
            }
        rows: list[dict[str, Any]] = []
        for ch in (1, 2):
            rows.append(_mk(f"OP_R_{ch}", ch, "radar_done", pass_id="L1", rmode="RADAR"))
            rows.append(_mk(f"OP_S_{ch}", ch, "semantic_reviewed", pass_id="L2", rmode="SELF_REVIEW"))
        rows.append(_mk("OP_W1W4_SUM", None, "summary", pass_id="W1-W4", rmode="SELF_REVIEW"))
        return rows

    def test_f08_q2_matrix_off_anti_waiver_contamination_and_subjective_firewall(self) -> None:
        from core.workflow.helpers import export as _export  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))

            # 1. light_mode rejects --independent-qa on fail-closed
            batch._dispatch([
                "--workspace", str(ws), "init-novel", "--novel", "u_light_clash",
                "--source-lang", "zh", "--target-lang", "vi",
                "--qa-mode", "light_mode", "--review-scope", "flagged_only",
            ])
            with self.assertRaises(c.UNTWError) as ctx_lm:
                batch._dispatch([
                    "--workspace", str(ws), "start", "--novel", "u_light_clash", "--range", "1-2",
                    "--session", "s_lm", "--qa-mode", "light_mode", "--independent-qa", "on",
                ])
            self.assertEqual(ctx_lm.exception.code, "LIGHT_MODE_INDEPENDENT_QA_CONFLICT")

            # 2. full_mode + --independent-qa off -> FULL_SEMANTIC_MAIN_ONLY, build-review-pkg blocked
            nd, bd, bid, live_sha = self._seed_batch(ws, "u_off_ok", independent_qa="off")
            items_p = bd / "staging" / "it.json"
            _write_json(items_p, [{"finding_id": "F1", "chapter_id": 1, "line": 2, "blocking_level": "A", "reader": "x"}])
            with self.assertRaises(c.UNTWError) as ctx_dis:
                batch._dispatch([
                    "--workspace", str(ws), "build-review-pkg", "--novel", "u_off_ok", "--batch", bid,
                    "--items", str(items_p), "--out-dir", str(bd / "staging" / "pkg_dis"),
                ])
            self.assertEqual(ctx_dis.exception.code, "INDEPENDENT_QA_DISABLED")

            def _wl(p: Path, rows: list[dict[str, Any]]) -> None:
                p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8", newline="\n")

            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(live_sha))
            rc_a51, res_a51, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_off_ok", "--batch", bid])
            self.assertEqual(rc_a51, 0)
            self.assertEqual(res_a51["verification_level"], "FULL_SEMANTIC_MAIN_ONLY")

            # 3. Anti-waiver: unresolved INDEPENDENT FAIL still blocks even when independent_qa_enabled == False
            fail_row = {
                "operation_id": "OP_FAIL_1", "pass_id": "L4", "chapter_id": 1,
                "state": "patched", "input_sha256": live_sha, "coord_mode": "anchor_quote",
                "action": "PATCH", "family_id": None, "finding_id": "F_UNRES",
                "root_issue_id": None, "candidate_key": None,
                "owner_job": "JOB3_REVIEW_ONLY", "consumer": "W4",
                "action_status": "UNRESOLVED", "review_mode": "INDEPENDENT", "verdict": "FAIL",
                "review_package_sha256": None, "reader_readback_sha": live_sha,
                "blocking_level": "A", "fix_loop_count": 0,
                "scope_expansion_reason": None, "evidence_ref": None,
                "readback_sha": live_sha, "session_id": "s_qa1",
                "timestamp": "2026-12-11T00:00:01Z",
            }
            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(live_sha) + [fail_row])
            with self.assertRaises(c.UNTWError) as ctx_aw:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_off_ok", "--batch", bid])
            self.assertEqual(ctx_aw.exception.code, "UNRESOLVED_INDEPENDENT_QA_FAIL")

            # 4. W3 translator self-grading in OFF mode requires fresh non-translator W4 semantic_reviewed
            # (and sticky contamination_flag=CONTAMINATED remains permanently blocked with BLIND_CONTEXT_CONTAMINATED)
            bs = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs["raw0_origin"] = "w3_direct"
            bs["w3_translator_sessions"] = ["s_w3_trans"]
            _write_json(bd / "BATCH_STATE.json", bs)
            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(live_sha, session_id="s_w3_trans"))
            with self.assertRaises(c.UNTWError) as ctx_cont:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_off_ok", "--batch", bid])
            self.assertEqual(ctx_cont.exception.code, "W3_CONTAMINATED_REQUIRES_FRESH_W4")
            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(live_sha, session_id="s_w4_fresh"))
            rc_cf, res_cf, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_off_ok", "--batch", bid])
            self.assertEqual(rc_cf, 0)
            self.assertEqual(res_cf["verification_level"], "FULL_SEMANTIC_MAIN_ONLY")
            bs["contamination_flag"] = "CONTAMINATED"
            _write_json(bd / "BATCH_STATE.json", bs)
            with self.assertRaises(c.UNTWError) as ctx_stick:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_off_ok", "--batch", bid])
            self.assertEqual(ctx_stick.exception.code, "BLIND_CONTEXT_CONTAMINATED")

            # 5. Q2 Firewall in ON mode: hard-bans OBJECTIVE_DEFECT, allows CANON_OR_STYLE_JUDGMENT (1..2 rounds)
            nd2, bd2, bid2, sha2 = self._seed_batch(ws, "u_q2_fw", independent_qa="on")
            adj_obj = bd2 / "staging" / "adj_obj.json"
            _write_json(adj_obj, {
                "receipt_kind": "single_qa_adjudication_receipt",
                "ceo_approved": True, "novel_id": "u_q2_fw", "batch_id": bid2,
                "chapter_id": 1, "finding_id": "F_Q2", "live_reader_sha": sha2,
                "disputing_sessions": ["s_qa1"], "counter_evidence_rounds": 1,
                "dispute_category": "OBJECTIVE_DEFECT",
                "primary_evidence_summary": "mistranslated", "decision_basis": "override",
            })
            fail_q2 = {
                "operation_id": "OP_Q2_F", "pass_id": "L4", "chapter_id": 1,
                "state": "patched", "input_sha256": sha2, "coord_mode": "anchor_quote",
                "action": "PATCH", "family_id": None, "finding_id": "F_Q2",
                "root_issue_id": None, "candidate_key": None,
                "owner_job": "JOB3_REVIEW_ONLY", "consumer": "W4",
                "action_status": "UNRESOLVED", "review_mode": "INDEPENDENT", "verdict": "FAIL",
                "review_package_sha256": None, "reader_readback_sha": sha2,
                "blocking_level": "A", "fix_loop_count": 0,
                "scope_expansion_reason": None, "evidence_ref": None,
                "readback_sha": sha2, "adjudication_receipt_ref": "staging/adj_obj.json",
                "session_id": "s_qa1", "timestamp": "2026-12-11T00:00:01Z",
            }
            _wl(bd2 / "QA_LEDGER.jsonl", self._base_ledger(sha2) + [fail_q2])
            with self.assertRaises(c.UNTWError) as ctx_obj:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_q2_fw", "--batch", bid2])
            self.assertEqual(ctx_obj.exception.code, "ADJUDICATION_OBJECTIVE_DEFECT_FORBIDDEN")

            adj_subj = bd2 / "staging" / "adj_subj.json"
            _write_json(adj_subj, {
                "receipt_kind": "single_qa_adjudication_receipt",
                "ceo_approved": True, "novel_id": "u_q2_fw", "batch_id": bid2,
                "chapter_id": 1, "finding_id": "F_Q2", "live_reader_sha": sha2,
                "disputing_sessions": ["s_qa1"], "counter_evidence_rounds": 2,
                "dispute_category": "CANON_OR_STYLE_JUDGMENT",
                "primary_evidence_summary": "Canon nickname choice confirmed by CEO",
                "decision_basis": "CEO style call after 2 counter-evidence rounds",
            })
            fail_q2_ok = dict(fail_q2, adjudication_receipt_ref="staging/adj_subj.json")
            _wl(bd2 / "QA_LEDGER.jsonl", self._base_ledger(sha2) + [fail_q2_ok])
            rc_q2_only, res_q2_only, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_q2_fw", "--batch", bid2])
            self.assertEqual(rc_q2_only, 0)
            # Astra P1-7: Q2 exception alone without actual live INDEPENDENT PASS stays FULL_SEMANTIC_MAIN_ONLY
            self.assertEqual(res_q2_only["verification_level"], "FULL_SEMANTIC_MAIN_ONLY")
            self.assertTrue(res_q2_only["adjudicated_subjective_exception"])
            # Adding an actual artifact-backed live-SHA INDEPENDENT PASS elevates to INDEPENDENT_VERIFIED cleanly
            ch2_art_u = bd2 / "staging" / "indep_ch2_verdicts.jsonl"
            ch2_art_u.write_text(
                json.dumps({
                    "chapter_id": 2, "finding_id": "F_CH2_OK", "review_mode": "INDEPENDENT",
                    "verdict": "PASS", "input_sha256": sha2, "reader_readback_sha": sha2, "session_id": "s_qa1",
                }) + "\n",
                encoding="utf-8",
                newline="\n",
            )
            ch2_art_u_sha = c.sha256_file(ch2_art_u)
            pass_q2_ch2 = dict(
                fail_q2, chapter_id=2, finding_id="F_CH2_OK", state="verified", action_status="FIX",
                verdict="PASS", blocking_level="B", review_package_sha256=ch2_art_u_sha,
                evidence_ref="staging/indep_ch2_verdicts.jsonl", adjudication_receipt_ref=None,
            )
            _wl(bd2 / "QA_LEDGER.jsonl", self._base_ledger(sha2) + [fail_q2_ok, pass_q2_ch2])
            rc_q2, res_q2, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_q2_fw", "--batch", bid2])
            self.assertEqual(rc_q2, 0)
            self.assertEqual(res_q2["verification_level"], "INDEPENDENT_VERIFIED")
            self.assertTrue(res_q2["adjudicated_subjective_exception"])

            # 6. Export propagates verification_level & close emits non-blocking w6_signals_summary
            out_exp = bd2 / "exports" / "exp_q2"
            rc_ex, res_ex, _ = _export._dispatch([
                "--workspace", str(ws), "w5-export", "--novel", "u_q2_fw", "--batch", bid2,
                "--publish-range", "1-2", "--out-dir", str(out_exp),
            ])
            self.assertEqual(rc_ex, 0)
            self.assertEqual(res_ex["verification_level"], "INDEPENDENT_VERIFIED")
            _, res_cl, _ = batch._dispatch([
                "--workspace", str(ws), "close", "--novel", "u_q2_fw", "--batch", bid2, "--session", "s_main",
            ])
            self.assertIn("w6_signals_summary", res_cl)

    def test_wp2_optimizations_prefs_and_wp4_multilingual_profanity(self) -> None:
        from core.workflow.helpers import export as _export, guarded_patch as _gp, radar as _radar  # noqa: PLC0415
        from core.workflow.tests import validate_schemas as _vs  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            nd, bd, bid, live_sha = self._seed_batch(ws, "u_opt_prof", target_lang="vi", independent_qa="on")

            # 1. Scoped prefs-set does not bump authority_version; novel override beats workspace default
            bs_before = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            auth_before = bs_before.get("authority_version", 1)
            batch._dispatch(["--workspace", str(ws), "prefs-set", "--scope", "workspace", "--default-independent-qa", "on", "--no-ask-lane", "on"])
            batch._dispatch(["--workspace", str(ws), "prefs-set", "--scope", "novel", "--novel", "u_opt_prof", "--default-independent-qa", "off", "--no-ask-qa", "on"])
            _, pg, _ = batch._dispatch(["--workspace", str(ws), "prefs-get"])
            self.assertEqual(pg["preferences"]["novel_prefs"]["u_opt_prof"]["independent_qa"], False)
            self.assertEqual(json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8")).get("authority_version", 1), auth_before)

            # 2. Compact 1-Record-Per-Line JSON on W2_SHARED_GLOBAL_TERMS + W2 pipe/slash sentinel
            mg = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            mg["terms"].append(_make_term("T_COMP", "青云城", "Thanh Vân Thành"))
            _write_json(nd / "MASTER_GLOSSARY.json", mg)
            _, sw_res, _ = batch._dispatch([
                "--workspace", str(ws), "slice-window", "--novel", "u_opt_prof", "--batch", bid,
                "--chapters", "1", "--mode", "w2-source", "--shared-global",
                "--out-dir", str(bd / "staging" / "w2_comp"),
            ])
            sg_files = list((bd / "staging").glob("W2_SHARED_GLOBAL_TERMS_*.json"))
            self.assertTrue(sg_files)
            self.assertTrue(all(len(ln) < 1024 for ln in sg_files[0].read_text(encoding="utf-8").splitlines()))

            w2_in = bd / "staging" / "w2_pipe.jsonl"
            w2_in.write_text(json.dumps({
                "record_type": "new_term", "term_cn": "张三|李四", "proposed_target": "Trương Tam / Lý Tứ",
                "category": "character", "chapters": [1],
            }) + "\n", encoding="utf-8")
            _, red_w2, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "u_opt_prof", "--batch", bid,
                "--stage", "w2", "--inputs", str(w2_in), "--out", str(bd / "staging" / "w2_red.json"),
            ])
            w2_red_doc = json.loads((bd / "staging" / "w2_red.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(w2_red_doc.get("w2_pipe_slash_alias_warnings", [])), 1)

            # 3. reduce-staging --stage w4-qa rejects MISSING_SESSION_ID and accepts line_anchor
            qa_bad = bd / "staging" / "qa_nosess.jsonl"
            qa_bad.write_text(json.dumps({"finding_id": "F1", "chapter_id": 1, "verdict": "PASS"}) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_ms:
                batch._dispatch([
                    "--workspace", str(ws), "reduce-staging", "--novel", "u_opt_prof", "--batch", bid,
                    "--stage", "w4-qa", "--inputs", str(qa_bad), "--check-only",
                ])
            self.assertEqual(ctx_ms.exception.code, "MISSING_SESSION_ID")

            qa_ok = bd / "staging" / "qa_ok.jsonl"
            qa_ok.write_text(
                json.dumps({"finding_id": "F1", "chapter_id": 1, "verdict": "PASS", "session_id": "s_qa1", "line_anchor": 2}) + "\n"
                + json.dumps({
                    "record_type": "task_result", "work_order_id": "WO_QA1", "role": "independent-qa-reviewer",
                    "status": "DONE", "covered_scope": [1], "authority_version": auth_before, "reader_sha256": live_sha,
                }) + "\n",
                encoding="utf-8",
            )
            _, red_qa, _ = batch._dispatch([
                "--workspace", str(ws), "reduce-staging", "--novel", "u_opt_prof", "--batch", bid,
                "--stage", "w4-qa", "--inputs", str(qa_ok), "--check-only",
            ])
            self.assertEqual(red_qa["status"], "OK")

            # 4. commit-deltas --check-only produces ZERO disk writes
            delta_p = bd / "staging" / "chk_delta.jsonl"
            delta_p.write_text(json.dumps({
                "target_file": "MASTER_GLOSSARY.json", "op": "upsert",
                "term": _make_term("T_DRY", "玄铁", "Huyền Thiết"),
            }) + "\n", encoding="utf-8")
            def _snap_tree(root: Path) -> dict[str, str]:
                return {str(p.relative_to(root)): c.sha256_file(p) for p in sorted(root.rglob("*")) if p.is_file()}
            before_snap = _snap_tree(ws)
            rc_co, res_co, _ = _gp._dispatch([
                "--workspace", str(ws), "commit-deltas", "--novel", "u_opt_prof", "--batch", bid,
                "--deltas", str(delta_p), "--stage-context", "w2", "--check-only",
            ])
            self.assertEqual(rc_co, 0)
            self.assertTrue(res_co["check_only"])
            self.assertEqual(before_snap, _snap_tree(ws))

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

            # 6c. End-to-end radar.py scan + export.py w5-export non-blocking explicit_profanity_hits
            (bd / "Reader_CURRENT.txt").write_text(
                "Chương 1: Khởi bước\nHắn ngồi phịch xuống ghế, chửi thề: địt cụ nhà ngươi!\nHắn quay đầu nhìn một cái.\n\n"
                "Chương 2: Tiến bước\nNgoài Thanh Vân Thành gió tuyết mịt mù.\nMọi người lặng lẽ bước đi.\n",
                encoding="utf-8",
                newline="\n",
            )
            (bd / "RAW0.txt").write_bytes((bd / "Reader_CURRENT.txt").read_bytes())
            new_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs["raw0_sha"] = new_sha
            bs["reader_current_sha"] = new_sha
            bs["independent_qa_enabled"] = False
            for ch_k in ("1", "2"):
                bs["chapters"][ch_k]["input_sha256"] = new_sha
            _write_json(bd / "BATCH_STATE.json", bs)
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in self._base_ledger(new_sha)) + "\n", encoding="utf-8", newline="\n")

            rad_out = bd / "staging" / "rad_prof.jsonl"
            rc_r, _, _ = _radar._dispatch(["--workspace", str(ws), "scan", "--novel", "u_opt_prof", "--batch", bid, "--out", str(rad_out)])
            self.assertEqual(rc_r, 0)
            rad_rows = [json.loads(ln) for ln in rad_out.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertTrue(any(r.get("check") == "explicit_profanity" for r in rad_rows), rad_rows)

            rc_a51_e, _, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_opt_prof", "--batch", bid])
            self.assertEqual(rc_a51_e, 0)
            rc_e, res_e, _ = _export._dispatch(["--workspace", str(ws), "w5-export", "--novel", "u_opt_prof", "--batch", bid, "--publish-range", "1-2", "--out-dir", str(bd / "exports" / "exp_prof")])
            self.assertEqual(rc_e, 0)
            eph = res_e.get("explicit_profanity_hits") or {}
            self.assertGreaterEqual(int(eph.get("total_hits", 0)), 1)
            self.assertIn("platform_filter_disclaimer", eph)
            self.assertIn("main_consumer_action", eph)

    def test_a51_evidence_integrity_false_pass_manifest_cheat_and_valid_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = _make_ws(Path(td))
            nd, bd, bid, sha = self._seed_batch(ws, "u_a51_int", independent_qa="on")

            def _wl(p: Path, rows: list[dict[str, Any]]) -> None:
                p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8", newline="\n")

            bare_ind = [
                {
                    "operation_id": f"OP_FAKE_{ch}", "pass_id": "L4", "chapter_id": ch,
                    "state": "verified", "input_sha256": sha, "coord_mode": "anchor_quote",
                    "action": "KEEP", "family_id": None, "finding_id": None,
                    "root_issue_id": None, "candidate_key": None,
                    "owner_job": "JOB3_REVIEW_ONLY", "consumer": "W4",
                    "action_status": "KEEP", "review_mode": "INDEPENDENT", "verdict": "PASS",
                    "review_package_sha256": None, "reader_readback_sha": sha,
                    "blocking_level": "NONE", "fix_loop_count": 0,
                    "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": sha, "session_id": "fake_indep_str",
                    "timestamp": "2026-12-12T00:00:01Z",
                }
                for ch in (1, 2)
            ]
            # 1. Bare unbacked INDEPENDENT PASS -> MUST stay FULL_SEMANTIC_MAIN_ONLY
            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(sha) + bare_ind)
            rc1, res1, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_a51_int", "--batch", bid])
            self.assertEqual(rc1, 0)
            self.assertEqual(res1["verification_level"], "FULL_SEMANTIC_MAIN_ONLY")
            self.assertFalse(res1["independent_verified"])
            self.assertEqual(res1["independent_qa_unverified_claims"], 2)

            # 2. Partial 1-of-2 chapters backed by artifact without manifest scope -> FULL_SEMANTIC_MAIN_ONLY
            part_p = bd / "staging" / "indep_part.jsonl"
            _wl(part_p, [{"chapter_id": 1, "review_mode": "INDEPENDENT", "verdict": "PASS", "reader_readback_sha": sha, "session_id": "ext_qa_1"}])
            part_sha = c.sha256_file(part_p)
            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(sha) + [dict(bare_ind[0], session_id="ext_qa_1", evidence_ref="staging/indep_part.jsonl", review_package_sha256=part_sha)])
            rc2, res2, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_a51_int", "--batch", bid])
            self.assertEqual(rc2, 0)
            self.assertEqual(res2["verification_level"], "FULL_SEMANTIC_MAIN_ONLY")
            self.assertEqual(res2["independent_qa_verified_chapters"], [1])

            # 3. Full scope backed by reviewer verdict artifact -> INDEPENDENT_VERIFIED
            full_p = bd / "staging" / "indep_full.jsonl"
            _wl(full_p, [{"chapter_id": ch, "review_mode": "INDEPENDENT", "verdict": "PASS", "reader_readback_sha": sha, "session_id": "ext_qa_1"} for ch in (1, 2)])
            full_sha = c.sha256_file(full_p)
            _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(sha) + [dict(r, session_id="ext_qa_1", evidence_ref="staging/indep_full.jsonl", review_package_sha256=full_sha) for r in bare_ind])
            rc3, res3, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_a51_int", "--batch", bid])
            self.assertEqual(rc3, 0)
            self.assertEqual(res3["verification_level"], "INDEPENDENT_VERIFIED")
            self.assertTrue(res3["independent_verified"])

            # A result must bind the exact review scope, identity and Reader bytes.
            for change in ({"finding_id": "other"}, {"finding_id": False}, {"session_id": None},
                           {"reader_readback_sha": None}, {"stale_claim": True}):
                with self.subTest(change=change):
                    rows = [dict(chapter_id=ch, review_mode="INDEPENDENT", verdict="PASS",
                                 reader_readback_sha=sha, session_id="ext_qa_1") for ch in (1, 2)]
                    stale = change.get("stale_claim")
                    if not stale:
                        rows[0].update(change)
                    proof = bd / "staging/indep_full.jsonl"
                    proof.write_bytes("".join(json.dumps(row) + "\n" for row in rows).encode())
                    claims = [dict(r, session_id="ext_qa_1", evidence_ref="staging/indep_full.jsonl",
                                   review_package_sha256=c.sha256_file(proof)) for r in bare_ind]
                    if stale:
                        claims[0]["reader_readback_sha"] = "a" * 64
                    _wl(bd / "QA_LEDGER.jsonl", self._base_ledger(sha) + claims)
                    rc, result, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "u_a51_int", "--batch", bid])
                    self.assertEqual(rc, 0)
                    self.assertFalse(result["independent_verified"])



if __name__ == "__main__":
    unittest.main()

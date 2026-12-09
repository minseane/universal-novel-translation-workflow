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
            self.assertEqual(len(sw3["provisional_newterms_pins"]), 2)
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


if __name__ == "__main__":
    unittest.main()

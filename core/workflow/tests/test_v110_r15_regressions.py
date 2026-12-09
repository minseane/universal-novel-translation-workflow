"""Comprehensive UNTW v1.1.0 R15 Regressions (D01-D12, F04/F11/F14, G01/G03-G09/G11, R15-01 & User Utilities)."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.adapters.agent_direct import AgentDirectAdapter
from core.workflow.adapters.tbl import TBLAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar
from core.workflow.tests import validate_schemas as vs


def _deliver_w2_direct(ws: Path, novel: str, batch_id: str, did: str, *, raw0_path: Path | None = None, watchlist: list | None = None) -> None:
    nd = ws / "novels" / novel
    bd = nd / "batches" / batch_id
    bs = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
    if not bs.get("source_clean_sha") and (bd / "SOURCE_CLEAN.txt").is_file():
        bs["source_clean_sha"] = c.sha256_file(bd / "SOURCE_CLEAN.txt")
        c.atomic_write_json(bd / "BATCH_STATE.json", bs, allowed_root=nd)
    prof = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
    ddir = bd / "deliveries" / did
    AgentDirectAdapter().serialize_delivery(out_dir=ddir, source_clean_path=bd / "SOURCE_CLEAN.txt", master_glossary=mg, novel_profile=prof, style_text="Keep tone natural.", batch_id=batch_id)
    w2d = bd / "staging" / f"_w2d_{did}.json"
    w2d.write_text(json.dumps({"schema_version": 1, "w4_watchlist": list(watchlist if watchlist is not None else bs.get("w4_watchlist", [])), "canon_style_rules": []}), encoding="utf-8")
    rcp = bd / "deliveries" / f"_rcp_{did}.json"
    rcp.write_text(json.dumps({"delivery_id": did, "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json")}), encoding="utf-8")
    rc = integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", novel, "--batch", batch_id, "--out-dir", str(ddir), "--delivery-receipt", str(rcp), "--w2-decisions", str(w2d)])
    assert rc == 0, f"verify-w2-delivery failed for {novel}/{batch_id}: rc={rc}"
    if raw0_path is not None:
        bs2 = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        bs2["w3_merged_raw0_sha"] = c.sha256_file(raw0_path)
        c.atomic_write_json(bd / "BATCH_STATE.json", bs2, allowed_root=nd)


def _make_ws(tmp_root: Path) -> Path:
    ws = tmp_root / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    for rel in ("core", "presets", "tools", ".agents"):
        shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir()
    for rf in ("AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json"):
        shutil.copy2(REPO_ROOT / rf, ws / rf)
    return ws


def _term(
    cid: str,
    src: str,
    dst: str,
    *,
    first_use: int | None = 1,
    lock: str = "open",
    variants: list[str] | None = None,
    sense_meaning: str = "sense",
    negative_guards: list[str] | None = None,
) -> dict:
    return {
        "canonical_id": cid,
        "source": src,
        "source_variants": list(variants or []),
        "target": dst,
        "senses": [{"sense_id": "s1", "meaning": sense_meaning, "usage_type": "proper_noun"}],
        "category": "character.lead",
        "subcategory": "",
        "gender": "male",
        "scope": "global",
        "authority_tier": "ceo_locked" if lock == "ceo_lock" else "approved",
        "target_lock": lock,
        "decision_status": "approved",
        "owner": "JOB2_TERMINOLOGY",
        "first_use": first_use,
        "occurrences_by_batch": {},
        "witness": "test witness",
        "source_context_short": "short src ctx",
        "negative_guards": list(negative_guards or []),
        "deprecated_targets": [],
        "source_version": "v1",
        "provenance": "test",
        "version": 1,
        "change_history": [],
        "remark": "canonical test note",
    }


def _ledger(
    ch: int | None,
    state: str,
    input_sha: str | None,
    *,
    action: str = "check",
    action_status: str = "FIX",
    review_mode: str = "INDEPENDENT",
    verdict: str = "PASS",
    blocking_level: str = "NONE",
    finding_id: str | None = None,
    reader_sha: str | None = None,
    session_id: str = "s1",
    fix_loop_count: int = 0,
) -> dict:
    return {
        "operation_id": f"op_{state}_{ch}_{session_id}_{verdict}",
        "pass_id": "p1",
        "chapter_id": ch,
        "state": state,
        "input_sha256": input_sha,
        "coord_mode": "nonempty_index",
        "action": action,
        "family_id": None,
        "finding_id": finding_id,
        "root_issue_id": None,
        "candidate_key": None,
        "owner_job": "JOB3_REVIEW_ONLY",
        "consumer": "Reader_CURRENT.txt",
        "action_status": action_status,
        "review_mode": review_mode,
        "verdict": verdict,
        "review_package_sha256": None,
        "reader_readback_sha": reader_sha,
        "blocking_level": blocking_level,
        "fix_loop_count": fix_loop_count,
        "scope_expansion_reason": None,
        "evidence_ref": None,
        "readback_sha": reader_sha,
        "session_id": session_id,
        "timestamp": c.utc_now_iso(),
    }


class TestV110R15Regressions(unittest.TestCase):
    def test_01_f14_path_containment_and_d04_scan_adoption_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            ws = _make_ws(troot)
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "n_a"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "n_b"]), 0)

            for bad_raw in (
                "..\\outside.txt",
                "foo/../../bar.txt",
                r"\\?\C:\Windows\win.ini",
                r"\\server\share\file.txt",
                "file.txt:ads_stream",
                "CON.txt",
                "NUL",
                "bad\x00path.txt",
            ):
                with self.assertRaises(c.UNTWError) as ctx:
                    c.check_input_path(bad_raw, ws, novel_id="n_a", allow_external=True)
                self.assertEqual(ctx.exception.code, "PATH_CONTAINMENT_VIOLATION", f"Failed on {bad_raw!r}")

            other_file = ws / "novels" / "n_b" / "secret.txt"
            other_file.write_text("secret from n_b", encoding="utf-8")
            outside_file = troot / "outside.txt"
            outside_file.write_text("outside text", encoding="utf-8")

            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "n_a", "--text-file", str(other_file)]),
                c.EXIT_CONFLICT,
            )
            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "n_a", "--text-file", str(outside_file)]),
                c.EXIT_CONFLICT,
            )

            # Symlink rejection (via OS symlink if permitted or reparse check)
            fake_sym = ws / "novels" / "n_a" / "sym.txt"
            fake_sym.write_text("x", encoding="utf-8")
            with mock.patch.object(c, "is_reparse_or_symlink", side_effect=lambda p: Path(p).name == "sym.txt"):
                with self.assertRaises(c.UNTWError):
                    c.check_input_path(fake_sym, ws, novel_id="n_a", allowed_root=ws / "novels" / "n_a")

            # D04: scan-adoption-inputs blocks workspace/novels/ directly and prunes novels/ during os.walk of parent dir
            self.assertEqual(
                batch.main(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ws / "novels" / "n_b")]),
                c.EXIT_CONFLICT,
            )
            ext_adopt = troot / "legacy_proj"
            ext_adopt.mkdir()
            (ext_adopt / "chapters.txt").write_text("Chapter 1\nLegacy text.\n", encoding="utf-8")
            rc_parent, res_parent, _ = batch._dispatch(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ws)])
            self.assertEqual(rc_parent, 0)
            self.assertFalse(any("novels/" in f["path"] for f in res_parent["files"]))
            self.assertTrue(any("SKIPPED_WORKSPACE_NOVELS" in w for w in res_parent["skipped_warnings"]))
            rc_ext, res_ext, _ = batch._dispatch(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(ext_adopt)])
            self.assertEqual(rc_ext, 0)
            self.assertEqual(res_ext["file_count"], 1)

    def test_02_f04_d12_glossary_query_pagination_and_f11_slice_window_radar_sweep(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            self.assertEqual(
                batch.main(["--workspace", str(ws), "init-novel", "--novel", "f_demo", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "agent_direct"]),
                0,
            )
            nd = ws / "novels" / "f_demo"
            mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
            mg["terms"] = [
                _term("T1", "青云", "Thanh Vân", sense_meaning="mây xanh", negative_guards=["chỉ dùng cho tên tông môn"]),
                _term("T2", "青云宗长老", "Trưởng Lão Thanh Vân Tông", lock="ceo_lock", variants=["青云长老"]),
            ]
            c.atomic_write_json(nd / "MASTER_GLOSSARY.json", mg, allowed_root=nd)
            live_msha = c.sha256_file(nd / "MASTER_GLOSSARY.json")

            # F04 + D12: paginated query, full metadata, cursor binding to filter+SHA
            rc1, p1, _ = batch._dispatch(["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--query", "青云", "--limit", "1"])
            self.assertEqual(rc1, 0)
            self.assertEqual(p1["total_matches"], 2)
            self.assertEqual(p1["matched"], 1)
            self.assertTrue(p1["has_more"])
            self.assertTrue(p1["truncated"])
            self.assertEqual(p1["authority_sha256"], live_msha)
            self.assertIn("senses", p1["terms"][0])
            self.assertIn("negative_guards", p1["terms"][0])
            self.assertIn("witness", p1["terms"][0])

            rc2, p2, _ = batch._dispatch(
                ["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--query", "青云", "--limit", "1", "--cursor", p1["next_cursor"], "--expected-authority-sha", live_msha]
            )
            self.assertEqual(rc2, 0)
            self.assertEqual(p2["terms"][0]["canonical_id"], "T2")
            self.assertFalse(p2["has_more"])

            # Filter mismatch with cursor -> EXIT_USAGE; expected-authority-sha mismatch -> EXIT_CONFLICT
            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--query", "other", "--cursor", p1["next_cursor"]]),
                c.EXIT_USAGE,
            )
            self.assertEqual(
                batch.main(["--workspace", str(ws), "glossary-query", "--novel", "f_demo", "--expected-authority-sha", "0" * 64]),
                c.EXIT_CONFLICT,
            )

            # F11: slice-window abs lines, longest-match, watchlist, NEGATIVE_KEEP fail-closed
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "f_demo", "--range", "1-1", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_1"
            src = nd / "SOURCE" / "ORIGINAL" / "c1.txt"
            src.write_text("第1章 启程\n青云宗长老走进大殿。\n青云山下起雨。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "f_demo", "--batch", "C1_1", "--source", str(src)]), 0)
            bs = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            bs["w4_watchlist"] = [{"term_source": "大殿", "branch": "B", "expected_target": "Đại Điện", "ordinary_senses_note": "royal hall vs room"}]
            c.atomic_write_json(bd / "BATCH_STATE.json", bs, allowed_root=nd)
            _deliver_w2_direct(ws, "f_demo", "C1_1", "d_f1", watchlist=bs["w4_watchlist"])
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "f_demo", "--batch", "C1_1", "--chunk-size", "1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "f_demo", "--batch", "C1_1"]), 0)

            nk_p = nd / "NEGATIVE_KEEP.jsonl"
            nk_p.write_text(
                json.dumps(
                    {
                        "keep_id": "NK_1", "type": "intentional_fragment", "chapter_id": 1, "scope": "line",
                        "coord_mode": "absolute_line", "anchor_ref": "2",
                        "source_exact": "青云宗", "verdict_tag": "KEEP_EXACT",
                        "reason": "keep exact tone", "provenance": "test", "unchanged_verified": True,
                    }
                ) + "\n",
                encoding="utf-8",
            )
            w3_dir = bd / "staging" / "w3_chunks"
            rc_sw, res_sw, _ = batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "f_demo", "--batch", "C1_1", "--chunk", "chunk_001", "--mode", "w3-direct", "--out-dir", str(w3_dir)])
            self.assertEqual(rc_sw, 0)
            self.assertEqual(res_sw["chapter_line_ranges"], [{"chapter_id": 1, "start_line": 1, "end_line": 3}])
            btxt = (w3_dir / "bundle_chunk_001_a1.md").read_text(encoding="utf-8")
            self.assertIn("L1-3", btxt)
            self.assertLess(btxt.index("青云宗长老 =>"), btxt.index("青云 =>"))
            self.assertIn("lock=ceo_lock", btxt)
            self.assertIn("senses=mây xanh", btxt)
            self.assertIn("[WATCHLIST:B] 大殿 => Đại Điện (royal hall vs room)", btxt)
            self.assertIn("NK_1", btxt)

            # Corrupt NEGATIVE_KEEP.jsonl fails closed instead of silent pass
            nk_p.write_text("{corrupt\n", encoding="utf-8")
            self.assertEqual(
                batch.main(["--workspace", str(ws), "slice-window", "--novel", "f_demo", "--batch", "C1_1", "--chunk", "chunk_001", "--mode", "w3-direct", "--out-dir", str(w3_dir)]),
                c.EXIT_IO,
            )

            # Radar sweep-family: finditer multi-hit + abs_line + zero-width reject + reverse mode
            (bd / "Reader_CURRENT.txt").write_text("Chương 1: Khởi Hành\nTrưởng Lão Thanh Vân Tông bước vào Đại Điện.\nĐại Điện rất rộng và Đại Điện sáng đèn.\n", encoding="utf-8")
            pat_f = bd / "staging" / "fam.json"
            pat_f.write_text(json.dumps({"family_id": "fam_hall", "patterns": [{"pattern_id": "p_hall", "regex": "Đại Điện"}], "source_patterns": [{"pattern_id": "s_hall", "regex": "大殿"}]}), encoding="utf-8")
            hits_f = bd / "staging" / "hits.jsonl"
            rc_sf, res_sf, _ = radar._dispatch(["--workspace", str(ws), "sweep-family", "--novel", "f_demo", "--batch", "C1_1", "--pattern-file", str(pat_f), "--out", str(hits_f), "--direction", "target_to_source_reverse"])
            self.assertEqual(rc_sf, 0)
            self.assertEqual(res_sf["hits"], 3)
            hit_rows = [json.loads(x) for x in hits_f.read_text(encoding="utf-8").splitlines() if x.strip()]
            self.assertEqual(len(hit_rows[0]["span"]), 2)
            self.assertEqual(hit_rows[0]["abs_line"], 2)
            self.assertEqual(hit_rows[1]["abs_line"], 3)
            self.assertTrue(hit_rows[0]["source_context_aligned"])
            self.assertEqual(hit_rows[0]["source_pattern_hits"], ["s_hall"])

            bad_pat = bd / "staging" / "bad_fam.json"
            bad_pat.write_text(json.dumps({"patterns": [r"\b"]}), encoding="utf-8")
            self.assertEqual(
                radar.main(["--workspace", str(ws), "sweep-family", "--novel", "f_demo", "--batch", "C1_1", "--pattern-file", str(bad_pat), "--out", str(hits_f)]),
                c.EXIT_USAGE,
            )

    def test_03_d02_d03_guarded_patch_locus_counts_scopes_rollback_and_ceo_lock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "gp_demo", "--target-lang", "vi", "--w3-lane", "agent_direct"]), 0)
            nd = ws / "novels" / "gp_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "gp_demo", "--range", "1-1", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_1"
            (bd / "SOURCE_CLEAN.txt").write_text("第1章 门\n林风打开门。\n他看着林风。\n", encoding="utf-8")
            rdr = "Chương 1: Cổng Đá\nLâm Phong mở cánh cửa gỗ.\nLâm Phong nhìn ra ngoài và thấy cánh cửa gỗ khác.\nBá Thôn yên bình.\n"
            raw0_p = bd / "staging" / "r0.txt"
            raw0_p.write_text(rdr, encoding="utf-8")
            _deliver_w2_direct(ws, "gp_demo", "C1_1", "d1", raw0_path=raw0_p)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "gp_demo", "--batch", "C1_1", "--raw0", str(raw0_p), "--delivery-id", "d1"]), 0)

            # Commit ceo_lock term "Lâm Phong" and NEGATIVE_KEEP guards across line coord_modes
            d_lock = bd / "staging" / "d_lock.jsonl"
            d_lock.write_text(
                json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _term("T1", "林风", "Lâm Phong", lock="ceo_lock")}) + "\n"
                + json.dumps({
                    "target_file": "NEGATIVE_KEEP.jsonl", "op": "upsert",
                    "entry": {"keep_id": "NK_LINE2", "type": "approved_fix", "chapter_id": 1, "scope": "line", "coord_mode": "absolute_line", "anchor_ref": "2", "source_exact": "cánh cửa gỗ", "verdict_tag": "KEEP_EXACT", "reason": "line 2 kept", "provenance": "test", "unchanged_verified": True},
                }) + "\n"
                + json.dumps({
                    "target_file": "NEGATIVE_KEEP.jsonl", "op": "upsert",
                    "entry": {"keep_id": "NK_QUOTE", "type": "usage_correct", "chapter_id": 1, "scope": "line", "coord_mode": "anchor_quote", "anchor_ref": "Bá Thôn yên bình", "source_exact": "Bá Thôn", "verdict_tag": "KEEP_EXACT", "reason": "village name", "provenance": "test", "unchanged_verified": True},
                }) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "gp_demo", "--batch", "C1_1", "--deltas", str(d_lock), "--stage-context", "w2"]), 0)

            # 1. Duplicate expected_before without locus fails AMBIGUOUS_HUNK_LOCUS
            p_amb = bd / "staging" / "p_amb.json"
            p_amb.write_text(json.dumps({"hunks": [{"chapter_id": 1, "expected_before": "cánh cửa gỗ", "after": "cổng gỗ"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_amb)]), c.EXIT_CONFLICT)

            # 2. Line 2 protected by NK_LINE2 (absolute_line=2) fails NEGATIVE_KEEP_VIOLATION, while line 3 succeeds with line_index=3!
            p_nk_hit = bd / "staging" / "p_nk2.json"
            p_nk_hit.write_text(json.dumps({"hunks": [{"chapter_id": 1, "line_index": 2, "expected_before": "cánh cửa gỗ", "after": "cổng gỗ"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_nk_hit)]), c.EXIT_CONFLICT)

            p_line3_ok = bd / "staging" / "p_ok3.json"
            p_line3_ok.write_text(json.dumps({"hunks": [{"chapter_id": 1, "line_index": 3, "expected_before": "cánh cửa gỗ", "after": "cánh cổng gỗ"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_line3_ok)]), 0)

            # 3. Partial-token edit ("Phong" -> "Bình" inside "Lâm Phong") blocked by D02 prospective count check!
            p_partial = bd / "staging" / "p_partial.json"
            p_partial.write_text(json.dumps({"hunks": [{"chapter_id": 1, "line_index": 2, "expected_before": "Phong", "after": "Bình"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_partial)]), c.EXIT_CONFLICT)

            # Even with --ceo-override-posted, missing --ceo-lock-receipt fails; succeeds with valid receipt!
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_partial), "--ceo-override-posted"]), c.EXIT_CONFLICT)
            ceo_lock_r = bd / "staging" / "ceo_lock_r.json"
            ceo_lock_r.write_text(json.dumps({"approved": True, "novel_id": "gp_demo", "operator": "CEO", "reason": "intentional rename", "target": "Lâm Phong"}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_partial), "--ceo-override-posted", "--ceo-lock-receipt", str(ceo_lock_r)]), 0)

            # 4. Heading edit blocked without allow_heading_edit
            p_head = bd / "staging" / "p_head.json"
            p_head.write_text(json.dumps({"hunks": [{"chapter_id": 1, "expected_before": "Chương 1: Cổng Đá", "after": "Tiêu đề sai"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "gp_demo", "--batch", "C1_1", "--patch-file", str(p_head)]), c.EXIT_CONFLICT)

            # 5. D03: ceo_lock downgrade blocked; duplicate NEGATIVE_KEEP locus across distinct keep_id blocked; rollback clean; NON_PRUNABLE blocked
            d_down = bd / "staging" / "d_down.jsonl"
            d_down.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _term("T1", "林风", "Lâm Phong", lock="open")}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "gp_demo", "--batch", "C1_1", "--deltas", str(d_down), "--stage-context", "w4", "--gate1-approved"]), c.EXIT_CONFLICT)

            d_dup_nk = bd / "staging" / "d_dup_nk.jsonl"
            d_dup_nk.write_text(
                json.dumps({
                    "target_file": "NEGATIVE_KEEP.jsonl", "op": "upsert",
                    "entry": {"keep_id": "NK_DUP_DIFFERENT_ID", "type": "approved_fix", "chapter_id": 1, "scope": "line", "coord_mode": "absolute_line", "anchor_ref": "2", "source_exact": "cánh cửa gỗ", "verdict_tag": "KEEP_EXACT", "reason": "dup locus", "provenance": "test", "unchanged_verified": True},
                }) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "gp_demo", "--batch", "C1_1", "--deltas", str(d_dup_nk), "--stage-context", "w4", "--gate1-approved"]), c.EXIT_CONFLICT)

            d_nonprun = bd / "staging" / "d_nonprun.jsonl"
            d_nonprun.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "prune_action": "RETIRE", "pruning_tier": "NON_PRUNABLE", "term": {"source": "林风", "scope": "global"}}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "gp_demo", "--batch", "C1_1", "--deltas", str(d_nonprun), "--stage-context", "w4", "--gate1-approved"]), c.EXIT_CONFLICT)

    def test_04_d01_d10_check_a51_sessions_latest_effective_and_open_fix_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "a51_demo", "--target-lang", "vi", "--w3-lane", "agent_direct"]), 0)
            nd = ws / "novels" / "a51_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "a51_demo", "--range", "1-1", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_1"
            (bd / "SOURCE_CLEAN.txt").write_text("第1章 风\n风吹过草原。\n", encoding="utf-8")
            r0 = bd / "staging" / "r0.txt"
            r0.write_text("Chương 1: Gió\nGió thổi qua thảo nguyên xanh.\n", encoding="utf-8")
            _deliver_w2_direct(ws, "a51_demo", "C1_1", "d1", raw0_path=r0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "a51_demo", "--batch", "C1_1", "--raw0", str(r0), "--delivery-id", "d1"]), 0)
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "a51_demo", "--batch", "C1_1", "--chapters", "1-1", "--input-sha", rsha]), 0)

            base_rows = [
                _ledger(1, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(1, "semantic_reviewed", rsha, review_mode="INDEPENDENT", verdict="PASS", reader_sha=rsha, session_id="s1"),
                _ledger(None, "summary", rsha, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", verdict="PASS", reader_sha=rsha),
            ]

            # D01: Cross-session conflict on same (finding_id, live_reader_sha): s1 PASS vs s2 FAIL -> MUST FAIL!
            conflict_rows = base_rows + [
                _ledger(1, "verified", rsha, action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", finding_id="F_CONF", reader_sha=rsha, session_id="s1"),
                _ledger(1, "verified", rsha, action_status="FIX", review_mode="INDEPENDENT", verdict="FAIL", blocking_level="A", finding_id="F_CONF", reader_sha=rsha, session_id="s2"),
            ]
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in conflict_rows) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "a51_demo", "--batch", "C1_1"]), c.EXIT_GATE_BLOCKED)

            # D10: Once s2 resolves with PASS (and even after earlier fix_loop_count=2 FAIL resolved to PASS), check-a51 PASSES!
            resolved_rows = conflict_rows + [
                _ledger(1, "verified", rsha, action_status="OPEN", review_mode="INDEPENDENT", verdict="FAIL", blocking_level="B", finding_id="F_LOOP", reader_sha=rsha, session_id="s2", fix_loop_count=2),
                _ledger(1, "verified", rsha, action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="B", finding_id="F_LOOP", reader_sha=rsha, session_id="s2", fix_loop_count=2),
                _ledger(1, "verified", rsha, action_status="FIX", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", finding_id="F_CONF", reader_sha=rsha, session_id="s2"),
            ]
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in resolved_rows) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "a51_demo", "--batch", "C1_1"]), 0)

    def test_05_d05_d06_d07_d08_d11_g01_lifecycle_and_delivery_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            self.assertEqual(
                batch.main(["--workspace", str(ws), "init-novel", "--novel", "g_demo", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "external_adapter", "--w3-adapter", "tbl"]),
                0,
            )
            nd = ws / "novels" / "g_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "g_demo", "--range", "1-3", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_3"

            # G01: duplicate heading & VIP stub blocked
            src_dup = bd / "staging" / "dup.txt"
            src_dup.write_text("第1章 A\n内容。\n\n第1章 A\n重复。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "g_demo", "--batch", "C1_3", "--source", str(src_dup)]), c.EXIT_CONFLICT)

            src_vip = bd / "staging" / "vip.txt"
            src_vip.write_text("第1章 A\n正文充足。\n\n第2章 B\n本章节为付费，订阅后可看。\n\n第3章 C\n正常正文。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "g_demo", "--batch", "C1_3", "--source", str(src_vip)]), c.EXIT_GATE_BLOCKED)

            # D11: TITLE_ONLY unresolved blocked -> verified with --title-only-evidence-receipt passes!
            src_to = nd / "SOURCE" / "ORIGINAL" / "to.txt"
            src_to.write_text("第1章 开篇\n主角走入客栈，四周寂静无声。\n\n第2章 无声过场\n\n第3章 再会\n窗外暴雨倾盆而下，林风推开木门。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "g_demo", "--batch", "C1_3", "--source", str(src_to)]), c.EXIT_GATE_BLOCKED)
            to_rcpt = bd / "staging" / "to_rcpt.json"
            to_rcpt.write_text(json.dumps({"approved": True, "batch_id": "C1_3", "title_only_chapters": [2]}), encoding="utf-8")
            self.assertEqual(
                batch.main(["--workspace", str(ws), "check-source", "--novel", "g_demo", "--batch", "C1_3", "--source", str(src_to), "--title-only-evidence-receipt", str(to_rcpt)]),
                0,
            )

            # D05: verify-w2-delivery with TBL adapter pins delivery_dir_relpath & style_projection_sha; style tamper blocks intake-raw0
            prof = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
            w2_dec = {"schema_version": 1, "w4_watchlist": [], "canon_style_rules": []}
            w2_dec_p = bd / "staging" / "w2_decisions.json"
            w2_dec_p.write_text(json.dumps(w2_dec), encoding="utf-8")
            deliv_dir = bd / "deliveries" / "tbl_r1"
            deliv_dir.mkdir(parents=True, exist_ok=True)
            TBLAdapter().serialize_delivery(
                out_dir=deliv_dir,
                source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=mg,
                novel_profile=prof,
                style_text=(nd / "CANON_STYLE.md").read_text(encoding="utf-8"),
                batch_id="C1_3",
            )
            deliv_rcpt_p = bd / "deliveries" / "delivery_receipt.json"
            deliv_rcpt_p.write_text(json.dumps({"delivery_id": "tbl_r1", "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json")}), encoding="utf-8")
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "g_demo", "--batch", "C1_3", "--out-dir", str(deliv_dir), "--delivery-receipt", str(deliv_rcpt_p), "--w2-decisions", str(w2_dec_p)]),
                0,
            )
            orig_style_bytes = (deliv_dir / "STYLE.yaml").read_bytes()
            (deliv_dir / "STYLE.yaml").write_bytes(orig_style_bytes + b"\ntampered: true\n")
            raw0_3ch = bd / "staging" / "raw0_3.txt"
            raw0_3ch.write_text("Chương 1: Mở Đầu\nNhân vật chính bước vào tửu điếm tĩnh lặng.\n\nChương 2: Lặng Lẽ\n\nChương 3: Gặp Lại\nNgoài cửa sổ mưa lớn trút xuống, Lâm Phong đẩy cánh cửa gỗ.\n", encoding="utf-8")
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "g_demo", "--batch", "C1_3", "--raw0", str(raw0_3ch), "--delivery-id", "tbl_r1"]),
                c.EXIT_GATE_BLOCKED,
            )
            (deliv_dir / "STYLE.yaml").write_bytes(orig_style_bytes)
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "g_demo", "--batch", "C1_3", "--raw0", str(raw0_3ch), "--delivery-id", "tbl_r1"]),
                0,
            )

            # D06 + D07 + unhold: hold ch 2 -> w5-export excludes ch 2 from FULL_Reader -> close requires export receipt or --early-close-reason
            hold_r = bd / "staging" / "hold2.json"
            hold_r.write_text(json.dumps({"approved": True, "novel_id": "g_demo", "edition_id": "main", "batch_id": "C1_3", "chapters": [2]}), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-hold", "--novel", "g_demo", "--batch", "C1_3", "--chapters", "2-2", "--ceo-hold-receipt", str(hold_r)]), 0)
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "g_demo", "--batch", "C1_3", "--chapters", "1-1", "--input-sha", rsha]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "g_demo", "--batch", "C1_3", "--chapters", "3-3", "--input-sha", rsha]), 0)
            lrows = [
                _ledger(1, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(1, "semantic_reviewed", rsha, review_mode="INDEPENDENT", verdict="PASS", reader_sha=rsha),
                _ledger(3, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(3, "semantic_reviewed", rsha, review_mode="INDEPENDENT", verdict="PASS", reader_sha=rsha),
                _ledger(None, "summary", rsha, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", verdict="PASS", reader_sha=rsha),
            ]
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in lrows) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "g_demo", "--batch", "C1_3"]), 0)

            # Close without export fails in full_w5_w6 unless --early-close-reason supplied
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "g_demo", "--batch", "C1_3", "--session", "s1"]), c.EXIT_GATE_BLOCKED)
            exp_v1 = bd / "exports" / "v1"
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "g_demo", "--batch", "C1_3", "--publish-range", "1-1", "--reader-format", "markdown", "--out-dir", str(exp_v1)]), 0)
            self.assertNotIn("Chương 2:", (exp_v1 / "FULL_Reader.txt").read_text(encoding="utf-8"))
            self.assertNotIn("Chương 2:", (exp_v1 / "FULL_Reader.md").read_text(encoding="utf-8"))

            # Unhold resets chapter 2 to stale & release_ready=False
            self.assertEqual(batch.main(["--workspace", str(ws), "unhold", "--novel", "g_demo", "--batch", "C1_3", "--chapters", "2-2", "--reason", "reverify ch2"]), 0)
            bs_after_uh = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertFalse(bs_after_uh["lifecycle_flags"]["release_ready"])
            self.assertEqual(bs_after_uh["chapters"]["2"]["state"], "stale")
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "g_demo", "--batch", "C1_3", "--session", "s1", "--force-abandon"]), 0)

            # D08: New batch C4_4 MUST NOT inherit tail from ABANDONED C1_3!
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "g_demo", "--range", "4-4", "--session", "s2"]), 0)
            prof2 = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            tail_txt, tail_status = batch._find_cross_batch_prev_tail_with_status(nd, "C4_4", prof2["primary_edition_id"], 4, prof2)
            self.assertEqual(tail_txt, "")
            self.assertEqual(tail_status, "NOT_FOUND")

    def test_06_g09_r15_01_custom_preset_and_user_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            # R15-01: prefs-set captures host_environment + external AI assist
            rc_p, res_p, _ = batch._dispatch(
                [
                    "--workspace", str(ws), "prefs-set",
                    "--session-habit", "recommended",
                    "--host-environment", "antigravity",
                    "--external-ai-assist", "on",
                    "--external-ai-tools", "codex",
                    "--onboarding-env-captured",
                ]
            )
            self.assertEqual(rc_p, 0)
            self.assertEqual(res_p["preferences"]["host_environment"], "antigravity")
            self.assertTrue(res_p["preferences"]["external_ai_assist"])
            self.assertEqual(res_p["preferences"]["external_ai_tools"], ["codex"])

            # Custom user preset scaffold + init-novel -> /wiki, /save-edits, /compare & render-gate-report G09
            self.assertEqual(batch.main(["--workspace", str(ws), "preset-scaffold", "--kind", "genre", "--scope", "user", "--slug", "custom_wuxia"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "u_demo", "--source-lang", "zh", "--target-lang", "vi", "--primary-genre", "custom_wuxia"]), 0)
            nd = ws / "novels" / "u_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "u_demo", "--range", "1-1", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_1"

            gate_in = bd / "staging" / "gate_in.json"
            gate_in.write_text(
                json.dumps(
                    {
                        "title": "CEO Gate W4 Batch 1",
                        "items": [
                            {"id": "Q1", "chapter_id": 1, "decision": "AUTO_FIX", "before": "Nguyên văn trước sửa", "after": "Nguyên văn sau sửa", "reason": "Sửa lỗi đại từ chính xác"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            out_md = bd / "staging" / "GATE_REPORT.md"
            out_man = bd / "staging" / "GATE_REPORT.manifest.json"
            rc_rg, res_rg, _ = batch._dispatch(
                ["--workspace", str(ws), "render-gate-report", "--novel", "u_demo", "--batch", "C1_1", "--input", str(gate_in), "--out-md", str(out_md), "--out-manifest", str(out_man)]
            )
            self.assertEqual(rc_rg, 0)
            self.assertTrue(res_rg["parity_verified"])
            self.assertTrue(res_rg["clean_front_verified"])
            md_txt = out_md.read_text(encoding="utf-8")
            self.assertIn("Nguyên văn trước sửa", md_txt)
            self.assertIn("Nguyên văn sau sửa", md_txt)
            self.assertNotRegex(md_txt, r"\b[0-9a-fA-F]{64}\b")

            # Dirty 64-hex SHA leaked into reason MUST fail clean-front gate!
            gate_dirty = bd / "staging" / "gate_dirty.json"
            gate_dirty.write_text(json.dumps({"items": [{"id": "Q_SHA", "chapter_id": 1, "decision": "FIX", "before": "a", "after": "b", "reason": "a" * 64}]}), encoding="utf-8")
            self.assertEqual(
                batch.main(["--workspace", str(ws), "render-gate-report", "--novel", "u_demo", "--batch", "C1_1", "--input", str(gate_dirty), "--out-md", str(out_md)]),
                c.EXIT_CONFLICT,
            )

    def test_07_tier1_qa_hardening_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            ws = _make_ws(troot)
            for rel in (".claude", ".codex", ".cursor", ".github", ".opencode", "assets", "docs"):
                if (REPO_ROOT / rel).exists():
                    shutil.copytree(REPO_ROOT / rel, ws / rel)
            for rf in ("README.md", "START_HERE.md", "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "pyproject.toml", ".gitignore", ".gitattributes"):
                if (REPO_ROOT / rf).exists():
                    shutil.copy2(REPO_ROOT / rf, ws / rf)

            # 1. render-gate-report lock/canonical guards, dynamic backtick fence, /wiki lock guard, diff-master & unhold
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "h_demo", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "agent_direct"]), 0)
            nd = ws / "novels" / "h_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "h_demo", "--range", "1-3", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_3"
            # Volume banner 第一卷 does NOT collide as duplicate Chapter 1 with 第一章
            src_vol = nd / "SOURCE" / "ORIGINAL" / "vol_src.txt"
            src_vol.write_text("第一卷 风起云涌\n\n第1章 初见\n林风在山道上停住脚步，长风拂袖。\n\n第2章 旧居\n木门虚掩，屋内陈设依旧完好。\n\n第3章 远行\n天色渐亮，众人再度启程。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "h_demo", "--batch", "C1_3", "--source", str(src_vol), "--build-map"]), 0)

            # Seed term with alias & commit via W2 -> RAW0 intake -> diff-master checks
            d_mg = bd / "staging" / "d_mg.jsonl"
            d_mg.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _term("T_LIN", "林风", "Lâm Phong", first_use=1, variants=["风哥"])}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "h_demo", "--batch", "C1_3", "--deltas", str(d_mg), "--stage-context", "w2"]), 0)

            r0 = bd / "staging" / "r0.txt"
            r0.write_text("Chương 1: Sơ Kiến\nLâm Phong dừng bước trên đường núi, gió nhẹ lướt qua.\nBí mật cổ xưa.\ncổ xưa.\nđược khắc vào đá.\n\nChương 2: Cố Cư\nCánh cửa gỗ khép hờ, bên trong vẫn còn tốt đẹp như xưa.\nDòng giữ nguyên vẹn cần bảo vệ.\n\nChương 3: Viễn Hành\nTrời hửng sáng, mọi người lại tiếp tục lên đường.\n", encoding="utf-8")
            _deliver_w2_direct(ws, "h_demo", "C1_3", "d_h1", raw0_path=r0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "h_demo", "--batch", "C1_3", "--raw0", str(r0), "--delivery-id", "d_h1"]), 0)
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "1-3", "--input-sha", rsha]), 0)

            # render-gate-report blocks .novel.lock, RAW0.txt, BATCH_STATE.json, colliding paths; preserves triple-backtick payloads
            gate_in = bd / "staging" / "gate_in.json"
            gate_in.write_text(json.dumps({"items": [{"id": "Q1", "chapter_id": 1, "decision": "AUTO_FIX", "before": "Line before\n```txt\ncode\n```", "after": "Line after\n```\ncode2\n```", "reason": "Keep literal backtick block safely"}]}), encoding="utf-8")
            for bad_out in (nd / ".novel.lock", bd / "RAW0.txt", bd / "BATCH_STATE.json", gate_in):
                self.assertEqual(batch.main(["--workspace", str(ws), "render-gate-report", "--novel", "h_demo", "--batch", "C1_3", "--input", str(gate_in), "--out-md", str(bad_out)]), c.EXIT_CONFLICT)
            ok_md = bd / "staging" / "GATE_SAFE.md"
            self.assertEqual(batch.main(["--workspace", str(ws), "render-gate-report", "--novel", "h_demo", "--batch", "C1_3", "--input", str(gate_in), "--out-md", str(ok_md), "--out-manifest", str(ok_md)]), c.EXIT_CONFLICT)
            self.assertEqual(batch.main(["--workspace", str(ws), "render-gate-report", "--novel", "h_demo", "--batch", "C1_3", "--input", str(gate_in), "--out-md", str(ok_md)]), 0)
            self.assertIn("````text", ok_md.read_text(encoding="utf-8"))
            self.assertEqual(export.main(["--workspace", str(ws), "glossary-export", "--novel", "h_demo", "--out", str(nd / ".novel.lock")]), c.EXIT_CONFLICT)

            # diff-master invalidates chapters cleanly for glossary alias / NEGATIVE_KEEP / NOVEL_PROFILE changes; unhold NOOP & non-held preservation
            d_alias = bd / "staging" / "d_alias.jsonl"
            d_alias.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _term("T_LIN", "林风", "Lâm Phong", first_use=1, variants=["风少"])}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "h_demo", "--batch", "C1_3", "--deltas", str(d_alias), "--stage-context", "w4", "--gate1-approved"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "h_demo", "--batch", "C1_3"]), 0)
            bs_after_alias = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertEqual(bs_after_alias["chapters"]["1"]["state"], "stale")
            self.assertEqual(bs_after_alias["chapters"]["3"]["state"], "verified")

            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "1-3", "--input-sha", rsha]), 0)
            d_nk = bd / "staging" / "d_nk.jsonl"
            d_nk.write_text(json.dumps({"target_file": "NEGATIVE_KEEP.jsonl", "op": "upsert", "entry": {"keep_id": "NK_C2", "type": "approved_fix", "chapter_id": 2, "scope": "line", "coord_mode": "anchor_quote", "anchor_ref": "Dòng giữ nguyên vẹn", "source_exact": "nguyên vẹn", "verdict_tag": "KEEP_EXACT", "reason": "keep line on c2", "provenance": "test", "unchanged_verified": True}}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "h_demo", "--batch", "C1_3", "--deltas", str(d_nk), "--stage-context", "w4", "--gate1-approved"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "h_demo", "--batch", "C1_3"]), 0)
            bs_after_nk = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertEqual(bs_after_nk["chapters"]["1"]["state"], "verified")
            self.assertEqual(bs_after_nk["chapters"]["2"]["state"], "stale")

            # HOLD chapter 2 only, then unhold 1-3 -> only chapter 2 becomes stale; ch 1 & 3 stay verified; second unhold returns NOOP
            hold2 = bd / "staging" / "hold2.json"
            hold2.write_text(json.dumps({"approved": True, "novel_id": "h_demo", "edition_id": "main", "batch_id": "C1_3", "chapters": [2], "reason": "hold ch2"}), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-hold", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "2-2", "--ceo-hold-receipt", str(hold2)]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "1-1", "--input-sha", rsha]), 0)
            unhold2 = bd / "staging" / "unhold2.json"
            unhold2.write_text(json.dumps({"approved": True, "novel_id": "h_demo", "edition_id": "main", "batch_id": "C1_3", "chapters": "1-3", "reason": "release hold ch2"}), encoding="utf-8")
            rc_u1, res_u1, _ = batch._dispatch(["--workspace", str(ws), "unhold", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "1-3", "--ceo-unhold-receipt", str(unhold2)])
            self.assertEqual(rc_u1, 0)
            self.assertEqual(res_u1["unheld_chapters"], [2])
            bs_u = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertEqual(bs_u["chapters"]["1"]["state"], "verified")
            self.assertEqual(bs_u["chapters"]["2"]["state"], "stale")
            self.assertEqual(bs_u["chapters"]["3"]["state"], "verified")
            rc_u2, res_u2, _ = batch._dispatch(["--workspace", str(ws), "unhold", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "1-3", "--ceo-unhold-receipt", str(unhold2)])
            self.assertEqual(rc_u2, 0)
            self.assertEqual(res_u2["status"], "NOOP")

            # apply-reader guards: (a) multi-line NEGATIVE_KEEP token shift blocked; (b) partial-line delete tombstone restoration blocked; (c) ceo_lock soft-retire blocked
            p_nk_shift = bd / "staging" / "p_nk_shift.json"
            p_nk_shift.write_text(json.dumps({"hunks": [{"chapter_id": 2, "expected_before": "Cánh cửa gỗ khép hờ, bên trong vẫn còn tốt đẹp như xưa.\nDòng giữ nguyên vẹn cần bảo vệ.", "after": "Cánh cửa gỗ khép hờ, bên trong vẫn còn nguyên vẹn như xưa.\nDòng giữ cần bảo vệ."}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "h_demo", "--batch", "C1_3", "--patch-file", str(p_nk_shift)]), c.EXIT_CONFLICT)

            cur_rdr_t = (bd / "Reader_CURRENT.txt").read_text(encoding="utf-8")
            (bd / "Reader_CURRENT.txt").write_text(cur_rdr_t.replace("Bí mật cổ xưa.\n", "", 1), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "sync-manual-edit", "--novel", "h_demo", "--batch", "C1_3"]), 0)
            p_restore = bd / "staging" / "p_restore.json"
            p_restore.write_text(json.dumps({"hunks": [{"chapter_id": 1, "expected_before": "cổ", "after": "Bí mật cổ"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "h_demo", "--batch", "C1_3", "--patch-file", str(p_restore)]), c.EXIT_CONFLICT)

            d_lock = bd / "staging" / "d_lock.jsonl"
            d_lock.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _term("T_LOCK", "青云", "Thanh Vân", lock="ceo_lock")}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "h_demo", "--batch", "C1_3", "--deltas", str(d_lock), "--stage-context", "w4", "--gate1-approved"]), 0)
            d_retire = bd / "staging" / "d_retire.jsonl"
            soft_ret = _term("T_LOCK", "青云", "Thanh Vân", lock="ceo_lock")
            soft_ret["decision_status"] = "deprecated"
            d_retire.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": soft_ret}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "h_demo", "--batch", "C1_3", "--deltas", str(d_retire), "--stage-context", "w4", "--gate1-approved"]), c.EXIT_CONFLICT)

            # diff-master marks remaining verified chapters stale when NOVEL_PROFILE.json changes; test single-buffer glossary-query too
            d_np = bd / "staging" / "d_np.jsonl"
            d_np.write_text(json.dumps({"target_file": "NOVEL_PROFILE.json", "updates": {"display_title": "Hardened Demo"}}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "h_demo", "--batch", "C1_3", "--deltas", str(d_np), "--stage-context", "w4", "--gate1-approved"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "h_demo", "--batch", "C1_3"]), 0)
            bs_after_np = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertEqual(bs_after_np["chapters"]["1"]["state"], "stale")
            self.assertEqual(bs_after_np["chapters"]["3"]["state"], "stale")
            rc_gq, res_gq, _ = batch._dispatch(["--workspace", str(ws), "glossary-query", "--novel", "h_demo", "--query", "Lâm Phong", "--expected-authority-sha", c.sha256_file(nd / "MASTER_GLOSSARY.json")])
            self.assertEqual(rc_gq, 0)
            self.assertGreaterEqual(res_gq["matched"], 1)

            # mark-posted before A51 fails A51_NOT_PASSED; mark-posted after A51 with tampered --reader fails READER_SHA_MISMATCH
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-posted", "--novel", "h_demo", "--batch", "C1_3", "--range", "2-2", "--reader", str(bd / "Reader_CURRENT.txt")]), c.EXIT_GATE_BLOCKED)

            # POSTED newline glue guard + missing POSTED chapter export guard + atomic w5-export failure preservation + --out-zip/receipt collision
            rsha2 = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "1-3", "--input-sha", rsha2]), 0)
            (bd / "QA_LEDGER.jsonl").write_text(
                "\n".join(json.dumps(x) for x in [
                    _ledger(1, "radar_done", rsha2, review_mode="RADAR", reader_sha=rsha2),
                    _ledger(2, "radar_done", rsha2, review_mode="RADAR", reader_sha=rsha2),
                    _ledger(3, "radar_done", rsha2, review_mode="RADAR", reader_sha=rsha2),
                    _ledger(1, "semantic_reviewed", rsha2, review_mode="INDEPENDENT", reader_sha=rsha2),
                    _ledger(2, "semantic_reviewed", rsha2, review_mode="INDEPENDENT", reader_sha=rsha2),
                    _ledger(3, "semantic_reviewed", rsha2, review_mode="INDEPENDENT", reader_sha=rsha2),
                    _ledger(None, "summary", rsha2, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", reader_sha=rsha2),
                ]) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "h_demo", "--batch", "C1_3"]), 0)
            spoof_rdr = bd / "staging" / "spoof_rdr.txt"
            spoof_rdr.write_text((bd / "Reader_CURRENT.txt").read_text(encoding="utf-8").replace("Dòng giữ nguyên vẹn", "Dòng giả mạo"), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-posted", "--novel", "h_demo", "--batch", "C1_3", "--range", "2-2", "--reader", str(spoof_rdr)]), c.EXIT_CONFLICT)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-posted", "--novel", "h_demo", "--batch", "C1_3", "--range", "2-2", "--reader", str(bd / "Reader_CURRENT.txt")]), 0)

            # Check Reader buffer directly: patching end of ch 1 with missing newline boundary rejected, and corrupting POSTED ch 2 fails w5-export
            rdr_now = (bd / "Reader_CURRENT.txt").read_text(encoding="utf-8")
            p_glue = bd / "staging" / "p_glue.json"
            p_glue.write_text(json.dumps({"hunks": [{"chapter_id": 1, "expected_before": "được khắc vào đá.\n\n", "after": "được khắc vào đá. GLUED"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "h_demo", "--batch", "C1_3", "--patch-file", str(p_glue)]), c.EXIT_CONFLICT)
            saved_rdr_bytes = (bd / "Reader_CURRENT.txt").read_bytes()
            saved_bs_bytes = (bd / "BATCH_STATE.json").read_bytes()
            corrupt_rdr_b = rdr_now.replace("Chương 2: Cố Cư", "Cố Cư").encode("utf-8")
            (bd / "Reader_CURRENT.txt").write_bytes(corrupt_rdr_b)
            bs_corrupt = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            bs_corrupt["reader_current_sha"] = c.sha256_bytes(corrupt_rdr_b)
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs_corrupt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--out-dir", str(bd / "exports" / "bad_exp")]), c.EXIT_CONFLICT)
            (bd / "Reader_CURRENT.txt").write_bytes(saved_rdr_bytes)
            (bd / "BATCH_STATE.json").write_bytes(saved_bs_bytes)

            # close: reject receipt missing reader_current_sha, then accept direct bd/exports/export_receipt.json matching live SHA
            (bd / "exports").mkdir(parents=True, exist_ok=True)
            direct_rcpt = bd / "exports" / "export_receipt.json"
            direct_rcpt.write_text(json.dumps({"novel_id": "h_demo", "batch_id": "C1_3", "reader_current_sha": None}), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "h_demo", "--batch", "C1_3", "--session", "s1"]), c.EXIT_GATE_BLOCKED)
            direct_rcpt.unlink()
            # P1-3 & P2-1: release_ready=True with missing reader_current_sha or drifted authority_version fails w5-export & mark-posted without canon_revision freezing prior dirs
            bs_pin_ok = (bd / "BATCH_STATE.json").read_bytes()
            bs_null_rdr = json.loads(bs_pin_ok.decode("utf-8"))
            bs_null_rdr["reader_current_sha"] = None
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs_null_rdr, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--maintenance-tier", "canon_revision", "--out-dir", str(bd / "exports")]), c.EXIT_CONFLICT)
            self.assertFalse((bd / "exports" / ".frozen_exports.json").exists())
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-posted", "--novel", "h_demo", "--batch", "C1_3", "--range", "1-1", "--reader", str(bd / "Reader_CURRENT.txt")]), c.EXIT_CONFLICT)
            bs_stale_auth = json.loads(bs_pin_ok.decode("utf-8"))
            bs_stale_auth["authority_version"] = int(bs_stale_auth.get("authority_version", 1)) + 1
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs_stale_auth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--out-dir", str(bd / "exports")]), c.EXIT_GATE_BLOCKED)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-posted", "--novel", "h_demo", "--batch", "C1_3", "--range", "1-1", "--reader", str(bd / "Reader_CURRENT.txt")]), c.EXIT_GATE_BLOCKED)
            (bd / "BATCH_STATE.json").write_bytes(bs_pin_ok)

            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--publish-format", "plain_txt", "--out-dir", str(bd / "exports")]), 0)
            # Atomic w5-export failure, .frozen_exports.json / depth / stale-SHA guards & WAL crash recovery (P1-1, P1-2, P1-4, P1-6, P2-2, P2-4)
            rcpt_before_fail = (bd / "exports" / "export_receipt.json").read_bytes()
            rdr_before_fail = (bd / "exports" / "FULL_Reader.txt").read_bytes()
            pub_before_fail = (bd / "exports" / "PUBLISH.txt").read_bytes()
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--publish-format", "custom", "--out-dir", str(bd / "exports")]), c.EXIT_USAGE)
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--out-dir", str(bd / "exports" / "nested" / "v1")]), c.EXIT_USAGE)
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--out-dir", str(bd / "exports"), "--out-zip", str(bd / "exports" / "export_receipt.json")]), c.EXIT_CONFLICT)
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--out-dir", str(bd / "exports"), "--out-zip", str(bd / "exports" / ".frozen_exports.json")]), c.EXIT_CONFLICT)
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--out-dir", str(bd / "exports"), "--out-zip", str(bd / "exports")]), c.EXIT_CONFLICT)
            # P1-6: modified prior artifact blocks stale deletion and preserves modified file cleanly
            (bd / "exports" / "PUBLISH.txt").write_bytes(pub_before_fail + b"user annotation\n")
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--publish-format", "markdown", "--out-dir", str(bd / "exports")]), c.EXIT_CONFLICT)
            self.assertEqual((bd / "exports" / "PUBLISH.txt").read_bytes(), pub_before_fail + b"user annotation\n")
            (bd / "exports" / "PUBLISH.txt").write_bytes(pub_before_fail)
            real_awb = c.atomic_write_bytes

            def _fail_on_wal_stage(dest: Path, data: bytes, *, allowed_root: Path | None = None) -> str:
                if ".intent_stage_" in str(dest):
                    raise c.UNTWError(c.EXIT_IO, "ATOMIC_REPLACE_ERROR", "simulated disk error during WAL staging")
                return real_awb(dest, data, allowed_root=allowed_root)

            with mock.patch.object(c, "atomic_write_bytes", side_effect=_fail_on_wal_stage):
                self.assertEqual(
                    export.main(["--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3", "--publish-range", "1-1", "--publish-format", "markdown", "--out-dir", str(bd / "exports")]),
                    c.EXIT_IO,
                )
            self.assertEqual((bd / "exports" / "export_receipt.json").read_bytes(), rcpt_before_fail)
            self.assertEqual((bd / "exports" / "FULL_Reader.txt").read_bytes(), rdr_before_fail)
            self.assertEqual((bd / "exports" / "PUBLISH.txt").read_bytes(), pub_before_fail)

            zip_md = bd / "exports" / "bundle_md.zip"
            os.environ["UNTW_TEST_CRASH_AFTER_TARGET_INDEX"] = "0"
            try:
                self.assertEqual(
                    export.main(
                        [
                            "--workspace", str(ws), "w5-export", "--novel", "h_demo", "--batch", "C1_3",
                            "--publish-range", "1-1", "--publish-format", "markdown", "--out-dir", str(bd / "exports"),
                            "--out-zip", str(zip_md),
                        ]
                    ),
                    99,
                )
            finally:
                os.environ.pop("UNTW_TEST_CRASH_AFTER_TARGET_INDEX", None)
            self.assertEqual(len(list((bd / "history").glob("intent_*.json"))), 1)
            # Any subsequent lock-acquiring command replays the committed export WAL (payloads, ZIP, receipt) & deletes stale PUBLISH.txt!
            self.assertEqual(batch.main(["--workspace", str(ws), "unhold", "--novel", "h_demo", "--batch", "C1_3", "--chapters", "2-2", "--ceo-unhold-receipt", str(unhold2)]), 0)
            self.assertEqual(len(list((bd / "history").glob("intent_*.json"))), 0)
            self.assertFalse((bd / "exports" / "PUBLISH.txt").exists())
            self.assertTrue((bd / "exports" / "PUBLISH.md").is_file() and zip_md.is_file())
            with zipfile.ZipFile(zip_md, "r") as zf_md:
                self.assertIsNone(zf_md.testzip())
            exp_md_rcpt = vs.strict_json_loads((bd / "exports" / "export_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(c.sha256_file(zip_md), exp_md_rcpt["zip_sha256"])

            # P1-2: batch.close MUST reject missing or tampered exported bundle files matching export_receipt.json
            saved_pub_md = (bd / "exports" / "PUBLISH.md").read_bytes()
            (bd / "exports" / "PUBLISH.md").write_bytes(b"tampered payload\n")
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "h_demo", "--batch", "C1_3", "--session", "s1"]), c.EXIT_GATE_BLOCKED)
            (bd / "exports" / "PUBLISH.md").unlink()
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "h_demo", "--batch", "C1_3", "--session", "s1"]), c.EXIT_GATE_BLOCKED)
            (bd / "exports" / "PUBLISH.md").write_bytes(saved_pub_md)
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "h_demo", "--batch", "C1_3", "--session", "s1"]), 0)

            # 2. verify-w2-delivery pin-drift / post-RAW0 / same-gen guard + switch-w3-lane _stale_gen_<N> archiving
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "w2_guard", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "external_adapter", "--w3-adapter", "tbl"]), 0)
            nd2 = ws / "novels" / "w2_guard"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "w2_guard", "--range", "1-1", "--session", "s1"]), 0)
            bd2 = nd2 / "batches" / "C1_1"
            (bd2 / "SOURCE_CLEAN.txt").write_text("第1章 开端\n林风迈步出门。\n", encoding="utf-8")
            bs2 = c.load_json_validated(bd2 / "BATCH_STATE.json", "BATCH_STATE")
            bs2["source_clean_sha"] = c.sha256_file(bd2 / "SOURCE_CLEAN.txt")
            (bd2 / "BATCH_STATE.json").write_text(json.dumps(bs2, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            prof2 = c.load_json_validated(nd2 / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            mg2 = c.load_json_validated(nd2 / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
            deliv1 = bd2 / "deliveries" / "d1"
            deliv2 = bd2 / "deliveries" / "d2"
            deliv1.mkdir(parents=True, exist_ok=True)
            deliv2.mkdir(parents=True, exist_ok=True)
            TBLAdapter().serialize_delivery(out_dir=deliv1, source_clean_path=bd2 / "SOURCE_CLEAN.txt", master_glossary=mg2, novel_profile=prof2, style_text="Keep tone crisp.", batch_id="C1_1")
            TBLAdapter().serialize_delivery(out_dir=deliv2, source_clean_path=bd2 / "SOURCE_CLEAN.txt", master_glossary=mg2, novel_profile=prof2, style_text="Keep tone altered.", batch_id="C1_1")
            w2d = bd2 / "staging" / "w2d.json"
            w2d.write_text(json.dumps({"schema_version": 1, "w4_watchlist": [], "canon_style_rules": []}), encoding="utf-8")
            rcp1 = bd2 / "deliveries" / "rcp1.json"
            rcp1.write_text(json.dumps({"delivery_id": "d1", "lineage_proven": True, "master_sha256": c.sha256_file(nd2 / "MASTER_GLOSSARY.json")}), encoding="utf-8")
            rcp2 = bd2 / "deliveries" / "rcp2.json"
            rcp2.write_text(json.dumps({"delivery_id": "d2", "lineage_proven": True, "master_sha256": c.sha256_file(nd2 / "MASTER_GLOSSARY.json")}), encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "w2_guard", "--batch", "C1_1", "--out-dir", str(deliv1), "--delivery-receipt", str(rcp1), "--w2-decisions", str(w2d)]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "w2_guard", "--batch", "C1_1", "--out-dir", str(deliv2), "--delivery-receipt", str(rcp2), "--w2-decisions", str(w2d)]), c.EXIT_CONFLICT)
            orig_sy = (deliv1 / "STYLE.yaml").read_bytes()
            if not orig_sy.endswith(b"\n"):
                orig_sy += b"\n"
            (deliv1 / "STYLE.yaml").write_bytes(orig_sy + b"  Extra valid indented style note.\n")
            self.assertEqual(integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "w2_guard", "--batch", "C1_1", "--out-dir", str(deliv1), "--delivery-receipt", str(rcp1), "--w2-decisions", str(w2d)]), c.EXIT_CONFLICT)
            (deliv1 / "STYLE.yaml").write_bytes(orig_sy)

            self.assertEqual(batch.main(["--workspace", str(ws), "switch-w3-lane", "--novel", "w2_guard", "--batch", "C1_1", "--lane", "agent_direct"]), 0)
            _deliver_w2_direct(ws, "w2_guard", "C1_1", "d_ad")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "w2_guard", "--batch", "C1_1", "--chunk-size", "1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "w2_guard", "--batch", "C1_1"]), 0)
            (bd2 / "staging" / "w3_chunks" / "chunk_001_1.txt").write_text("Chương 1: Khởi Đầu\nLâm Phong bước ra ngoài cổng đá dưới ánh nắng sớm.\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "w2_guard", "--batch", "C1_1", "--chunk", "chunk_001", "--attempt-id", "1"]), 0)
            # P2-3: slice-window writes zero files on STALE_CHUNK_SLICE_CONFLICT
            stale_slice_dir = bd2 / "staging" / "stale_slice_dir"
            bs2_pre_race = (bd2 / "BATCH_STATE.json").read_bytes()
            real_ncl = c.novel_commit_lock

            @contextlib.contextmanager
            def _race_bump_attempt(novel_dir: Path, *, op: str = "novel_op", recover: bool = True):
                if op == "slice_window_bind_pack_sha":
                    bs_r = json.loads((bd2 / "BATCH_STATE.json").read_text(encoding="utf-8"))
                    bs_r["w3_chunks"][0]["attempt_id"] = 2
                    (bd2 / "BATCH_STATE.json").write_text(json.dumps(bs_r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                with real_ncl(novel_dir, op=op, recover=recover) as rec:
                    yield rec

            with mock.patch.object(c, "novel_commit_lock", side_effect=_race_bump_attempt):
                self.assertEqual(
                    batch.main(["--workspace", str(ws), "slice-window", "--novel", "w2_guard", "--batch", "C1_1", "--mode", "w3-direct", "--chunk", "chunk_001", "--out-dir", str(stale_slice_dir)]),
                    c.EXIT_CONFLICT,
                )
            self.assertFalse(stale_slice_dir.exists())
            (bd2 / "BATCH_STATE.json").write_bytes(bs2_pre_race)

            # P1-5: switch-w3-lane archives stale chunk files atomically in WAL and finishes archiving even after interrupted commit
            os.environ["UNTW_TEST_CRASH_AFTER_TARGET_INDEX"] = "0"
            try:
                self.assertEqual(batch.main(["--workspace", str(ws), "switch-w3-lane", "--novel", "w2_guard", "--batch", "C1_1", "--lane", "external_adapter", "--adapter", "tbl"]), 99)
            finally:
                os.environ.pop("UNTW_TEST_CRASH_AFTER_TARGET_INDEX", None)
            self.assertEqual(len(list((bd2 / "history").glob("intent_*.json"))), 1)
            self.assertEqual(batch.main(["--workspace", str(ws), "switch-w3-lane", "--novel", "w2_guard", "--batch", "C1_1", "--lane", "external_adapter", "--adapter", "tbl"]), 0)
            self.assertEqual(len(list((bd2 / "history").glob("intent_*.json"))), 0)
            self.assertTrue((bd2 / "staging" / "w3_chunks" / "_stale_gen_2" / "chunk_001_1.txt").is_file())
            self.assertFalse((bd2 / "staging" / "w3_chunks" / "chunk_001_1.txt").exists())
            r_raw2 = bd2 / "staging" / "raw2.txt"
            r_raw2.write_text("Chương 1: Khởi Đầu\nLâm Phong bước ra ngoài cổng đá dưới ánh nắng sớm.\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "w2_guard", "--batch", "C1_1", "--out-dir", str(deliv2), "--delivery-receipt", str(rcp2), "--w2-decisions", str(w2d)]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "w2_guard", "--batch", "C1_1", "--raw0", str(r_raw2), "--delivery-id", "d2"]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "w2_guard", "--batch", "C1_1", "--out-dir", str(deliv2), "--delivery-receipt", str(rcp2), "--w2-decisions", str(w2d)]), c.EXIT_CONFLICT)

            # 3. Multilang & Parsing: UTF-16-LE/BE BOM, Roman Chapitre XII, en->id Spanish fail, radar heading & reverse missing source, ja kanji title-only
            for enc in ("utf-16-le", "utf-16-be"):
                bom = b"\xff\xfe" if enc == "utf-16-le" else b"\xfe\xff"
                u_bytes = bom + "第1章 开始\n正文一。\n\n第2章 继续\n正文二。\n".encode(enc)
                u_spans = c.parse_chapters_from_bytes(u_bytes, r"^第\d+章", encoding="utf-16")
                self.assertEqual([s.chapter_num for s in u_spans], [1, 2])
            self.assertEqual(c.parse_heading_metadata("Chapitre XII: Nocturne")["major_num"], 12)

            id_prof = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "id" / "profile.json").read_text(encoding="utf-8"))
            en_src_p = vs.strict_json_loads((REPO_ROOT / "presets" / "source_languages" / "en" / "hygiene_patterns.json").read_text(encoding="utf-8"))
            ok_es, es_diag = integrity.verify_target_language_2stage(
                "Capítulo 1: Noche\nLas estrellas brillaban sobre el valle oscuro cuando los viajeros caminaron por el sendero largo.",
                source_lang="en",
                target_lang="id",
                source_markers=en_src_p["detection_markers"],
                target_markers=id_prof["detection_markers"],
                master_terms=[],
            )
            self.assertFalse(ok_es)
            self.assertEqual(es_diag["reason"], "wrong_latin_target_language")

            # Same-script Cyrillic->Cyrillic falls through Stage 1 into Stage 2 (untranslated Russian rejected for uk target!)
            ru_prof = vs.strict_json_loads((REPO_ROOT / "presets" / "target_languages" / "ru" / "profile.json").read_text(encoding="utf-8"))
            uk_markers = {"script": "cyrillic", "stopwords": ["і", "та", "що", "це", "як", "він", "вона", "або", "чи"], "diacritic_chars": "іїєґ"}
            ok_cy, cy_diag = integrity.verify_target_language_2stage(
                "Глава 1: Ночь\nОн сказал мне, что его книга давно дома, но тебя там нет, да и ты же ушел от него.",
                source_lang="ru",
                target_lang="uk",
                source_markers=ru_prof["detection_markers"],
                target_markers=uk_markers,
                master_terms=[],
            )
            self.assertFalse(ok_cy)
            self.assertEqual(cy_diag["reason"], "same_script_source_language_detected")

            # Radar heading leftover CJK + reverse sweep missing SOURCE_CLEAN.txt fail
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "ja_title", "--source-lang", "zh", "--target-lang", "ja", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "ja_title", "--range", "1-1", "--session", "s1"]), 0)
            nd_j = ws / "novels" / "ja_title"
            bd_j = nd_j / "batches" / "C1_1"
            pat_rev = bd_j / "staging" / "pat_rev.json"
            pat_rev.write_text(json.dumps({"family_id": "rev", "patterns": [{"pattern_id": "p1", "regex": "テスト"}]}), encoding="utf-8")
            (bd_j / "Reader_CURRENT.txt").write_text("第1話　星空\nテスト文です。\n", encoding="utf-8")
            self.assertEqual(radar.main(["--workspace", str(ws), "sweep-family", "--novel", "ja_title", "--batch", "C1_1", "--direction", "target_to_source_reverse", "--pattern-file", str(pat_rev), "--out", str(bd_j / "staging" / "sweep_rev.jsonl")]), c.EXIT_GATE_BLOCKED)
            (bd_j / "Reader_CURRENT.txt").unlink()
            src_j = nd_j / "SOURCE" / "ORIGINAL" / "j1.txt"
            src_j.write_text("第1章 星空\n", encoding="utf-8")
            j_to = bd_j / "staging" / "j_to.json"
            j_to.write_text(json.dumps({"approved": True, "batch_id": "C1_1", "title_only_chapters": [1]}), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "ja_title", "--batch", "C1_1", "--source", str(src_j), "--title-only-evidence-receipt", str(j_to)]), 0)
            _deliver_w2_direct(ws, "ja_title", "C1_1", "dj")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "ja_title", "--batch", "C1_1", "--chunk-size", "1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "ja_title", "--batch", "C1_1"]), 0)
            (bd_j / "staging" / "w3_chunks" / "chunk_001_1.txt").write_text("第1話　星空\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "ja_title", "--batch", "C1_1", "--chunk", "chunk_001", "--attempt-id", "1"]), 0)

            # Heading leftover CJK fails in validate-w3-chunk and flags in radar.scan (zh->vi)
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "hdr_cjk", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "hdr_cjk", "--range", "1-1", "--session", "s1"]), 0)
            bd_h = ws / "novels" / "hdr_cjk" / "batches" / "C1_1"
            (bd_h / "SOURCE_CLEAN.txt").write_text("第1章 测试\n清晨微风吹过庭院。\n", encoding="utf-8")
            _deliver_w2_direct(ws, "hdr_cjk", "C1_1", "dh")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "hdr_cjk", "--batch", "C1_1", "--chunk-size", "1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "hdr_cjk", "--batch", "C1_1"]), 0)
            bad_h_txt = "Chương 1: 残留\nBuổi sáng làn gió nhẹ thổi qua khoảng sân yên tĩnh trước hiên nhà.\n"
            (bd_h / "staging" / "w3_chunks" / "chunk_001_1.txt").write_text(bad_h_txt, encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "hdr_cjk", "--batch", "C1_1", "--chunk", "chunk_001", "--attempt-id", "1"]), c.EXIT_GATE_BLOCKED)
            raw_h = bd_h / "staging" / "raw_h.txt"
            raw_h.write_text(bad_h_txt, encoding="utf-8")
            _bs_h = c.load_json_validated(bd_h / "BATCH_STATE.json", "BATCH_STATE")
            _bs_h["w3_merged_raw0_sha"] = c.sha256_file(raw_h)
            c.atomic_write_json(bd_h / "BATCH_STATE.json", _bs_h, allowed_root=ws / "novels" / "hdr_cjk")
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "hdr_cjk", "--batch", "C1_1", "--raw0", str(raw_h), "--delivery-id", "dh"]), 0)
            self.assertEqual(radar.main(["--workspace", str(ws), "scan", "--novel", "hdr_cjk", "--batch", "C1_1", "--out", str(bd_h / "staging" / "rh.jsonl")]), 0)
            self.assertTrue(any(r.get("check") == "leftover_source_script" for r in (json.loads(x) for x in (bd_h / "staging" / "rh.jsonl").read_text(encoding="utf-8").splitlines() if x.strip())))

            # 4. check-a51: stale-SHA KEEP masking live OPEN + cross-session KEEP conflict blocked
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "a51_h", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "a51_h", "--range", "1-1", "--session", "s1"]), 0)
            bd_a = ws / "novels" / "a51_h" / "batches" / "C1_1"
            (bd_a / "SOURCE_CLEAN.txt").write_text("第1章 风\n微风吹过山坡。\n", encoding="utf-8")
            ra0 = bd_a / "staging" / "ra0.txt"
            ra0.write_text("Chương 1: Gió\nLàn gió nhẹ thổi qua sườn đồi xanh ngắt.\n", encoding="utf-8")
            _deliver_w2_direct(ws, "a51_h", "C1_1", "da", raw0_path=ra0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "a51_h", "--batch", "C1_1", "--raw0", str(ra0), "--delivery-id", "da"]), 0)
            rsha_a = c.sha256_file(bd_a / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "a51_h", "--batch", "C1_1", "--chapters", "1-1", "--input-sha", rsha_a]), 0)
            base_l = [
                _ledger(1, "radar_done", rsha_a, review_mode="RADAR", reader_sha=rsha_a),
                _ledger(1, "semantic_reviewed", rsha_a, review_mode="INDEPENDENT", reader_sha=rsha_a, session_id="s1"),
                _ledger(None, "summary", rsha_a, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", reader_sha=rsha_a),
            ]
            # Late stale KEEP cannot mask live OPEN
            stale_mask = base_l + [
                _ledger(1, "verified", rsha_a, action_status="OPEN", review_mode="INDEPENDENT", verdict="FAIL", blocking_level="A", finding_id="F_MASK", reader_sha=rsha_a, session_id="s1"),
                _ledger(1, "verified", "0" * 64, action_status="KEEP", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", finding_id="F_MASK", reader_sha="0" * 64, session_id="s1"),
            ]
            (bd_a / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in stale_mask) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "a51_h", "--batch", "C1_1"]), c.EXIT_GATE_BLOCKED)
            # Cross-session KEEP on s2 cannot silence FAIL/FIX on s1
            cross_keep = base_l + [
                _ledger(1, "verified", rsha_a, action_status="FIX", review_mode="INDEPENDENT", verdict="FAIL", blocking_level="A", finding_id="F_X", reader_sha=rsha_a, session_id="s1"),
                _ledger(1, "verified", rsha_a, action_status="KEEP", review_mode="INDEPENDENT", verdict="PASS", blocking_level="A", finding_id="F_X", reader_sha=rsha_a, session_id="s2"),
            ]
            (bd_a / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in cross_keep) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "a51_h", "--batch", "C1_1"]), c.EXIT_GATE_BLOCKED)

            # Verify check_input_path resolves workspace-relative path even when cwd equals another repo checkout containing identical relative path
            prev_cwd = Path.cwd()
            os.chdir(REPO_ROOT)
            try:
                resolved_tpl = c.check_input_path(
                    "presets/target_languages/vi/webnovel_chapter_split_custom.json",
                    ws,
                    allowed_roots=(ws / "presets",),
                )
                self.assertEqual(resolved_tpl, Path(os.path.realpath(ws / "presets" / "target_languages" / "vi" / "webnovel_chapter_split_custom.json")))
            finally:
                os.chdir(prev_cwd)

            # 5. Tier-3 system-apply blocks out-of-proposal live SYSTEM_VERSIONS drift (close open batches first!)
            for nid_c, bat_c in [("w2_guard", "C1_1"), ("ja_title", "C1_1"), ("hdr_cjk", "C1_1"), ("a51_h", "C1_1")]:
                self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", nid_c, "--batch", bat_c, "--session", "s1", "--force-abandon"]), 0)
            target_m = "core/workflow/stages/W1_SOURCE.md"
            cand_d = ws / "core" / "shared" / "system_patches" / "staging"
            cand_d.mkdir(parents=True, exist_ok=True)
            cand_w1 = cand_d / "cand_w1_drift.md"
            cand_w1.write_text((ws / target_m).read_text(encoding="utf-8") + "\n- Hardened tip.\n", encoding="utf-8")
            bs_w1 = c.sha256_file(ws / target_m)
            rs_w1 = c.sha256_file(cand_w1)
            bnd_s = integrity._compute_candidate_bundle_sha256([{"target_relpath": target_m, "op": "replace", "base_sha256": bs_w1, "result_sha256": rs_w1}])
            prop_s = ws / "user_config" / "prop_drift.json"
            prop_s.write_text(json.dumps({"patch_id": "drift_p01", "changes": [{"target_relpath": target_m, "base_sha256": bs_w1, "result_sha256": rs_w1, "candidate_relpath": "core/shared/system_patches/staging/cand_w1_drift.md"}]}), encoding="utf-8")
            qa_s = ws / "user_config" / "qa_drift.json"
            qa_s.write_text(json.dumps({"patch_id": "drift_p01", "review_mode": "INDEPENDENT", "verdict": "PASS", "candidate_bundle_sha256": bnd_s}), encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-stage", "--proposal", str(prop_s)]), 0)
            # Mutate an unrelated tracked file BEFORE system-apply -> MUST fail SYSTEM_MANIFEST_DRIFT!
            other_f = ws / "core" / "workflow" / "stages" / "W6_LEARNING.md"
            saved_w6 = other_f.read_bytes()
            other_f.write_text(other_f.read_text(encoding="utf-8") + "\n<!-- external drift -->\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-apply", "--patch-id", "drift_p01", "--qa-receipt", str(qa_s)]), c.EXIT_CONFLICT)

            # P1-1..P1-5: restore W6_LEARNING.md, run system-apply, then verify status validation, COMMITTED drift, 3rd-party target/SV drift & missing backups
            other_f.write_bytes(saved_w6)
            pre_sv_b = (ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json").read_bytes()
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-apply", "--patch-id", "drift_p01", "--qa-receipt", str(qa_s)]), 0)
            post_sv_b = (ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json").read_bytes()
            post_sv_sha = c.sha256_bytes(post_sv_b)
            sys_p_dir = ws / "core" / "shared" / "system_patches"
            jp_d = sys_p_dir / "pending" / c.TIER3_SWAP_JOURNAL_NAME
            bname_w1 = f"{c.sha256_bytes(target_m.encode('utf-8'))[:16]}__{Path(target_m).name}.bak"
            base_j_doc = {
                "patch_id": "drift_p01",
                "status": "APPLYING",
                "sv_base_sha256": c.sha256_bytes(pre_sv_b),
                "sv_result_sha256": post_sv_sha,
                "changes": [
                    {
                        "op": "replace",
                        "target_relpath": target_m,
                        "base_sha256": bs_w1,
                        "result_sha256": rs_w1,
                        "backup_name": bname_w1,
                        "created_new": False,
                    }
                ],
            }
            # P1-2: reject unknown/missing swap journal status without touching disk
            for bad_st_j in ({**base_j_doc, "status": "BOGUS"}, {k: v for k, v in base_j_doc.items() if k != "status"}):
                jp_d.write_text(json.dumps(bad_st_j), encoding="utf-8")
                self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), c.EXIT_CONFLICT)
                self.assertTrue(jp_d.is_file())
            # P1-3: COMMITTED journal fails closed when target or SYSTEM_VERSIONS.json drifted from result SHA
            jp_d.write_text(json.dumps({**base_j_doc, "status": "COMMITTED", "rules_version": 2}), encoding="utf-8")
            (ws / target_m).write_bytes(b"drifted committed target\n")
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), c.EXIT_CONFLICT)
            self.assertTrue(jp_d.is_file())
            (ws / target_m).write_bytes(cand_w1.read_bytes())
            # Switch back to APPLYING and verify P1-4, P1-1, P1-5 & full restore
            jp_d.write_text(json.dumps(base_j_doc), encoding="utf-8")
            # P1-4: 3rd-party live edit on target_m fails closed without overwriting or deleting journal
            (ws / target_m).write_bytes(b"third-party edit after apply\n")
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), c.EXIT_CONFLICT)
            self.assertTrue(jp_d.is_file())
            self.assertEqual((ws / target_m).read_bytes(), b"third-party edit after apply\n")
            # P1-1: 3rd-party live edit on SYSTEM_VERSIONS.json fails closed even while SYSTEM_VERSIONS.json.bak is valid
            (ws / target_m).write_bytes(cand_w1.read_bytes())
            (sys_p_dir / "SYSTEM_VERSIONS.json").write_bytes(b'{"tampered": true}\n')
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), c.EXIT_CONFLICT)
            self.assertTrue(jp_d.is_file())
            self.assertEqual((sys_p_dir / "SYSTEM_VERSIONS.json").read_bytes(), b'{"tampered": true}\n')
            # P1-5: missing SYSTEM_VERSIONS.json.bak fails closed without fabricating manifest or removing journal
            (sys_p_dir / "SYSTEM_VERSIONS.json").write_bytes(post_sv_b)
            sv_bak_p = sys_p_dir / "backups" / "drift_p01" / "SYSTEM_VERSIONS.json.bak"
            sv_bak_bytes = sv_bak_p.read_bytes()
            sv_bak_p.unlink()
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), c.EXIT_IO)
            self.assertTrue(jp_d.is_file())
            # Restore sv_bak -> full clean system-recover succeeds restoring target_m & SYSTEM_VERSIONS.json!
            sv_bak_p.write_bytes(sv_bak_bytes)
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), 0)
            self.assertEqual(c.sha256_file(ws / target_m), bs_w1)
            self.assertEqual((ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json").read_bytes(), pre_sv_b)

    def test_13_wheel_false_workspace_guard_and_preset_list_fail_closed(self) -> None:
        pyproject_txt = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertNotIn('"WORKSPACE.json"', pyproject_txt)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            ws = _make_ws(troot)

            # 1. _common.resolve_workspace rejects site-packages/dist-packages even if WORKSPACE.json is planted
            for pkg_dir_name in ("site-packages", "dist-packages"):
                sp_ws = troot / "venv" / "Lib" / pkg_dir_name / "untw"
                (sp_ws / "core").mkdir(parents=True)
                shutil.copy2(REPO_ROOT / "core" / "WORKSPACE.json", sp_ws / "core" / "WORKSPACE.json")
                with self.assertRaises(c.UNTWError) as ctx:
                    c.resolve_workspace(str(sp_ws))
                self.assertEqual(ctx.exception.code, "SITE_PACKAGES_WORKSPACE_FORBIDDEN")
                self.assertEqual(ctx.exception.exit_code, c.EXIT_USAGE)

            # 2. batch preset-list fails closed (exit 2) when presets/ or any tracked preset subfolder is missing/empty
            ws_no_presets = troot / "ws_no_presets"
            ws_no_presets.mkdir()
            (ws_no_presets / "core").mkdir()
            shutil.copy2(REPO_ROOT / "core" / "WORKSPACE.json", ws_no_presets / "core" / "WORKSPACE.json")
            self.assertEqual(batch.main(["--workspace", str(ws_no_presets), "preset-list"]), c.EXIT_USAGE)

            ws_empty_genre = troot / "ws_empty_genre"
            (ws_empty_genre / "core").mkdir(parents=True)
            shutil.copy2(REPO_ROOT / "core" / "WORKSPACE.json", ws_empty_genre / "core" / "WORKSPACE.json")
            shutil.copytree(REPO_ROOT / "presets", ws_empty_genre / "presets")
            for md in (ws_empty_genre / "presets" / "genres").glob("*.md"):
                md.unlink()
            self.assertEqual(batch.main(["--workspace", str(ws_empty_genre), "preset-list"]), c.EXIT_USAGE)

            # 3. Simulated site-packages launcher: --help/--version work without workspace; operational cmds fail closed;
            # valid UNTW_ROOT and --workspace succeed and never write novels/ or user_config/ into site-packages
            sp_root = troot / "venv2" / "Lib" / "site-packages"
            sp_root.mkdir(parents=True)
            sp_launcher = sp_root / "untw.py"
            shutil.copy2(REPO_ROOT / "untw.py", sp_launcher)
            clean_env = {"PATH": "", "PYTHONPATH": str(REPO_ROOT)}
            for arg_set in (["--help"], ["--version"], ["batch", "--help"], ["lint", "--help"], ["bridges", "--help"]):
                proc_ok = subprocess.run(
                    [sys.executable, "-B", str(sp_launcher), *arg_set],
                    cwd=str(troot),
                    env=clean_env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc_ok.returncode, 0, f"{arg_set} failed: {proc_ok.stderr}")
                if arg_set == ["--version"]:
                    import core
                    self.assertEqual(proc_ok.stdout.strip(), f"untw {core.__version__}")

            for denied_args in (
                ["batch", "--json", "preset-list"],
                ["lint", "--strict"],
                ["batch", "--json", "init-novel", "--novel", "oops", "--check-only"],
            ):
                proc_deny = subprocess.run(
                    [sys.executable, "-B", str(sp_launcher), *denied_args],
                    cwd=str(troot),
                    env=clean_env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc_deny.returncode, 2, f"Expected exit 2 for {denied_args}, got {proc_deny.returncode}")
                self.assertIn("site-packages", proc_deny.stderr)

            self.assertFalse((sp_root / "novels").exists())
            self.assertFalse((sp_root / "user_config").exists())

            proc_env = subprocess.run(
                [sys.executable, "-B", str(sp_launcher), "batch", "--json", "preset-list"],
                cwd=str(troot),
                env={**clean_env, "UNTW_ROOT": str(ws)},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_env.returncode, 0, proc_env.stderr)
            d_env = json.loads(proc_env.stdout)
            self.assertEqual(d_env["status"], "OK")
            self.assertTrue(d_env["source_languages"] and d_env["target_languages"] and d_env["genres"])

            proc_flag = subprocess.run(
                [sys.executable, "-B", str(sp_launcher), "batch", "--workspace", str(ws), "--json", "preset-list"],
                cwd=str(troot),
                env=clean_env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_flag.returncode, 0, proc_flag.stderr)
            d_flag = json.loads(proc_flag.stdout)
            self.assertEqual(d_flag["status"], "OK")
            self.assertEqual(len(d_flag["source_languages"]), 5)
            self.assertEqual(len(d_flag["target_languages"]), 17)
            self.assertEqual(len(d_flag["genres"]), 8)


class TestBuild1WP0WP2Regressions(unittest.TestCase):
    """Focused positive & unseen negative proofs for BUILD 1 (WP0 + WP1 + WP2)."""

    def test_wp0_tier3_no_env_bypass_and_self_review_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            sv_p = ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json"
            sv_d = json.loads(sv_p.read_text(encoding="utf-8"))
            sv_d["tracked_files"] = {k: v for k, v in sv_d["tracked_files"].items() if (ws / k).is_file()}
            sv_p.write_text(json.dumps(sv_d, indent=2) + "\n", encoding="utf-8")
            target_rel = "core/workflow/stages/W1_SOURCE.md"
            cand_dir = ws / "core" / "shared" / "system_patches" / "staging"
            cand_dir.mkdir(parents=True, exist_ok=True)
            cand_p = cand_dir / "c_w1.md"
            cand_p.write_text((ws / target_rel).read_text(encoding="utf-8") + "\n<!-- wp0 note -->\n", encoding="utf-8")
            bs_s, rs_s = c.sha256_file(ws / target_rel), c.sha256_file(cand_p)
            bnd = integrity._compute_candidate_bundle_sha256([{"target_relpath": target_rel, "op": "replace", "base_sha256": bs_s, "result_sha256": rs_s}])
            prop = ws / "user_config" / "p_wp0.json"
            prop.write_text(json.dumps({"patch_id": "wp0_p1", "changes": [{"target_relpath": target_rel, "base_sha256": bs_s, "result_sha256": rs_s, "candidate_relpath": "core/shared/system_patches/staging/c_w1.md"}]}), encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-stage", "--proposal", str(prop)]), 0)

            # R05-06: plain-text non-JSON signoff, wrong patch_id, wrong bundle SHA, traversal all rejected
            bad_txt = ws / "user_config" / "ok.txt"
            bad_txt.write_text("approved by human\n", encoding="utf-8")
            qa_sr = ws / "user_config" / "qa_sr.json"
            for bad_ref, bad_payload in [
                ("../escape.json", None),
                ("user_config/ok.txt", None),
                ("user_config/sr_wrong_pid.json", {"ceo_approved": True, "patch_id": "other", "candidate_bundle_sha256": bnd}),
                ("user_config/sr_wrong_bnd.json", {"ceo_approved": True, "patch_id": "wp0_p1", "candidate_bundle_sha256": "0" * 64}),
                ("user_config/sr_false.json", {"ceo_approved": "true", "patch_id": "wp0_p1", "candidate_bundle_sha256": bnd}),
            ]:
                if bad_payload is not None:
                    (ws / bad_ref).write_text(json.dumps(bad_payload), encoding="utf-8")
                qa_sr.write_text(json.dumps({"patch_id": "wp0_p1", "review_mode": "SELF_REVIEW", "verdict": "PASS", "candidate_bundle_sha256": bnd, "ceo_fallback_signoff_ref": bad_ref}), encoding="utf-8")
                self.assertEqual(integrity.main(["--workspace", str(ws), "system-apply", "--patch-id", "wp0_p1", "--qa-receipt", str(qa_sr)]), c.EXIT_GATE_BLOCKED, bad_ref)

            # NEW-06: UNTW_TIER3_DRY_RUN=1 MUST NOT bypass staging unittest subprocess!
            good_sr = ws / "user_config" / "sr_ok.json"
            good_sr.write_text(json.dumps({"ceo_approved": True, "patch_id": "wp0_p1", "candidate_bundle_sha256": bnd}), encoding="utf-8")
            qa_sr.write_text(json.dumps({"patch_id": "wp0_p1", "review_mode": "SELF_REVIEW", "verdict": "PASS", "candidate_bundle_sha256": bnd, "ceo_fallback_signoff_ref": "user_config/sr_ok.json"}), encoding="utf-8")
            fake_proc = mock.Mock(returncode=1, stdout="", stderr="injected unit failure")
            real_subproc_run = subprocess.run
            py_staging_calls: list[dict[str, Any]] = []

            def _selective_run(*r_args: Any, **r_kwargs: Any) -> Any:
                cmd = r_args[0] if r_args else r_kwargs.get("args")
                if isinstance(cmd, (list, tuple)) and cmd and str(cmd[0]) == sys.executable:
                    py_staging_calls.append({"args": r_args, "kwargs": r_kwargs})
                    return fake_proc
                return real_subproc_run(*r_args, **r_kwargs)

            prev_flag = integrity._IN_STAGING_UNITTEST_EVAL
            from tools import lint_harness as _lh, sync_agent_bridges as _sab
            try:
                integrity._IN_STAGING_UNITTEST_EVAL = False
                with (
                    mock.patch.dict(os.environ, {"UNTW_TIER3_DRY_RUN": "1", "HOST_SECRET_TOKEN": "leak"}),
                    mock.patch.object(_lh, "run_lint", return_value=(0, [], {})),
                    mock.patch.object(_sab, "sync_bridges", return_value=(0, [])),
                    mock.patch.object(subprocess, "run", side_effect=_selective_run),
                ):
                    with self.assertRaises(c.UNTWError) as ctx_by:
                        integrity._dispatch(["--workspace", str(ws), "system-apply", "--patch-id", "wp0_p1", "--qa-receipt", str(qa_sr)])
                    self.assertEqual(ctx_by.exception.exit_code, c.EXIT_GATE_BLOCKED)
                    self.assertEqual(ctx_by.exception.code, "STAGING_UNITTEST_FAILED")
                    self.assertEqual(len(py_staging_calls), 1)
                    called_env = py_staging_calls[0]["kwargs"].get("env", {})
                    self.assertNotIn("UNTW_TIER3_DRY_RUN", called_env)
                    self.assertNotIn("HOST_SECRET_TOKEN", called_env)
            finally:
                integrity._IN_STAGING_UNITTEST_EVAL = prev_flag

    def test_wp1_clean_source_numerals_decimals_receipts_retention_egress_w6(self) -> None:
        # NEW-04: positional & omitted-hundred Chinese numerals + 一百十/一百十五 preservation
        for tok, want in [("一零一", 101), ("二三四", 234), ("一〇〇一", 1001), ("二〇二", 202), ("一九十九", 199), ("二三十五", 235), ("一百十", 110), ("一百十五", 115), ("零", None)]:
            self.assertEqual(c.parse_chinese_numeral(tok), want, tok)
        # NEW-05: Korean 제98.5화 & bare 98.5 detected as subchapter while '99. Title' stays integer 99
        self.assertEqual(c.parse_heading_metadata("제98.5화 외전")["kind"], "subchapter")
        self.assertEqual(c.parse_heading_metadata("98.5 Bonus")["kind"], "subchapter")
        m99 = c.parse_heading_metadata("99. Title")
        self.assertEqual((m99["kind"], m99["major_num"]), ("numbered", 99))

        # NEW-05: decimal sub-chapters never collide with integer chapter 98
        raw_dec = (
            "Chương 98: Chính văn\nNội dung chính.\n\n"
            "Chương 98.5: Ngoại truyện\nNội dung phụ.\n\n"
            "Chương 99: Tiếp theo\nNội dung tiếp.\n"
        ).encode("utf-8")
        spans_dec = c.parse_chapters_from_bytes(raw_dec, c.UNIVERSAL_TARGET_HEADING_REGEX)
        self.assertEqual([s.chapter_num for s in spans_dec], [98, 99])
        self.assertIn("Chương 98.5: Ngoại truyện", spans_dec[0].normalized_text)
        dhits = c.detect_decimal_subchapter_headings(raw_dec.decode("utf-8") + "\n第101.5章 番外\n")
        self.assertEqual([(h["major_num"], h["sub_part"]) for h in dhits], [(98, "5"), (101, "5")])

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "wp1_n", "--source-lang", "zh", "--target-lang", "vi"]), 0)
            nd = ws / "novels" / "wp1_n"

            # R02-01 + R02-06 + NEW-09: interior repeated prose kept, boundary watermark stripped, --plan-sha required
            chs_txt = []
            for k in range(1, 6):
                filler_top = "\n".join(f"第{k}章开头句子{j}，微风拂过青石长街与古老院落，晨光洒满亭台楼阁与远方连绵青山。" for j in range(1, 6))
                filler_bot = "\n".join(f"第{k}章结尾句子{j}，远处钟声悠扬回荡在山谷间，树影摇曳映照出静谧安宁的夜晚。" for j in range(1, 8))
                chs_txt.append(f"第{k}章 标题{k}\n欢迎访问测试水印\n{filler_top}\n他沉默了片刻。\n{filler_bot}\n")
            src_wm = nd / "SOURCE" / "ORIGINAL" / "wm.txt"
            src_wm.write_text("\n".join(chs_txt), encoding="utf-8")
            rc_d, res_d, _ = batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--dry-run"])
            self.assertEqual(rc_d, 0, res_d)
            self.assertEqual(res_d["removed_lines"], 5)
            self.assertTrue(all(it["text"] == "欢迎访问测试水印" and it["zone"] == "boundary" for it in res_d["removed_preview"]))
            out_cl = nd / "SOURCE" / "CORRECTED" / "wm_clean.txt"
            with self.assertRaises(c.UNTWError) as ctx_no_p:
                batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--out", str(out_cl), "--apply"])
            self.assertEqual(ctx_no_p.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_no_p.exception.code, "CLEAN_APPROVAL_REQUIRED")
            with self.assertRaises(c.UNTWError) as ctx_bad_p:
                batch._dispatch(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--out", str(out_cl), "--apply", "--plan-sha", "0" * 64])
            self.assertEqual(ctx_bad_p.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_bad_p.exception.code, "CLEAN_PLAN_SHA_MISMATCH")
            self.assertEqual(batch.main(["--workspace", str(ws), "clean-source", "--novel", "wp1_n", "--source", str(src_wm), "--out", str(out_cl), "--apply", "--plan-sha", res_d["plan_sha256"]]), 0)
            cleaned_t = out_cl.read_text(encoding="utf-8")
            self.assertNotIn("欢迎访问测试水印", cleaned_t)
            self.assertEqual(cleaned_t.count("他沉默了片刻。"), 5)

            # R04-13: commit-deltas --no-promotion works without --deltas; omitting both fails
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "wp1_n", "--stage-context", "w6", "--no-promotion"]), 0)
            with self.assertRaises(c.UNTWError) as ctx_nd:
                guarded_patch._dispatch(["--workspace", str(ws), "commit-deltas", "--novel", "wp1_n", "--stage-context", "w6"])
            self.assertEqual(ctx_nd.exception.exit_code, c.EXIT_USAGE)
            self.assertEqual(ctx_nd.exception.code, "DELTAS_REQUIRED")

            # R02-04: new-adoption requires exact deltas_sha256
            ad_d = nd / "staging" / "ad.jsonl"
            ad_d.write_text(json.dumps({"target_file": "CANON_STYLE.md", "append_rule": "- Adopted tone"}) + "\n", encoding="utf-8")
            ad_r = nd / "staging" / "ad_rcpt.json"
            ad_r.write_text(json.dumps({"approved": True, "novel_id": "wp1_n", "primary_edition_id": "main", "initial_authority_version": 1, "input_manifest_sha256": "a" * 64, "deltas_sha256": "0" * 64}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "wp1_n", "--stage-context", "new-adoption", "--deltas", str(ad_d), "--adoption-receipt", str(ad_r)]), c.EXIT_GATE_BLOCKED)
            ad_r.write_text(json.dumps({"approved": True, "novel_id": "wp1_n", "primary_edition_id": "main", "initial_authority_version": 1, "input_manifest_sha256": "a" * 64, "deltas_sha256": c.sha256_file(ad_d)}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "wp1_n", "--stage-context", "new-adoption", "--deltas", str(ad_d), "--adoption-receipt", str(ad_r)]), 0)

            # R05-04: check-egress-consent blocks staging root & non-empty dir without --clean-stage
            eg_c = nd / "staging" / "egress_consent.json"
            eg_c.write_text(json.dumps({"schema_version": 1, "novel_id": "wp1_n", "approved": True, "service": "nlm", "approved_at": c.utc_now_iso(), "purpose": "test", "allowed_files": [{"relpath": "SOURCE/ORIGINAL/wm.txt", "sha256": c.sha256_file(src_wm)}]}), encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-egress-consent", "--novel", "wp1_n", "--service", "nlm", "--files", str(src_wm), "--stage-chunks-dir", str(nd / "staging")]), c.EXIT_USAGE)
            eg_dir = nd / "staging" / "eg_out"
            eg_dir.mkdir(parents=True, exist_ok=True)
            stale_f = eg_dir / "stale.txt"
            stale_f.write_text("leftover", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_eg:
                integrity._dispatch(["--workspace", str(ws), "check-egress-consent", "--novel", "wp1_n", "--service", "nlm", "--files", str(src_wm), "--stage-chunks-dir", str(eg_dir)])
            self.assertEqual(ctx_eg.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_eg.exception.code, "EGRESS_STAGE_DIR_NOT_EMPTY")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-egress-consent", "--novel", "wp1_n", "--service", "nlm", "--files", str(src_wm), "--stage-chunks-dir", str(eg_dir), "--clean-stage"]), 0)
            self.assertFalse(stale_f.exists())

            # R05-03 + NEW-07: compact-history protects evidence_ref & fails closed on corrupt .frozen_exports.json
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "wp1_n", "--range", "1-1", "--session", "s1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "wp1_n", "--batch", "C1_1", "--session", "s1", "--force-abandon"]), 0)
            bd = nd / "batches" / "C1_1"
            keep_ev = bd / "staging" / "pending_ev.json"
            drop_tmp = bd / "staging" / "scratch.tmp"
            keep_ev.write_text("{}", encoding="utf-8")
            drop_tmp.write_text("bye", encoding="utf-8")
            (bd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl").write_text(json.dumps({"item_id": "fb1", "target_stage": "W4", "status": "PENDING", "evidence_ref": "staging/pending_ev.json"}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "compact-history", "--novel", "wp1_n", "--prune-closed-staging", "--apply"]), 0)
            self.assertTrue(keep_ev.is_file())
            self.assertFalse(drop_tmp.exists())
            (bd / "exports" / ".frozen_exports.json").write_text("{corrupt", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_fz:
                guarded_patch._dispatch(["--workspace", str(ws), "compact-history", "--novel", "wp1_n", "--prune-old-exports"])
            self.assertEqual(ctx_fz.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_fz.exception.code, "INVALID_FROZEN_MANIFEST")

    def test_wp2_w3_prereq_a51_independence_save_edits_aba_and_g09(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "wp2_n", "--source-lang", "zh", "--target-lang", "vi", "--w3-lane", "agent_direct", "--qa-mode", "light_mode", "--review-scope", "flagged_only"]), 0)
            nd = ws / "novels" / "wp2_n"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "wp2_n", "--range", "1-2", "--session", "sess_A"]), 0)
            bd = nd / "batches" / "C1_2"
            src = nd / "SOURCE" / "ORIGINAL" / "s.txt"
            src.write_text("第1章 一\n清晨微风吹过庭院。\n\n第2章 二\n夜晚星光照亮长街。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "wp2_n", "--batch", "C1_2", "--source", str(src)]), 0)

            # R03-04: ABA session reuse blocked; B -> B allowed
            self.assertEqual(batch.main(["--workspace", str(ws), "resume", "--novel", "wp2_n", "--batch", "C1_2", "--session", "sess_B", "--from-session", "sess_A"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "resume", "--novel", "wp2_n", "--batch", "C1_2", "--session", "sess_B"]), 0)
            with self.assertRaises(c.UNTWError) as ctx_aba:
                batch._dispatch(["--workspace", str(ws), "resume", "--novel", "wp2_n", "--batch", "C1_2", "--session", "sess_A", "--from-session", "sess_B"])
            self.assertEqual(ctx_aba.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_aba.exception.code, "STALE_SESSION_REUSE")

            # R03-01: w3-plan blocked before verify-w2-delivery
            with self.assertRaises(c.UNTWError) as ctx_w3:
                batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", "wp2_n", "--batch", "C1_2", "--chunk-size", "2"])
            self.assertEqual(ctx_w3.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_w3.exception.code, "W2_DELIVERY_REQUIRED")

            # R03-03: mark-hold rejects out-of-batch chapter cleanly (no KeyError)
            bad_hr = bd / "staging" / "hr.json"
            bad_hr.write_text(json.dumps({"approved": True, "novel_id": "wp2_n", "edition_id": "main", "batch_id": "C1_2", "chapters": [99]}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_oob:
                batch._dispatch(["--workspace", str(ws), "mark-hold", "--novel", "wp2_n", "--batch", "C1_2", "--chapters", "99-99", "--ceo-hold-receipt", str(bad_hr)])
            self.assertEqual(ctx_oob.exception.exit_code, c.EXIT_USAGE)
            self.assertEqual(ctx_oob.exception.code, "CHAPTER_NOT_IN_BATCH")

            # Complete W2 -> W3 with session_ref="w3_tr_1" -> merge -> intake-raw0 rejects drifted file
            _deliver_w2_direct(ws, "wp2_n", "C1_2", "d_wp2")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "wp2_n", "--batch", "C1_2", "--chunk-size", "2"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "wp2_n", "--batch", "C1_2", "--session-ref", "w3_tr_1"]), 0)
            raw_ok = "Chương 1: Một\nBuổi sáng làn gió nhẹ thổi qua khoảng sân yên tĩnh.\n\nChương 2: Hai\nĐêm xuống ánh sao chiếu sáng con phố dài hun hút.\n"
            (bd / "staging" / "w3_chunks" / "chunk_001_1.txt").write_text(raw_ok, encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "wp2_n", "--batch", "C1_2", "--chunk", "chunk_001", "--attempt-id", "1"]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", "wp2_n", "--batch", "C1_2"]), 0)
            forged_r0 = bd / "staging" / "forged.txt"
            forged_r0.write_text(raw_ok + "\nExtra line.\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_fr:
                integrity._dispatch(["--workspace", str(ws), "intake-raw0", "--novel", "wp2_n", "--batch", "C1_2", "--raw0", str(forged_r0), "--delivery-id", "d_wp2"])
            self.assertEqual(ctx_fr.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_fr.exception.code, "W3_MERGED_RAW0_MISMATCH")
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "wp2_n", "--batch", "C1_2", "--raw0", str(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt"), "--delivery-id", "d_wp2"]), 0)

            # R03-02 + R04-03: audited_chapters without sem_done_chs + verified blocked!
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "wp2_n", "--batch", "C1_2", "--chapters", "1-2", "--input-sha", rsha, "--spot-checked", "--audited"]), 0)
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in [
                _ledger(1, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(2, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(None, "summary", rsha, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", reader_sha=rsha, session_id="ind_1"),
            ]) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_sp:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "wp2_n", "--batch", "C1_2"])
            self.assertEqual(ctx_sp.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_sp.exception.code, "SPOT_CHECK_SAMPLE_TOO_SMALL")

            # NEW-12: translator session w3_tr_1 blocked from issuing INDEPENDENT verdict
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "wp2_n", "--batch", "C1_2", "--chapters", "1-1", "--input-sha", rsha]), 0)
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in [
                _ledger(1, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(2, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(1, "semantic_reviewed", rsha, review_mode="INDEPENDENT", reader_sha=rsha, session_id="w3_tr_1"),
                _ledger(None, "summary", rsha, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", reader_sha=rsha, session_id="ind_1"),
            ]) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_tr:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "wp2_n", "--batch", "C1_2"])
            self.assertEqual(ctx_tr.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_tr.exception.code, "TRANSLATOR_SELF_REVIEW_FORBIDDEN")

            # R03-09: mismatched review_package_sha256 blocked; matching evidence_ref passes
            pkg_f = bd / "staging" / "rpkg_1.json"
            pkg_f.write_text('{"ok":true}\n', encoding="utf-8")
            bad_sem = _ledger(1, "semantic_reviewed", rsha, review_mode="INDEPENDENT", reader_sha=rsha, session_id="ind_1")
            bad_sem["review_package_sha256"] = "f" * 64
            bad_sem["evidence_ref"] = "staging/rpkg_1.json"
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in [
                _ledger(1, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(2, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                bad_sem,
                _ledger(None, "summary", rsha, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", reader_sha=rsha, session_id="ind_1"),
            ]) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_pk:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "wp2_n", "--batch", "C1_2"])
            self.assertEqual(ctx_pk.exception.exit_code, c.EXIT_GATE_BLOCKED)
            self.assertEqual(ctx_pk.exception.code, "REVIEW_PACKAGE_SHA_MISMATCH")
            bad_sem["review_package_sha256"] = c.sha256_file(pkg_f)
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in [
                _ledger(1, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                _ledger(2, "radar_done", rsha, review_mode="RADAR", reader_sha=rsha),
                bad_sem,
                _ledger(None, "summary", rsha, action="summary", action_status="SUMMARY", review_mode="INDEPENDENT", reader_sha=rsha, session_id="ind_1"),
            ]) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "wp2_n", "--batch", "C1_2"]), 0)

            # R04-02 + NEW-11: sync-manual-edit blocks self-baseline & forged copy baseline; handles CRLF-only edit consistently
            rdr_p = bd / "Reader_CURRENT.txt"
            orig_bytes = rdr_p.read_bytes()
            edited_crlf = orig_bytes.replace(b"\r\n", b"\n") if b"\r\n" in orig_bytes else orig_bytes.replace(b"\n", b"\r\n")
            self.assertNotEqual(edited_crlf, orig_bytes)
            rdr_p.write_bytes(edited_crlf)
            copy_base = bd / "staging" / "fake_base.txt"
            copy_base.write_bytes(edited_crlf)
            with self.assertRaises(c.UNTWError) as ctx_sb:
                guarded_patch._dispatch(["--workspace", str(ws), "sync-manual-edit", "--novel", "wp2_n", "--batch", "C1_2", "--baseline", str(rdr_p)])
            self.assertEqual(ctx_sb.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_sb.exception.code, "SELF_BASELINE_FORBIDDEN")
            with self.assertRaises(c.UNTWError) as ctx_fb:
                guarded_patch._dispatch(["--workspace", str(ws), "sync-manual-edit", "--novel", "wp2_n", "--batch", "C1_2", "--baseline", str(copy_base)])
            self.assertEqual(ctx_fb.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_fb.exception.code, "UNTRUSTED_BASELINE")
            rc_ws, res_ws, _ = guarded_patch._dispatch(["--workspace", str(ws), "sync-manual-edit", "--novel", "wp2_n", "--batch", "C1_2"])
            self.assertEqual(rc_ws, 0, res_ws)
            self.assertTrue(res_ws["byte_only_change"])
            bs_ws = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertFalse(bs_ws["lifecycle_flags"]["release_ready"])
            self.assertEqual(bs_ws["chapters"]["1"]["state"], "stale")
            self.assertEqual(bs_ws["chapters"]["1"]["input_sha256"], c.sha256_bytes(edited_crlf))

            # R03-05: render-gate-report allows 64-hex inside fenced before/after prose, blocks in reason AND blocks title fence spoof!
            hex64 = "a1b2c3d4" * 8
            g_ok = bd / "staging" / "g_ok.json"
            g_ok.write_text(json.dumps({"stage": "w4", "items": [{"id": "F1", "chapter": 1, "decision": "PATCH", "reason": "Literal puzzle token", "before": f"Rune {hex64}", "after": f"Sigil {hex64}"}]}), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "render-gate-report", "--novel", "wp2_n", "--batch", "C1_2", "--input", str(g_ok), "--out-md", str(bd / "staging" / "rep_ok.md")]), 0)
            g_bad = bd / "staging" / "g_bad.json"
            g_bad.write_text(json.dumps({"stage": "w4", "title": "Gate\n    ````text", "items": [{"id": "F1", "chapter": 1, "decision": "PATCH", "reason": f"sha={hex64}", "before": "a", "after": "b"}]}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_gb:
                batch._dispatch(["--workspace", str(ws), "render-gate-report", "--novel", "wp2_n", "--batch", "C1_2", "--input", str(g_bad), "--out-md", str(bd / "staging" / "rep_bad.md")])
            self.assertEqual(ctx_gb.exception.exit_code, c.EXIT_CONFLICT)
            self.assertEqual(ctx_gb.exception.code, "GATE_REPORT_DIRTY_FRONT")

            # Duplicate normalized chapter keys ("98" & "098") in republish receipt rejected
            dup_rcpt = ws / "novels" / "wp2_n" / "staging" / "dup_repub.json"
            dup_rcpt.write_text(json.dumps({
                "approved": True, "novel_id": "wp2_n", "edition_id": "main", "batch_id": "C1_2",
                "chapters": {"1": "a" * 64, "01": "b" * 64},
            }), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_dup:
                c.verify_republish_receipt_shared(str(dup_rcpt), ws, ws / "novels" / "wp2_n", "wp2_n", "main", "C1_2")
            self.assertEqual(ctx_dup.exception.code, "INVALID_REPUBLISH_RECEIPT")


if __name__ == "__main__":
    unittest.main()

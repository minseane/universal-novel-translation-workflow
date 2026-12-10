"""UNTW Wave 2 tests: R01/R02 F01-F03/F08 adaptive QA2 selector, physical QA2 pack, negative-space, LinguaGacha A locus delta, lossless radar compact-view."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import _common as c, batch, radar  # noqa: E402


class UNTWWave2TopologyAndDispatchTests(unittest.TestCase):
    def _make_batch_ws(self, td: str) -> tuple[Path, str, str, Path]:
        ws = Path(os.path.realpath(td)) / "ws"
        ws.mkdir()
        (ws / "core" / "shared" / "system_patches").mkdir(parents=True)
        (ws / "core" / "WORKSPACE.json").write_text(json.dumps({"schema_version": 1, "workspace_id": "test-u-w2"}), encoding="utf-8")
        shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
        shutil.copytree(REPO_ROOT / "presets", ws / "presets")
        novel = "UW2"
        nd = ws / "novels" / novel
        batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", novel, "--source-lang", "zh", "--target-lang", "en", "--w3-lane", "agent_direct"])
        src = nd / "SOURCE" / "ORIGINAL" / "ch1_3.txt"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text(
            "第1章 Start\n青云城外，玄铁重剑。\n"
            "第2章 Next\n玄铁矿脉。\n"
            "第3章 End\n玄铁重剑再现。\n",
            encoding="utf-8",
        )
        _, res_s, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", novel, "--range", "1-3", "--session", "s_main"])
        bid = res_s["batch_id"]
        bd = nd / "batches" / bid
        batch._dispatch(["--workspace", str(ws), "check-source", "--novel", novel, "--batch", bid, "--source", str(src)])
        (bd / "Reader_CURRENT.txt").write_text(
            "Chapter 1 Start\nOutside Azure Cloud City, Black Iron Greatsword.\n"
            "Chapter 2 Next\nBlack Iron ore vein.\n"
            "Chapter 3 End\nBlack Iron Greatsword returns.\n",
            encoding="utf-8",
        )
        (bd / "RAW0.txt").write_text((bd / "Reader_CURRENT.txt").read_text(encoding="utf-8"), encoding="utf-8")
        return ws, novel, bid, bd

    def test_f01_f02_f03_adaptive_qa2_selector_physical_pack_and_negative_space(self):
        with tempfile.TemporaryDirectory() as td:
            ws, novel, bid, bd = self._make_batch_ws(td)

            # Pure M-only 30 items -> bounded sentinel slice (6 items), NOT 30/30!
            m_items = [
                {
                    "finding_id": f"UM_{i:03d}",
                    "chapter_id": (i % 3) + 1,
                    "line": i,
                    "blocking_level": "B",
                    "category": "style",
                    "family_id": f"FAM_{i % 4}",
                    "reader": f"line {i}",
                    "rationale": "MUST_NOT_LEAK",
                }
                for i in range(1, 31)
            ]
            mp = bd / "staging" / "m_only.json"
            mp.write_text(json.dumps(m_items), encoding="utf-8")
            _, res_m, _ = batch._dispatch([
                "--workspace", str(ws), "build-review-pkg",
                "--novel", novel, "--batch", bid,
                "--items", str(mp), "--out-dir", str(bd / "staging" / "pkg_m"),
                "--review-topology", "redteam", "--negative-space-chapters", "1,3",
            ])
            self.assertEqual(res_m["total_items"], 30)
            self.assertEqual(res_m["qa2_total_items"], 6)
            self.assertTrue(res_m["dual_review_scope"]["require_phase2a_independent"])
            self.assertEqual(res_m["dual_review_scope"]["scope_version"], 2)
            self.assertEqual(len(res_m["qa2_waves"]), 1)
            qa2_txt = (bd / "staging" / "pkg_m" / res_m["qa2_waves"][0]["relpath"]).read_text(encoding="utf-8")
            self.assertNotIn("MUST_NOT_LEAK", qa2_txt)
            self.assertEqual(res_m["negative_space_manifest"]["chapters"], [1, 3])

            # Mixed H + risk sentinel + plain M
            mixed = [
                {"finding_id": "UH_1", "chapter_id": 1, "line": 1, "blocking_level": "A", "category": "pronoun", "reader": "a"},
                {"finding_id": "UM_S", "chapter_id": 2, "line": 2, "blocking_level": "B", "risk_flags": ["high_impact_family"], "reader": "b"},
                {"finding_id": "UM_P", "chapter_id": 3, "line": 3, "blocking_level": "B", "reader": "c"},
            ]
            mxp = bd / "staging" / "mx.json"
            mxp.write_text(json.dumps(mixed), encoding="utf-8")
            _, res_mx, _ = batch._dispatch([
                "--workspace", str(ws), "build-review-pkg",
                "--novel", novel, "--batch", bid,
                "--items", str(mxp), "--out-dir", str(bd / "staging" / "pkg_mx"),
                "--review-topology", "redteam",
            ])
            self.assertEqual(res_mx["dual_review_scope"]["finding_ids"], ["UH_1", "UM_S"])

    def test_term_locus_delta_and_lossless_radar_compact_view(self):
        with tempfile.TemporaryDirectory() as td:
            ws, novel, bid, bd = self._make_batch_ws(td)
            _, res_d, _ = batch._dispatch([
                "--workspace", str(ws), "term-locus-delta",
                "--novel", novel, "--batch", bid,
                "--old-pattern", "玄铁重剑",
                "--candidate-pattern", "玄铁",
            ])
            self.assertEqual(res_d["old_total_hits"], 2)
            self.assertEqual(res_d["added_count"], 1)
            self.assertEqual(res_d["added_loci"][0]["chapter_id"], 2)

            recs = [
                {"candidate_id": "R1", "chapter_id": 1, "context_sentences": "Same text", "detail": {"reader_context_sentences": "Same text"}},
                {"candidate_id": "R2", "chapter_id": 2, "context_sentences": "Src", "detail": {"reader_context_sentences": "Dst"}},
            ]
            self.assertEqual(radar.expand_compact_radar_records(radar.compact_radar_records(recs)), recs)

            rad_in = bd / "staging" / "radar_in.jsonl"
            rad_out = bd / "staging" / "radar_compact.jsonl"
            rad_in.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs) + "\n", encoding="utf-8")
            rc_cv, res_cv, _ = radar._dispatch([
                "--workspace", str(ws), "compact-view",
                "--novel", novel, "--batch", bid,
                "--in", str(rad_in), "--out", str(rad_out),
                "--chapters", "1,1",
            ])
            self.assertEqual(rc_cv, 0, res_cv)
            self.assertEqual(res_cv["record_count"], 1)
            written = [json.loads(ln) for ln in rad_out.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(radar.expand_compact_radar_records(written), [recs[0]])

            # F10: compact-view refuses overwriting --in in place
            with self.assertRaises(c.UNTWError):
                radar._dispatch([
                    "--workspace", str(ws), "compact-view",
                    "--novel", novel, "--batch", bid,
                    "--in", str(rad_in), "--out", str(rad_in),
                    "--chapters", "1",
                ])

            # F15: pre-existing _ctx_same: False survives lossless roundtrip
            c_recs = [{"candidate_id": "C1", "context_sentences": "A", "detail": {"reader_context_sentences": "A", "_ctx_same": False}}]
            self.assertEqual(radar.expand_compact_radar_records(radar.compact_radar_records(c_recs)), c_recs)

            # F14: many-to-one overlap is NOT safe_exact_equivalence
            d14 = batch.compute_term_locus_delta("第1章 试\n\n甲乙丙\n", ["甲", "丙"], ["甲乙丙"])
            self.assertFalse(d14["safe_exact_equivalence"])

            # F11 + F18: QA2 wave splitting & negative-space fail-closed on missing chapter
            two_h = [
                {"finding_id": "UH1", "chapter_id": 1, "line": 1, "blocking_level": "A", "category": "accuracy", "reader": "a"},
                {"finding_id": "UH2", "chapter_id": 1, "line": 2, "blocking_level": "A", "category": "accuracy", "reader": "b"},
            ]
            th_p = bd / "staging" / "two_h.json"
            th_p.write_text(json.dumps(two_h), encoding="utf-8")
            _, res_f11, _ = batch._dispatch([
                "--workspace", str(ws), "build-review-pkg",
                "--novel", novel, "--batch", bid,
                "--items", str(th_p), "--out-dir", str(bd / "staging" / "pkg_f11"),
                "--review-topology", "redteam", "--wave-max-items", "1",
            ])
            self.assertEqual(len(res_f11["qa2_waves"]), 2)
            with self.assertRaises(c.UNTWError) as ctx_ns:
                batch._dispatch([
                    "--workspace", str(ws), "build-review-pkg",
                    "--novel", novel, "--batch", bid,
                    "--items", str(th_p), "--out-dir", str(bd / "staging" / "pkg_f18_miss"),
                    "--review-topology", "redteam", "--negative-space-chapters", "99",
                ])
            self.assertEqual(ctx_ns.exception.code, "NEGATIVE_SPACE_CHAPTER_MISSING")

            # F4: --attach-session on pending chunk MUST NOT fall through to claim!
            bs_seed = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs_seed.setdefault("lifecycle_flags", {})["batch_effective"] = True
            bs_seed["delivery_id"] = "d1"
            bs_seed["w3_chunks"] = [
                {
                    "chunk_id": "chunk_001", "chapters": [1], "status": "pending",
                    "attempt_id": 0, "lane_generation": 1,
                    "output_sha256": None, "newterms_sha256": None, "claimed_at": None,
                }
            ]
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs_seed, indent=2), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_att:
                batch._dispatch([
                    "--workspace", str(ws), "w3-next", "--novel", novel, "--batch", bid,
                    "--chunk", "chunk_001", "--attach-session", "--session-ref", "sess_x",
                ])
            self.assertEqual(ctx_att.exception.code, "CHUNK_NOT_CLAIMED")
            bs_chk = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            self.assertEqual(bs_chk["w3_chunks"][0]["status"], "pending")

            # F3: corrupt qa2_waves in v2 manifest fails closed in check-a51
            from core.workflow.helpers import integrity  # noqa: PLC0415
            mf_f11 = bd / "staging" / "pkg_f11" / "review_pkg_manifest.json"
            mdoc = json.loads(mf_f11.read_text(encoding="utf-8"))
            mdoc["qa2_waves"] = [{"review_package_sha256": "bad"}]
            mf_f11.write_text(json.dumps(mdoc), encoding="utf-8")
            bs_chk["source_clean_sha"] = c.sha256_file(bd / "SOURCE_CLEAN.txt")
            bs_chk["raw0_sha"] = c.sha256_file(bd / "RAW0.txt")
            bs_chk["reader_current_sha"] = c.sha256_file(bd / "Reader_CURRENT.txt")
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs_chk, indent=2), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_f3:
                integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", novel, "--batch", bid])
            self.assertEqual(ctx_f3.exception.code, "INVALID_REVIEW_PKG_MANIFEST")


if __name__ == "__main__":
    unittest.main()

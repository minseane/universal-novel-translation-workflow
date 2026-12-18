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
        _, res_s, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", novel, "--range", "1-3"])
        bid = res_s["batch_id"]
        bd = nd / "batches" / bid
        batch._dispatch(["--workspace", str(ws), "check-source", "--build-map", "--novel", novel, "--batch", bid, "--source", str(src)])
        (bd / "Reader_CURRENT.txt").write_text(
            "Chapter 1 Start\nOutside Azure Cloud City, Black Iron Greatsword.\n"
            "Chapter 2 Next\nBlack Iron ore vein.\n"
            "Chapter 3 End\nBlack Iron Greatsword returns.\n",
            encoding="utf-8",
        )
        (bd / "RAW0.txt").write_text((bd / "Reader_CURRENT.txt").read_text(encoding="utf-8"), encoding="utf-8")
        return ws, novel, bid, bd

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

            # F14: many-to-one overlap is NOT safe_exact_equivalence
            d14 = batch.compute_term_locus_delta("第1章 试\n\n甲乙丙\n", ["甲", "丙"], ["甲乙丙"])
            self.assertFalse(d14["safe_exact_equivalence"])


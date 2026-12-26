"""Full E2E Lifecycle, 3-Surface Parity, Clean-Host ADE, Tier-3 Mutable Apply & Leak Tests."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, guarded_patch, integrity, radar
from core.workflow.tests import validate_schemas as vs
from tools import lint_harness, sync_agent_bridges

EXPECTED_OUTPUT_OWNERSHIP = (
    "UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, "
    "or translated outputs solely because they were generated or processed with UNTW. "
    "All rights and obligations in the underlying source works, third-party materials, and any "
    "output containing substantial portions of UNTW program code remain governed by their respective terms."
)


class TestE2ELifecycleAndParity(unittest.TestCase):
    def test_strict_lint_and_five_ade_bridge_sync_pass_under_2s(self) -> None:
        rc, errs, summary = lint_harness.run_lint(REPO_ROOT, strict=True)
        self.assertEqual(rc, 0, f"lint_harness --strict failed: {errs}")
        self.assertLess(summary["elapsed_s"], 2.0)

        b_rc, b_errs = sync_agent_bridges.sync_bridges(REPO_ROOT, apply=False, check_root_bridges=True)
        self.assertEqual(b_rc, 0, f"sync_agent_bridges --check failed: {b_errs}")

    def test_three_surface_output_ownership_hero_svg_and_cli_doc_parity(self) -> None:
        # 1. Exact unified FSF Output Ownership across NOTICE, README.md, START_HERE.md
        for rel in ("NOTICE", "README.md", "START_HERE.md"):
            txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn(EXPECTED_OUTPUT_OWNERSHIP, txt, f"Exact Output Ownership wording missing in {rel}")

        # 2. Pure-XML Light/Dark Hero SVG check (no foreignObject, no external http URLs, exact SPDX)
        svg = (REPO_ROOT / "assets" / "untw-workflow-hero.svg").read_text(encoding="utf-8")
        self.assertIn("prefers-color-scheme: dark", svg)
        self.assertIn("AGPL-3.0-only", svg)
        self.assertNotIn("<foreignObject", svg)
        self.assertNotIn("https://", svg)

        # 3. CLI_INTERFACE.md documents every active v2.1.0 subcommand exposed by helpers + publish + lint & bridges
        cli_doc = (REPO_ROOT / "core" / "workflow" / "helpers" / "CLI_INTERFACE.md").read_text(encoding="utf-8")
        expected_subcmds = [
            "apply-reader", "bulk-replace", "check-source", "clean-source", "term", "relation",
            "convert-source", "core-hydration-zip", "estimate", "glossary-query", "init-novel",
            "intake-raw0", "migrate-novel", "parse-range", "pending-terms", "preset-list",
            "probe-source", "recover", "reduce-staging", "scan", "scan-adoption-inputs", "sha256",
            "slice-window", "split-source", "start", "sweep-family", "term-locus-delta",
            "upgrade-recover", "upgrade-zip", "verify-w2-delivery", "w5-export", "resume", "close",
            "w3-next", "w3-record", "begin-w4", "build-review-pkg", "accept-w4", "merge-w3-direct",
            "validate-w3-chunk", "publish map", "publish push", "publish edit", "publish admin",
            "--strict", "--core-only", "--scan-archive", "--check", "--apply",
            "--delta-from", "--debug-json", "--keep-staging", "--clean-config",
        ]
        for retired in (
            "init-preset-snapshot", "preset-scaffold", "sync-manual-edit", "mark-posted",
            "project-w2-delivery", "switch-w3-lane", "export-bundle", "verify-bundle", "plan-delete", "undo",
        ):
            self.assertNotIn(f"| `{retired}` |", cli_doc)
        for subcmd in expected_subcmds:
            if subcmd.startswith("--"):
                self.assertIn(subcmd, cli_doc, f"Flag {subcmd!r} missing from CLI_INTERFACE.md")
            else:
                self.assertIn(f"`{subcmd}`", cli_doc, f"Subcommand {subcmd!r} missing from CLI_INTERFACE.md")
    def test_blind_qa_invariant_and_security_regressions(self) -> None:
        """Regression proofs covering Blind QA P0/P1/P2 fixes across locks/WAL, Direct/manual, multilang, radar, export, and sensors."""
        py312_errs: list[str] = []
        lint_harness._check_py_ast_311_compat("bad312.py", "type Alias = int\n", py312_errs)
        self.assertTrue(any("S04_PY311_SYNTAX" in e for e in py312_errs))

        # Retired adapter package must not contain live files or symlinks in v2.1
        self.assertFalse(lint_harness.has_live_retired_entries(REPO_ROOT / "core" / "workflow" / "adapters"))

        ok_ko, diag_ko = integrity.verify_target_language_2stage(
            "Chapter 1: Hello\nThis is untranslated English text that should fail Korean target check.",
            source_lang="en",
            target_lang="ko",
            source_markers={"script": "latin", "stopwords": ["the", "is"]},
            target_markers={"script": "hangul", "stopwords": ["은", "는"]},
            master_terms=[],
        )
        self.assertFalse(ok_ko)
        self.assertEqual(diag_ko.get("reason"), "missing_hangul_for_korean_target")

        radar_profile = {
            "source_language": "zh",
            "target_language": "vi",
            "preserve_fullwidth_lenticular_brackets": False,
            "effective_config": {
                "source_density_factor": 0.5,
                "target_density_factor": 1.2,
                "min_ratio_chars": 80,
                "punctuation_policy": {},
                "capitalization_policy": {"enabled": True, "enforce_sentence_start": False, "lowercase_prefix_mid_sentence": True},
            },
        }
        r_findings = radar.scan_chapter_pair(
            chapter_id=1,
            source_text="第1章 测试\n他花了1亿金币买下秘籍。\n另一段提到老友。",
            reader_text="Chương 1: Thử Nghiệm\nanh ấy đã chi 1 billion đồng vàng tại Thành phố Bạch Ngọc.\nĐoạn khác nhắc tới Old Term một cách chủ đích.",
            raw0_text=None,
            profile=radar_profile,
            master_terms=[
                {
                    "canonical_id": "T1", "source": "秘籍", "target": "Bí Kíp", "decision_status": "approved",
                    "deprecated_targets": [{"source_exact": "秘籍", "stale_target": "Old Term", "replacement": "Bí Kíp"}],
                }
            ],
            watchlist=[],
        )
        checks = {f["check"] for f in r_findings}
        self.assertIn("cjk_magnitude_mismatch", checks)  # 1亿 -> 1 billion caught!
        self.assertNotIn("latin_capitalization_check", checks)  # enforce_sentence_start=False honored!
        self.assertIn("mid_sentence_prefix_capitalization", checks)  # lowercase_prefix_mid_sentence=True honored!
        self.assertIn("SOURCE_EXPLICIT_EXCEPTION", checks)  # Paragraph-aligned: para 2 has Old Term without 秘籍!
        self.assertNotIn("deprecated_target_resurfaced", checks)

    def test_prerelease_blind_qa_round2_regressions(self) -> None:
        """Regression proofs for all Round-2 pre-release Blind QA fixes (r2a + r2b + r2c) under Direct/manual v2.1."""
        from core.workflow.helpers.terms import always_inject_cast_gender_block

        # 1. validate_schemas: 400-digit int & trailing newline rejection
        self.assertTrue(vs.is_strict_number(10 ** 400))
        self.assertFalse(vs.validate_identifier("novel_ok\n"))
        self.assertFalse(vs.HEX64_RE.fullmatch("a" * 64 + "\n"))

        # 2. BOM UTF-16LE decode & Supplementary PUA-A detection
        u16_bytes = "Chapter 1: Hello\nBody line.\n".encode("utf-16")
        dec_txt, dec_enc, had_bom = batch._decode_with_fallbacks(u16_bytes, ["utf-8", "cp1252"])
        self.assertTrue(had_bom)
        self.assertEqual(dec_enc, "utf-16")
        self.assertIn("Chapter 1: Hello", dec_txt)
        pua_cnt, _pua_ratio = batch._pua_stats("abc\U000F0001def")
        self.assertEqual(pua_cnt, 1)

        # 3. Radar paragraph-aligned CJK 1亿 detection not hidden by 10亿 in another paragraph
        r_prof = {
            "source_language": "zh",
            "target_language": "en",
            "preserve_fullwidth_lenticular_brackets": False,
            "effective_config": {"source_density_factor": 0.5, "target_density_factor": 1.0, "min_ratio_chars": 80, "punctuation_policy": {}, "capitalization_policy": {"enabled": False}},
        }
        r_f = radar.scan_chapter_pair(
            chapter_id=1,
            source_text="第1章 财\n他花了1亿金币。\n帝国国库有10亿金币。",
            reader_text="Chapter 1: Gold\nHe spent 1 billion gold coins.\nThe empire holds 1 billion gold coins.",
            raw0_text=None,
            profile=r_prof,
            master_terms=[],
            watchlist=[],
        )
        self.assertTrue(any(f["check"] == "cjk_magnitude_mismatch" and f["severity"] == "blocking" for f in r_f))

        # 4. Cast block retains both Branch C and approved speakers
        cast_md = always_inject_cast_gender_block([
            {"canonical_id": "C1", "source": "林", "target": "Lin", "category": "character", "gender": "male", "decision_status": "branch_c_watchlist"},
            {"canonical_id": "C2", "source": "苏晴", "target": "Su Qing", "category": "character", "gender": "female", "decision_status": "approved"},
        ])
        self.assertIn("Lin", cast_md)
        self.assertIn("Su Qing", cast_md)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp).resolve()

            # sync_agent_bridges strict anchored header: user file quoting marker in body is NOT treated as generated
            user_md = troot / "user_agent.md"
            user_md.write_text("# My Custom Agent\nDo not confuse with GENERATED FROM core/workflow/subagents/foo.md\n", encoding="utf-8")
            self.assertFalse(sync_agent_bridges._is_generated_wrapper(user_md))

            # untw.py rejects corrupt core/WORKSPACE.json with exit 2
            bad_ws = troot / "bad_ws"
            (bad_ws / "core").mkdir(parents=True)
            (bad_ws / "core" / "WORKSPACE.json").write_text("{not_json", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "untw.py"), "--version"],
                env={"PATH": "", "UNTW_ROOT": str(bad_ws)},
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
            )
            self.assertEqual(proc.returncode, 2)

            ws = troot / "ws"
            ws.mkdir()
            for rel in ("core", "presets", "tools", "assets", "docs", ".agents", ".claude", ".codex", ".cursor", ".github", ".opencode"):
                if (REPO_ROOT / rel).exists():
                    shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
            (ws / "user_config").mkdir()
            for rf in ("AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "README.md", "START_HERE.md", "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "pyproject.toml", ".gitignore", ".gitattributes"):
                if (REPO_ROOT / rf).exists():
                    shutil.copy2(REPO_ROOT / rf, ws / rf)

            # Corrupt OS-local active_helpers.json fails closed instead of clobbering
            ah = c.get_active_helpers_path(ws)
            ah.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "preset-list"]), c.EXIT_GATE_BLOCKED)
            ah.unlink()

            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "r2_n", "--source-lang", "zh", "--target-lang", "en"]), 0)
            nd = ws / "novels" / "r2_n"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "r2_n", "--range", "1-1"]), 0)
            bd = nd / "batches" / "C1_1"
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src.write_text("第1章 试\n林风走路。\n", encoding="utf-8", newline="\n")
            # convert-source in-place blocked
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(src), "--out", str(src)]), c.EXIT_CONFLICT)
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--build-map", "--novel", "r2_n", "--batch", "C1_1", "--source", str(src)]), 0)
            # Direct verify-w2-delivery + manual intake-raw0 succeed without retired lane/adapter flags
            self.assertEqual(integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", "r2_n", "--batch", "C1_1"]), 0)
            man_raw0 = bd / "staging" / "manual_ch1.txt"
            man_raw0.write_text("Chapter 1: Trial\nLin Feng walked down the quiet street.\n", encoding="utf-8", newline="\n")
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "r2_n", "--batch", "C1_1", "--raw0", str(man_raw0), "--origin", "manual"]),
                0,
            )
            st = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            self.assertEqual(st["raw0_origin"], "manual")
            self.assertNotIn("w3_lane", st)

            # WAL STAGING missing existed_before fails closed (does not delete live file!)
            (nd / "history" / "intent_bad_stage.json").write_text(
                json.dumps({"schema_version": 1, "op_id": "bad_stage", "status": "STAGING", "targets": [{"relpath": "CANON_STYLE.md"}]}),
                encoding="utf-8",
            )
            with self.assertRaises(c.UNTWError) as cm_wal:
                with c.novel_commit_lock(nd, op="test_bad_stage", recover=True, authorize_recovery=lambda *_: True):
                    pass
            self.assertEqual(cm_wal.exception.code, "WAL_CORRUPT_INTENT")
            self.assertTrue((nd / "CANON_STYLE.md").is_file())
            (nd / "history" / "intent_bad_stage.json").unlink()

            # lint_harness catches git-tracked novels/<id> private data leak (S05_PRIVATE_DATA_TRACKED)
            if shutil.which("git"):
                leak_repo = troot / "leak_git"
                leak_repo.mkdir()
                (leak_repo / "novels" / "secret_story").mkdir(parents=True)
                (leak_repo / "novels" / "secret_story" / "ch1.txt").write_text("private\n", encoding="utf-8")
                subprocess.run(["git", "-C", str(leak_repo), "init", "-q"], check=True, stdin=subprocess.DEVNULL)
                subprocess.run(["git", "-C", str(leak_repo), "add", "-f", "novels/secret_story/ch1.txt"], check=True, stdin=subprocess.DEVNULL)
                rc_leak, errs_leak, _sum_leak = lint_harness.run_lint(leak_repo, strict=False)
                self.assertEqual(rc_leak, 1)
                self.assertTrue(any("S05_PRIVATE_DATA_TRACKED" in e for e in errs_leak))

    def test_retired_dirs_only_allow_local_noise(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            retired = ["core/workflow/adapters","core/workflow/subagents/qa",".agents/skills/untw-source"]
            archive = root/"noise.zip"
            with zipfile.ZipFile(archive,"w") as z:
                for rel in retired:
                    folder = root/rel
                    cache = folder/"__pycache__"
                    cache.mkdir(parents=True)
                    (cache/"legacy.pyc").touch()
                    (folder/"desktop.ini").touch()
                    self.assertFalse(lint_harness.has_live_retired_entries(folder))
                    (folder/"SKILL.md").touch()
                    self.assertTrue(lint_harness.has_live_retired_entries(folder))
                    z.writestr("pkg/"+rel+"/desktop.ini",b"")
            issues = lint_harness.scan_archive(archive)
            self.assertEqual(sum("S05_ARCHIVE_RETIRED" in e for e in issues),len(retired),issues)


class TestDecisionContext(unittest.TestCase):
    def test_window_keeps_conditions_and_history(self):
        from core.workflow.helpers import batch
        term = dict(source="星", source_variants=["辰"], target="Tinh", canonical_id="t01",
                    scope="global", remark="Prior edition: Astral. Keep ordinary stars literal.",
                    negative_guards=["not starlight"], target_lock="ceo_lock")
        long = dict(source="星港", target="Cảng Sao", canonical_id="t02")
        item = dict(term_source="星", branch="C", expected_target="Tinh", ordinary_senses_note="a star in the sky")
        self.assertEqual(batch._compact_master_term(term)["remark"], term["remark"])
        rows, hits, checks = batch._window_glossary([term, long], [item, item], "星港看星")
        self.assertEqual((hits, checks), (2, 1))
        self.assertIn("Cảng Sao", rows[0])
        self.assertIn("only in the intended sense", rows[1])
        for value in ["t01", "辰", "a star in the sky", "not starlight", term["remark"]]:
            self.assertIn(value, rows[1])
        self.assertEqual(rows[1].count("→ Tinh"), 1)
        aliases, _, _ = batch._window_glossary([term], [item], "辰")
        self.assertIn("a star in the sky", aliases[0])
        self.assertNotIn("辰 → Tinh", aliases[0])
        item["expected_target"] = "Aster"
        self.assertIn("conflicting targets", batch._window_glossary([term], [item], "星")[0][0])
        self.assertEqual(batch._window_glossary([term], [item], "月")[0], [])

    def test_style_preserves_legacy_and_conditional_scope(self):
        from core.workflow.helpers import batch as style
        text = ("## S01 Voice\n- old scene\n- [status: candidate] speculation\n  hidden continuation\n"
                "- [status: imported] undecided\n- [status: active] [scope: C9] new voice\n  after the reveal")
        actual = "\n".join(style.active_style_lines(text))
        for kept in ("old scene", "C9", "new voice", "after the reveal"):
            self.assertIn(kept, actual)
        for rejected in ("speculation", "hidden continuation", "undecided"):
            self.assertNotIn(rejected, actual)


if __name__ == "__main__":
    unittest.main()

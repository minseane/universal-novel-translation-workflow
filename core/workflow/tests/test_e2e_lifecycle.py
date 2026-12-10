"""Full E2E Lifecycle, 3-Surface Parity, Clean-Host ADE, Tier-3 Mutable Apply & Leak Tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.adapters.agent_direct import AgentDirectAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar
from core.workflow.tests import validate_schemas as vs
from tools import lint_harness, sync_agent_bridges

EXPECTED_OUTPUT_OWNERSHIP = (
    "UNTW claims no copyright or copyleft over user source texts, glossaries, style guides, "
    "or translated outputs solely because they were generated or processed with UNTW. "
    "All rights and obligations in the underlying source works, third-party materials, and any "
    "output containing substantial portions of UNTW program code remain governed by their respective terms."
)


def _deliver_w2_direct(ws: Path, novel: str, batch_id: str, did: str, *, raw0_path: Path | None = None) -> None:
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
    w2d.write_text(json.dumps({"schema_version": 1, "w4_watchlist": [], "canon_style_rules": []}), encoding="utf-8")
    rcp = bd / "deliveries" / f"_rcp_{did}.json"
    rcp.write_text(json.dumps({"delivery_id": did, "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json")}), encoding="utf-8")
    rc = integrity.main(["--workspace", str(ws), "verify-w2-delivery", "--novel", novel, "--batch", batch_id, "--out-dir", str(ddir), "--delivery-receipt", str(rcp), "--w2-decisions", str(w2d)])
    assert rc == 0, f"verify-w2-delivery failed for {novel}/{batch_id}: rc={rc}"
    if raw0_path is not None:
        bs2 = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
        bs2["w3_merged_raw0_sha"] = c.sha256_file(raw0_path)
        c.atomic_write_json(bd / "BATCH_STATE.json", bs2, allowed_root=nd)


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

        # 3. CLI_INTERFACE.md documents every subcommand exposed by all 5 helpers + lint & bridges
        cli_doc = (REPO_ROOT / "core" / "workflow" / "helpers" / "CLI_INTERFACE.md").read_text(encoding="utf-8")
        expected_subcmds = [
            "init-novel", "init-preset-snapshot", "preset-list", "preset-scaffold",
            "scan-adoption-inputs", "prefs-get", "prefs-set", "probe-source", "convert-source",
            "clean-source", "glossary-query", "estimate", "diff-view", "parse-range",
            "start", "switch-w3-lane", "resume", "close",
            "check-source", "pending-terms", "w3-plan", "w3-next", "slice-window", "diff-master",
            "mark-reviewed", "mark-hold", "unhold", "render-gate-report", "mark-posted",
            "sha256", "bridge-guard", "check-egress-consent", "verify-w2-delivery",
            "validate-w3-chunk", "merge-w3-direct", "intake-raw0", "check-a51",
            "system-stage", "system-apply", "system-recover",
            "apply-reader", "sync-manual-edit", "commit-deltas", "rollback", "compact-history",
            "w5-export", "freeze-exports", "glossary-export",
            "scan", "sweep-family",
            "--strict", "--core-only", "--scan-archive", "--check", "--apply",
        ]
        for subcmd in expected_subcmds:
            if subcmd.startswith("--"):
                self.assertIn(subcmd, cli_doc, f"Flag {subcmd!r} missing from CLI_INTERFACE.md")
            else:
                self.assertIn(f"`{subcmd}`", cli_doc, f"Subcommand {subcmd!r} missing from CLI_INTERFACE.md")

    def test_full_e2e_custom_vi_split_export_compact_prune_and_tier3_mutable_doc_apply_recover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            for rel in ("core", "presets", "tools", "assets", "docs", ".agents", ".claude", ".codex", ".cursor", ".github", ".opencode"):
                if (REPO_ROOT / rel).exists():
                    shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
            (ws / "user_config").mkdir()
            for rf in ("AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "README.md", "START_HERE.md", "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "pyproject.toml", ".gitignore", ".gitattributes"):
                if (REPO_ROOT / rf).exists():
                    shutil.copy2(REPO_ROOT / rf, ws / rf)

            # Onboard zh -> vi novel using neutral custom Vietnamese webnovel split template + Lane B
            self.assertEqual(
                batch.main(
                    [
                        "--workspace", str(ws), "init-novel", "--novel", "vi_e2e",
                        "--source-lang", "zh", "--target-lang", "vi",
                        "--w3-lane", "agent_direct", "--publish-format", "custom",
                        "--custom-template-path", "presets/target_languages/vi/webnovel_chapter_split_custom.json",
                    ]
                ),
                0,
            )
            nd = ws / "novels" / "vi_e2e"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "vi_e2e", "--range", "1-1", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_1"
            src = nd / "SOURCE" / "ORIGINAL" / "c1.txt"
            src.write_text("第1章 启程\n林风迈步走出石门，微风拂过长街。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "vi_e2e", "--batch", "C1_1", "--source", str(src), "--build-map"]), 0)
            _deliver_w2_direct(ws, "vi_e2e", "C1_1", "w3d_1")
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-plan", "--novel", "vi_e2e", "--batch", "C1_1", "--chunk-size", "1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "w3-next", "--novel", "vi_e2e", "--batch", "C1_1"]), 0)
            w3_dir = bd / "staging" / "w3_chunks"
            (w3_dir / "chunk_001_1.txt").write_text("Chương 1: Khởi Hành\nLâm Phong bước ra khỏi cổng đá, làn gió nhẹ thổi qua con phố dài.\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "validate-w3-chunk", "--novel", "vi_e2e", "--batch", "C1_1", "--chunk", "chunk_001", "--attempt-id", "1"]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "merge-w3-direct", "--novel", "vi_e2e", "--batch", "C1_1"]), 0)
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "vi_e2e", "--batch", "C1_1", "--raw0", str(bd / "staging" / "W3_DIRECT_MERGED_RAW0.txt"), "--delivery-id", "w3d_1"]),
                0,
            )
            self.assertEqual(radar.main(["--workspace", str(ws), "scan", "--novel", "vi_e2e", "--batch", "C1_1", "--out", str(bd / "staging" / "radar.jsonl")]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "vi_e2e", "--batch", "C1_1"]), 0)
            rdr_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "vi_e2e", "--batch", "C1_1", "--chapters", "1-1", "--input-sha", rdr_sha]), 0)
            ledger_rows = [
                {
                    "operation_id": "op1", "pass_id": "p1", "chapter_id": 1, "state": "radar_done", "input_sha256": rdr_sha,
                    "coord_mode": "nonempty_index", "action": "radar", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                    "review_mode": "RADAR", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                },
                {
                    "operation_id": "op2", "pass_id": "p1", "chapter_id": 1, "state": "semantic_reviewed", "input_sha256": rdr_sha,
                    "coord_mode": "nonempty_index", "action": "review", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                    "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                },
                {
                    "operation_id": "op3", "pass_id": "p1", "chapter_id": None, "state": "summary", "input_sha256": rdr_sha,
                    "coord_mode": "nonempty_index", "action": "summary", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "QA_LEDGER.jsonl", "action_status": "SUMMARY",
                    "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                },
            ]
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in ledger_rows) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "vi_e2e", "--batch", "C1_1"]), 0)

            # Export #1 using neutral VI per-chapter custom template + Level-3 freeze + Export #2
            exp1 = bd / "exports" / "exp_v1"
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "vi_e2e", "--batch", "C1_1", "--publish-range", "1-1", "--out-dir", str(exp1)]), 0)
            self.assertTrue((exp1 / "Chuong_0001.txt").is_file())
            self.assertIn("Chương 1: Khởi Hành", (exp1 / "Chuong_0001.txt").read_text(encoding="utf-8"))

            exp2 = bd / "exports" / "exp_v2"
            self.assertEqual(
                export.main(["--workspace", str(ws), "w5-export", "--novel", "vi_e2e", "--batch", "C1_1", "--publish-range", "1-1", "--out-dir", str(exp2), "--maintenance-tier", "canon_revision"]),
                0,
            )
            # Re-exporting over frozen exp_v1 fails closed (FROZEN_EXPORT_IMMUTABLE exit 5)
            self.assertEqual(
                export.main(["--workspace", str(ws), "w5-export", "--novel", "vi_e2e", "--batch", "C1_1", "--publish-range", "1-1", "--out-dir", str(exp1)]),
                c.EXIT_CONFLICT,
            )

            # Close batch -> test compact-history --prune-closed-staging --prune-old-exports (frozen exp_v1 MUST survive!)
            (bd / "staging" / "ephemeral_scratch.tmp").write_text("temp\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "vi_e2e", "--batch", "C1_1", "--session", "s1"]), 0)
            self.assertEqual(
                guarded_patch.main(["--workspace", str(ws), "compact-history", "--novel", "vi_e2e", "--prune-closed-staging", "--prune-old-exports", "--apply"]),
                0,
            )
            self.assertFalse((bd / "staging" / "ephemeral_scratch.tmp").exists())
            self.assertTrue(exp1.is_dir())  # Frozen Level-3 export preserved!
            self.assertTrue(exp2.is_dir())  # Newest export preserved!

            # Tier-3 MUTABLE .md doc patch succeeds through system-stage -> system-apply when quiescent
            target_rel = "core/workflow/stages/W1_SOURCE.md"
            cand_dir = ws / "core" / "shared" / "system_patches" / "staging"
            cand_dir.mkdir(parents=True, exist_ok=True)
            cand_md = cand_dir / "cand_w1_stage.md"
            cand_md.write_text((ws / target_rel).read_text(encoding="utf-8") + "- Added verified community tip.\n", encoding="utf-8")
            base_s = c.sha256_file(ws / target_rel)
            res_s = c.sha256_file(cand_md)
            bundle_s = integrity._compute_candidate_bundle_sha256(
                [{"target_relpath": target_rel, "op": "replace", "base_sha256": base_s, "result_sha256": res_s}]
            )
            prop = ws / "user_config" / "prop_doc.json"
            prop.write_text(
                json.dumps(
                    {
                        "patch_id": "doc_patch_01",
                        "changes": [
                            {
                                "target_relpath": target_rel,
                                "base_sha256": base_s,
                                "result_sha256": res_s,
                                "candidate_relpath": "core/shared/system_patches/staging/cand_w1_stage.md",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            qa_r = ws / "user_config" / "qa_pass.json"
            qa_r.write_text(
                json.dumps(
                    {
                        "patch_id": "doc_patch_01",
                        "review_mode": "INDEPENDENT",
                        "verdict": "PASS",
                        "candidate_bundle_sha256": bundle_s,
                    }
                ),
                encoding="utf-8",
            )
            pre_apply_target_bytes = (ws / target_rel).read_bytes()
            pre_apply_sv_bytes = (ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json").read_bytes()
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-stage", "--proposal", str(prop)]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-apply", "--patch-id", "doc_patch_01", "--qa-receipt", str(qa_r)]), 0)
            self.assertIn("Added verified community tip.", (ws / target_rel).read_text(encoding="utf-8"))
            post_apply_sv_sha = c.sha256_file(ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json")

            # Verify system-recover cleanly handles a simulated interrupted APPLYING journal & restores exact bytes
            bname = f"{c.sha256_bytes(target_rel.encode('utf-8'))[:16]}__{Path(target_rel).name}.bak"
            jpath = ws / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
            jpath.write_text(
                json.dumps(
                    {
                        "patch_id": "doc_patch_01",
                        "status": "APPLYING",
                        "sv_base_sha256": c.sha256_bytes(pre_apply_sv_bytes),
                        "sv_result_sha256": post_apply_sv_sha,
                        "changes": [
                            {
                                "op": "replace",
                                "target_relpath": target_rel,
                                "base_sha256": base_s,
                                "result_sha256": res_s,
                                "backup_name": bname,
                                "created_new": False,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            # Normal helper fails closed with EXIT_LOCK_BUSY (4) while journal exists
            self.assertEqual(batch.main(["--workspace", str(ws), "prefs-get"]), c.EXIT_LOCK_BUSY)
            # system-recover restores backup + SYSTEM_VERSIONS.json and unblocks normal helpers
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), 0)
            self.assertEqual((ws / target_rel).read_bytes(), pre_apply_target_bytes)
            self.assertEqual((ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json").read_bytes(), pre_apply_sv_bytes)
            self.assertEqual(batch.main(["--workspace", str(ws), "prefs-get"]), 0)

    def test_blind_qa_invariant_and_security_regressions(self) -> None:
        """Regression proofs covering Blind QA P0/P1/P2 fixes across locks/WAL, adapters, multilang, radar, export, and sensors."""
        from core.workflow.adapters.custom import validate_custom_adapter_config
        from core.workflow.adapters.tbl import _validate_single_key_style_yaml

        # 1. Schema & sensor regressions (Slice 4)
        self.assertTrue(
            vs.validate_document(
                "EGRESS_CONSENT",
                {
                    "schema_version": 1,
                    "novel_id": "n1",
                    "approved": True,
                    "service": "nlm",
                    "approved_at": "2026-12-07T00:00:00Z",
                    "purpose": "test",
                    "allowed_files": [{"relpath": r"C:\secret\leak.txt", "sha256": "a" * 64}],
                },
            )
        )
        self.assertTrue(vs.validate_document("MASTER_GLOSSARY", {"schema_version": 1, "terms": None}, apply_defaults=True))
        self.assertTrue(
            vs.validate_document(
                "BATCH_STATE",
                {
                    "schema_version": 1, "novel_id": "n1", "edition_id": "ed1", "batch_id": "C1_1",
                    "reserved_range": {"start": 1, "end": 1}, "stage": "W4", "current_gate": "RAW0_OK",
                    "session_id": "s1", "slot_generation": 1, "w3_lane": "external_adapter", "w3_adapter": "tbl",
                    "qa_mode": "light_mode", "review_scope": "flagged_only", "contamination_flag": "CLEAN",
                    "spot_checked": False, "audited_chapters": [], "w3_chunks": [],
                    "active_chapters": [1], "chapters_hold": [], "releasable_chapters": [1], "chapters_posted": [],
                    "lifecycle_flags": {"file_ready": True, "batch_effective": True, "raw0_ingested": True, "semantic_verified": True, "release_ready": False, "posted": False},
                    "authority_version": 1, "last_diffed_authority_version": 1,
                    "source_clean_sha": None, "master_sha256": None, "batch_glossary_sha": None, "style_projection_sha": None,
                    "lineage_proven": False, "delivery_id": None, "raw0_sha": None, "reader_current_sha": None,
                    "w4_watchlist": [],
                    "chapters": {"1": {"state": "spot_checked", "input_sha256": None, "reviewed_authority_version": 1, "hold_receipt_ref": None}},
                    "created_at": "2026-12-07T00:00:00Z", "updated_at": "2026-12-07T00:00:00Z",
                },
            )
        )
        py312_errs: list[str] = []
        lint_harness._check_py_ast_311_compat("bad312.py", "type Alias = int\n", py312_errs)
        self.assertTrue(any("S04_PY311_SYNTAX" in e for e in py312_errs))

        # 2. Adapter & STYLE.yaml regressions (Slice 2)
        self.assertEqual(_validate_single_key_style_yaml("# Header comment\ntranslation: |-\n  tone: quiet\n  Keep voices distinct.\n"), [])
        self.assertTrue(validate_custom_adapter_config({"format": "csv", "filename": "SOURCE_CLEAN.txt", "columns": [{"header": "s", "field": "source"}]}))
        self.assertTrue(validate_custom_adapter_config({"format": "csv", "filename": "D:escape.csv", "columns": [{"header": "s", "field": "source"}]}))
        self.assertTrue(validate_custom_adapter_config({"format": "csv", "filename": "ok.csv", "delimiter": "::", "columns": [{"header": "s", "field": "source"}]}))
        self.assertTrue(validate_custom_adapter_config({"format": "json_array", "filename": "ok.json", "columns": [{"header": "dup", "field": "source"}, {"header": "dup", "field": "target"}]}))

        # 3. Protected Evaluator .agents/ detection + Multilang EN->KO + Radar 1亿 & paragraph alignment (Slices 1 & 3)
        self.assertTrue(integrity._is_protected_or_code(".agents/rules/untw-safety-invariants.md"))
        self.assertTrue(integrity._is_protected_or_code("./.agents/rules/untw-safety-invariants.md"))
        with self.assertRaises(c.UNTWError):
            integrity._normalize_tier3_relpath("novels/secret/NOVEL_PROFILE.json")
        with self.assertRaises(c.UNTWError):
            integrity._normalize_tier3_relpath(r"C:\example\escape.md")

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

        # 4. End-to-end workspace tests: POSTED chapter isolation, 1-char & delete E_reverts_fix, RETIRE rollback, WAL fail-closed, big5 priority, duplicate-basename egress
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            for rel in ("core", "presets", "tools", "assets", "docs", ".agents", ".claude", ".codex", ".cursor", ".github", ".opencode"):
                if (REPO_ROOT / rel).exists():
                    shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
            (ws / "user_config").mkdir()
            for rf in ("AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "README.md", "START_HERE.md", "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "pyproject.toml", ".gitignore", ".gitattributes"):
                if (REPO_ROOT / rf).exists():
                    shutil.copy2(REPO_ROOT / rf, ws / rf)

            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "reg_n", "--source-lang", "zh", "--target-lang", "en", "--source-encoding", "big5"]), 0)
            nd = ws / "novels" / "reg_n"
            prof = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            self.assertEqual(prof["effective_config"]["encoding_fallbacks"][0], "big5")

            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "reg_n", "--range", "1-2", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_2"
            src = nd / "SOURCE" / "ORIGINAL" / "s.txt"
            src.write_text("第1章 甲\n共享句子。\n\n第2章 乙\n共享句子。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "reg_n", "--batch", "C1_2", "--source", str(src)]), 0)
            rdr_init = "Chapter 1: Alpha\nShared sentence here.\nExtra line to delete.\n\nChapter 2: Beta\nShared sentence here.\n"
            (bd / "RAW0.txt").write_text(rdr_init, encoding="utf-8")
            (bd / "Reader_CURRENT.txt").write_text(rdr_init, encoding="utf-8")
            (bd / "history" / "Reader_LAST_COMMITTED.txt").write_text(rdr_init, encoding="utf-8")
            rsha_reg = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs_reg = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            bs_reg["raw0_sha"] = rsha_reg
            bs_reg["reader_current_sha"] = rsha_reg
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs_reg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "reg_n", "--batch", "C1_2", "--chapters", "1-2", "--input-sha", rsha_reg]), 0)
            (bd / "QA_LEDGER.jsonl").write_text(
                "\n".join(
                    json.dumps(x)
                    for x in [
                        {
                            "operation_id": "op_r1", "pass_id": "p1", "chapter_id": 1, "state": "radar_done", "input_sha256": rsha_reg,
                            "coord_mode": "nonempty_index", "action": "radar", "family_id": None, "finding_id": None, "root_issue_id": None,
                            "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                            "review_mode": "RADAR", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rsha_reg,
                            "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                            "readback_sha": rsha_reg, "session_id": "s1", "timestamp": c.utc_now_iso(),
                        },
                        {
                            "operation_id": "op_r2", "pass_id": "p1", "chapter_id": 2, "state": "radar_done", "input_sha256": rsha_reg,
                            "coord_mode": "nonempty_index", "action": "radar", "family_id": None, "finding_id": None, "root_issue_id": None,
                            "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                            "review_mode": "RADAR", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rsha_reg,
                            "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                            "readback_sha": rsha_reg, "session_id": "s1", "timestamp": c.utc_now_iso(),
                        },
                        {
                            "operation_id": "op_s1", "pass_id": "p1", "chapter_id": 1, "state": "semantic_reviewed", "input_sha256": rsha_reg,
                            "coord_mode": "nonempty_index", "action": "review", "family_id": None, "finding_id": None, "root_issue_id": None,
                            "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                            "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rsha_reg,
                            "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                            "readback_sha": rsha_reg, "session_id": "s1", "timestamp": c.utc_now_iso(),
                        },
                        {
                            "operation_id": "op_s2", "pass_id": "p1", "chapter_id": 2, "state": "semantic_reviewed", "input_sha256": rsha_reg,
                            "coord_mode": "nonempty_index", "action": "review", "family_id": None, "finding_id": None, "root_issue_id": None,
                            "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                            "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rsha_reg,
                            "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                            "readback_sha": rsha_reg, "session_id": "s1", "timestamp": c.utc_now_iso(),
                        },
                        {
                            "operation_id": "op_sum", "pass_id": "p1", "chapter_id": None, "state": "summary", "input_sha256": rsha_reg,
                            "coord_mode": "nonempty_index", "action": "summary", "family_id": None, "finding_id": None, "root_issue_id": None,
                            "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "QA_LEDGER.jsonl", "action_status": "SUMMARY",
                            "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rsha_reg,
                            "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                            "readback_sha": rsha_reg, "session_id": "s1", "timestamp": c.utc_now_iso(),
                        },
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "reg_n", "--batch", "C1_2"]), 0)
            # Mark Ch 1 POSTED (strictly post-A51)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-posted", "--novel", "reg_n", "--batch", "C1_2", "--range", "1-1", "--reader", str(bd / "Reader_CURRENT.txt")]), 0)
            # Patch identical sentence in Ch 2 ONLY -> Ch 1 MUST stay byte-identical!
            pf = bd / "staging" / "p_ch2.json"
            pf.write_text(json.dumps({"actor": "w4_reviewer", "hunks": [{"chapter_id": 2, "expected_before": "Shared sentence here.", "after": "Updated chapter two line."}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "reg_n", "--batch", "C1_2", "--patch-file", str(pf)]), 0)
            spans_after = {s.chapter_num: s.normalized_text for s in c.parse_chapters_from_bytes((bd / "Reader_CURRENT.txt").read_bytes(), c.get_target_heading_regex(prof))}
            self.assertIn("Shared sentence here.", spans_after[1])
            self.assertIn("Updated chapter two line.", spans_after[2])

            # Manual edit: change Ch 2 text & delete a line in Ch 2 -> sync-manual-edit -> 1-char edit AND re-inserting deleted line MUST both fail E_REVERTS_FIX!
            rdr_now = (bd / "Reader_CURRENT.txt").read_text(encoding="utf-8")
            rdr_now = rdr_now.replace("Updated chapter two line.", "Author kept phrasing.\nTemporary line.")
            (bd / "Reader_CURRENT.txt").write_text(rdr_now, encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "sync-manual-edit", "--novel", "reg_n", "--batch", "C1_2"]), 0)
            rdr_del = rdr_now.replace("Author kept phrasing.\nTemporary line.", "Author tuned phrasing.\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr_del, encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "sync-manual-edit", "--novel", "reg_n", "--batch", "C1_2"]), 0)
            p_1ch = bd / "staging" / "p_1ch.json"
            p_1ch.write_text(json.dumps({"actor": "w4_reviewer", "hunks": [{"chapter_id": 2, "expected_before": "tuned", "after": "tunes"}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "reg_n", "--batch", "C1_2", "--patch-file", str(p_1ch)]), c.EXIT_CONFLICT)
            p_reins = bd / "staging" / "p_reins.json"
            p_reins.write_text(json.dumps({"actor": "w4_reviewer", "hunks": [{"chapter_id": 2, "expected_before": "Chapter 2: Beta", "after": "Chapter 2: Beta\nTemporary line."}]}), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "reg_n", "--batch", "C1_2", "--patch-file", str(p_reins)]), c.EXIT_CONFLICT)

            # Duplicate basename egress consent preserves BOTH files!
            (nd / "SOURCE" / "a").mkdir(parents=True)
            (nd / "SOURCE" / "b").mkdir(parents=True)
            fa = nd / "SOURCE" / "a" / "chunk.txt"
            fb = nd / "SOURCE" / "b" / "chunk.txt"
            fa.write_text("ALPHA_CONTENT\n", encoding="utf-8")
            fb.write_text("BETA_CONTENT\n", encoding="utf-8")
            (nd / "staging" / "egress_consent.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1, "novel_id": "reg_n", "approved": True, "service": "nlm",
                        "approved_at": c.utc_now_iso(), "purpose": "dup basename test",
                        "allowed_files": [
                            {"relpath": "SOURCE/a/chunk.txt", "sha256": c.sha256_file(fa)},
                            {"relpath": "SOURCE/b/chunk.txt", "sha256": c.sha256_file(fb)},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cdir = nd / "staging" / "dup_chunks"
            self.assertEqual(
                integrity.main(["--workspace", str(ws), "check-egress-consent", "--novel", "reg_n", "--service", "nlm", "--files", str(fa), str(fb), "--stage-chunks-dir", str(cdir)]),
                0,
            )
            self.assertEqual((cdir / "SOURCE" / "a" / "chunk.txt").read_text(encoding="utf-8"), "ALPHA_CONTENT\n")
            self.assertEqual((cdir / "SOURCE" / "b" / "chunk.txt").read_text(encoding="utf-8"), "BETA_CONTENT\n")

            # Stage-context w1 blocked from mutating CANON_STYLE.md; convert-source & glossary-export blocked from RAW0.txt
            d_bad = bd / "staging" / "d_w1_style.jsonl"
            d_bad.write_text(json.dumps({"target_file": "CANON_STYLE.md", "append_rule": "unauthorized"}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "reg_n", "--deltas", str(d_bad), "--stage-context", "w1"]), c.EXIT_GATE_BLOCKED)
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(src), "--out", str(bd / "RAW0.txt")]), c.EXIT_CONFLICT)
            self.assertEqual(export.main(["--workspace", str(ws), "glossary-export", "--novel", "reg_n", "--out", str(bd / "RAW0.txt")]), c.EXIT_CONFLICT)

            # WAL unknown status fails closed without deleting files; orphan .intent_stage_* cleaned up
            orphan = nd / "history" / ".intent_stage_orphan_precommit"
            orphan.mkdir(parents=True)
            (orphan / "after_0.bin").write_text("junk", encoding="utf-8")
            with c.novel_commit_lock(nd, op="clean_orphan"):
                pass
            self.assertFalse(orphan.exists())
            bad_intent = nd / "history" / "intent_corrupt_x.json"
            bad_intent.write_text(json.dumps({"schema_version": 1, "op_id": "corrupt_x", "status": "BOGUS", "targets": []}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as cm:
                with c.novel_commit_lock(nd, op="expect_fail"):
                    pass
            self.assertEqual(cm.exception.code, "WAL_CORRUPT_INTENT")
            bad_intent.unlink()

    def test_prerelease_blind_qa_round2_regressions(self) -> None:
        """Regression proofs for all Round-2 pre-release Blind QA fixes (r2a + r2b + r2c)."""
        from core.workflow.adapters._base import always_inject_cast_gender_block
        from core.workflow.adapters.custom import CustomDeclarativeAdapter
        from core.workflow.adapters.galtransl import GalTranslAdapter
        from core.workflow.adapters.tbl import TBLAdapter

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

        # 4. Adapters: Branch C excluded from cast block; TBL per-alias ceo_lock; GalTransl exact columns; Custom content parse
        cast_md = always_inject_cast_gender_block([
            {"canonical_id": "C1", "source": "林", "target": "Lin", "category": "character", "gender": "male", "decision_status": "branch_c_watchlist"},
            {"canonical_id": "C2", "source": "苏晴", "target": "Su Qing", "category": "character", "gender": "female", "decision_status": "approved"},
        ])
        self.assertNotIn("Lin", cast_md)
        self.assertIn("Su Qing", cast_md)

        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            # TBL alias B in source missing from delivery -> error!
            tbl_dir = troot / "tbl_alias"
            tbl_dir.mkdir()
            (tbl_dir / "SOURCE_CLEAN.txt").write_text("第1章\n老魔登场。\n", encoding="utf-8")
            (tbl_dir / "STYLE.yaml").write_text("translation: |-\n  Keep crisp.\n", encoding="utf-8")
            (tbl_dir / "BATCH_GLOSSARY.json").write_text(
                json.dumps({"name": "n1_C1_1", "source_lang": "zh", "target_lang": "en", "terms": [{"category": "character", "source": "魔尊", "target": "Demon Lord"}]}),
                encoding="utf-8",
            )
            tbl_errs = TBLAdapter().verify_delivery(
                delivery_dir=tbl_dir,
                master_glossary={"terms": [{"source": "魔尊", "source_variants": ["老魔"], "target": "Demon Lord", "target_lock": "ceo_lock", "decision_status": "approved"}]},
                novel_profile={},
            )
            self.assertTrue(any("老魔" in e for e in tbl_errs))

            # GalTransl 3-column preDict rejected
            gt_dir = troot / "gt"
            gt_dir.mkdir()
            (gt_dir / "SOURCE_CLEAN.txt").write_text("a\n", encoding="utf-8")
            (gt_dir / "TRANSLATOR_BRIEF.md").write_text("brief\n", encoding="utf-8")
            (gt_dir / "GPT字典.txt").write_text("甲\tAlpha\tinfo\n", encoding="utf-8")
            (gt_dir / "preDict.txt").write_text("甲\tAlpha\textra_bad_col\n", encoding="utf-8")
            (gt_dir / "postDict.txt").write_text("", encoding="utf-8")
            gt_errs = GalTranslAdapter().verify_delivery(delivery_dir=gt_dir, master_glossary={"terms": []}, novel_profile={})
            self.assertTrue(any("preDict.txt" in e for e in gt_errs))

            # Custom adapter corrupt JSON glossary rejected
            c_dir = troot / "cust"
            c_src = troot / "src.txt"
            c_src.write_text("第1章\n林风\n", encoding="utf-8")
            CustomDeclarativeAdapter().serialize_delivery(
                out_dir=c_dir,
                source_clean_path=c_src,
                master_glossary={"terms": [{"canonical_id": "T1", "source": "林风", "target": "Lin Feng", "category": "character", "gender": "male", "decision_status": "approved"}]},
                novel_profile={"novel_id": "n1"},
                style_text="Crisp.",
                batch_id="C1_1",
                adapter_config={"format": "json_array", "filename": "terms.json", "columns": [{"header": "s", "field": "source"}, {"header": "t", "field": "target"}]},
            )
            self.assertEqual(CustomDeclarativeAdapter().verify_delivery(delivery_dir=c_dir, master_glossary={"terms": []}, novel_profile={}), [])
            (c_dir / "terms.json").write_text("{corrupt json", encoding="utf-8")
            self.assertTrue(CustomDeclarativeAdapter().verify_delivery(delivery_dir=c_dir, master_glossary={"terms": []}, novel_profile={}))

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

            # Full workspace regressions: helper_lease corrupt fail-closed, WAL STAGING corrupt, Reader duplicate+delete rollback,
            # sync-manual-edit difflib middle-line delete + stale invalidation, Tier-2 rollback superseded guard,
            # multi-MD restore_full -> S0, strict bool "false" receipts, check-source same-SHA NOOP on W4,
            # frozen --out-zip guard, multiline /wiki spoiler strip, case-insensitive .PY Tier-3 guard, system-recover missing .bak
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

            # Corrupt .active_helpers.json fails closed instead of clobbering
            ah = ws / "core" / "shared" / "system_patches" / c.ACTIVE_HELPERS_NAME
            ah.write_text("{corrupt", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "prefs-get"]), c.EXIT_GATE_BLOCKED)
            ah.unlink()

            # Case-insensitive .PY Tier-3 guard
            self.assertTrue(integrity._is_protected_or_code("Tools/Lint_Harness.PY"))

            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "r2_n", "--source-lang", "zh", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            nd = ws / "novels" / "r2_n"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "r2_n", "--range", "1-1", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_1"
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src.write_text("第1章 试\n林风走路。\n", encoding="utf-8")
            # convert-source in-place blocked
            self.assertEqual(batch.main(["--workspace", str(ws), "convert-source", "--input", str(src), "--out", str(src)]), c.EXIT_CONFLICT)
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "r2_n", "--batch", "C1_1", "--source", str(src)]), 0)

            # WAL STAGING missing existed_before fails closed (does not delete live file!)
            (nd / "history" / "intent_bad_stage.json").write_text(
                json.dumps({"schema_version": 1, "op_id": "bad_stage", "status": "STAGING", "targets": [{"relpath": "CANON_STYLE.md"}]}),
                encoding="utf-8",
            )
            with self.assertRaises(c.UNTWError) as cm_wal:
                with c.novel_commit_lock(nd, op="test_bad_stage"):
                    pass
            self.assertEqual(cm_wal.exception.code, "WAL_CORRUPT_INTENT")
            self.assertTrue((nd / "CANON_STYLE.md").is_file())
            (nd / "history" / "intent_bad_stage.json").unlink()

            # Reader duplicate (B ... A -> A ... B) + deletion hunk (after="") exact rollback!
            raw0_txt = "Chapter 1: Test\nB line.\nMiddle line.\nA line.\nDelete me.\n"
            raw0_f = bd / "staging" / "raw0.txt"
            raw0_f.write_text(raw0_txt, encoding="utf-8")
            _deliver_w2_direct(ws, "r2_n", "C1_1", "d1", raw0_path=raw0_f)
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "r2_n", "--batch", "C1_1", "--raw0", str(raw0_f), "--delivery-id", "d1"]), 0)
            # check-source same-SHA re-run on W4 MUST return NOOP and keep stage=='W4'!
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "r2_n", "--batch", "C1_1", "--source", str(src)]), 0)
            self.assertEqual(c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")["stage"], "W4")

            before_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            pf = bd / "staging" / "p_dup.json"
            pf.write_text(
                json.dumps({
                    "actor": "w4_reviewer",
                    "hunks": [
                        {"chapter_id": 1, "expected_before": "B line.", "after": "A line."},
                        {"chapter_id": 1, "expected_before": "Delete me.\n", "after": ""},
                    ],
                }),
                encoding="utf-8",
            )
            rc_ap, res_ap, _ = guarded_patch._dispatch(["--workspace", str(ws), "apply-reader", "--novel", "r2_n", "--batch", "C1_1", "--patch-file", str(pf)])
            self.assertEqual(rc_ap, 0)
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "rollback", "--novel", "r2_n", "--batch", "C1_1", "--delta-id", res_ap["delta_id"]]), 0)
            self.assertEqual(c.sha256_file(bd / "Reader_CURRENT.txt"), before_sha)

            # Verify chapter, then manual middle-line delete -> sync-manual-edit -> exact tombstone & check-a51 fails closed!
            rdr_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "r2_n", "--batch", "C1_1"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "r2_n", "--batch", "C1_1", "--chapters", "1-1", "--input-sha", rdr_sha]), 0)
            (bd / "QA_LEDGER.jsonl").write_text(
                "\n".join(
                    json.dumps({
                        "operation_id": f"op{i}", "pass_id": "p1", "chapter_id": ch, "state": st, "input_sha256": rdr_sha,
                        "coord_mode": "nonempty_index", "action": st, "family_id": None, "finding_id": None, "root_issue_id": None,
                        "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": ast,
                        "review_mode": rm, "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": rdr_sha,
                        "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                        "readback_sha": rdr_sha, "session_id": "s1", "timestamp": c.utc_now_iso(),
                    })
                    for i, (ch, st, ast, rm) in enumerate([(1, "radar_done", "FIX", "RADAR"), (1, "semantic_reviewed", "FIX", "INDEPENDENT"), (None, "summary", "SUMMARY", "INDEPENDENT")], start=1)
                ) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "r2_n", "--batch", "C1_1"]), 0)
            # Freeze export #1 and test --out-zip into frozen bundle rejected!
            exp1 = bd / "exports" / "exp1"
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "r2_n", "--batch", "C1_1", "--publish-range", "1-1", "--out-dir", str(exp1)]), 0)
            self.assertEqual(export.main(["--workspace", str(ws), "freeze-exports", "--novel", "r2_n", "--batch", "C1_1"]), 0)
            exp2 = bd / "exports" / "exp2"
            self.assertEqual(
                export.main(["--workspace", str(ws), "w5-export", "--novel", "r2_n", "--batch", "C1_1", "--publish-range", "1-1", "--out-dir", str(exp2), "--out-zip", str(exp1 / "clobber.zip")]),
                c.EXIT_CONFLICT,
            )

            # Now delete middle line manually -> sync-manual-edit -> check-a51 MUST block & tombstone must record "Middle line."!
            (bd / "Reader_CURRENT.txt").write_text("Chapter 1: Test\nB line.\nA line.\nDelete me.\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "sync-manual-edit", "--novel", "r2_n", "--batch", "C1_1"]), 0)
            prov_txt = (bd / "history" / "provenance.jsonl").read_text(encoding="utf-8")
            self.assertIn('"before": "Middle line."', prov_txt)
            self.assertNotIn('"before": "Delete me."', prov_txt)
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "r2_n", "--batch", "C1_1"]), c.EXIT_GATE_BLOCKED)

            # Strict boolean receipt ("approved": "false" MUST fail!)
            bad_hold = bd / "staging" / "bad_hold.json"
            bad_hold.write_text(json.dumps({"approved": "false", "batch_id": "C1_1"}), encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-hold", "--novel", "r2_n", "--batch", "C1_1", "--chapters", "1-1", "--ceo-hold-receipt", str(bad_hold)]), c.EXIT_GATE_BLOCKED)

            # Tier-2 rollback superseded guard + multi-MD restore_full -> S0 + multiline /wiki spoiler strip
            def _mk_term(cid: str, src_s: str, dst_s: str, meaning: str) -> dict:
                return {
                    "canonical_id": cid, "source": src_s, "source_variants": [], "target": dst_s,
                    "senses": [{"sense_id": "s1", "meaning": meaning, "usage_type": "proper_noun"}],
                    "category": "item.artifact", "subcategory": "", "gender": "unknown", "scope": "global",
                    "authority_tier": "approved", "target_lock": "open", "decision_status": "approved",
                    "owner": "JOB2_TERMINOLOGY", "first_use": 1, "occurrences_by_batch": {},
                    "witness": "", "source_context_short": "", "negative_guards": [], "deprecated_targets": [],
                    "source_version": "v1", "provenance": "test", "version": 1, "change_history": [], "remark": "",
                }

            s0_style = (nd / "CANON_STYLE.md").read_text(encoding="utf-8")
            d1 = bd / "staging" / "d1.jsonl"
            d1.write_text(
                json.dumps({"target_file": "CANON_STYLE.md", "append_rule": "- Rule 1"}) + "\n"
                + json.dumps({"target_file": "CANON_STYLE.md", "append_rule": "- Rule 2"}) + "\n"
                + json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _mk_term("T1", "秘", "Secret", "Safe desc [spoiler] Hidden line 1\nHidden line 2")}) + "\n",
                encoding="utf-8",
            )
            rc1, r1, _ = guarded_patch._dispatch(["--workspace", str(ws), "commit-deltas", "--novel", "r2_n", "--deltas", str(d1), "--stage-context", "w4", "--gate1-approved"])
            self.assertEqual(rc1, 0)
            # Multiline spoiler stripped from /wiki
            wiki_f = nd / "staging" / "wiki_sp.md"
            self.assertEqual(export.main(["--workspace", str(ws), "glossary-export", "--novel", "r2_n", "--up-to-chapter", "1", "--out", str(wiki_f)]), 0)
            wtxt = wiki_f.read_text(encoding="utf-8")
            self.assertIn("Safe desc", wtxt)
            self.assertNotIn("Hidden line 1", wtxt)
            self.assertNotIn("Hidden line 2", wtxt)

            # Commit D2 modifying MASTER_GLOSSARY -> rolling back D1 MUST fail closed (ROLLBACK_SUPERSEDED_BY_NEWER_DELTA)!
            d2 = bd / "staging" / "d2.jsonl"
            d2.write_text(
                json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _mk_term("T2", "剑", "Sword", "A blade")}) + "\n",
                encoding="utf-8",
            )
            rc2, r2, _ = guarded_patch._dispatch(["--workspace", str(ws), "commit-deltas", "--novel", "r2_n", "--deltas", str(d2), "--stage-context", "w4", "--gate1-approved"])
            self.assertEqual(rc2, 0)
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "rollback", "--novel", "r2_n", "--delta-id", r1["delta_id"]]), c.EXIT_CONFLICT)
            # Rollback D2 first, then D1 -> CANON_STYLE.md cleanly restored all the way back to S0!
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "rollback", "--novel", "r2_n", "--delta-id", r2["delta_id"]]), 0)
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "rollback", "--novel", "r2_n", "--delta-id", r1["delta_id"]]), 0)
            self.assertEqual((nd / "CANON_STYLE.md").read_text(encoding="utf-8"), s0_style)
            # diff-master succeeds across rollback deltas (contiguous delta chain!)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "r2_n", "--batch", "C1_1"]), 0)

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

            # system-recover fails closed when .bak is missing and live file != base_sha256!
            gp_rel = "presets/genres/generic_prose.md"
            sv_live_sha = c.sha256_file(ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json")
            jpath = ws / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
            jpath.parent.mkdir(parents=True, exist_ok=True)
            jpath.write_text(
                json.dumps(
                    {
                        "patch_id": "missing_bak_01",
                        "status": "APPLYING",
                        "sv_base_sha256": sv_live_sha,
                        "sv_result_sha256": sv_live_sha,
                        "changes": [
                            {
                                "op": "replace",
                                "target_relpath": gp_rel,
                                "base_sha256": "0" * 64,
                                "result_sha256": c.sha256_file(ws / gp_rel),
                                "created_new": False,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-recover"]), c.EXIT_IO)
            self.assertTrue(jpath.is_file())
            jpath.unlink()


if __name__ == "__main__":
    unittest.main()

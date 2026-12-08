"""Core Helper, Cross-OS Lock, WAL Crash Recovery, P0-1/P0-2/P0-3 & Vertical Slice E2E Tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.adapters.tbl import TBLAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import _os_lock
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar
from core.workflow.tests import validate_schemas as vs


def _make_isolated_workspace(tmp_root: Path) -> Path:
    ws = tmp_root / "ws"
    ws.mkdir()
    shutil.copytree(REPO_ROOT / "core", ws / "core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(REPO_ROOT / "presets", ws / "presets")
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir()
    (ws / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    (ws / "tools").mkdir()
    shutil.copy2(REPO_ROOT / "tools" / "lint_harness.py", ws / "tools" / "lint_harness.py")
    shutil.copy2(REPO_ROOT / "tools" / "sync_agent_bridges.py", ws / "tools" / "sync_agent_bridges.py")
    shutil.copy2(REPO_ROOT / "harness_surfaces.json", ws / "harness_surfaces.json")
    (ws / ".agents" / "rules").mkdir(parents=True)
    (ws / ".agents" / "rules" / "untw-safety-invariants.md").write_text("# Rules\n", encoding="utf-8")
    return ws


def _sample_term(cid: str, src: str, dst: str, *, first_use: int | None = 1, lock: str = "open") -> dict:
    return {
        "canonical_id": cid,
        "source": src,
        "source_variants": [],
        "target": dst,
        "senses": [{"sense_id": "s1", "meaning": "hero name", "usage_type": "proper_noun"}],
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
        "witness": "",
        "source_context_short": "",
        "negative_guards": [],
        "deprecated_targets": [],
        "source_version": "v1",
        "provenance": "test",
        "version": 1,
        "change_history": [],
        "remark": "INTERNAL_SECRET_NOTE",
    }


def _ledger_entry(
    ch: int | None,
    state: str,
    input_sha: str | None,
    *,
    action: str = "check",
    action_status: str = "FIX",
    review_mode: str = "RADAR",
    verdict: str = "PASS",
    blocking_level: str = "NONE",
    finding_id: str | None = None,
    reader_sha: str | None = None,
) -> dict:
    return {
        "operation_id": f"op_{state}_{ch}",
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
        "fix_loop_count": 0,
        "scope_expansion_reason": None,
        "evidence_ref": None,
        "readback_sha": reader_sha,
        "session_id": "s1",
        "timestamp": c.utc_now_iso(),
    }


class TestHelpersAndLocks(unittest.TestCase):
    def test_p0_1_data_egress_gate_offline_stub(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_workspace(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "egress_demo"]), 0)
            nd = ws / "novels" / "egress_demo"
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src.write_text("Chapter 1\nSecret draft text.\n", encoding="utf-8")

            # (a) Missing consent -> exit 3
            rc = integrity.main(["--workspace", str(ws), "check-egress-consent", "--novel", "egress_demo", "--service", "nlm", "--files", str(src)])
            self.assertEqual(rc, c.EXIT_GATE_BLOCKED)

            # (b) Wrong SHA -> exit 3
            consent = nd / "staging" / "egress_consent.json"
            consent.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "novel_id": "egress_demo",
                        "approved": True,
                        "service": "nlm",
                        "approved_at": c.utc_now_iso(),
                        "purpose": "lore check",
                        "allowed_files": [{"relpath": "SOURCE/ORIGINAL/ch1.txt", "sha256": "0" * 64}],
                    }
                ),
                encoding="utf-8",
            )
            rc_bad = integrity.main(["--workspace", str(ws), "check-egress-consent", "--novel", "egress_demo", "--service", "nlm", "--files", str(src)])
            self.assertEqual(rc_bad, c.EXIT_GATE_BLOCKED)

            # (c) Exact SHA + clean-host (no .agents/rules/) -> PASS & stages chunk offline
            shutil.rmtree(ws / ".agents")
            consent.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "novel_id": "egress_demo",
                        "approved": True,
                        "service": "nlm",
                        "approved_at": c.utc_now_iso(),
                        "purpose": "lore check",
                        "allowed_files": [{"relpath": "SOURCE/ORIGINAL/ch1.txt", "sha256": c.sha256_file(src)}],
                    }
                ),
                encoding="utf-8",
            )
            chunks_dir = nd / "staging" / "nlm_chunks"
            binding_f = nd / "staging" / "nlm_binding.json"
            rc_ok = integrity.main(
                [
                    "--workspace",
                    str(ws),
                    "check-egress-consent",
                    "--novel",
                    "egress_demo",
                    "--service",
                    "nlm",
                    "--files",
                    str(src),
                    "--stage-chunks-dir",
                    str(chunks_dir),
                    "--write-binding",
                    str(binding_f),
                    "--notebook-id",
                    "nb_stub_001",
                ]
            )
            self.assertEqual(rc_ok, 0)
            self.assertTrue((chunks_dir / "ch1.txt").is_file())
            self.assertTrue(binding_f.is_file())
            self.assertEqual(vs.strict_json_loads(binding_f.read_text(encoding="utf-8"))["notebook_id"], "nb_stub_001")

    def test_p0_2_two_process_lock_contention_and_mid_wal_crash_double_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_workspace(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "lock_demo"]), 0)
            nd = ws / "novels" / "lock_demo"
            lock_path = nd / ".novel.lock"

            # 1. Real 2-subprocess lock contention
            holder_code = "\n".join(
                [
                    "import sys, time",
                    "from pathlib import Path",
                    f"sys.path.insert(0, {str(REPO_ROOT)!r})",
                    "from core.workflow.helpers._os_lock import acquire_stable_lock",
                    f"lp = Path({str(lock_path)!r})",
                    "with acquire_stable_lock(lp, op='holder'):",
                    "    print('LOCKED', flush=True)",
                    "    time.sleep(1.2)",
                ]
            )
            proc = subprocess.Popen(
                [sys.executable, "-B", "-c", holder_code],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                stdin=subprocess.DEVNULL,
            )
            try:
                line = proc.stdout.readline().strip() if proc.stdout else ""
                self.assertEqual(line, "LOCKED")
                with self.assertRaises(_os_lock.LockBusyError):
                    with _os_lock.acquire_stable_lock(lock_path, op="contender", retries=2, delay_s=0.02):
                        pass
            finally:
                proc.wait(timeout=5)
                if proc.stdout:
                    proc.stdout.close()
                if proc.stderr:
                    proc.stderr.close()

            # After holder exits, lock is immediately acquirable (no leaked lock)
            with _os_lock.acquire_stable_lock(lock_path, op="after_holder", retries=2, delay_s=0.02):
                pass

            # 2. Mid-WAL crash simulation (UNTW_TEST_CRASH_AFTER_TARGET_INDEX=0) + double idempotent recovery
            crash_code = "\n".join(
                [
                    "import sys",
                    "from pathlib import Path",
                    f"sys.path.insert(0, {str(REPO_ROOT)!r})",
                    "from core.workflow.helpers import _common as c",
                    f"nd = Path({str(nd)!r})",
                    "with c.novel_commit_lock(nd, op='crash_test', recover=False):",
                    "    c.run_wal_transaction(nd, nd / 'history', [",
                    "        (nd / 'CANON_STYLE.md', b'UPDATED_STYLE_1\\n'),",
                    "        (nd / 'DOMAIN_ERRORS_AND_LORE.md', b'UPDATED_DOMAIN_2\\n'),",
                    "    ], op_name='wal_crash')",
                ]
            )
            env = dict(os.environ)
            env["UNTW_TEST_CRASH_AFTER_TARGET_INDEX"] = "0"
            cproc = subprocess.run([sys.executable, "-B", "-c", crash_code], env=env, stdin=subprocess.DEVNULL, capture_output=True)
            self.assertEqual(cproc.returncode, 99)
            # First target replaced, second NOT yet replaced, intent remains pending
            self.assertEqual((nd / "CANON_STYLE.md").read_bytes(), b"UPDATED_STYLE_1\n")
            self.assertNotEqual((nd / "DOMAIN_ERRORS_AND_LORE.md").read_bytes(), b"UPDATED_DOMAIN_2\n")
            self.assertEqual(len(list((nd / "history").glob("intent_*.json"))), 1)

            # Recovery pass 1 finishes WAL atomically; Recovery pass 2 is idempotent no-op
            with c.novel_commit_lock(nd, op="recover1") as rec1:
                self.assertEqual(len(rec1), 1)
            self.assertEqual((nd / "DOMAIN_ERRORS_AND_LORE.md").read_bytes(), b"UPDATED_DOMAIN_2\n")
            self.assertEqual(len(list((nd / "history").glob("intent_*.json"))), 0)
            with c.novel_commit_lock(nd, op="recover2") as rec2:
                self.assertEqual(rec2, [])
            self.assertEqual((nd / "DOMAIN_ERRORS_AND_LORE.md").read_bytes(), b"UPDATED_DOMAIN_2\n")

            # 3. Pre-commit STAGING incomplete intent rollback cleans up created_dirs cleanly
            aborted_dir = nd / "batches" / "C99_99"
            aborted_dir.mkdir(parents=True, exist_ok=True)
            stage_d = nd / "history" / ".intent_stage_aborted_op"
            stage_d.mkdir(parents=True, exist_ok=True)
            (nd / "history" / "intent_aborted_op.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "op_id": "aborted_op",
                        "op_name": "batch_start",
                        "status": "STAGING",
                        "created_dirs": ["batches/C99_99"],
                        "targets": [],
                    }
                ),
                encoding="utf-8",
            )
            with c.novel_commit_lock(nd, op="recover_aborted") as rec3:
                self.assertEqual(rec3, ["aborted_op"])
            self.assertFalse(aborted_dir.exists())

            # 4. PID + start-time liveness check on current PID (alive) and bogus dead PID (dead)
            ident = _os_lock.get_current_process_identity()
            self.assertTrue(_os_lock.is_process_alive_matching(int(ident["pid"]), str(ident["start_time_token"])))
            self.assertFalse(_os_lock.is_process_alive_matching(99999999, "win:0"))

    def test_p0_3_w4_w6_boundary_no_promotion_and_tier3_quiescence_protected_evaluators(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_workspace(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "p03_demo", "--post-w4-mode", "fast_publish_after_w4"]), 0)
            nd = ws / "novels" / "p03_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "p03_demo", "--range", "1-1", "--session", "s1"]), 0)

            # NO_PROMOTION mutates 0 bytes of Tier-2
            before_mg_sha = c.sha256_file(nd / "MASTER_GLOSSARY.json")
            delta_f = nd / "staging" / "d.jsonl"
            delta_f.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _sample_term("T1", "林风", "Lin Feng")}) + "\n", encoding="utf-8")
            self.assertEqual(
                guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "p03_demo", "--deltas", str(delta_f), "--stage-context", "w6", "--no-promotion"]),
                0,
            )
            self.assertEqual(c.sha256_file(nd / "MASTER_GLOSSARY.json"), before_mg_sha)

            # W6 commit blocked while batch is open
            rc_w6 = guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "p03_demo", "--deltas", str(delta_f), "--stage-context", "w6"])
            self.assertEqual(rc_w6, c.EXIT_GATE_BLOCKED)

            # W4 commit requires --gate1-approved
            rc_w4_no = guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "p03_demo", "--deltas", str(delta_f), "--stage-context", "w4"])
            self.assertEqual(rc_w4_no, c.EXIT_GATE_BLOCKED)
            rc_w4_ok = guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "p03_demo", "--deltas", str(delta_f), "--stage-context", "w4", "--gate1-approved"])
            self.assertEqual(rc_w4_ok, 0)

            # Tier-3 system-stage blocked while batch is active
            cand_dir = ws / "core" / "shared" / "system_patches" / "staging"
            cand_dir.mkdir(parents=True, exist_ok=True)
            cand_locked = cand_dir / "cand_lint.py"
            cand_locked.write_text("# modified\n", encoding="utf-8")
            prop_locked = ws / "user_config" / "prop_locked.json"
            prop_locked.write_text(
                json.dumps(
                    {
                        "patch_id": "patch_locked_01",
                        "changes": [
                            {
                                "target_relpath": "tools/lint_harness.py",
                                "base_sha256": c.sha256_file(ws / "tools" / "lint_harness.py"),
                                "result_sha256": c.sha256_file(cand_locked),
                                "candidate_relpath": "core/shared/system_patches/staging/cand_lint.py",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cand_py = cand_dir / "cand_bridges.py"
            cand_py.write_text((ws / "tools" / "sync_agent_bridges.py").read_text(encoding="utf-8") + "\n# modified\n", encoding="utf-8")
            res_s = c.sha256_file(cand_py)
            base_s = c.sha256_file(ws / "tools" / "sync_agent_bridges.py")
            bundle_s = integrity._compute_candidate_bundle_sha256(
                [{"target_relpath": "tools/sync_agent_bridges.py", "op": "replace", "base_sha256": base_s, "result_sha256": res_s}]
            )
            prop = ws / "user_config" / "prop.json"
            prop.write_text(
                json.dumps(
                    {
                        "patch_id": "patch_eval_01",
                        "changes": [
                            {
                                "target_relpath": "tools/sync_agent_bridges.py",
                                "base_sha256": base_s,
                                "result_sha256": res_s,
                                "candidate_relpath": "core/shared/system_patches/staging/cand_bridges.py",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-stage", "--proposal", str(prop)]), c.EXIT_GATE_BLOCKED)

            # Close batch (abandoned) -> now quiescent; LOCKED surface still hard-blocked, GOVERNANCE .py MUST stop at QUEUED_FOR_HUMAN_REVIEW!
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "p03_demo", "--batch", "C1_1", "--session", "s1", "--force-abandon"]), 0)
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-stage", "--proposal", str(prop_locked)]), c.EXIT_GATE_BLOCKED)
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-stage", "--proposal", str(prop)]), 0)
            staged = vs.strict_json_loads((ws / "core" / "shared" / "system_patches" / "pending" / "patch_eval_01.json").read_text(encoding="utf-8"))
            self.assertEqual(staged["status"], "QUEUED_FOR_HUMAN_REVIEW")
            qa_r = ws / "user_config" / "qa.json"
            qa_r.write_text(json.dumps({"patch_id": "patch_eval_01", "review_mode": "INDEPENDENT", "verdict": "PASS", "candidate_bundle_sha256": bundle_s}), encoding="utf-8")
            # Applying without --human-review-receipt MUST fail closed!
            self.assertEqual(integrity.main(["--workspace", str(ws), "system-apply", "--patch-id", "patch_eval_01", "--qa-receipt", str(qa_r)]), c.EXIT_GATE_BLOCKED)

    def test_vertical_slice_e2e_compare_save_edits_wiki_spot_checked_contaminated_and_rollover(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_workspace(Path(tmp))
            self.assertEqual(
                batch.main(
                    [
                        "--workspace", str(ws), "init-novel", "--novel", "slice_demo",
                        "--source-lang", "zh", "--target-lang", "en",
                        "--publish-format", "epub", "--qa-mode", "light_mode", "--review-scope", "flagged_only",
                    ]
                ),
                0,
            )
            nd = ws / "novels" / "slice_demo"
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "slice_demo", "--range", "1-2", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_2"

            # W1 check-source
            src_f = nd / "SOURCE" / "ORIGINAL" / "ch1_2.txt"
            src_f.write_text("第1章 开端\n林风走进夜雨中的古城，握紧长剑。\n\n第2章 试炼\n城墙上的灯火在风中摇曳，林风抬头望向天际。\n", encoding="utf-8")
            self.assertEqual(batch.main(["--workspace", str(ws), "check-source", "--novel", "slice_demo", "--batch", "C1_2", "--source", str(src_f), "--build-map"]), 0)

            # Commit glossary term with first_use=1 and another spoiler term first_use=5
            d_mg = bd / "staging" / "mg_deltas.jsonl"
            d_mg.write_text(
                json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _sample_term("T1", "林风", "Lin Feng", first_use=1, lock="ceo_lock")}) + "\n"
                + json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _sample_term("T2", "古剑", "Ancient Blade", first_use=5)}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "slice_demo", "--deltas", str(d_mg), "--stage-context", "w4", "--gate1-approved"]), 0)

            # /wiki anti-spoiler filter (up_to_chapter=2 excludes first_use=5 and strips INTERNAL_SECRET_NOTE)
            wiki_out = nd / "staging" / "wiki.md"
            self.assertEqual(export.main(["--workspace", str(ws), "glossary-export", "--novel", "slice_demo", "--up-to-chapter", "2", "--out", str(wiki_out)]), 0)
            wiki_txt = wiki_out.read_text(encoding="utf-8")
            self.assertIn("Lin Feng", wiki_txt)
            self.assertNotIn("Ancient Blade", wiki_txt)
            self.assertNotIn("INTERNAL_SECRET_NOTE", wiki_txt)

            # /wiki fail-closed on null first_use
            d_null = bd / "staging" / "mg_null.jsonl"
            d_null.write_text(json.dumps({"target_file": "MASTER_GLOSSARY.json", "op": "upsert", "term": _sample_term("T3", "迷雾", "Mist", first_use=None)}) + "\n", encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "commit-deltas", "--novel", "slice_demo", "--deltas", str(d_null), "--stage-context", "w4", "--gate1-approved"]), 0)
            self.assertEqual(export.main(["--workspace", str(ws), "glossary-export", "--novel", "slice_demo", "--up-to-chapter", "2"]), c.EXIT_GATE_BLOCKED)

            # W2 TBL delivery + verify-w2-delivery
            deliv_dir = bd / "deliveries" / "d01"
            mg = c.load_json_validated(nd / "MASTER_GLOSSARY.json", "MASTER_GLOSSARY")
            prof = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            TBLAdapter().serialize_delivery(
                out_dir=deliv_dir,
                source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=mg,
                novel_profile=prof,
                style_text="Keep sentences vivid and crisp.",
                batch_id="C1_2",
            )
            rcpt_f = bd / "deliveries" / "d01_receipt.json"
            rcpt_f.write_text(json.dumps({"delivery_id": "d01", "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json")}), encoding="utf-8")
            dec_f = bd / "deliveries" / "d01_decisions.json"
            dec_f.write_text(json.dumps({"w4_watchlist": []}), encoding="utf-8")
            self.assertEqual(
                integrity.main(
                    [
                        "--workspace", str(ws), "verify-w2-delivery", "--novel", "slice_demo", "--batch", "C1_2",
                        "--out-dir", str(deliv_dir), "--delivery-receipt", str(rcpt_f), "--w2-decisions", str(dec_f),
                    ]
                ),
                0,
            )

            # W4 intake-raw0
            raw0_in = bd / "staging" / "raw0_in.txt"
            raw0_in.write_text(
                "Chapter 1: Beginning\nLin Feng walked into the ancient city under night rain, gripping <script>alert(1)</script> his long sword.\n\n"
                "Chapter 2: Trial\nThe lanterns upon the ramparts flickered in the wind as Lin Feng gazed toward the horizon.\n",
                encoding="utf-8",
            )
            self.assertEqual(integrity.main(["--workspace", str(ws), "intake-raw0", "--novel", "slice_demo", "--batch", "C1_2", "--raw0", str(raw0_in), "--delivery-id", "d01"]), 0)

            # /compare HTML XSS escape
            cmp_html = bd / "staging" / "compare.html"
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-view", "--novel", "slice_demo", "--batch", "C1_2", "--chapters", "1-1", "--layout", "html", "--out", str(cmp_html)]), 0)
            html_out = cmp_html.read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_out)
            self.assertNotIn("<script>alert(1)</script>", html_out)

            # /save-edits manual edit -> E_reverts_fix protection!
            rdr_p = bd / "Reader_CURRENT.txt"
            rdr_p.write_text(rdr_p.read_text(encoding="utf-8").replace("gripping <script>alert(1)</script> his long sword", "gripping his forged steel sword"), encoding="utf-8")
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "sync-manual-edit", "--novel", "slice_demo", "--batch", "C1_2"]), 0)
            # Automated reviewer trying to revert user_manual_edit is blocked by E_REVERTS_FIX (exit 5)!
            bad_patch = bd / "staging" / "revert.json"
            bad_patch.write_text(
                json.dumps(
                    {
                        "expected_before_sha": c.sha256_file(rdr_p),
                        "actor": "w4_reviewer",
                        "hunks": [{"chapter_id": 1, "expected_before": "forged steel sword", "after": "plain iron sword", "reason": "style"}],
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "apply-reader", "--novel", "slice_demo", "--batch", "C1_2", "--patch-file", str(bad_patch)]), c.EXIT_CONFLICT)

            # Radar scan + SPOT_CHECKED mixed-batch A51 + EPUB 3 export receipt honesty
            self.assertEqual(radar.main(["--workspace", str(ws), "scan", "--novel", "slice_demo", "--batch", "C1_2", "--out", str(bd / "staging" / "radar.jsonl")]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "diff-master", "--novel", "slice_demo", "--batch", "C1_2"]), 0)
            in_sha = c.sha256_file(rdr_p)
            # Mark Ch 1 verified (audited), Ch 2 spot_checked -> mixed batch!
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "slice_demo", "--batch", "C1_2", "--chapters", "1-1", "--input-sha", in_sha]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "mark-reviewed", "--novel", "slice_demo", "--batch", "C1_2", "--chapters", "2-2", "--input-sha", in_sha, "--spot-checked"]), 0)
            ledger = [
                _ledger_entry(1, "radar_done", in_sha),
                _ledger_entry(2, "radar_done", in_sha),
                _ledger_entry(1, "semantic_reviewed", in_sha, review_mode="INDEPENDENT"),
                _ledger_entry(None, "summary", in_sha, action_status="SUMMARY"),
            ]
            (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in ledger) + "\n", encoding="utf-8")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "slice_demo", "--batch", "C1_2"]), 0)

            exp_dir = bd / "exports" / "exp01"
            self.assertEqual(export.main(["--workspace", str(ws), "w5-export", "--novel", "slice_demo", "--batch", "C1_2", "--publish-range", "1-2", "--out-dir", str(exp_dir)]), 0)
            exp_rcpt = vs.strict_json_loads((exp_dir / "export_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(exp_rcpt["verification_level"], "SPOT_CHECKED")
            self.assertFalse(exp_rcpt["semantic_verified"])
            self.assertTrue((exp_dir / "PUBLISH.epub").is_file())

            # Sticky CONTAMINATED survives batch resume!
            with (bd / "QA_LEDGER.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(_ledger_entry(1, "verified", in_sha, review_mode="BLIND_CONTEXT_CONTAMINATED", verdict="FAIL")) + "\n")
            self.assertEqual(integrity.main(["--workspace", str(ws), "check-a51", "--novel", "slice_demo", "--batch", "C1_2"]), c.EXIT_GATE_BLOCKED)
            self.assertEqual(batch.main(["--workspace", str(ws), "resume", "--novel", "slice_demo", "--batch", "C1_2", "--session", "s2", "--from-session", "s1"]), 0)
            bs_after = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertEqual(bs_after["contamination_flag"], "CONTAMINATED")

            # Close batch & test >100 ISSUES + Union-Find FEEDBACK QUEUE rollover!
            self.assertEqual(batch.main(["--workspace", str(ws), "close", "--novel", "slice_demo", "--batch", "C1_2", "--session", "s2", "--force-abandon"]), 0)
            iss_rows = [
                {
                    "issue_id": f"ISS-{i:03d}",
                    "entry_type": "DEFECT",
                    "stage": "W4",
                    "root_cause_type": "punct",
                    "owner_job": "JOB3_REVIEW_ONLY",
                    "consumer": "CANON_STYLE",
                    "status": "OPEN" if i == 1 else "CLOSED",
                    "rule_or_guard_ref": "S03",
                    "summary": f"Issue {i}",
                    "created_at": f"2026-12-01T00:{i // 60:02d}:{i % 60:02d}Z",
                    "updated_at": "2026-12-07T00:00:00Z",
                }
                for i in range(1, 106)
            ]
            (nd / "ISSUES_AND_LESSONS.csv").write_bytes(c.format_csv_bytes(vs.ISSUES_CSV_HEADER, iss_rows))

            # Build 104 feedback items: item_1 + item_2 linked via ack_of where item_2 is PENDING (whole chain pinned!)
            fq_lines = [
                json.dumps({"item_id": "fb_001", "target_stage": "W4", "status": "DONE"}),
                json.dumps({"item_id": "fb_002", "target_stage": "W6", "status": "PENDING", "ack_of": "fb_001"}),
            ]
            for i in range(3, 105):
                fq_lines.append(json.dumps({"item_id": f"fb_{i:03d}", "target_stage": "W4", "status": "DONE"}))
            (nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl").write_text("\n".join(fq_lines) + "\n", encoding="utf-8")

            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "compact-history", "--novel", "slice_demo", "--apply"]), 0)
            kept_iss = c.load_issues_csv(nd)
            self.assertEqual(len(kept_iss), 100)
            self.assertTrue(any(r["issue_id"] == "ISS-001" for r in kept_iss))  # OPEN row pinned!
            self.assertTrue((nd / "history" / "ISSUES_AND_LESSONS_ARCHIVE.csv").is_file())

            # Union-Find pinned fb_001 AND fb_002 together because fb_002 is PENDING!
            kept_fq_text = (nd / "staging" / "WORKFLOW_FEEDBACK_QUEUE.jsonl").read_text(encoding="utf-8")
            self.assertIn('"fb_001"', kept_fq_text)
            self.assertIn('"fb_002"', kept_fq_text)
            self.assertTrue((nd / "history" / "WORKFLOW_FEEDBACK_QUEUE_ARCHIVE.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()

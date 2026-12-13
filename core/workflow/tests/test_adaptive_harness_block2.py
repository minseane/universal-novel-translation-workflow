"""Block 2 Adaptive Harness tests for UNTW: OS locks, P0 CAS/NOOP, bulk-replace, POSTED/ADOPTED sync, scoped publish, upgrade-zip crash recovery, bounded errors & aliases."""

from __future__ import annotations

import hashlib
import json
import os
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
from core.workflow.helpers import batch, export, guarded_patch, integrity, tool_obligations
from core.workflow.tests import validate_schemas as vs


def _copy_ws(tmp: Path) -> Path:
    ws = tmp / "untw_ws"
    ws.mkdir(parents=True, exist_ok=True)
    for rel in ("core", "presets", "tools", "assets", "docs", ".agents", ".claude", ".codex", ".cursor", ".github", ".opencode"):
        if (REPO_ROOT / rel).exists():
            shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".tmp.*"))
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir(exist_ok=True)
    if (REPO_ROOT / "user_config" / ".gitkeep").is_file():
        shutil.copy2(REPO_ROOT / "user_config" / ".gitkeep", ws / "user_config" / ".gitkeep")
    for rf in (
        "AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json", "LICENSE", "NOTICE",
        "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "README.md", "START_HERE.md",
        "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "pyproject.toml", ".gitignore", ".gitattributes",
    ):
        if (REPO_ROOT / rf).exists():
            shutil.copy2(REPO_ROOT / rf, ws / rf)
    return ws


class TestAdaptiveHarnessBlock2UNTW(unittest.TestCase):
    def test_os_local_locks_cas_noop_pin_primary_and_bulk_replace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            raw_src = Path(tmp) / "src_book.txt"
            raw_src.write_text("Chapter 1: Dawn\nHero Lin walked.\n\nChapter 2: Dusk\nHero Lin rested.\n", encoding="utf-8")

            # 1. init-novel with --pin-primary-source
            rc, init_r, _ = batch._dispatch([
                "--workspace", str(ws), "init-novel", "--novel", "b2_demo",
                "--source-lang", "en", "--target-lang", "en", "--w3-lane", "agent_direct",
                "--pin-primary-source", "--primary-source-file", str(raw_src),
            ])
            self.assertEqual(rc, 0)
            nd = ws / "novels" / "b2_demo"
            prof = c.load_json_validated(nd / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
            self.assertEqual(prof["source_authority_state"], "PINNED_PRIMARY")
            self.assertEqual(prof["editions"][0]["source_sha256"], c.sha256_file(raw_src))
            self.assertFalse((nd / ".novel.lock").exists())

            # 2. P0 commit-deltas CAS & idempotent replay NOOP
            d_file = nd / "staging" / "d1.jsonl"
            d_file.parent.mkdir(parents=True, exist_ok=True)
            d_file.write_text(
                json.dumps({"target_file": "CANON_STYLE.md", "append_rule": "- Rule CAS test"}) + "\n",
                encoding="utf-8",
            )
            # Wrong CAS fails
            with self.assertRaises(c.UNTWError) as ctx_cas:
                guarded_patch._dispatch([
                    "--workspace", str(ws), "commit-deltas", "--novel", "b2_demo",
                    "--stage-context", "maintenance", "--deltas", str(d_file),
                    "--expected-authority-version", "99", "--delta-id", "d_cas_1",
                ])
            self.assertEqual(ctx_cas.exception.code, "AUTHORITY_VERSION_CONFLICT")
            # Correct CAS commits
            rc1, r1, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "commit-deltas", "--novel", "b2_demo",
                "--stage-context", "maintenance", "--deltas", str(d_file),
                "--expected-authority-version", "1", "--delta-id", "d_cas_1",
            ])
            self.assertEqual(rc1, 0)
            self.assertEqual(r1["authority_version"], 2)
            # Replay same delta_id + payload -> NOOP!
            rc2, r2, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "commit-deltas", "--novel", "b2_demo",
                "--stage-context", "maintenance", "--deltas", str(d_file),
                "--expected-authority-version", "1", "--delta-id", "d_cas_1",
            ])
            self.assertEqual(rc2, 0)
            self.assertEqual(r2["status"], "NOOP")
            self.assertTrue(r2["already_committed"])

            # 3. Start batch, set up Reader_CURRENT + bulk-replace + rollback + ADOPTED_EXTERNAL_POSTED override
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "b2_demo", "--range", "1-2", "--session", "s1"]), 0)
            bd = nd / "batches" / "C1_2"
            rdr_txt = "Chapter 1: Dawn\nOldName walked across the bridge.\n\nChapter 2: Dusk\nOldName rested quietly.\n"
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "history" / "Reader_LAST_COMMITTED.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            bs = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs["reader_current_sha"] = rsha
            bs["raw0_sha"] = rsha
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs, indent=2) + "\n", encoding="utf-8")

            # bulk-replace dry-run then apply then rollback
            rc_dr, r_dr, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "bulk-replace", "--novel", "b2_demo", "--batch", "C1_2",
                "--find", "OldName", "--replace", "NewName", "--check-only",
            ])
            self.assertEqual(rc_dr, 0)
            self.assertEqual(r_dr["total_replacements"], 2)
            rc_br, r_br, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "bulk-replace", "--novel", "b2_demo", "--batch", "C1_2",
                "--find", "OldName", "--replace", "NewName", "--reason", "rename hero",
            ])
            self.assertEqual(rc_br, 0)
            self.assertIn("NewName walked", (bd / "Reader_CURRENT.txt").read_text(encoding="utf-8"))
            self.assertEqual(guarded_patch.main(["--workspace", str(ws), "rollback", "--novel", "b2_demo", "--batch", "C1_2", "--delta-id", r_br["delta_id"]]), 0)
            self.assertEqual(c.sha256_file(bd / "Reader_CURRENT.txt"), rsha)

            # sync-manual-edit on ADOPTED_EXTERNAL_POSTED -> transitions to NORMAL preserving adopted_external:
            cmap = c.load_chapter_map(nd)
            cmap.append({
                "canonical_chapter": "1", "physical_index": "1", "logical_index": "1", "publish_index": "1",
                "edition_id": "main", "title": "Chapter 1: Dawn", "status": "ADOPTED_EXTERNAL_POSTED",
                "notes": "adopted_external: legacy ch1", "posted": "true", "posted_reader_relpath": "", "chapter_byte_sha256": "",
            })
            (nd / "CHAPTER_MAP.csv").write_bytes(c.format_csv_bytes(vs.CHAPTER_MAP_HEADER, cmap))
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt.replace("OldName walked", "Hero walked"), encoding="utf-8", newline="\n")
            with self.assertRaises(c.UNTWError):
                guarded_patch._dispatch(["--workspace", str(ws), "sync-manual-edit", "--novel", "b2_demo", "--batch", "C1_2"])
            rc_sm, r_sm, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "sync-manual-edit", "--novel", "b2_demo", "--batch", "C1_2",
                "--ceo-override", "--reason", "owner edit adopted ch1",
            ])
            self.assertEqual(rc_sm, 0)
            self.assertEqual(r_sm["overridden_posted_chapters"], [1])
            cmap_after = c.load_chapter_map(nd)
            row1 = next(r for r in cmap_after if r["canonical_chapter"] == "1")
            self.assertEqual(row1["status"], "NORMAL")
            self.assertTrue(row1["notes"].startswith("adopted_external:"))
            self.assertTrue(vs.HEX64_RE.fullmatch(row1["chapter_byte_sha256"]))

    def test_scoped_publish_only_when_other_chapter_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "sc_demo", "--source-lang", "en", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "sc_demo", "--range", "1-2", "--session", "s1"]), 0)
            nd = ws / "novels" / "sc_demo"
            bd = nd / "batches" / "C1_2"
            rdr_txt = "Chapter 1: One\nClean text chapter one.\n\nChapter 2: Two\nDraft text chapter two.\n"
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            bs["reader_current_sha"] = rsha
            bs["raw0_sha"] = rsha
            bs["chapters"]["1"]["state"] = "verified"
            bs["chapters"]["1"]["input_sha256"] = rsha
            bs["chapters"]["1"]["reviewed_authority_version"] = 1
            bs["chapters"]["2"]["state"] = "stale"
            bs["lifecycle_flags"]["release_ready"] = False
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs, indent=2) + "\n", encoding="utf-8")

            out_dir = bd / "exports" / "scoped_ch1"
            rc, res, _ = export._dispatch([
                "--workspace", str(ws), "w5-export", "--novel", "sc_demo", "--batch", "C1_2",
                "--chapters", "1", "--publish-only", "--out-dir", str(out_dir),
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(res["export_scope"], "SCOPED_PUBLISH_ONLY")
            self.assertTrue(res["unrelated_batch_warnings"])
            # Batch-wide release_ready MUST stay False!
            bs_after = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            self.assertFalse(bs_after["lifecycle_flags"]["release_ready"])

    def test_upgrade_zip_crash_rollback_and_finalize_untw(self) -> None:
        for stage, expected_status in (("after_added", "RECOVERED_ROLLED_BACK"), ("before_journal_unlink", "RECOVERED_FINALIZED")):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as tmp:
                ws = _copy_ws(Path(tmp))
                # Seed private novel & user_config
                nd = ws / "novels" / "PRIVATE_STORY"
                nd.mkdir(parents=True, exist_ok=True)
                (nd / "ACTIVE_BATCHES.json").write_text(json.dumps({"schema_version": 1, "novel_id": "PRIVATE_STORY", "updated_at": "2026-12-12T00:00:00Z", "active_batches": []}), encoding="utf-8")
                (nd / "STORY.txt").write_text("do not touch\n", encoding="utf-8")
                (ws / "user_config" / "USER_PREFERENCES.json").write_text('{"schema_version":1,"session_habit":"1w_1session"}\n', encoding="utf-8")

                sv_p = ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json"
                sv = json.loads(sv_p.read_text(encoding="utf-8"))
                obs_rel = "presets/genres/_obsolete_test.md"
                (ws / obs_rel).write_text("# Obsolete\n", encoding="utf-8")
                sv["tracked_files"][obs_rel] = {"sha256": c.sha256_file(ws / obs_rel), "bytes": (ws / obs_rel).stat().st_size}
                sv_p.write_text(json.dumps(sv, indent=2) + "\n", encoding="utf-8")
                pre_sv = sv_p.read_bytes()
                pre_doc = (ws / "docs" / "GEMINI_TASK_USER_SKILL.md").read_bytes()

                inc_sv = json.loads(pre_sv.decode("utf-8"))
                inc_sv["tracked_files"].pop(obs_rel)
                upd_rel = "CLAUDE.md"
                upd_bytes = b"# CLAUDE upgraded\n"
                inc_sv["tracked_files"][upd_rel] = {"sha256": hashlib.sha256(upd_bytes).hexdigest(), "bytes": len(upd_bytes)}
                add_rel = "presets/genres/_added_test.md"
                add_bytes = b"# Added preset\n"
                inc_sv["tracked_files"][add_rel] = {"sha256": hashlib.sha256(add_bytes).hexdigest(), "bytes": len(add_bytes)}
                inc_sv["rules_version"] = int(inc_sv["rules_version"]) + 1
                sv_new_bytes = (json.dumps(inc_sv, indent=2) + "\n").encode("utf-8")

                zip_p = Path(tmp) / "untw_release.zip"
                with zipfile.ZipFile(zip_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for rel in sorted(inc_sv["tracked_files"]):
                        if rel == upd_rel:
                            zf.writestr(f"UNTW-1.5.1/{rel}", upd_bytes)
                        elif rel == add_rel:
                            zf.writestr(f"UNTW-1.5.1/{rel}", add_bytes)
                        else:
                            zf.writestr(f"UNTW-1.5.1/{rel}", (ws / rel).read_bytes())
                    zf.writestr("UNTW-1.5.1/docs/GEMINI_TASK_USER_SKILL.md", b"# Upgraded skill\n")
                    zf.writestr("UNTW-1.5.1/core/shared/system_patches/SYSTEM_VERSIONS.json", sv_new_bytes)

                env = os.environ.copy()
                env["UNTW_TEST_MODE"] = "1"
                env["UNTW_TEST_UPGRADE_CRASH_STAGE"] = stage
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run(
                    [sys.executable, "-B", str(ws / "untw.py"), "upgrade", "--workspace", str(ws), "--zip", str(zip_p), "--json"],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(proc.returncode, 99, proc.stderr)
                jpath = ws / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
                self.assertTrue(jpath.is_file())
                pid = json.loads(jpath.read_text(encoding="utf-8"))["patch_id"]

                # diagnose detects TIER3_SWAP_JOURNAL_PENDING
                diag = subprocess.run([sys.executable, "-B", str(ws / "untw.py"), "diagnose", "--workspace", str(ws), "--json"], capture_output=True, text=True)
                self.assertIn("TIER3_SWAP_JOURNAL_PENDING", diag.stdout)

                rc_rec, rec, _ = integrity._dispatch(["--workspace", str(ws), "system-recover", "--patch-id", pid])
                self.assertEqual(rc_rec, 0)
                self.assertEqual(rec["status"], expected_status)
                self.assertFalse(jpath.exists())
                self.assertEqual((nd / "STORY.txt").read_text(encoding="utf-8"), "do not touch\n")
                if expected_status == "RECOVERED_ROLLED_BACK":
                    self.assertTrue((ws / obs_rel).is_file())
                    self.assertFalse((ws / add_rel).exists())
                    self.assertEqual(sv_p.read_bytes(), pre_sv)
                    self.assertEqual((ws / "docs" / "GEMINI_TASK_USER_SKILL.md").read_bytes(), pre_doc)
                else:
                    self.assertFalse((ws / obs_rel).exists())
                    self.assertTrue((ws / add_rel).is_file())
                    self.assertEqual(sv_p.read_bytes(), sv_new_bytes)

    def test_bounded_validation_errors_and_aliases_and_docs(self) -> None:
        huge_val = "X" * 500_000
        errs = vs.validate_against_schema(huge_val, {"type": "string", "enum": ["ok", "valid"]})
        self.assertEqual(len(errs), 1)
        self.assertLess(len(errs[0]), 500)
        self.assertEqual(tool_obligations.normalize_tool_id("gemini-tasks"), "gemini-tasks")
        self.assertEqual(tool_obligations.normalize_tool_id("remote-control"), "antigravity-remote-control")
        skill = (REPO_ROOT / "docs" / "GEMINI_TASK_USER_SKILL.md").read_text(encoding="utf-8")
        for tok in ("Variant A", "Variant B", "application/octet-stream", "_drive_superseded/", "NEVER trust `readOnly`"):
            self.assertIn(tok, skill)

    def test_r10_code_fixes_c04_c05_and_u04_refine_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "r10_u", "--source-lang", "en", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "r10_u", "--range", "1-2", "--session", "s1"]), 0)
            nd = ws / "novels" / "r10_u"
            bd = nd / "batches" / "C1_2"
            stg = bd / "staging"
            stg.mkdir(parents=True, exist_ok=True)

            # C-05: check-source fails closed on extra chapters outside declared range
            sc_path = bd / "SOURCE_CLEAN.txt"
            sc_path.write_text(
                "Chapter 1: One\nLine one.\n\nChapter 2: Two\nLine two.\n\nChapter 3: Extra\nLine three.\n",
                encoding="utf-8",
            )
            with self.assertRaises(c.UNTWError) as e_cs:
                batch._dispatch(["--workspace", str(ws), "check-source", "--novel", "r10_u", "--batch", "C1_2", "--source", str(sc_path)])
            self.assertEqual(e_cs.exception.code, "EXTRA_CHAPTERS_OUTSIDE_RANGE")

            # Clean 2-chapter source passes check-source
            sc_path.write_text(
                "Chapter 1: One\nLine one.\n\nChapter 2: Two\nLine two.\n",
                encoding="utf-8",
            )
            rc_cs2, _, _ = batch._dispatch(["--workspace", str(ws), "check-source", "--novel", "r10_u", "--batch", "C1_2", "--source", str(sc_path)])
            self.assertEqual(rc_cs2, 0)

            # C-04: reduce-staging fail-closed on semantic_reviewed, conflicting type/record_type, bad task_result, and line_anchor < 1
            for fname, payload, exp_code in (
                ("bad_sem.jsonl", {"record_type": "semantic_reviewed", "chapter": 1, "status": "PASS"}, "INVALID_RECORD_TYPE"),
                ("bad_conf.jsonl", {"record_type": "finding", "type": "task_result", "chapter": 1}, "INVALID_RECORD_TYPE"),
                ("bad_tr.jsonl", {"record_type": "TASK_RESULT", "task_id": "t1"}, "INVALID_TASK_RESULT"),
                ("bad_anc.jsonl", {"record_type": "finding", "session_id": "s1", "finding_id": "F1", "chapter": 1, "line_anchor": 0, "severity": "P1", "category": "meaning", "message": "bad"}, "ANCHOR"),
            ):
                p = stg / fname
                p.write_text(json.dumps(payload) + "\n", encoding="utf-8")
                with self.assertRaises(c.UNTWError) as e_r:
                    batch._dispatch([
                        "--workspace", str(ws), "reduce-staging",
                        "--novel", "r10_u", "--batch", "C1_2",
                        "--stage", "w4-qa", "--inputs", str(p), "--out", str(stg / f"out_{fname}.json"),
                    ])
                self.assertIn(exp_code, e_r.exception.code)

            # U-04: check-a51 -> refine -> check-a51 -> resume -> export -> close
            rdr = "Chapter 1: One\nClean text one.\n\nChapter 2: Two\nClean text two.\n"
            (bd / "RAW0.txt").write_text(rdr, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr, encoding="utf-8", newline="\n")
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            bs["stage"] = "W4"
            bs["raw0_sha"] = rsha
            bs["reader_current_sha"] = rsha
            for ch in ("1", "2"):
                bs["chapters"][ch]["state"] = "verified"
                bs["chapters"][ch]["input_sha256"] = rsha
                bs["chapters"][ch]["reviewed_authority_version"] = 1
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs, indent=2) + "\n", encoding="utf-8")
            def _seed_qa_ledger(sha_val: str) -> None:
                rows = []
                for ch_i in (1, 2):
                    rows.append({
                        "operation_id": f"op_rad_{ch_i}_{sha_val[:6]}", "pass_id": "p1", "chapter_id": ch_i, "state": "radar_done", "input_sha256": sha_val,
                        "coord_mode": "nonempty_index", "action": "radar", "family_id": None, "finding_id": None, "root_issue_id": None,
                        "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                        "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": sha_val,
                        "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                        "readback_sha": sha_val, "session_id": "s1", "timestamp": c.utc_now_iso(),
                    })
                    rows.append({
                        "operation_id": f"op_sem_{ch_i}_{sha_val[:6]}", "pass_id": "p1", "chapter_id": ch_i, "state": "semantic_reviewed", "input_sha256": sha_val,
                        "coord_mode": "nonempty_index", "action": "review", "family_id": None, "finding_id": None, "root_issue_id": None,
                        "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "Reader_CURRENT.txt", "action_status": "FIX",
                        "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": sha_val,
                        "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                        "readback_sha": sha_val, "session_id": "s1", "timestamp": c.utc_now_iso(),
                    })
                rows.append({
                    "operation_id": f"op_sum_{sha_val[:6]}", "pass_id": "p1", "chapter_id": None, "state": "summary", "input_sha256": sha_val,
                    "coord_mode": "nonempty_index", "action": "summary", "family_id": None, "finding_id": None, "root_issue_id": None,
                    "candidate_key": None, "owner_job": "JOB3_REVIEW_ONLY", "consumer": "QA_LEDGER.jsonl", "action_status": "SUMMARY",
                    "review_mode": "INDEPENDENT", "verdict": "PASS", "review_package_sha256": None, "reader_readback_sha": sha_val,
                    "blocking_level": "NONE", "fix_loop_count": 0, "scope_expansion_reason": None, "evidence_ref": None,
                    "readback_sha": sha_val, "session_id": "s1", "timestamp": c.utc_now_iso(),
                })
                (bd / "QA_LEDGER.jsonl").write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")

            _seed_qa_ledger(rsha)
            rc_a51, _, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "r10_u", "--batch", "C1_2"])
            self.assertEqual(rc_a51, 0)
            # Refine chapter 1 via apply-reader
            patch_p = stg / "u04_patch.json"
            patch_p.write_text(json.dumps({
                "schema_version": 1,
                "reason": "Refine wording",
                "hunks": [{"chapter_id": 1, "expected_before": "Clean text one.", "after": "Refined text one."}],
            }), encoding="utf-8")
            rc_ap, _, _ = guarded_patch._dispatch(["--workspace", str(ws), "apply-reader", "--novel", "r10_u", "--batch", "C1_2", "--patch", str(patch_p)])
            self.assertEqual(rc_ap, 0)
            # Re-verify chapter 1 & run check-a51 -> resume -> export -> close
            rsha2 = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs2 = c.load_json_validated(bd / "BATCH_STATE.json", "BATCH_STATE")
            for ch in ("1", "2"):
                bs2["chapters"][ch]["state"] = "verified"
                bs2["chapters"][ch]["input_sha256"] = rsha2
                bs2["chapters"][ch]["reviewed_authority_version"] = 1
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs2, indent=2) + "\n", encoding="utf-8")
            _seed_qa_ledger(rsha2)
            rc_a51_2, _, _ = integrity._dispatch(["--workspace", str(ws), "check-a51", "--novel", "r10_u", "--batch", "C1_2"])
            self.assertEqual(rc_a51_2, 0)
            rc_res, _, _ = batch._dispatch(["--workspace", str(ws), "resume", "--novel", "r10_u", "--batch", "C1_2", "--session", "s2", "--from-session", "s1"])
            self.assertEqual(rc_res, 0)
            out_dir = bd / "exports" / "u04_exp"
            rc_exp, _, _ = export._dispatch(["--workspace", str(ws), "w5-export", "--novel", "r10_u", "--batch", "C1_2", "--publish-range", "1-2", "--out-dir", str(out_dir)])
            self.assertEqual(rc_exp, 0)
            rc_cl, _, _ = batch._dispatch(["--workspace", str(ws), "close", "--novel", "r10_u", "--batch", "C1_2", "--session", "s2"])
            self.assertEqual(rc_cl, 0)

    def test_r10_split_source_wp_d(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "split_u", "--source-lang", "zh", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            nd = ws / "novels" / "split_u"
            corr_dir = nd / "SOURCE" / "CORRECTED"
            corr_dir.mkdir(parents=True, exist_ok=True)
            ch_blocks = [f"第{i}章 标题{i}\n" + ("测试正文内容。" * 40) + "\n" for i in range(1, 7)]
            raw_text = "\n".join(ch_blocks)

            for enc_name, enc_py in (("utf-8-sig", "utf-8-sig"), ("gb18030", "gb18030"), ("utf-16-bom", "utf-16")):
                src_p = corr_dir / f"src_{enc_name}.txt"
                src_p.write_bytes(raw_text.encode(enc_py))
                out_dir = corr_dir / f"parts_{enc_name}"
                rc, res, err = batch._dispatch([
                    "--workspace", str(ws), "split-source",
                    "--source", str(src_p),
                    "--out-dir", str(out_dir),
                    "--chapters-per-part", "2",
                    "--max-part-mb", "8.0",
                ])
                self.assertEqual(rc, 0, err)
                self.assertEqual(res["status"], "OK")
                self.assertEqual(len(res["parts"]), 3)
                rc_chk, chk, _ = batch._dispatch([
                    "--workspace", str(ws), "split-source",
                    "--source", str(src_p),
                    "--out-dir", str(out_dir),
                    "--chapters-per-part", "2",
                    "--check-only",
                ])
                self.assertEqual(rc_chk, 0)
                self.assertEqual(chk["status"], "FRESH")
                rng_out = corr_dir / f"range_{enc_name}.txt"
                rc_rng, rng_res, _ = batch._dispatch([
                    "--workspace", str(ws), "split-source",
                    "--source", str(src_p),
                    "--range", "3-4",
                    "--out", str(rng_out),
                ])
                self.assertEqual(rc_rng, 0)
                self.assertEqual(rng_res["chapter_count"], 2)
                dec = rng_out.read_bytes().decode(enc_py)
                self.assertIn("第3章", dec)
                self.assertIn("第4章", dec)
                self.assertNotIn("第2章", dec)
                # Mutate source -> STALE
                src_p.write_bytes((raw_text + "\n第7章 新章\n新增。\n").encode(enc_py))
                rc_st, chk_st, _ = batch._dispatch([
                    "--workspace", str(ws), "split-source",
                    "--source", str(src_p),
                    "--out-dir", str(out_dir),
                    "--chapters-per-part", "2",
                    "--check-only",
                ])
                self.assertEqual(rc_st, 0)
                self.assertEqual(chk_st["status"], "STALE")

            # Protected-path guard
            orig = nd / "SOURCE" / "ORIGINAL" / "orig.txt"
            orig.parent.mkdir(parents=True, exist_ok=True)
            orig.write_text(raw_text, encoding="utf-8")
            with self.assertRaises(c.UNTWError) as e_p:
                batch._dispatch([
                    "--workspace", str(ws), "split-source",
                    "--source", str(orig),
                    "--range", "1-2",
                    "--out", str(nd / "SOURCE" / "ORIGINAL" / "overwrite.txt"),
                ])
            self.assertEqual(e_p.exception.code, "FORBIDDEN_OUTPUT_PATH")

    def test_r10_core_hydration_zip_wp_e(self) -> None:
        # In normal repo runs, verify exact live operational count 224 (208 tracked + 16 non-manifest);
        # inside system-apply staging dry-run (_IN_STAGING_UNITTEST_EVAL=True), a pending patch intentionally
        # mutates a tracked file before SYSTEM_VERSIONS.json is resealed, so test against a freshly sealed copy.
        if not getattr(integrity, "_IN_STAGING_UNITTEST_EVAL", False):
            _sv, _sv_sha, live_entries, tr_cnt, extra_cnt = integrity.collect_core_hydration_files(REPO_ROOT)
            self.assertEqual((len(live_entries), tr_cnt, extra_cnt), (224, 208, 16))
            expected_count = 224
        else:
            expected_count = None

        with tempfile.TemporaryDirectory() as tmp:
            ws_src = _copy_ws(Path(tmp))
            # Seal ws_src SYSTEM_VERSIONS.json to match ws_src disk state cleanly
            sv_p = ws_src / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json"
            sv_doc = json.loads(sv_p.read_text(encoding="utf-8"))
            for rel in list(sv_doc["tracked_files"].keys()):
                fp = ws_src / rel
                if fp.is_file():
                    sv_doc["tracked_files"][rel] = {"sha256": c.sha256_file(fp), "bytes": fp.stat().st_size}
            sv_p.write_text(json.dumps(sv_doc, indent=2) + "\n", encoding="utf-8")
            _sv2, _sv_sha2, ws_entries, _, _ = integrity.collect_core_hydration_files(ws_src)
            target_count = expected_count if expected_count is not None else len(ws_entries)
            (ws_src / "_drive_superseded").mkdir(parents=True, exist_ok=True)
            (ws_src / "_drive_superseded" / "old.txt").write_text("old", encoding="utf-8")
            (ws_src / "user_config").mkdir(parents=True, exist_ok=True)
            (ws_src / "user_config" / "USER_PREFERENCES.json").write_text('{"schema_version":1}\n', encoding="utf-8")

            zip_out = ws_src / "_gemini_tasks" / "CORE_HYDRATION.zip"
            rc_b, build_res, err_b = integrity._dispatch([
                "--workspace", str(ws_src),
                "core-hydration-zip", "--action", "build",
                "--zip", str(zip_out),
            ])
            self.assertEqual(rc_b, 0, err_b)
            self.assertEqual(build_res["total_files"], target_count)
            with zipfile.ZipFile(zip_out, "r") as zf:
                names = zf.namelist()
                self.assertTrue(any(n.startswith(".github/") for n in names))
                self.assertFalse(any("_gemini_tasks/" in n or "_drive_superseded/" in n or n.startswith("user_config/") for n in names))

            sandbox = Path(tmp) / "sandbox"
            sandbox.mkdir(parents=True, exist_ok=True)
            live_sv = ws_src / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json"
            rc_e, ext_res, err_e = integrity._dispatch([
                "core-hydration-zip", "--action", "extract",
                "--zip", str(zip_out),
                "--target-dir", str(sandbox),
                "--live-system-versions", str(live_sv),
            ])
            self.assertEqual(rc_e, 0, err_e)
            self.assertEqual(ext_res["status"], "OK")
            self.assertEqual(ext_res["extracted_files"], target_count)
            rc_c, chk_res, _ = integrity._dispatch([
                "--workspace", str(sandbox),
                "core-hydration-zip", "--action", "check-live-manifest",
                "--live-system-versions", str(live_sv),
            ])
            self.assertEqual(rc_c, 0)
            self.assertEqual(chk_res["status"], "MATCH")
            diag = subprocess.run(
                [sys.executable, "-B", str(sandbox / "untw.py"), "diagnose", "--workspace", str(sandbox), "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(diag.returncode, 0, diag.stderr)
            self.assertEqual(json.loads(diag.stdout)["status"], "OK")

            # Drifted live manifest fails Point-1 and Point-2
            drifted_sv = Path(tmp) / "drifted_sv.json"
            sv_obj = json.loads(live_sv.read_text(encoding="utf-8"))
            sv_obj["rules_version"] = int(sv_obj["rules_version"]) + 99
            drifted_sv.write_text(json.dumps(sv_obj, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as e_p1:
                integrity._dispatch([
                    "core-hydration-zip", "--action", "extract",
                    "--zip", str(zip_out),
                    "--target-dir", str(Path(tmp) / "sb2"),
                    "--live-system-versions", str(drifted_sv),
                ])
            self.assertEqual(e_p1.exception.code, "MIXED_GENERATION_CACHE_STALE")
            with self.assertRaises(c.UNTWError) as e_p2:
                integrity._dispatch([
                    "--workspace", str(sandbox),
                    "core-hydration-zip", "--action", "check-live-manifest",
                    "--live-system-versions", str(drifted_sv),
                ])
            self.assertEqual(e_p2.exception.code, "MIXED_GENERATION_DRIFT")

            # T1-F02: Case-insensitive duplicate ZIP member rejected on Windows
            case_zip = Path(tmp) / "case_collision.zip"
            with zipfile.ZipFile(case_zip, "w") as zf:
                zf.writestr("A.txt", "1")
                zf.writestr("a.txt", "2")
                zf.writestr("core/shared/system_patches/SYSTEM_VERSIONS.json", live_sv.read_bytes())
            with self.assertRaises(c.UNTWError) as e_cc:
                integrity._dispatch([
                    "core-hydration-zip", "--action", "extract",
                    "--zip", str(case_zip),
                    "--target-dir", str(Path(tmp) / "sb_cc"),
                    "--live-system-versions", str(live_sv),
                ])
            self.assertEqual(e_cc.exception.code, "CORE_ZIP_DUPLICATE_MEMBER")

            # PC-only zero impact vs _gemini_tasks/ auto-refresh
            self.assertFalse((sandbox / "_gemini_tasks").exists())
            r_skip = integrity.maybe_refresh_core_hydration_zip(sandbox)
            self.assertFalse(r_skip["refreshed"])
            self.assertEqual(r_skip["reason"], "pc_only_no_gemini_tasks_dir")
            self.assertFalse((sandbox / "_gemini_tasks").exists())
            (sandbox / "_gemini_tasks").mkdir()
            r_ref = integrity.maybe_refresh_core_hydration_zip(sandbox)
            self.assertTrue(r_ref["refreshed"])
            self.assertTrue((sandbox / "_gemini_tasks" / "CORE_HYDRATION.zip").is_file())

    def test_r10_s1_hardening_and_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "r10s1_u", "--source-lang", "en", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "r10s1_u", "--range", "1-2", "--session", "s1"]), 0)
            nd = ws / "novels" / "r10s1_u"
            bd = nd / "batches" / "C1_2"
            stg = bd / "staging"
            stg.mkdir(parents=True, exist_ok=True)
            (bd / "SOURCE_CLEAN.txt").write_text("Chapter 1: One\nStarcore appears here.\n\nChapter 2: Two\nSecond chapter text.\n", encoding="utf-8", newline="\n")
            rc_cs, _, _ = batch._dispatch(["--workspace", str(ws), "check-source", "--novel", "r10s1_u", "--batch", "C1_2", "--source", str(bd / "SOURCE_CLEAN.txt")])
            self.assertEqual(rc_cs, 0)
            rdr_txt = "Chapter 1: One\nStarcore appears here.\n\nChapter 2: Two\nSecond chapter text.\n"
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "BATCH_GLOSSARY.json").write_text(json.dumps({"name": "r10s1_u", "source_lang": "en", "target_lang": "en", "terms": []}) + "\n", encoding="utf-8", newline="\n")

            # --- W2 positive: valid proposal ("1-2" chapters, int chapter, HOLD, needs_research:true, empty+populated variants, zero-term) ---
            w2_in = stg / "w2_ok.jsonl"
            w2_in.write_text(
                "\n".join([
                    json.dumps({"op": "new_term", "term_source": "Starcore", "proposed_target": "Star Core", "branch": "A", "chapters": "1-2", "variants": [], "source_variants": ["Star-Core"], "needs_research": False, "anchor": "L2", "anchor_quote": "Starcore appears here."}),
                    json.dumps({"op": "new_term", "term_source": "Arcane", "branch": "HOLD", "chapters": 2}),
                    json.dumps({"op": "new_term", "term_source": "Elder", "needs_research": True, "chapter_id": 1}),
                    json.dumps({"record_type": "task_result", "work_order_id": "WO_W2_1", "role": "w2-glossary-miner", "status": "DONE", "covered_scope": "1-2"}),
                ]) + "\n",
                encoding="utf-8",
            )
            w2_out = stg / "w2_reduced.json"
            rc_w2, w2_res, err_w2 = batch._dispatch(["--workspace", str(ws), "reduce-staging", "--novel", "r10s1_u", "--batch", "C1_2", "--stage", "w2", "--inputs", str(w2_in), "--out", str(w2_out)])
            self.assertEqual(rc_w2, 0, err_w2)
            self.assertEqual(w2_res["summary"]["total_new_term_rows"], 3)
            self.assertEqual(w2_res["summary"]["needs_research_count"], 2)
            w2_doc = json.loads(w2_out.read_text(encoding="utf-8"))
            self.assertEqual(w2_doc["single_window"][0]["chapters"], [1, 2])
            self.assertEqual(w2_doc["single_window"][0]["variants"], ["Star-Core"])

            w2_zero = stg / "w2_zero.jsonl"
            w2_zero.write_text(json.dumps({"record_type": "task_result", "work_order_id": "WO_W2_Z", "role": "w2-glossary-miner", "status": "DONE", "covered_scope": "1-2"}) + "\n", encoding="utf-8")
            w2_zout = stg / "w2_zero_out.json"
            rc_z, w2_zres, _ = batch._dispatch(["--workspace", str(ws), "reduce-staging", "--novel", "r10s1_u", "--batch", "C1_2", "--stage", "w2", "--inputs", str(w2_zero), "--out", str(w2_zout)])
            self.assertEqual(rc_z, 0)
            self.assertEqual(w2_zres["summary"]["total_new_term_rows"], 0)
            w2_zdoc = json.loads(w2_zout.read_text(encoding="utf-8"))
            self.assertEqual(w2_zdoc["covered_scope"], [1, 2])

            # --provisional round-trip + malformed nested envelope + _validate_provisional_terms conflicts
            rc_sw2, sl_w2, err_sw2 = batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w2-source", "--chapters", "1-2", "--out-dir", str(stg / "w2_sl_ok"), "--provisional", str(w2_out)])
            self.assertEqual(rc_sw2, 0, err_sw2)
            self.assertEqual(sl_w2["provisional_handoff"]["matched_count"], 1)

            bad_prov_env = stg / "bad_prov_env.json"
            bad_prov_env.write_text(json.dumps({"novel_id": "r10s1_u", "batch_id": "C1_2", "authority_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json"), "provisional_handoff": "bad", "terms": []}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ep_env:
                batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w2-source", "--chapters", "1-2", "--out-dir", str(stg / "w2_sl_bad"), "--provisional", str(bad_prov_env)])
            self.assertEqual(ep_env.exception.code, "INVALID_PROVISIONAL_FORMAT")

            with self.assertRaises(c.UNTWError) as ep_src:
                batch._validate_provisional_terms([{"term_source": "A", "source": "B"}])
            self.assertEqual(ep_src.exception.code, "INVALID_PROVISIONAL_FORMAT")
            with self.assertRaises(c.UNTWError) as ep_var:
                batch._validate_provisional_terms([{"term_source": "A", "variants": ["X"], "source_variants": ["Y"]}])
            self.assertEqual(ep_var.exception.code, "INVALID_PROVISIONAL_FORMAT")
            with self.assertRaises(c.UNTWError) as ep_vt:
                batch._validate_provisional_terms([{"term_source": "A", "variants": [], "source_variants": "bad"}])
            self.assertEqual(ep_vt.exception.code, "INVALID_PROVISIONAL_FORMAT")
            ok_prov = batch._validate_provisional_terms([{"term_source": "A", "variants": [], "source_variants": ["X"]}])
            self.assertEqual(ok_prov[0]["variants"], ["X"])

            # --- W2 negative controls ---
            w2_neg_cases = [
                ("bad_rt.jsonl", {"record_type": 123}, "INVALID_RECORD_TYPE"),
                ("bad_op.jsonl", {"op": 123, "term_source": "A"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_src_conf.jsonl", {"op": "new_term", "term_source": "A", "source": "B"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_tvi.jsonl", {"op": "new_term", "term_source": "A", "target_vi": "X"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_tvi_conf.jsonl", {"op": "new_term", "term_source": "A", "proposed_target": "X", "target_vi": "Y"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_tgt_conf.jsonl", {"op": "new_term", "term_source": "A", "proposed_target": "X", "target": "Y"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_var_str.jsonl", {"op": "new_term", "term_source": "A", "proposed_target": "X", "variants": "A|B"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_var_conf.jsonl", {"op": "new_term", "term_source": "A", "proposed_target": "X", "variants": ["A"], "source_variants": ["B"]}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_nr_str.jsonl", {"op": "new_term", "term_source": "A", "needs_research": "false"}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_br.jsonl", {"op": "new_term", "term_source": "A", "branch": 99}, "INVALID_W2_PROPOSAL_FIELD"),
                ("bad_ch_bool.jsonl", {"op": "new_term", "term_source": "A", "proposed_target": "X", "chapters": True}, "INVALID_COVERED_SCOPE"),
            ]
            for fn, row_obj, exp_code in w2_neg_cases:
                fp = stg / fn
                fp.write_text(
                    json.dumps(row_obj) + "\n" + json.dumps({"record_type": "task_result", "work_order_id": "WO_N", "role": "w2-glossary-miner", "status": "DONE", "covered_scope": "1"}) + "\n",
                    encoding="utf-8",
                )
                with self.assertRaises(c.UNTWError, msg=fn) as exc_ctx:
                    batch._dispatch(["--workspace", str(ws), "reduce-staging", "--novel", "r10s1_u", "--batch", "C1_2", "--stage", "w2", "--inputs", str(fp), "--out", str(stg / f"out_{fn}.json")])
                self.assertEqual(exc_ctx.exception.code, exp_code, fn)

            # --- W4 positive + wave-hints round-trip + negative controls ---
            w4_in = stg / "w4_ok.jsonl"
            w4_in.write_text(
                "\n".join([
                    json.dumps({"record_type": "chapter_done", "chapter_id": 1, "state": "semantic_reviewed"}),
                    json.dumps({"record_type": "finding", "finding_id": "F1", "chapter_id": 1, "coord_mode": "abs_line", "anchor": "L2", "anchor_quote": "Starcore appears here.", "before": "Starcore appears here.", "after": "Star Core appears here.", "reason": "Canon term", "evidence": "Source line 2", "family_id": "FAM_TERM", "blocking_level": "B"}),
                    json.dumps({"record_type": "task_result", "work_order_id": "WO_W4_1", "role": "w4-chunk-semantic-reviewer", "status": "DONE", "covered_scope": "1-2"}),
                ]) + "\n",
                encoding="utf-8",
            )
            w4_out = stg / "w4_reduced.json"
            rc_w4, w4_res, err_w4 = batch._dispatch(["--workspace", str(ws), "reduce-staging", "--novel", "r10s1_u", "--batch", "C1_2", "--stage", "w4", "--inputs", str(w4_in), "--out", str(w4_out)])
            self.assertEqual(rc_w4, 0, err_w4)
            w4_doc = json.loads(w4_out.read_text(encoding="utf-8"))
            locus0 = w4_doc["families"][0]["loci"][0]
            self.assertEqual(locus0["anchor"], "L2")
            self.assertEqual(locus0["anchor_quote"], "Starcore appears here.")
            self.assertEqual(locus0["reason"], "Canon term")

            w4_zero = stg / "w4_zero.jsonl"
            w4_zero.write_text(
                json.dumps({"record_type": "chapter_done", "chapter_id": 1, "state": "semantic_reviewed"}) + "\n"
                + json.dumps({"record_type": "task_result", "work_order_id": "WO_W4_Z", "role": "w4-chunk-semantic-reviewer", "status": "DONE", "covered_scope": "1"}) + "\n",
                encoding="utf-8",
            )
            rc_w4z, w4_zres, _ = batch._dispatch(["--workspace", str(ws), "reduce-staging", "--novel", "r10s1_u", "--batch", "C1_2", "--stage", "w4", "--inputs", str(w4_zero), "--out", str(stg / "w4_zero_out.json")])
            self.assertEqual(rc_w4z, 0)
            self.assertEqual(w4_zres["summary"]["total_findings"], 0)

            rc_sl4, sl_w4, err_sl4 = batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w4-semantic", "--chapters", "1-2", "--out-dir", str(stg / "w4_sl_ok"), "--wave-hints", str(w4_out)])
            self.assertEqual(rc_sl4, 0, err_sl4)
            self.assertEqual(sl_w4["wave_hints"]["family_count"], 1)

            rdr_sha = c.sha256_file(bd / "Reader_CURRENT.txt")
            wh_empty = stg / "wh_empty.json"
            wh_empty.write_text(json.dumps({"novel_id": "r10s1_u", "batch_id": "C1_2", "authority_version": 1, "reader_sha256": rdr_sha, "families": []}), encoding="utf-8")
            rc_sle, sl_emp, _ = batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w4-semantic", "--chapters", "1-2", "--out-dir", str(stg / "w4_sl_emp"), "--wave-hints", str(wh_empty)])
            self.assertEqual(rc_sle, 0)
            self.assertEqual(sl_emp["wave_hints"]["family_count"], 0)

            wh_nofam = stg / "wh_nofam.json"
            wh_nofam.write_text(json.dumps({"novel_id": "r10s1_u", "batch_id": "C1_2", "authority_version": 1, "reader_sha256": rdr_sha}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ew_nf:
                batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w4-semantic", "--chapters", "1-2", "--out-dir", str(stg / "w4_sl_nf"), "--wave-hints", str(wh_nofam)])
            self.assertEqual(ew_nf.exception.code, "INVALID_WAVE_HINTS_FORMAT")
            self.assertIn("reduce-staging --stage w4", str(ew_nf.exception))

            wh_badenv = stg / "wh_badenv.json"
            wh_badenv.write_text(json.dumps({"novel_id": "r10s1_u", "batch_id": "C1_2", "authority_version": 1, "reader_sha256": rdr_sha, "wave_hints_handoff": "bad", "families": []}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ew_be:
                batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w4-semantic", "--chapters", "1-2", "--out-dir", str(stg / "w4_sl_be"), "--wave-hints", str(wh_badenv)])
            self.assertEqual(ew_be.exception.code, "INVALID_WAVE_HINTS_FORMAT")

            with self.assertRaises(c.UNTWError) as ew_bl:
                batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "r10s1_u", "--batch", "C1_2", "--mode", "w4-blind-reader", "--chapters", "1-2", "--out-dir", str(stg / "w4_sl_blind"), "--wave-hints", str(w4_out)])
            self.assertEqual(ew_bl.exception.code, "BLIND_CONTEXT_CONTAMINATED")

            w4_neg_cases = [
                ("bad_rt_null.jsonl", {"record_type": None, "chapter_id": 1}, "INVALID_RECORD_TYPE"),
                ("bad_type_cd_state.jsonl", {"type": "chapter_done", "chapter_id": 1, "state": []}, "INVALID_RECORD_TYPE"),
                ("bad_cd_state.jsonl", {"record_type": "chapter_done", "chapter_id": 1, "state": 123}, "INVALID_RECORD_TYPE"),
                ("bad_ch_list.jsonl", {"record_type": "finding", "chapter_id": [1], "reason": "x"}, "INVALID_W4_FINDING_FIELD"),
                ("bad_bef_ws.jsonl", {"record_type": "finding", "chapter_id": 1, "before": " abc", "before_line": "abc"}, "INVALID_W4_FINDING_FIELD"),
                ("bad_aft_conf.jsonl", {"record_type": "finding", "chapter_id": 1, "after": "x", "after_line": "y"}, "INVALID_W4_FINDING_FIELD"),
                ("bad_fam_int.jsonl", {"record_type": "finding", "chapter_id": 1, "family_id": 42}, "INVALID_W4_FINDING_FIELD"),
            ]
            for fn, row_obj, exp_code in w4_neg_cases:
                fp = stg / fn
                fp.write_text(
                    json.dumps(row_obj) + "\n" + json.dumps({"record_type": "task_result", "work_order_id": "WO_4N", "role": "w4-chunk-semantic-reviewer", "status": "DONE", "covered_scope": "1"}) + "\n",
                    encoding="utf-8",
                )
                with self.assertRaises(c.UNTWError, msg=fn) as exc_ctx:
                    batch._dispatch(["--workspace", str(ws), "reduce-staging", "--novel", "r10s1_u", "--batch", "C1_2", "--stage", "w4", "--inputs", str(fp), "--out", str(stg / f"out_{fn}.json")])
                self.assertEqual(exc_ctx.exception.code, exp_code, fn)

            # T1-F01 & T1-F03: split-source rejects truncated manifest (parts:[]) as STALE and preserves user-edited stale part
            sp_dir = stg / "split_qa"
            sp_src = bd / "SOURCE_CLEAN.txt"
            rc_sp1, _, err_sp1 = batch._dispatch(["--workspace", str(ws), "split-source", "--novel", "r10s1_u", "--source", str(sp_src), "--out-dir", str(sp_dir), "--chapters-per-part", "1"])
            self.assertEqual(rc_sp1, 0, err_sp1)
            sp_man = sp_dir / "source_parts_manifest.json"
            mdoc = json.loads(sp_man.read_text(encoding="utf-8"))
            mdoc["parts"] = []
            sp_man.write_text(json.dumps(mdoc, indent=2) + "\n", encoding="utf-8")
            rc_chk, chk_trunc, _ = batch._dispatch(["--workspace", str(ws), "split-source", "--novel", "r10s1_u", "--source", str(sp_src), "--out-dir", str(sp_dir), "--chapters-per-part", "1", "--check-only"])
            self.assertEqual(rc_chk, 0)
            self.assertEqual(chk_trunc["status"], "STALE")
            rc_sp2, _, _ = batch._dispatch(["--workspace", str(ws), "split-source", "--novel", "r10s1_u", "--source", str(sp_src), "--out-dir", str(sp_dir), "--chapters-per-part", "1"])
            self.assertEqual(rc_sp2, 0)
            p2_path = sp_dir / "part_002_O0002_0002_C0002_0002.txt"
            self.assertTrue(p2_path.is_file())
            p2_path.write_text("USER EDITED", encoding="utf-8")
            rc_sp3, _, _ = batch._dispatch(["--workspace", str(ws), "split-source", "--novel", "r10s1_u", "--source", str(sp_src), "--out-dir", str(sp_dir), "--chapters-per-part", "2"])
            self.assertEqual(rc_sp3, 0)
            self.assertTrue(p2_path.is_file())
            self.assertEqual(p2_path.read_text(encoding="utf-8"), "USER EDITED")


if __name__ == "__main__":
    unittest.main()

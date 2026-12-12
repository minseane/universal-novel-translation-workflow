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
                (ws / "user_config" / "USER_PREFERENCES.json").write_text('{"schema_version":1,"guidance_level":"standard"}\n', encoding="utf-8")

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


if __name__ == "__main__":
    unittest.main()

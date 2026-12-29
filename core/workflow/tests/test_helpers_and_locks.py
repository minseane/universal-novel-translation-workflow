"""Core Helper, Cross-OS Lock, WAL Crash Recovery, P0-1/P0-2/P0-3 & Vertical Slice E2E Tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import _os_lock
from core.workflow.helpers import batch, guarded_patch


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



class TestHelpersAndLocks(unittest.TestCase):
    def test_cleanup_after_journal_unlink_preserves_changed_payload(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            nd = Path(td).resolve() / "novels" / "safe"
            history = nd / "history"
            history.mkdir(parents=True)
            dest = nd / "output"
            original = c._wal_hash
            def guarded(root, path, *phase):
                if path.name == "after_0.bin" and dest.exists() and not list(history.glob("intent_*.json")):
                    raise c.UNTWError(c.EXIT_CONFLICT, "WAL_CORRUPT_INTENT", "busy")
                return original(root, path, *phase)
            with patch.object(c, "_wal_hash", side_effect=guarded):
                c.run_wal_transaction(nd, history, [(dest, b"done")], op_name="batch.start")
            self.assertEqual(dest.read_bytes(), b"done")
            self.assertFalse(list(history.glob("intent_*.json")))
            self.assertEqual(len(list(history.glob(".intent_stage_*/after_0.bin"))), 1)

    def test_resume_compacts_only_finished_json(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            bd = root / "novels" / "demo" / "batches" / "C1_2"
            bd.mkdir(parents=True)
            args = SimpleNamespace(novel="demo", batch=bd.name, json=True, verbose=False)
            chunks = [dict(chunk_id=f"c{i}", chapters=[i], status="validated") for i in (1, 2)]
            state = dict(schema_version=1, novel_id="demo", batch_id=bd.name, edition_id="main",
                         w3_lane="agent_direct", w3_adapter="agent_direct", active_chapters=[1, 2],
                         chapter_range=dict(start=1, end=2), w3_chunks=chunks)
            path = bd / "BATCH_STATE.json"
            path.write_bytes(json.dumps(state).encode())
            self.assertEqual(batch.cmd_resume(root, args)["chunks"], chunks)
            (bd / "RAW0.txt").write_bytes(b"draft")
            summary = batch.cmd_resume(root, args)
            self.assertEqual(summary["guide_paths"], [])
            self.assertIn("Missing NOVEL_PROFILE.json", " ".join(summary["warnings"]))
            profile = bd.parents[1] / "NOVEL_PROFILE.json"
            for data, reason in [(b'{"w3_lane":"agent_direct"}', "SCHEMA_ERROR"), (b"{", "JSON_PARSE_ERROR")]:
                profile.write_bytes(data)
                resumed = batch.cmd_resume(root, args)
                self.assertEqual(resumed["guide_paths"], [])
                self.assertIn(reason, " ".join(resumed["warnings"]))
                self.assertEqual(profile.read_bytes(), data)
            self.assertNotIn("chunks", summary)
            self.assertEqual((summary["chunk_count"], summary["validated_count"], summary["pending_intents"]), (2, 2, 0))
            args.verbose = True
            self.assertEqual(batch.cmd_resume(root, args)["chunks"], chunks)
            args.verbose = False
            chunks[1]["status"] = "pending"
            path.write_bytes(json.dumps(state).encode())
            self.assertEqual(batch.cmd_resume(root, args)["chunks"], chunks)
            chunks.clear()
            path.write_bytes(json.dumps(state).encode())
            self.assertEqual(batch.cmd_resume(root, args)["chunks"], [])

    def test_p0_2_two_process_lock_contention_and_mid_wal_crash_double_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_workspace(Path(tmp).resolve())
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "lock_demo"]), 0)
            nd = ws / "novels" / "lock_demo"
            lock_path = c.get_novel_lock_path(nd)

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

            with self.assertRaises(c.UNTWError) as pending:
                with c.novel_commit_lock(nd, op="read"):
                    self.fail("ordinary read replayed an intent")
            self.assertEqual(pending.exception.code, "WAL_PENDING")
            with self.assertRaises(c.UNTWError) as wrong:
                with c.novel_commit_lock(nd, op="recover", recover=True, authorize_recovery=lambda *_: False):
                    self.fail("recovery ran without consent")
            self.assertEqual(wrong.exception.code, "WAL_HOLD")
            self.assertNotEqual((nd / "DOMAIN_ERRORS_AND_LORE.md").read_bytes(), b"UPDATED_DOMAIN_2\n")
            with c.novel_commit_lock(nd, op="recover1", recover=True,
                                     authorize_recovery=lambda root, tx: root.resolve() == nd.resolve() and tx["op_name"] == "wal_crash") as rec1:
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
            (stage_d / "desktop.ini").touch()
            (aborted_dir / "desktop.ini").touch()
            other = aborted_dir / "unexpected.txt"
            other.touch()
            with self.assertRaises(c.UNTWError):
                c._finish_wal(nd, nd / "history/intent_aborted_op.json", lambda *_: True)
            self.assertTrue(other.exists() and (nd / "history/intent_aborted_op.json").exists())
            other.unlink()
            with c.novel_commit_lock(nd, op="recover_aborted", recover=True,
                                     authorize_recovery=lambda root, tx: root.resolve() == nd.resolve() and tx["op_id"] == "aborted_op") as rec3:
                self.assertEqual(rec3, ["aborted_op"])
            self.assertFalse(aborted_dir.exists() or stage_d.exists())

            # 4. PID + start-time liveness check on current PID (alive) and bogus dead PID (dead)
            ident = _os_lock.get_current_process_identity()
            self.assertTrue(_os_lock.is_process_alive_matching(int(ident["pid"]), str(ident["start_time_token"])))
            self.assertFalse(_os_lock.is_process_alive_matching(99999999, "win:0"))





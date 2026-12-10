"""UNTW Wave 1 Foundation tests: context-budget CLI, F12-02/03 prefs, egress merge, TASK_RESULT tool obligations."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import batch, integrity  # noqa: E402
from core.workflow.tests import validate_schemas as vs  # noqa: E402


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class UNTWWave1FoundationTests(unittest.TestCase):
    def _make_ws(self, td: str) -> Path:
        ws = Path(td) / "ws"
        ws.mkdir()
        (ws / "core" / "shared" / "system_patches").mkdir(parents=True)
        (ws / "core" / "WORKSPACE.json").write_text(json.dumps({"schema_version": 1, "workspace_id": "test-untw"}), encoding="utf-8")
        shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
        shutil.copytree(REPO_ROOT / "presets", ws / "presets")
        return ws

    def test_untw_context_budget_cli_replay(self):
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "t.jsonl"
            log.write_text(
                json.dumps({
                    "step_index": 3, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                    "created_at": "2026-12-10T11:55:00Z", "model": "gemini-4-neon-high",
                    "input_tokens": 2000, "cache_read_tokens": 48000, "output_tokens": 300,
                }) + "\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "untw.py"), "context-budget",
                 "--log-file", str(log), "--now", "2026-12-10T12:00:00Z", "--json"],
                capture_output=True, text=True, check=True,
            )
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "OBSERVED_PROXY")
            self.assertEqual(data["latest_request_tokens"], 50000)
            self.assertIsNone(data["effective_cap"])

    def test_f12_02_and_f12_03_untw_prefs(self):
        with tempfile.TemporaryDirectory() as td:
            ws = self._make_ws(td)
            # F12-03: prefs-get MUST NOT create user_config/ directory!
            self.assertFalse((ws / "user_config").exists())
            res_get = batch._dispatch(["--workspace", str(ws), "prefs-get"])[1]
            self.assertEqual(res_get["status"], "OK")
            self.assertFalse((ws / "user_config").exists())

            # Set tools + durable refusal
            res_set = batch._dispatch([
                "--workspace", str(ws), "prefs-set",
                "--host-environment", "antigravity",
                "--external-ai-assist", "on",
                "--external-ai-tools", "codex", "nlm",
                "--tool-decision", "NotebookLM-CLI=global_never",
            ])[1]
            self.assertEqual(res_set["preferences"]["external_ai_tools"], ["codex", "nlm"])
            self.assertEqual(res_set["preferences"]["tool_decisions"]["notebooklm"]["decision"], "global_never")

            # Omitting --external-ai-tools preserves list
            res_keep = batch._dispatch(["--workspace", str(ws), "prefs-set", "--language", "en"])[1]
            self.assertEqual(res_keep["preferences"]["external_ai_tools"], ["codex", "nlm"])

            # F12-02: Explicit empty --external-ai-tools clears list to []!
            res_clear = batch._dispatch(["--workspace", str(ws), "prefs-set", "--external-ai-tools"])[1]
            self.assertEqual(res_clear["preferences"]["external_ai_tools"], [])

    def test_egress_write_binding_non_destructive_merge(self):
        with tempfile.TemporaryDirectory() as td:
            ws = self._make_ws(td)
            nd = ws / "novels" / "U1"
            (nd / "SOURCE" / "ORIGINAL").mkdir(parents=True)
            (nd / "staging").mkdir(parents=True)
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src_bytes = b"chapter 1 untw\n"
            src.write_bytes(src_bytes)
            src_sha = _sha(src_bytes)
            consent_p = nd / "staging" / "EGRESS_CONSENT.json"
            consent_p.write_text(json.dumps({
                "schema_version": 1,
                "novel_id": "U1",
                "service": "nlm",
                "approved": True,
                "approved_at": "2026-12-10T00:00:00Z",
                "purpose": "test",
                "allowed_files": [{"relpath": "SOURCE/ORIGINAL/ch1.txt", "sha256": src_sha}],
            }), encoding="utf-8")
            bind_p = nd / "staging" / "nlm_binding.json"

            r1 = integrity.main([
                "--workspace", str(ws), "check-egress-consent",
                "--novel", "U1", "--service", "nlm", "--notebook-id", "nb-u1",
                "--files", str(src), "--write-binding", str(bind_p),
            ])
            self.assertEqual(r1, 0)
            bdoc = json.loads(bind_p.read_text(encoding="utf-8"))
            bdoc["remote_sources"][src_sha] = {"source_id": "src-u1", "ready_status": "READY"}
            bdoc["query_receipts"].append({"query_id": "q-u1"})
            bind_p.write_text(json.dumps(bdoc), encoding="utf-8")

            r2 = integrity.main([
                "--workspace", str(ws), "check-egress-consent",
                "--novel", "U1", "--service", "nlm",
                "--files", str(src), "--write-binding", str(bind_p),
            ])
            self.assertEqual(r2, 0)
            bdoc2 = json.loads(bind_p.read_text(encoding="utf-8"))
            self.assertEqual(bdoc2["notebook_id"], "nb-u1")
            self.assertEqual(bdoc2["remote_sources"][src_sha]["source_id"], "src-u1")
            self.assertEqual(len(bdoc2["query_receipts"]), 1)

    def test_task_result_tool_obligations_validation(self):
        doc = {
            "schema_version": 1,
            "work_order_id": "WO_U1",
            "role": "w2-glossary-miner",
            "status": "DONE",
            "staging_outputs": [{"path": "staging/out.jsonl", "sha256": "a" * 64}],
            "summary_lines": 5,
            "blocking_count": 0,
            "non_blocking_count": 0,
            "escalate_reason": None,
            "selected_tools": [{"tool_id": "nlm", "capability": "research", "scope": "nb1", "expected_evidence": "source_id"}],
            "tool_receipts": [{"tool_id": "nlm", "status": "EXECUTED", "locator": "USED", "exit_code": 0, "output_sha256": "b" * 64}],
        }
        errs = vs.validate_document("TASK_RESULT", doc)
        self.assertTrue(any("FABRICATED_OR_EMPTY_LOCATOR" in e for e in errs))


if __name__ == "__main__":
    unittest.main()

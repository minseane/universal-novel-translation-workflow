"""UNTW Wave 1 Foundation tests: context-budget CLI, F12-02/03 prefs, egress merge, TASK_RESULT tool obligations."""

from __future__ import annotations

import hashlib
import json
import os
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
        ws = Path(os.path.realpath(td)) / "ws"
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
            consent_p = nd / "staging" / "egress_consent.json"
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

        # Tier-2 Astra P1/P2 regressions:
        # 1. Policy-required egress tool (nlm) with requires_egress=False MUST still require primary_verified=True
        from core.workflow.helpers import tool_obligations as to
        res_ev = to.validate_tool_obligations(
            selected_tools=[{"tool_id": "nlm", "capability": "research", "scope": "nb1", "expected_evidence": "source_id", "consent_ref": "c1", "requires_egress": False}],
            tool_receipts=[{"tool_id": "nlm", "status": "EXECUTED", "locator": "nb1:src1", "exit_code": 0, "output_sha256": "b" * 64, "primary_verified": False}],
            egress_approved_tools={"notebooklm"},
            verified_connector_receipts={"nb1:src1": "b" * 64},
        )
        self.assertFalse(res_ev["ok"])
        self.assertTrue(any("EXTERNAL_CLAIM_NOT_PRIMARY_VERIFIED" in e for e in res_ev["errors"]))

        # 2. --write-binding rejects overwriting an existing binding from a different service (EGRESS_BINDING_SCOPE_CONFLICT)
        with tempfile.TemporaryDirectory() as td:
            ws = self._make_ws(td)
            nd = ws / "novels" / "U2"
            (nd / "SOURCE" / "ORIGINAL").mkdir(parents=True)
            (nd / "staging").mkdir(parents=True)
            src = nd / "SOURCE" / "ORIGINAL" / "ch1.txt"
            src_bytes = b"chapter 1 untw\n"
            src.write_bytes(src_bytes)
            src_sha = _sha(src_bytes)
            (nd / "staging" / "egress_consent.json").write_text(json.dumps({
                "schema_version": 1, "novel_id": "U2", "service": "web_ai", "approved": True,
                "approved_at": "2026-12-10T00:00:00Z", "purpose": "test",
                "allowed_files": [{"relpath": "SOURCE/ORIGINAL/ch1.txt", "sha256": src_sha}],
            }), encoding="utf-8")
            bind_p = nd / "staging" / "shared_binding.json"
            bind_p.write_text(json.dumps({
                "schema_version": 1, "novel_id": "U2", "service": "nlm",
                "remote_sources": {src_sha: {"source_id": "keep-me"}}, "query_receipts": [{"q": 1}],
            }), encoding="utf-8")
            rc_conflict = integrity.main([
                "--workspace", str(ws), "check-egress-consent",
                "--novel", "U2", "--service", "web_ai", "--files", str(src), "--write-binding", str(bind_p),
            ])
            self.assertEqual(rc_conflict, 5)
            self.assertEqual(json.loads(bind_p.read_text(encoding="utf-8"))["service"], "nlm")

        # 3. context_budget clamps tail_bytes to max_tail_bytes
        from core.workflow.helpers import context_budget as cb
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "t2.jsonl"
            log.write_text((" " * 4096) + "\n" + json.dumps({
                "step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                "created_at": "2026-12-10T11:55:00Z", "model": "gemini-4-neon-high",
                "input_tokens": 1000, "cache_read_tokens": 1000, "output_tokens": 100,
            }) + "\n", encoding="utf-8")
            rep = cb.analyze_session(
                log_file=log,
                tail_bytes=65536,
                max_tail_bytes=2048,
                now_utc=cb._parse_iso_utc("2026-12-10T12:00:00Z"),
            )
            self.assertEqual(rep["latest_request_tokens"], 2000)

    def test_w5_b1_context_budget_observability_guardrails(self):
        from datetime import datetime, timezone
        from core.workflow.helpers import context_budget as cb

        now = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            app_dir = Path(td) / "app"
            p_hist = Path(td) / "hist.jsonl"
            recs = [
                {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                 "created_at": "2026-12-11T11:30:00Z", "model": "m-a", "input_tokens": 5000, "cache_read_tokens": 475000, "output_tokens": 100},
                {"step_index": 2, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE",
                 "created_at": "2026-12-11T11:35:00Z"},
            ] + [{"step_index": i, "type": "GENERIC", "content": "a" * 4000} for i in range(3, 18)] + [
                {"step_index": 18, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE",
                 "created_at": "2026-12-11T11:55:00Z", "model": "m-a", "input_tokens": 4000, "cache_read_tokens": 116000, "output_tokens": 100},
            ]
            p_hist.write_text("\n".join(json.dumps(r) for r in recs) + "\n", encoding="utf-8")

            r = cb.analyze_session(log_file=p_hist, next_units=1, unit_tokens=16000, overhead_tokens=4000, now_utc=now)
            self.assertEqual(r["status"], "OBSERVED_PROXY")
            self.assertEqual(r["compactions_observed"], 1)
            self.assertTrue(r["historical_compaction_detected"])
            self.assertEqual(r["pre_compaction_peak_tokens"], 480000)
            self.assertEqual(r["idle_seconds"], 300.0)
            self.assertEqual(r["projected_total_tokens"], 140000)
            self.assertEqual(r["compaction_scan_scope"], "FULL_FILE")
            self.assertFalse(r["earlier_compaction_unscanned"])

            r_b = cb.analyze_session(log_file=p_hist, max_scan_bytes=2048, now_utc=now)
            self.assertEqual(r_b["compaction_scan_scope"], "BOUNDED_TAIL")
            self.assertTrue(r_b["earlier_compaction_unscanned"])
            self.assertIn("PARTIAL_SCAN_EARLIER_COMPACTION_UNKNOWN", r_b["uncertainty_flags"])

            for sid, mod_s, pk in (("sa", "m-a", 480000), ("sb", "m-b", 310000)):
                lp = app_dir / "brain" / sid / ".system_generated" / "logs" / "transcript.jsonl"
                lp.parent.mkdir(parents=True, exist_ok=True)
                lp.write_text("\n".join(json.dumps(x) for x in [
                    {"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-11T11:40:00Z", "model": mod_s, "input_tokens": 5000, "cache_read_tokens": pk - 5000, "output_tokens": 100},
                    {"step_index": 2, "source": "SYSTEM", "type": "CHECKPOINT", "status": "DONE", "created_at": "2026-12-11T11:42:00Z"},
                    {"step_index": 3, "source": "MODEL", "type": "PLANNER_RESPONSE", "status": "DONE", "created_at": "2026-12-11T11:58:00Z", "model": mod_s, "input_tokens": 2000, "cache_read_tokens": 28000, "output_tokens": 100},
                ]) + "\n", encoding="utf-8")
            multi = cb.analyze_sessions(["sa", "sb"], app_data_dir=app_dir, now_utc=now)
            ceilings = multi["summary"]["observed_compaction_ceilings_by_model"]
            self.assertEqual(set(ceilings.keys()), {"antigravity:m-a", "antigravity:m-b"})
            self.assertEqual(ceilings["antigravity:m-a"]["min_pre_compaction_peak_tokens"], 480000)
            self.assertEqual(ceilings["antigravity:m-b"]["min_pre_compaction_peak_tokens"], 310000)


if __name__ == "__main__":
    unittest.main()

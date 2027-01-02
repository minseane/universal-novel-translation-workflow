"""A7 tests for UNTW v2.1.0 §7.2 (Core upgrade, marker cleanup, post_check, lifecycle, clean-config) and §7.3 (batch close staging cleanup)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from argparse import Namespace
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, integrity


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _copy_ws(tmp: Path) -> Path:
    ws = Path(os.path.realpath(tmp)) / "untw_ws"
    ws.mkdir(parents=True, exist_ok=True)
    for rel in ("core", "presets", "tools", "assets", "docs", ".agents", ".claude", ".codex", ".cursor", ".github", ".opencode"):
        if (REPO_ROOT / rel).exists():
            shutil.copytree(REPO_ROOT / rel, ws / rel, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".tmp.*"))
    shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
    (ws / "user_config").mkdir(exist_ok=True)
    for rf in (
        "AGENTS.md", "CLAUDE.md", "untw.py", "harness_surfaces.json", "LICENSE", "NOTICE",
        "THIRD_PARTY_NOTICES.json", "THIRD_PARTY_LICENSES.md", "README.md", "START_HERE.md",
        "UPGRADE.md", "CONTRIBUTING.md", "CHANGELOG.md", "pyproject.toml", ".gitignore", ".gitattributes",
    ):
        if (REPO_ROOT / rf).exists():
            shutil.copy2(REPO_ROOT / rf, ws / rf)
    return ws


def _reseal_ws(ws: Path, rules_version: int = 31) -> dict[str, dict]:
    tracked = integrity._compute_core_manifest(ws)
    sv = {
        "schema_version": 1,
        "rules_version": rules_version,
        "updated_at": "2026-12-26",
        "tracked_files": tracked,
    }
    (ws / "core" / "shared" / "system_patches" / "SYSTEM_VERSIONS.json").write_text(
        json.dumps(sv, indent=2) + "\n", encoding="utf-8"
    )
    return tracked


def _build_zip_from_ws(ws: Path, zip_path: Path, *, rules_version: int, version: str, retire: list[str] = ()) -> str:
    tracked_pre = integrity._compute_core_manifest(ws)
    payloads: dict[str, bytes] = {}
    for rel in tracked_pre:
        if rel in retire:
            continue
        payloads[rel] = (ws / rel).read_bytes()
    ppt = payloads["pyproject.toml"].decode("utf-8-sig")
    ppt_new = re.sub(r'(?m)^version\s*=\s*"[^"]+"', f'version = "{version}"', ppt, count=1)
    payloads["pyproject.toml"] = ppt_new.encode("utf-8")
    inc_tracked = {rel: {"sha256": _sha_bytes(raw), "bytes": len(raw)} for rel, raw in sorted(payloads.items())}
    sv_new = {
        "schema_version": 1,
        "rules_version": rules_version,
        "updated_at": "2026-12-26",
        "tracked_files": inc_tracked,
    }
    sv_bytes = (json.dumps(sv_new, indent=2) + "\n").encode("utf-8")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("core/shared/system_patches/SYSTEM_VERSIONS.json", sv_bytes)
        for rel, raw in sorted(payloads.items()):
            zf.writestr(rel, raw)
    return _sha_bytes(zip_path.read_bytes())


def _seed_batch_state(nd: Path, batch_id: str, *, stage: str = "W4", w3_chunks: list | None = None, completed: str | None = None, extra: dict | None = None) -> Path:
    bd = nd / "batches" / batch_id
    (bd / "staging").mkdir(parents=True, exist_ok=True)
    (bd / "history").mkdir(parents=True, exist_ok=True)
    (bd / "deliveries").mkdir(parents=True, exist_ok=True)
    state = {
        "schema_version": 1,
        "novel_id": nd.name,
        "batch_id": batch_id,
        "edition_id": "main",
        "chapter_range": {"start": 1, "end": 1},
        "active_chapters": [1],
        "stage": stage,
        "w3_lane": "agent_direct",
        "w3_adapter": "agent_direct",
        "updated_at": "2026-12-26T00:00:00Z",
    }
    if w3_chunks is not None:
        state["w3_chunks"] = w3_chunks
    if completed is not None:
        state["completed"] = completed
    if extra:
        state.update(extra)
    (bd / "BATCH_STATE.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return bd


class TestUpgrade210UNTW(unittest.TestCase):
    def test_marker_cleanup_post_check_zip_noop_and_latest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            nd = ws / "novels" / "PRIV_NOVEL"
            nd.mkdir(parents=True)
            priv_file = nd / "KEEP.txt"
            priv_bytes = b"private novel payload\n"
            priv_file.write_bytes(priv_bytes)
            (nd / "ACTIVE_BATCHES.json").write_text(json.dumps({"novel_id": "PRIV_NOVEL", "active_batches": []}), encoding="utf-8")
            (nd / "NOVEL_PROFILE.json").write_text(json.dumps({"schema_version": 1, "novel_id": "PRIV_NOVEL", "w3_lane": "agent_direct", "w3_adapter": "agent_direct"}), encoding="utf-8")
            (nd / "MASTER_GLOSSARY.json").write_text(json.dumps({"schema_version": 1, "novel_id": "PRIV_NOVEL", "terms": []}), encoding="utf-8")

            # Simulate marker already bumped to 2.1.0 by v2.0.3 updater, still containing w3_lanes.external_adapter + custom field
            ws_marker = json.loads((ws / "core" / "WORKSPACE.json").read_text("utf-8"))
            ws_marker["version"] = "2.1.0"
            ws_marker["w3_lanes"]["external_adapter"] = {"name": "legacy"}
            ws_marker["custom_note"] = "keep-this"
            (ws / "core" / "WORKSPACE.json").write_text(json.dumps(ws_marker, indent=2) + "\n", encoding="utf-8")

            zip_p = Path(tmp) / "untw-2.1.0.zip"
            zip_sha = _build_zip_from_ws(ws, zip_p, rules_version=31, version="2.1.0")
            with zipfile.ZipFile(zip_p) as zf:
                (ws / "pyproject.toml").write_bytes(zf.read("pyproject.toml"))
            _reseal_ws(ws, rules_version=31)

            marker_before = (ws / "core" / "WORKSPACE.json").read_bytes()
            with mock.patch.object(integrity, "_post_check", side_effect=AssertionError("post_check must not run on check-only")):
                _, preview, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--zip", str(zip_p), "--check-only"])
            self.assertEqual(preview["status"], "OK")
            self.assertEqual(preview["workspace_version"].get("retired_metadata"), ["w3_lanes.external_adapter"])
            self.assertEqual((ws / "core" / "WORKSPACE.json").read_bytes(), marker_before)

            with mock.patch.object(integrity, "_post_check", side_effect=AssertionError("post_check must not run on check-reminder")):
                _, rem, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--check-reminder", "--check-only"])
            self.assertIn("due", rem)

            fake_pc = {"status": "WARN", "version": "2.1.0", "pending_wal_intents": 0, "retained_wal_count": 0, "issues": [], "legacy_novels": ["PRIV_NOVEL"], "pending_upgrades": integrity._scan_pending_upgrades(ws)}
            with mock.patch.object(integrity, "_post_check", return_value=fake_pc) as pc_mock:
                _, res, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--zip", str(zip_p)])
            pc_mock.assert_called_once_with(ws, "2.1.0")
            self.assertEqual(res["status"], "UPGRADED_VERIFIED")
            self.assertEqual(res["post_check"]["status"], "WARN")
            self.assertIn("hydration_refreshed", res)
            self.assertEqual(res["pending_upgrades"]["legacy_master_novels"], ["PRIV_NOVEL"])
            cleaned_marker = json.loads((ws / "core" / "WORKSPACE.json").read_text("utf-8"))
            self.assertNotIn("external_adapter", cleaned_marker.get("w3_lanes", {}))
            self.assertIn("agent_direct", cleaned_marker.get("w3_lanes", {}))
            self.assertEqual(cleaned_marker["custom_note"], "keep-this")
            self.assertEqual(priv_file.read_bytes(), priv_bytes)

            with mock.patch.object(integrity, "_post_check", return_value=fake_pc) as pc_mock:
                _, noop_res, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--zip", str(zip_p)])
            pc_mock.assert_called_once_with(ws, "2.1.0")
            self.assertEqual(noop_res["status"], "NOOP")
            self.assertEqual(noop_res["post_check"]["status"], "WARN")

            with mock.patch.object(integrity, "_download_release", return_value=(zip_p,"v2.1.0",zip_sha)):
                with mock.patch.object(integrity, "_post_check", return_value=fake_pc):
                    result = integrity._dispatch(["--workspace", str(ws), "upgrade-zip","--latest","--allow-retire"])
                    self.assertEqual(result[1]["status"],"NOOP")


            with mock.patch.object(integrity, "_download_release", return_value=(zip_p, "v2.1.0", zip_sha)):
                with mock.patch.object(integrity, "_post_check", return_value=fake_pc) as pc_mock:
                    _, lat_res, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--latest"])
            pc_mock.assert_called_once_with(ws, "2.1.0")
            self.assertEqual(lat_res["status"], "NOOP")
            self.assertNotIn("zip_path", lat_res)

    def test_retire_modified_blocked_and_crash_recovery_restores_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            obs = ws / "presets" / "genres" / "_obsolete_demo.md"
            obs.write_text("# old\n", encoding="utf-8")
            _reseal_ws(ws, rules_version=31)
            zip_p = Path(tmp) / "retire.zip"
            _build_zip_from_ws(ws, zip_p, rules_version=32, version="2.1.0", retire=["presets/genres/_obsolete_demo.md"])

            with self.assertRaises(c.UNTWError) as ctx:
                integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--zip", str(zip_p)])
            self.assertEqual(ctx.exception.code, "UPGRADE_RETIRE_CONFIRMATION")
            self.assertTrue(obs.is_file())

            obs.write_text("# user edited\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx:
                integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--zip", str(zip_p), "--allow-retire"])
            self.assertEqual(ctx.exception.code, "UPGRADE_LOCAL_CONFLICT")
            self.assertEqual(obs.read_text("utf-8"), "# user edited\n")

            obs.write_text("# old\n", encoding="utf-8")
            marker_orig = (ws / "core" / "WORKSPACE.json").read_bytes()
            priv = ws / "novels" / "KEEP_PRIV.txt"
            priv.write_bytes(b"untouched\n")
            env_patch = {"UNTW_TEST_MODE": "1", "UNTW_TEST_UPGRADE_CRASH_STAGE": "before_sv"}
            with mock.patch.dict(os.environ, env_patch):
                with mock.patch("os._exit", side_effect=SystemExit(99)):
                    with self.assertRaises(SystemExit) as se:
                        integrity._dispatch(["--workspace", str(ws), "upgrade-zip", "--zip", str(zip_p), "--allow-retire"])
                    self.assertEqual(se.exception.code, 99)
            jpath = ws / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
            journal = json.loads(jpath.read_text("utf-8"))
            _, rec, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-recover", "--patch-id", journal["patch_id"]])
            self.assertEqual(rec["status"], "RECOVERED_ROLLED_BACK")
            self.assertEqual((ws / "core" / "WORKSPACE.json").read_bytes(), marker_orig)
            self.assertEqual(obs.read_text("utf-8"), "# old\n")
            self.assertEqual(priv.read_bytes(), b"untouched\n")

    def test_lifecycle_pending_upgrades_and_clean_config_independent_of_v2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            prefs_path = ws / "user_config" / "USER_PREFERENCES.json"
            prefs = {
                "schema_version": 1,
                "language": "en",
                "language_proficiency": {"ja": "basic"},
                "session_habit": "recommended",
                "default_w3_lane": "agent_direct",
                "no_ask_lane": True,
                "no_ask_qa": False,
                "novel_prefs": {
                    "N_V2": {"default_w3_adapter": "agent_direct", "no_ask_lane": True, "no_ask_qa": True},
                    "OTHER": {"default_w3_lane": "external_adapter", "no_ask_lane": True},
                    "n_done": {"default_w3_lane": "agent_direct"},
                    "ORPHAN_DELETED": {"default_w3_lane": "external_adapter"},
                },
            }
            prefs_path.write_text(json.dumps(prefs, indent=2) + "\n", encoding="utf-8")

            def make_novel(nid: str, master_ver: int, lifecycle: str | None, lane_keys: dict) -> Path:
                nd = ws / "novels" / nid
                (nd / "history").mkdir(parents=True, exist_ok=True)
                prof = {"schema_version": 1, "novel_id": nid, "display_title": nid, "primary_edition_id": "main", **lane_keys}
                if lifecycle is not None:
                    prof["lifecycle_status"] = lifecycle
                (nd / "NOVEL_PROFILE.json").write_text(json.dumps(prof, indent=2) + "\n", encoding="utf-8")
                master = {"schema_version": master_ver, "novel_id": nid, "updated_at": "2026-01-01T00:00:00Z", "terms": []}
                (nd / "MASTER_GLOSSARY.json").write_text(json.dumps(master, indent=2) + "\n", encoding="utf-8")
                (nd / "CANON_STYLE.md").write_text("# Style\n", encoding="utf-8")
                (nd / "DOMAIN_ERRORS_AND_LORE.md").write_text("# Lore\n", encoding="utf-8")
                return nd

            make_novel("N_ACTIVE_V1", 1, None, {"w3_lane": "agent_direct", "w3_adapter": "agent_direct"})
            make_novel("N_DONE", 1, "completed", {"w3_lane": "agent_direct", "w3_adapter": "agent_direct"})
            make_novel("N_ARCH", 1, "archived", {"w3_adapter": "tbl"})
            make_novel("OTHER", 2, "active", {})
            nv2 = make_novel("N_V2", 2, "active", {"default_w3_lane": "agent_direct", "default_w3_adapter": "agent_direct", "w3_lane": "x", "w3_adapter": "y", "no_ask_lane": True, "custom_keep": 42})

            bd_hist = _seed_batch_state(nv2, "C1_1", stage="CLOSED", completed="reader", extra={"w3_lane": "external_adapter", "w3_chunks": [{"chunk_id": "c1", "status": "assigned"}]})
            hist_before = (bd_hist / "BATCH_STATE.json").read_bytes()

            pu = integrity._scan_pending_upgrades(ws)
            self.assertEqual(pu["legacy_master_novels"], ["N_ACTIVE_V1"])
            cfg_novels = {r.get("novel_id") for r in pu["legacy_config"]}
            self.assertIn("N_ACTIVE_V1", cfg_novels)
            self.assertIn("N_V2", cfg_novels)
            self.assertNotIn("N_DONE", cfg_novels)
            self.assertNotIn("n_done", cfg_novels)
            self.assertNotIn("N_ARCH", cfg_novels)

            # Unmocked diagnose --json skips completed/archived in legacy_novels AND includes pending_upgrades
            import subprocess as _sp
            diag_run = _sp.run([sys.executable, "-X", "utf8", "-B", str(ws / "untw.py"), "diagnose", "--json"], cwd=ws, capture_output=True, encoding="utf-8", timeout=60)
            self.assertEqual(diag_run.returncode, 0, diag_run.stderr)
            diag_doc = json.loads(diag_run.stdout)
            self.assertEqual(diag_doc["legacy_novels"], ["N_ACTIVE_V1"])
            self.assertEqual(diag_doc["pending_upgrades"]["legacy_master_novels"], ["N_ACTIVE_V1"])

            # Invalid flag combinations fail closed with EXIT_USAGE
            with self.assertRaises(c.UNTWError) as ctx_bad1:
                batch.cmd_migrate_novel(ws, Namespace(novel="N_V2", patch_file="x.json", clean_config=True, include_user_prefs=False, dry_run=True, apply=False))
            self.assertEqual(ctx_bad1.exception.exit_code, c.EXIT_USAGE)
            with self.assertRaises(c.UNTWError) as ctx_bad2:
                batch.cmd_migrate_novel(ws, Namespace(novel="N_V2", patch_file=None, clean_config=False, include_user_prefs=True, dry_run=True, apply=False))
            self.assertEqual(ctx_bad2.exception.exit_code, c.EXIT_USAGE)

            prefs_before = prefs_path.read_bytes()
            prof_before = (nv2 / "NOVEL_PROFILE.json").read_bytes()
            prev = batch.cmd_migrate_novel(ws, Namespace(novel="N_V2", patch_file=None, clean_config=True, include_user_prefs=False, dry_run=True, apply=False))
            self.assertEqual(prev["status"], "PREVIEW")
            self.assertFalse(prev["written"])
            self.assertIn("skipped_user_prefs", prev)
            self.assertEqual((nv2 / "NOVEL_PROFILE.json").read_bytes(), prof_before)
            self.assertEqual(prefs_path.read_bytes(), prefs_before)

            applied = batch.cmd_migrate_novel(ws, Namespace(novel="N_V2", patch_file=None, clean_config=True, include_user_prefs=False, dry_run=False, apply=True))
            self.assertEqual(applied["status"], "CLEANED")
            self.assertTrue(applied["written"])
            self.assertEqual(prefs_path.read_bytes(), prefs_before)
            cleaned_prof = json.loads((nv2 / "NOVEL_PROFILE.json").read_text("utf-8"))
            self.assertEqual(cleaned_prof["custom_keep"], 42)
            for k in batch._RETIRED_CONFIG_KEYS:
                self.assertNotIn(k, cleaned_prof)
            self.assertTrue(Path(applied["backups"]["novel_profile"]).is_file())
            self.assertEqual((bd_hist / "BATCH_STATE.json").read_bytes(), hist_before)

            applied2 = batch.cmd_migrate_novel(ws, Namespace(novel="N_V2", patch_file=None, clean_config=True, include_user_prefs=True, dry_run=False, apply=True))
            self.assertEqual(applied2["status"], "CLEANED")
            self.assertTrue(Path(applied2["backups"]["user_preferences"]).is_file())
            new_prefs = json.loads(prefs_path.read_text("utf-8"))
            self.assertNotIn("default_w3_lane", new_prefs)
            self.assertNotIn("no_ask_lane", new_prefs)
            self.assertEqual(new_prefs["no_ask_qa"], False)
            self.assertEqual(new_prefs["novel_prefs"]["N_V2"], {"no_ask_qa": True})
            self.assertEqual(new_prefs["novel_prefs"]["OTHER"], {"default_w3_lane": "external_adapter", "no_ask_lane": True})
            self.assertEqual((bd_hist / "BATCH_STATE.json").read_bytes(), hist_before)

            # Global/orphan-only --clean-config --include-user-prefs (without --novel) cleans orphan without touching OTHER
            applied_orphan = batch.cmd_migrate_novel(ws, Namespace(novel=None, patch_file=None, clean_config=True, include_user_prefs=True, dry_run=False, apply=True))
            self.assertEqual(applied_orphan["status"], "CLEANED")
            self.assertEqual(applied_orphan["removed_orphan_novel_prefs"], {"ORPHAN_DELETED": ["default_w3_lane"]})
            after_orphan = json.loads(prefs_path.read_text("utf-8"))
            self.assertEqual(after_orphan["novel_prefs"]["ORPHAN_DELETED"], {})
            self.assertEqual(after_orphan["novel_prefs"]["OTHER"], {"default_w3_lane": "external_adapter", "no_ask_lane": True})

            # Hardlinked USER_PREFERENCES.json fails closed
            hl_prefs = Path(tmp) / "prefs_hardlink.json"
            os.link(prefs_path, hl_prefs)
            try:
                with self.assertRaises(c.UNTWError) as ctx_hl:
                    batch.cmd_migrate_novel(ws, Namespace(novel="N_V2", patch_file=None, clean_config=True, include_user_prefs=True, dry_run=True, apply=False))
                self.assertEqual(ctx_hl.exception.code, "UNSAFE_USER_PREFERENCES")
            finally:
                hl_prefs.unlink()

            # _workspace_upgrade preserves required w3_lanes.agent_direct even if only external_adapter was present
            ws_marker_p = ws / "core" / "WORKSPACE.json"
            m_doc = json.loads(ws_marker_p.read_text("utf-8"))
            m_doc["w3_lanes"] = {"external_adapter": ["tbl"]}
            ws_marker_p.write_text(json.dumps(m_doc, indent=2) + "\n", encoding="utf-8")
            _, _, upd_bytes, _ = integrity._workspace_upgrade(ws, "2.1.0")
            upd_doc = json.loads(upd_bytes.decode("utf-8"))
            self.assertIn("agent_direct", upd_doc["w3_lanes"])
            self.assertNotIn("external_adapter", upd_doc["w3_lanes"])

    def test_migrate_novel_busy_checks_for_open_and_closed_batches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            batch._dispatch([
                "--workspace", str(ws), "init-novel", "--novel", "nc_like",
                "--source-lang", "ja", "--target-lang", "en",
            ])
            nd = ws / "novels" / "nc_like"
            prof = json.loads((nd / "NOVEL_PROFILE.json").read_text("utf-8"))
            eid = prof["primary_edition_id"]
            (nd / "MASTER_GLOSSARY.json").write_text(json.dumps({"schema_version": 1, "novel_id": "nc_like", "terms": []}), encoding="utf-8")
            if (nd / "CAST_RELATIONS.json").exists():
                (nd / "CAST_RELATIONS.json").unlink()
            (nd / "CANON_STYLE.md").write_text("# Style\n", encoding="utf-8")
            (nd / "DOMAIN_ERRORS_AND_LORE.md").write_text("# Lore\n", encoding="utf-8")

            _seed_batch_state(nd, "C1_1", stage="CLOSED", completed="reader", w3_chunks=[{"chunk_id": "old", "status": "assigned"}], extra={"edition_id": eid})
            bd_open = _seed_batch_state(nd, "C2_2", stage="W2", w3_chunks=[], extra={"edition_id": eid})
            res = batch.cmd_migrate_novel(ws, Namespace(novel="nc_like", patch_file=None, clean_config=False, dry_run=True, apply=False))
            self.assertEqual(res["status"], "PREVIEW")

            w4_draft = bd_open / "staging" / "W4.txt"
            w4_draft.write_text("draft\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError):
                batch.cmd_migrate_novel(ws, Namespace(novel="nc_like", patch_file=None, clean_config=False, dry_run=True, apply=False))
            w4_draft.unlink()

            intent = nd / "history" / "intent_test.json"
            intent.write_text("{}", encoding="utf-8")
            with self.assertRaises(c.UNTWError):
                batch.cmd_migrate_novel(ws, Namespace(novel="nc_like", patch_file=None, clean_config=False, dry_run=True, apply=False))
            intent.unlink()

            st = json.loads((bd_open / "BATCH_STATE.json").read_text("utf-8"))
            st["w3_chunks"] = [{"chunk_id": "c1", "status": "assigned"}]
            (bd_open / "BATCH_STATE.json").write_text(json.dumps(st), encoding="utf-8")
            with self.assertRaises(c.UNTWError):
                batch.cmd_migrate_novel(ws, Namespace(novel="nc_like", patch_file=None, clean_config=False, dry_run=True, apply=False))

    def test_migrate_novel_terms_list_replacement_and_locks(self) -> None:
        base_senses = [
            {"sense_id": "s_proper", "meaning": "Silver Bell", "usage_type": "proper_noun"},
            {"sense_id": "s_ord", "meaning": "silver bell", "usage_type": "ordinary_word"},
        ]

        def _seed_v1(tmp_root: Path, *, with_sense_id_in_uses: bool = True):
            ws = _copy_ws(tmp_root)
            batch._dispatch([
                "--workspace", str(ws), "init-novel", "--novel", "mig_terms",
                "--source-lang", "zh", "--target-lang", "en",
            ])
            nd = ws / "novels" / "mig_terms"
            (nd / "staging").mkdir(parents=True, exist_ok=True)
            prof = json.loads((nd / "NOVEL_PROFILE.json").read_text("utf-8"))
            eid = prof["primary_edition_id"]
            if (nd / "CAST_RELATIONS.json").exists():
                (nd / "CAST_RELATIONS.json").unlink()
            uses_init = (
                [
                    {"edition_id": eid, "from_chapter": 1, "through_chapter": 4, "sense_id": "s_proper", "target": "Silver Bell"},
                    {"edition_id": eid, "from_chapter": 5, "through_chapter": 9, "sense_id": "s_ord", "target": "silver bell"},
                ]
                if with_sense_id_in_uses
                else [
                    {"edition_id": eid, "from_chapter": 1, "through_chapter": 4, "condition": "proper artifact", "target": "Silver Bell"},
                    {"edition_id": eid, "from_chapter": 5, "through_chapter": 9, "condition": "ordinary object", "target": "silver bell"},
                ]
            )
            master_v1 = {
                "schema_version": 1,
                "novel_id": "mig_terms",
                "terms": [
                    {
                        "canonical_id": "T_OPEN",
                        "source": "银铃",
                        "target": "Silver Bell",
                        "category": "object.artifact",
                        "decision_status": "branch_b_watchlist",
                        "scope": "contextual",
                        "usage_note": "Capitalized for the artifact, lowercase for an ordinary bell.",
                        "senses": list(base_senses),
                        "uses": list(uses_init),
                    },
                    {
                        "canonical_id": "T_TIER_LOCK",
                        "source": "青铃",
                        "target": "Azure Bell",
                        "category": "object.artifact",
                        "decision_status": "branch_b_watchlist",
                        "scope": "contextual",
                        "authority_tier": "ceo_locked",
                        "usage_note": "Locked via authority_tier.",
                        "senses": list(base_senses),
                        "uses": list(uses_init),
                    },
                    {
                        "canonical_id": "T_TARGET_LOCK",
                        "source": "金铃",
                        "target": "Gold Bell",
                        "category": "object.artifact",
                        "decision_status": "branch_b_watchlist",
                        "scope": "contextual",
                        "target_lock": "ceo_lock",
                        "usage_note": "Locked via target_lock.",
                        "senses": list(base_senses),
                        "uses": list(uses_init),
                    },
                ],
            }
            (nd / "MASTER_GLOSSARY.json").write_text(json.dumps(master_v1, ensure_ascii=False), encoding="utf-8")
            (nd / "CANON_STYLE.md").write_text("# Style\n", encoding="utf-8")
            (nd / "DOMAIN_ERRORS_AND_LORE.md").write_text("# Lore\n", encoding="utf-8")
            self.assertFalse((nd / "CAST_RELATIONS.json").exists())
            return ws, nd, eid, uses_init

        case_specs = [
            ("omit_unchanged", True, lambda eid, u: {"terms": [{"canonical_id": "T_OPEN", "voice": "formal"}]}),
            (
                "full_revised",
                True,
                lambda eid, u: {
                    "terms": [{
                        "canonical_id": "T_OPEN",
                        "senses": [
                            {"sense_id": "s_proper", "meaning": "Silver Bell relic", "usage_type": "proper_noun"},
                            {"sense_id": "s_ord", "meaning": "small silver bell", "usage_type": "ordinary_word"},
                        ],
                        "uses": [
                            {"edition_id": eid, "from_chapter": 1, "through_chapter": 6, "sense_id": "s_proper", "target": "Silver Bell"},
                            {"edition_id": eid, "from_chapter": 7, "through_chapter": 12, "sense_id": "s_ord", "target": "silver bell"},
                        ],
                    }]
                },
            ),
            ("partial_uses", True, lambda eid, u: {"terms": [{"canonical_id": "T_OPEN", "uses": [u[0]]}]}),
            ("partial_senses", False, lambda eid, u: {"terms": [{"canonical_id": "T_OPEN", "senses": [base_senses[0]]}]}),
            ("clear_uses", True, lambda eid, u: {"terms": [{"canonical_id": "T_OPEN", "uses": []}]}),
            ("clear_senses", False, lambda eid, u: {"terms": [{"canonical_id": "T_OPEN", "senses": []}]}),
            ("clear_both", True, lambda eid, u: {"terms": [{"canonical_id": "T_OPEN", "uses": [], "senses": []}]}),
        ]
        for label, with_sid, mk_patch in case_specs:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                ws, nd, eid, uses_init = _seed_v1(Path(tmp), with_sense_id_in_uses=with_sid)
                mp = nd / "MASTER_GLOSSARY.json"
                before_bytes = mp.read_bytes()
                v1_open = next(
                    t for t in json.loads(before_bytes.decode("utf-8"))["terms"]
                    if t["canonical_id"] == "T_OPEN"
                )
                patch_obj = mk_patch(eid, uses_init)
                patch_row = patch_obj["terms"][0]
                expected_uses = patch_row["uses"] if "uses" in patch_row else v1_open["uses"]
                expected_senses = patch_row["senses"] if "senses" in patch_row else v1_open["senses"]
                pf = nd / "staging" / "patch.json"
                pf.write_text(json.dumps(patch_obj, ensure_ascii=False), encoding="utf-8")

                prev = batch.cmd_migrate_novel(ws, Namespace(novel="mig_terms", patch_file=str(pf), clean_config=False, dry_run=True, apply=False))
                self.assertEqual(prev["status"], "PREVIEW")
                self.assertEqual(prev["issues"], [])
                self.assertFalse(prev["written"])
                self.assertEqual(mp.read_bytes(), before_bytes)
                self.assertFalse((nd / "CAST_RELATIONS.json").exists())

                applied = batch.cmd_migrate_novel(ws, Namespace(novel="mig_terms", patch_file=str(pf), clean_config=False, dry_run=False, apply=True))
                self.assertEqual(applied["status"], "REVIEW")
                self.assertTrue(applied["written"])
                self.assertTrue((nd / "CAST_RELATIONS.json").is_file())
                saved = json.loads(mp.read_text(encoding="utf-8"))
                self.assertEqual(saved["schema_version"], 2)
                by_id = {t["canonical_id"]: t for t in saved["terms"]}
                t_open = by_id["T_OPEN"]
                self.assertEqual(t_open.get("uses", []), expected_uses)
                self.assertEqual(t_open.get("senses", []), expected_senses)
                if label == "omit_unchanged":
                    self.assertEqual(t_open.get("voice"), "formal")
                if not expected_uses:
                    self.assertNotIn("uses", t_open)
                if not expected_senses:
                    self.assertNotIn("senses", t_open)
                self.assertTrue(by_id["T_TIER_LOCK"].get("locked"))
                self.assertTrue(by_id["T_TARGET_LOCK"].get("locked"))

        for cid in ("T_TIER_LOCK", "T_TARGET_LOCK"):
            for field, empty in (("uses", False), ("uses", True), ("senses", False), ("senses", True)):
                with self.subTest(locked_id=cid, field=field, empty=empty), tempfile.TemporaryDirectory() as tmp:
                    ws, nd, _eid, uses_init = _seed_v1(Path(tmp), with_sense_id_in_uses=True)
                    mp = nd / "MASTER_GLOSSARY.json"
                    before_bytes = mp.read_bytes()
                    val = [] if empty else (uses_init if field == "uses" else base_senses)
                    pf = nd / "staging" / "locked_patch.json"
                    pf.write_text(json.dumps({"terms": [{"canonical_id": cid, field: val}]}, ensure_ascii=False), encoding="utf-8")
                    with self.assertRaises(c.UNTWError) as ctx:
                        batch.cmd_migrate_novel(ws, Namespace(novel="mig_terms", patch_file=str(pf), clean_config=False, dry_run=False, apply=True))
                    self.assertIn("Locked", str(ctx.exception))
                    self.assertEqual(mp.read_bytes(), before_bytes)
                    self.assertFalse((nd / "CAST_RELATIONS.json").exists())
                    self.assertEqual(list((nd / "history").glob("migration_v1_*.zip")), [])

    def test_close_staging_cleanup_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            nd = ws / "novels" / "CLOSE_DEMO"
            (nd / "history").mkdir(parents=True, exist_ok=True)
            (nd / "staging").mkdir(parents=True, exist_ok=True)
            novel_stage_keep = nd / "staging" / "read_part_1.md"
            novel_stage_keep.write_text("novel level untouched\n", encoding="utf-8")
            prof = {
                "schema_version": 1, "novel_id": "CLOSE_DEMO", "display_title": "Close Demo",
                "primary_edition_id": "main",
                "editions": [{"edition_id": "main", "label": "Main", "role": "primary"}],
                "source_lang": "en", "target_lang": "en",
                "chapter_heading_regex": r"^Chapter\s+(\d+)", "source_eol": "LF",
                "trailing_eol": True, "blank_line_policy": "single_blank_between_paragraphs",
            }
            (nd / "NOVEL_PROFILE.json").write_text(json.dumps(prof), encoding="utf-8")

            raw0_bytes = b"Chapter 1\nBody text\n"
            raw0_sha = _sha_bytes(raw0_bytes)
            chunk_bytes = b"Chapter 1\nTranslated\n"
            chunk_sha = _sha_bytes(chunk_bytes)

            bd = _seed_batch_state(nd, "C1_1", stage="W4", w3_chunks=[{
                "chunk_id": "c1", "status": "validated",
                "output_relpath": "staging/w3_chunks/c1_abc/translation.txt",
                "output_sha256": chunk_sha,
            }], extra={"raw0_origin": "w3_direct", "w3_merged_sha": raw0_sha})
            (bd / "Reader_CURRENT.txt").write_bytes(raw0_bytes)
            (bd / "RAW0.txt").write_bytes(raw0_bytes)
            (bd / "deliveries" / "read_part_1.md").write_text("delivery untouched\n", encoding="utf-8")

            bd_other = _seed_batch_state(nd, "C2_2", stage="W4")
            other_part = bd_other / "staging" / "read_part_1.md"
            other_part.write_text("sibling untouched\n", encoding="utf-8")

            st_dir = bd / "staging"
            del_files = {
                st_dir / f"merged_{raw0_sha[:16]}.txt": raw0_bytes,
                st_dir / "sem_01" / "read_part_1.md": b"sem part\n",
                st_dir / "sem_01" / "window.json": b"{}",
                st_dir / "pkg_01" / "independent.json": b"{}",
                st_dir / "pkg_01" / "scan_radar.jsonl": b"{}\n",
                st_dir / "w3_chunks" / ("brief_" + "a" * 16 + ".md"): b"brief\n",
                st_dir / "w3_chunks" / "c1_abc" / "input.md": b"input\n",
                st_dir / "w3_chunks" / "c1_abc" / "read_part_1.md": b"rp\n",
                st_dir / "w3_chunks" / "c1_abc" / "translation.txt": chunk_bytes,
            }
            keep_files = {
                st_dir / f"merged_{'b' * 16}.txt": b"wrong sha\n",
                st_dir / "sem_01" / "deep" / "my_handoff_notes.md": b"keep handoff\n",
                st_dir / "sample_guidance_v1.md": b"keep sample\n",
                st_dir / "W1_NOTES.md": b"keep w1\n",
                st_dir / "w3_newterms_merged.json": b"{}",
                st_dir / "open_questions.md": b"keep q\n",
                st_dir / "w4_diff_report.md": b"keep report\n",
                st_dir / "user_unknown.txt": b"keep unknown\n",
                st_dir / "pkg_01" / "desktop.ini": b"[.ShellClassInfo]\n",
                st_dir / "w3_chunks" / "c1_abc" / "custom.txt": b"keep custom\n",
                st_dir / "w4_radar_decisions.jsonl": b'{"decision":"keep"}\n',
                st_dir / "interrupted_abc123" / "read_part_1.md": b"recovery archive\n",
            }
            for fp, data in (del_files | keep_files).items():
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(data)

            hl_target = Path(tmp) / "outside_target.txt"
            hl_target.write_bytes(b"hardlink target\n")
            hl_path = st_dir / "read_part_99.md"
            os.link(hl_target, hl_path)

            bd_draft = _seed_batch_state(nd, "C3_3", stage="W4")
            dp = bd_draft / "staging" / "read_part_1.md"
            dp.write_text("keep on draft\n", encoding="utf-8")
            dr = batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C3_3", completed="draft", keep_staging=False))
            self.assertEqual(dr["staging_cleaned_files"], 0)
            self.assertTrue(dp.is_file())

            bd_keep = _seed_batch_state(nd, "C4_4", stage="W4")
            (bd_keep / "Reader_CURRENT.txt").write_bytes(raw0_bytes)
            kp = bd_keep / "staging" / "read_part_1.md"
            kp.write_text("keep flag\n", encoding="utf-8")
            kr = batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C4_4", completed="reader", keep_staging=True))
            self.assertEqual(kr["staging_cleaned_files"], 0)
            self.assertTrue(kp.is_file())

            w4_tmp = st_dir / "W4.txt"
            w4_tmp.write_text("pending\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError):
                batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C1_1", completed="reader", keep_staging=False))
            self.assertTrue(all(fp.is_file() for fp in del_files))
            w4_tmp.unlink()

            real_unlink = Path.unlink
            locked_file = st_dir / "pkg_01" / "independent.json"
            def flaky_unlink(self_p: Path, *a, **kw):
                if self_p == locked_file:
                    raise PermissionError("locked")
                return real_unlink(self_p, *a, **kw)

            with mock.patch.object(Path, "unlink", flaky_unlink):
                res = batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C1_1", completed="reader", keep_staging=False))

            expected_cleaned = {fp: data for fp, data in del_files.items() if fp != locked_file}
            self.assertEqual(res["closed"], "reader")
            self.assertEqual(res["staging_cleaned_files"], len(expected_cleaned))
            self.assertEqual(res["staging_cleaned_bytes"], sum(len(v) for v in expected_cleaned.values()))
            self.assertTrue(res.get("staging_cleanup_skipped"))
            self.assertTrue(locked_file.is_file())
            self.assertTrue(hl_path.is_file())
            self.assertTrue(all(not fp.exists() for fp in expected_cleaned))
            self.assertTrue(all(fp.read_bytes() == data for fp, data in keep_files.items()))
            self.assertTrue((st_dir / "pkg_01").is_dir())
            self.assertTrue(novel_stage_keep.is_file())
            self.assertTrue((bd / "deliveries" / "read_part_1.md").is_file())
            self.assertTrue(other_part.is_file())
            prof_after = json.loads((nd / "NOVEL_PROFILE.json").read_text("utf-8"))
            self.assertNotIn("lifecycle_status", prof_after)

            later = st_dir / "read_part_77.md"
            later.write_text("do not delete on repeat close\n", encoding="utf-8")
            rep = batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C1_1", completed="reader", keep_staging=False))
            self.assertEqual(rep["staging_cleaned_files"], 0)
            self.assertEqual(rep["staging_cleaned_bytes"], 0)
            self.assertTrue(later.is_file())

            # Legacy CLOSED batch missing "completed" must NOT retroactively clean staging
            bd_leg = _seed_batch_state(nd, "C5_5", stage="CLOSED", completed=None)
            (bd_leg / "Reader_CURRENT.txt").write_bytes(raw0_bytes)
            leg_part = bd_leg / "staging" / "read_part_1.md"
            leg_part.write_text("legacy closed keep\n", encoding="utf-8")
            leg_state_before = (bd_leg / "BATCH_STATE.json").read_bytes()
            leg_res = batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C5_5", completed="reader", keep_staging=False))
            self.assertEqual(leg_res["staging_cleaned_files"], 0)
            self.assertTrue(leg_part.is_file())
            self.assertEqual((bd_leg / "BATCH_STATE.json").read_bytes(), leg_state_before)

            # Unmerged / manual-origin w3_chunks translation.txt must NOT be deleted on close
            bd_man = _seed_batch_state(nd, "C6_6", stage="W4", w3_chunks=[{
                "chunk_id": "c1", "status": "validated",
                "output_relpath": "staging/w3_chunks/c1_abc/translation.txt",
                "output_sha256": chunk_sha,
            }], extra={"raw0_origin": "manual"})
            (bd_man / "Reader_CURRENT.txt").write_bytes(raw0_bytes)
            (bd_man / "RAW0.txt").write_bytes(raw0_bytes)
            man_chunk = bd_man / "staging" / "w3_chunks" / "c1_abc" / "translation.txt"
            man_chunk.parent.mkdir(parents=True, exist_ok=True)
            man_chunk.write_bytes(chunk_bytes)
            batch.cmd_close(ws, Namespace(novel="CLOSE_DEMO", batch="C6_6", completed="reader", keep_staging=False))
            self.assertTrue(man_chunk.is_file())


class TestCompatibility217(unittest.TestCase):
    def test_no_notes_needed(self):
        from core.workflow.helpers import review
        from pathlib import Path
        w=Path(__file__).resolve().parents[1]
        d=w.parent if w.parent.name!="core" else w.parent.parent
        self.assertIn("2.1.12",(d/"UPGRADE.md").read_text("utf8"))
        text=review.diff_report([dict(chapter_id=2,before_line=2,after_line=2,before="Old",after="New")],[1,2])
        for word in ("C1","C2","Old","New"):
            self.assertIn(word,text)


class TestFoundationGen219(unittest.TestCase):
    @staticmethod
    def _seed_novel(
        ws: Path,
        nid: str,
        *,
        master_ver: int = 2,
        profile_ver: int = 2,
        display_title: str | None = None,
        foundation_gen: object = ...,
        lifecycle_status: str | None = "active",
        with_cast: bool = True,
        primary_genre: str | None = "generic_prose",
        corrupt_profile: bool = False,
    ) -> Path:
        nd = ws / "novels" / nid
        (nd / "history").mkdir(parents=True, exist_ok=True)
        if corrupt_profile:
            (nd / "NOVEL_PROFILE.json").write_text("{corrupt json", encoding="utf-8")
        else:
            prof: dict = json.loads((ws / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            prof["schema_version"] = profile_ver
            prof["novel_id"] = nid
            prof["display_title"] = display_title or nid
            if profile_ver == 1:
                prof.update({"qa_mode": "full_mode", "review_scope": "all", "post_w4_mode": "full_w5_w6"})
            if primary_genre is not None:
                prof["primary_genre"] = primary_genre
            if lifecycle_status is not None:
                prof["lifecycle_status"] = lifecycle_status
            if foundation_gen is not ...:
                prof["foundation_gen"] = foundation_gen
            (nd / "NOVEL_PROFILE.json").write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        master = {"schema_version": master_ver, "novel_id": nid, "updated_at": "2026-01-01T00:00:00Z", "terms": []}
        (nd / "MASTER_GLOSSARY.json").write_text(json.dumps(master, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if with_cast:
            (nd / "CAST_RELATIONS.json").write_text(
                json.dumps({"schema_version": 1, "novel_id": nid, "relations": []}, indent=2) + "\n",
                encoding="utf-8",
            )
        (nd / "CANON_STYLE.md").write_text("# Style\n", encoding="utf-8")
        (nd / "DOMAIN_ERRORS_AND_LORE.md").write_text("# Lore\n", encoding="utf-8")
        return nd

    def test_foundation_gen_schema_template_init_and_rollback(self) -> None:
        from core.workflow.tests import validate_schemas as vs

        tpl = json.loads((REPO_ROOT / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
        self.assertNotIn("foundation_gen", tpl)

        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            batch._dispatch([
                "--workspace", str(ws), "init-novel",
                "--novel", "FRESH_INIT", "--title", "Fresh Init",
                "--source-lang", "ja", "--target-lang", "en", "--primary-genre", "generic_prose",
            ])
            init_prof = json.loads((ws / "novels" / "FRESH_INIT" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            self.assertNotIn("foundation_gen", init_prof)

            # apply_legacy_defaults must never auto-stamp foundation_gen
            legacy_copy = json.loads(json.dumps(init_prof))
            legacy_copy["schema_version"] = 1
            legacy_copy.update({"qa_mode": "full_mode", "review_scope": "all", "post_w4_mode": "full_w5_w6"})
            migrated_defaults = vs.apply_legacy_defaults("NOVEL_PROFILE", legacy_copy)
            self.assertNotIn("foundation_gen", migrated_defaults)

            for sv, schema_name in ((1, "NOVEL_PROFILE"), (2, "NOVEL_PROFILE.v2")):
                schema = vs.load_schema(schema_name)
                base = json.loads(json.dumps(legacy_copy if sv == 1 else init_prof))
                self.assertEqual(vs.validate_against_schema(base, schema), [])
                for valid_val in (1, 5):
                    doc = dict(base, foundation_gen=valid_val)
                    self.assertEqual(vs.validate_against_schema(doc, schema), [], f"sv={sv} val={valid_val}")
                for bad_val in (True, False, 0, -1, 1.5, "1", None):
                    doc = dict(base, foundation_gen=bad_val)
                    errs = vs.validate_against_schema(doc, schema)
                    self.assertTrue(errs, f"Expected error for sv={sv} foundation_gen={bad_val!r}")

            # Copy-based rollback: removing only foundation_gen preserves other edits and validates clean
            stamped = dict(init_prof, foundation_gen=1, notes="kept note")
            schema_v2 = vs.load_schema("NOVEL_PROFILE.v2")
            self.assertEqual(vs.validate_against_schema(stamped, schema_v2), [])
            rolled_copy = dict(stamped)
            rolled_copy.pop("foundation_gen", None)
            self.assertEqual(rolled_copy["notes"], "kept note")
            self.assertEqual(vs.validate_against_schema(rolled_copy, schema_v2), [])

    def test_scanner_in_process_with_patched_target_gen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            self._seed_novel(ws, "P1_M2", profile_ver=1, master_ver=2)
            self._seed_novel(ws, "P2_M2", profile_ver=2, master_ver=2)
            self._seed_novel(ws, "GEN_1", foundation_gen=1)
            self._seed_novel(ws, "GEN_2", foundation_gen=2)
            self._seed_novel(ws, "GEN_3", foundation_gen=3)

            with mock.patch.object(c, "PROJECT_FOUNDATION_GEN", 2):
                pu = integrity._scan_pending_upgrades(ws)
            self.assertEqual(pu["current_foundation_gen"], 2)
            by_id = {r["novel_id"]: r for r in pu["foundation_review_novels"]}
            self.assertEqual(by_id["P1_M2"]["status"], "untracked")
            self.assertIsNone(by_id["P1_M2"]["foundation_gen"])
            self.assertEqual(by_id["P2_M2"]["status"], "untracked")
            self.assertEqual(by_id["GEN_1"]["status"], "outdated")
            self.assertEqual(by_id["GEN_1"]["foundation_gen"], 1)
            self.assertNotIn("GEN_2", by_id)
            self.assertEqual(by_id["GEN_3"]["status"], "ahead_of_core")
            self.assertEqual(by_id["GEN_3"]["foundation_gen"], 3)

    def test_launcher_diagnose_contract_edge_cases_shared_read_and_fallback(self) -> None:
        import contextlib
        import io
        import subprocess as _sp
        import untw as untw_cli

        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            self._seed_novel(ws, "N_CURRENT", foundation_gen=1)
            nd_un = self._seed_novel(ws, "N_UNTRACKED", display_title="Shared Title")
            _seed_batch_state(nd_un, "C1_10", stage="CLOSED", completed="reader")
            _seed_batch_state(nd_un, "C11_20", stage="W3", completed=None)
            (nd_un / "batches" / "Desktop.ini").write_text("[.ShellClassInfo]\n", encoding="utf-8")

            self._seed_novel(ws, "N_DUP_TITLE", display_title="Shared Title", foundation_gen=2)
            self._seed_novel(ws, "N_BAD_GEN", foundation_gen=True)
            self._seed_novel(ws, "N_NO_CAST", foundation_gen=1, with_cast=False)

            for nid in ("N_RETIRED", "N_RETIRED_BAD"):
                path = self._seed_novel(ws, nid) / "NOVEL_PROFILE.json"
                profile = dict(json.loads(path.read_text("utf8")), w3_lane="external_tbl")
                if nid == "N_RETIRED_BAD":
                    del profile["display_title"]
                path.write_text(json.dumps(profile), encoding="utf8")
            path = self._seed_novel(ws, "N_DUP_ID", foundation_gen=1) / "MASTER_GLOSSARY.json"
            term = dict(canonical_id="T1", source="One", target="Uno", category="entity.object",
                        decision_status="branch_b_watchlist", usage_note="Name in this scene")
            path.write_text(json.dumps(dict(json.loads(path.read_text("utf8")), terms=[term, term])), encoding="utf8")

            nd_bb = self._seed_novel(ws, "N_BAD_BATCH")
            b_corrupt = nd_bb / "batches" / "C1_5"
            b_corrupt.mkdir(parents=True, exist_ok=True)
            (b_corrupt / "BATCH_STATE.json").write_text("{bad", encoding="utf-8")
            (nd_bb / "batches" / "C6_10").mkdir(parents=True, exist_ok=True)
            b_hl = _seed_batch_state(nd_bb, "C11_12", stage="CLOSED", completed="reader")
            hl_alias = nd_bb / "batches" / "hardlink_outside.json"
            os.link(b_hl / "BATCH_STATE.json", hl_alias)
            b_noid = nd_bb / "batches" / "C13_14"
            b_noid.mkdir(parents=True, exist_ok=True)
            (b_noid / "BATCH_STATE.json").write_text(json.dumps({"novel_id": "N_BAD_BATCH", "stage": "CLOSED"}), encoding="utf-8")
            b_badstage = nd_bb / "batches" / "C15_16"
            b_badstage.mkdir(parents=True, exist_ok=True)
            (b_badstage / "BATCH_STATE.json").write_text(json.dumps({"novel_id": "N_BAD_BATCH", "batch_id": "C15_16", "stage": "W3 "}), encoding="utf-8")

            nd_cc1 = self._seed_novel(ws, "N_CORRUPT_CAST_UNTRACKED")
            (nd_cc1 / "CAST_RELATIONS.json").write_text("{corrupt cast", encoding="utf-8")
            nd_cc2 = self._seed_novel(ws, "N_CORRUPT_CAST_STAMPED", foundation_gen=1)
            (nd_cc2 / "CAST_RELATIONS.json").write_text("{corrupt cast", encoding="utf-8")

            nd_wrong_done = self._seed_novel(ws, "N_WRONG_ID_DONE", lifecycle_status="completed")
            wd_prof = json.loads((nd_wrong_done / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            wd_prof["novel_id"] = "OTHER_BOOK"
            (nd_wrong_done / "NOVEL_PROFILE.json").write_text(json.dumps(wd_prof, indent=2) + "\n", encoding="utf-8")

            nd_bool_ver = self._seed_novel(ws, "N_BOOL_VER", with_cast=False)
            (nd_bool_ver / "MASTER_GLOSSARY.json").write_text(
                json.dumps({"schema_version": True, "novel_id": "N_BOOL_VER", "terms": []}) + "\n",
                encoding="utf-8",
            )

            # Invalid Master v2 structures with valid CAST (must NOT crash cast_issues with KeyError/TypeError)
            nd_m_noterms = self._seed_novel(ws, "N_MASTER_NO_TERMS", foundation_gen=1)
            (nd_m_noterms / "MASTER_GLOSSARY.json").write_text(
                json.dumps({"schema_version": 2, "novel_id": "N_MASTER_NO_TERMS", "updated_at": "2026-01-01T00:00:00Z"}) + "\n",
                encoding="utf-8",
            )
            nd_m_nullterms = self._seed_novel(ws, "N_MASTER_NULL_TERMS", foundation_gen=1)
            (nd_m_nullterms / "MASTER_GLOSSARY.json").write_text(
                json.dumps({"schema_version": 2, "novel_id": "N_MASTER_NULL_TERMS", "updated_at": "2026-01-01T00:00:00Z", "terms": None}) + "\n",
                encoding="utf-8",
            )
            nd_m_nocid = self._seed_novel(ws, "N_MASTER_NO_CID", foundation_gen=1)
            (nd_m_nocid / "MASTER_GLOSSARY.json").write_text(
                json.dumps({"schema_version": 2, "novel_id": "N_MASTER_NO_CID", "updated_at": "2026-01-01T00:00:00Z", "terms": [{"source": "a", "target": "b"}]}) + "\n",
                encoding="utf-8",
            )

            # Invalid Profile schemas with foundation_gen=1 (must NOT return OK or empty foundation_review_novels)
            nd_p_notitle = self._seed_novel(ws, "N_PROF_NO_TITLE", foundation_gen=1)
            p_notitle = json.loads((nd_p_notitle / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            p_notitle.pop("display_title", None)
            (nd_p_notitle / "NOVEL_PROFILE.json").write_text(json.dumps(p_notitle, indent=2) + "\n", encoding="utf-8")

            nd_p_baded = self._seed_novel(ws, "N_PROF_BAD_EDITION", foundation_gen=1)
            p_baded = json.loads((nd_p_baded / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            p_baded["editions"][0]["edition_id"] = "bad id!"
            (nd_p_baded / "NOVEL_PROFILE.json").write_text(json.dumps(p_baded, indent=2) + "\n", encoding="utf-8")

            nd_p_badsv = self._seed_novel(ws, "N_PROF_BAD_SV", foundation_gen=1)
            p_badsv = json.loads((nd_p_badsv / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            p_badsv["schema_version"] = 99
            (nd_p_badsv / "NOVEL_PROFILE.json").write_text(json.dumps(p_badsv, indent=2) + "\n", encoding="utf-8")

            self._seed_novel(ws, "N_V1_CLEAN", master_ver=1, profile_ver=1, with_cast=False)
            self._seed_novel(ws, "N_V1_WITH_GEN", master_ver=1, profile_ver=1, foundation_gen=1, with_cast=False)
            self._seed_novel(ws, "N_CORRUPT_PROF", corrupt_profile=True)
            self._seed_novel(ws, "N_DONE", foundation_gen=1, lifecycle_status="completed")

            run = _sp.run(
                [sys.executable, "-X", "utf8", "-B", str(ws / "untw.py"), "diagnose", "--json"],
                cwd=ws,
                capture_output=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            doc = json.loads(run.stdout)
            pu = doc["pending_upgrades"]
            self.assertEqual(pu["current_foundation_gen"], 1)
            self.assertEqual(pu["legacy_master_novels"], ["N_V1_CLEAN", "N_V1_WITH_GEN"])
            rev = {r["novel_id"]: r for r in pu["foundation_review_novels"]}
            self.assertNotIn("N_CURRENT", rev)
            self.assertNotIn("N_V1_CLEAN", rev)
            self.assertNotIn("N_DONE", rev)

            self.assertEqual(rev["N_UNTRACKED"]["status"], "untracked")
            self.assertEqual(rev["N_UNTRACKED"]["display_title"], "Shared Title")
            self.assertEqual(rev["N_UNTRACKED"]["open_batches"], ["C11_20:W3"])
            self.assertNotIn("unreadable_batch_state", rev["N_UNTRACKED"]["reasons"])

            self.assertEqual(rev["N_DUP_TITLE"]["status"], "ahead_of_core")
            self.assertEqual(rev["N_DUP_TITLE"]["foundation_gen"], 2)
            self.assertEqual(rev["N_DUP_TITLE"]["display_title"], "Shared Title")

            self.assertEqual(rev["N_BAD_GEN"]["status"], "unverified")
            self.assertIsNone(rev["N_BAD_GEN"]["foundation_gen"])
            self.assertIn("invalid_foundation_gen", rev["N_BAD_GEN"]["reasons"])

            self.assertEqual(rev["N_NO_CAST"]["status"], "unverified")
            self.assertIn("missing_cast", rev["N_NO_CAST"]["reasons"])

            self.assertEqual(rev["N_BAD_BATCH"]["status"], "untracked")
            self.assertIn("C1_5:UNKNOWN", rev["N_BAD_BATCH"]["open_batches"])
            self.assertIn("C6_10:UNKNOWN", rev["N_BAD_BATCH"]["open_batches"])
            self.assertIn("C11_12:UNKNOWN", rev["N_BAD_BATCH"]["open_batches"])
            self.assertIn("C13_14:UNKNOWN", rev["N_BAD_BATCH"]["open_batches"])
            self.assertIn("C15_16:UNKNOWN", rev["N_BAD_BATCH"]["open_batches"])
            self.assertIn("unreadable_batch_state", rev["N_BAD_BATCH"]["reasons"])

            # Corrupt CAST JSON -> unverified (both untracked and stamped foundation_gen=1), also standalone scanner
            for cc_id in ("N_CORRUPT_CAST_UNTRACKED", "N_CORRUPT_CAST_STAMPED"):
                self.assertEqual(rev[cc_id]["status"], "unverified")
                self.assertIn("invalid_cast", rev[cc_id]["reasons"])
            sa_rev = {r["novel_id"]: r for r in integrity._scan_pending_upgrades(ws)["foundation_review_novels"]}
            self.assertEqual(rev, sa_rev)
            self.assertEqual(rev["N_RETIRED"]["status"], "untracked")
            self.assertIn("N_RETIRED", {entry.get("novel_id") for entry in pu["legacy_config"]})
            self.assertEqual(rev["N_RETIRED_BAD"]["reasons"], ["unreadable_profile"])
            self.assertEqual(rev["N_DUP_ID"]["reasons"], ["unreadable_master"])
            self.assertTrue(any("N_DUP_ID/" in i and "duplicate ID" in i for i in doc["issues"]))
            for cc_id in ("N_CORRUPT_CAST_UNTRACKED", "N_CORRUPT_CAST_STAMPED"):
                self.assertEqual(sa_rev[cc_id]["status"], "unverified")
                self.assertIn("invalid_cast", sa_rev[cc_id]["reasons"])

            # Misplaced Profile with completed status must NOT be hidden; bool schema_version must NOT match v1
            self.assertEqual(rev["N_WRONG_ID_DONE"]["status"], "unverified")
            self.assertIn("novel_id_mismatch", rev["N_WRONG_ID_DONE"]["reasons"])
            self.assertIn("CHECK_NOVEL_AUTHORITY:N_WRONG_ID_DONE", doc["issues"])
            self.assertEqual(rev["N_BOOL_VER"]["status"], "unverified")
            self.assertIn("unreadable_master", rev["N_BOOL_VER"]["reasons"])
            self.assertNotIn("N_BOOL_VER", pu["legacy_master_novels"])
            self.assertNotIn("N_BOOL_VER", doc["legacy_novels"])

            self.assertEqual(rev["N_V1_WITH_GEN"]["status"], "unverified")
            self.assertIn("v1_with_foundation_gen", rev["N_V1_WITH_GEN"]["reasons"])

            self.assertEqual(rev["N_CORRUPT_PROF"]["status"], "unverified")
            self.assertIn("unreadable_profile", rev["N_CORRUPT_PROF"]["reasons"])

            # Invalid Master v2 structures: no KeyError/TypeError crash, flagged WARN + unverified/unreadable_master
            for mid in ("N_MASTER_NO_TERMS", "N_MASTER_NULL_TERMS", "N_MASTER_NO_CID"):
                self.assertEqual(rev[mid]["status"], "unverified", mid)
                self.assertIn("unreadable_master", rev[mid]["reasons"], mid)
                self.assertNotIn("invalid_cast", rev[mid]["reasons"], mid)
                self.assertTrue(any(i.startswith(f"INVALID_TIER2:{mid}/") for i in doc["issues"]), mid)
                self.assertEqual(sa_rev[mid]["status"], "unverified", mid)
                self.assertIn("unreadable_master", sa_rev[mid]["reasons"], mid)

            # Invalid Profile schemas with foundation_gen=1: scoped diagnose MUST NOT be OK and review MUST NOT be empty
            for pid in ("N_PROF_NO_TITLE", "N_PROF_BAD_EDITION", "N_PROF_BAD_SV"):
                self.assertEqual(rev[pid]["status"], "unverified", pid)
                self.assertIn("unreadable_profile", rev[pid]["reasons"], pid)
                self.assertEqual(sa_rev[pid]["status"], "unverified", pid)
                self.assertIn("unreadable_profile", sa_rev[pid]["reasons"], pid)
                sc_run = _sp.run(
                    [sys.executable, "-X", "utf8", "-B", str(ws / "untw.py"), "diagnose", "--novel", pid, "--json"],
                    cwd=ws,
                    capture_output=True,
                    encoding="utf-8",
                    timeout=60,
                )
                self.assertEqual(sc_run.returncode, 0, sc_run.stderr)
                sc_doc = json.loads(sc_run.stdout)
                self.assertEqual(sc_doc["status"], "WARN", pid)
                self.assertTrue(sc_doc["issues"], pid)
                self.assertEqual(len(sc_doc["pending_upgrades"]["foundation_review_novels"]), 1, pid)
                self.assertEqual(sc_doc["pending_upgrades"]["foundation_review_novels"][0]["status"], "unverified", pid)

            # Clean stamped novel returns status=OK with empty foundation_review_novels
            ok_run = _sp.run(
                [sys.executable, "-X", "utf8", "-B", str(ws / "untw.py"), "diagnose", "--novel", "N_CURRENT", "--json"],
                cwd=ws,
                capture_output=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(ok_run.returncode, 0, ok_run.stderr)
            ok_doc = json.loads(ok_run.stdout)
            self.assertEqual(ok_doc["status"], "OK")
            self.assertEqual(ok_doc["pending_upgrades"]["foundation_review_novels"], [])

            novels_by_id = {n["novel_id"]: n for n in doc["novels"]}
            self.assertEqual(novels_by_id["N_CURRENT"]["master_version"], 2)
            self.assertEqual(novels_by_id["N_CURRENT"]["foundation_gen"], 1)
            self.assertEqual(novels_by_id["N_CURRENT"]["lifecycle_status"], "active")
            self.assertIsNone(novels_by_id["N_BAD_GEN"]["foundation_gen"])

            # Scoped diagnose --novel N_DONE exposes foundation_gen & lifecycle_status even when completed
            done_run = _sp.run(
                [sys.executable, "-X", "utf8", "-B", str(ws / "untw.py"), "diagnose", "--novel", "N_DONE", "--json"],
                cwd=ws,
                capture_output=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(done_run.returncode, 0, done_run.stderr)
            done_doc = json.loads(done_run.stdout)
            self.assertEqual(len(done_doc["novels"]), 1)
            self.assertEqual(done_doc["novels"][0]["master_version"], 2)
            self.assertEqual(done_doc["novels"][0]["foundation_gen"], 1)
            self.assertEqual(done_doc["novels"][0]["lifecycle_status"], "completed")
            self.assertEqual(done_doc["pending_upgrades"]["foundation_review_novels"], [])

            # Shared read proof on full schema-valid init-novel book (each file and schema once)
            batch._dispatch([
                "--workspace", str(ws), "init-novel",
                "--novel", "REAL_SCHEMA_BOOK", "--title", "Real Schema",
                "--source-lang", "ja", "--target-lang", "en", "--primary-genre", "generic_prose",
            ])
            from core.workflow.helpers import terms
            read_counts: dict[str, int] = {}
            orig_read = Path.read_bytes

            def _counting_read(path: Path):
                key = f"{path.parent.name}/{path.name}"
                read_counts[key] = read_counts.get(key, 0) + 1
                return orig_read(path)

            buf = io.StringIO()
            with mock.patch.object(Path, "read_bytes", _counting_read), \
                 mock.patch.object(terms, "_schema_errors", wraps=terms._schema_errors) as checks, \
                 contextlib.redirect_stdout(buf):
                untw_cli._run_diagnose(["--workspace", str(ws), "--novel", "REAL_SCHEMA_BOOK", "--json"], None)
            self.assertCountEqual([call.args[1] for call in checks.call_args_list], ["MASTER_GLOSSARY", "CAST_RELATIONS"])
            self.assertEqual(read_counts.get("REAL_SCHEMA_BOOK/NOVEL_PROFILE.json"), 1)
            self.assertEqual(read_counts.get("REAL_SCHEMA_BOOK/MASTER_GLOSSARY.json"), 1)
            self.assertEqual(read_counts.get("REAL_SCHEMA_BOOK/CAST_RELATIONS.json"), 1)

            # Fallback proof: scanner failure sets current_foundation_gen=None + PENDING_UPGRADES_SCAN_UNAVAILABLE
            buf2 = io.StringIO()
            with mock.patch.object(integrity, "_scan_pending_upgrades", side_effect=RuntimeError("scan down")), \
                 contextlib.redirect_stdout(buf2):
                untw_cli._run_diagnose(["--workspace", str(ws), "--novel", "N_CURRENT", "--json"], None)
            fb_doc = json.loads(buf2.getvalue())
            self.assertIsNone(fb_doc["pending_upgrades"]["current_foundation_gen"])
            self.assertEqual(fb_doc["pending_upgrades"]["foundation_review_novels"], [])
            self.assertIn("PENDING_UPGRADES_SCAN_UNAVAILABLE", fb_doc["issues"])

    def test_post_check_lazy_fallback_and_noop_foundation_review(self) -> None:
        import subprocess as _sp

        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp))
            _reseal_ws(ws, rules_version=31)
            self._seed_novel(ws, "N_UNTRACKED")
            ver = json.loads(
                _sp.check_output(
                    [sys.executable, "-X", "utf8", "-B", str(ws / "untw.py"), "diagnose", "--json"],
                    cwd=ws,
                    encoding="utf-8",
                )
            )["untw_version"]

            # 1. Lazy fallback: _scan_pending_upgrades is NOT called when new launcher diagnose returns pending_upgrades
            with mock.patch.object(integrity, "_scan_pending_upgrades", wraps=integrity._scan_pending_upgrades) as spy:
                pc = integrity._post_check(ws, ver)
            self.assertEqual(spy.call_count, 0)
            self.assertEqual(pc["pending_upgrades"]["current_foundation_gen"], 1)
            self.assertEqual([r["novel_id"] for r in pc["pending_upgrades"]["foundation_review_novels"]], ["N_UNTRACKED"])

            # 2. Fallback runs once when diagnose omits pending_upgrades (older launcher simulation)
            fake_ver = mock.Mock(returncode=0, stdout=f"untw {ver}\n")
            fake_diag = mock.Mock(
                returncode=0,
                stdout=json.dumps({
                    "status": "OK",
                    "untw_version": ver,
                    "workspace_root": str(ws),
                    "workspace_valid": True,
                    "operation": "untw.diagnose",
                    "novels": [],
                    "issues": [],
                    "legacy_novels": [],
                }),
            )
            with mock.patch("subprocess.run", side_effect=[fake_ver, fake_diag]), \
                 mock.patch.object(integrity, "_scan_pending_upgrades", wraps=integrity._scan_pending_upgrades) as spy2:
                pc2 = integrity._post_check(ws, ver)
            self.assertEqual(spy2.call_count, 1)
            self.assertEqual([r["novel_id"] for r in pc2["pending_upgrades"]["foundation_review_novels"]], ["N_UNTRACKED"])

            # 2b. Fallback PermissionError when diagnose omits pending_upgrades: called ONCE, never raises, preserves Core status
            with mock.patch("subprocess.run", side_effect=[fake_ver, fake_diag]), \
                 mock.patch.object(integrity, "_scan_pending_upgrades", side_effect=PermissionError("denied")) as spy_perm:
                pc_perm = integrity._post_check(ws, ver)
            self.assertEqual(spy_perm.call_count, 1)
            self.assertEqual(pc_perm["version"], ver)
            self.assertEqual(pc_perm["status"], "WARN")
            self.assertIn("PENDING_UPGRADES_SCAN_UNAVAILABLE", pc_perm["issues"])
            self.assertIsNone(pc_perm["pending_upgrades"]["current_foundation_gen"])
            self.assertEqual(pc_perm["pending_upgrades"]["foundation_review_novels"], [])

            # 3. Real NOOP upgrade still carries foundation_review_novels; check-only does not run post_check
            zip_p = Path(tmp) / "same.zip"
            _build_zip_from_ws(ws, zip_p, rules_version=31, version=ver)
            # First run syncs workspace metadata if needed; second run on identical archive is guaranteed NOOP
            integrity._upgrade_entry(ws, Namespace(
                zip=str(zip_p), latest=False, check_only=False, allow_retire=False,
                base_dir=None, check_reminder=False,
            ))
            prev = integrity._upgrade_entry(ws, Namespace(
                zip=str(zip_p), latest=False, check_only=True, allow_retire=False,
                base_dir=None, check_reminder=False,
            ))
            self.assertNotIn("post_check", prev)
            noop = integrity._upgrade_entry(ws, Namespace(
                zip=str(zip_p), latest=False, check_only=False, allow_retire=False,
                base_dir=None, check_reminder=False,
            ))
            self.assertEqual(noop["status"], "NOOP")
            self.assertEqual(noop["post_check"]["pending_upgrades"]["current_foundation_gen"], 1)
            self.assertEqual(
                [r["novel_id"] for r in noop["post_check"]["pending_upgrades"]["foundation_review_novels"]],
                ["N_UNTRACKED"],
            )

if __name__ == "__main__":
    unittest.main()

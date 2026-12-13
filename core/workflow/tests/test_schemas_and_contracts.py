"""Schema, Contract, Launcher, and Harness Sensor Unit Tests."""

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

from core.workflow.adapters._base import always_inject_cast_gender_block
from core.workflow.adapters.tbl import TBLAdapter
from core.workflow.tests import validate_schemas as vs
from tools import lint_harness


class TestSchemasAndContracts(unittest.TestCase):
    def test_workspace_and_templates_validate(self) -> None:
        ws = vs.strict_json_loads((REPO_ROOT / "core" / "WORKSPACE.json").read_text(encoding="utf-8"))
        self.assertEqual(vs.validate_document("WORKSPACE", ws), [])

        tpl = REPO_ROOT / "novels" / "_template"
        profile = vs.strict_json_loads((tpl / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
        self.assertEqual(vs.validate_document("NOVEL_PROFILE", profile), [])

        ab = vs.strict_json_loads((tpl / "ACTIVE_BATCHES.json").read_text(encoding="utf-8"))
        self.assertEqual(vs.validate_document("ACTIVE_BATCHES", ab), [])

        mg = vs.strict_json_loads((tpl / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
        self.assertEqual(vs.validate_document("MASTER_GLOSSARY", mg), [])
        self.assertEqual(mg["terms"], [])

        rows, errs = vs.validate_issues_csv_text((tpl / "ISSUES_AND_LESSONS.csv").read_text(encoding="utf-8"))
        self.assertEqual(errs, [])
        self.assertEqual(rows, [])

        crows, cerrs = vs.validate_chapter_map_csv_text((tpl / "CHAPTER_MAP.csv").read_text(encoding="utf-8"))
        self.assertEqual(cerrs, [])
        self.assertEqual(crows, [])

    def test_strict_json_rejects_duplicate_keys_and_nan(self) -> None:
        with self.assertRaises(ValueError):
            vs.strict_json_loads('{"a": 1, "a": 2}')
        with self.assertRaises(ValueError):
            vs.strict_json_loads('{"a": NaN}')

    def test_cross_field_schema_invariants(self) -> None:
        tpl = vs.strict_json_loads((REPO_ROOT / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
        bad_mixin = dict(tpl)
        bad_mixin["secondary_mixins"] = ["generic_prose"]
        self.assertTrue(any("primary_genre" in e for e in vs.validate_document("NOVEL_PROFILE", bad_mixin)))

        bad_lane = dict(tpl)
        bad_lane["w3_lane"] = "agent_direct"
        bad_lane["w3_adapter"] = "tbl"
        self.assertTrue(any("agent_direct" in e for e in vs.validate_document("NOVEL_PROFILE", bad_lane)))

        bad_scope = dict(tpl)
        bad_scope["qa_mode"] = "full_mode"
        bad_scope["review_scope"] = "flagged_only"
        self.assertTrue(any("light_mode" in e for e in vs.validate_document("NOVEL_PROFILE", bad_scope)))

    def test_legacy_default_migration(self) -> None:
        minimal_prefs = {
            "schema_version": 1,
            "adaptive_level_enabled": True,
            "guidance_level": "standard",
            "level_nudge_shown": False,
        }
        # Raw strict validation rejects retired communication-level keys
        self.assertTrue(vs.validate_document("USER_PREFERENCES", minimal_prefs, apply_defaults=False))
        # Legacy default loader strips ONLY the 3 retired keys while preserving strict validation
        migrated = vs.apply_legacy_defaults("USER_PREFERENCES", minimal_prefs)
        self.assertEqual(vs.validate_document("USER_PREFERENCES", migrated), [])
        for retired_k in ("adaptive_level_enabled", "guidance_level", "level_nudge_shown"):
            self.assertNotIn(retired_k, migrated)
        self.assertEqual(migrated["language"], "en")
        self.assertEqual(migrated["session_habit"], "recommended")
        # Unknown keys are still rejected strictly
        bad_unknown = vs.apply_legacy_defaults("USER_PREFERENCES", {"schema_version": 1, "unknown_key": 1})
        self.assertTrue(vs.validate_document("USER_PREFERENCES", bad_unknown))

    def test_issues_11_column_csv_roundtrip_and_invalid_rejected(self) -> None:
        csv_ok = (
            ",".join(vs.ISSUES_CSV_HEADER)
            + "\n"
            + "ISS-001,DEFECT,W4,translation_error,JOB3_REVIEW_ONLY,CANON_STYLE,OPEN,D01,Sample issue,2026-12-07T00:00:00Z,2026-12-07T00:00:00Z\n"
            + "ISS-002,POSITIVE_PATTERN,W6,style_win,JOB2_TERMINOLOGY,CANON_STYLE,VERIFIED,S01,Good idiom,2026-12-07T00:00:00Z,2026-12-07T00:00:00Z\n"
        )
        rows, errs = vs.validate_issues_csv_text(csv_ok)
        self.assertEqual(errs, [])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["entry_type"], "POSITIVE_PATTERN")

        bad_header = "issue_id,stage,root_cause_type,owner_job,consumer,status,rule_or_guard_ref,summary,created_at,updated_at\n"
        _rows, bad_errs = vs.validate_issues_csv_text(bad_header)
        self.assertTrue(any("11-column" in e for e in bad_errs))

    def test_cast_gender_block_limit_80_and_tbl_adapter(self) -> None:
        terms = [
            {
                "canonical_id": f"C{i:03d}",
                "source": f"角色{i}",
                "source_variants": [],
                "target": f"Character {i}",
                "senses": [{"sense_id": "s1", "meaning": "person", "usage_type": "proper_noun"}],
                "category": "character.protagonist",
                "subcategory": "",
                "gender": "female" if i % 2 == 0 else "male",
                "scope": "global",
                "authority_tier": "approved",
                "target_lock": "open",
                "decision_status": "approved",
                "owner": "JOB2_TERMINOLOGY",
                "first_use": 1,
                "occurrences_by_batch": {},
                "witness": "",
                "source_context_short": "",
                "negative_guards": [],
                "deprecated_targets": [],
                "source_version": "v1",
                "provenance": "test",
                "version": 1,
                "change_history": [],
                "remark": "",
            }
            for i in range(95)
        ]
        block = always_inject_cast_gender_block(terms, limit=80)
        lines = [ln for ln in block.splitlines() if ln.startswith("- ")]
        self.assertEqual(len(lines), 80)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            src = tdir / "src.txt"
            src.write_text("第1章 开端\n角色0走向角色1。\n", encoding="utf-8")
            profile = vs.strict_json_loads((REPO_ROOT / "novels" / "_template" / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            adapter = TBLAdapter()
            out_dir = tdir / "delivery"
            adapter.serialize_delivery(
                out_dir=out_dir,
                source_clean_path=src,
                master_glossary={"schema_version": 1, "novel_id": "demo", "updated_at": "2026-12-07T00:00:00Z", "terms": terms[:3]},
                novel_profile=profile,
                style_text="Keep dialogue concise and faithful.",
                batch_id="C1_1",
            )
            errs = adapter.verify_delivery(
                delivery_dir=out_dir,
                master_glossary={"terms": terms[:3]},
                novel_profile=profile,
            )
            self.assertEqual(errs, [])

    def test_untw_launcher_foreign_cwd_unicode_path_and_bad_env_root(self) -> None:
        with tempfile.TemporaryDirectory(prefix="untw_thử_nghiệm_") as tmp:
            # Foreign accented CWD works
            proc = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "untw.py"), "--help"],
                cwd=tmp,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Universal Novel Translation Workflow", proc.stdout)

            # Bad UNTW_ROOT fails closed (exit 2)
            env = dict(os.environ)
            env["UNTW_ROOT"] = tmp
            bad_proc = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "untw.py"), "--help"],
                cwd=tmp,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad_proc.returncode, 2)
            self.assertIn("UNTW_ROOT", bad_proc.stderr)

    def test_lint_harness_catches_nested_license_and_missing_bundled_license(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "repo"
            fake.mkdir()
            (fake / "LICENSE").write_text("AGPL-3.0-only\n", encoding="utf-8")
            (fake / "harness_surfaces.json").write_text(
                json.dumps({"schema_version": 1, "surfaces": {"LOCKED": [], "GOVERNANCE": [], "MUTABLE": [], "DATA": []}}),
                encoding="utf-8",
            )
            (fake / "THIRD_PARTY_NOTICES.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "allowed_bundled_spdx": ["MIT", "AGPL-3.0-only"],
                        "components": [
                            {
                                "component": "bad-vendor",
                                "origin_url": "https://example.invalid",
                                "pinned_rev": "1",
                                "path": "vendor/x",
                                "spdx_id": "MIT",
                                "bundled": True,
                                "license_file": None,
                                "notice_required": True,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (fake / "vendor").mkdir()
            (fake / "vendor" / "COPYING").write_text("conflicting copy\n", encoding="utf-8")
            rc, errs, _summary = lint_harness.run_lint(fake, strict=False)
            self.assertEqual(rc, 1)
            self.assertTrue(any("S04_NESTED_LICENSE" in e for e in errs))
            self.assertTrue(any("missing license_file" in e for e in errs))

    def test_version_single_source_parity(self) -> None:
        import tomllib
        import core

        py_ver = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        self.assertEqual(core.__version__, py_ver)
        proc = subprocess.run(
            [sys.executable, "-B", str(REPO_ROOT / "untw.py"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), f"untw {py_ver}")


if __name__ == "__main__":
    unittest.main()

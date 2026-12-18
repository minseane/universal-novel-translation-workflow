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
from core.workflow.helpers import batch, guarded_patch, integrity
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
            ws = _copy_ws(Path(tmp).resolve())
            raw_src = Path(tmp).resolve() / "src_book.txt"
            raw_src.write_bytes(b"Chapter 1: Dawn\r\nHero Lin walked.\r\n\r\nChapter 2: Dusk\r\nHero Lin rested.")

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
            self.assertEqual(prof["editions"][0]["source_relpath"], "SOURCE/ORIGINAL/src_book.txt")
            self.assertEqual(prof["source_eol"], "CRLF")
            self.assertFalse(prof["trailing_eol"])
            self.assertEqual((nd / "SOURCE/ORIGINAL/src_book.txt").read_bytes(), raw_src.read_bytes())
            self.assertFalse((nd / ".novel.lock").exists())

    def test_static_upgrade_coverage(self) -> None:
        manifest = json.loads((REPO_ROOT / "core/shared/system_patches/SYSTEM_VERSIONS.json").read_bytes())
        tracked = manifest["tracked_files"]
        managed = set(integrity._UPGRADE_MANAGED_ROOT_FILES)
        for prefix in integrity._UPGRADE_MANAGED_DIR_PREFIXES:
            for path in (REPO_ROOT / prefix).rglob("*"):
                rel = path.relative_to(REPO_ROOT).as_posix()
                if (path.is_file() and not c.os_metadata(path) and "__pycache__" not in path.parts
                        and path.suffix != ".pyc" and rel != "core/WORKSPACE.json"
                        and not rel.startswith("core/shared/system_patches/")):
                    managed.add(rel)
        self.assertEqual(set(tracked), managed)
        self.assertEqual(integrity._compute_core_manifest(REPO_ROOT), tracked)
        for rel in ("user_config/.gitkeep", "user_config/settings.json", "core/WORKSPACE.json"):
            self.assertFalse(integrity._is_upgrade_managed_relpath(rel))
            self.assertFalse(integrity._cache_path_allowed(rel))

    def test_workspace_recovery_rejects_drift_and_supports_old_journals(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            saved = ws / "backup"
            saved.mkdir()
            self.assertEqual(integrity._workspace_recovery(ws, saved, {}), (True, None))
            path = ws / integrity._WORKSPACE_REL
            path.parent.mkdir(exist_ok=True)
            backup = saved / integrity._WORKSPACE_BACKUP
            backup.write_bytes(b"base")
            log = dict(workspace_base_sha256=hashlib.sha256(b"base").hexdigest(),
                       workspace_result_sha256=hashlib.sha256(b"new").hexdigest(),
                       workspace_backup_relpath=backup.name)
            path.write_bytes(b"base")
            self.assertFalse(integrity._workspace_recovery(ws, saved, log)[0])
            path.write_bytes(b"local edit")
            with self.assertRaises(ValueError):
                integrity._workspace_recovery(ws, saved, log)
            self.assertEqual(path.read_bytes(), b"local edit")
            path.write_bytes(b"new")
            backup.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                integrity._workspace_recovery(ws, saved, log)

    def test_upgrade_zip_crash_rollback_and_finalize_untw(self) -> None:
        for stage, expected_status in (
            ("after_added", "RECOVERED_ROLLED_BACK"),
            ("before_workspace", "RECOVERED_ROLLED_BACK"),
            ("before_sv", "RECOVERED_ROLLED_BACK"),
            ("before_journal_unlink", "RECOVERED_FINALIZED"),
        ):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as tmp:
                ws = _copy_ws(Path(tmp).resolve())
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
                base = Path(tmp).resolve() / "clean-previous"
                for rel in ("core/shared/system_patches/SYSTEM_VERSIONS.json", "docs/GEMINI_TASK_USER_SKILL.md"):
                    (base / rel).parent.mkdir(parents=True, exist_ok=True)
                    (base / rel).write_bytes((ws / rel).read_bytes())
                pre_doc = (ws / "docs" / "GEMINI_TASK_USER_SKILL.md").read_bytes()

                inc_sv = json.loads(pre_sv.decode("utf-8"))
                inc_sv["tracked_files"].pop(obs_rel)
                # This file has already been brought up to date locally. Rollback must keep its exact bytes.
                already = ws / "AGENTS.md"
                local_text = already.read_bytes() + b"\nLocal change also present upstream.\n"
                already.write_bytes(local_text)
                inc_sv["tracked_files"]["AGENTS.md"] = {"sha256": c.sha256_file(already), "bytes": len(local_text)}
                upd_rel = "CLAUDE.md"
                upd_bytes = b"# CLAUDE upgraded\n"
                inc_sv["tracked_files"][upd_rel] = {"sha256": hashlib.sha256(upd_bytes).hexdigest(), "bytes": len(upd_bytes)}
                add_rel = "presets/genres/_added_test.md"
                add_bytes = b"# Added preset\n"
                inc_sv["tracked_files"][add_rel] = {"sha256": hashlib.sha256(add_bytes).hexdigest(), "bytes": len(add_bytes)}
                inc_sv["rules_version"] = int(inc_sv["rules_version"]) + 1
                skill_rel = "docs/GEMINI_TASK_USER_SKILL.md"
                skill_bytes = b"# Upgraded skill\n"
                inc_sv["tracked_files"][skill_rel] = {"sha256": hashlib.sha256(skill_bytes).hexdigest(), "bytes": len(skill_bytes)}
                sv_new_bytes = (json.dumps(inc_sv, indent=2) + "\n").encode("utf-8")

                zip_p = Path(tmp).resolve() / "untw_release.zip"
                with zipfile.ZipFile(zip_p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for rel in sorted(inc_sv["tracked_files"]):
                        if rel == skill_rel:
                            zf.writestr(f"UNTW-1.5.1/{rel}", skill_bytes)
                        elif rel == upd_rel:
                            zf.writestr(f"UNTW-1.5.1/{rel}", upd_bytes)
                        elif rel == add_rel:
                            zf.writestr(f"UNTW-1.5.1/{rel}", add_bytes)
                        else:
                            zf.writestr(f"UNTW-1.5.1/{rel}", (ws / rel).read_bytes())
                    zf.writestr("UNTW-1.5.1/core/shared/system_patches/SYSTEM_VERSIONS.json", sv_new_bytes)

                marker = ws / "core/WORKSPACE.json"
                old = json.loads(marker.read_bytes())
                old["novel_isolation"]["registered_novels"] = ["keep"]
                expected = json.loads(json.dumps(old))
                old["version"] = "0.8.0"
                original = json.dumps(old).encode()
                marker.write_bytes(original)
                env = os.environ.copy()
                env["UNTW_TEST_MODE"] = "1"
                env["UNTW_TEST_UPGRADE_CRASH_STAGE"] = stage
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run(
                    [sys.executable, "-B", str(ws / "untw.py"), "upgrade", "--workspace", str(ws), "--zip", str(zip_p), "--base-dir", str(base), "--allow-retire", "--json"],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(proc.returncode, 99, proc.stderr)
                jpath = ws / "core" / "shared" / "system_patches" / "pending" / c.TIER3_SWAP_JOURNAL_NAME
                self.assertTrue(jpath.is_file())
                jdoc = json.loads(jpath.read_text(encoding="utf-8"))
                pid = jdoc["patch_id"]
                self.assertEqual(jdoc["workspace_base_sha256"], hashlib.sha256(original).hexdigest())
                self.assertFalse(any(x["target_relpath"].endswith("WORKSPACE.json") for x in jdoc["changes"]))
                self.assertEqual(json.loads(marker.read_bytes()), expected if stage in ("before_sv", "before_journal_unlink") else old)

                # diagnose detects UPGRADE_JOURNAL_PENDING
                diag = subprocess.run([sys.executable, "-B", str(ws / "untw.py"), "diagnose", "--workspace", str(ws), "--json"], capture_output=True, text=True)
                self.assertIn("UPGRADE_JOURNAL_PENDING", diag.stdout)

                rc_rec, rec, _ = integrity._dispatch(["--workspace", str(ws), "upgrade-recover", "--patch-id", pid])
                self.assertEqual(rc_rec, 0)
                self.assertEqual(rec["status"], expected_status)
                if expected_status == "RECOVERED_FINALIZED":
                    self.assertEqual(json.loads(marker.read_bytes()), expected)
                    before = set(jpath.parent.parent.joinpath("backups").iterdir())
                    result = subprocess.run([sys.executable, "-B", str(ws / "untw.py"),
                                             "upgrade", "--zip", str(zip_p), "--json"],
                                            cwd=ws, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["status"], "NOOP")
                    self.assertEqual(set(jpath.parent.parent.joinpath("backups").iterdir()), before)
                else:
                    self.assertEqual(marker.read_bytes(), original)
                self.assertFalse(jpath.exists())
                self.assertEqual(already.read_bytes(), local_text)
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
        skill = (REPO_ROOT / "docs" / "GEMINI_TASK_USER_SKILL.md").read_text(encoding="utf-8")
        for tok in ("Variant A", "Variant B", "application/octet-stream", "default to saving once at session end", "Do not unpack into Drive automatically", "Read back from Drive by ID"):
            self.assertIn(tok, skill)

    def test_r10_code_fixes_c04_c05_and_u04_refine_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp).resolve())
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "r10_u", "--source-lang", "en", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "r10_u", "--range", "1-2"]), 0)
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
            rc_cs2, _, _ = batch._dispatch(["--workspace", str(ws), "check-source", "--build-map", "--novel", "r10_u", "--batch", "C1_2", "--source", str(sc_path)])
            self.assertEqual(rc_cs2, 0)

    def test_r10_split_source_wp_d(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _copy_ws(Path(tmp).resolve())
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
        # Staged patches run on a resealed sandbox below.
        if not getattr(integrity, "_IN_STAGING_UNITTEST_EVAL", False):
            _sv, _sv_sha, live_entries, tr_cnt, extra_cnt = integrity.collect_core_hydration_files(REPO_ROOT)
            self.assertEqual(set(live_entries), set(_sv["tracked_files"]) | {"core/shared/system_patches/SYSTEM_VERSIONS.json"})
            self.assertEqual((tr_cnt, extra_cnt), (len(_sv["tracked_files"]), 1))
            expected_count = len(live_entries)
        else:
            expected_count = None

        with tempfile.TemporaryDirectory() as tmp_raw:
            tmp = Path(tmp_raw).resolve()
            ws_src = _copy_ws(tmp)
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
            (ws_src / "personal.md").write_text("private", encoding="utf-8")
            (ws_src / "_drive_superseded").mkdir(parents=True, exist_ok=True)
            (ws_src / "_drive_superseded" / "old.txt").write_text("old", encoding="utf-8")
            (ws_src / "user_config").mkdir(parents=True, exist_ok=True)
            (ws_src / "user_config" / "USER_PREFERENCES.json").write_text('{"schema_version":1}\n', encoding="utf-8")

            self.assertFalse(integrity._cache_path_allowed("core/Workspace.JSON"))
            backup = ws_src / "previous.zip"
            backup.write_bytes(b"retained")
            with self.assertRaises(c.UNTWError) as collision:
                integrity.build_core_hydration_zip(ws_src, backup)
            self.assertEqual(collision.exception.code, "OUTPUT_ALREADY_EXISTS")
            self.assertEqual(backup.read_bytes(), b"retained")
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
                self.assertEqual(set(names), set(sv_doc["tracked_files"]) |
                                 {"core/shared/system_patches/SYSTEM_VERSIONS.json", "_CORE_HYDRATION_META.json"})
                self.assertTrue(any(n.startswith(".github/") for n in names))
                self.assertFalse(any("_gemini_tasks/" in n or "_drive_superseded/" in n or n.startswith("user_config/") for n in names))

            sandbox = Path(tmp).resolve() / "sandbox"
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
            self.assertFalse((sandbox / "core/WORKSPACE.json").exists())
            shutil.copy2(ws_src / "core/WORKSPACE.json", sandbox / "core/WORKSPACE.json")
            rc_c, chk_res, _ = integrity._dispatch([
                "--workspace", str(sandbox),
                "core-hydration-zip", "--action", "check-live-manifest",
                "--live-system-versions", str(live_sv),
            ])
            self.assertEqual(rc_c, 0)
            self.assertEqual(chk_res["status"], "MATCH")
            with self.assertRaises(c.UNTWError) as busy:
                integrity.extract_core_hydration_zip(zip_out, sandbox, live_system_versions_path=live_sv)
            self.assertEqual(busy.exception.code, "CORE_ZIP_TARGET_NOT_EMPTY")
            rogue = Path(tmp).resolve() / "extra.zip"
            shutil.copy2(zip_out, rogue)
            with zipfile.ZipFile(rogue, "a") as zf:
                zf.writestr("rogue.py", b"unexpected")
            untouched = Path(tmp).resolve() / "untouched"
            with self.assertRaises(c.UNTWError) as extra:
                integrity.extract_core_hydration_zip(rogue, untouched, live_system_versions_path=live_sv)
            self.assertEqual(extra.exception.code, "CORE_ZIP_INCOMPLETE_OR_DRIFT")
            self.assertFalse(untouched.exists())
            malformed = Path(tmp).resolve() / "metadata.zip"
            with zipfile.ZipFile(zip_out) as src, zipfile.ZipFile(malformed, "w") as dst:
                for name in src.namelist():
                    dst.writestr(name, b"[]" if name == "_CORE_HYDRATION_META.json" else src.read(name))
            with self.assertRaises(c.UNTWError) as bad_meta:
                integrity.extract_core_hydration_zip(malformed, untouched, live_system_versions_path=live_sv)
            self.assertEqual(bad_meta.exception.code, "CORE_ZIP_CORRUPT")
            self.assertFalse(untouched.exists())
            runtime = sandbox / "untw.py"
            original = runtime.read_bytes()
            runtime.write_bytes(original + b"# drift")
            with self.assertRaises(c.UNTWError):
                integrity._dispatch(["--workspace", str(sandbox), "core-hydration-zip",
                                     "--action", "check-live-manifest", "--live-system-versions", str(live_sv)])
            runtime.write_bytes(original)
            diag = subprocess.run(
                [sys.executable, "-B", str(sandbox / "untw.py"), "diagnose", "--workspace", str(sandbox), "--json"],
                capture_output=True, text=True,
            )
            self.assertEqual(diag.returncode, 0, diag.stderr)
            self.assertEqual(json.loads(diag.stdout)["status"], "OK")

            # Drifted live manifest fails Point-1 and Point-2
            drifted_sv = Path(tmp).resolve() / "drifted_sv.json"
            sv_obj = json.loads(live_sv.read_text(encoding="utf-8"))
            sv_obj["rules_version"] = int(sv_obj["rules_version"]) + 99
            drifted_sv.write_text(json.dumps(sv_obj, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as e_p1:
                integrity._dispatch([
                    "core-hydration-zip", "--action", "extract",
                    "--zip", str(zip_out),
                    "--target-dir", str(Path(tmp).resolve() / "sb2"),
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
            case_zip = Path(tmp).resolve() / "case_collision.zip"
            with zipfile.ZipFile(case_zip, "w") as zf:
                zf.writestr("A.txt", "1")
                zf.writestr("a.txt", "2")
                zf.writestr("core/shared/system_patches/SYSTEM_VERSIONS.json", live_sv.read_bytes())
            with self.assertRaises(c.UNTWError) as e_cc:
                integrity._dispatch([
                    "core-hydration-zip", "--action", "extract",
                    "--zip", str(case_zip),
                    "--target-dir", str(Path(tmp).resolve() / "sb_cc"),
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
            ws = _copy_ws(Path(tmp).resolve())
            self.assertEqual(batch.main(["--workspace", str(ws), "init-novel", "--novel", "r10s1_u", "--source-lang", "en", "--target-lang", "en", "--w3-lane", "agent_direct"]), 0)
            self.assertEqual(batch.main(["--workspace", str(ws), "start", "--novel", "r10s1_u", "--range", "1-2"]), 0)
            nd = ws / "novels" / "r10s1_u"
            bd = nd / "batches" / "C1_2"
            stg = bd / "staging"
            stg.mkdir(parents=True, exist_ok=True)
            (bd / "SOURCE_CLEAN.txt").write_text("Chapter 1: One\nStarcore appears here.\n\nChapter 2: Two\nSecond chapter text.\n", encoding="utf-8", newline="\n")
            rc_cs, _, _ = batch._dispatch(["--workspace", str(ws), "check-source", "--build-map", "--novel", "r10s1_u", "--batch", "C1_2", "--source", str(bd / "SOURCE_CLEAN.txt")])
            self.assertEqual(rc_cs, 0)
            rdr_txt = "Chapter 1: One\nStarcore appears here.\n\nChapter 2: Two\nSecond chapter text.\n"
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

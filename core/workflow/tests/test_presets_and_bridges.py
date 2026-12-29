"""3D Presets, Seed-Once Isolation, Scholar-Free Rule, 5-ADE Bridges & /upgrade Preservation Tests."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.workflow.helpers import batch, radar
from core.workflow.tests import validate_schemas as vs
from tools import lint_harness, sync_agent_bridges

SCHOLAR_TERMS_RE = re.compile(r"(?i)\b(?:umberto\s+eco|venuti|grossman|rabassa|newmark|iso\s*17100|alta|pen\s+america)\b")


class TestPresetsAndBridges(unittest.TestCase):
    def test_all_3d_presets_present_valid_and_zero_scholar_names(self) -> None:
        presets_dir = REPO_ROOT / "presets"
        for src in ("_template", "zh", "ja", "ko", "en"):
            pdir = presets_dir / "source_languages" / src
            self.assertTrue((pdir / "hygiene_patterns.json").is_file(), f"Missing {src} hygiene_patterns.json")
            self.assertTrue((pdir / "qa_guide.md").is_file(), f"Missing {src} qa_guide.md")
            cfg = vs.strict_json_loads((pdir / "hygiene_patterns.json").read_text(encoding="utf-8"))
            self.assertIn("density_factor", cfg)
            self.assertIn("encoding_fallbacks", cfg)
            self.assertIn("detection_markers", cfg)

        for dst in ("_template", "vi", "en", "zh"):
            pdir = presets_dir / "target_languages" / dst
            self.assertTrue((pdir / "profile.json").is_file(), f"Missing {dst} profile.json")
            self.assertTrue((pdir / "style_guide.md").is_file(), f"Missing {dst} style_guide.md")
            cfg = vs.strict_json_loads((pdir / "profile.json").read_text(encoding="utf-8"))
            self.assertIn("density_factor", cfg)
            self.assertIn("detection_markers", cfg)
            self.assertIn("punctuation_policy", cfg)

        # Neutral VI custom split template exists and is clean declarative JSON
        vi_tpl = presets_dir / "target_languages" / "vi" / "webnovel_chapter_split_custom.json"
        self.assertTrue(vi_tpl.is_file())
        vi_tpl_obj = vs.strict_json_loads(vi_tpl.read_text(encoding="utf-8"))
        self.assertEqual(vi_tpl_obj["split_mode"], "per_chapter")

        for genre in (
            "_template",
            "generic_prose",
            "fantasy_xianxia_xuanhuan",
            "light_novel_isekai_litrpg",
            "urban_modern_romance_sliceoflife",
            "scifi_mystery_thriller",
            "historical_military",
        ):
            self.assertTrue((presets_dir / "genres" / f"{genre}.md").is_file(), f"Missing genre {genre}")

        # Zero scholar/theorist names in presets/ and novels/_template/
        for folder in (presets_dir, REPO_ROOT / "novels" / "_template"):
            for fp in folder.rglob("*"):
                if fp.is_file() and fp.suffix.lower() in {".md", ".json", ".txt"}:
                    text = fp.read_text(encoding="utf-8")
                    self.assertIsNone(SCHOLAR_TERMS_RE.search(text), f"Scholar/theory term leaked into {fp}")

    def test_seed_once_isolation_upstream_preset_edit_does_not_drift_novel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / "ws"
            ws.mkdir()
            shutil.copytree(REPO_ROOT / "core", ws / "core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(REPO_ROOT / "presets", ws / "presets")
            shutil.copytree(REPO_ROOT / "novels" / "_template", ws / "novels" / "_template")
            (ws / "user_config").mkdir()

            self.assertEqual(
                batch.main(["--workspace", str(ws), "init-novel", "--novel", "seed_iso", "--source-lang", "ja", "--target-lang", "vi", "--primary-genre", "light_novel_isekai_litrpg"]),
                0,
            )
            prof_path = ws / "novels" / "seed_iso" / "NOVEL_PROFILE.json"
            before = vs.strict_json_loads(prof_path.read_text(encoding="utf-8"))
            self.assertEqual(before["effective_config"]["source_density_factor"], 0.6)
            self.assertEqual(before["effective_config"]["target_density_factor"], 1.2)

            # Mutate upstream presets after /new!
            ja_preset = ws / "presets" / "source_languages" / "ja" / "hygiene_patterns.json"
            mutated = vs.strict_json_loads(ja_preset.read_text(encoding="utf-8"))
            mutated["density_factor"] = 9.99
            ja_preset.write_text(json.dumps(mutated), encoding="utf-8")

            # Existing novel remains 100% isolated (zero live-link) BOTH in profile AND in real downstream consumers
            after = vs.strict_json_loads(prof_path.read_text(encoding="utf-8"))
            self.assertEqual(after["effective_config"]["source_density_factor"], 0.6)

            # Downstream radar scan uses frozen density_factor (0.6 -> expected ratio 2.0), NOT mutated 9.99!
            src_ch = "第1話 旅立ち\n" + ("少年は静かな朝に森の道を歩き続け、古い石碑の前で足を止めて遠くの山々を見上げた。" * 4) + "\n"
            rdr_ch = "Chương 1: Khởi Hành\n" + ("Cậu bé bước đi trên con đường rừng trong buổi sáng tĩnh lặng, dừng chân trước tấm bia đá cổ và ngước nhìn dãy núi xa xa. " * 4) + "\n"
            findings = radar.scan_chapter_pair(
                chapter_id=1,
                source_text=src_ch,
                reader_text=rdr_ch,
                raw0_text=None,
                profile=after,
                master_terms=[],
                watchlist=[],
            )
            self.assertFalse(any(f["check"] == "length_ratio_too_long" for f in findings))

    def test_five_ade_wrappers_generated_and_in_sync_and_user_agent_safety(self) -> None:
        # Check wrapper parity, TOML lossless round-trip, and quoted YAML front-matter
        rc, errs = sync_agent_bridges.sync_bridges(REPO_ROOT, apply=False, check_root_bridges=True)
        self.assertEqual(rc, 0, f"Bridge drift: {errs}")
        for ade_dir, ext in (
            (".claude/agents", ".md"),
            (".codex/agents", ".toml"),
            (".opencode/agents", ".md"),
            (".cursor/agents", ".md"),
            (".github/agents", ".agent.md"),
        ):
            files = sorted((REPO_ROOT / ade_dir).glob(f"*{ext}"))
            self.assertEqual(len(files), 6, f"Expected 6 wrappers in {ade_dir}, got {len(files)}")
            for fp in files:
                txt = fp.read_text(encoding="utf-8")
                self.assertIn("GENERATED FROM core/workflow/subagents/", txt)
                self.assertIn("sha256=", txt)
                if ext == ".toml":
                    parsed = tomllib.loads(txt)
                    self.assertIn("instructions", parsed)
                else:
                    self.assertRegex(txt, r'(?m)^name:\s+"[^"]+"$')

        # Verify --apply preserves user-authored agent files and encodes triple single quotes losslessly in TOML
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp).resolve()
            sub_dir = troot / "core" / "workflow" / "subagents"
            sub_dir.mkdir(parents=True)
            triple_body = "# True Role\n> Handles quotes.\n\nExample: '''triple literal'''\n"
            (sub_dir / "true.md").write_text(triple_body, encoding="utf-8")
            user_agent = troot / ".claude" / "agents" / "my_custom_agent.md"
            user_agent.parent.mkdir(parents=True)
            user_agent.write_text("# User custom agent\nDo not delete.\n", encoding="utf-8")

            rc_app, app_errs = sync_agent_bridges.sync_bridges(troot, apply=True, check_root_bridges=False)
            self.assertEqual(rc_app, 0, f"apply failed: {app_errs}")
            self.assertTrue(user_agent.is_file())  # User-authored agent preserved!
            toml_parsed = tomllib.loads((troot / ".codex" / "agents" / "true.toml").read_text(encoding="utf-8"))
            self.assertEqual(toml_parsed["instructions"].strip(), triple_body.strip())
            md_txt = (troot / ".claude" / "agents" / "true.md").read_text(encoding="utf-8")
            self.assertIn('name: "true"', md_txt)
            rc_chk, chk_errs = sync_agent_bridges.sync_bridges(troot, apply=False, check_root_bridges=False)
            self.assertEqual(rc_chk, 0, f"check failed: {chk_errs}")

            # Refuses to overwrite a user-authored file colliding with a canonical role name
            (troot / ".claude" / "agents" / "true.md").write_text("# Hand-written override without marker\n", encoding="utf-8")
            rc_refuse, ref_errs = sync_agent_bridges.sync_bridges(troot, apply=True, check_root_bridges=False)
            self.assertEqual(rc_refuse, 1)
            self.assertTrue(any("REFUSING" in e for e in ref_errs))

    def test_upgrade_git_pull_and_zip_overlay_preserve_novels_and_user_config(self) -> None:
        """Test BOTH real Git (git pull --ff-only with .gitignore) AND ZIP allowlist overlay upgrades."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            origin = base / "origin_repo"
            origin.mkdir()
            env = {"GIT_TERMINAL_PROMPT": "0"}
            git_base = ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.com"]
            subprocess.run(git_base + ["-C", str(origin), "init", "-b", "main"], check=True, capture_output=True, env=env)
            shutil.copy2(REPO_ROOT / ".gitignore", origin / ".gitignore")
            shutil.copy2(REPO_ROOT / ".gitattributes", origin / ".gitattributes")
            (origin / "core").mkdir()
            (origin / "core" / "WORKSPACE.json").write_text('{"version":"1.0.0"}\n', encoding="utf-8")
            (origin / "novels" / "_template").mkdir(parents=True)
            (origin / "novels" / "_template" / "README.txt").write_text("v1\n", encoding="utf-8")
            (origin / "user_config").mkdir()
            (origin / "user_config" / ".gitkeep").write_text("", encoding="utf-8")
            subprocess.run(git_base + ["-C", str(origin), "add", "-A"], check=True, capture_output=True, env=env)
            subprocess.run(git_base + ["-C", str(origin), "commit", "-m", "v1.0.0"], check=True, capture_output=True, env=env)

            # Path A: Clone checkout -> create private user data -> upstream commits v1.0.1 -> git pull --ff-only
            live_git = base / "live_git"
            subprocess.run(git_base + ["clone", str(origin), str(live_git)], check=True, capture_output=True, env=env)
            (live_git / "novels" / "my_private_story").mkdir(parents=True)
            (live_git / "novels" / "my_private_story" / "MASTER_GLOSSARY.json").write_text('{"terms":["keep"]}\n', encoding="utf-8")
            (live_git / "user_config" / "USER_PREFERENCES.json").write_text('{"session_habit":"freeform"}\n', encoding="utf-8")
            # Private user data MUST remain git-ignored (clean git status)
            st = subprocess.run(["git", "-C", str(live_git), "status", "--short"], check=True, capture_output=True, text=True, env=env)
            self.assertEqual(st.stdout.strip(), "")

            # Upstream releases v1.0.1 updating WORKSPACE.json and .gitignore
            (origin / "core" / "WORKSPACE.json").write_text('{"version":"1.0.1"}\n', encoding="utf-8")
            (origin / ".gitignore").write_text((origin / ".gitignore").read_text(encoding="utf-8") + "\n# v1.0.1\n", encoding="utf-8")
            subprocess.run(git_base + ["-C", str(origin), "add", "-A"], check=True, capture_output=True, env=env)
            subprocess.run(git_base + ["-C", str(origin), "commit", "-m", "v1.0.1"], check=True, capture_output=True, env=env)
            subprocess.run(git_base + ["-C", str(live_git), "pull", "--ff-only", "origin", "main"], check=True, capture_output=True, env=env)

            self.assertIn("1.0.1", (live_git / "core" / "WORKSPACE.json").read_text(encoding="utf-8"))
            self.assertIn("# v1.0.1", (live_git / ".gitignore").read_text(encoding="utf-8"))
            self.assertIn("keep", (live_git / "novels" / "my_private_story" / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            self.assertIn("freeform", (live_git / "user_config" / "USER_PREFERENCES.json").read_text(encoding="utf-8"))

            # Archive layout smoke test. The actual updater is exercised in test_adaptive_harness_block2.
            rel_zip = base / "untw-1.0.1.zip"
            with zipfile.ZipFile(rel_zip, "w") as zf:
                zf.write(origin / "core" / "WORKSPACE.json", "untw-1.0.1/core/WORKSPACE.json")
                zf.write(origin / ".gitignore", "untw-1.0.1/.gitignore")
                zf.write(origin / ".gitattributes", "untw-1.0.1/.gitattributes")
                zf.write(origin / "novels" / "_template" / "README.txt", "untw-1.0.1/novels/_template/README.txt")
            self.assertEqual(lint_harness.scan_archive(rel_zip), [])

            live_zip = base / "live_zip"
            (live_zip / "core").mkdir(parents=True)
            (live_zip / "core" / "WORKSPACE.json").write_text('{"version":"1.0.0"}\n', encoding="utf-8")
            (live_zip / "novels" / "my_private_story").mkdir(parents=True)
            (live_zip / "novels" / "my_private_story" / "MASTER_GLOSSARY.json").write_text('{"terms":["keep_zip"]}\n', encoding="utf-8")
            (live_zip / "user_config").mkdir(parents=True)
            (live_zip / "user_config" / "USER_PREFERENCES.json").write_text('{"session_habit":"freeform"}\n', encoding="utf-8")

            ext_dir = base / "extracted"
            with zipfile.ZipFile(rel_zip, "r") as zf:
                zf.extractall(ext_dir)
            src_root = ext_dir / "untw-1.0.1"
            for allow_rel in (".gitignore", ".gitattributes", "novels/_template"):
                s = src_root / allow_rel
                d = live_zip / allow_rel
                if s.is_dir():
                    shutil.copytree(s, d, dirs_exist_ok=True)
                elif s.is_file():
                    d.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(s, d)

            self.assertFalse((live_zip / "user_config/.gitkeep").exists())
            self.assertIn("1.0.0", (live_zip / "core" / "WORKSPACE.json").read_text(encoding="utf-8"))
            self.assertIn("keep_zip", (live_zip / "novels" / "my_private_story" / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            self.assertIn("freeform", (live_zip / "user_config" / "USER_PREFERENCES.json").read_text(encoding="utf-8"))

            # Verify scan_archive catches nested private novels/ & non-UTF-8 text files inside a prefixed ZIP!
            bad_zip = base / "bad_release.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("untw-1.0.1/novels/secret_book/draft.txt", "private")
                zf.writestr("untw-1.0.1/docs/notes.txt", "utf16 secret".encode("utf-16"))
            bad_errs = lint_harness.scan_archive(bad_zip)
            self.assertTrue(any("private novel data" in e for e in bad_errs))
            self.assertTrue(any("S05_ARCHIVE_ENCODING" in e for e in bad_errs))

    def test_lint_harness_v210_distribution_guards_and_surfaces(self) -> None:
        surfaces = vs.strict_json_loads((REPO_ROOT / "harness_surfaces.json").read_text(encoding="utf-8"))
        self.assertIn("docs/**", surfaces["surfaces"]["MUTABLE"])
        all_surface_entries = [x for vals in surfaces["surfaces"].values() for x in vals]
        for retired_tok in (*lint_harness.RETIRED_V210_DIRS, *lint_harness.RETIRED_V210_FILES):
            self.assertFalse(any(retired_tok in item for item in all_surface_entries), retired_tok)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            # 1. scan_archive rejects retired adapters, subagents/qa, BATCH_GLOSSARY, publishers/base, and C1 bench files
            retired_zip = base / "retired_leak.zip"
            with zipfile.ZipFile(retired_zip, "w") as zf:
                zf.writestr("untw-2.1.0/core/workflow/adapters/tbl.py", "# stale\n")
                zf.writestr("untw-2.1.0/core/workflow/subagents/qa/w4.md", "# stale\n")
                zf.writestr("untw-2.1.0/core/workflow/schemas/BATCH_GLOSSARY.schema.json", "{}\n")
                zf.writestr("untw-2.1.0/core/workflow/publishers/base.py", "# stale\n")
                zf.writestr("untw-2.1.0/bench_report.json", "{}\n")
            arch_errs = lint_harness.scan_archive(retired_zip)
            for needle in ("adapters/tbl.py", "subagents/qa/w4.md", "BATCH_GLOSSARY.schema.json", "publishers/base.py"):
                self.assertTrue(any("S05_ARCHIVE_RETIRED" in e and needle in e for e in arch_errs), (needle, arch_errs))
            self.assertTrue(any("S05_ARCHIVE_BENCH" in e and "bench_report.json" in e for e in arch_errs), arch_errs)

            # 2. run_lint --strict rejects retired paths, dead subagents/qa/ doc links, retired surface refs, and bench files
            fake = base / "fake_repo"
            fake.mkdir()
            (fake / "AGENTS.md").write_text("# Entry\nSee core/workflow/subagents/qa/w4.md\n", encoding="utf-8")
            (fake / "harness_surfaces.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "surfaces": {
                        "LOCKED": ["core/workflow/schemas/BATCH_GLOSSARY.schema.json"],
                        "GOVERNANCE": ["AGENTS.md"],
                        "MUTABLE": ["core/workflow/subagents/*.md"],
                        "DATA": ["novels/*/**"],
                    },
                    "protected_evaluators": [
                        ".agents/rules/untw-safety-invariants.md",
                        "tools/lint_harness.py",
                        "core/workflow/tests/",
                        "core/workflow/schemas/",
                    ],
                }),
                encoding="utf-8",
            )
            (fake / "THIRD_PARTY_NOTICES.json").write_text(
                json.dumps({"schema_version": 1, "allowed_bundled_spdx": ["MIT"], "components": []}),
                encoding="utf-8",
            )
            for rel in (
                "core/workflow/adapters/old.py",
                "core/workflow/subagents/qa/w4.md",
                "core/workflow/schemas/BATCH_GLOSSARY.schema.json",
                "core/workflow/publishers/base.py",
                "bench_c1.py",
            ):
                fp = fake / rel
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text("# stub\n", encoding="utf-8")
            rc, errs, _ = lint_harness.run_lint(fake, strict=True)
            self.assertEqual(rc, 1)
            for expected_code in (
                "S01_RETIRED_PATH: retired directory must not exist: core/workflow/adapters",
                "S01_RETIRED_PATH: retired directory must not exist: core/workflow/subagents/qa",
                "S01_RETIRED_PATH: retired file must not exist: core/workflow/schemas/BATCH_GLOSSARY.schema.json",
                "S01_RETIRED_PATH: retired file must not exist: core/workflow/publishers/base.py",
                "S01_DEAD_QA_ROUTE",
                "S04_SURFACE_GUARD: harness_surfaces.json references retired path",
                "S05_BENCH_LEAK",
            ):
                self.assertTrue(any(expected_code in e for e in errs), (expected_code, errs))


class TestRouting217(unittest.TestCase):
    def test_source_and_target_ownership(self):
        stage=(REPO_ROOT/"core/workflow/stages/W1_SOURCE.md").read_text("utf8")
        ko=(REPO_ROOT/"presets/source_languages/ko/qa_guide.md").read_text("utf8")
        for marker in ("[공지]","휴재","작품 후기"):
            self.assertIn(marker,ko)
            self.assertNotIn(marker,stage)
        self.assertNotIn("Lời tác giả:",stage)
        self.assertIn("Lời tác giả:",(REPO_ROOT/"presets/target_languages/vi/style_guide.md").read_text("utf8"))

if __name__ == "__main__":
    unittest.main()

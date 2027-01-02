"""BUILD 2 parity tests (WP4–WP6) for UNTW v1.2.0 — fast, isolated tempfile sandboxes."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar
from tools import lint_harness


def _make_isolated_ws(tmp: Path) -> Path:
    ws = tmp / "untw_ws"
    ws.mkdir(parents=True, exist_ok=True)
    shutil.copytree(_REPO_ROOT / "core", ws / "core", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(_REPO_ROOT / "presets", ws / "presets", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(_REPO_ROOT / "novels" / "_template", ws / "novels" / "_template", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (ws / "user_config").mkdir(exist_ok=True)
    return ws


class TestBuild2WP4ParityUNTW(unittest.TestCase):
    def _init_novel(self, ws: Path, novel_id: str = "SYNTH_U4", src_lang: str = "zh", tgt_lang: str = "vi") -> Path:
        rc, out, _ = batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", novel_id, "--source-lang", src_lang, "--target-lang", tgt_lang, "--primary-genre", "cultivation_eastern_fantasy"])
        self.assertEqual(rc, 0, out)
        nd = ws / "novels" / novel_id
        prof_p = nd / "NOVEL_PROFILE.json"
        prof = json.loads(prof_p.read_text(encoding="utf-8"))
        prof["source_authority_state"] = "PINNED_PRIMARY"
        prof_p.write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return nd

    def test_leading_scale_in_headings_and_prose(self):
        parse = c.parse_chinese_numeral
        for raw, value in (("百万", 10**6), ("百萬", 10**6), ("千万", 10**7), ("千萬", 10**7),
                           ("一百二十三万", 1230000), ("千百万", None), ("百千万", None),
                           ("三百零五", 305), ("亿", None), ("十亿", None), ("万亿", None)):
            for prose in (True, False):
                self.assertEqual(parse(raw, colloquial_shorthand=prose), value, raw)
        for raw, strict, prose in (("百五",105,150), ("千五",1005,1500), ("一万五",10005,15000)):
            self.assertEqual(parse(raw), strict)
            self.assertEqual(parse(raw, colloquial_shorthand=True), prose)

    def test_radar_parity_export_new10_r0405_adoption_and_unsynced_guard(self) -> None:
        # Chinese numeral shorthand parity
        self.assertEqual(c.parse_chinese_numeral("三百五"), 305)
        self.assertEqual(c.parse_chinese_numeral("三百五", colloquial_shorthand=True), 350)
        self.assertEqual(c.parse_chinese_numeral("一万二千五", colloquial_shorthand=True), 12500)
        self.assertEqual(c.parse_chinese_numeral("三百零五", colloquial_shorthand=True), 305)

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp).resolve())
            nd = self._init_novel(ws, "SYNTH_R4")

            # Populate MASTER_GLOSSARY with overlapping terms & pipe/newline notes
            mg = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            def _uterm(cid: str, src: str, tgt: str, cat: str, scope: str, first_use: int, remark: str = "") -> dict:
                return {
                    "canonical_id": cid,
                    "source": src,
                    "source_variants": [],
                    "target": tgt,
                    "senses": [{"sense_id": "s1", "meaning": remark or "test", "usage_type": "proper_noun"}],
                    "category": cat,
                    "subcategory": "",
                    "gender": "unknown",
                    "scope": scope,
                    "authority_tier": "approved",
                    "target_lock": "open",
                    "decision_status": "approved",
                    "owner": "test",
                    "first_use": first_use,
                    "occurrences_by_batch": {},
                    "witness": "ch1",
                    "source_context_short": "",
                    "negative_guards": [],
                    "deprecated_targets": [],
                    "source_version": "1",
                    "provenance": "test",
                    "version": 1,
                    "change_history": [],
                    "remark": remark,
                }
            mg["schema_version"] = 1  # Historical authority fields in this fixture
            mg["terms"] = [
                _uterm("T1", "天剑", "Thiên Kiếm", "entity.item", "global", 1, "Line1\nPipe|Cell"),
                _uterm("T2", "天剑宗", "Tông Môn Huyền Kiếm", "entity.org", "global", 1),
                _uterm("T3", "玄冥", "Huyền Minh", "entity.location", "arc", 99),
            ]
            (nd / "MASTER_GLOSSARY.json").write_text(json.dumps(mg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            # glossary-query --scope contextual
            rc, gq, _ = batch._dispatch(["--workspace", str(ws), "glossary-query", "--novel", "SYNTH_R4", "--scope", "contextual"])
            self.assertEqual(rc, 0, gq)
            self.assertEqual(gq["total_matches"], 1)

            # Start batch & test radar advisory checks + apply-reader UNSYNCED_MANUAL_EDIT
            rc, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_R4", "--range", "1-2"])
            bid = st["batch_id"]
            bd = nd / "batches" / bid
            dup_p = "Đây là một đoạn văn khá dài bị lặp lại y hệt nhau để xác minh radar phát hiện đoạn văn trùng lặp."
            (bd / "SOURCE_CLEAN.txt").write_text("第1章 开端\n\n天剑宗的弟子走出山门。\n", encoding="utf-8", newline="\n")
            rdr_txt = (
                "Chương 1: Khởi đầu\n\n"
                "Đệ tử Thiên Kiếm chạy ra [[Huyền Minh]] và trộn chữ 天 với tiếng Việt, lỗi_ocr...? 30°.\n\n"
                f"{dup_p}\n\n{dup_p}\n"
            )
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs["raw0_sha"] = rsha
            bs["reader_current_sha"] = rsha
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            rad_out = bd / "staging" / "rad_out.jsonl"
            rc, rad, _ = radar._dispatch(["--workspace", str(ws), "scan", "--novel", "SYNTH_R4", "--batch", bid, "--out", str(rad_out)])
            self.assertEqual(rc, 0, rad)
            r_items = [json.loads(ln) for ln in rad_out.read_text(encoding="utf-8").splitlines() if ln.strip()]
            r_codes = {f.get("check") for f in r_items}
            self.assertIn("glossary_longest_match", r_codes)
            self.assertIn("reverse_glossary_leak", r_codes)
            self.assertIn("mixed_source_target", r_codes)
            self.assertIn("double_bracket", r_codes)
            self.assertIn("duplicate_paragraph", r_codes)
            self.assertIn("zh_ocr_artifact", r_codes)
            for f in r_items:
                fc = f.get("check")
                if fc in {"glossary_longest_match", "reverse_glossary_leak", "mixed_source_target", "double_bracket", "duplicate_paragraph", "zh_ocr_artifact"}:
                    self.assertEqual(f.get("severity"), "info", f)

            # A patch prepared before this edit must leave it intact.
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt.replace("chạy ra", "bước ra"), encoding="utf-8", newline="\n")
            pf = bd / "staging" / "patch.json"
            pf.write_text(json.dumps({"expected_before_sha": rsha, "hunks": [{"chapter_id": 1, "expected_before": "bước ra", "after": "chạy ra"}]}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx:
                guarded_patch._dispatch(["--workspace", str(ws), "apply-reader", "--novel", "SYNTH_R4", "--batch", bid, "--patch-file", str(pf)])
            self.assertEqual(ctx.exception.code, "BEFORE_SHA_MISMATCH")
            self.assertIn("bước ra", (bd / "Reader_CURRENT.txt").read_text("utf8"))

            # Custom template NEW-10 + R04-05 every_n_chapters
            with self.assertRaises(c.UNTWError) as ctx:
                export._safe_format_template("{chapter.__class__}", {"chapter": 1, "title": "T"}, frozenset({"chapter", "title"}), label="test")
            self.assertEqual(ctx.exception.code, "INVALID_TEMPLATE_FIELD")
            self.assertEqual(export._safe_format_template("Ch {chapter}: {title}", {"chapter": 1, "title": "A"}, frozenset({"chapter", "title"}), label="test"), "Ch 1: A")
            self.assertIn("every_n_chapters", export.ALLOWED_SPLIT_MODES)

            # scan-adoption-inputs draft vs posted distinction
            drop = ws / "_adopt_u"
            drop.mkdir()
            (drop / "draft_unposted.txt").write_text("Chapter 1: Hello\n", encoding="utf-8")
            (drop / "posted_v1.txt").write_text("Chapter 1: Hello\n", encoding="utf-8")
            (drop / "raw_source.txt").write_text("第1章 你好\n", encoding="utf-8")
            rc, sa, _ = batch._dispatch(["--workspace", str(ws), "scan-adoption-inputs", "--paths", str(drop)])
            self.assertEqual(rc, 0, sa)
            hints = {Path(f["path"]).name: f["kind_hint"] for f in sa["files"]}
            self.assertEqual(hints["draft_unposted.txt"], "translated_draft_candidate")
            self.assertEqual(hints["posted_v1.txt"], "posted_chapters_candidate")
            self.assertEqual(hints["raw_source.txt"], "raw_source_text")
            self.assertIn("ADOPTED_EXTERNAL_POSTED", sa["adoption_policy_note"])

class TestBuild2WP5SurgicalPostedErrataUNTW(unittest.TestCase):
    """Coverage of WP5 2-scope POSTED errata on UNTW: auto-backup, WAL CHAPTER_MAP, --publish-only, --chapters, sweep-posted."""

    def test_surgical_errata_and_readonly_family(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp).resolve())
            rc, _, _ = batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", "SYNTH_UERR", "--source-lang", "zh", "--target-lang", "vi", "--primary-genre", "cultivation_eastern_fantasy"])
            self.assertEqual(rc, 0)
            nd = ws / "novels" / "SYNTH_UERR"
            prof_p = nd / "NOVEL_PROFILE.json"
            prof = json.loads(prof_p.read_text(encoding="utf-8"))
            prof["source_authority_state"] = "PINNED_PRIMARY"
            prof_p.write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            rc, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_UERR", "--range", "1-3"])
            self.assertEqual(rc, 0, st)
            bid = st["batch_id"]
            bd = nd / "batches" / bid
            rdr_txt = "Chương 1: Một\n\nLỗi cũ ở chương một.\n\nChương 2: Hai\n\nNội dung chương hai.\n\nChương 3: Ba\n\nLỗi cũ ở chương ba.\n"
            (bd / "RAW0.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt, encoding="utf-8", newline="\n")
            rsha = c.sha256_file(bd / "Reader_CURRENT.txt")
            bs = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs["raw0_sha"] = rsha
            bs["reader_current_sha"] = rsha
            source = bd / "SOURCE_CLEAN.txt"
            source.write_bytes("第1章 一\n第一章有旧错。\n第2章 二\n这一章没问题。\n第3章 三\n第三章也有旧错。\n".encode())
            bs.update(source_clean_sha=c.sha256_file(source))
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            # Retired commands must not create local posting authority.
            with self.assertRaises(c.UNTWError):
                batch._dispatch(["--workspace", str(ws), "mark-posted", "--novel", "SYNTH_UERR", "--batch", bid, "--chapters", "1,3"])
            pat_f = bd / "staging/pat_err.json"
            pat_f.write_text(json.dumps({"family_id": "ERR_OLD", "patterns": ["Lỗi cũ"]}), encoding="utf8")
            hits = bd / "staging/hits.jsonl"
            args = ["--workspace", str(ws), "sweep-family", "--novel", "SYNTH_UERR", "--batch", bid,
                    "--pattern-file", str(pat_f), "--out", str(hits)]
            rdr_sha_before = c.sha256_file(bd / "Reader_CURRENT.txt")
            rc, sp_res, _ = radar._dispatch(args)
            self.assertEqual([json.loads(row)["chapter_id"] for row in hits.read_text("utf8").splitlines()], [1, 3])
            saved = hits.read_bytes()
            with self.assertRaises(c.UNTWError) as collision:
                radar._dispatch(args)
            self.assertEqual(collision.exception.code, "OUTPUT_ALREADY_EXISTS")
            self.assertEqual(hits.read_bytes(), saved)
            self.assertEqual(c.sha256_file(bd / "Reader_CURRENT.txt"), rdr_sha_before)
            # Preserve the handed-off copy when repairing only chapters 1 and 3.
            archived = nd / "history/first_edition.txt"
            archived.write_bytes((bd / "Reader_CURRENT.txt").read_bytes())
            pf = bd / "staging" / "err_patch.json"
            pf.write_text(json.dumps({
                "expected_before_sha": rsha,
                "hunks": [
                    {"chapter_id": 1, "expected_before": "Lỗi cũ ở chương một.", "after": "Bản đã vá ở chương một."},
                    {"chapter_id": 3, "expected_before": "Lỗi cũ ở chương ba.", "after": "Bản đã vá ở chương ba."},
                ],
            }), encoding="utf-8")
            # The historical override can no longer be used.
            with self.assertRaises(c.UNTWError) as ctx_bare:
                guarded_patch._dispatch([
                    "--workspace", str(ws), "apply-reader",
                    "--novel", "SYNTH_UERR", "--batch", bid, "--patch-file", str(pf),
                    "--ceo-override-posted",
                ])
            self.assertEqual(ctx_bare.exception.code, "CLI_USAGE_ERROR")

            rc, ap, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "apply-reader",
                "--novel", "SYNTH_UERR", "--batch", bid, "--patch-file", str(pf),
            ])
            self.assertEqual(rc, 0, ap)
            self.assertEqual(c.sha256_file(archived), rsha)
            after_sha = ap["after_sha"]
            exp_dir = bd / "exports" / "errata_c1_3"
            rc, exp_res, _ = export._dispatch([
                "--workspace", str(ws), "w5-export",
                "--novel", "SYNTH_UERR", "--batch", bid,
                "--chapters", "1,3", "--publish-only",
                "--out-dir", str(exp_dir),
                "--publish-format", "markdown",
            ])
            self.assertEqual(rc, 0, exp_res)
            self.assertFalse((exp_dir / "FULL_Reader.txt").exists())
            # Tier-1 Blind QA P2 guards: width bomb blocked, not_posted classified as draft, E04 compound review advisory
            with self.assertRaises(c.UNTWError):
                export._safe_format_template("{chapter:9999999d}", {"chapter": 1}, allowed_fields={"chapter"}, label="test")
            self.assertEqual(batch._classify_adoption_hint(Path("Reader_not_posted.txt"), None), "translated_draft_candidate")
            e04 = guarded_patch._find_related_compound_review_candidates(
                [
                    {"canonical_id": "T1", "source": "星辰", "target": "Tinh Thần", "decision_status": "approved", "target_lock": "ceo_lock"},
                    {"canonical_id": "T2", "source": "星辰秘术", "target": "Bí thuật Sao Trời", "decision_status": "approved", "target_lock": "open"},
                    {"canonical_id": "T3", "source": "千手星辰", "target": "Thiên Thủ Tinh Thần", "decision_status": "approved", "target_lock": "open"},
                    {"canonical_id": "T4", "source": "月光", "target": "Ánh Trăng", "decision_status": "approved", "target_lock": "open"},
                ],
                {"星辰"},
            )
            self.assertEqual([x["compound_canonical_id"] for x in e04], ["T2"])


class TestBuild2WP6VersionDocsAndQuickStartPDFs(unittest.TestCase):
    """Coverage of WP6: UNTW v1.4.0 version parity, bilingual Quick Start PDFs, flexible non-manifest tracking, and wheel exclusion."""

    def test_untw_version_and_bilingual_quick_start_pdfs(self) -> None:
        import subprocess
        import sys
        import tomllib

        untw_py = _REPO_ROOT / "untw.py"
        expected_ver = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        p_ver = subprocess.run([sys.executable, "-B", str(untw_py), "--version"], capture_output=True, text=True)
        self.assertEqual(p_ver.returncode, 0, p_ver.stderr)
        self.assertEqual(p_ver.stdout.strip(), f"untw {expected_ver}")

        p_help = subprocess.run([sys.executable, "-B", str(untw_py), "--help"], capture_output=True, text=True)
        self.assertEqual(p_help.returncode, 0, p_help.stderr)
        self.assertIn(f"UNTW v{expected_ver}", p_help.stdout)

        for rel in ("docs/QUICK_START_EN.pdf", "docs/QUICK_START_VI.pdf"):
            pdf_p = _REPO_ROOT / rel
            self.assertTrue(pdf_p.is_file(), f"Missing {rel}")
            self.assertTrue(pdf_p.read_bytes().startswith(b"%PDF-"), f"Invalid PDF header in {rel}")
            for doc_name in ("README.md", "START_HERE.md"):
                txt = (_REPO_ROOT / doc_name).read_text(encoding="utf-8")
                self.assertIn(rel, txt, f"{doc_name} missing link to {rel}")

        manifest = integrity._compute_core_manifest(_REPO_ROOT)
        self.assertTrue({"docs/QUICK_START_EN.pdf","docs/QUICK_START_VI.pdf"} <= set(manifest))

        pyp = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(pyp["project"]["version"], "2.1.12")
        pkg_data = (pyp.get("tool", {}).get("setuptools", {}) or {}).get("package-data", {})
        flat_vals = " ".join(str(v) for v in pkg_data.values())
        self.assertNotIn("WORKSPACE.json", flat_vals)
        self.assertNotIn("QUICK_START", flat_vals)

    def test_tier2_astra_blind_qa_regressions(self) -> None:
        from core.workflow.helpers import batch, radar

        # Obsolete global sweep cannot overwrite a file
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp).resolve())
            batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", "SYNTH_T2", "--source-lang", "zh", "--target-lang", "vi", "--primary-genre", "cultivation_eastern_fantasy"])
            nd = ws / "novels" / "SYNTH_T2"
            prof_p = nd / "NOVEL_PROFILE.json"
            prof = json.loads(prof_p.read_text(encoding="utf-8"))
            prof["source_authority_state"] = "PINNED_PRIMARY"
            prof_p.write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_T2", "--range", "1-1"])
            bid = st["batch_id"]
            bd = nd / "batches" / bid
            # The obsolete global sweep cannot overwrite a file.
            pat_f = nd / "staging" / "pat_t2.json"
            pat_f.write_text(json.dumps({"family_id": "F1", "patterns": [{"id": "P1", "pattern": "test"}]}), encoding="utf-8")
            ex_out = nd / "staging" / "existing.jsonl"
            ex_out.write_text("KEEP\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_ex:
                radar._dispatch(["--workspace", str(ws), "sweep-posted", "--novel", "SYNTH_T2", "--pattern-file", str(pat_f), "--out", str(ex_out)])
            self.assertEqual(ctx_ex.exception.code, "CLI_USAGE_ERROR")
            self.assertEqual(ex_out.read_text(encoding="utf-8"), "KEEP\n")

class TestReviewRoutes(unittest.TestCase):
    def test_new_and_w6_review_scope(self):
        workflow = Path(__file__).resolve().parents[1]
        new = (workflow / "stages/NEW.md").read_text("utf8")
        w6 = (workflow / "stages/W6_LEARNING.md").read_text("utf8")
        card = (workflow / "subagents/independent-qa-reviewer.md").read_text("utf8")
        tasks = (_REPO_ROOT / "docs/GEMINI_TASK_USER_SKILL.md").read_text("utf8")
        takeover = new.split("3. **Takeover:**", 1)[1].split("4. **", 1)[0]
        self.assertIn("before importing", takeover)
        self.assertIn("proposed merge", takeover)
        blind, primary = new.split("**Blind read**", 1)[1].split("**Primary QA**", 1)
        for item in ("AGENTS.md", "mid-tier High", "flagship", "large tables"):
            self.assertIn(item, blind)
        self.assertIn("one tier or one call", primary)
        self.assertIn("before reading Canon", primary)
        cross = w6.split("**Profile changes:**", 1)[1].split("**Master, CAST, KEEP:", 1)[0]
        for name in ("NOVEL_PROFILE.json", "CANON_STYLE.md", "DOMAIN_ERRORS_AND_LORE.md"):
            self.assertIn(name, blind)
            self.assertIn(name, cross)
        self.assertIn("all three current files plus the diff", cross)
        onboarding = card.split("## Section `NEW / W1`", 1)[1].split("## ", 1)[0]
        reader, reviewer = onboarding.split("**Primary NEW QA**", 1)
        self.assertIn("unverified", reader)
        self.assertIn("flagship", reviewer)
        learning = card.split("## Section `W6 & Knowledge`", 1)[1].split("## ", 1)[0]
        self.assertIn("all three current files", learning)
        self.assertIn("one scene that must change and one that must stay", learning)
        route = tasks.split("Follow NEW.md", 1)[1].split("W4", 1)[0]
        for item in ("mid-tier High blind read", "fresh flagship QA", "one tier or call", "all three current files"):
            self.assertIn(item, route)

    def test_upgrade_two_part_guide(self):
        upgrade = (_REPO_ROOT / "UPGRADE.md").read_text("utf8")
        changelog = (_REPO_ROOT / "CHANGELOG.md").read_text("utf8")
        comm = (_REPO_ROOT / "core/workflow/COMMUNICATION_PROTOCOL.md").read_text("utf8")
        cli = (_REPO_ROOT / "core/workflow/helpers/CLI_INTERFACE.md").read_text("utf8")
        tasks = (_REPO_ROOT / "docs/GEMINI_TASK_USER_SKILL.md").read_text("utf8")

        latest_cl = changelog.split("## ", 2)[1]
        self.assertTrue(latest_cl.startswith("2.1.12"))
        self.assertIn("Hako Studio", latest_cl)
        history_2111 = changelog.split("## 2.1.11 ", 1)[1].split("## ", 1)[0]
        self.assertIn("newterms.tsv", history_2111)
        history_2110 = changelog.split("## 2.1.10 ", 1)[1].split("## ",1)[0]
        self.assertIn("w2-qa", history_2110)
        history_219 = changelog.split("## 2.1.9 ", 1)[1].split("## ",1)[0]
        self.assertIn("reopen the updated `UPGRADE.md`", history_219)
        self.assertIn("post-`REVIEW`", history_219)
        self.assertIn("**pre-write**", history_219)

        comm_up = comm.split("## During upgrades", 1)[1]
        self.assertIn("`UPGRADE.md` (`## After the upgrade`)", comm_up)
        self.assertIn("foundation_gen", comm_up)
        self.assertIn("NOOP", comm_up)
        self.assertNotIn("no v1 books", comm_up)
        self.assertIn("W1–W4", comm_up)

        mig_row = next(line for line in cli.splitlines() if line.startswith("| `migrate-novel` |"))
        for key in ("terms", "relations", "canon_style", "domain_errors", "profile_notes", "replace the entire", "canonical_id", "`uses`", "`senses`", "full revised", "`[]` clears it"):
            self.assertIn(key, mig_row)

        self.assertIn("reopen the updated `UPGRADE.md`", upgrade)
        self.assertIn("reopen the updated `UPGRADE.md`", tasks)
        self.assertIn("hydrated verified sandbox", tasks)
        self.assertNotIn("only for v1 books", upgrade)
        self.assertNotIn("only for v1 books", tasks)
        self.assertNotIn("or `--clean-config`", tasks)
        for token in ("Part 2A", "Part 2B", "Part 2C", "foundation_gen", "`--clean-config` separately"):
            self.assertIn(token, tasks)

        new_txt = (_REPO_ROOT / "core/workflow/stages/NEW.md").read_text("utf8")
        self.assertIn("foundation_gen", new_txt)

        after = upgrade.split("\n## After the upgrade\n", 1)[1]
        intro = after.split("\n### Part 1", 1)[0] if "\n### Part 1" in after else after.split("\n### Part 2", 1)[0]
        if "\n### Part 1 — Latest-Release Project Delta" not in after:
            self.assertNotIn("an active **Latest-Release Project Delta** applies below", intro)
        for req in (
            "Single combined question for undecided books",
            "current_foundation_gen",
            "foundation_review_novels",
            "PENDING_UPGRADES_SCAN_UNAVAILABLE",
            "NOOP",
            "BATCH_STATE.json",
            "open `W2–W5` batch",
            "report as deferred",
            "never auto-close batches",
            "Ask **once in plain language**",
            "Keep Drive write consent separate",
        ):
            self.assertIn(req, intro)
        if "\n### Part 1 — Latest-Release Project Delta" in after:
            delta = after.split("\n### Part 1 — Latest-Release Project Delta", 1)[1].split("\n### Part 2 — Permanent General Guide", 1)[0]
            self.assertIn("Delete this block cleanly on the next Core-only release", delta)
            self.assertIn("Do not equate the installed Core version", delta)
            self.assertIn("unclosed `W2–W5` batch", delta)
        general = after.split("### Part 2 — Permanent General Guide", 1)[1]
        v1_part, rest_v2 = general.split("#### B. Older `v2` Foundation Profile Refresh", 1)
        v2_part, v2c_part = rest_v2.split("#### C. Recovery & Rollback", 1)
        for req in ("batch migrate-novel", "--patch-file FILE", "CLI_INTERFACE.md", "after `REVIEW`", "never a Master migration", "eligible `W2/W3` batches", "Chaining `2A → 2B`"):
            self.assertIn(req, v1_part)
        for req in (
            "Never scan `user_config/` or open Hako config or any other novel's files",
            "Never edit `history/` manually",
            "discovering a defect outside these 3 files never grants write permission",
            "unclosed `W2–W5` batch",
            "ahead_of_core",
            "custom user guides under `user_config/presets/` take precedence over bundled",
            "only Main and primary QA may read the exact non-secret style guide resolved by this project",
            "real path stays under `user_config/presets/`",
            "receives the verified project guides",
            "compare a scene where it applies with one where it might fail in this book",
            "Remove any legacy rule forbidding AI from reading plot secrets",
            "separate consent required",
            "`--id` filters preview output",
            "explicit separate user request",
            "only when explicitly requested by the user",
            "probe-source --novel ID` stops if `primary_genre` is missing",
            "Never add `legacy_source_inventory_ref`",
            "effective_config.preset_snapshot_sha256",
            "Zero-content-edit fast path",
            "write `NOVEL_PROFILE.json`",
            "LAST",
            "diagnose --novel ID --json",
            "never hand the full `Upgrade` card",
            "marks external targets `unverified`",
            "inherit` only when Main is also `flagship`",
            "Combine both tasks into **1 single independent review pass**",
            "Keep changes unwritten as a draft when independence is missing",
            "If primary QA returns `NEEDS_FIX`",
            "obtain one confirmation for the corrected drafts before writing",
            "do not add a third pass",
            "never self-approve",
            "exact version cleared by QA or explicitly approved by the user after correction",
            "structural verification only",
        ):
            self.assertIn(req, v2_part)
        self.assertIn("additionalProperties: false", v2c_part)
        self.assertIn("foundation_gen", v2c_part)
        i_blind = v2_part.index("mid-tier High` blind read")
        i_main = v2_part.index("Main verifies external targets and fixes confirmed errors")
        i_flagship = v2_part.index("fresh `flagship` primary QA")
        self.assertTrue(i_blind < i_main < i_flagship)

    def test_each_stage_has_real_module(self):
        workflow = Path(__file__).resolve().parents[1]
        root = workflow.parents[1]
        self.assertFalse(
            lint_harness.has_live_retired_entries(workflow / "subagents/qa"),
            "Retired subagents/qa/ directory must not contain live files or symlinks",
        )
        role_path = workflow / "subagents/independent-qa-reviewer.md"
        self.assertTrue(role_path.is_file())
        role = role_path.read_text(encoding="utf-8")
        for marker in ("read_parts", "--debug-json", "mid-tier High", "Zero-Shell", "--delta-from"):
            self.assertIn(marker, role)
        for section in ("NEW / W1", "W2", "W3", "W4", "W5", "W6 & Knowledge", "Upgrade"):
            self.assertIn(f"## Section `{section}`", role)
        single_rel = role_path.relative_to(root).as_posix()
        for stage in ("NEW", "W2", "W3", "W4", "W5", "W6", "upgrade"):
            caller = root / "UPGRADE.md" if stage == "upgrade" else next((workflow / "stages").glob(stage + "*.md"))
            text = caller.read_text(encoding="utf-8")
            self.assertTrue(
                single_rel in text or "../subagents/independent-qa-reviewer.md" in text,
                f"{caller.name} missing consolidated QA role link",
            )
            self.assertNotIn("subagents/qa/", text, f"{caller.name} still references retired subagents/qa/")
        for extra in (root / "AGENTS.md", workflow / "stages/W1_SOURCE.md"):
            self.assertNotIn("subagents/qa/", extra.read_text(encoding="utf-8"))


class TestRoutes217(unittest.TestCase):
    def test_reader_contract(self):
        from pathlib import Path
        w=Path(__file__).resolve().parents[1]
        d=w.parent if w.parent.name!="core" else w.parent.parent
        cli=(w/"helpers/CLI_INTERFACE.md").read_text("utf8")
        qa=(w/"subagents/independent-qa-reviewer.md").read_text("utf8")
        for name in ("AGENTS.md","docs/GEMINI_TASK_USER_SKILL.md","README.md"):
            data=(d/name).read_text("utf8")
            self.assertNotRegex(data,r"1–3 (?:người|peers?|concurrent|equal)")
            if name == "README.md":
                self.assertNotIn("429", data)
            else:
                self.assertIn("429", data)
                self.assertNotIn("confirms quota recovery", data)
        self.assertIn("web_root_count", cli)
        self.assertIn("w2-qa", cli)
        self.assertIn("dropped_variants", qa)
        for data in (qa,(w/"stages/W4_READER_QA.md").read_text("utf8")):
            for token in ("6","10","Native","Delta"):
                self.assertIn(token,data)
        for token in ("--report-notes","missing_keys","before_diff","adaptive","OK_WITH_WARNINGS","--same-worker-prev"):
            self.assertIn(token,cli)
        w4=(w/"stages/W4_READER_QA.md").read_text("utf8")
        handoff=w4.split("**After acceptance:**", 1)[1]
        for token in ("render-report","close","accept-w4","diff_report"):
            self.assertIn(token,handoff)
        self.assertNotIn("replace the old report link",w4)
        self.assertNotIn("--report-notes",qa)
        self.assertIn("open_errors",qa)
        self.assertIn("needs_research",(w/"subagents/w2-glossary-miner.md").read_text("utf8"))


class TestDocsParity2112Delta(unittest.TestCase):
    def test_p1_5_tasks_skill_gate_ko_and_429_parity(self):
        tasks = (_REPO_ROOT / "docs/GEMINI_TASK_USER_SKILL.md").read_text("utf8")
        agents = (_REPO_ROOT / "AGENTS.md").read_text("utf8")
        w3 = (_REPO_ROOT / "core/workflow/stages/W3_DIRECT_TRANSLATION.md").read_text("utf8")
        self.assertNotRegex(tasks, r"(?i)before each gate[^\n]*skim")
        comm_line = next(
            line for line in tasks.splitlines()
            if "core/workflow/COMMUNICATION_PROTOCOL.md" in line and line.lstrip().startswith("-")
        )
        for pat in (r"(?i)unread", r"(?i)changed", r"(?i)new session", r"(?i)compaction|interruption"):
            self.assertRegex(comm_line, pat)
        shared_open = tasks.split("## UNTW · Shared instructions", 1)[1].split("\n\n", 2)[1]
        for pat in (
            r"(?i)stale reset",
            r"(?i)absent from the list[^\n]*one unfinished ID",
            r"(?i)Stop on another 429",
            r"(?i)batch resume",
            r"(?i)skip completed work",
        ):
            self.assertRegex(shared_open, pat)
        self.assertRegex(tasks, r"25\.2[–-]33\.6k\s+ko")
        self.assertIn("25.2–33.6k", agents)
        self.assertIn("25.2–33.6k", w3)

    def test_p2_8_new_stage_source_hygiene_state(self):
        new_txt = (_REPO_ROOT / "core/workflow/stages/NEW.md").read_text("utf8")
        schema = json.loads((_REPO_ROOT / "core/workflow/schemas/NOVEL_PROFILE.v2.schema.json").read_text("utf8"))
        enum_vals = schema["properties"]["source_hygiene_state"]["enum"]
        init_sec = new_txt.split("## Initialization, Adoption & Review Before W1", 1)[1]
        self.assertIn("source_hygiene_state", init_sec)
        for val in enum_vals:
            self.assertIn(val, init_sec)

    def test_p2_9_zh_qa_guide_slang_and_literal_distinction(self):
        qa = (_REPO_ROOT / "presets/source_languages/zh/qa_guide.md").read_text("utf8")
        sec1 = qa.split("## 1.", 1)[1].split("\n## 2.", 1)[0]
        slang_lines = "\n".join(line for line in sec1.splitlines() if line.startswith("- "))
        required_terms = ("闷骚", "傲娇", "子弹时间", "碰瓷", "肥羊", "出生", "豹", "诗人", "拉矢", "翔")
        for term in required_terms:
            self.assertIn(term, slang_lines)
        self.assertRegex(slang_lines, r"(?i)never assume every occurrence is[^\n]*(?:slang|meme)")
        self.assertRegex(slang_lines, r"(?i)literal")
        self.assertNotRegex(slang_lines, r"[\u00c0-\u00ff\u0102-\u01b0\u1ea0-\u1ef9]")
        # Verify zh preset resolves cleanly for a non-Vietnamese target (en)
        warnings: list[str] = []
        guide_paths = batch.resolve_guide_paths(
            _REPO_ROOT,
            {"source_language": "zh", "target_language": "en", "primary_genre": "generic_prose"},
            warnings,
        )
        self.assertEqual(warnings, [])
        self.assertEqual(Path(guide_paths[0]), _REPO_ROOT / "presets/source_languages/zh/qa_guide.md")
        self.assertEqual(Path(guide_paths[1]), _REPO_ROOT / "presets/target_languages/en/style_guide.md")

    def test_p2_10_w6_qa_card_scope(self):
        card = (_REPO_ROOT / "core/workflow/subagents/independent-qa-reviewer.md").read_text("utf8")
        w6_stage = (_REPO_ROOT / "core/workflow/stages/W6_LEARNING.md").read_text("utf8")
        w6 = card.split("## Section `W6 & Knowledge`", 1)[1].split("\n## ", 1)[0]
        intro = w6.splitlines()[1]
        for tok in ("Profile", "Canon", "active mixins", "A future chapter unavailable on Tasks is no defect"):
            self.assertIn(tok, intro)
        self.assertIn("all three current files", w6)
        self.assertRegex(w6, r"(?i)Master, CAST or KEEP alone[^\n]*add ID slices and scenes[^\n]*Domain is not required")
        self.assertIn("No need to add Domain", w6_stage)

    def test_hako_studio_distribution(self):
        import os

        def files(folder):
            return {p.relative_to(folder).as_posix(): p for p in folder.rglob("*")
                    if p.is_file() and not c.os_metadata(p)}

        local = files(_REPO_ROOT / "tools/hako_extension")
        expected = {"README.md", "manifest.json", "panel.html", "panel.css",
                    "panel.js", "shared.js", "content.js", "sw.js",
                    *(f"icons/icon{size}.png" for size in (16, 32, 48, 128))}
        self.assertEqual(set(local), expected)
        # A standalone checkout has no sibling project. A joint build supplies the original.
        if source := os.environ.get("HAKO_STUDIO_SOURCE"):
            original = files(Path(source))
            self.assertEqual(set(original), expected)
            for name in sorted(expected):
                with self.subTest(file=name):
                    self.assertEqual(local[name].read_bytes(), original[name].read_bytes())

    def test_readme_hako_chapter_management_scope(self):
        readme = (_REPO_ROOT / "README.md").read_text("utf8")
        bullet = next(line for line in readme.splitlines() if "**Manage chapters:**" in line)
        self.assertNotIn("Edit the title, text or completion status", bullet)
        self.assertNotIn("Select several chapters within one volume for deletion", bullet)
        self.assertRegex(bullet, r"(?i)preserving[^\n]*completion status")
        self.assertRegex(bullet, r"(?i)delete one chapter at a time")
        self.assertIn("moderator", bullet)

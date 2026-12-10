"""BUILD 2 parity tests (WP4–WP6) for UNTW v1.2.0 — fast, isolated tempfile sandboxes."""

from __future__ import annotations

import concurrent.futures
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c
from core.workflow.helpers import batch, export, guarded_patch, integrity, radar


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
        rc, out, _ = batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", novel_id, "--source-lang", src_lang, "--target-lang", tgt_lang, "--primary-genre", "cultivation_eastern_fantasy", "--w3-lane", "agent_direct"])
        self.assertEqual(rc, 0, out)
        nd = ws / "novels" / novel_id
        prof_p = nd / "NOVEL_PROFILE.json"
        prof = json.loads(prof_p.read_text(encoding="utf-8"))
        prof["source_authority_state"] = "PINNED_PRIMARY"
        prof_p.write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return nd

    def test_g08_g12_build_review_pkg_and_validate_check_only(self) -> None:
        # G12 Cold-Shelf exists and is language-neutral
        rc_idx = _REPO_ROOT / "presets" / "RARE_CASE_INDEX.md"
        self.assertTrue(rc_idx.is_file())
        rc_txt = rc_idx.read_text(encoding="utf-8")
        self.assertIn("NEVER_COLD_SHELF", rc_txt)
        self.assertIn("RC-01", rc_txt)

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp))
            nd = self._init_novel(ws, "SYNTH_G08")
            rc, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_G08", "--range", "1-2", "--session", "S1", "--w3-lane", "agent_direct"])
            self.assertEqual(rc, 0, st)
            bid = st["batch_id"]
            bd = nd / "batches" / bid

            src_p = nd / "SOURCE" / "ORIGINAL" / "c1_2.txt"
            src_p.write_text("第1章 开端\n\n林风拔出长剑。\n\n第2章 续篇\n\n林风继续前进。\n", encoding="utf-8", newline="\n")
            rc, cs, _ = batch._dispatch(["--workspace", str(ws), "check-source", "--novel", "SYNTH_G08", "--batch", bid, "--source", str(src_p)])
            self.assertEqual(rc, 0, cs)
            shutil.copy2(src_p, bd / "SOURCE_CLEAN.txt")

            # Verify W2 delivery for agent_direct
            from core.workflow.adapters.agent_direct import AgentDirectAdapter
            mg_doc = json.loads((nd / "MASTER_GLOSSARY.json").read_text(encoding="utf-8"))
            prof_doc = json.loads((nd / "NOVEL_PROFILE.json").read_text(encoding="utf-8"))
            d1 = bd / "deliveries" / "d1"
            d1.mkdir(parents=True, exist_ok=True)
            AgentDirectAdapter().serialize_delivery(
                out_dir=d1,
                source_clean_path=bd / "SOURCE_CLEAN.txt",
                master_glossary=mg_doc,
                novel_profile=prof_doc,
                style_text=(nd / "STYLE_GUIDE.md").read_text(encoding="utf-8") if (nd / "STYLE_GUIDE.md").is_file() else "Neutral",
                batch_id=bid,
            )
            w2d = bd / "staging" / "w2d.json"
            w2d.write_text(json.dumps({"decisions": []}), encoding="utf-8")
            rcp = bd / "deliveries" / "rcp.json"
            rcp.write_text(json.dumps({"schema_version": 1, "novel_id": "SYNTH_G08", "edition_id": prof_doc["primary_edition_id"], "batch_id": bid, "delivery_id": "d1", "adapter_id": "agent_direct", "lineage_proven": True, "master_sha256": c.sha256_file(nd / "MASTER_GLOSSARY.json"), "source_clean_sha": c.sha256_file(bd / "SOURCE_CLEAN.txt")}), encoding="utf-8")
            rc, ver, _ = integrity._dispatch(["--workspace", str(ws), "verify-w2-delivery", "--novel", "SYNTH_G08", "--batch", bid, "--out-dir", str(d1), "--delivery-receipt", str(rcp), "--w2-decisions", str(w2d)])
            self.assertEqual(rc, 0, ver)

            # G08: continuous_work_order + slice-window --shared-global + validate-w3-chunk --check-only + w3-record
            rc, pl, _ = batch._dispatch(["--workspace", str(ws), "w3-plan", "--novel", "SYNTH_G08", "--batch", bid, "--mode", "continuous_work_order", "--work-order-id", "WO_01", "--chunk-size", "2"])
            self.assertEqual(rc, 0, pl)
            self.assertEqual(pl["chunks"][0]["execution_mode"], "continuous_work_order")
            cid = pl["chunks"][0]["chunk_id"]

            rc, sw, _ = batch._dispatch(["--workspace", str(ws), "slice-window", "--novel", "SYNTH_G08", "--batch", bid, "--chapters", "1-2", "--mode", "w3-direct", "--shared-global", "--out-dir", str(bd / "staging" / "w3_win")])
            self.assertEqual(rc, 0, sw)
            self.assertTrue(any((bd / "staging" / "w3_win").glob("global_static_prefix_*.md")))

            # Claim chunk via w3-next --mode continuous_work_order so attempt_id & expected_output_relpath exist
            rc, nxt, _ = batch._dispatch(["--workspace", str(ws), "w3-next", "--novel", "SYNTH_G08", "--batch", bid, "--mode", "continuous_work_order", "--max-chunks", "1", "--work-order-id", "WO_01", "--session", "W3_S1"])
            self.assertEqual(rc, 0, nxt)
            self.assertEqual(nxt["mode"], "continuous_work_order")
            chunk_out = nd / nxt["expected_output_relpath"]
            chunk_out.parent.mkdir(parents=True, exist_ok=True)
            # Empty chunk output MUST be rejected by w3-record --status validated!
            chunk_out.write_text("", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_empty:
                batch._dispatch(["--workspace", str(ws), "w3-record", "--novel", "SYNTH_G08", "--batch", bid, "--chunk", cid, "--attempt-id", "1", "--lane-generation", "1", "--status", "validated", "--session", "W3_S1"])
            self.assertEqual(ctx_empty.exception.exit_code, c.EXIT_GATE_BLOCKED)
            chunk_out.write_text("Chương 1: Khởi đầu\n\nLâm Phong rút thanh trường kiếm.\n\nChương 2: Tiếp theo\n\nLâm Phong tiếp tục tiến bước.\n", encoding="utf-8", newline="\n")
            bs_before = (bd / "BATCH_STATE.json").read_bytes()
            rc, chk, _ = integrity._dispatch(["--workspace", str(ws), "validate-w3-chunk", "--novel", "SYNTH_G08", "--batch", bid, "--chunk", cid, "--check-only"])
            self.assertEqual(rc, 0, chk)
            self.assertTrue(chk["check_only"])
            self.assertEqual((bd / "BATCH_STATE.json").read_bytes(), bs_before)

            rc, rec, _ = batch._dispatch(["--workspace", str(ws), "w3-record", "--novel", "SYNTH_G08", "--batch", bid, "--chunk", cid, "--attempt-id", "1", "--lane-generation", "1", "--status", "validated", "--output-sha", chk["output_sha256"], "--session", "W3_S1"])
            self.assertEqual(rc, 0, rec)

            # build-review-pkg strips nested translator_note inside allowlisted fields too
            shutil.copy2(chunk_out, bd / "RAW0.txt")
            shutil.copy2(chunk_out, bd / "Reader_CURRENT.txt")
            items_p = bd / "staging" / "review_items.json"
            items_p.write_text(json.dumps([{"finding_id": "F1", "chapter_id": 1, "context": {"snippet": "ok", "translator_note": "LEAK_SECRET"}}]), encoding="utf-8")
            rc, pkg, _ = batch._dispatch(["--workspace", str(ws), "build-review-pkg", "--novel", "SYNTH_G08", "--batch", bid, "--items", str(items_p), "--out-dir", str(bd / "staging" / "rev_pkg")])
            self.assertEqual(rc, 0, pkg)
            w1_txt = (bd / "staging" / "rev_pkg" / "review_wave_001.json").read_text(encoding="utf-8")
            self.assertNotIn("LEAK_SECRET", w1_txt)
            manifest_p = Path(pkg["manifest_path"])
            self.assertTrue(manifest_p.is_file())
            manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["waves"]), 1)
            self.assertTrue(len(manifest["waves"][0]["review_package_sha256"]) == 64)

    def test_radar_parity_export_new10_r0405_diff_view_adoption_and_unsynced_guard(self) -> None:
        # Chinese numeral shorthand parity
        self.assertEqual(c.parse_chinese_numeral("三百五"), 305)
        self.assertEqual(c.parse_chinese_numeral("三百五", colloquial_shorthand=True), 350)
        self.assertEqual(c.parse_chinese_numeral("一万二千五", colloquial_shorthand=True), 12500)
        self.assertEqual(c.parse_chinese_numeral("三百零五", colloquial_shorthand=True), 305)

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp))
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

            # /wiki NEW-10: --edition, --omit-summaries, escape | and \n
            rc, wk_omit, _ = export._dispatch(["--workspace", str(ws), "glossary-export", "--novel", "SYNTH_R4", "--up-to-chapter", "5", "--omit-summaries"])
            self.assertEqual(rc, 0, wk_omit)
            self.assertEqual(wk_omit["exported_terms"], 2)
            rc, wk, _ = export._dispatch(["--workspace", str(ws), "glossary-export", "--novel", "SYNTH_R4", "--up-to-chapter", "5"])
            self.assertEqual(rc, 0, wk)
            wk_md = wk.get("markdown") or wk.get("content") or ""
            self.assertIn("Pipe\\|Cell", wk_md)
            self.assertNotIn("Line1\nPipe", wk_md)

            # Start batch & test radar advisory checks + diff-view + apply-reader UNSYNCED_MANUAL_EDIT
            rc, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_R4", "--range", "1-2", "--session", "S1"])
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

            # diff-view R04-04: explicit [MISSING] + truncated label
            rc, dv, _ = batch._dispatch(["--workspace", str(ws), "diff-view", "--novel", "SYNTH_R4", "--batch", bid, "--chapters", "1-2", "--layout", "table"])
            self.assertEqual(rc, 0, dv)
            self.assertEqual(dv["missing_source_chapters"], [2])
            self.assertEqual(dv["missing_reader_chapters"], [2])
            self.assertTrue(dv["table_preview_truncated_label"])
            self.assertIn("[MISSING]", dv["preview"])

            # UNSYNCED_MANUAL_EDIT on apply-reader when user edits Reader_CURRENT without /save-edits
            (bd / "Reader_CURRENT.txt").write_text(rdr_txt.replace("chạy ra", "bước ra"), encoding="utf-8", newline="\n")
            pf = bd / "staging" / "patch.json"
            pf.write_text(json.dumps({"expected_before_sha": c.sha256_file(bd / "Reader_CURRENT.txt"), "hunks": [{"chapter_id": 1, "expected_before": "bước ra", "after": "chạy ra"}]}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx:
                guarded_patch._dispatch(["--workspace", str(ws), "apply-reader", "--novel", "SYNTH_R4", "--batch", bid, "--patch-file", str(pf)])
            self.assertEqual(ctx.exception.code, "UNSYNCED_MANUAL_EDIT")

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

    def test_offline_update_reminder_and_zero_network(self) -> None:
        def _forbid_net(*_a: object, **_kw: object) -> None:
            raise AssertionError("Offline update reminder must NEVER call the network!")

        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp))
            with mock.patch.object(socket, "create_connection", _forbid_net), mock.patch.object(urllib.request, "urlopen", _forbid_net):
                self._init_novel(ws, "SYNTH_UREM")
                # Remove seeded prefs to test deterministic dates
                (ws / "user_config" / "USER_PREFERENCES.json").unlink()
                rc, r0, _ = batch._dispatch(["--workspace", str(ws), "check-update-reminder", "--today", "2026-01-01"])
                self.assertEqual(rc, 0)
                self.assertFalse(r0["should_remind"])
                self.assertEqual(r0["reason"], "seeded_first_run")
                self.assertEqual(r0["network_calls"], 0)

                rc, r1, _ = batch._dispatch(["--workspace", str(ws), "check-update-reminder", "--today", "2026-01-20"])
                self.assertFalse(r1["should_remind"])
                self.assertEqual(r1["reason"], "interval_not_elapsed")

                # Active batch suppresses reminder
                rc, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_UREM", "--range", "1-1", "--session", "S1"])
                self.assertEqual(rc, 0)
                self.assertIn("update_reminder", st)
                batch._dispatch(["--workspace", str(ws), "prefs-set", "--mark-update-checked", "--today", "2026-01-01"])
                rc, r_act, _ = batch._dispatch(["--workspace", str(ws), "check-update-reminder", "--today", "2026-02-01"])
                self.assertFalse(r_act["should_remind"])
                self.assertEqual(r_act["reason"], "active_batch_in_progress")
                batch._dispatch(["--workspace", str(ws), "close", "--novel", "SYNTH_UREM", "--batch", st["batch_id"], "--session", "S1", "--force-abandon"])

                # Concurrent check -> strictly 1 winner across threads
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                    futs = [pool.submit(c.check_offline_update_reminder, ws, today_iso="2026-02-01") for _ in range(4)]
                    res_list = [f.result() for f in futs]
                winners = [x for x in res_list if x.get("should_remind")]
                self.assertEqual(len(winners), 1, res_list)
                self.assertIn("31", winners[0]["message"])

                # 2nd call returns False
                rc, r_dup, _ = batch._dispatch(["--workspace", str(ws), "check-update-reminder", "--today", "2026-02-01"])
                self.assertFalse(r_dup["should_remind"])

                # Disabled -> False
                batch._dispatch(["--workspace", str(ws), "prefs-set", "--update-reminder", "off"])
                rc, r_off, _ = batch._dispatch(["--workspace", str(ws), "check-update-reminder", "--today", "2026-06-01"])
                self.assertFalse(r_off["should_remind"])
                self.assertEqual(r_off["reason"], "disabled")

                # Re-enable + reset via --mark-update-checked
                batch._dispatch(["--workspace", str(ws), "prefs-set", "--update-reminder", "on", "--mark-update-checked", "--today", "2026-06-01"])
                rc, r_rst, _ = batch._dispatch(["--workspace", str(ws), "check-update-reminder", "--today", "2026-06-15"])
                self.assertFalse(r_rst["should_remind"])
                self.assertEqual(r_rst["reason"], "interval_not_elapsed")


class TestBuild2WP5SurgicalPostedErrataUNTW(unittest.TestCase):
    """Coverage of WP5 2-scope POSTED errata on UNTW: auto-backup, WAL CHAPTER_MAP, --publish-only, --chapters, sweep-posted."""

    def test_scope1_surgical_errata_and_scope2_readonly_sweep_posted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp))
            rc, _, _ = batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", "SYNTH_UERR", "--source-lang", "zh", "--target-lang", "vi", "--primary-genre", "cultivation_eastern_fantasy", "--w3-lane", "agent_direct"])
            self.assertEqual(rc, 0)
            nd = ws / "novels" / "SYNTH_UERR"
            prof_p = nd / "NOVEL_PROFILE.json"
            prof = json.loads(prof_p.read_text(encoding="utf-8"))
            prof["source_authority_state"] = "PINNED_PRIMARY"
            prof_p.write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            rc, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_UERR", "--range", "1-3", "--session", "S1"])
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
            bs["lifecycle_flags"]["release_ready"] = True
            bs["lifecycle_flags"]["semantic_verified"] = True
            for ch_k in ("1", "2", "3"):
                bs["chapters"][ch_k]["state"] = "verified"
                bs["chapters"][ch_k]["input_sha256"] = rsha
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            # Mark ch 1,3 posted using discrete --chapters
            rc, mp, _ = batch._dispatch(["--workspace", str(ws), "mark-posted", "--novel", "SYNTH_UERR", "--batch", bid, "--chapters", "1,3", "--reader", str(bd / "Reader_CURRENT.txt")])
            self.assertEqual(rc, 0, mp)

            # Scope 2: read-only sweep-posted finds ch 1 & 3 with 0 mutations
            pat_f = nd / "staging" / "pat_err.json"
            pat_f.parent.mkdir(parents=True, exist_ok=True)
            pat_f.write_text(json.dumps({"family_id": "ERR_OLD", "patterns": ["Lỗi cũ"]}), encoding="utf-8")
            rc, sp_res, _ = radar._dispatch(["--workspace", str(ws), "sweep-posted", "--novel", "SYNTH_UERR", "--pattern-file", str(pat_f)])
            self.assertEqual(rc, 0, sp_res)
            self.assertTrue(sp_res["read_only"])
            self.assertEqual(sp_res["total_hits"], 2)
            self.assertEqual([h["chapter_id"] for h in sp_res["hits"]], [1, 3])
            self.assertEqual(c.sha256_file(bd / "Reader_CURRENT.txt"), rsha)

            # Scope 1: apply-reader --ceo-override-posted --reason auto-backs up & updates CHAPTER_MAP.csv atomically!
            pf = bd / "staging" / "err_patch.json"
            pf.write_text(json.dumps({
                "expected_before_sha": rsha,
                "hunks": [
                    {"chapter_id": 1, "expected_before": "Lỗi cũ ở chương một.", "after": "Bản đã vá ở chương một."},
                    {"chapter_id": 3, "expected_before": "Lỗi cũ ở chương ba.", "after": "Bản đã vá ở chương ba."},
                ],
            }), encoding="utf-8")
            # Bare --ceo-override-posted WITHOUT --reason MUST fail closed on POSTED chapter!
            with self.assertRaises(c.UNTWError) as ctx_bare:
                guarded_patch._dispatch([
                    "--workspace", str(ws), "apply-reader",
                    "--novel", "SYNTH_UERR", "--batch", bid, "--patch-file", str(pf),
                    "--ceo-override-posted",
                ])
            self.assertEqual(ctx_bare.exception.exit_code, c.EXIT_CONFLICT)

            rc, ap, _ = guarded_patch._dispatch([
                "--workspace", str(ws), "apply-reader",
                "--novel", "SYNTH_UERR", "--batch", bid, "--patch-file", str(pf),
                "--ceo-override-posted", "--reason", "Confirmed errata C1 & C3",
            ])
            self.assertEqual(rc, 0, ap)
            self.assertEqual(ap["updated_posted_chapters"], [1, 3])
            bak_p = nd / ap["posted_backup_relpath"]
            self.assertTrue(bak_p.is_file())
            self.assertEqual(c.sha256_file(bak_p), rsha)

            # Refresh release_ready binding on new SHA & export --chapters 1,3 --publish-only!
            after_sha = ap["after_sha"]
            bs2 = json.loads((bd / "BATCH_STATE.json").read_text(encoding="utf-8"))
            bs2["lifecycle_flags"]["release_ready"] = True
            for ch_k in ("1", "2", "3"):
                bs2["chapters"][ch_k]["state"] = "verified"
                bs2["chapters"][ch_k]["input_sha256"] = after_sha
            (bd / "BATCH_STATE.json").write_text(json.dumps(bs2, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            exp_dir = bd / "exports" / "errata_c1_3"
            rc, exp_res, _ = export._dispatch([
                "--workspace", str(ws), "w5-export",
                "--novel", "SYNTH_UERR", "--batch", bid,
                "--chapters", "1,3", "--publish-only",
                "--out-dir", str(exp_dir),
                "--ceo-override-posted", "--reason", "Publish errata C1 & C3",
            ])
            self.assertEqual(rc, 0, exp_res)
            self.assertFalse((exp_dir / "FULL_Reader.txt").exists())
            rcpt = json.loads((exp_dir / "export_receipt.json").read_text(encoding="utf-8"))
            self.assertTrue(rcpt["publish_only"])
            self.assertTrue(rcpt["full_reader_omitted"])
            self.assertEqual(rcpt["publish_chapters"], [1, 3])
            self.assertEqual(rcpt["reader_current_sha"], after_sha)

            # Batch with valid --publish-only receipt MUST close cleanly (P1 #5)!
            rc_cl, cl_res, _ = batch._dispatch(["--workspace", str(ws), "close", "--novel", "SYNTH_UERR", "--batch", bid, "--session", "S1"])
            self.assertEqual(rc_cl, 0, cl_res)

            # Tier-1 Blind QA P2 guards: width bomb blocked, <br> escaped, not_posted classified as draft, E04 compound review advisory
            with self.assertRaises(c.UNTWError):
                export._safe_format_template("{chapter:9999999d}", {"chapter": 1}, allowed_fields={"chapter"}, label="test")
            self.assertEqual(export._md_escape_cell("A<br>B|C"), "A&lt;br&gt;B\\|C")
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
    """Coverage of WP6: UNTW v1.3.0 version parity, bilingual Quick Start PDFs, flexible non-manifest tracking, and wheel exclusion."""

    def test_untw_version_and_bilingual_quick_start_pdfs(self) -> None:
        import subprocess
        import sys
        import tomllib
        from core.workflow.helpers import integrity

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

        # docs/ intentionally excluded from tracked Core manifest & wheel package-data for flexible future replacement
        manifest = integrity._compute_core_manifest(_REPO_ROOT)
        self.assertFalse(any(k.startswith("docs/") for k in manifest))

        pyp = tomllib.loads((_REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(pyp["project"]["version"], "1.3.0")
        pkg_data = (pyp.get("tool", {}).get("setuptools", {}) or {}).get("package-data", {})
        flat_vals = " ".join(str(v) for v in pkg_data.values())
        self.assertNotIn("WORKSPACE.json", flat_vals)
        self.assertNotIn("QUICK_START", flat_vals)

    def test_tier2_astra_blind_qa_regressions(self) -> None:
        from core.workflow.adapters import _base, ainiee, galtransl
        from core.workflow.helpers import batch, export, radar

        mg = {
            "terms": [
                {"canonical_id": "T1", "source": "纽约", "target": "New York", "decision_status": "approved", "target_lock": "ceo_lock",
                 "deprecated_targets": [{"stale_target": "York", "replacement": "Y"}]},
            ]
        }
        # 1. agent_direct Branch C check_pairs=False must not raise UnboundLocalError
        b_errs = _base.verify_projected_glossary_semantics(
            projected_pairs=(),
            master_glossary=mg,
            source_text="纽约",
            artifact_label="lane_b_contract.json",
            w2_decisions={"w4_watchlist": [{"term_source": "短", "branch": "C"}]},
            check_pairs=False,
        )
        self.assertEqual(b_errs, [])

        # 2. GalTransl & AiNiee block substring mutation of ceo_lock target ("York" -> "Y" corrupts "New York")
        with tempfile.TemporaryDirectory() as tmp:
            gd = Path(tmp) / "gal"
            gd.mkdir()
            (gd / "SOURCE_CLEAN.txt").write_text("第1章\n\n纽约\n", encoding="utf-8", newline="\n")
            (gd / "TRANSLATOR_BRIEF.md").write_text("# Brief\n", encoding="utf-8", newline="\n")
            (gd / "GPT字典.txt").write_text("纽约\tNew York\tlocation\n", encoding="utf-8", newline="\n")
            (gd / "preDict.txt").write_text("", encoding="utf-8", newline="\n")
            (gd / "postDict.txt").write_text("York\tY\n", encoding="utf-8", newline="\n")
            g_errs = galtransl.GalTranslAdapter().verify_delivery(delivery_dir=gd, master_glossary=mg, novel_profile={})
            self.assertTrue(any("ceo_lock" in e for e in g_errs), g_errs)

            ad = Path(tmp) / "ainiee"
            ad.mkdir()
            (ad / "SOURCE_CLEAN.txt").write_text("第1章\n\n纽约\n", encoding="utf-8", newline="\n")
            (ad / "TRANSLATOR_BRIEF.md").write_text("# Brief\n", encoding="utf-8", newline="\n")
            (ad / "prompt_dictionary.json").write_text(json.dumps([{"src": "纽约", "dst": "New York", "info": "loc"}]), encoding="utf-8")
            (ad / "exclusion_list.json").write_text("[]", encoding="utf-8")
            (ad / "pre_translation.json").write_text("[]", encoding="utf-8")
            (ad / "post_translation.json").write_text(json.dumps([{"src": "York", "dst": "Y"}]), encoding="utf-8")
            a_errs = ainiee.AiNieeAdapter().verify_delivery(delivery_dir=ad, master_glossary=mg, novel_profile={})
            self.assertTrue(any("ceo_lock" in e for e in a_errs), a_errs)

        # 3. /wiki blocks Windows case-insensitive Batches/ path & build-review-pkg rejects invalid JSON/oversized item
        with tempfile.TemporaryDirectory() as tmp:
            ws = _make_isolated_ws(Path(tmp))
            batch._dispatch(["--workspace", str(ws), "init-novel", "--novel", "SYNTH_T2", "--source-lang", "zh", "--target-lang", "vi", "--primary-genre", "cultivation_eastern_fantasy", "--w3-lane", "agent_direct"])
            nd = ws / "novels" / "SYNTH_T2"
            prof_p = nd / "NOVEL_PROFILE.json"
            prof = json.loads(prof_p.read_text(encoding="utf-8"))
            prof["source_authority_state"] = "PINNED_PRIMARY"
            prof_p.write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _, st, _ = batch._dispatch(["--workspace", str(ws), "start", "--novel", "SYNTH_T2", "--range", "1-1", "--session", "S1", "--w3-lane", "agent_direct"])
            bid = st["batch_id"]
            bd = nd / "batches" / bid
            with self.assertRaises(c.UNTWError) as ctx_w:
                export._dispatch(["--workspace", str(ws), "glossary-export", "--novel", "SYNTH_T2", "--out", str(nd / "Batches" / bid / "Reader_CURRENT.txt")])
            self.assertEqual(ctx_w.exception.code, "FORBIDDEN_OUTPUT_PATH")

            bad_items = bd / "staging" / "bad_items.json"
            bad_items.write_text(json.dumps({"findings": []}), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_bi:
                batch._dispatch(["--workspace", str(ws), "build-review-pkg", "--novel", "SYNTH_T2", "--batch", bid, "--items", str(bad_items), "--out-dir", str(bd / "staging" / "rp_bad")])
            self.assertEqual(ctx_bi.exception.code, "INVALID_REVIEW_ITEMS")

            big_items = bd / "staging" / "big_items.json"
            big_items.write_text(json.dumps([{"finding_id": "F_BIG", "chapter_id": 1, "snippet": "X" * 2000}]), encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_sz:
                batch._dispatch(["--workspace", str(ws), "build-review-pkg", "--novel", "SYNTH_T2", "--batch", bid, "--items", str(big_items), "--out-dir", str(bd / "staging" / "rp_big"), "--wave-max-bytes", "512"])
            self.assertEqual(ctx_sz.exception.code, "REVIEW_ITEM_EXCEEDS_WAVE_BUDGET")

            # sweep-posted --out refuses overwriting existing file (OUTPUT_ALREADY_EXISTS)
            pat_f = nd / "staging" / "pat_t2.json"
            pat_f.write_text(json.dumps({"family_id": "F1", "patterns": [{"id": "P1", "pattern": "test"}]}), encoding="utf-8")
            ex_out = nd / "staging" / "existing.jsonl"
            ex_out.write_text("KEEP\n", encoding="utf-8")
            with self.assertRaises(c.UNTWError) as ctx_ex:
                radar._dispatch(["--workspace", str(ws), "sweep-posted", "--novel", "SYNTH_T2", "--pattern-file", str(pat_f), "--out", str(ex_out)])
            self.assertEqual(ctx_ex.exception.code, "OUTPUT_ALREADY_EXISTS")
            self.assertEqual(ex_out.read_text(encoding="utf-8"), "KEEP\n")


if __name__ == "__main__":
    unittest.main()

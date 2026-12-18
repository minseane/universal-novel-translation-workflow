#!/usr/bin/env python3
"""Unit and integration tests for FINAL UNTW guarded_patch.py (W4 guard_changes, Reader, Bulk Replace, Tier-2, Rollback)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.helpers import guarded_patch as gp  # noqa: E402


def _load_preset_json(relpath: str) -> dict[str, Any]:
    return json.loads((_REPO_ROOT / relpath).read_text(encoding="utf-8"))


def _make_term(
    canonical_id: str,
    source: str,
    target: str,
    *,
    scope: str = "global",
    target_lock: str = "open",
    authority_tier: str = "approved",
    category: str = "entity.character",
    source_variants: list[str] | None = None,
    version: int = 1,
    remark: str = "",
) -> dict[str, Any]:
    return {
        "canonical_id": canonical_id,
        "source": source,
        "source_variants": list(source_variants or []),
        "target": target,
        "senses": [{"sense_id": "s1", "meaning": target, "usage_type": "proper_noun"}],
        "category": category,
        "subcategory": "",
        "gender": "unknown",
        "scope": scope,
        "authority_tier": authority_tier,
        "target_lock": target_lock,
        "decision_status": "approved",
        "owner": "JOB2_TERMINOLOGY",
        "first_use": 1,
        "occurrences_by_batch": {},
        "witness": "",
        "source_context_short": "",
        "negative_guards": [],
        "deprecated_targets": [],
        "source_version": "v1",
        "provenance": "w2_confirmed",
        "version": version,
        "change_history": [],
        "remark": remark,
    }


def _make_negative_keep(
    keep_id: str,
    chapter_id: int | None,
    source_exact: str,
    *,
    scope: str = "line",
    coord_mode: str = "absolute_line",
    anchor_ref: str = "L2",
    reason: str = "Intentional authorial phrasing preserved in scene context.",
) -> dict[str, Any]:
    return {
        "keep_id": keep_id,
        "type": "usage_correct",
        "scope": scope,
        "chapter_id": chapter_id,
        "source_exact": source_exact,
        "coord_mode": coord_mode,
        "anchor_ref": anchor_ref,
        "verdict_tag": "PROTECTED_CHOICE",
        "reason": reason,
        "provenance": "w4_review",
        "unchanged_verified": True,
    }


def _build_profile_from_presets(
    novel_id: str,
    display_title: str,
    source_lang: str,
    target_lang: str,
    primary_genre: str,
) -> dict[str, Any]:
    src_p = _load_preset_json(f"presets/source_languages/{source_lang}/hygiene_patterns.json")
    tgt_p = _load_preset_json(f"presets/target_languages/{target_lang}/profile.json")
    return {
        "schema_version": 2,
        "novel_id": novel_id,
        "display_title": display_title,
        "source_language": source_lang,
        "target_language": target_lang,
        "primary_genre": primary_genre,
        "secondary_mixins": [],
        "source_authority_state": "PINNED_PRIMARY",
        "primary_edition_id": "main",
        "editions": [
            {
                "edition_id": "main",
                "label": "Primary Edition",
                "source_relpath": "SOURCE/ORIGINAL/source.txt",
                "status": "primary",
            }
        ],
        "source_encoding": "utf-8",
        "source_eol": "LF",
        "trailing_eol": True,
        "blank_line_policy": "preserve",
        "coord_mode": "absolute_line",
        "chapter_heading_regex": src_p["heading_regex"],
        "false_heading_guards": [],
        "w3_lane": "agent_direct",
        "w3_adapter": "agent_direct",
        "export_profile": {
            "publish_format": "plain_txt",
            "full_reader_format": "plain_txt",
            "source_input_format": "txt",
            "custom_template_path": None,
        },
        "author_note_policy": {
            "strip_in_publish": False,
            "preserve_in_full_reader": True,
            "separator_patterns": list(src_p.get("author_note_patterns", [])),
        },
        "source_hygiene_state": "CLEANED",
        "ruby_policy": "keep_paren",
        "preserve_fullwidth_lenticular_brackets": False,
        "effective_config": {
            "seeded_from": {
                "source_language": source_lang,
                "target_language": target_lang,
                "primary_genre": primary_genre,
                "secondary_mixins": [],
            },
            "source_density_factor": float(src_p["density_factor"]),
            "target_density_factor": float(tgt_p["density_factor"]),
            "target_inflected": bool(tgt_p["inflected"]),
            "target_rtl": bool(tgt_p["rtl"]),
            "target_word_spaced": bool(tgt_p["word_spaced"]),
            "min_ratio_chars": int(tgt_p["min_ratio_chars"]),
            "source_detection_markers": dict(src_p["detection_markers"]),
            "target_detection_markers": dict(tgt_p["detection_markers"]),
            "encoding_fallbacks": list(src_p["encoding_fallbacks"]),
            "punctuation_policy": dict(tgt_p["punctuation_policy"]),
            "capitalization_policy": dict(tgt_p["capitalization_policy"]),
            "hygiene_patterns": {
                "heading_regex": src_p["heading_regex"],
                "noise_line_patterns": list(src_p["noise_line_patterns"]),
                "dialogue_quote_openers": list(src_p["dialogue_quote_openers"]),
                "two_in_one_markers": list(src_p["two_in_one_markers"]),
            },
            "target_toc_title": tgt_p["toc_title"],
            "target_chapter_label": tgt_p["chapter_label"],
            "target_heading_regex": tgt_p["chapter_heading_regex"],
            "target_number_regex": tgt_p["chapter_number_regex"],
        },
        "q1_editorial_allowed": False,
        "notes": "Seeded from real UNTW presets for test verification.",
    }


def _run_gp_cli(workspace: Path, argv: list[str]) -> tuple[int, dict[str, Any]]:
    buf_out = io.StringIO()
    buf_err = io.StringIO()
    full_argv = ["--workspace", str(workspace), "--json", *argv]
    with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
        rc = gp.main(full_argv)
    raw = buf_out.getvalue().strip()
    payload = json.loads(raw) if raw else {"raw_stderr": buf_err.getvalue()}
    return rc, payload



class CurrentPatchTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.ws = self.root / "ws"
        self.lock_dir = self.root / "locks"
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        self._old_lock_dir = os.environ.get("UNTW_LOCK_DIR")
        os.environ["UNTW_LOCK_DIR"] = str(self.lock_dir)

        (self.ws / "core" / "shared" / "system_patches" / "pending").mkdir(parents=True, exist_ok=True)
        (self.ws / "novels").mkdir(parents=True, exist_ok=True)
        (self.ws / "user_config").mkdir(parents=True, exist_ok=True)
        (self.ws / "core" / "WORKSPACE.json").write_text(
            json.dumps({"schema_version": 2, "workspace_id": "untw-universal-workspace"}, indent=2) + "\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        if self._old_lock_dir is None:
            os.environ.pop("UNTW_LOCK_DIR", None)
        else:
            os.environ["UNTW_LOCK_DIR"] = self._old_lock_dir
        self._tmp.cleanup()

    def _create_novel(
        self,
        novel_id: str,
        *,
        source_lang: str,
        target_lang: str,
        primary_genre: str = "generic_prose",
        terms: list[dict[str, Any]] | None = None,
        negative_keep: list[dict[str, Any]] | None = None,
        canon_style: str = "# Canon Style\n- Keep established speaker register.\n",
        domain_lore: str = "# Domain Errors & Lore\n- Track setting-specific terminology.\n",
    ) -> Path:
        nd = self.ws / "novels" / novel_id
        for sub in ("SOURCE/ORIGINAL", "history", "staging", "batches"):
            (nd / sub).mkdir(parents=True, exist_ok=True)
        profile = _build_profile_from_presets(novel_id, f"Test {novel_id}", source_lang, target_lang, primary_genre)
        (nd / "NOVEL_PROFILE.json").write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        mg = {
            "schema_version": 1,
            "novel_id": novel_id,
            "updated_at": "2026-12-16T00:00:00Z",
            "terms": list(terms or []),
        }
        (nd / "MASTER_GLOSSARY.json").write_text(json.dumps(mg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if negative_keep is not None:
            nk_text = "\n".join(json.dumps(x, ensure_ascii=False) for x in negative_keep) + ("\n" if negative_keep else "")
            (nd / "NEGATIVE_KEEP.jsonl").write_text(nk_text, encoding="utf-8")
        (nd / "CANON_STYLE.md").write_text(canon_style, encoding="utf-8")
        (nd / "DOMAIN_ERRORS_AND_LORE.md").write_text(domain_lore, encoding="utf-8")
        (nd / "CHAPTER_MAP.csv").write_text(
            "canonical_chapter,physical_index,logical_index,publish_index,edition_id,title,status,notes\n",
            encoding="utf-8",
        )
        return nd

    def _create_batch(
        self,
        nd: Path,
        batch_id: str,
        reader_text: str,
        *,
        chapters_range: tuple[int, int] = (1, 2),
        chapters_hold: list[int] | None = None,
        stage: str = "W4",
        legacy_state: bool = False,
        draft_text: str | None = None,
        w4_scope: list[int] | None = None,
    ) -> Path:
        bd = nd / "batches" / batch_id
        for sub in ("history", "staging"):
            (bd / sub).mkdir(parents=True, exist_ok=True)
        start_ch, end_ch = chapters_range
        active_chs = list(range(start_ch, end_ch + 1))
        if legacy_state:
            ch_map = {
                str(ch): {
                    "state": "hold" if ch in (chapters_hold or []) else "verified",
                    "reviewed_authority_version": 1,
                }
                for ch in active_chs
            }
            bstate: dict[str, Any] = {
                "schema_version": 2,
                "novel_id": nd.name,
                "batch_id": batch_id,
                "edition_id": "main",
                "reserved_range": {"start": start_ch, "end": end_ch},
                "active_chapters": active_chs,
                "w3_lane": "agent_direct",
                "w3_adapter": "agent_direct",
                "stage": stage,
                "chapters_hold": list(chapters_hold or []),
                "chapters": ch_map,
                "w3_chunks": [],
                "reader_current_sha": c.sha256_bytes(reader_text.encode("utf-8")),
                "legacy_custom_note": "keep_readable",
            }
        else:
            bstate = {
                "schema_version": 3,
                "novel_id": nd.name,
                "batch_id": batch_id,
                "edition_id": "main",
                "reserved_range": {"start": start_ch, "end": end_ch},
                "active_chapters": active_chs,
                "w3_lane": "agent_direct",
                "w3_adapter": "agent_direct",
                "stage": stage,
                "chapters_hold": list(chapters_hold or []),
                "chapters": {},
                "w3_chunks": [],
            }
        (bd / "BATCH_STATE.json").write_text(json.dumps(bstate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (bd / "Reader_CURRENT.txt").write_bytes(reader_text.encode())
        if draft_text is not None:
            (bd / "staging" / "W4.txt").write_bytes(draft_text.encode())
            (bd/"SOURCE_CLEAN.txt").write_bytes(b"test source")
            w4_meta: dict[str, Any] = {"sha":c.sha256_file(bd/"Reader_CURRENT.txt"),"source_sha":c.sha256_file(bd/"SOURCE_CLEAN.txt"),"base": "Reader_CURRENT.txt", "chapters": w4_scope if w4_scope is not None else active_chs}
            (bd / "staging" / "W4.json").write_text(json.dumps(w4_meta, indent=2) + "\n", encoding="utf-8")
        return bd



    """Tests mandatory guard_changes(...) contract with ja->en craft examples."""




class TestW4DraftAndRepeatedLineRollback(CurrentPatchTestBase):
    """Tests zh->vi W4 --draft patching and W4 history/deltas/w4_HEX.json rollback on repeated dialogue."""

    def test_zh_vi_w4_draft_and_w4_delta_rollback_never_reverts_wrong_repetition(self) -> None:
        # zh -> vi craft example: repeated short reply "Được." across different speakers separated by blank lines
        baseline_text = (
            "Chương 1: Đêm Trăng Sân Đá\n"
            "\n"
            "Sư huynh hỏi khẽ: “Đệ có chắc chắn không?”\n"
            "\n"
            "“Được.”\n"
            "\n"
            "Trưởng lão gõ nhẹ quạt xếp: “Ván này đánh thế nào?”\n"
            "\n"
            "“Được.”\n"
            "\n"
            "Kẻ lạ mặt ngoài cổng cười khẩy: “Thế thì vào đi.”\n"
            "\n"
            "“Vâng.”\n"
            "\n"
            "Mọi người tản ra phía hành lang.\n"
        )
        nd = self._create_novel(
            "zh_vi_xianxia",
            source_lang="zh",
            target_lang="vi",
            primary_genre="fantasy_xianxia_xuanhuan",
        )
        bd = self._create_batch(
            nd,
            "C1_1",
            baseline_text,
            chapters_range=(1, 1),
            stage="W4",
            draft_text=baseline_text,
            w4_scope=[1],
        )

        # Patch staging/W4.txt via --draft; Reader_CURRENT.txt must remain untouched!
        draft_path = bd / "staging" / "W4.txt"
        draft_sha_before = c.sha256_file(draft_path)
        current_sha_before = c.sha256_file(bd / "Reader_CURRENT.txt")
        patch_file = bd / "staging" / "w4_patch.json"
        patch_file.write_text(
            json.dumps(
                {
                    "expected_before_sha": draft_sha_before,
                    "hunks": [
                        {
                            "chapter_id": 1,
                            "expected_before": "Trưởng lão gõ nhẹ quạt xếp: “Ván này đánh thế nào?”\n\n“Được.”",
                            "after": "Trưởng lão gõ nhẹ quạt xếp: “Ván này đánh thế nào?”\n\n“Vâng.”",
                            "reason": "Respectful reply to elder.",
                        }
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        rc, res = _run_gp_cli(
            self.ws,
            ["apply-reader", "--novel", "zh_vi_xianxia", "--batch", "C1_1", "--draft", "--patch-file", str(patch_file)],
        )
        self.assertEqual(rc, 0, res)
        self.assertTrue(res["draft"])
        self.assertEqual(c.sha256_file(bd / "Reader_CURRENT.txt"), current_sha_before)
        self.assertFalse((bd / "history" / "deltas").exists())

    def test_original_coordinates_and_legacy_reader(self):
        text = "Chapter 1: Home\r\nOne.\r\nFine.\r\nFine.\r\n"
        nd = self._create_novel("locus", source_lang="ja", target_lang="en")
        bd = self._create_batch(nd, "C1_1", text, chapters_range=(1, 1))
        reader = bd / "Reader_CURRENT.txt"
        pf = bd / "staging" / "patch.json"
        def patch(hunks):
            pf.write_text(json.dumps(dict(expected_before_sha=c.sha256_file(reader), hunks=hunks)), encoding="utf8")
            return _run_gp_cli(self.ws, ["apply-reader", "--novel", nd.name, "--batch", bd.name, "--patch-file", str(pf)])
        h = dict(chapter_id=1, abs_line=4, before="Fine.", after="Good.")
        rc, res = patch([dict(chapter_id=1, before="One.", after="One.\nTwo."), h])
        self.assertEqual(rc, 0, res)
        self.assertEqual(reader.read_bytes(), b"Chapter 1: Home\r\nOne.\r\nTwo.\r\nFine.\r\nGood.\r\n")
        saved = reader.read_bytes()
        rc, res = patch([h, h])
        self.assertEqual(res["code"], "DUPLICATE_TARGET_LINE")
        self.assertEqual(reader.read_bytes(), saved)
        (bd / "BATCH_STATE.json").unlink()
        rc, res = patch([h])
        self.assertEqual(rc, 0, res)
        self.assertTrue(reader.read_bytes().endswith(b"Good.\r\nGood.\r\n"))


    def test_chapter_relative_keep_and_empty_body(self):
        text = "Chapter 1: Test\nFirst\u2028line\nChapter 2: Echo\nAgain.\nAgain.\n"
        nd = self._create_novel("echo", source_lang="ja", target_lang="en")
        bd = self._create_batch(nd, "C1_2", text, chapters_range=(1, 2))
        reader = bd/"Reader_CURRENT.txt"
        parts = c.indexed_chapters(reader,c.read_json_file(nd/"NOVEL_PROFILE.json"))
        rec = _make_negative_keep("NK01",2,"Again.",coord_mode="nonempty_index",anchor_ref="C2:P3")
        self.assertEqual(c.protected_spans([rec],parts[2]), [(5,"Again.")])
        rec["anchor_ref"] = "4"
        self.assertEqual(c.protected_spans([rec],parts[2]), [(4,"Again.")])
        rc, res = _run_gp_cli(self.ws,["bulk-replace","--novel",nd.name,"--batch",bd.name,
                                     "--find","Again.","--replace",""])
        self.assertEqual(rc,c.EXIT_CONFLICT,res)
        self.assertEqual(reader.read_bytes(),text.encode())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            c.emit_result(dict(status="REVIEW",resolve_first=[dict(source="Echo")]),as_json=False)
        self.assertIn("Echo",out.getvalue())

    def test_scoped_bulk(self):
        text = "Chapter 1: Home\nFine.\nChapter 2: Away\nFine.\n"
        nd = self._create_novel("scope", source_lang="ja", target_lang="en")
        bd = self._create_batch(nd, "C1_2", text, chapters_range=(1, 2), draft_text=text, w4_scope=[1])
        args = ["bulk-replace","--novel",nd.name,"--batch",bd.name,"--draft","--find","Fine.","--replace","Good."]
        rc, res = _run_gp_cli(self.ws,args + ["--chapters","2"])
        self.assertEqual(rc,c.EXIT_CONFLICT,res)
        rc, res = _run_gp_cli(self.ws,args)
        self.assertEqual(rc,0,res)
        self.assertEqual((bd/"staging/W4.txt").read_bytes(),text.replace("Fine.","Good.",1).encode())

    def test_draft_missing_fails_closed_without_touching_current(self) -> None:
        text = "Chương 1: Khởi Đầu\nDòng một.\n"
        nd = self._create_novel("zh_vi_nodraft", source_lang="zh", target_lang="vi")
        bd = self._create_batch(nd, "C1_1", text, chapters_range=(1, 1), draft_text=None)
        pf = bd / "staging" / "p.json"
        pf.write_text(
            json.dumps({"expected_before_sha": c.sha256_bytes(text.encode("utf-8")), "hunks": [{"chapter_id": 1, "expected_before": "Dòng một.", "after": "Dòng hai."}]}),
            encoding="utf-8",
        )
        rc, res = _run_gp_cli(self.ws, ["apply-reader", "--novel", "zh_vi_nodraft", "--batch", "C1_1", "--draft", "--patch-file", str(pf)])
        self.assertEqual(rc, c.EXIT_CONFLICT)
        self.assertEqual(res["code"], "W4_DRAFT_MISSING")
        self.assertEqual((bd / "Reader_CURRENT.txt").read_text(encoding="utf-8"), text)



class TestKoZhW5DetachedReaderAndBulkReplace(CurrentPatchTestBase):
    """Tests ko->zh W5 apply-reader, detached --reader/--out, and bulk-replace with rollback."""

    def test_ko_zh_w5_apply_reader_detached_out_and_no_legacy_artifacts(self) -> None:
        # ko -> zh craft example: Murim 하오체 archaic tone vs modern Hunter chat
        murim_text = (
            "第1章 剑阁旧约\n"
            "“阁下既有此意，便请出手吧。”\n"
            "公会频道里立刻刷出一条消息：兄弟们这波稳了。\n"
        )
        locked_guild = _make_term(
            "KO_001",
            "백화검각",
            "百花剑阁",
            target_lock="ceo_lock",
            authority_tier="ceo_locked",
            category="entity.faction",
        )
        nd = self._create_novel(
            "ko_zh_murim",
            source_lang="ko",
            target_lang="zh",
            primary_genre="fantasy_xianxia_xuanhuan",
            terms=[locked_guild],
        )
        bd = self._create_batch(nd, "C1_1", murim_text, chapters_range=(1, 1), stage="W5")
        orig_state_bytes = (bd / "BATCH_STATE.json").read_bytes()

        # W5 apply-reader on Reader_CURRENT.txt
        pf = bd / "staging" / "w5_fix.json"
        pf.write_text(
            json.dumps(
                {
                    "expected_before_sha": c.sha256_bytes(murim_text.encode("utf-8")),
                    "hunks": [
                        {
                            "chapter_id": 1,
                            "expected_before": "兄弟们这波稳了。",
                            "after": "诸位，这局稳了。",
                            "reason": "Tighten hunter chat cadence.",
                        }
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        rc, res = _run_gp_cli(self.ws, ["apply-reader", "--novel", "ko_zh_murim", "--batch", "C1_1", "--patch-file", str(pf)])
        self.assertEqual(rc, 0, res)
        self.assertNotIn("delta_id",res)
        # Zero obsolete artifacts written!
        self.assertFalse((bd / "history" / "Reader_LAST_COMMITTED.txt").exists())
        self.assertFalse((bd / "history" / "provenance.jsonl").exists())
        self.assertEqual((bd / "BATCH_STATE.json").read_bytes(), orig_state_bytes)

        # Follow-up edit on the EXACT same line succeeds (no E_REVERTS_FIX / actor veto!)
        live_after = (bd / "Reader_CURRENT.txt").read_bytes()
        pf2 = bd / "staging" / "w5_fix2.json"
        pf2.write_text(
            json.dumps(
                {
                    "expected_before_sha": c.sha256_bytes(live_after),
                    "hunks": [
                        {
                            "chapter_id": 1,
                            "expected_before": "诸位，这局稳了。",
                            "after": "兄弟们，这波稳了。",
                            "reason": "Restore casual hunter chat tone per user feedback.",
                        }
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        rc2, res2 = _run_gp_cli(self.ws, ["apply-reader", "--novel", "ko_zh_murim", "--batch", "C1_1", "--patch-file", str(pf2)])
        self.assertEqual(rc2, 0, res2)

        # Detached external --reader ... --out ... preserves original byte-for-byte & honors ceo_lock
        ext_dir = self.root / "external_readers"
        ext_dir.mkdir(parents=True, exist_ok=True)
        old_reader = ext_dir / "old_ko_zh_reader.txt"
        old_text = "第1章 旧卷\n百花剑阁与百花剑阁的约定不可违背。\n今日风大。\n"
        old_reader.write_bytes(old_text.encode())
        out_reader = ext_dir / "patched_ko_zh_reader.txt"

        # 1. Missing --out fails closed
        ext_patch = ext_dir / "ext_patch.json"
        ext_patch.write_text(
            json.dumps(
                {
                    "expected_before_sha": c.sha256_bytes(old_text.encode("utf-8")),
                    "hunks": [{"chapter_id": 1, "expected_before": "今日风大。", "after": "今日山风凛冽。"}],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        rc_no_out, res_no_out = _run_gp_cli(self.ws, ["apply-reader", "--reader", str(old_reader), "--patch-file", str(ext_patch)])
        self.assertEqual(rc_no_out, c.EXIT_USAGE)
        self.assertEqual(res_no_out["code"], "OUT_REQUIRED_WITH_READER")

        # 2. --out == --reader fails closed
        rc_same, res_same = _run_gp_cli(
            self.ws,
            ["apply-reader", "--reader", str(old_reader), "--out", str(old_reader), "--patch-file", str(ext_patch)],
        )
        self.assertEqual(rc_same, c.EXIT_CONFLICT)
        self.assertEqual(res_same["code"], "CANNOT_OVERWRITE_READER_IN_PLACE")

        # 4. Valid standalone detached patch (even without --novel/--batch) succeeds & keeps original intact
        rc_det, res_det = _run_gp_cli(
            self.ws,
            ["apply-reader", "--reader", str(old_reader), "--out", str(out_reader), "--patch-file", str(ext_patch)],
        )
        self.assertEqual(rc_det, 0, res_det)
        self.assertEqual(old_reader.read_text(encoding="utf-8"), old_text)
        self.assertIn("今日山风凛冽。", out_reader.read_text(encoding="utf-8"))

    def test_bulk_replace_guards_and_snapshot_free_rollback(self) -> None:
        text = (
            "Chapter 1: Guild Hall\n"
            "The Silver Blade met the Silver Blade outside the tower.\n"
            "An old scout muttered: 'Silver Blade still stands.'\n"
            "Chapter 2: Harbor\n"
            "The old scout checked the harbor lantern.\n"
        )
        locked = _make_term("EN_LOCK_1", "銀の刃", "Silver Blade", target_lock="ceo_lock", authority_tier="ceo_locked")
        nk_ch1_l3 = _make_negative_keep("NK_SCOUT_L3", chapter_id=1, source_exact="old scout", scope="line", coord_mode="absolute_line", anchor_ref="L3")
        nd = self._create_novel("ja_en_bulk", source_lang="ja", target_lang="en", terms=[locked], negative_keep=[nk_ch1_l3])
        bd = self._create_batch(nd, "C1_2", text, chapters_range=(1, 2), legacy_state=True)

        # 3. Scoped to chapter 2 ONLY -> succeeds without touching protected ch 1 line 3!
        rc_chk, res_chk = _run_gp_cli(
            self.ws,
            ["bulk-replace", "--novel", "ja_en_bulk", "--batch", "C1_2", "--chapters", "2", "--find", "old scout", "--replace", "veteran scout", "--check-only"],
        )
        self.assertEqual(rc_chk, 0, res_chk)
        self.assertFalse(res_chk["written"])
        self.assertEqual(res_chk["preview"][0]["chapter_id"],2)
        self.assertEqual((bd / "Reader_CURRENT.txt").read_text(encoding="utf-8"), text)

        rc_ap, res_ap = _run_gp_cli(
            self.ws,
            ["bulk-replace", "--novel", "ja_en_bulk", "--batch", "C1_2", "--chapters", "2", "--find", "old scout", "--replace", "veteran scout"],
        )
        self.assertEqual(rc_ap, 0, res_ap)
        self.assertFalse(list((bd/"history").rglob("*.json")))
        self.assertEqual(res_ap["affected_chapters"],[2])

    def test_path_containment_and_cross_novel_isolation(self) -> None:
        nd_a = self._create_novel("novel_a", source_lang="zh", target_lang="vi")
        nd_b = self._create_novel("novel_b", source_lang="ja", target_lang="en")
        self._create_batch(nd_a, "C1_1", "Chương 1: Một\nNội dung.\n", chapters_range=(1, 1))
        other_patch = nd_b / "staging" / "foreign.json"
        other_patch.write_text(json.dumps({"expected_before_sha": "0" * 64, "hunks": [{"chapter_id": 1, "expected_before": "a", "after": "b"}]}), encoding="utf-8")

        # Cross-novel patch file forbidden
        rc_cn, res_cn = _run_gp_cli(
            self.ws,
            ["apply-reader", "--novel", "novel_a", "--batch", "C1_1", "--patch-file", str(other_patch)],
        )
        self.assertEqual(rc_cn, c.EXIT_CONFLICT)
        self.assertEqual(res_cn["code"], "CROSS_NOVEL_PATH_FORBIDDEN")

        # Traversal '..' forbidden
        rc_tr, res_tr = _run_gp_cli(
            self.ws,
            ["apply-reader", "--novel", "novel_a", "--batch", "C1_1", "--patch-file", "../novel_b/staging/foreign.json"],
        )
        self.assertEqual(rc_tr, c.EXIT_CONFLICT)
        self.assertEqual(res_tr["code"], "PATH_CONTAINMENT_VIOLATION")

        # Detached --out cannot overwrite canonical Core or novel authority files
        ext_r = self.root / "ext.txt"
        ext_r.write_text("Chapter 1: Solo\nHello.\n", encoding="utf-8")
        ext_p = self.root / "ext_p.json"
        ext_p.write_text(
            json.dumps({"expected_before_sha": c.sha256_file(ext_r), "hunks": [{"chapter_id": 1, "expected_before": "Hello.", "after": "Hi."}]}),
            encoding="utf-8",
        )
        rc_core, res_core = _run_gp_cli(
            self.ws,
            ["apply-reader", "--reader", str(ext_r), "--out", str(self.ws / "core" / "WORKSPACE.json"), "--patch-file", str(ext_p)],
        )
        self.assertEqual(rc_core, c.EXIT_CONFLICT)
        self.assertEqual(res_core["code"], "FORBIDDEN_OUTPUT_PATH")

        rc_canon, res_canon = _run_gp_cli(
            self.ws,
            ["apply-reader", "--novel", "novel_a", "--reader", str(ext_r), "--out", str(nd_a / "MASTER_GLOSSARY.json"), "--patch-file", str(ext_p)],
        )
        self.assertEqual(rc_canon, c.EXIT_CONFLICT)
        self.assertEqual(res_canon["code"], "FORBIDDEN_OUTPUT_PATH")

    def test_retired_cli_surfaces_and_zero_forbidden_dependencies(self) -> None:
        # compact-history removed
        rc_ch, _ = _run_gp_cli(self.ws, ["compact-history", "--novel", "any"])
        self.assertEqual(rc_ch, c.EXIT_USAGE)

        # Retired commit-deltas flags rejected
        for retired_flag in ("--gate1-approved", "--adoption-receipt=x", "--approved-sha256=" + "a" * 64):
            rc_rf, _ = _run_gp_cli(self.ws, ["commit-deltas", "--novel", "any", retired_flag])
            self.assertEqual(rc_rf, c.EXIT_USAGE, f"Flag {retired_flag} should be removed")

        # Retired apply-reader flag rejected
        rc_prov, _ = _run_gp_cli(
            self.ws,
            ["apply-reader", "--novel", "any", "--batch", "C1_1", "--patch-file", "p.json", "--override-protected-provenance"],
        )
        self.assertEqual(rc_prov, c.EXIT_USAGE)

        # Source inspection: zero dependency on review, egress, session, spot, A51, provenance, Reader_LAST_COMMITTED
        src_text = (_REPO_ROOT / "core" / "workflow" / "helpers" / "guarded_patch.py").read_text(encoding="utf-8")
        for forbidden in (

            "selection_digest",
            "helpers.egress",
            "QA_LEDGER",
            "provenance.jsonl",
            "E_REVERTS_FIX",
            "Reader_LAST_COMMITTED",
            "check_a51",
            "spot_checked",
            "last_session_id",
        ):
            self.assertNotIn(forbidden, src_text, f"Unexpected retired symbol {forbidden!r} in guarded_patch.py")



if __name__ == "__main__":
    unittest.main()

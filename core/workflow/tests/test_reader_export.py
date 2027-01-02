"""Synthetic unit & integration tests for W5 multi-format reader/publish export (export.py)."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core.workflow.helpers import _common as c  # noqa: E402
from core.workflow.helpers import export  # noqa: E402


# ---------------------------------------------------------------------------
# Synthetic test fixtures & conditional _common stand-in (used ONLY if the
# parallel _common.py changes have not yet landed in this working copy)
# ---------------------------------------------------------------------------


def _synthetic_indexed_chapters(path: Path, profile: dict[str, Any], source: bool = False) -> dict[int, c.ChapterSpan]:
    raw = c.read_bytes_strict(path)
    heading_re = profile["chapter_heading_regex"] if source else c.get_target_heading_regex(profile)
    openers = c.get_dialogue_openers(profile)
    num_re = None if source else c.get_target_number_regex(profile)
    spans = c.parse_chapters_from_bytes(
        raw,
        heading_re,
        false_heading_guards=profile.get("false_heading_guards", []) if source else None,
        dialogue_openers=openers,
        target_number_regex=num_re,
    )
    out: dict[int, c.ChapterSpan] = {}
    for sp in spans:
        if sp.chapter_num in out:
            raise c.UNTWError(c.EXIT_CONFLICT, "READER_OVERLAP", f"Duplicate chapter {sp.chapter_num} in {path.name}.")
        out[sp.chapter_num] = sp
    return out


def _synthetic_reader_chapters(
    nd: Path,
    profile: dict[str, Any],
    chapters: list[int],
    *,
    edition_id: str | None = None,
    batch_id: str | None = None,
) -> list[c.ChapterSpan]:
    ed = edition_id or profile.get("primary_edition_id")
    wanted = list(chapters)
    if len(wanted) != len(set(wanted)):
        raise c.UNTWError(c.EXIT_CONFLICT, "READER_OVERLAP", "Duplicate chapters in request.")

    candidates: dict[int, dict[str, c.ChapterSpan]] = {}
    held: set[int] = set()

    batches_dir = nd / "batches"
    if batch_id is not None:
        bd = c.get_batch_dir(nd, batch_id)
        bs_path = bd / "BATCH_STATE.json"
        if bs_path.is_file():
            bs = json.loads(c.read_utf8_strict(bs_path))
            if edition_id and bs.get("edition_id") and bs["edition_id"] != edition_id:
                raise c.UNTWError(c.EXIT_CONFLICT, "EDITION_MISMATCH", "Batch edition mismatch.")
            held.update(bs.get("chapters_hold", []))
        rdr = bd / "Reader_CURRENT.txt"
        if not rdr.is_file():
            raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", f"Missing Reader_CURRENT.txt in {batch_id}")
        idx = _synthetic_indexed_chapters(rdr, profile, source=False)
        for ch in wanted:
            if ch in idx:
                candidates.setdefault(ch, {})[idx[ch].byte_sha256] = idx[ch]
    else:
        if batches_dir.is_dir():
            for bdir in sorted(batches_dir.iterdir()):
                if not bdir.is_dir():
                    continue
                bs_path = bdir / "BATCH_STATE.json"
                if bs_path.is_file():
                    bs = json.loads(c.read_utf8_strict(bs_path))
                    if bs.get("edition_id") and bs["edition_id"] != ed:
                        continue
                    held.update(bs.get("chapters_hold", []))
                rdr = bdir / "Reader_CURRENT.txt"
                if rdr.is_file():
                    idx = _synthetic_indexed_chapters(rdr, profile, source=False)
                    for ch in wanted:
                        if ch in idx:
                            candidates.setdefault(ch, {})[idx[ch].byte_sha256] = idx[ch]
        cmap_path = nd / "CHAPTER_MAP.csv"
        if cmap_path.is_file():
            for row in c.load_chapter_map(nd):
                if row.get("edition_id") != ed:
                    continue
                ch = int(row["canonical_chapter"])
                if ch not in wanted or ch in candidates:
                    continue
                rel = row.get("posted_reader_relpath", "").strip()
                if rel:
                    p = c.assert_no_junction_escape(nd / rel, nd)
                    if p.is_file():
                        idx = _synthetic_indexed_chapters(p, profile, source=False)
                        if ch in idx:
                            candidates.setdefault(ch, {})[idx[ch].byte_sha256] = idx[ch]

    bad_hold = [ch for ch in wanted if ch in held]
    if bad_hold:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "CHAPTER_ON_HOLD", f"Held chapters: {bad_hold}")
    missing = [ch for ch in wanted if ch not in candidates]
    if missing:
        raise c.UNTWError(c.EXIT_GATE_BLOCKED, "READER_MISSING", f"Missing chapters: {missing}")
    result: list[c.ChapterSpan] = []
    for ch in wanted:
        variants = candidates[ch]
        if len(variants) > 1:
            raise c.UNTWError(c.EXIT_CONFLICT, "READER_OVERLAP", f"Conflicting duplicate content for chapter {ch}.")
        result.append(next(iter(variants.values())))
    return result


@contextlib.contextmanager
def _ensure_common_reader_api():
    """Use real _common.reader_chapters/_common.indexed_chapters when present; fallback only pre-merge."""
    with contextlib.ExitStack() as stack:
        if not hasattr(c, "indexed_chapters"):
            stack.enter_context(mock.patch.object(c, "indexed_chapters", _synthetic_indexed_chapters, create=True))
        if not hasattr(c, "reader_chapters"):
            stack.enter_context(mock.patch.object(c, "reader_chapters", _synthetic_reader_chapters, create=True))
        yield


def _make_profile(
    novel_id: str = "SynNovel",
    *,
    target_language: str = "vi",
    rtl: bool = False,
    strip_in_publish: bool = False,
    separator_patterns: list[str] | None = None,
    publish_format: str = "plain_txt",
    full_reader_format: str = "plain_txt",
    custom_template_path: str | None = None,
    target_chapter_label: str = "Chương",
    editions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    ed_list = editions or [
        {
            "edition_id": "main",
            "label": "Primary Edition",
            "source_relpath": "SOURCE/ORIGINAL/source.txt",
            "status": "primary",
        }
    ]
    script = "arabic" if rtl else "latin"
    return {
        "schema_version": 2,
        "novel_id": novel_id,
        "display_title": f"Synthetic {novel_id}",
        "source_language": "zh",
        "target_language": target_language,
        "primary_genre": "generic_prose",
        "secondary_mixins": [],
        "source_authority_state": "PINNED_PRIMARY",
        "primary_edition_id": ed_list[0]["edition_id"],
        "editions": ed_list,
        "source_encoding": "utf-8",
        "source_eol": "LF",
        "trailing_eol": True,
        "blank_line_policy": "preserve",
        "coord_mode": "nonempty_index",
        "chapter_heading_regex": r"^(?:Chương|Chapter|الفصل)\s+\d+(?:\s|$|[:：.\-—–\s].*)$",
        "false_heading_guards": [],
        "w3_lane": "agent_direct",
        "w3_adapter": "agent_direct",
        "export_profile": {
            "publish_format": publish_format,
            "full_reader_format": full_reader_format,
            "source_input_format": "txt",
            "custom_template_path": custom_template_path,
        },
        "author_note_policy": {
            "strip_in_publish": strip_in_publish,
            "preserve_in_full_reader": True,
            "separator_patterns": separator_patterns if separator_patterns is not None else [
                r"^\s*(?:Author'?s?\s+Note|PS:|Lời\s+tác\s+giả|作者有话说)\b"
            ],
        },
        "source_hygiene_state": "CLEANED",
        "ruby_policy": "keep_paren",
        "preserve_fullwidth_lenticular_brackets": False,
        "effective_config": {
            "seeded_from": {
                "source_language": "zh",
                "target_language": target_language,
                "primary_genre": "generic_prose",
                "secondary_mixins": [],
            },
            "source_density_factor": 0.5,
            "target_density_factor": 1.0,
            "target_inflected": False,
            "target_rtl": rtl,
            "target_chapter_label": target_chapter_label,
            "min_ratio_chars": 80,
            "source_detection_markers": {"script": "cjk_han", "stopwords": ["的"]},
            "target_detection_markers": {"script": script, "diacritic_chars": "", "stopwords": ["và"]},
            "encoding_fallbacks": ["utf-8"],
            "punctuation_policy": {},
            "capitalization_policy": {},
            "hygiene_patterns": {"dialogue_quote_openers": ['"', "“", "「"]},
        },
        "q1_editorial_allowed": False,
        "notes": "Synthetic test profile.",
    }


def _make_batch_state(novel_id: str, batch_id: str, start: int, end: int, *, edition_id: str = "main", hold: list[int] | None = None) -> dict[str, Any]:
    chs = list(range(start, end + 1))
    hold_list = list(hold or [])
    releasable = [ch for ch in chs if ch not in hold_list]
    return {
        "schema_version": 2,
        "novel_id": novel_id,
        "batch_id": batch_id,
        "edition_id": edition_id,
        "reserved_range": {"start": start, "end": end},
        "coord_mode": "nonempty_index",
        "w3_lane": "agent_direct",
        "w3_adapter": "agent_direct",
        "contamination_flag": "CLEAN",
        "audited_chapters": [],
        "w3_chunks": [],
        "active_chapters": chs,
        "releasable_chapters": releasable,
        "chapters_hold": hold_list,
        "stage": "W5",
        "current_gate": "W5",
        "lifecycle_flags": {
            "source_locked": True,
            "batch_effective": True,
            "raw0_intaken": True,
            "radar_passed": False,
            "semantic_verified": False,
            "release_ready": False,
        },
        "authority_version": 1,
        "last_diffed_authority_version": 1,
        "seen_system_rules_version": 1,
        "source_clean_sha": None,
        "batch_glossary_sha": None,
        "master_sha256": None,
        "lineage_proven": False,
        "delivery_id": None,
        "style_projection_sha": None,
        "style_projection_sha_at_raw0": None,
        "raw0_sha": None,
        "reader_current_sha": None,
        "w4_watchlist": [],
        "chapters": {
            str(ch): {
                "state": "hold" if ch in hold_list else "raw",
                "reviewed_authority_version": 1,
                "source_byte_sha256": None,
                "reader_byte_sha256": None,
                "last_updated_at": "2026-12-16T00:00:00Z",
            }
            for ch in chs
        },
        "last_session_id": "synthetic",
        "updated_at": "2026-12-16T00:00:00Z",
    }


def _build_workspace(tmp_dir: Path, novel_id: str = "SynNovel", profile: dict[str, Any] | None = None) -> tuple[Path, Path]:
    ws = tmp_dir / "ws"
    (ws / "core").mkdir(parents=True, exist_ok=True)
    (ws / "core" / "WORKSPACE.json").write_text(
        json.dumps({"schema_version": 2, "workspace_id": "untw-universal-workspace"}, indent=2) + "\n",
        encoding="utf-8",
    )
    nd = ws / "novels" / novel_id
    (nd / "history").mkdir(parents=True, exist_ok=True)
    (nd / "exports").mkdir(parents=True, exist_ok=True)
    prof = profile or _make_profile(novel_id)
    (nd / "NOVEL_PROFILE.json").write_text(json.dumps(prof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ws, nd


def _run_export_cli(argv: list[str]) -> tuple[int, dict[str, Any]]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = export.main(argv)
    return rc, json.loads(buf.getvalue())


class TestAuthorNotesProcessing(unittest.TestCase):
    def test_field213_never_strip_whole_chapter(self):
        for text in ("Chapter 1\r\nAuthor's Note: hi\r\n","Chapter 1\n\nAuthor's Note: hi\n","Chapter 1\nAuthor's Note: hi\n***\n"):
            result,removed,warnings = export.process_author_notes(text,{},chapter_num=111,strip_override=True)
            self.assertEqual(result,text)
            self.assertFalse(removed)
            self.assertTrue(warnings)
            issue = next(w for w in warnings if w["reason"]=="ambiguous_whole_chapter_kept")
            self.assertTrue(issue["preview"])
            self.assertEqual(text.splitlines()[issue["line"]-1],issue["preview"])

    def test_english_labels_do_not_delete_prose_even_with_frozen_presets(self):
        preset = _REPO_ROOT / "presets/source_languages/en/hygiene_patterns.json"
        current = json.loads(preset.read_text(encoding="utf8"))["author_note_patterns"]
        legacy = [r"^\s*(?:Author'?s?\s+Note|A/N|AN[:\s]|Before\s+the\s+Chapter|After\s+the\s+Chapter|Editor'?s?\s+Note)\b"]
        base = "Chapter 1: Dusk\nThe bell rang.\n"
        for patterns in (current, legacy):
            policy = {"separator_patterns": patterns}
            for prose in ("An old guard stood.", "An: Chờ đã!", "After the chapter ended, she cried.",
                          "Before the chapter closed, he spoke.", "Author's note was missing."):
                full = base + prose + "\nHe raised his lantern.\n"
                self.assertEqual(export.process_author_notes(full, policy, strip_override=True)[0], full)
            for label in ("AN: Thanks!", "Editor’s Note: Goodbye", "A/N: Hi"):
                full = base + label + "\n"
                self.assertEqual(export.process_author_notes(full, policy)[0], full)
                self.assertEqual(export.process_author_notes(full, policy, strip_override=True)[0], base)

    def test_template_labels_and_embedded_letter(self):
        import re
        policy = json.loads((_REPO_ROOT/"novels/_template/NOVEL_PROFILE.json").read_bytes())["author_note_policy"]
        pattern = re.compile(policy["separator_patterns"][0])
        self.assertTrue(pattern.match("PS: hello"))
        self.assertTrue(pattern.match("あとがきです"))
        self.assertFalse(pattern.match("Author's Notebook"))
        letter = "Chapter 1\nDear friend,\nPS: Meet me at midnight.\nHe closed the letter.\n"
        self.assertEqual(export.process_author_notes(letter, policy, strip_override=True)[0], letter)
        for label in ("PS: hello", "あとがきです"):
            text = "Chapter 1\nBody\n***\n" + label + "\n***\nNext scene.\n"
            cleaned = export.process_author_notes(text, policy, strip_override=True)[0]
            self.assertNotIn(label, cleaned)
            self.assertIn("Next scene.", cleaned)

    def test_curly_note_labels_are_publish_only(self):
        for label in ("Author’s Note:", "Editor's Note:", "Ghi chú của tác giả:"):
            base = "Chương 1: Sao\n" + "Đêm đã xuống.\n" * 42 + "***\n"
            note = label + " Hẹn gặp lại!"
            full = base + note + "\n"
            self.assertEqual(export.process_author_notes(full, {})[0], full)
            cleaned, removed, _ = export.process_author_notes(full, {}, chapter_num=1, strip_override=True)
            self.assertNotIn(note, cleaned)
            self.assertEqual(len(removed), 1)
            dialogue = base + "“" + note + "”\n"
            self.assertEqual(export.process_author_notes(dialogue, {}, strip_override=True)[0], dialogue)

    def test_default_keeps_author_notes(self) -> None:
        ch = "Chương 1: Khởi đầu\n\nĐoạn chính văn.\n\n---\nLời tác giả: Cảm ơn đã đọc.\n"
        cleaned, stripped, warnings = export.process_author_notes(ch, {})
        self.assertEqual(cleaned, ch)
        self.assertEqual(stripped, [])
        self.assertEqual(warnings, [])

    def test_scene_break_preserved_and_real_author_note_stripped(self) -> None:
        ch = (
            "Chương 2: Hai cảnh\n\n"
            "Cảnh một mở ra dưới ánh trăng bạc.\n\n"
            "---\n\n"
            "Cảnh hai nối tiếp vào sáng hôm sau với hành trình dài qua thung lũng.\n\n"
            "---\n"
            "Author's Note: Thanks for reading this chapter!\n"
            "See you tomorrow.\n"
        )
        policy = {"strip_in_publish": True, "separator_patterns": [r"^---+$", r"^Author's Note:"]}
        cleaned, stripped, warnings = export.process_author_notes(ch, policy, chapter_num=2)
        self.assertIn("Cảnh một mở ra dưới ánh trăng bạc.", cleaned)
        self.assertIn("---", cleaned)
        self.assertIn("Cảnh hai nối tiếp vào sáng hôm sau", cleaned)
        self.assertNotIn("Author's Note", cleaned)
        self.assertNotIn("See you tomorrow", cleaned)
        self.assertEqual(len(stripped), 1)
        # First '---' matched policy divider without an author label -> kept and reported!
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["reason"], "ambiguous_divider_kept")
        self.assertEqual(warnings[0]["chapter"], 2)

    def test_2110_dividers(self):
        for bar in ("―――","–––","———"):
            for note in ([],["Lời tác giả: Cảm ơn.",bar]):
                lines = ["Trước.", bar, *note, "Sau.", "– Thoại."]
                cleaned = export.process_author_notes("\n".join(lines), {"strip_in_publish":True,
                    "separator_patterns":["^"+bar+"$"]},chapter_num=1)[0]
                self.assertIn("Trước.", cleaned)
                self.assertIn("Sau.", cleaned)
                self.assertIn("– Thoại.", cleaned)
                self.assertNotIn("Cảm ơn.", cleaned)
                if not note:
                    self.assertIn(bar,cleaned)

    def test_enclosed_mid_chapter_author_note_keeps_following_prose(self) -> None:
        ch = (
            "Chương 3: Giữa dòng\n\n"
            "Đoạn chính văn trước.\n\n"
            "---\n"
            "Lời tác giả: Ghi chú ngắn về mốc thời gian.\n"
            "---\n\n"
            "Đoạn chính văn sau lời tác giả vẫn phải còn nguyên.\n"
        )
        cleaned, stripped, warnings = export.process_author_notes(ch, {"strip_in_publish": True}, chapter_num=3)
        self.assertIn("Đoạn chính văn trước.", cleaned)
        self.assertIn("Đoạn chính văn sau lời tác giả vẫn phải còn nguyên.", cleaned)
        self.assertNotIn("Lời tác giả", cleaned)
        self.assertEqual(len(stripped), 1)
        self.assertEqual(warnings, [])

    def test_top_of_chapter_author_note_keeps_scene_break_and_body(self) -> None:
        ch = (
            "Chương 4: Mở màn\n"
            "Lời tác giả: Bản sửa nhẹ câu chữ.\n"
            "---\n"
            "Cảnh một bắt đầu tại bến cảng.\n\n"
            "* * *\n\n"
            "Cảnh hai ở phía bên kia bờ sông.\n"
        )
        cleaned, stripped, warnings = export.process_author_notes(ch, {"strip_in_publish": True}, chapter_num=4)
        self.assertNotIn("Lời tác giả", cleaned)
        self.assertIn("Cảnh một bắt đầu tại bến cảng.", cleaned)
        self.assertIn("* * *", cleaned)
        self.assertIn("Cảnh hai ở phía bên kia bờ sông.", cleaned)
        self.assertEqual(len(stripped), 1)
        self.assertEqual(warnings, [])

    def test_ambiguous_trailing_divider_kept_and_reported(self) -> None:
        ch = (
            "Chương 5: Mơ hồ\n\n"
            "Hắn quay lưng bước vào màn đêm tĩnh mịch.\n\n"
            "---\n"
            "Hôm nay hơi mệt, mai bù thêm chương nhé.\n"
        )
        cleaned, stripped, warnings = export.process_author_notes(ch, {"strip_in_publish": True}, chapter_num=5)
        self.assertEqual(cleaned, ch)
        self.assertEqual(stripped, [])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["reason"], "ambiguous_divider_kept")

    def test_translator_inline_notes_never_stripped_as_author_notes(self) -> None:
        ch = (
            "Chương 6: Chú thích dịch giả\n\n"
            "Hắn khẽ cười [[note: Lời tác giả bản gốc dùng lối chơi chữ cổ]].\n\n"
            "Câu thứ hai [[note: Giải thích\nLời tác giả: chi tiết ẩn dụ ở chương trước]].\n"
        )
        cleaned, stripped, warnings = export.process_author_notes(ch, {"strip_in_publish": True}, chapter_num=6)
        self.assertEqual(stripped, [])
        self.assertEqual(warnings, [])
        self.assertIn("[[note: Lời tác giả bản gốc dùng lối chơi chữ cổ]]", cleaned)
        self.assertIn("Lời tác giả: chi tiết ẩn dụ ở chương trước", cleaned)


class TestW5Export(unittest.TestCase):
    def test_cross_batch_stitching_c590_610_and_zip(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            b1 = nd / "batches" / "C361_600"
            b2 = nd / "batches" / "C601_700"
            (b1 / "history").mkdir(parents=True)
            (b2 / "history").mkdir(parents=True)
            (b1 / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C361_600", 588, 600)), encoding="utf-8")
            (b2 / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C601_700", 601, 612)), encoding="utf-8")

            # Batch 1 lacks trailing newline on C600; Batch 2 starts with UTF-8 BOM on C601.
            b1_text = "\n\n".join(f"Chương {n}: Tiêu đề {n}\nNội dung chương {n}." for n in range(588, 601))
            b2_text = "\ufeff" + "\n\n".join(f"Chương {n}: Tiêu đề {n}\nNội dung chương {n}." for n in range(601, 613)) + "\n"
            (b1 / "Reader_CURRENT.txt").write_bytes(b1_text.encode("utf-8"))
            (b2 / "Reader_CURRENT.txt").write_bytes(b2_text.encode("utf-8"))

            rc, res = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export",
                "--novel", "SynNovel",
                "--chapters", "590-610",
                "--publish-only",
                "--publish-format", "plain_txt",
                "--out-dir", "c590_610",
                "--out-zip", "c590_610.zip",
            ])
            self.assertEqual(rc, c.EXIT_OK, res)
            self.assertEqual(res["chapters"], list(range(590, 611)))
            self.assertEqual(res["export_mode"], "publish_only")
            self.assertEqual(list(res["files"].keys()), ["PUBLISH.txt"])
            self.assertTrue(res["verified_readback"]["order_and_boundaries"])
            self.assertTrue(res["verified_readback"]["zip_checked"])

            out_dir = nd / "exports" / "c590_610"
            self.assertEqual(sorted(p.name for p in out_dir.iterdir()), ["PUBLISH.txt"])
            pub_text = (out_dir / "PUBLISH.txt").read_text(encoding="utf-8")
            self.assertNotIn("\ufeff", pub_text)
            self.assertNotIn("Chương 589", pub_text)
            self.assertNotIn("Chương 611", pub_text)
            self.assertIn("Chương 600: Tiêu đề 600", pub_text)
            self.assertIn("Chương 601: Tiêu đề 601", pub_text)

            zpath = nd / "exports" / "c590_610.zip"
            self.assertTrue(zpath.is_file())
            with zipfile.ZipFile(zpath, "r") as zf:
                self.assertEqual(zf.namelist(), ["PUBLISH.txt"])

    def test_legacy_single_batch_works_without_a51_review_receipt_or_freeze(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            bd = nd / "batches" / "C1_5"
            (bd / "history").mkdir(parents=True)
            # Notice: NO QA_LEDGER.jsonl, NO RAW0.txt, NO SOURCE_CLEAN.txt, release_ready=False, reader_current_sha=None
            (bd / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C1_5", 1, 5)), encoding="utf-8")
            text = "\n\n".join(f"Chương {n}: Tên {n}\nĐoạn văn {n}." for n in range(1, 6)) + "\n"
            (bd / "Reader_CURRENT.txt").write_text(text, encoding="utf-8")

            rc, res = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export",
                "--novel", "SynNovel",
                "--batch", "C1_5",
                "--publish-range", "2-4",
                "--publish-format", "markdown",
                "--out-dir", "run1",
            ])
            self.assertEqual(rc, c.EXIT_OK, res)
            self.assertEqual(res["chapters"], [2, 3, 4])
            out_dir = bd / "exports" / "run1"
            self.assertEqual(sorted(p.name for p in out_dir.iterdir()), ["FULL_Reader.txt", "PUBLISH.md"])
            # Scoped only to 2-4, never dumps unrequested chapters 1 or 5!
            rdr_out = (out_dir / "FULL_Reader.txt").read_text(encoding="utf-8")
            self.assertNotIn("Chương 1:", rdr_out)
            self.assertNotIn("Chương 5:", rdr_out)
            self.assertIn("Chương 2:", rdr_out)
            self.assertIn("Chương 4:", rdr_out)

    def test_reader_only_does_not_generate_publish_and_preserves_author_notes(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            prof = _make_profile(strip_in_publish=True, publish_format="markdown")
            ws, nd = _build_workspace(Path(td).resolve(), profile=prof)
            bd = nd / "batches" / "C1_2"
            (bd / "history").mkdir(parents=True)
            (bd / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C1_2", 1, 2)), encoding="utf-8")
            body = (
                "Chương 1: Mở\nNội dung 1 [[note: Ghi chú 1]].\n\n---\nLời tác giả: Nhắn bạn đọc.\n\n"
                "Chương 2: Kế\nNội dung 2.\n"
            )
            (bd / "Reader_CURRENT.txt").write_text(body, encoding="utf-8")

            for fmt, expected_file in [
                ("plain_txt", "FULL_Reader.txt"),
                ("markdown", "FULL_Reader.md"),
                ("epub", "FULL_Reader.epub"),
            ]:
                rc, res = _run_export_cli([
                    "--workspace", str(ws), "--json",
                    "w5-export",
                    "--novel", "SynNovel",
                    "--chapters", "1,2",
                    "--reader-only",
                    "--reader-format", fmt,
                    "--out-dir", f"rdr_{fmt}",
                ])
                self.assertEqual(rc, c.EXIT_OK, res)
                self.assertEqual(res["export_mode"], "reader_only")
                self.assertIsNone(res["publish_format"])
                out_dir = nd / "exports" / f"rdr_{fmt}"
                self.assertEqual([p.name for p in out_dir.iterdir()], [expected_file])
                if fmt != "epub":
                    self.assertIn("Lời tác giả: Nhắn bạn đọc.", (out_dir / expected_file).read_text(encoding="utf-8"))
                else:
                    self.assertTrue(res["verified_readback"]["epub_toc_and_note_links"])
                    with zipfile.ZipFile(out_dir / expected_file, "r") as zf:
                        ch1_x = zf.read("OEBPS/ch0001.xhtml").decode("utf-8")
                        self.assertIn("Lời tác giả: Nhắn bạn đọc.", ch1_x)

            # Reject contradictory flags
            rc_bad, err_bad = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "1",
                "--reader-only", "--author-notes", "strip", "--out-dir", "bad1",
            ])
            self.assertEqual(rc_bad, c.EXIT_USAGE)
            self.assertEqual(err_bad["code"], "INVALID_READER_OPTION")

            rc_both, err_both = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "1",
                "--publish-only", "--reader-only", "--out-dir", "bad2",
            ])
            self.assertEqual(rc_both, c.EXIT_USAGE)
            self.assertEqual(err_both["code"], "INVALID_EXPORT_MODE")

    def test_no_batch_posted_reader_and_standalone_external_reader_file(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            # Zero batches/ directory — only history/posted_readers + CHAPTER_MAP.csv
            pr_dir = nd / "history" / "posted_readers"
            pr_dir.mkdir(parents=True)
            pr_file = pr_dir / "arc1.txt"
            pr_text = "Chương 10: Bến cũ\nĐoạn 10.\n\nChương 11: Đường xa\nĐoạn 11.\n"
            pr_file.write_text(pr_text, encoding="utf-8")
            with (nd / "CHAPTER_MAP.csv").open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["canonical_chapter", "physical_index", "logical_index", "publish_index", "edition_id", "title", "status", "notes", "posted", "posted_reader_relpath", "chapter_byte_sha256"])
                for ch in (10, 11):
                    w.writerow([str(ch), str(ch), str(ch), str(ch), "main", f"Ch {ch}", "NORMAL", "", "false", "history/posted_readers/arc1.txt", ""])

            rc, res = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "10,11",
                "--publish-only", "--publish-format", "plain_txt", "--out-dir", "from_posted",
            ])
            self.assertEqual(rc,c.EXIT_CONFLICT)
            self.assertEqual(res["code"],"READER_MISSING")

            # Standalone external reader file outside workspace (read-only, original preserved)
            ext_reader = Path(td).resolve() / "loose_reader.txt"
            ext_text = "Chương 1: Rời 1\nVăn bản 1.\n\nChương 2: Rời 2\nVăn bản 2.\n\nChương 3: Rời 3\nVăn bản 3.\n"
            ext_reader.write_text(ext_text, encoding="utf-8")
            orig_sha = c.sha256_file(ext_reader)

            rc_all, res_all = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel",
                "--reader-file", str(ext_reader),
                "--publish-only", "--publish-format", "markdown",
                "--out-dir", "from_loose_all",
            ])
            self.assertEqual(rc_all, c.EXIT_OK, res_all)
            self.assertEqual(res_all["chapters"], [1, 2, 3])
            self.assertEqual(c.sha256_file(ext_reader), orig_sha)

            rc_sub, res_sub = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel",
                "--reader-file", str(ext_reader),
                "--chapters", "1,3",
                "--reader-only", "--reader-format", "plain_txt",
                "--out-dir", "from_loose_sub",
            ])
            self.assertEqual(rc_sub, c.EXIT_OK, res_sub)
            self.assertEqual(res_sub["chapters"], [1, 3])
            self.assertEqual(c.sha256_file(ext_reader), orig_sha)

    def test_existing_zip_and_nonempty_out_dir_never_modified(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            bd = nd / "batches" / "C1_1"
            (bd / "history").mkdir(parents=True)
            (bd / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C1_1", 1, 1)), encoding="utf-8")
            (bd / "Reader_CURRENT.txt").write_text("Chương 1: Một\nNội dung.\n", encoding="utf-8")

            old_zip = nd / "exports" / "old.zip"
            old_zip.write_bytes(b"ORIGINAL_ZIP_BYTES")
            old_sha = c.sha256_file(old_zip)

            rc_zip, err_zip = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "1",
                "--publish-only", "--out-dir", "fresh_dir", "--out-zip", "old.zip",
            ])
            self.assertEqual(rc_zip, c.EXIT_CONFLICT)
            self.assertEqual(err_zip["code"], "OUTPUT_EXISTS")
            self.assertEqual(c.sha256_file(old_zip), old_sha)

            used_dir = nd / "exports" / "used_dir"
            used_dir.mkdir(parents=True)
            sentinel = used_dir / "keep.txt"
            sentinel.write_text("do not touch", encoding="utf-8")
            rc_dir, err_dir = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "1",
                "--publish-only", "--out-dir", "used_dir",
            ])
            self.assertEqual(rc_dir, c.EXIT_CONFLICT)
            self.assertEqual(err_dir["code"], "EXPORT_DIR_NOT_EMPTY")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do not touch")

    def test_missing_duplicate_hold_and_edition_errors(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            b1 = nd / "batches" / "C1_3"
            b2 = nd / "batches" / "C3_4"
            (b1 / "history").mkdir(parents=True)
            (b2 / "history").mkdir(parents=True)
            (b1 / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C1_3", 1, 3, hold=[2])), encoding="utf-8")
            (b2 / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C3_4", 3, 4)), encoding="utf-8")
            (b1 / "Reader_CURRENT.txt").write_text("Chương 1: A\nX.\n\nChương 2: B\nY.\n\nChương 3: C\nVersion 1.\n", encoding="utf-8")
            (b2 / "Reader_CURRENT.txt").write_text("Chương 3: C\nVersion 2.\n\nChương 4: D\nZ.\n", encoding="utf-8")

            # Hold
            rc_h, err_h = _run_export_cli(["--workspace", str(ws), "--json", "w5-export", "--novel", "SynNovel", "--chapters", "2", "--publish-only", "--out-dir", "e_hold"])
            self.assertEqual(rc_h,c.EXIT_OK,err_h)
            self.assertEqual(err_h["chapters"],[2])

            # Missing
            rc_m, err_m = _run_export_cli(["--workspace", str(ws), "--json", "w5-export", "--novel", "SynNovel", "--chapters", "99", "--publish-only", "--out-dir", "e_miss"])
            self.assertEqual(rc_m, c.EXIT_CONFLICT)
            self.assertEqual(err_m["code"], "READER_MISSING")

            # Conflicting duplicate across batches
            rc_d, err_d = _run_export_cli(["--workspace", str(ws), "--json", "w5-export", "--novel", "SynNovel", "--chapters", "3", "--publish-only", "--out-dir", "e_dup"])
            self.assertEqual(rc_d, c.EXIT_CONFLICT)
            self.assertEqual(err_d["code"], "READER_OVERLAP")

            # Unknown edition
            rc_ed, err_ed = _run_export_cli(["--workspace", str(ws), "--json", "w5-export", "--novel", "SynNovel", "--edition", "bogus", "--chapters", "1", "--publish-only", "--out-dir", "e_ed"])
            self.assertEqual(rc_ed, c.EXIT_CONFLICT)
            self.assertEqual(err_ed["code"], "UNKNOWN_EDITION")

    def test_inline_notes_modes_and_epub3_links_and_rtl(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ar_prof = _make_profile(
                "SynAr",
                target_language="ar",
                rtl=True,
                publish_format="epub",
                target_chapter_label="الفصل",
            )
            ws, nd = _build_workspace(Path(td).resolve(), novel_id="SynAr", profile=ar_prof)
            bd = nd / "batches" / "C1_2"
            (bd / "history").mkdir(parents=True)
            (bd / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynAr", "C1_2", 1, 2)), encoding="utf-8")
            ar_text = (
                "الفصل 1: البداية\n"
                "قال البطل جملة مهمة [[note: ملاحظة المترجم الأولى]].\n"
                "[[note: ملاحظة مستقلة في سطر وحدها]]\n"
                "***\n"
                "تواصلت القصة بعد الفاصل.\n\n"
                "الفصل 2: الطريق\n"
                "وصل المسافر إلى المدينة.\n"
            )
            (bd / "Reader_CURRENT.txt").write_text(ar_text, encoding="utf-8")

            # EPUB 3 keep (with RTL + bidirectional footnotes)
            rc, res = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynAr", "--chapters", "1-2",
                "--publish-only", "--publish-format", "epub", "--note-mode", "keep",
                "--out-dir", "ar_epub_keep",
            ])
            self.assertEqual(rc, c.EXIT_OK, res)
            self.assertTrue(res["verified_readback"]["rtl"])
            self.assertTrue(res["verified_readback"]["epub_toc_and_note_links"])
            epub_path = nd / "exports" / "ar_epub_keep" / "PUBLISH.epub"
            with zipfile.ZipFile(epub_path, "r") as zf:
                opf = zf.read("OEBPS/content.opf").decode("utf-8")
                nav = zf.read("OEBPS/nav.xhtml").decode("utf-8")
                ch1 = zf.read("OEBPS/ch0001.xhtml").decode("utf-8")
                self.assertIn('page-progression-direction="rtl"', opf)
                self.assertIn('dir="rtl"', nav)
                self.assertIn("فهرس الفصول", nav)
                self.assertIn('dir="rtl"', ch1)
                self.assertIn('href="#fn-c1-1"', ch1)
                self.assertIn('id="fn-c1-1"', ch1)
                self.assertIn('href="#ref-c1-1"', ch1)
                self.assertIn('<hr class="scene-break" />', ch1)

            # EPUB 3 strip (including standalone-line note!)
            rc_s, res_s = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynAr", "--chapters", "1-2",
                "--publish-only", "--publish-format", "epub", "--note-mode", "strip",
                "--out-dir", "ar_epub_strip",
            ])
            self.assertEqual(rc_s, c.EXIT_OK, res_s)

            # TXT endnotes & strip
            rc_end, res_end = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynAr", "--chapters", "1-2",
                "--publish-only", "--publish-format", "plain_txt", "--note-mode", "endnotes",
                "--out-dir", "ar_txt_endnotes",
            ])
            self.assertEqual(rc_end, c.EXIT_OK, res_end)
            end_txt = (nd / "exports" / "ar_txt_endnotes" / "PUBLISH.txt").read_text(encoding="utf-8")
            self.assertIn("[1]", end_txt)
            self.assertIn("Notes:", end_txt)
            self.assertNotIn("[[note:", end_txt)

    def test_hako_custom_prose(self):
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            bd = nd/"batches/C1_1"
            (bd/"history").mkdir(parents=True)
            (bd/"BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel","C1_1",1,1)),encoding="utf8")
            source = "Chương 1: Arrival\nA\n~~~\n“‘Body’”\n***\n“‘Xem tại https://example.com’”\n~~~\nText\n"
            (bd/"Reader_CURRENT.txt").write_bytes(source.encode())
            tpl = nd/"template.json"
            for label,header in (("plain","A"),("hako","***")):
                tpl.write_text(json.dumps(dict(chapter_header_template=header+" {chapter} {title}",
                    chapter_header_no_title_template=header+" {chapter}",scene_break_replacement="SPLIT")),encoding="utf8")
                rc,res = _run_export_cli(["--workspace",str(ws),"--json","w5-export","--novel","SynNovel",
                    "--chapters","1","--publish-only","--publish-format","custom","--custom-template",str(tpl),"--out-dir",label])
                self.assertEqual(rc,c.EXIT_OK,res)
                text = Path(next(iter(res["exported_files"].values()))["path"]).read_text(encoding="utf8")
                self.assertIn("SPLIT",text)
                self.assertIn("“ ‘Body’ ”" if header=="***" else "“‘Body’”",text)
                self.assertIn("“ ‘Xem tại https://example.com’ ”" if header=="***"
                              else "“‘Xem tại https://example.com’”",text)
                self.assertEqual((bd/"Reader_CURRENT.txt").read_bytes(),source.encode())

    def test_reserved_prefix_after_custom_render(self):
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            bd = nd / "batches" / "C1_1"
            (bd / "history").mkdir(parents=True)
            (bd / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel","C1_1",1,1)),encoding="utf8")
            (bd / "Reader_CURRENT.txt").write_text("Chương 1: Arrival\nBody.\n   ****!\n",encoding="utf8")
            tpl = nd/"template.json"
            tpl.write_text(json.dumps(dict(chapter_header_template="*** {chapter} {title}",
                chapter_header_no_title_template="*** {chapter}")), encoding="utf8")
            args = ["--workspace", str(ws),"--json","w5-export","--novel","SynNovel","--chapters","1","--publish-only"]
            rc,res = _run_export_cli(args+["--publish-format","custom","--custom-template",str(tpl),"--out-dir","ambiguous"])
            self.assertEqual(res.get("code"),"AMBIGUOUS_CHAPTER_PREFIX",res)
            self.assertFalse((nd/"exports"/"ambiguous").exists())
            rc,res = _run_export_cli(args+["--publish-format","plain_txt","--out-dir","plain"])
            self.assertEqual(rc,c.EXIT_OK,res)
            self.assertFalse(res["publish_authorized"])
            self.assertIn("****!",Path(res["exported_files"]["PUBLISH.txt"]["path"]).read_text(encoding="utf8"))

    def test_custom_templates_split_modes_and_channel_author_notes(self) -> None:
        with tempfile.TemporaryDirectory() as td, _ensure_common_reader_api():
            ws, nd = _build_workspace(Path(td).resolve())
            bd = nd / "batches" / "C1_3"
            (bd / "history").mkdir(parents=True)
            (bd / "BATCH_STATE.json").write_text(json.dumps(_make_batch_state("SynNovel", "C1_3", 1, 3)), encoding="utf-8")
            body = (
                "Chương 1: Khởi hành\nCảnh 1.\n---\nCảnh 2.\n\n---\nLời tác giả: Cuối ch1.\n\n"
                "Chương 2: Qua cầu\nĐoạn 2 [[note: Chú thích 2]].\n\n"
                "Chương 3\nĐoạn 3.\n"
            )
            (bd / "Reader_CURRENT.txt").write_text(body, encoding="utf-8")

            # per_chapter + channel strip_author_notes=true (overrides default False!)
            tpl_per = nd / "tpl_per.json"
            tpl_per.write_text(json.dumps({
                "split_mode": "per_chapter",
                "chapter_header_template": "Ch.{chapter} - {title}",
                "chapter_header_no_title_template": "Ch.{chapter}",
                "chapter_filename_template": "chap_{chapter:03d}.txt",
                "scene_break_replacement": "~~~",
                "strip_author_notes": True,
                "file_extension": ".txt",
            }), encoding="utf-8")

            rc_p, res_p = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "1-3",
                "--publish-only", "--publish-format", "custom",
                "--custom-template", str(tpl_per),
                "--note-mode", "endnotes",
                "--out-dir", "custom_per", "--out-zip", "custom_per.zip",
            ])
            self.assertEqual(rc_p, c.EXIT_OK, res_p)
            self.assertTrue(res_p["strip_author_notes"])
            self.assertEqual(sorted(res_p["files"].keys()), ["chap_001.txt", "chap_002.txt", "chap_003.txt"])
            c1 = (nd / "exports" / "custom_per" / "chap_001.txt").read_text(encoding="utf-8")
            self.assertIn("Ch.1 - Khởi hành", c1)
            self.assertIn("~~~", c1)
            self.assertNotIn("Lời tác giả", c1)
            c2 = (nd / "exports" / "custom_per" / "chap_002.txt").read_text(encoding="utf-8")
            self.assertIn("[1]", c2)
            self.assertIn("Notes:", c2)
            c3 = (nd / "exports" / "custom_per" / "chap_003.txt").read_text(encoding="utf-8")
            self.assertIn("Ch.3", c3)

            rc, result = _run_export_cli([
                "--workspace",str(ws),"--json","w5-export","--novel","SynNovel","--chapters","1-3",
                "--publish-only","--publish-format","hako-txt","--split-chapters","2","--out-dir","studio"])
            self.assertEqual(rc,c.EXIT_OK,result)
            self.assertEqual(sorted(result["files"]),["SynNovel_Hako_C1_2.txt","SynNovel_Hako_C3.txt"])
            self.assertEqual((nd/"exports"/"studio"/"SynNovel_Hako_C1_2.txt").read_text(encoding="utf-8").count("*** "),2)

            # every_n_chapters
            tpl_n = nd / "tpl_n.json"
            tpl_n.write_text(json.dumps({
                "split_mode": "every_n_chapters",
                "split_chapters": 2,
                "batch_filename_template": "part_{index}_{start:03d}_{end:03d}.txt",
                "file_extension": ".txt",
            }), encoding="utf-8")
            rc_n, res_n = _run_export_cli([
                "--workspace", str(ws), "--json",
                "w5-export", "--novel", "SynNovel", "--chapters", "1-3",
                "--publish-only", "--publish-format", "custom",
                "--custom-template", str(tpl_n),
                "--out-dir", "custom_n",
            ])
            self.assertEqual(rc_n, c.EXIT_OK, res_n)
            self.assertEqual(sorted(res_n["files"].keys()), ["part_1_001_002.txt", "part_2_003_003.txt"])
            # Default author notes kept when template did not set strip_author_notes
            self.assertFalse(res_n["strip_author_notes"])
            self.assertIn("Lời tác giả: Cuối ch1.", (nd / "exports" / "custom_n" / "part_1_001_002.txt").read_text(encoding="utf-8"))

    def test_removed_obsolete_surfaces_and_dependencies(self) -> None:
        # freeze-exports CLI subcommand is removed
        rc, err = _run_export_cli(["--json", "freeze-exports", "--novel", "SynNovel", "--batch", "C1"])
        self.assertEqual(rc, c.EXIT_USAGE)
        self.assertEqual(err["code"], "CLI_USAGE_ERROR")
        self.assertFalse(hasattr(export, "cmd_freeze_exports"))

        # Source inspection: no obsolete A51/review/egress/freeze/session/slot/receipt dependencies
        src = Path(export.__file__).read_text(encoding="utf-8")
        for forbidden in (
            "evaluate_review",
            "resolve_choice",
            "QA_LEDGER",
            "check_a51",
            "assert_release_ready_binding",
            "egress",
            "freeze_exports",
            ".frozen_export",
            "export_receipt.json",
            "slot_generation",
            "session_history",
            "verification_level",
            "independent_verified",
        ):
            self.assertNotIn(forbidden, src, f"Obsolete dependency {forbidden!r} found in export.py")

    def test_epub_gate_rejects_broken_footnote_backlink(self) -> None:
        raw = export._build_epub3_bytes(
            title="Test",
            lang="vi",
            book_uuid="urn:uuid:00000000-0000-0000-0000-000000000001",
            chapters=[(1, "Chương 1: A", "Chương 1: A\nDòng có [[note: Chú thích]].\n")],
            rtl=False,
            note_mode="keep",
        )
        # Tamper backlink in ch0001.xhtml
        tampered = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(tampered, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == "OEBPS/ch0001.xhtml":
                    data = data.replace(b'href="#ref-c1-1"', b'href="#ref-missing"')
                zout.writestr(info, data)
        with self.assertRaises(c.UNTWError) as ctx:
            export.verify_epub3_export_gate(tampered.getvalue(), "vi", 1)
        self.assertEqual(ctx.exception.code, "EPUB3_FOOTNOTE_BACKLINK_BROKEN")

# Release 13 cases
import unittest

class TestRevision13(unittest.TestCase):
    def test_preserve_markdown_projection(self):
        from core.workflow.helpers import export
        text = export._render_markdown_chapters([(1,"Chapter 1","Chapter 1\n\nAlpha\nBeta")]).decode()
        self.assertIn("Alpha",text)
        self.assertIn("Beta",text)


class TestPlainText(unittest.TestCase):
    def test_safe_inline_formatting(self):
        clean = export._plain_txt_chapter
        title = "*** **Chapter**\r\n"
        note = "[[note: **keep this**]]"
        raw = title + "**strong words** and `some words` " + note + "\r\n"
        self.assertEqual(clean(raw), title + "strong words and some words " + note + "\r\n")
        for s in ["(*/ω＼*) c*t c*t *boong*", "> line", "***", "2 ** 3", r"\**keep**", "`a+b`", "**unclosed", "***bold***", "```\n**unchanged**\n```"]:
            self.assertEqual(clean(title+s),title+s)

class TestChapterEnd(unittest.TestCase):
    def test_epub_readback_after_terminal_divider(self):
        for end in ("===","───","***","==="+"\nNext.","───\n==="):
            chapters=[(1,"Chương 1","Chương 1\nBody.\n\n"+end+"\n")]
            for mode in ("keep","strip"):
                with self.subTest(end=end,mode=mode):
                    data=export._build_epub3_bytes(title="Test",lang="vi",chapters=chapters,rtl=False,
                        book_uuid="urn:uuid:00000000-0000-0000-0000-000000000001",note_mode=mode)
                    export.verify_epub3_export_gate(data,"vi",1,chapters,expected_note_mode=mode)
                    altered=[(1,"Chương 1",chapters[0][2].replace("Body.","Other."))]
                    with self.assertRaises(c.UNTWError):
                        export.verify_epub3_export_gate(data,"vi",1,altered,expected_note_mode=mode)

    def test_orphan_only(self):
        from core.workflow.helpers import _common as cm
        for marker in ("***","* * *","---","＊＊＊"):
            self.assertEqual(cm.trim_orphan_scene("Body.\r\n"+marker+"\r\n"),"Body.\r\n")
        for body in ("***","A\n***\nB","A\n****\n***","A\n> ***","A\n```\n***","“A\n***","A\n……","A\n——","A\n[[note: x]]\n***"):
            self.assertEqual(cm.trim_orphan_scene(body),body)

if __name__ == "__main__":
    unittest.main()

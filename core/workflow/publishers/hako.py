"""Clean-Room Hako Publisher Adapter (UNTW).

100% clean-room Python 3.11-3.15 stdlib core (AGPL-3.0-only, dependencies = []).
Playwright is strictly optional and lazy-imported ONLY during live browser execution.
- Verified P2a authenticated DOM selectors (PILOT_P2A_AUTHENTICATED_DOM_RECEIPT_2026-12-12.json).
- Fail-closed on unverified live write-only operations without exact operation consent.
- Zero passwords/cookies in repo or Google Drive; browser profile strictly OS-local.
- Live writes require explicit user authority and --apply on the reviewed packet.
- Zero orphan inline notes (reuses existing [note<id>] on unchanged/moved/edited notes).
- Chapter selections use individual native requests. Consolidated text is a draft only.
- Cloud -> PC publish_bundle.json fallback for Mobile-Only / Gemini Tasks users.
"""

from __future__ import annotations

import argparse
import math
import random
import time
import unicodedata
import difflib
from html.parser import HTMLParser
import hashlib
import html
import importlib.util
import json
import os
import tempfile
from contextlib import contextmanager, ExitStack
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.workflow.crawlers.hako import ALLOWED_HAKO_HOSTS, DEFAULT_HAKO_MIRRORS, get_os_hako_profile_dir
from core.workflow.helpers import _common as c
from core.workflow.helpers import inline_notes
from core.workflow.publishers.base import (
    DeletePlan,
    NoteDiffPlan,
    PublisherAdapter,
    RemoteEditDelta,
    RemoteEditHunk,
    RemoteUndoPlan,
    SyncPlan,
)
from core.workflow.tests import validate_schemas as vs

_FORBIDDEN_SECRET_KEYS = frozenset(
    {"password", "passwd", "cookie", "cookies", "session_token", "csrf_token", "auth_token", "secret"}
)
_MIN_REMOTE_CONTEXT_CHARS = 40
_MAX_REMOTE_CONTEXT_CHARS = 320
_MIN_LOCAL_PROSE_CHARS = 6
_PROTECTED_HTML_RE = re.compile(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>|&[^;\s<]+;|\[note[^\]]*\]""", re.I)
_HTML_TOKEN_RE = re.compile(
    r"""<(?:[^>"']|"[^"]*"|'[^']*')*>|&[^;\s<]+;|\[note[^\]]*\]|\s+|[^\s<>&\[\]]+|[<>&\[\]]""",
    re.I,
)
_TAG_ONLY_RE = re.compile(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>""")
_LEFT_BREAK_RE = re.compile(r"(?:</p>|<br\s*/?>|\r?\n|[.!?。！？]\s+)", re.I)
_RIGHT_BREAK_RE = re.compile(r"(?:</p>|<br\s*/?>|\r?\n|[.!?。！？](?=\s|<|$))", re.I)

HAKO_SELECTORS: dict[str, str] = {
    "edit_url_tpl": "{base_url}/action/chapter/{chapter_id}/edit",
    "update_action": "/action/chapter/update",
    "create_url_tpl": "{base_url}/action/chapter/create/book={book_id}",
    "store_action": "/action/chapter/store",
    "title_input": 'input[name="title"]',
    "complete_cb1": 'input#complete_cb1[name="complete"]',
    "complete_cb2": 'input#complete_cb2[name="complete"]',
    "editor_prosemirror": "div.tiptap.ProseMirror",
    "reason_input": 'input[name="reason"]',
    "submit_update_text": "Cập nhật chương",
    "submit_create_text": "Thêm chương",
    "note_btn": 'button[data-cmd="note"]',
    "note_modal_prosemirror": ".tiptap-editor .tiptap-content div.tiptap.ProseMirror",
    "note_modal_save": ".note-modal-save",
    "note_modal_cancel": ".note-modal-cancel",
    "chapter_delete_link_tpl": 'a[href$="/action/chapter/{chapter_id}/delete"]',
    "book_delete_link_tpl": 'a[href$="/action/book/{book_id}/delete"]',
    "topic_1610_path": "/thao-luan/1610-trang-yeu-cau-xoa-truyentapchuong",
    "topic_1610_form": "form.comment_form",
    "topic_1610_iframe": "iframe#mce_0_ifr",
    "topic_1610_body": "#tinymce.mce-content-body",
    "topic_1610_spoiler": "input#comment-spoiler-new",
    "topic_1610_submit": 'input.button[value="Đăng bình luận"]',
}

UNVERIFIED_WRITE_UNKNOWNS: tuple[str, ...] = (
    "server_500_char_count_mode_plain_vs_html",
    "existing_note_edit_delete_v_x_controls",
    "chapter_store_redirect_and_delete_confirm_form",
)

DEFAULT_DELETE_DIRECT_HOURS = 24.0


class HakoPublishError(c.UNTWError):
    """Structured fail-closed error for Hako publisher operations."""


def check_playwright_available() -> bool:
    return importlib.util.find_spec("playwright") is not None


def require_playwright_or_fail() -> None:
    if not check_playwright_available():
        raise HakoPublishError(
            c.EXIT_USAGE,
            "OPTIONAL_DEPENDENCY_MISSING",
            'Playwright is not installed. Run: pip install ".[hako]" && playwright install chromium',
        )


def validate_hako_base_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(str(base_url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in ALLOWED_HAKO_HOSTS:
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_HOST_NOT_ALLOWED",
            f"Configured Hako base_url {base_url!r} rejected; allowed hosts: {sorted(ALLOWED_HAKO_HOSTS)}.",
        )
    return f"{parsed.scheme}://{host}"


def load_hako_config(workspace: Path) -> dict[str, Any]:
    cfg_path = workspace / "user_config" / "hako_config.json"
    default_cfg: dict[str, Any] = {
        "schema_version": 1,
        "base_url": DEFAULT_HAKO_MIRRORS[0],
        "mirrors": list(DEFAULT_HAKO_MIRRORS),
        "browser_profile_dir": str(get_os_hako_profile_dir("untw")),
        "max_note_chars": None,
        "delay_min_sec": 1.5,
        "delay_max_sec": 2.0,
    }
    if not cfg_path.is_file():
        return default_cfg
    raw = json.loads(c.read_utf8_strict(cfg_path))
    if not isinstance(raw, dict):
        raise HakoPublishError(c.EXIT_USAGE, "INVALID_HAKO_CONFIG", "user_config/hako_config.json must be a JSON object.")
    bad_keys = sorted(k for k in raw if str(k).strip().lower() in _FORBIDDEN_SECRET_KEYS)
    if bad_keys:
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_SECRET_IN_CONFIG_FORBIDDEN",
            f"Credentials/cookies are forbidden in user_config/hako_config.json: {bad_keys}",
        )
    merged = {**default_cfg, **raw}
    merged["base_url"] = validate_hako_base_url(str(merged["base_url"]))
    prof_dir = Path(str(merged["browser_profile_dir"])).resolve()
    ws_real = Path(os.path.realpath(str(workspace)))
    try:
        prof_dir.relative_to(ws_real)
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_PROFILE_INSIDE_WORKSPACE_FORBIDDEN",
            "browser_profile_dir must live outside the synced workspace (e.g. %LOCALAPPDATA%/untw_hako_browser_profile).",
        )
    except ValueError:
        pass
    return merged


def get_hako_ledger_path(novel_dir: Path) -> Path:
    return novel_dir / "publish" / "hako_ledger.json"


def load_hako_ledger(novel_dir: Path, *, novel_id: str, base_url: str = DEFAULT_HAKO_MIRRORS[0]) -> dict[str, Any]:
    lp = get_hako_ledger_path(novel_dir)
    if lp.is_file():
        doc = json.loads(c.read_utf8_strict(lp))
        if not isinstance(doc, dict):
            raise HakoPublishError(c.EXIT_CONFLICT, "INVALID_HAKO_LEDGER", f"Corrupt Hako ledger: {lp}")
        doc.setdefault("chapters", {})
        doc.setdefault("remote_deltas", {})
        return doc
    return {
        "schema_version": 1,
        "novel_id": novel_id,
        "base_url": validate_hako_base_url(base_url),
        "series_id": None,
        "section": "truyen",
        "book_id": None,
        "chapters": {},
        "remote_deltas": {},
        "updated_at": c.utc_now_iso(),
    }


def get_last_remote_delta(
    ledger: dict[str, Any],
    *,
    chapter_id: str | None = None,
    chapter_num: int | None = None,
) -> dict[str, Any] | None:
    """Return the latest recorded remote edit delta for a chapter_id or mapped chapter_num."""
    cid = str(chapter_id).strip() if chapter_id is not None else ""
    if not cid and chapter_num is not None:
        entry = (ledger.get("chapters") or {}).get(str(chapter_num))
        if isinstance(entry, dict) and entry.get("chapter_id"):
            cid = str(entry["chapter_id"]).strip()
    if not cid:
        return None
    raw = (ledger.get("remote_deltas") or {}).get(cid)
    return json.loads(json.dumps(raw)) if isinstance(raw, dict) else None


def prune_verified_full_text(ledger: dict[str, Any]) -> None:
    """Remove temporary/legacy full-text copies from verified ledger entries and finished runs."""
    for entry in (ledger.get("chapters") or {}).values():
        if not isinstance(entry, dict):
            continue
        if entry.get("sync_status") != "unknown_submit":
            entry.pop("remote_before", None)
            entry.pop("remote_backups", None)
            entry.pop("pending_submit", None)
    for run in (ledger.get("admin_runs") or {}).values():
        if not isinstance(run, dict):
            continue
        if not run.get("pending"):
            run["pending"] = None
        closed = run.get("closed_unapplied")
        if isinstance(closed, dict) and "before" in closed:
            before_obj = closed.pop("before", None)
            if before_obj is not None and "before_sha256" not in closed:
                closed["before_sha256"] = _digest(before_obj)
    for urun in (ledger.get("undo_runs") or {}).values():
        if isinstance(urun, dict) and not urun.get("pending"):
            urun["pending"] = None


def _scrub_packet_file(path: Path, allowed_root: Path, scrubbed_doc: dict[str, Any]) -> None:
    """Atomically replace a completed/closed packet file with a metadata-only receipt (zero full text)."""
    if not path.is_file() or c.is_reparse_or_symlink(path):
        raise OSError("Unexpected receipt path")
    try:
        cur = json.loads(c.read_bytes_strict(path))
        if isinstance(cur, dict) and cur.get("_scrubbed") is True:
            return
    except Exception:
        pass
    c.atomic_write_json(path, scrubbed_doc, allowed_root=allowed_root)


def save_hako_ledger(novel_dir: Path, ledger: dict[str, Any]) -> str:
    _require(".." not in novel_dir.parts, "HAKO_LEDGER_SCOPE")
    novel_dir = novel_dir.absolute()
    _require(novel_dir.is_dir() and novel_dir.resolve() == novel_dir, "HAKO_LEDGER_SCOPE")
    _require(novel_dir.parent.name != "novels" or novel_dir.parts[-4:-2] != novel_dir.parts[-2:],
             "HAKO_LEDGER_SCOPE")
    lp = c.assert_no_junction_escape(get_hako_ledger_path(novel_dir), novel_dir)
    lp.parent.mkdir(parents=True, exist_ok=True)
    prune_verified_full_text(ledger)
    ledger["updated_at"] = c.utc_now_iso()
    return (c.atomic_write_json(lp, ledger, allowed_root=novel_dir), c.sha256_file(lp))[1]


def check_title_guard(local_title: str, remote_title: str | None, *, allow_title_change: bool = False) -> None:
    if not remote_title:
        return
    if local_title.strip() != remote_title.strip() and not allow_title_change:
        raise HakoPublishError(
            c.EXIT_CONFLICT,
            "HAKO_TITLE_MISMATCH",
            f"Title Guard blocked update: local={local_title!r} != remote={remote_title!r} (pass --allow-title-change to confirm).",
        )


def reconcile_unknown_submit(
    ledger: dict[str, Any],
    remote_toc_chapters: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """A TOC is a hint only. Neither a title match nor absence authorizes retry."""
    return [
        {"chapter": key, "action": "KEEP_UNKNOWN_REQUIRE_READBACK",
         "matches": sum(1 for row in remote_toc_chapters if row.get("title") == item.get("title"))}
        for key, item in sorted(ledger.get("chapters", {}).items())
        if isinstance(item, dict) and item.get("sync_status") == "unknown_submit"
    ]


def _normalize_remote_notes(existing_remote_notes: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Validate and normalize remote note records (accepting Pull seed keys, rejecting empty/duplicate IDs)."""
    norm: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, r_item in enumerate(existing_remote_notes or []):
        raw_id = r_item.get("note_id") if r_item.get("note_id") is not None else r_item.get("remote_note_id")
        rid = str(raw_id or "").strip()
        if not rid:
            raise HakoPublishError(
                c.EXIT_CONFLICT,
                "INVALID_REMOTE_NOTE_ID",
                f"Remote note record #{idx} has empty note_id/remote_note_id.",
            )
        if not rid.startswith("note"):
            rid = f"note{rid}"
        if rid in seen_ids:
            raise HakoPublishError(
                c.EXIT_CONFLICT,
                "DUPLICATE_REMOTE_NOTE_ID",
                f"Duplicate remote note_id {rid!r} detected in ledger.",
            )
        seen_ids.add(rid)
        r_text = str(r_item.get("plain_text") if r_item.get("plain_text") is not None else (r_item.get("text") or "")).strip()
        r_sha = str(r_item.get("note_sha256") or hashlib.sha256(r_text.encode("utf-8")).hexdigest())
        norm.append({"note_id": rid, "plain_text": r_text, "note_sha256": r_sha})
    return norm


def plan_note_diff(
    chapter_num: int,
    chapter_text: str,
    existing_remote_notes: list[dict[str, Any]] | None = None,
    *,
    max_note_chars: int | None = None,
) -> NoteDiffPlan:
    """Diff canonical [[note: ...]] against remote Hako notes while reusing unchanged [note<id>] (0 orphan notes)."""
    try:
        local_spans = inline_notes.validate_inline_notes(
            chapter_text,
            max_note_chars=max_note_chars,
            chapter_id=chapter_num,
        )
    except inline_notes.InlineNoteError as exc:
        raise HakoPublishError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc

    remote_list = _normalize_remote_notes(existing_remote_notes)
    hashes = [r["note_sha256"] for r in remote_list]
    _require(len(hashes) == len(set(hashes)) and not (hashes and len({sp.note_sha256 for sp in local_spans}) != len(local_spans)), "HAKO_AMBIGUOUS_NOTE_ID")
    used_remote_ids: set[str] = set()
    matched_local_indices: dict[int, dict[str, Any]] = {}

    preserved: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    edited: list[dict[str, Any]] = []
    added: list[dict[str, Any]] = []
    deleted: list[dict[str, Any]] = []

    # Pass 1: exact text/sha match (preserve at same position, or move to new position reusing same note_id)
    for pos, sp in enumerate(local_spans):
        for r_pos, r_item in enumerate(remote_list):
            rid = str(r_item.get("note_id") or "")
            if not rid or rid in used_remote_ids:
                continue
            r_text = str(r_item.get("plain_text") or "").strip()
            r_sha = str(r_item.get("note_sha256") or hashlib.sha256(r_text.encode("utf-8")).hexdigest())
            if r_sha == sp.note_sha256:
                used_remote_ids.add(rid)
                matched_local_indices[pos] = r_item
                rec = {
                    "note_id": rid,
                    "local_index": sp.index,
                    "old_position": r_pos,
                    "new_position": pos,
                    "note_sha256": sp.note_sha256,
                    "plain_text": sp.plain_text,
                }
                if r_pos == pos:
                    preserved.append(rec)
                else:
                    moved.append(rec)
                break

    # Pass 2: positional edit reuse for remaining unmatched local notes paired with unused remote notes
    unmatched_remotes = [r for r in remote_list if str(r.get("note_id") or "") not in used_remote_ids]
    _require(len(unmatched_remotes) <= 1 or len(local_spans) == len(matched_local_indices), "HAKO_AMBIGUOUS_NOTE_EDIT")
    rem_cursor = 0
    for pos, sp in enumerate(local_spans):
        if pos in matched_local_indices:
            continue
        if rem_cursor < len(unmatched_remotes):
            r_item = unmatched_remotes[rem_cursor]
            rem_cursor += 1
            rid = str(r_item.get("note_id") or "")
            used_remote_ids.add(rid)
            edited.append(
                {
                    "note_id": rid,
                    "local_index": sp.index,
                    "old_text": str(r_item.get("plain_text") or ""),
                    "new_text": sp.plain_text,
                    "note_sha256": sp.note_sha256,
                }
            )
        else:
            added.append(
                {
                    "local_index": sp.index,
                    "plain_text": sp.plain_text,
                    "note_sha256": sp.note_sha256,
                }
            )

    for r_item in remote_list:
        rid = str(r_item.get("note_id") or "")
        if rid and rid not in used_remote_ids:
            deleted.append({"note_id": rid, "plain_text": str(r_item.get("plain_text") or "")})

    return NoteDiffPlan(
        chapter_num=chapter_num,
        preserved=preserved,
        moved=moved,
        edited=edited,
        added=added,
        deleted=deleted,
        orphan_created_count=0,
    )


def _parse_iso_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _check_delete_scope(ledger, novel_id, base_url):
    _require(ledger.get("novel_id") == novel_id and ledger.get("base_url") == validate_hako_base_url(base_url),
             "HAKO_LEDGER_SCOPE")


def chapter_delete_preview(targets, plan, reason):
    """One selection, one official form per mapped chapter. Never submit a draft."""
    mapped = {}
    for item in targets:
        number = int(item["chapter_num"])
        cid = str(item.get("chapter_id") or "").strip()
        _require(re.fullmatch(r"[1-9][0-9]*", cid) and mapped.get(number, cid) == cid,
                 "HAKO_DELETE_MAPPING")
        mapped[number] = cid
    _require(len(set(mapped.values())) == len(mapped), "HAKO_DELETE_DUPLICATE_ID")
    direct = {t["chapter_num"] for t in plan.direct_delete_targets}
    reason = reason.strip() or "N/a"
    _require(len(reason) <= 250, "HAKO_DELETE_REASON")
    return {
        "mode": "PREVIEW_ONLY", "drafts_only": True,
        "expected_topic_comments": len(mapped) - len(direct),
        "serial_forms": [
            {"chapter_num": n, "chapter_id": mapped[n], "delete_reason": reason,
             "expected": "DIRECT" if n in direct else "MOD_REQUEST"}
            for n in sorted(mapped)
        ],
    }


def plan_smart_delete(
    targets: list[dict[str, Any]],
    *,
    now_utc: datetime | None = None,
    volume_total_chapters: int | None = None,
    volume_chapter_ids: set[str] | None = None,
    volume_url: str | None = None,
    base_url: str = DEFAULT_HAKO_MIRRORS[0],
    reason: str = "",
) -> DeletePlan:
    """Enforce Hako Smart Delete Router (< 24h direct; >= 24h Topic 1610 consolidated without whole-volume accident)."""
    if not targets:
        raise HakoPublishError(c.EXIT_USAGE, "EMPTY_DELETE_TARGETS", "Specify at least one chapter target to delete.")
    now = now_utc or datetime.now(timezone.utc)
    norm_base = validate_hako_base_url(base_url)
    topic_url = f"{norm_base}{HAKO_SELECTORS['topic_1610_path']}"

    # Deduplicate targets by (chapter_num, chapter_id) so duplicate rows can NEVER inflate count to whole volume!
    dedup_by_num: dict[int, dict[str, Any]] = {}
    for item in targets:
        ch_num = int(item["chapter_num"])
        if ch_num in dedup_by_num:
            continue
        age_h = item.get("age_hours")
        if age_h is None:
            pub_dt = _parse_iso_utc(item.get("published_at"))
            age_h = ((now - pub_dt).total_seconds() / 3600.0) if pub_dt is not None else 9999.0
        _require(0 <= float(age_h) < float("inf"), "HAKO_DELETE_INVALID_AGE")
        dedup_by_num[ch_num] = {
            "chapter_num": ch_num,
            "chapter_id": str(item.get("chapter_id") or "").strip(),
            "title": str(item.get("title") or f"Chương {ch_num}"),
            "url": str(item.get("url") or f"{norm_base}/truyen/0/c{item.get('chapter_id') or 0}"),
            "age_hours": float(age_h),
        }

    direct_targets: list[dict[str, Any]] = []
    mod_targets: list[dict[str, Any]] = []
    for ch_num in sorted(dedup_by_num):
        rec = dedup_by_num[ch_num]
        if float(rec["age_hours"]) < DEFAULT_DELETE_DIRECT_HOURS:
            direct_targets.append(rec)
        else:
            mod_targets.append(rec)

    target_nums = sorted(dedup_by_num.keys())
    reason_line = f"Lý do: {reason.strip()}" if reason.strip() else "Lý do: Dọn chương/đăng lại bản sửa."

    if not mod_targets:
        return DeletePlan(
            adapter_name="hako",
            action="DIRECT_DELETE",
            comment_count=0,
            deletes_whole_volume=False,
            target_chapters=target_nums,
            comments=[],
            direct_delete_targets=direct_targets,
            result_state_on_apply="deleted",
        )

    mod_ids = {t["chapter_id"] for t in mod_targets if t["chapter_id"]}
    # Whole-volume delete requires EXPLICIT volume_chapter_ids membership match (never infer from count alone!)
    if volume_chapter_ids is not None:
        norm_vol_ids = {str(x).strip() for x in volume_chapter_ids if str(x).strip()}
        exact_vol_match = bool(norm_vol_ids) and len(mod_ids) == len(mod_targets) and mod_ids == norm_vol_ids
    else:
        exact_vol_match = False
    is_whole_volume = exact_vol_match and not direct_targets and bool(volume_url)
    if is_whole_volume:
        body = (
            f"Nhờ Mod xóa giúp toàn bộ tập ({len(mod_targets)} chương):\n"
            f"- Link tập: {volume_url}\n"
            f"{reason_line}"
        )
        return DeletePlan(
            adapter_name="hako",
            action="MOD_TOPIC_1610_VOLUME",
            comment_count=1,
            deletes_whole_volume=True,
            target_chapters=target_nums,
            comments=[{"topic_url": topic_url, "body": body, "chapters": [t["chapter_num"] for t in mod_targets]}],
            direct_delete_targets=[],
            result_state_on_apply="delete_requested_mod",
        )

    if len(mod_targets) <= 3:
        comments = [
            {
                "topic_url": topic_url,
                "chapters": [t["chapter_num"]],
                "body": f"Nhờ Mod xóa giúp chương {t['chapter_num']} ({t['title']}):\n- {t['url']}\n{reason_line}",
            }
            for t in mod_targets
        ]
        return DeletePlan(
            adapter_name="hako",
            action="MOD_TOPIC_1610_CHAPTERS",
            comment_count=len(comments),
            deletes_whole_volume=False,
            target_chapters=target_nums,
            comments=comments,
            direct_delete_targets=direct_targets,
            result_state_on_apply="delete_requested_mod",
        )

    # >= 4 chapters that are a sub-range of a volume -> EXACTLY ONE consolidated Topic 1610 comment, NEVER whole volume!
    lines = [
        f"Nhờ Mod xóa giúp {len(mod_targets)} chương (chỉ xóa đúng các chương sau, KHÔNG xóa cả tập):"
    ]
    for t in sorted(mod_targets, key=lambda x: x["chapter_num"]):
        lines.append(f"- Chương {t['chapter_num']}: {t['url']}")
    lines.append(reason_line)
    return DeletePlan(
        adapter_name="hako",
        action="MOD_TOPIC_1610_CONSOLIDATED_RANGE",
        comment_count=1,
        deletes_whole_volume=False,
        target_chapters=target_nums,
        comments=[
            {
                "topic_url": topic_url,
                "chapters": [t["chapter_num"] for t in mod_targets],
                "body": "\n".join(lines),
            }
        ],
        direct_delete_targets=direct_targets,
        result_state_on_apply="delete_requested_mod",
    )


def export_publish_bundle(
    workspace: Path,
    *,
    novel_id: str,
    batch_id: str | None = None,
    chapters: list[dict[str, Any]],
    out_dir: Path,
    note_mode: str = "keep",
    edition_id: str | None = None,
) -> dict[str, Any]:
    """Create a deterministic Cloud -> PC publish_bundle.json + chapter files (validate 100% before writing any file)."""
    prepared: list[tuple[str, bytes, str, dict[str, Any], dict[str, Any]]] = []
    nums = [x.get("chapter_num") for x in chapters]
    _require(nums and all(type(n) is int and n>0 for n in nums) and len(nums)==len(set(nums)), "HAKO_BUNDLE_SCOPE")
    for item in sorted(chapters, key=lambda x: int(x["chapter_num"])):
        ch_num = int(item["chapter_num"])
        title = str(item["title"])
        text = str(item["text"])
        try:
            note_info = inline_notes.extract_chapter_note_manifest(ch_num, title, text, max_note_chars=None)
            rendered_text, _ = inline_notes.render_notes_for_text(text, mode=note_mode)
        except inline_notes.InlineNoteError as exc:
            raise HakoPublishError(c.EXIT_GATE_BLOCKED, exc.code, exc.message) from exc
        fname = f"ch_{ch_num:04d}.txt"
        ch_bytes = rendered_text.encode("utf-8")
        ch_sha = hashlib.sha256(ch_bytes).hexdigest()
        prepared.append(
            (
                fname,
                ch_bytes,
                ch_sha,
                note_info,
                {
                    "chapter_num": ch_num,
                    "title": title,
                    "file": fname,
                    "sha256": ch_sha,
                    "note_count": note_info["note_count"],
                    "chapter_id": item.get("chapter_id"),
                },
            )
        )

    if out_dir.exists():
        _require(out_dir.is_dir() and not any(c.work_members(out_dir)), "HAKO_OUTPUT_EXISTS")
    else:
        out_dir.mkdir(parents=True, exist_ok=False)
    bundle_chapters: list[dict[str, Any]] = []
    manifest_chapters: list[dict[str, Any]] = []
    for fname, ch_bytes, _exp_sha, note_info, b_entry in prepared:
        written_sha = (c.atomic_write_bytes(out_dir / fname, ch_bytes, allowed_root=out_dir), c.sha256_bytes(ch_bytes))[1]
        b_entry["sha256"] = written_sha
        manifest_chapters.append(note_info)
        bundle_chapters.append(b_entry)

    manifest_doc: dict[str, Any] = {
        "schema_version": 1,
        "novel_id": novel_id,
        "batch_id": batch_id,
        "note_mode": note_mode,
        "total_notes": sum(ch["note_count"] for ch in manifest_chapters),
        "chapters": manifest_chapters,
    }
    if edition_id is not None:
        manifest_doc["edition_id"] = edition_id
    manifest_sha = (c.atomic_write_json(out_dir / "export_manifest.json", manifest_doc, allowed_root=out_dir), c.sha256_file(out_dir / "export_manifest.json"))[1]

    bundle_doc: dict[str, Any] = {
        "schema_version": 1,
        "adapter": "hako",
        "novel_id": novel_id,
        "batch_id": batch_id,
        "note_mode": note_mode,
        "created_at": c.utc_now_iso(),
        "export_manifest_sha256": manifest_sha,
        "chapters": bundle_chapters,
    }
    if edition_id is not None:
        bundle_doc["edition_id"] = edition_id
    bundle_sha = (c.atomic_write_json(out_dir / "publish_bundle.json", bundle_doc, allowed_root=out_dir), c.sha256_file(out_dir / "publish_bundle.json"))[1]
    return {
        "status": "OK",
        "operation": "publish.hako.export-bundle",
        "out_dir": str(out_dir),
        "bundle_path": str(out_dir / "publish_bundle.json"),
        "bundle_sha256": bundle_sha,
        "export_manifest_sha256": manifest_sha,
        "chapter_count": len(bundle_chapters),
        "total_notes": manifest_doc["total_notes"],
    }


class HakoPublisherAdapter(PublisherAdapter):
    adapter_name = "hako"

    def doctor(self, workspace: Path) -> dict[str, Any]:
        cfg = load_hako_config(workspace)
        pw_ok = check_playwright_available()
        return {
            "status": "OK",
            "adapter": "hako",
            "playwright_installed": pw_ok,
            "write_gate": "explicit --apply on the approved scope",
            "base_url": cfg["base_url"],
            "browser_profile_dir": cfg["browser_profile_dir"],
            "selectors_verified_p2a": len(HAKO_SELECTORS),
            "unverified_write_unknowns": list(UNVERIFIED_WRITE_UNKNOWNS),
            "install_hint": None if pw_ok else 'pip install ".[hako]" && playwright install chromium',
        }

    def plan_sync(
        self,
        workspace: Path,
        *,
        novel_id: str,
        chapters: list[dict[str, Any]],
        allow_title_change: bool = False,
        max_note_chars: int | None = None,
    ) -> SyncPlan:
        cfg = load_hako_config(workspace)
        eff_max_notes = max_note_chars if max_note_chars is not None else cfg.get("max_note_chars")
        novel_dir = c.get_novel_dir(workspace, novel_id)
        ledger = load_hako_ledger(novel_dir, novel_id=novel_id, base_url=cfg["base_url"])
        ops: list[dict[str, Any]] = []
        warnings: list[str] = []
        ledger_chapters = ledger.get("chapters", {})
        for item in sorted(chapters, key=lambda x: int(x["chapter_num"])):
            ch_num = int(item["chapter_num"])
            title = str(item["title"])
            text = str(item["text"])
            ch_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            existing = ledger_chapters.get(str(ch_num)) or {}
            if existing.get("sync_status") == "deleted":
                existing = {}
            _require(existing.get("sync_status") != "pending_request", "HAKO_REQUEST_EXISTS")
            if existing.get("sync_status") == "unknown_submit":
                raise HakoPublishError(
                    c.EXIT_CONFLICT,
                    "HAKO_UNKNOWN_SUBMIT_RECONCILE_REQUIRED",
                    f"Chapter {ch_num} is in 'unknown_submit'; reconcile against remote TOC before creating or updating.",
                )
            check_title_guard(title, existing.get("title"), allow_title_change=allow_title_change)
            note_plan = plan_note_diff(
                ch_num,
                text,
                existing.get("remote_notes") or [],
                max_note_chars=eff_max_notes,
            )
            if existing.get("chapter_id"):
                action = "NOOP" if (existing.get("title") == title and existing.get("content_sha256") == ch_sha and not note_plan.added and not note_plan.edited and not note_plan.deleted and not note_plan.moved) else "UPDATE"
            else:
                action = "UNMAPPED"
                warnings.append(f"Chapter {ch_num}: verify series, book, ID and remote content before adoption.")
            ops.append(
                {
                    "chapter_num": ch_num,
                    "action": action,
                    "chapter_id": existing.get("chapter_id"),
                    "title": title,
                    "content_sha256": ch_sha,
                    "note_diff": note_plan.to_dict(),
                }
            )
        return SyncPlan(
            adapter_name="hako",
            novel_id=novel_id,
            base_url=cfg["base_url"],
            dry_run=True,
            operations=ops,
            warnings=warnings,
        )

    def plan_delete(
        self,
        targets: list[dict[str, Any]],
        *,
        volume_total_chapters: int | None = None,
        volume_url: str | None = None,
        reason: str = "",
        base_url: str = DEFAULT_HAKO_MIRRORS[0],
        now_utc: datetime | None = None,
    ) -> DeletePlan:
        return plan_smart_delete(
            targets,
            now_utc=now_utc,
            volume_total_chapters=volume_total_chapters,
            volume_url=volume_url,
            base_url=base_url,
            reason=reason,
        )


def _load_chapters_from_reader(
    workspace: Path,
    novel_id: str,
    batch_id: str | None,
    chapters_spec: str | None,
    *,
    reader_bytes_override: bytes | None = None,
    edition_id: str | None = None,
) -> list[dict[str, Any]]:
    novel_dir = c.get_novel_dir(workspace, novel_id)
    profile = c.load_json_validated(novel_dir / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    wanted = c.parse_chapter_selection(chapters_spec) if chapters_spec else None
    try:
        if reader_bytes_override is not None:
            indexed = c.indexed_chapters(reader_bytes_override, profile, mode="reader")
            if wanted is not None:
                missing = [n for n in wanted if n not in indexed]
                if missing:
                    raise HakoPublishError(
                        c.EXIT_IO,
                        "HAKO_MISSING_REQUESTED_CHAPTERS",
                        f"Requested chapter(s) {missing} missing from Reader_CURRENT.txt.",
                    )
                spans = [indexed[n] for n in wanted]
            else:
                spans = list(indexed.values())
        else:
            spans = c.reader_chapters(novel_dir, profile, wanted, edition_id=edition_id, batch_id=batch_id)
    except HakoPublishError:
        raise
    except c.UNTWError as exc:
        raise HakoPublishError(exc.exit_code, exc.code, exc.message, exc.details) from exc
    out: list[dict[str, Any]] = []
    for sl in spans:
        txt = sl.raw_bytes.decode("utf-8", errors="strict")
        title = sl.heading_line or f"Chương {sl.chapter_num}"
        out.append({"chapter_num": sl.chapter_num, "title": title, "text": txt})
    if not out:
        raise HakoPublishError(c.EXIT_IO, "NO_MATCHING_CHAPTERS", "No matching chapters found in Reader_CURRENT.txt.")
    return out


def _require(ok: Any, code: str, details=None) -> None:
    if not ok:
        raise HakoPublishError(c.EXIT_CONFLICT, code, "Stopped. Verify scope and readback before any further submit.", details)


def trial_reserve(folder: Path, step: str, digest: str, initial: dict[str, list[str]]) -> None:
    """Durable create budget. Reservations survive crashes, deletion and fresh sessions."""
    _require(step in ("V", "A", "BC") and re.fullmatch("[0-9a-f]{64}", digest) and initial,
             "HAKO_UNKNOWN_TRIAL")
    previous = {"V": [], "A": ["V"], "BC": ["V", "A", "delete-A"]}[step]
    for key in previous:
        receipt = folder / f"{key}.ok.json"
        _require(receipt.is_file() and not receipt.is_symlink(), "HAKO_MISSING_RECEIPT")
        proof = json.loads(receipt.read_bytes())
        _require(proof.get("packet") == digest and proof.get("step") == key and proof.get("verified") is True
                 and proof.get("baseline") == _digest(initial), "HAKO_INVALID_RECEIPT")
        if key != "delete-A":
            _require((folder / f"{key}.reserved").is_file(), "HAKO_MISSING_RESERVATION")
    path = folder / f"{step}.reserved"
    _require(not path.exists() and not (folder / f"{step}.ok.json").exists(), "HAKO_BUDGET_SPENT")
    if step != "BC":
        _require(not (folder / "BC.reserved").exists(), "HAKO_BUDGET_SPENT")
    try:
        with path.open("x", encoding="ascii") as f:
            json.dump({"packet": digest, "baseline": _digest(initial), "step": step,
                       "count": {"V": 0, "A": 1, "BC": 2}[step]}, f)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        _require(False, "HAKO_BUDGET_SPENT")


def trial_target(initial, current, parent, cid, proof, kind, *, deleting=False, anchors=None):
    """Reject every original ID, missing receipt, changed order or unexpected membership."""
    originals = set(initial).union(*(set(v) for v in initial.values()))
    _require(proof and proof.get("id") == cid and proof.get("kind") == kind
             and proof.get("status") == "created" and cid not in originals
             and proof.get("run") and proof.get("marker") and proof.get("series")
             and re.fullmatch("[a-f0-9]{64}", proof.get("sha256", "")), "HAKO_TARGET_UNPROVEN")
    _require([k for k in current if k in initial] == list(initial)
             and all([x for x in current[k] if x in originals] == v for k, v in initial.items()),
             "HAKO_ORIGINAL_DRIFT")
    if kind == "chapter":
        _require(cid in current.get(parent, ()) and sum(v.count(cid) for v in current.values()) == 1,
                 "HAKO_WRONG_PARENT")
    elif kind == "book":
        _require(cid in current and (not deleting or not current[cid]), "HAKO_BOOK_NOT_EMPTY")
    else:
        _require(kind == "note" and parent == proof.get("parent") and parent not in originals
                 and any(parent in v for v in current.values()) and (not deleting or anchors == 0),
                 "HAKO_NOTE_ATTACHED")


def prove_created(*, initial, prior, current, created, expected, observed):
    """Check the server creation receipt against an independent, ordered readback."""
    _require(expected and expected == observed and expected.get("status") == "created"
             and all(expected.get(k) for k in ("series", "parent", "kind", "run", "marker"))
             and re.fullmatch("[a-f0-9]{64}", expected.get("sha256", "")), "HAKO_CREATION_UNPROVEN")
    cid = expected.get("id")
    _require(prior == initial and cid in created and len(created) in (1, 2) and current == prior + created
             and len(current) == len(set(current)) and not set(initial).intersection(created)
             and all(re.fullmatch("[1-9][0-9]*", x) for x in created), "HAKO_CREATION_CONFLICT")
    return cid


def batch_txt(rows: list[tuple[str, str]]) -> bytes:
    """Lossless plain-text create only. Never reinterpret a body line as a heading."""
    _require(1 <= len(rows) <= 20, "HAKO_BATCH_COUNT")
    seen: set[str] = set()
    parts = []
    for title, body in rows:
        body = body.replace("\r\n", "\n")
        _require(title.strip() == title and title and title.casefold() not in seen and
                 len(title.splitlines()) == 1 and "***" not in title and "\ufeff" not in title,
                 "HAKO_BATCH_TITLE")
        seen.add(title.casefold())
        _require(body.strip() and "\r" not in body and "\ufeff" not in body and
                 not any(line.lstrip().startswith("***") for line in body.splitlines()) and
                 not re.search(r"<[a-zA-Z/]|\[\[?note", body, re.I), "HAKO_BATCH_LOSSY")
        parts.append(f"*** {title}\n{body}")
    raw = ("\n\n".join(parts) + "\n").encode("utf-8")
    _require(len(raw) <= 5_000_000, "HAKO_BATCH_SIZE")
    return raw


def _find_all_positions(haystack: str, needle: str) -> list[int]:
    if not needle:
        return []
    out: list[int] = []
    pos = 0
    while True:
        idx = haystack.find(needle, pos)
        if idx < 0:
            break
        out.append(idx)
        pos = idx + 1
    return out


def _plain_context_len(text: str) -> int:
    plain = _TAG_ONLY_RE.sub("", text)
    return sum(1 for ch in plain if not ch.isspace())


def _local_left_anchor(lctx: str) -> str:
    if not lctx:
        return ""
    last_start = 0
    last_end = 0
    found = False
    for m in _LEFT_BREAK_RE.finditer(lctx):
        last_start, last_end = m.start(), m.end()
        found = True
    if not found:
        return lctx
    tail = lctx[last_end:]
    return tail if tail else lctx[last_start:]


def _local_right_anchor(rctx: str) -> str:
    if not rctx:
        return ""
    m = _RIGHT_BREAK_RE.search(rctx)
    if m is None:
        return rctx
    return rctx[: m.end()]


def _window_excerpt(text: str, start: int, end: int, pad: int = 60) -> str:
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    return text[s:e]


def _checked_editor_content(before: str, proposed: str) -> str:
    """A legacy full editor request may attach notes or edit text, never replace layout."""
    _require(isinstance(proposed, str), "HAKO_EDIT_BASE")
    notes = re.compile(r"\[note\d+\]")
    if notes.sub("", before) != notes.sub("", proposed):
        protected = _PROTECTED_HTML_RE
        _require(protected.findall(before) == protected.findall(proposed), "HAKO_EDIT_LAYOUT")
        old, new = protected.split(before), protected.split(proposed)
        changes = [(a,b) for a,b in zip(old,new) if a != b]
        _require(len(changes) == 1, "HAKO_USE_EDITS")
        # Validate a legacy single correction on the same basis as explicit edits.
        rendered, _ = _apply_literal_edits(before, changes)
        _require(rendered == proposed, "HAKO_USE_EDITS")
    return proposed


def _apply_literal_edits(
    source: str,
    edits: list[Any],
) -> tuple[str, list[tuple[int, int, str, str]]]:
    """Apply unique, non-overlapping literal text edits strictly outside HTML tags, entities, and note anchors."""
    _require("[[note" not in source.lower(), "HAKO_COMPLEX_NOTE")
    _require(isinstance(edits, list), "HAKO_AMBIGUOUS_EDIT")
    protected = list(_PROTECTED_HTML_RE.finditer(source))
    spans: list[tuple[int, int, str, str]] = []
    for pair in edits:
        left = right = ""
        if isinstance(pair, dict):
            _require(set(pair) <= {"old", "new", "left", "right"}, "HAKO_AMBIGUOUS_EDIT")
            left, right = pair.get("left", ""), pair.get("right", "")
            _require(isinstance(left, str) and isinstance(right, str), "HAKO_AMBIGUOUS_EDIT")
            old, new = pair.get("old"), pair.get("new")
        else:
            _require(isinstance(pair, (list, tuple)) and len(pair) == 2, "HAKO_AMBIGUOUS_EDIT")
            old, new = pair
        _require(isinstance(old, str) and isinstance(new, str), "HAKO_AMBIGUOUS_EDIT")
        needle = left + old + right
        start = source.find(needle)
        _require(old and start >= 0 and source.find(needle, start + 1) < 0 and not re.search(r"[<>&\[\]]", new),
                 "HAKO_AMBIGUOUS_EDIT")
        start += len(left)
        end = start + len(old)
        _require(not any(m.start() < end and start < m.end() for m in protected), "HAKO_PROTECTED_HTML")
        spans.append((start, end, old, new))
    ordered = sorted(spans, key=lambda x: (x[0], x[1]))
    for idx in range(1, len(ordered)):
        _require(ordered[idx - 1][1] <= ordered[idx][0], "HAKO_OVERLAP")
    updated = source
    for start, end, _old, new in reversed(ordered):
        updated = updated[:start] + new + updated[end:]
    anchors = re.compile(r"\[note[^\]]*\]", re.I)
    _require(anchors.findall(updated) == anchors.findall(source) and "[[note" not in updated.lower(),
             "HAKO_NOTE_DRIFT")
    _require(re.findall(r"<img\b[^>]*>", updated, re.I) == re.findall(r"<img\b[^>]*>", source, re.I),
             "HAKO_PROTECTED_HTML")
    return updated, ordered


def verify_outside_spans_unchanged(
    before_text: str,
    after_text: str,
    spans: list[tuple[int, int, str, str]],
) -> None:
    """Prove byte-for-byte that every character outside the edited spans is identical between before and after."""
    pos_b = 0
    pos_a = 0
    for start, end, old, new in sorted(spans, key=lambda x: (x[0], x[1])):
        _require(start >= pos_b and before_text[start:end] == old, "HAKO_OUTSIDE_SPAN_DRIFT")
        unchanged = before_text[pos_b:start]
        _require(after_text[pos_a : pos_a + len(unchanged)] == unchanged, "HAKO_OUTSIDE_SPAN_DRIFT")
        pos_a += len(unchanged)
        _require(after_text[pos_a : pos_a + len(new)] == new, "HAKO_OUTSIDE_SPAN_DRIFT")
        pos_a += len(new)
        pos_b = end
    _require(after_text[pos_a:] == before_text[pos_b:], "HAKO_OUTSIDE_SPAN_DRIFT")


def plan_http_update(item: dict[str, Any], current: dict[str, str]) -> str:
    """Bind a minimal literal text change to the exact editor HTML, never normalized text."""
    before, after = item["before"], item["after"]
    fields = {"chapter_id", "title", "complete", "content"}
    _require(set(before) == set(after) == fields and before["chapter_id"] == after["chapter_id"]
             and re.fullmatch("[1-9][0-9]*", before["chapter_id"]) and before["complete"] in ("0", "1")
             and before["complete"] == after["complete"] and item["reason"].strip(), "HAKO_SCOPE")
    _require(before["title"] == after["title"] or (item.get("allow_title") is True and after["title"].strip()),
             "HAKO_TITLE_MISMATCH")
    source, ordered_spans = _apply_literal_edits(before["content"], item["edits"])
    verify_outside_spans_unchanged(before["content"], source, ordered_spans)
    _require(after["content"] == source and current in (before, after), "HAKO_REMOTE_DRIFT")
    return "NOOP" if current == after else "UPDATE"


def _diff_html_spans(before_text: str, after_text: str) -> list[tuple[int, int, str, str]]:
    """Compute minimal HTML-token-aligned (start, end, old, new) spans on before_text -> after_text."""
    if before_text == after_text:
        return []
    b_tokens = _HTML_TOKEN_RE.findall(before_text)
    a_tokens = _HTML_TOKEN_RE.findall(after_text)
    b_offsets = [0]
    for tok in b_tokens:
        b_offsets.append(b_offsets[-1] + len(tok))
    a_offsets = [0]
    for tok in a_tokens:
        a_offsets.append(a_offsets[-1] + len(tok))
    opcodes = difflib.SequenceMatcher(None, b_tokens, a_tokens, autojunk=False).get_opcodes()
    raw_hunks: list[tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        if raw_hunks:
            pi1, pi2, pj1, pj2 = raw_hunks[-1]
            gap_b = before_text[b_offsets[pi2] : b_offsets[i1]]
            gap_a = after_text[a_offsets[pj2] : a_offsets[j1]]
            if gap_b == gap_a and len(gap_b) <= 4 and not _TAG_ONLY_RE.search(gap_b) and "[note" not in gap_b.lower():
                raw_hunks[-1] = (pi1, i2, pj1, j2)
                continue
        raw_hunks.append((i1, i2, j1, j2))
    spans: list[tuple[int, int, str, str]] = []
    for i1, i2, j1, j2 in raw_hunks:
        bs, be = b_offsets[i1], b_offsets[i2]
        as_, ae = a_offsets[j1], a_offsets[j2]
        old = before_text[bs:be]
        new = after_text[as_:ae]
        if old != new:
            spans.append((bs, be, old, new))
    return spans


def _extract_hunks_from_spans(
    before_text: str,
    after_text: str,
    spans: list[tuple[int, int, str, str]],
) -> list[dict[str, Any]]:
    ordered = sorted(spans, key=lambda x: (x[0], x[1]))
    verify_outside_spans_unchanged(before_text, after_text, ordered)
    hunks: list[dict[str, Any]] = []
    for idx, (start, end, old, new) in enumerate(ordered):
        if old == new:
            continue
        prev_end = ordered[idx - 1][1] if idx > 0 else 0
        next_start = ordered[idx + 1][0] if idx + 1 < len(ordered) else len(before_text)
        avail_left = before_text[prev_end:start]
        avail_right = before_text[end:next_start]

        win = _MIN_REMOTE_CONTEXT_CHARS
        lctx = avail_left[-win:] if win < len(avail_left) else avail_left
        rctx = avail_right[:win] if win < len(avail_right) else avail_right
        while win < _MAX_REMOTE_CONTEXT_CHARS and (win < len(avail_left) or win < len(avail_right)):
            before_probe = lctx + old + rctx
            after_probe = lctx + new + rctx
            if (
                before_probe
                and before_text.count(before_probe) == 1
                and after_probe
                and after_text.count(after_probe) == 1
            ):
                break
            win = min(_MAX_REMOTE_CONTEXT_CHARS, win * 2)
            lctx = avail_left[-win:] if win < len(avail_left) else avail_left
            rctx = avail_right[:win] if win < len(avail_right) else avail_right

        local_l = _local_left_anchor(lctx)
        local_r = _local_right_anchor(rctx)
        local_before = local_l + old + local_r
        local_after = local_l + new + local_r
        local_prose = _plain_context_len(local_l) + _plain_context_len(local_r)
        local_unique = (
            local_prose >= _MIN_LOCAL_PROSE_CHARS
            and bool(local_before)
            and bool(local_after)
            and before_text.count(local_before) == 1
            and after_text.count(local_after) == 1
        )
        hunks.append(
            RemoteEditHunk(
                before=old,
                after=new,
                before_context=lctx,
                after_context=rctx,
                local_left_len=len(local_l),
                local_right_len=len(local_r),
                local_context_unique=local_unique,
            ).to_dict()
        )
    return hunks


def build_remote_edit_delta(
    *,
    site: str,
    series_id: str,
    book_id: str,
    chapter_id: str,
    before_row: dict[str, str],
    after_row: dict[str, str],
    chapter_num: int | None = None,
    category: str = "",
    edits: list[Any] | None = None,
    source_op: str = "sync",
    run_id: str = "",
    reason: str = "",
    recorded_at: str = "",
) -> RemoteEditDelta:
    """Compute a minimal before/after delta strictly from actual remote editor HTML (never from Reader)."""
    before_content = before_row["content"]
    after_content = after_row["content"]
    if edits is not None:
        rendered, spans = _apply_literal_edits(before_content, edits)
        _require(rendered == after_content, "HAKO_REMOTE_DRIFT")
    else:
        spans = _diff_html_spans(before_content, after_content)
    hunks = _extract_hunks_from_spans(before_content, after_content, spans)
    title_changed = before_row["title"] != after_row["title"]
    complete_changed = before_row["complete"] != after_row["complete"]
    return RemoteEditDelta(
        adapter_name="hako",
        site=site,
        series_id=str(series_id),
        book_id=str(book_id),
        chapter_id=str(chapter_id),
        chapter_num=chapter_num,
        category=category,
        source_op=source_op,
        run_id=run_id,
        reason=reason,
        before_sha256=_digest(before_row),
        after_sha256=_digest(after_row),
        title_before=before_row["title"] if title_changed else None,
        title_after=after_row["title"] if title_changed else None,
        complete_before=before_row["complete"] if complete_changed else None,
        complete_after=after_row["complete"] if complete_changed else None,
        hunks=hunks,
        recorded_at=recorded_at or c.utc_now_iso(),
    )


def verify_delta_on_row(
    delta: RemoteEditDelta | dict[str, Any],
    readback_row: dict[str, str],
) -> list[dict[str, Any]]:
    """Verify every edited passage on readback_row and return compact excerpts (zero full text)."""
    dd = delta.to_dict() if isinstance(delta, RemoteEditDelta) else delta
    _require(str(readback_row.get("chapter_id")) == str(dd["chapter_id"]), "HAKO_READBACK_MISMATCH")
    if dd.get("after_sha256"):
        _require(_digest(readback_row) == dd["after_sha256"], "HAKO_READBACK_MISMATCH")
    if dd.get("title_after") is not None:
        _require(readback_row.get("title") == dd["title_after"], "HAKO_READBACK_MISMATCH")
    if dd.get("complete_after") is not None:
        _require(readback_row.get("complete") == dd["complete_after"], "HAKO_READBACK_MISMATCH")
    content = readback_row["content"]
    verified: list[dict[str, Any]] = []
    for idx, h in enumerate(dd.get("hunks") or []):
        lctx = str(h.get("before_context", ""))
        rctx = str(h.get("after_context", ""))
        new = str(h.get("after", ""))
        probe = lctx + new + rctx
        _require(bool(probe) and probe in content, "HAKO_READBACK_MISMATCH")
        verified.append(
            {
                "hunk_index": idx,
                "before": str(h.get("before", "")),
                "after": new,
                "excerpt": probe if len(probe) <= 200 else (lctx[-60:] + new + rctx[:60]),
            }
        )
    return verified


def _extract_modified_excerpts(live: str, h: dict[str, Any]) -> list[str]:
    lctx = str(h.get("before_context", ""))
    rctx = str(h.get("after_context", ""))
    new = str(h.get("after", ""))
    old = str(h.get("before", ""))
    ll = int(h.get("local_left_len", 0))
    rl = int(h.get("local_right_len", 0))
    local_l = lctx[len(lctx) - ll :] if ll > 0 else ""
    local_r = rctx[:rl] if rl > 0 else ""
    probes: list[str] = []
    for cand in (local_l, local_r, lctx[-24:], rctx[:24], new, old):
        if cand and _plain_context_len(cand) >= 3 and cand not in probes:
            probes.append(cand)
    excerpts: list[str] = []
    for probe in probes:
        for pos in _find_all_positions(live, probe)[:3]:
            ex = _window_excerpt(live, pos, pos + len(probe), pad=60)
            if ex not in excerpts:
                excerpts.append(ex)
            if len(excerpts) >= 3:
                return excerpts
    return excerpts


def plan_remote_undo(
    delta: RemoteEditDelta | dict[str, Any],
    live_row: dict[str, str],
    *,
    live_notes: dict[str, str] | None = None,
    selected_hunk_indices: set[int] | list[int] | None = None,
) -> RemoteUndoPlan:
    """Plan surgical undo of the latest remote AI edit against live Hako content without overwriting notes or later edits."""
    dd = delta.to_dict() if isinstance(delta, RemoteEditDelta) else delta
    cid = str(dd["chapter_id"])
    _require(str(live_row.get("chapter_id")) == cid, "HAKO_WRONG_ID")
    live_sha = _digest(live_row)
    live = live_row["content"]
    hunks = list(dd.get("hunks") or [])
    selected_set = set(selected_hunk_indices) if selected_hunk_indices is not None else None
    if selected_set is not None:
        _require(all(type(i) is int and 0 <= i < len(hunks) for i in selected_set), "HAKO_UNDO_SCOPE")

    reversible: list[dict[str, Any]] = []
    already_reverted: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    modified: list[dict[str, Any]] = []

    for idx, h in enumerate(hunks):
        old = str(h.get("before", ""))
        new = str(h.get("after", ""))
        lctx = str(h.get("before_context", ""))
        rctx = str(h.get("after_context", ""))
        ll = int(h.get("local_left_len", 0))
        rl = int(h.get("local_right_len", 0))
        local_ok = bool(h.get("local_context_unique", False))
        local_l = lctx[len(lctx) - ll :] if ll > 0 else ""
        local_r = rctx[:rl] if rl > 0 else ""

        restored_note_ids = set(re.findall(r"\[note(\d+)\]", old)) - set(re.findall(r"\[note(\d+)\]", new))
        if live_notes is not None and restored_note_ids - set(live_notes):
            missing_nids = sorted(restored_note_ids - set(live_notes))
            modified.append(
                {
                    "hunk_index": idx,
                    "before": old,
                    "after": new,
                    "reason": "restored_note_deleted_on_remote",
                    "missing_note_ids": missing_nids,
                    "live_excerpts": _extract_modified_excerpts(live, h),
                }
            )
            continue

        full_after = lctx + new + rctx
        full_hits = _find_all_positions(live, full_after) if full_after else []
        match_mode = ""
        matched_span: tuple[int, int] | None = None

        if len(full_hits) == 1:
            p = full_hits[0]
            matched_span = (p + len(lctx), p + len(lctx) + len(new))
            match_mode = "exact_context"
        elif len(full_hits) > 1:
            ambiguous.append(
                {
                    "hunk_index": idx,
                    "before": old,
                    "after": new,
                    "reason": "duplicate_full_context",
                    "match_count": len(full_hits),
                    "live_excerpts": [_window_excerpt(live, p, p + len(full_after), pad=40) for p in full_hits[:5]],
                }
            )
            continue
        elif local_ok:
            local_after = local_l + new + local_r
            local_hits = _find_all_positions(live, local_after) if local_after else []
            if len(local_hits) == 1:
                p = local_hits[0]
                matched_span = (p + len(local_l), p + len(local_l) + len(new))
                match_mode = "local_context"
            elif len(local_hits) > 1:
                ambiguous.append(
                    {
                        "hunk_index": idx,
                        "before": old,
                        "after": new,
                        "reason": "duplicate_local_context",
                        "match_count": len(local_hits),
                        "live_excerpts": [_window_excerpt(live, p, p + len(local_after), pad=40) for p in local_hits[:5]],
                    }
                )
                continue

        if matched_span is not None:
            s_pos, e_pos = matched_span
            reversible.append(
                {
                    "hunk_index": idx,
                    "start": s_pos,
                    "end": e_pos,
                    "current": new,
                    "restore": old,
                    "match_mode": match_mode,
                    "live_excerpt": _window_excerpt(live, s_pos, e_pos, pad=50),
                }
            )
            continue

        full_before = lctx + old + rctx
        before_hits = _find_all_positions(live, full_before) if full_before else []
        if len(before_hits) == 1:
            already_reverted.append({"hunk_index": idx, "before": old, "after": new, "match_mode": "exact_context"})
            continue
        if local_ok:
            local_before = local_l + old + local_r
            lb_hits = _find_all_positions(live, local_before) if local_before else []
            if len(lb_hits) == 1:
                already_reverted.append({"hunk_index": idx, "before": old, "after": new, "match_mode": "local_context"})
                continue

        raw_new_hits = _find_all_positions(live, new) if new else []
        if len(raw_new_hits) > 1:
            ambiguous.append(
                {
                    "hunk_index": idx,
                    "before": old,
                    "after": new,
                    "reason": "context_changed_and_multiple_matches",
                    "match_count": len(raw_new_hits),
                    "live_excerpts": [_window_excerpt(live, p, p + len(new), pad=60) for p in raw_new_hits[:5]],
                }
            )
        else:
            modified.append(
                {
                    "hunk_index": idx,
                    "before": old,
                    "after": new,
                    "reason": "modified_since_ai_edit",
                    "live_excerpts": _extract_modified_excerpts(live, h),
                }
            )

    if len(reversible) > 1:
        by_pos = sorted(reversible, key=lambda r: (r["start"], r["end"]))
        overlap_indices: set[int] = set()
        for k in range(1, len(by_pos)):
            if by_pos[k - 1]["end"] > by_pos[k]["start"] or (
                by_pos[k - 1]["start"] == by_pos[k]["start"] and by_pos[k - 1]["end"] == by_pos[k]["end"]
            ):
                overlap_indices.add(by_pos[k - 1]["hunk_index"])
                overlap_indices.add(by_pos[k]["hunk_index"])
        if overlap_indices:
            kept: list[dict[str, Any]] = []
            for r in reversible:
                if r["hunk_index"] in overlap_indices:
                    ambiguous.append(
                        {
                            "hunk_index": r["hunk_index"],
                            "before": r["restore"],
                            "after": r["current"],
                            "reason": "overlapping_undo_spans",
                            "match_count": 2,
                            "live_excerpts": [r["live_excerpt"]],
                        }
                    )
                else:
                    kept.append(r)
            reversible = kept

    title_action: dict[str, Any] | None = None
    if dd.get("title_before") is not None and dd.get("title_after") is not None and dd["title_before"] != dd["title_after"]:
        if live_row["title"] == dd["title_after"]:
            title_action = {"status": "reversible", "current": dd["title_after"], "restore": dd["title_before"]}
        elif live_row["title"] == dd["title_before"]:
            title_action = {"status": "already_reverted", "current": dd["title_before"]}
        else:
            title_action = {
                "status": "modified",
                "expected_after": dd["title_after"],
                "restore": dd["title_before"],
                "live_title": live_row["title"],
            }

    complete_action: dict[str, Any] | None = None
    if dd.get("complete_before") is not None and dd.get("complete_after") is not None and dd["complete_before"] != dd["complete_after"]:
        if live_row["complete"] == dd["complete_after"]:
            complete_action = {"status": "reversible", "current": dd["complete_after"], "restore": dd["complete_before"]}
        elif live_row["complete"] == dd["complete_before"]:
            complete_action = {"status": "already_reverted", "current": dd["complete_before"]}
        else:
            complete_action = {
                "status": "modified",
                "expected_after": dd["complete_after"],
                "restore": dd["complete_before"],
                "live_complete": live_row["complete"],
            }

    active_reversible = reversible
    if selected_set is not None:
        rev_ids = {r["hunk_index"] for r in reversible}
        _require(selected_set <= rev_ids, "HAKO_UNDO_HUNK_NOT_REVERSIBLE")
        active_reversible = [r for r in reversible if r["hunk_index"] in selected_set]

    has_conflicts = bool(
        ambiguous
        or modified
        or (title_action and title_action["status"] == "modified")
        or (complete_action and complete_action["status"] == "modified")
    )
    has_work = bool(
        active_reversible
        or (title_action and title_action["status"] == "reversible")
        or (complete_action and complete_action["status"] == "reversible")
    )

    candidate_row: dict[str, str] | None = None
    candidate_sha: str | None = None
    if has_work:
        new_content = live
        apply_spans = [(r["start"], r["end"], r["current"], r["restore"]) for r in active_reversible]
        for s_pos, e_pos, _cur, restore in sorted(apply_spans, key=lambda x: (x[0], x[1]), reverse=True):
            new_content = new_content[:s_pos] + restore + new_content[e_pos:]
        verify_outside_spans_unchanged(live, new_content, apply_spans)
        if not any("<img" in (r["current"] + r["restore"]).lower() for r in active_reversible):
            _require(re.findall(r"<img\b[^>]*>", live, re.I) == re.findall(r"<img\b[^>]*>", new_content, re.I),
                     "HAKO_PROTECTED_HTML")
        candidate_row = dict(live_row, content=new_content)
        if title_action and title_action["status"] == "reversible":
            candidate_row["title"] = title_action["restore"]
        if complete_action and complete_action["status"] == "reversible":
            candidate_row["complete"] = complete_action["restore"]
        candidate_sha = _digest(candidate_row)

    if not has_work:
        status = "NEEDS_CONFIRMATION" if has_conflicts else "ALREADY_UNDONE"
    elif has_conflicts:
        status = "PARTIAL_NEEDS_CONFIRMATION"
    else:
        status = "READY"

    return RemoteUndoPlan(
        adapter_name="hako",
        chapter_id=cid,
        status=status,
        live_sha256=live_sha,
        delta_after_sha256=str(dd.get("after_sha256", "")),
        preserved_intervening_edits=(live_sha != str(dd.get("after_sha256", ""))),
        reversible_hunks=active_reversible,
        already_reverted_hunks=already_reverted,
        ambiguous_hunks=ambiguous,
        modified_hunks=modified,
        title_action=title_action,
        complete_action=complete_action,
        candidate_row=candidate_row,
        candidate_sha256=candidate_sha,
    )


class _HakoForm(HTMLParser):
    """Read a single official form without executing scripts or persisting session fields."""
    def __init__(self, page: str, site: str, action: str):
        super().__init__()
        self.site, self.action = site, action
        self.fields: dict[str, list[str]] = {}
        self.active = self.body = False
        self.count = 0
        # On older Python versions textarea is not parsed as RCDATA.
        page = re.sub(r"(<textarea\b[^>]*>)(.*?)(</textarea\s*>)",
                      lambda m: m[1] + m[2].replace("<", "&lt;") + m[3], page, flags=re.I | re.S)
        self.feed(page)
        self.close()
        _require(self.count == 1 and not self.active and not self.body, "HAKO_FORM_REQUIRED")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.active = a.get("method", "").lower() == "post" and a.get("action") in (self.action, self.site + self.action)
            self.count += int(self.active)
        elif self.active and tag == "textarea" and a.get("name") == "content":
            self.fields.setdefault("content", []).append("")
            self.body = True
        elif self.active and tag == "input" and a.get("name"):
            if a.get("type") not in ("radio", "checkbox") or "checked" in a:
                self.fields.setdefault(a["name"], []).append(a.get("value", ""))

    def handle_data(self, data):
        if self.body:
            self.fields["content"][-1] += data

    def handle_endtag(self, tag):
        if tag == "textarea":
            self.body = False
        if tag == "form":
            self.active = False

    def one(self, name):
        values = self.fields.get(name, [])
        _require(len(values) == 1 and values[0], "HAKO_FORM_FIELD")
        return values[0]


class _PoliteSession:
    """Pace every signed-in request, including readback and reconciliation. Never replay a POST."""
    def __init__(self, request, cfg):
        self.request = request
        self.low, self.high = cfg["delay_min_sec"], cfg["delay_max_sec"]
        _require(all(type(t) in (float, int) and 0 < t <= 3600 and math.isfinite(t)
                     for t in (self.low, self.high)) and self.low <= self.high, "INVALID_HAKO_DELAY")
        self.next_at = 0.0

    def wait(self):
        wait = self.next_at - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.next_at = 0.0

    def _send(self, method, url, kwargs):
        self.wait()
        response = method(url, **kwargs)
        headers = {k.lower(): str(v).strip() for k, v in response.headers.items()}
        left = headers.get("x-ratelimit-remaining", "")
        delay = random.uniform(self.low, self.high)
        if left.isascii() and left.isdigit() and len(left) <= 9:
            # No fixed bucket sizes. Leave room for other activity on the account.
            remaining = int(left)
            if remaining <= 5:
                delay = max(delay, 61.0 / (remaining + 1))
        self.next_at = time.monotonic() + delay
        return response

    def get(self, url, **kwargs):
        return self._send(self.request.get, url, kwargs)

    def post(self, url, **kwargs):
        return self._send(self.request.post, url, kwargs)


def _nfc(title):
    return unicodedata.normalize("NFC", title) if isinstance(title, str) else title


def _checked_response(response):
    """A rate limit ends this run. Release the lock rather than sleeping through it."""
    if response.status != 429:
        return response
    from email.utils import parsedate_to_datetime
    value = response.headers.get("retry-after", response.headers.get("Retry-After", "")).strip()
    try:
        when = (datetime.now(timezone.utc) + timedelta(seconds=int(value))
                if value.isascii() and value.isdigit() else parsedate_to_datetime(value))
        if not when.tzinfo:
            raise ValueError
        retry = when.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        retry = "unknown. Wait for the site before resuming"
    raise HakoPublishError(c.EXIT_IO, "HAKO_RATE_LIMIT",
                           "Retry-After: " + retry + ". Check pending changes before any new submission.",
                           {"retry_after": None if retry.startswith("unknown") else retry})


def _get(request, site, path):
    response = request.get(site + path, max_redirects=0, max_retries=0, timeout=15000)
    _checked_response(response)
    _require(response.status == 200 and response.url == site + path, "HAKO_HTTP_STOP",
             details={"status":response.status,"url":site+urllib.parse.urlsplit(path).path})
    page = response.text()
    _require(not re.search(r"""<form\b[^>]*action=["'][^"']*/login["']""", page, re.I), "HAKO_AUTH")
    return page


def _read_order(request, site, kind, ident, name, *, allow_empty=False):
    page = _get(request, site, f"/action/{kind}/{ident}/order")
    form = _HakoForm(page, site, "/action/order/" + name)
    ids = form.fields.get("order[]", [])
    _require(form.one(kind + "_id") == ident and (ids or allow_empty) and len(set(ids)) == len(ids)
             and all(re.fullmatch("[1-9][0-9]*", x) for x in ids), "HAKO_INVALID_ORDER")
    return ids


def _listed_books(request, site, series, category, owner, *, allow_empty=False):
    _require(re.fullmatch("[1-9][0-9]*", series)
             and category in ("convert", "translation", "original") and owner in ("self", "shared"), "HAKO_SCOPE")
    listing = _get(request, site, f"/action/series/index?type={category}&of={owner}")
    _require(f"/action/series/{series}/manage" in listing, "HAKO_NOT_LISTED")
    return _read_order(request, site, "series", series, "book", allow_empty=allow_empty)


def _inventory(request, site, series, book, category, owner, *, allow_empty=False):
    _require(re.fullmatch("[1-9][0-9]*", book), "HAKO_SCOPE")
    books = _listed_books(request, site, series, category, owner)
    _require(book in books, "HAKO_WRONG_BOOK")
    return books, _read_order(request, site, "book", book, "chapter", allow_empty=allow_empty)


def _editor(request, site, cid):
    _require(re.fullmatch("[1-9][0-9]*", cid), "HAKO_INVALID_ID")
    page = _get(request, site, f"/action/chapter/{cid}/edit")
    form = _HakoForm(page, site, "/action/chapter/update")
    row = {name: form.one(name) for name in ("chapter_id", "complete", "title", "content")}
    _require(row["chapter_id"] == cid, "HAKO_WRONG_ID")
    return row, form.one("_token")


def _digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def verify_bundle(folder: Path, digest: str, *, workspace=None) -> dict[str, Any]:
    """Verify an independently supplied digest before trusting any filenames."""
    def checked(name, expected):
        path = folder / name
        _require(path.is_file() and path.resolve() == folder.resolve() / name, "HAKO_BUNDLE_PATH")
        data = path.read_bytes()
        _require(hashlib.sha256(data).hexdigest() == expected, "HAKO_BUNDLE_SHA")
        return data
    doc = json.loads(checked("publish_bundle.json", digest))
    manifest = json.loads(checked("export_manifest.json", doc["export_manifest_sha256"]))
    _require(doc["adapter"] == "hako" and doc.get("edition_id") == manifest.get("edition_id") and all(doc[k] == manifest[k] for k in ("novel_id", "batch_id", "note_mode"))
             and len(doc["chapters"]) == len(manifest["chapters"]) > 0, "HAKO_BUNDLE_SCOPE")
    seen = set()
    _require(manifest["total_notes"] == sum(row["note_count"] for row in doc["chapters"]), "HAKO_BUNDLE_SCOPE")
    for row, notes in zip(doc["chapters"], manifest["chapters"]):
        num = row["chapter_num"]
        _require((num, row["title"], row["note_count"]) == (notes["chapter"], notes["title"], notes["note_count"])
                 and len(notes["notes"]) == row["note_count"], "HAKO_BUNDLE_SCOPE")
        _require(type(num) is int and num > 0 and num not in seen and row["file"] == f"ch_{num:04d}.txt", "HAKO_BUNDLE_PATH")
        checked(row["file"], row["sha256"])
        seen.add(num)
    return {
        "status": "BYTES_VERIFIED",
        "verified": len(seen),
        "bundle_sha256": digest,
        "reader_review_verified": False,
        "remote_authorized": False,
    }


def _http_updates(request, packet, ledger, persist, apply, *, reconcile=False, authorize=None, confirm_unapplied=None):
    _require(not (apply and reconcile), "HAKO_PACKET_SCOPE")
    packet_sha = _digest(packet)
    _require(not confirm_unapplied or (reconcile and confirm_unapplied == packet_sha), "HAKO_NO_MATCHING_INTENT")
    _require(not any(packet.get(k) for k in ("review", "reader_sha256", "preview", "publish_bundle")), "HAKO_PACKET_SCOPE")
    site, series, book = (packet[k] for k in ("site", "series", "book"))
    items = packet["items"]
    _require(site == validate_hako_base_url(site) and site.startswith("https://") and items
             and packet["purpose"] == "update" and packet["owner"] == "self", "HAKO_SCOPE")
    ids = [x["before"]["chapter_id"] for x in items]
    numbers = [x["chapter_num"] for x in items]
    _require(len(set(ids)) == len(set(numbers)) == len(items) and
             all(type(n) is int and n > 0 for n in numbers), "HAKO_DUPLICATE")
    _require(ledger["base_url"] == site and str(ledger["series_id"]) == series, "HAKO_LEDGER_SCOPE")
    expiry = datetime.fromisoformat(packet["expires"])
    def valid():
        _require(expiry.tzinfo and datetime.now(timezone.utc) < expiry, "HAKO_EXPIRED")
    if not reconcile:
        valid()
    _require(not any(x.get("pending") for x in ledger.get("admin_runs", {}).values())
             and not any(x.get("pending") for x in ledger.get("undo_runs", {}).values()), "HAKO_UNKNOWN_SUBMIT")
    ledger_ids = [str(v["chapter_id"]) for v in ledger["chapters"].values() if v.get("chapter_id")]
    _require(len(ledger_ids) == len(set(ledger_ids)), "HAKO_DUPLICATE_LEDGER_ID")
    if apply:
        _require(not any(v.get("sync_status") == "unknown_submit" for v in ledger["chapters"].values()), "HAKO_UNKNOWN_SUBMIT")
    def membership():
        books, chapters = _inventory(request, site, series, book, packet["category"], "self")
        _require(_digest([books, chapters]) == packet["order_sha256"] and set(ids) <= set(chapters), "HAKO_ORDER_DRIFT")
        return chapters
    initial_chapters = membership()
    for item in items:
        entry = ledger["chapters"].get(str(item["chapter_num"]), {})
        _require(str(entry.get("chapter_id")) == item["before"]["chapter_id"] and
                 str(entry.get("book_id", ledger.get("book_id"))) == book, "HAKO_UNMAPPED")
        plan_http_update(item, item["before"])
    results = []
    for item in items:
        cid = item["before"]["chapter_id"]
        entry = ledger["chapters"][str(item["chapter_num"])]
        if reconcile and entry.get("sync_status") != "unknown_submit":
            continue
        current, token = _editor(request, site, cid)
        if reconcile:
            pending = entry.get("pending_submit") if isinstance(entry.get("pending_submit"), dict) else {}
            exp_pkt = pending.get("packet_sha256") or entry.get("packet_sha256")
            legacy_before = entry.get("remote_before")
            exp_before_sha = pending.get("before_sha256") or (
                _digest(legacy_before) if isinstance(legacy_before, dict) else None
            )
            exp_intended_sha = pending.get("intended_sha256") or entry.get("intended_sha256")
            _require(
                exp_pkt == packet_sha
                and exp_before_sha == _digest(item["before"])
                and exp_intended_sha == _digest(item["after"]),
                "HAKO_NO_MATCHING_INTENT",
            )
            membership()
            if current == item["after"]:
                delta_dict = pending.get("delta")
                if not isinstance(delta_dict, dict):
                    delta_dict = build_remote_edit_delta(
                        site=site,
                        series_id=series,
                        book_id=book,
                        chapter_id=cid,
                        chapter_num=item["chapter_num"],
                        category=str(packet.get("category") or ""),
                        before_row=item["before"],
                        after_row=item["after"],
                        edits=item["edits"],
                        source_op="sync",
                        run_id=str(packet.get("run") or ""),
                        reason=item["reason"],
                    ).to_dict()
                verified_passages = verify_delta_on_row(delta_dict, current)
                ledger.setdefault("remote_deltas", {})[cid] = delta_dict
                entry.update(sync_status="remote_verified", remote_sha256=_digest(current), title=current["title"])
                for stale_k in ("pending_submit", "remote_before", "remote_backups", "packet_sha256", "intended_sha256"):
                    entry.pop(stale_k, None)
                persist()
                verdict = "AFTER_VERIFIED"
                results.append({"chapter_id": cid, "action": verdict, "verified_passages": verified_passages})
                continue
            if current == item["before"] and confirm_unapplied:
                entry.update(sync_status="confirmed_unapplied", remote_sha256=_digest(current))
                for stale_k in ("pending_submit", "remote_before", "remote_backups", "packet_sha256", "intended_sha256"):
                    entry.pop(stale_k, None)
                persist()
                verdict = "CONFIRMED_UNAPPLIED"
                results.append({"chapter_id": cid, "action": verdict})
                continue
            verdict = "BEFORE_OBSERVED" if current == item["before"] else "UNKNOWN"
            rec: dict[str, Any] = {"chapter_id": cid, "action": verdict}
            if verdict == "UNKNOWN":
                rec["intervening_drift"] = True
                rec["live_sha256"] = _digest(current)
            results.append(rec)
            continue
        action = plan_http_update(item, current)
        after = item["after"]
        verified_passages: list[dict[str, Any]] | None = None
        if apply and action == "UPDATE":
            # The preceding verified write already checked the entire order.
            # A run of NOOPs does not give us that fresh proof.
            if results and results[-1]["action"] == "NOOP":
                membership()
                current, token = _editor(request, site, cid)
                _require(plan_http_update(item, current) == "UPDATE", "HAKO_REMOTE_DRIFT")
            if isinstance(request, _PoliteSession):
                request.wait()  # Recheck consent and expiry after any server-imposed delay.
            if authorize:
                authorize()
            valid()
            delta = build_remote_edit_delta(
                site=site,
                series_id=series,
                book_id=book,
                chapter_id=cid,
                chapter_num=item["chapter_num"],
                category=str(packet.get("category") or ""),
                before_row=current,
                after_row=after,
                edits=item["edits"],
                source_op="sync",
                run_id=str(packet.get("run") or ""),
                reason=item["reason"],
            )
            for stale_k in ("remote_before", "remote_backups"):
                entry.pop(stale_k, None)
            entry.update(
                sync_status="unknown_submit",
                intended_sha256=_digest(after),
                packet_sha256=packet_sha,
                pending_submit={
                    "packet_sha256": packet_sha,
                    "before_sha256": _digest(current),
                    "intended_sha256": _digest(after),
                    "delta": delta.to_dict(),
                },
            )
            persist()
            response = request.post(site + "/action/chapter/update", max_redirects=0, max_retries=0,
                                    timeout=15000, form={**after, "_token": token, "reason": item["reason"]})
            _checked_response(response)
            location = urllib.parse.urljoin(site, response.headers.get("location", ""))
            _require(response.status == 302 and location in (site + f"/action/series/{series}/manage",
                     site + f"/action/chapter/{cid}/edit"), "HAKO_UNKNOWN_SUBMIT")
            readback, _ = _editor(request, site, cid)
            _require(readback == after, "HAKO_READBACK_MISMATCH")
            verified_passages = verify_delta_on_row(delta, readback)
            # Full owner/series check at packet boundaries. Between writes, prove
            # the complete chapter order of this volume before touching another ID.
            if cid == ids[-1]:
                membership()
            else:
                _require(_read_order(request, site, "book", book, "chapter") == initial_chapters,
                         "HAKO_ORDER_DRIFT")
            ledger.setdefault("remote_deltas", {})[cid] = delta.to_dict()
            entry.update(sync_status="remote_verified", remote_sha256=_digest(readback), title=after["title"])
            for stale_k in ("pending_submit", "remote_before", "remote_backups", "packet_sha256", "intended_sha256"):
                entry.pop(stale_k, None)
            persist()
            action = "UPDATED_READBACK_VERIFIED"
        item_res: dict[str, Any] = {"chapter_id": cid, "action": action, "before": _digest(current), "after": _digest(after)}
        if verified_passages is not None:
            item_res["verified_passages"] = verified_passages
        results.append(item_res)
    if reconcile:
        _require(results, "HAKO_NO_MATCHING_INTENT")
        pending_any = any(x["action"] in ("UNKNOWN", "BEFORE_OBSERVED") for x in results)
        out = {"status": "UNKNOWN_SUBMIT" if pending_any else "RECONCILED", "results": results, "packet_sha256": packet_sha}
        remaining = ids[ids.index(results[-1]["chapter_id"]) + 1:]
        if remaining:
            out["remaining_ids"] = remaining
        if (not remaining and not pending_any and not confirm_unapplied
                and ledger.get("category") != packet["category"]):
            ledger["category"] = packet["category"]
            persist()
        return out
    if apply and results[-1]["action"] == "NOOP":
        membership()
    if apply and ledger.get("category") != packet["category"]:
        ledger["category"] = packet["category"]
        persist()
    return {"status": "OK" if apply else "DRY_RUN", "results": results}


def _admin_editor(request, site, cid):
    page = _get(request, site, f"/action/chapter/{cid}/edit")
    form = _HakoForm(page, site, "/action/chapter/update")
    row = {k: form.one(k) for k in ("chapter_id", "title", "complete", "content")}
    values = re.findall(r"^\s*notes:\s*([^\r\n]+)", page, re.M)
    _require(row["chapter_id"] == cid and len(values) == 1, "HAKO_EDITOR_SCOPE")
    value = values[0].strip().removesuffix(",")
    if value.startswith("JSON.parse('") and value.endswith("')"):
        value = json.loads('"' + value[12:-2] + '"')
    notes = json.loads(value)
    _require(isinstance(notes, list), "HAKO_NOTES")
    by_id = {str(x["id"]): x["content"] for x in notes}
    _require(len(by_id) == len(notes) and all(re.fullmatch("[1-9][0-9]*", x) for x in by_id), "HAKO_NOTES")
    return {"row": row, "notes": by_id}, form.one("_token")


def _admin_snapshot(request, job):
    site, sid = job["site"], job["series"]
    _require(re.fullmatch("[1-9][0-9]*", sid) and job["category"] in ("convert", "translation", "original"),
             "HAKO_SCOPE")
    listing = _get(request, site, "/action/series/index?type=" + job["category"] + "&of=self")
    _require(f"/action/series/{sid}/manage" in listing, "HAKO_NOT_LISTED")
    page = _get(request, site, f"/action/series/{sid}/manage")
    books, seen = {}, set()
    for kind, cid in re.findall(r"/action/(book|chapter)/([1-9][0-9]*)/edit", page):
        if (kind, cid) in seen:
            continue
        seen.add((kind, cid))
        if kind == "book":
            parent = cid
            books[parent] = []
        else:
            books[parent].append(cid)
    titles = [_nfc(html.unescape(x)) for x in re.findall(
        r'<h3 class="font-bold text-lg text-gray-800 dark:text-gray-100">([^<]+)</h3>', page)]
    _require(len(books) == len(titles) and list(books) == _read_order(request, site, "series", sid, "book"),
             "HAKO_BOOK_DRIFT")
    return {"books": list(books), "chapters": books, "titles": dict(zip(books, titles))}, page


def _topic_requests(request, site, sid, target, marker):
    topic = _get(request, site, HAKO_SELECTORS["topic_1610_path"])
    user = re.search(r'id="navbar-user".*?/thanh-vien/(\d+)', topic, re.S)
    _require(user and 'id="ln-comment-' in topic, "HAKO_TOPIC_UNAVAILABLE")
    found = {}
    for block in re.split(r'id="ln-comment-(?=\d+")', topic)[1:]:
        ident = block.split('"', 1)[0]
        body = re.search(r'<div[^>]*class="[^"]*ln-comment-content[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if (body and re.search(r"/thanh-vien/" + user[1] + r'["/]', block[:body.start()])
                and re.search("/" + sid + r'-[^/" ]+/' + marker + target + "-", body[1])
                and "yêu cầu xóa" in body[1].lower()):
            found[ident] = html.unescape(re.sub("<[^>]*>", "", body[1])).strip()
    return found


def _remaining(job, run):
    if job["op"] != "delete" or "expected_order" not in job:
        return job
    _require(isinstance(job["expected_order"],list), "HAKO_ORDER_DRIFT")
    done = {r["id"] for r in run["results"] if r["status"]=="DELETED" and r["id"] in job["ids"]}
    return dict(job, expected_order=[x for x in job["expected_order"] if x not in done])


def _admin_form(request, job, state, page, cid):
    """Build only the fields of a known form. The session token never enters the plan."""
    site, sid, op = job["site"], job["series"], job["op"]
    book = job.get("book")
    chapters = state["chapters"]
    if op not in ("create-book", "order-books"):
        _require(book in chapters, "HAKO_WRONG_BOOK")
    fields, before, upload = {}, None, None
    token = None
    action = path = ""
    if op == "create-book":
        path, action = f"/action/book/create/series={sid}", "/action/book/store"
        fields = dict(series_id=sid, title=job["title"], download="")
        _require(_nfc(job["title"]) not in map(_nfc, state["titles"].values()), "HAKO_DUPLICATE_BOOK")
    elif op == "rename-book":
        path, action = f"/action/book/{book}/edit", "/action/book/update"
        fields = dict(book_id=book, title=job["title"], download="")
    elif op in ("create", "batch"):
        batch = op == "batch"
        path = "/action/chapter/" + ("batch-create" if batch else "create") + "/book=" + book
        action = "/action/chapter/" + ("batch-store" if batch else "store")
        fields = dict(book_id=book)
        supplied = [r["chapter_num"] for r in (job["rows"] if batch else [job]) if "chapter_num" in r]
        _require(all(type(num) is int and num>0 for num in supplied) and len(set(supplied))==len(supplied),"HAKO_SCOPE")
        if batch:
            upload = batch_txt([(r["title"], r["text"]) for r in job["rows"]])
        else:
            fields.update(title=job["title"], content=job["content"], complete=job.get("complete", "1"))
            _require(fields["complete"] in ("0", "1") and fields["content"].strip()
                     and not re.search(r"\[+note", fields["content"], re.I), "HAKO_CREATE_CONTENT")
    elif op in ("order-books", "order-chapters"):
        kind, target, name, ids = (("series", sid, "book", state["books"]) if op == "order-books"
                                   else ("book", book, "chapter", chapters[book]))
        path, action = f"/action/{kind}/{target}/order", "/action/order/" + name
        _require(sorted(job["order"]) == sorted(ids) and job["order"] != ids, "HAKO_ORDER_DRIFT")
        fields = {kind + "_id": target, "order[]": job["order"]}
    elif op == "delete-book" or op == "delete":
        kind, target = ("book", book) if op == "delete-book" else ("chapter", cid)
        if kind == "book":
            _require(not chapters[book] and _nfc(job.get("title")) == _nfc(state["titles"][book]), "HAKO_BOOK_NOT_EMPTY")
        else:
            _require(cid in chapters[book], "HAKO_WRONG_BOOK")
            before, _ = _admin_editor(request, site, cid)
            expected_titles = job.get("expected_titles")
            _require("expected_titles" not in job or isinstance(expected_titles,dict), "HAKO_SCOPE")
            if isinstance(expected_titles, dict) and cid in expected_titles:
                _require(before["row"]["title"].strip() == str(expected_titles[cid]).strip(), "HAKO_TITLE_MISMATCH")
            expected_order = job.get("expected_order")
            if expected_order is not None:
                _require(chapters[book] == expected_order, "HAKO_ORDER_DRIFT")
        _require(not _topic_requests(request, site, sid, target, "t" if kind == "book" else "c"),
                 "HAKO_REQUEST_EXISTS")
        live = _read_order(request, site, "book", book, "chapter", allow_empty=True)
        _require(live == chapters[book], "HAKO_ORDER_DRIFT")
        path, action = f"/action/{kind}/{target}/delete", f"/action/{kind}/destroy"
        _require("openModal('" + site + path + "'" in page, "HAKO_DELETE_ROUTE")
        response = request.get(site + path, headers={"X-Requested-With": "XMLHttpRequest"},
                               max_redirects=0, max_retries=0, timeout=15000)
        _checked_response(response)
        _require(response.status == 200 and response.url == site + path, "HAKO_DELETE_FORM")
        modal = response.text()
        _require(re.search(r"""name=["']delete_reason["']""", modal), "HAKO_DELETE_FORM")
        fields = {kind + "_id": target, "delete_reason": job.get("reason") or "N/a"}
        _require(len(fields["delete_reason"]) <= 250, "HAKO_DELETE_REASON")
    else:
        _require(cid in chapters[book], "HAKO_WRONG_BOOK")
        before, token = _admin_editor(request, site, cid)
        notes, row = before["notes"], before["row"]
        nid = job.get("note_id")
        if op == "move":
            dest = job["destination"]
            _require(dest in chapters and dest != book, "HAKO_MOVE")
            path, action = f"/action/book/{dest}/move-chapters", "/action/book/move-chapters"
            links = {urllib.parse.urljoin(site, x) for x in re.findall(
                r'href="((?:' + re.escape(site) + r')?/(?:ai-dich|truyen|sang-tac)/' + sid +
                r'-[a-z0-9-]+/c' + cid + r'-[a-z0-9-]+)"', page)}
            _require(len(links) == 1, "HAKO_MOVE_LINK")
            fields = dict(book_id=dest, chapter_links=links.pop())
        elif op in ("note-create", "note-edit", "note-delete"):
            if op == "note-create":
                action, fields = "/action/note/store", dict(chapter_id=cid)
            else:
                _require(nid in notes, "HAKO_NOTE_ID")
                action = "/action/note/" + ("update" if op == "note-edit" else "destroy")
                fields = dict(note_id=nid)
            if op == "note-delete":
                _require("[note" + nid + "]" not in row["content"], "HAKO_NOTE_ATTACHED")
            else:
                fields["content"] = job["content"]
                _require(0 < len(job["content"].strip()) and len(job["content"]) <= 500, "HAKO_NOTE_LENGTH")
        else:
            _require(op == "edit", "HAKO_OPERATION")
            action = "/action/chapter/update"
            fields = dict(row, reason=job["reason"])
            if "edits" in job:
                _require("content" not in job, "HAKO_EDIT_BASE")
                updated_content, ordered_spans = _apply_literal_edits(row["content"], job["edits"])
                verify_outside_spans_unchanged(row["content"], updated_content, ordered_spans)
                fields["content"] = updated_content
            if "content" in job:
                fields["content"] = _checked_editor_content(row["content"], job["content"])
            for key in ("title", "complete"):
                if key in job:
                    fields[key] = job[key]
            _require(fields["complete"] in ("0", "1") and fields["reason"].strip() and
                     fields["content"].strip() and job.get("before_sha256") == _digest(row), "HAKO_EDIT_BASE")
            anchors = re.findall(r"\[note(\d+)\]", fields["content"])
            _require(set(anchors) <= set(notes) and "[[note" not in fields["content"] and
                     re.findall(r"<img\b[^>]*>", row["content"], re.I) ==
                     re.findall(r"<img\b[^>]*>", fields["content"], re.I), "HAKO_ANCHORS")
    if "title" in fields:
        _require(fields["title"].strip() and len(fields["title"].splitlines()) == 1, "HAKO_TITLE")
    if path:
        form = _HakoForm(modal if op in ("delete", "delete-book") else _get(request, site, path), site, action)
        token = form.one("_token")
        for key in ("book_id", "series_id", "chapter_id"):
            if key in fields:
                _require(form.one(key) == fields[key], "HAKO_WRONG_ID")
        if op == "rename-book":
            _require(_nfc(form.one("title")) == _nfc(state["titles"][book]) and form.fields.get("download") == [""],
                     "HAKO_BOOK_DRIFT")
        if op.startswith("order-"):
            _require(form.fields.get("order[]") == ids, "HAKO_ORDER_DRIFT")
        if op == "batch":
            _require(form.fields.get("chapters_file") == [""], "HAKO_BATCH_FIELD")
    plan_doc: dict[str, Any] = dict(
        action=action,
        fields=fields,
        before=before,
        batch_sha256=hashlib.sha256(upload).hexdigest() if upload else None,
    )
    if op == "edit" and before is not None and {k: fields[k] for k in before["row"]} == before["row"]:
        plan_doc["noop"] = True
    return plan_doc, token, upload


def _submit_admin(request, job, plan, token, upload):
    site = job["site"]
    data = dict(plan["fields"], _token=token)
    kwargs = dict(max_redirects=0, max_retries=0, timeout=20000)
    note = job["op"].startswith("note-")
    if upload is not None:
        kwargs["multipart"] = dict(data, chapters_file={
            "name": "chapters.txt", "mimeType": "text/plain", "buffer": upload})
    elif note:
        kwargs.update(multipart=data, headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    elif "order[]" in data:
        kwargs.update(data=urllib.parse.urlencode(data, doseq=True),
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    else:
        kwargs["form"] = data
    response = request.post(site + plan["action"], **kwargs)
    _checked_response(response)
    if note:
        _require(response.status == 200 and response.json().get("status") == "success", "HAKO_UNKNOWN_SUBMIT")
        return str(response.json().get("note_id", ""))
    if response.status == 200 and job["op"] in ("batch", "delete", "delete-book"):
        _require(not re.search(r"""<form\b[^>]*action=["'][^"']*/login""", response.text(), re.I), "HAKO_AUTH")
        return ""
    loc = urllib.parse.urljoin(site, response.headers.get("location", ""))
    _require(response.status == 302 and loc.startswith(site + "/action/"), "HAKO_UNKNOWN_SUBMIT")
    return urllib.parse.urlsplit(loc).path


def _same_created_html(actual, expected):
    """Allow editor paragraph IDs and one layer of text quote entities only."""
    def normalize(value):
        # Keep tag spelling, quoted attributes (including >), and comments byte-exact.
        parts = re.split(r"""(<!--.*?-->|<(?:[^<>"']|"[^"]*"|'[^']*')*>)""", value, flags=re.S)
        for i in range(0, len(parts), 2):
            parts[i] = re.sub(r"&(?:apos|quot|#0*3[49]|#[xX]0*2[27]);",
                              lambda match: html.unescape(match.group()), parts[i])
        return "".join(parts)
    tags = iter(re.findall(r'<p(?=[ >])[^<>]*>',expected))
    def restore(match):
        original = next(tags,"")
        tag = match.group()
        if tag == original or re.search(r'\sid=',original):
            return tag
        return re.sub(r' id="[0-9]+"(?=[ >])', "", tag, count=1)
    return normalize(re.sub(r'<p(?=[ >])[^<>]*>',restore,actual)) == normalize(expected)


def _verify_admin(request, job, state, cid, plan, reply):
    site, op, sid = job["site"], job["op"], job["series"]
    book, fields, before = job.get("book"), plan["fields"], plan["before"]
    expected = json.loads(json.dumps(state))
    current, page = _admin_snapshot(request, job)
    if op == "batch" and current == state:
        time.sleep(2)  # One delayed read only. Never re-submit.
        current, page = _admin_snapshot(request, job)
    chapters, titles = expected["chapters"], expected["titles"]
    created = []
    status = "VERIFIED"
    verified_passages: list[dict[str, Any]] | None = None
    if op in ("create-book", "create", "batch"):
        is_book = op == "create-book"
        rows = job["rows"] if op == "batch" else [fields]
        target = expected["books"] if is_book else chapters[book]
        actual = current["books"] if is_book else current["chapters"][book]
        created = actual[len(target):]
        original = set(expected["books"] if is_book else (i for seq in chapters.values() for i in seq))
        _require(len(created) == len(rows) and not original.intersection(created)
                 and len(set(created)) == len(rows), "HAKO_CREATION_CONFLICT")
        target.extend(created)
        if is_book:
            _require(reply in (f"/action/book/{created[0]}/edit", f"/action/book/{created[0]}/order"), "HAKO_CREATION_UNPROVEN")
            chapters[created[0]], titles[created[0]] = [], _nfc(fields["title"])
            form = _HakoForm(_get(request, site, f"/action/book/{created[0]}/edit"), site, "/action/book/update")
            _require(form.one("book_id") == created[0] and _nfc(form.one("title")) == _nfc(fields["title"]), "HAKO_BOOK_DRIFT")
        else:
            match = re.fullmatch(r"/action/chapter/(\d+)/edit", reply)
            if match:
                _require(created == [match[1]], "HAKO_CREATION_UNPROVEN")
            else:
                _require(reply == f"/action/series/{sid}/manage" or (op == "batch" and not reply),
                         "HAKO_CREATION_UNPROVEN")
            verified = {}
            for ident, row in zip(created, rows):
                observed, _ = _admin_editor(request, site, ident)
                editor = observed["row"]
                verified[str(ident)] = _digest(editor)
                _require(not observed["notes"] and editor["title"] == row["title"]
                         and editor["complete"] == row.get("complete", "1"), "HAKO_CREATE_MISMATCH")
                if op == "batch":
                    paragraph = re.compile(r'<p(?:\s+id="\d+")?>([^<>]*)</p>')
                    parts = paragraph.findall(editor["content"])
                    _require(not paragraph.sub("", editor["content"]).strip()
                             and [html.unescape(p) for p in parts if p.strip()] ==
                             [line for line in row["text"].splitlines() if line.strip()], "HAKO_BATCH_MISMATCH")
                else:
                    _require(_same_created_html(editor["content"], row["content"]), "HAKO_CREATE_MISMATCH")
    elif op == "rename-book":
        titles[book] = _nfc(fields["title"])
    elif op == "order-books":
        expected["books"] = fields["order[]"]
    elif op == "order-chapters":
        chapters[book] = fields["order[]"]
    elif op in ("delete", "delete-book"):
        is_book = op == "delete-book"
        kind, target = ("book", book) if is_book else ("chapter", cid)
        if current == expected:
            hits = _topic_requests(request, site, sid, target, "t" if is_book else "c")
            _require(len(hits) == 1 and fields["delete_reason"] in next(iter(hits.values())), "HAKO_UNKNOWN_SUBMIT")
            status = "PENDING_REQUEST"
        else:
            if is_book:
                expected["books"].remove(book)
                del chapters[book], titles[book]
            else:
                chapters[book].remove(cid)
            _require(expected == current, "HAKO_DELETE_DRIFT")
            missing = request.get(site + f"/action/{kind}/{target}/edit", max_redirects=0, max_retries=0, timeout=15000)
            _checked_response(missing)
            if missing.status != 404:
                _require(missing.status == 302 and urllib.parse.urljoin(site, missing.headers.get("location", "")) ==
                         site + "/action/error" and re.search("Không tìm thấy " + ("tập" if is_book else "chương"),
                                                           _get(request, site, "/action/error"), re.I), "HAKO_DELETE_DRIFT")
            status = "DELETED"
    else:
        wanted = json.loads(json.dumps(before))
        if op == "move":
            chapters[book].remove(cid)
            chapters[job["destination"]].append(cid)
        elif op == "edit":
            wanted["row"] = {k: fields[k] for k in before["row"]}
        elif op == "note-delete":
            del wanted["notes"][fields["note_id"]]
        else:
            nid = fields.get("note_id", reply)
            if op == "note-create":
                _require(re.fullmatch("[1-9][0-9]*", nid) and nid not in wanted["notes"], "HAKO_NOTE_ID")
                created = [nid]
            wanted["notes"][nid] = fields["content"]
        observed_editor = _admin_editor(request, site, cid)[0]
        _require(observed_editor == wanted, "HAKO_READBACK_MISMATCH")
        if op == "edit":
            edit_delta = build_remote_edit_delta(
                site=site,
                series_id=sid,
                book_id=book,
                chapter_id=cid,
                category=str(job.get("category") or ""),
                before_row=before["row"],
                after_row=wanted["row"],
                edits=job.get("edits"),
                source_op="manage:edit",
                run_id=str(job.get("run") or ""),
                reason=fields["reason"],
            )
            verified_passages = verify_delta_on_row(edit_delta, observed_editor["row"])
        else:
            verified_passages = None
    _require(expected == current, "HAKO_ORDER_DRIFT")
    result = dict(status=status, id=cid or book, created=created)
    if op in ("create","batch") and created and status=="VERIFIED":
        result["verified"] = verified
    if status == "PENDING_REQUEST":
        result["comment_id"] = next(iter(hits))
    if op == "edit" and verified_passages is not None:
        result["verified_passages"] = verified_passages
    return current, page, result


def _finish_admin(ledger, run, job, cid, state, result, *, plan=None):
    if job["op"] in ("create","batch") and result.get("status") == "VERIFIED":
        mapping = ledger.setdefault("chapters", {})
        used = {str(v.get("chapter_id")) for v in mapping.values()}
        for ident, row in zip(result.get("created",[]), job["rows"] if job["op"]=="batch" else [job]):
            num = row.get("chapter_num")
            old = mapping.get(str(num), {})
            if type(num) is not int or num <= 0 or str(ident) in used or (old and old.get("sync_status") != "deleted"):
                continue
            entry = dict(chapter_id=str(ident), book_id=str(job["book"]), title=row["title"],
                         url=f'{job["site"]}/truyen/{job["series"]}/c{ident}', sync_status="remote_verified")
            if str(ident) in result.get("verified",{}):
                entry["remote_sha256"] = result["verified"][str(ident)]
            mapping[str(num)] = entry
            used.add(str(ident))
        result.pop("verified",None)
    deltas = ledger.setdefault("remote_deltas", {})
    mapped_ch_num: int | None = None
    for ch_key, entry in ledger["chapters"].items():
        if not cid or not isinstance(entry, dict) or str(entry.get("chapter_id")) != cid:
            continue
        if str(ch_key).isdigit():
            mapped_ch_num = int(ch_key)
        if job["op"] == "move":
            entry["book_id"] = job["destination"]
        elif job["op"] == "edit" and result.get("status") != "NOOP":
            if "title" in job:
                entry["title"] = job["title"]
            elif plan is not None and "title" in plan.get("fields", {}):
                entry["title"] = plan["fields"]["title"]
            entry.pop("content_sha256", None)
            if plan is not None and plan.get("before") is not None:
                after_row = {k: plan["fields"][k] for k in plan["before"]["row"]}
                entry["remote_sha256"] = _digest(after_row)
            else:
                entry.pop("remote_sha256", None)
            for stale_k in ("remote_before", "remote_backups", "pending_submit"):
                entry.pop(stale_k, None)
        elif job["op"] == "delete" and result["status"] in ("DELETED", "PENDING_REQUEST"):
            entry["sync_status"] = result["status"].lower()
            for stale_k in ("remote_before", "remote_backups", "pending_submit"):
                entry.pop(stale_k, None)
    if cid:
        if job["op"] == "move" and isinstance(deltas.get(cid), dict):
            deltas[cid]["book_id"] = job["destination"]
        elif job["op"] == "delete" and result.get("status") == "DELETED":
            deltas.pop(cid, None)
        elif job["op"] == "edit" and result.get("status") != "NOOP" and plan is not None and plan.get("before") is not None:
            before_row = plan["before"]["row"]
            after_row = {k: plan["fields"][k] for k in before_row}
            if after_row != before_row:
                delta = build_remote_edit_delta(
                    site=job["site"],
                    series_id=job["series"],
                    book_id=job["book"],
                    chapter_id=cid,
                    chapter_num=mapped_ch_num,
                    category=str(job.get("category") or ""),
                    before_row=before_row,
                    after_row=after_row,
                    edits=job.get("edits"),
                    source_op="manage:edit",
                    run_id=str(job.get("run") or ""),
                    reason=plan["fields"]["reason"],
                )
                deltas[cid] = delta.to_dict()
    run["results"].append(result)
    run.update(state=state, pending=None)


def _scrub_manage_files(scope: Path, digest: str, job: dict[str, Any], results: list[dict[str, Any]], *, status: str) -> None:
    safe_req = {k: v for k, v in job.items() if k not in ("content", "rows")}
    if "rows" in job and isinstance(job["rows"], list):
        safe_req["row_count"] = len(job["rows"])
    if "content" in job:
        safe_req["content_scrubbed"] = True
    now_ts = c.utc_now_iso()
    _scrub_packet_file(
        scope / "prepared.json",
        scope,
        {
            "_scrubbed": True,
            "original_sha256": digest,
            "status": status,
            "request": safe_req,
            "results": results,
            "scrubbed_at": now_ts,
        },
    )
    req_path = scope / "request.json"
    if req_path.is_file() and not c.is_reparse_or_symlink(req_path):
        _scrub_packet_file(
            req_path,
            scope,
            {
                "_scrubbed": True,
                "status": status,
                **safe_req,
                "scrubbed_at": now_ts,
            },
        )


def _scrub_sync_packet(path: Path, scope: Path, packet_sha: str, packet: dict[str, Any], *, status: str) -> None:
    compact_items = [
        {
            "chapter_num": it["chapter_num"],
            "chapter_id": it["before"]["chapter_id"],
            "before_sha256": _digest(it["before"]),
            "after_sha256": _digest(it["after"]),
            "reason": it["reason"],
        }
        for it in (packet.get("items") or [])
    ]
    _scrub_packet_file(
        path,
        scope,
        {
            "_scrubbed": True,
            "original_sha256": packet_sha,
            "status": status,
            "site": packet.get("site"),
            "novel": packet.get("novel"),
            "batch": packet.get("batch"),
            "series": packet.get("series"),
            "book": packet.get("book"),
            "category": packet.get("category"),
            "items": compact_items,
            "scrubbed_at": c.utc_now_iso(),
        },
    )


def _scrub_undo_file(path: Path, scope: Path, digest: str, prepared: dict[str, Any], *, status: str) -> None:
    _scrub_packet_file(
        path,
        scope,
        {
            "_scrubbed": True,
            "original_sha256": digest,
            "status": status,
            "run": prepared.get("run"),
            "novel": prepared.get("novel"),
            "site": prepared.get("site"),
            "series": prepared.get("series"),
            "book": prepared.get("book"),
            "category": prepared.get("category"),
            "chapter_id": prepared.get("chapter_id"),
            "before_sha256": prepared.get("before_sha256"),
            "after_sha256": prepared.get("after_sha256"),
            "applied_hunk_indices": prepared.get("applied_hunk_indices"),
            "scrubbed_at": c.utc_now_iso(),
        },
    )


def _preview_site(job,site):
    source = job.get("site")
    _require(isinstance(source,str),"HAKO_LEDGER_SCOPE")
    for origin in (site,source):
        _require(origin.startswith("https://") and validate_hako_base_url(origin)==origin, "HAKO_LEDGER_SCOPE")
    updated = dict(job,site=site)
    for key in ("url","volume_url","chapter_url","series_url"):
        if key in job:
            uri = urllib.parse.urlsplit(job[key])
            origin = f"{uri.scheme}://{uri.netloc}"
            _require(origin.startswith("https://") and origin==validate_hako_base_url(origin) and
                     re.match(r"/truyen/"+re.escape(job["series"])+r"(?=[-/]|$)",uri.path), "HAKO_LEDGER_SCOPE")
            if key in ("url","chapter_url") and job.get("id"):
                _require(re.search(r"/c"+re.escape(str(job["id"]))+r"(?=[-/]|$)",uri.path),"HAKO_LEDGER_SCOPE")
            updated[key] = uri._replace(netloc=urllib.parse.urlsplit(site).netloc).geturl()
    return updated


def _manage(request, scope, args, site, ledger, persist, *, expected_next_state=None, pinned=None, preflight=False):
    _require(not getattr(args, "confirm_unapplied", None) or args.reconcile, "HAKO_RECONCILE_ONLY")
    # Caller already checked the run against the resolved novel root. macOS aliases /var to /private/var.
    scope = scope.resolve()
    path = scope / "prepared.json"
    _require(path.resolve() == path.absolute(), "HAKO_PACKET_PATH")
    if args.apply:
        if path.is_file() and args.packet in ledger.get("admin_runs", {}):
            disk_raw = c.read_bytes_strict(path)
            disk_doc = json.loads(disk_raw)
            if isinstance(disk_doc, dict) and disk_doc.get("_scrubbed") is True:
                existing_run = ledger["admin_runs"][args.packet]
                _require("closed_unapplied" not in existing_run, "HAKO_SPENT")
                dreq = disk_doc.get("request") or {}
                _require(
                    existing_run.get("completed") is True
                    and not existing_run.get("pending")
                    and disk_doc.get("original_sha256") == existing_run.get("sha256")
                    and dreq.get("site") == site
                    and dreq.get("novel") == args.novel
                    and dreq.get("run") == args.packet,
                    "HAKO_SPENT",
                )
                return dict(status="OK", operation=dreq["op"], results=existing_run["results"])
        raw=c.read_bytes_strict(c.assert_no_junction_escape(path,scope))
        packet=vs.strict_json_loads(raw.decode("utf8"))
        _require(isinstance(packet, dict) and not packet.get("_scrubbed"), "HAKO_SPENT")
        job = packet["request"]
    elif args.reconcile:
        raw = c.read_bytes_strict(path)
        packet = json.loads(raw)
        _require(isinstance(packet, dict) and not packet.get("_scrubbed"), "HAKO_NO_MATCHING_INTENT")
        job = packet["request"]
    else:
        source = scope / "request.json"
        _require(source.resolve() == source.absolute(), "HAKO_PACKET_PATH")
        job = json.loads(c.read_bytes_strict(source))
        _require(isinstance(job, dict) and not job.get("_scrubbed"), "HAKO_SPENT")
    if pinned:
        frozen = raw if args.apply else source.read_bytes()
        _require(hashlib.sha256(frozen).hexdigest() == pinned and (args.apply or json.loads(frozen) == job),
                 "HAKO_PACKET_CHANGED")
    _require(not any(job.get(k) for k in ("review", "reader_sha256", "preview", "publish_bundle")), "HAKO_PACKET_SCOPE")
    if not args.apply and not args.reconcile and (job.get("site") != site or
            any(k in job for k in ("url","volume_url","chapter_url","series_url"))):
        _require(ledger.get("base_url")==site and str(ledger.get("series_id") or "")==job["series"], "HAKO_LEDGER_SCOPE")
        _require(re.fullmatch("[1-9][0-9]*",job["series"]), "HAKO_SCOPE")  # _admin_snapshot verifies ownership before preview
        job = _preview_site(job,site)
    _require(job["site"] == site and job["novel"] == args.novel and job["run"] == args.packet and
             ledger.get("novel_id") == args.novel and ledger.get("base_url") == site and
             str(ledger.get("series_id") or job["series"]) == job["series"], "HAKO_LEDGER_SCOPE")
    expires = datetime.fromisoformat(job["expires"])
    _require(args.reconcile or (expires.tzinfo and datetime.now(timezone.utc) < expires), "HAKO_EXPIRED")
    op = job["op"]
    per_chapter = op in ("move", "edit", "note-create", "note-edit", "note-delete")
    _require(("id" in job) == per_chapter and ("ids" in job) == (op == "delete"), "HAKO_TARGETS")
    targets = job["ids"] if op == "delete" else [job.get("id")]
    _require(isinstance(targets, list) and targets and len(set(targets)) == len(targets)
             and (op != "delete" or all(isinstance(x, str) and re.fullmatch("[1-9][0-9]*", x) for x in targets)),
             "HAKO_TARGETS")
    if args.reconcile:
        run = ledger.get("admin_runs", {}).get(args.packet)
        _require(run and run.get("pending") and hashlib.sha256(raw).hexdigest() == run["sha256"],
                 "HAKO_NO_MATCHING_INTENT")
        pending = run["pending"]
        index = pending["index"]
        cid = targets[index]
        plan = packet["plans"][index]
        exp_before_sha = pending.get("before_sha256")
        if exp_before_sha is not None:
            _require(plan.get("before") is not None and _digest(plan["before"]) == exp_before_sha,
                     "HAKO_NO_MATCHING_INTENT")
        if getattr(args, "confirm_unapplied", None):
            _require(args.confirm_unapplied == run["sha256"], "HAKO_NO_MATCHING_INTENT")
            current, page = _admin_snapshot(request, job)
            _require(current == run["state"] and _admin_form(request, _remaining(job,run), current, page, cid)[0] == plan,
                     "HAKO_REMOTE_DRIFT")
            closed_meta = {
                "index": index,
                "before_sha256": exp_before_sha if exp_before_sha is not None else (
                    _digest(pending["before"]) if pending.get("before") is not None else None
                ),
                "closed_at": c.utc_now_iso(),
            }
            run.update(closed_unapplied=closed_meta, pending=None)
            persist()
            _scrub_manage_files(scope, run["sha256"], job, run["results"], status="CLOSED_UNAPPLIED")
            return dict(status="CLOSED_UNAPPLIED", operation=op, results=run["results"])
        reply = pending.get("reply", "")
        if op in ("create", "batch", "create-book", "note-create"):
            _require("reply" in pending, "HAKO_CREATION_UNPROVEN")
        state, _, result = _verify_admin(request, job, run["state"], cid, plan, reply)
        _finish_admin(ledger, run, job, cid, state, result, plan=plan)
        if len(run["results"]) == len(targets):
            if all(row.get("status") in ("VERIFIED", "NOOP", "DELETED") for row in run["results"]):
                ledger.update(series_id=job["series"], category=job["category"])
            run.update(completed=True,state={"sha256":_digest(run["state"])})
            persist()
            _scrub_manage_files(scope, run["sha256"], job, run["results"], status="COMPLETED")
        else:
            persist()
        return dict(status="RECONCILED", operation=op, results=run["results"])
    state, page = _admin_snapshot(request, job)
    runs = ledger.setdefault("admin_runs", {})
    _require(not any(x.get("pending") for x in runs.values())
             and not any(x.get("pending") for x in ledger.get("undo_runs", {}).values())
             and not any(x.get("sync_status") == "unknown_submit" for x in ledger["chapters"].values()),
             "HAKO_UNKNOWN_SUBMIT")
    if preflight:
        _require(state == packet["state"] and args.packet not in runs, "HAKO_ORDER_DRIFT")
        _require([_admin_form(request, job, state, page, cid)[0] for cid in targets] == packet["plans"],
                 "HAKO_REPLAN")
        return dict(status="CHECKED")
    if not args.apply:
        _require(args.packet not in runs, "HAKO_SPENT")
        plans = [_admin_form(request, job, state, page, cid)[0] for cid in targets]
        packet = dict(request=job, state=state, plans=plans)
        raw = json.dumps(packet, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        if path.exists():
            _require(path.read_bytes() == raw, "HAKO_NEW_RUN_REQUIRED")
        else:
            with path.open("xb") as f:
                f.write(raw)
        req_count = sum(0 if p.get("noop") else 1 for p in plans)
        preview_out: dict[str, Any] = dict(
            status="DRY_RUN",
            operation=op,
            ids=targets,
            bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            requests=req_count,
        )
        if req_count == 0:
            preview_out["noop"] = True
        return preview_out
    digest = c.sha256_bytes(raw)
    approved_state = expected_next_state if expected_next_state is not None else packet["state"]
    run = runs.setdefault(args.packet, dict(sha256=digest, results=[], state=approved_state))
    _require("closed_unapplied" not in run, "HAKO_SPENT")
    _require(run["sha256"] == digest and run["state"] == state and len(packet["plans"]) == len(targets),
             "HAKO_ORDER_DRIFT")
    results = run["results"]
    for index in range(len(results), len(targets)):
        cid = targets[index]
        plan, token, upload = _admin_form(request, _remaining(job,run), state, page, cid)
        if not plan.get("noop") and isinstance(request, _PoliteSession):
            request.wait()
        _require(plan == packet["plans"][index] and datetime.now(timezone.utc) < expires, "HAKO_REPLAN")
        _require(c.sha256_file(c.assert_no_junction_escape(path,scope))==digest,"HAKO_PACKET_CHANGED")
        if plan.get("noop"):
            _finish_admin(ledger, run, job, cid, state, dict(status="NOOP", id=cid, created=[]), plan=plan)
            persist()
            continue
        run["pending"] = {
            "index": index,
            "before_sha256": _digest(plan["before"]) if plan.get("before") is not None else None,
        }
        ledger["series_id"] = job["series"]
        persist()
        reply = _submit_admin(request, job, plan, token, upload)
        run["pending"]["reply"] = reply
        persist()
        state, page, result = _verify_admin(request, job, state, cid, plan, reply)
        _finish_admin(ledger, run, job, cid, state, result, plan=plan)
        persist()
    if len(results) == len(targets) and not run.get("pending"):
        if not run.get("completed"):
            if all(row.get("status") in ("VERIFIED", "NOOP", "DELETED") for row in run["results"]):
                ledger.update(series_id=job["series"], category=job["category"])
            run.update(completed=True,state={"sha256":_digest(run["state"])})
            persist()
        _finish_packet_files(_scrub_manage_files, scope, digest, job, results, status="COMPLETED")
    return dict(status="OK", operation=op, results=results)


def _run_sync_packet(request, scope, args, site, ledger, persist, *, pinned=None):
    scope = scope.resolve()
    path = scope / "update.json"
    _require(path.resolve() == path.absolute() and path.is_file(), "HAKO_PACKET_PATH")
    raw=c.read_bytes_strict(c.assert_no_junction_escape(path,scope))
    _require(not pinned or hashlib.sha256(raw).hexdigest() == pinned, "HAKO_PACKET_CHANGED")
    packet = json.loads(raw)
    _require(
        isinstance(packet, dict) and not packet.get("_scrubbed"),
        "HAKO_SPENT" if args.apply else "HAKO_NO_MATCHING_INTENT",
    )
    _require(packet["site"] == site and packet["novel"] == args.novel, "HAKO_PACKET_SCOPE")
    req_batch = getattr(args, "batch", None)
    if req_batch is not None or "batch" in packet:
        _require(packet.get("batch") == req_batch, "HAKO_PACKET_SCOPE")

    def authorize():
        _require(c.read_bytes_strict(c.assert_no_junction_escape(path,scope))==raw,"HAKO_PACKET_CHANGED")

    _require(ledger["novel_id"] == args.novel, "HAKO_LEDGER_SCOPE")
    confirm_unapplied = getattr(args, "confirm_unapplied", None)
    res = _http_updates(
        request,
        packet,
        ledger,
        persist,
        args.apply,
        reconcile=args.reconcile,
        authorize=authorize,
        confirm_unapplied=confirm_unapplied,
    )
    if args.apply and res.get("status") == "OK":
        _finish_packet_files(_scrub_sync_packet, path, scope, _digest(packet), packet, status="COMPLETED")
    elif args.reconcile and res.get("status") == "RECONCILED" and not res.get("remaining_ids"):
        all_done = bool(confirm_unapplied) or all(
            (ledger.get("chapters") or {}).get(str(it["chapter_num"]), {}).get("remote_sha256") == _digest(it["after"])
            for it in packet["items"]
        )
        if all_done:
            _scrub_sync_packet(
                path,
                scope,
                _digest(packet),
                packet,
                status="CLOSED_UNAPPLIED" if confirm_unapplied else "COMPLETED",
            )
    return res


def _finish_undo(
    ledger: dict[str, Any],
    run: dict[str, Any],
    prepared: dict[str, Any],
    verified_row: dict[str, str],
) -> None:
    cid = str(prepared["chapter_id"])
    verified_sha = _digest(verified_row)
    for entry in (ledger.get("chapters") or {}).values():
        if isinstance(entry, dict) and str(entry.get("chapter_id")) == cid:
            entry["title"] = verified_row["title"]
            entry["remote_sha256"] = verified_sha
            entry["sync_status"] = "remote_verified"
            for stale_k in ("content_sha256", "remote_before", "remote_backups", "pending_submit"):
                entry.pop(stale_k, None)
    deltas = ledger.setdefault("remote_deltas", {})
    cur_delta = deltas.get(cid)
    if isinstance(cur_delta, dict):
        applied_set = set(prepared.get("applied_hunk_indices") or [])
        rem_hunks = [h for idx, h in enumerate(cur_delta.get("hunks") or []) if idx not in applied_set]
        rem_title_before = None if prepared.get("revert_title") else cur_delta.get("title_before")
        rem_title_after = None if prepared.get("revert_title") else cur_delta.get("title_after")
        rem_complete_before = None if prepared.get("revert_complete") else cur_delta.get("complete_before")
        rem_complete_after = None if prepared.get("revert_complete") else cur_delta.get("complete_after")
        if not rem_hunks and rem_title_before is None and rem_complete_before is None:
            deltas.pop(cid, None)
        else:
            updated = dict(cur_delta)
            updated["hunks"] = rem_hunks
            updated["title_before"] = rem_title_before
            updated["title_after"] = rem_title_after
            updated["complete_before"] = rem_complete_before
            updated["complete_after"] = rem_complete_after
            deltas[cid] = updated
    run["results"] = [
        {"chapter_id": cid, "status": "UNDONE", "before": prepared["before_sha256"], "after": verified_sha}
    ]
    run.update(status="VERIFIED", completed=True, pending=None)


def _http_undo(request, scope, args, site, ledger, persist):
    _require(not getattr(args, "confirm_unapplied", None) or args.reconcile, "HAKO_RECONCILE_ONLY")
    scope = scope.resolve()
    path = scope / "undo_prepared.json"
    _require(path.resolve() == path.absolute(), "HAKO_PACKET_PATH")
    undo_runs = ledger.setdefault("undo_runs", {})

    if args.reconcile:
        raw = c.read_bytes_strict(path)
        prepared = json.loads(raw)
        _require(isinstance(prepared, dict) and not prepared.get("_scrubbed"), "HAKO_NO_MATCHING_INTENT")
        run = undo_runs.get(args.packet)
        _require(run and run.get("pending") and hashlib.sha256(raw).hexdigest() == run["sha256"],
                 "HAKO_NO_MATCHING_INTENT")
        _require(
            prepared.get("purpose") == "undo"
            and prepared.get("site") == site
            and prepared.get("novel") == args.novel
            and prepared.get("run") == args.packet
            and ledger.get("novel_id") == args.novel
            and ledger.get("base_url") == site
            and str(ledger.get("series_id") or prepared["series"]) == prepared["series"],
            "HAKO_LEDGER_SCOPE",
        )
        cid = str(prepared["chapter_id"])
        books, chapters = _inventory(request, site, prepared["series"], prepared["book"], prepared["category"], "self")
        _require(_digest([books, chapters]) == prepared["order_sha256"] and cid in chapters, "HAKO_ORDER_DRIFT")
        observed, _ = _admin_editor(request, site, cid)
        live_row = observed["row"]
        confirm_unapplied = getattr(args, "confirm_unapplied", None)
        if confirm_unapplied:
            _require(confirm_unapplied == run["sha256"], "HAKO_NO_MATCHING_INTENT")
            _require(live_row == prepared["before"], "HAKO_REMOTE_DRIFT")
            run.update(
                status="CLOSED_UNAPPLIED",
                pending=None,
                closed_unapplied={"before_sha256": prepared["before_sha256"], "closed_at": c.utc_now_iso()},
            )
            persist()
            _scrub_undo_file(path, scope, run["sha256"], prepared, status="CLOSED_UNAPPLIED")
            return {"status": "CLOSED_UNAPPLIED", "action": "CONFIRMED_UNAPPLIED", "operation": "undo", "chapter_id": cid}
        if live_row == prepared["after"]:
            _finish_undo(ledger, run, prepared, live_row)
            persist()
            _scrub_undo_file(path, scope, run["sha256"], prepared, status="COMPLETED")
            return {
                "status": "RECONCILED",
                "action": "AFTER_VERIFIED",
                "operation": "undo",
                "chapter_id": cid,
                "delta_remaining": cid in (ledger.get("remote_deltas") or {}),
            }
        verdict = "BEFORE_OBSERVED" if live_row == prepared["before"] else "UNKNOWN"
        out_rec: dict[str, Any] = {
            "status": "UNKNOWN_SUBMIT",
            "action": verdict,
            "operation": "undo",
            "chapter_id": cid,
            "packet_sha256": run["sha256"],
        }
        if verdict == "UNKNOWN":
            out_rec["intervening_drift"] = True
            out_rec["live_sha256"] = _digest(live_row)
        return out_rec

    if not args.apply:
        _require(
            not any(x.get("pending") for x in undo_runs.values())
            and not any(x.get("pending") for x in ledger.get("admin_runs", {}).values())
            and not any(v.get("sync_status") == "unknown_submit" for v in ledger["chapters"].values()),
            "HAKO_UNKNOWN_SUBMIT",
        )
        _require(args.packet not in undo_runs, "HAKO_SPENT")
        delta = get_last_remote_delta(
            ledger,
            chapter_id=getattr(args, "chapter_id", None),
            chapter_num=getattr(args, "chapter_num", None),
        )
        _require(delta is not None, "HAKO_NO_REMOTE_DELTA")
        cid = str(delta["chapter_id"])
        series = str(delta["series_id"])
        book = str(delta["book_id"])
        category = str(getattr(args, "category", None) or delta.get("category") or "")
        _require(
            delta.get("site") == site
            and ledger.get("novel_id") == args.novel
            and ledger.get("base_url") == site
            and str(ledger.get("series_id") or series) == series
            and category in ("convert", "translation", "original"),
            "HAKO_LEDGER_SCOPE",
        )
        selected_indices: list[int] | None = None
        hunks_raw = getattr(args, "hunks", None)
        if hunks_raw is not None and str(hunks_raw).strip():
            parts = [p.strip() for p in str(hunks_raw).split(",") if p.strip()]
            _require(parts and all(p.isdigit() for p in parts), "HAKO_UNDO_SCOPE")
            selected_indices = [int(p) for p in parts]
            _require(len(selected_indices) == len(set(selected_indices)), "HAKO_UNDO_SCOPE")
        books, chapters = _inventory(request, site, series, book, category, "self")
        _require(cid in chapters, "HAKO_WRONG_BOOK")
        observed, _ = _admin_editor(request, site, cid)
        plan = plan_remote_undo(
            delta,
            observed["row"],
            live_notes=observed["notes"],
            selected_hunk_indices=selected_indices,
        )
        if plan.status == "ALREADY_UNDONE":
            return {
                "status": "NOOP",
                "undo_status": "ALREADY_UNDONE",
                "operation": "undo",
                "chapter_id": cid,
                "plan": plan.to_dict(),
            }
        allow_partial = bool(getattr(args, "allow_partial", False))
        if plan.status == "NEEDS_CONFIRMATION" or (plan.status == "PARTIAL_NEEDS_CONFIRMATION" and not allow_partial):
            return {
                "status": plan.status,
                "operation": "undo",
                "chapter_id": cid,
                "plan": plan.to_dict(),
            }
        expires = getattr(args, "expires", None) or (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        exp_dt = datetime.fromisoformat(expires)
        _require(exp_dt.tzinfo and datetime.now(timezone.utc) < exp_dt, "HAKO_EXPIRED")
        reason = str(getattr(args, "reason", None) or "Undo AI remote edit").strip()
        _require(bool(reason), "HAKO_SCOPE")
        prepared = {
            "schema_version": 1,
            "purpose": "undo",
            "run": args.packet,
            "novel": args.novel,
            "site": site,
            "series": series,
            "book": book,
            "category": category,
            "chapter_id": cid,
            "chapter_num": delta.get("chapter_num"),
            "reason": reason,
            "expires": expires,
            "order_sha256": _digest([books, chapters]),
            "delta_sha256": _digest(delta),
            "before_sha256": plan.live_sha256,
            "after_sha256": plan.candidate_sha256,
            "applied_hunk_indices": [r["hunk_index"] for r in plan.reversible_hunks],
            "revert_title": bool(plan.title_action and plan.title_action["status"] == "reversible"),
            "revert_complete": bool(plan.complete_action and plan.complete_action["status"] == "reversible"),
            "preserved_intervening_edits": plan.preserved_intervening_edits,
            "before": observed["row"],
            "after": plan.candidate_row,
        }
        raw = json.dumps(prepared, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        if path.exists():
            _require(path.read_bytes() == raw, "HAKO_NEW_RUN_REQUIRED")
        else:
            with path.open("xb") as f:
                f.write(raw)
        return {
            "status": "DRY_RUN",
            "undo_status": plan.status,
            "operation": "undo",
            "chapter_id": cid,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "plan": plan.to_dict(),
        }

    # args.apply
    if path.is_file() and args.packet in undo_runs:
        disk_doc = json.loads(c.read_bytes_strict(path))
        if isinstance(disk_doc, dict) and disk_doc.get("_scrubbed") is True:
            existing_run = undo_runs[args.packet]
            _require("closed_unapplied" not in existing_run, "HAKO_SPENT")
            _require(
                existing_run.get("completed") is True
                and not existing_run.get("pending")
                and disk_doc.get("original_sha256") == existing_run.get("sha256")
                and disk_doc.get("site") == site
                and disk_doc.get("novel") == args.novel
                and disk_doc.get("run") == args.packet,
                "HAKO_SPENT",
            )
            return {
                "status": "OK",
                "operation": "undo",
                "chapter_id": existing_run.get("chapter_id"),
                "results": existing_run.get("results", []),
            }

    raw=c.read_bytes_strict(c.assert_no_junction_escape(path,scope))
    digest=c.sha256_bytes(raw)
    prepared = json.loads(raw)
    _require(isinstance(prepared, dict) and not prepared.get("_scrubbed"), "HAKO_SPENT")
    _require(
        prepared.get("purpose") == "undo"
        and prepared.get("site") == site
        and prepared.get("novel") == args.novel
        and prepared.get("run") == args.packet,
        "HAKO_PACKET_SCOPE",
    )
    _require(
        ledger.get("novel_id") == args.novel
        and ledger.get("base_url") == site
        and str(ledger.get("series_id") or prepared["series"]) == prepared["series"],
        "HAKO_LEDGER_SCOPE",
    )
    exp_dt = datetime.fromisoformat(prepared["expires"])
    _require(exp_dt.tzinfo and datetime.now(timezone.utc) < exp_dt, "HAKO_EXPIRED")
    _require(
        not any(x.get("pending") for x in undo_runs.values())
        and not any(x.get("pending") for x in ledger.get("admin_runs", {}).values())
        and not any(v.get("sync_status") == "unknown_submit" for v in ledger["chapters"].values()),
        "HAKO_UNKNOWN_SUBMIT",
    )
    existing_run = undo_runs.get(args.packet)
    if existing_run is not None:
        _require("closed_unapplied" not in existing_run, "HAKO_SPENT")
        _require(existing_run.get("sha256") == digest, "HAKO_PACKET_CHANGED")
        if existing_run.get("completed"):
            return {
                "status": "OK",
                "operation": "undo",
                "chapter_id": prepared["chapter_id"],
                "results": existing_run.get("results", []),
            }
    cid = str(prepared["chapter_id"])
    delta = (ledger.get("remote_deltas") or {}).get(cid)
    _require(isinstance(delta, dict) and _digest(delta) == prepared["delta_sha256"], "HAKO_DELTA_DRIFT")
    books, chapters = _inventory(request, site, prepared["series"], prepared["book"], prepared["category"], "self")
    _require(_digest([books, chapters]) == prepared["order_sha256"] and cid in chapters, "HAKO_ORDER_DRIFT")
    observed, token = _admin_editor(request, site, cid)
    live_row = observed["row"]
    if live_row == prepared["after"]:
        _scrub_undo_file(path, scope, digest, prepared, status="NOOP")
        return {"status": "OK", "action": "NOOP", "operation": "undo", "chapter_id": cid}
    _require(live_row == prepared["before"] and _digest(live_row) == prepared["before_sha256"], "HAKO_REMOTE_DRIFT")
    if isinstance(request, _PoliteSession):
        request.wait()
    _require(c.sha256_file(c.assert_no_junction_escape(path,scope))==digest,"HAKO_PACKET_CHANGED")
    _require(datetime.now(timezone.utc) < exp_dt, "HAKO_EXPIRED")

    run = undo_runs.setdefault(args.packet, {"sha256": digest, "chapter_id": cid, "results": []})
    run["pending"] = {
        "chapter_id": cid,
        "before_sha256": prepared["before_sha256"],
        "intended_sha256": prepared["after_sha256"],
        "delta_sha256": prepared["delta_sha256"],
        "applied_hunk_indices": list(prepared["applied_hunk_indices"]),
    }
    ledger["series_id"] = prepared["series"]
    persist()

    response = request.post(
        site + "/action/chapter/update",
        max_redirects=0,
        max_retries=0,
        timeout=15000,
        form={**prepared["after"], "_token": token, "reason": prepared["reason"]},
    )
    _checked_response(response)
    location = urllib.parse.urljoin(site, response.headers.get("location", ""))
    _require(
        response.status == 302
        and location in (site + f"/action/series/{prepared['series']}/manage", site + f"/action/chapter/{cid}/edit"),
        "HAKO_UNKNOWN_SUBMIT",
    )
    readback_obs, _ = _admin_editor(request, site, cid)
    _require(readback_obs["row"] == prepared["after"] and readback_obs["notes"] == observed["notes"], "HAKO_READBACK_MISMATCH")
    books2, chapters2 = _inventory(request, site, prepared["series"], prepared["book"], prepared["category"], "self")
    _require(_digest([books2, chapters2]) == prepared["order_sha256"] and cid in chapters2, "HAKO_ORDER_DRIFT")

    _finish_undo(ledger, run, prepared, readback_obs["row"])
    persist()
    _scrub_undo_file(path, scope, digest, prepared, status="COMPLETED")
    return {
        "status": "OK",
        "operation": "undo",
        "chapter_id": cid,
        "action": "UNDONE_READBACK_VERIFIED",
        "before": prepared["before_sha256"],
        "after": prepared["after_sha256"],
        "reverted_hunks": len(prepared["applied_hunk_indices"]),
        "delta_remaining": cid in (ledger.get("remote_deltas") or {}),
    }


def _bundle_edition(workspace, nd, batch, edition):
    profile = c.load_novel_profile(workspace, nd)
    known = {e["edition_id"] for e in profile.get("editions",[])}
    if not known and "editions" not in profile:
        known = {profile.get("primary_edition_id","main")}
    if batch:
        _require(Path(batch).name == batch and batch not in (".",".."), "HAKO_BUNDLE_SCOPE")
        path = c.assert_no_junction_escape(nd/"batches"/batch/"BATCH_STATE.json",nd)
        selected = c.read_json_file(path).get("edition_id") if path.is_file() else None
        _require(not selected or not edition or selected==edition, "HAKO_BUNDLE_SCOPE")
        edition = selected or edition
    if not edition:
        _require(len(known)==1, "HAKO_EDITION_REQUIRED")
        edition = next(iter(known))
    _require(edition in known,"HAKO_BUNDLE_SCOPE")
    return edition


@contextmanager
def _profile_lock(profile,args):
    key = hashlib.sha256(os.path.normcase(os.path.realpath(profile)).encode()).hexdigest()
    lock = Path(tempfile.gettempdir())/("hako_"+key+".lock")
    meta = lock.with_name(lock.name+".meta.json")
    op = f'{args.subcommand} {getattr(args,"novel",None) or getattr(args,"series","")}'
    with ExitStack() as stack:
        try:
            stack.enter_context(c._os_lock.acquire_stable_lock(lock,op=op,retries=1))
        except c._os_lock.LockBusyError as exc:
            
            try:
                op = json.loads(meta.read_bytes()).get("op","")
            except (OSError,ValueError,AttributeError):
                op = ""
            raise HakoPublishError(4,"HAKO_BUSY",f"Browser profile in use. Last operation: {op}") from exc
        
        yield


def _inspect_scope(workspace, args):
    """Resolve only the requested read. Never adopt a site, book or chapter."""
    site, series, book, category = args.site, args.series, args.book, args.category
    if args.novel is not None:
        nd = c.get_novel_dir(workspace, args.novel)
        path = get_hako_ledger_path(nd)
        if not path.is_file() or path.resolve() != nd.resolve() / "publish" / path.name:
            raise HakoPublishError(c.EXIT_CONFLICT, "HAKO_LEDGER_SCOPE",
                                   "No local ledger. Inspect with explicit --site --series --book --category instead of --novel.")
        ledger = load_hako_ledger(nd, novel_id=args.novel)
        saved_site = ledger.get("base_url")
        saved_series = str(ledger.get("series_id") or "")
        _require(ledger.get("novel_id") == args.novel and
                 (not site or not saved_site or validate_hako_base_url(site) == saved_site) and
                 (not series or not saved_series or series == saved_series), "HAKO_LEDGER_SCOPE")
        site = site or saved_site
        series = series or saved_series
        if saved_series and saved_site:
            category = category or ledger.get("category")
            if not book:
                default = ledger.get("book_id")
                books = {str(default)} if default else set()
                chapters = ledger.get("chapters")
                _require(isinstance(chapters, dict), "INVALID_HAKO_LEDGER")
                for entry in chapters.values():
                    _require(isinstance(entry, dict), "INVALID_HAKO_LEDGER")
                    books.add(str(entry.get("book_id", default) or ""))
                if len(books) == 1:
                    book = books.pop()
    missing = []
    if args.novel is not None and not site:
        missing.append("--site")
    for name, value in (("--series", series), ("--book", book)):
        if (name == "--book" and value is None and args.novel is None and series and category
                and not getattr(args, "id", None) and not getattr(args, "with_content", False)):
            continue
        if not re.fullmatch("[1-9][0-9]*", value or ""):
            missing.append(name)
    if category not in ("convert", "translation", "original"):
        missing.append("--category")
    if missing:
        raise HakoPublishError(c.EXIT_USAGE, "HAKO_SCOPE",
                               "Missing or ambiguous. Specify " + ", ".join(missing))
    return site, series, book, category


def _finish_packet_files(scrub, *args, **kwargs):
    """Cleanup happens only after durable readback. Never repeat a verified write."""
    try:
        scrub(*args, **kwargs)
    except Exception as exc:
        raise HakoPublishError(4, "HAKO_CLEANUP_FAILED",
                               "Verified result saved. Inspect local files only, do not resubmit.",
                               {"verified_saved": True}) from exc


def _packet_chain(workspace, nd, args, session, site, names):
    """Freeze one book and one approval baseline for this invocation only."""
    from copy import copy
    manage = args.subcommand == "manage"
    _require(args.subcommand in ("manage", "sync") and not args.reconcile
             and not getattr(args, "confirm_unapplied", None), "HAKO_SINGLE_PACKET_ONLY")
    _require(len(set(n.casefold() for n in names)) == len(names), "HAKO_DUPLICATE")
    filename = ("prepared.json" if args.apply else "request.json") if manage else "update.json"
    reports = [dict(packet=name, status="NOT_RUN") for name in names]
    pins, targets, scopes = [], set(), set()
    baseline = None
    ledger = load_hako_ledger(nd, novel_id=args.novel, base_url=site)

    def pin(path):
        _require(path.is_file() and not path.is_symlink() and path.resolve() == path.absolute(),
                 "HAKO_PACKET_PATH")
        return path.read_bytes()

    def unique(kind, value):
        key = (kind, value)
        _require(key not in targets, "HAKO_DUPLICATE")
        targets.add(key)

    try:
        for index, name in enumerate(names):
            _require(re.fullmatch("[A-Za-z0-9_-]+", name), "HAKO_PACKET_SCOPE")
            path = nd.resolve() / "staging" / name / filename
            raw = pin(path)
            pins.append((path, hashlib.sha256(raw).hexdigest()))
            doc = json.loads(raw)
            _require(not doc.get("cleaned") and not doc.get("_scrubbed"), "HAKO_SPENT")
            job = doc["request"] if manage and args.apply else doc
            _require(job["site"] == site and job["novel"] == args.novel
                     and job.get("owner", "self") == "self" and re.fullmatch("[1-9][0-9]*", job["book"]),
                     "HAKO_LEDGER_SCOPE")
            expires = datetime.fromisoformat(job["expires"])
            _require(expires.tzinfo and datetime.now(timezone.utc) < expires, "HAKO_EXPIRED")
            if manage:
                op = job["op"]
                _require(op in ("create", "batch", "edit") and job["run"] == name, "HAKO_SINGLE_PACKET_ONLY")
                _require(name not in ledger.get("admin_runs", {}), "HAKO_SPENT")
                if op == "edit":
                    unique("id", job["id"])
                else:
                    for row in job["rows"] if op == "batch" else [job]:
                        unique("title", _nfc(row["title"].strip()).casefold())
                        if "chapter_num" in row:
                            unique("num", row["chapter_num"])
                            _require(not ledger["chapters"].get(str(row["chapter_num"]), {}).get("chapter_id"),
                                     "HAKO_DUPLICATE")
                if args.apply:
                    if index == 0:
                        baseline = doc["state"]
                    _require(isinstance(baseline, dict) and doc["state"] == baseline, "HAKO_ORDER_DRIFT")
                mode = "edit" if op == "edit" else "append"
            else:
                _require(job.get("run", name) == name, "HAKO_PACKET_SCOPE")
                mode = job["order_sha256"]
                for item in job["items"]:
                    unique("id", item["before"]["chapter_id"])
                    unique("num", item["chapter_num"])
            scopes.add((job["series"], job["book"], job["category"], mode))
            _require(len(scopes) == 1, "HAKO_PACKET_SCOPE")

        _, book, _, _ = next(iter(scopes))
        expected_next_state = baseline
        for preflight in ([True, False] if args.apply else [False]):
            for index, (path, digest) in enumerate(pins):
                item = copy(args)
                item.packet = names[index]
                item.apply = args.apply and (manage or not preflight)
                _require(hashlib.sha256(pin(path)).hexdigest() == digest, "HAKO_PACKET_CHANGED")
                if not preflight:
                    reports[index]["status"] = "INCOMPLETE"
                result = _dispatch_packet(workspace, nd, item, session, site, expected_next_state,
                                          digest, preflight and manage)
                if preflight:
                    continue
                reports[index].update(status=result["status"], result=result)
                if manage and args.apply:
                    # _verify_admin has checked the exact append and every editor.
                    for row in result["results"]:
                        _require(row["status"] in ("VERIFIED", "NOOP"), "HAKO_CREATION_UNPROVEN")
                        expected_next_state["chapters"][book].extend(row["created"])
                elif manage:
                    state = json.loads(pin(path.with_name("prepared.json")))["state"]
                    if index == 0:
                        baseline = state
                    _require(state == baseline, "HAKO_ORDER_DRIFT")
        return dict(status="OK" if args.apply else "DRY_RUN", packets=reports)
    except Exception as exc:
        details = dict(getattr(exc, "details", {}) or {})
        if details.get("verified_saved"):
            reports[index]["status"] = "VERIFIED_CLEANUP_FAILED"
        details.update(packets=reports, stopped_at=names[index])
        raise HakoPublishError(getattr(exc, "exit_code", 4), getattr(exc, "code", "HAKO_CHAIN_STOP"),
                               f"Stopped at {names[index]} ({type(exc).__name__}). " +
                               (exc.message + " " if getattr(exc, "code", "") == "HAKO_RATE_LIMIT" else "") +
                               ("Verified result saved. Do not resubmit." if details.get("verified_saved")
                                else "Inspect ledger before retrying."),
                               details) from exc


def _dispatch_packet(workspace, nd, args, session, site, expected_next_state=None, pinned=None, preflight=False):
    if args.subcommand == "manage":
        _require(re.fullmatch("[A-Za-z0-9_-]+", args.packet), "HAKO_PACKET_SCOPE")
        scope = nd / "staging" / args.packet
        _require(scope.resolve() == nd.resolve() / "staging" / args.packet, "HAKO_PACKET_PATH")
        admin = load_hako_ledger(nd, novel_id=args.novel, base_url=site)
        return _manage(session, scope, args, site, admin, lambda: save_hako_ledger(nd, admin), expected_next_state=expected_next_state,
                       pinned=pinned, preflight=preflight)
    if args.subcommand == "undo":
        _require(re.fullmatch("[A-Za-z0-9_-]+", args.packet), "HAKO_PACKET_SCOPE")
        scope = nd / "staging" / args.packet
        _require(scope.resolve() == nd.resolve() / "staging" / args.packet, "HAKO_PACKET_PATH")
        if not (args.apply or args.reconcile):
            scope.mkdir(parents=True, exist_ok=True)
        ledger = load_hako_ledger(nd, novel_id=args.novel, base_url=site)
        return _http_undo(session, scope, args, site, ledger, lambda: save_hako_ledger(nd, ledger))
    _require(
        re.fullmatch("[A-Za-z0-9_-]+", args.packet)
        and not args.chapters
        and not args.allow_title_change
        and not getattr(args, "edition", None),
        "HAKO_PACKET_SCOPE",
    )
    scope = nd / "staging" / args.packet
    _require(scope.resolve() == nd.resolve() / "staging" / args.packet, "HAKO_PACKET_PATH")

    def run():
        ledger = load_hako_ledger(nd, novel_id=args.novel, base_url=site)
        return _run_sync_packet(session, scope, args, site, ledger, lambda: save_hako_ledger(nd, ledger), pinned=pinned)

    return run()


def _run_http(workspace, args):
    site = args.site
    if args.subcommand == "inspect":
        site, series, book, category = _inspect_scope(workspace, args)
    cfg = load_hako_config(workspace)
    site = validate_hako_base_url(site or cfg["base_url"])
    profile = Path(cfg["browser_profile_dir"])
    _require(profile.is_dir() and site.startswith("https://"), "HAKO_PROFILE")
    require_playwright_or_fail()
    with _profile_lock(profile,args), importlib.import_module("playwright.sync_api").sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(profile), headless=True)
        try:
            session = _PoliteSession(ctx.request, cfg)
            if args.subcommand == "inspect":
                if book is None:
                    return {"status": "OK", "books": _listed_books(session, site, series, category, args.owner, allow_empty=True)}
                books, ids = _inventory(session, site, series, book, category, args.owner, allow_empty=True)
                if args.book is None and len(books) != 1:
                    raise HakoPublishError(c.EXIT_USAGE, "HAKO_SCOPE", "Multiple books on Hako. Specify --book.")
                rows = []
                _require(len(args.id) == len(set(args.id)) and set(args.id) <= set(ids), "HAKO_WRONG_BOOK")
                for cid in args.id:
                    row, _ = _editor(session, site, cid)
                    rows.append({"id": cid, "sha256": _digest(row), "complete": row["complete"], "title": row["title"]})
                    if getattr(args, "with_content", False):
                        rows[-1]["before"] = row
                return {"status": "OK", "books": books, "ids": ids, "order_sha256": _digest([books, ids]), "editors": rows}
            nd = c.get_novel_dir(workspace, args.novel)
            from copy import copy
            names = args.packet if isinstance(args.packet, list) else [args.packet]
            args = copy(args)
            args.packet = names[0]
            if args.subcommand == "sync" and not (args.apply or args.reconcile) and len(names) == 1:
                return _dispatch_packet(workspace, nd, args, session, site)
            with c.novel_commit_lock(nd, op="hako", recover=False):
                if len(names) == 1:
                    return _dispatch_packet(workspace, nd, args, session, site)
                return _packet_chain(workspace, nd, args, session, site, names)
        finally:
            ctx.close()


def build_parser() -> c.UNTWArgumentParser:
    p = c.UNTWArgumentParser(prog="publish", description="UNTW Pluggable Hako Publisher Adapter (clean-room stdlib + optional Playwright)")
    p.add_argument("--workspace", default=None)
    p.add_argument("--json", action="store_true")
    sub = p.add_subparsers(dest="subcommand", required=True)

    sp_doc = sub.add_parser("doctor")
    sp_doc.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_doc.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    inspect = sub.add_parser("inspect", help="Read authenticated order and editor hashes without adoption")
    inspect.add_argument("--novel", help="Read known scope from the local ledger. Specify missing or ambiguous fields.")
    inspect.add_argument("--series")
    inspect.add_argument("--book", help="Omit with --series and --category to list volumes only")
    inspect.add_argument("--category", choices=("convert", "translation", "original"))
    inspect.add_argument("--owner", choices=("self", "shared"), default="self")
    inspect.add_argument("--id", action="append", default=[])
    inspect.add_argument("--with-content", action="store_true", help="Include private editor text for explicitly selected IDs only. Keep output local.")
    inspect.add_argument("--site")
    verify = sub.add_parser("verify-bundle")
    verify.add_argument("--folder", required=True, type=Path)
    verify.add_argument("--sha256", required=True)
    manage = sub.add_parser("manage", help="Preview or apply a private Hako chapter, book or note request")
    manage.description = ("request.json: site, novel, series, book, run, expires, category, op. "
                          "create: chapter_num/title/content. batch: rows of chapter_num/title/text. "
                          "edit: id, before_sha256, reason and content/edits. delete: ids, expected_order and expected_titles. See CLI_INTERFACE.md.")
    manage.add_argument("--novel", required=True)
    manage.add_argument("--packet", action="append", required=True, help="Run folder. Repeat for same-book creation or separate edits")
    manage.add_argument("--site")
    mode = manage.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--reconcile", action="store_true", help="Verify an uncertain result without another POST")
    manage.add_argument("--confirm-unapplied", metavar="SHA256",
                        help="With --reconcile only, close a verified unchanged run after owner review")
    sp_undo = sub.add_parser("undo", help="Preview, apply, or reconcile surgical undo of the latest remote AI edit")
    sp_undo.add_argument("--novel", required=True)
    sp_undo.add_argument("--packet", required=True, help="Run folder under novel staging for undo_prepared.json")
    sp_undo.add_argument("--id", dest="chapter_id", default=None, help="Remote Hako chapter ID to undo")
    sp_undo.add_argument("--chapter", dest="chapter_num", type=int, default=None, help="Mapped chapter number to undo")
    sp_undo.add_argument("--category", choices=("convert", "translation", "original"), default=None)
    sp_undo.add_argument("--reason", default="Undo AI remote edit")
    sp_undo.add_argument("--expires", default=None)
    sp_undo.add_argument("--allow-partial", action="store_true",
                         help="Allow previewing undo of only certainly-identifiable hunks when others changed")
    sp_undo.add_argument("--hunks", default=None, help="Optional comma-separated 0-based reversible hunk indices")
    sp_undo.add_argument("--site", default=None)
    undo_mode = sp_undo.add_mutually_exclusive_group()
    undo_mode.add_argument("--apply", action="store_true")
    undo_mode.add_argument("--reconcile", action="store_true")
    sp_undo.add_argument("--confirm-unapplied", metavar="SHA256", default=None)

    for command in (inspect, verify, manage, sp_undo):
        command.add_argument("--workspace", default=argparse.SUPPRESS)
        command.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    sp_sync = sub.add_parser("sync")
    sp_sync.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_sync.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_sync.add_argument("--novel", required=True)
    sp_sync.add_argument("--batch", default=None)
    sp_sync.add_argument("--edition", default=None)
    sp_sync.add_argument("--chapters", default=None)
    sp_sync.add_argument("--allow-title-change", action="store_true")
    sp_sync.add_argument("--max-note-chars", type=int, default=None)
    sp_sync.add_argument("--site")
    sp_sync.add_argument("--packet", action="append", help="Approved update folder under staging. Repeat within one book")
    sp_sync.add_argument("--confirm-unapplied", metavar="SHA256", help="Close an unchanged update after owner review with --reconcile")
    sync_mode = sp_sync.add_mutually_exclusive_group()
    sync_mode.add_argument("--reconcile", action="store_true", help="Read back a pending update without submitting")
    sync_mode.add_argument("--apply", action="store_true", help="Apply exact scoped HTTP update packet")
    sp_sync.add_argument("--canary-confirmed", action="store_true", help="Legacy flag only. Does not authorize writing.")

    sp_bun = sub.add_parser("export-bundle")
    sp_bun.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_bun.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_bun.add_argument("--novel", required=True)
    sp_bun.add_argument("--batch", default=None)
    sp_bun.add_argument("--edition", default=None)
    sp_bun.add_argument("--chapters", default=None)
    sp_bun.add_argument("--out-dir", required=True)
    sp_bun.add_argument("--note-mode", choices=["keep", "endnotes", "strip"], default="keep")

    sp_del = sub.add_parser("plan-delete")
    sp_del.add_argument("--site", help="HTTPS base matching this ledger")
    sp_del.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_del.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_del.add_argument("--novel", required=True)
    sp_del.add_argument("--chapters", required=True)
    sp_del.add_argument("--volume-total-chapters", type=int, default=None)
    sp_del.add_argument("--volume-url", default=None)
    sp_del.add_argument("--reason", default="")

    return p


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    # Support optional leading 'hako' adapter token: `untw.py publish hako doctor` or `untw.py publish doctor`
    clean_argv = list(argv or [])
    if "--target" in clean_argv:
        ti = clean_argv.index("--target")
        if ti + 1 < len(clean_argv):
            tgt_name = clean_argv[ti + 1]
            if tgt_name != "hako":
                raise HakoPublishError(c.EXIT_USAGE, "UNSUPPORTED_PUBLISHER_TARGET", f"Unsupported publisher target: {tgt_name!r}")
            del clean_argv[ti : ti + 2]
    if clean_argv and clean_argv[0] == "hako":
        clean_argv = clean_argv[1:]
    parser = build_parser()
    args = parser.parse_args(clean_argv)
    workspace = c.resolve_workspace(args.workspace)
    as_json = bool(getattr(args, "json", False))
    adapter = HakoPublisherAdapter()

    if args.subcommand == "sync" and args.reconcile and not args.packet:
        raise HakoPublishError(c.EXIT_USAGE, "HAKO_PACKET_REQUIRED", "Select the original --packet to reconcile.")
    if args.subcommand == "verify-bundle":
        return c.EXIT_OK, verify_bundle(args.folder, args.sha256, workspace=workspace), as_json
    if args.subcommand in ("inspect", "manage", "undo") or (args.subcommand == "sync" and args.packet):
        try:
            result = _run_http(workspace, args)
        except HakoPublishError:
            raise
        except Exception as exc:
            raise HakoPublishError(c.EXIT_IO, "HAKO_STOP", type(exc).__name__) from None
        return c.EXIT_OK, result, as_json

    if args.subcommand == "doctor":
        return c.EXIT_OK, adapter.doctor(workspace), as_json

    if args.subcommand == "export-bundle":
        novel_id = args.novel
        batch_id = args.batch
        edition_id = getattr(args, "edition", None)
        nd = c.get_novel_dir(workspace, novel_id)
        with c.novel_commit_lock(nd, op="hako_bundle", recover=False):
            edition_id = _bundle_edition(workspace,nd,batch_id,edition_id)
            chapters = _load_chapters_from_reader(
                workspace, novel_id, batch_id, args.chapters, edition_id=edition_id
            )
            result = export_publish_bundle(
                workspace,
                novel_id=novel_id,
                batch_id=batch_id,
                chapters=chapters,
                out_dir=Path(args.out_dir).resolve(),
                note_mode=args.note_mode,
                edition_id=edition_id,
            )
        return c.EXIT_OK, result, as_json

    if args.subcommand == "plan-delete":
        novel_id = args.novel
        novel_dir = c.get_novel_dir(workspace, novel_id)
        cfg = load_hako_config(workspace)
        site = validate_hako_base_url(getattr(args,"site",None) or cfg["base_url"])
        ledger = load_hako_ledger(novel_dir, novel_id=novel_id, base_url=site)
        chs = c.parse_chapter_selection(args.chapters)
        _check_delete_scope(ledger, novel_id, site)
        targets = []
        for ch_num in chs:
            entry = (ledger.get("chapters") or {}).get(str(ch_num)) or {}
            targets.append(
                {
                    "chapter_num": ch_num,
                    "chapter_id": entry.get("chapter_id") or "",
                    "title": entry.get("title") or f"Chương {ch_num}",
                    "url": entry.get("url") or f"{site}/truyen/{ledger['series_id']}/c{entry.get('chapter_id') or 0}",
                    "published_at": entry.get("published_at"),
                }
            )
        plan = adapter.plan_delete(
            targets,
            volume_total_chapters=args.volume_total_chapters,
            volume_url=args.volume_url,
            reason=args.reason,
            base_url=site,
        )
        return c.EXIT_OK, {"status": "OK", "operation": "publish.hako.plan-delete", **plan.to_dict(),
                "native": chapter_delete_preview(targets, plan, args.reason)}, as_json

    if args.subcommand == "sync":
        novel_id = args.novel
        batch_id = args.batch
        edition_id = getattr(args, "edition", None)
        if not args.apply:
            chapters = _load_chapters_from_reader(
                workspace, novel_id, batch_id, args.chapters, edition_id=edition_id
            )
            plan = adapter.plan_sync(
                workspace,
                novel_id=novel_id,
                chapters=chapters,
                allow_title_change=bool(args.allow_title_change),
                max_note_chars=args.max_note_chars,
            )
            return c.EXIT_OK, {"status": "DRY_RUN", "preview_only": True, "operation": "publish.hako.sync", **plan.to_dict()}, as_json
        _require(False, "HAKO_EXACT_PACKET_REQUIRED")

    raise HakoPublishError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown publish subcommand: {args.subcommand}")


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    sys.exit(main())

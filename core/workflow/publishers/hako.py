"""Clean-Room Hako Publisher Adapter (UNTW).

100% clean-room Python 3.11-3.15 stdlib core (AGPL-3.0-only, dependencies = []).
Playwright is strictly optional and lazy-imported ONLY during live browser execution.
- Verified P2a authenticated DOM selectors (PILOT_P2A_AUTHENTICATED_DOM_RECEIPT_2026-12-12.json).
- Fail-closed on unverified live write-only operations without exact operation consent.
- Zero passwords/cookies in repo or Google Drive; browser profile strictly OS-local.
- Group D Data-Egress consent required before any live write.
- Zero orphan inline notes (reuses existing [note<id>] on unchanged/moved/edited notes).
- Chapter selections use individual native requests. Consolidated text is a draft only.
- Cloud -> PC publish_bundle.json fallback for Mobile-Only / Gemini Tasks users.
"""

from __future__ import annotations

import argparse
from html.parser import HTMLParser
import hashlib
import html
import importlib.util
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.workflow.crawlers.hako import ALLOWED_HAKO_HOSTS, DEFAULT_HAKO_MIRRORS, get_os_hako_profile_dir
from core.workflow.helpers import _common as c
from core.workflow.helpers import inline_notes
from core.workflow.publishers.base import DeletePlan, NoteDiffPlan, PublisherAdapter, SyncPlan

_FORBIDDEN_SECRET_KEYS = frozenset(
    {"password", "passwd", "cookie", "cookies", "session_token", "csrf_token", "auth_token", "secret"}
)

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
        "delay_min_sec": 2.0,
        "delay_max_sec": 4.0,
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


def check_hako_egress_consent(
    workspace: Path,
    *,
    novel_id: str,
    target_files: list[Path],
) -> dict[str, Any]:
    """Enforce real per-novel Group D Data-Egress consent via integrity.verify_egress_consent_for_files."""
    from core.workflow.helpers import integrity as integ_mod  # noqa: PLC0415

    novel_dir = c.get_novel_dir(workspace, novel_id)
    receipt, consent_sha, verified = integ_mod.verify_egress_consent_for_files(
        novel_dir,
        novel_id,
        "hako",
        target_files,
    )
    return {
        "consented": True,
        "novel_id": novel_id,
        "service": "hako",
        "consent_sha256": consent_sha,
        "verified_files": [rel for rel, _, _ in verified],
        "verified_bytes_by_path": {(novel_dir / rel).resolve(): raw_b for rel, raw_b, _sha in verified},
        "purpose": receipt.get("purpose"),
    }


def get_hako_ledger_path(novel_dir: Path) -> Path:
    return novel_dir / "publish" / "hako_ledger.json"


def load_hako_ledger(novel_dir: Path, *, novel_id: str, base_url: str = DEFAULT_HAKO_MIRRORS[0]) -> dict[str, Any]:
    lp = get_hako_ledger_path(novel_dir)
    if lp.is_file():
        doc = json.loads(c.read_utf8_strict(lp))
        if not isinstance(doc, dict):
            raise HakoPublishError(c.EXIT_CONFLICT, "INVALID_HAKO_LEDGER", f"Corrupt Hako ledger: {lp}")
        doc.setdefault("chapters", {})
        return doc
    return {
        "schema_version": 1,
        "novel_id": novel_id,
        "base_url": validate_hako_base_url(base_url),
        "series_id": None,
        "section": "truyen",
        "book_id": None,
        "chapters": {},
        "updated_at": c.utc_now_iso(),
    }


def save_hako_ledger(novel_dir: Path, ledger: dict[str, Any]) -> str:
    lp = get_hako_ledger_path(novel_dir)
    lp.parent.mkdir(parents=True, exist_ok=True)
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
    batch_id: str,
    chapters: list[dict[str, Any]],
    out_dir: Path,
    note_mode: str = "keep",
) -> dict[str, Any]:
    """Create a deterministic Cloud -> PC publish_bundle.json + chapter files (validate 100% before writing any file)."""
    prepared: list[tuple[str, bytes, str, dict[str, Any], dict[str, Any]]] = []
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

    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_chapters: list[dict[str, Any]] = []
    manifest_chapters: list[dict[str, Any]] = []
    for fname, ch_bytes, _exp_sha, note_info, b_entry in prepared:
        written_sha = (c.atomic_write_bytes(out_dir / fname, ch_bytes, allowed_root=out_dir), c.sha256_bytes(ch_bytes))[1]
        b_entry["sha256"] = written_sha
        manifest_chapters.append(note_info)
        bundle_chapters.append(b_entry)

    manifest_doc = {
        "schema_version": 1,
        "novel_id": novel_id,
        "batch_id": batch_id,
        "note_mode": note_mode,
        "total_notes": sum(c["note_count"] for c in manifest_chapters),
        "chapters": manifest_chapters,
    }
    manifest_sha = (c.atomic_write_json(out_dir / "export_manifest.json", manifest_doc, allowed_root=out_dir), c.sha256_file(out_dir / "export_manifest.json"))[1]

    bundle_doc = {
        "schema_version": 1,
        "adapter": "hako",
        "novel_id": novel_id,
        "batch_id": batch_id,
        "note_mode": note_mode,
        "created_at": c.utc_now_iso(),
        "export_manifest_sha256": manifest_sha,
        "chapters": bundle_chapters,
    }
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
            "egress_consent_contract": "novels/<novel_id>/staging/egress_consent.json (service=hako)",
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
    batch_id: str,
    chapters_spec: str | None,
    *,
    reader_bytes_override: bytes | None = None,
) -> list[dict[str, Any]]:
    novel_dir = c.get_novel_dir(workspace, novel_id)
    batch_dir = c.get_batch_dir(novel_dir, batch_id)
    profile = c.load_json_validated(novel_dir / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    reader_bytes = (
        reader_bytes_override
        if reader_bytes_override is not None
        else c.read_bytes_strict(batch_dir / "Reader_CURRENT.txt")
    )
    slices = c.parse_chapters_from_bytes(reader_bytes, c.get_target_heading_regex(profile),
                                         dialogue_openers=c.get_dialogue_openers(profile),
                                         target_number_regex=c.get_target_number_regex(profile))
    wanted = set(c.parse_chapter_selection(chapters_spec)) if chapters_spec else None
    out: list[dict[str, Any]] = []
    found_nums: set[int] = set()
    for sl in slices:
        if wanted is not None and sl.chapter_num not in wanted:
            continue
        txt = sl.raw_bytes.decode("utf-8", errors="strict")
        lines = txt.splitlines()
        title = lines[0].strip() if lines else f"Chương {sl.chapter_num}"
        out.append({"chapter_num": sl.chapter_num, "title": title, "text": txt})
        found_nums.add(sl.chapter_num)
    if wanted is not None:
        missing = sorted(wanted - found_nums)
        if missing:
            raise HakoPublishError(
                c.EXIT_IO,
                "HAKO_MISSING_REQUESTED_CHAPTERS",
                f"Requested chapter(s) {missing} missing from Reader_CURRENT.txt.",
            )
    if not out:
        raise HakoPublishError(c.EXIT_IO, "NO_MATCHING_CHAPTERS", "No matching chapters found in Reader_CURRENT.txt.")
    return out


def _require(ok: Any, code: str) -> None:
    if not ok:
        raise HakoPublishError(c.EXIT_CONFLICT, code, "Stopped. Verify scope and readback before any further submit.")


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


def plan_http_update(item: dict[str, Any], current: dict[str, str]) -> str:
    """Bind a minimal literal text change to the exact editor HTML, never normalized text."""
    before, after = item["before"], item["after"]
    fields = {"chapter_id", "title", "complete", "content"}
    _require(set(before) == set(after) == fields and before["chapter_id"] == after["chapter_id"]
             and re.fullmatch("[1-9][0-9]*", before["chapter_id"]) and before["complete"] in ("0", "1")
             and before["complete"] == after["complete"] and item["reason"].strip(), "HAKO_SCOPE")
    _require(before["title"] == after["title"] or (item["allow_title"] is True and after["title"].strip()),
             "HAKO_TITLE_MISMATCH")
    source = before["content"]
    # Preserve tags, entities and note anchors byte-for-byte. Apply all edits to the same snapshot.
    protected = list(re.finditer(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>|&[^;\s<]+;|\[note[^\]]*\]""", source, re.I))
    _require("[[note" not in source.lower(), "HAKO_COMPLEX_NOTE")
    spans = []
    for old, new in item["edits"]:
        start = source.find(old)
        _require(old and start >= 0 and source.find(old, start + 1) < 0 and not re.search(r"[<>&\[\]]", new),
                 "HAKO_AMBIGUOUS_EDIT")
        end = start + len(old)
        _require(not any(m.start() < end and start < m.end() for m in protected), "HAKO_PROTECTED_HTML")
        spans.append((start, end, new))
    pos = len(source)
    for start, end, new in sorted(spans, reverse=True):
        _require(end <= pos, "HAKO_OVERLAP")
        source = source[:start] + new + source[end:]
        pos = start
    anchors = re.compile(r"\[note[^\]]*\]", re.I)
    _require(anchors.findall(source) == anchors.findall(before["content"]) and "[[note" not in source.lower(),
             "HAKO_NOTE_DRIFT")
    _require(after["content"] == source and current in (before, after), "HAKO_REMOTE_DRIFT")
    return "NOOP" if current == after else "UPDATE"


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


def _get(request, site, path):
    response = request.get(site + path, max_redirects=0, max_retries=0, timeout=15000)
    if response.status == 429:
        raise HakoPublishError(c.EXIT_IO, "HAKO_RATE_LIMIT", "Retry-After: " + response.headers.get("retry-after", "unknown"))
    _require(response.status == 200 and response.url == site + path, "HAKO_HTTP_STOP")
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


def _inventory(request, site, series, book, category, owner):
    _require(re.fullmatch("[1-9][0-9]*", series) and re.fullmatch("[1-9][0-9]*", book)
             and category in ("convert", "translation", "original") and owner in ("self", "shared"), "HAKO_SCOPE")
    listing = _get(request, site, f"/action/series/index?type={category}&of={owner}")
    _require(f"/action/series/{series}/manage" in listing, "HAKO_NOT_LISTED")
    books = _read_order(request, site, "series", series, "book")
    _require(book in books, "HAKO_WRONG_BOOK")
    return books, _read_order(request, site, "book", book, "chapter")


def _editor(request, site, cid):
    _require(re.fullmatch("[1-9][0-9]*", cid), "HAKO_INVALID_ID")
    page = _get(request, site, f"/action/chapter/{cid}/edit")
    form = _HakoForm(page, site, "/action/chapter/update")
    row = {name: form.one(name) for name in ("chapter_id", "complete", "title", "content")}
    _require(row["chapter_id"] == cid, "HAKO_WRONG_ID")
    return row, form.one("_token")


def _digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def verify_bundle(folder: Path, digest: str) -> dict[str, Any]:
    """Verify an independently supplied digest before trusting any filenames."""
    def checked(name, expected):
        path = folder / name
        _require(path.is_file() and path.resolve() == folder.resolve() / name, "HAKO_BUNDLE_PATH")
        data = path.read_bytes()
        _require(hashlib.sha256(data).hexdigest() == expected, "HAKO_BUNDLE_SHA")
        return data
    doc = json.loads(checked("publish_bundle.json", digest))
    manifest = json.loads(checked("export_manifest.json", doc["export_manifest_sha256"]))
    _require(doc["adapter"] == "hako" and all(doc[k] == manifest[k] for k in ("novel_id", "batch_id", "note_mode"))
             and len(doc["chapters"]) == len(manifest["chapters"]) > 0, "HAKO_BUNDLE_SCOPE")
    seen = set()
    for row in doc["chapters"]:
        num = row["chapter_num"]
        _require(type(num) is int and num > 0 and num not in seen and row["file"] == f"ch_{num:04d}.txt", "HAKO_BUNDLE_PATH")
        checked(row["file"], row["sha256"])
        seen.add(num)
    return {"status": "OK", "verified": len(seen), "bundle_sha256": digest}


def _http_updates(request, packet, ledger, persist, apply):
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
    valid()
    _require(not any(x.get("pending") for x in ledger.get("admin_runs", {}).values()), "HAKO_UNKNOWN_SUBMIT")
    ledger_ids = [str(v["chapter_id"]) for v in ledger["chapters"].values() if v.get("chapter_id")]
    _require(len(ledger_ids) == len(set(ledger_ids)), "HAKO_DUPLICATE_LEDGER_ID")
    if apply:
        _require(not any(v.get("sync_status") == "unknown_submit" for v in ledger["chapters"].values()), "HAKO_UNKNOWN_SUBMIT")
    def membership():
        books, chapters = _inventory(request, site, series, book, packet["category"], "self")
        _require(_digest([books, chapters]) == packet["order_sha256"] and set(ids) <= set(chapters), "HAKO_ORDER_DRIFT")
    membership()
    for item in items:
        entry = ledger["chapters"].get(str(item["chapter_num"]), {})
        _require(str(entry.get("chapter_id")) == item["before"]["chapter_id"] and
                 str(entry.get("book_id", ledger.get("book_id"))) == book, "HAKO_UNMAPPED")
        plan_http_update(item, item["before"])
    results = []
    for item in items:
        cid = item["before"]["chapter_id"]
        entry = ledger["chapters"][str(item["chapter_num"])]
        current, token = _editor(request, site, cid)
        action = plan_http_update(item, current)
        after = item["after"]
        if apply and action == "UPDATE":
            if results and results[-1]["action"] == "NOOP":
                membership()
                current, token = _editor(request, site, cid)
                _require(plan_http_update(item, current) == "UPDATE", "HAKO_REMOTE_DRIFT")
            valid()
            entry.setdefault("remote_backups", {}).setdefault(_digest(current), current)
            entry.update(sync_status="unknown_submit", remote_before=current, intended_sha256=_digest(after))
            persist()
            response = request.post(site + "/action/chapter/update", max_redirects=0, max_retries=0,
                                    timeout=15000, form={**after, "_token": token, "reason": item["reason"]})
            if response.status == 429:
                raise HakoPublishError(c.EXIT_IO, "HAKO_RATE_LIMIT", "Retry-After: " + response.headers.get("retry-after", "unknown"))
            location = urllib.parse.urljoin(site, response.headers.get("location", ""))
            _require(response.status == 302 and location in (site + f"/action/series/{series}/manage",
                     site + f"/action/chapter/{cid}/edit"), "HAKO_UNKNOWN_SUBMIT")
            readback, _ = _editor(request, site, cid)
            _require(readback == after, "HAKO_READBACK_MISMATCH")
            membership()
            entry.update(sync_status="remote_verified", remote_sha256=_digest(readback), title=after["title"])
            persist()
            action = "UPDATED_READBACK_VERIFIED"
        results.append({"chapter_id": cid, "action": action, "before": _digest(current), "after": _digest(after)})
    if apply and results[-1]["action"] == "NOOP":
        membership()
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
    titles = [html.unescape(x) for x in re.findall(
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
        _require(job["title"] not in state["titles"].values(), "HAKO_DUPLICATE_BOOK")
    elif op == "rename-book":
        path, action = f"/action/book/{book}/edit", "/action/book/update"
        fields = dict(book_id=book, title=job["title"], download="")
    elif op in ("create", "batch"):
        batch = op == "batch"
        path = "/action/chapter/" + ("batch-create" if batch else "create") + "/book=" + book
        action = "/action/chapter/" + ("batch-store" if batch else "store")
        fields = dict(book_id=book)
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
            _require(not chapters[book] and job.get("title") == state["titles"][book], "HAKO_BOOK_NOT_EMPTY")
        else:
            _require(cid in chapters[book], "HAKO_WRONG_BOOK")
            before, _ = _admin_editor(request, site, cid)
        _require(not _topic_requests(request, site, sid, target, "t" if kind == "book" else "c"),
                 "HAKO_REQUEST_EXISTS")
        live = _read_order(request, site, "book", book, "chapter", allow_empty=True)
        _require(live == chapters[book], "HAKO_ORDER_DRIFT")
        path, action = f"/action/{kind}/{target}/delete", f"/action/{kind}/destroy"
        _require("openModal('" + site + path + "'" in page, "HAKO_DELETE_ROUTE")
        response = request.get(site + path, headers={"X-Requested-With": "XMLHttpRequest"},
                               max_redirects=0, max_retries=0, timeout=15000)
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
            for key in ("title", "content", "complete"):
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
            _require(form.one("title") == state["titles"][book] and form.fields.get("download") == [""],
                     "HAKO_BOOK_DRIFT")
        if op.startswith("order-"):
            _require(form.fields.get("order[]") == ids, "HAKO_ORDER_DRIFT")
        if op == "batch":
            _require(form.fields.get("chapters_file") == [""], "HAKO_BATCH_FIELD")
    return dict(action=action, fields=fields, before=before,
                batch_sha256=hashlib.sha256(upload).hexdigest() if upload else None), token, upload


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
    if response.status == 429:
        raise HakoPublishError(c.EXIT_IO, "HAKO_RATE_LIMIT", "Retry-After: " + response.headers.get("retry-after", "unknown"))
    if note:
        _require(response.status == 200 and response.json().get("status") == "success", "HAKO_UNKNOWN_SUBMIT")
        return str(response.json().get("note_id", ""))
    if response.status == 200 and job["op"] in ("batch", "delete", "delete-book"):
        _require(not re.search(r"""<form\b[^>]*action=["'][^"']*/login""", response.text(), re.I), "HAKO_AUTH")
        return ""
    loc = urllib.parse.urljoin(site, response.headers.get("location", ""))
    _require(response.status == 302 and loc.startswith(site + "/action/"), "HAKO_UNKNOWN_SUBMIT")
    return urllib.parse.urlsplit(loc).path


def _verify_admin(request, job, state, cid, plan, reply):
    site, op, sid = job["site"], job["op"], job["series"]
    book, fields, before = job.get("book"), plan["fields"], plan["before"]
    expected = json.loads(json.dumps(state))
    current, page = _admin_snapshot(request, job)
    chapters, titles = expected["chapters"], expected["titles"]
    created = []
    status = "VERIFIED"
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
            chapters[created[0]], titles[created[0]] = [], fields["title"]
            form = _HakoForm(_get(request, site, f"/action/book/{created[0]}/edit"), site, "/action/book/update")
            _require(form.one("book_id") == created[0] and form.one("title") == fields["title"], "HAKO_BOOK_DRIFT")
        else:
            match = re.fullmatch(r"/action/chapter/(\d+)/edit", reply)
            if match:
                _require(created == [match[1]], "HAKO_CREATION_UNPROVEN")
            else:
                _require(reply == f"/action/series/{sid}/manage" or (op == "batch" and not reply),
                         "HAKO_CREATION_UNPROVEN")
            for ident, row in zip(created, rows):
                observed, _ = _admin_editor(request, site, ident)
                editor = observed["row"]
                _require(not observed["notes"] and editor["title"] == row["title"]
                         and editor["complete"] == row.get("complete", "1"), "HAKO_CREATE_MISMATCH")
                if op == "batch":
                    parts = re.findall(r"<p>([^<>]*)</p>", editor["content"])
                    _require(not re.sub(r"<p>[^<>]*</p>", "", editor["content"]).strip()
                             and [html.unescape(p) for p in parts if p.strip()] ==
                             [line for line in row["text"].splitlines() if line.strip()], "HAKO_BATCH_MISMATCH")
                else:
                    _require(editor["content"] == row["content"], "HAKO_CREATE_MISMATCH")
    elif op == "rename-book":
        titles[book] = fields["title"]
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
        _require(_admin_editor(request, site, cid)[0] == wanted, "HAKO_READBACK_MISMATCH")
    _require(expected == current, "HAKO_ORDER_DRIFT")
    result = dict(status=status, id=cid or book, created=created)
    if status == "PENDING_REQUEST":
        result["comment_id"] = next(iter(hits))
    return current, page, result


def _finish_admin(ledger, run, job, cid, state, result):
    for entry in ledger["chapters"].values():
        if not cid or str(entry.get("chapter_id")) != cid:
            continue
        if job["op"] == "move":
            entry["book_id"] = job["destination"]
        elif job["op"] == "edit":
            if "title" in job:
                entry["title"] = job["title"]
            entry.pop("content_sha256", None)
            entry.pop("remote_sha256", None)
        elif job["op"] == "delete" and result["status"] in ("DELETED", "PENDING_REQUEST"):
            entry["sync_status"] = result["status"].lower()
    run["results"].append(result)
    run.update(state=state, pending=None)


def _manage(request, scope, args, site, ledger, persist, integrity):
    _require(not getattr(args, "confirm_unapplied", None) or args.reconcile, "HAKO_RECONCILE_ONLY")
    # Caller already checked the run against the resolved novel root. macOS aliases /var to /private/var.
    scope = scope.resolve()
    path = scope / "prepared.json"
    _require(path.resolve() == path.absolute(), "HAKO_PACKET_PATH")
    if args.apply:
        _, _, files = integrity.verify_egress_consent_for_files(scope, args.novel, "hako", [path])
        packet = json.loads(files[0][1])
        job = packet["request"]
    elif args.reconcile:
        raw = path.read_bytes()
        packet = json.loads(raw)
        job = packet["request"]
    else:
        source = scope / "request.json"
        _require(source.resolve() == source.absolute(), "HAKO_PACKET_PATH")
        job = json.loads(source.read_bytes())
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
        if getattr(args, "confirm_unapplied", None):
            _require(args.confirm_unapplied == run["sha256"], "HAKO_NO_MATCHING_INTENT")
            current, page = _admin_snapshot(request, job)
            _require(current == run["state"] and _admin_form(request, job, current, page, cid)[0] == plan,
                     "HAKO_REMOTE_DRIFT")
            run.update(closed_unapplied=pending, pending=None)
            persist()
            return dict(status="CLOSED_UNAPPLIED", operation=op, results=run["results"])
        reply = pending.get("reply", "")
        if op in ("create", "batch", "create-book", "note-create"):
            _require("reply" in pending, "HAKO_CREATION_UNPROVEN")
        state, _, result = _verify_admin(request, job, run["state"], cid, plan, reply)
        _finish_admin(ledger, run, job, cid, state, result)
        persist()
        return dict(status="RECONCILED", operation=op, results=run["results"])
    state, page = _admin_snapshot(request, job)
    runs = ledger.setdefault("admin_runs", {})
    _require(not any(x.get("pending") for x in runs.values()) and
             not any(x.get("sync_status") == "unknown_submit" for x in ledger["chapters"].values()), "HAKO_UNKNOWN_SUBMIT")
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
        return dict(status="DRY_RUN", operation=op, ids=targets, bytes=len(raw),
                    sha256=hashlib.sha256(raw).hexdigest(), requests=len(plans))
    digest = files[0][2]
    run = runs.setdefault(args.packet, dict(sha256=digest, results=[], state=packet["state"]))
    _require("closed_unapplied" not in run, "HAKO_SPENT")
    _require(run["sha256"] == digest and run["state"] == state and len(packet["plans"]) == len(targets),
             "HAKO_ORDER_DRIFT")
    results = run["results"]
    for index in range(len(results), len(targets)):
        cid = targets[index]
        plan, token, upload = _admin_form(request, job, state, page, cid)
        _require(plan == packet["plans"][index] and datetime.now(timezone.utc) < expires, "HAKO_REPLAN")
        run["pending"] = {"index": index, "before": plan["before"]}
        ledger["series_id"] = job["series"]
        persist()
        reply = _submit_admin(request, job, plan, token, upload)
        run["pending"]["reply"] = reply
        persist()
        state, page, result = _verify_admin(request, job, state, cid, plan, reply)
        _finish_admin(ledger, run, job, cid, state, result)
        persist()
    return dict(status="OK", operation=op, results=results)


def _run_http(workspace, args):
    cfg = load_hako_config(workspace)
    site = validate_hako_base_url(args.site or cfg["base_url"])
    profile = Path(cfg["browser_profile_dir"])
    _require(profile.is_dir() and site.startswith("https://"), "HAKO_PROFILE")
    require_playwright_or_fail()
    with importlib.import_module("playwright.sync_api").sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(profile), headless=True)
        try:
            if args.subcommand == "inspect":
                books, ids = _inventory(ctx.request, site, args.series, args.book, args.category, args.owner)
                rows = []
                for cid in args.id:
                    _require(cid in ids, "HAKO_WRONG_BOOK")
                    row, _ = _editor(ctx.request, site, cid)
                    rows.append({"id": cid, "sha256": _digest(row), "complete": row["complete"]})
                return {"status": "OK", "books": books, "ids": ids, "order_sha256": _digest([books, ids]), "editors": rows}
            nd = c.get_novel_dir(workspace, args.novel)
            if args.subcommand == "manage":
                from core.workflow.helpers import integrity
                _require(re.fullmatch("[A-Za-z0-9_-]+", args.packet), "HAKO_PACKET_SCOPE")
                scope = nd / "staging" / args.packet
                _require(scope.resolve() == nd.resolve() / "staging" / args.packet, "HAKO_PACKET_PATH")
                with c.novel_commit_lock(nd, op="hako", recover=False):
                    admin = load_hako_ledger(nd, novel_id=args.novel, base_url=site)
                    return _manage(ctx.request, scope, args, site, admin,
                                   lambda: save_hako_ledger(nd, admin), integrity)
            _require(re.fullmatch("[A-Za-z0-9_-]+", args.packet) and not args.chapters and not args.allow_title_change,
                     "HAKO_PACKET_SCOPE")
            scope = nd / "staging" / args.packet
            _require(scope.resolve() == nd.resolve() / "staging" / args.packet, "HAKO_PACKET_PATH")
            path = scope / "update.json"
            _require(path.resolve() == path.absolute() and path.is_file(), "HAKO_PACKET_PATH")
            from core.workflow.helpers import integrity
            if args.apply:
                _, _, verified = integrity.verify_egress_consent_for_files(scope, args.novel, "hako", [path])
                raw = verified[0][1]
            else:
                raw = path.read_bytes()
            packet = json.loads(raw)
            _require(packet["site"] == site and packet["novel"] == args.novel and packet["batch"] == args.batch,
                     "HAKO_PACKET_SCOPE")
            def run():
                ledger = load_hako_ledger(nd, novel_id=args.novel, base_url=site)
                _require(ledger["novel_id"] == args.novel, "HAKO_LEDGER_SCOPE")
                return _http_updates(ctx.request, packet, ledger, lambda: save_hako_ledger(nd, ledger), args.apply)
            if not args.apply:
                return run()
            with c.novel_commit_lock(nd, op="hako", recover=False):
                return run()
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
    inspect.add_argument("--series", required=True)
    inspect.add_argument("--book", required=True)
    inspect.add_argument("--category", choices=("convert", "translation", "original"), required=True)
    inspect.add_argument("--owner", choices=("self", "shared"), default="self")
    inspect.add_argument("--id", action="append", default=[])
    inspect.add_argument("--site")
    verify = sub.add_parser("verify-bundle")
    verify.add_argument("--folder", required=True, type=Path)
    verify.add_argument("--sha256", required=True)
    manage = sub.add_parser("manage", help="Preview or apply a private Hako chapter, book or note request")
    manage.add_argument("--novel", required=True)
    manage.add_argument("--packet", required=True, help="Run folder containing request.json")
    manage.add_argument("--site")
    mode = manage.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--reconcile", action="store_true", help="Verify an uncertain result without another POST")
    manage.add_argument("--confirm-unapplied", metavar="SHA256",
                        help="With --reconcile only, close a verified unchanged run after owner review")
    for command in (inspect, verify, manage):
        command.add_argument("--workspace", default=argparse.SUPPRESS)
        command.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    sp_sync = sub.add_parser("sync")
    sp_sync.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_sync.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_sync.add_argument("--novel", required=True)
    sp_sync.add_argument("--batch", required=True)
    sp_sync.add_argument("--chapters", default=None)
    sp_sync.add_argument("--allow-title-change", action="store_true")
    sp_sync.add_argument("--max-note-chars", type=int, default=None)
    sp_sync.add_argument("--site")
    sp_sync.add_argument("--packet", help="Approved operation directory under novel staging")
    sp_sync.add_argument("--apply", action="store_true", help="Apply exact scoped HTTP update packet with Group D consent")
    sp_sync.add_argument("--canary-confirmed", action="store_true", help="Legacy flag only. Does not authorize writing.")

    sp_bun = sub.add_parser("export-bundle")
    sp_bun.add_argument("--workspace", default=argparse.SUPPRESS)
    sp_bun.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sp_bun.add_argument("--novel", required=True)
    sp_bun.add_argument("--batch", required=True)
    sp_bun.add_argument("--chapters", default=None)
    sp_bun.add_argument("--out-dir", required=True)
    sp_bun.add_argument("--note-mode", choices=["keep", "endnotes", "strip"], default="keep")

    sp_del = sub.add_parser("plan-delete")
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

    if args.subcommand == "verify-bundle":
        return c.EXIT_OK, verify_bundle(args.folder, args.sha256), as_json
    if args.subcommand in ("inspect", "manage") or (args.subcommand == "sync" and args.packet):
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
        chapters = _load_chapters_from_reader(workspace, novel_id, batch_id, args.chapters)
        out_dir = Path(args.out_dir).resolve()
        _res = export_publish_bundle(
            workspace,
            novel_id=novel_id,
            batch_id=batch_id,
            chapters=chapters,
            out_dir=out_dir,
            note_mode=args.note_mode,
        )
        return c.EXIT_OK, _res, as_json

    if args.subcommand == "plan-delete":
        novel_id = args.novel
        novel_dir = c.get_novel_dir(workspace, novel_id)
        cfg = load_hako_config(workspace)
        ledger = load_hako_ledger(novel_dir, novel_id=novel_id, base_url=cfg["base_url"])
        chs = c.parse_chapter_selection(args.chapters)
        _check_delete_scope(ledger, novel_id, cfg["base_url"])
        targets = []
        for ch_num in chs:
            entry = (ledger.get("chapters") or {}).get(str(ch_num)) or {}
            targets.append(
                {
                    "chapter_num": ch_num,
                    "chapter_id": entry.get("chapter_id") or "",
                    "title": entry.get("title") or f"Chương {ch_num}",
                    "url": entry.get("url") or f"{cfg['base_url']}/truyen/0/c{entry.get('chapter_id') or 0}",
                    "published_at": entry.get("published_at"),
                }
            )
        plan = adapter.plan_delete(
            targets,
            volume_total_chapters=args.volume_total_chapters,
            volume_url=args.volume_url,
            reason=args.reason,
            base_url=cfg["base_url"],
        )
        return c.EXIT_OK, {"status": "OK", "operation": "publish.hako.plan-delete", **plan.to_dict(),
                "native": chapter_delete_preview(targets, plan, args.reason)}, as_json

    if args.subcommand == "sync":
        novel_id = args.novel
        batch_id = args.batch
        if not args.apply:
            chapters = _load_chapters_from_reader(workspace, novel_id, batch_id, args.chapters)
            plan = adapter.plan_sync(
                workspace,
                novel_id=novel_id,
                chapters=chapters,
                allow_title_change=bool(args.allow_title_change),
                max_note_chars=args.max_note_chars,
            )
            return c.EXIT_OK, {"status": "DRY_RUN", "operation": "publish.hako.sync", **plan.to_dict()}, as_json
        _require(False, "HAKO_EXACT_PACKET_REQUIRED")

    raise HakoPublishError(c.EXIT_USAGE, "UNKNOWN_SUBCOMMAND", f"Unknown publish subcommand: {args.subcommand}")


def main(argv: list[str] | None = None) -> int:
    return c.run_cli_main(_dispatch, argv)


if __name__ == "__main__":
    sys.exit(main())

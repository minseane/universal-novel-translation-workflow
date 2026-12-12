"""Abstract base contract for pluggable UNTW publisher adapters (clean-room AGPL-3.0-only)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class NoteDiffPlan:
    chapter_num: int
    preserved: list[dict[str, Any]] = field(default_factory=list)
    moved: list[dict[str, Any]] = field(default_factory=list)
    edited: list[dict[str, Any]] = field(default_factory=list)
    added: list[dict[str, Any]] = field(default_factory=list)
    deleted: list[dict[str, Any]] = field(default_factory=list)
    orphan_created_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "chapter_num": self.chapter_num,
            "preserved": self.preserved,
            "moved": self.moved,
            "edited": self.edited,
            "added": self.added,
            "deleted": self.deleted,
            "orphan_created_count": self.orphan_created_count,
            "create_count": len(self.added),
            "reuse_count": len(self.preserved) + len(self.moved) + len(self.edited),
        }


@dataclass(frozen=True)
class SyncPlan:
    adapter_name: str
    novel_id: str
    base_url: str
    dry_run: bool
    operations: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter_name,
            "novel_id": self.novel_id,
            "base_url": self.base_url,
            "dry_run": self.dry_run,
            "operation_count": len(self.operations),
            "operations": self.operations,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class DeletePlan:
    adapter_name: str
    action: str
    comment_count: int
    deletes_whole_volume: bool
    target_chapters: list[int]
    comments: list[dict[str, Any]] = field(default_factory=list)
    direct_delete_targets: list[dict[str, Any]] = field(default_factory=list)
    result_state_on_apply: str = "deleted"

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": self.adapter_name,
            "action": self.action,
            "comment_count": self.comment_count,
            "deletes_whole_volume": self.deletes_whole_volume,
            "target_chapters": self.target_chapters,
            "comments": self.comments,
            "direct_delete_targets": self.direct_delete_targets,
            "result_state_on_apply": self.result_state_on_apply,
        }


class PublisherAdapter(ABC):
    """Base interface implemented by site-specific publishing adapters."""

    adapter_name: str = "base"

    @abstractmethod
    def doctor(self, workspace: Path) -> dict[str, Any]:
        """Inspect optional runtime dependencies and config health without network writes."""

    @abstractmethod
    def plan_sync(
        self,
        workspace: Path,
        *,
        novel_id: str,
        chapters: list[dict[str, Any]],
        allow_title_change: bool = False,
        max_note_chars: int | None = None,
    ) -> SyncPlan:
        """Compute deterministic dry-run publish/update plan against local ledger."""

    @abstractmethod
    def plan_delete(
        self,
        targets: list[dict[str, Any]],
        *,
        volume_total_chapters: int | None = None,
        volume_url: str | None = None,
        reason: str = "",
    ) -> DeletePlan:
        """Compute policy-compliant delete plan (direct vs consolidated mod request)."""

"""Abstract base interface for pluggable novel crawlers (clean-room AGPL-3.0-only, stdlib only)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CrawlChapter:
    chapter_id: str
    global_index: int
    volume_id: str
    title: str
    url: str
    restricted: bool = False


@dataclass(frozen=True)
class CrawlVolume:
    index: int
    volume_id: str
    title: str
    chapters: list[CrawlChapter] = field(default_factory=list)


@dataclass
class CrawlPlan:
    source: str
    base_url: str
    series_section: str
    series_id: str
    series_url: str
    title: str
    author: str
    volumes: list[CrawlVolume] = field(default_factory=list)

    @property
    def total_chapters(self) -> int:
        return sum(len(v.chapters) for v in self.volumes)

    def all_chapters(self) -> list[CrawlChapter]:
        out: list[CrawlChapter] = []
        for v in self.volumes:
            out.extend(v.chapters)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "base_url": self.base_url,
            "series_section": self.series_section,
            "series_id": self.series_id,
            "series_url": self.series_url,
            "title": self.title,
            "author": self.author,
            "volume_count": len(self.volumes),
            "total_chapters": self.total_chapters,
            "volumes": [
                {
                    "index": v.index,
                    "volume_id": v.volume_id,
                    "title": v.title,
                    "chapter_count": len(v.chapters),
                    "chapter_ids": [c.chapter_id for c in v.chapters],
                }
                for v in self.volumes
            ],
        }


class CrawlerAdapter(ABC):
    """Runtime-agnostic crawler adapter interface."""

    source_name: str = "generic"

    @abstractmethod
    def normalize_series_url(self, raw_url: str, *, base_url: str | None = None) -> tuple[str, str, str, str]:
        """Validate host allowlist (anti-SSRF) and return (base_url, section, series_id, canonical_url)."""

    @abstractmethod
    def parse_toc_html(self, html_text: str, *, series_url: str) -> CrawlPlan:
        """Parse series TOC HTML into a structured CrawlPlan."""

    @abstractmethod
    def parse_chapter_html(self, html_text: str) -> dict[str, Any]:
        """Parse chapter HTML into canonical plain/inline-note text, title, notes, and image URLs."""

"""Clean-Room Hako Novel Crawler / Pull Adapter (UNTW).

100% clean-room Python 3.11-3.15 stdlib (AGPL-3.0-only, dependencies = []).
- Supports 3 mirrors with failover: ln.hako.vn, docln.net, docln.sbs (strict host allowlist anti-SSRF).
- Supports all 3 URL sections: /truyen/, /ai-dich/, /sang-tac/.
- Verified P2a DOM parsing:
  - TOC: <section class="volume-list"> volumes & /c<id>-... links.
  - Body: #chapter-content / #chapter-c-protected.
  - Skips hidden <p style="display: none"> title trap.
  - Filters translation-group banners (/chapter-banners/, d-none d-md-block, d-md-none).
  - Decodes verified 2-node footnote pair (<span data-note-id="note<ID>"> + adjacent
    <a class="inline-print none" href="#note<ID>">[note]</a> + <div id="note<ID>"><span class="note-content">)
    into EXACTLY ONE canonical [[note: ...]] marker (zero duplicates, zero stray '[note]').
- Public HTML via urllib only. Stop at protected content, authentication or CAPTCHA.
- Crash-safe atomic crawl_state.json resume, offline --rebuild (TXT/MD/EPUB 3), --for-adoption (hako_ledger_seed.json).
"""

from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable

from core.workflow.crawlers.base import CrawlChapter, CrawlPlan, CrawlVolume, CrawlerAdapter
from core.workflow.helpers import _common as c
from core.workflow.helpers import export as exp_mod
from core.workflow.helpers import inline_notes

ALLOWED_HAKO_HOSTS: frozenset[str] = frozenset({"ln.hako.vn", "docln.net", "docln.sbs"})
DEFAULT_HAKO_MIRRORS: tuple[str, ...] = ("https://docln.sbs", "https://docln.net", "https://ln.hako.vn")
ALLOWED_HAKO_SECTIONS: frozenset[str] = frozenset({"truyen", "ai-dich", "sang-tac"})

_SERIES_PATH_RE = re.compile(r"^/(truyen|ai-dich|sang-tac)/(\d+)(?:-[^/?#]+)?/?$")
_VOL_ID_RE = re.compile(r"(?:/|#|\b)t(\d+)(?:-|$)")
_CHAP_ID_RE = re.compile(r"/c(\d+)(?:-|$)")
_DISPLAY_NONE_RE = re.compile(r"display\s*:\s*none\b", re.IGNORECASE)
_BANNER_CLASSES = frozenset({"d-none", "d-md-block", "d-md-none"})
_VOID_HTML_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)


class HakoCrawlError(c.UNTWError):
    """Structured error raised by Hako crawler operations."""


def get_os_hako_profile_dir(app_slug: str = "untw") -> Path:
    """Return a local browser profile directory strictly OUTSIDE synced Google Drive workspaces."""
    def _safe_home() -> Path:
        try:
            return Path.home()
        except RuntimeError:
            return Path(tempfile.gettempdir())

    if os.name == "nt":
        env_base = os.environ.get("LOCALAPPDATA")
        base = Path(env_base) if env_base else (_safe_home() / "AppData" / "Local")
    else:
        env_base = os.environ.get("XDG_STATE_HOME")
        base = Path(env_base) if env_base else (_safe_home() / ".local" / "state")
    return base / f"{app_slug}_hako_browser_profile"


def normalize_hako_url(raw_url: str, *, base_url: str | None = None) -> tuple[str, str, str, str]:
    """Validate Hako mirror host allowlist (anti-SSRF) and normalize URL onto configured base_url."""
    parsed = urllib.parse.urlparse(str(raw_url or "").strip())
    if parsed.scheme not in {"http", "https"}:
        raise HakoCrawlError(c.EXIT_USAGE, "HAKO_INVALID_URL_SCHEME", f"Unsupported URL scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HAKO_HOSTS:
        raise HakoCrawlError(
            c.EXIT_CONFLICT,
            "HAKO_HOST_NOT_ALLOWED",
            f"Host {host!r} rejected by SSRF allowlist; allowed: {sorted(ALLOWED_HAKO_HOSTS)}.",
        )
    m = _SERIES_PATH_RE.match(parsed.path.rstrip("/") + "/")
    if not m:
        raise HakoCrawlError(
            c.EXIT_USAGE,
            "HAKO_INVALID_SERIES_URL",
            f"URL path {parsed.path!r} does not match /(truyen|ai-dich|sang-tac)/<id>-<slug>.",
        )
    section, series_id = m.group(1), m.group(2)
    if base_url:
        bp = urllib.parse.urlparse(base_url.strip())
        bhost = (bp.hostname or "").lower()
        if bp.scheme not in {"http", "https"} or bhost not in ALLOWED_HAKO_HOSTS:
            raise HakoCrawlError(c.EXIT_CONFLICT, "HAKO_HOST_NOT_ALLOWED", f"Configured base_url host {bhost!r} not in allowlist.")
        norm_base = f"{bp.scheme}://{bhost}"
    else:
        norm_base = f"https://{host}"
    clean_path = parsed.path.rstrip("/")
    return norm_base, section, series_id, f"{norm_base}{clean_path}"


def normalize_hako_chapter_url(raw_url: str, *, base_url: str) -> str:
    """Resolve and allowlist-check a chapter link against configured base_url."""
    joined = urllib.parse.urljoin(base_url.rstrip("/") + "/", str(raw_url or "").strip())
    parsed = urllib.parse.urlparse(joined)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in ALLOWED_HAKO_HOSTS:
        raise HakoCrawlError(c.EXIT_CONFLICT, "HAKO_HOST_NOT_ALLOWED", f"Chapter URL host {host!r} rejected.")
    bp = urllib.parse.urlparse(base_url)
    return f"{bp.scheme}://{(bp.hostname or host).lower()}{parsed.path}"


class _HakoTocParser(HTMLParser):
    """Stdlib HTMLParser for Hako series TOC (<section class='volume-list'>)."""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.series_title = ""
        self.author = ""
        self._in_title_h = False
        self._in_series_name = False
        self._in_author_info = False
        self._in_vol_section = False
        self._vol_depth = 0
        self._in_vol_title = False
        self._vol_title_buf: list[str] = []
        self._cur_vol_id = ""
        self._cur_vol_chapters: list[CrawlChapter] = []
        self._in_chap_a = False
        self._cur_chap_href = ""
        self._cur_chap_buf: list[str] = []
        self._global_idx = 0
        self.volumes: list[CrawlVolume] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = dict(attrs)
        cls_set = set((amap.get("class") or "").split())
        if tag == "span" and "series-name" in cls_set:
            self._in_series_name = True
        elif tag == "title" and not self.series_title:
            self._in_title_h = True
        elif tag == "a" and "/tac-gia/" in (amap.get("href") or ""):
            self._in_author_info = True

        if tag == "section" and "volume-list" in cls_set:
            self._in_vol_section = True
            self._vol_depth = 1
            self._vol_title_buf = []
            self._cur_vol_id = str(amap.get("id") or "").lstrip("t")
            self._cur_vol_chapters = []
            return
        if self._in_vol_section:
            self._vol_depth += 1
            if "sect-title" in cls_set:
                self._in_vol_title = True
            if tag == "a":
                href = amap.get("href") or ""
                if _CHAP_ID_RE.search(href):
                    self._in_chap_a = True
                    self._cur_chap_href = href
                    self._cur_chap_buf = []
                elif not self._cur_vol_id:
                    mv = _VOL_ID_RE.search(href)
                    if mv:
                        self._cur_vol_id = mv.group(1)

    def handle_endtag(self, tag: str) -> None:
        if tag == "span" and self._in_series_name:
            self._in_series_name = False
        elif tag == "title" and self._in_title_h:
            self._in_title_h = False
        elif tag == "a" and self._in_author_info:
            self._in_author_info = False

        if self._in_vol_section:
            if tag == "a" and self._in_chap_a:
                self._in_chap_a = False
                title = " ".join("".join(self._cur_chap_buf).split()).strip()
                mc = _CHAP_ID_RE.search(self._cur_chap_href)
                if mc and title:
                    self._global_idx += 1
                    full_url = normalize_hako_chapter_url(self._cur_chap_href, base_url=self.base_url)
                    self._cur_vol_chapters.append(
                        CrawlChapter(
                            chapter_id=mc.group(1),
                            global_index=self._global_idx,
                            volume_id=self._cur_vol_id or f"vol_{len(self.volumes) + 1}",
                            title=title,
                            url=full_url,
                        )
                    )
            if self._in_vol_title and tag in {"span", "header", "a", "div"}:
                self._in_vol_title = False
            self._vol_depth -= 1
            if self._vol_depth <= 0:
                self._in_vol_section = False
                v_title = " ".join("".join(self._vol_title_buf).split()).strip() or f"Volume {len(self.volumes) + 1}"
                vid = self._cur_vol_id or f"vol_{len(self.volumes) + 1}"
                fixed_chs = [
                    CrawlChapter(c.chapter_id, c.global_index, vid, c.title, c.url, c.restricted)
                    for c in self._cur_vol_chapters
                ]
                self.volumes.append(CrawlVolume(index=len(self.volumes) + 1, volume_id=vid, title=v_title, chapters=fixed_chs))

    def handle_data(self, data: str) -> None:
        if self._in_series_name:
            self.series_title += data
        elif self._in_title_h and not self.series_title:
            self.series_title += data
        elif self._in_author_info:
            self.author += data
        if self._in_vol_title:
            self._vol_title_buf.append(data)
        if self._in_chap_a:
            self._cur_chap_buf.append(data)


class _HakoChapterParser(HTMLParser):
    """Stdlib HTMLParser for Hako public/authenticated chapter HTML (verified against P2a receipt)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.paragraphs: list[str] = []
        self.images: list[str] = []
        self.note_bodies: dict[str, str] = {}

        self._in_h4_title = False
        self._in_content = False
        self._content_depth = 0
        self._in_p = False
        self._skip_hidden_p = False
        self._skip_banner_depth = 0
        self._skip_print_fallback_depth = 0
        self._p_buf: list[str] = []
        self._last_emitted_note_id: str | None = None

        self._cur_note_div_id: str | None = None
        self._note_div_depth = 0
        self._in_note_content = False
        self._note_content_depth = 0
        self._note_text_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        amap = dict(attrs)
        el_id = str(amap.get("id") or "")
        cls_set = set((amap.get("class") or "").split())
        style_s = str(amap.get("style") or "")

        if tag in {"h4", "h2"} and "title-item" in cls_set and not self.title:
            self._in_h4_title = True

        # Capture footnote definition containers <div id="note123"><span class="note-content">...</span></div>
        if tag == "div" and re.fullmatch(r"note\d+", el_id):
            self._cur_note_div_id = el_id
            self._note_div_depth = 1
            return
        if self._cur_note_div_id is not None:
            is_void = tag in _VOID_HTML_TAGS
            if not is_void:
                self._note_div_depth += 1
            if "note-content" in cls_set or "note-content_real" in cls_set:
                if not self._in_note_content:
                    self._in_note_content = True
                    self._note_content_depth = 1
                    self._note_text_buf = []
                elif not is_void:
                    self._note_content_depth += 1
            elif self._in_note_content:
                if tag == "br":
                    self._note_text_buf.append(" ")
                elif not is_void:
                    self._note_content_depth += 1
            return

        if tag == "div" and el_id == "chapter-c-protected" and any(k in amap for k in ("data-s", "data-k", "data-c")):
            raise HakoCrawlError(c.EXIT_IO, "HAKO_PROTECTED_CHAPTER",
                                 "Protected chapter. Stop public download. For your own series, use signed-in publish inspect --with-content.")
        if not self._in_content and tag == "div" and el_id in {"chapter-content", "chapter-c-protected"}:
            self._in_content = True
            self._content_depth = 1
            return

        if not self._in_content:
            return
        is_void = tag in _VOID_HTML_TAGS
        if not is_void:
            self._content_depth += 1

        if self._skip_banner_depth > 0:
            if not is_void:
                self._skip_banner_depth += 1
            return
        if self._skip_print_fallback_depth > 0:
            if not is_void:
                self._skip_print_fallback_depth += 1
            return

        # Filter banner containers (d-none d-md-block / d-md-none)
        if not is_void and cls_set & _BANNER_CLASSES and ("d-md-block" in cls_set or "d-md-none" in cls_set):
            self._skip_banner_depth = 1
            return

        if tag == "img":
            src = (amap.get("data-src") or amap.get("src") or "").strip()
            if src and "/chapter-banners/" not in src:
                self.images.append(src)
            return

        if tag == "p":
            if _DISPLAY_NONE_RE.search(style_s):
                self._skip_hidden_p = True
                return
            self._in_p = True
            self._p_buf = []
            self._last_emitted_note_id = None
            return

        if not self._in_p or self._skip_hidden_p:
            return

        # Verified P2a 2-node footnote pair:
        # 1) <span ... data-note-id="note<ID>" ...>  -> emit placeholder token __HAKO_NOTE_<ID>__
        # 2) <a class="inline-print none" href="#note<ID>">[note]</a> -> suppress duplicate!
        if tag == "span" and amap.get("data-note-id"):
            nid = str(amap["data-note-id"]).strip()
            if re.fullmatch(r"note\d+", nid):
                self._p_buf.append(f"__HAKO_NOTE_TOKEN__{nid}__")
                self._last_emitted_note_id = nid
                return
        if tag == "a" and ("inline-print" in cls_set or (amap.get("href") or "").startswith("#note")):
            href_nid = (amap.get("href") or "").lstrip("#")
            if self._last_emitted_note_id and href_nid == self._last_emitted_note_id:
                self._skip_print_fallback_depth = 1
                return
            if re.fullmatch(r"note\d+", href_nid) and "inline-print" in cls_set:
                self._p_buf.append(f"__HAKO_NOTE_TOKEN__{href_nid}__")
                self._skip_print_fallback_depth = 1
                return
        if tag == "br":
            self._p_buf.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID_HTML_TAGS:
            return
        if self._in_h4_title and tag in {"h4", "h2"}:
            self._in_h4_title = False

        if self._cur_note_div_id is not None:
            if self._in_note_content:
                self._note_content_depth -= 1
                if self._note_content_depth <= 0:
                    self._in_note_content = False
                    body = " ".join("".join(self._note_text_buf).split()).strip()
                    if body:
                        self.note_bodies[self._cur_note_div_id] = body
            self._note_div_depth -= 1
            if self._note_div_depth <= 0:
                self._cur_note_div_id = None
            return

        if not self._in_content:
            return

        if self._skip_print_fallback_depth > 0:
            self._skip_print_fallback_depth -= 1
            self._content_depth -= 1
            return
        if self._skip_banner_depth > 0:
            self._skip_banner_depth -= 1
            self._content_depth -= 1
            return

        if tag == "p":
            if self._skip_hidden_p:
                self._skip_hidden_p = False
            elif self._in_p:
                self._in_p = False
                para = "".join(self._p_buf).strip()
                if para:
                    self.paragraphs.append(para)
        self._content_depth -= 1
        if self._content_depth <= 0:
            self._in_content = False

    def handle_data(self, data: str) -> None:
        if self._in_h4_title:
            self.title += data
        if self._in_note_content:
            self._note_text_buf.append(data)
            return
        if self._in_content and self._in_p and not self._skip_hidden_p and self._skip_banner_depth == 0 and self._skip_print_fallback_depth == 0:
            self._p_buf.append(data)


class HakoCrawlerAdapter(CrawlerAdapter):
    """Clean-room Hako crawler adapter with mirror failover and atomic resume."""

    source_name = "hako"

    def normalize_series_url(self, raw_url: str, *, base_url: str | None = None) -> tuple[str, str, str, str]:
        return normalize_hako_url(raw_url, base_url=base_url)

    def parse_toc_html(self, html_text: str, *, series_url: str) -> CrawlPlan:
        base_url, section, series_id, canon_url = self.normalize_series_url(series_url)
        parser = _HakoTocParser(base_url)
        parser.feed(html_text)
        title = " ".join(parser.series_title.split()).strip() or f"Series {series_id}"
        author = " ".join(parser.author.split()).strip()
        return CrawlPlan(
            source="hako",
            base_url=base_url,
            series_section=section,
            series_id=series_id,
            series_url=canon_url,
            title=title,
            author=author,
            volumes=parser.volumes,
        )

    def parse_chapter_html(self, html_text: str) -> dict[str, Any]:
        parser = _HakoChapterParser()
        parser.feed(html_text)
        token_re = re.compile(r"__HAKO_NOTE_TOKEN__(note\d+)__")
        resolved_paras: list[str] = []
        notes_out: list[dict[str, Any]] = []
        for para in parser.paragraphs:
            def _sub_note(m: re.Match[str]) -> str:
                nid = m.group(1)
                ntxt = parser.note_bodies.get(nid, "").strip()
                if not ntxt:
                    return ""
                safe_ntxt = ntxt.replace("]]", r"\]\]")
                notes_out.append(
                    {
                        "remote_note_id": nid.removeprefix("note"),
                        "text": ntxt,
                        "note_sha256": hashlib.sha256(ntxt.encode("utf-8")).hexdigest(),
                    }
                )
                return f"[[note: {safe_ntxt}]]"

            resolved_paras.append(token_re.sub(_sub_note, para))
        body_text = "\n\n".join(p for p in resolved_paras if p.strip())
        title = " ".join(parser.title.split()).strip()
        return {
            "title": title,
            "paragraphs": resolved_paras,
            "body_text": body_text,
            "notes": notes_out,
            "images": parser.images,
            "content_sha256": hashlib.sha256(body_text.encode("utf-8")).hexdigest(),
        }


def _retry_seconds(value):
    from email.utils import parsedate_to_datetime
    import math
    value = str(value or "").strip()
    try:
        if re.fullmatch(r"[0-9]+",value):
            seconds = int(value)
        else:
            dt = parsedate_to_datetime(value)
            if dt.tzinfo is None:
                return None
            seconds = math.ceil(dt.timestamp() - time.time())
        return seconds if 0 <= seconds <= 120 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _chapter_delay(mode, limits):
    if limits.get("remaining")==0:
        delay = limits.get("reset_delay")
        if delay is None:
            raise HakoCrawlError(c.EXIT_IO,"HAKO_RATE_LIMIT","Quota exhausted. Wait for reset.")
    else:
        delay = 0
    slow = mode=="slow" or mode=="adaptive" and (limits.get("retried") or limits.get("remaining",6)<=5)
    return max(delay,random.uniform(2.5,4.5) if slow else random.uniform(0.8,1.5))


def fetch_html_with_mirror_failover(
    url: str,
    *,
    mirrors: tuple[str, ...] = DEFAULT_HAKO_MIRRORS,
    timeout: float = 20.0,
    fetcher: Callable[[str, float], tuple[int, str]] | None = None,
    limits: dict | None = None,
) -> tuple[str, str]:
    """Fetch Hako page politely via stdlib urllib with 3-mirror failover on 5xx/network errors."""
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HAKO_HOSTS:
        raise HakoCrawlError(c.EXIT_CONFLICT, "HAKO_HOST_NOT_ALLOWED", f"Host {host!r} rejected.")
    ordered_bases = [f"https://{host}"] + [m for m in mirrors if urllib.parse.urlparse(m).hostname != host]

    class _AllowlistedRedirectHandler(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None:
            rp = urllib.parse.urlparse(newurl)
            rhost = (rp.hostname or "").lower()
            if rp.scheme not in {"http", "https"} or rhost not in ALLOWED_HAKO_HOSTS:
                raise HakoCrawlError(
                    c.EXIT_CONFLICT,
                    "HAKO_REDIRECT_HOST_NOT_ALLOWED",
                    f"Redirect to disallowed host {rhost!r} blocked by SSRF allowlist.",
                )
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    def _default_fetch(target_url: str, t_out: float):
        tp = urllib.parse.urlparse(target_url)
        if tp.scheme not in {"http", "https"} or (tp.hostname or "").lower() not in ALLOWED_HAKO_HOSTS:
            raise HakoCrawlError(c.EXIT_CONFLICT, "HAKO_HOST_NOT_ALLOWED", f"Host {(tp.hostname or '').lower()!r} rejected.")
        opener = urllib.request.build_opener(_AllowlistedRedirectHandler())
        req = urllib.request.Request(
            target_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; UNTW-HakoCrawler/1.5; +AGPL-3.0)"},
        )
        with opener.open(req, timeout=t_out) as resp:
            return int(getattr(resp,"status",200)), resp.read().decode("utf-8",errors="replace"), resp.headers

    fn = fetcher or _default_fetch
    last_err = ""
    for base in ordered_bases:
        cand = f"{base.rstrip('/')}{parsed.path}"
        if parsed.query:
            cand += f"?{parsed.query}"
        if urllib.parse.urlsplit(base).netloc not in ALLOWED_HAKO_HOSTS or not base.startswith("https://"):
            raise HakoCrawlError(c.EXIT_CONFLICT, "HAKO_HOST_NOT_ALLOWED", "Invalid Hako mirror.")
        for attempt in range(2):
            try:
                status, body, *extra = fn(cand, timeout)
                headers = extra[0] if extra else {}
            except urllib.error.HTTPError as exc:
                headers = exc.headers or {}
                status, body = exc.code, exc.read(65536).decode("utf-8",errors="replace") if exc.fp else ""
            except (TimeoutError, ConnectionError, urllib.error.URLError) as exc:
                if attempt:
                    raise HakoCrawlError(c.EXIT_IO,"HAKO_FETCH_STOP","Retry failed") from exc
                status = type(exc).__name__
                break
            except HakoCrawlError:
                raise
            except Exception as exc:
                raise HakoCrawlError(c.EXIT_IO,"HAKO_FETCH_STOP",type(exc).__name__) from exc
            if (re.search(r"<title[^>]*>\s*Just a moment\b", body, re.I)
                    and "/cdn-cgi/challenge-platform/" in body) or re.search(
                        r"""<form\b[^>]*action\s*=\s*["'][^"']*/login(?:[/?#][^"']*)?["']""", body, re.I):
                raise HakoCrawlError(c.EXIT_IO, "HAKO_HTTP_STOP", "Verification required. Stop without mirror retry.")
            headers = {k.lower():str(v).strip() for k,v in headers.items()}
            wait = _retry_seconds(headers.get("retry-after"))
            if status == 429:
                if attempt or wait is None:
                    raise HakoCrawlError(c.EXIT_IO,"HAKO_RATE_LIMIT","HTTP 429: stop without mirror retry.")
                time.sleep(wait)
                continue
            if status == 200 and body.strip():
                if limits is not None:
                    limits.clear()
                    remaining = headers.get("x-ratelimit-remaining","")
                    if re.fullmatch(r"[0-9]{1,12}",remaining):
                        limits["remaining"] = int(remaining)
                    if wait is None and limits.get("remaining")==0:
                        reset = headers.get("x-ratelimit-reset","")
                        if re.fullmatch(r"[0-9]{1,12}",reset):
                            wait = _retry_seconds(str(int(reset)-int(time.time())))
                    limits.update(retried=bool(attempt),reset_delay=wait)
                return cand,body
            if attempt or status not in (500,502,503,504):
                raise HakoCrawlError(c.EXIT_IO,"HAKO_HTTP_STOP",f"HTTP {status}: stop without mirror retry.")
            break
        last_err = f"HTTP {status}"
    raise HakoCrawlError(c.EXIT_IO, "HAKO_ALL_MIRRORS_FAILED", f"All Hako mirrors failed: {last_err}")


def hako_doctor_check(*, app_slug: str = "untw") -> dict[str, Any]:
    """Read-only environment capability probe for optional Hako browser transports (0 auto-installs)."""
    pw_spec = importlib.util.find_spec("playwright")
    sel_spec = importlib.util.find_spec("selenium")
    pf = os.environ.get("PROGRAMFILES")
    pf86 = os.environ.get("PROGRAMFILES(X86)")
    chrome_paths: list[Path] = []
    if pf:
        chrome_paths.append(Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe")
        chrome_paths.append(Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    if pf86:
        chrome_paths.append(Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    chrome_paths.extend([Path("/usr/bin/chromium"), Path("/usr/bin/google-chrome")])
    found_browsers = [str(p) for p in chrome_paths if p.is_file()]
    profile_dir = get_os_hako_profile_dir(app_slug)
    return {
        "status": "OK",
        "read_only": True,
        "core_stdlib_only": True,
        "playwright_installed": pw_spec is not None,
        "selenium_installed": sel_spec is not None,
        "local_browsers_detected": found_browsers,
        "profile_dir": str(profile_dir),
        "profile_exists": profile_dir.is_dir(),
        "allowed_hosts": sorted(ALLOWED_HAKO_HOSTS),
        "install_hint_if_needed": "pip install playwright" if pw_spec is None else None,
    }


def _select_chapters(plan: CrawlPlan, *, all_flag: bool, volumes_expr: str | None, range_expr: str | None, chapters_expr: str | None) -> list[CrawlChapter]:
    all_chs = plan.all_chapters()
    if all_flag:
        return all_chs
    selected_ids: set[str] = set()
    if volumes_expr:
        vol_idxs = set(c.parse_chapter_selection(volumes_expr))
        for v in plan.volumes:
            if v.index in vol_idxs:
                for ch in v.chapters:
                    selected_ids.add(ch.chapter_id)
    if range_expr:
        s, e = c.parse_range_expr(range_expr)
        for ch in all_chs:
            if s <= ch.global_index <= e:
                selected_ids.add(ch.chapter_id)
    if chapters_expr:
        wanted = set(c.parse_chapter_selection(chapters_expr))
        for ch in all_chs:
            if ch.global_index in wanted:
                selected_ids.add(ch.chapter_id)
    out = [ch for ch in all_chs if ch.chapter_id in selected_ids]
    if not out:
        raise HakoCrawlError(c.EXIT_USAGE, "HAKO_EMPTY_SELECTION", "Requested --volumes/--range/--chapters matched 0 chapters.")
    return out


def rebuild_outputs_from_crawl_dir(
    crawl_dir: Path,
    *,
    fmt: str = "txt",
    note_mode: str = "inline",
    for_adoption: bool = False,
) -> dict[str, Any]:
    """Rebuild TXT/MD/EPUB 3 (and optional hako_ledger_seed.json) 100% offline from cached chapters/*.json."""
    state_p = crawl_dir / "crawl_state.json"
    if not state_p.is_file():
        raise HakoCrawlError(c.EXIT_IO, "CRAWL_STATE_MISSING", f"Missing {state_p}")
    state = json.loads(state_p.read_text(encoding="utf-8"))
    ch_entries = sorted(state.get("chapters", {}).values(), key=lambda x: int(x["global_index"]))
    render_mode = "keep" if note_mode == "inline" else note_mode

    chapter_payloads: list[tuple[int, str, str]] = []
    ledger_chapters: dict[str, Any] = {}
    crawl_real = Path(os.path.realpath(str(crawl_dir)))
    for meta in ch_entries:
        rel_s = str(meta.get("file_relpath") or "").strip().replace("\\", "/")
        if not rel_s or rel_s.startswith("/") or ".." in Path(rel_s).parts:
            raise HakoCrawlError(c.EXIT_CONFLICT, "CRAWL_CACHE_PATH_UNSAFE", f"Unsafe file_relpath in crawl_state.json: {rel_s!r}")
        cp = (crawl_dir / rel_s).resolve()
        try:
            Path(os.path.realpath(str(cp))).relative_to(crawl_real)
        except ValueError as exc:
            raise HakoCrawlError(c.EXIT_CONFLICT, "CRAWL_CACHE_PATH_UNSAFE", f"Cache path escapes crawl_dir: {rel_s!r}") from exc
        if not cp.is_file():
            raise HakoCrawlError(
                c.EXIT_IO,
                "CRAWL_CACHE_MISSING",
                f"Cached chapter file missing for chapter_id={meta.get('chapter_id')!r}: {rel_s}",
            )
        cdoc = json.loads(cp.read_text(encoding="utf-8"))
        gidx = int(meta["global_index"])
        title = cdoc.get("title") or meta.get("title") or f"Chương {gidx}"
        raw_body = cdoc.get("body_text") or ""
        actual_sha = hashlib.sha256(raw_body.encode("utf-8")).hexdigest()
        expected_sha = str(meta.get("content_sha256") or "").strip()
        if not expected_sha:
            raise HakoCrawlError(
                c.EXIT_CONFLICT,
                "CRAWL_CACHE_SHA_MISSING",
                f"Cached chapter_id={meta.get('chapter_id')!r} missing required content_sha256 in crawl_state.json.",
            )
        if actual_sha != expected_sha:
            raise HakoCrawlError(
                c.EXIT_CONFLICT,
                "CRAWL_CACHE_SHA_MISMATCH",
                f"Cached chapter_id={meta.get('chapter_id')!r} SHA mismatch ({actual_sha[:12]} != {expected_sha[:12]}).",
            )
        rendered_body, _ = inline_notes.render_notes_for_text(raw_body, mode=render_mode)
        chapter_payloads.append((gidx, title, rendered_body))
        if for_adoption:
            norm_remote_notes = [
                {
                    "note_id": f"note{str(n.get('remote_note_id') or '').removeprefix('note')}",
                    "plain_text": str(n.get("text") or ""),
                    "note_sha256": str(n.get("note_sha256") or ""),
                }
                for n in (cdoc.get("notes") or [])
                if str(n.get("remote_note_id") or "").strip()
            ]
            ledger_chapters[str(gidx)] = {
                "chapter_id": str(meta.get("chapter_id") or ""),
                "volume_id": str(meta.get("volume_id") or ""),
                "title": title,
                "url": str(meta.get("url") or ""),
                "content_sha256": actual_sha,
                "remote_notes": norm_remote_notes,
            }

    written: list[str] = []
    fmts = {"txt", "md", "epub"} if fmt == "all" else {fmt}
    if "txt" in fmts:
        txt_out = "\n\n".join(f"{t}\n\n{b}" for _, t, b in chapter_payloads) + "\n"
        out_p = crawl_dir / "pulled_novel.txt"
        c.atomic_write_bytes(out_p, txt_out.encode("utf-8"), allowed_root=crawl_dir)
        written.append(out_p.name)
    if "md" in fmts:
        md_out = "\n\n---\n\n".join(f"# {t}\n\n{b}" for _, t, b in chapter_payloads) + "\n"
        out_p = crawl_dir / "pulled_novel.md"
        c.atomic_write_bytes(out_p, md_out.encode("utf-8"), allowed_root=crawl_dir)
        written.append(out_p.name)
    if "epub" in fmts:
        epub_in = [(idx, t, f"{t}\n\n{b}") for idx, t, b in chapter_payloads]
        epub_bytes = exp_mod._build_epub3_bytes(title=state.get("title") or "Hako Novel", lang="vi", book_uuid=f"urn:uuid:hako-{state.get('series_id') or '0'}", chapters=epub_in)
        out_p = crawl_dir / "pulled_novel.epub"
        c.atomic_write_bytes(out_p, epub_bytes, allowed_root=crawl_dir)
        written.append(out_p.name)
    if for_adoption:
        seed = {
            "schema_version": 1,
            "platform": "hako",
            "auto_posted": False,
            "base_url": state.get("base_url"),
            "series_section": state.get("series_section"),
            "series_id": state.get("series_id"),
            "series_url": state.get("series_url"),
            "volumes": state.get("volumes") or [],
            "chapters": ledger_chapters,
        }
        seed_p = crawl_dir / "hako_ledger_seed.json"
        c.atomic_write_json(seed_p, seed, allowed_root=crawl_dir)
        written.append(seed_p.name)

    return {"status": "OK", "offline_rebuild": True, "chapter_count": len(chapter_payloads), "written_files": written}


def run_hako_crawl(
    *,
    url: str | None = None,
    out_dir: Path | None = None,
    plan_only: bool = False,
    all_flag: bool = False,
    volumes_expr: str | None = None,
    range_expr: str | None = None,
    chapters_expr: str | None = None,
    update_flag: bool = False,
    rebuild_flag: bool = False,
    fmt: str = "txt",
    note_mode: str = "inline",
    for_adoption: bool = False,
    mode: str = "adaptive",
    fetcher: Callable[[str, float], tuple[int, str]] | None = None,
) -> dict[str, Any]:
    """Execute Hako crawl (--plan, --all/--volumes/--range/--chapters, --update, or offline --rebuild)."""
    if rebuild_flag:
        if out_dir is None:
            raise HakoCrawlError(c.EXIT_USAGE, "HAKO_DIR_REQUIRED", "--rebuild requires --dir <crawl_dir>.")
        return rebuild_outputs_from_crawl_dir(out_dir, fmt=fmt, note_mode=note_mode, for_adoption=for_adoption)

    adapter = HakoCrawlerAdapter()
    state: dict[str, Any] = {}
    if update_flag:
        if out_dir is None or not (out_dir / "crawl_state.json").is_file():
            raise HakoCrawlError(c.EXIT_IO, "CRAWL_STATE_MISSING", "--update requires --dir with existing crawl_state.json.")
        state = json.loads((out_dir / "crawl_state.json").read_text(encoding="utf-8"))
        url = url or state.get("series_url")

    if not url:
        raise HakoCrawlError(c.EXIT_USAGE, "HAKO_URL_REQUIRED", "Provide --url <series_url>.")

    _base, _sec, _sid, canon_url = adapter.normalize_series_url(url, base_url=DEFAULT_HAKO_MIRRORS[0])
    limits = {}
    used_url, toc_html = fetch_html_with_mirror_failover(canon_url, fetcher=fetcher, limits=limits)
    plan = adapter.parse_toc_html(toc_html, series_url=used_url)

    if plan_only:
        return {
            "status": "OK",
            "mode": "plan",
            "read_only": True,
            **plan.to_dict(),
            "estimated_slow_seconds": round(plan.total_chapters * 3.5, 1),
        }

    if out_dir is None:
        raise HakoCrawlError(c.EXIT_USAGE, "HAKO_DIR_REQUIRED", "Provide --dir <output_dir> when downloading.")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "chapters").mkdir(parents=True, exist_ok=True)
    state_p = out_dir / "crawl_state.json"
    if state_p.is_file() and not state:
        state = json.loads(state_p.read_text(encoding="utf-8"))
    if not state:
        state = {
            "schema_version": 1,
            "source": "hako",
            "base_url": plan.base_url,
            "series_section": plan.series_section,
            "series_id": plan.series_id,
            "series_url": plan.series_url,
            "title": plan.title,
            "volumes": plan.to_dict()["volumes"],
            "chapters": {},
        }
    else:
        has_cached = bool(state.get("chapters"))
        st_sid = str(state.get("series_id") or "").strip()
        st_sec = str(state.get("series_section") or "").strip()
        if (st_sid or has_cached) and st_sid != str(plan.series_id):
            raise HakoCrawlError(
                c.EXIT_CONFLICT,
                "HAKO_STATE_SERIES_MISMATCH",
                f"Existing crawl_state.json belongs to series_id={state.get('series_id')!r}, not {plan.series_id!r}.",
            )
        if (st_sec or has_cached) and st_sec != str(plan.series_section):
            raise HakoCrawlError(
                c.EXIT_CONFLICT,
                "HAKO_STATE_SECTION_MISMATCH",
                f"Existing crawl_state.json belongs to section={state.get('series_section')!r}, not {plan.series_section!r}.",
            )
        state["series_id"] = plan.series_id
        state["series_section"] = plan.series_section
        state["volumes"] = plan.to_dict()["volumes"]

    targets = (
        plan.all_chapters()
        if update_flag
        else _select_chapters(plan, all_flag=all_flag, volumes_expr=volumes_expr, range_expr=range_expr, chapters_expr=chapters_expr)
    )
    fetched_count = 0
    skipped_cached = 0
    out_real = Path(os.path.realpath(str(out_dir)))
    for ch in targets:
        if ch.chapter_id in state.get("chapters", {}):
            cmeta = state["chapters"][ch.chapter_id]
            cached_rel = str(cmeta.get("file_relpath") or "").strip().replace("\\", "/")
            expected_csha = str(cmeta.get("content_sha256") or "").strip()
            cached_p: Path | None = None
            if cached_rel and not cached_rel.startswith("/") and ".." not in Path(cached_rel).parts and expected_csha:
                cand_p = (out_dir / cached_rel).resolve()
                try:
                    Path(os.path.realpath(str(cand_p))).relative_to(out_real)
                    cached_p = cand_p
                except ValueError:
                    cached_p = None
            if cached_p and cached_p.is_file():
                try:
                    cdoc_chk = json.loads(cached_p.read_text(encoding="utf-8"))
                    c_sha = hashlib.sha256((cdoc_chk.get("body_text") or "").encode("utf-8")).hexdigest()
                    if (cdoc_chk.get("body_text") or "").strip() and c_sha == expected_csha:
                        skipped_cached += 1
                        continue
                except Exception:
                    pass
        delay = _chapter_delay(mode,limits)
        if fetcher is None or limits.get("remaining")==0:
            time.sleep(delay)
        _ch_url, ch_html = fetch_html_with_mirror_failover(ch.url, fetcher=fetcher, limits=limits)
        parsed_ch = adapter.parse_chapter_html(ch_html)
        if not parsed_ch["body_text"].strip():
            raise HakoCrawlError(
                c.EXIT_IO,
                "HAKO_EMPTY_CHAPTER_BODY",
                f"Chapter c{ch.chapter_id} ({ch.url}) returned empty #chapter-content body (possible JS challenge/access block); refusing to checkpoint.",
            )
        if not parsed_ch["title"]:
            parsed_ch["title"] = ch.title
        rel_f = f"chapters/{ch.global_index:04d}_c{ch.chapter_id}.json"
        c.atomic_write_json(out_dir / rel_f, parsed_ch, allowed_root=out_dir)
        state["chapters"][ch.chapter_id] = {
            "chapter_id": ch.chapter_id,
            "global_index": ch.global_index,
            "volume_id": ch.volume_id,
            "title": parsed_ch["title"],
            "url": ch.url,
            "file_relpath": rel_f,
            "content_sha256": parsed_ch["content_sha256"],
            "note_count": len(parsed_ch["notes"]),
            "fetched_at_utc": c.utc_now_iso(),
        }
        c.atomic_write_json(state_p, state, allowed_root=out_dir)
        fetched_count += 1

    rebuilt = rebuild_outputs_from_crawl_dir(out_dir, fmt=fmt, note_mode=note_mode, for_adoption=for_adoption)
    return {
        "status": "OK",
        "source": "hako",
        "series_id": plan.series_id,
        "fetched_count": fetched_count,
        "skipped_cached": skipped_cached,
        **rebuilt,
    }


def _dispatch(argv: list[str] | None) -> tuple[int, dict[str, Any], bool]:
    parser = argparse.ArgumentParser(prog="hako_crawler", description="UNTW Pluggable Hako Novel Crawler / Pull CLI")
    parser.add_argument("--workspace", default=None)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="Read-only check of optional Hako browser transports")
    p_doc.add_argument("--workspace", default=argparse.SUPPRESS)
    p_doc.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    p_h = sub.add_parser("hako", help="Pull novel TOC/chapters from Hako mirrors")
    p_h.add_argument("--workspace", default=argparse.SUPPRESS)
    p_h.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p_h.add_argument("--url", default=None)
    p_h.add_argument("--dir", dest="out_dir", default=None)
    p_h.add_argument("--plan", action="store_true")
    p_h.add_argument("--all", action="store_true")
    p_h.add_argument("--volumes", default=None)
    p_h.add_argument("--range", dest="range_expr", default=None)
    p_h.add_argument("--chapters", default=None)
    p_h.add_argument("--update", action="store_true")
    p_h.add_argument("--rebuild", action="store_true")
    p_h.add_argument("--format", dest="fmt", default="txt", choices=["txt", "md", "epub", "all"])
    p_h.add_argument("--note-mode", default="inline", choices=["inline", "endnotes", "strip"])
    p_h.add_argument("--for-adoption", action="store_true")
    p_h.add_argument("--mode", default="adaptive", choices=["adaptive", "slow", "normal"], help="Adaptive GET pacing by remaining quota (default)")

    clean_argv = list(argv or [])
    if "--source" in clean_argv:
        si = clean_argv.index("--source")
        if si + 1 < len(clean_argv):
            src_name = clean_argv[si + 1]
            if src_name != "hako":
                raise HakoCrawlError(c.EXIT_USAGE, "UNSUPPORTED_CRAWLER_SOURCE", f"Unsupported crawler source: {src_name!r}")
            del clean_argv[si : si + 2]
            if not any(tok in {"hako", "doctor"} for tok in clean_argv):
                # Insert subcommand right after any leading global flags (--workspace/--json)
                ins = 0
                while ins < len(clean_argv):
                    if clean_argv[ins] == "--workspace":
                        ins += 2
                    elif clean_argv[ins].startswith("--workspace=") or clean_argv[ins] == "--json":
                        ins += 1
                    else:
                        break
                clean_argv.insert(ins, "hako")
    args = parser.parse_args(clean_argv)
    if args.cmd == "doctor":
        return c.EXIT_OK, hako_doctor_check(app_slug="untw"), bool(args.json)
    res = run_hako_crawl(
        url=args.url,
        out_dir=Path(args.out_dir).resolve() if args.out_dir else None,
        plan_only=args.plan,
        all_flag=args.all,
        volumes_expr=args.volumes,
        range_expr=args.range_expr,
        chapters_expr=args.chapters,
        update_flag=args.update,
        rebuild_flag=args.rebuild,
        fmt=args.fmt,
        note_mode=args.note_mode,
        for_adoption=args.for_adoption,
        mode=args.mode,
    )
    return c.EXIT_OK, res, bool(args.json)


def main(argv: list[str] | None = None) -> int:
    try:
        code, res, as_json = _dispatch(argv)
        if as_json:
            sys.stdout.write(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
        else:
            sys.stdout.write(f"[{res.get('status', 'OK')}] {json.dumps(res, ensure_ascii=False)}\n")
        return code
    except c.UNTWError as exc:
        sys.stderr.write(f"ERROR [{exc.code}] (exit {exc.exit_code}): {exc.message}\n")
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())

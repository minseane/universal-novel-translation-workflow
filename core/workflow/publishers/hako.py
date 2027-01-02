"""Fast Hako. One signed-in session per action, one ledger per novel."""
from __future__ import annotations

import argparse
from core.workflow.helpers import inline_notes
import math
import random
import time
import unicodedata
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.workflow.helpers import _common as cm
from core.workflow.tests.validate_schemas import strict_json_loads

_FORBIDDEN_SECRET_KEYS = frozenset(
    {"password", "passwd", "cookie", "cookies", "session_token", "csrf_token", "auth_token", "secret"}
)

class HakoPublishError(cm.UNTWError):
    """Structured fail-closed error for Hako publisher operations."""


ALLOWED_HAKO_HOSTS = frozenset({"ln.hako.vn", "docln.net", "docln.sbs"})
DEFAULT_HAKO_SITE = "https://docln.sbs"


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


def check_playwright_available() -> bool:
    return importlib.util.find_spec("playwright") is not None


def require_playwright_or_fail() -> None:
    if not check_playwright_available():
        raise HakoPublishError(
            cm.EXIT_USAGE,
            "OPTIONAL_DEPENDENCY_MISSING",
            'Playwright is not installed. Run: pip install ".[hako]" && playwright install chromium',
        )


def validate_hako_base_url(base_url: str) -> str:
    parsed = urllib.parse.urlparse(str(base_url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in ALLOWED_HAKO_HOSTS:
        raise HakoPublishError(
            cm.EXIT_CONFLICT,
            "HAKO_HOST_NOT_ALLOWED",
            "Invalid Hako host.",
        )
    return f"{parsed.scheme}://{host}"


def load_hako_config(workspace: Path) -> dict[str, Any]:
    cfg_path = workspace / "user_config" / "hako_config.json"
    default_cfg: dict[str, Any] = {
        "schema_version": 1,
        "base_url": DEFAULT_HAKO_SITE,
        "browser_profile_dir": str(get_os_hako_profile_dir("untw")),
        "delay_min_sec": 1.5,
        "delay_max_sec": 2.0,
    }
    if not cfg_path.is_file():
        return default_cfg
    raw = json.loads(cm.read_utf8_strict(cfg_path))
    if not isinstance(raw, dict):
        raise HakoPublishError(cm.EXIT_USAGE, "INVALID_HAKO_CONFIG", "user_config/hako_config.json must be a JSON object.")
    bad_keys = sorted(k for k in raw if str(k).strip().lower() in _FORBIDDEN_SECRET_KEYS)
    if bad_keys:
        raise HakoPublishError(
            cm.EXIT_CONFLICT,
            "HAKO_SECRET_IN_CONFIG_FORBIDDEN",
            f"Credentials/cookies are forbidden in user_config/hako_config.json: {bad_keys}",
        )
    merged = {**default_cfg, **raw}
    merged["base_url"] = validate_hako_base_url(str(merged["base_url"]))
    profile = merged["browser_profile_dir"]
    _require(isinstance(profile,str) and profile.strip(),"INVALID_HAKO_CONFIG")
    prof_dir = Path(profile).resolve()
    ws_real = Path(os.path.realpath(str(workspace)))
    try:
        prof_dir.relative_to(ws_real)
        raise HakoPublishError(
            cm.EXIT_CONFLICT,
            "HAKO_PROFILE_INSIDE_WORKSPACE_FORBIDDEN",
            "browser_profile_dir must live outside the synced workspace (e.g. %LOCALAPPDATA%/untw_hako_browser_profile).",
        )
    except ValueError:
        pass
    return merged


def get_hako_ledger_path(novel_dir: Path) -> Path:
    return novel_dir / "publish" / "hako_ledger.json"


def load_hako_ledger(novel_dir: Path, *, novel_id: str, base_url: str = DEFAULT_HAKO_SITE) -> dict[str, Any]:
    lp = get_hako_ledger_path(novel_dir)
    if lp.is_file():
        doc = json.loads(cm.read_utf8_strict(lp))
        if not isinstance(doc, dict):
            raise HakoPublishError(cm.EXIT_CONFLICT, "INVALID_HAKO_LEDGER", f"Corrupt Hako ledger: {lp}")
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

        "updated_at": cm.utc_now_iso(),
    }

def save_hako_ledger(novel_dir: Path, ledger: dict[str, Any]) -> str:
    _require(".." not in novel_dir.parts, "HAKO_LEDGER_SCOPE")
    novel_dir = novel_dir.absolute()
    _require(novel_dir.is_dir() and novel_dir.resolve() == novel_dir, "HAKO_LEDGER_SCOPE")
    _require(novel_dir.parent.name != "novels" or novel_dir.parts[-4:-2] != novel_dir.parts[-2:],
             "HAKO_LEDGER_SCOPE")
    lp = cm.assert_no_junction_escape(get_hako_ledger_path(novel_dir), novel_dir)
    lp.parent.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = cm.utc_now_iso()
    return cm.atomic_write_json(lp, ledger, allowed_root=novel_dir)

def _require(
    ok: Any,
    code: str,
    message: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    if not ok:
        raise HakoPublishError(
            cm.EXIT_CONFLICT,
            code,
            message or "Stopped. Verify scope and readback before any further submit.",
            details,
        )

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

def _nfc(title):
    return unicodedata.normalize("NFC", title) if isinstance(title, str) else title


def _checked_response(response):
    """A rate limit ends this run. Release the lock rather than sleeping through it."""
    if response.status in (301,302,303,307,308):
        location = next((v for k,v in response.headers.items() if k.lower()=="location"),"")
        base = urllib.parse.urlsplit(response.url)
        target = urllib.parse.urlsplit(urllib.parse.urljoin(response.url,location))
        _require(location and (base.scheme,base.netloc)==(target.scheme,target.netloc),"HAKO_HTTP_STOP")
        _require(not target.path.rstrip("/").endswith("/login"),"HAKO_AUTH")
    if response.status == 200 and re.search(r"""<form\b[^>]*action=["'][^"']*/login""", response.text(), re.I):
        _require(False,"HAKO_AUTH")
    if response.status == 200 and re.search(r"<title[^>]*>\s*(?:Just a moment|Attention Required)|/cdn-cgi/challenge-platform/",response.text(),re.I):
        _require(False,"HAKO_CHALLENGE","Complete the browser check before continuing.")
    if response.status != 429:
        return response
    from datetime import timedelta
    from email.utils import parsedate_to_datetime
    value = ""
    for k, v in getattr(response, "headers", {}).items():
        if str(k).lower() == "retry-after":
            value = str(v or "").strip()
            break
    parsed_retry: str | None = None
    try:
        when = (datetime.now(timezone.utc) + timedelta(seconds=int(value))
                if value.isascii() and value.isdigit() else parsedate_to_datetime(value))
        if not when.tzinfo:
            raise ValueError
        retry = when.astimezone(timezone.utc).isoformat()
        parsed_retry = retry
    except (ValueError, TypeError, OverflowError):
        retry = "unknown. Wait for the site before resuming"
    raise HakoPublishError(
        cm.EXIT_IO,
        "HAKO_RATE_LIMIT",
        "Retry-After: " + retry + ". Check pending changes before any new submission.",
        {"retry_after": parsed_retry},
    )


def _get(request, site, path):
    response = request.get(site + path, max_redirects=0, max_retries=0, timeout=15000)
    _checked_response(response)
    _require(response.status == 200 and response.url == site + path, "HAKO_HTTP_STOP",
             details={"status":response.status,"url":site+urllib.parse.urlsplit(path).path})
    page = response.text()
    _require(not re.search(r"""<form\b[^>]*action=["'][^"']*/login["']""", page, re.I), "HAKO_AUTH")
    return page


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

_EDITOR_TAG = re.compile(r"""(<!--.*?-->|<(?:[^<>"']|"[^"]*"|'[^']*')*>)""",re.S)
_IMG_OPEN = re.compile(r"<img(?=[\s/>])",re.I)
_SRC = re.compile(r"""\ssrc\s*=\s*(['"])(.*?)\1""",re.I)
_ALT = re.compile(r"""\salt\s*=\s*(['"])(.*?)\1""",re.I)


def _img_tags(body):
    return [m for m in _EDITOR_TAG.finditer(body) if _IMG_OPEN.match(m[0])]


def _author_attrs(body):
    # Only tolerate additions where the input had no corresponding attribute.
    return [i for i,tag in enumerate(_EDITOR_TAG.findall(body))
            if (tag.lower().startswith("<p ") and re.search(r"\sid\s*=",tag,re.I)) or
               (tag.lower().startswith("<img ") and _ALT.search(tag))]


def _editor_html(value,protected):
    parts = _EDITOR_TAG.split(value)
    for i in range(0,len(parts),2):
        parts[i] = re.sub(r"&(?:apos|quot|#0*3[49]|#[xX]0*2[27]);",
                          lambda m:html.unescape(m.group()),parts[i])
    for i in range(1,len(parts),2):
        if i//2 in protected:
            continue
        tag = parts[i]
        if tag.lower().startswith("<p "):
            parts[i] = re.sub(r""" id=(["'])[0-9]+\1(?=[ >])""","",tag,count=1,flags=re.I)
        elif tag.lower().startswith("<img "):
            src,alt = _SRC.search(tag),_ALT.search(tag)
            if src and alt and alt[2] and html.unescape(alt[2])==urllib.parse.urlsplit(html.unescape(src[2])).path.split("/")[-1]:
                parts[i] = tag[:alt.start()]+tag[alt.end():]
    return "".join(parts)


def _same_created_html(actual, expected):
    protected = set(_author_attrs(expected))
    return _editor_html(actual,protected)==_editor_html(expected,protected)


def _pending_edit(plan):
    row = {k:plan["fields"][k] for k in plan["before"]["row"]}
    protected = _author_attrs(row["content"])
    row["content"] = _editor_html(row["content"],set(protected))
    return dict(expected=_fingerprint(row),author_attrs=protected)


@contextmanager
def _profile_lock(profile,args):
    key = hashlib.sha256(os.path.normcase(os.path.realpath(profile)).encode()).hexdigest()
    lock = Path(tempfile.gettempdir())/("hako_"+key+".lock")
    meta = lock.with_name(lock.name+".meta.json")
    op = f'{args.subcommand} {getattr(args,"novel",None) or getattr(args,"series","")}'
    with ExitStack() as stack:
        try:
            stack.enter_context(cm._os_lock.acquire_stable_lock(lock,op=op,retries=1))
        except cm._os_lock.LockBusyError as exc:

            try:
                op = json.loads(meta.read_bytes()).get("op","")
            except (OSError,ValueError,AttributeError):
                op = ""
            raise HakoPublishError(4,"HAKO_BUSY",f"Browser profile in use. Last operation: {op}") from exc

        yield

def _load_chapters_from_reader(
    workspace: Path,
    novel_id: str,
    batch_id: str | None,
    chapters_spec: str | None,
    *,
    edition_id: str | None = None,
) -> list[dict[str, Any]]:
    novel_dir = cm.get_novel_dir(workspace, novel_id)
    profile = cm.load_json_validated(novel_dir / "NOVEL_PROFILE.json", "NOVEL_PROFILE")
    wanted = cm.parse_chapter_selection(chapters_spec) if chapters_spec else None
    try:
        spans = cm.reader_chapters(novel_dir, profile, wanted, edition_id=edition_id, batch_id=batch_id)
    except HakoPublishError:
        raise
    except cm.UNTWError as exc:
        raise HakoPublishError(exc.exit_code, exc.code, exc.message, exc.details) from exc
    out: list[dict[str, Any]] = []
    for sl in spans:
        txt = sl.raw_bytes.decode("utf-8", errors="strict")
        title = sl.heading_line or f"Chương {sl.chapter_num}"
        out.append({"chapter_num": sl.chapter_num, "title": title, "text": txt})
    if not out:
        raise HakoPublishError(cm.EXIT_IO, "NO_MATCHING_CHAPTERS", "No matching chapters found in Reader_CURRENT.txt.")
    return out



import base64
import contextlib
import html.parser
import stat
import urllib.error
import urllib.request
from typing import Callable

IMGBB_UPLOAD_URL = "https://api.imgbb.com/1/upload"
IMGBB_ENV_KEY = "IMGBB_API_KEY"
IMGBB_CONFIG_KEY = "imgbb_api_key"
IMGBB_PREVIEW_URL_PREFIX = "https://preview.invalid/"
IMGBB_MAX_BYTES = 32 * 1024 * 1024
IMGBB_MAX_RESPONSE_BYTES = 1024 * 1024
IMGBB_TIMEOUT_SEC = 60.0
IMGBB_MAX_KEY_LEN = 512
IMGBB_MAX_URL_LEN = 2048

IMGBB_KEY_MISSING_GUIDE = (
    "1. Đăng nhập ImgBB (https://imgbb.com). "
    "2. Vào trang API (https://api.imgbb.com), bấm Get API key. "
    "Bạn có thể dán khóa vào cuộc trò chuyện riêng này để mình lưu giúp và đăng tiếp. "
    "Hoặc tự tải ảnh lên ImgBB rồi gửi link trực tiếp."
)

_IMGBB_ALLOWED_EXTS = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".avif", ".tif", ".tiff"}
)
_IMGBB_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_IMGBB_NON_HTTPS_SCHEME_RE = re.compile(
    r"^(?:http|ftp|file|data|javascript|vbscript|blob):", re.IGNORECASE
)
_IMGBB_SENSITIVE_HEADERS = frozenset(
    {"set-cookie", "cookie", "authorization", "proxy-authorization", "x-api-key"}
)
_IMGBB_FORBIDDEN_QUERY_KEYS = frozenset({"key", "api_key", "apikey", "imgbb_api_key"})
_IMGBB_REPARSE_ATTR = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class _ImgbbHtmlImgParser(html.parser.HTMLParser):
    """Extract <img src="..."> values from an HTML snippet."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.srcs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "img":
            return
        for name, value in attrs:
            if name.lower() == "src" and value is not None:
                self.srcs.append(value.strip())




def _imgbb_is_link_or_reparse(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & _IMGBB_REPARSE_ATTR)


def _imgbb_validate_key(raw_key: Any, *, allow_empty: bool = False) -> str:
    if raw_key is None and allow_empty:
        return ""
    _require(isinstance(raw_key,str), "IMGBB_KEY_INVALID", "Expected an ImgBB API key.")
    clean = raw_key.strip()
    _require((allow_empty or clean) and len(clean) <= IMGBB_MAX_KEY_LEN
             and not re.search(r"[\x00-\x20\x7f]",clean),
             "IMGBB_KEY_INVALID", "Invalid ImgBB API key format.")
    return clean


def _imgbb_scrub_text(text: str, secret: str) -> str:
    out = text.replace("\r", " ").replace("\n", " ")
    if secret:
        out = out.replace(secret, "[REDACTED]")
        quoted = urllib.parse.quote(secret, safe="")
        if quoted and quoted != secret:
            out = out.replace(quoted, "[REDACTED]")
    return out


def _imgbb_safe_headers(headers: Any, secret: str) -> dict[str, str]:
    if headers is None or not hasattr(headers, "items"):
        return {}
    clean: dict[str, str] = {}
    for k, v in headers.items():
        if not isinstance(k, str):
            continue
        lk = k.strip().lower()
        if not lk or lk in _IMGBB_SENSITIVE_HEADERS:
            continue
        sv = "" if v is None else str(v)
        clean[lk] = _imgbb_scrub_text(sv, secret)
    return clean


def _imgbb_validate_https_url(raw_url: Any, *, secret: str = "", code: str = "IMGBB_INVALID_URL") -> str:
    url = raw_url.strip() if isinstance(raw_url,str) else ""
    msg = "Provide a direct HTTPS image URL."
    _require(url and len(url)<=IMGBB_MAX_URL_LEN and not re.search(r"[\x00-\x20\x7f\s\"'<>\\]",url)
             and chr(96) not in url, code, msg)
    if secret:
        _require(secret not in url and secret not in urllib.parse.unquote(url),code,msg)
    try:
        parsed = urllib.parse.urlsplit(url)
        port = parsed.port
    except ValueError:
        raise HakoPublishError(cm.EXIT_CONFLICT,code,msg) from None
    host = parsed.hostname or ""
    _require(parsed.scheme=="https" and host and port!=0 and parsed.username is None
             and parsed.path not in ("","/") and host!="preview.invalid"
             and not host.endswith(".preview.invalid"),code,msg)
    _require(host not in {"ibb.co","www.ibb.co"}, code, "Use a direct image link (https://i.ibb.co/...).")
    query = urllib.parse.parse_qsl(parsed.query,keep_blank_values=True)
    _require(not any(k.strip().lower() in _IMGBB_FORBIDDEN_QUERY_KEYS for k,_ in query),code,msg)
    return url


def _imgbb_config_path(workspace: Path) -> Path:
    ws = Path(os.path.abspath(workspace))
    path = ws / "user_config" / "hako_config.json"
    _require(not any(_imgbb_is_link_or_reparse(p) for p in (ws,path.parent,path))
             and (not path.exists() or path.is_file()),
             "PATH_CONTAINMENT_VIOLATION", "Unsafe Hako config path.")
    return cm.assert_no_junction_escape(path,ws)


def save_imgbb_key(workspace: Path, key: str) -> None:
    """Preserve all prior config fields, without returning the key."""
    clean = _imgbb_validate_key(key)
    path = _imgbb_config_path(workspace)
    invalid = "Invalid hako_config.json. Original file preserved."
    try:
        cfg = strict_json_loads(cm.read_utf8_strict(path)) if path.exists() else {}
    except Exception:
        raise HakoPublishError(cm.EXIT_CONFLICT,"IMGBB_CONFIG_INVALID",invalid) from None
    _require(isinstance(cfg,dict),"IMGBB_CONFIG_INVALID",invalid)
    cfg[IMGBB_CONFIG_KEY] = clean
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        cm.atomic_write_json(path,cfg)
        if os.name != "nt":
            with contextlib.suppress(OSError):
                os.chmod(path,0o600)
        saved = strict_json_loads(cm.read_utf8_strict(path))
    except Exception:
        raise HakoPublishError(cm.EXIT_CONFLICT,"IMGBB_CONFIG_SAVE_FAILED","Could not save or verify ImgBB settings.") from None
    _require(saved==cfg,"IMGBB_CONFIG_SAVE_FAILED","ImgBB config readback mismatch.")


def imgbb_key(workspace: Path) -> str:
    key = _imgbb_validate_key(os.getenv(IMGBB_ENV_KEY),allow_empty=True)
    if not key and _imgbb_config_path(workspace).exists():
        key = _imgbb_validate_key(load_hako_config(workspace).get(IMGBB_CONFIG_KEY),allow_empty=True)
    _require(key,"IMGBB_KEY_MISSING",IMGBB_KEY_MISSING_GUIDE)
    return key


def upload_imgbb(
    key: str,
    data: bytes,
    observe: Callable[[int | None, dict[str, str], float], Any] | None = None,
) -> str:
    """POST base64 image bytes to ImgBB API with key only in POST body (never in URL)."""
    clean_key = _imgbb_validate_key(key)
    _require(isinstance(data,(bytes,bytearray)) and 0<len(data)<=IMGBB_MAX_BYTES,
             "IMGBB_INVALID_IMAGE", "Invalid image payload or size.")
    body = urllib.parse.urlencode({"key":clean_key,"image":base64.b64encode(data)}).encode("ascii")
    req = urllib.request.Request(IMGBB_UPLOAD_URL, data=body, method="POST",
                                 headers={"Content-Type":"application/x-www-form-urlencoded","Accept":"application/json"})
    t0 = time.monotonic()
    status,headers = None,{}
    failure = "IMGBB_UPLOAD_FAILED"
    try:
        with urllib.request.urlopen(req,timeout=IMGBB_TIMEOUT_SEC) as resp:
            status = getattr(resp,"status",None)
            headers = _imgbb_safe_headers(getattr(resp,"headers",None),clean_key)
            final = urllib.parse.urlsplit(resp.geturl() if hasattr(resp,"geturl") else IMGBB_UPLOAD_URL)
            _require(final.scheme=="https" and final.hostname=="api.imgbb.com",failure,"Unexpected ImgBB redirect.")
            raw = resp.read(IMGBB_MAX_RESPONSE_BYTES+1)
        _require(len(raw)<=IMGBB_MAX_RESPONSE_BYTES,failure,"ImgBB response too large.")
        doc = strict_json_loads(raw.decode("utf-8"))
        _require(isinstance(doc,dict) and doc.get("success") is True and isinstance(doc.get("data"),dict),
                 failure,"ImgBB did not confirm the upload.")
        return _imgbb_validate_https_url(doc["data"].get("url"),secret=clean_key,code=failure)
    except HakoPublishError:
        raise
    except urllib.error.HTTPError as exc:
        status,headers = exc.code,_imgbb_safe_headers(exc.headers,clean_key)
        with contextlib.suppress(Exception):
            exc.close()
        raise HakoPublishError(cm.EXIT_CONFLICT,failure,f"ImgBB HTTP {status}. Check the image or supply a direct link.") from None
    except Exception as exc:
        reason = "timed out" if isinstance(getattr(exc,"reason",exc),TimeoutError) else "failed"
        raise HakoPublishError(cm.EXIT_CONFLICT,failure,
            f"ImgBB upload {reason}. Outcome unknown. Check ImgBB before retrying or supply a direct link.") from None
    finally:
        if observe is not None:
            observe(status,headers,max(0.0,time.monotonic()-t0))


def _imgbb_resolve_local_asset(novel_dir: Path, raw_source: str) -> tuple[str, Path, bytes, str]:
    parts = re.split(r"[\\/]+", raw_source)
    _require(len(parts)>=2 and parts[0].lower()=="assets" and not re.search(r"[\0\r\n:]",raw_source),
             "IMGBB_INVALID_PATH", "Use a relative path under assets/.")
    for seg in parts:
        _require(seg and not seg.endswith((" ",".")) and
                 seg.split(".",1)[0].rstrip().upper() not in _IMGBB_WIN_RESERVED_NAMES,
                 "IMGBB_INVALID_PATH", "Unsafe image path.")
    _require(Path(parts[-1]).suffix.lower() in _IMGBB_ALLOWED_EXTS
             or re.fullmatch(r"LINK_ANH_IMGBB.*\.txt",parts[-1],re.I),
             "IMGBB_INVALID_IMAGE", "Unsupported image extension.")
    nd = Path(os.path.abspath(novel_dir))
    assets = nd/"assets"
    _require(nd.is_dir() and not _imgbb_is_link_or_reparse(nd),"PATH_CONTAINMENT_VIOLATION")
    _require(assets.is_dir() and not _imgbb_is_link_or_reparse(assets),"IMGBB_IMAGE_NOT_FOUND")
    cm.assert_no_junction_escape(assets,nd)
    target = assets
    for part in parts[1:]:
        target /= part
        _require(not _imgbb_is_link_or_reparse(target),"PATH_CONTAINMENT_VIOLATION")
        _require(target.exists(),"IMGBB_IMAGE_NOT_FOUND","Missing local image under assets/.")
    cm.assert_no_junction_escape(target,assets)
    st = target.lstat()
    _require(st.st_nlink==1,"PATH_CONTAINMENT_VIOLATION","Hardlinked asset.")
    _require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=IMGBB_MAX_BYTES,"IMGBB_INVALID_IMAGE")
    data = cm.read_bytes_strict(target)
    _require(0<len(data)<=IMGBB_MAX_BYTES,"IMGBB_INVALID_IMAGE")
    return target.relative_to(nd).as_posix(),target,data,cm.sha256_bytes(data)


def resolve_image(
    workspace: Path,
    novel_dir: Path,
    ledger: dict[str, Any],
    source: str,
    *,
    apply: bool,
    upload: Callable[[str, bytes], str] | None = None,
) -> str:
    """Resolve a direct HTTPS URL, single-img HTML snippet, or novel-relative assets/ image."""
    raw = source.strip() if isinstance(source,str) else ""
    _require(raw and "\x00" not in raw,"IMGBB_INVALID_SOURCE","Missing image source.")
    if raw.lower().startswith("assets\\"):
        raw = raw.replace("\\","/")
    if raw.lower().startswith("assets/") and raw.lower().endswith(".txt"):
        _,_,link_bytes,_ = _imgbb_resolve_local_asset(Path(novel_dir),raw)
        raw = link_bytes.decode("utf-8-sig").strip()
        _require(raw.lower().startswith("https://") or "<img" in raw.lower(),"IMGBB_INVALID_URL")
    if raw.lower().startswith("https://"):
        return _imgbb_validate_https_url(raw)
    if _IMGBB_NON_HTTPS_SCHEME_RE.match(raw):
        raise HakoPublishError(
            cm.EXIT_CONFLICT, "IMGBB_INVALID_URL", "Only direct HTTPS image URLs are allowed."
        )

    if "<" in raw and ">" in raw:
        parser = _ImgbbHtmlImgParser()
        parser.feed(raw)
        parser.close()
        if len(parser.srcs) != 1:
            raise HakoPublishError(
                cm.EXIT_CONFLICT,
                "IMGBB_INVALID_URL",
                "HTML image input must contain exactly one <img src='https://...'> element.",
            )
        return _imgbb_validate_https_url(parser.srcs[0])

    rel_posix, _target, data, digest = _imgbb_resolve_local_asset(Path(novel_dir), raw)

    existing_map = ledger.get("image_urls",{})
    _require(isinstance(existing_map,dict),"INVALID_HAKO_LEDGER","Invalid image_urls in ledger.")
    cached = existing_map.get(digest)
    if isinstance(cached,dict) and cached.get("url"):
        return _imgbb_validate_https_url(cached["url"],code="INVALID_HAKO_LEDGER")
    if not apply:
        return f"{IMGBB_PREVIEW_URL_PREFIX}{digest[:16]}"

    key = imgbb_key(Path(workspace))
    uploader = upload_imgbb if upload is None else upload
    try:
        uploaded_url = uploader(key, data)
    except HakoPublishError as exc:
        msg = _imgbb_scrub_text(str(getattr(exc, "message", exc)), key)
        if rel_posix not in msg:
            msg = f"{msg} (image: {rel_posix})"
        raise HakoPublishError(cm.EXIT_CONFLICT, exc.code or "IMGBB_UPLOAD_FAILED", msg) from None
    except Exception as exc:
        raise HakoPublishError(
            cm.EXIT_CONFLICT,
            "IMGBB_UPLOAD_FAILED",
            f"ImgBB upload failed ({type(exc).__name__}) for {rel_posix}. "
            "Provide a direct HTTPS link manually or retry later.",
        ) from None

    clean_url = _imgbb_validate_https_url(uploaded_url, secret=key, code="IMGBB_UPLOAD_FAILED")

    updated = dict(existing_map)
    updated[digest] = {"url":clean_url,"file":rel_posix,"uploaded_at":cm.utc_now_iso()}
    candidate = dict(ledger,image_urls=updated)
    save_hako_ledger(Path(novel_dir),candidate)
    ledger.update(candidate)
    return clean_url



from email.utils import parsedate_to_datetime
from collections import Counter, defaultdict

def series_ref(value):
    """Accept a public series URL, a manage URL, or a previously known id."""
    if re.fullmatch(r"[1-9]\d*", value):
        return value, None
    uri = urllib.parse.urlsplit(value)
    _require(uri.scheme in ("http", "https") and uri.netloc.lower() in ALLOWED_HAKO_HOSTS, "HAKO_HOST_NOT_ALLOWED")
    manage = re.fullmatch(r"/action/series/([1-9]\d*)/manage/?", uri.path)
    if manage:
        return manage[1], None
    public = re.fullmatch(r"/(truyen|ai-dich|sang-tac)/([1-9]\d*)(?:-[^/]+)?/?", uri.path)
    _require(public, "HAKO_INVALID_SERIES_URL")
    return public[2], public[1]


def book_ref(value):
    if re.fullmatch(r"[1-9]\d*",value):
        return value
    url = urllib.parse.urlsplit(value)
    _require(url.scheme in ("http","https") and url.netloc.lower() in ALLOWED_HAKO_HOSTS,"HAKO_HOST_NOT_ALLOWED")
    match = re.fullmatch(r"/action/(?:book/([1-9]\d*)/(?:edit|delete|order)|chapter/create/book=([1-9]\d*))/?",url.path)
    _require(match,"HAKO_BOOKS")
    return match[1] or match[2]


class _Contents(HTMLParser):
    """Only collect links from volume lists. Management controls determine membership."""
    def __init__(self,site):
        super().__init__()
        self.site, self.rows, self.depth, self.link = site, [], 0, None

    def handle_starttag(self,tag,attrs):
        attr = dict(attrs)
        if tag == "section" and (self.depth or "volume-list" in (attr.get("class") or "").split()):
            self.depth += 1
        if self.depth and tag == "a":
            href = urllib.parse.urljoin(self.site,attr.get("href") or "")
            uri = urllib.parse.urlsplit(href)
            match = re.search(r"/c([1-9]\d*)(?:-[^/]*)?/?$",uri.path)
            if match:
                _require(uri.netloc.lower() in ALLOWED_HAKO_HOSTS and uri.scheme in ("https","http"),"HAKO_HOST_NOT_ALLOWED")
                self.link = (match[1], href, [])

    def handle_data(self,data):
        if self.link:
            self.link[2].append(data)

    def handle_endtag(self,tag):
        if tag == "section" and self.depth:
            self.depth -= 1
        if tag == "a" and self.link:
            cid,url,parts = self.link
            label = " ".join("".join(parts).split())
            if label:
                self.rows.append((cid,url,label))
            self.link = None


def _key(value):
    return " ".join(_nfc(value).split()).casefold()


def inventory(page, site, sid, section=None, *, allow_empty=False):
    """Join chapter edit controls to their public URLs by id, never by position."""
    _require(not re.search(r'(?i)(?:rel=["\x27]next|[?&]page=\d+)', page), "HAKO_PAGINATION")
    by_book, names, urls, titles, sections = {}, {}, {}, {}, set()
    link_counts, control_counts = defaultdict(int), defaultdict(int)
    controls = list(re.finditer(r"/action/(book|chapter)/([1-9][0-9]*)/edit\b",page))
    book = None
    for m in controls:
        kind, ident = m.groups()
        if kind == "book":
            book = ident
            by_book.setdefault(book, [])
        else:
            _require(book is not None and (ident not in names or names[ident] == book), "HAKO_BOOK_DRIFT")
            control_counts[ident] += 1
            if ident not in names:
                by_book[book].append(ident)
                names[ident] = book
    create_link = False
    chapter_probe = page
    site_u = urllib.parse.urlsplit(site)
    site_key = (site_u.scheme.lower(), (site_u.hostname or "").lower(), site_u.port or (443 if site_u.scheme.lower() == "https" else 80))
    for link in re.finditer(r"""(?is)<a\b[^>]*?\bhref=["']([^"']+)["'][^>]*>(.*?)</a>""", page):
        uri = urllib.parse.urlsplit(urllib.parse.urljoin(site,html.unescape(link[1])))
        u_host = (uri.hostname or "").lower()
        try:
            u_port = uri.port
        except ValueError:
            u_port = -1
        same_site = (uri.scheme.lower(), u_host, u_port or (443 if uri.scheme.lower() == "https" else 80)) == site_key
        if same_site and uri.path.rstrip("/") == f"/action/book/create/series={sid}" and not uri.query:
            create_link = True
        if allow_empty and not by_book:
            # A link to another series is not evidence of a chapter in this inventory.
            target = re.fullmatch(r"/(?:ai-dich|truyen|sang-tac)/([1-9]\d*)(?:-[^/]*)?/c[1-9]\d*(?:-[^/]*)?/?", uri.path)
            if target and (target[1] != sid or u_host not in ALLOWED_HAKO_HOSTS):
                chapter_probe = chapter_probe.replace(link[0],link[0].replace(uri.path,"",1))
        if u_host not in ALLOWED_HAKO_HOSTS:
            continue
        match = re.fullmatch(r"/(ai-dich|truyen|sang-tac)/"+sid+r"(?:-[^/]*)?/c([1-9]\d*)(?:-[^/]*)?/?", uri.path)
        if not match or match[2] not in names:
            continue
        kind, cid = match.groups()
        sections.add(kind)
        # The eye icon and chapter title may link to the same page.
        url = site + uri.path
        title = _nfc(html.unescape(re.sub(r"<[^>]+>", "",link[2])).strip())
        unique = cid not in urls or (link_counts[cid] and urls[cid]==url and
                                     (not title or titles.get(cid,title)==title))
        link_counts[cid] = int(unique and same_site)
        urls[cid] = url
        if title:
            titles[cid] = title
    if not by_book:
        _require(allow_empty and create_link and not re.search(
            r"(?i)/action/(?:book|chapter)/(?!create/series="+sid+r"""/?["'])|/login\b|cf-chl-|captcha|<h3\b""", page)
            and not re.search(r"(?i)/c\d+", chapter_probe),
            "HAKO_NO_BOOK")
    _require(len(sections) <= 1 and (not section or not sections or section in sections), "HAKO_SECTION_DRIFT")
    section = next(iter(sections),section)
    book_names = re.findall(r"<h3\b[^>]*>([^<]+)</h3>",page,re.I)
    return dict(books=list(by_book),chapters=by_book,parents=names,urls=urls,section=section,
                titles=dict(zip(by_book,map(html.unescape,book_names))) if len(book_names)==len(by_book) else {},
                labels=titles,link_counts=link_counts,control_counts=control_counts)


def _number(title):
    m = re.search(r"(?i)^\s*(?:(?:chương|chapter|ch\.?|c|第)\s*)?(\d+)(?!\d|[.,]\d)(?:\b|章)", title)
    return int(m[1]) if m else None


def selected(expr):
    nums = []
    for group in expr.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?",group.strip())
        _require(m, "HAKO_RANGE")
        start, end = int(m[1]), int(m[2] or m[1])
        _require(0 < start <= end and end-start+len(nums)<100000, "HAKO_RANGE")
        nums.extend(range(start,end+1))
    _require(nums == sorted(set(nums)), "HAKO_RANGE")
    return nums


def _map(ledger, state, nums, book=None):
    ids = defaultdict(list)
    for cid,title in state["labels"].items():
        if not book or state["parents"][cid] == book:
            ids[_number(title)].append(cid)
    mapping = ledger["chapters"]
    used = {str(row["chapter_id"]):str(n) for n,row in mapping.items() if isinstance(row,dict) and row.get("chapter_id")}
    incoming = {}
    for num in nums:
        key = str(num)
        _require(len(ids[num]) == 1, "HAKO_AMBIGUOUS_CHAPTER",details={"chapter":num})
        cid = ids[num][0]
        old = mapping.get(key,{})
        _require(used.get(cid,key)==key and (not old or (str(old.get("chapter_id"))==cid
                 and str(old.get("book_id",state["parents"][cid]))==state["parents"][cid]
                 and old.get("sync_status") not in ("pending","deleted","pending_delete"))), "HAKO_MAP_CONFLICT")
        incoming[key] = dict(old,chapter_id=cid,book_id=state["parents"][cid],
                             title=state["labels"][cid],url=state["urls"][cid])
        if old.get("sync_status")=="submitted" and old.get("title"):
            _require(_key(old["title"])==_key(state["labels"][cid]),"HAKO_MAP_CONFLICT")
        incoming[key]["sync_status"]="mapped"
    mapping.update(incoming)
    return {key:entry["chapter_id"] for key,entry in incoming.items()}


def _retry_seconds(value):
    try:
        if value.isdigit():
            return int(value)
        return max(0, math.ceil(parsedate_to_datetime(value).timestamp()-time.time()))
    except (ValueError, TypeError, OverflowError):
        return None


class Session:
    def __init__(self, request, cfg, events):
        self.request, self.cfg, self.events = request, cfg, events
        self.next_at = 0.0
        self.limit = self.remaining = self.window_end = 0

    def _send(self, method, url, kwargs):
        for attempt in range(2):
            wait = self.next_at-time.monotonic()
            if wait > 0:
                time.sleep(wait)
            start = time.monotonic()
            response = None
            headers = {}
            try:
                response = getattr(self.request,method)(url,**kwargs)
                headers = {k.lower():str(v) for k,v in response.headers.items()
                           if k.lower().startswith("x-ratelimit-") or k.lower()=="retry-after"}
            finally:
                self.events.append(dict(method=method.upper(),path=urllib.parse.urlsplit(url).path,
                                        seconds=round(time.monotonic()-start,3),status=getattr(response,"status",None),
                                        limits=headers))
            if response.status == 429 and method=="get" and not attempt:
                delay = _retry_seconds(headers.get("retry-after",""))
                reset = headers.get("x-ratelimit-reset","")
                if reset.isdigit() and len(reset) <= 11:
                    wait = math.ceil(int(reset)-time.time())
                    if wait >= 0:
                        delay = max(delay or 0,wait)
                if delay is not None and 0 <= delay < 120:
                    delay += 1
                    self.next_at = time.monotonic()+delay
                    continue
            low,high = self.cfg["delay_min_sec"],self.cfg["delay_max_sec"]
            _require(0 < low <= high <= 3600, "HAKO_DELAY")
            delay = random.uniform(low,high)
            remaining = headers.get("x-ratelimit-remaining","")
            limit = headers.get("x-ratelimit-limit","")
            self.next_at = start+delay
            if self.cfg.get("pacing","adaptive") != "fixed" and remaining.isdigit() and limit.isdigit() and int(limit)>0:
                now = time.monotonic()
                left, cap = int(remaining), int(limit)
                if self.limit != cap or left > self.remaining or now >= self.window_end:
                    self.window_end = now+60.25
                self.limit, self.remaining = cap, left
                reset = headers.get("x-ratelimit-reset","")
                if reset.isdigit():
                    self.window_end = now+max(0, int(reset)-time.time())+.25
                self.next_at = start+60/cap
                if left <= 5:
                    wait = max(0,self.window_end-now)
                    if not left:
                        wait = max(wait or 60, _retry_seconds(headers.get("retry-after","")) or 0)
                    self.next_at = max(self.next_at, now+wait/max(1,left))
            return response

    def get(self,url,**kwargs):
        return self._send("get",url,kwargs)

    def post(self,url,**kwargs):
        return self._send("post",url,kwargs)



def input_rows(ws, nd, args):
    nums = selected(args.chapters)
    if args.file:
        path = cm.assert_no_junction_escape(Path(args.file).absolute(),nd)
        text = path.read_text(encoding="utf-8-sig")
        parts = re.split(r"(?m)^\*\*\* ([ \t]*\S[^\n]*)\n",text)
        _require(not parts[0].strip() and len(parts)==2*len(nums)+1,"HAKO_FILE_RANGE")
        rows = [dict(chapter_num=n,title=title.strip(),text=body.strip("\n"))
                for n,title,body in zip(nums,parts[1::2],parts[2::2])]
        _require([_number(r["title"]) for r in rows]==nums,"HAKO_FILE_RANGE")
    else:
        rows = _load_chapters_from_reader(ws,args.novel,args.batch,args.chapters,edition_id=args.edition)
        from core.workflow.helpers import export
        policy = cm.load_novel_profile(ws,nd).get("author_note_policy")
        for row in rows:
            row["title"] = re.sub(r"^\*{3}[ \t]+", "", row["title"].removeprefix("\ufeff"), count=1)
            row["text"] = "\n".join(row["text"].splitlines()[1:]).strip("\n")
            kept,removed,_ = export.process_author_notes(row["title"]+"\n"+row["text"],policy,chapter_num=row["chapter_num"])
            kept = kept.partition("\n")[2].strip("\n")
            if removed:
                row["original_text"],row["text"] = row["text"],kept
    _require([r["chapter_num"] for r in rows]==nums and all(r["text"].strip() for r in rows),"HAKO_RANGE")
    return rows


def _prepare_body(row,images):
    _require(not cm.find_editorial_placeholders(row["title"]+"\n"+row["text"]), "EDITORIAL_PLACEHOLDER")
    _require(not re.search(r"\[+note",row["title"],re.I),"HAKO_TITLE")
    try:
        row["text"] = inline_notes.normalize_multiline_inline_notes(row["text"])
    except inline_notes.InlineNoteError as exc:
        raise HakoPublishError(cm.EXIT_USAGE,exc.code,"Check inline notes.") from None
    if "original_text" in row:
        for item in images:
            try:
                for key in ("original_text","text"):
                    _anchor([x for x in row[key].splitlines() if x.strip()],item["after"],item["before"])
            except HakoPublishError:
                raise HakoPublishError(cm.EXIT_CONFLICT,"HAKO_IMAGE_ANCHOR","Check the image after author note removal.",
                                       dict(chapter=row["chapter_num"],image=item["source"])) from None


def _preview_picture(ws,nd,ledger,source,missing):
    try:
        return resolve_image(ws,nd,ledger,source,apply=False)
    except HakoPublishError as exc:
        if (missing is None or exc.code!="IMGBB_IMAGE_NOT_FOUND"
                or Path(source).suffix.lower() not in _IMGBB_ALLOWED_EXTS
                or _imgbb_is_link_or_reparse(nd/"assets")):
            raise
        missing.append(Path(source.replace("\\","/")).name)
        return IMGBB_PREVIEW_URL_PREFIX


def _pack(ws,args):
    args.site = validate_hako_base_url(args.site or DEFAULT_HAKO_SITE)
    nd,ledger,sid,_,_,books,images,_ = _preflight(ws,args)
    rows = input_rows(ws,nd,args)
    resolved, missing = {}, []
    removed = []
    for row in rows:
        num = str(row["chapter_num"])
        items = images.get(num,[])
        _prepare_body(row,items)
        if row.pop("original_text",None) is not None:
            removed.append(row["chapter_num"])
        row["book_id"] = books.get(num,args.book)
        row["images"] = []
        for item in items:
            source = item["source"]
            if source not in resolved:
                resolved[source] = _preview_picture(ws,nd,ledger,source,missing)
            url = resolved[source]
            if url.startswith(IMGBB_PREVIEW_URL_PREFIX):
                url = Path(source.replace("\\","/")).name
            row["images"].append(dict(source=url,after=item["after"],before=item["before"]))
        if not items:
            row["text"] = cm.format_hako_body(cm.trim_orphan_scene(row["text"]))
        _split_notes(_render(row["text"],items,resolved.__getitem__))
    out = Path(args.out).absolute() if args.out else nd/"publish"/"hako_job.json"
    out = cm.assert_no_junction_escape(out,nd)
    _require(out.suffix.lower()==".json" and out!=get_hako_ledger_path(nd) and
             (not out.exists() or out.name=="hako_job.json"),"HAKO_SCOPE")
    cm.atomic_write_json(out,dict(series_id=sid,chapters=rows,ps_removed=removed))
    result = dict(output=str(out),chapters=len(rows),ps_removed=removed)
    if missing:
        result["warnings"] = ["Choose missing images in Hako Studio: "+", ".join(missing)]
    return result


def _import_inventory(ws,args):
    nd = cm.get_novel_dir(ws,args.novel)
    path = cm.check_input_path(args.import_inventory,ws,novel_id=args.novel,allow_external=True)
    doc = strict_json_loads(path.read_text(encoding="utf-8-sig"))
    _require(isinstance(doc,dict) and isinstance(doc.get("books"),list) and not args.release_missing,"HAKO_INVENTORY")
    site = validate_hako_base_url("https://"+str(doc.get("domain")))
    sid,section = str(doc.get("series_id")),doc.get("section")
    _require(section in ("truyen","ai-dich","sang-tac") and re.fullmatch("[1-9][0-9]*",sid),"HAKO_INVENTORY")
    if args.series:
        target,kind = series_ref(args.series)
        _require(target==sid and kind in (None,section),"HAKO_LEDGER_SCOPE")
    ledger = load_hako_ledger(nd,novel_id=args.novel,base_url=site)
    _require(ledger.get("novel_id")==args.novel and (not ledger.get("series_id") or
             (str(ledger["series_id"])==sid and ledger.get("section") in (None,section))),"HAKO_LEDGER_SCOPE")
    labels,parents,urls,books = {},{},{},set()
    for book in doc["books"]:
        _require(isinstance(book,dict) and isinstance(book.get("chapters"),list),"HAKO_INVENTORY")
        bid = str(book.get("book_id"))
        _require(re.fullmatch("[1-9][0-9]*",bid) and bid not in books,"HAKO_INVENTORY")
        books.add(bid)
        for ch in book["chapters"]:
            _require(isinstance(ch,dict) and isinstance(ch.get("title"),str),"HAKO_INVENTORY")
            cid = str(ch.get("chapter_id"))
            _require(re.fullmatch("[1-9][0-9]*",cid) and cid not in parents,"HAKO_INVENTORY")
            link = str(ch.get("url",""))
            _require(re.fullmatch(re.escape(site)+f"/{section}/{sid}(?:-[^/]*)?/c{cid}(?:-[^/]*)?/?",link),"HAKO_INVENTORY")
            labels[cid],parents[cid],urls[cid] = ch["title"],bid,link
    target = book_ref(args.book) if args.book else None
    _require(not target or target in books,"HAKO_WRONG_BOOK")
    state = dict(labels=labels,parents=parents,urls=urls)
    found = {_number(t) for cid,t in labels.items() if not target or parents[cid]==target} - {None}
    wanted = selected(args.chapters) if args.chapters else sorted(found)
    matched,ambiguous,missing = {},[],[]
    for num in wanted:
        if num not in found:
            missing.append(num)
            continue
        try:
            matched.update(_map(ledger,state,[num],target))
        except HakoPublishError:
            ambiguous.append(num)
    if matched:
        ledger.update(series_id=sid,section=section)
        save_hako_ledger(nd,ledger)
    return dict(mapping=matched,ambiguous=ambiguous,missing=missing,
                unnumbered=[cid for cid,t in labels.items() if _number(t) is None])


def _anchor(lines,left,right):
    _require(lines and isinstance(left,str) and isinstance(right,str),"HAKO_IMAGE_ANCHOR")
    if left == "":
        _require(right.strip(),"HAKO_IMAGE_ANCHOR")
        matches = [i for i,line in enumerate(lines) if line.strip().startswith(right)]
        _require(matches == [0],"HAKO_IMAGE_ANCHOR")
        return 0
    if right == "":
        _require(left.strip(),"HAKO_IMAGE_ANCHOR")
        matches = [i for i,line in enumerate(lines) if line.strip().endswith(left)]
        _require(matches == [len(lines)-1],"HAKO_IMAGE_ANCHOR")
        return len(lines)
    _require(left.strip() and right.strip(),"HAKO_IMAGE_ANCHOR")
    matches = [i for i in range(1,len(lines)) if lines[i-1].strip().endswith(left)
               and lines[i].strip().startswith(right)]
    _require(len(matches)==1,"HAKO_IMAGE_ANCHOR")
    return matches[0]


def _render(body,images,resolve):
    lines = [line for line in body.splitlines() if line.strip()]
    _require(isinstance(images,list),"HAKO_IMAGE_ANCHOR")
    positions = []
    for item in images:
        _require(isinstance(item,dict) and "source" in item and "after" in item and "before" in item,"HAKO_IMAGE_ANCHOR")
        positions.append((_anchor(lines,item["after"],item["before"]),item["source"]))
    _require(positions==sorted(positions,key=lambda x:x[0]),"HAKO_IMAGE_ORDER")
    if images:
        body,shift = cm.trim_scene_edges(body, head=all(i>1 for i,_ in positions),
                                         tail=all(i<len(lines)-1 for i,_ in positions))
        positions = [(i-shift,src) for i,src in positions]
        lines = [line for line in cm.format_hako_body(body).splitlines() if line.strip()]
    out = ["<p>"+html.escape(x,quote=False)+"</p>" for x in lines]
    for offset,(i,src) in enumerate(positions):
        out.insert(i+offset,'<p><img src="'+html.escape(resolve(src),quote=True)+'"></p>')
    return "".join(out)


def _split_notes(markup):
    """Keep HTML fragments in order, even for repeated identical anchors."""
    try:
        spans = inline_notes.validate_inline_notes(markup)
    except inline_notes.InlineNoteError as exc:
        raise HakoPublishError(cm.EXIT_USAGE,exc.code,"Check inline note syntax.") from None
    parts,notes,start = [],[],0
    for span in spans:
        text = html.unescape(span.plain_text)
        _require(text.strip() and len(text)<=500,"HAKO_NOTE_LENGTH")
        parts.append(markup[start:span.start])
        notes.append(text)
        start = span.end
    parts.append(markup[start:])
    clean = "".join(parts)
    _require(not re.search(r"\[+note",clean,re.I) and _visible(clean).strip(),"HAKO_CREATE_CONTENT")
    return clean, (dict(parts=parts,notes=notes,ids=[]) if notes else None)


def _attach_notes(request,site,entry,save):
    job = entry["pending_notes"]
    cid,ids = entry["chapter_id"],job["ids"]

    def submit(op, plan, token, marker):
        try:
            return _submit_admin(request,dict(site=site,op=op),plan,token,None)
        except HakoPublishError as exc:
            # Explicit refusal only. Keep the marker on timeout or an ambiguous reply.
            if exc.code in ("HAKO_AUTH","HAKO_RATE_LIMIT"):
                del job[marker]
                save()
            raise

    try:
        current,token = _admin_editor(request,site,cid)
        row,notes = current["row"],current["notes"]
        _require(row["title"]==entry["title"] and row["complete"]=="1","HAKO_EDITOR_DRIFT")
        _require(all(notes.get(i)==text for i,text in zip(ids,job["notes"])),"HAKO_NOTE_DRIFT")
        if not job.get("updating"):
            _require(_same_created_html(row["content"],"".join(job["parts"])),"HAKO_EDITOR_DRIFT")
            if "prior" in job:
                matches = [i for i in notes.keys()-set(job["prior"]) if notes[i]==job["notes"][len(ids)]]
                _require(len(matches)==1,"HAKO_PENDING")
                ids.append(matches[0])
                del job["prior"]
                save()
            while len(ids)<len(job["notes"]):
                text = job["notes"][len(ids)]
                job["prior"] = list(notes)
                save()
                plan = dict(action="/action/note/store",fields=dict(chapter_id=cid,content=text))
                nid = submit("note-create",plan,token,"prior")
                _require(re.fullmatch("[1-9][0-9]*",nid) and nid not in notes,"HAKO_NOTE_ID")
                notes[nid] = text
                ids.append(nid)
                del job["prior"]
                save()
        content = job["parts"][0] + "".join(f"[note{i}]"+part for i,part in zip(ids,job["parts"][1:]))
        if not job.get("updating"):
            current,token = _admin_editor(request,site,cid)
            row = current["row"]
            _require(_same_created_html(row["content"],"".join(job["parts"])) and
                     row["title"]==entry["title"] and row["complete"]=="1" and
                     current["notes"]==notes,"HAKO_EDITOR_DRIFT")
            job["updating"] = True
            save()
            plan = dict(action="/action/chapter/update",fields=dict(row,content=content,reason="Attach chapter notes"))
            submit("edit",plan,token,"updating")
            current,_ = _admin_editor(request,site,cid)
        row = current["row"]
        _require(row["title"]==entry["title"] and row["complete"]=="1"
                 and _same_created_html(row["content"],content)
                 and all(current["notes"].get(i)==text for i,text in zip(ids,job["notes"])),"HAKO_PENDING")
        del entry["pending_notes"]
        save()
    except HakoPublishError as exc:
        exc.details = dict(exc.details or {},chapter_id=cid,confirmed_notes=len(ids),total_notes=len(job["notes"]))
        raise
    except Exception as exc:
        raise HakoPublishError(cm.EXIT_IO, "HAKO_PENDING",
            "Check the editor before resuming this chapter.",
            dict(chapter_id=cid, confirmed_notes=len(ids), total_notes=len(job["notes"]),
                 cause=type(exc).__name__)) from None


def groups(rows):
    pending = []
    for row in rows:
        single = bool(row.get("images") or row.get("html") or
                      re.search(r"(?m)^\s*\*\*\*|<[a-zA-Z/]|\[\[?note",row["text"],re.I))
        if pending and (single or pending[-1]["book"]!=row["book"] or len(pending)==20):
            yield "batch",pending
            pending = []
        if single:
            yield "create",[row]
            continue
        try:
            batch_txt([(r["title"],r["text"]) for r in pending+[row]])
        except HakoPublishError as exc:
            if exc.code!="HAKO_BATCH_SIZE" or not pending:
                raise
            yield "batch",pending
            pending = []
            batch_txt([(row["title"],row["text"])])
        pending.append(row)
    if pending:
        yield "batch",pending


_BATCH_EDIT_ITEM_KEYS = frozenset({"id", "chapter", "book", "title", "reason", "edits"})
_BATCH_EDIT_OP_KEYS = frozenset({"before", "after", "left", "right", "replace_all", "if_present", "occurrence", "drop_paragraph", "edge"})


def _visible(markup):
    return html.unescape(re.sub(r"""<(?:[^<>"']|"[^"]*"|'[^']*')*>|\[note\d+\]""", "", markup, flags=re.I))


def _edit_flags(occurrence,drop,edge,replace_all):
    _require(occurrence is None or (type(occurrence) is int and occurrence>0 and not replace_all),"HAKO_EDIT_TEXT")
    _require(type(drop) is bool and (edge in ("first","last") and occurrence is None and not replace_all
             if drop else edge is None),"HAKO_EDIT_TEXT")


def _apply_literal(content, old, new, left="", right="", *, replace_all=False, if_present=False, samples=None, occurrence=None, drop_paragraph=False, edge=None):
    _require(isinstance(old, str) and old and isinstance(new, str) and not re.search(r"<[!/?a-z]|\[+note\d", new, re.I), "HAKO_EDIT_TEXT")
    _require(isinstance(left, str) and isinstance(right, str), "HAKO_EDIT_TEXT")
    if replace_all:
        _require(not left and not right, "HAKO_EDIT_TEXT")
    _edit_flags(occurrence,drop_paragraph,edge,replace_all)
    if drop_paragraph:
        _require(not (left or right or new),"HAKO_EDIT_TEXT")
        ps = [m for m in re.finditer(r"<p\b[^>]*>(.*?)</p>",content,re.I|re.S)
              if html.unescape(m[1]).strip()]
        p = ps[0 if edge=="first" else -1] if ps else None
        if not p or "<" in p[1] or re.search(r"\[note\d+\]",p[1],re.I) or html.unescape(p[1]).strip()!=old:
            if if_present:
                return content,0
            _require(False,"HAKO_AMBIGUOUS_EDIT")
        if samples is not None:
            samples.append(dict(edge=edge,hit=1,total=1,before=old[:120],after=""))
        return content[:p.start()]+content[p.end():],1
    needle = html.escape(left + old + right, quote=False)
    hits = list(re.finditer(re.escape(needle) if replace_all else "(?=" + re.escape(needle) + ")", content))
    protected = list(re.finditer(r"""<(?:[^<>"']|"[^"]*"|'[^']*')*>|\[note\d+\]|&(?:\w+|#\d+|#x[0-9a-f]+);""", content, re.I))
    esc_left = len(html.escape(left, quote=False))
    esc_old = len(html.escape(old, quote=False))
    esc_new = html.escape(new, quote=False)
    spans = []
    for hit in hits:
        i = hit.start() + esc_left
        j = i + esc_old
        blocked = any(m.start() < j and i < m.end() and
                      not (m[0].startswith("&") and i <= m.start() and j >= m.end())
                      for m in protected)
        if occurrence and blocked:
            continue
        _require(not blocked, "HAKO_PROTECTED_HTML")
        spans.append((i, j))
    total = len(spans)
    if occurrence:
        spans = spans[occurrence-1:occurrence]
    if not spans and if_present:
        return content,0
    _require(spans and (replace_all or len(spans)==1),"HAKO_AMBIGUOUS_EDIT")
    if spans and samples is not None and len(samples)<3:
        # Cut only after removing tags. Include overlapping repetitions even in a long list.
        words = html.escape(old, quote=False).split()
        danger = next((p for p,(i,j) in enumerate(spans)
                       if content.startswith(" "+words[-1], j) or
                       content.endswith(words[0]+" ", 0, i)), None) if words else None
        contexts = set()
        for pos in dict.fromkeys((danger,0,len(spans)-1,len(spans)//2,*range(len(spans)))):
            if len(samples)>=3:
                break
            if pos is None:
                continue
            i,j = spans[pos]
            context = content[max(0,i-60):i],content[j:j+60]
            if context in contexts:
                continue
            contexts.add(context)
            a,b = _visible(content[:i])[-60:],_visible(content[j:])[:60]
            samples.append(dict(hit=occurrence or pos+1,total=total,before=a+old[:120]+b,after=a+new[:120]+b))
    out, pos = [], 0
    for i, j in spans:
        out.append(content[pos:i])
        out.append(esc_new)
        pos = j
    out.append(content[pos:])
    return "".join(out), len(spans)


def _literal(content, old, new, left="", right="", *, replace_all=False, if_present=False):
    return _apply_literal(content, old, new, left, right, replace_all=replace_all, if_present=if_present)[0]


def _edit_with_count(row, notes, job):
    body = old = row["content"]
    replacements = 0
    if job.get("edits") is not None:
        edits = job["edits"]
        _require(isinstance(edits, list) and edits, "HAKO_EDIT_TEXT")
        samples = job.get("samples")
        for index,step in enumerate(edits,1):
            examples = [] if samples is not None else None
            _require(isinstance(step, dict) and set(step) <= _BATCH_EDIT_OP_KEYS, "HAKO_EDIT_TEXT")
            body, n = _apply_literal(
                body,
                step.get("before"),
                step.get("after"),
                step.get("left") or "",
                step.get("right") or "",
                replace_all=bool(step.get("replace_all")),
                occurrence=step.get("occurrence"), drop_paragraph=step.get("drop_paragraph",False), edge=step.get("edge"),
                if_present=bool(step.get("if_present")), samples=examples,
            )
            if examples:
                samples.insert(min(index-1,len(samples)),dict(examples[0],step=index))
                samples.extend(dict(ex,step=index) for ex in examples[1:])
                del samples[3:]
            replacements += n
    elif job.get("before") is not None:
        body, replacements = _apply_literal(
            body,
            job["before"],
            job.get("after"),
            job.get("left") or "",
            job.get("right") or "",
            replace_all=bool(job.get("replace_all")),
            occurrence=job.get("occurrence"), drop_paragraph=job.get("drop_paragraph",False), edge=job.get("edge"),
            if_present=bool(job.get("if_present")), samples=job.get("samples"),
        )
    images = job.get("images")
    if job.get("image") and not job.get("replace_url"):
        images = [dict(url=job["image"],after=job.get("left"),before=job.get("right"))]
    if images:
        _require(job.get("allow_image_change"),"HAKO_IMAGE_LOCK")
        ps = list(re.finditer(r"""<p\b(?:[^<>"']|"[^"]*"|'[^']*')*>(.*?)</p>""",body,re.S|re.I))
        ps = [p for p in ps if html.unescape(_EDITOR_TAG.sub("",p[1])).strip()]
        lines = [html.unescape(_EDITOR_TAG.sub("",p[1])) for p in ps]
        insertions = []
        for item in images:
            i = _anchor(lines,item["after"],item["before"])
            a = ps[i-1].end() if i else 0
            b = ps[i].start() if i<len(ps) else len(body)
            url = item["url"]
            present = [m[2] for tag in _img_tags(body[a:b]) if (m:=_SRC.search(tag[0]))]
            _require(url not in map(html.unescape,present) and (b if i<len(ps) else a,url) not in insertions,"HAKO_IMAGE_DUPLICATE")
            _require(not insertions or b>=insertions[-1][0],"HAKO_IMAGE_ORDER")
            insertions.append((b if i<len(ps) else a,url))
        # Remember only the new paragraph offsets, never the text or URLs.
        chunks, start, added = [], 0, 0
        job["image_offsets"] = []
        for pos,url in insertions:
            tag = '<p><img src="'+html.escape(url,quote=True)+'"></p>'
            job["image_offsets"].append(pos+added)
            chunks.extend((body[start:pos],tag))
            start, added = pos, added+len(tag)
        body = "".join(chunks)+body[start:]
    elif job.get("image"):
        _require(job.get("allow_image_change"),"HAKO_IMAGE_LOCK")
        spans = []
        for tag in _img_tags(body):
            match = _SRC.search(tag[0])
            if match and html.unescape(match[2])==job["replace_url"]:
                spans.append((tag.start()+match.start(2),tag.start()+match.end(2)))
        _require(len(spans)==1,"HAKO_IMAGE_ANCHOR")
        i,j = spans[0]
        body = body[:i]+html.escape(job["image"],quote=True)+body[j:]
    else:
        _require([t[0] for t in _img_tags(old)]==[t[0] for t in _img_tags(body)],"HAKO_IMAGE_LOCK")
    note = re.compile(r"\[note(\d+)\]",re.I)
    _require(note.findall(old)==note.findall(body),"HAKO_NOTE_DRIFT")
    if job.get("attach") or job.get("detach"):
        nid = job["note_id"]
        _require(nid in notes,"HAKO_NOTE_ID")
        anchor = "[note"+nid+"]"
        if job.get("detach"):
            _require(body.count(anchor)==1,"HAKO_AMBIGUOUS_NOTE_ANCHOR")
            body = body.replace(anchor,"",1)
        else:
            needle = html.escape(job["attach"],quote=False)
            _require(anchor not in body and body.count(needle)==1,"HAKO_AMBIGUOUS_NOTE_ANCHOR")
            _literal(body,job["attach"],job["attach"])
            body = body.replace(needle,needle+anchor,1)
    return dict(row,content=body,title=job.get("title") or row["title"]), replacements


def _edit(row,notes,job):
    return _edit_with_count(row,notes,job)[0]


def _parse_edits_file(nd, edits_file, ledger, default_reason):
    path = cm.assert_no_junction_escape(Path(edits_file).absolute(), nd)
    _require(path.is_file(), "HAKO_EDIT_TEXT")
    try:
        raw = strict_json_loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        _require(False, "HAKO_EDIT_TEXT")
    _require(isinstance(raw, list) and len(raw) > 0, "HAKO_EDIT_TEXT")
    seen_ids = set()
    items = []
    chapters = ledger.get("chapters") or {}
    for entry in raw:
        _require(isinstance(entry, dict) and set(entry) <= _BATCH_EDIT_ITEM_KEYS, "HAKO_EDIT_TEXT")
        ch_raw = entry.get("chapter")
        id_raw = entry.get("id")
        _require(ch_raw is not None or id_raw is not None, "HAKO_SCOPE")
        ch_key = None
        cid = None
        if ch_raw is not None:
            _require(
                (type(ch_raw) is int and ch_raw > 0)
                or (isinstance(ch_raw, str) and re.fullmatch(r"[1-9]\d*", ch_raw.strip()) is not None),
                "HAKO_SCOPE",
            )
            ch_key = str(ch_raw).strip()
            rec = chapters.get(ch_key)
            _require(isinstance(rec, dict) and rec.get("chapter_id"), "HAKO_WRONG_BOOK")
            cid = str(rec["chapter_id"])
        if id_raw is not None:
            _require(
                (type(id_raw) is int and id_raw > 0)
                or (isinstance(id_raw, str) and re.fullmatch(r"[1-9]\d*", id_raw.strip()) is not None),
                "HAKO_SCOPE",
            )
            explicit_id = str(id_raw).strip()
            if cid is not None:
                _require(cid == explicit_id, "HAKO_MAP_CONFLICT")
            cid = explicit_id
        _require(cid not in seen_ids, "HAKO_SCOPE")
        seen_ids.add(cid)
        edits = entry.get("edits")
        title = entry.get("title")
        _require(edits is not None or (isinstance(title, str) and title.strip()), "HAKO_EDIT_TEXT")
        if title is not None:
            _require(isinstance(title, str) and title.strip() and len(title.splitlines()) == 1, "HAKO_TITLE")
        if edits is not None:
            _require(isinstance(edits, list) and len(edits) > 0, "HAKO_EDIT_TEXT")
            for step in edits:
                _require(isinstance(step, dict) and set(step) <= _BATCH_EDIT_OP_KEYS, "HAKO_EDIT_TEXT")
                _edit_flags(step.get("occurrence"),step.get("drop_paragraph",False),step.get("edge"),step.get("replace_all"))
                _require(isinstance(step.get("before"), str) and step["before"] and isinstance(step.get("after"), str), "HAKO_EDIT_TEXT")
                for bkey in ("replace_all", "if_present"):
                    if bkey in step:
                        _require(type(step[bkey]) is bool, "HAKO_EDIT_TEXT")
                for skey in ("left", "right"):
                    if skey in step and step[skey] is not None:
                        _require(isinstance(step[skey], str), "HAKO_EDIT_TEXT")
                if step.get("replace_all"):
                    _require(not (step.get("left") or step.get("right")), "HAKO_EDIT_TEXT")
        reason = entry.get("reason", default_reason)
        _require(isinstance(reason, str) and reason.strip(), "HAKO_EDIT_BASE")
        book_val = entry.get("book")
        if book_val is not None:
            _require(
                (type(book_val) is int and book_val > 0)
                or (isinstance(book_val, str) and re.fullmatch(r"[1-9]\d*", book_val.strip()) is not None),
                "HAKO_WRONG_BOOK",
            )
            book_val = str(book_val).strip()
        items.append(dict(id=cid, chapter=ch_key, book=book_val, title=title, edits=edits, reason=reason))
    return items


def _admin_form(request, job, state, page, cid):
    """Build only the fields of a known form. The session token never enters the plan."""
    site, sid, op = job["site"], job["series"], job["op"]
    book = job.get("book")
    chapters = state["chapters"]
    if op not in ("create-book", "order-books", "move"):
        _require(book in chapters, "HAKO_WRONG_BOOK")
    fields, before, upload = {}, None, None
    token = None
    action = path = ""
    noop = False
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
            _require(job.get("title") and _nfc(job["title"]) == _nfc(state["titles"].get(book)), "HAKO_WRONG_BOOK")
        else:
            _require(cid in chapters[book], "HAKO_WRONG_BOOK")
            if "expected_order" in job:
                _require(isinstance(job["expected_order"], list) and chapters[book] == job["expected_order"],
                         "HAKO_ORDER_DRIFT")
        path, action = f"/action/{kind}/{target}/delete", f"/action/{kind}/destroy"
        _require(site + path in page or "'" + path + "'" in page, "HAKO_DELETE_ROUTE")
        response = request.get(site + path, headers={"X-Requested-With": "XMLHttpRequest"},
                               max_redirects=0, max_retries=0, timeout=15000)
        _checked_response(response)
        _require(response.status == 200 and response.url == site + path, "HAKO_DELETE_FORM")
        modal = response.text()
        _require(re.search(r"""name=["']delete_reason["']""", modal), "HAKO_DELETE_FORM")
        fields = {kind + "_id": target, "delete_reason": (job.get("reason") or "").strip() or "N/A"}
        _require(len(fields["delete_reason"]) <= 250, "HAKO_DELETE_REASON")
    elif op == "move":
        dest, ids = job["destination"], job["ids"]
        _require(dest in chapters and all(i in state["parents"] and state["parents"][i]!=dest
                 and (not book or state["parents"][i]==book) for i in ids),"HAKO_MOVE")
        _require(all(state["link_counts"][i]==1 and state["control_counts"][i]==1 for i in ids),"HAKO_MOVE_LINK")
        path, action = f"/action/book/{dest}/move-chapters", "/action/book/move-chapters"
        fields = dict(book_id=dest, chapter_links="\n".join(state["urls"][i] for i in ids))
    else:
        _require(cid in chapters[book], "HAKO_WRONG_BOOK")
        before, token = _admin_editor(request, site, cid)
        notes, row = before["notes"], before["row"]
        nid = job.get("note_id")
        if op in ("note-create", "note-edit", "note-delete"):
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
        elif op == "edit":
            edited_row, replacements = _edit_with_count(row, notes, job)
            fields = dict(edited_row, reason=job["reason"])
            _require(fields["content"].strip() and fields["reason"].strip(), "HAKO_EDIT_BASE")
            noop = all(fields[k] == v for k, v in row.items())
            action = "/action/chapter/update"
        else:
            _require(False, "HAKO_OPERATION")
    if op in ("edit", "create", "note-create", "note-edit"):
        visible = _visible(fields["content"])
        _require(not cm.find_editorial_placeholders(fields.get("title","")+"\n"+visible), "EDITORIAL_PLACEHOLDER")
    if "title" in fields:
        _require(fields["title"].strip() and len(fields["title"].splitlines()) == 1, "HAKO_TITLE")
    if path:
        form = _HakoForm(modal if op in ("delete", "delete-book") else _get(request, site, path), site, action)
        token = form.one("_token")
        for key in ("book_id", "series_id", "chapter_id"):
            if key in fields:
                _require(form.one(key) == fields[key], "HAKO_WRONG_ID")
        if op == "rename-book":
            _require(_nfc(form.one("title")) == _nfc(state["titles"].get(book)), "HAKO_BOOK_DRIFT")
            _require(len(form.fields.get("download",[])) == 1, "HAKO_BOOK_DRIFT")
            fields["download"] = form.fields["download"][0]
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
    if op == "edit":
        plan_doc["replacements"] = replacements
    if noop:
        plan_doc["noop"] = True
    return plan_doc, token, upload


def _submit_admin(request, job, plan, token, upload):
    site = job["site"]
    data = dict(plan["fields"], _token=token)
    kwargs = dict(
        max_redirects=0,
        max_retries=0,
        timeout=50000 if plan["action"] == "/action/chapter/batch-store" else 20000,
    )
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
    if response.status == 200:
        _require(not re.search(r"""<form\b[^>]*action=["'][^"']*/login""", response.text(), re.I), "HAKO_AUTH")
        if plan["action"] == "/action/chapter/batch-store" and response.text().strip() != "ok":
            try:
                ack = strict_json_loads(response.text())
            except ValueError:
                ack = None
            _require(isinstance(ack,dict) and ack.get("status")=="success" and
                     ack.get("action")=="batch_queue" and type(ack.get("count")) is int and
                     ack["count"]==len(job["rows"]), "HAKO_UNKNOWN_SUBMIT")
            return {k:ack[k] for k in ("status","action","count")}
        return ""
    loc = urllib.parse.urljoin(site, next((v for k,v in response.headers.items() if k.lower()=="location"),""))
    _require(response.status == 302 and loc.startswith(site + "/action/"), "HAKO_UNKNOWN_SUBMIT")
    return urllib.parse.urlsplit(loc).path



def _list(request, site, sid, section, need_titles, *, allow_empty=False, waiting=None):
    page = _get(request,site,f"/action/series/{sid}/manage")
    state = inventory(page,site,sid,section,allow_empty=allow_empty)
    if waiting:
        old = {str(i) for ids in waiting.get("prior_ids",{}).values() for i in ids}
        old.update(str(r.get("chapter_id")) for r in waiting["chapters"].values())
        needed = Counter(g["book"] for g in waiting["pending_push"] for row in g["rows"])
        if any(len(set(state["chapters"].get(b, []))-old)<count for b,count in needed.items()):
            raise HakoPublishError(cm.EXIT_CONFLICT,"HAKO_PENDING","Waiting for queued chapters",dict(incomplete=True))
    if need_titles and set(state["labels"]) != set(state["parents"]):
        _require(state["section"], "HAKO_SECTION_UNKNOWN")
        # Management links can consist solely of an eye icon.
        path = "/"+state["section"]+"/"+sid
        if state["urls"]:
            path = urllib.parse.urlsplit(next(iter(state["urls"].values()))).path.rsplit("/",1)[0]
        toc = _Contents(site)
        toc.feed(_get(request,site,path))
        toc.close()
        for cid,url,label in toc.rows:
            if cid in state["parents"]:
                _require(re.match("/"+state["section"]+"/"+sid+r"(?=[-/])",urllib.parse.urlsplit(url).path),"HAKO_SCOPE")
                state["labels"][cid] = label
                state["urls"][cid] = url
        _require(state["labels"].keys()==state["parents"].keys(),"HAKO_INCOMPLETE_TITLES")
    return state,page


def _check_new_chapters(rows, state):
    # The ledger and recovery use one chapter number per series across all books.
    titles = {_key(t) for t in state["labels"].values()}
    numbers = {_number(t) for t in state["labels"].values()}
    for row in rows:
        title, number = _key(row["title"]), int(row["chapter_num"])
        _require(title not in titles and number not in numbers,"HAKO_DUPLICATE")
        titles.add(title)
        numbers.add(number)


def _settle(state, ledger, release=()):
    """Match whole groups independently. Never recycle a chapter ID."""
    groups = ledger.get("pending_push",[])
    old = {str(cid) for ids in ledger.get("prior_ids",{}).values() for cid in ids}
    old.update(str(cid) for group in groups for cid in group.get("prior",[]))
    entries = ledger["chapters"]
    used = {str(e.get("chapter_id")) for e in entries.values()}
    by_title, by_number = defaultdict(list), defaultdict(list)
    owners = defaultdict(int)
    for cid,name in state["labels"].items():
        by_title[_key(name)].append(cid)
        by_number[_number(name)].append(cid)
    for group in groups:
        for row in group["rows"]:
            owners[_key(row["title"])] += 1
            owners[int(row["chapter_num"])] += 1
    pending, settled, missing, absent = [], [], [], []
    retryable = True
    for group in groups:
        book = group["book"]
        nums = [int(row["chapter_num"]) for row in group["rows"]]
        names = [_key(row["title"]) for row in group["rows"]]
        ids = [cid for name in names for cid in by_title[name]]
        matches = set(ids)
        numbered = {cid for i in nums for cid in by_number[i]}
        live = state["chapters"].get(book,[])
        ok = (book in state["chapters"] and all(owners[x]==1 for x in names+nums)
              and not matches.intersection(old | used) and not numbered-matches
              and all(len(by_title[t])<=1 for t in names)
              and all(not by_number[i] or by_number[i]==by_title[t] for i,t in zip(nums,names))
              and [cid for cid in live if cid in matches]==ids
              and all(str(i) not in entries or entries[str(i)].get("sync_status")=="deleted" for i in nums))
        if not ok or len(ids)!=len(nums):
            pending.append(group)
            retryable &= ok
            if ok:
                missing.extend(i for i,t in zip(nums,names) if not by_title[t])
                if not matches:
                    absent.append((group,set(nums)))
            continue
        for row,cid in zip(group["rows"],ids):
            num = str(row["chapter_num"])
            entries[num] = dict(entries.get(num,{}),title=row["title"],book_id=book,
                                chapter_id=cid,url=state["urls"][cid],sync_status="mapped")
            if row.get("pending_notes"):
                entries[num]["pending_notes"] = row["pending_notes"]
            _invalidate(entries[num])
            used.add(cid)
        settled.extend(nums)
    wanted = set(release)
    eligible = [g for g,nums in absent if nums <= wanted]
    valid = wanted == {int(r["chapter_num"]) for g in eligible for r in g["rows"]}
    if valid and wanted:
        pending = [g for g in pending if g not in eligible]
    if pending:
        ledger["pending_push"] = pending
    else:
        ledger.pop("pending_push",None)
        ledger.pop("prior_ids",None)
    result = dict(settled_chapters=settled,missing_chapters=sorted(set(missing)-wanted if valid else missing),
                  unsettled_groups=[[r["chapter_num"] for r in g["rows"]] for g in pending],
                  incomplete=retryable and bool(pending))
    _require(valid and (wanted or not pending),"HAKO_PENDING",details=result)
    return dict(result,released_chapters=sorted(wanted))


def _invalidate(entry):
    for key in ("remote_sha256","remote_verified","remote_verified_at"):
        entry.pop(key,None)


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def _new_book(state,pending):
    added = set(state["books"])-set(pending["prior"])
    _require(len(added)==1 and len(state["books"])==len(pending["prior"])+1,"HAKO_PENDING")
    book = added.pop()
    _require(pending.get("title") and state["titles"].get(book)==pending["title"],"HAKO_PENDING")
    return book


def _recheck_admin(request,site,state,ledger):
    pending = ledger["pending_admin"]
    cid,book,op = pending.get("id"),pending.get("book"),pending["op"]
    ids = pending.get("ids") if op=="move" and "ids" in pending else [cid]
    if op=="delete":
        _require(cid not in state["parents"],"HAKO_PENDING")
    elif op=="move":
        dest = pending.get("destination")
        missing = [i for i in ids if state["parents"].get(i)!=dest or state["control_counts"][i]!=1]
        _require(ids and dest and not missing,"HAKO_PENDING",details={"missing_ids":missing})
    elif op=="edit" or op.startswith("note-"):
        _require(state["parents"].get(cid)==book,"HAKO_PENDING")
        current,_ = _admin_editor(request,site,cid)
        if op=="edit":
            row = current["row"]
            if "author_attrs" in pending:
                if "notes_sha" in pending:
                    _require(_fingerprint(current["notes"])==pending["notes_sha"],"HAKO_PENDING")
                row = dict(row,content=_editor_html(row["content"],set(pending["author_attrs"])))
            elif pending.get("image_offsets"):
                _require(_fingerprint(current["notes"])==pending.get("notes_sha"),"HAKO_PENDING")
                # Accept numeric IDs assigned by the editor only at new image paragraphs.
                body = row["content"]
                assigned = re.compile(r'<p id="[0-9]+">(?=<img src=")')
                for offset in pending["image_offsets"]:
                    match = assigned.match(body,offset)
                    if match:
                        body = body[:offset]+"<p>"+body[match.end():]
                row = dict(row,content=body)
            _require(_fingerprint(row)==pending.get("expected"),"HAKO_PENDING")
        elif op=="note-delete":
            _require(pending.get("note_id") and pending["note_id"] not in current["notes"],"HAKO_PENDING")
        else:
            hits = [nid for nid,v in current["notes"].items() if _fingerprint(v)==pending.get("expected")
                    and (nid not in pending.get("prior",[]) if op=="note-create" else nid==pending.get("note_id"))]
            _require(len(hits)==1,"HAKO_PENDING")
            pending["note_id"]=hits[0]
    elif op in ("order-books","order-chapters"):
        order = state["books"] if op=="order-books" else state["chapters"].get(book)
        _require(order and _fingerprint(order)==pending.get("expected"),"HAKO_PENDING")
    elif op=="delete-book":
        ids = set(pending.get("ids", []))
        _require(ids.isdisjoint(state["parents"]), "HAKO_PENDING")
        _require(book not in state["books"] and (state["books"] or pending.get("prior")==[book]),"HAKO_PENDING")
    elif op=="create-book":
        pending["book_id"] = _new_book(state,pending)
    else:
        _require(op=="rename-book" and state["titles"].get(book)==pending.get("title") and pending.get("title"),"HAKO_PENDING")
    for e in ledger["chapters"].values():
        if str(e.get("chapter_id")) in ids:
            _invalidate(e)
            e["sync_status"]="deleted" if op in ("delete","delete-book") else "mapped"
            if op=="move":
                e["book_id"]=pending["destination"]
            if op=="edit":
                e["title"]=current["row"]["title"]
    ledger.pop("pending_admin")
    return {k:pending.get(k) for k in ("op","id","ids","note_id","book_id")}


def _read_map(value, path, code):
    try:
        doc = strict_json_loads(Path(path).read_text(encoding="utf-8-sig") if path else value)
    except (OSError,ValueError,TypeError):
        raise HakoPublishError(cm.EXIT_USAGE,code,"Invalid JSON mapping.") from None
    _require(isinstance(doc,dict) and all(re.fullmatch("[1-9][0-9]*(?:-[1-9][0-9]*)?" if code=="HAKO_BOOKS" else "[1-9][0-9]*",x) for x in doc),code)
    return doc


def _books(value, path, chapters):
    _require(not (value is not None and path is not None),"HAKO_BOOKS")
    if path is None and value is None:
        return {}
    allowed = set(map(str,chapters))
    if path is not None or value.lstrip().startswith("{"):
        doc = _read_map(value,path,"HAKO_BOOKS")
        _require(doc and all(re.fullmatch("[1-9][0-9]*",str(x)) for x in doc.values()),"HAKO_BOOKS")
        value = ",".join(f"{k}={v}" for k,v in doc.items())
    result = {}
    for item in value.split(","):
        m = re.fullmatch(r"([1-9]\d{0,17})(?:-([1-9]\d{0,17}))?=([1-9]\d*)",item.strip())
        _require(m,"HAKO_BOOKS")
        a,b = int(m[1]),int(m[2] or m[1])
        _require(0<=b-a<len(allowed)-len(result),"HAKO_BOOKS")
        for i in range(a,b+1):
            key = str(i)
            _require(key in allowed and key not in result,"HAKO_BOOKS")
            result[key] = m[3]
    return result


def _preflight(ws,args):
    nd = cm.get_novel_dir(ws,args.novel)
    site = args.site
    ledger = load_hako_ledger(nd,novel_id=args.novel,base_url=site)
    ref = args.series or str(ledger.get("series_id") or "")
    sid,section = series_ref(ref) if ref or args.subcommand!="pack" else ("",None)
    _require(ledger.get("novel_id")==args.novel and not ledger.get("series_id") or
             (ledger.get("novel_id")==args.novel and str(ledger["series_id"])==sid),"HAKO_LEDGER_SCOPE")
    if ledger.get("series_id") and ledger["base_url"]!=site and args.subcommand!="pack":
        _require(urllib.parse.urlsplit(args.series or "").netloc.lower()==urllib.parse.urlsplit(site).netloc.lower(),"HAKO_LEDGER_SCOPE")
    saved = ledger.get("section") if ledger.get("series_id") else None
    _require(not saved or not section or saved==section,"HAKO_SECTION_DRIFT")
    section = section or saved
    action = args.subcommand
    if args.book is not None:
        args.book = book_ref(args.book)
    chapters = selected(args.chapters) if args.chapters is not None else []
    books, illustrations, move_ids = {}, {}, []
    def map_path(value):
        if value is None:
            return None
        _require(value.strip(),"HAKO_RANGE")
        try:
            return cm.check_input_path(value,ws,novel_id=args.novel,allow_external=True)
        except (cm.UNTWError,ValueError,OSError):
            raise HakoPublishError(cm.EXIT_USAGE,"HAKO_SCOPE","Check the input map path and novel.") from None

    if action=="pull":
        _require(sum(map(bool,(chapters,args.all,args.book)))==1,"HAKO_RANGE")
        _require(args.format=="epub" or not (args.cover or args.author),"HAKO_RANGE")
    if args.release_missing is not None:
        _require(action=="map" and not (chapters or args.book or args.category),"HAKO_RANGE")
        selected(args.release_missing)
        _require(ledger.get("pending_push"),"HAKO_PENDING")
    if action in ("push","pack"):
        books = _books(args.books,map_path(args.books_file),chapters)
        _require(re.fullmatch("[1-9][0-9]*",args.book) if args.book is not None else action=="pack" or len(books)==len(chapters),
                 "HAKO_BOOKS")
        if args.file is not None:
            _require(not args.batch and args.file.strip(),"HAKO_RANGE")
            _require(cm.assert_no_junction_escape(Path(args.file).absolute(),nd).is_file(),"HAKO_FILE_RANGE")
    if action=="edit" and (args.image is not None or args.images_file is not None):
        args.allow_image_change = True
    if args.images is not None or args.images_file is not None:
        illustrations = _read_map(None,map_path(args.images if args.images is not None else args.images_file),"HAKO_IMAGE_ANCHOR")
        for items in illustrations.values():
            _require(isinstance(items,list) and all(isinstance(item,dict) and
                     all(isinstance(item.get(key),str) for key in ("source","after","before"))
                     and item["source"].strip() and (item["before"].strip() or item["after"].strip())
                     for item in items),"HAKO_IMAGE_ANCHOR")
        if action in ("push","pack"):
            illustrations = {str(k):illustrations[str(k)] for k in chapters if str(k) in illustrations}
            for items in illustrations.values():
                for item in items:
                    raw = item["source"].strip()
                    if re.fullmatch(r'[^\\/:<>*?"|\x00-\x1f]+',raw) and Path(raw).suffix.lower() in _IMGBB_ALLOWED_EXTS:
                        raw = "assets/"+raw
                    item["source"] = raw
        else:
            _require(args.allow_image_change and args.id and not any(getattr(args,k,None) is not None
                     for k in ("edits_file","image","replace_url","before","after","left","right","title","note_id","attach","detach"))
                     and not args.replace_all,"HAKO_IMAGE_CHANGE")
            nums = [i for i,e in ledger["chapters"].items() if str(e.get("chapter_id"))==args.id]
            _require(len(nums)==1 and nums==list(illustrations) and illustrations[nums[0]],"HAKO_SCOPE")
    if getattr(args,"op",None)=="move":
        _require(sum(x is not None for x in (args.id,args.ids,args.chapters))==1 and
                 re.fullmatch("[1-9][0-9]*",args.destination or ""),"HAKO_SCOPE")
        if chapters:
            _require(len(chapters)<=500,"HAKO_SCOPE")
            owners = Counter(str(e.get("chapter_id")) for e in ledger["chapters"].values())
            move_ids = [str(ledger["chapters"].get(str(i),{}).get("chapter_id")) for i in chapters]
            _require(all(owners[cid]==1 for cid in move_ids),"HAKO_SCOPE")
        else:
            move_ids = (args.ids or args.id or "").split(",")
        _require(1<=len(move_ids)<=500 and len(move_ids)==len(set(move_ids)) and
                 all(re.fullmatch("[1-9][0-9]*",cid) for cid in move_ids),"HAKO_SCOPE")
    elif action=="admin":
        _require(args.ids is None and not chapters,"HAKO_SCOPE")
    batch_items = None
    if action == "edit":
        _edit_flags(args.occurrence,args.drop_paragraph,args.edge,args.replace_all)
        if args.occurrence or args.drop_paragraph:
            _require(args.before is not None and args.edits_file is None,"HAKO_EDIT_TEXT")
        if args.edits_file is not None:
            _require(
                not any(
                    getattr(args, k, None)
                    for k in ("id", "before", "after", "left", "right", "title", "note_id", "attach", "detach", "image", "replace_url", "replace_all", "allow_image_change")
                ),
                "HAKO_EDIT_TEXT",
            )
            batch_items = _parse_edits_file(nd, args.edits_file, ledger, args.reason)
        else:
            _require(args.id and re.fullmatch("[1-9][0-9]*",args.id),"HAKO_SCOPE")
            _require(illustrations or args.image or args.title or args.before is not None or
                     args.attach or args.detach,"HAKO_EDIT_TEXT")
    return nd,ledger,sid,section,batch_items,books,illustrations,move_ids


class _EditorText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.issues = [], set()

    def handle_data(self,text):
        self.parts.append(text)

    def handle_starttag(self,tag,attrs):
        if tag=="br":
            self.parts.append("\n")
        elif tag=="img":
            a = dict(attrs)
            url = a.get("src") or ""
            if url.startswith(("https://","http://")):
                self.parts.append(f'[{a.get("alt") or "Ảnh"}] {url}')
            else:
                self.issues.add("image")
        elif tag=="a":
            self.parts.append((dict(attrs).get("href") or "")+" ")
        elif tag not in {"p","span","div","em","strong","b","i","u","blockquote"}:
            self.issues.add(tag)

    def handle_endtag(self,tag):
        if tag in {"p","div","blockquote"}:
            self.parts.append("\n")


def _pull_text(doc):
    parser = _EditorText()
    parser.feed(doc["row"]["content"])
    parser.close()
    source = "".join(parser.parts)
    if inline_notes.OPEN_MARKER in source:
        parser.issues.add("literal note marker")
        source = source.replace(inline_notes.OPEN_MARKER, "[[note：")
    seen = set()
    def expand(match):
        nid = match[1]
        text = doc["notes"].get(nid)
        if text is not None:
            seen.add(nid)
        if isinstance(text,str) and text.strip() and "]]" not in text and inline_notes.OPEN_MARKER not in text:
            marker = "[[note: "+text+"]]"
            try:
                spans = inline_notes.validate_inline_notes(marker)
                if len(spans)==1 and spans[0].end==len(marker) and text.count("(")==text.count(")") and text.count("[")==text.count("]"):
                    return marker
            except inline_notes.InlineNoteError:
                pass
        parser.issues.add("missing or invalid note "+nid)
        return match[0]
    body = re.sub(r"\[note(\d+)\]",expand,source).strip()
    if doc["notes"].keys()-seen:
        parser.issues.add("orphan notes")
    if not body:
        parser.issues.add("empty")
    return body,sorted(parser.issues)


def _pull(request,nd,sid,section,args):
    """Read authenticated editors or a verified local copy. Never change the publication ledger."""
    from core.workflow.helpers import export
    site = args.site
    root = cm.assert_no_junction_escape(nd/"publish"/"pull"/urllib.parse.urlsplit(site).hostname/sid,nd)
    path = cm.assert_no_junction_escape(root/"pull_state.json",nd)
    index = json.loads(cm.read_utf8_strict(path)) if path.exists() else {"sha":{}}
    if args.rebuild:
        _require("chapters" in index,"HAKO_PULL_CACHE")
        state = index
    else:
        state,_ = _list(request,site,sid,section,bool(args.chapters),allow_empty=True)
    if args.book:
        _require(args.book in state["chapters"],"HAKO_WRONG_BOOK")
        ids = state["chapters"][args.book]
    elif args.chapters:
        ids = list(_map({"chapters":{}},state,selected(args.chapters)).values())
    else:
        ids = [cid for b in state["books"] for cid in state["chapters"][b]]
    _require(len(set(ids))==len(ids) and all(re.fullmatch("[1-9][0-9]*",cid) for cid in ids),"HAKO_SCOPE")
    info = dict(series=sid,count=len(ids),ids=ids[:50],cached=0,read=0)
    if not args.apply or not ids:
        return info
    opts = export.cover_options(args,nd)
    if not args.rebuild:
        root.mkdir(parents=True,exist_ok=True)
        cached_titles = {cid:title for cid,title in index.get("labels",{}).items()
                         if cid in state["parents"] and cid in index["sha"]}
        index.update({k:state[k] for k in ("books","chapters","parents","urls")})
        index["labels"] = cached_titles | state["labels"]
    chapters,issues = [],{}
    for pos,cid in enumerate(ids):
        file = cm.assert_no_junction_escape(root/(cid+".json"),nd)
        if not args.refresh and file.is_file() and cm.sha256_file(file)==index["sha"].get(cid):
            doc = json.loads(cm.read_utf8_strict(file))
            _require(doc["row"]["chapter_id"]==cid,"HAKO_PULL_CACHE")
            index["labels"][cid] = doc["row"]["title"]
            info["cached"]+=1
        else:
            _require(not args.rebuild,"HAKO_PULL_CACHE",details={"id":cid})
            try:
                doc,_ = _admin_editor(request,site,cid)
            except HakoPublishError as exc:
                exc.details = dict(exc.details or {},id=cid,downloaded=pos,remaining=len(ids)-pos)
                raise
            except Exception as exc:
                raise HakoPublishError(cm.EXIT_IO, "HAKO_PULL_INTERRUPTED",
                    "Resume the download with the same selection.",
                    dict(id=cid, downloaded=pos, remaining=len(ids)-pos, cause=type(exc).__name__)) from None
            cm.atomic_write_json(file,doc)
            index["sha"][cid] = cm.sha256_file(file)
            index["labels"][cid] = doc["row"]["title"]
            cm.atomic_write_json(path,index)
            info["read"]+=1
        body,problems = _pull_text(doc)
        if problems:
            issues[cid] = problems
        title = doc["row"]["title"]
        chapters.append((int(cid),title,title+"\n"+body))
    if not args.rebuild:
        cm.atomic_write_json(path,index)
    name = "Hako "+sid
    if args.format=="epub":
        data = export._build_epub3_bytes(title=name,lang="vi",book_uuid="urn:uuid:"+str(export.uuid.uuid5(export.uuid.NAMESPACE_URL,site+"/"+sid)),chapters=chapters,**opts)
        suffix = "epub"
    elif args.format=="markdown":
        data = export._render_markdown_chapters(chapters)
        suffix = "md"
    else:
        data = ("\n\n".join(raw for _,_,raw in chapters)+"\n").encode("utf-8")
        suffix = "txt"
    digest = hashlib.sha256(data).hexdigest()
    out = cm.assert_no_junction_escape(root/f"{sid}_{digest[:16]}.{suffix}",nd)
    if not out.exists():
        cm.atomic_write_bytes(out,data,allowed_root=nd,expected_before=None)
    _require(cm.sha256_file(out)==digest,"HAKO_PULL_CACHE")
    return dict(info,complete=not issues,issue_count=len(issues),issues=dict(list(issues.items())[:20]),
                output=str(out),sha256=digest)


def execute(ws,args,request,events,prepared=None):
    nd,ledger,sid,section,batch_items,books,illustrations,move_ids = prepared or _preflight(ws,args)
    site,action,write = args.site,args.subcommand,args.apply
    if prepared and (ledger.get("series_id") or get_hako_ledger_path(nd).exists()):
        _require(load_hako_ledger(nd,novel_id=args.novel,base_url=site)==ledger,"HAKO_LEDGER_DRIFT")
    if action=="pull":
        return _pull(request,nd,sid,section,args)
    mirror = bool(ledger.get("series_id") and ledger["base_url"]!=site)
    if batch_items is not None:
        can_cache = bool(not mirror and ledger.get("series_id") and ledger.get("section") and not ledger.get("pending_push") and not ledger.get("pending_admin"))
        parents_map: dict[str, str] = {}
        chapters_map: dict[str, list[str]] = {}
        if can_cache:
            for item in batch_items:
                hits = [e for e in ledger["chapters"].values() if str(e.get("chapter_id")) == item["id"]]
                if len(hits) == 1 and hits[0].get("book_id"):
                    bk = str(hits[0]["book_id"])
                    parents_map[item["id"]] = bk
                    chapters_map.setdefault(bk, []).append(item["id"])
                else:
                    can_cache = False
                    break
        if can_cache:
            _require(not section or section == ledger["section"], "HAKO_SECTION_DRIFT")
            state = dict(parents=parents_map, chapters=chapters_map, section=ledger["section"])
            page = ""
        else:
            state, page = _list(request, site, sid, section, False)
    else:
        cached = [e for e in ledger["chapters"].values() if args.id and str(e.get("chapter_id"))==args.id]
        if (not mirror and action=="edit" and len(cached)==1 and cached[0].get("book_id") and ledger.get("series_id")
                and ledger.get("section") and not ledger.get("pending_push")):
            target = str(cached[0]["book_id"])
            _require(not section or section==ledger["section"],"HAKO_SECTION_DRIFT")
            state = dict(parents={args.id:target},chapters={target:[args.id]},section=ledger["section"])
            page = ""
        else:
            need_titles = action in ("push","map") or bool(move_ids and args.chapters)
            state,page = _list(request,site,sid,section,need_titles,
                               allow_empty=action=="map" or (action=="admin" and args.op=="create-book"))
    section = state["section"] or section
    if state.get("books")==[]:
        _require(not (ledger.get("pending_push") or args.release_missing or
                      (action!="map" and any(e.get("sync_status")=="pending_delete" for e in ledger["chapters"].values()))) and
                 (not ledger.get("pending_admin") or ledger["pending_admin"]["op"]=="delete-book"), "HAKO_PENDING")
    _require(section or action=="map" or (action=="admin" and args.op in
             ("create-book","rename-book","delete-book","order-books")),"HAKO_SECTION_UNKNOWN")
    if mirror:
        _require(section and state.get("section")==section and all(
            state["parents"].get(str(e["chapter_id"]))==str(e["book_id"])
            for e in ledger["chapters"].values() if e.get("chapter_id") and e.get("book_id")
            and e.get("sync_status") not in ("deleted","pending_delete")), "HAKO_LEDGER_SCOPE")
    ledger.update(series_id=sid,base_url=site,section=section)
    if args.category:
        _require(not ledger.get("category") or args.category==ledger["category"],"HAKO_CATEGORY")
        ledger["category"]=args.category

    def save():
        if write:
            save_hako_ledger(nd,ledger)

    def resolve(src):
        def observe(status,headers,seconds):
            events.append(dict(method="POST",path="ImgBB",status=status,seconds=round(seconds,3),
                               limits={k:v for k,v in headers.items() if k.lower().startswith("x-ratelimit-")}))
        return resolve_image(ws,nd,ledger,src,apply=write,upload=lambda key,data:upload_imgbb(key,data,observe=observe))

    recovery = None
    if ledger.get("pending_admin"):
        _require(action=="map","HAKO_PENDING")
        recovery = _recheck_admin(request,site,state,ledger)
        save()
    if ledger.get("pending_push") or args.release_missing:
        _require(action=="map","HAKO_RECHECK_MAP")
        try:
            recovery = _settle(state,ledger,selected(args.release_missing) if args.release_missing else ())
        except HakoPublishError as exc:
            if (exc.details or {}).get("settled_chapters"):
                save()
            raise
    if action=="map":
        mapping = _map(ledger,state,selected(args.chapters),args.book) if args.chapters else {}
        unresolved = []
        if not args.chapters and not args.release_missing:
            for num,entry in list(ledger["chapters"].items()):
                if entry.get("sync_status")!="submitted" or (args.book and str(entry.get("book_id"))!=args.book):
                    continue
                try:
                    _map(ledger,state,[int(num)],args.book)
                except (ValueError,HakoPublishError):
                    unresolved.append(num)
        for e in ledger["chapters"].values():
            if e.get("sync_status")=="pending_delete" and str(e.get("chapter_id")) not in state["parents"]:
                e["sync_status"]="deleted"
        if mapping or args.category or write:
            save()
        return dict(section=section,series=sid,books=state["titles"],chapters=state["chapters"],
                    pending_notes=[i for i,e in ledger["chapters"].items() if e.get("pending_notes")],
                    labels=state["labels"],mapping=mapping,recovered=recovery,unresolved=unresolved)

    book,cid = args.book,args.id
    if cid:
        _require(cid in state["parents"] and (not book or state["parents"][cid]==book),"HAKO_WRONG_BOOK")
        book = state["parents"][cid]
    base = dict(site=site,series=sid,book=book)
    if action=="push":
        original = input_rows(ws,nd,args)
        missing = []
        resume = []
        rows = [dict(row) for row in original]
        keys = {str(r["chapter_num"]) for r in rows}
        _require(set(illustrations)<=keys and set(books)<=keys,"HAKO_RANGE")
        for row in rows:
            n = str(row["chapter_num"])
            row["book"] = books.get(n,book)
            _require(row["book"] in state["chapters"],"HAKO_WRONG_BOOK")
            _prepare_body(row,illustrations.get(n,[]))
            old = ledger["chapters"].get(n)
            if old and old.get("pending_notes"):
                _require(old["book_id"]==row["book"] and state["parents"].get(old["chapter_id"])==row["book"]
                         and old["title"]==row["title"],"HAKO_SOURCE_DRIFT")
                resume.append((row,old))
            else:
                _require(not old or (old.get("sync_status")=="deleted" and args.repost and
                     str(old.get("chapter_id")) not in state["parents"]),"HAKO_DUPLICATE")
            row["images"] = illustrations.get(n,[])
            if not row["images"]:
                row["text"] = cm.format_hako_body(cm.trim_orphan_scene(row["text"]))
            def preview(src):
                url = _preview_picture(ws,nd,ledger,src,None if write else missing)
                if write and url.startswith(IMGBB_PREVIEW_URL_PREFIX):
                    imgbb_key(ws)
                return url
            _,pending = _split_notes(_render(row["text"],row["images"],preview))
            if old and old.get("pending_notes"):
                _require(pending and all(pending[k]==old["pending_notes"][k] for k in ("parts","notes")),
                         "HAKO_SOURCE_DRIFT")
        summary = []
        all_rows = rows
        rows = [r for r in rows if not any(r is rr for rr,_ in resume)]
        _check_new_chapters(rows,state)
        chunks = list(groups(rows))
        for row,entry in resume:
            summary.append(dict(op="attach-notes",book=row["book"],chapters=[row["chapter_num"]]))
            if write:
                _attach_notes(request,site,entry,save)
        for ix,(op,chunk) in enumerate(chunks):
            target = chunk[0]["book"]
            summary.append(dict(op=op,book=target,chapters=[r["chapter_num"] for r in chunk]))
            if not write:
                continue
            _require(input_rows(ws,nd,args)==original,"HAKO_SOURCE_DRIFT")
            pending = None
            job = dict(base,op=op,book=target,rows=chunk)
            if op=="create":
                row = chunk[0]
                body,pending = _split_notes(_render(row["text"],row["images"],resolve))
                job.update(title=row["title"],content=body)
            plan,token,upload = _admin_form(request,job,state,page,None)
            ledger.setdefault("prior_ids",{}).setdefault(target,state["chapters"][target])
            ledger.setdefault("pending_push",[]).append(dict(book=target,
                rows=[dict(title=r["title"],chapter_num=r["chapter_num"]) for r in chunk]))
            if pending:
                ledger["pending_push"][-1]["rows"][0]["pending_notes"] = pending
            save()
            unsent = [r["chapter_num"] for _,later in chunks[ix+1:] for r in later]
            try:
                ack = _submit_admin(request,job,plan,token,upload)
            except HakoPublishError as exc:
                exc.details = dict(exc.details or {},unsent_chapters=unsent)
                if exc.code=="HAKO_UNKNOWN_SUBMIT":
                    try:
                        end,_ = _list(request,site,sid,section,True)
                        exc.details.update(_settle(end,ledger))
                    except HakoPublishError as check:
                        exc.details.update(check.details or {})
                    save()
                raise
            if isinstance(ack,dict):
                if events:
                    events[-1]["batch_ack"] = ack
            elif unsent and not pending:
                continue
            committed = []
            for delay in (0,2,3,5):
                if delay:
                    time.sleep(delay)
                try:
                    state,page = _list(request,site,sid,section,True,waiting=ledger if isinstance(ack,dict) and delay!=5 else None)
                    _settle(state,ledger)
                    break
                except HakoPublishError as exc:
                    details = exc.details or {}
                    committed.extend(details.get("settled_chapters",[]))
                    incomplete = exc.code=="HAKO_INCOMPLETE_TITLES" or (
                        exc.code=="HAKO_PENDING" and details.get("incomplete"))
                    if not incomplete or delay==5:
                        exc.details = dict(details,unsent_chapters=unsent,settled_chapters=committed)
                        save()
                        raise
            save()
            if pending:
                try:
                    _attach_notes(request,site,ledger["chapters"][str(chunk[0]["chapter_num"])],save)
                except HakoPublishError as exc:
                    exc.details = dict(exc.details or {},unsent_chapters=unsent)
                    raise
            elif op=="create" and row["images"]:
                entry = ledger["chapters"][str(row["chapter_num"])]
                created,_ = _admin_editor(request,site,entry["chapter_id"])
                _require(created["row"]["title"]==row["title"] and
                         _same_created_html(created["row"]["content"],body),"HAKO_EDITOR_DRIFT")
            if unsent:
                _check_new_chapters((row for _,later in chunks[ix+1:] for row in later),state)
        result = dict(groups=summary, ps_removed=[r["chapter_num"] for r in original if "original_text" in r], mapped={str(r["chapter_num"]):ledger["chapters"][str(r["chapter_num"])]["chapter_id"]
                                           for r in all_rows} if write else {})
        if missing:
            result["warnings"] = ["Add missing images before publishing: "+", ".join(missing)]
        return result
    if batch_items is not None:
        _require(not ledger.get("pending_admin"), "HAKO_PENDING")
        resolved_items = []
        for item in batch_items:
            icid = item["id"]
            req_book = item["book"] or args.book
            _require(icid in state["parents"] and (not req_book or state["parents"][icid] == req_book), "HAKO_WRONG_BOOK")
            tbook = state["parents"][icid]
            ents = [e for e in ledger["chapters"].values() if str(e.get("chapter_id")) == icid]
            _require(
                not any(e.get("sync_status") in ("pending", "deleted", "pending_delete") or e.get("pending") or e.get("pending_notes") for e in ents),
                "HAKO_PENDING",
            )
            resolved_items.append((item, tbook, ents))
        results = []
        budget = 24
        for idx, (item, tbook, ents) in enumerate(resolved_items):
            icid = item["id"]
            try:
                job = dict(
                    site=site, series=sid, book=tbook, op="edit", reason=item["reason"],
                    edits=item["edits"], title=item["title"], left=None, right=None, allow_image_change=False,
                )
                if not write:
                    job["samples"] = []
                plan, token, upload = _admin_form(request, job, state, page, icid)
                reps = int(plan.get("replacements") or 0)
                if plan.get("noop"):
                    results.append(dict(id=icid, chapter=item["chapter"], state="noop", replacements=0))
                    continue
                if not write:
                    samples = job["samples"][:budget]
                    budget -= len(samples)
                    results.append(dict(id=icid, chapter=item["chapter"], state="preview", replacements=reps,
                                        samples=samples, omitted_hits=reps-len(samples)))
                    continue
                ledger["pending_admin"] = dict(
                    op="edit", book=tbook, id=icid,
                    **_pending_edit(plan),
                )
                save()
                _submit_admin(request, job, plan, token, upload)
                for entry in ents:
                    _invalidate(entry)
                    if entry.get("sync_status")!="mapped":
                        entry["sync_status"] = "submitted"
                    entry["title"] = plan["fields"]["title"]
                ledger.pop("pending_admin")
                save()
                results.append(dict(id=icid, chapter=item["chapter"], state="submitted", replacements=reps))
            except HakoPublishError as exc:
                exc.details = dict(
                    exc.details or {},
                    completed=results,
                    failed_id=icid,
                    remaining_ids=[x[0]["id"] for x in resolved_items[idx + 1:]],
                )
                raise
        return dict(
            op="edit-batch",
            edited=sum(1 for r in results if r["state"] in ("submitted", "preview")),
            noop=sum(1 for r in results if r["state"] == "noop"),
            total_replacements=sum(r["replacements"] for r in results),
            results=results,
        )
    op = "edit" if action=="edit" else args.op
    job = dict(base,op=op,reason=args.reason,left=args.left,right=args.right,allow_image_change=args.allow_image_change,
               replace_all=bool(getattr(args,"replace_all",False)))
    for key in ("occurrence","edge","drop_paragraph","if_present","before","after","note_id","content","title","destination","attach","detach","replace_url"):
        if getattr(args,key,None) is not None:
            job[key] = getattr(args,key)
    if args.order:
        job["order"] = args.order.split(",")
    if args.image:
        _require(op=="edit" and args.allow_image_change,"HAKO_IMAGE_LOCK")
        job["image"] = resolve_image(ws,nd,ledger,args.image,apply=False)
    if move_ids:
        job["ids"] = move_ids
        if args.chapters:
            counts = Counter(_number(label) for label in state["labels"].values())
            for num,i in zip(selected(args.chapters),move_ids):
                entry = ledger["chapters"][str(num)]
                _require(str(entry.get("book_id"))==state["parents"].get(i) and
                         counts[num]==1 and _number(state["labels"].get(i,""))==num,"HAKO_MAP_CONFLICT")
    if illustrations:
        job["images"] = [dict(item,url=resolve_image(ws,nd,ledger,item["source"],apply=False))
                         for item in next(iter(illustrations.values()))]
    targets = set(state["chapters"].get(book, [])) if op=="delete-book" else set(move_ids or [cid])
    entries = [e for e in ledger["chapters"].values() if str(e.get("chapter_id")) in targets]
    _require(not any(e.get("sync_status") in ("pending","deleted","pending_delete") or e.get("pending") or e.get("pending_notes") for e in entries),
             "HAKO_PENDING")
    if not write and op=="edit":
        job["samples"] = []
    plan,token,upload = _admin_form(request,job,state,page,cid)
    if plan.get("noop") or not write:
        out = dict(op=op,noop=bool(plan.get("noop")))
        if op=="delete-book":
            out.update(book_id=book,chapter_count=len(targets))
        if op == "edit":
            out["replacements"] = int(plan.get("replacements") or 0)
            if not write:
                out.update(samples=job["samples"], omitted_hits=max(0,out["replacements"]-len(job["samples"])))
        return out
    if args.image or illustrations:
        if illustrations:
            for item in job["images"]:
                item["url"] = resolve(item["source"])
        else:
            job["image"] = resolve(args.image)
        before = plan["before"]
        plan["fields"].update(_edit(before["row"],before["notes"],job))
    _require(not ledger.get("pending_admin"),"HAKO_PENDING")
    pending = ledger["pending_admin"] = dict(op=op,book=book,id=cid)
    if op=="edit":
        pending.update(_pending_edit(plan))
        if illustrations or args.image:
            pending.update(notes_sha=_fingerprint(plan["before"]["notes"]))
    elif op.startswith("note-"):
        pending.update(note_id=args.note_id,expected=_fingerprint(args.content),prior=list(plan["before"]["notes"]))
    elif op.startswith("order-"):
        pending["expected"]=_fingerprint(job["order"])
    elif op=="move":
        pending.update(destination=args.destination,ids=move_ids)
    elif op in ("create-book","delete-book"):
        pending["prior"]=state["books"]
        if op=="delete-book":
            pending["ids"]=state["chapters"][book]
        if op=="create-book":
            pending["title"]=args.title
    elif op=="rename-book":
        pending["title"]=args.title
    save()
    reply = _submit_admin(request,job,plan,token,upload)
    result = dict(op=op,id=cid,state="submitted")
    if op == "edit":
        result["replacements"] = int(plan.get("replacements") or 0)
    if move_ids or illustrations or args.image:
        end = _list(request,site,sid,section,False)[0] if move_ids else state
        _recheck_admin(request,site,end,ledger)
        save()
        return dict(result,state="verified",ids=move_ids) if move_ids else dict(result,state="verified")
    if op in ("delete","delete-book","order-books","order-chapters","create-book","rename-book"):
        end,_ = _list(request,site,sid,section,False,
                      allow_empty=op=="delete-book" and state["books"]==[book])
        if op=="delete":
            result["state"] = "pending_delete" if cid in end["parents"] else "deleted"
        elif op.startswith("order-"):
            _require((end["books"] if op=="order-books" else end["chapters"][book])==job["order"],"HAKO_ORDER_DRIFT")
        elif op=="delete-book":
            result.update(book_id=book,chapter_count=len(targets))
            if book not in end["books"]:
                _recheck_admin(request,site,end,ledger)
                save()
                return dict(result,state="deleted")
            result["state"]="pending_delete"
        elif op=="rename-book":
            _require(end["titles"].get(book)==args.title,"HAKO_PENDING")
        else:
            result["book_id"] = _new_book(end,pending)
    elif op.startswith("note-"):
        current,_ = _admin_editor(request,site,cid)
        if op=="note-create":
            new = set(current["notes"])-set(plan["before"]["notes"])
            _require(len(new)==1,"HAKO_NOTE_ID")
            result["note_id"] = new.pop()
        nid = result.get("note_id",args.note_id)
        _require((nid not in current["notes"]) if op=="note-delete" else
                 current["notes"].get(nid)==args.content,"HAKO_NOTE_DRIFT")
    for entry in entries:
        _invalidate(entry)
        if op in ("delete","delete-book") or entry.get("sync_status")!="mapped":
            entry["sync_status"]=result["state"]
        if op=="edit":
            entry["title"]=plan["fields"]["title"]
    ledger.pop("pending_admin")
    save()
    return result



def build_parser():
    p = argparse.ArgumentParser(prog="publish")
    p.add_argument("--workspace",default=".")
    p.add_argument("--json",action="store_true")
    subs = p.add_subparsers(dest="subcommand",required=True)
    for name in ("map","push","pack","edit","pull","admin"):
        sub = subs.add_parser(name)
        sub.add_argument("--workspace",default=argparse.SUPPRESS)
        sub.add_argument("--json",action="store_true",default=argparse.SUPPRESS)
        sub.add_argument("--novel",required=name!="admin")
        sub.add_argument("--series",help="Hako series URL, manage URL, or series ID")
        sub.add_argument("--site")
        sub.add_argument("--category",choices=("convert","translation","original"))
        sub.add_argument("--book")
        if name=="pack":
            sub.add_argument("--out",help="JSON destination under the novel directory")
        else:
            sub.add_argument("--apply",action="store_true")
        if name in ("push","pack","map","pull"):
            sub.add_argument("--chapters",required=name in ("push","pack"))
        if name=="pull":
            sub.add_argument("--all",action="store_true")
            sub.add_argument("--format",choices=("txt","markdown","epub"),default="txt")
            sub.add_argument("--cover")
            sub.add_argument("--author")
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--refresh",action="store_true",help="Re-read selected chapters from your editor")
            mode.add_argument("--rebuild",action="store_true",help="Use saved chapters offline")
        if name=="map":
            sub.add_argument("--release-missing",metavar="CHAPTERS")
            sub.add_argument("--import-inventory",metavar="FILE")
        if name in ("push","pack"):
            sub.add_argument("--books-file")
            sub.add_argument("--file",help="Hako TXT from the selected novel")
            sub.add_argument("--batch")
            sub.add_argument("--edition")
            sub.add_argument("--images",help="JSON file: chapter to list of source, after, before")
            sub.add_argument("--books",help="JSON mapping or 249=49794,250-252=49795")
            if name=="push":
                sub.add_argument("--repost",action="store_true")
        if name in ("edit","admin"):
            sub.add_argument("--id")
            sub.add_argument("--reason",default="Correction" if name=="edit" else "N/A")
            sub.add_argument("--title")
            sub.add_argument("--note-id")
        if name=="edit":
            sub.add_argument("--before")
            sub.add_argument("--after")
            sub.add_argument("--left",default=None)
            sub.add_argument("--right",default=None)
            sub.add_argument("--replace-all",action="store_true")
            sub.add_argument("--occurrence",type=int,help="Nth matching text after anchors, starting at 1")
            sub.add_argument("--drop-paragraph",action="store_true")
            sub.add_argument("--edge",choices=["first","last"])
            sub.add_argument("--if-present",action="store_true")
            sub.add_argument("--edits-file",help="JSON list of chapter edits (1 GET + 1 POST per chapter)")
            sub.add_argument("--attach")
            sub.add_argument("--detach",action="store_true",default=None)
            sub.add_argument("--allow-image-change",action="store_true")
            sub.add_argument("--images-file")
            sub.add_argument("--image")
            sub.add_argument("--replace-url")
        if name=="admin":
            sub.add_argument("--stdin",action="store_true")
            sub.add_argument("op",choices=("set-imgbb-key","doctor","login","delete","create-book","rename-book","delete-book",
                "note-create","note-edit","note-delete","order-books","order-chapters","move"))
            sub.add_argument("--content")
            sub.add_argument("--order")
            sub.add_argument("--destination")
            sub.add_argument("--ids")
            sub.add_argument("--chapters")
    p.set_defaults(chapters=None,images=None,images_file=None,release_missing=None,id=None,left=None,right=None,allow_image_change=False,image=None,order=None,replace_all=False,edits_file=None)
    return p


def _dispatch(argv):
    args = build_parser().parse_args(argv)
    ws = cm.resolve_workspace(args.workspace)
    events = []
    start = time.monotonic()
    try:
        if getattr(args,"op",None)=="set-imgbb-key":
            _require(args.stdin,"IMGBB_STDIN_REQUIRED")
            save_imgbb_key(ws,sys.stdin.read().rstrip("\r\n"))
            return cm.EXIT_OK, dict(status="OK",op=args.op),args.json
        if args.subcommand=="pack" or getattr(args,"import_inventory",None):
            data = _pack(ws,args) if args.subcommand=="pack" else _import_inventory(ws,args)
            return cm.EXIT_OK, dict(status="OK",**data),args.json
        if getattr(args,"op",None)=="doctor":
            try:
                cfg = load_hako_config(ws)
                profile = os.path.normcase(os.path.realpath(cfg["browser_profile_dir"]))
                low,high = cfg["delay_min_sec"],cfg["delay_max_sec"]
                pacing = cfg.get("pacing","adaptive")
                if (type(low) not in (float,int) or type(high) not in (float,int)
                        or not 0<low<=high<=3600 or pacing not in ("adaptive","fixed")):
                    raise ValueError
                data = dict(playwright_installed=bool(check_playwright_available()),
                            config_exists=(ws/"user_config/hako_config.json").is_file(),
                            imgbb_configured=bool(_imgbb_validate_key(os.getenv(IMGBB_ENV_KEY),allow_empty=True) or
                                                  _imgbb_validate_key(cfg.get(IMGBB_CONFIG_KEY),allow_empty=True)),
                            base_url=validate_hako_base_url(cfg["base_url"]),
                            browser_profile_exists=Path(profile).is_dir(),
                            browser_profile_id=hashlib.sha256(profile.encode()).hexdigest()[:12],
                            pacing=pacing,delay_min_sec=low,delay_max_sec=high)
            except Exception:
                raise HakoPublishError(cm.EXIT_USAGE,"INVALID_HAKO_CONFIG","Check Hako settings.") from None
        else:
            cfg = load_hako_config(ws)
            host = urllib.parse.urlsplit(args.series or "").netloc
            if host:
                series_ref(args.series)
            args.site = validate_hako_base_url(args.site or ("https://"+host if host else cfg["base_url"]))
            _require(not host or urllib.parse.urlsplit(args.site).netloc.lower()==host.lower(),"HAKO_LEDGER_SCOPE")
            options = {"channel":cfg["browser_channel"]} if cfg.get("browser_channel") else {}
            if getattr(args,"op",None)=="login":
                profile = Path(cfg["browser_profile_dir"])
                _require(args.site.startswith("https://"),"HAKO_PROFILE")
                require_playwright_or_fail()
                with _profile_lock(profile,args), importlib.import_module("playwright.sync_api").sync_playwright() as pw:
                    ctx = pw.chromium.launch_persistent_context(str(profile),headless=False,**options)
                    try:
                        tab = ctx.pages[0] if ctx.pages else ctx.new_page()
                        tab.goto(args.site+"/login")
                        tab.wait_for_url(lambda url: urllib.parse.urlsplit(url).netloc==urllib.parse.urlsplit(args.site).netloc
                                         and not urllib.parse.urlsplit(url).path.startswith("/login"),timeout=300000)
                    finally:
                        ctx.close()
                return cm.EXIT_OK, dict(status="OK",op="login",site=args.site),args.json
            _require(args.novel,"HAKO_SCOPE")
            prepared = _preflight(ws,args)
            if args.subcommand=="pull" and args.rebuild:
                data = execute(ws,args,None,events,prepared)
                return cm.EXIT_OK, dict(status="OK",apply=args.apply,requests=[],**data),args.json
            profile = Path(cfg["browser_profile_dir"])
            _require(profile.is_dir() and args.site.startswith("https://"),"HAKO_PROFILE")
            require_playwright_or_fail()
            with _profile_lock(profile,args), importlib.import_module("playwright.sync_api").sync_playwright() as pw:
                ctx = pw.chromium.launch_persistent_context(str(profile),headless=cfg.get("headless",True),service_workers="block",**options)
                try:
                    data = execute(ws,args,Session(ctx.request,cfg,events),events,prepared)
                finally:
                    ctx.close()
    except HakoPublishError as exc:
        exc.details = dict(exc.details or {},requests=events)
        raise
    except Exception as exc:
        raise HakoPublishError(cm.EXIT_IO,"HAKO_STOP",type(exc).__name__,dict(requests=events)) from None
    result = dict(status="OK",apply=args.apply,requests=events[-10:] if args.subcommand=="pull" else events,seconds=round(time.monotonic()-start,3),**data)
    return cm.EXIT_OK, result, args.json


def main(argv=None):
    return cm.run_cli_main(_dispatch,argv)


if __name__ == "__main__":
    sys.exit(main())

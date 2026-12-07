"""Cross-OS stable non-blocking file locking and PID+start-time liveness (P0-2).

- Windows: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1) at fixed offset 0 (always seek(0) before lock & unlock).
- Linux/macOS: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB).
- Never unlinks or os.replace()s the lockfile so POSIX inodes stay stable.
- PID+start-time liveness fails CLOSED (returns alive=True) on EPERM/ERROR_ACCESS_DENIED/unknown errors.
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import errno
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterator

if os.name == "nt":
    import msvcrt
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    ERROR_ACCESS_DENIED = 5
    ERROR_INVALID_PARAMETER = 87

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME),
    ]
    _kernel32.GetProcessTimes.restype = wintypes.BOOL
    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL
else:
    import fcntl


class LockBusyError(OSError):
    """Raised when a stable non-blocking OS lock cannot be acquired within bounded retries."""


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_process_start_token(pid: int) -> tuple[bool, str | None, bool]:
    """Return (is_alive, start_time_token, permission_denied_fail_closed).

    If permission is denied or start-time cannot be determined reliably,
    returns (True, None, True) so callers fail closed and never steal active locks/leases.
    """
    if pid <= 0:
        return False, None, False

    if os.name == "nt":
        handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            err = ctypes.get_last_error()
            if err == ERROR_ACCESS_DENIED:
                return True, None, True
            if err == ERROR_INVALID_PARAMETER:
                return False, None, False
            # Unknown OS error -> fail closed
            return True, None, True
        try:
            exit_code = wintypes.DWORD(0)
            if not _kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return True, None, True
            if exit_code.value != STILL_ACTIVE:
                return False, None, False
            ct, et, kt, ut = _FILETIME(), _FILETIME(), _FILETIME(), _FILETIME()
            if not _kernel32.GetProcessTimes(handle, ctypes.byref(ct), ctypes.byref(et), ctypes.byref(kt), ctypes.byref(ut)):
                return True, None, True
            ft64 = (int(ct.dwHighDateTime) << 32) | int(ct.dwLowDateTime)
            return True, f"win:{ft64}", False
        finally:
            _kernel32.CloseHandle(handle)

    if sys.platform.startswith("linux"):
        stat_path = Path(f"/proc/{pid}/stat")
        try:
            raw = stat_path.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return False, None, False
        except PermissionError:
            return True, None, True
        except OSError:
            return True, None, True
        rparen = raw.rfind(")")
        if rparen < 0:
            return True, None, True
        fields = raw[rparen + 2 :].split()
        # Field 3 is fields[0] (state), so field 22 (starttime) is index 19
        if len(fields) <= 19:
            return True, None, True
        if fields[0] == "Z":
            return False, None, False
        return True, f"linux:{fields[19]}", False

    if sys.platform == "darwin":
        try:
            proc = subprocess.run(
                ["ps", "-p", str(pid), "-o", "lstart="],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                shell=False,
                timeout=3,
                check=False,
            )
        except Exception:
            return True, None, True
        out = proc.stdout.strip()
        if proc.returncode != 0 and not out:
            # Verify via os.kill(pid, 0) whether EPERM vs ESRCH
            try:
                os.kill(pid, 0)
                return True, None, True
            except ProcessLookupError:
                return False, None, False
            except PermissionError:
                return True, None, True
            except OSError:
                return True, None, True
        if not out:
            return True, None, True
        return True, f"darwin:{out}", False

    # Generic POSIX fallback: os.kill(pid, 0) only (cannot confirm start_time -> fail-closed alive)
    try:
        os.kill(pid, 0)
        return True, None, True
    except ProcessLookupError:
        return False, None, False
    except PermissionError:
        return True, None, True
    except OSError:
        return True, None, True


def get_current_process_identity() -> dict[str, object]:
    pid = os.getpid()
    _alive, token, _perm = get_process_start_token(pid)
    return {
        "pid": pid,
        "start_time_token": token or f"pid-only:{pid}",
        "acquired_at": _utc_now_iso(),
    }


def is_process_alive_matching(pid: int, expected_start_token: str | None) -> bool:
    """Return True if process is alive and matches expected_start_token, or if uncertain (fail-closed)."""
    alive, live_token, fail_closed = get_process_start_token(pid)
    if not alive:
        return False
    if fail_closed or not expected_start_token or not live_token:
        return True
    if expected_start_token.startswith("pid-only:"):
        return True
    return live_token == expected_start_token


def _try_lock_fd(fd: int) -> bool:
    if os.name == "nt":
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            return True
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK, 13, 36):
                return False
            raise
    else:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            return False
        except OSError as exc:
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
                return False
            raise


def _unlock_fd(fd: int) -> None:
    if os.name == "nt":
        with contextlib.suppress(OSError):
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)


def _write_meta_sidecar(meta_path: Path, op: str) -> None:
    payload = get_current_process_identity()
    payload["op"] = op
    tmp = meta_path.parent / f".{meta_path.name}.{os.getpid()}.tmp"
    try:
        tmp.write_bytes((json.dumps(payload, indent=2) + "\n").encode("utf-8"))
        os.replace(tmp, meta_path)
    except OSError:
        with contextlib.suppress(OSError):
            tmp.unlink()


@contextlib.contextmanager
def acquire_stable_lock(
    lock_path: Path,
    *,
    op: str = "lock",
    retries: int = 8,
    delay_s: float = 0.025,
) -> Iterator[Path]:
    """Acquire an exclusive non-blocking OS lock on a stable lockfile (never unlinked).

    Guarantees lock release + fd close in finally before raising or returning.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    open_flags = os.O_CREAT | os.O_RDWR
    if hasattr(os, "O_BINARY"):
        open_flags |= os.O_BINARY
    fd = os.open(os.fspath(lock_path), open_flags, 0o666)
    locked = False
    try:
        # Ensure byte 0 exists for Windows msvcrt byte-range lock stability
        st = os.fstat(fd)
        if st.st_size == 0:
            with contextlib.suppress(OSError):
                os.lseek(fd, 0, os.SEEK_SET)
                os.write(fd, b"\x00")
                os.fsync(fd)

        attempts = max(1, int(retries))
        for attempt in range(attempts):
            if _try_lock_fd(fd):
                locked = True
                break
            if attempt + 1 < attempts:
                time.sleep(delay_s)

        if not locked:
            raise LockBusyError(f"Lock busy after {attempts} attempts: {lock_path}")

        meta_path = lock_path.parent / f"{lock_path.name}.meta.json"
        _write_meta_sidecar(meta_path, op)
        yield lock_path
    finally:
        if locked:
            _unlock_fd(fd)
        with contextlib.suppress(OSError):
            os.close(fd)

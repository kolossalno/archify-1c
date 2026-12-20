"""Read-only I/O helpers for 1C XML/BSL dumps.

Every file is opened in binary read-only mode. No function in this module
writes to the dump directory. Transient sharing violations (Windows error
32/33 or PermissionError) are retried a few times.
"""

from __future__ import annotations

import hashlib
import os
import time


class FileReadError(OSError):
    """Raised when a source file cannot be read even after retries."""


def decode_bytes(data: bytes) -> tuple[str, str]:
    """Decode 1C source bytes: UTF-8 BOM, UTF-16 BOM, UTF-8, then CP1251."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-bom"
    if data.startswith(b"\xff\xfe"):
        return data.decode("utf-16"), "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return data.decode("utf-16"), "utf-16-be"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1251"), "windows-1251"
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace"), "windows-1251-replace"


def _retryable(exc: BaseException) -> bool:
    if isinstance(exc, (PermissionError, BlockingIOError)):
        return True
    winerror = getattr(exc, "winerror", None)
    if winerror in (32, 33):  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
        return True
    return getattr(exc, "errno", None) in (13, 16)


def read_bytes(path: str, retries: int = 3, delay: float = 0.05) -> bytes:
    """Read file bytes read-only, retrying transient sharing violations."""
    last: BaseException | None = None
    for attempt in range(retries + 1):
        try:
            with open(path, "rb") as handle:
                return handle.read()
        except OSError as exc:
            last = exc
            if not _retryable(exc) or attempt >= retries:
                break
            time.sleep(delay)
    raise FileReadError(
        f"Не удалось прочитать файл только для чтения: {path}: {last}"
    ) from last


def read_text(path: str, retries: int = 3, delay: float = 0.05) -> tuple[str, str]:
    """Return (text, encoding_name) for a source file."""
    data = read_bytes(path, retries=retries, delay=delay)
    text, encoding = decode_bytes(data)
    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
    return text, encoding


def sha256_file(path: str, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_tree(root: str, max_files: int | None = None) -> dict:
    """Capture mtimes/sizes of a tree for read-only verification in tests."""
    items: dict[str, tuple[int, int]] = {}
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            try:
                st = os.stat(full)
            except OSError:
                continue
            items[rel] = (st.st_size, st.st_mtime_ns)
            count += 1
            if max_files is not None and count >= max_files:
                return {"files": items, "truncated": True}
    return {"files": items, "truncated": False}


def tree_unchanged(before: dict, after: dict) -> bool:
    return before == after

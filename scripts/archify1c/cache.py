"""Content-addressed cache located outside the analysed dump root."""

from __future__ import annotations

import hashlib
import json
import os


class CacheError(ValueError):
    pass


def ensure_cache_outside_root(cache_dir: str, root: str) -> str:
    cache_abs = os.path.abspath(cache_dir)
    root_abs = os.path.abspath(root)
    try:
        common = os.path.commonpath([cache_abs, root_abs])
    except ValueError:
        common = ""
    if common == root_abs:
        raise CacheError(
            f"Кэш не может находиться внутри корня выгрузки: {cache_abs}"
        )
    return cache_abs


class AnalysisCache:
    """Stores per-file parse results keyed by root id, path, size and mtime."""

    def __init__(self, cache_dir: str):
        self.dir = os.path.abspath(cache_dir)
        os.makedirs(self.dir, exist_ok=True)

    @staticmethod
    def key(root_id: str, rel_path: str, stat_result, extra: str = "") -> str:
        raw = json.dumps(
            [root_id, rel_path.replace("\\", "/"), stat_result.st_size, stat_result.st_mtime_ns, extra],
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def _path(self, key: str) -> str:
        return os.path.join(self.dir, key[:2], key + ".json")

    def get(self, key: str):
        path = self._path(key)
        if not os.path.isfile(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def put(self, key: str, value) -> None:
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True)
        os.replace(tmp, path)

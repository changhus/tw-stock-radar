from __future__ import annotations
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Optional


class LocalDiskCache:
    """本機非同步磁碟快取（避免將高頻暫存寫入雲端同步資料夾）。"""

    def __init__(self, cache_dir: str | Path) -> None:
        self.cache_dir = self._resolve_writable_dir(Path(cache_dir))

    @staticmethod
    def _resolve_writable_dir(preferred: Path) -> Path:
        try:
            preferred.mkdir(parents=True, exist_ok=True)
            probe = preferred / ".write_probe"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return preferred
        except OSError:
            fallback = Path(tempfile.gettempdir()) / "tw_stock_radar_cache"
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback

    def _key_path(self, key: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", key)
        return self.cache_dir / f"{safe}.json"

    def get(
        self,
        key: str,
        ttl_minutes: Optional[int] = 60,
        *,
        min_mtime: Optional[float] = None,
    ) -> Optional[Any]:
        path = self._key_path(key)
        if not path.exists():
            return None
        try:
            mtime = path.stat().st_mtime
            if min_mtime is not None and mtime < min_mtime:
                return None
            if ttl_minutes is not None:
                age_sec = time.time() - mtime
                if age_sec > ttl_minutes * 60:
                    return None
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def set(self, key: str, payload: Any) -> Path:
        path = self._key_path(key)
        tmp_path = path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp_path, path)
        return path

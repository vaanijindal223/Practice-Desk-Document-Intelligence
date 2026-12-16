"""Bounded TTL cache for retrieval results, scoped by authorization context."""
from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from .. import config


@dataclass
class CacheEntry:
    value: Any
    expires_at: float
    created_at: float


class RetrievalCache:
    def __init__(self, max_items: int | None = None, ttl_seconds: int | None = None):
        self.max_items = max_items or config.CACHE_MAX_ITEMS
        self.ttl_seconds = ttl_seconds or config.CACHE_TTL_SECONDS
        self._store: OrderedDict[str, CacheEntry] = OrderedDict()

    @staticmethod
    def make_key(
        user_id: int,
        firm_id: int,
        workspace_id: int,
        question: str,
        document_id: str | None,
        index_version: int,
    ) -> str:
        from .retrieval import normalize_query

        return "|".join(
            [
                str(user_id),
                str(firm_id),
                str(workspace_id),
                normalize_query(question),
                document_id or "all",
                str(index_version),
                config.RETRIEVAL_CONFIG_VERSION,
                config.MODEL_CONFIG_VERSION,
            ]
        )

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        if entry.expires_at < time.time():
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return entry.value

    def set(self, key: str, value: Any) -> None:
        now = time.time()
        self._store[key] = CacheEntry(value=value, expires_at=now + self.ttl_seconds, created_at=now)
        self._store.move_to_end(key)
        while len(self._store) > self.max_items:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()


retrieval_cache = RetrievalCache()

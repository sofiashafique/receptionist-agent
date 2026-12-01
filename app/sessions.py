"""Conversation storage. In-memory LRU for now; Supabase replaces it in the memory step."""

from __future__ import annotations

from collections import OrderedDict

MAX_SESSIONS = 1000  # cap so a public server can't grow forever


class SessionStore:
    """Least-recently-used conversation store with a fixed capacity."""

    def __init__(self, capacity: int = MAX_SESSIONS):
        self.capacity = capacity
        self._data: OrderedDict[str, list[dict]] = OrderedDict()

    def __len__(self) -> int:
        return len(self._data)

    def get(self, session_id: str) -> list[dict]:
        if session_id in self._data:
            self._data.move_to_end(session_id)
            return self._data[session_id]
        return []

    def set(self, session_id: str, messages: list[dict]) -> None:
        self._data[session_id] = messages
        self._data.move_to_end(session_id)
        while len(self._data) > self.capacity:
            self._data.popitem(last=False)

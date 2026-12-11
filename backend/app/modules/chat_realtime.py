"""In-process WebSocket fan-out for chat conversations.

The hub is intentionally transport-only: it tracks which sockets are attached
to which conversation and delivers frames. Authorization is still re-checked by
the caller against the database before every write and delivery, so a removed
member can never keep receiving messages even though their socket is still
registered here.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatConnection:
    """A single authenticated socket attached to one conversation."""

    websocket: WebSocket
    user_id: str
    tenant_id: str
    token_version: int = 0


class ChatRealtimeHub:
    def __init__(self) -> None:
        self._rooms: dict[str, set[ChatConnection]] = {}
        self._lock = asyncio.Lock()

    async def add(self, conversation_id: str, connection: ChatConnection) -> None:
        async with self._lock:
            self._rooms.setdefault(conversation_id, set()).add(connection)

    async def remove(
        self, conversation_id: str, connection: ChatConnection
    ) -> None:
        async with self._lock:
            members = self._rooms.get(conversation_id)
            if not members:
                return
            members.discard(connection)
            if not members:
                self._rooms.pop(conversation_id, None)

    async def snapshot(self, conversation_id: str) -> list[ChatConnection]:
        async with self._lock:
            return list(self._rooms.get(conversation_id, ()))

    async def close_conversation(self, conversation_id: str) -> None:
        async with self._lock:
            members = list(self._rooms.pop(conversation_id, ()))
        for connection in members:
            try:
                await connection.websocket.close(code=1000)
            except Exception:  # pragma: no cover - socket already gone
                logger.debug("WebSocket close failed during conversation cleanup")

    def connection_count(self, conversation_id: str) -> int:
        return len(self._rooms.get(conversation_id, ()))


chat_realtime = ChatRealtimeHub()

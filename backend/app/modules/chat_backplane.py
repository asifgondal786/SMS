"""Optional shared chat backplane for multi-instance deployments.

The in-process WebSocket hub (``chat_realtime``) only reaches sockets attached to
the same API process. When several API instances run behind a load balancer, set
``REDIS_URL`` and every instance subscribes to a Redis pub/sub channel per
conversation; a message published by any instance is then delivered by the
instance that owns each socket.

Disabled by default: with no ``REDIS_URL`` the backplane is a no-op and the
router falls back to in-process delivery, so single-instance deployments and
tests behave exactly as before. If Redis is configured but unreachable, the
reader reconnects with capped exponential backoff and publishes fall back to
local delivery instead of failing the request.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Awaitable, Callable

from app.core.config import settings

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = "unified-school:chat:"
Handler = Callable[[str, str], Awaitable[None]]


def channel_for(conversation_id: str) -> str:
    return f"{CHANNEL_PREFIX}{conversation_id}"


class ChatBackplane:
    """No-op backplane used when no shared transport is configured."""

    enabled = False

    async def start(self, handler: Handler) -> None:
        return None

    async def publish(self, conversation_id: str, payload: dict) -> bool:
        return False

    async def stop(self) -> None:
        return None


class RedisChatBackplane(ChatBackplane):
    enabled = True

    def __init__(self, url: str, *, client_factory=None):
        self.url = url
        self._client_factory = client_factory
        self._client = None
        self._pubsub = None
        self._task: asyncio.Task | None = None
        self._handler: Handler | None = None
        self._stopping = False

    def _build_client(self):
        if self._client_factory is not None:
            return self._client_factory(self.url)
        import redis.asyncio as redis_async  # imported lazily and optionally

        return redis_async.from_url(self.url, decode_responses=True)

    def _ensure_client(self):
        if self._client is None:
            self._client = self._build_client()
        return self._client

    async def start(self, handler: Handler) -> None:
        if self._task is not None:
            return
        self._handler = handler
        self._stopping = False
        self._task = asyncio.create_task(
            self._supervisor(), name="chat-backplane"
        )

    async def _connect(self) -> None:
        client = self._ensure_client()
        self._pubsub = client.pubsub()
        await self._pubsub.psubscribe(f"{CHANNEL_PREFIX}*")

    async def _supervisor(self) -> None:
        delay = 0.5
        while not self._stopping:
            try:
                await self._connect()
                delay = 0.5
                logger.info("Chat backplane connected to shared Redis")
                while not self._stopping:
                    message = await self._pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=1.0
                    )
                    if not message:
                        await asyncio.sleep(0.01)
                        continue
                    if message.get("type") != "pmessage":
                        continue
                    channel = str(message.get("channel") or "")
                    conversation_id = channel.removeprefix(CHANNEL_PREFIX)
                    data = message.get("data")
                    if conversation_id and isinstance(data, str) and self._handler:
                        try:
                            await self._handler(conversation_id, data)
                        except Exception:
                            logger.exception(
                                "Chat backplane handler failed for %s",
                                conversation_id,
                            )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning(
                    "Chat backplane connection failed; retrying in %.1fs", delay
                )
                await self._close_connection()
                await asyncio.sleep(min(delay, 30))
                delay = min(delay * 2, 30)

    async def _close_connection(self) -> None:
        if self._pubsub is not None:
            try:
                await self._pubsub.aclose()
            except Exception:
                pass
            self._pubsub = None
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception:
                pass
            self._client = None

    async def publish(self, conversation_id: str, payload: dict) -> bool:
        try:
            client = self._ensure_client()
            await client.publish(
                channel_for(conversation_id), json.dumps(payload)
            )
            return True
        except Exception:
            logger.warning(
                "Chat backplane publish failed; using local delivery fallback"
            )
            return False

    async def stop(self) -> None:
        self._stopping = True
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        await self._close_connection()


def build_chat_backplane() -> ChatBackplane:
    url = (settings.redis_url or "").strip()
    if not url:
        return ChatBackplane()
    return RedisChatBackplane(url)


chat_backplane = build_chat_backplane()

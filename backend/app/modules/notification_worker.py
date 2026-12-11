"""Retry scheduler for provider-backed notification deliveries.

The queue is idempotent: a delivery is claimed with a conditional ``UPDATE``
(``pending``/``failed`` -> ``processing``) before any provider call, so two
workers cannot send the same row twice. Failures are retried with exponential
backoff up to ``NOTIFICATION_MAX_ATTEMPTS``; a crashed worker's ``processing``
row is recovered after ``NOTIFICATION_LOCK_SECONDS``.

Run it as a self-hosted worker with ``python -m app.modules.notification_worker``
(or ``--once`` for a single pass). Vercel deployments can call the token-guarded
``POST /api/v1/internal/notifications/dispatch`` endpoint from a cron job.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.notification_delivery import (
    DisabledDeliveryProvider,
    DeliveryProvider,
    get_delivery_provider,
)
from app.modules.upgrade_models import NotificationDelivery

logger = logging.getLogger(__name__)

RETRYABLE_STATUSES = ("pending", "failed")


def backoff_delay_seconds(attempts: int) -> int:
    """Exponential backoff after a failed attempt, capped by configuration."""

    base = max(1, settings.notification_retry_base_seconds)
    cap = max(base, settings.notification_retry_max_seconds)
    exponent = max(0, int(attempts or 1) - 1)
    return min(cap, base * (2**exponent))


def _recover_stale_deliveries(
    db: Session, now: datetime, limit: int, tenant_id: str | None
) -> int:
    cutoff = now - timedelta(seconds=max(30, settings.notification_lock_seconds))
    query = db.query(NotificationDelivery).filter(
        NotificationDelivery.status == "processing",
        NotificationDelivery.updated_at < cutoff,
    )
    if tenant_id:
        query = query.filter(NotificationDelivery.tenant_id == tenant_id)
    recovered = query.update(
        {
            NotificationDelivery.status: "failed",
            NotificationDelivery.last_error: "Delivery worker lock expired",
            NotificationDelivery.next_attempt_at: now,
            NotificationDelivery.updated_at: now,
        },
        synchronize_session=False,
    )
    db.commit()
    return min(int(recovered or 0), limit)


def _claim_delivery(
    db: Session,
    delivery_id: str,
    now: datetime,
    max_attempts: int,
) -> int | None:
    """Atomically claim a due row and return its new attempt number."""

    claimed = db.execute(
        update(NotificationDelivery)
        .where(
            NotificationDelivery.id == delivery_id,
            NotificationDelivery.status.in_(RETRYABLE_STATUSES),
            NotificationDelivery.attempts < max_attempts,
            or_(
                NotificationDelivery.next_attempt_at.is_(None),
                NotificationDelivery.next_attempt_at <= now,
            ),
        )
        .values(
            status="processing",
            attempts=NotificationDelivery.attempts + 1,
            last_error="",
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if claimed.rowcount != 1:
        return None
    attempts = db.execute(
        select(NotificationDelivery.attempts).where(
            NotificationDelivery.id == delivery_id
        )
    ).scalar()
    db.rollback()
    return int(attempts or 1)


def _finish_delivery(
    db: Session,
    delivery_id: str,
    *,
    status: str,
    last_error: str,
    sent_at: datetime | None,
    next_attempt_at: datetime | None,
    now: datetime,
) -> bool:
    finished = db.execute(
        update(NotificationDelivery)
        .where(
            NotificationDelivery.id == delivery_id,
            NotificationDelivery.status == "processing",
        )
        .values(
            status=status,
            last_error=last_error[:500],
            sent_at=sent_at,
            next_attempt_at=next_attempt_at,
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return finished.rowcount == 1


def dispatch_due_deliveries(
    db: Session,
    provider: DeliveryProvider,
    *,
    limit: int = 20,
    tenant_id: str | None = None,
) -> dict:
    """Send due deliveries once, with claiming, backoff and stale recovery."""

    now = datetime.now(timezone.utc)
    max_attempts = max(1, settings.notification_max_attempts)
    limit = max(1, min(limit, 100))
    recovered = _recover_stale_deliveries(db, now, limit, tenant_id)

    query = db.query(NotificationDelivery).filter(
        NotificationDelivery.status.in_(RETRYABLE_STATUSES),
        NotificationDelivery.attempts < max_attempts,
        or_(
            NotificationDelivery.next_attempt_at.is_(None),
            NotificationDelivery.next_attempt_at <= now,
        ),
    )
    if tenant_id:
        query = query.filter(NotificationDelivery.tenant_id == tenant_id)
    candidates = (
        query.order_by(NotificationDelivery.created_at.asc()).limit(limit).all()
    )

    sent = 0
    failed = 0
    claimed = 0
    for row in candidates:
        delivery_id = row.id
        attempt = _claim_delivery(db, delivery_id, now, max_attempts)
        if attempt is None:
            continue
        claimed += 1
        try:
            provider.send(
                channel=row.channel,
                recipient=row.recipient,
                subject=row.subject,
                body=row.body,
            )
        except Exception as exc:  # provider failures must not leave a lock
            logger.warning(
                "Notification delivery failed: %s", type(exc).__name__
            )
            _finish_delivery(
                db,
                delivery_id,
                status="failed",
                last_error=str(exc) or type(exc).__name__,
                sent_at=None,
                next_attempt_at=now
                + timedelta(seconds=backoff_delay_seconds(attempt)),
                now=now,
            )
            failed += 1
        else:
            _finish_delivery(
                db,
                delivery_id,
                status="sent",
                last_error="",
                sent_at=now,
                next_attempt_at=None,
                now=now,
            )
            sent += 1

    return {
        "processed": claimed,
        "sent": sent,
        "failed": failed,
        "deferred": len(candidates) - claimed,
        "recovered": recovered,
        "max_attempts": max_attempts,
    }


def main() -> int:
    provider = get_delivery_provider()
    if isinstance(provider, DisabledDeliveryProvider):
        print(
            "Notification delivery provider is not configured.",
            file=sys.stderr,
        )
        return 2
    from app.database import SessionLocal

    once = "--once" in sys.argv[1:]
    limit = max(1, min(settings.notification_dispatch_limit, 100))
    interval = max(5, settings.notification_worker_interval_seconds)
    while True:
        with SessionLocal() as db:
            result = dispatch_due_deliveries(db, provider, limit=limit)
        print(json.dumps(result), flush=True)
        if once:
            return 0
        time.sleep(interval)


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())

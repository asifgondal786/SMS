import hashlib
import ipaddress
import time
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import case
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.models import AuthRateLimitBucket

AUTH_RATE_LIMITS = {
    "register": (5, 60 * 60),
    "login": (10, 15 * 60),
    "email_verification": (5, 60 * 60),
    "password_reset": (5, 60 * 60),
    "sso_start": (20, 15 * 60),
    "sso_exchange": (20, 15 * 60),
    "mfa_setup": (10, 15 * 60),
    "mfa_enable": (10, 15 * 60),
    "mfa_verify": (20, 15 * 60),
    "mfa_disable": (10, 15 * 60),
    "mfa_regenerate": (10, 15 * 60),
    "mfa_reset": (20, 15 * 60),
}


def _client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    candidate = (
        forwarded_for.split(",")[-1].strip()
        if forwarded_for
        else request.client.host if request.client else ""
    )
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "unknown"


def auth_rate_limit(action: str):
    limit, window_seconds = AUTH_RATE_LIMITS[action]

    def check_limit(request: Request, db: Session = Depends(get_db)) -> None:
        now = int(time.time())
        window_epoch = now - (now % window_seconds)
        window_start = datetime.fromtimestamp(window_epoch, timezone.utc)
        key = hashlib.sha256(f"{action}:{_client_ip(request)}".encode()).hexdigest()
        table = AuthRateLimitBucket.__table__
        if db.bind.dialect.name == "postgresql":
            insert = postgres_insert(table)
        elif db.bind.dialect.name == "sqlite":
            insert = sqlite_insert(table)
        else:
            raise RuntimeError("Authentication rate limiting requires PostgreSQL or SQLite")
        statement = insert.values(
            key=key,
            window_start=window_start,
            attempts=1,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.key],
            set_={
                "window_start": statement.excluded.window_start,
                "attempts": case(
                    (table.c.window_start == statement.excluded.window_start, table.c.attempts + 1),
                    else_=1,
                ),
            },
        ).returning(table.c.attempts)
        attempts = db.execute(statement).scalar_one()
        db.commit()
        if attempts > limit:
            retry_after = window_seconds - (now % window_seconds)
            raise HTTPException(
                status_code=429,
                detail="Too many authentication attempts",
                headers={"Retry-After": str(retry_after)},
            )

    return check_limit

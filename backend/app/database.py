import logging

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from sqlalchemy.pool import NullPool
from app.core.config import settings

logger = logging.getLogger(__name__)

database_url = make_url(settings.database_url)
connect_args = {}
if database_url.get_backend_name() == "sqlite":
    connect_args["check_same_thread"] = False
elif database_url.drivername == "postgresql+psycopg":
    connect_args["prepare_threshold"] = None

engine_options = {"pool_pre_ping": True, "connect_args": connect_args}
if settings.app_env == "production":
    engine_options["poolclass"] = NullPool

engine = create_engine(settings.database_url, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    except SQLAlchemyError as exc:
        original_error = getattr(exc, "orig", None)
        sqlstate = getattr(original_error, "sqlstate", None) or getattr(
            original_error, "pgcode", None
        )
        error_text = str(original_error or "").lower()
        if "password authentication failed" in error_text:
            failure_reason = "authentication_failed"
        elif "could not translate host" in error_text or "name resolution" in error_text:
            failure_reason = "dns_failure"
        elif "connection refused" in error_text:
            failure_reason = "connection_refused"
        elif "timeout" in error_text or "timed out" in error_text:
            failure_reason = "connection_timeout"
        elif "no pg_hba.conf entry" in error_text:
            failure_reason = "pg_hba_rejected"
        else:
            failure_reason = "unclassified"
        logger.error(
            "Database request failed: %s (driver error %s, SQLSTATE %s, "
            "reason %s, target %s:%s)",
            type(exc).__name__,
            type(original_error).__name__ if original_error else "unavailable",
            sqlstate or "unavailable",
            failure_reason,
            database_url.host or "unknown",
            database_url.port or "default",
        )
        raise
    finally:
        db.close()

"""Self-hosted installation metadata, diagnostics and update-channel helpers.

The update channel is deliberately read-only. The API can fetch a release
manifest from an operator-configured URL and compare it with the installed
version, but it never downloads or executes code. Applying an update stays a
documented operator action (``scripts/selfhost/update.py``) so a compromised
manifest cannot run commands on a school server.
"""

import json
import re
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.platform import is_platform_admin
from app.core.version import build_commit, installed_version
from app.models.models import Membership

SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-+]([0-9A-Za-z.-]+))?$")
MIGRATION_LABEL = re.compile(r"^[0-9A-Za-z_.-]{1,40}$")
SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class UpdateManifestError(ValueError):
    """The update channel returned an invalid or unusable manifest."""


def _version_parts(value: str) -> tuple[int, int, int, int, str]:
    match = SEMVER.match((value or "").strip())
    if not match:
        raise UpdateManifestError(f"Invalid semantic version: {value!r}")
    suffix = match.group(4) or ""
    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3)),
        0 if suffix else 1,
        suffix,
    )


def compare_versions(left: str, right: str) -> int:
    """Return -1/0/1 for semantic version ordering (prerelease < release)."""

    a = _version_parts(left)
    b = _version_parts(right)
    if a[:3] != b[:3]:
        return -1 if a[:3] < b[:3] else 1
    if a[3] != b[3]:
        return -1 if a[3] < b[3] else 1
    if a[4] == b[4]:
        return 0
    return -1 if a[4] < b[4] else 1


def current_revision(db: Session) -> str | None:
    try:
        row = db.execute(text("select version_num from alembic_version")).fetchone()
    except SQLAlchemyError:
        return None
    return row[0] if row else None


def system_metadata(db: Session) -> dict:
    return {
        "version": installed_version(),
        "commit": build_commit(),
        "channel": settings.update_channel,
        "environment": settings.app_env,
        "migration_revision": current_revision(db),
    }


def is_system_admin(user, db: Session) -> bool:
    """Platform administrators or an active school administrator."""

    if is_platform_admin(user):
        return True
    if user is None:
        return False
    return (
        db.query(Membership.id)
        .filter(
            Membership.user_id == user.id,
            Membership.status == "active",
            Membership.role == "school_admin",
        )
        .first()
        is not None
    )


def validate_manifest(payload) -> dict:
    if not isinstance(payload, dict):
        raise UpdateManifestError("Update manifest must be a JSON object")

    version = str(payload.get("version") or "").strip()
    _version_parts(version)

    min_supported = str(payload.get("min_supported_version") or "").strip()
    if min_supported:
        _version_parts(min_supported)

    migrations = payload.get("migrations") or []
    if not isinstance(migrations, list):
        raise UpdateManifestError("migrations must be a list")
    cleaned_migrations = []
    for item in migrations:
        label = str(item).strip()
        if not MIGRATION_LABEL.match(label):
            raise UpdateManifestError(f"Invalid migration label: {label!r}")
        cleaned_migrations.append(label)

    notes = payload.get("notes") or []
    if isinstance(notes, str):
        notes = [notes]
    if not isinstance(notes, list):
        raise UpdateManifestError("notes must be a list")
    cleaned_notes = [str(item)[:2000] for item in notes[:50]]

    download_url = str(payload.get("download_url") or "").strip()
    if download_url and not download_url.lower().startswith(("https://", "http://")):
        raise UpdateManifestError("download_url must be an http(s) URL")

    sha256 = str(payload.get("sha256") or "").strip()
    if sha256 and not SHA256.match(sha256):
        raise UpdateManifestError("sha256 must be a 64-character hex digest")

    published_at = str(payload.get("published_at") or "").strip()
    if published_at:
        try:
            datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise UpdateManifestError("published_at must be an ISO-8601 timestamp") from exc

    return {
        "channel": str(payload.get("channel") or settings.update_channel).strip()
        or settings.update_channel,
        "version": version,
        "min_supported_version": min_supported or None,
        "published_at": published_at or None,
        "notes": cleaned_notes,
        "migrations": cleaned_migrations,
        "download_url": download_url or None,
        "sha256": sha256.lower() or None,
    }


def fetch_update_manifest(
    url: str, token: str = "", timeout: int | None = None
) -> dict:
    """Fetch and validate a release manifest. Only http(s) URLs are allowed."""

    target = (url or "").strip()
    if not target.lower().startswith(("https://", "http://")):
        raise UpdateManifestError("Update manifest URL must be http(s)")
    seconds = timeout or settings.update_check_timeout_seconds
    headers = {
        "Accept": "application/json",
        "User-Agent": f"unified-school/{installed_version()}",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(target, headers=headers)
    try:
        with urlopen(request, timeout=seconds) as response:
            raw = response.read(1_000_000)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        if isinstance(exc, HTTPError):
            raise UpdateManifestError(
                f"Update channel returned HTTP {exc.code}"
            ) from exc
        raise UpdateManifestError("Update channel is unreachable") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateManifestError("Update channel did not return valid JSON") from exc
    return validate_manifest(payload)


def evaluate_update(manifest: dict, current: str | None = None) -> dict:
    installed = current or installed_version()
    latest = manifest["version"]
    update_available = compare_versions(latest, installed) > 0
    minimum = manifest.get("min_supported_version")
    blocked = bool(minimum and compare_versions(installed, minimum) < 0)
    return {
        "configured": True,
        "channel": manifest.get("channel"),
        "current_version": installed,
        "latest_version": latest,
        "update_available": update_available,
        "blocked": blocked,
        "min_supported_version": minimum,
        "published_at": manifest.get("published_at"),
        "notes": manifest.get("notes", []),
        "migrations": manifest.get("migrations", []),
        "download_url": manifest.get("download_url"),
        "sha256": manifest.get("sha256"),
    }


def doctor_report(db: Session) -> dict:
    checks: list[dict] = []

    database_ok = True
    try:
        db.execute(text("select 1"))
        database_detail = "query succeeded"
    except SQLAlchemyError:
        database_ok = False
        database_detail = "query failed"
    checks.append(
        {"name": "database", "status": "ok" if database_ok else "fail", "detail": database_detail}
    )

    revision = current_revision(db)
    checks.append(
        {
            "name": "migration_revision",
            "status": "ok" if revision else "warn",
            "detail": revision or "not recorded (create_all or uninitialised database)",
        }
    )

    secret_length = len(settings.jwt_secret or "")
    checks.append(
        {
            "name": "jwt_secret",
            "status": "ok" if secret_length >= 32 else "fail",
            "detail": f"{secret_length} characters (minimum 32)",
        }
    )

    production = settings.app_env == "production"
    checks.append(
        {
            "name": "environment",
            "status": "ok" if production else "warn",
            "detail": settings.app_env or "not set",
        }
    )

    checks.append(
        {
            "name": "update_channel",
            "status": "ok" if settings.update_manifest_url else "warn",
            "detail": (
                f"channel {settings.update_channel} configured"
                if settings.update_manifest_url
                else "update manifest URL is not configured"
            ),
        }
    )

    checks.append(
        {
            "name": "database_backend",
            "status": "ok",
            "detail": (
                "postgresql"
                if "postgres" in (settings.database_url or "")
                else "sqlite (development only)"
            ),
        }
    )

    failures = [check for check in checks if check["status"] == "fail"]
    warnings = [check for check in checks if check["status"] == "warn"]
    return {
        "version": installed_version(),
        "commit": build_commit(),
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "status": "ok" if not failures else "degraded",
        "failures": len(failures),
        "warnings": len(warnings),
        "checks": checks,
    }

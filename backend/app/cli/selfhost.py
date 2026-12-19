"""Self-hosted operator CLI.

Run inside the backend image or from ``backend/`` with the backend virtualenv::

    python -m app.cli.selfhost version
    python -m app.cli.selfhost doctor
    python -m app.cli.selfhost update-check
    python -m app.cli.selfhost upgrade --yes
    python -m app.cli.selfhost disable-ip-allowlist --tenant-id <id>
    python -m app.cli.selfhost disable-ip-allowlist --tenant-name "School name"

``update-check`` only compares the installed version with an operator-configured
release manifest. ``upgrade`` is the only command that changes the installation
and it still requires an explicit ``--yes``. ``disable-ip-allowlist`` is the
operator recovery path for a school whose allow-list locked everyone out; it
only turns the rule off (entries are preserved) and writes an audit entry.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func

from app.core.config import settings
from app.database import SessionLocal
from app.core.ip_access import load_policy_row, stored_ip_entries
from app.core.version import installed_version
from app.models.models import Tenant
from app.modules.selfhost import (
    UpdateManifestError,
    current_revision,
    doctor_report,
    evaluate_update,
    fetch_update_manifest,
    system_metadata,
)
from app.modules.upgrade_models import AuditLog


def _alembic_config():
    from alembic.config import Config

    here = Path(__file__).resolve()
    candidates = [
        here.parents[2] / "alembic.ini",
        here.parents[3] / "alembic.ini",
        Path.cwd() / "alembic.ini",
    ]
    for candidate in candidates:
        if candidate.is_file():
            config = Config(str(candidate))
            script_dir = candidate.parent / "alembic"
            if script_dir.is_dir():
                config.set_main_option("script_location", str(script_dir))
            return config
    raise SystemExit("alembic.ini not found; run from the repository root")


def _emit(payload: dict) -> None:
    json.dump(payload, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def command_version(_args) -> int:
    with SessionLocal() as db:
        _emit(system_metadata(db))
    return 0


def command_doctor(_args) -> int:
    with SessionLocal() as db:
        report = doctor_report(db)
    _emit(report)
    return 0 if report["status"] == "ok" else 1


def command_update_check(args) -> int:
    with SessionLocal() as db:
        base = system_metadata(db)
    manifest_url = (args.manifest_url or settings.update_manifest_url or "").strip()
    if not manifest_url:
        _emit(
            {
                **base,
                "configured": False,
                "detail": "Set UPDATE_MANIFEST_URL to enable update checks",
            }
        )
        return 0
    try:
        manifest = fetch_update_manifest(
            manifest_url, token=settings.update_channel_token or ""
        )
    except UpdateManifestError as exc:
        _emit({**base, "configured": True, "error": str(exc)})
        return 2
    _emit({**base, **evaluate_update(manifest, current=base["version"])})
    return 0


def command_upgrade(args) -> int:
    with SessionLocal() as db:
        before = current_revision(db)
    if not args.yes:
        _emit(
            {
                "version": installed_version(),
                "migration_revision": before,
                "detail": "Re-run with --yes after taking a database backup",
            }
        )
        return 1

    from alembic import command as alembic_command

    config = _alembic_config()
    alembic_command.upgrade(config, "head")

    with SessionLocal() as db:
        after = current_revision(db)
        report = doctor_report(db)
    _emit(
        {
            "upgraded": True,
            "version": installed_version(),
            "migration_revision_before": before,
            "migration_revision_after": after,
            "doctor_status": report["status"],
        }
    )
    return 0 if report["status"] == "ok" else 1


def command_disable_ip_allowlist(args) -> int:
    with SessionLocal() as db:
        if args.tenant_id:
            matches = db.query(Tenant).filter(Tenant.id == args.tenant_id.strip()).all()
        else:
            name = args.tenant_name.strip().lower()
            matches = db.query(Tenant).filter(
                func.lower(Tenant.name) == name
            ).all()
        if not matches:
            _emit(
                {
                    "disabled": False,
                    "error": "Tenant not found",
                    "tenant_id": args.tenant_id or None,
                    "tenant_name": args.tenant_name or None,
                }
            )
            return 2
        if len(matches) > 1:
            _emit(
                {
                    "disabled": False,
                    "error": "Multiple tenants share that name; pass --tenant-id",
                    "tenant_name": args.tenant_name,
                    "matches": [tenant.id for tenant in matches],
                }
            )
            return 2
        tenant = matches[0]
        row, ready = load_policy_row(db, tenant.id)
        if not ready:
            _emit(
                {
                    "disabled": False,
                    "error": (
                        "The IP allow-list is unavailable until database "
                        "migration 023 is applied"
                    ),
                    "tenant_id": tenant.id,
                    "tenant_name": tenant.name,
                }
            )
            return 2
        tenant_id = tenant.id
        tenant_name = tenant.name
        tenant_slug = tenant.slug
        was_enabled = bool(row is not None and row.ip_allowlist_enabled)
        entries = stored_ip_entries(row)
        if row is not None and was_enabled:
            row.ip_allowlist_enabled = False
            row.updated_at = datetime.now(timezone.utc)
        db.add(
            AuditLog(
                tenant_id=tenant_id,
                actor_id=None,
                action="security.ip_allowlist_disabled_by_operator",
                resource_type="settings",
                resource_id=row.id if row is not None else None,
                metadata_json={
                    "source": "operator_cli",
                    "tenant_name": tenant_name,
                    "was_enabled": was_enabled,
                    "changed": was_enabled,
                    "entries_preserved": len(entries),
                },
            )
        )
        db.commit()
        result = {
            "disabled": True,
            "changed": was_enabled,
            "was_enabled": was_enabled,
            "tenant_id": tenant_id,
            "tenant_name": tenant_name,
            "tenant_slug": tenant_slug,
            "entries_preserved": len(entries),
            "audited": True,
        }
    _emit(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="selfhost", description="Unified School self-hosted operator tools"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("version", help="Print installed version and migration revision")
    sub.add_parser("doctor", help="Run installation diagnostics")
    check = sub.add_parser("update-check", help="Compare installed version with the release channel")
    check.add_argument(
        "--manifest-url",
        default="",
        help="Override UPDATE_MANIFEST_URL for this check",
    )
    upgrade = sub.add_parser("upgrade", help="Apply database migrations (Alembic head)")
    upgrade.add_argument(
        "--yes",
        action="store_true",
        help="Confirm that a database backup already exists",
    )
    allowlist = sub.add_parser(
        "disable-ip-allowlist",
        help="Disable a school's IP allow-list for operator recovery",
    )
    target = allowlist.add_mutually_exclusive_group(required=True)
    target.add_argument("--tenant-id", help="Tenant UUID")
    target.add_argument("--tenant-name", help="Exact school name (case-insensitive)")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "version": command_version,
        "doctor": command_doctor,
        "update-check": command_update_check,
        "upgrade": command_upgrade,
        "disable-ip-allowlist": command_disable_ip_allowlist,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

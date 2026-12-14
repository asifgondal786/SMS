"""Self-hosted operator CLI.

Run inside the backend image or from ``backend/`` with the backend virtualenv::

    python -m app.cli.selfhost version
    python -m app.cli.selfhost doctor
    python -m app.cli.selfhost update-check
    python -m app.cli.selfhost upgrade --yes

``update-check`` only compares the installed version with an operator-configured
release manifest. ``upgrade`` is the only command that changes the installation
and it still requires an explicit ``--yes``.
"""

import argparse
import json
import sys
from pathlib import Path

from app.core.config import settings
from app.database import SessionLocal
from app.core.version import installed_version
from app.modules.selfhost import (
    UpdateManifestError,
    current_revision,
    doctor_report,
    evaluate_update,
    fetch_update_manifest,
    system_metadata,
)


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
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "version": command_version,
        "doctor": command_doctor,
        "update-check": command_update_check,
        "upgrade": command_upgrade,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

"""Self-hosted update channel client (standard library only).

``update.py`` is the operator-side counterpart of the read-only
``/api/v1/system/updates`` endpoint. It fetches the release manifest configured
by ``UPDATE_MANIFEST_URL``, compares it with the local ``VERSION`` file, and,
only with ``--yes``, backs up the database, rebuilds the stack and applies
Alembic migrations.

The manifest is never used to download or execute arbitrary code. Ship the new
release to the host yourself (git checkout, release archive or image), then run
this script from that release.
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-+]([0-9A-Za-z.-]+))?$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")

COMPOSE_ARGS = [
    "docker",
    "compose",
    "-f",
    "docker-compose.selfhost.yml",
]


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def version_parts(value: str):
    match = SEMVER.match((value or "").strip())
    if not match:
        raise SystemExit(f"Invalid semantic version: {value!r}")
    suffix = match.group(4) or ""
    return (
        int(match.group(1)),
        int(match.group(2)),
        int(match.group(3)),
        0 if suffix else 1,
        suffix,
    )


def compare_versions(left: str, right: str) -> int:
    a, b = version_parts(left), version_parts(right)
    if a[:3] != b[:3]:
        return -1 if a[:3] < b[:3] else 1
    if a[3] != b[3]:
        return -1 if a[3] < b[3] else 1
    if a[4] == b[4]:
        return 0
    return -1 if a[4] < b[4] else 1


def installed_version(root: Path) -> str:
    for candidate in (root / "VERSION", root / "backend" / "VERSION"):
        if candidate.is_file():
            value = candidate.read_text(encoding="utf-8").strip()
            if value:
                return value
    return "0.0.0"


def read_env(path: Path) -> dict:
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        values[key.strip()] = value.strip()
    return values


def fetch_manifest(url: str, token: str, timeout: int) -> dict:
    if not url.lower().startswith(("https://", "http://")):
        raise SystemExit("UPDATE_MANIFEST_URL must be an http(s) URL")
    headers = {"Accept": "application/json", "User-Agent": "unified-school-selfhost"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"Update channel returned HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise SystemExit("Update channel is unreachable") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit("Update channel did not return valid JSON") from exc
    if not isinstance(payload, dict):
        raise SystemExit("Update manifest must be a JSON object")
    version = str(payload.get("version") or "").strip()
    version_parts(version)
    minimum = str(payload.get("min_supported_version") or "").strip()
    if minimum:
        version_parts(minimum)
    digest = str(payload.get("sha256") or "").strip().lower()
    if digest and not SHA256.match(digest):
        raise SystemExit("Manifest sha256 must be a 64-character hex digest")
    payload["version"] = version
    payload["min_supported_version"] = minimum or None
    payload["sha256"] = digest or None
    return payload


def run(command, cwd: Path, dry_run: bool = False) -> int:
    print(f"$ {' '.join(str(part) for part in command)}")
    if dry_run:
        return 0
    return subprocess.call(command, cwd=str(cwd))


def backup_database(root: Path, env: dict, current: str, dry_run: bool) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = root / "backups" / f"selfhost-{current}-{stamp}.dump"
    print(f"Backing up database to {target}")
    if dry_run:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    user = env.get("POSTGRES_USER", "school_app")
    database = env.get("POSTGRES_DB", "unified_school")
    with target.open("wb") as handle:
        result = subprocess.run(
            COMPOSE_ARGS
            + ["exec", "-T", "db", "pg_dump", "-U", user, "-d", database, "--format=custom"],
            cwd=str(root),
            stdout=handle,
        )
    if result.returncode != 0 or target.stat().st_size == 0:
        raise SystemExit("Database backup failed; no changes were applied")
    print(f"Backup written ({target.stat().st_size} bytes).")
    return target


def verify_archive(archive: Path, digest: str) -> None:
    if not archive.is_file():
        raise SystemExit(f"Release archive not found: {archive}")
    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
    if actual != digest:
        raise SystemExit("Release archive sha256 does not match the manifest")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Check and apply Unified School updates")
    parser.add_argument("--dir", default="", help="Repository directory (default: this checkout)")
    parser.add_argument("--env-file", default=".env", help="Environment file to read")
    parser.add_argument("--manifest-url", default="", help="Override UPDATE_MANIFEST_URL")
    parser.add_argument("--archive", default="", help="Release archive to verify against manifest sha256")
    parser.add_argument("--timeout", type=int, default=10, help="Manifest fetch timeout in seconds")
    parser.add_argument("--yes", action="store_true", help="Back up, rebuild and apply migrations")
    parser.add_argument("--dry-run", action="store_true", help="Print the plan without changing anything")
    args = parser.parse_args(argv)

    root = Path(args.dir).resolve() if args.dir else repo_root()
    env = read_env(root / args.env_file)
    current = env.get("APP_VERSION") or installed_version(root)
    manifest_url = (args.manifest_url or env.get("UPDATE_MANIFEST_URL", "")).strip()

    if not manifest_url:
        print("Update channel is not configured. Set UPDATE_MANIFEST_URL in .env.")
        print(f"Installed version: {current}")
        return 0

    manifest = fetch_manifest(
        manifest_url, env.get("UPDATE_CHANNEL_TOKEN", ""), max(1, args.timeout)
    )
    latest = manifest["version"]
    update_available = compare_versions(latest, current) > 0
    blocked = bool(
        manifest["min_supported_version"]
        and compare_versions(current, manifest["min_supported_version"]) < 0
    )

    print(f"Installed: {current}")
    print(f"Latest on channel: {latest} ({manifest.get('channel', 'stable')})")
    print(f"Update available: {'yes' if update_available else 'no'}")
    if blocked:
        print(
            "This installation is older than min_supported_version "
            f"{manifest['min_supported_version']}; follow the documented manual upgrade path."
        )
    for note in manifest.get("notes") or []:
        print(f"  - {note}")
    migrations = manifest.get("migrations") or []
    if migrations:
        print(f"Migrations in this release: {', '.join(str(item) for item in migrations)}")
    if manifest.get("sha256"):
        print(f"Release archive sha256: {manifest['sha256']}")
    if manifest.get("download_url"):
        print(f"Release archive: {manifest['download_url']}")

    if not update_available:
        return 0
    if blocked:
        return 3
    if not args.yes:
        print("\nNothing changed. Re-run with --yes to back up, rebuild and migrate.")
        return 1

    if args.archive:
        if not manifest.get("sha256"):
            raise SystemExit("Manifest has no sha256; cannot verify --archive")
        verify_archive(Path(args.archive), manifest["sha256"])
        print("Release archive checksum verified.")

    backup_database(root, env, current, args.dry_run)

    if (root / ".git").exists():
        run(["git", "pull", "--ff-only"], root, args.dry_run)
    else:
        print("Not a git checkout; assuming the new release is already on disk.")

    if run(COMPOSE_ARGS + ["up", "-d", "--build"], root, args.dry_run) != 0:
        raise SystemExit("docker compose up failed; database backup is available")
    if run(
        COMPOSE_ARGS
        + ["exec", "-T", "backend", "python", "-m", "app.cli.selfhost", "upgrade", "--yes"],
        root,
        args.dry_run,
    ) != 0:
        raise SystemExit("Migration failed; restore the backup documented in DEPLOYMENT.md")
    run(
        COMPOSE_ARGS + ["exec", "-T", "backend", "python", "-m", "app.cli.selfhost", "doctor"],
        root,
        args.dry_run,
    )
    print(f"\nUpdate to {latest} applied.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

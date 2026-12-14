"""Installed application version resolution.

The repository keeps a single ``VERSION`` file at its root. The same file is
copied into the backend image so a self-hosted install can report an honest
version without hard-coding it in several places. ``APP_VERSION`` overrides the
file when an operator pins a build; package metadata is the last fallback for a
bundled/serverless deployment where the file was not traced into the function.
"""

from importlib.metadata import PackageNotFoundError, version as distribution_version
from pathlib import Path

from app.core.config import settings


def _read_version_file() -> str:
    here = Path(__file__).resolve()
    for candidate in (here.parents[2] / "VERSION", here.parents[3] / "VERSION"):
        try:
            value = candidate.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if value:
            return value
    return ""


def _package_version() -> str:
    try:
        return distribution_version("unified-school").strip()
    except PackageNotFoundError:
        return ""


def installed_version() -> str:
    return (
        (settings.app_version or "").strip()
        or _read_version_file()
        or _package_version()
        or "0.0.0"
    )


def build_commit() -> str:
    return (settings.app_commit or "").strip()

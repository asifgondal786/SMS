"""Attachment malware scanning adapters.

Scanning is opt-in, mirroring the notification delivery design: with
``ATTACHMENT_SCAN_PROVIDER=disabled`` (the default) uploads keep the historical
``not_scanned`` status and no network call is made. Supported providers:

- ``disabled`` (default): no scanning; uploads behave exactly as before.
- ``mock``: deterministic, no network; used by tests and local workflow checks.
  Files containing the EICAR test marker are reported as infected.
- ``clamav``: streams the file to a clamd daemon over TCP using the clamd
  ``zINSTREAM`` protocol.

If scanning is enabled and the engine cannot be reached, uploads fail closed by
default (``ATTACHMENT_SCAN_FAIL_CLOSED=true``) instead of storing an unscanned
file.
"""

import logging
import socket
import struct
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.core.config import settings

logger = logging.getLogger(__name__)

# Deterministic markers used by the mock provider in tests and local QA.
EICAR_MARKER = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
ERROR_MARKER = b"SCAN-ERROR-MARKER"

SCAN_STATUSES = ("not_scanned", "clean", "infected", "error")


class ScanError(RuntimeError):
    """Raised when the configured scanner cannot return a verdict."""


@dataclass(frozen=True)
class ScanResult:
    status: str
    engine: str = ""
    detail: str = ""

    @property
    def infected(self) -> bool:
        return self.status == "infected"


class ScanProvider(ABC):
    name = "base"
    available = True

    @abstractmethod
    def scan(self, content: bytes) -> ScanResult:
        raise NotImplementedError


class DisabledScanProvider(ScanProvider):
    name = "disabled"
    available = False

    def scan(self, content: bytes) -> ScanResult:
        return ScanResult(status="not_scanned")


class MockScanProvider(ScanProvider):
    name = "mock"

    def scan(self, content: bytes) -> ScanResult:
        if EICAR_MARKER in content:
            return ScanResult(
                status="infected",
                engine=self.name,
                detail="Eicar-Test-Signature",
            )
        if ERROR_MARKER in content:
            raise ScanError("Mock scanner was asked to simulate a failure")
        return ScanResult(status="clean", engine=self.name)


class ClamAVScanProvider(ScanProvider):
    """Minimal clamd INSTREAM client (TCP, no external dependencies)."""

    name = "clamav"

    def __init__(self, *, host: str, port: int, timeout: float):
        self.host = host
        self.port = port
        self.timeout = timeout

    def scan(self, content: bytes) -> ScanResult:
        try:
            with socket.create_connection(
                (self.host, self.port), timeout=self.timeout
            ) as sock:
                sock.settimeout(self.timeout)
                sock.sendall(b"zINSTREAM\0")
                for offset in range(0, len(content), 65536):
                    chunk = content[offset : offset + 65536]
                    sock.sendall(struct.pack("!I", len(chunk)) + chunk)
                sock.sendall(struct.pack("!I", 0))
                response = b""
                while b"\0" not in response:
                    part = sock.recv(4096)
                    if not part:
                        break
                    response += part
        except OSError as exc:
            logger.warning("Malware scanner unreachable: %s", type(exc).__name__)
            raise ScanError("Malware scanner is unreachable") from exc

        verdict = response.split(b"\0", 1)[0].decode("utf-8", "replace").strip()
        if verdict.endswith("OK"):
            return ScanResult(status="clean", engine=self.name)
        if verdict.endswith("FOUND"):
            signature = verdict.rsplit(":", 1)[-1].removesuffix("FOUND").strip()
            return ScanResult(
                status="infected",
                engine=self.name,
                detail=signature[:200] or "Malware detected",
            )
        logger.warning("Malware scanner returned an unexpected verdict")
        raise ScanError("Malware scanner returned an unexpected verdict")


def get_scan_provider() -> ScanProvider:
    name = (settings.attachment_scan_provider or "disabled").strip().lower()
    if name in ("", "disabled", "none", "off"):
        return DisabledScanProvider()
    if name == "mock":
        return MockScanProvider()
    if name == "clamav":
        host = settings.attachment_scan_host.strip()
        if not host:
            return DisabledScanProvider()
        return ClamAVScanProvider(
            host=host,
            port=max(1, settings.attachment_scan_port),
            timeout=max(1, settings.attachment_scan_timeout_seconds),
        )
    return DisabledScanProvider()


def scanning_status() -> dict:
    provider = get_scan_provider()
    return {
        "provider": provider.name,
        "available": provider.available,
        "fail_closed": settings.attachment_scan_fail_closed,
        "statuses": list(SCAN_STATUSES),
    }

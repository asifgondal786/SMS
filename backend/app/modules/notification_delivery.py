"""Provider-independent notification delivery adapters.

In-app notifications always work. External delivery is disabled by default and
no network call is made until an operator configures a provider. Supported
providers:

- ``disabled`` (default): no external delivery.
- ``mock``: deterministic, no network; used by tests and local workflow checks.
- ``smtp``: email delivery through an SMTP relay.
- ``webhook``: forwards each delivery as JSON to an operator-supplied gateway
  that can route email, SMS, WhatsApp or push messages.

Delivery rows are queued only when a provider is configured, so enabling this
feature never changes the default in-app behaviour.
"""

import logging
import smtplib
from abc import ABC, abstractmethod
from email.message import EmailMessage

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

SUPPORTED_CHANNELS = ("email", "sms", "whatsapp", "push")


class DeliveryError(RuntimeError):
    """Raised when an external delivery provider fails."""


def _parse_channels(raw: str | None) -> list[str]:
    seen: list[str] = []
    for item in (raw or "").split(","):
        channel = item.strip().lower()
        if channel in SUPPORTED_CHANNELS and channel not in seen:
            seen.append(channel)
    return seen


class DeliveryProvider(ABC):
    name = "base"

    @property
    @abstractmethod
    def channels(self) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def send(self, *, channel: str, recipient: str, subject: str, body: str) -> None:
        raise NotImplementedError


class DisabledDeliveryProvider(DeliveryProvider):
    name = "disabled"

    @property
    def channels(self) -> list[str]:
        return []

    def send(self, *, channel: str, recipient: str, subject: str, body: str) -> None:
        raise DeliveryError("Notification delivery provider is not configured")


class MockDeliveryProvider(DeliveryProvider):
    name = "mock"
    sent: list[dict] = []

    def __init__(self, channels: list[str]):
        self._channels = channels

    @property
    def channels(self) -> list[str]:
        return self._channels

    def send(self, *, channel: str, recipient: str, subject: str, body: str) -> None:
        if channel not in self._channels:
            raise DeliveryError(f"Channel {channel} is not enabled")
        if not recipient:
            raise DeliveryError("Delivery recipient is missing")
        MockDeliveryProvider.sent.append(
            {
                "channel": channel,
                "recipient": recipient,
                "subject": subject,
                "body": body,
            }
        )


class SmtpDeliveryProvider(DeliveryProvider):
    name = "smtp"

    def __init__(self, *, host: str, port: int, username: str, password: str,
                 from_email: str, starttls: bool):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.from_email = from_email
        self.starttls = starttls

    @property
    def channels(self) -> list[str]:
        return ["email"]

    def send(self, *, channel: str, recipient: str, subject: str, body: str) -> None:
        if channel != "email":
            raise DeliveryError("SMTP provider supports the email channel only")
        if not recipient:
            raise DeliveryError("Delivery recipient is missing")
        message = EmailMessage()
        message["From"] = self.from_email
        message["To"] = recipient
        message["Subject"] = subject or "Unified School notification"
        message.set_content(body or "")
        try:
            with smtplib.SMTP(self.host, self.port, timeout=15) as client:
                client.ehlo()
                if self.starttls:
                    client.starttls()
                    client.ehlo()
                if self.username:
                    client.login(self.username, self.password)
                client.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            logger.warning("SMTP delivery failed: %s", type(exc).__name__)
            raise DeliveryError("SMTP delivery failed") from exc


class WebhookDeliveryProvider(DeliveryProvider):
    name = "webhook"

    def __init__(self, *, url: str, token: str, channels: list[str],
                 from_email: str):
        self.url = url
        self.token = token
        self._channels = channels
        self.from_email = from_email

    @property
    def channels(self) -> list[str]:
        return self._channels

    def send(self, *, channel: str, recipient: str, subject: str, body: str) -> None:
        if channel not in self._channels:
            raise DeliveryError(f"Channel {channel} is not enabled")
        if not recipient:
            raise DeliveryError("Delivery recipient is missing")
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        payload = {
            "channel": channel,
            "recipient": recipient,
            "subject": subject,
            "body": body,
            "from": self.from_email,
        }
        try:
            response = httpx.post(self.url, headers=headers, json=payload, timeout=15)
        except httpx.HTTPError as exc:
            logger.warning("Webhook delivery failed: %s", type(exc).__name__)
            raise DeliveryError("Webhook delivery failed") from exc
        if response.status_code >= 400:
            logger.warning("Webhook delivery HTTP failure: %s", response.status_code)
            raise DeliveryError("Webhook delivery failed")


def get_delivery_provider() -> DeliveryProvider:
    name = (settings.notification_provider or "disabled").strip().lower()
    channels = _parse_channels(settings.notification_channels) or ["email"]
    if name in ("", "disabled", "none", "off"):
        return DisabledDeliveryProvider()
    if name == "mock":
        return MockDeliveryProvider(channels)
    if name == "smtp":
        host = settings.notification_smtp_host.strip()
        if not host:
            return DisabledDeliveryProvider()
        return SmtpDeliveryProvider(
            host=host,
            port=max(1, settings.notification_smtp_port),
            username=settings.notification_smtp_username.strip(),
            password=settings.notification_smtp_password,
            from_email=settings.notification_from_email.strip()
            or "no-reply@unified-school.local",
            starttls=settings.notification_smtp_starttls,
        )
    if name == "webhook":
        url = settings.notification_webhook_url.strip()
        if not url:
            return DisabledDeliveryProvider()
        return WebhookDeliveryProvider(
            url=url,
            token=settings.notification_webhook_token.strip(),
            channels=channels,
            from_email=settings.notification_from_email.strip()
            or "no-reply@unified-school.local",
        )
    return DisabledDeliveryProvider()


def delivery_status() -> dict:
    provider = get_delivery_provider()
    return {
        "provider": provider.name,
        "available": not isinstance(provider, DisabledDeliveryProvider),
        "channels": provider.channels,
        "max_attempts": max(1, settings.notification_max_attempts),
    }

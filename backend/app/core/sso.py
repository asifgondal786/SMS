"""OIDC single sign-on helpers for tenants.

The flow is authorization-code + PKCE with a nonce and a single-use state row:

1. ``POST /api/v1/auth/sso/{slug}/start`` creates a login-state row and returns
   the provider authorization URL.
2. The provider redirects the browser to ``GET /api/v1/auth/sso/callback``.
   The callback consumes the state row, exchanges the code at the token
   endpoint, validates the ID token against the provider JWKS (signature,
   ``iss``, ``aud``, ``exp``, ``nonce``), resolves the school user and issues a
   short-lived single-use exchange code.
3. The browser lands on the frontend with ``?sso_code=...`` and exchanges it at
   ``POST /api/v1/auth/sso/exchange`` for the normal API JWT.

A ``mock://local`` issuer is available only outside production (``APP_ENV``
other than ``production``) so the flow can be exercised locally and in tests
without an external identity provider. It never contacts the network and is
clearly labelled in the admin response.
"""

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from urllib.parse import urlencode, urlparse

import httpx
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.models.sso_models import TenantSsoConfig

logger = logging.getLogger(__name__)

MOCK_ISSUER = "mock://local"
ALLOWED_DEFAULT_ROLES = (
    "student",
    "teacher",
    "parent",
    "accountant",
    "receptionist",
)
ALLOWED_ID_TOKEN_ALGS = {
    "RS256",
    "RS384",
    "RS512",
    "ES256",
    "ES384",
    "ES512",
    "PS256",
    "PS384",
    "PS512",
}
DISCOVERY_TTL_SECONDS = 300
JWKS_TTL_SECONDS = 300
MAX_DOMAINS = 50

_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_SCOPE_RE = re.compile(r"^[A-Za-z0-9 _.:/-]+$")

_discovery_cache: dict[str, tuple[float, dict]] = {}
_jwks_cache: dict[str, tuple[float, dict]] = {}
_schema_warning_logged = False


class SSOError(Exception):
    """A sign-in failure with a short, safe code for the frontend redirect."""

    def __init__(self, code: str, message: str | None = None):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def mock_provider_allowed() -> bool:
    return settings.app_env.strip().lower() not in ("production", "prod")


def is_mock_issuer(issuer: str | None) -> bool:
    return (issuer or "").strip() == MOCK_ISSUER


def _fernet() -> Fernet:
    digest = hashlib.sha256(
        f"unified-school-sso:{settings.jwt_secret}".encode("utf-8")
    ).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    if not value:
        return ""
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_issuer(value: str) -> str:
    """Validate and normalise the configured issuer."""

    text = (value or "").strip()
    if not text:
        return ""
    if text == MOCK_ISSUER:
        if not mock_provider_allowed():
            raise ValueError(
                "The mock SSO provider is only available outside production"
            )
        return text
    parsed = urlparse(text)
    if parsed.scheme == "https" and parsed.netloc:
        return text.rstrip("/")
    if parsed.scheme == "http" and parsed.netloc and mock_provider_allowed():
        return text.rstrip("/")
    raise ValueError("Issuer must be an https:// URL")


def normalize_domains(values: list[str]) -> list[str]:
    normalized: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = (raw or "").strip().lower().lstrip("@")
        if not text:
            continue
        if not _DOMAIN_RE.match(text):
            raise ValueError(f"'{text}' is not a valid email domain")
        if text not in seen:
            seen.add(text)
            normalized.append(text)
    if len(normalized) > MAX_DOMAINS:
        raise ValueError(
            f"At most {MAX_DOMAINS} allowed email domains can be configured"
        )
    return normalized


def stored_domains(row: TenantSsoConfig | None) -> list[str]:
    if row is None or not row.allowed_domains_json:
        return []
    try:
        data = json.loads(row.allowed_domains_json)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [str(item).strip().lower() for item in data if isinstance(item, str) and item.strip()]


def dump_domains(domains: list[str]) -> str:
    return json.dumps(domains, separators=(",", ":"))


def normalize_scopes(value: str) -> str:
    text = " ".join((value or "").split())
    if not text:
        text = "openid email profile"
    if not _SCOPE_RE.match(text):
        raise ValueError("Scopes may only contain letters, digits and _.:/-")
    scopes = list(dict.fromkeys(text.split(" ")))
    if "openid" not in scopes:
        scopes.insert(0, "openid")
    return " ".join(scopes)


def email_domain(email: str) -> str:
    if "@" not in email:
        return ""
    return email.rsplit("@", 1)[1].strip().lower()


def domain_allowed(email: str, domains: list[str]) -> bool:
    domain = email_domain(email)
    return bool(domain) and domain in domains


def generate_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def redirect_with(base: str, **params: str) -> str:
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}{urlencode(params)}"


def _http_get_json(url: str) -> dict:
    response = httpx.get(
        url,
        timeout=settings.sso_http_timeout_seconds,
        follow_redirects=True,
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def _http_post_form(url: str, data: dict) -> dict:
    response = httpx.post(
        url,
        data=data,
        timeout=settings.sso_http_timeout_seconds,
        follow_redirects=False,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object")
    return payload


def get_discovery(issuer: str) -> dict:
    cached = _discovery_cache.get(issuer)
    now_ts = time.time()
    if cached and cached[0] > now_ts:
        return cached[1]
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    try:
        metadata = _http_get_json(url)
    except Exception as error:  # noqa: BLE001 - provider errors must not leak
        raise SSOError(
            "discovery_failed", "Unable to load the identity provider configuration"
        ) from error
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri", "issuer"):
        if not isinstance(metadata.get(key), str) or not metadata[key].strip():
            raise SSOError(
                "discovery_invalid",
                "The identity provider metadata is incomplete",
            )
    if metadata["issuer"].rstrip("/") != issuer.rstrip("/"):
        raise SSOError(
            "discovery_invalid",
            "The identity provider issuer does not match the configuration",
        )
    _discovery_cache[issuer] = (now_ts + DISCOVERY_TTL_SECONDS, metadata)
    return metadata


def get_jwks(jwks_uri: str) -> dict:
    cached = _jwks_cache.get(jwks_uri)
    now_ts = time.time()
    if cached and cached[0] > now_ts:
        return cached[1]
    try:
        data = _http_get_json(jwks_uri)
    except Exception as error:  # noqa: BLE001
        raise SSOError(
            "jwks_failed", "Unable to load the identity provider signing keys"
        ) from error
    if not isinstance(data.get("keys"), list):
        raise SSOError(
            "jwks_invalid", "The identity provider signing keys are invalid"
        )
    _jwks_cache[jwks_uri] = (now_ts + JWKS_TTL_SECONDS, data)
    return data


def build_authorization_url(
    config: TenantSsoConfig,
    discovery: dict,
    *,
    state: str,
    nonce: str,
    code_challenge: str,
    redirect_uri: str,
) -> str:
    params = {
        "response_type": "code",
        "client_id": config.client_id,
        "redirect_uri": redirect_uri,
        "scope": config.scopes or "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    endpoint = discovery["authorization_endpoint"]
    return redirect_with(endpoint, **params)


def exchange_authorization_code(
    config: TenantSsoConfig,
    discovery: dict,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
) -> dict:
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": config.client_id,
        "code_verifier": code_verifier,
    }
    secret = decrypt_secret(config.client_secret_encrypted)
    if secret:
        data["client_secret"] = secret
    try:
        tokens = _http_post_form(discovery["token_endpoint"], data)
    except Exception as error:  # noqa: BLE001
        raise SSOError(
            "token_exchange_failed",
            "The identity provider rejected the authorization code",
        ) from error
    if not isinstance(tokens.get("id_token"), str) or not tokens["id_token"]:
        raise SSOError(
            "missing_id_token", "The identity provider did not return an ID token"
        )
    return tokens


def verify_id_token(
    config: TenantSsoConfig,
    discovery: dict,
    id_token: str,
    nonce: str,
) -> dict:
    try:
        header = jwt.get_unverified_header(id_token)
    except JWTError:
        raise SSOError("invalid_id_token", "The ID token is malformed") from None
    algorithm = header.get("alg")
    if algorithm not in ALLOWED_ID_TOKEN_ALGS:
        raise SSOError(
            "invalid_id_token", "Unsupported ID token signing algorithm"
        )
    jwks = get_jwks(discovery["jwks_uri"])
    keys = [key for key in jwks.get("keys", []) if isinstance(key, dict)]
    kid = header.get("kid")
    if kid:
        candidates = [key for key in keys if key.get("kid") == kid]
    else:
        candidates = keys
    if not candidates:
        raise SSOError("invalid_id_token", "Signing key not found")
    claims: dict | None = None
    for key in candidates:
        try:
            claims = jwt.decode(
                id_token,
                key,
                algorithms=[algorithm],
                audience=config.client_id,
                issuer=discovery["issuer"],
                options={
                    "require_exp": True,
                    "require_aud": True,
                    "require_iss": True,
                    "require_sub": True,
                    "verify_at_hash": False,
                },
            )
            break
        except JWTError:
            continue
    if claims is None:
        raise SSOError("invalid_id_token", "The ID token could not be verified")
    token_nonce = claims.get("nonce")
    if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, nonce):
        raise SSOError(
            "invalid_nonce", "The sign-in response did not match this request"
        )
    return claims


def claims_email(claims: dict) -> str:
    email = claims.get("email")
    if not isinstance(email, str) or "@" not in email:
        raise SSOError(
            "missing_email", "The identity provider did not share an email address"
        )
    if claims.get("email_verified") is False:
        raise SSOError(
            "email_unverified", "The identity provider has not verified this email"
        )
    return email.strip().lower()


def load_sso_config(db, tenant_id: str) -> tuple[TenantSsoConfig | None, bool]:
    """Load a tenant SSO row, reporting whether migration 024 is applied.

    A deployment without the SSO tables keeps serving every existing route;
    SSO reports ``available: false`` and refuses to start or update.
    """

    global _schema_warning_logged
    try:
        row = db.query(TenantSsoConfig).filter_by(tenant_id=tenant_id).first()
    except SQLAlchemyError:
        db.rollback()
        if not _schema_warning_logged:
            _schema_warning_logged = True
            logger.warning(
                "SSO tables are missing; apply migration 024 to enable single sign-on",
                exc_info=True,
            )
        return None, False
    return row, True

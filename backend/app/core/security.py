from datetime import datetime, timedelta, timezone
from uuid import uuid4

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

ALGORITHM = "HS256"
TOKEN_TYPE = "access"
MFA_CHALLENGE_TYPE = "mfa_challenge"

# Bcrypt hash of a random password that is never used for authentication.
# Verifying against it when an email is unknown keeps login response timing
# closer to the known-user path and avoids a trivial account-enumeration oracle.
DUMMY_PASSWORD_HASH = (
    "$2b$12$lEmMwMeyuaD5GLQCbLlhWuGa4BS1ySUdpsap76LUH4fSGstgX7qYu"
)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_context.verify(password, hashed)


def create_access_token(subject: str, token_version: int = 0) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": now,
        # Small backdate tolerates clock skew between serverless instances.
        "nbf": now - timedelta(seconds=5),
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "jti": uuid4().hex,
        "typ": TOKEN_TYPE,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "ver": max(0, int(token_version or 0)),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict | None:
    """Return the validated claims for an access token, or ``None``."""

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"verify_aud": False},
        )
    except JWTError:
        return None

    token_type = payload.get("typ")
    if token_type is not None and token_type != TOKEN_TYPE:
        return None

    issuer = payload.get("iss")
    if issuer is not None and issuer != settings.jwt_issuer:
        return None

    audience = payload.get("aud")
    if audience is not None:
        audiences = audience if isinstance(audience, list) else [audience]
        if settings.jwt_audience not in audiences:
            return None

    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject:
        return None
    return payload


def create_mfa_challenge_token(
    subject: str,
    token_version: int,
    *,
    jti: str,
    tenant_id: str,
    purpose: str,
) -> str:
    """Issue a short-lived token that can only complete the MFA step.

    The ``typ`` claim is checked strictly by both decoders: an access-token
    decoder rejects ``mfa_challenge`` tokens and this decoder rejects access
    tokens (and anything without the exact type, purpose and tenant claims).
    """

    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": now,
        "nbf": now - timedelta(seconds=5),
        "exp": now + timedelta(seconds=max(30, int(settings.mfa_challenge_ttl_seconds))),
        "jti": jti,
        "typ": MFA_CHALLENGE_TYPE,
        "pur": purpose,
        "tid": tenant_id,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "ver": max(0, int(token_version or 0)),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_mfa_challenge_token(token: str) -> dict | None:
    """Return validated MFA challenge claims, or ``None``."""

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"verify_aud": False},
        )
    except JWTError:
        return None
    if payload.get("typ") != MFA_CHALLENGE_TYPE:
        return None
    if payload.get("iss") != settings.jwt_issuer:
        return None
    audience = payload.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if settings.jwt_audience not in audiences:
        return None
    for field in ("sub", "jti", "tid", "pur"):
        value = payload.get(field)
        if not isinstance(value, str) or not value:
            return None
    return payload


def decode_token(token: str) -> str | None:
    """Return the subject for a valid access token.

    Tokens issued before Stage H do not contain ``typ``/``iss``/``aud`` claims;
    those legacy tokens remain valid until they expire so the hardening release
    does not sign every existing session out at once. New tokens always carry
    the full claim set and are checked strictly.
    """

    payload = decode_access_token(token)
    return payload["sub"] if payload else None

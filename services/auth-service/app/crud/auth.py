"""
Token management operations for Auth Service.

Encapsulates all JWT creation / validation logic and **async** database
operations for refresh-token tracking and access-token blacklisting.

The token blacklist is backed by Redis for sub-millisecond lookups on
every authenticated request, with Postgres as a durable fallback.

Security notes
--------------
* Access tokens are **stateless** JWTs with a short TTL (default 30 min).
* Refresh tokens are **opaque** random strings whose SHA-256 hash is
  stored in the ``refresh_tokens`` table.  The raw value is only ever
  held in memory or sent to the client.
* On logout the refresh token row is soft-revoked and, optionally,
  the access token's ``jti`` is written to both Redis and ``token_blacklist``.
* ``cleanup_expired_tokens`` should be called periodically (e.g. via
  a cron job or startup task) to prune stale rows.
"""

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Optional

from jose import JWTError, jwt
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.auth import RefreshToken, TokenBlacklist
from ..schemas.auth import TokenPayload

import sys
sys.path.append("../../shared")
from common.config import settings
from common.redis import get_redis

logger = logging.getLogger(__name__)


# ==============================================================================
# Constants
# ==============================================================================

ACCESS_TOKEN_EXPIRE_MINUTES: int = settings.access_token_expire_minutes
REFRESH_TOKEN_EXPIRE_DAYS: int = 7
ALGORITHM: str = settings.algorithm
SECRET_KEY: str = settings.secret_key

_BLACKLIST_PREFIX: str = "bl:"


# ==============================================================================
# Token Creation  (CPU-only — no I/O, stays synchronous)
# ==============================================================================

def create_access_token(
    user_id: int,
    email: str,
    role: str,
    owner_id: int,
    company_id: Optional[int] = None,
    expires_delta: Optional[timedelta] = None,
) -> tuple[str, str, datetime]:
    """
    Create a signed JWT access token.

    Args:
        user_id:       Authenticated user's primary key.
        email:         User email embedded in the token.
        role:          User role string (owner / admin / employee / viewer).
        owner_id:      Tenant identifier (business-owner user ID).
        company_id:    Company identifier for tenant metadata.
        expires_delta: Custom lifetime; falls back to config default.

    Returns:
        Tuple of (encoded_jwt, jti, expiry_datetime).
    """
    jti: str = uuid.uuid4().hex
    now: datetime = datetime.utcnow()
    expire: datetime = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))

    payload: dict = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "owner_id": owner_id,
        "company_id": company_id,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "token_type": "access",
    }

    encoded_jwt: str = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt, jti, expire


def create_refresh_token() -> str:
    """
    Generate a cryptographically random refresh token string.

    The raw value is returned to the caller (and ultimately to the
    client).  Only a SHA-256 hash of this value is persisted.

    Returns:
        A URL-safe random string of 64 characters.
    """
    return secrets.token_urlsafe(48)


# ==============================================================================
# Token Hashing / Decoding  (CPU-only)
# ==============================================================================

def hash_token(token: str) -> str:
    """
    Compute the SHA-256 hex digest of a token value.

    Args:
        token: Raw token string.

    Returns:
        64-character lowercase hex digest.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def decode_access_token(token: str) -> Optional[TokenPayload]:
    """
    Decode and validate a JWT access token.

    Args:
        token: The encoded JWT string.

    Returns:
        A ``TokenPayload`` if the token is valid and not expired,
        or ``None`` if validation fails for any reason.
    """
    try:
        payload: dict = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return TokenPayload(**payload)
    except (JWTError, KeyError, ValueError):
        return None


# ==============================================================================
# Refresh Token Persistence  (async)
# ==============================================================================

async def store_refresh_token(
    db: AsyncSession,
    user_id: int,
    owner_id: int,
    raw_token: str,
    device_info: Optional[str] = None,
    ip_address: Optional[str] = None,
    expires_days: int = REFRESH_TOKEN_EXPIRE_DAYS,
) -> RefreshToken:
    """
    Persist a new refresh token (hashed) in the database.

    Args:
        db:           Async database session.
        user_id:      User the token belongs to.
        owner_id:     Tenant / owner ID for multi-tenant filtering.
        raw_token:    The plain-text token (will be hashed before storage).
        device_info:  Optional user-agent or device name.
        ip_address:   Optional client IP address.
        expires_days: Number of days until the token expires.

    Returns:
        The newly created ``RefreshToken`` row.
    """
    token_hash: str = hash_token(raw_token)
    expires_at: datetime = datetime.utcnow() + timedelta(days=expires_days)

    db_token = RefreshToken(
        user_id=user_id,
        owner_id=owner_id,
        token_hash=token_hash,
        device_info=device_info,
        ip_address=ip_address,
        expires_at=expires_at,
    )

    db.add(db_token)
    await db.commit()
    await db.refresh(db_token)

    return db_token


async def verify_refresh_token(
    db: AsyncSession,
    raw_token: str,
) -> Optional[RefreshToken]:
    """
    Look up a refresh token by its hash and validate it.

    Args:
        db:        Async database session.
        raw_token: The plain-text refresh token from the client.

    Returns:
        The ``RefreshToken`` row if valid, or ``None`` if the token
        is unknown, revoked, or expired.
    """
    token_hash: str = hash_token(raw_token)

    result = await db.execute(
        select(RefreshToken).filter(
            RefreshToken.token_hash == token_hash,
            RefreshToken.is_revoked == False,  # noqa: E712
        )
    )
    db_token: Optional[RefreshToken] = result.scalar_one_or_none()

    if db_token is None:
        return None

    # Check expiry
    if db_token.is_expired:
        db_token.is_revoked = True
        await db.commit()
        return None

    return db_token


# ==============================================================================
# Revocation  (async)
# ==============================================================================

async def revoke_refresh_token(db: AsyncSession, raw_token: str) -> bool:
    """
    Revoke a single refresh token (logout one session).

    Args:
        db:        Async database session.
        raw_token: The plain-text refresh token.

    Returns:
        ``True`` if a matching active token was found and revoked.
    """
    token_hash: str = hash_token(raw_token)

    result = await db.execute(
        select(RefreshToken).filter(
            RefreshToken.token_hash == token_hash,
            RefreshToken.is_revoked == False,  # noqa: E712
        )
    )
    db_token: Optional[RefreshToken] = result.scalar_one_or_none()

    if db_token is None:
        return False

    db_token.is_revoked = True
    await db.commit()
    return True


async def revoke_all_user_tokens(db: AsyncSession, user_id: int) -> int:
    """
    Revoke every active refresh token for a user (logout everywhere).

    Args:
        db:      Async database session.
        user_id: The user whose tokens should be revoked.

    Returns:
        The number of tokens that were revoked.
    """
    result = await db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.is_revoked == False,  # noqa: E712
        )
        .values(is_revoked=True)
    )
    await db.commit()
    return result.rowcount  # type: ignore[return-value]


# ==============================================================================
# Access Token Blacklist  (Redis-first, Postgres fallback)
# ==============================================================================

async def blacklist_access_token(
    db: AsyncSession,
    jti: str,
    user_id: int,
    expires_at: datetime,
) -> None:
    """
    Add an access token's JTI to both Redis (fast lookups) and
    Postgres (durable persistence).

    Args:
        db:         Async database session.
        jti:        The JWT ID claim.
        user_id:    The user who owned the token.
        expires_at: When the JWT would have naturally expired.
    """
    # ---- Redis (sub-millisecond lookups) ----
    ttl_seconds: int = int((expires_at - datetime.utcnow()).total_seconds())
    if ttl_seconds > 0:
        try:
            r = await get_redis()
            await r.setex(f"{_BLACKLIST_PREFIX}{jti}", ttl_seconds, "1")
        except Exception:
            logger.warning("Failed to write JTI %s to Redis blacklist", jti)

    # ---- Postgres (durable source of truth) ----
    entry = TokenBlacklist(
        jti=jti,
        user_id=user_id,
        expires_at=expires_at,
    )
    db.add(entry)
    await db.commit()


async def is_token_blacklisted(
    jti: str,
    db: Optional[AsyncSession] = None,
) -> bool:
    """
    Check whether an access token's JTI has been blacklisted.

    Checks Redis first for speed (~0.1 ms); falls back to Postgres
    if Redis is unavailable.

    Args:
        jti: The JWT ID claim to look up.
        db:  Optional async database session for the Postgres fallback.

    Returns:
        ``True`` if the JTI exists in the blacklist.
    """
    # ---- Redis fast path ----
    try:
        r = await get_redis()
        if await r.exists(f"{_BLACKLIST_PREFIX}{jti}"):
            return True
    except Exception:
        logger.debug("Redis unavailable for blacklist check, falling back to DB")

    # ---- Postgres fallback ----
    if db is not None:
        result = await db.execute(
            select(TokenBlacklist).filter(TokenBlacklist.jti == jti)
        )
        return result.scalar_one_or_none() is not None

    return False


# ==============================================================================
# Maintenance  (async)
# ==============================================================================

async def cleanup_expired_tokens(db: AsyncSession) -> dict[str, int]:
    """
    Delete expired refresh tokens and blacklist entries.

    Should be called periodically to keep the tables compact.
    Redis entries auto-expire via TTL so no cleanup is needed there.

    Args:
        db: Async database session.

    Returns:
        Dictionary with counts of deleted rows per table.
    """
    now: datetime = datetime.utcnow()

    refresh_result = await db.execute(
        delete(RefreshToken).where(RefreshToken.expires_at < now)
    )
    blacklist_result = await db.execute(
        delete(TokenBlacklist).where(TokenBlacklist.expires_at < now)
    )
    await db.commit()

    return {
        "refresh_tokens_deleted": refresh_result.rowcount,  # type: ignore[dict-item]
        "blacklist_entries_deleted": blacklist_result.rowcount,  # type: ignore[dict-item]
    }

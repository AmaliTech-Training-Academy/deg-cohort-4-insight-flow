"""Login rate limiting: slows down password guessing.

Two limits:
- per client IP: 5 login attempts a minute, whatever the result;
- per account: 10 failed logins in 15 minutes for one email, from any IP. Only
  failures count, so someone who types the right password is never slowed down,
  and guessing one account from many IPs is still stopped. It counts the email that
  was typed, whether or not it exists, so it never tells which accounts exist.

Counters live in Redis when REDIS_URL is set (shared by every app process, kept
across restarts), else in memory. Tests always use memory. If Redis cannot be
reached, the check is skipped and logged rather than blocking every login:
passwords stay slow to try (Argon2).
"""

import logging
from functools import lru_cache

from fastapi import HTTPException, Request, status
from limits import parse
from limits.storage import MemoryStorage, Storage, storage_from_string
from limits.strategies import MovingWindowRateLimiter

from app.core.config import get_settings

logger = logging.getLogger(__name__)

LOGIN_LIMIT = parse("5/minute")
FAILED_LOGIN_LIMIT = parse("10/15 minutes")


@lru_cache
def _storage() -> Storage:
    settings = get_settings()
    if settings.redis_url is not None and settings.environment != "test":
        return storage_from_string(settings.redis_url.get_secret_value())
    return MemoryStorage()


def _limiter() -> MovingWindowRateLimiter:
    return MovingWindowRateLimiter(_storage())


def _allowed(check, *keys: str) -> bool:
    """Run a limiter call; True (allow) if the counter store cannot be reached."""
    try:
        return check(*keys)
    except Exception as exc:  # Redis down or unreachable: never lock everyone out
        logger.warning("Login rate limit skipped: counter store unavailable (%s)", type(exc).__name__)
        return True


def _account_key(email: str) -> str:
    return email.strip().lower()


def limit_login_attempts(request: Request) -> None:
    """Allow 5 login attempts per minute per client IP; the 6th gets 429."""
    ip = request.client.host if request.client else "unknown"
    if not _allowed(lambda *k: _limiter().hit(LOGIN_LIMIT, *k), "login", ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again in a minute.",
            headers={"Retry-After": "60"},
        )


def check_account_not_locked(email: str) -> None:
    """429 if this email had 10 failed logins in the last 15 minutes."""
    if not _allowed(lambda *k: _limiter().test(FAILED_LOGIN_LIMIT, *k), "login-failed", _account_key(email)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed logins for this account. Try again in 15 minutes.",
            headers={"Retry-After": "900"},
        )


def record_failed_login(email: str) -> None:
    """Count one failed login for this email (whether or not the account exists)."""
    _allowed(lambda *k: _limiter().hit(FAILED_LOGIN_LIMIT, *k), "login-failed", _account_key(email))


def reset_rate_limits() -> None:
    """Clear all counters (used by tests)."""
    _storage().reset()

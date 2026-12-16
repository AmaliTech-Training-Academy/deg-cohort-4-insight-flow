"""Login rate limiting: slows down password guessing from one IP address."""

from fastapi import HTTPException, Request, status
from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter

LOGIN_LIMIT = parse("5/minute")

# In-memory: counts are per app process and reset on restart.
_storage = MemoryStorage()
_limiter = MovingWindowRateLimiter(_storage)


def limit_login_attempts(request: Request) -> None:
    """Allow 5 login attempts per minute per client IP; the 6th gets 429."""
    ip = request.client.host if request.client else "unknown"
    if not _limiter.hit(LOGIN_LIMIT, "login", ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again in a minute.",
            headers={"Retry-After": "60"},
        )


def reset_rate_limits() -> None:
    """Clear all counters (used by tests)."""
    _storage.reset()

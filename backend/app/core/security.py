"""Password hashing helpers (Argon2 via pwdlib)."""

from pwdlib import PasswordHash

_hasher = PasswordHash.recommended()  # Argon2id with safe defaults

# Verified against when the email is unknown, so login takes the same time
# whether or not the account exists (prevents user enumeration by timing).
DUMMY_HASH = _hasher.hash("dummy-password-for-constant-time-login")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _hasher.verify(password, password_hash)

"""
Authentication and session security primitives for Opportunity Radar (Phase 1 & Phase 2).

Phase 1 established session middleware, fail-closed secret/bcrypt checks, bounded request
bodies, login rate limiting, and CSRF-protected /logout.
Phase 2 protects GET /review and POST /review/{record_id} with session authentication,
session-bound CSRF validation, allowlisted decisions, and atomic SQLite audit logging.
"""

import os
import re
import secrets
import threading
import time
from collections import deque
from typing import Deque, Dict

import bcrypt
from fastapi import HTTPException, Request, status

MIN_SECRET_KEY_LENGTH = 32
MAX_BCRYPT_PASSWORD_BYTES = 72
MIN_BCRYPT_COST = 4
MAX_BCRYPT_COST = 31
MAX_LOGIN_BODY_BYTES = 8192  # 8 KB hard cap on login/form POST bodies

# Standard modular crypt format for bcrypt:
# $2a$, $2b$, or $2y$, followed by 2-digit cost, '$', 22-char radix-64 salt (22nd char in [.Oeu]), and 31-char hash
BCRYPT_HASH_PATTERN = re.compile(
    r"^\$2([aby])\$(\d{2})\$([./A-Za-z0-9]{21}[.Oeu])([./A-Za-z0-9]{31})$"
)

FORBIDDEN_SECRET_KEYS = frozenset(
    {
        "replace_with_at_least_32_characters_of_cryptographic_randomness",
        "replace_this_with_a_long_cryptographically_secure_random_string",
        "replace_with_at_least_32_characters_of_random_entropy",
        "unsafe-default-dev-key",
        "changeme",
        "secret",
        "development-secret-key-change-me-immediately",
    }
)

# Pre-computed valid bcrypt hash used to equalize timing when username or password length is invalid
DUMMY_BCRYPT_HASH: str = bcrypt.hashpw(
    b"opportunity-radar-dummy-password-for-timing-parity",
    bcrypt.gensalt(rounds=12),
).decode("utf-8")


def get_secret_key() -> str:
    """
    Retrieve and validate SECRET_KEY.
    Fails closed if missing, shorter than 32 characters, or matching known placeholder values.
    Never logs or includes the secret value in exception messages.
    Generate a valid key via: secrets.token_urlsafe(32)
    """
    secret_key = os.environ.get("SECRET_KEY", "").strip()
    if len(secret_key) < MIN_SECRET_KEY_LENGTH:
        raise RuntimeError(
            f"CRITICAL: SECRET_KEY environment variable must be set and at least "
            f"{MIN_SECRET_KEY_LENGTH} characters long. "
            f'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    if (
        secret_key.lower() in FORBIDDEN_SECRET_KEYS
        or secret_key.lower().startswith("replace_with_")
        or secret_key.lower().startswith("replace_this_")
        or len(set(secret_key)) < 8
    ):
        raise RuntimeError(
            "CRITICAL: SECRET_KEY is set to a known placeholder or low-entropy value. "
            'Generate a fresh key with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
        )
    return secret_key


def is_production() -> bool:
    """Return True only when ENVIRONMENT is explicitly set to 'production'."""
    return os.environ.get("ENVIRONMENT", "development").strip().lower() == "production"


async def read_bounded_body(request: Request, max_bytes: int = MAX_LOGIN_BODY_BYTES) -> bytes:
    """
    Read request body stream up to max_bytes (default 8 KB).
    Checks len(chunks) + len(chunk) > max_bytes BEFORE extending the bytearray
    so oversized chunks never allocate beyond max_bytes even when Content-Length is missing or falsified.
    Raises HTTPException(413) if exceeded.
    """
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="Request body too large.",
                )
        except ValueError:
            pass

    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Request body too large.",
            )
        chunks.extend(chunk)
    return bytes(chunks)


def is_valid_bcrypt_hash(hashed_password: str) -> bool:
    """
    Validate structure, salt encoding, and supported logarithmic cost range (04..31)
    for a bcrypt modular crypt hash string.
    """
    if not isinstance(hashed_password, str):
        return False
    match = BCRYPT_HASH_PATTERN.match(hashed_password)
    if not match:
        return False
    cost = int(match.group(2))
    if not (MIN_BCRYPT_COST <= cost <= MAX_BCRYPT_COST):
        return False
    return True


def validate_admin_config() -> tuple[str, str]:
    """
    Validate that ADMIN_USERNAME and ADMIN_PASSWORD_HASH are present, structurally valid,
    and within bcrypt's supported cost factor range (4..31).
    Raises RuntimeError if missing or malformed. Never logs secret values.
    """
    admin_username = os.environ.get("ADMIN_USERNAME", "").strip()
    admin_password_hash = os.environ.get("ADMIN_PASSWORD_HASH", "").strip()

    if not admin_username or not admin_password_hash:
        raise RuntimeError("ADMIN_USERNAME and ADMIN_PASSWORD_HASH must be configured.")

    if not is_valid_bcrypt_hash(admin_password_hash):
        raise RuntimeError(
            "ADMIN_PASSWORD_HASH is not a valid bcrypt hash with a supported cost factor (04-31)."
        )

    return admin_username, admin_password_hash


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a plaintext password against a bcrypt hash while enforcing the 72-byte bcrypt limit
    and avoiding timing leaks on overlong passwords.
    """
    if not isinstance(plain_password, str) or not isinstance(hashed_password, str):
        return False

    password_bytes = plain_password.encode("utf-8")
    over_limit = len(password_bytes) > MAX_BCRYPT_PASSWORD_BYTES
    candidate_bytes = password_bytes[:MAX_BCRYPT_PASSWORD_BYTES]
    target_hash = (
        hashed_password.encode("utf-8")
        if is_valid_bcrypt_hash(hashed_password)
        else DUMMY_BCRYPT_HASH.encode("utf-8")
    )

    try:
        matched = bcrypt.checkpw(candidate_bytes, target_hash)
    except ValueError:
        return False

    return bool(matched and not over_limit)


def authenticate_admin(username: str, password: str) -> bool:
    """
    Constant-time administrator authentication.
    Always performs a full bcrypt check even if the username does not match.
    Raises RuntimeError if administrator environment variables are missing or malformed.
    """
    expected_username, expected_hash = validate_admin_config()
    username_ok = secrets.compare_digest(
        username.encode("utf-8"),
        expected_username.encode("utf-8"),
    )
    target_hash = expected_hash if username_ok else DUMMY_BCRYPT_HASH
    password_ok = verify_password(password, target_hash)
    return bool(username_ok and password_ok and len(password) > 0)


def generate_csrf_token() -> str:
    """Generate a cryptographically strong URL-safe CSRF token."""
    return secrets.token_urlsafe(32)


def ensure_csrf_token(request: Request) -> str:
    """Return the current session's CSRF token, generating and storing one if absent."""
    token = request.session.get("csrf_token")
    if not token:
        token = generate_csrf_token()
        request.session["csrf_token"] = token
    return str(token)


def verify_csrf_token(request: Request, submitted_token: str) -> None:
    """Validate a submitted CSRF token against the session-bound token."""
    session_token = request.session.get("csrf_token")
    if not session_token or not submitted_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing CSRF token",
        )
    if not secrets.compare_digest(str(session_token), str(submitted_token)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF token",
        )


def require_admin(request: Request) -> str:
    """FastAPI dependency enforcing an authenticated administrator session."""
    if request.session.get("authenticated") is not True:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    admin_user = request.session.get("admin_user")
    if not admin_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session state",
        )
    return str(admin_user)


class LoginRateLimiter:
    """
    Thread-safe, bounded, in-memory sliding-window login rate limiter.
    Limitation: State is per-process and resets on application restart.
    Does not trust X-Forwarded-For headers.
    """

    def __init__(self, max_attempts: int = 5, window_seconds: float = 60.0, max_keys: int = 1024):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._attempts: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _cleanup_expired(self, now: float) -> None:
        cutoff = now - self.window_seconds
        expired_keys = []
        for key, timestamps in self._attempts.items():
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if not timestamps:
                expired_keys.append(key)
        for key in expired_keys:
            del self._attempts[key]

    def is_allowed(self, client_ip: str) -> bool:
        now = time.monotonic()
        key = client_ip or "unknown"
        with self._lock:
            self._cleanup_expired(now)
            if key not in self._attempts and len(self._attempts) >= self.max_keys:
                oldest_key = next(iter(self._attempts))
                del self._attempts[oldest_key]

            bucket = self._attempts.setdefault(key, deque())
            if len(bucket) >= self.max_attempts:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._attempts.clear()


login_rate_limiter = LoginRateLimiter()

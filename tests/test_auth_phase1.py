import asyncio
import base64
import json
import secrets
import urllib.parse
import bcrypt
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from starlette.testclient import TestClient

from src.app import app
from src.auth import (
    MAX_LOGIN_BODY_BYTES,
    LoginRateLimiter,
    generate_csrf_token,
    get_secret_key,
    is_production,
    is_valid_bcrypt_hash,
    login_rate_limiter,
    read_bounded_body,
    validate_admin_config,
    verify_csrf_token,
    verify_password,
)

TEST_ADMIN_USER = "usman_admin"
TEST_ADMIN_PASS = "CorrectHorseBatteryStaple!2026"
TEST_ADMIN_HASH = bcrypt.hashpw(
    TEST_ADMIN_PASS.encode("utf-8"), bcrypt.gensalt(rounds=4)
).decode("utf-8")


@pytest.fixture(autouse=True)
def setup_auth_env(monkeypatch):
    login_rate_limiter.reset()
    monkeypatch.setenv("ADMIN_USERNAME", TEST_ADMIN_USER)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", TEST_ADMIN_HASH)
    monkeypatch.setenv("ENVIRONMENT", "development")
    yield
    login_rate_limiter.reset()


def test_secret_key_missing_or_short_fails_closed(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="must be set and at least 32"):
        get_secret_key()

    short_secret = "short_secret_value_12345"
    monkeypatch.setenv("SECRET_KEY", short_secret)
    with pytest.raises(RuntimeError) as exc_info:
        get_secret_key()
    assert short_secret not in str(exc_info.value)


def test_secret_key_rejects_known_placeholders_and_low_entropy(monkeypatch):
    placeholders = [
        "replace_with_at_least_32_characters_of_cryptographic_randomness",
        "replace_with_custom_placeholder_value_over_32_chars",
        "a" * 40,
    ]
    for bad_key in placeholders:
        monkeypatch.setenv("SECRET_KEY", bad_key)
        with pytest.raises(RuntimeError) as exc_info:
            get_secret_key()
        assert bad_key not in str(exc_info.value)


def test_secret_key_accepts_strong_token_urlsafe(monkeypatch):
    strong_key = secrets.token_urlsafe(32)
    monkeypatch.setenv("SECRET_KEY", strong_key)
    assert get_secret_key() == strong_key


def test_validate_admin_config_enforces_bcrypt_structure_and_cost_range(monkeypatch):
    assert is_valid_bcrypt_hash(TEST_ADMIN_HASH) is True

    low_cost_hash = "$2b$03$" + TEST_ADMIN_HASH[7:]
    high_cost_hash = "$2b$32$" + TEST_ADMIN_HASH[7:]
    placeholder_hash = "$2b$12$replace_with_valid_60_character_bcrypt_hash_string000"

    assert is_valid_bcrypt_hash(low_cost_hash) is False
    assert is_valid_bcrypt_hash(high_cost_hash) is False
    assert is_valid_bcrypt_hash(placeholder_hash) is False

    monkeypatch.setenv("ADMIN_PASSWORD_HASH", high_cost_hash)
    with pytest.raises(RuntimeError, match="supported cost factor"):
        validate_admin_config()

    client = TestClient(app)
    resp = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS},
    )
    assert resp.status_code == 500
    assert "configuration error" in resp.text.lower()


def test_bcrypt_72_byte_limit_enforced():
    exact_72 = "A" * 72
    hash_72 = bcrypt.hashpw(exact_72.encode("utf-8"), bcrypt.gensalt(rounds=4)).decode("utf-8")

    assert verify_password(exact_72, hash_72) is True
    assert verify_password(exact_72 + "B", hash_72) is False
    assert verify_password("€" * 25, hash_72) is False


def test_oversized_streamed_body_rejected_before_bytearray_extend():
    chunks_sent = [b"x" * 4096, b"y" * 4096, b"z" * 10]

    async def receive():
        if chunks_sent:
            return {
                "type": "http.request",
                "body": chunks_sent.pop(0),
                "more_body": bool(chunks_sent),
            }
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/login",
        "headers": [],
    }
    request = Request(scope, receive)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(read_bounded_body(request, max_bytes=MAX_LOGIN_BODY_BYTES))
    assert exc_info.value.status_code == 413


def test_login_oversized_payload_returns_413():
    client = TestClient(app)
    huge_password = "P" * (MAX_LOGIN_BODY_BYTES + 500)
    resp = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": huge_password},
    )
    assert resp.status_code == 413
    assert "8 KB" in resp.text


def test_login_valid_and_invalid_credentials_and_cookie_flags(monkeypatch):
    client = TestClient(app)

    bad_resp = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": "wrong-password"},
        follow_redirects=False,
    )
    assert bad_resp.status_code == 401
    assert "radar_session" not in bad_resp.cookies

    bad_user_resp = client.post(
        "/login",
        data={"username": "not_the_admin", "password": TEST_ADMIN_PASS},
        follow_redirects=False,
    )
    assert bad_user_resp.status_code == 401

    ok_resp = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS},
        follow_redirects=False,
    )
    assert ok_resp.status_code == 303
    assert ok_resp.headers["location"] == "/review"

    set_cookie = ok_resp.headers.get("set-cookie", "").lower()
    assert "radar_session=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" not in set_cookie

    assert is_production() is False
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert is_production() is True


def test_login_rate_limiting_blocks_brute_force_and_ignores_forwarded_headers():
    client = TestClient(app)
    for i in range(5):
        resp = client.post(
            "/login",
            data={"username": TEST_ADMIN_USER, "password": "wrong"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS},
        headers={"X-Forwarded-For": "198.51.100.99"},
    )
    assert blocked.status_code == 429
    assert "too many login attempts" in blocked.text.lower()

    tiny_limiter = LoginRateLimiter(max_attempts=2, window_seconds=0.05, max_keys=3)
    assert tiny_limiter.is_allowed("ip1") is True
    assert tiny_limiter.is_allowed("ip2") is True
    assert tiny_limiter.is_allowed("ip3") is True
    assert tiny_limiter.is_allowed("ip4") is True
    assert len(tiny_limiter._attempts) <= 3


def test_csrf_helpers_and_post_logout_protection():
    token = generate_csrf_token()
    assert len(token) >= 32

    client = TestClient(app)

    assert client.get("/logout").status_code == 405
    assert client.post("/logout", data={"csrf_token": "any"}).status_code == 401

    login_resp = client.post(
        "/login",
        data={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS},
        follow_redirects=False,
    )
    assert login_resp.status_code == 303

    missing_csrf = client.post("/logout", data={}, follow_redirects=False)
    assert missing_csrf.status_code == 403

    wrong_csrf = client.post(
        "/logout", data={"csrf_token": "forged_token_value"}, follow_redirects=False
    )
    assert wrong_csrf.status_code == 403

    cookie_val = client.cookies.get("radar_session").strip('"')
    payload_b64 = cookie_val.split(".")[0]
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    session_data = json.loads(base64.b64decode(padded).decode("utf-8"))
    csrf_token = session_data["csrf_token"]

    logout_resp = client.post(
        "/logout",
        data=urllib.parse.urlencode({"csrf_token": csrf_token}),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        follow_redirects=False,
    )
    assert logout_resp.status_code == 303
    assert logout_resp.headers["location"] == "/login"
    assert client.post("/logout", data={"csrf_token": csrf_token}).status_code == 401

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.auth_config import get_auth_settings
from app.main import auth_config


def test_auth_config_requires_both_supabase_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "")
    get_auth_settings.cache_clear()
    try:
        with pytest.raises(HTTPException) as error:
            auth_config()
    finally:
        get_auth_settings.cache_clear()

    assert error.value.status_code == 503
    assert "SUPABASE_URL" in error.value.detail
    assert "SUPABASE_PUBLISHABLE_KEY" in error.value.detail


def test_auth_config_exposes_only_public_supabase_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co/")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    get_auth_settings.cache_clear()
    try:
        config = auth_config()
    finally:
        get_auth_settings.cache_clear()

    assert config == {
        "supabaseUrl": "https://example.supabase.co",
        "supabasePublishableKey": "sb_publishable_test",
    }


def test_authentication_requires_a_bearer_token() -> None:
    from app.auth import get_current_user

    with pytest.raises(HTTPException) as error:
        get_current_user(credentials=None)

    assert error.value.status_code == 401


@pytest.mark.parametrize(
    ("role", "expected_status"),
    [("authenticated", None), ("service_role", 401)],
)
def test_jwt_authentication_accepts_user_role_only(
    role: str,
    expected_status: int | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    import app.auth as auth

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    get_auth_settings.cache_clear()
    claims = {"sub": "user-123", "role": role}
    monkeypatch.setattr(
        auth,
        "_get_jwks_client",
        lambda _url: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(key="test-key")
        ),
    )
    monkeypatch.setattr(auth.jwt, "decode", lambda *_args, **_kwargs: claims)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="test-token")
    try:
        if expected_status:
            with pytest.raises(HTTPException) as error:
                auth.get_current_user(credentials)
            assert error.value.status_code == expected_status
        else:
            assert auth.get_current_user(credentials) == claims
    finally:
        get_auth_settings.cache_clear()


def test_pending_import_previews_expire() -> None:
    import app.main as main

    main.PENDING.clear()
    main.PENDING["expired"] = {
        "created_monotonic": 10,
        "content": b"expired",
    }
    main.PENDING["fresh"] = {
        "created_monotonic": 20,
        "content": b"fresh",
    }
    try:
        main.purge_expired_imports(current_time=19 + main.PENDING_TTL_SECONDS)
        assert "expired" not in main.PENDING
        assert "fresh" in main.PENDING
    finally:
        main.PENDING.clear()


def test_auth_pages_and_project_hub_shell_are_available() -> None:
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        for path in ("/login", "/signup", "/auth/callback?code=one-time-code"):
            assert client.get(path).status_code == 200
        callback = client.get("/auth/callback?code=one-time-code")
        assert callback.headers["referrer-policy"] == "no-referrer"
        hub = client.get("/")
        assert hub.status_code == 200
        assert "window.pybiAuthEnabled = true" in hub.text
        assert "Project Hub" in hub.text

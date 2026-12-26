"""
Unit tests for auth.firebase.initialize_firebase()'s configured-vs-not
credential handling. No real Firebase, no network.
"""

import pytest

import auth.firebase as firebase_module
from config import Settings, get_settings


@pytest.fixture(autouse=True)
def reset_firebase_app():
    """Ensure the module-level _firebase_app global doesn't leak across tests."""
    firebase_module._firebase_app = None
    yield
    firebase_module._firebase_app = None
    get_settings.cache_clear()


def test_configured_malformed_json_in_production_raises(monkeypatch):
    """Bad FIREBASE_SERVICE_ACCOUNT_JSON + is_production=True must fail fast."""
    settings = Settings(
        APP_ENV="production",
        FIREBASE_SERVICE_ACCOUNT_JSON="{not valid json",
        FIREBASE_CREDENTIALS_PATH="/nonexistent/path.json",
    )
    monkeypatch.setattr(firebase_module, "get_settings", lambda: settings)

    with pytest.raises(Exception):
        firebase_module.initialize_firebase()

    # Must not have silently fallen back to ADC.
    assert firebase_module._firebase_app is None


def test_not_configured_in_dev_falls_back_without_raising(monkeypatch):
    """No credential configured + not production -> quiet ADC/skip fallback."""
    settings = Settings(
        APP_ENV="development",
        FIREBASE_SERVICE_ACCOUNT_JSON="",
        FIREBASE_CREDENTIALS_PATH="/nonexistent/path.json",
    )
    monkeypatch.setattr(firebase_module, "get_settings", lambda: settings)

    class FakeApp:
        pass

    def fake_initialize_app(*args, **kwargs):
        if args or kwargs:
            # Called with a credential -> simulate failure (path doesn't exist).
            raise ValueError("no such file")
        # Called with no args -> simulate successful ADC init.
        return FakeApp()

    monkeypatch.setattr(firebase_module.firebase_admin, "initialize_app", fake_initialize_app)

    firebase_module.initialize_firebase()

    assert isinstance(firebase_module._firebase_app, FakeApp)


@pytest.mark.asyncio
async def test_only_password_sessions_can_access_projects(monkeypatch, db_session):
    from fastapi import HTTPException
    from fastapi.security import HTTPAuthorizationCredentials
    from auth import middleware

    claims = {"uid": "uid", "email": "user@example.com", "firebase": {"sign_in_provider": "google.com"}}
    monkeypatch.setattr(middleware, "verify_id_token", lambda token: claims)
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")
    with pytest.raises(HTTPException) as error:
        await middleware.get_current_user(credentials, db_session)
    assert error.value.status_code == 401
    claims["firebase"]["sign_in_provider"] = "password"
    user = await middleware.get_current_user(credentials, db_session)
    assert user.firebase_uid == "uid"
    db_session.expunge_all()
    existing = await middleware.get_current_user(credentials, db_session)
    assert existing.id == user.id
    assert "analyses" not in vars(existing) and "projects" not in vars(existing)

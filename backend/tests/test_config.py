from config import Settings


def test_cors_regex_disabled_in_production():
    s = Settings(APP_ENV="production", CORS_ORIGINS="https://app.example.com")
    assert s.cors_origin_list == ["https://app.example.com"]
    assert s.is_production is True


def test_cors_regex_flag_in_development():
    s = Settings(APP_ENV="development")
    assert s.is_production is False


def test_free_plan_limits_present():
    s = Settings()
    assert s.plan_free_analyses == 5
    assert s.plan_free_projects == 2


def test_local_database_failure_points_to_compose(monkeypatch):
    import asyncio
    from unittest.mock import MagicMock
    import pytest
    import main

    settings = Settings(APP_ENV="development", DATABASE_URL="postgresql://u:p@localhost:5432/db")
    monkeypatch.setattr(main, "settings", settings)
    engine = MagicMock()
    engine.begin.side_effect = RuntimeError("Ident authentication failed")
    monkeypatch.setattr(main, "async_engine", engine)

    async def start():
        async with main.lifespan(main.app):
            pytest.fail("The API must not start without its database")

    with pytest.raises(RuntimeError) as error:
        asyncio.run(start())
    assert "docker compose" in str(error.value)
    assert "Render" not in str(error.value)

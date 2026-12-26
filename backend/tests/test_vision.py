import httpx
import pytest

from services.nim_service import NimService
from services.gemini_service import GeminiService


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["nim", "gemini"])
async def test_retired_model_fails_once_without_leaking_provider_details(monkeypatch, provider):
    calls = []

    async def retired(self, url, **kwargs):
        calls.append(url)
        request = httpx.Request("POST", url, params=kwargs.get("params"))
        return httpx.Response(410, request=request, text="private provider detail")

    monkeypatch.setattr(httpx.AsyncClient, "post", retired)
    service = NimService() if provider == "nim" else GeminiService()
    service.api_key = "test-api-key"
    service.BACKOFF_BASE = 0
    with pytest.raises(RuntimeError) as error:
        await service.analyze_image("synthetic", "describe")
    assert len(calls) == 1
    assert "410" in str(error.value)
    assert "test-api-key" not in str(error.value)
    assert "private provider detail" not in str(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["unavailable", "timeout"])
async def test_helium_falls_back_to_flash_lite(monkeypatch, failure):
    import json
    paths = []

    async def overloaded_then_ok(self, request):
        paths.append(request.url.path)
        config = json.loads(request.content)["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert config["thinkingConfig"]["thinkingLevel"] == "minimal"
        if "gemini-helium:" in request.url.path:
            if failure == "timeout":
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(503)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": '{"overall_mood":"Warm"}'}]}}],
        })

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", overloaded_then_ok)
    service = GeminiService()
    service.api_key = "test-gemini"
    service.default_model = "gemini-helium"
    service.BACKOFF_BASE = 0
    result = await service.analyze_image("synthetic", "describe")
    assert paths == [
        "/v1beta/models/gemini-helium:generateContent",
        "/v1beta/models/gemini-3.5-flash-lite:generateContent",
    ]
    assert result["model"] == "gemini-3.5-flash-lite"

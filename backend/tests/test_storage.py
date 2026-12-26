"""Storage tests — R2 uploads are mocked; nothing here touches the network."""

import io
from unittest.mock import MagicMock

import pytest
from PIL import Image
from starlette.datastructures import Headers, UploadFile

from services.image_service import ImageService
from services.storage_service import StorageService, build_object_key


def test_build_object_key_uses_extension():
    key = build_object_key(".jpg")
    assert key.startswith("analyses/")
    assert key.endswith(".jpg")
    assert len(key) > len("analyses/.jpg")


def test_build_object_key_is_unguessable():
    keys = {build_object_key(".png") for _ in range(50)}
    assert len(keys) == 50


def test_upload_bytes_puts_object_and_returns_url(monkeypatch):
    fake_client = MagicMock()
    svc = StorageService()
    monkeypatch.setattr(svc, "_client", fake_client)
    monkeypatch.setattr(svc, "_bucket", "test-bucket")
    monkeypatch.setattr(svc, "_public_base_url", "https://pub.example.r2.dev")

    url = svc.upload_bytes(b"imagedata", ".png", "image/png")

    fake_client.put_object.assert_called_once()
    kwargs = fake_client.put_object.call_args.kwargs
    assert kwargs["Bucket"] == "test-bucket"
    assert kwargs["Body"] == b"imagedata"
    assert kwargs["ContentType"] == "image/png"
    assert url.startswith("https://pub.example.r2.dev/analyses/")
    assert url.endswith(".png")


def _png_upload(name="ref.png", content_type="image/png"):
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), (10, 20, 30)).save(buf, format="PNG")
    buf.seek(0)
    return UploadFile(
        file=buf, filename=name, headers=Headers({"content-type": content_type})
    )


def _image_service_with_fake_storage(monkeypatch):
    svc = ImageService()
    fake_storage = MagicMock()
    fake_storage.upload_bytes.return_value = "https://pub.example.r2.dev/analyses/abc.png"
    monkeypatch.setattr(svc, "_storage", fake_storage)
    return svc, fake_storage


@pytest.mark.asyncio
async def test_save_upload_returns_url_and_bytes(monkeypatch):
    """The bytes come back so the analyzer never re-downloads the object.

    image_path is a public URL now, not a readable path — an analyzer that
    took the path would fail on every upload.
    """
    svc, fake_storage = _image_service_with_fake_storage(monkeypatch)

    url, data = await svc.save_upload(_png_upload())

    assert url == "https://pub.example.r2.dev/analyses/abc.png"
    fake_storage.upload_bytes.assert_called_once()
    # What we hand the analyzer must be exactly what we stored.
    assert data == fake_storage.upload_bytes.call_args.args[0]
    assert data[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.asyncio
async def test_save_upload_rejects_bad_content_type(monkeypatch):
    svc, fake_storage = _image_service_with_fake_storage(monkeypatch)

    with pytest.raises(ValueError):
        await svc.save_upload(_png_upload(content_type="application/pdf"))
    fake_storage.upload_bytes.assert_not_called()


@pytest.mark.asyncio
async def test_save_upload_rejects_oversize_file(monkeypatch):
    svc, fake_storage = _image_service_with_fake_storage(monkeypatch)
    monkeypatch.setattr(svc, "max_bytes", 10)

    with pytest.raises(ValueError):
        await svc.save_upload(_png_upload())
    fake_storage.upload_bytes.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("overloaded", [False, True])
async def test_paused_storage_still_saves_analysis(client, monkeypatch, overloaded):
    import httpx
    from botocore.exceptions import ClientError
    from routers import analysis
    from config import get_settings
    from services.ai_provider import AIProvider
    from services.gemini_service import GeminiService
    from services import rate_limiter

    storage = StorageService()
    storage._client = MagicMock()
    storage._client.put_object.side_effect = ClientError(
        {"ResponseMetadata": {"HTTPStatusCode": 540}, "Error": {"Code": "540"}},
        "PutObject",
    )
    monkeypatch.setattr(analysis._image_svc, "_storage", storage)
    settings = get_settings()
    monkeypatch.setattr(settings, "NVIDIA_NIM_API_KEY", "test-nim")
    monkeypatch.setattr(settings, "NVIDIA_NIM_DEFAULT_MODEL", "test/vision")
    monkeypatch.setattr(settings, "GEMINI_ENABLED", True)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-gemini")
    monkeypatch.setattr(settings, "GEMINI_DEFAULT_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setattr(GeminiService, "BACKOFF_BASE", 0)
    monkeypatch.setattr(rate_limiter, "HAS_REDIS", False)
    monkeypatch.setattr(analysis._analyzer, "ai_client", AIProvider())

    calls = []

    async def vision_api(self, request):
        assert request.url.host == "generativelanguage.googleapis.com"
        calls.append(request.url.path.split("/")[-1].split(":")[0])
        assert request.headers["x-goog-api-key"] == "test-gemini"
        assert "test-gemini" not in str(request.url)
        if overloaded and len(calls) == 1:
            return httpx.Response(503, request=request)
        return httpx.Response(200, request=request, json={
            "candidates": [{"content": {"parts": [{"text": '{"overall_mood":"Tense"}'}]}}],
        })

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", vision_api)
    res = await client.post("/api/v1/analyze", files={
        "file": ("scene.png", _png_upload().file.read(), "image/png"),
    })
    assert res.status_code == 201
    assert calls == (["gemini-3.5-flash-lite"] * (2 if overloaded else 1))
    assert res.json()["model_used"] == calls[-1]
    assert res.json()["analysis_result"]["provider_used"] == "gemini"
    assert res.json()["image_path"] == ""
    assert res.json()["analysis_result"]["thumbnail"].startswith("data:image/jpeg;base64,")
    assert res.json()["analysis_result"]["overall_mood"] == "Tense"
    assert (await client.get("/api/v1/analyses")).json() == [res.json()]
    assert (await client.get("/api/v1/auth/usage")).json()["analyses"]["used"] == 1


@pytest.mark.asyncio
async def test_corrupt_image_is_rejected_before_storage(client):
    res = await client.post("/api/v1/analyze", files={
        "file": ("bad.png", b"not an image", "image/png"),
    })
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_analysis_deadline_returns_504_without_using_quota(client, monkeypatch):
    import asyncio
    from routers import analysis

    async def slow(image_bytes):
        await asyncio.sleep(1)
        return {"overall_mood": "late"}

    monkeypatch.setattr(analysis, "ANALYSIS_TIMEOUT", 0.01, raising=False)
    monkeypatch.setattr(analysis, "_image_svc", _image_service_with_fake_storage(monkeypatch)[0])
    monkeypatch.setattr(analysis._analyzer, "analyze", slow)
    res = await client.post("/api/v1/analyze", files={
        "file": ("scene.png", _png_upload().file.read(), "image/png"),
    })
    assert res.status_code == 504
    assert "timed out" in res.json()["detail"]
    assert (await client.get("/api/v1/auth/usage")).json()["analyses"]["used"] == 0

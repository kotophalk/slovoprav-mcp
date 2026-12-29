"""Юнит-тесты HTTP-клиента и валидации параметров slovoprav_mcp.client."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from slovoprav_mcp.client import (
    MAX_TEXT_CHARS,
    SlovopravAPIError,
    SlovopravClient,
    build_report_payload,
    validate_base_url,
    validate_task_id,
)


def test_validate_base_url_policy() -> None:
    assert validate_base_url("https://az.slovoprav.ru/") == "https://az.slovoprav.ru"
    assert validate_base_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert validate_base_url("http://localhost:8000") == "http://localhost:8000"

    for bad in ("http://az.slovoprav.ru", "ftp://az.slovoprav.ru", "", "az.slovoprav.ru"):
        with pytest.raises(ValueError):
            validate_base_url(bad)


def test_validate_task_id_blocks_traversal() -> None:
    assert validate_task_id("abc-123_XYZ") == "abc-123_XYZ"
    for bad in ("", "   ", "../users/me", "id?foo=1", "id#frag", "a/b", "a b"):
        with pytest.raises(ValueError):
            validate_task_id(bad)


def test_build_report_payload_valid_modes() -> None:
    p_url = build_report_payload(query="купить кассу", url="https://example.com/kassa")
    assert p_url == {
        "query": "купить кассу",
        "search_engine": "yandex",
        "url": "https://example.com/kassa",
    }

    # html + url разрешено (метаданные URL для зонального анализа и исключения домена)
    p_html = build_report_payload(
        query="купить кассу",
        html="<h1>Кассы</h1><p>Текст</p>",
        url="https://example.com/kassa",
        search_engine="google",
        region_lr="2",
        project_id=42,
    )
    assert p_html["html"] == "<h1>Кассы</h1><p>Текст</p>"
    assert p_html["url"] == "https://example.com/kassa"
    assert p_html["search_engine"] == "google"
    assert p_html["region_lr"] == "2"
    assert p_html["project_id"] == 42

    p_brief = build_report_payload(query="онлайн касса", mode="brief")
    assert p_brief == {
        "query": "онлайн касса",
        "search_engine": "yandex",
        "mode": "brief",
    }


def test_build_report_payload_rejects_invalid_combinations() -> None:
    with pytest.raises(ValueError):
        build_report_payload(query="   ", text="hello")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", text="a", url="https://example.com")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", text="a", html="<p>a</p>")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", mode="brief", url="https://example.com")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", text="a", mode="unknown")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", text="a", search_engine="bing")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", text="a", region_lr="moscow")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", url="javascript:alert(1)")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", url="file:///etc/passwd")
    with pytest.raises(ValueError):
        build_report_payload(query="запрос", text="x" * (MAX_TEXT_CHARS + 1))


def test_client_missing_api_key_fails_closed_but_regions_work(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SLOVOPRAV_API_KEY", raising=False)
    calls = {"regions": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert "Authorization" not in request.headers
        assert request.url.path == "/api/v1/regions"
        calls["regions"] += 1
        return httpx.Response(200, json={"default_region_lr": "213", "groups": []})

    async def scenario() -> None:
        client = SlovopravClient(transport=httpx.MockTransport(handler))
        try:
            # Публичный /regions работает и кэшируется
            r1 = await client.get_regions()
            r2 = await client.get_regions()
            assert r1 == r2
            assert calls["regions"] == 1

            # Защищённый /users/me/ падает с понятной ошибкой до сетевого запроса
            with pytest.raises(SlovopravAPIError, match="SLOVOPRAV_API_KEY"):
                await client.get_me()
        finally:
            await client.aclose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("status_code", "body", "expected_snippet"),
    [
        (401, {"detail": "Ключ API недействителен или отозван."}, "401"),
        (402, {"detail": "Недостаточно кредитов. Пополните баланс."}, "402"),
        (403, {"detail": "Ключ API работает после подтверждения почты."}, "403"),
        (404, {"detail": "Отчёт не найден"}, "404"),
        (
            422,
            {"detail": [{"loc": ["body", "region_lr"], "msg": "Неизвестный регион поиска"}]},
            "region_lr: Неизвестный регион поиска",
        ),
        (429, {"detail": "Слишком много отчётов в работе (3)."}, "429"),
        (500, {"detail": "Внутренняя ошибка."}, "500"),
    ],
)
def test_client_http_error_mapping_never_leaks_key(
    status_code: int, body: dict, expected_snippet: str
) -> None:
    secret_key = "sp_super_secret_test_token_12345"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {secret_key}"
        return httpx.Response(status_code, json=body)

    async def scenario() -> None:
        client = SlovopravClient(api_key=secret_key, transport=httpx.MockTransport(handler))
        try:
            with pytest.raises(SlovopravAPIError) as exc_info:
                await client.get_me()
            assert exc_info.value.status_code == status_code
            assert expected_snippet in str(exc_info.value)
            assert secret_key not in str(exc_info.value)
        finally:
            await client.aclose()

    asyncio.run(scenario())


def test_client_timeout_and_recent_limit_clamp() -> None:
    seen_limits: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/reports/recent":
            seen_limits.append(request.url.params["limit"])
            return httpx.Response(200, json=[])
        raise httpx.ReadTimeout("timeout", request=request)

    async def scenario() -> None:
        client = SlovopravClient(api_key="sp_key", transport=httpx.MockTransport(handler))
        try:
            await client.get_recent(limit=99)
            await client.get_recent(limit=0)
            assert seen_limits == ["20", "1"]

            with pytest.raises(SlovopravAPIError, match="Таймаут"):
                await client.get_me()
        finally:
            await client.aclose()

    asyncio.run(scenario())


def test_client_create_report_sends_expected_json() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content.decode())
        return httpx.Response(202, json={"task_id": "t-1", "status_url": "/api/v1/reports/t-1/status"})

    async def scenario() -> None:
        client = SlovopravClient(api_key="sp_key", transport=httpx.MockTransport(handler))
        try:
            payload = build_report_payload(query="seo аудит", text="пример текста")
            ticket = await client.create_report(payload)
            assert ticket["task_id"] == "t-1"
            assert captured["method"] == "POST"
            assert captured["path"] == "/api/v1/reports/"
            assert captured["body"] == {"query": "seo аудит", "search_engine": "yandex", "text": "пример текста"}
        finally:
            await client.aclose()

    asyncio.run(scenario())

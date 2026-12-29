"""Интеграционные тесты MCP-инструментов slovoprav_mcp.server с мок-транспортом."""

from __future__ import annotations

import asyncio
import sys

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from slovoprav_mcp import server
from slovoprav_mcp.client import SlovopravClient


def _make_mock_client(routes: dict[tuple[str, str], tuple[int, object]]) -> SlovopravClient:
    def handler(request: httpx.Request) -> httpx.Response:
        key = (request.method, request.url.path)
        if key not in routes:
            return httpx.Response(404, json={"detail": f"Unexpected {key}"})
        code, body = routes[key]
        return httpx.Response(code, json=body)

    return SlovopravClient(api_key="sp_test_key", transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def _reset_client():
    yield
    server.set_client(None)


def test_mcp_registers_exact_six_tools() -> None:
    tools = asyncio.run(server.mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {
        "slovoprav_balance",
        "slovoprav_regions",
        "slovoprav_start_analysis",
        "slovoprav_get_report",
        "slovoprav_compare",
        "slovoprav_recent_reports",
    }


def test_full_async_cycle_via_mcp_tools() -> None:
    result_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/api/v1/users/me/":
            return httpx.Response(200, json={"email": "u@example.com", "credits": 3, "is_email_verified": True})
        if request.method == "GET" and path == "/api/v1/regions":
            return httpx.Response(
                200,
                json={"default_region_lr": "213", "groups": [{"label": "РФ", "regions": [{"code": "213", "name": "Москва", "yandex": True, "google": True}]}]},
            )
        if request.method == "POST" and path == "/api/v1/reports/":
            return httpx.Response(202, json={"task_id": "t-pending", "status_url": "/api/v1/reports/t-pending/status"})
        if request.method == "GET" and path == "/api/v1/reports/t-pending/status":
            return httpx.Response(200, json={"task_id": "t-pending", "status": "PENDING", "progress": {"current": "serp", "detail": None, "stages": [{"key": "serp", "label": "Сбор выдачи"}]}})
        if request.method == "GET" and path == "/api/v1/reports/t-ready/status":
            return httpx.Response(200, json={"task_id": "t-ready", "status": "SUCCESS"})
        if request.method == "GET" and path == "/api/v1/reports/t-ready/result":
            result_calls["count"] += 1
            return httpx.Response(
                200,
                json={
                    "schema_version": 1,
                    "report_id": 50,
                    "task_id": "t-ready",
                    "query": "аудит сайта",
                    "mode": "url",
                    "search_engine": "yandex",
                    "region_lr": "213",
                    "language": "ru",
                    "scoring_version": "v11",
                    "scores": {"content_score": 77, "intent_score": 85, "naturalness_score": 90, "semantic_similarity": 81},
                    "intent": {"dominant": "коммерческий", "subintents": []},
                    "serp_stats": {},
                    "meta": {},
                    "brief_markdown": "> ⚡ **Сделать в первую очередь**\n> 1. Готово.",
                },
            )
        if request.method == "GET" and path == "/api/v1/reports/recent":
            return httpx.Response(200, json=[{"task_id": "t-ready", "status": "SUCCESS", "query": "аудит сайта", "search_engine": "yandex", "region_name": "Москва"}])
        return httpx.Response(404, json={"detail": "not found"})

    client = SlovopravClient(api_key="sp_test", transport=httpx.MockTransport(handler))
    server.set_client(client)

    async def scenario() -> None:
        try:
            bal = await server.slovoprav_balance()
            assert "3" in bal

            regs = await server.slovoprav_regions(query="москва")
            assert "`213`" in regs

            started = await server.slovoprav_start_analysis(query="аудит сайта", url="https://example.com")
            assert "t-pending" in started

            pending = await server.slovoprav_get_report("t-pending")
            assert "PENDING" in pending and "Сбор выдачи" in pending
            assert result_calls["count"] == 0

            ready = await server.slovoprav_get_report("t-ready")
            assert "Content Score | 77" in ready
            assert "Сделать в первую очередь" in ready
            assert "Компактный вид" in ready
            assert result_calls["count"] == 1

            full = await server.slovoprav_get_report("t-ready", detail="full")
            assert "Компактный вид" not in full
            assert "Сделать в первую очередь" in full

            bad_detail = await server.slovoprav_get_report("t-ready", detail="invalid")
            assert bad_detail.startswith("Ошибка:")

            recent = await server.slovoprav_recent_reports(limit=5)
            assert "t-ready" in recent
        finally:
            await client.aclose()

    asyncio.run(scenario())


def test_compare_and_error_handling_in_tools() -> None:
    client = _make_mock_client({
        ("GET", "/api/v1/reports/t-a/result"): (
            200,
            {
                "schema_version": 1, "report_id": 1, "task_id": "t-a", "query": "q",
                "mode": "text", "search_engine": "yandex", "region_lr": "213", "language": "ru",
                "scoring_version": "v11",
                "scores": {"content_score": 50, "intent_score": 60, "naturalness_score": 70, "semantic_similarity": 55},
                "intent": {}, "serp_stats": {}, "meta": {},
            },
        ),
        ("GET", "/api/v1/reports/t-b/result"): (
            200,
            {
                "schema_version": 1, "report_id": 2, "task_id": "t-b", "query": "q",
                "mode": "text", "search_engine": "yandex", "region_lr": "213", "language": "ru",
                "scoring_version": "v11",
                "scores": {"content_score": 70, "intent_score": 61, "naturalness_score": 70, "semantic_similarity": 68},
                "intent": {}, "serp_stats": {}, "meta": {},
            },
        ),
        ("POST", "/api/v1/reports/"): (402, {"detail": "Недостаточно кредитов"}),
    })
    server.set_client(client)

    async def scenario() -> None:
        try:
            cmp_out = await server.slovoprav_compare("t-a", "t-b")
            assert "+20 | рост" in cmp_out

            same_err = await server.slovoprav_compare("t-a", "t-a")
            assert same_err.startswith("Ошибка:")

            bad_start = await server.slovoprav_start_analysis(query="q", text="abc")
            assert bad_start.startswith("Ошибка: Недостаточно кредитов (402)")
        finally:
            await client.aclose()

    asyncio.run(scenario())


def test_real_stdio_process_handshake_and_tools_list() -> None:
    async def scenario() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "slovoprav_mcp.server"],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                names = {t.name for t in tools_resp.tools}
                assert names == {
                    "slovoprav_balance",
                    "slovoprav_regions",
                    "slovoprav_start_analysis",
                    "slovoprav_get_report",
                    "slovoprav_compare",
                    "slovoprav_recent_reports",
                }
                # Без SLOVOPRAV_API_KEY вызов balance должен вернуть понятную ошибку, не роняя процесс
                res = await session.call_tool("slovoprav_balance", {})
                text = "".join(c.text for c in res.content if hasattr(c, "text"))
                assert "SLOVOPRAV_API_KEY" in text

    asyncio.run(scenario())

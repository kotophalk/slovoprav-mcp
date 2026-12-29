"""Асинхронный HTTP-клиент к Slovoprav /api/v1."""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from . import __version__

DEFAULT_BASE_URL = "https://az.slovoprav.ru"
DEFAULT_TIMEOUT = 30.0
MAX_TEXT_CHARS = 100_000
MAX_HTML_CHARS = 2_000_000

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_REGION_LR_RE = re.compile(r"^\d{1,5}$")
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


class SlovopravAPIError(Exception):
    """Человекочитаемая ошибка при обращении к API Словоправа."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def validate_base_url(url: str) -> str:
    """Разрешает только HTTPS (или локальный HTTP для разработки/тестов)."""
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme == "https" and parsed.netloc:
        return cleaned
    if parsed.scheme == "http" and parsed.hostname in _LOCAL_HOSTS:
        return cleaned
    raise ValueError(
        "SLOVOPRAV_BASE_URL должен использовать https:// "
        "(http:// разрешён только для localhost/127.0.0.1)."
    )


def validate_task_id(task_id: str) -> str:
    """Проверяет формат task_id перед подстановкой в путь URL."""
    cleaned = (task_id or "").strip()
    if not _TASK_ID_RE.fullmatch(cleaned):
        raise ValueError(
            "Некорректный task_id: допускаются только латинские буквы, цифры, '-' и '_'."
        )
    return cleaned


def build_report_payload(
    *,
    query: str,
    text: str | None = None,
    html: str | None = None,
    url: str | None = None,
    mode: str | None = None,
    search_engine: str = "yandex",
    region_lr: str | None = None,
    project_id: int | None = None,
) -> dict[str, Any]:
    """Валидирует параметры и собирает тело запроса для POST /api/v1/reports/."""
    clean_query = (query or "").strip()
    if not clean_query:
        raise ValueError("Поле query обязательно и не может быть пустым.")

    engine = (search_engine or "yandex").strip().lower()
    if engine not in ("yandex", "google"):
        raise ValueError("search_engine должен быть 'yandex' или 'google'.")

    clean_text = text if (text is not None and text.strip()) else None
    clean_html = html if (html is not None and html.strip()) else None
    clean_url = url.strip() if (url is not None and url.strip()) else None
    clean_mode = mode.strip().lower() if (mode is not None and mode.strip()) else None

    if clean_mode is not None and clean_mode != "brief":
        raise ValueError("Поле mode поддерживает только значение 'brief' (или не задавайте его).")

    if clean_mode == "brief":
        if clean_text or clean_html or clean_url:
            raise ValueError(
                "Режим mode='brief' строит ТЗ только по выдаче: "
                "не передавайте text, html и url."
            )
    else:
        if clean_text and clean_html:
            raise ValueError("Передайте либо text, либо html — не оба сразу.")
        if clean_text and clean_url:
            raise ValueError("Передайте либо text, либо url — не оба сразу.")
        if not (clean_text or clean_html or clean_url):
            raise ValueError(
                "Нужно передать один источник: text, html, url или mode='brief'."
            )

    if clean_text is not None and len(clean_text) > MAX_TEXT_CHARS:
        raise ValueError(
            f"Текст слишком длинный ({len(clean_text)} символов, лимит — {MAX_TEXT_CHARS})."
        )
    if clean_html is not None and len(clean_html) > MAX_HTML_CHARS:
        raise ValueError(
            f"HTML слишком длинный ({len(clean_html)} символов, лимит — {MAX_HTML_CHARS})."
        )
    if clean_url is not None:
        parsed_url = urlparse(clean_url)
        if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
            raise ValueError("url должен быть полной ссылкой с http:// или https://.")

    clean_region: str | None = None
    if region_lr is not None and str(region_lr).strip():
        clean_region = str(region_lr).strip()
        if not _REGION_LR_RE.fullmatch(clean_region):
            raise ValueError(
                "region_lr должен состоять из 1–5 цифр (например, '213' для Москвы). "
                "Используйте slovoprav_regions для поиска кода."
            )

    payload: dict[str, Any] = {
        "query": clean_query,
        "search_engine": engine,
    }
    if clean_text is not None:
        payload["text"] = clean_text
    if clean_html is not None:
        payload["html"] = clean_html
    if clean_url is not None:
        payload["url"] = clean_url
    if clean_mode is not None:
        payload["mode"] = clean_mode
    if clean_region is not None:
        payload["region_lr"] = clean_region
    if project_id is not None:
        payload["project_id"] = int(project_id)
    return payload


def _extract_error_detail(response: httpx.Response) -> str:
    """Извлекает поле detail из ответа FastAPI без утечки лишнего."""
    try:
        data = response.json()
    except ValueError:
        text = response.text.strip()
        return text[:300] if text else response.reason_phrase

    if isinstance(data, dict):
        detail = data.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
        if isinstance(detail, list):
            parts = []
            for item in detail[:5]:
                if isinstance(item, dict):
                    loc = ".".join(str(x) for x in item.get("loc", []) if x != "body")
                    msg = item.get("msg", "")
                    parts.append(f"{loc}: {msg}" if loc else str(msg))
                else:
                    parts.append(str(item))
            if parts:
                return "; ".join(parts)
    return response.reason_phrase or f"HTTP {response.status_code}"


def _format_http_error(response: httpx.Response) -> SlovopravAPIError:
    code = response.status_code
    detail = _extract_error_detail(response)
    if code == 401:
        msg = (
            f"Ошибка авторизации (401): {detail}. "
            "Проверьте переменную SLOVOPRAV_API_KEY (ключ sp_… из раздела «Настройки»)."
        )
    elif code == 402:
        msg = f"Недостаточно кредитов (402): {detail}. Пополните баланс на https://az.slovoprav.ru."
    elif code == 403:
        msg = f"Доступ запрещён (403): {detail}"
    elif code == 404:
        msg = f"Ресурс не найден (404): {detail}"
    elif code == 422:
        msg = f"Неверные параметры запроса (422): {detail}"
    elif code == 429:
        msg = f"Превышен лимит запросов или одновременных отчётов (429): {detail}"
    elif code >= 500:
        msg = f"Ошибка сервера Словоправа ({code}): {detail}"
    else:
        msg = f"Ошибка API Словоправа ({code}): {detail}"
    return SlovopravAPIError(msg, status_code=code)


class SlovopravClient:
    """Тонкий async-клиент к /api/v1 Словоправа."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._explicit_api_key = api_key
        raw_base_url = base_url if base_url is not None else os.environ.get("SLOVOPRAV_BASE_URL", DEFAULT_BASE_URL)
        self.base_url = validate_base_url(raw_base_url)
        self._timeout = timeout
        self._transport = transport
        self._http: httpx.AsyncClient | None = None
        self._regions_cache: dict[str, Any] | None = None

    def _get_api_key(self) -> str:
        key = self._explicit_api_key if self._explicit_api_key is not None else os.environ.get("SLOVOPRAV_API_KEY", "")
        key = key.strip()
        if not key:
            raise SlovopravAPIError(
                "Переменная окружения SLOVOPRAV_API_KEY не задана. "
                "Создайте API-ключ (sp_…) в настройках на https://az.slovoprav.ru "
                "и передайте его в конфиг MCP."
            )
        return key

    def _get_http(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self._timeout,
                follow_redirects=False,
                headers={
                    "Accept": "application/json",
                    "User-Agent": f"slovoprav-mcp/{__version__}",
                },
                transport=self._transport,
            )
        return self._http

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        auth_required: bool = True,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        headers: dict[str, str] = {}
        if auth_required:
            headers["Authorization"] = f"Bearer {self._get_api_key()}"

        client = self._get_http()
        try:
            response = await client.request(
                method,
                path,
                headers=headers,
                params=params,
                json=json_body,
            )
        except httpx.TimeoutException as exc:
            raise SlovopravAPIError(
                f"Таймаут запроса к {self.base_url}{path} ({self._timeout:.0f} с). Повторите попытку."
            ) from exc
        except httpx.HTTPError as exc:
            raise SlovopravAPIError(
                f"Сетевая ошибка при обращении к Словоправу: {exc.__class__.__name__}."
            ) from exc

        if response.status_code >= 400:
            raise _format_http_error(response)

        try:
            return response.json()
        except ValueError as exc:
            raise SlovopravAPIError(
                f"Некорректный JSON в ответе {path} (HTTP {response.status_code}).",
                status_code=response.status_code,
            ) from exc

    async def get_me(self) -> dict[str, Any]:
        return await self._request("GET", "/api/v1/users/me/")

    async def get_regions(self, *, use_cache: bool = True) -> dict[str, Any]:
        if use_cache and self._regions_cache is not None:
            return self._regions_cache
        data = await self._request("GET", "/api/v1/regions", auth_required=False)
        self._regions_cache = data
        return data

    async def create_report(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/api/v1/reports/", json_body=payload)

    async def get_status(self, task_id: str) -> dict[str, Any]:
        safe_id = validate_task_id(task_id)
        return await self._request("GET", f"/api/v1/reports/{safe_id}/status")

    async def get_result(self, task_id: str) -> dict[str, Any]:
        safe_id = validate_task_id(task_id)
        return await self._request("GET", f"/api/v1/reports/{safe_id}/result")

    async def get_recent(self, *, limit: int = 5) -> list[dict[str, Any]]:
        clamped = max(1, min(int(limit), 20))
        return await self._request("GET", "/api/v1/reports/recent", params={"limit": clamped})

"""MCP-сервер (stdio) для сервиса Словоправ (https://az.slovoprav.ru/api/v1)."""

from __future__ import annotations

import logging

from mcp.server.fastmcp import FastMCP

from .client import SlovopravAPIError, SlovopravClient, build_report_payload, validate_task_id
from .formatters import (
    format_balance,
    format_comparison,
    format_recent,
    format_regions,
    format_report,
    format_start_analysis,
    format_status,
)

mcp = FastMCP("slovoprav")

_client: SlovopravClient | None = None


def get_client() -> SlovopravClient:
    global _client
    if _client is None:
        _client = SlovopravClient()
    return _client


def set_client(client: SlovopravClient | None) -> None:
    """Подмена клиента в тестах."""
    global _client
    _client = client


@mcp.tool()
async def slovoprav_balance() -> str:
    """Проверить баланс кредитов аккаунта Словоправа и статус подтверждения почты.

    Бесплатный вызов. Рекомендуется вызывать перед запуском платного отчёта (1 кредит).
    """
    try:
        user = await get_client().get_me()
        return format_balance(user)
    except (SlovopravAPIError, ValueError) as exc:
        return f"Ошибка: {exc}"


@mcp.tool()
async def slovoprav_regions(
    query: str | None = None,
    search_engine: str | None = None,
) -> str:
    """Найти код региона (`region_lr`) для Яндекса или Google.

    Бесплатный публичный вызов (кэшируется в памяти).

    Args:
        query: Фильтр по названию города/страны или коду (например, «Москва», «Санкт-Петербург», «Казань»).
        search_engine: Фильтр по поисковику: 'yandex' или 'google'.
    """
    try:
        data = await get_client().get_regions()
        return format_regions(data, query=query, search_engine=search_engine)
    except (SlovopravAPIError, ValueError) as exc:
        return f"Ошибка: {exc}"


@mcp.tool()
async def slovoprav_start_analysis(
    query: str,
    text: str | None = None,
    html: str | None = None,
    url: str | None = None,
    mode: str | None = None,
    search_engine: str = "yandex",
    region_lr: str | None = None,
    project_id: int | None = None,
) -> str:
    """Запустить SEO-анализ страницы или текста по живому ТОП-20 Словоправа (списывает 1 кредит).

    Возвращает `task_id` сразу (асинхронный запуск). Отчёт строится ~1,5–2 минуты —
    результат забирайте через `slovoprav_get_report(task_id)`.

    Правила источников (ровно один из вариантов):
    - `url`: анализ опубликованной страницы по ссылке;
    - `html` (+ опционально `url` как метаданные): полный зональный анализ локальной HTML-разметки;
    - `text`: анализ простого текста (без зонального скоринга и проверки заголовков H2/H3);
    - `mode="brief"`: ТЗ с нуля только по выдаче (`text`, `html`, `url` должны быть пустыми).

    Args:
        query: Целевой поисковый запрос.
        text: Обычный текст страницы (до 100 000 символов).
        html: HTML-разметка страницы (до 2 000 000 символов). Можно сочетать с `url`.
        url: Полный URL страницы (`http://` или `https://`).
        mode: Передайте 'brief' только для создания ТЗ с нуля без страницы.
        search_engine: 'yandex' (по умолчанию) или 'google'.
        region_lr: Код региона из `slovoprav_regions` (например, '213'). Если не задан — регион по умолчанию.
        project_id: Необязательный ID проекта в личном кабинете Словоправа.
    """
    try:
        payload = build_report_payload(
            query=query,
            text=text,
            html=html,
            url=url,
            mode=mode,
            search_engine=search_engine,
            region_lr=region_lr,
            project_id=project_id,
        )
        ticket = await get_client().create_report(payload)
        return format_start_analysis(ticket, payload)
    except (SlovopravAPIError, ValueError) as exc:
        return f"Ошибка: {exc}"


@mcp.tool()
async def slovoprav_get_report(
    task_id: str,
    detail: str = "compact",
    include_competitors: bool = False,
) -> str:
    """Получить статус или готовый отчёт Словоправа по `task_id`.

    Бесплатный вызов. Если отчёт ещё готовится (`CREATED`/`PENDING`), возвращает текущий этап —
    повторите вызов через 20–30 секунд. При `SUCCESS` по умолчанию (`detail="compact"`) возвращает
    компактную сводку (~3–5 КБ): 4 оценки v11, блок «Сделать в первую очередь», подинтенты,
    подтемы, пробелы, дефицитные слова, переспам и черновики метатегов.

    Args:
        task_id: Идентификатор задачи из `slovoprav_start_analysis` или `slovoprav_recent_reports`.
        detail: 'compact' (по умолчанию, экономит контекст) или 'full' (полное ТЗ с биграммами, N-граммами и E-E-A-T).
        include_competitors: Добавить таблицу конкурентов ТОП-20 (по умолчанию False).
    """
    try:
        safe_id = validate_task_id(task_id)
        clean_detail = (detail or "compact").strip().lower()
        if clean_detail not in ("compact", "full"):
            raise ValueError("Параметр detail должен быть 'compact' или 'full'.")
        client = get_client()
        status_data = await client.get_status(safe_id)
        if status_data.get("status") != "SUCCESS":
            return format_status(status_data)
        result = await client.get_result(safe_id)
        return format_report(result, detail=clean_detail, include_competitors=include_competitors)
    except (SlovopravAPIError, ValueError) as exc:
        return f"Ошибка: {exc}"


@mcp.tool()
async def slovoprav_compare(task_id_before: str, task_id_after: str) -> str:
    """Бесплатно сравнить два готовых отчёта Словоправа «до и после» правок.

    Сортирует отчёты хронологически, показывает дельты 4 оценок (помечая сдвиг ≤ 3 баллов как шум),
    изменение объёма, покрытия подтем, слов «нужно / сейчас» и AI-переспама, а также предупреждает,
    если изменились режим ввода, версия скоринга или выдача (> 24 ч).

    Args:
        task_id_before: `task_id` первого (исходного) готового отчёта.
        task_id_after: `task_id` второго (повторного) готового отчёта.
    """
    try:
        id_a = validate_task_id(task_id_before)
        id_b = validate_task_id(task_id_after)
        if id_a == id_b:
            raise ValueError("Для сравнения нужны два разных task_id.")
        client = get_client()
        report_a = await client.get_result(id_a)
        report_b = await client.get_result(id_b)
        return format_comparison(report_a, report_b)
    except (SlovopravAPIError, ValueError) as exc:
        return f"Ошибка: {exc}"


@mcp.tool()
async def slovoprav_recent_reports(limit: int = 5) -> str:
    """Показать последние отчёты аккаунта (с их `task_id` и статусами).

    Бесплатный вызов. Удобно, чтобы найти `task_id` прошлого прогона для `slovoprav_get_report` или `slovoprav_compare`.

    Args:
        limit: Сколько отчётов вернуть (от 1 до 20, по умолчанию 5).
    """
    try:
        items = await get_client().get_recent(limit=limit)
        return format_recent(items)
    except (SlovopravAPIError, ValueError) as exc:
        return f"Ошибка: {exc}"


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

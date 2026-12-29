"""Юнит-тесты компактного Markdown-форматирования и сравнения отчётов."""

from __future__ import annotations

import pytest

from slovoprav_mcp.formatters import (
    format_balance,
    format_comparison,
    format_recent,
    format_regions,
    format_report,
    format_status,
)


def _sample_report(**overrides) -> dict:
    base = {
        "schema_version": 1,
        "report_id": 100,
        "task_id": "task-before",
        "created_at": "2026-12-27T10:00:00+03:00",
        "query": "купить онлайн кассу",
        "mode": "html",
        "url": "https://example.com/kassy",
        "search_engine": "yandex",
        "region_lr": "213",
        "language": "ru",
        "serp_fetched_at": "2026-12-27T10:00:00+03:00",
        "scoring_version": "v11",
        "scores": {
            "content_score": 62,
            "intent_score": 70,
            "naturalness_score": 85,
            "semantic_similarity": 58,
            "keyword_relevance": 40,  # retired — не должно попадать в вывод
            "thematic_authority": 50,  # retired — не должно попадать в вывод
        },
        "intent": {
            "dominant": "коммерческий",
            "page_mismatch": False,
            "page_mismatch_message": None,
            "subintents": [],
        },
        "text_params": {
            "words_min": 800,
            "words_max": 1600,
            "h2_min": 4,
            "h2_max": 8,
            "h3_min": 0,
            "h3_max": 6,
            "docs_analyzed": 18,
            "docs_total": 20,
        },
        "serp_stats": {"docs_total": 20, "docs_analyzed": 18, "median_words": 1200},
        "page": {"word_count": 650, "char_count": 4800, "serp_position": 14},
        "keywords": [
            {"term": "фн", "required": True, "need": 4, "user_count": 0, "status": "absent"},
            {"term": "офд", "required": True, "need": 3, "user_count": 1, "status": "below"},
            {"term": "касса", "required": True, "need": 10, "user_count": 11, "status": "inside"},
        ],
        "subtopics": [
            {"subtopic": "Цены и тарифы", "coverage": "covered", "questions": [], "key_terms": []},
            {"subtopic": "Регистрация в ФНС", "coverage": "missing", "questions": [], "key_terms": []},
        ],
        "topical_gaps": ["Сроки подключения ОФД"],
        "overspam": [
            {"term": "купить", "user_tf": 18, "corpus_median_tf": 6, "z_score": 3.2, "ai_is_spam": True, "ai_reason": "частый повтор"}
        ],
        "underspam": [],
        "unnatural_phrases": ["купить кассу Москва недорого цена"],
        "meta": {"analysis": None, "drafts": None},
        "competitors": [
            {"url": "https://comp.example/1", "title": "Comp 1", "serp_rank": 1, "word_count": 1300, "page_type": "listing", "in_cluster": True, "similarity": 88}
        ],
        "warnings": [],
        "degraded_sections": [],
        "brief_markdown": "> ⚡ **Сделать в первую очередь**\n> 1. Добавьте блок про регистрацию в ФНС.",
    }
    base.update(overrides)
    return base


def test_format_balance_hides_email_pii_and_warns_on_zero() -> None:
    out = format_balance({"email": "secret-owner@example.com", "credits": 0, "is_email_verified": True})
    assert "secret-owner@example.com" not in out
    assert "**Кредитов доступно:** 0" in out
    assert "пополните счёт" in out


def test_format_regions_filters_by_query_and_engine() -> None:
    data = {
        "default_region_lr": "213",
        "groups": [
            {
                "label": "Россия",
                "regions": [
                    {"code": "213", "name": "Москва", "yandex": True, "google": True},
                    {"code": "2", "name": "Санкт-Петербург", "yandex": True, "google": True},
                    {"code": "43", "name": "Казань", "yandex": True, "google": False, "google_note": "только РФ"},
                ],
            }
        ],
    }
    out = format_regions(data, query="казань", search_engine="yandex")
    assert "`43`" in out and "Казань" in out and "Москва" not in out

    out_google = format_regions(data, query="казань", search_engine="google")
    assert "Совпадений не найдено" in out_google

    with pytest.raises(ValueError):
        format_regions(data, search_engine="yahoo")


def test_format_status_pending_and_failed() -> None:
    pending = format_status({
        "task_id": "t-1",
        "status": "PENDING",
        "progress": {
            "current": "parse",
            "detail": "страница 12 из 20",
            "stages": [{"key": "parse", "label": "Парсинг страниц"}],
        },
    })
    assert "Парсинг страниц (страница 12 из 20)" in pending
    assert "20–30 секунд" in pending

    failed = format_status({
        "task_id": "t-2",
        "status": "FAILED",
        "message": "Сайт закрыт от роботов",
        "error_reason": "fetch_blocked",
    })
    assert "Сайт закрыт от роботов" in failed
    assert "возвращается автоматически" in failed


def test_format_report_compact_v11_full_and_competitors_opt_in() -> None:
    report = _sample_report(
        degraded_sections=["eeat"],
        brief_markdown=(
            "> ⚡ **Сделать в первую очередь**\n"
            "> 1. Добавьте блок про регистрацию в ФНС.\n\n"
            "## 5. N-граммы\nОчень длинная цитата конкурента из full-режима"
        ),
        meta={
            "analysis": {"median_title_length": 58, "median_desc_length": 165, "query_in_title_pct": 40, "query_in_desc_pct": 65},
            "drafts": {
                "titles": [{"text": "Купить онлайн-кассу"}],
                "h1": {"text": "Онлайн-кассы"},
                "description": {"text": "Продажа онлайн-касс"},
                "unsupported_words": ["бесплатно"],
            },
        },
    )
    compact = format_report(report)
    assert "Content Score | 62" in compact
    assert "Соответствие интенту | 70" in compact
    assert "keyword_relevance" not in compact
    assert "thematic_authority" not in compact
    assert "Сделать в первую очередь" in compact
    assert "Очень длинная цитата конкурента из full-режима" not in compact
    assert "`фн`" in compact and "`офд`" in compact
    assert "| `касса` |" not in compact  # слово в норме не раздувает таблицу
    assert "бесплатно" in compact  # unsupported_words виден
    assert "eeat" in compact
    assert "https://comp.example/1" not in compact

    full = format_report(report, detail="full")
    assert "Очень длинная цитата конкурента из full-режима" in full

    with_comp = format_report(report, include_competitors=True)
    assert "https://comp.example/1" in with_comp

    with pytest.raises(ValueError):
        format_report(report, detail="verbose")


def test_format_report_brief_mode_and_fallback_without_brief_md() -> None:
    brief = _sample_report(
        mode="brief",
        scores=None,
        page=None,
        brief_markdown=None,
        meta={"analysis": None, "drafts": {"titles": [{"text": "Онлайн-кассы — цены"}], "h1": {"text": "Онлайн-кассы"}}},
    )
    out = format_report(brief)
    assert "Оценки (0–100" not in out
    assert "Регистрация в ФНС" in out
    assert "Онлайн-кассы — цены" in out
    assert "`касса`" in out  # в brief-режиме отдаются ключевые слова даже со статусом inside/None


def test_format_comparison_chronological_noise_and_deltas() -> None:
    before = _sample_report(report_id=100, task_id="t-old")
    after = _sample_report(
        report_id=101,
        task_id="t-new",
        serp_fetched_at="2026-12-27T11:00:00+03:00",
        scores={
            "content_score": 78,  # +16 -> рост
            "intent_score": 72,   # +2  -> шум
            "naturalness_score": 79,  # -6 -> снижение
            "semantic_similarity": 60,  # +2 -> шум
        },
        page={"word_count": 1150, "char_count": 8200, "serp_position": 10},
        subtopics=[
            {"subtopic": "Цены и тарифы", "coverage": "covered"},
            {"subtopic": "Регистрация в ФНС", "coverage": "in_text"},
        ],
        keywords=[
            {"term": "фн", "required": True, "need": 4, "user_count": 4, "status": "inside"},
            {"term": "офд", "required": True, "need": 3, "user_count": 1, "status": "below"},
            {"term": "касса", "required": True, "need": 10, "user_count": 11, "status": "inside"},
        ],
        overspam=[],
        unnatural_phrases=[],
    )
    # Передаём в обратном порядке — функция сама выстроит #100 -> #101
    out = format_comparison(after, before)
    assert "#100 → #101" in out
    assert "| Content Score | 62 | 78 | +16 | рост |" in out
    assert "| Соответствие интенту | 70 | 72 | +2 | шум (≤ 3 б.) |" in out
    assert "| Естественность текста | 85 | 79 | -6 | снижение |" in out
    assert "Объём (слов):** 650 → 1150 (+500)" in out
    assert "покрыто (covered/in_text) 1 → 2; пропущено (missing) 1 → 0" in out
    assert "Закрыто слов: фн" in out
    assert "Ещё не хватает обязательных: офд" in out
    assert "AI-переспам: 1 → 0; неестественных фраз: 1 → 0" in out


def test_format_comparison_warns_on_mode_serp_and_v10_v11() -> None:
    before = _sample_report(
        report_id=10,
        mode="text",
        scoring_version="v10",
        serp_fetched_at="2026-12-20T10:00:00+03:00",
        scores={"content_score": 10, "intent_score": 60, "naturalness_score": 80, "semantic_similarity": 50},
    )
    after = _sample_report(
        report_id=11,
        mode="html",
        scoring_version="v11",
        serp_fetched_at="2026-12-27T10:00:00+03:00",
        scores={"content_score": 55, "intent_score": 75, "naturalness_score": 85, "semantic_similarity": 90},
    )
    out = format_comparison(before, after)
    assert "Разные режимы ввода" in out
    assert "> 24 ч" in out
    assert "Смена версии скоринга (`v10` → `v11`)" in out
    # content_score на полу 10 в v10 — несопоставим; intent_score сопоставим; naturalness и similarity несопоставимы
    assert "| Content Score | 10 | 55 | — | шкалы несопоставимы |" in out
    assert "| Соответствие интенту | 60 | 75 | +15 | рост |" in out
    assert "| Естественность текста | 80 | 85 | — | шкалы несопоставимы |" in out
    assert "| Семантическая близость | 50 | 90 | — | шкалы несопоставимы |" in out


def test_format_comparison_brief_vs_text_wording() -> None:
    brief = _sample_report(report_id=1, mode="brief", scores=None, page=None)
    text_rep = _sample_report(report_id=2, mode="text")
    out = format_comparison(brief, text_rep)
    assert "Сравнение брифа без страницы и готового текста" in out


def test_format_comparison_url_vs_html_wording() -> None:
    url_rep = _sample_report(report_id=1, mode="url")
    html_rep = _sample_report(report_id=2, mode="html")
    out = format_comparison(url_rep, html_rep)
    assert "оба режима используют зональный парсер и сопоставимы" in out
    assert "в режиме `text`" not in out


def test_format_report_query_occurrences_subtracts_exact_from_diluted() -> None:
    report = _sample_report(
        query_occurrences={
            "user_exact_occurrences": 7,
            "user_diluted_occurrences": 7,
            "median_exact_occurrences": 2,
            "median_diluted_occurrences": 3,
            "user_in_title": False,
            "title_presence_pct": 36,
            "user_in_h1": False,
            "h1_presence_pct": 0,
            "user_in_first_para": True,
            "first_para_presence_pct": 45,
        }
    )
    out = format_report(report)
    assert "Точные: сейчас 7 (медиана топа: 2); из них разбавленных: 0 (медиана: 1)" in out


def test_format_recent() -> None:
    assert "Недавних отчётов пока нет." == format_recent([])
    out = format_recent([
        {
            "task_id": "t-1",
            "status": "SUCCESS",
            "query": "купить | кассу",
            "search_engine": "yandex",
            "region_name": "Москва",
            "url": "https://example.com",
        }
    ])
    assert "`t-1`" in out and "купить \\| кассу" in out and "Москва" in out

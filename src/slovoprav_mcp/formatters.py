"""Компактное форматирование ответов Словоправа в Markdown для AI-агента."""

from __future__ import annotations

from datetime import datetime
from typing import Any

# Четыре целевые оценки шкалы v11 (keyword_relevance и thematic_authority выведены).
SCORE_SPECS: tuple[tuple[str, str], ...] = (
    ("content_score", "Content Score"),
    ("intent_score", "Соответствие интенту"),
    ("naturalness_score", "Естественность текста"),
    ("semantic_similarity", "Семантическая близость"),
)

V11_RESCALED_KEYS = frozenset({"naturalness_score", "semantic_similarity"})
V10_FLOOR = 10.0
NOISE_THRESHOLD = 3.0


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _fmt_num(value: float | None) -> str:
    if value is None:
        return "—"
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.1f}"


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def format_balance(user: dict[str, Any]) -> str:
    credits = user.get("credits", 0)
    verified = bool(user.get("is_email_verified"))
    lines = [
        "## Баланс Словоправа",
        f"- **Кредитов доступно:** {credits}",
        f"- **Почта подтверждена:** {'да' if verified else 'нет (требуется подтверждение для работы API)'}",
        "- **Стоимость:** 1 отчёт = 1 кредит; сравнение двух отчётов (`slovoprav_compare`) бесплатно.",
    ]
    if credits == 0:
        lines.append("- **Внимание:** на балансе 0 кредитов — пополните счёт на https://az.slovoprav.ru.")
    return "\n".join(lines)


def format_regions(
    data: dict[str, Any],
    *,
    query: str | None = None,
    search_engine: str | None = None,
) -> str:
    default_lr = data.get("default_region_lr", "213")
    needle = (query or "").strip().lower()
    engine = (search_engine or "").strip().lower() or None
    if engine not in (None, "yandex", "google"):
        raise ValueError("search_engine должен быть 'yandex' или 'google'.")

    rows: list[str] = []
    for group in data.get("groups") or []:
        group_label = group.get("label") or ""
        for region in group.get("regions") or []:
            code = str(region.get("code") or "")
            name = str(region.get("name") or "")
            yandex_ok = bool(region.get("yandex", True))
            google_ok = bool(region.get("google", True))

            if engine == "yandex" and not yandex_ok:
                continue
            if engine == "google" and not google_ok:
                continue
            if needle and needle not in name.lower() and needle not in code.lower() and needle not in group_label.lower():
                continue

            engines_str = ", ".join(
                e for e, ok in (("yandex", yandex_ok), ("google", google_ok)) if ok
            )
            notes = [
                n for n in (region.get("yandex_note"), region.get("google_note")) if n
            ]
            note_part = f" ({'; '.join(notes)})" if notes else ""
            rows.append(f"| `{code}` | {name} | {engines_str}{note_part} |")

    header = [f"## Регионы Словоправа (по умолчанию: `region_lr={default_lr}`)"]
    if needle or engine:
        filters = [f for f in (f"поиск: «{needle}»" if needle else "", f"поисковик: {engine}" if engine else "") if f]
        header.append(f"Фильтр: {', '.join(filters)}.")

    if not rows:
        header.append("Совпадений не найдено. Попробуйте другой запрос или вызовите `slovoprav_regions` без фильтров.")
        return "\n".join(header)

    shown = rows[:40]
    header.extend(["", "| `region_lr` | Регион | Доступность |", "| :--- | :--- | :--- |", *shown])
    if len(rows) > len(shown):
        header.append(f"\n*Показано {len(shown)} из {len(rows)} регионов. Уточните `query` для поиска нужного города.*")
    return "\n".join(header)


def format_start_analysis(ticket: dict[str, Any], payload: dict[str, Any]) -> str:
    task_id = ticket.get("task_id", "")
    mode = payload.get("mode") or (
        "html" if "html" in payload else "text" if "text" in payload else "url"
    )
    engine = payload.get("search_engine", "yandex")
    region = payload.get("region_lr") or "по умолчанию"
    lines = [
        "## Анализ запущен",
        f"- **task_id:** `{task_id}`",
        f"- **Запрос:** {payload.get('query', '')}",
        f"- **Режим:** `{mode}` | **Поисковик:** `{engine}` | **Регион (`region_lr`):** `{region}`",
        "- **Ожидаемое время:** ~1,5–2 минуты (медиана ~115 с).",
        f"- **Следующий шаг:** вызовите `slovoprav_get_report(task_id=\"{task_id}\")` через 20–30 секунд.",
    ]
    return "\n".join(lines)


def format_status(status_data: dict[str, Any]) -> str:
    task_id = status_data.get("task_id", "")
    status = status_data.get("status", "UNKNOWN")
    lines = [f"## Статус отчёта `{task_id}`: `{status}`"]

    if status in ("CREATED", "PENDING"):
        progress = status_data.get("progress") or {}
        current = progress.get("current")
        detail = progress.get("detail")
        stage_labels = {
            s.get("key"): s.get("label")
            for s in (progress.get("stages") or [])
            if isinstance(s, dict)
        }
        if current:
            label = stage_labels.get(current, current)
            suffix = f" ({detail})" if detail else ""
            lines.append(f"- **Текущий этап:** {label}{suffix}")
        else:
            lines.append("- **Текущий этап:** в очереди на выполнение")
        lines.append("- **Что делать:** подождите 20–30 секунд и снова вызовите `slovoprav_get_report`.")
    elif status == "FAILED":
        if status_data.get("message"):
            lines.append(f"- **Причина:** {status_data['message']}")
        if status_data.get("error_reason"):
            lines.append(f"- **Код ошибки:** `{status_data['error_reason']}`")
        lines.append("- **Кредит:** при сбое отчёта возвращается автоматически.")
    return "\n".join(lines)


def _format_scores_block(scores: dict[str, Any] | None) -> list[str]:
    if not isinstance(scores, dict):
        return []
    lines = [
        "### Оценки (0–100, шкала v11)",
        "| Метрика | Значение |",
        "| :--- | ---: |",
    ]
    for key, title in SCORE_SPECS:
        val = _num(scores.get(key))
        display = _fmt_num(val) if val is not None else "— (не рассчитано)"
        lines.append(f"| {title} | {display} |")
    return lines


def _extract_first_priority_block(brief_md: str) -> str | None:
    """Извлекает контрактный блок `> ⚡ **Сделать в первую очередь**` из brief_markdown."""
    if not brief_md:
        return None
    lines = brief_md.splitlines()
    for idx, line in enumerate(lines):
        if line.lstrip().startswith(">") and "Сделать в первую очередь" in line:
            block = [line]
            for nxt in lines[idx + 1 :]:
                if nxt.lstrip().startswith(">"):
                    block.append(nxt)
                else:
                    break
            return "\n".join(block).strip()
    return None


def _format_compact_sections(result: dict[str, Any]) -> list[str]:
    """Компактная выжимка (~3–5 КБ) из структурированных полей ReportResult."""
    lines: list[str] = []

    priority = _extract_first_priority_block(result.get("brief_markdown") or "")
    if priority:
        lines.extend(["", priority])

    # 1. Интент и карта подинтентов
    intent = result.get("intent") or {}
    dominant = intent.get("dominant")
    dist = intent.get("distribution")
    if dominant:
        dist_part = ""
        if isinstance(dist, dict) and dist:
            pairs = ", ".join(f"{k}: {_fmt_num(_num(v))}%" for k, v in dist.items() if _num(v) is not None)
            if pairs:
                dist_part = f" ({pairs})"
        lines.append(f"\n### Интент: {dominant}{dist_part}")

    subintents = [s for s in (intent.get("subintents") or []) if isinstance(s, dict)]
    if subintents:
        lines.extend([
            "| Подинтент | Приоритет | Где | Что должно быть |",
            "| :--- | :---: | :---: | :--- |",
        ])
        for item in subintents[:6]:
            scope = "отд. стр." if item.get("scope") == "separate_page" else "эта стр."
            name = str(item.get("name") or "").replace("|", "\\|")
            what = str(item.get("what") or "").replace("|", "\\|")
            lines.append(f"| {name} | {item.get('priority') or '—'} | {scope} | {what} |")

    # 2. Структура (H2 / H3)
    tp = result.get("text_params") or {}
    h2_min, h2_max = _num(tp.get("h2_min")), _num(tp.get("h2_max"))
    h3_min, h3_max = _num(tp.get("h3_min")), _num(tp.get("h3_max"))
    if h2_min is not None or h3_min is not None:
        parts = []
        if h2_min is not None and h2_max is not None:
            parts.append(f"H2: {_fmt_num(h2_min)}–{_fmt_num(h2_max)}")
        if h3_min is not None and h3_max is not None:
            parts.append(f"H3: {_fmt_num(h3_min)}–{_fmt_num(h3_max)}")
        if parts:
            lines.append(f"\n- **Структура заголовков ТОПа:** {', '.join(parts)}")

    # 3. Подтемы выдачи (компактно)
    subtopics = [s for s in (result.get("subtopics") or []) if isinstance(s, dict)]
    if subtopics:
        lines.append("\n### Подтемы выдачи")
        for st in subtopics:
            title = st.get("subtopic") or ""
            cov = st.get("coverage")
            cov_tag = f" `[{cov}]`" if cov else ""
            matched = f" (раздел: «{st['matched_heading']}»)" if st.get("matched_heading") else ""
            lines.append(f"- **{title}**{cov_tag}{matched}")
            if cov not in ("covered", "in_text"):
                qs = [str(q) for q in (st.get("questions") or [])[:2] if q]
                if qs:
                    lines.append(f"  - Вопросы: {'; '.join(qs)}")

    # 4. Пробелы темы
    gaps = [str(g) for g in (result.get("topical_gaps") or []) if g]
    if gaps:
        lines.append("\n### Чего не хватает против конкурентов")
        lines.append(", ".join(gaps))

    # 5. Ключевые слова (только дефицит или список для brief)
    all_kw = [k for k in (result.get("keywords") or []) if isinstance(k, dict) and k.get("term")]
    if all_kw:
        is_brief = result.get("mode") == "brief"
        inside_cnt = sum(1 for k in all_kw if k.get("status") == "inside")
        above_terms = [str(k["term"]) for k in all_kw if k.get("status") == "above"]
        deficit = all_kw[:20] if is_brief else [k for k in all_kw if k.get("status") in ("absent", "below")]

        lines.append(f"\n### Ключевые слова (в норме: {inside_cnt}/{len(all_kw)})")
        if deficit:
            lines.extend([
                "| Слово | Тип | Нужно | Сейчас | Статус |",
                "| :--- | :---: | :---: | :---: | :--- |",
            ])
            for kw in deficit[:25]:
                kind = "обяз." if kw.get("required") else "доп."
                n_min, n_max = _num(kw.get("need_min")), _num(kw.get("need_max"))
                if n_min is not None and n_max is not None:
                    need_str = f"{_fmt_num(n_min)}–{_fmt_num(n_max)}"
                else:
                    need_str = _fmt_num(_num(kw.get("need")))
                cur_str = _fmt_num(_num(kw.get("user_count")))
                lines.append(f"| `{kw['term']}` | {kind} | {need_str} | {cur_str} | {kw.get('status') or '—'} |")
        elif not is_brief:
            lines.append("Дефицитных слов нет.")
        if above_terms:
            lines.append(f"- **Чаще, чем у топа (`above`, не обязательно спам):** {', '.join(above_terms[:12])}")

    # 6. Вхождения запроса
    qo = result.get("query_occurrences")
    if isinstance(qo, dict):
        lines.append("\n### Вхождения запроса")
        u_exact = _num(qo.get("user_exact_occurrences"))
        if u_exact is None:
            u_exact = _num(qo.get("user_occurrences"))
        m_exact = _num(qo.get("median_exact_occurrences"))
        if m_exact is None:
            m_exact = _num(qo.get("median_occurrences"))
        u_dil = _num(qo.get("user_diluted_occurrences"))
        m_dil = _num(qo.get("median_diluted_occurrences"))

        # *_diluted_occurrences включает точные вхождения (superset); разбавленные = остаток.
        u_varied = max(0.0, u_dil - u_exact) if (u_dil is not None and u_exact is not None) else None
        m_varied = max(0.0, m_dil - m_exact) if (m_dil is not None and m_exact is not None) else None
        occ_line = f"- Точные: сейчас {_fmt_num(u_exact)} (медиана топа: {_fmt_num(m_exact)})"
        if u_varied is not None or m_varied is not None:
            occ_line += f"; из них разбавленных: {_fmt_num(u_varied)} (медиана: {_fmt_num(m_varied)})"
        lines.append(occ_line)
        zones = []
        for label, ukey, pkey in (
            ("Title", "user_in_title", "title_presence_pct"),
            ("H1", "user_in_h1", "h1_presence_pct"),
            ("1-й абзац", "user_in_first_para", "first_para_presence_pct"),
        ):
            uval = qo.get(ukey)
            u_str = "да" if uval is True else "нет" if uval is False else "—"
            pct = _fmt_num(_num(qo.get(pkey)))
            zones.append(f"{label}: {u_str} (топ: {pct}%)")
        lines.append(f"- Зоны: {' | '.join(zones)}")

    # 7. Переспам, неестественные фразы, читаемость
    ai_spam = [r for r in (result.get("overspam") or []) if isinstance(r, dict) and r.get("ai_is_spam") is True]
    unn = result.get("unnatural_phrases")
    read = result.get("readability")
    if ai_spam or (isinstance(unn, list) and unn) or isinstance(read, dict):
        lines.append("\n### Спам, стиль и читаемость")
        if ai_spam:
            spam_items = [
                f"`{r.get('term')}` ({r.get('ai_reason')})" if r.get("ai_reason") else f"`{r.get('term')}`"
                for r in ai_spam[:10]
            ]
            lines.append(f"- **AI-переспам:** {', '.join(spam_items)}")
        if isinstance(unn, list) and unn:
            lines.append(f"- **Неестественные фразы ({len(unn)}):** " + "; ".join(f"«{p}»" for p in unn[:8]))
        if isinstance(read, dict) and read.get("flesch_score") is not None:
            lines.append(
                f"- **Читаемость (Flesch):** {_fmt_num(_num(read.get('flesch_score')))} "
                f"({read.get('grade_label') or '—'}; среднее кластера: {_fmt_num(_num(read.get('corpus_avg_flesch')))})"
            )

    # 8. Метатеги и черновики
    meta = result.get("meta") or {}
    ma = meta.get("analysis") if isinstance(meta.get("analysis"), dict) else None
    drafts = meta.get("drafts") if isinstance(meta.get("drafts"), dict) else None
    if ma or drafts:
        lines.append("\n### Метатеги")
        if ma:
            lines.append(
                f"- Медиана топа — Title: {_fmt_num(_num(ma.get('median_title_length')))} зн. "
                f"(запрос у {_fmt_num(_num(ma.get('query_in_title_pct')))}%), "
                f"Description: {_fmt_num(_num(ma.get('median_desc_length')))} зн. "
                f"(запрос у {_fmt_num(_num(ma.get('query_in_desc_pct')))}%)"
            )
        if drafts:
            for idx, t in enumerate((drafts.get("titles") or [])[:3], 1):
                if isinstance(t, dict) and t.get("text"):
                    lines.append(f"- **Title {idx}:** {t['text']}")
            h1 = drafts.get("h1")
            if isinstance(h1, dict) and h1.get("text"):
                lines.append(f"- **H1:** {h1['text']}")
            desc = drafts.get("description")
            if isinstance(desc, dict) and desc.get("text"):
                lines.append(f"- **Description:** {desc['text']}")
            unsup = drafts.get("unsupported_words") or []
            if unsup:
                lines.append(
                    f"- **Неподтверждённые слова в черновиках (нет на странице):** {', '.join(str(w) for w in unsup)}"
                )

    task_id = result.get("task_id") or ""
    lines.append(
        f"\n*Компактный вид. Для полного ТЗ (биграммы, цитаты N-грамм, E-E-A-T чеклист) вызовите "
        f"`slovoprav_get_report(task_id=\"{task_id}\", detail=\"full\")`.*"
    )
    return lines


def format_report(
    result: dict[str, Any],
    *,
    detail: str = "compact",
    include_competitors: bool = False,
) -> str:
    clean_detail = (detail or "compact").strip().lower()
    if clean_detail not in ("compact", "full"):
        raise ValueError("Параметр detail должен быть 'compact' или 'full'.")

    query = result.get("query") or ""
    task_id = result.get("task_id") or ""
    report_id = result.get("report_id")
    mode = result.get("mode") or "—"
    engine = result.get("search_engine") or "yandex"
    region = result.get("region_lr") or "—"
    lang = result.get("language") or "—"
    serp_at = result.get("serp_fetched_at") or "—"
    scoring_v = result.get("scoring_version") or "—"

    lines = [
        f"## Отчёт Словоправа #{report_id}: «{query}»",
        f"- **task_id:** `{task_id}` | **Режим:** `{mode}` | **Поисковик:** `{engine}` | **Регион:** `{region}` (`{lang}`)",
        f"- **Выдача снята:** `{serp_at}` | **Версия скоринга:** `{scoring_v}`",
    ]
    if result.get("url"):
        lines.append(f"- **URL:** {result['url']}")

    page = result.get("page")
    tp = result.get("text_params") or {}
    if isinstance(page, dict):
        pos = page.get("serp_position")
        pos_str = f" | Позиция в ТОПе: #{pos}" if pos is not None else ""
        corridor = ""
        if tp.get("words_min") is not None and tp.get("words_max") is not None:
            corridor = f" (коридор ТОПа: {_fmt_num(_num(tp.get('words_min')))}–{_fmt_num(_num(tp.get('words_max')))} слов)"
        lines.append(
            f"- **Страница:** {_fmt_num(_num(page.get('word_count')))} слов{corridor}{pos_str}"
        )

    degraded = result.get("degraded_sections") or []
    if degraded:
        lines.append(
            f"\n> **Внимание (неполный расчёт, кредит возвращён):** не удалось построить разделы: {', '.join(degraded)}."
        )

    warnings = list(result.get("warnings") or [])
    mismatch_msg = (result.get("intent") or {}).get("page_mismatch_message")
    if mismatch_msg:
        warnings.insert(0, mismatch_msg)
    if warnings:
        lines.append("\n### Предупреждения")
        lines.extend(f"- {w}" for w in warnings)

    score_lines = _format_scores_block(result.get("scores"))
    if score_lines:
        lines.append("")
        lines.extend(score_lines)

    if clean_detail == "full":
        brief_md = (result.get("brief_markdown") or "").strip()
        if brief_md:
            lines.extend(["", "---", "", brief_md])
        else:
            lines.extend(_format_compact_sections(result))
    else:
        lines.extend(_format_compact_sections(result))

    if include_competitors:
        competitors = result.get("competitors") or []
        if competitors:
            lines.extend([
                "",
                "### Конкуренты выдачи",
                "| # | Кластер | Тип | Слов | Близость | URL |",
                "| ---: | :---: | :--- | ---: | ---: | :--- |",
            ])
            for c in competitors[:20]:
                rank = c.get("serp_rank") or "—"
                in_cl = "да" if c.get("in_cluster") else "нет"
                ptype = c.get("page_type") or "—"
                words = _fmt_num(_num(c.get("word_count")))
                sim = _fmt_num(_num(c.get("similarity")))
                lines.append(f"| {rank} | {in_cl} | {ptype} | {words} | {sim} | {c.get('url', '')} |")

    return "\n".join(lines)


def _sort_chronologically(a: dict[str, Any], b: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    id_a, id_b = a.get("report_id"), b.get("report_id")
    if isinstance(id_a, int) and isinstance(id_b, int) and id_a != id_b:
        return (a, b) if id_a < id_b else (b, a)
    dt_a, dt_b = _parse_iso(a.get("created_at")), _parse_iso(b.get("created_at"))
    if dt_a and dt_b and dt_a != dt_b:
        return (a, b) if dt_a < dt_b else (b, a)
    return a, b


def _coverage_counts(result: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for st in result.get("subtopics") or []:
        cov = st.get("coverage")
        if cov:
            counts[cov] = counts.get(cov, 0) + 1
    return counts


def _spam_count(result: dict[str, Any]) -> int:
    return sum(1 for row in (result.get("overspam") or []) if row.get("ai_is_spam") is True)


def format_comparison(report_a: dict[str, Any], report_b: dict[str, Any]) -> str:
    """Строит честную Markdown-сводку «до/после» по двум JSON-отчётам."""
    before, after = _sort_chronologically(report_a, report_b)

    lines = [
        f"## Сравнение отчётов: #{before.get('report_id')} → #{after.get('report_id')}",
        f"- **Было:** `{before.get('task_id')}` ({before.get('mode') or '—'}, {before.get('search_engine') or 'yandex'}, регион `{before.get('region_lr') or '—'}`, выдача `{before.get('serp_fetched_at') or '—'}`)",
        f"- **Стало:** `{after.get('task_id')}` ({after.get('mode') or '—'}, {after.get('search_engine') or 'yandex'}, регион `{after.get('region_lr') or '—'}`, выдача `{after.get('serp_fetched_at') or '—'}`)",
    ]

    # Предупреждения о несопоставимых условиях
    caveats: list[str] = []
    if (before.get("query") or "").strip().lower() != (after.get("query") or "").strip().lower():
        caveats.append(f"Разные запросы: «{before.get('query')}» vs «{after.get('query')}».")
    if before.get("search_engine") != after.get("search_engine"):
        caveats.append(f"Разные поисковики: `{before.get('search_engine')}` vs `{after.get('search_engine')}`.")
    if before.get("region_lr") != after.get("region_lr"):
        caveats.append(f"Разные регионы: `{before.get('region_lr')}` vs `{after.get('region_lr')}`.")
    if before.get("mode") != after.get("mode"):
        modes = {before.get("mode"), after.get("mode")}
        if "brief" in modes:
            caveats.append(
                f"Сравнение брифа без страницы и готового текста (`{before.get('mode')}` vs `{after.get('mode')}`): "
                "оценки и объём есть только у прогона со страницей."
            )
        elif "text" in modes:
            caveats.append(
                f"Разные режимы ввода (`{before.get('mode')}` vs `{after.get('mode')}`): "
                "в режиме `text` нет зонального скоринга и заголовков, оценки могут отличаться из-за формата."
            )
        elif modes == {"url", "html"}:
            caveats.append(
                "Сравнение опубликованной страницы (`url`) с локальной HTML-разметкой (`html`): "
                "оба режима используют зональный парсер и сопоставимы."
            )
        else:
            caveats.append(
                f"Разные режимы ввода (`{before.get('mode')}` vs `{after.get('mode')}`)."
            )

    dt_before = _parse_iso(before.get("serp_fetched_at"))
    dt_after = _parse_iso(after.get("serp_fetched_at"))
    if dt_before and dt_after:
        hours = abs((dt_after - dt_before).total_seconds()) / 3600
        if hours > 24:
            caveats.append(
                f"Выдача переснята с разницей {hours:.0f} ч (> 24 ч): часть сдвига может объясняться обновлением ТОПа."
            )

    muted_all = False
    rescaled_keys: frozenset[str] = frozenset()
    if before.get("language") and after.get("language") and before.get("language") != after.get("language"):
        muted_all = True
        caveats.append(
            f"Разные языки отчётов (`{before.get('language')}` vs `{after.get('language')}`): вердикты скрыты."
        )

    v_before = before.get("scoring_version")
    v_after = after.get("scoring_version")
    if v_before and v_after and v_before != v_after:
        if frozenset({v_before, v_after}) == frozenset({"v10", "v11"}):
            rescaled_keys = V11_RESCALED_KEYS
            caveats.append(
                f"Смена версии скоринга (`{v_before}` → `{v_after}`): шкалы естественности и близости изменились, их дельты не сравниваются."
            )
        else:
            muted_all = True
            caveats.append(
                f"Разные версии скоринга (`{v_before}` vs `{v_after}`): вердикты по оценкам скрыты."
            )

    if caveats:
        lines.append("\n### Условия сравнения (важно)")
        lines.extend(f"- {c}" for c in caveats)

    # Таблица 4 оценок
    s_before = before.get("scores") if isinstance(before.get("scores"), dict) else {}
    s_after = after.get("scores") if isinstance(after.get("scores"), dict) else {}
    if s_before or s_after:
        lines.extend([
            "",
            "### Оценки (0–100)",
            "| Метрика | Было | Стало | Дельта | Вердикт |",
            "| :--- | ---: | ---: | ---: | :--- |",
        ])
        for key, title in SCORE_SPECS:
            vb = _num(s_before.get(key))
            va = _num(s_after.get(key))
            if vb is None or va is None:
                lines.append(f"| {title} | {_fmt_num(vb)} | {_fmt_num(va)} | — | нет пары |")
                continue
            key_muted = muted_all or key in rescaled_keys or (
                bool(rescaled_keys) and (vb == V10_FLOOR or va == V10_FLOOR)
            )
            if key_muted:
                lines.append(f"| {title} | {_fmt_num(vb)} | {_fmt_num(va)} | — | шкалы несопоставимы |")
                continue
            delta = va - vb
            sign = "+" if delta > 0 else ""
            if abs(delta) <= NOISE_THRESHOLD:
                verdict = f"шум (≤ {int(NOISE_THRESHOLD)} б.)"
            elif delta > 0:
                verdict = "рост"
            else:
                verdict = "снижение"
            lines.append(f"| {title} | {_fmt_num(vb)} | {_fmt_num(va)} | {sign}{_fmt_num(delta)} | {verdict} |")

    # Объём
    wb = _num((before.get("page") or {}).get("word_count"))
    wa = _num((after.get("page") or {}).get("word_count"))
    if wb is not None or wa is not None:
        delta_w = f" ({'+' if (wa - wb) > 0 else ''}{int(wa - wb)})" if (wb is not None and wa is not None) else ""
        tp = after.get("text_params") or {}
        corr = (
            f"; коридор: {_fmt_num(_num(tp.get('words_min')))}–{_fmt_num(_num(tp.get('words_max')))}"
            if tp.get("words_min") is not None and tp.get("words_max") is not None
            else ""
        )
        lines.append(f"\n- **Объём (слов):** {_fmt_num(wb)} → {_fmt_num(wa)}{delta_w}{corr}")

    # Покрытие подтем
    cov_b = _coverage_counts(before)
    cov_a = _coverage_counts(after)
    if cov_b or cov_a:
        ok_b = cov_b.get("covered", 0) + cov_b.get("in_text", 0)
        ok_a = cov_a.get("covered", 0) + cov_a.get("in_text", 0)
        miss_b = cov_b.get("missing", 0)
        miss_a = cov_a.get("missing", 0)
        lines.append(
            f"- **Подтемы:** покрыто (covered/in_text) {ok_b} → {ok_a}; пропущено (missing) {miss_b} → {miss_a}"
        )

    # Ключевые слова («нужно / сейчас»)
    kw_b = {k["term"]: k for k in (before.get("keywords") or []) if isinstance(k, dict) and k.get("term")}
    kw_a = {k["term"]: k for k in (after.get("keywords") or []) if isinstance(k, dict) and k.get("term")}
    if kw_b or kw_a:
        in_b = sum(1 for k in kw_b.values() if k.get("status") == "inside")
        in_a = sum(1 for k in kw_a.values() if k.get("status") == "inside")
        closed = [
            term for term, row in kw_a.items()
            if row.get("status") == "inside" and kw_b.get(term, {}).get("status") in ("absent", "below")
        ]
        still_missing = [
            row["term"] for row in kw_a.values()
            if row.get("required") and row.get("status") in ("absent", "below")
        ]
        lines.append(
            f"- **Слова в норме (`inside`):** {in_b}/{len(kw_b)} → {in_a}/{len(kw_a)}"
        )
        if closed:
            lines.append(f"  - Закрыто слов: {', '.join(closed[:15])}")
        if still_missing:
            lines.append(f"  - Ещё не хватает обязательных: {', '.join(still_missing[:10])}")

    # Переспам и неестественные фразы
    spam_b, spam_a = _spam_count(before), _spam_count(after)
    unn_b = before.get("unnatural_phrases")
    unn_a = after.get("unnatural_phrases")
    extras = [f"AI-переспам: {spam_b} → {spam_a}"]
    if isinstance(unn_b, list) and isinstance(unn_a, list):
        extras.append(f"неестественных фраз: {len(unn_b)} → {len(unn_a)}")
    lines.append(f"- **Естественность и спам:** {'; '.join(extras)}")

    return "\n".join(lines)


def format_recent(items: list[dict[str, Any]]) -> str:
    if not items:
        return "Недавних отчётов пока нет."
    lines = [
        "## Недавние отчёты Словоправа",
        "| `task_id` | Статус | Запрос | Поисковик / Регион | URL |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for item in items:
        tid = item.get("task_id") or "—"
        st = item.get("status") or "—"
        q = (item.get("query") or "").replace("|", "\\|")
        eng = item.get("search_engine") or "yandex"
        reg = item.get("region_name") or item.get("region_lr") or "—"
        url = item.get("url") or "—"
        lines.append(f"| `{tid}` | `{st}` | {q} | {eng} / {reg} | {url} |")
    return "\n".join(lines)

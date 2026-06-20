import json
import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from config import Settings, get_settings, with_model
from openai_module import OpenAIModule
from page_fetcher import extract_page_text, fetch_html

logger = logging.getLogger(__name__)

PIPELINE_STEPS = (
    {"id": "fetch", "title": "Загрузка HTML"},
    {"id": "extract", "title": "Извлечение текста"},
    {"id": "llm", "title": "Генерация вопросов"},
    {"id": "done", "title": "Готово"},
)


@dataclass
class SSEEvent:
    event: str
    data: dict[str, Any]


def _step_event(step_id: str, status: str, message: str = "") -> SSEEvent:
    step = next(s for s in PIPELINE_STEPS if s["id"] == step_id)
    return SSEEvent(
        event="step",
        data={
            "id": step_id,
            "title": step["title"],
            "status": status,
            "message": message,
        },
    )


def _log_event(message: str, level: str = "info", step: str = "") -> SSEEvent:
    data: dict[str, Any] = {"message": message, "level": level}
    if step:
        data["step"] = step
    return SSEEvent(event="log", data=data)


def _fmt_ms(ms: int) -> str:
    if ms >= 1000:
        return f"{ms / 1000:.1f} с"
    return f"{ms} мс"


def run(url: str, settings: Settings | None = None, model: str | None = None) -> list[str]:
    base = settings or get_settings()
    settings = with_model(base, model)
    fetched = fetch_html(url, settings.fetch_timeout)
    page = extract_page_text(fetched.html, url)
    llm = OpenAIModule(settings)
    return llm.generate_questions(str(page["text"])).questions


def generate_events(url: str, settings: Settings | None = None) -> Iterator[SSEEvent]:
    settings = settings or get_settings()
    started = time.perf_counter()
    step_times: dict[str, int] = {}

    for step in PIPELINE_STEPS:
        yield _step_event(step["id"], "pending")

    yield _log_event("─── Старт генерации ───", "step")
    yield _log_event(f"URL: {url}", "info")
    yield _log_event(f"Модель: {settings.openai_model}", "info")
    yield _log_event(f"ProxyAPI: {settings.openai_base_url}", "info")
    yield _log_event(
        f"Параметры: {settings.questions_count} вопросов, "
        f"таймаут {settings.fetch_timeout} с",
        "info",
    )

    try:
        fetch_started = time.perf_counter()
        yield _step_event("fetch", "running", "Запрос страницы...")
        yield _log_event("HTTP GET, до 3 попыток при сбоях сети", "info", "fetch")
        try:
            fetched = fetch_html(url, settings.fetch_timeout)
        except Exception as exc:
            message = str(exc)
            yield _step_event("fetch", "error", message)
            yield SSEEvent(event="error", data={"step": "fetch", "message": message})
            yield _log_event(message, "error", "fetch")
            return

        fetch_ms = int((time.perf_counter() - fetch_started) * 1000)
        step_times["fetch"] = fetch_ms
        yield _log_event(f"HTTP {fetched.status_code} · {_fmt_ms(fetched.elapsed_ms)}", "success", "fetch")
        if fetched.final_url != url:
            yield _log_event(f"Редирект → {fetched.final_url}", "info", "fetch")
        yield _log_event(
            f"HTML: {fetched.html_bytes:,} байт · {fetched.content_type}",
            "info",
            "fetch",
        )
        yield _log_event(f"Кодировка: {fetched.encoding}", "info", "fetch")
        yield _step_event("fetch", "done", f"Загружено за {_fmt_ms(fetch_ms)}")

        extract_started = time.perf_counter()
        yield _step_event("extract", "running", "Очистка HTML и извлечение текста...")
        yield _log_event(
            f"Удаление тегов: {', '.join(('script', 'style', 'noscript', 'svg'))}",
            "info",
            "extract",
        )
        page = extract_page_text(fetched.html, url)
        extract_ms = int((time.perf_counter() - extract_started) * 1000)
        step_times["extract"] = extract_ms

        yield _log_event(f"Исходный HTML: {page['html_bytes']:,} байт", "info", "extract")
        yield _log_event(
            f"Title: {page['title'] or '(не найден)'}",
            "info",
            "extract",
        )
        meta_preview = str(page["meta"])[:120]
        if page["meta"]:
            suffix = "…" if len(str(page["meta"])) > 120 else ""
            yield _log_event(f"Meta: {meta_preview}{suffix}", "info", "extract")
        else:
            yield _log_event("Meta description: не найден", "warn", "extract")
        yield _log_event(f"Строк текста: {page['lines_count']:,}", "info", "extract")
        yield _log_event(f"Итого для LLM: {page['chars']:,} символов", "success", "extract")
        yield _step_event(
            "extract",
            "done",
            f"Извлечено {page['chars']:,} символов",
        )
        yield SSEEvent(
            event="page_info",
            data={
                "url": page["url"],
                "title": page["title"],
                "meta": page["meta"],
                "chars": page["chars"],
                "preview": page["preview"],
            },
        )

        llm_started = time.perf_counter()
        yield _step_event("llm", "running", f"Модель: {settings.openai_model}")
        yield _log_event(f"Endpoint: {settings.openai_base_url}", "info", "llm")
        yield _log_event(
            f"Отправка {page['chars']:,} символов в промпт (temperature=0.5, JSON)",
            "info",
            "llm",
        )
        yield _log_event("До 3 попыток при rate limit / ошибках API", "info", "llm")
        llm = OpenAIModule(settings)
        try:
            llm_result = llm.generate_questions(str(page["text"]))
        except Exception as exc:
            yield _step_event("llm", "error", str(exc))
            yield SSEEvent(event="error", data={"step": "llm", "message": str(exc)})
            yield _log_event(str(exc), "error", "llm")
            return

        llm_ms = int((time.perf_counter() - llm_started) * 1000)
        step_times["llm"] = llm_ms
        yield _log_event(
            f"Ответ получен за {_fmt_ms(llm_result.elapsed_ms)} · {llm_result.response_chars:,} символов",
            "success",
            "llm",
        )
        if llm_result.total_tokens is not None:
            yield _log_event(
                f"Токены: prompt={llm_result.prompt_tokens}, "
                f"completion={llm_result.completion_tokens}, "
                f"total={llm_result.total_tokens}",
                "info",
                "llm",
            )
        yield _log_event("JSON распарсен, вопросы:", "info", "llm")
        for index, question in enumerate(llm_result.questions, start=1):
            yield _log_event(f"  {index}. {question}", "info", "llm")
        yield _step_event("llm", "done", f"Получено {len(llm_result.questions)} вопросов")

        duration_ms = int((time.perf_counter() - started) * 1000)
        step_times["total"] = duration_ms
        yield _step_event("done", "done", f"Завершено за {_fmt_ms(duration_ms)}")
        yield _log_event("─── Итог ───", "step")
        yield _log_event(
            f"Загрузка {_fmt_ms(step_times['fetch'])} · "
            f"Извлечение {_fmt_ms(step_times['extract'])} · "
            f"LLM {_fmt_ms(step_times['llm'])} · "
            f"Всего {_fmt_ms(duration_ms)}",
            "info",
            "done",
        )
        yield _log_event("Генерация успешно завершена", "success", "done")
        yield SSEEvent(
            event="questions",
            data={"items": llm_result.questions, "count": len(llm_result.questions)},
        )
        yield SSEEvent(
            event="metrics",
            data={
                "duration_ms": duration_ms,
                "model": settings.openai_model,
                "step_times": step_times,
            },
        )
        yield SSEEvent(event="done", data={})
        logger.info("Генерация завершена за %s мс", duration_ms)

    except Exception as exc:
        logger.exception("Неожиданная ошибка генерации")
        yield _step_event("extract", "error", str(exc))
        yield SSEEvent(event="error", data={"step": "extract", "message": str(exc)})
        yield _log_event(str(exc), "error", "extract")


def format_sse(event: SSEEvent) -> str:
    payload = json.dumps(event.data, ensure_ascii=False)
    return f"event: {event.event}\ndata: {payload}\n\n"


def main() -> int:
    import sys

    from logging_setup import setup_logging

    setup_logging()
    if len(sys.argv) not in (2, 4):
        print(
            "Использование: python agent.py <url> [--model gpt-4o|gpt-3.5-turbo]",
            file=sys.stderr,
        )
        return 1

    url = sys.argv[1].strip()
    model: str | None = None
    if len(sys.argv) == 4 and sys.argv[2] == "--model":
        model = sys.argv[3].strip()

    if not url:
        print("URL не может быть пустым", file=sys.stderr)
        return 1

    try:
        questions = run(url, model=model)
    except Exception as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1

    for index, question in enumerate(questions, start=1):
        print(f"{index}. {question}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

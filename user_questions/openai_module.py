import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config import Settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Ты обычный пользователь, который только что прочитал содержимое веб-страницы. "
    "Сформулируй вопросы, которые у тебя могли бы возникнуть после прочтения. "
    "Вопросы должны быть конкретными, связанными с темой страницы и полезными."
)

USER_PROMPT_TEMPLATE = (
    "Прочитай текст страницы и верни JSON строго в формате:\n"
    '{{"questions": ["вопрос 1", "вопрос 2", ...]}}\n'
    "Нужно ровно {count} содержательных вопросов на русском языке.\n\n"
    "Текст страницы:\n\n{page_text}"
)


class LLMError(Exception):
    pass


@dataclass(frozen=True)
class LLMResult:
    questions: list[str]
    elapsed_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    response_chars: int = 0


def _parse_questions(raw: str, expected: int) -> list[str]:
    text = raw.strip()
    data: Any
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
        if fence:
            data = json.loads(fence.group(1).strip())
        else:
            brace = re.search(r"\{[\s\S]*\}", text)
            if not brace:
                raise LLMError("Не удалось распарсить JSON из ответа модели")
            data = json.loads(brace.group(0))

    if not isinstance(data, dict) or "questions" not in data:
        raise LLMError("Ответ модели не содержит поле questions")

    questions = data["questions"]
    if not isinstance(questions, list):
        raise LLMError("Поле questions должно быть массивом")

    cleaned = [str(q).strip() for q in questions if str(q).strip()]
    if len(cleaned) != expected:
        raise LLMError(
            f"Ожидалось {expected} вопросов, получено {len(cleaned)}"
        )
    return cleaned


class OpenAIModule:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = OpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
        )

    @retry(
        retry=retry_if_exception_type(
            (RateLimitError, APIConnectionError, APITimeoutError, LLMError)
        ),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    def generate_questions(self, page_text: str) -> LLMResult:
        count = self.settings.questions_count
        logger.info("Запрос к LLM (model=%s)", self.settings.openai_model)
        started = time.perf_counter()
        response = self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": USER_PROMPT_TEMPLATE.format(
                        count=count,
                        page_text=page_text,
                    ),
                },
            ],
            temperature=0.5,
            response_format={"type": "json_object"},
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        content = response.choices[0].message.content or ""
        questions = _parse_questions(content, count)
        usage = response.usage
        logger.info("Получено %s вопросов за %s мс", len(questions), elapsed_ms)
        return LLMResult(
            questions=questions,
            elapsed_ms=elapsed_ms,
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            total_tokens=getattr(usage, "total_tokens", None),
            response_chars=len(content),
        )

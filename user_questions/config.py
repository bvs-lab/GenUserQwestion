import os
from dataclasses import dataclass, replace

from dotenv import load_dotenv

load_dotenv()

ALLOWED_MODELS: tuple[str, ...] = ("gpt-4o", "gpt-3.5-turbo")


@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    openai_base_url: str
    openai_model: str
    fetch_timeout: int
    questions_count: int


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Переменная окружения {name} не задана")
    return value


def get_settings() -> Settings:
    default_model = os.getenv("OPENAI_MODEL", "gpt-4o").strip()
    if default_model not in ALLOWED_MODELS:
        default_model = ALLOWED_MODELS[0]
    return Settings(
        openai_api_key=_require("OPENAI_API_KEY"),
        openai_base_url=os.getenv(
            "OPENAI_BASE_URL",
            "https://api.proxyapi.ru/openai/v1",
        ).strip(),
        openai_model=default_model,
        fetch_timeout=int(os.getenv("FETCH_TIMEOUT", "30")),
        questions_count=int(os.getenv("QUESTIONS_COUNT", "5")),
    )


def with_model(settings: Settings, model: str | None) -> Settings:
    chosen = (model or settings.openai_model).strip()
    if chosen not in ALLOWED_MODELS:
        allowed = ", ".join(ALLOWED_MODELS)
        raise ValueError(f"Модель должна быть одной из: {allowed}")
    return replace(settings, openai_model=chosen)

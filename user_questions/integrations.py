import logging

from openai import OpenAI

from config import get_settings
from logging_setup import get_betterstack_status

logger = logging.getLogger(__name__)


def _integration(
    id_: str,
    name: str,
    status: str,
    message: str = "",
) -> dict[str, str]:
    return {"id": id_, "name": name, "status": status, "message": message}


def check_api() -> dict[str, str]:
    return _integration("api", "API", "ok", "Сервис запущен")


def check_proxyapi() -> dict[str, str]:
    try:
        settings = get_settings()
    except ValueError as exc:
        return _integration("proxyapi", "ProxyAPI", "error", str(exc))

    try:
        client = OpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            timeout=5.0,
        )
        client.models.list()
        return _integration(
            "proxyapi",
            "ProxyAPI",
            "ok",
            settings.openai_base_url,
        )
    except Exception as exc:
        logger.warning("ProxyAPI недоступен: %s", exc)
        return _integration("proxyapi", "ProxyAPI", "error", str(exc))


def check_betterstack() -> dict[str, str]:
    bs = get_betterstack_status()
    status_map = {
        "ok": "ok",
        "disabled": "disabled",
        "error": "error",
    }
    return _integration(
        "betterstack",
        "Better Stack",
        status_map.get(bs["status"], "error"),
        bs["message"],
    )


def get_all_integrations() -> list[dict[str, str]]:
    return [
        check_api(),
        check_proxyapi(),
        check_betterstack(),
    ]


def overall_status(integrations: list[dict[str, str]]) -> str:
    critical = {"api", "proxyapi"}
    for item in integrations:
        if item["id"] in critical and item["status"] == "error":
            return "error"
    return "ok"

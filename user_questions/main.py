import logging
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl

from agent import SSEEvent, format_sse, generate_events
from config import ALLOWED_MODELS, get_settings, with_model
from integrations import get_all_integrations, overall_status
from logging_setup import setup_logging

setup_logging()
logger = logging.getLogger(__name__)


def _resolve_frontend_dir() -> Path:
    base = Path(__file__).resolve().parent.parent
    for path in (base / "frontend", Path(__file__).resolve().parent / "frontend"):
        if path.exists():
            return path
    return base / "frontend"


FRONTEND_DIR = _resolve_frontend_dir()

app = FastAPI(title="User Questions Generator", version="1.0.0")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


class GenerateRequest(BaseModel):
    url: HttpUrl
    model: Literal["gpt-4o", "gpt-3.5-turbo"] | None = None


@app.get("/")
async def index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend not found")
    return FileResponse(index_path)


@app.get("/health")
async def health() -> dict[str, object]:
    integrations = get_all_integrations()
    status = overall_status(integrations)

    payload: dict[str, object] = {
        "status": status,
        "integrations": integrations,
        "models": list(ALLOWED_MODELS),
    }

    try:
        settings = get_settings()
        payload["default_model"] = settings.openai_model
    except ValueError as exc:
        payload["default_model"] = ALLOWED_MODELS[0]
        payload["config_error"] = str(exc)

    return payload


@app.post("/api/generate")
async def generate(request: GenerateRequest) -> StreamingResponse:
    url = str(request.url)
    logger.info("API generate: %s model=%s", url, request.model)

    def event_stream():
        try:
            settings = with_model(get_settings(), request.model)
        except ValueError as exc:
            yield format_sse(
                SSEEvent(
                    event="error",
                    data={"step": "llm", "message": str(exc)},
                )
            )
            return

        for event in generate_events(url, settings):
            yield format_sse(event)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8080, reload=False)

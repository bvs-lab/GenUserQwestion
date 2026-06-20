import logging
import os
import sys
from pathlib import Path


_logtail_status: str = "disabled"
_logtail_message: str = "LOGTAIL_SOURCE_TOKEN не задан"


def get_betterstack_status() -> dict[str, str]:
    return {"status": _logtail_status, "message": _logtail_message}


def _logtail_config() -> tuple[str | None, str | None]:
    token = os.getenv("LOGTAIL_SOURCE_TOKEN", "").strip().strip("'\"")
    host = os.getenv("LOGTAIL_INGESTING_HOST", "").strip().strip("'\"")
    if not token:
        return None, None
    if host and not host.startswith("http"):
        host = f"https://{host}"
    return token, host or None


class _ServiceFilter(logging.Filter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def filter(self, record: logging.LogRecord) -> bool:
        record.service = self.service
        return True


class _DiagnosticLogtailHandler(logging.Handler):
    def __init__(self, source_token: str, host: str, service: str) -> None:
        super().__init__()
        from logtail import LogtailHandler

        self._handler = LogtailHandler(source_token=source_token, host=host)
        self._upload_errors = 0
        original_upload = self._handler.uploader.__call__

        def upload_with_diag(frame):
            response = original_upload(frame)
            if response.status_code >= 400:
                self._upload_errors += 1
                if self._upload_errors <= 5:
                    body = getattr(response, "text", "") or ""
                    print(
                        f"Logtail HTTP {response.status_code} "
                        f"(service={service}, host={host}): {body[:200]}",
                        file=sys.stderr,
                        flush=True,
                    )
            return response

        self._handler.uploader.__call__ = upload_with_diag

    def setFormatter(self, fmt: logging.Formatter) -> None:
        super().setFormatter(fmt)
        self._handler.setFormatter(fmt)

    def addFilter(self, filt: logging.Filter) -> None:
        super().addFilter(filt)
        self._handler.addFilter(filt)

    def emit(self, record: logging.LogRecord) -> None:
        self._handler.emit(record)

    def flush(self) -> None:
        self._handler.flush()


def setup_logging(
    *,
    service: str = "user-questions",
    log_dir: str | None = None,
    level: int = logging.INFO,
) -> bool:
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    service_filter = _ServiceFilter(service)

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    stream.addFilter(service_filter)
    root.addHandler(stream)

    if log_dir:
        Path(log_dir).mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(
            Path(log_dir) / f"{service}.log",
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        file_handler.addFilter(service_filter)
        root.addHandler(file_handler)

    log = logging.getLogger(__name__)
    token, host = _logtail_config()
    logtail_on = False
    global _logtail_status, _logtail_message

    if token:
        try:
            tail = _DiagnosticLogtailHandler(
                source_token=token,
                host=host or "https://in.logs.betterstack.com",
                service=service,
            )
            tail.setFormatter(fmt)
            tail.addFilter(service_filter)
            root.addHandler(tail)
            logtail_on = True
            _logtail_status = "ok"
            _logtail_message = host or "in.logs.betterstack.com"
            log.info("Logtail подключён (service=%s)", service)
        except Exception as exc:
            _logtail_status = "error"
            _logtail_message = str(exc)
            log.warning("Logtail не подключён: %s", exc)
    else:
        _logtail_status = "disabled"
        _logtail_message = "LOGTAIL_SOURCE_TOKEN не задан"

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return logtail_on

import logging
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (compatible; UserQuestionsBot/1.0; +https://example.com/bot)"
)

REMOVED_TAGS = ("script", "style", "noscript", "svg")


class PageFetchError(Exception):
    pass


@dataclass(frozen=True)
class FetchResult:
    html: str
    status_code: int
    final_url: str
    html_bytes: int
    encoding: str
    content_type: str
    elapsed_ms: int


@retry(
    retry=retry_if_exception_type((requests.RequestException, PageFetchError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
def fetch_html(url: str, timeout: int) -> FetchResult:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    }
    logger.info("Загрузка страницы: %s", url)
    response = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
    if response.status_code >= 400:
        raise PageFetchError(
            f"HTTP {response.status_code}: не удалось загрузить страницу"
        )
    response.encoding = response.apparent_encoding or response.encoding
    elapsed_ms = int(response.elapsed.total_seconds() * 1000)
    return FetchResult(
        html=response.text,
        status_code=response.status_code,
        final_url=response.url,
        html_bytes=len(response.content),
        encoding=response.encoding or "unknown",
        content_type=response.headers.get("Content-Type", "unknown"),
        elapsed_ms=elapsed_ms,
    )


def extract_page_text(html: str, url: str) -> dict[str, str | int]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(REMOVED_TAGS):
        tag.decompose()

    title = soup.title.get_text(strip=True) if soup.title else ""
    meta_desc = ""
    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        meta_desc = meta["content"].strip()

    body_text = soup.get_text(separator="\n", strip=True)
    lines = [line for line in body_text.splitlines() if line.strip()]
    body_text = "\n".join(lines)

    parts = [f"URL: {url}"]
    if title:
        parts.append(f"Title: {title}")
    if meta_desc:
        parts.append(f"Meta description: {meta_desc}")
    parts.append("")
    parts.append(body_text)

    text = "\n".join(parts)

    logger.info("Текст извлечён: %s символов", len(text))
    return {
        "url": url,
        "title": title,
        "meta": meta_desc,
        "text": text,
        "chars": len(text),
        "preview": text[:800],
        "html_bytes": len(html.encode("utf-8", errors="replace")),
        "lines_count": len(lines),
        "removed_tags": ", ".join(REMOVED_TAGS),
    }

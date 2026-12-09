"""지정 RSS/Atom 엔드포인트의 단일 Scrapy 배치. 기사 링크는 따라가지 않는다."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

USER_AGENT = "NexusFeedCollector/1.0"
MAX_BYTES = 4 * 1024 * 1024
MAX_ENDPOINTS = 80
MAX_RETRIES = 2
RETRY_STATUSES = {500, 502, 503, 504}
_BATCH_STARTED = False


@dataclass(frozen=True)
class FeedResult:
    url: str
    status: str
    body: bytes = b""
    detail: str = ""
    retrieved_at: str = ""


def validate_url(url: str, resolve: bool = True) -> str:
    """자격증명·비공개 주소를 거부하고 정규 호스트를 반환한다."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("[오류] RSS 주소는 자격증명 없는 공개 HTTPS여야 합니다.")
    if parsed.port not in (None, 443):
        raise ValueError("[오류] RSS 비표준 포트는 허용하지 않습니다.")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith((".local", ".internal")):
        raise ValueError("[오류] RSS 비공개 호스트는 허용하지 않습니다.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal and not literal.is_global:
        raise ValueError("[오류] RSS 비공개 IP는 허용하지 않습니다.")
    if resolve:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443)}
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise ValueError("[오류] RSS 호스트가 비공개 IP로 해석됩니다.")
    return host


def validate_feed(body: bytes) -> None:
    """빈 정상 피드와 HTML/손상 XML을 구분한다."""
    if not body or len(body) > MAX_BYTES or b"<!DOCTYPE" in body.upper():
        raise ValueError("[오류] RSS 크기 또는 XML 선언이 허용 범위를 벗어났습니다.")
    root = ElementTree.fromstring(body)
    if root.tag not in {"rss", "{http://www.w3.org/2005/Atom}feed"}:
        raise ValueError("[오류] RSS/Atom 원문이 아닙니다.")


def fetch_feeds(urls: list[str]) -> dict[str, FeedResult]:
    """한 프로세스에서 한 번 실행한다. n8n 작업별 별도 Python 프로세스를 사용한다."""
    global _BATCH_STARTED
    unique = list(dict.fromkeys(urls))
    if len(unique) > MAX_ENDPOINTS:
        raise ValueError("[오류] RSS 배치 엔드포인트 상한을 초과했습니다.")
    if _BATCH_STARTED:
        raise RuntimeError("[오류] Scrapy RSS 배치는 프로세스당 한 번만 실행할 수 있습니다.")
    try:
        import scrapy
        from scrapy.crawler import CrawlerProcess
        from scrapy.exceptions import IgnoreRequest
    except ImportError as exc:
        raise RuntimeError("[오류] Docker 이미지에 고정 버전 Scrapy 설치가 필요합니다.") from exc

    results: dict[str, FeedResult] = {}
    by_host: dict[str, list[str]] = {}
    for url in unique:
        try:
            host = validate_url(url)
            by_host.setdefault(host, []).append(url)
        except (ValueError, OSError) as exc:
            results[url] = FeedResult(url, "blocked", detail=str(exc))

    class FeedBoundary:
        def process_request(self, request: object, spider: object) -> None:
            # 리디렉트는 전부 중단한다. DNS 사전검사는 네트워크 egress 정책을 대체하지 않는다.
            try:
                host = validate_url(request.url)
            except (ValueError, OSError) as exc:
                raise IgnoreRequest(str(exc)) from exc
            if host not in by_host:
                raise IgnoreRequest("[오류] 미등록 RSS 호스트입니다.")

        async def process_response(self, request: object, response: object,
                                   spider: object) -> object:
            count = request.meta.get("feed_retries", 0)
            if response.status in RETRY_STATUSES and count < MAX_RETRIES:
                await asyncio.sleep(2 ** (count + 1))
                retry = request.copy()
                retry.meta["feed_retries"] = count + 1
                retry.dont_filter = True
                return retry
            # 401/403/429/3xx는 재시도하거나 다른 도구로 우회하지 않는다.
            return response

    class FeedSpider(scrapy.Spider):
        name = "nexus_registered_feeds"

        async def start(self):
            for host in by_host:
                yield scrapy.Request(
                    f"https://{host}/robots.txt", callback=self.robots,
                    errback=self.failed, meta={"feed_host": host, "handle_httpstatus_all": True},
                )

        def robots(self, response):
            host = response.meta["feed_host"]
            if response.status == 404:
                parser = None
            elif response.status == 200:
                parser = RobotFileParser(response.url)
                parser.parse(response.text.splitlines())
            else:
                for url in by_host[host]:
                    results[url] = FeedResult(url, "blocked", detail="robots 확인 실패")
                return
            for url in by_host[host]:
                if parser is not None and not parser.can_fetch(USER_AGENT, url):
                    results[url] = FeedResult(url, "blocked", detail="robots 거부")
                    continue
                yield scrapy.Request(
                    url, callback=self.feed, errback=self.failed,
                    meta={"feed_url": url, "handle_httpstatus_all": True},
                )

        def feed(self, response):
            url = response.meta["feed_url"]
            stamp = datetime.now(timezone.utc).isoformat()
            if response.status != 200:
                status = "blocked" if response.status in {401, 403} else "failed"
                results[url] = FeedResult(url, status, detail=f"HTTP {response.status}",
                                          retrieved_at=stamp)
                return
            try:
                validate_feed(response.body)
            except (ValueError, ElementTree.ParseError) as exc:
                results[url] = FeedResult(url, "failed", detail=str(exc), retrieved_at=stamp)
                return
            results[url] = FeedResult(url, "succeeded", response.body, retrieved_at=stamp)

        def failed(self, failure):
            request = failure.request
            targets = ([request.meta["feed_url"]] if "feed_url" in request.meta
                       else by_host[request.meta["feed_host"]])
            error_message = failure.getErrorMessage() if hasattr(failure, "getErrorMessage") else str(failure)
            for url in targets:
                results[url] = FeedResult(
                    url, "failed", detail=f"{failure.type.__name__}: {error_message}"[:500],
                    retrieved_at=datetime.now(timezone.utc).isoformat(),
                )

    _BATCH_STARTED = True
    process = CrawlerProcess(settings={
        "USER_AGENT": USER_AGENT,
        "LOG_ENABLED": False,
        "ROBOTSTXT_OBEY": False,  # 위 robots()가 실패 시 닫히는 판정을 수행한다.
        "REDIRECT_ENABLED": False,
        "METAREFRESH_ENABLED": False,
        "RETRY_ENABLED": False,
        "HTTPERROR_ALLOW_ALL": True,
        "COOKIES_ENABLED": False,
        "DOWNLOAD_TIMEOUT": 30,
        "DOWNLOAD_MAXSIZE": MAX_BYTES,
        "CONCURRENT_REQUESTS": 4,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY": 1,
        "DOWNLOADER_MIDDLEWARES": {FeedBoundary: 50},
    })
    process.crawl(FeedSpider)
    process.start(install_signal_handlers=False)
    for url in unique:
        results.setdefault(url, FeedResult(url, "failed", detail="응답 기록 없음"))
    return results


"""자격증명·네트워크 없이 RSS 경계와 파서를 검증한다."""
import ast
import __future__
import asyncio
import copy
from datetime import date, datetime
import importlib.util
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.pipeline.connectors import rss_transport as transport

RSS = b'<rss version="2.0"><channel><item><title>soybean oil</title><link>https://feed.example/a</link><pubDate>Wed, 18 Nov 2026 12:00:00 GMT</pubDate></item></channel></rss>'


class Request:
    def __init__(self, url, callback=None, errback=None, meta=None):
        self.url, self.callback, self.errback = url, callback, errback
        self.meta, self.dont_filter = meta or {}, False

    def copy(self):
        return copy.copy(self)


class FakeProcess:
    routes = {}
    captured = []

    def __init__(self, settings):
        self.settings = settings

    def crawl(self, spider):
        self.spider = spider()

    def start(self, **kwargs):
        boundary = next(iter(self.settings["DOWNLOADER_MIDDLEWARES"]))()
        async def initial_requests():
            return [request async for request in self.spider.start()]
        queue = asyncio.run(initial_requests())
        while queue:
            req = queue.pop(0)
            self.captured.append(req.url)
            try:
                boundary.process_request(req, self.spider)
            except Exception as exc:
                failure = types.SimpleNamespace(request=req, type=type(exc))
                req.errback(failure)
                continue
            status, body = self.routes.get(req.url, (200, RSS))
            response = types.SimpleNamespace(
                url=req.url, meta=req.meta, status=status, body=body,
                text=body.decode("utf-8"),
            )
            response = asyncio.run(boundary.process_response(req, response, self.spider))
            if isinstance(response, Request):
                queue.append(response)
                continue
            returned = req.callback(response)
            if returned:
                queue.extend(returned)


def fake_scrapy():
    scrapy = types.ModuleType("scrapy")
    scrapy.Spider, scrapy.Request = type("Spider", (), {}), Request
    crawler = types.ModuleType("scrapy.crawler")
    crawler.CrawlerProcess = FakeProcess
    exceptions = types.ModuleType("scrapy.exceptions")
    exceptions.IgnoreRequest = type("IgnoreRequest", (Exception,), {})
    return {"scrapy": scrapy, "scrapy.crawler": crawler, "scrapy.exceptions": exceptions}


def stamp(value):
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(value)


def parser():
    tree = ast.parse((ROOT / "scripts/daily_unstructured_digest.py").read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name in {"_clean_desc", "_items_from_rss"}]
    env = {"pd": types.SimpleNamespace(Timestamp=stamp, isna=lambda value: value is None), "date": date,
           "DESC_CHARS": 400, "_TAG_RE": re.compile(r"<[^>]+>"), "re": re}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "parser", "exec",
                 flags=__future__.annotations.compiler_flag), env)
    return env["_items_from_rss"]


class FeedTests(unittest.TestCase):
    def setUp(self):
        transport._BATCH_STARTED = False
        FakeProcess.routes = {"https://feed.example/robots.txt": (200, b"User-agent: *\nAllow: /")}
        FakeProcess.captured = []

    def batch(self, body=RSS, status=200):
        FakeProcess.routes["https://feed.example/rss"] = status, body
        with patch.dict(sys.modules, fake_scrapy()), patch.object(
            transport.socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("8.8.8.8", 443))]
        ), patch.object(transport.asyncio, "sleep", new=self.no_sleep):
            return transport.fetch_feeds(["https://feed.example/rss"])

    async def no_sleep(self, seconds):
        pass

    def test_valid_empty_and_invalid_xml(self):
        for body in [RSS, b"<rss><channel/></rss>", b'<feed xmlns="http://www.w3.org/2005/Atom"/>']:
            transport.validate_feed(body)
        for body in [b"", b"<html/>", b"<rss>", b'<!DOCTYPE rss><rss/>',
                     b'<RDF xmlns="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/>',
                     b"x" * (transport.MAX_BYTES + 1)]:
            with self.subTest(body=body[:30]), self.assertRaises(Exception):
                transport.validate_feed(body)

    def test_private_and_credential_urls(self):
        for url in ["http://feed.example/rss", "https://u:p@feed.example/rss",
                    "https://127.0.0.1/rss", "https://localhost/rss",
                    "https://a.internal/rss", "https://feed.example:444/rss"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                transport.validate_url(url, resolve=False)
        with patch.object(transport.socket, "getaddrinfo", return_value=[
            (0, 0, 0, "", ("10.0.0.1", 443))
        ]), self.assertRaises(ValueError):
            transport.validate_url("https://feed.example/rss")

    def test_success_retains_exact_bytes_and_utc(self):
        result = self.batch()["https://feed.example/rss"]
        self.assertEqual(result.body, RSS)
        self.assertEqual(result.status, "succeeded")
        self.assertTrue(result.retrieved_at.endswith("+00:00"))

    def test_access_denials_and_redirects_are_not_retried(self):
        for status in [301, 302, 401, 403, 429]:
            self.setUp()
            result = self.batch(status=status)["https://feed.example/rss"]
            self.assertNotEqual(result.status, "succeeded")
            self.assertEqual(FakeProcess.captured.count("https://feed.example/rss"), 1)

    def test_robots_denial_and_failure_close(self):
        for status, body in [(200, b"User-agent: *\nDisallow: /"), (403, b"denied")]:
            self.setUp()
            FakeProcess.routes["https://feed.example/robots.txt"] = status, body
            result = self.batch()["https://feed.example/rss"]
            self.assertEqual(result.status, "blocked")
            self.assertNotIn("https://feed.example/rss", FakeProcess.captured)

    def test_robots_absence_and_malformed_feed(self):
        FakeProcess.routes["https://feed.example/robots.txt"] = 404, b""
        self.assertEqual(self.batch(body=b"<html/>")["https://feed.example/rss"].status, "failed")

    def test_transient_retry_is_bounded(self):
        self.assertEqual(self.batch(status=503)["https://feed.example/rss"].status, "failed")
        self.assertEqual(FakeProcess.captured.count("https://feed.example/rss"), 3)

    def test_repeat_process_and_batch_cap(self):
        self.batch()
        with self.assertRaises(RuntimeError):
            transport.fetch_feeds([])
        transport._BATCH_STARTED = False
        with self.assertRaises(ValueError):
            transport.fetch_feeds([f"https://feed.example/{i}" for i in range(81)])

    def test_missing_and_bad_publications_quarantined(self):
        parse = parser()
        self.assertEqual(len(parse(RSS)), 1)
        for date_markup in [b"", b"<pubDate>bad date</pubDate>", b"<pubDate>NaT</pubDate>"]:
            body = re.sub(b"<pubDate>.*?</pubDate>", date_markup, RSS)
            self.assertEqual(parse(body), [])

    def test_atom_alternate_and_original_timestamp(self):
        body = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>soy</title><link rel="self" href="https://feed.example/api"/><link rel="alternate" type="text/html" href="https://feed.example/article"/><updated>2026-11-18T12:00:00+00:00</updated></entry></feed>'
        item = parser()(body)[0]
        self.assertEqual(item["link"], "https://feed.example/article")
        self.assertEqual(item["release_time_original"], "2026-11-18T12:00:00+00:00")

    def test_legacy_scrapling_is_inactive(self):
        script = (ROOT / "scripts/daily_unstructured_digest.py").read_text(encoding="utf-8")
        self.assertNotIn("import scrapling_connector", script)
        self.assertNotIn("r = httpx.get(entry", script)


if __name__ == "__main__":
    unittest.main()


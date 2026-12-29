#!/usr/bin/env python3
"""Health check for all RSS/Atom feeds listed in catalog.json."""

from __future__ import annotations

import concurrent.futures
import datetime
import gzip
import json
import pathlib
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "catalog.json"
REPORT_PATH = ROOT / "feed_failures.md"

TIMEOUT_SECONDS = 15
MAX_WORKERS = 16
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 2
TRANSIENT_HTTP_STATUSES = {429, 500, 502, 503, 504}
HEADERS = {
    "User-Agent": "GrundnormDailyFeedCheck/1.0 (+https://github.com/vilniusdroid/grundnorm-catalog)",
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
    "Accept-Encoding": "gzip, deflate",
}

VALID_ROOT_TAGS = {"rss", "feed", "rdf"}


@dataclass
class CheckResult:
    source_id: str
    name: str
    source_type: str
    feed_url: str
    site_url: str
    ok: bool
    status: int | None
    root_tag: str | None
    item_count: int
    error: str | None


def strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


def decode_body(raw: bytes, encoding_header: str | None) -> bytes:
    enc = (encoding_header or "").lower().strip()
    if enc == "gzip":
        return gzip.decompress(raw)
    if enc == "deflate":
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


def check_feed(source: dict) -> CheckResult:
    source_id = source["id"]
    name = source["name"]
    source_type = source.get("type", "unknown")
    feed_url = source["feedUrl"]
    site_url = source.get("siteUrl", "")

    status: int | None = None
    raw: bytes | None = None
    last_error: str | None = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        req = urllib.request.Request(feed_url, headers=HEADERS, method="GET")
        status = None
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                status = getattr(resp, "status", None) or resp.getcode()
                if status is None or status >= 400:
                    last_error = f"HTTP {status}"
                    if status in TRANSIENT_HTTP_STATUSES and attempt < MAX_ATTEMPTS:
                        time.sleep(RETRY_DELAY_SECONDS)
                        continue
                    return CheckResult(
                        source_id, name, source_type, feed_url, site_url,
                        False, status, None, 0, last_error,
                    )
                raw = decode_body(resp.read(), resp.headers.get("Content-Encoding"))
                last_error = None
                break
        except urllib.error.HTTPError as exc:
            status = exc.code
            last_error = f"HTTP {exc.code} {exc.reason}"
            if exc.code in TRANSIENT_HTTP_STATUSES and attempt < MAX_ATTEMPTS:
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            return CheckResult(
                source_id, name, source_type, feed_url, site_url,
                False, exc.code, None, 0, last_error,
            )
        except urllib.error.URLError as exc:
            last_error = f"URL error: {exc.reason}"
            if attempt < MAX_ATTEMPTS:
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            return CheckResult(
                source_id, name, source_type, feed_url, site_url,
                False, None, None, 0, last_error,
            )
        except TimeoutError:
            last_error = f"Timeout after {TIMEOUT_SECONDS}s"
            if attempt < MAX_ATTEMPTS:
                time.sleep(RETRY_DELAY_SECONDS)
                continue
            return CheckResult(
                source_id, name, source_type, feed_url, site_url,
                False, None, None, 0, last_error,
            )
        except Exception as exc:  # noqa: BLE001
            return CheckResult(
                source_id, name, source_type, feed_url, site_url,
                False, status, None, 0, f"{type(exc).__name__}: {exc}",
            )

    assert raw is not None

    cleaned = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        preview = cleaned[:120].decode("utf-8", errors="replace").replace("\n", " ")
        return CheckResult(
            source_id, name, source_type, feed_url, site_url,
            False, status, None, 0, f"Invalid XML ({exc}); preview: {preview!r}",
        )

    root_tag = strip_ns(root.tag)
    if root_tag not in VALID_ROOT_TAGS:
        return CheckResult(
            source_id, name, source_type, feed_url, site_url,
            False, status, root_tag, 0, f"Unexpected XML root tag <{root_tag}>",
        )

    item_count = sum(1 for el in root.iter() if strip_ns(el.tag) in {"item", "entry"})
    return CheckResult(
        source_id, name, source_type, feed_url, site_url,
        True, status, root_tag, item_count, None,
    )


def write_report(results: list[CheckResult], failures: list[CheckResult]) -> None:
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# Grundnorm Daily Feed Health Check",
        "",
        f"- **Checked at:** {now}",
        f"- **Total feeds:** {len(results)}",
        f"- **Passing:** {len(results) - len(failures)}",
        f"- **Failing:** {len(failures)}",
        "",
    ]

    if not failures:
        lines.append("All feeds passed HTTP and RSS/Atom XML validation.")
    else:
        lines.extend([
            "## Failing Feeds",
            "",
            "| ID | Name | Type | Status | Error | Feed URL | Site URL |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for f in failures:
            err = (f.error or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")
            status_str = str(f.status) if f.status is not None else "—"
            lines.append(
                f"| `{f.source_id}` | {f.name} | {f.source_type} | {status_str} | {err} | {f.feed_url} | {f.site_url} |"
            )

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    sources = catalog.get("sources", [])
    if not sources:
        print("No sources found in catalog.json", file=sys.stderr)
        return 1

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        results = list(executor.map(check_feed, sources))

    failures = [r for r in results if not r.ok]
    write_report(results, failures)

    articles_ok = sum(1 for r in results if r.ok and r.source_type == "article")
    podcasts_ok = sum(1 for r in results if r.ok and r.source_type == "podcast")
    print(f"Checked {len(results)} feeds: {len(results) - len(failures)} passed ({articles_ok} articles, {podcasts_ok} podcasts), {len(failures)} failed.")

    if failures:
        print("\nFailures:")
        for f in failures:
            print(f"  - [{f.source_id}] {f.name}: {f.error} ({f.feed_url})")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

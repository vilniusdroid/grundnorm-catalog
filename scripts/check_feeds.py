#!/usr/bin/env python3
"""Health check for all RSS/Atom feeds listed in catalog.json, with optional --audit-reader mode."""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime
import gzip
import html
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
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
READER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,de;q=0.8,lt;q=0.7,ru;q=0.6",
    "Accept-Encoding": "gzip, deflate",
}

VALID_ROOT_TAGS = {"rss", "feed", "rdf"}

# Hard full-page consent/PUR/bot-wall patterns (even if page has boilerplate text)
HARD_WALL_PATTERNS = [
    "golem pur",
    "mit werbung weiterlesen",
    "pur-abo",
    "pur abo",
    "contentpass",
    "the script could not be loaded",
    "checking your browser",
    "verify you are human",
    "cf-browser-verification",
    "attention required! | cloudflare",
    "enable javascript and cookies to continue",
    "just a moment...",
    "ddos-guard",
    "captcha-delivery",
    "geo.captcha-delivery.com",
    "access to this page has been denied",
    "wir verwenden cookies und ähnliche technologien, um",
    "akzeptieren und weiter",
    "zustimmung erforderlich",
    "datenschutzeinstellungen",
]

# Soft wall patterns (indicate a wall when extracted article body text is short)
SOFT_WALL_PATTERNS = [
    "accept cookies",
    "privacy center",
    "enable javascript",
    "please enable js",
    "javascript is disabled",
    "javascript must be enabled",
    "cookies must be enabled",
    "cloudflare",
    "captcha",
    "subscribe to continue",
    "consent",
    "cmp.",
    "werbefrei",
    "akzeptieren",
]

WALL_TITLE_PATTERNS = [
    "just a moment",
    "attention required",
    "access denied",
    "privacy center",
    "datenschutzeinstellungen",
    "zustimmung",
    "consent",
    "captcha",
    "robot",
    "403 forbidden",
    "pur-abo",
    "golem.de: it-news für profis",
]

WALL_URL_PATTERNS = [
    "consent.",
    "cmp.",
    "/consent",
    "/pur",
    "zustimmung",
    "privacy-gate",
    "cookie-wall",
    "captcha",
]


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
    sample_article_url: str | None = None


@dataclass
class ReaderAuditResult:
    source_id: str
    name: str
    article_url: str
    flagged: bool
    status: int | None
    final_url: str
    title: str
    body_chars: int
    reason: str
    already_marked: bool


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


def extract_first_article_url(root: ET.Element) -> str | None:
    for el in root.iter():
        if strip_ns(el.tag) in {"item", "entry"}:
            # RSS <link>text</link> or Atom <link href="..." rel="alternate"/>
            fallback_href: str | None = None
            for ch in el:
                if strip_ns(ch.tag) == "link":
                    href = (ch.attrib.get("href") or "").strip()
                    rel = (ch.attrib.get("rel") or "alternate").strip().lower()
                    if href and href.startswith(("http://", "https://")):
                        if rel == "alternate":
                            return href
                        if fallback_href is None:
                            fallback_href = href
                    txt = (ch.text or "").strip()
                    if txt and txt.startswith(("http://", "https://")):
                        return txt
            if fallback_href:
                return fallback_href
    return None


def check_feed(source: dict) -> CheckResult:
    source_id = source["id"]
    name = source["name"]
    source_type = source.get("type", "unknown")
    feed_url = source["feedUrl"]
    site_url = source.get("siteUrl", "")

    status: int | None = None
    raw: bytes | None = None
    final_url: str = feed_url
    last_error: str | None = None

    for attempt in range(1, MAX_ATTEMPTS + 1):
        req = urllib.request.Request(feed_url, headers=HEADERS, method="GET")
        status = None
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                status = getattr(resp, "status", None) or resp.getcode()
                final_url = resp.geturl()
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

    if final_url.startswith("http://"):
        return CheckResult(
            source_id, name, source_type, feed_url, site_url,
            False, status, None, 0, f"Cleartext HTTP redirect blocked on Android: {final_url}",
        )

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
    if item_count == 0:
        return CheckResult(
            source_id, name, source_type, feed_url, site_url,
            False, status, root_tag, 0, "Feed parsed 0 items/entries",
        )

    sample_url = extract_first_article_url(root) if source_type == "article" else None
    return CheckResult(
        source_id, name, source_type, feed_url, site_url,
        True, status, root_tag, item_count, None, sample_url,
    )


def audit_reader_article(source: dict, article_url: str | None) -> ReaderAuditResult:
    source_id = source["id"]
    name = source["name"]
    already_marked = bool(source.get("openInBrowserOnly", False))

    if not article_url:
        return ReaderAuditResult(
            source_id, name, "", True, None, "", "", 0, "No article URL in feed", already_marked
        )

    parts = urllib.parse.urlsplit(article_url)
    safe_url = urllib.parse.urlunsplit((
        parts.scheme,
        parts.netloc,
        urllib.parse.quote(parts.path, safe="/:@!$&'()*+,;=-._~%"),
        urllib.parse.quote(parts.query, safe="=&:@!$'()*+,;/-._~%"),
        "",
    ))
    req = urllib.request.Request(safe_url, headers=READER_HEADERS, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            final_url = resp.geturl()
            raw = decode_body(resp.read(), resp.headers.get("Content-Encoding"))
    except urllib.error.HTTPError as exc:
        return ReaderAuditResult(
            source_id, name, article_url, True, exc.code, article_url, "", 0,
            f"HTTP {exc.code} {exc.reason}", already_marked
        )
    except Exception as exc:  # noqa: BLE001
        return ReaderAuditResult(
            source_id, name, article_url, True, None, article_url, "", 0,
            f"{type(exc).__name__}: {exc}", already_marked
        )

    text = raw.decode("utf-8", errors="replace")
    lower = text.lower()

    title_m = re.search(r"<title[^>]*>(.*?)</title>", text, re.I | re.S)
    title = html.unescape(re.sub(r"\s+", " ", title_m.group(1)).strip()) if title_m else ""
    title_l = title.lower()

    # Strip script/style/noscript/svg/nav/footer/header to estimate readable <p> text
    cleaned_html = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", text, flags=re.I | re.S)
    paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", cleaned_html, flags=re.I | re.S)
    p_texts = []
    for p in paragraphs:
        pt = html.unescape(re.sub(r"<[^>]+>", " ", p))
        pt = re.sub(r"\s+", " ", pt).strip()
        if len(pt) >= 40:
            p_texts.append(pt)
    body_text = " ".join(p_texts)
    body_chars = len(body_text)
    body_l = body_text.lower()

    reasons: list[str] = []

    if any(pat in final_url.lower() for pat in WALL_URL_PATTERNS):
        reasons.append(f"consent redirect ({final_url})")

    for pat in WALL_TITLE_PATTERNS:
        if pat in title_l:
            reasons.append(f"wall title '{pat}'")
            break

    # Check hard patterns when page is not already a full long-form article
    if body_chars < 2200:
        for pat in HARD_WALL_PATTERNS:
            if pat in body_l or (pat in lower and body_chars < 1200):
                reasons.append(f"hard wall '{pat}'")
                break

    # Check soft patterns when readable paragraph text is very short (< 450 chars)
    if body_chars < 450:
        matched_soft = [pat for pat in SOFT_WALL_PATTERNS if pat in lower]
        if matched_soft:
            reasons.append(f"low body ({body_chars} chars) + '{matched_soft[0]}'")
        elif body_chars < 180:
            reasons.append(f"empty/JS-only body ({body_chars} chars)")

    flagged = len(reasons) > 0
    reason_str = "; ".join(reasons) if reasons else "OK"
    return ReaderAuditResult(
        source_id, name, article_url, flagged, status, final_url, title[:60], body_chars, reason_str, already_marked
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
    parser = argparse.ArgumentParser(description="Validate catalog.json feeds and optionally audit Clean Reader walls.")
    parser.add_argument(
        "--audit-reader",
        action="store_true",
        help="Fetch 1 recent article from each FREE + EXCERPT_ONLY source to detect cookie/consent/bot walls.",
    )
    args = parser.parse_args()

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

    if args.audit_reader:
        sample_by_id = {r.source_id: r.sample_article_url for r in results}
        candidates = [
            s for s in sources
            if s.get("type") == "article"
            and s.get("accessType") == "FREE"
            and s.get("rssDeliveryMode") == "EXCERPT_ONLY"
        ]
        print(f"\nAuditing Clean Reader fetch on {len(candidates)} FREE + EXCERPT_ONLY sources...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as executor:
            audit_results = list(executor.map(
                lambda s: audit_reader_article(s, sample_by_id.get(s["id"])),
                candidates,
            ))

        flagged = [a for a in audit_results if a.flagged]
        clean = [a for a in audit_results if not a.flagged]
        print(f"Reader audit complete: {len(clean)} clean, {len(flagged)} flagged (cookie/consent/JS/bot wall).")
        print("\n=== FLAGGED FOR openInBrowserOnly: true ===")
        for a in flagged:
            mark = "[MARKED]" if a.already_marked else "[NEW]   "
            print(f"  {mark} [{a.source_id:30s}] {a.name:36s} | status={str(a.status):4s} body={a.body_chars:5d} | {a.reason} | title={a.title!r}")
        print("\n=== CLEAN READABLE (lowest body_chars first) ===")
        for a in sorted(clean, key=lambda x: x.body_chars)[:20]:
            print(f"  [CLEAN]  [{a.source_id:30s}] {a.name:36s} | status={str(a.status):4s} body={a.body_chars:5d} | title={a.title!r}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

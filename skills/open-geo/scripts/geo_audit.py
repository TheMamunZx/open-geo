#!/usr/bin/env python3
"""Deterministic Generative Engine Optimization (GEO) audit engine.

Evaluates a website across five deterministic pillars using only the Python 3
standard library:
  1. AI Crawler Access (/robots.txt)
  2. AI Discovery Files (/llms.txt, /llms-full.txt, /sitemap.xml)
  3. HTML & SSR Readability (homepage + sampled internal pages)
  4. JSON-LD Schema Audit
  5. Deterministic GEO Score (0-100) + Prioritized Findings
"""

from __future__ import annotations

import argparse
import gzip
import html
from html.parser import HTMLParser
import http.client
import json
import re
import ssl
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


USER_AGENT = (
    "Mozilla/5.0 (compatible; OpenGeoAudit/1.0; +https://github.com/TheMamunZx/open-geo)"
)
MAX_BODY_BYTES = 5 * 1024 * 1024  # 5 MB safety cap
MAX_CHILD_SITEMAPS = 5

AI_BOTS = [
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Claude-Web",
    "PerplexityBot",
    "Google-Extended",
    "Googlebot",
    "Applebot-Extended",
    "CCBot",
]

CORE_SEARCH_BOTS = [
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "PerplexityBot",
    "Google-Extended",
    "Googlebot",
]

SPA_ROOT_IDS = {"root", "app", "__next", "__nuxt", "svelte", "app-root"}

QUESTION_HEADING_RE = re.compile(
    r"^(?:what|why|how|when|where|who|whom|whose|which|can|could|do|does|did|is|are|was|were|should|will|would)\b",
    re.IGNORECASE,
)

# UI-chrome tags whose text is boilerplate rather than primary page content.
CHROME_TAGS = {"nav", "header", "footer", "aside", "form", "dialog"}
# Lead paragraph thresholds.
LEAD_PARAGRAPH_MIN_WORDS = 15       # substantive paragraph floor
ANSWER_FIRST_MIN_WORDS = 30         # concise answer block floor
ANSWER_FIRST_MAX_WORDS = 80         # concise answer block ceiling
LEAD_PREVIEW_CHARS = 160

# Quantitative / citation signals scanned inside primary content only.
STATS_RE = re.compile(
    r"""(?ix)
    \d+(?:\.\d+)?%                          # percentage (42%)
    | [\$€£¥₹]\s*\d+(?:[.,]\d+)?             # currency ($1,200 / \u20ac50)
    | \d+(?:\.\d+)?\s*[kmb]\b                # scale (1.5M, 3k, 2B)
    | \d+(?:\.\d+)?\s*x\b                    # multiplier (3x, 10x)
    | \b(?:19|20)\d{2}\b                     # year with context (19xx / 20xx)
    | [<>]=?\s*\d+(?:\.\d+)?                 # numeric comparison (>= 50)
    | \d+(?:\.\d+)?\s*[<>]=?                 # numeric comparison (50 >)
    | (?:over|under|above|below|more than|less than|greater than|fewer than)
      \s+\d+(?:\.\d+)?                       # worded comparison (more than 50)
    | (?:at least|at most|no less than|no more than|exceeds|surpasses)
      \s+\d+(?:\.\d+)?                       # bounded comparison
    """,
)

# High-trust outbound domains used for authority-outbound-link signals.
AUTHORITY_SUFFIXES = (".gov", ".edu")
AUTHORITY_DOMAINS = {
    "wikipedia.org",
    "wikidata.org",
    "arxiv.org",
    "doi.org",
    "github.com",
    "w3.org",
    "ietf.org",
    "developer.mozilla.org",
}

ARTICLE_TYPES = {
    "Article",
    "BlogPosting",
    "NewsArticle",
    "TechArticle",
    "ScholarlyArticle",
    "Report",
}

PRODUCT_TYPES = {
    "Product",
    "SoftwareApplication",
    "WebApplication",
    "MobileApplication",
}


def normalize_url(raw_url: str) -> str:
    """Normalize a URL, defaulting to https:// and ensuring a non-empty path."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("URL cannot be empty.")
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", cleaned):
        cleaned = f"https://{cleaned}"
    parts = urllib.parse.urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {scheme}")
    if not parts.netloc:
        raise ValueError(f"Invalid URL (missing host): {raw_url}")
    netloc = parts.netloc.lower()
    path = parts.path or "/"
    return urllib.parse.urlunsplit((scheme, netloc, path, parts.query, ""))


def get_origin(url: str) -> str:
    """Return scheme://netloc origin for a URL."""
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def normalize_host(netloc: str) -> str:
    """Normalize hostname for internal-link comparison (strip port and leading www.)."""
    host = netloc.split("@")[-1].split(":")[0].lower()
    if host.startswith("www."):
        return host[4:]
    return host


def is_same_site(url_a: str, url_b: str) -> bool:
    """Return True if both URLs belong to the same site host (ignoring www.)."""
    host_a = normalize_host(urllib.parse.urlsplit(url_a).netloc)
    host_b = normalize_host(urllib.parse.urlsplit(url_b).netloc)
    return bool(host_a) and host_a == host_b


def decode_body(raw_bytes: bytes, content_type: str, content_encoding: str) -> str:
    """Decompress optional gzip stream and decode bytes into text."""
    data = raw_bytes
    if "gzip" in content_encoding.lower() or raw_bytes[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(raw_bytes)
        except OSError:
            data = raw_bytes

    charset = "utf-8"
    match = re.search(r"charset=([^\s;\"']+)", content_type, re.IGNORECASE)
    if match:
        charset = match.group(1).strip()
    try:
        return data.decode(charset, errors="replace")
    except LookupError:
        return data.decode("utf-8", errors="replace")


# Transient HTTP status codes that warrant an automatic retry.
TRANSIENT_STATUSES = {502, 503, 504}
# Transient network exceptions that warrant an automatic retry.
# ConnectionResetError is a subclass of OSError and is covered here too.
TRANSIENT_EXCEPTIONS = (
    urllib.error.URLError,
    TimeoutError,
    http.client.HTTPException,
    ssl.SSLError,
    OSError,
)


def _fetch_once(url: str, timeout: float, accept: str = "*/*") -> tuple[dict[str, Any], bool]:
    """Perform a single HTTP fetch attempt.

    Returns (result, should_retry). should_retry is True only for transient
    failures (SSL/URL/timeout errors, or HTTP 502/503/504).
    """
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Encoding": "gzip",
        "Connection": "close",
    }
    req = urllib.request.Request(url, headers=headers, method="GET")
    ctx = ssl.create_default_context()

    result: dict[str, Any] = {
        "requested_url": url,
        "final_url": url,
        "status": None,
        "ok": False,
        "content_type": "",
        "headers": {},
        "size_bytes": 0,
        "text": "",
        "error": None,
    }

    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read(MAX_BODY_BYTES + 1)
            truncated = len(raw) > MAX_BODY_BYTES
            if truncated:
                raw = raw[:MAX_BODY_BYTES]
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            ctype = resp_headers.get("content-type", "")
            cenc = resp_headers.get("content-encoding", "")
            text = decode_body(raw, ctype, cenc)
            result.update(
                {
                    "final_url": resp.geturl(),
                    "status": getattr(resp, "status", resp.getcode()),
                    "ok": 200 <= (getattr(resp, "status", 200) or 200) < 300,
                    "content_type": ctype,
                    "headers": resp_headers,
                    "size_bytes": len(raw),
                    "text": text,
                    "truncated": truncated,
                }
            )
        return result, False
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        ctype = resp_headers.get("content-type", "")
        cenc = resp_headers.get("content-encoding", "")
        try:
            raw = exc.read(65536)
        except Exception:
            raw = b""
        result.update(
            {
                "final_url": exc.geturl() or url,
                "status": exc.code,
                "ok": False,
                "content_type": ctype,
                "headers": resp_headers,
                "size_bytes": len(raw),
                "text": decode_body(raw, ctype, cenc) if raw else "",
                "error": f"HTTP {exc.code}: {exc.reason}",
            }
        )
        return result, exc.code in TRANSIENT_STATUSES
    except TRANSIENT_EXCEPTIONS as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result, True
    except ValueError as exc:
        # Bad URL / invalid value: not transient, never retry.
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result, False


def fetch_url(url: str, timeout: float, accept: str = "*/*") -> dict[str, Any]:
    """Fetch a URL safely using urllib, with 1 automatic retry (0.5s delay) on
    transient network errors so intermittent SSL EOFs do not fail the audit."""
    max_retries = 1
    retry_delay = 0.5
    result: dict[str, Any] = {
        "requested_url": url,
        "final_url": url,
        "status": None,
        "ok": False,
        "content_type": "",
        "headers": {},
        "size_bytes": 0,
        "text": "",
        "error": None,
    }
    last_error: str | None = None
    for attempt in range(max_retries + 1):
        attempt_result, should_retry = _fetch_once(url, timeout, accept)
        result = attempt_result
        last_error = result.get("error") or (f"HTTP {result.get('status')}" if result.get("status") else None)
        if result["ok"] or not should_retry:
            return result
        if attempt < max_retries:
            time.sleep(retry_delay)
    # Retries exhausted: surface the last transient error.
    result["ok"] = False
    result["error"] = (last_error or "transient network error") + " (retries exhausted)"
    return result


def looks_like_html(text: str, content_type: str) -> bool:
    """Detect whether a response is HTML (useful for catching SPA soft-404s)."""
    ctype_lower = content_type.lower()
    if "text/html" in ctype_lower or "application/xhtml" in ctype_lower:
        return True
    sample = text.lstrip()[:512].lower()
    return sample.startswith("<!doctype html") or sample.startswith("<html")


# ---------------------------------------------------------------------------
# Check 1: /robots.txt AI Crawler Access
# ---------------------------------------------------------------------------


def _match_robots_pattern(path: str, pattern: str) -> bool:
    """Match a URL path against a robots.txt Allow/Disallow pattern."""
    if pattern == "":
        return False
    anchored_end = pattern.endswith("$")
    core = pattern[:-1] if anchored_end else pattern
    parts = [re.escape(part) for part in core.split("*")]
    regex_str = "^" + ".*".join(parts) + ("$" if anchored_end else "")
    return bool(re.match(regex_str, path))


def _evaluate_rules_for_path(rules: list[tuple[str, str]], path: str) -> str:
    """Evaluate Allow/Disallow directives using longest-match precedence."""
    best_len = -1
    best_directive = "allow"
    for directive, pattern in rules:
        if directive == "disallow" and pattern == "":
            # Empty Disallow means allow all unless another rule overrides
            if best_len < 0:
                best_len = 0
                best_directive = "allow"
            continue
        if _match_robots_pattern(path, pattern):
            plen = len(pattern)
            if plen > best_len or (plen == best_len and directive == "allow"):
                best_len = plen
                best_directive = directive
    return "blocked" if best_directive == "disallow" else "allowed"


def parse_robots_txt(content: str, target_path: str = "/") -> dict[str, Any]:
    """Parse robots.txt content for AI crawler rules and Sitemap declarations."""
    groups: dict[str, list[tuple[str, str]]] = {}
    sitemaps: list[str] = []
    seen_sitemaps: set[str] = set()

    current_agents: list[str] = []
    seen_directive_in_block = False

    for raw_line in content.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        field, value = line.split(":", 1)
        field = field.strip().lower()
        value = value.strip()

        if field == "sitemap":
            if value and value not in seen_sitemaps:
                seen_sitemaps.add(value)
                sitemaps.append(value)
        elif field == "user-agent":
            agent_key = value.lower()
            if seen_directive_in_block:
                current_agents = []
                seen_directive_in_block = False
            if agent_key:
                current_agents.append(agent_key)
                groups.setdefault(agent_key, [])
        elif field in {"allow", "disallow"}:
            seen_directive_in_block = True
            for agent_key in current_agents:
                groups.setdefault(agent_key, []).append((field, value))

    bots_status: dict[str, str] = {}
    bot_details: dict[str, dict[str, Any]] = {}
    wildcard_rules = groups.get("*", [])

    for bot in AI_BOTS:
        bot_key = bot.lower()
        if bot_key in groups:
            rules = groups[bot_key]
            status = _evaluate_rules_for_path(rules, target_path)
            matched_agent = bot
        elif "*" in groups:
            # Wildcard rules can block a bot; otherwise its AI-specific policy is unspecified.
            wildcard_status = _evaluate_rules_for_path(wildcard_rules, target_path)
            if wildcard_status == "blocked":
                status = "blocked"
            else:
                status = "unspecified"
            matched_agent = "*"
        else:
            status = "unspecified"
            matched_agent = None

        bots_status[bot] = status
        bot_details[bot] = {
            "status": status,
            "matched_agent": matched_agent,
        }

    return {
        "bots": bots_status,
        "bot_details": bot_details,
        "sitemaps": sitemaps,
    }


def audit_robots_txt(origin: str, target_path: str, timeout: float) -> dict[str, Any]:
    """Fetch and evaluate /robots.txt for AI crawler permissions and sitemaps."""
    robots_url = urllib.parse.urljoin(origin + "/", "robots.txt")
    resp = fetch_url(robots_url, timeout=timeout, accept="text/plain, */*")

    is_html_fallback = bool(resp["ok"] and looks_like_html(resp["text"], resp["content_type"]))
    valid_robots = bool(resp["ok"] and not is_html_fallback and resp["text"].strip())

    if valid_robots:
        parsed = parse_robots_txt(resp["text"], target_path=target_path or "/")
    else:
        parsed = {
            "bots": {bot: "unspecified" for bot in AI_BOTS},
            "bot_details": {
                bot: {"status": "unspecified", "matched_agent": None} for bot in AI_BOTS
            },
            "sitemaps": [],
        }

    # Resolve relative sitemap references against origin
    resolved_sitemaps: list[str] = []
    for sm in parsed["sitemaps"]:
        resolved_sitemaps.append(urllib.parse.urljoin(origin + "/", sm))

    return {
        "url": robots_url,
        "final_url": resp["final_url"],
        "status": resp["status"],
        "exists": valid_robots,
        "is_html_fallback": is_html_fallback,
        "size_bytes": resp["size_bytes"],
        "error": resp["error"],
        "bots": parsed["bots"],
        "bot_details": parsed["bot_details"],
        "sitemaps": resolved_sitemaps,
    }


# ---------------------------------------------------------------------------
# Check 2: AI Discovery Files (/llms.txt, /llms-full.txt, /sitemap.xml)
# ---------------------------------------------------------------------------


def analyze_llms_txt(resp: dict[str, Any]) -> dict[str, Any]:
    """Analyze /llms.txt or /llms-full.txt response."""
    is_html_fallback = bool(resp["ok"] and looks_like_html(resp["text"], resp["content_type"]))
    exists = bool(resp["ok"] and not is_html_fallback and bool(resp["text"].strip()))

    headings = []
    links = []
    if exists:
        headings = re.findall(r"^#{1,6}\s+(.+)$", resp["text"], re.MULTILINE)
        links = re.findall(r"\[[^\]]+\]\([^)]+\)", resp["text"])

    return {
        "url": resp["requested_url"],
        "final_url": resp["final_url"],
        "status": resp["status"],
        "exists": exists,
        "is_html_fallback": is_html_fallback,
        "size_bytes": resp["size_bytes"],
        "has_markdown_headings": bool(headings),
        "headings_count": len(headings),
        "has_markdown_links": bool(links),
        "links_count": len(links),
        "error": resp["error"],
    }


def _strip_ns(tag: str) -> str:
    """Strip XML namespace prefix from an ElementTree tag."""
    return tag.split("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _parse_sitemap_xml(xml_text: str) -> tuple[str, list[str], str | None]:
    """Parse sitemap XML text, returning (kind, locs, parse_error)."""
    cleaned = xml_text.lstrip("\ufeff \t\r\n")
    if not cleaned:
        return ("empty", [], "Empty sitemap response")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as exc:
        return ("invalid", [], f"XML ParseError: {exc}")

    root_name = _strip_ns(root.tag)
    locs: list[str] = []
    if root_name == "sitemapindex":
        for child in root:
            if _strip_ns(child.tag) == "sitemap":
                for sub in child:
                    if _strip_ns(sub.tag) == "loc" and sub.text:
                        loc = sub.text.strip()
                        if loc:
                            locs.append(loc)
        return ("index", locs, None)
    if root_name == "urlset":
        for child in root:
            if _strip_ns(child.tag) == "url":
                for sub in child:
                    if _strip_ns(sub.tag) == "loc" and sub.text:
                        loc = sub.text.strip()
                        if loc:
                            locs.append(loc)
        return ("urlset", locs, None)
    return ("unknown", [], f"Unexpected XML root tag: <{root_name}>")


def _select_key_internal_urls(
    urls: list[str], origin: str, homepage_final_url: str, max_pages: int
) -> list[str]:
    """Select up to max_pages key internal URLs, favoring shallow informative paths."""
    if max_pages <= 0:
        return []

    seen: set[str] = set()
    home_norm = homepage_final_url.rstrip("/")
    candidates: list[tuple[int, int, str]] = []

    priority_keywords = (
        "docs",
        "documentation",
        "guide",
        "blog",
        "article",
        "about",
        "faq",
        "pricing",
        "product",
        "features",
        "learn",
    )

    for raw_u in urls:
        abs_u = urllib.parse.urljoin(origin + "/", raw_u)
        if not is_same_site(abs_u, origin):
            continue
        norm = abs_u.rstrip("/")
        if norm == home_norm or norm in seen:
            continue
        seen.add(norm)

        path = urllib.parse.urlsplit(abs_u).path.strip("/")
        if not path:
            continue
        # Skip common non-HTML asset/feed paths
        lower_path = path.lower()
        if re.search(r"\.(xml|json|pdf|jpg|jpeg|png|gif|svg|webp|zip|gz)$", lower_path):
            continue

        depth = len([seg for seg in path.split("/") if seg])
        has_kw = 0 if any(kw in lower_path for kw in priority_keywords) else 1
        candidates.append((has_kw, depth, abs_u))

    candidates.sort(key=lambda item: (item[0], item[1], len(item[2]), item[2]))
    return [item[2] for item in candidates[:max_pages]]


def audit_discovery_files(
    origin: str,
    homepage_final_url: str,
    robots_sitemaps: list[str],
    max_pages: int,
    timeout: float,
) -> dict[str, Any]:
    """Audit /llms.txt, /llms-full.txt, and /sitemap.xml."""
    llms_url = urllib.parse.urljoin(origin + "/", "llms.txt")
    llms_full_url = urllib.parse.urljoin(origin + "/", "llms-full.txt")

    llms_txt = analyze_llms_txt(fetch_url(llms_url, timeout=timeout, accept="text/plain, */*"))
    llms_full_txt = analyze_llms_txt(
        fetch_url(llms_full_url, timeout=timeout, accept="text/plain, */*")
    )

    # Candidate sitemap URLs: /sitemap.xml first, then any declared in robots.txt
    default_sitemap = urllib.parse.urljoin(origin + "/", "sitemap.xml")
    sitemap_candidates = [default_sitemap]
    for sm in robots_sitemaps:
        if sm not in sitemap_candidates:
            sitemap_candidates.append(sm)

    chosen_resp: dict[str, Any] | None = None
    chosen_parse: tuple[str, list[str], str | None] = ("empty", [], None)

    for sm_url in sitemap_candidates:
        resp = fetch_url(sm_url, timeout=timeout, accept="application/xml, text/xml, */*")
        if resp["ok"] and not looks_like_html(resp["text"], resp["content_type"]):
            parsed = _parse_sitemap_xml(resp["text"])
            chosen_resp = resp
            chosen_parse = parsed
            if parsed[0] in {"index", "urlset"}:
                break
        elif chosen_resp is None:
            chosen_resp = resp
            chosen_parse = (
                "html_fallback" if resp["ok"] else "error",
                [],
                resp["error"] or ("HTML returned instead of XML" if resp["ok"] else None),
            )

    assert chosen_resp is not None
    kind, locs, parse_error = chosen_parse
    all_urls: list[str] = []
    child_sitemaps_total = 0
    child_sitemaps_fetched = 0

    if kind == "urlset":
        all_urls.extend(locs)
    elif kind == "index":
        child_sitemaps_total = len(locs)
        for child_url in locs[:MAX_CHILD_SITEMAPS]:
            child_resp = fetch_url(
                child_url, timeout=timeout, accept="application/xml, text/xml, */*"
            )
            child_sitemaps_fetched += 1
            if child_resp["ok"] and not looks_like_html(
                child_resp["text"], child_resp["content_type"]
            ):
                child_kind, child_locs, _ = _parse_sitemap_xml(child_resp["text"])
                if child_kind == "urlset":
                    all_urls.extend(child_locs)

    sampled_urls = _select_key_internal_urls(
        all_urls, origin=origin, homepage_final_url=homepage_final_url, max_pages=max_pages
    )

    sitemap_exists = bool(chosen_resp["ok"] and kind in {"index", "urlset"})

    return {
        "llms_txt": llms_txt,
        "llms_full_txt": llms_full_txt,
        "sitemap": {
            "url": chosen_resp["requested_url"],
            "final_url": chosen_resp["final_url"],
            "status": chosen_resp["status"],
            "exists": sitemap_exists,
            "size_bytes": chosen_resp["size_bytes"],
            "is_index": kind == "index",
            "child_sitemaps_total": child_sitemaps_total,
            "child_sitemaps_fetched": child_sitemaps_fetched,
            "url_count": len(all_urls),
            "urls": all_urls[:100],
            "url_count_is_partial": child_sitemaps_total > child_sitemaps_fetched,
            "sampled_urls": sampled_urls,
            "parse_error": parse_error,
            "error": chosen_resp["error"],
        },
    }


# ---------------------------------------------------------------------------
# Check 3 & 4: HTML / SSR Readability & JSON-LD Schema Parser
# ---------------------------------------------------------------------------


class _GeoHTMLParser(HTMLParser):
    """Single-pass resilient HTML parser extracting SSR readability & JSON-LD blocks."""

    SKIP_TEXT_TAGS = {"script", "style", "noscript", "template", "svg"}
    VOID_TAGS = {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang: str | None = None
        self.title_parts: list[str] = []
        self.meta_description: str | None = None
        self.meta_author: str | None = None
        self.canonical: str | None = None
        self.opengraph: dict[str, str] = {}
        self.meta_dates: dict[str, str] = {}

        self.visible_text_chunks: list[str] = []
        self.headings: dict[str, list[str]] = {"h1": [], "h2": [], "h3": []}
        self.lists_count = 0
        self.tables_count = 0
        self.semantic_counts = {"main": 0, "article": 0, "section": 0, "nav": 0}
        self.time_signals: list[str] = []
        self.json_ld_raw: list[str] = []
        self.internal_links: list[str] = []

        self.spa_containers: list[dict[str, Any]] = []
        self.noscript_texts: list[str] = []
        self.script_srcs: list[str] = []

        self._skip_depth = 0
        self._in_head = False
        self._in_title = False
        self._in_noscript = False
        self._current_heading: str | None = None
        self._heading_buf: list[str] = []
        self._in_json_ld = False
        self._json_ld_buf: list[str] = []
        self._in_time = False
        self._time_buf: list[str] = []
        self._time_attr: str | None = None

        # Track SPA root container depth/text
        self._spa_stack: list[dict[str, Any]] = []

        # UI chrome vs primary content tracking
        self._chrome_depth = 0
        self._article_depth = 0
        # Stack of open <main> elements; each entry is True once that <main>
        # is known to contain a chrome descendant (nav/footer/aside/form/dialog),
        # i.e. it is acting as a full-page shell wrapper rather than a content
        # landmark. Direct text of a shell <main> is not primary content.
        self._main_stack: list[bool] = []
        self._main_polluted_count = 0
        self._in_body = False

        self.main_text_chunks: list[str] = []
        self.main_content_headings: list[str] = []

        # Lead paragraph capture state (first substantive <p> in primary content)
        self.lead_paragraph: str | None = None
        self._lead_candidate_active = False
        self._lead_candidate_depth = 0
        self._lead_candidate_text: list[str] = []

        # Outbound links found inside primary content (raw hrefs, resolved later)
        self.primary_link_hrefs: list[str] = []

        # Was the currently open heading started inside primary content?
        self._heading_in_primary = False

    def _main_depth(self) -> int:
        return len(self._main_stack)

    def _is_in_primary(self) -> bool:
        """True when the current parse position is inside primary page content.

        Primary content is inside <article>, or inside a "clean" <main>
        landmark (<main> elements that contain chrome descendants are treated
        as full-page shell wrappers), or inside non-chrome <body>. Chrome tags
        always take precedence over primary landmarks.
        """
        if self._article_depth > 0:
            return True
        if self._main_depth() > self._main_polluted_count:
            return True
        return (
            self._chrome_depth == 0
            and self._in_body
            and self._main_depth() == 0
            and self._article_depth == 0
        )

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs if k}

        if tag_l == "head":
            self._in_head = True
        elif tag_l == "body":
            self._in_head = False
            self._in_body = True

        if tag_l in CHROME_TAGS:
            self._chrome_depth += 1
            # Chrome inside <main> marks that <main> as a shell wrapper.
            if self._main_stack:
                self._main_stack = [True] * len(self._main_stack)
                self._main_polluted_count = len(self._main_stack)
        elif tag_l == "main":
            self._main_stack.append(False)
        elif tag_l == "article":
            self._article_depth += 1

        if tag_l == "html" and not self.lang:
            lang_val = attr_map.get("lang", "").strip()
            if lang_val:
                self.lang = lang_val

        if tag_l == "meta":
            name_l = attr_map.get("name", "").strip().lower()
            prop_l = attr_map.get("property", "").strip().lower()
            content = attr_map.get("content", "").strip()
            if content:
                if name_l == "description" and self.meta_description is None:
                    self.meta_description = content
                if name_l == "author" and self.meta_author is None:
                    self.meta_author = content
                if prop_l.startswith("og:"):
                    self.opengraph.setdefault(prop_l, content)
                elif name_l.startswith("og:"):
                    self.opengraph.setdefault(name_l, content)
                if (
                    name_l in {"date", "pubdate", "publish_date", "last-modified", "dc.date", "dcterms.modified"}
                    or prop_l in {"article:published_time", "article:modified_time", "og:updated_time"}
                ):
                    key = prop_l or name_l
                    self.meta_dates.setdefault(key, content)

        if tag_l == "link":
            rels = [r.strip().lower() for r in attr_map.get("rel", "").split()]
            href = attr_map.get("href", "").strip()
            if "canonical" in rels and href and self.canonical is None:
                self.canonical = href

        if tag_l == "a":
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("#", "mailto:", "tel:", "javascript:")):
                self.internal_links.append(href)
                if self._is_in_primary():
                    self.primary_link_hrefs.append(href)

        if tag_l == "title":
            self._in_title = True

        if tag_l in {"h1", "h2", "h3"}:
            self._current_heading = tag_l
            self._heading_buf = []
            self._heading_in_primary = self._is_in_primary()

        if tag_l in {"ul", "ol"}:
            self.lists_count += 1
        elif tag_l == "table":
            self.tables_count += 1
        elif tag_l in self.semantic_counts:
            self.semantic_counts[tag_l] += 1

        if tag_l == "time":
            self._in_time = True
            self._time_buf = []
            self._time_attr = attr_map.get("datetime", "").strip() or None

        if tag_l == "script":
            src = attr_map.get("src", "").strip()
            if src:
                self.script_srcs.append(src)
            script_type = attr_map.get("type", "").split(";")[0].strip().lower()
            if script_type == "application/ld+json":
                self._in_json_ld = True
                self._json_ld_buf = []

        if tag_l == "noscript":
            self._in_noscript = True

        if tag_l in self.SKIP_TEXT_TAGS:
            self._skip_depth += 1

        # Track SPA root containers
        el_id = attr_map.get("id", "").strip().lower()
        if tag_l == "app-root" or (tag_l == "div" and el_id in SPA_ROOT_IDS):
            self._spa_stack.append({"id": el_id or tag_l, "depth": 1, "text": []})
        elif self._spa_stack and tag_l not in self.VOID_TAGS:
            for item in self._spa_stack:
                item["depth"] += 1

        # Begin tracking the first substantive paragraph inside primary content.
        if (
            tag_l == "p"
            and self.lead_paragraph is None
            and self._is_in_primary()
        ):
            if self._lead_candidate_active:
                self._lead_candidate_depth += 1
            else:
                self._lead_candidate_active = True
                self._lead_candidate_depth = 1
                self._lead_candidate_text = []

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()

        if tag_l == "head":
            self._in_head = False

        if tag_l == "title":
            self._in_title = False

        if tag_l == "body":
            self._in_body = False

        if tag_l in CHROME_TAGS and self._chrome_depth > 0:
            self._chrome_depth -= 1
        elif tag_l == "main" and self._main_stack:
            was_polluted = self._main_stack.pop()
            if was_polluted:
                self._main_polluted_count -= 1
        elif tag_l == "article" and self._article_depth > 0:
            self._article_depth -= 1

        if tag_l in {"h1", "h2", "h3"} and self._current_heading == tag_l:
            heading_text = " ".join("".join(self._heading_buf).split())
            if heading_text:
                self.headings[tag_l].append(heading_text)
                if tag_l in {"h2", "h3"} and self._heading_in_primary:
                    self.main_content_headings.append(heading_text)
            self._current_heading = None
            self._heading_buf = []
            self._heading_in_primary = False

        if tag_l == "time" and self._in_time:
            text_val = " ".join("".join(self._time_buf).split())
            signal = self._time_attr or text_val
            if signal:
                self.time_signals.append(signal)
            self._in_time = False
            self._time_buf = []
            self._time_attr = None

        if tag_l == "script" and self._in_json_ld:
            raw_json = "".join(self._json_ld_buf).strip()
            if raw_json:
                self.json_ld_raw.append(raw_json)
            self._in_json_ld = False
            self._json_ld_buf = []

        if tag_l == "noscript":
            self._in_noscript = False

        if tag_l == "p" and self._lead_candidate_active:
            self._lead_candidate_depth -= 1
            if self._lead_candidate_depth <= 0:
                self._lead_candidate_active = False
                if self.lead_paragraph is None:
                    candidate = " ".join("".join(self._lead_candidate_text).split())
                    self._lead_candidate_text = []
                    candidate_words = len(
                        re.findall(r"\b\w+\b", candidate, re.UNICODE)
                    )
                    if candidate_words >= LEAD_PARAGRAPH_MIN_WORDS:
                        self.lead_paragraph = candidate

        if tag_l in self.SKIP_TEXT_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

        if self._spa_stack and tag_l not in self.VOID_TAGS:
            remaining: list[dict[str, Any]] = []
            for item in self._spa_stack:
                item["depth"] -= 1
                if item["depth"] <= 0:
                    self.spa_containers.append(
                        {
                            "id": item["id"],
                            "text_length": len(" ".join("".join(item["text"]).split())),
                        }
                    )
                else:
                    remaining.append(item)
            self._spa_stack = remaining

    def handle_data(self, data: str) -> None:
        if self._in_json_ld:
            self._json_ld_buf.append(data)
        if self._in_noscript:
            cleaned = data.strip()
            if cleaned:
                self.noscript_texts.append(cleaned)
        if self._in_title:
            self.title_parts.append(data)
            return
        if self._in_head or self._skip_depth > 0:
            return
        if self._current_heading:
            self._heading_buf.append(data)
        if self._in_time:
            self._time_buf.append(data)
        if self._spa_stack:
            for item in self._spa_stack:
                item["text"].append(data)
        if data.strip():
            self.visible_text_chunks.append(data)
        if self._is_in_primary():
            self.main_text_chunks.append(data)
        if self._lead_candidate_active and self._is_in_primary():
            self._lead_candidate_text.append(data)


def is_question_heading(text: str) -> bool:
    """Return True if a heading is phrased as a question."""
    stripped = text.strip()
    if not stripped:
        return False
    if stripped.endswith("?"):
        return True
    words = stripped.split()
    return len(words) >= 3 and bool(QUESTION_HEADING_RE.match(stripped))


def _is_authority_host(host: str) -> bool:
    """True if a host is a high-trust source (.gov/.edu or known authority domain)."""
    host_l = host.lower().strip()
    if host_l.startswith("www."):
        host_l = host_l[4:]
    if host_l in AUTHORITY_DOMAINS:
        return True
    return any(host_l.endswith(suffix) for suffix in AUTHORITY_SUFFIXES)


def _empty_main_content() -> dict[str, Any]:
    """Empty main-content payload for pages that could not be parsed."""
    return {
        "word_count": 0,
        "question_headings": [],
        "lead_paragraph_words": 0,
        "lead_paragraph_preview": "",
        "has_answer_first_lead": False,
        "stats_count": 0,
        "external_links_count": 0,
        "authority_outbound_links": 0,
    }


def _build_main_content(parser: _GeoHTMLParser, final_url: str) -> dict[str, Any]:
    """Derive UI-chrome-aware main content & citation signals for one page."""
    main_text = " ".join("".join(parser.main_text_chunks).split())
    main_word_count = len(re.findall(r"\b\w+\b", main_text, re.UNICODE))

    main_question_headings = [
        h for h in parser.main_content_headings if is_question_heading(h)
    ]

    lead_paragraph = parser.lead_paragraph or ""
    lead_words = len(re.findall(r"\b\w+\b", lead_paragraph, re.UNICODE))
    lead_preview = lead_paragraph[:LEAD_PREVIEW_CHARS]
    has_answer_first_lead = bool(lead_paragraph) and (
        ANSWER_FIRST_MIN_WORDS <= lead_words <= ANSWER_FIRST_MAX_WORDS
    )

    stats_count = len(STATS_RE.findall(main_text))

    external_links: list[str] = []
    authority_links: list[str] = []
    for href in parser.primary_link_hrefs:
        resolved = urllib.parse.urljoin(final_url, href)
        if not is_same_site(resolved, final_url):
            external_links.append(resolved)
            host = normalize_host(urllib.parse.urlsplit(resolved).netloc)
            if _is_authority_host(host):
                authority_links.append(resolved)

    return {
        "word_count": main_word_count,
        "question_headings": main_question_headings,
        "lead_paragraph_words": lead_words,
        "lead_paragraph_preview": lead_preview,
        "has_answer_first_lead": has_answer_first_lead,
        "stats_count": stats_count,
        "external_links_count": len(external_links),
        "authority_outbound_links": len(authority_links),
    }


def _walk_json_ld_nodes(obj: Any, nodes: list[dict[str, Any]]) -> None:
    """Collect all JSON-LD dict objects from nested @graph / lists / properties."""
    if isinstance(obj, dict):
        nodes.append(obj)
        graph = obj.get("@graph")
        if graph is not None:
            _walk_json_ld_nodes(graph, nodes)
        for key, val in obj.items():
            if key != "@graph" and isinstance(val, (dict, list)):
                _walk_json_ld_nodes(val, nodes)
    elif isinstance(obj, list):
        for item in obj:
            _walk_json_ld_nodes(item, nodes)


def _extract_names(val: Any) -> list[str]:
    """Extract author or entity names from string/dict/list JSON-LD values."""
    names: list[str] = []
    if isinstance(val, str) and val.strip():
        names.append(val.strip())
    elif isinstance(val, dict):
        name = val.get("name")
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    elif isinstance(val, list):
        for item in val:
            names.extend(_extract_names(item))
    return names


def audit_json_ld_blocks(raw_blocks: list[str]) -> dict[str, Any]:
    """Parse and audit all <script type='application/ld+json'> blocks."""
    valid_blocks = 0
    invalid_blocks = 0
    parse_errors: list[str] = []
    detected_types: list[str] = []
    seen_types: set[str] = set()
    same_as_links: list[str] = []
    seen_same_as: set[str] = set()
    authors: list[str] = []
    seen_authors: set[str] = set()
    date_modified_values: list[str] = []
    date_published_values: list[str] = []

    has_org_or_person = False
    has_faq_page = False
    has_article_or_product = False

    for idx, raw in enumerate(raw_blocks):
        cleaned = raw.strip()
        if cleaned.startswith("<!--") and cleaned.endswith("-->"):
            cleaned = cleaned[4:-3].strip()
        try:
            parsed = json.loads(cleaned)
            valid_blocks += 1
        except json.JSONDecodeError as exc:
            invalid_blocks += 1
            parse_errors.append(f"Block #{idx + 1}: {exc.msg} (line {exc.lineno}, col {exc.colno})")
            continue

        nodes: list[dict[str, Any]] = []
        _walk_json_ld_nodes(parsed, nodes)

        for node in nodes:
            raw_type = node.get("@type")
            node_types: list[str] = []
            if isinstance(raw_type, str):
                node_types = [raw_type]
            elif isinstance(raw_type, list):
                node_types = [t for t in raw_type if isinstance(t, str)]

            for t in node_types:
                if t not in seen_types:
                    seen_types.add(t)
                    detected_types.append(t)
                if t in {"Organization", "Person", "Corporation", "LocalBusiness"}:
                    has_org_or_person = True
                if t == "FAQPage":
                    has_faq_page = True
                if t in ARTICLE_TYPES or t in PRODUCT_TYPES:
                    has_article_or_product = True

            if any(
                t in {"Organization", "Person", "Corporation", "LocalBusiness"}
                for t in node_types
            ):
                same_as = node.get("sameAs")
                if isinstance(same_as, str) and same_as.strip():
                    if same_as.strip() not in seen_same_as:
                        seen_same_as.add(same_as.strip())
                        same_as_links.append(same_as.strip())
                elif isinstance(same_as, list):
                    for link in same_as:
                        if isinstance(link, str) and link.strip() and link.strip() not in seen_same_as:
                            seen_same_as.add(link.strip())
                            same_as_links.append(link.strip())

            if "author" in node:
                for author_name in _extract_names(node.get("author")):
                    if author_name not in seen_authors:
                        seen_authors.add(author_name)
                        authors.append(author_name)

            dm = node.get("dateModified")
            if isinstance(dm, str) and dm.strip() and dm.strip() not in date_modified_values:
                date_modified_values.append(dm.strip())

            dp = node.get("datePublished")
            if isinstance(dp, str) and dp.strip() and dp.strip() not in date_published_values:
                date_published_values.append(dp.strip())

    return {
        "blocks_count": len(raw_blocks),
        "valid_blocks_count": valid_blocks,
        "invalid_blocks_count": invalid_blocks,
        "parse_errors": parse_errors,
        "detected_types": detected_types,
        "has_organization_or_person": has_org_or_person,
        "same_as_links": same_as_links,
        "has_faq_page": has_faq_page,
        "has_article_or_product": has_article_or_product,
        "authors": authors,
        "date_modified": date_modified_values,
        "date_published": date_published_values,
    }


def _detect_spa_signals(
    spa_containers: list[dict[str, Any]],
    noscript_texts: list[str],
    script_srcs: list[str],
    visible_word_count: int,
) -> tuple[list[str], bool]:
    """Compute SPA-shell signals and the is_js_only_spa_shell flag.

    Pure helper so the SPA detection logic is unit-testable without network access.
    Mirrors the inline logic previously embedded in analyze_html_page.
    """
    spa_signals: list[str] = []
    empty_spa_root = any(c["text_length"] < 40 for c in spa_containers)
    if empty_spa_root:
        ids = [c["id"] for c in spa_containers if c["text_length"] < 40]
        spa_signals.append(f"empty_spa_root:{','.join(ids)}")

    noscript_js_warning = any(
        "javascript" in txt.lower()
        and (
            "enable" in txt.lower() or "need" in txt.lower() or "require" in txt.lower()
        )
        for txt in noscript_texts
    )
    if noscript_js_warning:
        spa_signals.append("noscript_requires_js")

    if visible_word_count < 100 and (
        empty_spa_root or noscript_js_warning or len(script_srcs) >= 2
    ):
        spa_signals.append(f"low_visible_words:{visible_word_count}")

    is_spa_shell = bool(
        visible_word_count < 100 and (empty_spa_root or noscript_js_warning)
    )
    return spa_signals, is_spa_shell


def analyze_html_page(url: str, timeout: float, is_homepage: bool = False) -> dict[str, Any]:
    """Fetch and analyze a single HTML page for SSR readability and JSON-LD."""
    resp = fetch_url(
        url,
        timeout=timeout,
        accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    )

    if not resp["text"]:
        return {
            "url": url,
            "final_url": resp["final_url"],
            "status": resp["status"],
            "ok": resp["ok"],
            "is_homepage": is_homepage,
            "error": resp["error"] or "Empty response body",
            "title": None,
            "meta_description": None,
            "canonical": None,
            "lang": None,
            "opengraph": {},
            "visible_word_count": 0,
            "is_js_only_spa_shell": False,
            "spa_signals": [],
            "headings": {"h1": [], "h2": [], "h3": []},
            "question_headings_count": 0,
            "lists_count": 0,
            "tables_count": 0,
            "semantic_tags": {"main": 0, "article": 0, "section": 0, "nav": 0},
            "date_signals": {"time_elements": [], "meta_dates": {}, "http_last_modified": None},
            "meta_author": None,
            "json_ld": audit_json_ld_blocks([]),
            "main_content": _empty_main_content(),
            "discovered_internal_links": [],
        }

    parser = _GeoHTMLParser()
    try:
        parser.feed(resp["text"])
        parser.close()
    except Exception:
        # Resilient fallback: keep whatever was parsed before malformed token
        pass

    visible_text = " ".join(parser.visible_text_chunks)
    visible_word_count = len(re.findall(r"\b\w+\b", visible_text, re.UNICODE))

    # Flush unclosed SPA container if HTML omitted closing div
    spa_containers = list(parser.spa_containers)
    for unclosed in parser._spa_stack:
        spa_containers.append(
            {
                "id": unclosed["id"],
                "text_length": len(" ".join("".join(unclosed["text"]).split())),
            }
        )

    spa_signals, is_spa_shell = _detect_spa_signals(
        spa_containers, parser.noscript_texts, parser.script_srcs, visible_word_count
    )

    all_headings = parser.headings["h1"] + parser.headings["h2"] + parser.headings["h3"]
    question_headings = [h for h in all_headings if is_question_heading(h)]

    title = html.unescape(" ".join("".join(parser.title_parts).split())) or None
    http_last_modified = resp["headers"].get("last-modified")
    json_ld_summary = audit_json_ld_blocks(parser.json_ld_raw)

    resolved_links = [
        urllib.parse.urljoin(resp["final_url"], href)
        for href in parser.internal_links
    ]

    return {
        "url": url,
        "final_url": resp["final_url"],
        "status": resp["status"],
        "ok": resp["ok"],
        "is_homepage": is_homepage,
        "error": resp["error"],
        "title": title,
        "meta_description": parser.meta_description,
        "canonical": parser.canonical,
        "lang": parser.lang,
        "opengraph": parser.opengraph,
        "visible_word_count": visible_word_count,
        "is_js_only_spa_shell": is_spa_shell,
        "spa_signals": spa_signals,
        "headings": parser.headings,
        "question_headings_count": len(question_headings),
        "lists_count": parser.lists_count,
        "tables_count": parser.tables_count,
        "semantic_tags": parser.semantic_counts,
        "date_signals": {
            "time_elements": parser.time_signals,
            "meta_dates": parser.meta_dates,
            "http_last_modified": http_last_modified,
        },
        "meta_author": parser.meta_author,
        "json_ld": json_ld_summary,
        "main_content": _build_main_content(parser, resp["final_url"]),
        "discovered_internal_links": resolved_links,
    }


def aggregate_json_ld(pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate JSON-LD schema findings across all audited pages."""
    total_blocks = 0
    valid_blocks = 0
    invalid_blocks = 0
    parse_errors: list[str] = []
    detected_types: list[str] = []
    seen_types: set[str] = set()
    same_as_links: list[str] = []
    seen_same_as: set[str] = set()
    authors: list[str] = []
    seen_authors: set[str] = set()
    date_modified: list[str] = []
    date_published: list[str] = []

    has_org_or_person = False
    has_faq_page = False
    has_article_or_product = False

    for page in pages:
        j = page.get("json_ld", {})
        total_blocks += j.get("blocks_count", 0)
        valid_blocks += j.get("valid_blocks_count", 0)
        invalid_blocks += j.get("invalid_blocks_count", 0)
        for err in j.get("parse_errors", []):
            parse_errors.append(f"{page['url']}: {err}")
        for t in j.get("detected_types", []):
            if t not in seen_types:
                seen_types.add(t)
                detected_types.append(t)
        for link in j.get("same_as_links", []):
            if link not in seen_same_as:
                seen_same_as.add(link)
                same_as_links.append(link)
        for author in j.get("authors", []):
            if author not in seen_authors:
                seen_authors.add(author)
                authors.append(author)
        for dm in j.get("date_modified", []):
            if dm not in date_modified:
                date_modified.append(dm)
        for dp in j.get("date_published", []):
            if dp not in date_published:
                date_published.append(dp)
        has_org_or_person = has_org_or_person or bool(j.get("has_organization_or_person"))
        has_faq_page = has_faq_page or bool(j.get("has_faq_page"))
        has_article_or_product = has_article_or_product or bool(j.get("has_article_or_product"))

    return {
        "blocks_count": total_blocks,
        "valid_blocks_count": valid_blocks,
        "invalid_blocks_count": invalid_blocks,
        "parse_errors": parse_errors,
        "detected_types": detected_types,
        "has_organization_or_person": has_org_or_person,
        "same_as_links": same_as_links,
        "has_faq_page": has_faq_page,
        "has_article_or_product": has_article_or_product,
        "authors": authors,
        "date_modified": date_modified,
        "date_published": date_published,
    }


# ---------------------------------------------------------------------------
# Check 5: Deterministic GEO Score & Prioritized Findings
# ---------------------------------------------------------------------------


def compute_score_and_issues(
    robots: dict[str, Any],
    discovery: dict[str, Any],
    pages: list[dict[str, Any]],
    schema_summary: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Calculate deterministic 0-100 GEO score breakdown and prioritized issues."""
    issues: list[dict[str, str]] = []
    homepage = pages[0] if pages else {}
    ok_pages = [p for p in pages if p.get("ok")]

    # --- 1. ai_crawlability (25 pts) ---
    crawl_score = 0
    if homepage.get("ok"):
        crawl_score += 5
    else:
        issues.append(
            {
                "severity": "critical",
                "category": "ai_crawlability",
                "title": "Homepage inaccessible to crawlers",
                "evidence": f"status={homepage.get('status')}, error={homepage.get('error')}",
                "recommended_fix": "Ensure the homepage returns HTTP 200 without WAF/bot-protection blocks for standard HTTP requests.",
            }
        )

    if robots["exists"]:
        crawl_score += 4
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "ai_crawlability",
                "title": "Missing or invalid /robots.txt",
                "evidence": f"status={robots.get('status')}, is_html_fallback={robots.get('is_html_fallback')}, error={robots.get('error')}",
                "recommended_fix": "Serve a valid plain-text /robots.txt explicitly declaring crawl rules for AI search bots and your sitemap URL.",
            }
        )

    if robots["sitemaps"]:
        crawl_score += 2
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "ai_crawlability",
                "title": "No Sitemap declared in /robots.txt",
                "evidence": "sitemaps=[] in /robots.txt",
                "recommended_fix": "Add a `Sitemap: https://yourdomain.com/sitemap.xml` directive to /robots.txt.",
            }
        )

    blocked_bots = [bot for bot, st in robots["bots"].items() if st == "blocked"]
    blocked_core = [bot for bot in CORE_SEARCH_BOTS if robots["bots"].get(bot) == "blocked"]

    for bot in CORE_SEARCH_BOTS:
        bot_st = robots["bots"].get(bot, "unspecified")
        if bot_st == "allowed":
            crawl_score += 2
        elif bot_st == "unspecified":
            crawl_score += 1

    if blocked_core:
        issues.append(
            {
                "severity": "critical",
                "category": "ai_crawlability",
                "title": "Core AI search/assistant crawlers blocked in /robots.txt",
                "evidence": f"blocked_core_bots={blocked_core}",
                "recommended_fix": "Allow AI search bots (OAI-SearchBot, ChatGPT-User, PerplexityBot, ClaudeBot, Googlebot) in /robots.txt so your content can be cited.",
            }
        )
    elif blocked_bots:
        issues.append(
            {
                "severity": "medium",
                "category": "ai_crawlability",
                "title": "Secondary AI crawlers blocked in /robots.txt",
                "evidence": f"blocked_bots={blocked_bots}",
                "recommended_fix": "Verify that blocking secondary bots (e.g., CCBot, Applebot-Extended, Claude-Web) aligns with your AI visibility goals.",
            }
        )

    retrieval_bots = ["OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Googlebot"]
    unspecified_retrieval = [
        bot for bot in retrieval_bots if robots["bots"].get(bot) == "unspecified"
    ]
    if unspecified_retrieval:
        issues.append(
            {
                "severity": "medium",
                "category": "ai_crawlability",
                "title": "Core AI search/retrieval bots not explicitly allowed in /robots.txt",
                "evidence": f"unspecified_retrieval_bots={unspecified_retrieval}",
                "recommended_fix": "Add explicit `User-agent: <bot>` + `Allow: /` groups for OAI-SearchBot, ChatGPT-User, PerplexityBot, and Googlebot. Explicit allows give AI search engines clear crawl permission (and raise the deterministic crawl score) where a wildcard-only file leaves their status unspecified.",
            }
        )

    # --- 2. llms_readiness (15 pts) ---
    llms_score = 0
    llms = discovery["llms_txt"]
    llms_full = discovery["llms_full_txt"]
    sitemap = discovery["sitemap"]

    if llms["exists"]:
        llms_score += 6
        if llms["has_markdown_headings"]:
            llms_score += 2
        if llms["has_markdown_links"]:
            llms_score += 1
        if not llms["has_markdown_headings"] or not llms["has_markdown_links"]:
            issues.append(
                {
                    "severity": "medium",
                    "category": "llms_readiness",
                    "title": "/llms.txt lacks standard Markdown headings or links",
                    "evidence": f"headings_count={llms['headings_count']}, links_count={llms['links_count']}",
                    "recommended_fix": "Format /llms.txt per the llmstxt.org spec with an `# Title`, summary blockquote, `## Section` headings, and `[Label](URL)` links.",
                }
            )
    else:
        issues.append(
            {
                "severity": "high",
                "category": "llms_readiness",
                "title": "Missing /llms.txt AI discovery file",
                "evidence": f"status={llms.get('status')}, is_html_fallback={llms.get('is_html_fallback')}, error={llms.get('error')}",
                "recommended_fix": "Publish a curated /llms.txt Markdown index pointing LLMs to your highest-signal documentation, product, and canonical pages.",
            }
        )

    if llms_full["exists"]:
        llms_score += 3
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "llms_readiness",
                "title": "Missing /llms-full.txt companion file",
                "evidence": f"status={llms_full.get('status')}, is_html_fallback={llms_full.get('is_html_fallback')}",
                "recommended_fix": "Provide /llms-full.txt with expanded plain-Markdown reference content for single-fetch ingestion by AI coding and research agents.",
            }
        )

    if sitemap["exists"] and sitemap["url_count"] > 0:
        llms_score += 3
    else:
        issues.append(
            {
                "severity": "high",
                "category": "llms_readiness",
                "title": "Missing or empty XML sitemap",
                "evidence": f"status={sitemap.get('status')}, exists={sitemap.get('exists')}, url_count={sitemap.get('url_count')}",
                "recommended_fix": "Generate and serve a valid XML /sitemap.xml listing all canonical public pages.",
            }
        )

    # --- 3. structured_data (25 pts) ---
    schema_score = 0
    if schema_summary["valid_blocks_count"] > 0:
        schema_score += 5
    else:
        issues.append(
            {
                "severity": "critical",
                "category": "structured_data",
                "title": "No valid JSON-LD structured data detected",
                "evidence": f"valid_blocks={schema_summary['valid_blocks_count']}, invalid_blocks={schema_summary['invalid_blocks_count']}",
                "recommended_fix": "Embed <script type=\"application/ld+json\"> blocks describing your Organization/Person, primary content (Article/Product), and FAQs.",
            }
        )

    if schema_summary["invalid_blocks_count"] > 0:
        schema_score = max(0, schema_score - 2)
        issues.append(
            {
                "severity": "high",
                "category": "structured_data",
                "title": "Malformed JSON-LD script block(s) found",
                "evidence": "; ".join(schema_summary["parse_errors"][:3]),
                "recommended_fix": "Fix syntax errors in invalid application/ld+json blocks and validate with Schema.org / Rich Results tools.",
            }
        )

    if schema_summary["has_organization_or_person"]:
        schema_score += 4
    else:
        issues.append(
            {
                "severity": "high",
                "category": "structured_data",
                "title": "Missing Organization or Person schema entity",
                "evidence": f"detected_types={schema_summary['detected_types']}",
                "recommended_fix": "Add an Organization or Person JSON-LD node on the homepage with official name, url, logo, and sameAs links.",
            }
        )

    if schema_summary["same_as_links"]:
        schema_score += 4
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "structured_data",
                "title": "Missing sameAs entity disambiguation links in schema",
                "evidence": "same_as_links=[]",
                "recommended_fix": "Populate `sameAs` on Organization/Person JSON-LD with authoritative profiles (Wikipedia, Wikidata, GitHub, LinkedIn, X).",
            }
        )

    if schema_summary["has_article_or_product"]:
        schema_score += 4
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "structured_data",
                "title": "No Article or Product schema detected on audited pages",
                "evidence": f"detected_types={schema_summary['detected_types']}",
                "recommended_fix": "Add Article/BlogPosting/TechArticle or Product/SoftwareApplication JSON-LD to core content pages.",
            }
        )

    if schema_summary["has_faq_page"]:
        schema_score += 4
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "structured_data",
                "title": "No FAQPage schema detected",
                "evidence": f"detected_types={schema_summary['detected_types']}",
                "recommended_fix": "Add FAQPage JSON-LD markup to pages with Q&A sections to improve direct answer extraction by AI engines.",
            }
        )

    if schema_summary["authors"]:
        schema_score += 2
    if schema_summary["date_modified"]:
        schema_score += 2

    # --- 4. content_citability (25 pts) ---
    citability_score = 0
    if ok_pages:
        avg_words = sum(p["visible_word_count"] for p in ok_pages) / len(ok_pages)
        any_spa = any(p["is_js_only_spa_shell"] for p in ok_pages)
        spa_pages = [p["url"] for p in ok_pages if p["is_js_only_spa_shell"]]

        if any_spa:
            issues.append(
                {
                    "severity": "critical",
                    "category": "content_citability",
                    "title": "Client-side JS-only SPA shell detected (poor crawler readability)",
                    "evidence": f"spa_pages={spa_pages}, homepage_visible_words={homepage.get('visible_word_count', 0)}",
                    "recommended_fix": "Enable Server-Side Rendering (SSR) or Static Site Generation (SSG) so full HTML content is present in the initial HTTP response.",
                }
            )
            if avg_words >= 100:
                citability_score += 2
        elif avg_words >= 300:
            citability_score += 6
        elif avg_words >= 100:
            citability_score += 4
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Thin visible text content across audited pages",
                    "evidence": f"avg_visible_word_count={round(avg_words, 1)} across {len(ok_pages)} page(s)",
                    "recommended_fix": "Expand core pages with clear, substantive prose (>=300 words) including definitions, specifications, and factual answers.",
                }
            )
        else:
            citability_score += 1
            issues.append(
                {
                    "severity": "high",
                    "category": "content_citability",
                    "title": "Very low visible word count in raw HTML",
                    "evidence": f"avg_visible_word_count={round(avg_words, 1)} across {len(ok_pages)} page(s)",
                    "recommended_fix": "Ensure substantive copy is rendered server-side in raw HTML rather than injected via JavaScript or images.",
                }
            )

        # Metadata checks on homepage (5 pts)
        if homepage.get("title"):
            citability_score += 1
        else:
            issues.append(
                {
                    "severity": "high",
                    "category": "content_citability",
                    "title": "Homepage missing <title> tag",
                    "evidence": "title=None",
                    "recommended_fix": "Add a descriptive, unique <title> tag to the homepage.",
                }
            )

        if homepage.get("meta_description"):
            citability_score += 1
        else:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Homepage missing meta description",
                    "evidence": "meta_description=None",
                    "recommended_fix": "Add a concise <meta name=\"description\" content=\"...\"> summarizing the site's purpose.",
                }
            )

        if homepage.get("canonical"):
            citability_score += 1
        else:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Homepage missing canonical link tag",
                    "evidence": "canonical=None",
                    "recommended_fix": "Add <link rel=\"canonical\" href=\"...\"> to prevent duplicate-URL dilution across http/https/www variants.",
                }
            )

        if homepage.get("lang"):
            citability_score += 1
        else:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Missing lang attribute on <html> element",
                    "evidence": "html[lang]=None",
                    "recommended_fix": "Set `<html lang=\"en\">` (or appropriate BCP-47 language code) on the root element.",
                }
            )

        if homepage.get("opengraph"):
            citability_score += 1
        else:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Missing OpenGraph metadata tags",
                    "evidence": "opengraph={}",
                    "recommended_fix": "Add og:title, og:description, og:type, and og:url meta tags for social and AI preview parsers.",
                }
            )

        # Headings hierarchy (4 pts)
        total_h1 = sum(len(p["headings"]["h1"]) for p in ok_pages)
        total_h2_h3 = sum(len(p["headings"]["h2"]) + len(p["headings"]["h3"]) for p in ok_pages)
        if total_h1 > 0:
            citability_score += 2
        else:
            issues.append(
                {
                    "severity": "high",
                    "category": "content_citability",
                    "title": "No <h1> heading found on audited pages",
                    "evidence": "total_h1=0",
                    "recommended_fix": "Include a single descriptive <h1> heading on each page stating the primary topic.",
                }
            )
        if total_h2_h3 > 0:
            citability_score += 2
        else:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "No <h2>/<h3> subheading structure detected",
                    "evidence": "total_h2_h3=0",
                    "recommended_fix": "Organize content into scannable sections using hierarchical <h2> and <h3> headings.",
                }
            )

        # Question-format headings (3 pts) — count only headings inside primary
        # content (UI chrome widgets/search boxes/nav/forms excluded).
        total_q = sum(
            len(p.get("main_content", {}).get("question_headings", [])) for p in ok_pages
        )
        if total_q >= 3:
            citability_score += 3
        elif total_q >= 1:
            citability_score += 2
        else:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "No question-format headings for AI answer extraction",
                    "evidence": f"main_content question_headings={total_q}",
                    "recommended_fix": "Use clear question-style H2/H3 headings (e.g. 'How does X work?') paired with concise direct answers.",
                }
            )

        # Answer-First lead paragraph: primary pages without a concise 30-80 word
        # lead paragraph in their main content.
        pages_missing_lead = [
            p["url"]
            for p in ok_pages
            if p.get("main_content", {}).get("word_count", 0) > 0
            and not p.get("main_content", {}).get("has_answer_first_lead")
        ]
        if pages_missing_lead:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Primary pages lack an Answer-First lead paragraph",
                    "evidence": (
                        f"{len(pages_missing_lead)}/{len(ok_pages)} pages lack a "
                        f"{ANSWER_FIRST_MIN_WORDS}-{ANSWER_FIRST_MAX_WORDS} word "
                        "answer-first lead: " + "; ".join(pages_missing_lead[:5])
                    ),
                    "recommended_fix": "Open each primary page (<main>/<article>) with a concise 30-80 word answer block that directly answers the page's primary question before supporting detail.",
                }
        )

        # Verifiable statistics / quantitative signals and external references:
        # primary content with zero stats or zero outbound reference links.
        pages_thin_citations = [
            p["url"]
            for p in ok_pages
            if p.get("main_content", {}).get("word_count", 0) > 0
            and (
                p.get("main_content", {}).get("stats_count", 0) == 0
                or p.get("main_content", {}).get("external_links_count", 0) == 0
            )
        ]
        if pages_thin_citations:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Primary content lacks verifiable statistics or external references",
                    "evidence": (
                        f"{len(pages_thin_citations)}/{len(ok_pages)} pages have "
                        "stats_count=0 or external_links_count=0: "
                        + "; ".join(pages_thin_citations[:5])
                    ),
                    "recommended_fix": "Add quantitative signals (percentages, currency, years, multipliers) and outbound links to high-trust sources (.gov, .edu, Wikipedia, arXiv, DOI, W3C, IETF, MDN, GitHub) inside primary content.",
                }
        )

        # Lists & tables (4 pts)
        total_lists = sum(p["lists_count"] for p in ok_pages)
        total_tables = sum(p["tables_count"] for p in ok_pages)
        if total_lists > 0:
            citability_score += 2
        if total_tables > 0:
            citability_score += 2
        if total_lists == 0 and total_tables == 0:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Lack of structured lists or comparison tables",
                    "evidence": "lists_count=0, tables_count=0",
                    "recommended_fix": "Present key specs, steps, and comparisons using semantic <ul>/<ol> lists and <table> elements.",
                }
            )

        # Semantic landmarks (3 pts)
        total_main = sum(p["semantic_tags"]["main"] for p in ok_pages)
        total_article = sum(p["semantic_tags"]["article"] for p in ok_pages)
        if total_main > 0:
            citability_score += 2
        if total_article > 0:
            citability_score += 1
        if total_main == 0 and total_article == 0:
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Missing <main> and <article> semantic landmarks",
                    "evidence": "main=0, article=0",
                    "recommended_fix": "Wrap primary page content in <main> and standalone posts/entries in <article> so extractors isolate core prose from chrome.",
                }
            )

        # Duplicate visible word counts (possible shared shell / duplicate content)
        word_count_map: dict[int, list[str]] = {}
        for p in ok_pages:
            wc = p["visible_word_count"]
            if wc > 50:
                word_count_map.setdefault(wc, []).append(p["url"])
        duplicate_groups = {
            wc: urls for wc, urls in word_count_map.items() if len(urls) > 1
        }
        if duplicate_groups:
            evidence = "; ".join(
                f"{wc} words -> {', '.join(urls)}"
                for wc, urls in sorted(duplicate_groups.items())
            )
            issues.append(
                {
                    "severity": "medium",
                    "category": "content_citability",
                    "title": "Identical visible word counts across multiple audited pages",
                    "evidence": evidence,
                    "recommended_fix": "Confirm these pages are not sharing a duplicated shell or boilerplate; give each page unique, substantive prose so AI extractors see distinct value instead of near-duplicate content.",
                }
            )

    # --- 5. freshness_trust (10 pts) ---
    freshness_score = 0
    has_html_or_http_date = any(
        bool(p["date_signals"]["time_elements"])
        or bool(p["date_signals"]["meta_dates"])
        or bool(p["date_signals"]["http_last_modified"])
        for p in ok_pages
    )
    if has_html_or_http_date:
        freshness_score += 3
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "freshness_trust",
                "title": "No <time>, meta date, or Last-Modified freshness signals",
                "evidence": "time_elements=[], meta_dates={}, http_last_modified=None",
                "recommended_fix": "Expose machine-readable <time datetime=\"YYYY-MM-DD\"> tags, article:modified_time meta tags, and HTTP Last-Modified headers.",
            }
        )

    if schema_summary["date_modified"]:
        freshness_score += 2
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "freshness_trust",
                "title": "No dateModified signal in JSON-LD schema",
                "evidence": "json_ld.date_modified=[]",
                "recommended_fix": "Include ISO-8601 `dateModified` and `datePublished` fields in Article/WebPage JSON-LD schema.",
            }
        )

    has_author = bool(schema_summary["authors"]) or any(bool(p.get("meta_author")) for p in ok_pages)
    if has_author:
        freshness_score += 2
    else:
        issues.append(
            {
                "severity": "medium",
                "category": "freshness_trust",
                "title": "No explicit author attribution in schema or meta tags",
                "evidence": "json_ld.authors=[], meta_author=None",
                "recommended_fix": "Add explicit `author` attribution (Person/Organization) in JSON-LD and `<meta name=\"author\">` to strengthen E-E-A-T trust.",
            }
        )

    final_hp_url = homepage.get("final_url", "")
    if final_hp_url.startswith("https://"):
        freshness_score += 2
    else:
        issues.append(
            {
                "severity": "high",
                "category": "freshness_trust",
                "title": "Site not served over HTTPS",
                "evidence": f"final_url={final_hp_url}",
                "recommended_fix": "Serve all pages over HTTPS with HTTP->HTTPS 301 redirects.",
            }
        )

    if homepage.get("canonical") and homepage["canonical"].startswith("https://"):
        freshness_score += 1

    total_score = crawl_score + llms_score + schema_score + citability_score + freshness_score

    severity_rank = {"critical": 0, "high": 1, "medium": 2}
    issues.sort(key=lambda item: (severity_rank.get(item["severity"], 9), item["category"], item["title"]))

    score_obj = {
        "total": total_score,
        "max": 100,
        "breakdown": {
            "ai_crawlability": {"score": crawl_score, "max": 25},
            "llms_readiness": {"score": llms_score, "max": 15},
            "structured_data": {"score": schema_score, "max": 25},
            "content_citability": {"score": citability_score, "max": 25},
            "freshness_trust": {"score": freshness_score, "max": 10},
        },
    }
    return score_obj, issues


# ---------------------------------------------------------------------------
# Orchestration & Output Formatting
# ---------------------------------------------------------------------------


def _competitor_advantages(target: dict[str, Any], competitor: dict[str, Any]) -> list[str]:
    """Concrete capabilities where the competitor outscores the target."""
    advantages: list[str] = []
    t_disc = target["ai_discovery_files"]
    c_disc = competitor["ai_discovery_files"]
    t_robots = target["ai_crawler_access"]
    c_robots = competitor["ai_crawler_access"]
    t_jld = target["json_ld_audit"]
    c_jld = competitor["json_ld_audit"]
    t_pages = [p for p in target["html_readability"]["pages"] if p.get("ok")]
    c_pages = [p for p in competitor["html_readability"]["pages"] if p.get("ok")]

    if c_disc["llms_txt"]["exists"] and not t_disc["llms_txt"]["exists"]:
        advantages.append("Competitor has /llms.txt AI discovery file")
    if c_disc["llms_full_txt"]["exists"] and not t_disc["llms_full_txt"]["exists"]:
        advantages.append("Competitor has /llms-full.txt companion file")
    if c_disc["sitemap"]["exists"] and not t_disc["sitemap"]["exists"]:
        advantages.append("Competitor has a valid XML sitemap")

    for bot in CORE_SEARCH_BOTS:
        c_st = c_robots["bots"].get(bot, "unspecified")
        t_st = t_robots["bots"].get(bot, "unspecified")
        if c_st == "allowed" and t_st != "allowed":
            advantages.append(f"Competitor explicitly allows {bot} in /robots.txt")
            break

    if c_jld["has_faq_page"] and not t_jld["has_faq_page"]:
        advantages.append("Competitor has FAQPage schema")
    if c_jld["same_as_links"] and not t_jld["same_as_links"]:
        advantages.append("Competitor has sameAs entity disambiguation links")

    t_has_lead = any(p.get("main_content", {}).get("has_answer_first_lead") for p in t_pages)
    c_has_lead = any(p.get("main_content", {}).get("has_answer_first_lead") for p in c_pages)
    if c_has_lead and not t_has_lead:
        advantages.append("Competitor has an Answer-First lead paragraph on primary pages")

    t_has_cite = any(
        p.get("main_content", {}).get("stats_count", 0) > 0
        or p.get("main_content", {}).get("external_links_count", 0) > 0
        for p in t_pages
    )
    c_has_cite = any(
        p.get("main_content", {}).get("stats_count", 0) > 0
        or p.get("main_content", {}).get("external_links_count", 0) > 0
        for p in c_pages
    )
    if c_has_cite and not t_has_cite:
        advantages.append("Competitor cites verifiable statistics and/or authority outbound links")

    return advantages


def _build_comparison(target: dict[str, Any], competitor: dict[str, Any]) -> dict[str, Any]:
    """Build a competitor comparison object from two audit reports."""
    t_score = target["score"]["total"]
    c_score = competitor["score"]["total"]
    t_breakdown = target["score"]["breakdown"]
    c_breakdown = competitor["score"]["breakdown"]

    category_deltas: dict[str, dict[str, int]] = {}
    for key in t_breakdown:
        ts = t_breakdown[key]["score"]
        cs = c_breakdown[key]["score"]
        category_deltas[key] = {"target": ts, "competitor": cs, "delta": ts - cs}

    return {
        "target_score": t_score,
        "competitor_score": c_score,
        "score_delta": t_score - c_score,
        "category_deltas": category_deltas,
        "competitor_advantages": _competitor_advantages(target, competitor),
    }


def run_audit(raw_url: str, max_pages: int = 5, timeout: float = 10.0, compare_url: str | None = None) -> dict[str, Any]:
    """Execute the full deterministic GEO audit against the target URL."""
    normalized_url = normalize_url(raw_url)
    homepage = analyze_html_page(normalized_url, timeout=timeout, is_homepage=True)

    effective_base_url = homepage.get("final_url") or normalized_url
    origin = get_origin(effective_base_url)
    target_path = urllib.parse.urlsplit(effective_base_url).path or "/"

    robots = audit_robots_txt(origin=origin, target_path=target_path, timeout=timeout)
    discovery = audit_discovery_files(
        origin=origin,
        homepage_final_url=effective_base_url,
        robots_sitemaps=robots["sitemaps"],
        max_pages=max_pages,
        timeout=timeout,
    )

    # Audit homepage plus up to max_pages sampled internal pages
    sampled_targets = list(discovery["sitemap"]["sampled_urls"][:max_pages])

    # Fallback to internal links discovered on homepage if sitemap had no sampled URLs
    sampling_source = "sitemap" if sampled_targets else "none"
    if not sampled_targets and max_pages > 0 and homepage.get("discovered_internal_links"):
        sampled_targets = _select_key_internal_urls(
            homepage["discovered_internal_links"],
            origin=origin,
            homepage_final_url=effective_base_url,
            max_pages=max_pages,
        )
        if sampled_targets:
            sampling_source = "homepage_links"

    pages: list[dict[str, Any]] = [homepage]
    for sub_url in sampled_targets:
        pages.append(analyze_html_page(sub_url, timeout=timeout, is_homepage=False))

    # Strip large internal link list from final JSON report to keep output clean
    for p in pages:
        p.pop("discovered_internal_links", None)

    schema_summary = aggregate_json_ld(pages)
    score, issues = compute_score_and_issues(
        robots=robots,
        discovery=discovery,
        pages=pages,
        schema_summary=schema_summary,
    )

    report = {
        "target": {
            "input_url": raw_url,
            "normalized_url": normalized_url,
            "final_url": effective_base_url,
            "origin": origin,
            "max_pages": max_pages,
            "pages_audited": len(pages),
            "sampling_source": sampling_source,
        },
        "score": score,
        "ai_crawler_access": robots,
        "ai_discovery_files": discovery,
        "html_readability": {
            "pages": pages,
        },
        "json_ld_audit": schema_summary,
        "issues": issues,
    }

    if compare_url:
        try:
            comp_normalized = normalize_url(compare_url)
            comp_report = run_audit(comp_normalized, max_pages=max_pages, timeout=timeout)
            report["comparison"] = _build_comparison(report, comp_report)
        except ValueError as exc:
            report["comparison"] = {
                "target_score": score["total"],
                "competitor_score": None,
                "score_delta": None,
                "category_deltas": {},
                "competitor_advantages": [f"Could not audit competitor: {exc}"],
            }

    return report


def format_pretty_report(report: dict[str, Any]) -> str:
    """Format the audit JSON into a concise human-readable terminal report."""
    lines: list[str] = []
    target = report["target"]
    score = report["score"]
    breakdown = score["breakdown"]

    lines.append("=" * 72)
    lines.append(f"OPEN-GEO AUDIT REPORT | Score: {score['total']}/{score['max']}")
    lines.append(f"Target: {target['final_url']} (pages audited: {target['pages_audited']})")
    lines.append("=" * 72)

    lines.append("\n[Score Breakdown]")
    for key, label in (
        ("ai_crawlability", "AI Crawlability "),
        ("llms_readiness", "LLMs Readiness  "),
        ("structured_data", "Structured Data "),
        ("content_citability", "Content Citability"),
        ("freshness_trust", "Freshness & Trust"),
    ):
        part = breakdown[key]
        lines.append(f"  - {label:18s}: {part['score']:2d} / {part['max']:2d}")

    robots = report["ai_crawler_access"]
    lines.append(f"\n[1. AI Crawler Access] (/robots.txt status={robots['status']}, exists={robots['exists']})")
    bot_pairs = [f"{bot}={st}" for bot, st in robots["bots"].items()]
    lines.append("  Bots: " + ", ".join(bot_pairs[:5]))
    lines.append("        " + ", ".join(bot_pairs[5:]))
    lines.append(f"  Sitemaps in robots.txt: {len(robots['sitemaps'])}")

    disc = report["ai_discovery_files"]
    llms = disc["llms_txt"]
    llms_full = disc["llms_full_txt"]
    sm = disc["sitemap"]
    lines.append("\n[2. AI Discovery Files]")
    lines.append(
        f"  - /llms.txt      : exists={llms['exists']} (status={llms['status']}, "
        f"headings={llms['headings_count']}, links={llms['links_count']})"
    )
    llms_full_meta = (
        f"status={llms_full['status']}, size={llms_full['size_bytes']}B"
        if llms_full["exists"]
        else f"status={llms_full['status']}"
    )
    lines.append(f"  - /llms-full.txt : exists={llms_full['exists']} ({llms_full_meta})")
    lines.append(
        f"  - /sitemap.xml   : exists={sm['exists']} (status={sm['status']}, urls={sm['url_count']}, sampled={len(sm['sampled_urls'])})"
    )

    lines.append("\n[3. HTML & SSR Readability]")
    for p in report["html_readability"]["pages"]:
        tag = "HOME" if p["is_homepage"] else "PAGE"
        lines.append(
            f"  - [{tag}] {p['final_url']} | status={p['status']} | words={p['visible_word_count']} "
            f"| spa_shell={p['is_js_only_spa_shell']} | q_headings={p['question_headings_count']}"
        )

    ok_pages_pp = [p for p in report["html_readability"]["pages"] if p.get("ok")]
    answer_first_pages = sum(
        1 for p in ok_pages_pp if p.get("main_content", {}).get("has_answer_first_lead")
    )
    total_stats = sum(
        p.get("main_content", {}).get("stats_count", 0) for p in ok_pages_pp
    )
    total_ext_links = sum(
        p.get("main_content", {}).get("external_links_count", 0) for p in ok_pages_pp
    )
    total_auth_links = sum(
        p.get("main_content", {}).get("authority_outbound_links", 0)
        for p in ok_pages_pp
    )
    lines.append(
        "  [Main Content & Citation Signals] "
        f"answer_first_leads={answer_first_pages}/{len(ok_pages_pp)} pages | "
        f"stats_signals={total_stats} | external_links={total_ext_links} | "
        f"authority_links={total_auth_links}"
    )

    jld = report["json_ld_audit"]
    lines.append("\n[4. JSON-LD Schema Audit]")
    lines.append(
        f"  - Valid blocks: {jld['valid_blocks_count']} (invalid: {jld['invalid_blocks_count']}) "
        f"| Types: {', '.join(jld['detected_types']) or 'None'}"
    )
    lines.append(
        f"  - Org/Person={jld['has_organization_or_person']} | sameAs={len(jld['same_as_links'])} "
        f"| FAQPage={jld['has_faq_page']} | Article/Product={jld['has_article_or_product']}"
    )

    issues = report["issues"]
    lines.append(f"\n[5. Prioritized Findings ({len(issues)})]")
    if not issues:
        lines.append("  No issues detected.")
    else:
        for idx, issue in enumerate(issues, 1):
            lines.append(
                f"  {idx}. [{issue['severity'].upper()}] ({issue['category']}) {issue['title']}"
            )
            lines.append(f"     Evidence: {issue['evidence']}")
            lines.append(f"     Fix:      {issue['recommended_fix']}")

    comp = report.get("comparison")
    if comp:
        lines.append("\n[6. Competitor Comparison]")
        lines.append(
            f"  Target score : {comp['target_score']}/100 | Competitor score : {comp['competitor_score']}/100 | Delta : {comp['score_delta']:+d}"
        )
        lines.append("  Pillar               | Target | Competitor | Delta")
        lines.append("  -------------------- | ------ | ---------- | -----")
        for key, label in (
            ("ai_crawlability", "AI Crawlability"),
            ("llms_readiness", "LLMs Readiness"),
            ("structured_data", "Structured Data"),
            ("content_citability", "Content Citability"),
            ("freshness_trust", "Freshness & Trust"),
        ):
            cd = comp["category_deltas"].get(key)
            if cd:
                lines.append(
                    f"  {label:18s} | {cd['target']:6d} | {cd['competitor']:10d} | {cd['delta']:+6d}"
                )
        if comp["competitor_advantages"]:
            lines.append("  Competitor advantages:")
            for adv in comp["competitor_advantages"]:
                lines.append(f"    - {adv}")

    return "\n".join(lines)


def build_llms_txt(report: dict[str, Any]) -> str:
    """Generate a spec-compliant llms.txt from real audited metadata only.

    Content is derived strictly from the target's homepage metadata and the
    real URLs found in the sitemap (grouped by first URL path segment). No
    URLs are ever invented.
    """
    target = report["target"]
    pages = report["html_readability"]["pages"]
    homepage = pages[0] if pages else {}
    origin = target["origin"]
    title = homepage.get("title") or origin
    description = homepage.get("meta_description") or ""

    sitemap_urls: list[str] = list(report["ai_discovery_files"]["sitemap"].get("urls", []))

    # Group URLs by first path segment (root/home page gets its own group).
    groups: dict[str, list[str]] = {}
    order: list[str] = []
    for u in sitemap_urls:
        path = urllib.parse.urlsplit(u).path.strip("/")
        seg = path.split("/")[0] if path else ""
        if seg not in groups:
            groups[seg] = []
            order.append(seg)
        groups[seg].append(u)

    def label_for(url: str) -> str:
        path = urllib.parse.urlsplit(url).path.strip("/")
        if not path:
            return "Home"
        label = path.rstrip("/").split("/")[-1]
        return label.replace("-", " ").replace("_", " ").title() or "Home"

    def section_title(seg: str) -> str:
        if not seg:
            return "Home"
        return seg.replace("-", " ").replace("_", " ").title()

    order.sort(key=lambda s: (s != "", s))

    lines: list[str] = []
    lines.append(f"# {title}")
    lines.append("")
    if description:
        lines.append(f"> {description}")
        lines.append("")
    lines.append(f"Source: {origin}")
    lines.append("")

    for seg in order:
        lines.append(f"## {section_title(seg)}")
        lines.append("")
        for u in groups[seg]:
            lines.append(f"- [{label_for(u)}]({u})")
        lines.append("")

    return "\n".join(lines)


def format_markdown_report(report: dict[str, Any]) -> str:
    """Generate a shareable Markdown GEO audit report."""
    lines: list[str] = []
    target = report["target"]
    score = report["score"]
    breakdown = score["breakdown"]
    pages = report["html_readability"]["pages"]
    ok_pages = [p for p in pages if p.get("ok")]

    lines.append("# Open-Geo Audit Report")
    lines.append("")
    lines.append(f"- **Target:** {target['final_url']}")
    lines.append(f"- **Input:** {target['input_url']}")
    lines.append(f"- **Pages audited:** {target['pages_audited']}")
    lines.append(f"- **Overall GEO score:** {score['total']}/{score['max']}")
    lines.append("")

    lines.append("## Scorecard")
    lines.append("")
    lines.append("| Pillar | Score | Max |")
    lines.append("|--------|-------|-----|")
    for key, label in (
        ("ai_crawlability", "AI Crawlability"),
        ("llms_readiness", "LLMs Readiness"),
        ("structured_data", "Structured Data"),
        ("content_citability", "Content Citability"),
        ("freshness_trust", "Freshness & Trust"),
    ):
        part = breakdown[key]
        lines.append(f"| {label} | {part['score']} | {part['max']} |")
    lines.append("")

    lines.append("## Main Content & Citation Signals")
    lines.append("")
    answer_first = sum(1 for p in ok_pages if p.get("main_content", {}).get("has_answer_first_lead"))
    total_stats = sum(p.get("main_content", {}).get("stats_count", 0) for p in ok_pages)
    total_ext = sum(p.get("main_content", {}).get("external_links_count", 0) for p in ok_pages)
    total_auth = sum(p.get("main_content", {}).get("authority_outbound_links", 0) for p in ok_pages)
    lines.append(f"- **Answer-First lead pages:** {answer_first}/{len(ok_pages)}")
    lines.append(f"- **Quantitative/stat signals:** {total_stats}")
    lines.append(f"- **External outbound links:** {total_ext}")
    lines.append(f"- **Authority outbound links:** {total_auth}")
    lines.append("")

    lines.append("## Per-Page Main Content")
    lines.append("")
    lines.append("| Page | Words | Question Headings | Lead Words | Answer-First | Stats | External Links | Authority Links |")
    lines.append("|------|-------|-------------------|------------|--------------|-------|----------------|-----------------|")
    for p in ok_pages:
        mc = p.get("main_content", {})
        lines.append(
            f"| {p['final_url']} | {mc.get('word_count', 0)} | {len(mc.get('question_headings', []))} "
            f"| {mc.get('lead_paragraph_words', 0)} | {mc.get('has_answer_first_lead', False)} "
            f"| {mc.get('stats_count', 0)} | {mc.get('external_links_count', 0)} | {mc.get('authority_outbound_links', 0)} |"
        )
    lines.append("")

    lines.append("## Prioritized Issues")
    lines.append("")
    issues = report["issues"]
    if not issues:
        lines.append("No issues detected.")
    else:
        for idx, issue in enumerate(issues, 1):
            lines.append(f"### {idx}. [{issue['severity'].upper()}] {issue['title']}")
            lines.append(f"- **Category:** {issue['category']}")
            lines.append(f"- **Evidence:** {issue['evidence']}")
            lines.append(f"- **Recommended fix:** {issue['recommended_fix']}")
            lines.append("")
    if issues:
        lines.pop()  # remove trailing blank from last issue

    comp = report.get("comparison")
    if comp:
        lines.append("")
        lines.append("## Competitor Comparison")
        lines.append("")
        lines.append(f"- **Target score:** {comp['target_score']}/100")
        lines.append(f"- **Competitor score:** {comp['competitor_score']}/100")
        lines.append(f"- **Score delta:** {comp['score_delta']:+d}")
        lines.append("")
        lines.append("| Pillar | Target | Competitor | Delta |")
        lines.append("|--------|--------|------------|-------|")
        for key, label in (
            ("ai_crawlability", "AI Crawlability"),
            ("llms_readiness", "LLMs Readiness"),
            ("structured_data", "Structured Data"),
            ("content_citability", "Content Citability"),
            ("freshness_trust", "Freshness & Trust"),
        ):
            cd = comp["category_deltas"].get(key)
            if cd:
                lines.append(f"| {label} | {cd['target']} | {cd['competitor']} | {cd['delta']:+d} |")
        lines.append("")
        if comp["competitor_advantages"]:
            lines.append("### Competitor advantages")
            lines.append("")
            for adv in comp["competitor_advantages"]:
                lines.append(f"- {adv}")

    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Run a deterministic Generative Engine Optimization (GEO) audit on a URL."
    )
    parser.add_argument("url", help="Target website URL (e.g., https://example.com)")
    parser.add_argument(
        "--max-pages",
        type=int,
        default=5,
        help="Maximum sampled internal pages to audit in addition to homepage (default: 5)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="HTTP request timeout in seconds (default: 10)",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Print a concise human-readable terminal report instead of JSON",
    )
    parser.add_argument(
        "--compare",
        metavar="URL",
        help="Also audit a competitor URL and include a side-by-side comparison",
    )
    parser.add_argument(
        "--export-llms",
        metavar="FILEPATH",
        help="Generate and write a spec-compliant llms.txt to this file path",
    )
    parser.add_argument(
        "--report",
        metavar="FILEPATH",
        help="Generate and write a Markdown GEO audit report to this file path",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.max_pages < 0:
        parser.error("--max-pages must be non-negative")
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    try:
        report = run_audit(
            args.url,
            max_pages=args.max_pages,
            timeout=args.timeout,
            compare_url=args.compare,
        )
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 2

    if args.pretty:
        print(format_pretty_report(report))
    else:
        print(json.dumps(report, indent=2, ensure_ascii=False))

    # Optional file exports (independent of --pretty / JSON output).
    if args.export_llms:
        llms_text = build_llms_txt(report)
        with open(args.export_llms, "w", encoding="utf-8") as fh:
            fh.write(llms_text)
    if args.report:
        md_text = format_markdown_report(report)
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(md_text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

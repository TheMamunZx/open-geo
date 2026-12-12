"""Offline unit tests for the open-geo GEO audit engine.

Uses only the Python 3 standard library (unittest, tempfile, pathlib, json).
Zero network calls. Zero pip dependencies.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

# Make the audit engine importable from the repo root.
sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "skills" / "open-geo" / "scripts")
)

import geo_audit  # noqa: E402  (import after path insert)

AI_BOTS = geo_audit.AI_BOTS
CORE_SEARCH_BOTS = geo_audit.CORE_SEARCH_BOTS


# ---------------------------------------------------------------------------
# Helpers to build synthetic inputs
# ---------------------------------------------------------------------------

CHROME_HTML = """<!doctype html>
<html lang="en"><head><title>Test Page</title></head><body>
<nav><h2>What is the nav widget question?</h2><p>Nav chrome text.</p></nav>
<header><h3>How does the header work?</h3></header>
<footer><h2>What is the footer question?</h2></footer>
<aside><h3>How does the aside work?</h3></aside>
<form><h2>What is the form question?</h2></form>
<main>
  <h2>What is the real answer?</h2>
  <p>This is the lead paragraph. It contains enough words to be a substantive lead paragraph for testing purposes here now.</p>
  <p>In 2024, revenue hit 42% and costs were $1,200 while scale reached 3x over 2023.</p>
  <a href="https://wikipedia.org/wiki/Physics">Wikipedia</a>
  <a href="https://example.gov/page">gov</a>
  <a href="https://nottrusted.example.com">not trusted</a>
  <a href="/internal-page">internal</a>
</main>
</body></html>"""

ANSWER_FIRST_HTML = """<html><body><main>
  <h2>What is open-geo?</h2>
  <p>Open-geo is a zero-dependency GEO audit engine that scores websites 0-100 across five AI search visibility pillars using only the Python standard library and real audited metadata.</p>
</main></body></html>"""

SHORT_LEAD_HTML = """<html><body><main>
  <p>Short lead.</p>
</main></body></html>"""


def _main_content_from_html(html_text: str, final_url: str = "https://example.com/") -> dict:
    """Feed HTML to the parser and return the main_content dict."""
    parser = geo_audit._GeoHTMLParser()
    parser.feed(html_text)
    parser.close()
    return geo_audit._build_main_content(parser, final_url)


def _minimal_page(
    word_count: int = 500,
    main_content: dict | None = None,
) -> dict:
    return {
        "ok": True,
        "url": "https://example.com/",
        "final_url": "https://example.com/",
        "visible_word_count": word_count,
        "is_js_only_spa_shell": False,
        "title": "Test Page",
        "meta_description": "A test page.",
        "canonical": "https://example.com/",
        "lang": "en",
        "opengraph": {"og:title": "Test Page"},
        "headings": {"h1": ["Test Page"], "h2": ["What is X?"], "h3": []},
        "question_headings_count": 1,
        "lists_count": 1,
        "tables_count": 1,
        "semantic_tags": {"main": 1, "article": 1, "section": 0, "nav": 0},
        "date_signals": {"time_elements": [], "meta_dates": {}, "http_last_modified": None},
        "main_content": main_content or {
            "question_headings": ["What is X?"],
            "has_answer_first_lead": True,
            "stats_count": 3,
            "external_links_count": 2,
            "word_count": word_count,
        },
    }


def _minimal_report(
    score_total: int = 80,
    breakdown: dict | None = None,
    llms_exists: bool = True,
    robots_allowed: bool = True,
    faq: bool = True,
    sameas: bool = True,
    lead: bool = True,
    cite: bool = True,
    comparison: bool = False,
) -> dict:
    if breakdown is None:
        breakdown = {
            k: {"score": 5, "max": 5} for k in ["ai_crawlability", "llms_readiness", "structured_data", "content_citability", "freshness_trust"]
        }
    pages = [_minimal_page(main_content={
        "question_headings": ["What is X?"] if lead else [],
        "has_answer_first_lead": lead,
        "stats_count": 3 if cite else 0,
        "external_links_count": 1 if cite else 0,
        "word_count": 500,
    })]
    report = {
        "target": {"input_url": "https://example.com/", "final_url": "https://example.com/", "origin": "https://example.com", "pages_audited": 1},
        "score": {"total": score_total, "max": 100, "breakdown": breakdown},
        "ai_discovery_files": {
            "llms_txt": {"exists": llms_exists, "headings_count": 1, "links_count": 1},
            "llms_full_txt": {"exists": True},
            "sitemap": {"exists": True, "urls": ["https://example.com/", "https://example.com/about/"]},
        },
        "ai_crawler_access": {
            "exists": True,
            "sitemaps": ["https://example.com/sitemap.xml"],
            "bots": {bot: ("allowed" if robots_allowed else "unspecified") for bot in AI_BOTS},
        },
        "json_ld_audit": {
            "valid_blocks_count": 1,
            "invalid_blocks_count": 0,
            "parse_errors": [],
            "detected_types": ["Organization", "Article"],
            "has_organization_or_person": True,
            "same_as_links": ["https://example.com/sameAs"] if sameas else [],
            "has_faq_page": faq,
            "has_article_or_product": True,
            "authors": ["Test Author"],
            "date_modified": ["2024-01-01"],
            "date_published": ["2024-01-01"],
        },
        "html_readability": {"pages": pages},
        "issues": [],
    }
    if comparison:
        report["comparison"] = {
            "target_score": score_total,
            "competitor_score": 60,
            "score_delta": score_total - 60,
            "category_deltas": {
                "ai_crawlability": {"target": 5, "competitor": 4, "delta": 1},
            },
            "competitor_advantages": ["Competitor has /llms.txt"],
        }
    return report


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestHelpers(unittest.TestCase):
    def test_normalize_url_defaults_to_https(self):
        self.assertEqual(geo_audit.normalize_url("example.com"), "https://example.com/")
        self.assertEqual(geo_audit.normalize_url("https://example.com"), "https://example.com/")

    def test_get_origin(self):
        self.assertEqual(geo_audit.get_origin("https://example.com/path"), "https://example.com")

    def test_is_same_site_ignores_www(self):
        self.assertTrue(geo_audit.is_same_site("https://www.example.com/a", "https://example.com/b"))
        self.assertFalse(geo_audit.is_same_site("https://example.com/", "https://other.com/"))

    def test_is_question_heading(self):
        self.assertTrue(geo_audit.is_question_heading("What is open-geo?"))
        self.assertTrue(geo_audit.is_question_heading("How does it work"))
        self.assertFalse(geo_audit.is_question_heading("Introduction"))
        self.assertFalse(geo_audit.is_question_heading(""))

    def test_looks_like_html_rejects_soft_404(self):
        self.assertTrue(geo_audit.looks_like_html("<html><body>hi</body></html>", "text/html"))
        self.assertFalse(geo_audit.looks_like_html("User-agent: *\nDisallow: /", "text/plain"))

    def test_empty_main_content_defaults(self):
        mc = geo_audit._empty_main_content()
        self.assertEqual(mc["word_count"], 0)
        self.assertEqual(mc["question_headings"], [])
        self.assertFalse(mc["has_answer_first_lead"])

    def test_stats_regex_detects_signals(self):
        text = "In 2024, revenue hit 42% and costs were $1,200 while scale reached 3x over 2023."
        self.assertGreaterEqual(len(geo_audit.STATS_RE.findall(text)), 4)

    def test_authority_host_detection(self):
        self.assertTrue(geo_audit._is_authority_host("example.gov"))
        self.assertTrue(geo_audit._is_authority_host("wikipedia.org"))
        self.assertTrue(geo_audit._is_authority_host("developer.mozilla.org"))
        self.assertTrue(geo_audit._is_authority_host("www.example.edu"))
        # Subdomains are not matched unless exact-domain/suffix per current implementation
        self.assertFalse(geo_audit._is_authority_host("en.wikipedia.org"))
        self.assertFalse(geo_audit._is_authority_host("nottrusted.example.com"))


class TestRobotsTxtParsing(unittest.TestCase):
    def test_explicit_ai_bot_allow_and_block(self):
        content = (
            "User-agent: OAI-SearchBot\n"
            "Allow: /\n"
            "User-agent: GPTBot\n"
            "Disallow: /\n"
        )
        parsed = geo_audit.parse_robots_txt(content, target_path="/")
        self.assertEqual(parsed["bots"]["OAI-SearchBot"], "allowed")
        self.assertEqual(parsed["bots"]["GPTBot"], "blocked")

    def test_unspecified_retrieval_bot(self):
        content = "User-agent: *\nDisallow: /private\n"
        parsed = geo_audit.parse_robots_txt(content, target_path="/")
        # Core retrieval bots have no explicit rule -> unspecified
        for bot in ["OAI-SearchBot", "ChatGPT-User", "PerplexityBot", "Googlebot"]:
            self.assertEqual(parsed["bots"][bot], "unspecified")

    def test_sitemap_extraction(self):
        content = "Sitemap: https://example.com/sitemap.xml\nUser-agent: *\nAllow: /\n"
        parsed = geo_audit.parse_robots_txt(content, target_path="/")
        self.assertIn("https://example.com/sitemap.xml", parsed["sitemaps"])

    def test_multiple_sitemaps_deduped(self):
        content = (
            "Sitemap: https://example.com/sitemap.xml\n"
            "Sitemap: https://example.com/sitemap.xml\n"
        )
        parsed = geo_audit.parse_robots_txt(content, target_path="/")
        self.assertEqual(len(parsed["sitemaps"]), 1)


class TestUIChromeAwareHTML(unittest.TestCase):
    def test_chrome_question_headings_excluded_from_main_content(self):
        mc = _main_content_from_html(CHROME_HTML)
        # Chrome widget headings must NOT appear in main_content.question_headings
        self.assertNotIn("What is the nav widget question?", mc["question_headings"])
        self.assertNotIn("How does the header work?", mc["question_headings"])
        self.assertNotIn("What is the footer question?", mc["question_headings"])
        self.assertNotIn("How does the aside work?", mc["question_headings"])
        self.assertNotIn("What is the form question?", mc["question_headings"])
        # Primary content question heading IS counted
        self.assertIn("What is the real answer?", mc["question_headings"])
        # Global headings still include chrome headings (backward compatible signal)
        parser = geo_audit._GeoHTMLParser()
        parser.feed(CHROME_HTML)
        parser.close()
        all_h = parser.headings["h2"] + parser.headings["h3"]
        self.assertIn("What is the nav widget question?", all_h)

    def test_answer_first_lead_detection(self):
        mc = _main_content_from_html(ANSWER_FIRST_HTML)
        # 60 words -> within 30-80 range
        self.assertTrue(30 <= mc["lead_paragraph_words"] <= 80, mc["lead_paragraph_words"])
        self.assertTrue(mc["has_answer_first_lead"])
        self.assertLessEqual(len(mc["lead_paragraph_preview"]), 160)

    def test_short_lead_not_answer_first(self):
        mc = _main_content_from_html(SHORT_LEAD_HTML)
        self.assertEqual(mc["lead_paragraph_words"], 0)
        self.assertFalse(mc["has_answer_first_lead"])

    def test_stats_and_authority_links_in_primary_content(self):
        mc = _main_content_from_html(CHROME_HTML)
        self.assertGreaterEqual(mc["stats_count"], 4, mc)  # 2024, 42%, $1,200, 3x, 2023
        self.assertEqual(mc["external_links_count"], 3, mc)
        self.assertEqual(mc["authority_outbound_links"], 2, mc)  # wikipedia.org + example.gov

    def test_main_word_count_excludes_chrome(self):
        mc = _main_content_from_html(CHROME_HTML)
        # Primary content words only; nav/header/footer/aside/form excluded
        self.assertGreater(mc["word_count"], 0)
        self.assertLess(mc["word_count"], 100)


class TestSPASignals(unittest.TestCase):
    def test_empty_spa_root_detected(self):
        signals, is_spa = geo_audit._detect_spa_signals(
            [{"id": "root", "text_length": 5}], [], [], 50
        )
        self.assertTrue(is_spa)
        self.assertTrue(any("empty_spa_root" in s for s in signals))

    def test_noscript_js_warning_detected(self):
        signals, is_spa = geo_audit._detect_spa_signals(
            [{"id": "root", "text_length": 100}],
            ["Enable javascript to run this app."],
            [],
            50,
        )
        self.assertTrue(is_spa)
        self.assertTrue(any("noscript_requires_js" in s for s in signals))

    def test_high_word_count_not_spa(self):
        signals, is_spa = geo_audit._detect_spa_signals(
            [{"id": "root", "text_length": 500}], [], [], 500
        )
        self.assertFalse(is_spa)

    def test_low_words_with_two_scripts_records_signal(self):
        signals, is_spa = geo_audit._detect_spa_signals(
            [{"id": "root", "text_length": 100}], [], ["a.js", "b.js"], 50
        )
        self.assertTrue(any("low_visible_words" in s for s in signals))


class TestJSONLD(unittest.TestCase):
    def test_organization_with_sameas(self):
        block = json.dumps({
            "@type": "Organization",
            "name": "TestOrg",
            "sameAs": "https://example.com/sameAs",
        })
        result = geo_audit.audit_json_ld_blocks([block])
        self.assertEqual(result["valid_blocks_count"], 1)
        self.assertEqual(result["invalid_blocks_count"], 0)
        self.assertTrue(result["has_organization_or_person"])
        self.assertIn("https://example.com/sameAs", result["same_as_links"])

    def test_graph_and_array(self):
        block = json.dumps({
            "@graph": [
                {"@type": "FAQPage"},
                {"@type": "Article", "author": {"name": "Author"}},
            ]
        })
        result = geo_audit.audit_json_ld_blocks([block])
        self.assertTrue(result["has_faq_page"])
        self.assertIn("FAQPage", result["detected_types"])
        self.assertIn("Author", result["authors"])

    def test_invalid_json_resilience(self):
        result = geo_audit.audit_json_ld_blocks(["{not valid json", "{}"])
        self.assertEqual(result["valid_blocks_count"], 1)
        self.assertEqual(result["invalid_blocks_count"], 1)
        self.assertGreaterEqual(len(result["parse_errors"]), 1)

    def test_faqpage_detected(self):
        block = json.dumps({"@type": "FAQPage"})
        result = geo_audit.audit_json_ld_blocks([block])
        self.assertTrue(result["has_faq_page"])


class TestScoringAndComparison(unittest.TestCase):
    def test_compute_score_breakdown_keys(self):
        robots = {
            "exists": True,
            "sitemaps": ["https://example.com/sitemap.xml"],
            "bots": {bot: "allowed" for bot in AI_BOTS},
            "bot_details": {},
            "status": 200,
            "is_html_fallback": False,
            "error": None,
            "size_bytes": 100,
        }
        discovery = {
            "llms_txt": {"exists": True, "has_markdown_headings": True, "has_markdown_links": True, "headings_count": 1, "links_count": 1, "status": 200, "error": None, "is_html_fallback": False, "url": "x", "final_url": "x"},
            "llms_full_txt": {"exists": True, "status": 200, "size_bytes": 100, "is_html_fallback": False, "error": None, "url": "x", "final_url": "x"},
            "sitemap": {"exists": True, "url_count": 5, "status": 200, "is_html_fallback": False, "error": None, "url": "x", "final_url": "x"},
        }
        pages = [_minimal_page()]
        schema = {
            "valid_blocks_count": 1, "invalid_blocks_count": 0, "parse_errors": [],
            "detected_types": ["Organization", "Article"],
            "has_organization_or_person": True, "same_as_links": ["https://example.com/sameAs"],
            "has_faq_page": True, "has_article_or_product": True,
            "authors": ["Author"], "date_modified": ["2024-01-01"], "date_published": ["2024-01-01"],
        }
        score, issues = geo_audit.compute_score_and_issues(robots, discovery, pages, schema)
        self.assertEqual(set(score["breakdown"].keys()), {"ai_crawlability", "llms_readiness", "structured_data", "content_citability", "freshness_trust"})
        self.assertEqual(score["max"], 100)
        self.assertGreaterEqual(score["total"], 70)

    def test_score_rewards_main_content_question_headings(self):
        # Use main_content question_headings (not global) for citability points
        robots = {
            "exists": True, "sitemaps": [], "bots": {bot: "allowed" for bot in AI_BOTS},
            "bot_details": {}, "status": 200, "is_html_fallback": False, "error": None, "size_bytes": 100,
        }
        discovery = {
            "llms_txt": {"exists": True, "has_markdown_headings": True, "has_markdown_links": True, "headings_count": 1, "links_count": 1, "status": 200, "error": None, "is_html_fallback": False, "url": "x", "final_url": "x"},
            "llms_full_txt": {"exists": False, "status": 404, "size_bytes": 0, "is_html_fallback": False, "error": None, "url": "x", "final_url": "x"},
            "sitemap": {"exists": True, "url_count": 1, "status": 200, "is_html_fallback": False, "error": None, "url": "x", "final_url": "x"},
        }
        # page WITH question headings in main content
        page_with = _minimal_page(main_content={"question_headings": ["What is A?", "What is B?", "What is C?"], "has_answer_first_lead": True, "stats_count": 2, "external_links_count": 1, "word_count": 500})
        schema = {
            "valid_blocks_count": 1, "invalid_blocks_count": 0, "parse_errors": [],
            "detected_types": ["Organization"], "has_organization_or_person": True,
            "same_as_links": [], "has_faq_page": False, "has_article_or_product": False,
            "authors": [], "date_modified": [], "date_published": [],
        }
        score_with, _ = geo_audit.compute_score_and_issues(robots, discovery, [page_with], schema)
        # page WITHOUT question headings in main content
        page_without = _minimal_page(main_content={"question_headings": [], "has_answer_first_lead": False, "stats_count": 0, "external_links_count": 0, "word_count": 500})
        score_without, _ = geo_audit.compute_score_and_issues(robots, discovery, [page_without], schema)
        self.assertGreater(score_with["breakdown"]["content_citability"]["score"], score_without["breakdown"]["content_citability"]["score"])

    def test_build_comparison_delta(self):
        target = _minimal_report(score_total=80)
        competitor = _minimal_report(score_total=60)
        comp = geo_audit._build_comparison(target, competitor)
        self.assertEqual(comp["target_score"], 80)
        self.assertEqual(comp["competitor_score"], 60)
        self.assertEqual(comp["score_delta"], 20)

    def test_competitor_advantages_detected(self):
        # competitor has llms.txt and faq; target does not
        target = _minimal_report(score_total=50, llms_exists=False, faq=False, sameas=False, lead=False, cite=False)
        competitor = _minimal_report(score_total=70, llms_exists=True, faq=True, sameas=True, lead=True, cite=True)
        comp = geo_audit._build_comparison(target, competitor)
        joined = " | ".join(comp["competitor_advantages"])
        self.assertIn("/llms.txt", joined)
        self.assertIn("FAQPage", joined)


class TestExporters(unittest.TestCase):
    def test_export_llms_writes_real_urls_only(self):
        report = _minimal_report(comparison=False)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "llms.txt"
            text = geo_audit.build_llms_txt(report)
            path.write_text(text, encoding="utf-8")
            content = path.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("# "))
        self.assertIn("Source: https://example.com", content)
        # Real sitemap URLs present, none invented
        self.assertIn("https://example.com/", content)
        self.assertIn("https://example.com/about/", content)
        # Grouped by path segment
        self.assertIn("## About", content) or self.assertIn("## Home", content)

    def test_report_markdown_contains_scorecard_and_issues(self):
        report = _minimal_report(comparison=True)
        md = geo_audit.format_markdown_report(report)
        self.assertIn("# Open-Geo Audit Report", md)
        self.assertIn("| Pillar | Score | Max |", md)
        self.assertIn("| AI Crawlability | 5 | 5 |", md)
        self.assertIn("## Competitor Comparison", md)
        self.assertIn("| Pillar | Target | Competitor | Delta |", md)
        self.assertIn("Competitor advantages", md)

    def test_report_written_to_temp_file(self):
        report = _minimal_report()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.md"
            md = geo_audit.format_markdown_report(report)
            path.write_text(md, encoding="utf-8")
            content = path.read_text(encoding="utf-8")
        self.assertIn("Overall GEO score:", content)
        self.assertIn("## Prioritized Issues", content)


if __name__ == "__main__":
    unittest.main(verbosity=2)

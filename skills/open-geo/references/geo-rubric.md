# Open-Geo GEO Scoring Rubric (0–100)

Authoritative scoring reference for `scripts/geo_audit.py`. Every point maps directly to a
deterministic check in the audit script — there is no opinionated weighting. Run the script to
get the real per-pillar breakdown for any site:

```
python3 scripts/geo_audit.py https://example.com --max-pages 5
```

## Score structure

The GEO score is 0–100 across five pillars:

| Pillar | Max | What it measures |
| --- | --- | --- |
| ai_crawlability | 25 | /robots.txt AI crawler permissions, sitemap declaration, homepage reachability |
| llms_readiness | 15 | /llms.txt, /llms-full.txt, XML sitemap discovery files |
| structured_data | 25 | Valid JSON-LD, Organization/Person, sameAs, Article/Product, FAQPage, author, dateModified |
| content_citability | 25 | Server-rendered visible text, metadata, heading hierarchy, question headings, lists/tables, semantic landmarks |
| freshness_trust | 10 | Date signals, HTTPS, author attribution |

## Pillar 1 — ai_crawlability (25 pts)

| Check | Points |
| --- | --- |
| Homepage returns HTTP 200 (crawlable) | 5 |
| /robots.txt exists and is valid plain text | 4 |
| Sitemap declared in /robots.txt | 2 |
| Each core AI bot `allowed` in /robots.txt (`unspecified` = 1 pt, `blocked` = 0) | 2 × 7 = 14 |

Core AI bots (7): GPTBot, OAI-SearchBot, ChatGPT-User, ClaudeBot, PerplexityBot, Google-Extended, Googlebot.
Maximum = 5 + 4 + 2 + 14 = 25.

Critical finding if any core bot is blocked; medium finding if secondary bots (Claude-Web,
Applebot-Extended, CCBot) are blocked in a way that conflicts with visibility goals.

## Pillar 2 — llms_readiness (15 pts)

| Check | Points |
| --- | --- |
| /llms.txt exists | 6 |
| /llms.txt has Markdown headings | +2 |
| /llms.txt has Markdown links | +1 |
| /llms-full.txt exists | 3 |
| /sitemap.xml exists with > 0 URLs | 3 |

Maximum = 9 + 3 + 3 = 15. Missing /llms.txt is a high finding; missing sitemap is high; missing
/llms-full.txt is medium.

## Pillar 3 — structured_data (25 pts)

| Check | Points |
| --- | --- |
| ≥ 1 valid `<script type="application/ld+json">` block | 5 |
| Invalid/malformed JSON-LD blocks | −2 each (applied once) |
| Organization or Person entity detected | 4 |
| `sameAs` links present on Organization/Person | 4 |
| Article/BlogPosting or Product/SoftwareApplication type | 4 |
| FAQPage detected | 4 |
| Author names present in schema | 2 |
| `dateModified` present in schema | 2 |

Maximum raw = 5 + 4 + 4 + 4 + 4 + 2 + 2 = 25 (minus the invalid-block penalty). Never invent
ratings, reviews, or AggregateRating — the script only scores detected, valid blocks.

## Pillar 4 — content_citability (25 pts)

| Check | Points |
| --- | --- |
| Avg visible words/page (SSR, non-SPA): ≥ 300 | 6; ≥ 100 | 4; < 100 | 1 |
| JS-only SPA shell (≥ 100 visible words) | 2 |
| Homepage `<title>` present | 1 |
| Homepage meta description present | 1 |
| Homepage canonical link present | 1 |
| `<html lang>` present | 1 |
| OpenGraph metadata present | 1 |
| `<h1>` present on audited pages | 2 |
| `<h2>`/`<h3>` subheadings present | 2 |
| Question-format headings: ≥ 3 | 3; 1–2 | 2 |
| Semantic lists (`<ul>`/`<ol>`) present | 2 |
| Comparison/data tables (`<table>`) present | 2 |
| `<main>` landmark present | 2 |
| `<article>` landmark present | 1 |

Maximum (non-SPA) = 6 + 1 + 1 + 1 + 1 + 1 + 2 + 2 + 3 + 2 + 2 + 2 + 1 = 25.

## Pillar 5 — freshness_trust (10 pts)

| Check | Points |
| --- | --- |
| Date signals on any page (`<time>`, meta dates, HTTP Last-Modified) | 3 |
| `dateModified` in JSON-LD schema | 2 |
| Author attribution (schema `author` or `<meta name="author">`) | 2 |
| Site served over HTTPS | 2 |
| Canonical URL uses HTTPS | 1 |

Maximum = 3 + 2 + 2 + 2 + 1 = 10.

## Main Content & Citation Signals

The script performs a UI-chrome-aware extraction of each page's primary content so that
boilerplate (navigation, headers, footers, sidebars, forms, dialogs) is never mistaken for
editorial content.

### UI-chrome-free main content (`main_content`)

The HTML parser tracks whether it is inside a chrome tag (`<nav>`, `<header>`, `<footer>`,
`<aside>`, `<form>`, `<dialog>`) or primary content (`<article>`, a clean `<main>` landmark, or
non-chrome `<body>`). A `<main>` that itself wraps chrome descendants is treated as a full-page
shell wrapper, not a content landmark. Per page, `main_content` reports:

- **`word_count`** — visible words excluding chrome/nav/header/footer/aside/form.
- **`question_headings`** — H2/H3 question-style headings found only inside primary content
  (UI widgets, search boxes, navs, and forms ignored).
- **`lead_paragraph_words`** & **`lead_paragraph_preview`** (first 160 chars) — the first
  substantive paragraph (`<p>` with >= 15 words) inside primary content.
- **`has_answer_first_lead`** — `true` when a substantive lead paragraph exists in primary
  content with 30–80 words (a clear, concise answer block).

### Answer-First lead (30–80 words)

AI engines extract direct answers, not homepage tours. Every primary page should open with a
concise 30–80 word answer block that directly answers the page's primary question before any
supporting detail or UI chrome. The script awards `has_answer_first_lead = true` only when the
lead paragraph lands within that range, and emits a medium finding ("Primary pages lack an
Answer-First lead paragraph") when primary pages are missing it.

### Citation Signals

Citation signals are scanned inside primary content only (dates in footers/copyright are excluded):

- **`stats_count`** — concrete quantitative/data signals: percentages (`42%`), currency
  (`$1,200`), scale numbers (`1.5M`, `3k`), multipliers (`3x`), years with context (`2024`),
  and numeric comparisons (`>= 50`, `more than 50`).
- **`external_links_count`** — external outbound links in primary content.
- **`authority_outbound_links`** — high-trust outbound domains: `.gov`, `.edu`,
  `wikipedia.org`, `wikidata.org`, `arxiv.org`, `doi.org`, `github.com`, `w3.org`,
  `ietf.org`, `developer.mozilla.org`.

A medium finding ("Primary content lacks verifiable statistics or external references") is
emitted when a primary page has `stats_count == 0` or `external_links_count == 0`.

## AI crawler nuance: search/retrieval bots vs. model-training bots

Not all AI bots serve the same purpose. Blocking the wrong class silently kills AI search
visibility without protecting content from training.

| Bot | Class | Purpose | robots.txt guidance |
| --- | --- | --- | --- |
| OAI-SearchBot | AI Search / Retrieval | Feeds OpenAI search results (ChatGPT search) | ALLOW — blocking prevents citation |
| ChatGPT-User | AI Search / Retrieval | User-triggered fetches by ChatGPT | ALLOW — blocking prevents citation |
| PerplexityBot | AI Search / Retrieval | Feeds the Perplexity answer engine | ALLOW — blocking prevents citation |
| Googlebot | AI Search / Retrieval | Google Search index + AI Overviews | ALLOW — blocking removes you from Google Search and AI Overviews |
| GPTBot | Model Training | OpenAI training corpus crawl | OPTIONAL — block only to opt out of training |
| CCBot | Model Training | Common Crawl training corpus | OPTIONAL — block only to opt out of training |
| Google-Extended | Model Training | Google (Gemini) training opt-out | OPTIONAL — blocking does NOT affect Googlebot indexing |

Key distinctions site owners must understand before editing `robots.txt`:

- Blocking training bots (GPTBot, CCBot, Google-Extended) opts the site out of model training
  but does **not** remove it from AI search answers.
- Blocking search/retrieval bots (OAI-SearchBot, ChatGPT-User, PerplexityBot, Googlebot)
  prevents AI engines from reading and citing the content — the primary GEO risk.
- GPTBot is not OAI-SearchBot or ChatGPT-User: blocking GPTBot does **not** affect ChatGPT
  search citations.
- Google-Extended is not Googlebot: blocking Google-Extended keeps the site in Google Search
  and AI Overviews; it only opts out of Gemini training.
- The script scores all seven core bots (allowed +2, unspecified +1, blocked 0) and raises a
  critical finding when any core bot is blocked.

## Answer-First content guidelines

AI engines extract direct answers, not homepage tours. Every primary page should:

1. **Lead with a 40–60 word direct definition/answer** in the first paragraph, before navigation
   or marketing fluff. Answer "what is X" in one compact block.
2. **Use question-based H2/H3 headings** (e.g., "How does open-geo work?", "What is GEO?"). The
   script awards up to 3 points for ≥3 question headings and checks H1/H2-H3 structure.
3. **Include structured comparison tables and semantic lists** (`<ul>`/`<ol>`, `<table>`) for
   specs, pricing, steps, and feature comparisons.
4. **Back claims with verifiable statistics and cite sources.** Avoid unsupported superlatives;
   never fabricate ratings, reviews, or `AggregateRating` in schema.
5. **Explicit freshness signals:** author byline (`<meta name="author">` + JSON-LD `author`
   Person) and dates (`<time datetime="YYYY-MM-DD">`, `article:published_time`/`article:modified_time`,
   JSON-LD `datePublished`/`dateModified`) so AI and users can verify recency.

## Off-site Authority & Citation Checklist

Signals AI search engines use that cannot be automated on-site:

- [ ] **Reddit:** brand/product mentioned in relevant subreddits; helpful, non-promotional answers AI crawls.
- [ ] **YouTube:** videos with transcripts describing the product/entity; channel linked from the site (`sameAs`).
- [ ] **GitHub:** organization/repositories, READMEs, and documentation linked as `sameAs`; stars/issues signal entity notability.
- [ ] **Wikidata / directories:** a Wikidata item plus industry directory listings for entity disambiguation and `sameAs` links.
- [ ] **Original research:** public datasets, studies, or surveys others cite — the strongest un-automatable authority signal.
- [ ] **Third-party references:** press, podcasts, and niche forums referencing the brand.

These feed `sameAs` disambiguation in Organization schema and the citation graph AI models use when selecting sources.
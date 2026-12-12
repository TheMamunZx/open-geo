---
name: open-geo
description: Audits and optimizes websites for Generative Engine Optimization (GEO / AI search visibility in ChatGPT, Perplexity, Google AI Overviews, Gemini, Claude) via a deterministic 0-100 script (scripts/geo_audit.py) plus llms.txt, robots.txt, and JSON-LD schema playbooks (references/). Do NOT trigger for unrelated frontend styling, general coding work, or purely traditional backlink-building tasks.
---

# Open-Geo Agent Skill

Audit and optimize any website for AI search visibility using a deterministic, script-first GEO methodology. Outputs a 0-100 GEO scorecard plus ready-to-deploy fixes.

## When to trigger

Trigger on requests to audit or improve how a site appears in AI search answers (ChatGPT, Perplexity, Google AI Overviews, Gemini, Claude). Outputs a 0-100 GEO scorecard plus ready-to-deploy fixes.

Do NOT trigger for: visual redesigns/CSS-only work, general app feature development, or traditional link-building that ignores AI citation signals.

## References (progressive disclosure)

- `references/geo-rubric.md` — Exact 0-100 GEO scoring rubric, AI crawler nuance, Answer-First guidelines, off-site citation checklist, main content & citation signals.
- `references/schema-templates.md` — Copy-paste JSON-LD templates, llms.txt spec, robots.txt snippets.

Read them on demand; SKILL.md stays focused on the execution protocol.

## CLI flags

`scripts/geo_audit.py <url> [options]` (Python 3 standard library only)

- `--max-pages N` — sampled internal pages to audit (default 5)
- `--timeout SEC` — HTTP request timeout in seconds (default 10)
- `--pretty` — print a concise human-readable terminal report instead of JSON
- `--compare <url>` — also audit a competitor URL and include a side-by-side comparison (score, pillar deltas, competitor advantages)
- `--export-llms <path>` — write a spec-compliant `llms.txt` built strictly from real audited metadata and real sitemap URLs
- `--report <path>` — write a shareable Markdown GEO audit report (scorecard, main content & citation signals, prioritized issues, plus competitor table when `--compare` is used)

## Execution protocol (4 phases, strict order)

### Phase 1 — Deterministic audit (mandatory first step)

First locate the installed skill directory (e.g. `~/.gemini/config/skills/open-geo/`,
`.agents/skills/open-geo/`, or the repo's `skills/open-geo/`). Resolve all paths against it — never
assume the current working directory. Run `<skill-dir>/scripts/geo_audit.py <url> --max-pages 5`.

If the user names a competitor, re-run with `--compare <competitor_url>` to get a side-by-side
scorecard, per-pillar deltas, and a list of concrete capabilities where the competitor leads.

Probe the interpreter before running: `python3 --version`, then `py -3 --version` (skips the Windows
Store's broken `python3` alias), then `python --version`; use the first that reports Python 3. Never
guess crawlability, llms.txt, or Schema status — always run the script first and cite real metrics
from its JSON/pretty output.

### Phase 2 — Mode detection

Check whether the current workspace contains the target site's source code (Next.js, Astro, Vite,
static HTML, Hugo, WordPress theme, etc.).

- Codebase mode: present the audit findings first, then ask before applying direct code fixes
  (`public/llms.txt`, `robots.txt`, JSON-LD component, metadata/FAQ).
- URL-only mode: generate ready-to-deploy files/snippets; do not modify unrelated workspace files.

### Phase 3 — Competitor & citation gap check

If web search tools are available, run 3-5 core niche queries to see which competitors AI search
cites and which entities/questions the target site is missing. Use `--compare <competitor_url>` to
quantify the gap in the script's deterministic scorecard.

### Phase 4 — Structured deliverables

Output all of the following:

(a) **GEO Scorecard table** from real script metrics (5 pillars, 0-100).
(b) **Prioritized Critical/High fixes** with observed evidence from the script.
(c) **Ready-to-deploy llms.txt** using ONLY real URLs found in the audit/sitemap — generate with
    `--export-llms <path>`; never invent URLs.
(d) **Valid JSON-LD Schema** using real observed metadata — never invent ratings/reviews/AggregateRating or fake URLs.
(e) **Answer-First rewrite recommendations** for the primary page (40-60 word lead answer, question H2s, tables, verifiable stats, author/date freshness).
(f) **Brief off-site authority next steps** (Reddit, YouTube, GitHub, Wikidata/directories, original research).
(g) **Shareable Markdown report** — generate with `--report <path>` (includes the competitor comparison table when `--compare` is used).

## Scoring at a glance (full detail in references/geo-rubric.md)

| Pillar | Max | What it measures |
| --- | --- | --- |
| ai_crawlability | 25 | /robots.txt AI bot permissions, sitemap, homepage reachability |
| llms_readiness | 15 | /llms.txt, /llms-full.txt, /sitemap.xml |
| structured_data | 25 | Valid JSON-LD, Organization/Person, sameAs, Article/Product, FAQPage, author, dateModified |
| content_citability | 25 | Server-rendered word count, metadata, headings, question headings, lists/tables, landmarks |
| freshness_trust | 10 | Date signals, HTTPS, author attribution |

> `content_citability` scores structural signals only (word count, headings, metadata). It cannot judge prose quality — manually verify a 40-60 word Answer-First lead exists before any UI widgets or navigation on each primary page.

**AI crawler nuance:** allow AI search/retrieval bots (`OAI-SearchBot`, `ChatGPT-User`,
`PerplexityBot`, `Googlebot`) so content can be cited. Model-training bots (`GPTBot`, `CCBot`,
`Google-Extended`) may be blocked without losing search visibility — `Google-Extended` does not
affect Googlebot indexing, and `GPTBot` does not affect ChatGPT search citations.

## Rules

- Every fix cites script evidence (status codes, word counts, detected types, bot statuses).
- Never fabricate schema ratings, reviews, AggregateRating, or URLs; use only observed values.
- In URL-only mode, never modify unrelated workspace files.
- `--export-llms` and `--report` must use only real audited metadata and real sitemap URLs.

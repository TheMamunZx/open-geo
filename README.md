# open-geo

[![CI](https://github.com/TheMamunZx/open-geo/actions/workflows/ci.yml/badge.svg)](https://github.com/TheMamunZx/open-geo/actions/workflows/ci.yml)

**A zero-dependency GEO audit engine plus an Agent Skill for AI search visibility.**

`open-geo` measures how well a website is set up to be **found, understood, and cited by AI answer
engines** — ChatGPT, Perplexity, Google AI Overviews, Gemini, and Claude — and then helps you fix
what is missing.

It pairs two things:

- **`scripts/geo_audit.py`** — a deterministic, Python 3 standard-library-only engine that scores a
  site 0–100 across five pillars. No API keys, no `pip install`, no third-party packages.
- **`skills/open-geo/SKILL.md`** — a structured Agent Skill that tells an AI coding assistant how to
  run that audit, interpret the rubric, and ship deployable fixes (`llms.txt`, `robots.txt`,
  JSON-LD schema, answer-first copy).

The script produces reproducible numbers; the skill turns those numbers into an execution plan. No
guessing, no hallucinated metrics.

## Quick install

### Windows (PowerShell)

```powershell
irm https://raw.githubusercontent.com/TheMamunZx/open-geo/main/install.ps1 | iex
```

### macOS / Linux / Git Bash

```bash
curl -fsSL https://raw.githubusercontent.com/TheMamunZx/open-geo/main/install.sh | bash
```

Both installers default to the **Google Antigravity** skills directory
(`~/.gemini/config/skills/open-geo`). Pass a flag to target another assistant:

| Target | Windows | macOS / Linux | Installs into |
| --- | --- | --- | --- |
| Antigravity (default) | `.\install.ps1` | `./install.sh` | `$HOME/.gemini/config/skills/open-geo` |
| Project (repo-local) | `.\install.ps1 -Target project` | `./install.sh --project` | `./.agents/skills/open-geo` |
| Claude Code | `.\install.ps1 -Target claude` | `./install.sh --claude` | `$HOME/.claude/skills/open-geo` |
| Cursor | `.\install.ps1 -Target cursor` | `./install.sh --cursor` | `./.cursor/skills/open-geo` |
| Custom directory | `.\install.ps1 -Path <dir>` | `./install.sh --path <dir>` | `<dir>` (exact) |

To pass a flag, download the script first (a piped `iex`/`bash` run cannot receive arguments):

```powershell
iwr https://raw.githubusercontent.com/TheMamunZx/open-geo/main/install.ps1 -OutFile install.ps1
.\install.ps1 -Target project
```

```bash
curl -fsSL https://raw.githubusercontent.com/TheMamunZx/open-geo/main/install.sh -o install.sh
bash install.sh --project
```

The installers copy the skill locally when `skills/open-geo/SKILL.md` exists beside the script, or
download the `main` branch archive when run remotely, then clean up their temp files.

## Usage

### Inside an AI coding assistant

Once installed, invoke the skill with a slash command:

```
/open-geo https://yoursite.com
```

Works the same in **Google Antigravity**, **Claude Code**, and **Cursor** (the install target above
must match the assistant). The skill runs the audit, presents the scorecard, and produces
ready-to-deploy fixes.

### Standalone CLI

The audit engine is plain Python 3 and can be run on its own from the repo root:

```bash
python3 skills/open-geo/scripts/geo_audit.py https://example.com --pretty
```

On Windows, use the Python launcher if `python3`/`python` are not on PATH:

```powershell
py skills\open-geo\scripts\geo_audit.py https://example.com --pretty
```

Useful flags:

- `--max-pages N` — sample up to `N` internal pages in addition to the homepage (default `5`).
- `--pretty` — human-readable report instead of raw JSON.
- `--timeout S` — per-request timeout in seconds (default `10`).
- `--compare <competitor_url>` — also audit a competitor URL and include a side-by-side
  comparison (score, per-pillar deltas, competitor advantages) in the output.
- `--export-llms <file>` — generate and write a spec-compliant `llms.txt` (UTF-8) built
  strictly from real audited metadata and real sitemap URLs.
- `--report <file>` — generate and write a shareable Markdown GEO audit report (UTF-8)
  containing the scorecard, main content & citation signals, prioritized issues, and the
  competitor comparison table when `--compare` is used.

#### Sample output

Excerpt from `geo_audit.py https://example.com --pretty`:

```text
========================================================================
OPEN-GEO AUDIT REPORT | Score: 20/100
Target: https://example.com/ (pages audited: 1)
========================================================================

[Score Breakdown]
  - AI Crawlability   : 12 / 25
  - LLMs Readiness    :  0 / 15
  - Structured Data   :  0 / 25
  - Content Citability:  3 / 25
  - Freshness & Trust :  5 / 10

[1. AI Crawler Access] (/robots.txt status=404, exists=False)
  Bots: GPTBot=unspecified, OAI-SearchBot=unspecified, ChatGPT-User=unspecified, ClaudeBot=unspecified, Claude-Web=unspecified
        PerplexityBot=unspecified, Google-Extended=unspecified, Googlebot=unspecified, Applebot-Extended=unspecified, CCBot=unspecified
  Sitemaps in robots.txt: 0

[2. AI Discovery Files]
  - /llms.txt      : exists=False (status=404, headings=0, links=0)
  - /llms-full.txt : exists=False (status=404)
  - /sitemap.xml   : exists=False (status=404, urls=0, sampled=0)
```

## GEO audit breakdown

The deterministic score is 0–100 across five categories:

| Category | Points | What it checks |
| --- | --- | --- |
| AI Crawlability | 25 | `/robots.txt` AI bot permissions, declared sitemap, homepage reachability |
| LLMs Readiness | 15 | `/llms.txt`, `/llms-full.txt`, XML `/sitemap.xml` |
| Structured Data | 25 | Valid JSON-LD, `Organization`/`Person`, `sameAs`, `Article`/`Product`, `FAQPage`, author, `dateModified` |
| Content Citability | 25 | Server-rendered word count, metadata, heading hierarchy, question headings, lists/tables, semantic landmarks |
| Freshness & Trust | 10 | Date signals, HTTPS, author attribution |
| **Total** | **100** | |

## v1.0.1 — Smart content parsing, compare mode, and exporters

- **UI-chrome-free main content:** question headings, answer-first leads, and citation signals are
  extracted from primary content (`<article>`/clean `<main>`/`<body>`) only — UI chrome
  (`<nav>`, `<header>`, `<footer>`, `<aside>`, `<form>`, `<dialog>`) is ignored, so widget
  headings are no longer mistaken for content FAQs.
- **Answer-First lead:** detects a substantive 30–80 word lead paragraph in primary content
  (`has_answer_first_lead`) and surfaces a medium finding when primary pages lack one.
- **Citation signals:** `stats_count` (percentages, currency, multipliers, years, comparisons)
  and `external_links_count` / `authority_outbound_links` (`.gov`, `.edu`, Wikipedia, arXiv, DOI,
  GitHub, W3C, IETF, MDN) are computed inside primary content.
- **`--compare <competitor_url>`:** side-by-side score, per-pillar deltas, and competitor
  advantages.
- **`--export-llms <file>` / `--report <file>`:** write a spec-compliant `llms.txt` and a
  shareable Markdown audit report from real audited data only.

The full point-by-point rubric lives in
[`skills/open-geo/references/geo-rubric.md`](skills/open-geo/references/geo-rubric.md); copy-paste
JSON-LD / `llms.txt` / `robots.txt` templates live in
[`skills/open-geo/references/schema-templates.md`](skills/open-geo/references/schema-templates.md).

## Repo structure

```
open-geo/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md        # Bug report template
│   │   └── feature_request.md   # Feature request template
│   ├── workflows/
│   │   └── ci.yml               # GitHub Actions CI (Python 3.11 + 3.12)
│   ├── CODE_OF_CONDUCT.md       # Contributor Covenant v2.1 summary
│   ├── CONTRIBUTING.md          # Local tests, stdlib-only & PR guide
│   ├── PULL_REQUEST_TEMPLATE.md # PR checklist
│   └── SECURITY.md              # Vulnerability reporting policy
├── .gitattributes               # Enforces LF line endings
├── .gitignore
├── install.ps1                  # Windows PowerShell installer
├── install.sh                   # macOS / Linux / Git Bash installer
├── README.md
├── LICENSE                      # MIT
├── tests/
│   └── test_geo_audit.py        # Offline unit tests (stdlib only)
└── skills/
    └── open-geo/
        ├── SKILL.md             # Agent Skill definition + 4-phase protocol
        ├── references/
        │   ├── geo-rubric.md    # 0–100 scoring rubric, crawler nuance, checklists
        │   └── schema-templates.md  # JSON-LD, llms.txt, robots.txt templates
        └── scripts/
            └── geo_audit.py     # Zero-dependency deterministic audit engine
```

## Honest limitations

`open-geo` is a **deterministic on-site audit**, not a ranking guarantee.

- **What it can measure and fix:** crawlability, `robots.txt` AI-bot access, `llms.txt` presence and
  format, JSON-LD schema validity, server-rendered content, heading/metadata structure, and freshness
  signals. All of these are technical or on-site content changes.
- **What it cannot automate — off-site authority:** AI answers lean heavily on third-party signals
  such as Reddit threads, YouTube transcripts, GitHub presence, Wikidata entries, press coverage,
  and original research that others cite. These cannot be audited or changed from a website repo.
  The skill surfaces them as a checklist of next steps; acting on them is a content/brand/PR job.
- **Scores are proxies:** the rubric maps to concrete, reproducible checks, but no tool can predict a
  specific model's answer. Crawler user-agents and AI policies change over time.
- **Heuristics exist:** JavaScript-only SPA detection and word counts are based on raw HTML parsing,
  not a full browser render.

Treat the score as a prioritized to-do list, not a grade.

## License

[MIT](LICENSE) © 2026 TheMamunZx

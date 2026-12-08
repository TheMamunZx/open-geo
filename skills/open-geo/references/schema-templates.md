# Open-Geo Schema & Discovery File Templates

Copy-paste templates for JSON-LD structured data, `/llms.txt`, and `/robots.txt`.
**Substitute real observed values — never invent ratings, reviews, `AggregateRating`, or URLs.**
Validate JSON-LD with the Schema.org validator or Google Rich Results Test before deploying.

## JSON-LD: Organization (homepage)

```json
{
  "@context": "https://schema.org",
  "@type": "Organization",
  "name": "Acme Corporation",
  "url": "https://www.acme.example.com/",
  "logo": "https://www.acme.example.com/logo.png",
  "sameAs": [
    "https://github.com/acme",
    "https://www.linkedin.com/company/acme",
    "https://www.wikidata.org/wiki/Q000000000"
  ],
  "contactPoint": {
    "@type": "ContactPoint",
    "telephone": "+1-555-0100",
    "contactType": "customer service",
    "availableLanguage": ["en"]
  }
}
```

`sameAs` feeds entity disambiguation and off-site authority. Populate it with real profiles
(Wikipedia, Wikidata, GitHub, LinkedIn, X).

## JSON-LD: WebSite (homepage)

```json
{
  "@context": "https://schema.org",
  "@type": "WebSite",
  "name": "Acme Corporation",
  "url": "https://www.acme.example.com/",
  "potentialAction": {
    "@type": "SearchAction",
    "target": "https://www.acme.example.com/search?q={search_term_string}",
    "query-input": "required name=search_term_string"
  }
}
```

## JSON-LD: Article / BlogPosting (content pages)

```json
{
  "@context": "https://schema.org",
  "@type": "BlogPosting",
  "headline": "What is Generative Engine Optimization (GEO)?",
  "description": "GEO is the practice of optimizing website content for AI search engines such as ChatGPT, Perplexity, and Google AI Overviews.",
  "author": {
    "@type": "Person",
    "name": "Jane Engineer",
    "url": "https://www.acme.example.com/author/jane-engineer"
  },
  "publisher": {
    "@type": "Organization",
    "name": "Acme Corporation",
    "url": "https://www.acme.example.com/",
    "logo": "https://www.acme.example.com/logo.png"
  },
  "datePublished": "2026-01-15",
  "dateModified": "2026-11-20",
  "image": "https://www.acme.example.com/images/geo-hero.png",
  "mainEntityOfPage": {
    "@type": "WebPage",
    "@id": "https://www.acme.example.com/blog/what-is-geo"
  }
}
```

Use `dateModified` whenever the page is updated — it is worth 2 points in `freshness_trust`.
`author` (Person/Organization) is worth 2 points and strengthens E-E-A-T trust.

## JSON-LD: FAQPage (Q&A pages)

```json
{
  "@context": "https://schema.org",
  "@type": "FAQPage",
  "mainEntity": [
    {
      "@type": "Question",
      "name": "What is GEO?",
      "acceptedAnswer": {
        "@type": "Answer",
        "text": "Generative Engine Optimization (GEO) optimizes content so AI search engines such as ChatGPT, Perplexity, and Google AI Overviews can find, understand, and cite it."
      }
    },
    {
      "@type": "Question",
      "name": "How is GEO different from SEO?",
      "acceptedAnswer": {
        "@type": "Answer",
        "text": "SEO targets rankings in traditional search results; GEO targets visibility and citation in AI-generated answers. They share foundations (crawlability, structure, authority) but GEO adds /llms.txt, AI crawler permissions, and answer-first content."
      }
    }
  ]
}
```

FAQPage is worth 4 points in `structured_data` and improves direct-answer extraction.

## JSON-LD: SoftwareApplication / Product

SoftwareApplication:

```json
{
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  "name": "Open Geo CLI",
  "applicationCategory": "DeveloperTool",
  "operatingSystem": "Linux, Windows, macOS",
  "author": {
    "@type": "Organization",
    "name": "Acme Corporation"
  },
  "offers": {
    "@type": "Offer",
    "price": "0.00",
    "priceCurrency": "USD"
  },
  "sameAs": "https://github.com/acme/open-geo"
}
```

Product variant: change `"@type"` to `"Product"`, add `"brand": { "@type": "Brand", "name": "..." }` and `"sku": "..."`, and keep `offers` with real price/currency. Article/Product schema is worth 4 points in `structured_data`.

## Standard /llms.txt format

Publish at `/llms.txt` (relative URLs resolve against the site root); optional expanded companion at
`/llms-full.txt`. Follow the [llmstxt.org](https://llmstxt.org) Markdown convention:

```
# Acme Corporation

> Generative Engine Optimization (GEO) guidance: audit and optimize websites for AI search
> visibility in ChatGPT, Perplexity, Google AI Overviews, Gemini, and Claude.

## Core Pages

- [Homepage](https://www.acme.example.com/) — Company overview and GEO methodology.
- [GEO scoring rubric](/references/geo-rubric.md) — 0–100 five-pillar scoring reference.

## Schema & robots

- [JSON-LD schema templates](/references/schema-templates.md) — Organization, WebSite, Article, FAQPage, Product.
- [AI crawler robots.txt](/robots.txt) — search/retrieval bot permissions and sitemap.
```

Format rules: H1 = site name; single blockquote summary sentence(s); H2 sections that categorize
links; each list item is a Markdown link followed by a short description. The script awards 6 points
for `/llms.txt` existing, plus 2 for headings and 1 for links.

## Recommended /robots.txt — AI-search-friendly

### Variant A: Allow AI Search + Training (maximum visibility)

```
User-agent: *
Allow: /

Sitemap: https://www.acme.example.com/sitemap.xml

# AI search / retrieval bots — ALLOW so content can be cited
User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Googlebot
Allow: /

# AI model training bots — ALLOW
User-agent: GPTBot
Allow: /

User-agent: CCBot
Allow: /

User-agent: Google-Extended
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Applebot-Extended
Allow: /
```

### Variant B: Allow AI Search Only / Block Training (training opt-out)

```
User-agent: *
Allow: /

Sitemap: https://www.acme.example.com/sitemap.xml

# AI search / retrieval bots — ALLOW (citation visibility)
User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: Googlebot
Allow: /

# AI model training bots — BLOCK (training opt-out; does not affect search citation)
User-agent: GPTBot
Disallow: /

User-agent: CCBot
Disallow: /

User-agent: Google-Extended
Disallow: /

User-agent: ClaudeBot
Disallow: /
```

Robots rules: more specific user-agent groups override `*`; longest matching pattern wins. Blocking
GPTBot/CCBot/Google-Extended opts out of training without affecting AI search citation —
Google-Extended does not affect Googlebot, and GPTBot does not affect ChatGPT search.
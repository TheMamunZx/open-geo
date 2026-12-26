# Security Policy

## Scope

`skills/open-geo/scripts/geo_audit.py` is a **read-only, Python 3 standard-library HTTP client** that fetches public web pages (`robots.txt`, `llms.txt`, `llms-full.txt`, `sitemap.xml`, homepage, and sampled internal pages) using `GET` requests. It uses no third-party dependencies, stores no credentials, and sends no telemetry.

Relevant security issues include:

- Unsafe URL handling or SSRF bypasses in URL normalization/fetching.
- Unbounded resource usage (memory/CPU/redirect loops/oversized responses) when parsing untrusted HTML or XML.
- Path traversal or unsafe file handling in `--export-llms`, `--report`, `install.sh`, or `install.ps1`.
- Injection risks in generated Markdown reports, `llms.txt`, or shell installers.

## Supported versions

| Version | Supported |
| --- | --- |
| `1.1.x` (latest) | Yes |
| `< 1.1.0` | No |

## Reporting a vulnerability

Please **do not** open a public issue for security vulnerabilities.

Report issues privately using **GitHub Security Advisories**:
[https://github.com/TheMamunZx/open-geo/security/advisories/new](https://github.com/TheMamunZx/open-geo/security/advisories/new)

Include:

- A concise description of the issue and its impact.
- Steps to reproduce (minimal command, HTML snippet, or script).
- Affected file(s), version/commit, Python version, and OS.

We will acknowledge reports and work on a fix promptly before coordinating public disclosure.

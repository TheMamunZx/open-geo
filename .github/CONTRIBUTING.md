# Contributing

Thanks for contributing to `TheMamunZx/open-geo`. Keep changes small, deterministic, and easy to review.

## Core constraints

- **Zero external dependencies:** `skills/open-geo/scripts/geo_audit.py` and `tests/test_geo_audit.py` must stay strictly Python 3 standard-library-only (no `pip install`, no third-party packages, no API keys).
- **Offline tests only:** Unit tests must not make live network requests.
- **Target Python versions:** Compatible with Python 3.11+ (CI tests 3.11 and 3.12).
- **Line endings:** Use LF (`\n`) for all text files (enforced by `.gitattributes`).

## Local development

Run the offline unit test suite from the repository root:

```bash
python3 -m unittest discover -s tests -v
```

On Windows, if `python3` is not on `PATH`:

```powershell
py -m unittest discover -s tests -v
```

If you modify `install.sh`, check its syntax:

```bash
bash -n install.sh
```

If you modify `skills/open-geo/SKILL.md`, keep `name: open-geo` in its YAML frontmatter (checked in CI).

## Pull request expectations

1. Keep each PR focused on one change (bug fix, scoring refinement, CLI flag, or docs).
2. Add or update unit tests in `tests/test_geo_audit.py` for any logic or CLI change.
3. Do not add unnecessary files to the repository root; keep it lightweight.
4. Update `README.md`, `skills/open-geo/SKILL.md`, or `skills/open-geo/references/` when behavior, scoring, or CLI flags change.
5. Make sure all tests pass locally and CI stays green.

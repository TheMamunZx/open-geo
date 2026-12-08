#!/usr/bin/env bash
set -euo pipefail

REPO="TheMamunZx/open-geo"
BRANCH="main"
SKILL_NAME="open-geo"

TARGET="antigravity"
CUSTOM_PATH=""

usage() {
  cat <<'EOF'
Install the open-geo Agent Skill.

Usage:
  ./install.sh [--antigravity | --project | --claude | --cursor] [--path <dir>]

Targets:
  --antigravity   ~/.gemini/config/skills/open-geo   (default)
  --project       ./.agents/skills/open-geo
  --claude        ~/.claude/skills/open-geo
  --cursor        ./.cursor/skills/open-geo
  --path <dir>    Install into an exact custom directory.
  -h, --help      Show this help.
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --antigravity) TARGET="antigravity"; shift ;;
    --project)     TARGET="project"; shift ;;
    --claude)      TARGET="claude"; shift ;;
    --cursor)      TARGET="cursor"; shift ;;
    --path)
      [ $# -ge 2 ] || { echo "error: --path requires a directory" >&2; exit 1; }
      CUSTOM_PATH="$2"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "error: unknown argument: $1" >&2; usage >&2; exit 1 ;;
  esac
done

# Resolve destination directory.
if [ -n "$CUSTOM_PATH" ]; then
  dest="$CUSTOM_PATH"
else
  case "$TARGET" in
    antigravity) dest="$HOME/.gemini/config/skills/$SKILL_NAME" ;;
    project)     dest="./.agents/skills/$SKILL_NAME" ;;
    claude)      dest="$HOME/.claude/skills/$SKILL_NAME" ;;
    cursor)      dest="./.cursor/skills/$SKILL_NAME" ;;
  esac
fi

tmp=""
cleanup() {
  if [ -n "${tmp:-}" ] && [ -d "$tmp" ]; then rm -rf "$tmp"; fi
}
trap cleanup EXIT

# Local mode: resolve source next to this script, then the current directory.
script_dir=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

src=""
for candidate in "${script_dir:+$script_dir/skills/$SKILL_NAME}" "./skills/$SKILL_NAME"; do
  [ -n "$candidate" ] || continue
  if [ -f "$candidate/SKILL.md" ]; then src="$candidate"; break; fi
done

# Remote one-liner mode.
if [ -z "$src" ]; then
  command -v curl >/dev/null 2>&1 || { echo "error: curl is required for remote install" >&2; exit 1; }
  command -v tar  >/dev/null 2>&1 || { echo "error: tar is required for remote install" >&2; exit 1; }

  echo "==> Remote mode: downloading $REPO ($BRANCH)"
  tmp="$(mktemp -d)"
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz" -o "$tmp/open-geo.tar.gz"
  tar -xzf "$tmp/open-geo.tar.gz" -C "$tmp"

  src="$tmp/open-geo-main/skills/$SKILL_NAME"
  [ -f "$src/SKILL.md" ] || { echo "error: archive missing skills/$SKILL_NAME/SKILL.md" >&2; exit 1; }
else
  echo "==> Local mode: using $src"
fi

# Copy into destination (clean replace).
rm -rf "$dest"
mkdir -p "$dest"
cp -R "$src"/. "$dest"/

# Verify required files.
missing=""
for item in SKILL.md scripts/geo_audit.py references/geo-rubric.md references/schema-templates.md; do
  [ -f "$dest/$item" ] || missing="$missing $item"
done
if [ -n "$missing" ]; then
  echo "error: install verification failed; missing:$missing" >&2
  exit 1
fi
echo "==> Verified SKILL.md, scripts/geo_audit.py, and references/"

# Python 3 check (warn only).
py=""
for candidate in python3 python py; do
  if command -v "$candidate" >/dev/null 2>&1 \
     && "$candidate" -c 'import sys; sys.exit(0 if sys.version_info[0] == 3 else 1)' >/dev/null 2>&1; then
    py="$candidate"
    break
  fi
done
if [ -n "$py" ]; then
  echo "Python interpreter available: $py"
else
  echo "warning: Python 3 not found (tried python3, python, py)." >&2
  echo "         The skill is installed, but scripts/geo_audit.py needs Python 3 to run." >&2
fi

echo ""
echo "open-geo installed successfully."
echo "  Path : $dest"
echo "  Usage: /open-geo https://example.com"
echo ""

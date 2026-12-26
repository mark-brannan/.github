#!/usr/bin/env bash
# Fail unless the repo's project instructions live in AGENTS.md and its
# CLAUDE.md only imports them. A repo with neither file passes. Called by
# .github/workflows/nonempty-diff.yml, in the repository's root.
#
# Claude Code follows the `@` import; a prose "See AGENTS.md" loads nothing.
set -euo pipefail

fail=0
err() { echo "::error file=$1::$2"; fail=1; }

imports=0
check() { # <file> <import line>
  [ -f "$1" ] || return 0
  imports=1
  if [ ! -f AGENTS.md ]; then
    err "$1" "project instructions live in AGENTS.md: move this file's content there and leave only the line $2 here"
  elif [ "$(tr -d '\r' < "$1")" != "$2" ]; then
    err "$1" "must be only the line $2; move anything else to AGENTS.md"
  fi
}

# mark-brannan/claude ships its root CLAUDE.md as the user-level file.
[ "${GITHUB_REPOSITORY:-}" = mark-brannan/claude ] || check CLAUDE.md '@AGENTS.md'
check .claude/CLAUDE.md '@../AGENTS.md'

if [ -f AGENTS.md ] && [ "$imports" = 0 ]; then
  err AGENTS.md "Claude Code needs a CLAUDE.md beside this file holding only the line @AGENTS.md"
fi

[ "$fail" = 0 ] || exit 1
echo "ok: project instructions are in AGENTS.md, or there are none"

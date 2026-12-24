#!/usr/bin/env bash
# Начало задачи: отдельная ветка от свежего origin/main в отдельной папке.
#   scripts/git_start.sh тип/короткое-имя      например: fix/cart-total
# Основная папка не меняется, поэтому параллельные сессии не мешают друг другу.
set -euo pipefail
die() { echo "✗ git_start: $*" >&2; exit 1; }

BRANCH="${1:-}"
[[ "$BRANCH" =~ ^(feat|fix|refactor|perf|docs|test|chore|build|ci|style|revert)/[a-z0-9][a-z0-9._-]*$ ]] \
  || die "имя ветки: тип/короткое-имя латиницей, например fix/cart-total"

MAIN="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"
DIR="$MAIN/.claude/worktrees/${BRANCH//\//-}"
git -C "$MAIN" fetch -q origin main
git -C "$MAIN" worktree add -q --no-track -b "$BRANCH" "$DIR" origin/main

# Зависимости общие с основной папкой: ставить их заново не нужно
for dep in backend/venv frontend/node_modules; do
  [ ! -d "$MAIN/$dep" ] || ln -s "$MAIN/$dep" "$DIR/$dep"
done
echo "✓ Ветка $BRANCH. Работай в папке: $DIR"

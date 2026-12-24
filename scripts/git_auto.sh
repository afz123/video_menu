#!/usr/bin/env bash
# Коммит в ветку задачи, push и pull request одной командой.
#   scripts/git_auto.sh "тип(область): суть" [путь ...]
# Без путей берёт все изменения. Без сообщения только пушит и открывает PR.
# В main не коммитит: если текущая ветка main или её PR уже закрыт, создаёт новую.
set -euo pipefail
die() { echo "✗ git_auto: $*" >&2; exit 1; }

MSG="${1:-}"; [ $# -gt 0 ] && shift
PREFIX="$(git rev-parse --show-prefix)"
cd "$(git rev-parse --show-toplevel)"
GITDIR="$(git rev-parse --absolute-git-dir)"
exec 9>"$GITDIR/git_auto.lock"
flock -w 120 9 || die "уже выполняется другой запуск"

git config core.hooksPath .githooks
command -v gh >/dev/null && gh auth status -h github.com >/dev/null 2>&1 || die "нужен вход в GitHub: gh auth login"
# Без credential helper push из неинтерактивной сессии не авторизуется: берём вход из gh
if [ -z "$(git config --get-urlmatch credential.helper https://github.com || true)" ]; then
  git config --local credential.https://github.com.helper '!gh auth git-credential'
fi
BRANCH="$(git symbolic-ref --quiet --short HEAD)" || die "HEAD не на ветке"
for s in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD; do
  [ -e "$GITDIR/$s" ] && die "не завершена операция git ($s)"
done
git fetch -q origin

# Состояние последнего PR ветки: OPEN, MERGED, CLOSED или пусто
pr_field() { gh pr list --head "$BRANCH" --state all --limit 1 --json state,url --jq ".[0].$1 // empty"; }

STATE=""
[ "$BRANCH" = main ] || STATE="$(pr_field state)" || die "не удалось узнать состояние PR"
if [ "$BRANCH" = main ] || [ "$STATE" = MERGED ] || [ "$STATE" = CLOSED ]; then
  if [ -z "$MSG" ]; then echo "✓ Нечего пушить: нет ветки с открытой работой"; exit 0; fi
  head="${MSG%%:*}"; type="${head%%[(!]*}"; scope="$(sed -nE 's/^[a-z]+\(([^)]*)\).*/\1/p' <<<"$head" | tr -c 'a-z0-9\n' '-')"
  NEW="$type/${scope:-work}-$(date +%m%d-%H%M%S)"
  git check-ref-format --branch "$NEW" >/dev/null 2>&1 || die "сообщение должно быть вида тип(область): суть"
  # Незакоммиченные правки переходят в новую ветку. Если они мешают обновиться, ветвимся от текущего коммита
  if [ "$BRANCH" = main ] && ! { git merge-base --is-ancestor HEAD origin/main && git switch -q --no-track -c "$NEW" origin/main 2>/dev/null; }; then
    git switch -q -c "$NEW"
  elif [ "$BRANCH" != main ]; then
    git switch -q --no-track -c "$NEW" origin/main || die "PR ветки $BRANCH уже закрыт, а правки не переносятся на свежий main. Начни задачу через scripts/git_start.sh"
  fi
  BRANCH="$NEW"
fi

if [ -n "$MSG" ]; then
  if [ $# -gt 0 ]; then
    paths=(); for p in "$@"; do [[ "$p" = /* ]] && paths+=("$p") || paths+=("$PREFIX$p"); done
    git add -A -- "${paths[@]}"
    git diff --cached --quiet -- "${paths[@]}" || git commit -q -m "$MSG" -- "${paths[@]}"
  else
    git add -A
    git diff --cached --quiet || git commit -q -m "$MSG"
  fi
fi
[ "$(git rev-list --count origin/main..HEAD)" != 0 ] || { echo "✓ Нечего пушить: в $BRANCH нет новых коммитов"; exit 0; }

git push -q -u origin "$BRANCH" || die "push не выполнен. Коммит сохранён локально в ветке $BRANCH"

if [ "$(pr_field state)" = OPEN ]; then
  echo "✓ $BRANCH: $(git log -1 --format='%h %s')"
  echo "✓ PR обновлён: $(pr_field url)"
  exit 0
fi
title="$(git log --reverse --format=%s origin/main..HEAD | sed -n 1p)"
body="$(git log --reverse --format='- %s%n%n%w(0,2,2)%b' origin/main..HEAD | grep -viE '^ *co-authored-by:' | cat -s)"
if git log --format=%b origin/main..HEAD | grep -qi '^co-authored-by: claude'; then
  body+=$'\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)'
fi
url="$(gh pr create --base main --head "$BRANCH" --title "$title" --body "$body")" \
  || die "ветка $BRANCH запушена, но PR не создан. Запусти скрипт ещё раз без сообщения"
echo "✓ $BRANCH: $(git log -1 --format='%h %s')"
echo "✓ PR открыт: $url"

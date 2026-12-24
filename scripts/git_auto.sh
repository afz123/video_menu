#!/usr/bin/env bash
# Коммит, синхронизация с origin и push одной командой.
#   scripts/git_auto.sh "тип(область): суть" [путь ...]
# Без путей берёт все изменения. Без сообщения только синхронизирует и пушит.
set -euo pipefail
die() { echo "✗ git_auto: $*" >&2; exit 1; }

MSG="${1:-}"; [ $# -gt 0 ] && shift
cd "$(git rev-parse --show-toplevel)"
GITDIR="$(git rev-parse --absolute-git-dir)"
exec 9>"$GITDIR/git_auto.lock"
flock -w 120 9 || die "уже выполняется другой запуск"

git config core.hooksPath .githooks
# Без credential helper push из неинтерактивной сессии не авторизуется: берём вход из gh
if [ -z "$(git config --get-urlmatch credential.helper https://github.com || true)" ] && gh auth status -h github.com >/dev/null 2>&1; then
  git config --local credential.https://github.com.helper '!gh auth git-credential'
fi
BRANCH="$(git symbolic-ref --quiet --short HEAD)" || die "HEAD не на ветке"
for s in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD; do
  [ -e "$GITDIR/$s" ] && die "не завершена операция git ($s)"
done

if [ -n "$MSG" ]; then
  if [ $# -gt 0 ]; then
    git add -A -- "$@"
    git diff --cached --quiet -- "$@" || git commit -q -m "$MSG" -- "$@"
  else
    git add -A
    git diff --cached --quiet || git commit -q -m "$MSG"
  fi
fi

# Вторая попытка нужна, если кто-то успел запушить во время проверок
for attempt in 1 2; do
  git fetch -q origin
  if git rev-parse -q --verify "refs/remotes/origin/$BRANCH" >/dev/null; then
    if ! git merge-base --is-ancestor "origin/$BRANCH" HEAD; then
      git rebase -q --autostash "origin/$BRANCH" || { git rebase --abort 2>/dev/null || true; die "конфликт с origin/$BRANCH, rebase отменён. Коммит сохранён локально"; }
    fi
    [ "$(git rev-list --count "origin/$BRANCH..HEAD")" = 0 ] && { echo "✓ Нечего пушить: $BRANCH совпадает с origin"; exit 0; }
  fi
  if git push -q -u origin "$BRANCH"; then
    echo "✓ $BRANCH → origin: $(git log -1 --format='%h %s')"; exit 0
  fi
  git fetch -q origin
  # origin не ушёл вперёд — значит, дело не в гонке, повтор не поможет
  git rev-parse -q --verify "refs/remotes/origin/$BRANCH" >/dev/null || break
  git merge-base --is-ancestor "origin/$BRANCH" HEAD && break
done
die "push не выполнен. Коммит сохранён локально"

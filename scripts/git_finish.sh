#!/usr/bin/env bash
# Конец задачи: проверяет ветку вместе со свежим main и мержит её PR.
#   scripts/git_finish.sh        запускать из папки задачи, когда всё закоммичено
# Не мержит, если проверки не прошли, есть конфликт или незакоммиченные правки.
set -euo pipefail
die() { echo "✗ git_finish: $*" >&2; exit 1; }

cd "$(git rev-parse --show-toplevel)"
COMMON="$(git rev-parse --path-format=absolute --git-common-dir)"
MAIN="$(dirname "$COMMON")"
BRANCH="$(git symbolic-ref --quiet --short HEAD)" || die "HEAD не на ветке"
[ "$BRANCH" != main ] || die "ты на main, а не в ветке задачи"
[ -z "$(git status --porcelain)" ] || die "есть незакоммиченные правки. Сначала scripts/git_auto.sh"

# Мержи идут по очереди: каждый проверяется поверх предыдущего
exec 8>"$COMMON/git_finish.lock"
flock -w 300 8 || die "другая сессия слишком долго мержит, повтори позже"

for attempt in 1 2 3; do
  git fetch -q origin
  if git merge-base --is-ancestor HEAD origin/main; then echo "✓ Нечего мержить: $BRANCH уже в main"; exit 0; fi
  if ! git merge-base --is-ancestor origin/main HEAD; then
    git merge -q --no-edit origin/main || { git merge --abort; die "конфликт с main. Выполни git merge origin/main, разреши конфликт, сохранив обе правки, и повтори"; }
  fi
  # Каждый новый коммит, включая слияние с main, проходит scripts/check.sh в pre-push
  scripts/git_auto.sh
  SHA="$(git rev-parse HEAD)"

  checks=0; out="$(gh pr checks "$BRANCH" --watch 2>&1)" || checks=$?
  [ "$checks" = 0 ] || grep -q 'no checks reported' <<<"$out" || die "проверки на GitHub не прошли: $out"

  git fetch -q origin
  git merge-base --is-ancestor origin/main HEAD || continue   # main ушёл вперёд, проверяем заново
  gh pr merge "$BRANCH" --merge --match-head-commit "$SHA" >/dev/null || die "GitHub не принял мерж"
  git fetch -q origin
  git merge-base --is-ancestor "$SHA" origin/main || die "PR принят, но коммита $SHA ещё нет в main. Проверь PR"
  echo "✓ $BRANCH смержена в main: $(git log -1 --format=%h origin/main)"

  # Обновляем основную папку, только если это не затронет чужие правки
  if [ "$(git -C "$MAIN" symbolic-ref --quiet --short HEAD)" = main ]; then
    if git -C "$MAIN" merge -q --ff-only origin/main 2>/dev/null; then
      echo "✓ Основная папка обновлена до main"
    else
      echo "⚠ Основная папка не обновлена: в ней правки в тех же файлах. Скажи об этом пользователю"
    fi
  fi
  exit 0
done
die "main всё время меняется, повтори позже"

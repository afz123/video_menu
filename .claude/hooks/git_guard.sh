#!/usr/bin/env bash
# start — запоминает состояние дерева в начале сессии.
# stop  — если Claude оставил новые незакоммиченные или незапушенные изменения,
#         один раз возвращает его к работе, чтобы он запустил scripts/git_auto.sh.
set -uo pipefail
mode="${1:-stop}"
sid="$(python3 -c 'import json,re,sys; print(re.sub(r"[^\w-]", "", str(json.load(sys.stdin).get("session_id", "")))[:80])' 2>/dev/null)"
cd "${CLAUDE_PROJECT_DIR:-.}" 2>/dev/null || exit 0
gitdir="$(git rev-parse --absolute-git-dir 2>/dev/null)" || exit 0
state="$gitdir/claude-guard"; mkdir -p "$state"; file="$state/${sid:-default}"

dirty="$(git status --porcelain)"
ahead="$(git rev-list --count '@{upstream}..HEAD' 2>/dev/null || git rev-list --count origin/main..HEAD 2>/dev/null || echo 0)"
# Сравниваем список файлов, а не содержимое: чужая работа в тех же файлах не вызывает повторов
now="$( { echo "$dirty"; [ "$ahead" = 0 ] || git rev-parse HEAD; } | sha256sum)"
before="$(cat "$file" 2>/dev/null)"
printf '%s' "$now" >"$file"

if [ "$mode" = start ]; then
  git config core.hooksPath .githooks
  find "$state" -type f -mtime +14 -delete
  exit 0
fi
{ [ -z "$dirty" ] && [ "$ahead" = 0 ]; } && exit 0
[ "$now" = "$before" ] && exit 0

python3 - "$ahead" <<'PY'
import json, sys
print(json.dumps({"decision": "block", "reason":
    f"В репозитории есть новые изменения, которых нет в origin (незапушенных коммитов: {sys.argv[1]}). "
    'Если работа закончена, выполни scripts/git_auto.sh "тип(область): суть" по правилам .claude/rules/git.md. '
    "Скрипт сам создаст ветку и PR. Чужие или незаконченные правки не коммить: передай скрипту только свои пути или скажи пользователю, что осталось."
}, ensure_ascii=False))
PY

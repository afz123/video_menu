#!/usr/bin/env bash
# Меняет пароль базы на случайный: в самой базе и в .env. Запускать в папке деплоя.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

password="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
umask 077
touch .env
tmp="$(mktemp .env.XXXX)"
trap 'rm -f "$tmp"' EXIT
grep -v '^POSTGRES_PASSWORD=' .env >"$tmp" || true
[ -z "$(tail -c1 "$tmp")" ] || echo >>"$tmp"
printf 'POSTGRES_PASSWORD=%s\n' "$password" >>"$tmp"

docker compose up -d db
# Пароль идёт через stdin, чтобы не попасть в список процессов
printf "ALTER USER CURRENT_USER WITH PASSWORD '%s';\n" "$password" |
  docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
mv "$tmp" .env
docker compose up -d
echo "✓ Пароль базы изменён и сохранён в .env"

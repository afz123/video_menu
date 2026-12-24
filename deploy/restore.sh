#!/usr/bin/env bash
# Восстанавливает базу из резервной копии. Нынешние данные перед этим сохраняются в новую копию.
#   bash restore.sh                                  список копий
#   bash restore.sh backups/videomenu_2026-01-31_03-00-00.dump
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ $# -eq 0 ]; then
  ls -lh backups/videomenu_*.dump 2>/dev/null || echo "Копий пока нет"
  exit 0
fi
[ -f "$1" ] || { echo "✗ Файла $1 нет" >&2; exit 1; }
file="/backups/$(basename "$1")"
[ -f "backups/$(basename "$1")" ] || { echo "✗ Положите файл в папку backups" >&2; exit 1; }

read -rp "Заменить все данные ресторана копией $(basename "$1")? Введите ДА: " answer
[ "$answer" = "ДА" ] || { echo "Ничего не изменено"; exit 1; }

docker compose up -d db backup
docker compose exec -T backup sh /backup.sh once
docker compose stop backend
trap 'docker compose up -d backend' EXIT
# Одной транзакцией: при ошибке база остаётся прежней
docker compose exec -T backup pg_restore --dbname="$(docker compose exec -T backup printenv PGDATABASE)" \
  --clean --if-exists --no-owner --single-transaction --exit-on-error "$file"
echo "✓ База восстановлена из $(basename "$1")"

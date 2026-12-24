#!/bin/sh
# Резервные копии базы. Работает в контейнере backup: копия при запуске и дальше раз в сутки.
#   docker compose exec backup sh /backup.sh once     сделать копию прямо сейчас
set -eu
trap "exit 0" TERM INT

DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
EVERY_SECONDS="${BACKUP_EVERY_SECONDS:-86400}"

make_copy() {
  mkdir -p "$DIR"
  umask 077
  file="$DIR/videomenu_$(date +%Y-%m-%d_%H-%M-%S).dump"
  # Недописанный файл не должен выглядеть готовой копией
  if pg_dump --format=custom --no-owner --file="$file.part" && pg_restore --list "$file.part" >/dev/null; then
    mv "$file.part" "$file"
    echo "✓ Копия $file, $(du -h "$file" | cut -f1)"
    # Старые копии удаляем только после удачной новой
    find "$DIR" -name 'videomenu_*.dump' -mtime "+$KEEP_DAYS" -delete
  else
    rm -f "$file.part"
    echo "✗ Копия не создана, старые копии сохранены" >&2
    return 1
  fi
}

if [ "${1:-}" = once ]; then
  make_copy
  exit
fi
while :; do
  if make_copy; then pause="$EVERY_SECONDS"; else pause=600; fi
  sleep "$pause" & wait $!
done

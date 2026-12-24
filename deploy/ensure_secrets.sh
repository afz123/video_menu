#!/usr/bin/env bash
# Создаёт случайные ключи подписи, если их ещё нет. Существующие ключи не меняет.
#   ensure_secrets.sh [каталог] [имя файла]     по умолчанию: рядом со скриптом, secrets.env
set -euo pipefail

DIR="$(cd "${1:-$(dirname "${BASH_SOURCE[0]}")}" && pwd)"
FILE="$DIR/${2:-secrets.env}"
# Прежний ключ QR уже опубликован в истории репозитория
OLD_QR_KEY="video_menu_luxury_qr_secret_salt_9981"  # allowlist secret
PUBLISHED="f7e77cd331e9a419af372f0b39de54c044756963d2ec2edc08e5f9e0f5a8a091 38ba248532a90ec84b698fcee998948f6929b723997355b82621e4ed09d1e55a"

umask 077
touch "$FILE"
chmod 600 "$FILE"

read_key() {  # имя, файл
  [ -f "$2" ] || return 0
  sed -n "s/^$1=//p" "$2" | tail -n1 | tr -d "\"'\r"
}
usable() {
  [ -n "$1" ] && [[ " $PUBLISHED " != *" $(printf '%s' "$1" | sha256sum | cut -d' ' -f1) "* ]]
}
write_key() {  # имя, значение
  local tmp; tmp="$(mktemp "$FILE.XXXX")"
  grep -v "^$1=" "$FILE" >"$tmp" || true
  [ -z "$(tail -c1 "$tmp")" ] || echo >>"$tmp"
  printf "%s='%s'\n" "$1" "$2" >>"$tmp"
  mv "$tmp" "$FILE"
}

volumes="$(docker volume ls -q 2>/dev/null || true)"
# Новая установка: у базы сразу свой пароль. На работающей его меняет set_db_password.sh
if [ -f "$DIR/docker-compose.yml" ] && [[ ! "$volumes" =~ video_?menu.*(pgdata|postgres_data) ]] \
    && ! grep -q '^POSTGRES_PASSWORD=.' "$DIR/.env" 2>/dev/null; then
  [ -z "$(tail -c1 "$DIR/.env" 2>/dev/null)" ] || echo >>"$DIR/.env"
  printf 'POSTGRES_PASSWORD=%s\n' "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')" >>"$DIR/.env"
  chmod 600 "$DIR/.env"
  echo "✓ Пароль базы создан"
fi
for name in JWT_SECRET_KEY QR_SECRET_KEY; do
  value="$(read_key "$name" "$FILE")"
  usable "$value" && continue
  value="$(read_key "$name" "$DIR/.env")"
  if usable "$value"; then
    write_key "$name" "$value"
    echo "✓ $name перенесён из .env"
    continue
  fi
  write_key "$name" "$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
  echo "✓ $name создан"
  # На работающей установке старые QR-коды уже напечатаны: принимаем их до перепечатки
  if [ "$name" = QR_SECRET_KEY ] && [[ "$volumes" =~ video_?menu.*(pgdata|postgres_data) ]]; then
    write_key QR_SECRET_KEY_PREVIOUS "$OLD_QR_KEY"
    echo "⚠ Перепечатайте QR-коды столов, затем удалите строку QR_SECRET_KEY_PREVIOUS из $FILE"
  fi
done

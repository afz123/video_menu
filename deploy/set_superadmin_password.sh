#!/usr/bin/env bash
# Задаёт пароль superadmin на сервере: в secrets.env попадает только хэш.
#   bash set_superadmin_password.sh     запускать в папке деплоя (по умолчанию /opt/video_menu)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FILE="$DIR/secrets.env"
NAME=IMMUTABLE_SUPERADMIN_HASH
MIN_LENGTH=12

fail() { echo "✗ $1" >&2; exit 1; }
command -v python3 >/dev/null || fail "Нужен python3: apt-get install -y python3"

IFS= read -rsp "Новый пароль superadmin: " password; echo
IFS= read -rsp "Повторите пароль: " repeat; echo
[ "$password" = "$repeat" ] || fail "Пароли не совпали, ничего не изменено"
[[ ! "$password" =~ ^[[:space:]]|[[:space:]]$ ]] || fail "Уберите пробелы в начале и в конце пароля"
[ "${#password}" -ge "$MIN_LENGTH" ] || fail "Нужно не меньше $MIN_LENGTH символов, ничего не изменено"

# Пароль передаём через stdin, чтобы он не попал в список процессов
hash="$(printf '%s' "$password" | python3 -c '
import hashlib, secrets, sys
salt = secrets.token_hex(16)
print(salt + "$" + hashlib.pbkdf2_hmac("sha256", sys.stdin.buffer.read(), salt.encode(), 100000).hex())')"

umask 077
touch "$FILE"
tmp="$(mktemp "$FILE.XXXX")"
trap 'rm -f "$tmp"' EXIT
grep -v "^$NAME=" "$FILE" >"$tmp" || true
[ -z "$(tail -c1 "$tmp")" ] || echo >>"$tmp"
# Одинарные кавычки: иначе docker compose примет $ в хэше за переменную
printf "%s='%s'\n" "$NAME" "$hash" >>"$tmp"
mv "$tmp" "$FILE"
echo "✓ Пароль сохранён в $FILE"

cd "$DIR"
bash ./ensure_secrets.sh
docker compose up -d backend
echo "✓ Бэкенд перезапущен. Логин: superadmin"

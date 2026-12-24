#!/usr/bin/env bash
# Все проверки проекта параллельно: pytest (частями), vitest, сборка Vite, актуальность memory/.
# Каждая часть pytest работает на своей копии засеянной SQLite-базы и storage,
# поэтому рабочая БД и backend/storage не затрагиваются.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/backend/venv/bin/python"
BIN="$ROOT/frontend/node_modules/.bin"
[ -x "$PY" ] || { echo "✗ Нет backend/venv. Запустите ./run_dev.sh"; exit 1; }
[ -x "$BIN/vitest" ] || { echo "✗ Нет frontend/node_modules. Выполните: cd frontend && npm install"; exit 1; }

WORK="$(mktemp -d)"
trap 'jobs -p | xargs -r kill 2>/dev/null; rm -rf "$WORK"' EXIT

# $1 — каталог с БД и storage, остальное — команда
isolated() {
  local d="$1"; shift
  ( cd "$ROOT/backend" && env ENVIRONMENT=test PYTHONPATH=. \
      DATABASE_URL="postgresql+asyncpg://x:x@127.0.0.1:1/x" \
      SQLITE_FALLBACK_URL="sqlite+aiosqlite:///$d/test.db" \
      STORAGE_DIR="$d/storage" VIDEOS_DIR="$d/storage/videos" TMP_DIR="$d/storage/tmp" "$@" )
}

# Seed кодирует 32 файла через FFmpeg, поэтому готовый шаблон кешируется.
# Ключ — содержимое файлов, от которых зависит seed. Схему и миграции conftest
# всё равно применяет к копии шаблона при каждом запуске.
prepare_template() {
  local cache="${XDG_CACHE_HOME:-$HOME/.cache}/video_menu_tests" key
  key="$( (cd "$ROOT/backend" && find requirements.txt app/models app/core/{config,database,security}.py \
      app/services/{seed_data,video_transcoder}.py -type f ! -name '*.pyc' -print0 | sort -z | xargs -0 sha256sum) | sha256sum | cut -c1-16)"
  TEMPLATE="$cache/$key"
  [ -d "$TEMPLATE" ] && return 0
  mkdir -p "$cache" "$WORK/template/storage/videos" "$WORK/template/storage/tmp"
  isolated "$WORK/template" timeout 180 "$PY" -c '
import asyncio
import app.main
from app.core.database import Base, init_engine
from app.services.seed_data import seed_database
async def main():
    engine = await init_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await seed_database()
    await engine.dispose()
asyncio.run(main())' >"$WORK/seed.log" 2>&1 || { tail -30 "$WORK/seed.log"; echo "✗ Не удалось подготовить тестовую БД"; return 1; }
  find "$cache" -mindepth 1 -maxdepth 1 -type d -mmin +1440 -exec rm -rf {} +
  mv -T "$WORK/template" "$TEMPLATE" 2>/dev/null || [ -d "$TEMPLATE" ]
}

NAMES=(); PIDS=()
start() { local n="$1"; shift; "$@" >"$WORK/$n.log" 2>&1 & NAMES+=("$n"); PIDS+=($!); }

START=$SECONDS
start memory  "$PY" "$ROOT/scripts/memory_sync.py" --check
start vitest  bash -c "cd '$ROOT/frontend' && '$BIN/vitest' run"
start build   bash -c "cd '$ROOT/frontend' && '$BIN/vite' build --outDir '$WORK/dist' --emptyOutDir"

FAILED=0
if prepare_template; then
  SHARDS=$(( $(nproc) / 2 )); (( SHARDS < 1 )) && SHARDS=1; (( SHARDS > 4 )) && SHARDS=4
  mapfile -t FILES < <(cd "$ROOT/backend" && ls -S tests/test_*.py)
  for ((s = 0; s < SHARDS; s++)); do
    part=(); for ((i = s; i < ${#FILES[@]}; i += SHARDS)); do part+=("${FILES[$i]}"); done
    (( ${#part[@]} )) || continue
    cp -r "$TEMPLATE" "$WORK/db$s"
    start "pytest-$((s + 1))" isolated "$WORK/db$s" timeout 300 "$PY" -m pytest -q -p no:cacheprovider "${part[@]}"
  done
else
  FAILED=1
fi

for i in "${!PIDS[@]}"; do
  if wait "${PIDS[$i]}"; then
    grep -h '^Напоминание' "$WORK/${NAMES[$i]}.log"
    echo "✓ ${NAMES[$i]}: $(grep -E 'passed|Tests |built in' "$WORK/${NAMES[$i]}.log" | tail -1 | sed 's/^ *//')"
  else
    FAILED=1; echo "✗ ${NAMES[$i]}"; tail -40 "$WORK/${NAMES[$i]}.log"
  fi
done
echo "Время: $((SECONDS - START)) с"
exit "$FAILED"

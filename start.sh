#!/usr/bin/env bash
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
HOST_OS="$(uname -s)"
case "$HOST_OS" in
  Darwin) echo "ОС: macOS ($(uname -m))" ;;
  Linux) echo "ОС: Linux ($(uname -m)); Docker Engine или Docker Desktop" ;;
  MINGW*|MSYS*|CYGWIN*)
    echo 'ОС: Windows; передаю запуск PowerShell…'
    if command -v cygpath >/dev/null 2>&1; then launcher="$(cygpath -w "$ROOT/start.ps1")"; else launcher="$ROOT/start.ps1"; fi
    windows_args=()
    if [[ "${1:-}" == --restore ]]; then windows_args+=(-Restore); shift; fi
    if [[ -n "${1:-}" ]]; then
      if command -v cygpath >/dev/null 2>&1; then windows_archive="$(cygpath -w "$1")"; else windows_archive="$1"; fi
      windows_args+=(-Archive "$windows_archive")
    fi
    exec powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$launcher" "${windows_args[@]}"
    ;;
  *) echo "Операционная система не поддерживается: $HOST_OS" >&2; exit 1 ;;
esac

if ! command -v docker >/dev/null 2>&1; then
  echo 'Установите Docker Desktop: https://www.docker.com/products/docker-desktop/' >&2
  exit 1
fi
COMPOSE=(docker compose)
if docker compose version >/dev/null 2>&1; then
  :
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  echo 'Установите Docker Compose v2.' >&2
  exit 1
fi
"${COMPOSE[@]}" version >/dev/null
if ! docker info >/dev/null 2>&1; then
  if [[ "$(docker context show)" == colima ]] && command -v colima >/dev/null; then
    colima start
  elif [[ "$(uname -s)" == Darwin ]]; then
    open -a Docker
  fi
  echo 'Ожидаю Docker Desktop…'
  for ((attempt=0; attempt<60; attempt++)); do
    if docker info >/dev/null 2>&1; then break; fi
    sleep 2
  done
  if ! docker info >/dev/null 2>&1; then echo 'Запустите Docker Desktop и повторите команду.' >&2; exit 1; fi
fi
if [[ "$(docker info --format '{{.OSType}}')" != linux ]]; then
  echo 'Docker должен использовать Linux containers (в Windows переключите Docker Desktop).' >&2
  exit 1
fi

force=()
if [[ "${1:-}" == --restore ]]; then force=(--force); shift; fi
archive="${1:-}"
if [[ -z "$archive" && ( ! -f models/review-neural.pt || ${#force[@]} -gt 0 ) ]]; then
  for candidate in "$ROOT"/contextiq-weights-*.tar.gz; do
    if [[ -f "$candidate" ]]; then archive="$candidate"; fi
  done
fi
mounts=()
restore_args=()
if [[ -n "$archive" ]]; then
  if [[ ! -f "$archive" ]]; then echo "Архив не найден: $archive" >&2; exit 1; fi
  archive="$(cd -- "$(dirname -- "$archive")" && pwd)/$(basename -- "$archive")"
  mounts=(--volume "$archive:/restore/weights.tar.gz:ro")
  restore_args=(--archive /restore/weights.tar.gz)
fi

mkdir -p .local/ml/models .local/asr
echo 'Подготавливаю сервис моделей (первый запуск требует интернета)…'
"${COMPOSE[@]}" --profile local build ai-service
echo 'Проверяю и восстанавливаю веса…'
"${COMPOSE[@]}" --profile local run --rm --no-deps --user "$(id -u):$(id -g)" \
  --volume "$ROOT:/workspace" "${mounts[@]}" --workdir /workspace --entrypoint python \
  ai-service scripts/prepare_review_models.py "${restore_args[@]}" "${force[@]}"
export MODELS_VERSION
MODELS_VERSION="$(cat .local/ml/models/version.txt)"
if [[ "$MODELS_VERSION" == reviews-neural-* || "$MODELS_VERSION" == reviews-six-* || "$MODELS_VERSION" == reviews-spectrum-* ]]; then
  export CONTEXTIQ_EMOTION_MODE=demo CONTEXTIQ_REVIEW_AUDIO_DIR=""
elif [[ "$MODELS_VERSION" == reviews-public-* ]]; then
  export CONTEXTIQ_EMOTION_MODE=demo CONTEXTIQ_REVIEW_AUDIO_DIR="/models/$MODELS_VERSION"
else
  export CONTEXTIQ_EMOTION_MODE=local CONTEXTIQ_REVIEW_AUDIO_DIR=""
fi
echo 'Запускаю ContextIQ…'
"${COMPOSE[@]}" --profile local up --build --wait --wait-timeout 240
if [[ "$MODELS_VERSION" == reviews-spectrum-* ]]; then
  "${COMPOSE[@]}" --profile local exec -T ai-service python -m app.check_spectrum
fi
echo 'ContextIQ готов: http://localhost:5173'
if [[ "${CONTEXTIQ_NO_BROWSER:-0}" != 1 ]]; then
  if [[ "$(uname -s)" == Darwin ]]; then open http://localhost:5173
  elif command -v xdg-open >/dev/null 2>&1; then xdg-open http://localhost:5173 >/dev/null 2>&1 || true; fi
fi

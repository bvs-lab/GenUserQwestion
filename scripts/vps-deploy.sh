#!/bin/sh
# Деплой на VPS из Docker Hub.
# Использование:
#   1. Скопируйте на сервер: docker-compose.hub.yml, .env
#   2. sh scripts/vps-deploy.sh

set -eu

cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "Ошибка: файл .env не найден. Скопируйте .env с локальной машины."
  exit 1
fi

if [ ! -f docker-compose.hub.yml ]; then
  echo "Ошибка: docker-compose.hub.yml не найден."
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "Ошибка: Docker не установлен."
  exit 1
fi

echo "=== Pull образа ==="
docker compose -f docker-compose.hub.yml pull

echo ""
echo "=== Запуск ==="
docker compose -f docker-compose.hub.yml up -d

echo ""
echo "=== Статус ==="
docker compose -f docker-compose.hub.yml ps

echo ""
echo "=== Health (localhost) ==="
sleep 2
curl -sf http://127.0.0.1:8080/health || echo "Health check не прошёл — смотрите логи ниже"

echo ""
echo "=== Последние логи ==="
docker compose -f docker-compose.hub.yml logs --tail 20

echo ""
echo "Готово. UI: http://<IP-VPS>:8080"

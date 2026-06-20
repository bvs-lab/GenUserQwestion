# Генератор пользовательских вопросов

Агент загружает HTML по ссылке, извлекает текст и через LLM (ProxyAPI) формирует 5 вопросов, которые мог задать пользователи.

## Запуск

### CLI

```bash
cd user_questions
pip install -r requirements.txt
cp ../.env.example ../.env   # заполните OPENAI_API_KEY
python agent.py https://docs.python.org/3/tutorial/
```

### Web (FastAPI)

```bash
docker compose up --build
```

Откройте http://localhost:8080

## Деплой на VPS (Docker Hub)

Образ: `docker.io/bvslab/user-questions-agent:latest`

### 1. На VPS — Docker

```bash
# Ubuntu/Debian
sudo apt update && sudo apt install -y docker.io docker-compose-v2
sudo usermod -aG docker $USER
# перелогиньтесь или: newgrp docker
```

### 2. Скопируйте на сервер только 2 файла

С локальной машины (PowerShell):

```powershell
scp docker-compose.hub.yml .env user@YOUR_VPS_IP:~/user-questions/
```

Или вручную создайте папку `~/user-questions/` и положите туда:
- `docker-compose.hub.yml`
- `.env` (с ключами OPENAI, LOGTAIL, DOCKERHUB_USER=bvslab)

### 3. Запуск на VPS

```bash
cd ~/user-questions
docker compose -f docker-compose.hub.yml pull
docker compose -f docker-compose.hub.yml up -d
```

Или одной командой:

```bash
sh scripts/vps-deploy.sh
```

### 4. Проверка

```bash
curl http://127.0.0.1:8080/health
docker compose -f docker-compose.hub.yml logs -f
```

В браузере: `http://IP-VPS:8080`

### 5. Firewall (если порт закрыт)

```bash
sudo ufw allow 8080/tcp
sudo ufw reload
```

### 6. Обновление после нового push

```bash
cd ~/user-questions
docker compose -f docker-compose.hub.yml pull
docker compose -f docker-compose.hub.yml up -d --force-recreate
```

### Важно

- После изменения `.env` нужен `--force-recreate`, не просто `restart`
- Репозиторий **публичный** — `docker login` не нужен для pull
- Не коммитьте `.env` в git

## API

- `GET /health` — статус сервиса и модель
- `POST /api/generate` — SSE-поток генерации (`{"url": "https://..."}`)

## Pipeline в UI

Статусы шагов отображаются в pipeline: **Ожидание → Выполняется → Готово / Ошибка**.

1. Загрузка HTML  
2. Извлечение текста  
3. Генерация вопросов  
4. Готово  

## Переменные окружения

См. `.env.example`. Ключевые:

- `OPENAI_API_KEY` — ключ ProxyAPI  
- `OPENAI_BASE_URL` — по умолчанию `https://api.proxyapi.ru/openai/v1`  
- `OPENAI_MODEL` — `gpt-4o` или `gpt-3.5-turbo`  
- `LOGTAIL_SOURCE_TOKEN` / `LOGTAIL_INGESTING_HOST` — Better Stack  

## Структура

```
user_questions/
├── agent.py           # run(url), CLI, SSE-события
├── openai_module.py   # LLM через ProxyAPI
├── page_fetcher.py    # загрузка и парсинг HTML
├── config.py
├── logging_setup.py
├── main.py            # FastAPI
└── requirements.txt
frontend/              # веб-интерфейс приёмки
```

---
name: deploy
description: Поднять сервис локально или на удалённом сервере через docker compose, обновить его, сделать бэкап. Использовать, когда просят «подними», «задеплой», «обнови сервер», «открой с телефона».
---
# Запуск и деплой

В `.env` нужен `CREATE_KEY` (`openssl rand -hex 24`), образец в `.env.example`.

Локально: `docker compose up -d --build --wait`, порт 47821. Ссылка для создания тестов: `tools/zyrk.py link`. Корень сайта намеренно отвечает 404.
С телефона в той же сети: `APP_BIND=0.0.0.0` в `.env`.

## Удалённый сервер
Сервис стоит за уже работающим nginx, на домене с другими сервисами, под своим путём. HTTPS делает nginx.

1. `.env` на сервере: свой `CREATE_KEY` и `PUBLIC_BASE_URL=https://example.com/flash` (с путём, без `/` на конце).
2. `docker compose up -d --build --wait`. Порт слушает только 127.0.0.1.
3. Вставить `deploy/nginx-location.conf` в `server {}` этого домена, поправив путь и порт. Затем `nginx -t` и reload.
4. Проверка: `curl -fsS https://example.com/flash/healthz`.
5. На ноутбуке в `.env`: `ZYRK_CREATE_URL=https://example.com/flash/new?key=...`.

Если nginx сам работает в контейнере, 127.0.0.1 хоста ему недоступен: подключить его к сети `zyrk-flash-test_default` и указать `proxy_pass http://app:8000;`.
Перед действиями на удалённом сервере получить согласие пользователя: рядом чужие сервисы.

## Данные
SQLite и картинки лежат в томе `zyrk-flash-test_data`. `docker compose down` их сохраняет, `down -v` **удаляет все результаты**: без прямой просьбы не запускать.

Удалить один тест с результатами (сначала показать список пользователю):
```bash
docker compose exec app python -m app.admin list
docker compose exec app python -m app.admin rm <id>
```

Бэкап (согласованная копия базы внутри тома, затем архив):
```bash
docker compose exec app python -c "import sqlite3;s=sqlite3.connect('/data/zyrk.sqlite3');d=sqlite3.connect('/data/backup.sqlite3');s.backup(d)"
docker compose exec app tar cz -C /data backup.sqlite3 media > zyrk-backup.tgz
```

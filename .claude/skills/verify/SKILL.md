---
name: verify
description: Прогнать проверки проекта (тесты API и сквозные тесты в браузере). Использовать после любых изменений в app/ или tools/.
---
# Проверка

```bash
uv run --no-project --with-requirements requirements.txt --with pytest pytest -q -p no:cacheprovider tests/test_api.py
# отдельный стенд со своим томом, чтобы не засорять настоящие данные
export COMPOSE_PROJECT_NAME=zyrk-e2e APP_PORT=47822 CREATE_KEY=e2e PUBLIC_BASE_URL=
docker compose up -d --build --wait && tests/e2e.py "http://localhost:47822/new?key=e2e" out/shots
docker compose down -v   # только с COMPOSE_PROJECT_NAME=zyrk-e2e: удаляет том
```

E2E сам запускает отдельный headless Brave с временным профилем и параллельно проходит тест как десктоп, два телефона, светлая тема, строгий режим и автор. Скриншоты сетки посмотреть глазами.
На боевом сервере не запускать.

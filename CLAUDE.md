# Zyrk Flash Test

A/B-тест обложек YouTube: друзья ищут видео в ленте на время, затем голосуют. FastAPI + SQLite, фронтенд без сборки, docker compose.

- `app/` сервис, `app/static/` страницы, `tools/zyrk.py` локальные инструменты, `tests/`.
- Сервис живёт за nginx под путём из `PUBLIC_BASE_URL`: адреса в JS строить от `BASE`, в Python через `local()`/`base()`.
- `app/static/collector.js`: единственная логика сбора ленты (и букмарклет, и CLI).
- `app/agent.md`: инструкция для внешних ИИ-агентов, отдаётся по `/agent.md?key=`. Меняется API создания — меняй и её.
- `app/static/card.js`: одна карточка для кандидата и фона. Любое видимое отличие между ними портит замер.
- Повторяемые действия оформляем скиллами в `.claude/skills/`. Появилась новая рутина — добавь скилл.

## Документы (docs/HUMAN-VS-GENERATED-POLICY.md)
- Сначала читай `docs/human/`. Не редактируй его: предложения и противоречия пиши в `docs/ISSUES.md`.
- Всё своё пиши в `docs/generated/` с шапкой `source`. `docs/archive/` не читай без просьбы.

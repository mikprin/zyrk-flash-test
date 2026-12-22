#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["websockets>=13", "httpx>=0.27"]
# ///
"""Локальные инструменты Zyrk: браузер, сбор ленты, создание теста, результаты."""
import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
COLLECTOR = ROOT / "app/static/collector.js"


def env(name: str, default: str) -> str:
    if name in os.environ:
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            m = re.match(rf"\s*{name}\s*=\s*([^\s#]*)", line)
            if m:
                return m[1].strip("\"'")
    return default


PORT = env("DEBUGGING_PORT", "9222")
CREATE_URL = env("ZYRK_CREATE_URL", "") or (
    f"http://localhost:{env('APP_PORT', '47821')}/new?key={env('CREATE_KEY', '')}")


def browser_ws() -> str | None:
    try:
        return httpx.get(f"http://127.0.0.1:{PORT}/json/version", timeout=2).json()["webSocketDebuggerUrl"]
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def cmd_browser(_) -> None:
    if browser_ws():
        print(f"Браузер уже слушает порт {PORT}")
        return
    subprocess.Popen(["brave-browser", f"--remote-debugging-port={PORT}",
                      f"--user-data-dir={Path.home()}/.config/brave-debug"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        if browser_ws():
            print(f"Браузер запущен на порту {PORT}")
            return
        time.sleep(0.5)
    sys.exit(f"Браузер не ответил на порту {PORT}")


class CDP:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def call(self, method: str, session: str | None = None, **params):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params}
        if session:
            msg["sessionId"] = session
        await self.ws.send(json.dumps(msg))
        while True:
            r = json.loads(await self.ws.recv())
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(f"{method}: {r['error']['message']}")
                return r["result"]

    async def eval(self, session: str, js: str):
        r = await self.call("Runtime.evaluate", session, expression=js, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "JS error"))
        return r["result"].get("value")


async def collect(url: str, limit: int, anonymous: bool) -> list[dict]:
    ws = browser_ws()
    if not ws:
        sys.exit(f"На порту {PORT} нет браузера. Запустите: tools/zyrk.py browser")
    async with websockets.connect(ws, max_size=None) as sock:
        c = CDP(sock)
        ctx = (await c.call("Target.createBrowserContext"))["browserContextId"] if anonymous else None
        target = None
        try:
            # Своя фоновая вкладка: открытые вкладки пользователя не трогаем
            target = (await c.call("Target.createTarget", url="about:blank", background=True,
                                   **({"browserContextId": ctx} if ctx else {})))["targetId"]
            s = (await c.call("Target.attachToTarget", targetId=target, flatten=True))["sessionId"]
            await c.call("Emulation.setFocusEmulationEnabled", s, enabled=True)
            await c.call("Emulation.setDeviceMetricsOverride", s, width=1600, height=1000,
                         deviceScaleFactor=1, mobile=False)
            if anonymous:  # без аккаунта YouTube берёт язык из заголовка
                await c.call("Network.enable", s)
                await c.call("Network.setExtraHTTPHeaders", s, headers={"Accept-Language": "ru-RU,ru;q=0.9"})
            await c.call("Page.navigate", s, url=url)
            js, best = f"({COLLECTOR.read_text().strip()})('json')", []
            deadline, stable = time.monotonic() + 40, 0
            while time.monotonic() < deadline and stable < 6:
                await asyncio.sleep(1)
                items = json.loads(await c.eval(s, js) or "[]")
                avatars = sum(bool(i["channel_avatar_url"]) for i in items)
                before = sum(bool(i["channel_avatar_url"]) for i in best)
                stable = stable + 1 if items and (len(items), avatars) <= (len(best), before) else 0
                if (len(items), avatars) > (len(best), before):
                    best = items
                if len(best) >= limit and all(i["channel_avatar_url"] for i in best[:limit]):
                    break
                await c.eval(s, "window.scrollBy(0, 700)")  # подгружает карточки и ленивые аватарки
            return best[:limit]
        finally:
            if target:
                await c.call("Target.closeTarget", targetId=target)
            if ctx:
                await c.call("Target.disposeBrowserContext", browserContextId=ctx)


def cmd_collect(a) -> None:
    items = asyncio.run(collect(a.url, a.limit, a.anonymous))
    if len(items) < 8:
        sys.exit(f"Собрано {len(items)} видео, нужно минимум 8. Пустая главная? Войдите в аккаунт или дайте --url поиска.")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n")
    print(f"{out}: видео {len(items)}, с аватаркой {sum(bool(i['channel_avatar_url']) for i in items)}")


def cmd_link(a) -> None:
    print(CREATE_URL.replace("/new?", "/agent.md?") if a.agent else CREATE_URL)


def cmd_create(a) -> None:
    server, _, key = a.create_url.partition("/new?key=")
    if not key:
        sys.exit("Нужна секретная ссылка вида https://домен/путь/new?key=... (ZYRK_CREATE_URL или CREATE_KEY в .env)")
    cands, files = [], []
    for spec in a.image:
        label, sep, path = spec.partition("=")
        p = Path(path if sep else spec).expanduser()
        if not p.is_file():
            sys.exit(f"Нет файла: {p}")
        cands.append({"label": label if sep else p.stem})
        files.append(("files", (p.name, p.read_bytes())))
    if a.avatar:
        files.append(("avatar", ("avatar", Path(a.avatar).expanduser().read_bytes())))
    config = {"tester_prompt": a.prompt, "channel_name": a.channel, "video_title": a.title,
              "duration": a.duration, "views_and_date": a.views, "theme_mode": a.theme,
              "flash_mode": a.mode, "rounds_per_tester": a.rounds, "candidates": cands,
              "feed": json.loads(Path(a.feed).read_text()) if a.feed else []}
    r = httpx.post(f"{server}/api/v1/tests", params={"key": key}, data={"config": json.dumps(config)}, files=files, timeout=90)
    if r.is_error:
        sys.exit(f"Сервер отказал ({r.status_code}): {r.text}")
    d = r.json()
    out = ROOT / "out/tests" / f"{d['test_id']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(d, indent=1) + "\n")
    print(json.dumps(d, indent=1))
    print(f"Ссылки сохранены: {out}", file=sys.stderr)


def cmd_results(a) -> None:
    if a.test.startswith("http"):
        m = re.match(r"(https?://.+?)/(?:r|api/v1/tests)/([^/?]+).*[?&]key=([^&]+)", a.test)
        if not m:
            sys.exit("Нужна приватная ссылка с ?key=")
        url = f"{m[1]}/api/v1/tests/{m[2]}/export.{a.format}?key={m[3]}"
    else:
        saved = ROOT / "out/tests" / f"{a.test}.json"
        if not saved.exists():
            sys.exit(f"Нет {saved}. Передайте приватную ссылку целиком.")
        url = json.loads(saved.read_text())[f"export_{a.format}_url"]
    r = httpx.get(url, timeout=30)
    if r.is_error:
        sys.exit(f"Сервер ответил {r.status_code}: {r.text}")
    print(r.text)


p = argparse.ArgumentParser(description=__doc__)
sub = p.add_subparsers(required=True)
q = sub.add_parser("browser", help="запустить Brave с портом отладки")
q.set_defaults(fn=cmd_browser)
q = sub.add_parser("collect", help="собрать ленту YouTube в JSON")
q.add_argument("--url", default="https://www.youtube.com/", help="главная (по умолчанию) или страница поиска")
q.add_argument("--limit", type=int, default=25)
q.add_argument("--anonymous", action="store_true", help="без аккаунта; на главной будет пусто, нужен --url поиска")
q.add_argument("--out", default=str(ROOT / "out/feed.json"))
q.set_defaults(fn=cmd_collect)
q = sub.add_parser("link", help="показать секретную ссылку создания")
q.add_argument("--agent", action="store_true", help="ссылка на инструкцию для ИИ-агента")
q.set_defaults(fn=cmd_link)
q = sub.add_parser("create", help="создать тест")
q.add_argument("image", nargs="+", help='"Название гипотезы=путь.png" или просто путь, от 2 до 6')
q.add_argument("--prompt", required=True, help="задание для друзей")
q.add_argument("--channel", required=True)
q.add_argument("--title", required=True)
q.add_argument("--feed", help="JSON от collect; без него берётся готовый набор")
q.add_argument("--avatar")
q.add_argument("--duration", default="12:45")
q.add_argument("--views", default="18 тыс. просмотров • 3 часа назад")
q.add_argument("--theme", choices=["dark", "light", "auto"], default="dark")
q.add_argument("--mode", choices=["search", "strict"], default="search")
q.add_argument("--rounds", type=int, default=3)
q.add_argument("--create-url", default=CREATE_URL, help="секретная ссылка создания; по умолчанию из .env")
q.set_defaults(fn=cmd_create)
q = sub.add_parser("results", help="скачать результаты")
q.add_argument("test", help="ID теста, созданного отсюда, или приватная ссылка")
q.add_argument("--format", choices=["md", "json", "csv"], default="md")
q.set_defaults(fn=cmd_results)

if __name__ == "__main__":
    args = p.parse_args()
    args.fn(args)

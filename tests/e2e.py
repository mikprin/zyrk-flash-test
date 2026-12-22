#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["websockets>=13", "httpx>=0.27", "pillow>=11"]
# ///
"""Сквозная проверка живого сервиса в отдельном headless-браузере с временным профилем.
tests/e2e.py [секретная ссылка создания] [папка для скриншотов]"""
import asyncio
import base64
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets
from PIL import Image, ImageDraw

SHOTS = Path(sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix="zyrk-e2e-"))
SHOTS.mkdir(parents=True, exist_ok=True)
spec = importlib.util.spec_from_file_location("zyrk", Path(__file__).parent.parent / "tools/zyrk.py")
zyrk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zyrk)
CREATE_URL = sys.argv[1] if len(sys.argv) > 1 else zyrk.CREATE_URL
URL, _, KEY = CREATE_URL.partition("/new?key=")
TITLE = "Мой тестовый ролик про сервер"


def image(color, word):
    im = Image.new("RGB", (1280, 720), color)
    ImageDraw.Draw(im).text((80, 260), word, fill="white", font_size=200)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


IMAGES = [image("#b3261e", "RED"), image("#14539a", "BLUE"), image("#1c6b3a", "GREEN")]


class Tab:
    """Свой websocket на вкладку, чтобы сценарии шли параллельно."""

    def __init__(self, sock, c, s, name):
        self.sock, self.c, self.s, self.name, self.touch = sock, c, s, name, False

    @classmethod
    async def open(cls, ws, name, w, h, mobile=False):
        sock = await websockets.connect(ws, max_size=None)
        c = zyrk.CDP(sock)
        ctx = (await c.call("Target.createBrowserContext"))["browserContextId"]
        t = (await c.call("Target.createTarget", url="about:blank", browserContextId=ctx))["targetId"]
        s = (await c.call("Target.attachToTarget", targetId=t, flatten=True))["sessionId"]
        tab = cls(sock, c, s, name)
        tab.touch = mobile
        await c.call("Emulation.setDeviceMetricsOverride", s, width=w, height=h, deviceScaleFactor=1, mobile=mobile)
        if mobile:
            await c.call("Emulation.setTouchEmulationEnabled", s, enabled=True)
        return tab

    async def js(self, code):
        return await self.c.eval(self.s, code)

    async def until(self, code, timeout=25):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                if v := await self.js(f"!!({code})"):
                    return v
            except RuntimeError:
                pass
            await asyncio.sleep(0.05)
        await self.shot("FAIL")
        raise AssertionError(f"{self.name}: не дождались {code}; на экране: {await self.js('document.body.innerText.slice(0,400)')}")

    async def shot(self, name):
        r = await self.c.call("Page.captureScreenshot", self.s, format="png")
        (SHOTS / f"{self.name}-{name}.png").write_bytes(base64.b64decode(r["data"]))

    async def click(self, x, y):
        if self.touch:
            await self.c.call("Input.dispatchTouchEvent", self.s, type="touchStart", touchPoints=[{"x": x, "y": y}])
            await self.c.call("Input.dispatchTouchEvent", self.s, type="touchEnd", touchPoints=[])
        else:
            for t in ("mousePressed", "mouseReleased"):
                await self.c.call("Input.dispatchMouseEvent", self.s, type=t, x=x, y=y, button="left", clickCount=1)

    async def click_on(self, selector):
        q = json.dumps(selector)
        await self.js(f"document.querySelector({q}).scrollIntoView({{block:'center'}})")
        x, y = json.loads(await self.js(f"(()=>{{const r=document.querySelector({q}).getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2])}})()"))
        await self.click(x, y)


def create(**over):
    cfg = {"tester_prompt": "Найди моё видео про сервер", "channel_name": "Тестовый канал", "video_title": TITLE,
           "candidates": [{"label": x} for x in ("H1 красная", "H2 синяя", "H3 зелёная")], **over}
    r = httpx.post(f"{URL}/api/v1/tests", params={"key": KEY}, data={"config": json.dumps(cfg)}, timeout=90,
                   files=[("files", (f"{i}.png", b)) for i, b in enumerate(IMAGES)])
    assert r.status_code == 201, r.text
    return r.json()


async def tester(ws, name, w, h, mobile=False, strict=False, theme="dark"):
    t = await asyncio.to_thread(create, flash_mode="strict" if strict else "search", theme_mode=theme)
    tab = await Tab.open(ws, name, w, h, mobile)
    await tab.c.call("Page.navigate", tab.s, url=t["public_url"])
    await tab.until("document.querySelector('.btn.primary') && !document.querySelector('.btn.primary').disabled")
    await tab.shot("1-start")
    await tab.click_on(".btn.primary")
    seen = []
    for i in range(1, 4):
        await tab.until(f"document.querySelector('.cross:not(:disabled)') && document.querySelector('.crosshint').textContent.includes('Раунд {i} ')")
        if i == 1:
            await tab.shot("2-cross")
        before_show = time.monotonic()
        await tab.click(w / 2, h / 2)
        await tab.until("document.querySelector('.grid.on')")
        shown = time.monotonic()
        g = json.loads(await tab.js("""JSON.stringify([...document.querySelectorAll('.grid .yt-card')].map(c=>{
            const r=c.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,t:c.querySelector('.yt-title').textContent}}))"""))
        assert len(g) == (6 if mobile else 9), len(g)
        assert all(c["x"] >= 0 and c["y"] >= 0 and c["x"] + c["w"] <= w and c["y"] + c["h"] <= h for c in g), "сетка не влезла"
        hits = [k for k, c in enumerate(g) if c["t"] == TITLE]
        assert len(hits) == 1 and (mobile or hits[0] != 4), hits
        if i == 1:
            await tab.shot("3-grid")
        if strict:
            await tab.until("document.querySelector('.grid.masked')")
            if i == 1:
                await tab.shot("4-masked")
        await asyncio.sleep(0.12)  # касания раньше первого кадра сервис намеренно не засчитывает
        at = lambda c: (c["x"] + c["w"] / 2, c["y"] + c["w"] * 9 / 32)
        if i == 2:
            await tab.click(*at(g[(hits[0] + 1) % len(g)]))
        before_hit = time.monotonic()
        if not (strict and i == 2):
            await tab.click(*at(g[hits[0]]))
        seen.append((hits[0], (before_hit - shown) * 1000, (time.monotonic() - before_show) * 1000))
    await tab.until("document.querySelectorAll('.choices button').length === 3")
    await tab.click_on(".choices button:nth-child(2)")
    await tab.until("!document.querySelector('.choice form').hidden")
    await tab.js("document.querySelector('.choice textarea').value='Самая яркая'")
    await tab.shot("5-choice")
    await tab.click_on(".choice form .btn")
    await tab.until("document.body.innerText.includes('Спасибо')")
    d = httpx.get(t["export_json_url"]).json()
    s = d["sessions_raw"][0]
    assert s["completed_at"] and s["tester_comment"] == "Самая яркая" and s["explicit_vote_candidate_id"] == s["choice_order"][1]
    assert [r["grid_slot_index"] for r in s["rounds"]] == [x[0] for x in seen]
    assert [r["misclicks"] for r in s["rounds"]] == [0, 1, 0]
    assert [r["found"] for r in s["rounds"]] == [True, not strict, True]
    for r, (_, low, high) in zip(s["rounds"], seen):
        if r["found"]:  # сетка точно была видна дольше low и меньше high; 34 мс — два кадра на показ
            assert low - 34 <= r["time_to_find_ms"] <= high + 1, (low, r["time_to_find_ms"], high)
    assert len({r["candidate_id"] for r in s["rounds"]}) == 3
    assert s["device"]["type"] == ("mobile" if mobile else "desktop") and s["device"]["theme_rendered"] == theme
    # повторный заход помечается
    await tab.c.call("Page.navigate", tab.s, url=f"{URL}/t/{t['test_id']}")
    await tab.until("document.body.innerText.includes('уже проходили')")
    return [(round(a), r["time_to_find_ms"], round(b)) for r, (_, a, b) in zip(s["rounds"], seen)]


async def author(ws):
    tab = await Tab.open(ws, "author", 1280, 1000)
    await tab.c.call("Page.navigate", tab.s, url=CREATE_URL)
    await tab.until("document.querySelector('#bookmarklet').href.startsWith('javascript:')")
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for i, b in enumerate(IMAGES):
            paths.append(f"{d}/variant{i}.png")
            Path(paths[-1]).write_bytes(b)
        root = (await tab.c.call("DOM.getDocument", tab.s))["root"]["nodeId"]
        node = (await tab.c.call("DOM.querySelector", tab.s, nodeId=root, selector="#files"))["nodeId"]
        await tab.c.call("DOM.setFileInputFiles", tab.s, nodeId=node, files=paths)
        await tab.until("document.querySelectorAll('.cand').length === 3")
        await tab.js("""for (const [k,v] of Object.entries({video_title:'Мой ролик',channel_name:'Мой канал',tester_prompt:'Найди мой ролик'}))
            { const e=document.querySelector(`[name=${k}]`); e.value=v; e.dispatchEvent(new Event('input',{bubbles:true})) }""")
        await tab.js("document.querySelector('#form').scrollIntoView()")
        await tab.shot("1-form")
        await tab.click_on("#submit")
        await tab.until("location.pathname.includes('/r/') && !document.querySelector('#body').hidden", 60)
    assert await tab.js("document.querySelectorAll('.linkrow').length") == 4
    assert await tab.js("document.querySelectorAll('#rows tr').length") == 3
    await asyncio.sleep(0.3)
    await tab.shot("2-report")


async def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        proc = subprocess.Popen(["brave-browser", "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}",
                                 "--no-first-run", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            f = Path(profile) / "DevToolsActivePort"
            for _ in range(100):
                if f.exists() and len(f.read_text().splitlines()) == 2:
                    break
                await asyncio.sleep(0.1)
            port, path = f.read_text().splitlines()
            ws = f"ws://127.0.0.1:{port}{path}"
            jobs = {"desktop": tester(ws, "desktop", 1440, 900), "light": tester(ws, "light", 1920, 1080, theme="light"),
                    "mobile": tester(ws, "mobile", 390, 844, mobile=True), "small": tester(ws, "small", 360, 640, mobile=True),
                    "strict": tester(ws, "strict", 1440, 900, strict=True), "author": author(ws)}
            res = await asyncio.gather(*(asyncio.wait_for(j, 60) for j in jobs.values()), return_exceptions=True)
        finally:
            proc.terminate()
            proc.wait(10)
    bad = 0
    for n, r in zip(jobs, res):
        bad += isinstance(r, BaseException)
        print(f"{'FAIL' if isinstance(r, BaseException) else 'ok  '} {n}: {r!r}")
    print("Скриншоты:", SHOTS)
    sys.exit(bool(bad))


asyncio.run(main())

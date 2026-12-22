"""uv run --with-requirements requirements.txt --with pytest pytest -q tests/test_api.py"""
import io
import json
import os
import random
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp()
os.environ["CREATE_KEY"] = "секрет"
os.environ["PUBLIC_BASE_URL"] = ""
sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main, media, stats

REAL_CACHE = media.cache_feed
FEED = [{"video_id": f"video{i:06d}", "title": f"Видео {i}", "channel_name": f"Канал {i}"} for i in range(12)]
DEVICE = {"type": "desktop", "viewport_width": 1400, "viewport_height": 900, "theme_rendered": "dark"}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(media, "cache_feed", lambda items, d, p: [{**i, "thumbnail_url": "x"} for i in items])


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


def png(w=1280, h=720, color="red"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "PNG")
    return b.getvalue()


def create(client, n=2, files=None, **over):
    cfg = {"tester_prompt": "Найди", "channel_name": "Мой", "video_title": "Сервер",
           "candidates": [{"label": f"H{i}"} for i in range(n)], "feed": FEED, **over}
    files = files or [png() for _ in range(n)]
    return client.post("/api/v1/tests", params={"key": "секрет"}, data={"config": json.dumps(cfg)},
                       files=[("files", (f"{i}.png", f)) for i, f in enumerate(files)])


def rnd(i, cid, ms=800, **o):
    return {"round_index": i, "candidate_id": cid, "grid_slot_index": 3, "grid_columns": 3, "grid_rows": 3,
            "target_distance_px": 300, "found": ms is not None, "time_to_find_ms": ms, **o}


def run(client, tid, vote="c1", ms=800, comment="", **o):
    s = client.post(f"/api/v1/tests/{tid}/sessions", json={"device": DEVICE, **o}).json()
    r = client.post(f"/api/v1/tests/{tid}/sessions/{s['session_id']}/complete", json={
        "rounds": [rnd(i, c, ms) for i, c in enumerate(s["plan"], 1)],
        "explicit_vote_candidate_id": vote, "tester_comment": comment})
    assert r.status_code == 204, r.text
    return s


def path(url):
    return url.replace("http://testserver", "")


def test_full_flow_and_exports(client):
    t = create(client).json()
    pub = client.get(f"/api/v1/tests/{t['test_id']}")
    assert "label" not in pub.text and "H0" not in pub.text
    assert client.get(pub.json()["candidates"][0]["image"]).status_code == 200
    run(client, t["test_id"], comment="=cmd()|x")
    run(client, t["test_id"], ms=1200)
    run(client, t["test_id"], vote="c2", is_repeat_attempt=True)
    run(client, t["test_id"], vote="c2", is_preview=True)
    r = client.get(path(t["export_json_url"]))
    assert r.headers["content-type"] == "application/json; charset=utf-8"
    d = r.json()
    assert d["meta"]["total_unique_sessions"] == 2 and d["meta"]["repeat_sessions_excluded_from_summary"] == 2
    c1 = d["candidates_summary"][0]
    assert c1["explicit_choice_metrics"] == {"votes": 2, "vote_share": 1.0}
    assert c1["flash_metrics"]["median_time_to_find_ms"] == 1000 and c1["flash_metrics"]["impressions"] == 2
    csv = client.get(path(t["export_csv_url"])).text
    assert "'=cmd()" in csv and len(csv.strip().splitlines()) == 1 + 4 * 2
    assert "| c1 | H0 | 2 | 100% | 1000 |" in client.get(path(t["export_md_url"])).text


def test_key_is_required(client):
    t = create(client).json()
    for ext in ("json", "csv", "md"):
        assert client.get(f"/api/v1/tests/{t['test_id']}/export.{ext}").status_code == 403
        assert client.get(f"/api/v1/tests/{t['test_id']}/export.{ext}?key=нет").status_code == 403
    assert client.get("/api/v1/tests/nope/export.json?key=x").json() == {"error": "Test not found"}


def test_creation_is_secret(client, monkeypatch):
    assert client.get("/new?key=секрет").status_code == 200
    for u in ("/", "/new", "/new?key=x", "/docs", "/openapi.json"):
        assert client.get(u).status_code == 404
    body = {"data": {"config": "{}"}, "files": [("files", ("a.png", png()))]}
    assert client.post("/api/v1/tests", **body).status_code == 404
    monkeypatch.setattr(main, "CREATE_KEY", "")  # забыли настроить: закрыто, а не открыто
    assert client.get("/new?key=").status_code == 404
    assert client.post("/api/v1/tests?key=", **body).status_code == 404


@pytest.mark.parametrize("prefix", ["/flash", ""])  # nginx передаёт префикс или срезает его
def test_works_under_nginx_path(client, monkeypatch, prefix):
    monkeypatch.setattr(main, "BASE_URL", "https://example.com/flash")
    monkeypatch.setattr(main, "BASE_PATH", "/flash")
    t = create(client).json()
    assert t["public_url"].startswith("https://example.com/flash/t/")
    assert 'src="/flash/static/test.js"' in client.get(f"{prefix}/t/{t['test_id']}").text
    img = client.get(f"{prefix}/api/v1/tests/{t['test_id']}").json()["candidates"][0]["image"]
    assert img.startswith("/flash/media/")
    assert client.get(img.removeprefix("/flash") if not prefix else img).status_code == 200
    assert client.get(f"{prefix}/static/card.js").status_code == 200


def test_agent_guide_and_feed_file(client):
    assert client.get("/agent.md").status_code == 404
    r = client.get("/agent.md?key=секрет")
    assert r.headers["content-type"].startswith("text/markdown") and "{{" not in r.text
    assert "http://testserver/api/v1/tests?key=%D1%81" in r.text
    cfg = {"tester_prompt": "Н", "channel_name": "К", "video_title": "В", "candidates": [{"label": "a"}, {"label": "b"}]}

    def post(feed):
        return client.post("/api/v1/tests?key=секрет", data={"config": json.dumps(cfg)}, files=[
            ("files", ("a.png", png())), ("files", ("b.png", png())), ("feed", ("feed.json", feed))])
    ok = post(json.dumps(FEED)).json()
    assert ok["feed_source"] == "custom" and ok["feed_count"] == 12
    assert post("не json").status_code == 422
    assert post(json.dumps(FEED[:3])).status_code == 422


def test_expiry_closes_test_but_keeps_results(client):
    t = create(client).json()
    s = client.post(f"/api/v1/tests/{t['test_id']}/sessions", json={"device": DEVICE}).json()
    run(client, t["test_id"])
    feed = main.DATA / "media" / t["test_id"] / "feed"
    feed.mkdir()
    with main.db.tx() as c:
        c.execute("UPDATE tests SET expires_at=? WHERE id=?", (time.time() - 5, t["test_id"]))
    r = client.get(f"/api/v1/tests/{t['test_id']}")
    assert r.status_code == 410 and r.json() == {"error": "Test expired"}
    assert client.post(f"/api/v1/tests/{t['test_id']}/sessions", json={"device": DEVICE}).status_code == 410
    u = f"/api/v1/tests/{t['test_id']}/sessions/{s['session_id']}/rounds"
    assert client.post(u, json=rnd(1, s["plan"][0])).status_code == 204  # начатое можно дослать
    main.purge_feeds()
    assert feed.exists()
    with main.db.tx() as c:
        c.execute("UPDATE tests SET expires_at=? WHERE id=?", (time.time() - 99999, t["test_id"]))
    main.purge_feeds()
    assert not feed.exists()
    d = client.get(path(t["export_json_url"])).json()
    assert d["meta"]["status"] == "closed" and d["meta"]["ttl_seconds_remaining"] == 0
    assert d["candidates_summary"][0]["explicit_choice_metrics"]["votes"] == 1
    assert client.get(path(d["candidates_summary"][0]["image_url"])).status_code == 200


def test_round_integrity(client):
    t = create(client).json()["test_id"]
    s = client.post(f"/api/v1/tests/{t}/sessions", json={"device": DEVICE}).json()
    u, (a, b) = f"/api/v1/tests/{t}/sessions/{s['session_id']}", s["plan"]
    assert client.post(f"{u}/rounds", json=rnd(1, b)).status_code == 422
    assert client.post(f"{u}/rounds", json=rnd(1, a, None, found=True)).status_code == 422
    assert client.post(f"{u}/rounds", json=rnd(1, a, 99999)).status_code == 422
    assert client.post(f"{u}/rounds", json=rnd(1, a, 500)).status_code == 204
    done = {"rounds": [rnd(1, a, 9000), rnd(2, b)], "explicit_vote_candidate_id": "c1"}
    assert client.post(f"{u}/complete", json={**done, "explicit_vote_candidate_id": "zz"}).status_code == 422
    assert client.post(f"{u}/complete", json=done).status_code == 204
    assert client.post(f"{u}/complete", json=done).status_code == 409
    with main.db.tx() as c:
        rows = c.execute("SELECT data FROM rounds WHERE session_id=? ORDER BY round_index", (s["session_id"],)).fetchall()
    assert [json.loads(r[0])["time_to_find_ms"] for r in rows] == [500, 800]  # первая запись не переписывается


@pytest.mark.parametrize("over,files,code", [
    ({}, [png(), b"not an image"], 422),
    ({}, [png(), png(1000, 1000)], 422),
    ({}, [png(), png(320, 180)], 422),
    ({}, [png(), b"0" * (5 * 1024 * 1024 + 1)], 413),
    ({}, [png()], 422),
    ({"feed": FEED[:5]}, None, 422),
    ({"feed": [{**f, "channel_name": "мой"} for f in FEED]}, None, 422),  # свои ролики в фон не идут
    ({"feed": [{**FEED[0], "video_id": "../../etc/x"}]}, None, 422),
    ({"video_title": ""}, None, 422),
    ({"duration": "abc"}, None, 422),
])
def test_rejects_bad_input(client, over, files, code):
    before = len(list((main.DATA / "media").iterdir()))
    r = create(client, files=files, **over)
    assert r.status_code == code, r.text
    assert r.json()["error"]
    assert len(list((main.DATA / "media").iterdir())) == before


def test_preset_used_without_feed(client):
    r = create(client, feed=[]).json()
    assert r["feed_source"] == "preset" and r["feed_count"] >= 16


def test_candidates_are_normalized(client):
    t = create(client, files=[png(1920, 1080), png(640, 360)]).json()
    for c in client.get(f"/api/v1/tests/{t['test_id']}").json()["candidates"]:
        r = client.get(c["image"])
        img = Image.open(io.BytesIO(r.content))
        assert img.size == (854, 480) and img.format == "WEBP" and r.headers["content-type"] == "image/webp"


def test_feed_normalized_like_candidates(monkeypatch, tmp_path):
    letterbox = Image.new("RGB", (480, 360), "black")
    letterbox.paste("red", (0, 45, 480, 315))
    b = io.BytesIO()
    letterbox.save(b, "PNG")

    def handler(req):
        vid, name = req.url.path.split("/")[-2:]
        if vid == "video000001" and name == "hq720.jpg":
            return httpx.Response(200, content=png()[:200])  # битый файл: берём следующий адрес
        if vid == "video000002":  # заглушка, 404, затем 4:3 с чёрными полями
            return {"hq720.jpg": httpx.Response(200, content=png(120, 90)), "maxresdefault.jpg": httpx.Response(404),
                    "hqdefault.jpg": httpx.Response(200, content=b.getvalue())}[name]
        return httpx.Response(200, content=png())
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **k: real(transport=httpx.MockTransport(handler), **k))
    out = REAL_CACHE(FEED[:3], tmp_path, "/m")
    assert [o["thumbnail_url"] for o in out] == [f"/m/video{i:06d}.webp" for i in range(3)]
    media.save_candidate(png(), tmp_path / "cand.webp")
    cand = (tmp_path / "cand.webp").read_bytes()
    assert (tmp_path / "video000000.webp").read_bytes() == cand  # тот же вход даёт тот же файл
    for i in range(3):
        img = Image.open(tmp_path / f"video{i:06d}.webp")
        assert img.size == (854, 480) and img.format == "WEBP"
        assert img.convert("RGB").getpixel((427, 4))[0] > 200  # чёрных полей нет


def test_plan_balances_total_and_first_position():
    rng, shown = random.Random(1), []
    for _ in range(40):
        p = stats.make_plan(["c1", "c2", "c3", "c4"], 2, shown, rng)
        assert len(set(p)) == 2
        shown.append(p)
    total, first = Counter(c for p in shown for c in p), Counter(p[0] for p in shown)
    assert max(total.values()) - min(total.values()) <= 1
    assert max(first.values()) - min(first.values()) <= 2


def test_interrupted_round_excluded():
    r = lambda i, ms, stop: {"candidate_id": "c1", "round_index": i, "found": True, "time_to_find_ms": ms,
                             "misclicks": 0, "interrupted": stop}
    s = [{"is_repeat_attempt": False, "explicit_vote_candidate_id": None, "rounds": [r(1, 500, False), r(2, 9000, True)]}]
    f = stats.summarize([{"candidate_id": "c1"}], s)[0]
    assert f["flash_metrics"]["impressions"] == 1 and f["flash_metrics"]["median_time_to_find_ms"] == 500


def test_feed_cache_fallbacks_and_ssrf(monkeypatch, tmp_path):
    asked = []

    def handler(req):
        asked.append(str(req.url))
        if "deadvideo00" in req.url.path or "hq720" in req.url.path:
            return httpx.Response(404, content=png(120, 90))
        return httpx.Response(200, content=png())
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **k: real(transport=httpx.MockTransport(handler), **k))
    out = REAL_CACHE([{"video_id": "goodvideo00", "channel_avatar_url": "http://169.254.169.254/x"},
                      {"video_id": "deadvideo00"}], tmp_path / "feed", "/m")
    assert [o["thumbnail_url"] for o in out] == ["/m/goodvideo00.webp"]
    assert out[0]["channel_avatar_url"] is None and not any("169.254" in a for a in asked)

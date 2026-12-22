"""Картинки: нормализация кандидатов и локальный кэш превью предложки."""
import io
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import httpx
from PIL import Image, ImageOps

SIZE = (854, 480)  # карточка не шире 420 CSS px, то есть 840 физических на Retina
MAX_PIXELS = 40_000_000
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
AVATAR_HOSTS = {"yt3.ggpht.com", "yt3.googleusercontent.com"}


class BadImage(ValueError):
    pass


def _open(raw: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"])
        if img.width * img.height > MAX_PIXELS:
            raise BadImage("слишком большое разрешение")
        return ImageOps.exif_transpose(img).convert("RGB")
    except BadImage:
        raise
    except Exception as e:
        raise BadImage("не удалось прочитать как JPG, PNG или WebP") from e


def save_thumb(img: Image.Image, dest: Path) -> None:
    """Единственный путь на диск и для обложек, и для фона: разница в резкости
    или весе файла не должна выдавать кандидата."""
    ImageOps.fit(img, SIZE, Image.Resampling.LANCZOS).save(dest, "WEBP", quality=80)


def save_candidate(raw: bytes, dest: Path) -> None:
    img = _open(raw)
    if abs(img.width / img.height - 16 / 9) > 0.05:
        raise BadImage(f"нужно соотношение 16:9, а здесь {img.width}x{img.height}")
    if img.width < 640:
        raise BadImage(f"слишком маленькая ({img.width}x{img.height}), нужно от 640x360")
    save_thumb(img, dest)


def save_avatar(raw: bytes, dest: Path) -> None:
    ImageOps.fit(_open(raw), (88, 88), Image.Resampling.LANCZOS).save(dest, "JPEG", quality=90)


def thumb_candidates(video_id: str) -> list[str]:
    return [f"https://i.ytimg.com/vi/{video_id}/{n}.jpg" for n in ("hq720", "maxresdefault", "hqdefault")]


def cache_feed(items: list[dict], directory: Path, url_prefix: str) -> list[dict]:
    """Скачивает превью и аватарки к себе: тестерам не нужен доступ к CDN YouTube,
    и фон не меняется за время теста. Недоступное видео отбрасывается; если сеть
    сервера не пускает к CDN вовсе, остаётся прямая ссылка для браузера."""
    directory.mkdir(parents=True, exist_ok=True)

    def one(client: httpx.Client, item: dict) -> dict | None:
        vid, out = item["video_id"], dict(item)
        unreachable = False
        out["thumbnail_url"] = None
        for url in thumb_candidates(vid):
            try:
                r = client.get(url)
                if r.status_code != 200:
                    continue
                img = _open(r.content)
                if img.width <= 320:  # серая заглушка YouTube
                    continue
            except httpx.HTTPError:
                unreachable = True
                break
            except Exception:
                continue
            save_thumb(img, directory / f"{vid}.webp")
            out["thumbnail_url"] = f"{url_prefix}/{vid}.webp"
            break
        if out["thumbnail_url"] is None:
            if not unreachable:
                return None
            out["thumbnail_url"] = thumb_candidates(vid)[0]
        avatar = item.get("channel_avatar_url") or ""
        out["channel_avatar_url"] = None
        u = urlparse(avatar)
        if u.scheme == "https" and u.hostname in AVATAR_HOSTS and u.port is None:
            try:
                r = client.get(avatar)
                if r.status_code == 200:
                    save_avatar(r.content, directory / f"{vid}_a.jpg")
                    out["channel_avatar_url"] = f"{url_prefix}/{vid}_a.jpg"
            except (httpx.HTTPError, BadImage):
                pass
        return out

    with httpx.Client(timeout=8) as client, ThreadPoolExecutor(8) as pool:
        return [x for x in pool.map(lambda i: one(client, i), items) if x]

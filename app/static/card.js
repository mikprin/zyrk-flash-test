// Карточка в стиле YouTube. Одна функция для кандидатов и фона: вёрстка не должна их различать.
// Префикс, под которым сервис стоит за nginx ('' или '/flash'): этот файл лежит в BASE/static/.
export const BASE = new URL('..', import.meta.url).pathname.replace(/\/$/, '');

export function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

export function makeCard({ src, title, channel, avatar, duration, meta }) {
  const card = el('div', 'yt-card');
  const thumb = el('div', 'yt-thumb');
  const img = el('img');
  img.alt = '';
  img.draggable = false;
  if (src) img.src = src;
  thumb.append(img, el('span', 'yt-time', duration));
  const info = el('div', 'yt-info');
  let ava;
  if (avatar) {
    ava = el('img', 'yt-ava');
    ava.alt = '';
    ava.src = avatar;
  } else {
    ava = el('span', 'yt-ava', (channel || '?').trim().slice(0, 1).toUpperCase());
    let h = 0;
    for (const ch of channel || '') h = (h * 31 + ch.codePointAt(0)) % 360;
    ava.style.background = `hsl(${h} 45% 38%)`;
  }
  const text = el('div', 'yt-text');
  text.append(el('div', 'yt-title', title), el('div', 'yt-meta', channel), el('div', 'yt-meta', meta));
  info.append(ava, text);
  card.append(thumb, info);
  return card;
}

export function applyTheme(mode) {
  const t = mode === 'auto' ? (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark') : mode;
  document.documentElement.dataset.theme = t;
  return t;
}

export const shuffle = (a) => {
  a = [...a];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
};

export async function api(url, body) {
  const r = await fetch(url, body === undefined ? {} : {
    method: 'POST',
    ...(body instanceof FormData ? { body } : { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }),
  });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    const e = new Error(data?.error || `Ошибка сервера (${r.status})`);
    e.status = r.status;
    throw e;
  }
  return data;
}

// localStorage бросает исключение в приватных режимах некоторых браузеров
export const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* недоступен */ } },
};

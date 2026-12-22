import { BASE, api, applyTheme, el, makeCard, shuffle, store } from './card.js';

const root = document.getElementById('root');
const testId = location.pathname.split('/').pop();
const base = `${BASE}/api/v1/tests/${testId}`;
const preview = new URLSearchParams(location.search).has('preview');
const doneKey = `completed_${testId}`;

const frame = () => new Promise(requestAnimationFrame);

function screen(...nodes) {
  document.body.classList.remove('testing');
  const s = el('div', 'screen');
  s.append(...nodes);
  root.replaceChildren(s);
  scrollTo(0, 0);
  return s;
}

async function loadImage(urls, minWidth) {
  for (const src of urls) {
    const img = new Image();
    img.src = src;
    try {
      await img.decode();
      if (img.naturalWidth > minWidth) return { src, img };
    } catch { /* пробуем следующий адрес */ }
  }
  return null;
}

// Все картинки в памяти до старта: скорость сети не должна попасть в замер.
async function preload(test, onProgress) {
  const keep = []; // ссылки удерживают декодированные картинки от выгрузки
  let done = 0;
  const total = test.feed.length + test.candidates.length;
  const tick = () => onProgress(++done / total);
  const cands = await Promise.all(test.candidates.map(async (c) => {
    const r = await loadImage([c.image, c.image + '?retry'], 320);
    if (!r) throw new Error('Не загрузилась одна из обложек. Обновите страницу.');
    keep.push(r.img);
    tick();
    return [c.candidate_id, {
      src: r.src, title: c.video_title, channel: test.channel_name, avatar: test.channel_avatar_url,
      duration: test.duration, meta: test.views_and_date,
    }];
  }));
  const feed = await Promise.all(test.feed.map(async (f) => {
    const [r, a] = await Promise.all([
      loadImage([f.thumbnail_url, `https://i.ytimg.com/vi/${f.video_id}/hqdefault.jpg`], 320),
      f.channel_avatar_url ? loadImage([f.channel_avatar_url], 0) : null,
    ]);
    tick();
    if (!r) return null;
    keep.push(r.img);
    if (a) keep.push(a.img);
    return { src: r.src, title: f.title, channel: f.channel_name, avatar: a?.src, duration: f.duration, meta: f.views_and_date };
  }));
  const ok = feed.filter(Boolean);
  if (ok.length < 8) throw new Error('Не загрузилась лента. Проверьте интернет и обновите страницу.');
  return { cands: Object.fromEntries(cands), feed: ok, keep };
}

// Сетка целиком помещается на первом экране: скролл испортил бы время реакции.
function layout() {
  const w = innerWidth, h = innerHeight;
  if (w >= 760 && h >= 560) return { cols: 3, rows: 3, gap: 16, text: 94, pad: 16, mobile: false, skip: 4 };
  if (h >= w) return { cols: 2, rows: 3, gap: 10, text: 80, pad: 10, mobile: true, skip: -1 };
  return { cols: 3, rows: 2, gap: 10, text: 80, pad: 10, mobile: true, skip: -1 };
}

function buildGrid(L, target, feed) {
  const n = L.cols * L.rows;
  const slots = [...Array(n).keys()].filter((i) => i !== L.skip);
  const slot = slots[Math.floor(Math.random() * slots.length)];
  const cards = shuffle(feed).slice(0, n - 1);
  cards.splice(slot, 0, target);
  const byWidth = (innerWidth - 2 * L.pad - L.gap * (L.cols - 1)) / L.cols;
  const byHeight = ((innerHeight - 2 * L.pad - L.gap * (L.rows - 1)) / L.rows - L.text) * 16 / 9;
  const width = Math.floor(Math.min(byWidth, byHeight, 420));
  const grid = el('div', 'grid' + (L.mobile ? ' mobile' : ''));
  grid.style.gridTemplateColumns = `repeat(${L.cols}, ${width}px)`;
  grid.style.gap = `${L.gap}px`;
  cards.forEach((c, i) => {
    const card = makeCard(c);
    card.dataset.slot = i;
    card.append(el('div', 'num', i + 1));
    grid.append(card);
  });
  return { grid, slot };
}

async function runRound(test, assets, candidateId, index, total) {
  document.body.classList.add('testing');
  const L = layout();
  const { grid, slot } = buildGrid(L, assets.cands[candidateId], assets.feed);
  const stage = el('div', 'stage');
  const cross = el('button', 'cross', '+');
  cross.setAttribute('aria-label', 'Готов');
  cross.disabled = true;
  const hint = el('div', 'crosshint', `Раунд ${index} из ${total}. Смотрите на крестик и нажмите на него.`);
  stage.append(grid, cross, hint);
  root.replaceChildren(stage);
  // Сетка уже в DOM с opacity:0, поэтому показ — это смена прозрачности слоя за один кадр.
  await Promise.all([...grid.querySelectorAll('img')].map((i) => i.decode().catch(() => {})));
  await frame();
  await frame();
  cross.disabled = false;

  await new Promise((r) => cross.addEventListener('click', r, { once: true }));

  const strict = test.flash_mode === 'strict';
  const t = grid.children[slot].getBoundingClientRect();
  const res = {
    round_index: index, candidate_id: candidateId, grid_slot_index: slot,
    grid_columns: L.cols, grid_rows: L.rows,
    target_distance_px: Math.round(Math.hypot(t.x + t.width / 2 - innerWidth / 2, t.y + t.width * 9 / 32 - innerHeight / 2)),
    found: false, time_to_find_ms: null, misclicks: 0, interrupted: false, click_x: null, click_y: null,
  };
  let t0 = null;
  await new Promise((finish) => {
    let timer, maskTimer;
    const end = () => {
      clearTimeout(timer);
      clearTimeout(maskTimer);
      document.removeEventListener('visibilitychange', onHide);
      finish();
    };
    const onHide = () => { if (document.hidden) { res.interrupted = true; end(); } };
    document.addEventListener('visibilitychange', onHide);
    grid.addEventListener('pointerdown', (e) => {
      const card = e.target.closest('.yt-card');
      if (t0 === null || !card || res.found) return;
      const ms = Math.round(e.timeStamp - t0); // момент касания, а не запуска обработчика
      if (ms < 0) return;
      if (+card.dataset.slot === slot) {
        Object.assign(res, {
          found: true, time_to_find_ms: Math.min(ms, test.timeout_ms),
          click_x: Math.max(0, Math.round(e.clientX)), click_y: Math.max(0, Math.round(e.clientY)),
        });
        return end();
      }
      res.misclicks++;
      if (strict) return end(); // в строгом режиме одна попытка
      card.classList.remove('miss');
      void card.offsetWidth;
      card.classList.add('miss');
    });
    requestAnimationFrame(() => {
      cross.remove();
      hint.remove();
      grid.classList.add('on');
      // Следующий rAF наступает после отрисовки кадра с сеткой: отсюда идёт время.
      requestAnimationFrame(() => {
        t0 = performance.now();
        timer = setTimeout(end, test.timeout_ms);
        if (strict) maskTimer = setTimeout(() => grid.classList.add('masked'), test.strict_exposure_ms);
      });
    });
  });
  return res;
}

function choose(test, assets) {
  document.body.classList.remove('testing');
  const order = shuffle(Object.keys(assets.cands));
  const box = el('div', 'choice');
  box.append(el('h1', '', 'А теперь в открытую: на какую из этих обложек вам больше всего хочется кликнуть?'));
  const list = el('div', 'choices');
  const form = el('form');
  form.hidden = true;
  const lab = el('label');
  const comment = el('textarea');
  comment.rows = 2;
  comment.maxLength = 1000;
  lab.append(el('span', '', 'Коротко: почему именно эта? (по желанию)'), comment);
  const send = el('button', 'btn primary', 'Отправить');
  const err = el('p', 'error');
  err.setAttribute('role', 'alert');
  form.append(lab, el('p'), send, err);
  let vote = null;
  for (const id of order) {
    const b = el('button');
    b.type = 'button';
    b.setAttribute('aria-pressed', 'false');
    b.append(makeCard(assets.cands[id]));
    b.addEventListener('click', () => {
      vote = id;
      for (const x of list.children) x.setAttribute('aria-pressed', String(x === b));
      form.hidden = false;
      form.scrollIntoView({ block: 'nearest' });
    });
    list.append(b);
  }
  box.append(list, form);
  root.replaceChildren(box);
  scrollTo(0, 0);
  return { form, send, err, order, value: () => ({ vote, comment: comment.value }) };
}

async function main() {
  const test = await api(base);
  const theme = applyTheme(test.theme_mode);
  const repeat = !!store.get(doneKey);
  const start = el('button', 'btn primary', 'Загружаем картинки…');
  start.disabled = true;
  const err = el('p', 'error');
  err.setAttribute('role', 'alert');
  const notes = [el('p', '', test.flash_mode === 'strict'
    ? 'Лента YouTube мелькнёт меньше чем на секунду. Потом нажмите на номер места, где было это видео.'
    : 'Сейчас появится лента YouTube. Как можно быстрее найдите это видео и нажмите на него.'),
  el('p', 'hint', 'Раундов несколько: ролик тот же, обложка может меняться. Всё займёт около минуты.')];
  if (preview) notes.push(el('p', 'hint', 'Это предпросмотр автора: результат не войдёт в сводку.'));
  else if (repeat) notes.push(el('p', 'hint', 'Вы уже проходили этот тест: повтор не войдёт в сводку.'));
  screen(el('div', 'task', test.tester_prompt), ...notes, start, err);

  const assets = await preload(test, (p) => { start.textContent = `Загружаем картинки… ${Math.round(p * 100)}%`; });
  start.textContent = 'Начать';
  start.disabled = false;

  const session = await new Promise((ok) => {
    start.addEventListener('click', async () => {
      start.disabled = true;
      err.textContent = '';
      const touch = matchMedia('(pointer: coarse)').matches;
      try {
        ok(await api(`${base}/sessions`, {
          is_repeat_attempt: repeat, is_preview: preview,
          device: {
            type: !touch ? 'desktop' : Math.min(innerWidth, innerHeight) < 600 ? 'mobile' : 'tablet',
            viewport_width: innerWidth, viewport_height: innerHeight, theme_rendered: theme,
          },
        }));
      } catch (e) {
        err.textContent = e.message;
        start.disabled = false;
      }
    });
  });

  const url = `${base}/sessions/${session.session_id}`;
  const rounds = [];
  for (const [i, id] of session.plan.entries()) {
    const r = await runRound(test, assets, id, i + 1, session.plan.length);
    rounds.push(r);
    api(`${url}/rounds`, r).catch(() => {}); // потерянный раунд уедет вместе с голосом
  }

  const c = choose(test, assets);
  c.form.addEventListener('submit', async (e) => {
    e.preventDefault();
    c.send.disabled = true;
    c.err.textContent = '';
    const { vote, comment } = c.value();
    try {
      await api(`${url}/complete`, {
        rounds, explicit_vote_candidate_id: vote, tester_comment: comment, choice_order: c.order,
      });
    } catch (x) {
      if (x.status !== 409) { // 409: первый запрос дошёл, а ответ потерялся
        c.err.textContent = `Не отправилось: ${x.message}. Попробуйте ещё раз.`;
        c.send.disabled = false;
        return;
      }
    }
    if (!preview) store.set(doneKey, new Date().toISOString());
    screen(el('div', 'task', 'Спасибо, ответ записан!'), el('p', '', 'Страницу можно закрыть.'));
  });
}

main().catch((e) => {
  const gone = e.status === 410, missing = e.status === 404;
  screen(el('div', 'task', gone ? 'Тест завершён' : missing ? 'Такого теста нет' : 'Не получилось загрузить тест'),
    el('p', '', gone ? 'Автор уже собирает результаты.' : missing ? 'Проверьте ссылку у автора.' : e.message));
});

import { BASE, api, applyTheme, el, makeCard, store } from './card.js';

const $ = (id) => document.getElementById(id);
const form = $('form');
const f = form.elements;
let cands = []; // {file, url, label, title, node}
let avatarUrl = null;

fetch(`${BASE}/static/collector.js`).then((r) => r.text()).then((src) => {
  $('bookmarklet').href = 'javascript:' + encodeURIComponent(`${src.trim()}()`);
});
$('agent').href = `${BASE}/agent.md${location.search}`;
$('agentcopy').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText($('agent').href); $('agentcopy').textContent = 'Скопировано'; }
  catch { $('agentcopy').textContent = 'Не вышло: скопируйте из меню ссылки'; }
});
$('bookmarklet').addEventListener('click', (e) => {
  e.preventDefault();
  $('feedinfo').textContent = 'Эту кнопку нужно перетащить на панель закладок, а нажимать уже на youtube.com.';
});

function drawCard(c) {
  c.node.querySelector('.yt-card')?.remove();
  c.node.prepend(makeCard({
    src: c.url, title: c.title || f.video_title.value || 'Заголовок видео',
    channel: f.channel_name.value || 'Название канала', avatar: avatarUrl,
    duration: f.duration.value, meta: f.views_and_date.value,
  }));
}

function field(labelText, value, max, onInput) {
  const l = el('label');
  const i = el('input');
  i.type = 'text';
  i.maxLength = max;
  i.value = value;
  i.addEventListener('input', () => onInput(i.value));
  l.append(el('span', '', labelText), i);
  return l;
}

async function addFiles(files) {
  $('error').textContent = '';
  for (const file of files) {
    const fail = (why) => { $('error').textContent = `${file.name}: ${why}`; };
    if (cands.length >= 6) { fail('можно не больше 6 обложек'); break; }
    if (file.size > 5 * 1024 * 1024) { fail('больше 5 МБ'); continue; }
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.src = url;
    try { await img.decode(); } catch { fail('не открывается как картинка'); continue; }
    if (Math.abs(img.naturalWidth / img.naturalHeight - 16 / 9) > 0.05) {
      fail(`нужно 16:9, а здесь ${img.naturalWidth}×${img.naturalHeight}`);
      continue;
    }
    const c = { file, url, label: file.name.replace(/\.\w+$/, '').slice(0, 120), title: '', node: el('div', 'cand') };
    const del = el('button', 'btn', 'Убрать');
    del.type = 'button';
    del.addEventListener('click', () => {
      cands = cands.filter((x) => x !== c);
      c.node.remove();
      URL.revokeObjectURL(url);
    });
    c.node.append(
      field('Название гипотезы (друзья не увидят)', c.label, 120, (v) => { c.label = v; }),
      field('Свой заголовок (если отличается)', '', 200, (v) => { c.title = v; drawCard(c); }),
      el('div', 'row'),
    );
    c.node.lastChild.append(del);
    drawCard(c);
    cands.push(c);
    $('cands').append(c.node);
  }
}

$('files').addEventListener('change', (e) => { addFiles([...e.target.files]); e.target.value = ''; });
for (const t of ['dragover', 'dragleave', 'drop']) {
  $('drop').addEventListener(t, (e) => {
    e.preventDefault();
    $('drop').classList.toggle('over', t === 'dragover');
    if (t === 'drop') addFiles([...e.dataTransfer.files]);
  });
}
$('avatar').addEventListener('change', (e) => {
  if (avatarUrl) URL.revokeObjectURL(avatarUrl);
  avatarUrl = e.target.files[0] ? URL.createObjectURL(e.target.files[0]) : null;
  cands.forEach(drawCard);
});
for (const n of ['video_title', 'channel_name', 'duration', 'views_and_date']) {
  f[n].addEventListener('input', () => cands.forEach(drawCard));
}
f.theme_mode.addEventListener('change', () => applyTheme(f.theme_mode.value));

function parseFeed() {
  const raw = f.feed.value.trim();
  if (!raw) return { items: [], note: 'Поле пустое: возьмём готовый набор видео.' };
  try {
    const all = JSON.parse(raw);
    const items = all.filter((x) => /^[\w-]{11}$/.test(x?.video_id) && x.title);
    if (items.length < 8) return { bad: `Распознано видео: ${items.length}. Нужно минимум 8, прокрутите ленту и соберите заново.` };
    return { items, note: `Распознано видео: ${items.length}.` };
  } catch {
    return { bad: 'Это не похоже на JSON из закладки. Скопируйте ленту ещё раз.' };
  }
}
const showFeed = () => {
  const p = parseFeed();
  $('feedinfo').textContent = p.bad || p.note;
  $('feedinfo').className = p.bad ? 'error' : 'hint';
};
f.feed.addEventListener('input', showFeed);
showFeed();

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const feed = parseFeed();
  const v = (n) => f[n].value.trim();
  const problem = cands.length < 2 ? 'Добавьте хотя бы две обложки.'
    : cands.some((c) => !c.label.trim()) ? 'Назовите каждую гипотезу.'
    : !v('video_title') && cands.some((c) => !c.title.trim()) ? 'Укажите заголовок видео.'
    : !v('channel_name') ? 'Укажите название канала.'
    : !/^\d{1,3}(:\d{2}){1,2}$/.test(v('duration')) ? 'Длительность нужна в виде 12:45.'
    : !v('tester_prompt') ? 'Напишите задание для друзей.'
    : feed.bad;
  $('error').textContent = problem || '';
  if (problem) return;
  const body = new FormData();
  body.append('config', JSON.stringify({
    ...Object.fromEntries(['tester_prompt', 'channel_name', 'video_title', 'duration', 'views_and_date', 'theme_mode', 'flash_mode'].map((n) => [n, v(n)])),
    rounds_per_tester: +v('rounds_per_tester'),
    candidates: cands.map((c) => ({ label: c.label, video_title: c.title })),
    feed: feed.items,
  }));
  cands.forEach((c) => body.append('files', c.file));
  if ($('avatar').files[0]) body.append('avatar', $('avatar').files[0]);
  $('submit').disabled = true;
  $('submit').textContent = 'Создаём…';
  try {
    const r = await api(`${BASE}/api/v1/tests${location.search}`, body);
    const mine = JSON.parse(store.get('zyrk_tests') || '[]');
    mine.unshift({ title: v('tester_prompt'), url: r.report_url, at: new Date().toISOString() });
    store.set('zyrk_tests', JSON.stringify(mine.slice(0, 50)));
    location.href = r.report_url;
  } catch (x) {
    $('error').textContent = x.message;
    $('submit').disabled = false;
    $('submit').textContent = 'Создать тест';
  }
});

const mine = JSON.parse(store.get('zyrk_tests') || '[]');
$('mine').hidden = !mine.length;
for (const m of mine) {
  const li = el('li');
  const a = el('a', '', m.title);
  a.href = m.url;
  li.append(a, ` ${new Date(m.at).toLocaleString('ru')}`);
  $('minelist').append(li);
}

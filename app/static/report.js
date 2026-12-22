import { BASE, api, el } from './card.js';

const $ = (id) => document.getElementById(id);
const id = location.pathname.split('/').pop();
const key = new URLSearchParams(location.search).get('key') || '';
const link = (ext) => `${location.origin}${BASE}/api/v1/tests/${id}/export.${ext}?key=${encodeURIComponent(key)}`;
const sec = (ms) => (ms == null ? '—' : `${(ms / 1000).toFixed(2).replace('.', ',')} с`);
const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`);
let linksDrawn = false;

function drawLinks(publicUrl) {
  const add = (name, url) => {
    const row = el('div', 'linkrow');
    const input = el('input');
    input.type = 'text';
    input.readOnly = true;
    input.value = url;
    input.setAttribute('aria-label', name);
    const b = el('button', 'btn', 'Копировать');
    b.addEventListener('click', async () => {
      input.select();
      try { await navigator.clipboard.writeText(url); } catch { document.execCommand('copy'); }
      b.textContent = 'Готово';
      setTimeout(() => { b.textContent = 'Копировать'; }, 1500);
    });
    row.append(el('span', '', name), input, b);
    $('links').append(row);
  };
  add('Друзьям', publicUrl);
  add('Агенту, JSON', link('json'));
  add('Агенту, Markdown', link('md'));
  add('Таблица, CSV', link('csv'));
  const a = el('a', '', 'Пройти самому, не портя статистику');
  a.href = `${BASE}/t/${id}?preview=1`;
  $('links').append(a);
}

function draw(r) {
  const m = r.meta;
  document.title = $('title').textContent = m.tester_prompt;
  const h = Math.floor(m.ttl_seconds_remaining / 3600), min = Math.floor(m.ttl_seconds_remaining / 60) % 60;
  $('status').textContent = `${m.status === 'active' ? `Тест открыт ещё ${h} ч ${min} мин` : 'Тест закрыт, результаты сохранены'}. `
    + `Дошли до конца: ${m.completed_unique_sessions} из ${m.total_unique_sessions}. Повторов вне сводки: ${m.repeat_sessions_excluded_from_summary}.`;
  if (!linksDrawn) { drawLinks(m.public_url); linksDrawn = true; }
  $('rows').replaceChildren(...r.candidates_summary.map((c) => {
    const tr = el('tr');
    const f = c.flash_metrics, one = c.first_round_metrics, e = c.explicit_choice_metrics;
    const hyp = el('div', 'hyp');
    const img = el('img');
    img.src = new URL(c.image_url).pathname;
    img.alt = '';
    hyp.append(img, el('span', '', c.label));
    const td = el('td');
    td.append(hyp);
    tr.append(td, ...[
      f.impressions, pct(f.found_rate), sec(f.median_time_to_find_ms),
      f.p25_time_ms == null ? '—' : `${sec(f.p25_time_ms)} – ${sec(f.p75_time_ms)}`,
      `${sec(one.median_time_to_find_ms)} (${one.impressions})`, f.total_misclicks,
      `${e.votes} (${pct(e.vote_share)})`,
    ].map((x) => el('td', '', x)));
    return tr;
  }));
  const labels = Object.fromEntries(r.candidates_summary.map((c) => [c.candidate_id, c.label]));
  const cs = r.sessions_raw.filter((s) => s.tester_comment);
  $('comments').replaceChildren(...(cs.length
    ? cs.map((s) => el('li', '', `${labels[s.explicit_vote_candidate_id]}: ${s.tester_comment}`))
    : [el('li', '', 'Пока никто ничего не написал.')]));
  $('body').hidden = false;
}

async function tick() {
  let wait = 10000;
  try {
    const r = await api(link('json').replace(location.origin, ''));
    draw(r);
    if (r.meta.status === 'closed') wait = 0;
  } catch (e) {
    if (e.status === 403 || e.status === 404) {
      $('title').textContent = 'Отчёт не открылся';
      $('status').textContent = e.status === 403 ? 'В ссылке неверный ключ.' : 'Такого теста нет.';
      return;
    }
    $('status').textContent = `Не удалось обновить: ${e.message}. Пробуем снова.`;
  }
  if (wait) setTimeout(tick, wait);
}
tick();

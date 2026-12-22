(function (mode) {
  // Единственный источник логики сбора: из этого файла строится букмарклет и его же запускает tools/zyrk.py.
  // Ограничение: только блочные скобки и DOM API без innerHTML (на youtube.com включены Trusted Types).
  var LIMIT = 25;
  var txt = function (e) { return e ? (e.textContent || '').replace(/\s+/g, ' ').trim() : ''; };

  function collect() {
    var out = [], seen = {};
    var cards = document.querySelectorAll('ytd-rich-item-renderer, ytd-video-renderer, yt-lockup-view-model, ytd-compact-video-renderer');
    for (var i = 0; i < cards.length && out.length < LIMIT; i++) {
      var c = cards[i];
      if (!c.offsetWidth) continue; // скрытые страницы, которые YouTube держит в DOM
      if (c.querySelector('ytd-ad-slot-renderer, ad-badge-view-model') || c.closest('ytd-ad-slot-renderer, ytd-reel-shelf-renderer')) continue;
      var a = c.querySelector('a[href*="/watch?v="]');
      var m = a && a.getAttribute('href').match(/[?&]v=([\w-]{11})/);
      if (!m || seen[m[1]]) continue;

      var duration = '';
      c.querySelectorAll('yt-thumbnail-badge-view-model, badge-shape, ytd-thumbnail-overlay-time-status-renderer').forEach(function (b) {
        var d = txt(b).match(/^\d+(:\d\d)+/);
        if (d && !duration) duration = d[0];
      });
      if (!duration) continue; // эфиры, миксы и плейлисты

      var h = c.querySelector('h3, #video-title');
      var title = (h && h.getAttribute('title')) || txt(c.querySelector('#video-title')) || txt(h);
      if (!title) continue;

      // Новая вёрстка: «канал · просмотры · дата» одним списком; старая: отдельные блоки.
      var parts = [].slice.call(c.querySelectorAll('.ytContentMetadataViewModelMetadataText, .yt-content-metadata-view-model__metadata-text'));
      var channel, stats;
      if (parts.length) { channel = txt(parts[0]); stats = parts.slice(1, 3); }
      else {
        channel = txt(c.querySelector('ytd-channel-name a, ytd-channel-name #text'));
        stats = [].slice.call(c.querySelectorAll('#metadata-line span.inline-metadata-item, #metadata-line > span')).slice(0, 2);
      }
      var ru = (document.documentElement.lang || '').indexOf('ru') === 0;
      var meta = stats.map(function (s, k) {
        var t = txt(s);
        // YouTube теперь пишет «609 тыс.» с иконкой; возвращаем слово, чтобы строка читалась без неё
        if (k === 0 && /\d/.test(t) && !/[a-zа-я]{4,}/i.test(t)) t += ru ? ' просмотров' : ' views';
        return t;
      }).filter(Boolean).join(' • ');

      var img = c.querySelector('yt-avatar-shape img, #avatar img, #channel-thumbnail img, #channel-info img');
      seen[m[1]] = 1;
      out.push({
        video_id: m[1], title: title, channel_name: channel,
        channel_avatar_url: img && /^https:/.test(img.src) ? img.src : null,
        thumbnail_url: 'https://i.ytimg.com/vi/' + m[1] + '/hq720.jpg',
        duration: duration, views_and_date: meta
      });
    }
    return out;
  }

  if (mode === 'json') return JSON.stringify(collect());

  function toast(message, action) {
    var old = document.getElementById('zyrk-toast');
    if (old) old.remove();
    var d = document.createElement('div');
    d.id = 'zyrk-toast';
    d.textContent = message;
    d.style.cssText = 'position:fixed;z-index:2147483647;top:72px;left:50%;transform:translateX(-50%);background:#fff;color:#111;font:500 16px/1.4 Roboto,Arial,sans-serif;padding:14px 20px;border-radius:12px;box-shadow:0 6px 30px rgba(0,0,0,.45)';
    if (action) {
      var b = document.createElement('button');
      b.textContent = 'Скопировать';
      b.style.cssText = 'margin-left:14px;padding:8px 14px;border:0;border-radius:8px;background:#111;color:#fff;font:inherit;cursor:pointer';
      b.onclick = action;
      d.appendChild(b);
    } else setTimeout(function () { d.remove(); }, 4000);
    document.body.appendChild(d);
  }

  if (!/(^|\.)youtube\.com$/.test(location.hostname)) return void alert('Откройте youtube.com и нажмите закладку там.');
  var items = collect();
  if (items.length < 8) return void toast('Найдено всего ' + items.length + ' видео. Прокрутите ленту вниз и нажмите ещё раз.');
  var json = JSON.stringify(items, null, 1);
  var done = function () { toast('Скопировано видео: ' + items.length + '. Вставьте в форму теста.'); };
  var copy = function () { return navigator.clipboard.writeText(json).then(done); };
  copy().catch(function () { toast('Собрано видео: ' + items.length, function () { copy().catch(function (e) { toast('Браузер не дал доступ к буферу: ' + e.message); }); }); });
})

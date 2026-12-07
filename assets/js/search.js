(function () {
  'use strict';

  // Site search. Markup and every string come from layouts/partials/search-panel.html: data-* attributes on
  // [data-srch] and <template> blocks per result type. Results are built with createElement/textContent only.
  // The panel is either the search page itself or, on every other page, a <dialog> that the header's search button
  // opens over the page (data-overlay): there the address bar and the tab title are left alone.
  var root = document.querySelector('[data-srch]');
  if (!root || !window.fetch || !window.history || !window.URLSearchParams) return;
  var overlay = root.hasAttribute('data-overlay');

  var form = root.querySelector('[data-srch-form]');
  var input = root.querySelector('[data-srch-input]');
  var summary = root.querySelector('[data-srch-summary]');
  var pills = root.querySelector('[data-srch-pills]');
  var results = root.querySelector('[data-srch-results]');
  var empty = root.querySelector('[data-srch-empty]');
  var tips = root.querySelector('[data-srch-tips]');
  if (!form || !input || !summary || !pills || !results) return;

  // Matching comes from site.js (Persian-aware: one spelling per letter, joined words); without it, plain lower case.
  var match = window.MCTN || {
    prepare: function (s) { var t = String(s || '').toLowerCase().replace(/\s+/g, ' ').trim(); return { text: t, joined: t }; },
    contains: function (p, word) { return p.text.indexOf(word) !== -1; },
    words: function (q) { return match.prepare(q).text.split(' ').filter(Boolean); }
  };
  var pageLang = document.documentElement.lang || 'en';
  var numbers = window.Intl && Intl.NumberFormat ? new Intl.NumberFormat(pageLang) : null;
  var arabicScript = /[\u0600-\u06FF]/;
  var normalise = (window.MCTN && window.MCTN.norm) || function (s) { return String(s || '').toLowerCase().trim(); };

  // Result types in display order, each with its group <template>.
  var groups = [];
  root.querySelectorAll('template[data-srch-group]').forEach(function (t) {
    groups.push({ type: t.getAttribute('data-srch-group'), label: t.getAttribute('data-label') || '', item: t.getAttribute('data-item'), kind: t.getAttribute('data-kind') || '', tpl: t });
  });
  var items = {};
  root.querySelectorAll('template[data-srch-item]').forEach(function (t) { items[t.getAttribute('data-srch-item')] = t; });

  var index = null;      // [{ e: entry, i: position, head: title + alt, all: everything; both prepared for matching }]
  var loading = null;    // pending fetch
  var lastQuery = null;
  var terms = [];        // the words of the current query, normalised, for marking them in the results
  var hitsByType = {};
  var current = 'all';
  var timer = 0;
  var baseTitle = document.title;
  var altUrl = root.getAttribute('data-alt-url') || '';

  function str(name) { return root.getAttribute('data-' + name) || ''; }
  function num(n) { return numbers ? numbers.format(n) : String(n); }
  // Replacer functions, so that a query such as $& or $' is shown as typed.
  function fill(template, n, q) {
    return template.replace('{n}', function () { return num(n); }).replace('{q}', function () { return q; });
  }

  function load() {
    if (!loading) {
      loading = fetch(str('index'), { credentials: 'same-origin' })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(function (data) {
          index = (Array.isArray(data) ? data : []).filter(function (e) {
            return e && e.title && typeof e.url === 'string' && /^(\/|https?:)/.test(e.url);
          }).map(function (e, i) {
            var head = [e.title, e.alt].join(' ');
            return { e: e, i: i, head: match.prepare(head), all: match.prepare(head + ' ' + (e.text || '')) };
          });
          return index;
        });
      loading.catch(function () { loading = null; });
    }
    return loading;
  }

  // Every term must appear; entries whose title has all the terms come first, then those whose title has some.
  function search(q) {
    var terms = match.words(q);
    var hits = [];
    if (!terms.length) return hits;
    index.forEach(function (x) {
      var inTitle = 0;
      for (var k = 0; k < terms.length; k++) {
        if (!match.contains(x.all, terms[k])) return;
        if (match.contains(x.head, terms[k])) inTitle++;
      }
      hits.push({ x: x, rank: inTitle === terms.length ? 0 : (inTitle ? 1 : 2) });
    });
    hits.sort(function (a, b) { return a.rank - b.rank || a.x.i - b.x.i; });
    return hits.map(function (h) { return h.x.e; });
  }

  // Text keeps its own language: an English title on a Persian page is set left to right, and the other way round.
  function markLanguage(el, text) {
    var lang = arabicScript.test(text) ? 'fa' : 'en';
    if (lang !== pageLang) {
      el.setAttribute('lang', lang);
      el.setAttribute('dir', lang === 'fa' ? 'rtl' : 'ltr');
    }
  }

  // Where the query's words are in a text: [start, end) ranges of the original text, merged. The text is normalised
  // one character at a time as site.js does (so ي finds ی and a diacritic is skipped), keeping each normalised
  // character's original position; a Persian word is also looked for with the spaces left out, as site.js matches it.
  function ranges(text) {
    var flat = '', at = [], joined = '', jat = [], found = [];
    for (var i = 0; i < text.length; i++) {
      var wide = /[\uD800-\uDBFF]/.test(text[i]) && i + 1 < text.length;
      var ch = wide ? text.substr(i, 2) : text[i];
      var n = /[\s\u200C]/.test(ch) ? ' ' : normalise(ch);
      for (var k = 0; k < n.length; k++) {
        flat += n[k]; at.push([i, i + ch.length]);
        if (n[k] !== ' ') { joined += n[k]; jat.push([i, i + ch.length]); }
      }
      if (wide) i++;
    }
    function find(hay, pos, word) {
      var hit = false;
      for (var from = 0, x; (x = hay.indexOf(word, from)) !== -1; from = x + word.length) {
        found.push([pos[x][0], pos[x + word.length - 1][1]]);
        hit = true;
      }
      return hit;
    }
    terms.forEach(function (word) {
      if (!find(flat, at, word) && arabicScript.test(word)) find(joined, jat, word);
    });
    found.sort(function (a, b) { return a[0] - b[0]; });
    var merged = [];
    found.forEach(function (r) {
      var last = merged[merged.length - 1];
      if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]); else merged.push(r.slice());
    });
    return merged;
  }

  // The text into el, with the query's words in <mark>.
  function fillMarked(el, text) {
    var pos = 0;
    ranges(text).forEach(function (r) {
      if (r[0] > pos) el.appendChild(document.createTextNode(text.slice(pos, r[0])));
      var mark = document.createElement('mark');
      mark.textContent = text.slice(r[0], r[1]);
      el.appendChild(mark);
      pos = r[1];
    });
    if (pos < text.length) el.appendChild(document.createTextNode(text.slice(pos)));
  }

  function renderItem(g, e) {
    var tpl = items[g.item] || items.row;
    var node = tpl.content.firstElementChild.cloneNode(true);
    var title = node.querySelector('[data-slot="title"]');
    var link = document.createElement('a');
    link.setAttribute('href', e.url);
    if (title.getAttribute('data-link')) link.className = title.getAttribute('data-link');
    fillMarked(link, e.title);
    title.appendChild(link);
    markLanguage(title, e.title);
    var text = node.querySelector('[data-slot="text"]');
    if (text) {
      if (e.text) {
        fillMarked(text, e.text);
        markLanguage(text, e.text);
      } else {
        text.remove();
      }
    }
    var meta = node.querySelector('[data-slot="meta"]');
    if (meta) {
      if (e.meta) {
        meta.textContent = e.meta;
        markLanguage(meta, e.meta);
      } else {
        meta.remove();
      }
    }
    var kind = node.querySelector('[data-slot="kind"]');
    if (kind) {
      if (g.kind) kind.textContent = g.kind; else kind.remove();
    }
    var photo = node.querySelector('[data-slot="photo"]');
    if (photo && typeof e.photo === 'string' && /^(\/|https?:)/.test(e.photo)) {
      var img = document.createElement('img');
      img.setAttribute('src', e.photo);
      img.setAttribute('alt', '');
      img.setAttribute('loading', 'lazy');
      img.setAttribute('decoding', 'async');
      photo.textContent = '';
      photo.appendChild(img);
    }
    return node;
  }

  function renderGroup(g, list) {
    var section = g.tpl.content.firstElementChild.cloneNode(true);
    var heading = section.querySelector('h2');
    heading.id = 'srch-g-' + g.type;
    section.setAttribute('aria-labelledby', heading.id);
    section.querySelector('[data-slot="count"]').textContent = num(list.length);
    var box = section.querySelector('[data-slot="items"]');
    list.forEach(function (e) { box.appendChild(renderItem(g, e)); });
    return section;
  }

  function renderGroups() {
    results.textContent = '';
    groups.forEach(function (g) {
      var list = hitsByType[g.type];
      if (list && (current === 'all' || current === g.type)) results.appendChild(renderGroup(g, list));
    });
  }

  function pill(type, label, count) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'pill';
    b.setAttribute('data-type', type);
    b.setAttribute('aria-pressed', type === current ? 'true' : 'false');
    b.setAttribute('aria-controls', results.id);
    var n = document.createElement('span');
    n.className = 'count';
    n.textContent = num(count);
    b.appendChild(document.createTextNode(label + ' '));
    b.appendChild(n);
    return b;
  }

  // What shows under the box: the tips while it is empty, else the results or the no-results note.
  function show(state) {
    if (tips) tips.hidden = state !== 'idle';
    if (empty) empty.hidden = state !== 'none';
  }

  function render(q) {
    terms = match.words(q);
    var hits = search(q);
    hitsByType = {};
    hits.forEach(function (e) { (hitsByType[e.type] = hitsByType[e.type] || []).push(e); });
    var present = groups.filter(function (g) { return hitsByType[g.type]; });
    if (current !== 'all' && !hitsByType[current]) current = 'all';

    summary.textContent = '';
    if (hits.length) {
      var strong = document.createElement('strong');
      strong.textContent = fill(str(hits.length === 1 ? 'results-one' : 'results'), hits.length, q);
      summary.appendChild(strong);
      summary.appendChild(document.createTextNode(' ' + fill(str('for'), hits.length, q)));
    } else {
      summary.textContent = fill(str('none-short') || str('none'), 0, q);
      var heading = empty && empty.querySelector('[data-slot="query"]');
      if (heading) heading.textContent = fill(str('none'), 0, q);
    }
    show(hits.length ? 'results' : 'none');

    pills.textContent = '';
    if (present.length) {
      pills.appendChild(pill('all', str('all'), hits.length));
      present.forEach(function (g) { pills.appendChild(pill(g.type, g.label, hitsByType[g.type].length)); });
    }
    pills.hidden = !present.length;
    renderGroups();
  }

  function clear(state) {
    show(state || 'idle');
    hitsByType = {};
    summary.textContent = '';
    pills.textContent = '';
    pills.hidden = true;
    results.textContent = '';
  }

  // Keep the address bar, the tab title and the language switch in step with the query.
  function remember(q) {
    if (overlay) return;
    try {
      var params = new URLSearchParams(location.search);
      if (q) params.set('q', q); else params.delete('q');
      var qs = params.toString();
      history.replaceState(history.state, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
    } catch (err) { /* address bar unchanged */ }
    document.title = q ? q + ' \u2014 ' + baseTitle : baseTitle;
    if (altUrl) {
      document.querySelectorAll('a[hreflang]').forEach(function (a) {
        var base = a.getAttribute('data-srch-base');
        if (base === null) {
          if (a.getAttribute('href') !== altUrl) return;
          base = altUrl;
          a.setAttribute('data-srch-base', base);
        }
        a.setAttribute('href', q ? base + '?q=' + encodeURIComponent(q) : base);
      });
    }
  }

  function run(raw) {
    var q = String(raw || '').replace(/\s+/g, ' ').trim();
    if (q === lastQuery) return;
    lastQuery = q;
    remember(q);
    if (!q) { clear(); return; }
    if (index) { render(q); return; }
    clear('loading');
    summary.textContent = str('loading');
    load().then(function () {
      if (lastQuery === q) render(q);
    }, function () {
      if (lastQuery === q) { clear('error'); summary.textContent = str('error'); lastQuery = null; }
    });
  }

  input.addEventListener('input', function () {
    clearTimeout(timer);
    timer = setTimeout(function () { run(input.value); }, 250);
  });
  input.addEventListener('focus', function () { load().catch(function () {}); }, { once: true });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    clearTimeout(timer);
    run(input.value);
  });
  pills.addEventListener('click', function (e) {
    var b = e.target.closest('button[data-type]');
    if (!b) return;
    current = b.getAttribute('data-type');
    pills.querySelectorAll('button[data-type]').forEach(function (other) {
      other.setAttribute('aria-pressed', other === b ? 'true' : 'false');
    });
    renderGroups();
  });

  // An example chip searches in place instead of loading the search page.
  root.addEventListener('click', function (e) {
    var chip = e.target.closest('.srch-example');
    if (!chip || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    input.value = chip.textContent.trim();
    clearTimeout(timer);
    run(input.value);
    input.focus();
  });

  if (overlay) openWith(root.closest('[data-srch-dialog]'));

  var initial = overlay ? '' : new URLSearchParams(location.search).get('q') || '';
  if (initial) {
    input.value = initial;
    run(initial);
  } else {
    show('idle');
  }

  // The overlay: the header's search button opens it as a modal dialog that drops down under the header (or from the
  // top of the window once the header has scrolled away) and rolls back up on close. Escape, the close button and a
  // click on the header close it; focus goes back to the button. Without <dialog> support the button stays a link.
  function openWith(dialog) {
    if (!dialog || typeof dialog.showModal !== 'function') return;
    var html = document.documentElement;
    var masthead = document.querySelector('[data-masthead]');
    var still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    var closing = false;

    function open() {
      var menu = document.querySelector('[data-menu-toggle][aria-expanded="true"]');
      if (menu) menu.click();
      var top = masthead ? Math.max(0, Math.round(masthead.getBoundingClientRect().bottom)) : 0;
      dialog.style.setProperty('--srch-top', top + 'px');
      // Stop the page scrolling, and pad it on the side its scrollbar was on, so the header stays where it is.
      var gap = window.innerWidth - html.clientWidth;
      var bar = masthead && masthead.querySelector('.wrap');
      var x = bar ? bar.getBoundingClientRect().left : 0;
      html.classList.add('srch-lock');
      if (gap > 0 && bar) html.style[bar.getBoundingClientRect().left > x ? 'paddingRight' : 'paddingLeft'] = gap + 'px';
      dialog.showModal();
      input.focus();
      input.select();
      load().catch(function () {});
    }
    function done() {
      if (!closing) return;
      closing = false;
      dialog.classList.remove('is-closing');
      dialog.close();
    }
    function close() {
      if (!dialog.open || closing) return;
      closing = true;
      if (still) { done(); return; }
      dialog.classList.add('is-closing');
      setTimeout(done, 400);  // in case the animation never runs
    }

    document.addEventListener('click', function (e) {
      var button = e.target.closest('[data-srch-open]');
      if (!button || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      if (!dialog.open) open();
    });
    dialog.addEventListener('animationend', function (e) { if (e.target === dialog) done(); });
    dialog.addEventListener('cancel', function (e) { e.preventDefault(); close(); });
    // Escape in the search box would only clear it: close straight away instead.
    dialog.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    dialog.addEventListener('close', function () {
      html.classList.remove('srch-lock');
      html.style.paddingRight = html.style.paddingLeft = '';
    });
    dialog.addEventListener('click', function (e) {
      // The dialog element itself is hit only outside the panel: the header area above it.
      if (e.target === dialog || e.target.closest('[data-srch-close]')) { close(); return; }
      var link = e.target.closest('a[href]');
      if (link && link.pathname === location.pathname && link.hash) close();  // a part of this same page
    });
  }
})();

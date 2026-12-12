/* Recipient flow: ZIP + optional ages -> /api/search -> three tiers of cards. */
(function () {
  'use strict';
  var form = document.getElementById('search-form');
  if (!form) return;
  var zipInput = document.getElementById('zip-input');
  var agesInput = document.getElementById('ages-input');
  var btn = document.getElementById('search-btn');
  var loading = document.getElementById('search-loading');
  var errBox = document.getElementById('search-error');
  var banner = document.getElementById('out-of-sf-banner');
  var results = document.getElementById('results');

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function safeUrl(u) { return typeof u === 'string' && /^https?:\/\//i.test(u) ? u : null; }
  function show(n, on) { n.classList.toggle('hidden', !on); }

  function field(dl, label, value, link) {
    var wrap = el('div');
    wrap.appendChild(el('dt', null, label));
    var dd = el('dd');
    if (value) dd.textContent = value; else { dd.className = 'muted'; dd.textContent = 'Not listed \u2013 please check with the organization'; }
    wrap.appendChild(dd);
    dl.appendChild(wrap);
  }

  function card(c) {
    var art = el('article', 'drive-card');
    art.appendChild(el('h3', null, c.program_name));
    art.appendChild(el('p', 'org', c.organization));
    var dl = el('dl');
    var where = c.address || (c.zip_code ? 'ZIP ' + c.zip_code : null);
    field(dl, 'Address', where || (c.distance_note && /online|mail|phone/i.test(c.distance_note) ? 'Online / by mail' : null));
    field(dl, 'ZIP code', c.zip_code || 'Online / mail-in');
    field(dl, 'Distance', c.distance_note);
    field(dl, 'Dates / deadline', c.dates_or_deadline);
    var elig = field(dl, 'Who can get help', c.eligibility);
    art.appendChild(dl);

    var actions = el('div', 'drive-actions');
    var link = safeUrl(c.direct_link);
    if (link) {
      var a = el('a', 'btn-primary', 'Visit website');
      a.href = link; a.target = '_blank'; a.rel = 'noopener noreferrer';
      actions.appendChild(a);
    } else {
      actions.appendChild(el('span', 'muted text-sm', 'No website listed'));
    }
    (c.social_links || []).forEach(function (s) {
      var u = safeUrl(s.url); if (!u) return;
      var chip = el('a', 'chip', s.platform);
      chip.href = u; chip.target = '_blank'; chip.rel = 'noopener noreferrer';
      actions.appendChild(chip);
    });
    var flag = el('button', 'btn-ghost', '\u2691 Flag listing');
    flag.type = 'button';
    flag.title = 'Report an unverified or out-of-date listing';
    flag.addEventListener('click', function () {
      if (window.HR && window.HR.openFlag) window.HR.openFlag(c);
    });
    actions.appendChild(flag);
    art.appendChild(actions);
    return art;
  }

  function tier(title, sub, cards, emptyMsg) {
    var sec = el('section');
    sec.appendChild(el('h2', 'tier-title', title));
    sec.appendChild(el('p', 'tier-sub', sub));
    var box = el('div', 'mt-3');
    if (cards && cards.length) cards.forEach(function (c) { box.appendChild(card(c)); });
    else box.appendChild(el('div', 'empty-tier', emptyMsg));
    sec.appendChild(box);
    return sec;
  }

  function render(data) {
    results.textContent = '';
    banner.textContent = '';
    if (data.notice) {
      var h = el('p', 'font-semibold', data.outside_sf ? 'We\u2019re glad you reached out \uD83D\uDC9B' : 'A quick note');
      banner.appendChild(h);
      banner.appendChild(el('p', 'mt-1 text-sm', data.notice));
      if (data.outside_sf) {
        var go = el('button', 'btn-ghost mt-3', 'Talk to a person');
        go.type = 'button';
        go.addEventListener('click', function () { if (window.showTab) window.showTab('help'); });
        banner.appendChild(go);
      }
    }
    show(banner, !!data.notice);

    if (!data.outside_sf) {
      results.appendChild(tier('In your ZIP code (' + data.zip_code + ')', 'Drives and programs right in your neighborhood.',
        data.in_zip, 'We don\u2019t have a confirmed listing in ' + data.zip_code + ' yet. Check the nearby and online options below.'));
    }
    results.appendChild(tier('Nearby in San Francisco', 'A short trip away, still within the city.',
      data.nearby_sf, 'No nearby listings right now.'));
    results.appendChild(tier('Online & mail-in programs', 'Verified programs that help families anywhere.',
      data.online, 'No online programs right now.'));
    if (data.disclaimer) results.appendChild(el('p', 'text-xs text-stone-500', data.disclaimer));
    results.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function errorText(status, body) {
    var d = body && body.detail;
    if (d && typeof d === 'object' && !Array.isArray(d) && d.message) return d.message;
    if (Array.isArray(d) && d.length) return 'Please enter a valid 5-digit San Francisco ZIP code (like 94110).';
    if (typeof d === 'string') return d;
    return 'Something went wrong (error ' + status + '). Please try again, or use \u201CNeed Human Help?\u201D.';
  }

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var zip = zipInput.value.trim();
    show(errBox, false);
    if (!/^\d{5}(-\d{4})?$/.test(zip)) {
      errBox.textContent = 'Please enter a 5-digit ZIP code, like 94110.';
      show(errBox, true); zipInput.focus(); return;
    }
    btn.disabled = true; btn.classList.add('opacity-60');
    show(loading, true); show(banner, false); results.textContent = '';
    var payload = { zip_code: zip };
    if (agesInput.value.trim()) payload.kids_ages = agesInput.value.trim();
    fetch('/api/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, status: r.status, body: b }; }); })
      .then(function (res) {
        if (!res.ok) { errBox.textContent = errorText(res.status, res.body); show(errBox, true); return; }
        render(res.body);
      })
      .catch(function () { errBox.textContent = 'We couldn\u2019t reach the server. Please check your connection and try again.'; show(errBox, true); })
      .then(function () { show(loading, false); btn.disabled = false; btn.classList.remove('opacity-60'); });
  });
})();

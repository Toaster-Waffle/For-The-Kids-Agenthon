/* Recipient flow: ZIP + optional ages -> /api/search -> Zillow-style split view
   (Leaflet map + scrollable cards) for in_zip + nearby_sf, with online programs below. */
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
  var shell = document.getElementById('results-shell');
  var split = document.getElementById('split-view');
  var summary = document.getElementById('results-summary');
  var listPane = document.getElementById('list-pane');
  var listEl = document.getElementById('results-list');
  var mapPane = document.getElementById('map-pane');
  var mapEl = document.getElementById('sf-map');
  var onlineSec = document.getElementById('online-section');
  var onlineList = document.getElementById('online-list');
  var disclaimer = document.getElementById('results-disclaimer');
  var resetBtn = document.getElementById('map-reset');
  var toggleBtns = document.querySelectorAll('[data-view-toggle]');

  var SF_CENTER = [37.76, -122.44];
  var SF_ZOOM = 12;
  var SF_BOUNDS = [[37.66, -122.58], [37.86, -122.30]];
  // Tiles: CARTO's Voyager raster URL (https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png) now
  // serves "API KEY REQUIRED" watermarked tiles to keyless clients (verified Dec 2026), so the keyless default is the
  // standard OpenStreetMap tile server. To use Voyager with a CARTO key, swap TILE_URL/TILE_OPTS below.
  var TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  var TILE_OPTS = { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' };

  var map = null, markerLayer = null;
  var items = [];        // [{c, tier, marker, cardEl}]
  var activeIdx = -1;
  var hasLeaflet = typeof window.L !== 'undefined';

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function safeUrl(u) { return typeof u === 'string' && /^https?:\/\//i.test(u) ? u : null; }
  function show(n, on) { n.classList.toggle('hidden', !on); }
  function isDesktop() { return window.matchMedia('(min-width: 1024px)').matches; }
  function hasCoords(c) { return typeof c.lat === 'number' && typeof c.lng === 'number'; }

  /* ---------------- cards ---------------- */
  function field(dl, label, value) {
    var wrap = el('div');
    wrap.appendChild(el('dt', null, label));
    var dd = el('dd');
    if (value) dd.textContent = value; else { dd.className = 'muted'; dd.textContent = 'Not listed \u2013 please check with the organization'; }
    wrap.appendChild(dd);
    dl.appendChild(wrap);
  }

  function card(c, tier, idx) {
    var art = el('article', 'drive-card' + (tier ? ' tier-' + tier : ''));
    if (idx != null) art.setAttribute('data-idx', String(idx));
    if (tier) {
      art.appendChild(el('span', 'tier-badge ' + tier, tier === 'in' ? 'In your ZIP' : 'Nearby SF'));
    }
    art.appendChild(el('h3', null, c.program_name));
    art.appendChild(el('p', 'org', c.organization));
    var dl = el('dl');
    var where = c.address || (c.zip_code ? 'ZIP ' + c.zip_code : null);
    field(dl, 'Address', where || (c.distance_note && /online|mail|phone/i.test(c.distance_note) ? 'Online / by mail' : null));
    field(dl, 'ZIP code', c.zip_code || 'Online / mail-in');
    field(dl, 'Distance', c.distance_note);
    field(dl, 'Dates / deadline', c.dates_or_deadline);
    field(dl, 'Who can get help', c.eligibility);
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
    if (idx != null && hasLeaflet && hasCoords(c)) {
      var vm = el('button', 'btn-map', '\uD83D\uDCCD View on map');
      vm.type = 'button';
      vm.addEventListener('click', function (e) { e.stopPropagation(); focusItem(idx, true); });
      actions.appendChild(vm);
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
    flag.addEventListener('click', function (e) {
      e.stopPropagation();
      if (window.HR && window.HR.openFlag) window.HR.openFlag(c);
    });
    actions.appendChild(flag);
    art.appendChild(actions);

    if (idx != null) {
      art.addEventListener('mouseenter', function () { setActive(idx, 'hover'); });
      art.addEventListener('mouseleave', function () { if (activeIdx === idx && !items[idx].pinned) setActive(-1); });
      art.addEventListener('click', function (e) {
        if (e.target.closest('a,button')) return;
        focusItem(idx, true);
      });
    }
    return art;
  }

  /* ---------------- map ---------------- */
  function ensureMap() {
    if (map || !hasLeaflet) return;
    map = L.map(mapEl, { center: SF_CENTER, zoom: SF_ZOOM, minZoom: 11, maxBounds: SF_BOUNDS, maxBoundsViscosity: 0.7, zoomControl: true });
    L.tileLayer(TILE_URL, TILE_OPTS).addTo(map);
    markerLayer = L.layerGroup().addTo(map);
    map.on('click', function () { if (activeIdx >= 0) { items[activeIdx].pinned = false; setActive(-1); } });
  }

  function refreshMap() {
    if (!map) return;
    setTimeout(function () { map.invalidateSize(); }, 30);
  }

  function pinIcon(it, active) {
    var zipTxt = it.c.zip_code || '\u2022';
    return L.divIcon({
      className: 'pin-wrap',
      html: '<div class="pin ' + it.tier + (active ? ' active' : '') + '"><span>' + zipTxt + '</span></div>',
      iconSize: [58, 34],
      iconAnchor: [29, 34],
      popupAnchor: [0, -32]
    });
  }

  function popupContent(it, idx) {
    var c = it.c;
    var box = el('div', 'map-popup');
    box.appendChild(el('span', 'tier-badge ' + it.tier, it.tier === 'in' ? 'In your ZIP' : 'Nearby SF'));
    box.appendChild(el('h4', null, c.program_name));
    box.appendChild(el('p', 'pp-org', c.organization + (c.zip_code ? ' \u00B7 ' + c.zip_code : '')));
    if (c.dates_or_deadline) box.appendChild(el('p', 'pp-line', '\uD83D\uDDD3 ' + c.dates_or_deadline));
    if (c.eligibility) {
      var e = c.eligibility.length > 110 ? c.eligibility.slice(0, 107) + '\u2026' : c.eligibility;
      box.appendChild(el('p', 'pp-line', '\uD83D\uDC9B ' + e));
    }
    var row = el('div', 'pp-actions');
    var link = safeUrl(c.direct_link);
    if (link) {
      var a = el('a', 'pp-link', 'Visit website');
      a.href = link; a.target = '_blank'; a.rel = 'noopener noreferrer';
      row.appendChild(a);
    }
    if (!isDesktop()) {
      var d = el('button', 'pp-btn', 'See details');
      d.type = 'button';
      d.addEventListener('click', function () { map.closePopup(); setView('list'); scrollToCard(idx); });
      row.appendChild(d);
    }
    box.appendChild(row);
    return box;
  }

  function buildMarkers() {
    markerLayer.clearLayers();
    items.forEach(function (it, idx) {
      if (!hasCoords(it.c)) return;
      var m = L.marker([it.c.lat, it.c.lng], { icon: pinIcon(it, false), keyboard: true, title: it.c.program_name, riseOnHover: true });
      m.bindPopup(function () { return popupContent(it, idx); }, { maxWidth: 270, minWidth: 220, autoPanPadding: [30, 30], closeButton: true });
      m.on('click', function () {
        it.pinned = true;
        setActive(idx, 'pin');
        scrollToCard(idx);
      });
      m.on('popupclose', function () { if (activeIdx === idx) { it.pinned = false; setActive(-1); } });
      it.marker = m;
      m.addTo(markerLayer);
    });
  }

  function fitPins(zipCenter) {
    if (!map) return;
    var pts = items.filter(function (it) { return it.marker; }).map(function (it) { return [it.c.lat, it.c.lng]; });
    if (pts.length > 1) map.fitBounds(pts, { padding: [40, 40], maxZoom: 14, animate: false });
    else if (pts.length === 1) map.setView(pts[0], 14, { animate: false });
    else if (zipCenter) map.setView(zipCenter, 14, { animate: false });
    else map.setView(SF_CENTER, SF_ZOOM, { animate: false });
  }

  function setActive(idx, source) {
    if (activeIdx === idx) return;
    if (activeIdx >= 0 && items[activeIdx]) {
      var prev = items[activeIdx];
      if (prev.cardEl) prev.cardEl.classList.remove('is-active');
      if (prev.marker) { prev.marker.setIcon(pinIcon(prev, false)); prev.marker.setZIndexOffset(0); }
    }
    activeIdx = idx;
    if (idx >= 0 && items[idx]) {
      var it = items[idx];
      if (it.cardEl) it.cardEl.classList.add('is-active');
      if (it.marker) { it.marker.setIcon(pinIcon(it, true)); it.marker.setZIndexOffset(1000); }
    }
  }

  function scrollToCard(idx) {
    var it = items[idx];
    if (!it || !it.cardEl) return;
    if (isDesktop()) {
      var top = it.cardEl.offsetTop - listPane.offsetTop - 12;
      listPane.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
    } else {
      it.cardEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function focusItem(idx, fromCard) {
    var it = items[idx];
    if (!it || !it.marker || !map) return;
    if (items[activeIdx]) items[activeIdx].pinned = false;
    it.pinned = true;
    if (!isDesktop()) setView('map');
    setActive(idx, 'card');
    var go = function () {
      map.invalidateSize();
      map.flyTo([it.c.lat, it.c.lng], Math.max(map.getZoom(), 14), { duration: 0.7 });
      it.marker.openPopup();
    };
    if (!isDesktop()) setTimeout(go, 60); else go();
    if (fromCard && !isDesktop()) mapPane.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function setView(v) {
    split.classList.toggle('view-map', v === 'map');
    split.classList.toggle('view-list', v !== 'map');
    toggleBtns.forEach(function (b) {
      var on = b.getAttribute('data-view-toggle') === v;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.classList.toggle('on', on);
    });
    if (v === 'map') refreshMap();
  }
  toggleBtns.forEach(function (b) {
    b.addEventListener('click', function () { setView(b.getAttribute('data-view-toggle')); });
  });
  if (resetBtn) resetBtn.addEventListener('click', function () {
    if (!map) return;
    if (map.closePopup) map.closePopup();
    map.flyTo(SF_CENTER, SF_ZOOM, { duration: 0.6 });
  });
  window.addEventListener('tab-shown', function (e) { if (e.detail === 'find') refreshMap(); });
  window.addEventListener('resize', function () { if (map) map.invalidateSize(); });

  /* ---------------- render ---------------- */
  function render(data) {
    items = []; activeIdx = -1;
    listEl.textContent = '';
    onlineList.textContent = '';
    banner.textContent = '';

    if (data.notice) {
      banner.appendChild(el('p', 'font-semibold', data.outside_sf ? 'We\u2019re glad you reached out \uD83D\uDC9B' : 'A quick note'));
      banner.appendChild(el('p', 'mt-1 text-sm', data.notice));
      if (data.outside_sf) {
        var go = el('button', 'btn-ghost mt-3', 'Talk to a person');
        go.type = 'button';
        go.addEventListener('click', function () { if (window.showTab) window.showTab('help'); });
        banner.appendChild(go);
      }
    }
    show(banner, !!data.notice);

    var inZip = data.outside_sf ? [] : (data.in_zip || []);
    var nearby = data.nearby_sf || [];
    var online = data.online || [];
    inZip.forEach(function (c) { items.push({ c: c, tier: 'in' }); });
    nearby.forEach(function (c) { items.push({ c: c, tier: 'near' }); });

    var pinCount = items.filter(function (it) { return hasCoords(it.c); }).length;
    summary.textContent = '';
    summary.appendChild(el('h2', 'text-lg font-bold text-rose-800',
      data.outside_sf ? 'San Francisco programs near you' : 'Toy drives for ' + data.zip_code));
    summary.appendChild(el('p', 'text-sm text-stone-600',
      (data.outside_sf ? '' : inZip.length + ' in your ZIP \u00B7 ') + nearby.length + ' nearby in SF \u00B7 ' + online.length + ' online / mail-in' +
      (pinCount ? ' \u00B7 ' + pinCount + ' on the map' : '')));

    function section(title, sub, tier, arr, offset, emptyMsg) {
      var sec = el('section', 'mt-4');
      sec.appendChild(el('h3', 'tier-title', title));
      sec.appendChild(el('p', 'tier-sub', sub));
      var box = el('div', 'mt-3');
      if (arr.length) arr.forEach(function (c, i) {
        var idx = offset + i;
        var node = card(c, tier, idx);
        items[idx].cardEl = node;
        box.appendChild(node);
      });
      else box.appendChild(el('div', 'empty-tier', emptyMsg));
      sec.appendChild(box);
      listEl.appendChild(sec);
    }
    if (!data.outside_sf) {
      section('In your ZIP code (' + data.zip_code + ')', 'Drives and programs right in your neighborhood.', 'in', inZip, 0,
        'We don\u2019t have a confirmed listing in ' + data.zip_code + ' yet. Check the nearby and online options.');
    }
    section('Nearby in San Francisco', 'A short trip away, still within the city.', 'near', nearby, inZip.length, 'No nearby listings right now.');

    online.forEach(function (c) { onlineList.appendChild(card(c, null, null)); });
    show(onlineSec, true);
    if (!online.length) onlineList.appendChild(el('div', 'empty-tier', 'No online programs right now.'));
    disclaimer.textContent = data.disclaimer || '';

    show(shell, true);
    listPane.scrollTop = 0;
    setView('list');

    if (hasLeaflet) {
      show(document.getElementById('map-fallback'), false);
      ensureMap();
      map.closePopup();
      buildMarkers();
      map.invalidateSize();
      fitPins(data.zip_center);
      refreshMap();
    } else {
      show(document.getElementById('map-fallback'), true);
    }
    shell.scrollIntoView({ behavior: 'smooth', block: 'start' });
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
    show(loading, true); show(shell, false);
    var payload = { zip_code: zip };
    if (agesInput.value.trim()) payload.kids_ages = agesInput.value.trim();
    fetch('/api/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, status: r.status, body: b }; }); })
      .then(function (res) {
        if (!res.ok) { errBox.textContent = errorText(res.status, res.body); show(errBox, true); return; }
        render(res.body);
      })
      .catch(function (e) { if (window.console) console.error(e); errBox.textContent = 'We couldn\u2019t reach the server. Please check your connection and try again.'; show(errBox, true); })
      .then(function () { show(loading, false); btn.disabled = false; btn.classList.remove('opacity-60'); });
  });
})();

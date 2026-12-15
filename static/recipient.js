/* Recipient flow: SF address / neighborhood / ZIP + optional ages -> /api/search -> Zillow-style split view
   (Leaflet map + scrollable cards) for in_zip + nearby_sf, with online programs below. */
(function () {
  'use strict';
  var form = document.getElementById('search-form');
  if (!form) return;
  var zipInput = document.getElementById('zip-input');
  var agesInput = document.getElementById('ages-input');
  var agePicks = document.querySelectorAll('.age-pick');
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

  // Roomy popups: wide enough that program names, addresses, dates and eligibility wrap instead of clipping.
  var POPUP_OPTS = { minWidth: 270, maxWidth: 340, autoPanPadding: [24, 24], autoPanPaddingTopLeft: [24, 64], closeButton: true, className: 'roomy-popup' };
  // Nine-county Bay Area. The map starts here, then each search fits the chosen ZIP plus nearby pins.
  var BAY_CENTER = [37.6, -122.3];
  var BAY_BOUNDS = [[36.90, -123.55], [38.90, -121.60]];
  // Tiles: CARTO's Voyager raster URL (https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png) now
  // serves "API KEY REQUIRED" watermarked tiles to keyless clients (verified Dec 2026), so the keyless default is the
  // standard OpenStreetMap tile server. To use Voyager with a CARTO key, swap TILE_URL/TILE_OPTS below.
  var TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  var TILE_OPTS = { maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' };

  var ZIP_GEOJSON_URL = '/static/sf_zips.geojson';
  var ZIP_STYLE = { fillColor: '#22c55e', fillOpacity: 0.16, color: '#15803d', weight: 2, opacity: 0.65, dashArray: '4 4', interactive: false };
  var homeMarker = null;
  var map = null, markerLayer = null, zipLayer = null, zipPromise = null, renderToken = 0;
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

  /* ---------------- age fit ---------------- */
  function ageEmoji(c) {
    var lo = c.age_min, hi = c.age_max;
    if (hi - lo >= 15) return '\uD83C\uDF81';   // gift: all ages
    if (hi <= 5) return '\uD83E\uDDF8';          // teddy bear: little ones
    if (lo >= 12) return '\uD83C\uDFAE';         // game controller: tweens & teens
    return '\uD83C\uDF92';                       // backpack: school-age kids
  }
  function ageText(c) {
    if (typeof c.age_min !== 'number' || typeof c.age_max !== 'number') return null;
    return c.age_focus || ('Ages ' + c.age_min + '\u2013' + c.age_max);
  }
  // Pills shown on cards and in map popups: "age fit" + (when the family entered ages) a warm "matches" highlight.
  function agePills(c) {
    var t = ageText(c);
    if (!t) return null;
    var row = el('div', 'age-row');
    var pill = el('span', 'age-pill', ageEmoji(c) + ' ' + t);
    pill.setAttribute('title', 'Who this program suits best');
    row.appendChild(pill);
    if (c.age_match && enteredAges.length) row.appendChild(el('span', 'age-match', '\u2728 Matches your kids\u2019 ages'));
    return row;
  }
  var enteredAges = [];
  // [0,1,2,3,4,13] -> "0\u20134, 13"
  function agesLabel(ages) {
    var out = [], i = 0;
    while (i < ages.length) {
      var j = i;
      while (j + 1 < ages.length && ages[j + 1] === ages[j] + 1) j++;
      out.push(j - i >= 2 ? ages[i] + '\u2013' + ages[j] : ages.slice(i, j + 1).join(', '));
      i = j + 1;
    }
    return out.join(', ');
  }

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
    var art = el('article', 'drive-card' + (tier ? ' tier-' + tier : '') + (c.expired ? ' ended' : ''));
    if (idx != null) art.setAttribute('data-idx', String(idx));
    if (tier) {
      // Number badge = the same 1-based number printed on this card's map pin.
      var head = el('div', 'card-head');
      if (idx != null) {
        var nb = el('span', 'num-badge ' + tier, String(idx + 1));
        nb.setAttribute('aria-label', 'Listing number ' + (idx + 1));
        head.appendChild(nb);
      }
      var tierLabel = tier === 'in' ? 'In your ZIP' : tier === 'ended' ? 'Date passed' : 'Nearby';
      head.appendChild(el('span', 'tier-badge ' + tier, tierLabel));
      art.appendChild(head);
    }
    art.appendChild(el('h3', null, c.program_name));
    art.appendChild(el('p', 'org', c.organization));
    var pills = agePills(c);
    if (pills) art.appendChild(pills);
    var dl = el('dl');
    var where = c.address || (c.zip_code ? 'ZIP ' + c.zip_code : null);
    field(dl, 'Address', where || (c.distance_note && /online|mail|phone/i.test(c.distance_note) ? 'Online / by mail' : null));
    field(dl, 'ZIP code', c.zip_code || 'Online / mail-in');
    field(dl, 'Distance', c.distance_note);
    field(dl, 'Dates / deadline', c.dates_or_deadline);
    if (c.expired) field(dl, 'Status', 'This date has passed');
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
    // One generic "Socials" button whose cute dropdown lists every valid social link.
    var socials = [];
    (c.social_links || []).forEach(function (s) {
      var u = safeUrl(s && s.url); if (!u) return;
      if (socials.some(function (x) { return x.url === u; })) return;
      socials.push({ platform: (s.platform && String(s.platform).trim()) || 'Website', url: u });
    });
    if (socials.length) actions.appendChild(socialsMenu(socials, c.program_name));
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


  /* ---------------- Socials dropdown ---------------- */
  var openSocials = null; // { wrap, btn, menu }
  var PLATFORM_GLYPH = {
    instagram: 'IG', facebook: 'f', x: '\u{1D54F}', tiktok: '\u266A',
    youtube: '\u25B6', linkedin: 'in', threads: '@', bluesky: '\u2601', pinterest: 'P', nextdoor: 'N', linktree: '\u{1F333}'
  };
  function platformKey(name, url) {
    var s = (name + ' ' + url).toLowerCase();
    if (/instagram/.test(s)) return 'instagram';
    if (/facebook|fb\.com/.test(s)) return 'facebook';
    if (/tiktok/.test(s)) return 'tiktok';
    if (/youtube|youtu\.be/.test(s)) return 'youtube';
    if (/linkedin/.test(s)) return 'linkedin';
    if (/threads/.test(s)) return 'threads';
    if (/bluesky|bsky/.test(s)) return 'bluesky';
    if (/pinterest/.test(s)) return 'pinterest';
    if (/nextdoor/.test(s)) return 'nextdoor';
    if (/linktree/.test(s)) return 'linktree';
    if (/twitter|(^|[\s\/.])x\.com|\bx\b/.test(s)) return 'x';
    return 'other';
  }
  function closeSocials(refocus) {
    if (!openSocials) return;
    var s = openSocials; openSocials = null;
    s.wrap.classList.remove('open');
    s.btn.setAttribute('aria-expanded', 'false');
    s.menu.hidden = true;
    if (refocus) s.btn.focus();
  }
  function placeSocials(btn, menu) {
    // position: fixed, so the scrollable list pane / cards can never clip the menu
    var r = btn.getBoundingClientRect();
    var mw = menu.offsetWidth, mh = menu.offsetHeight;
    var left = Math.min(Math.max(8, r.left), window.innerWidth - mw - 8);
    var top = r.bottom + 6;
    if (top + mh > window.innerHeight - 8 && r.top - mh - 6 > 8) top = r.top - mh - 6;
    menu.style.left = left + 'px';
    menu.style.top = Math.max(8, top) + 'px';
  }
  function socialsMenu(socials, programName) {
    var wrap = el('div', 'socials');
    var btn = el('button', 'socials-btn');
    btn.type = 'button';
    btn.setAttribute('aria-haspopup', 'true');
    btn.setAttribute('aria-expanded', 'false');
    btn.setAttribute('aria-label', 'Socials for ' + programName);
    btn.appendChild(el('span', 'socials-ico', '\u2665'));
    btn.appendChild(el('span', null, 'Socials'));
    btn.appendChild(el('span', 'socials-count', String(socials.length)));
    var chev = el('span', 'socials-chev', '\u25BE'); chev.setAttribute('aria-hidden', 'true');
    btn.appendChild(chev);

    var menu = el('div', 'socials-menu');
    menu.setAttribute('role', 'menu');
    menu.hidden = true;
    menu.appendChild(el('div', 'socials-title', '\u2728 Find them on'));
    socials.forEach(function (s) {
      var key = platformKey(s.platform, s.url);
      var a = el('a', 'socials-item');
      a.href = s.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.setAttribute('role', 'menuitem');
      var badge = el('span', 'social-badge p-' + key, key === 'other' ? '\u{1F310}' : PLATFORM_GLYPH[key]);
      badge.setAttribute('aria-hidden', 'true');
      a.appendChild(badge);
      var nm = s.platform.charAt(0).toUpperCase() + s.platform.slice(1);
      if (key === 'x' && /twitter/i.test(s.platform)) nm = 'X (Twitter)';
      a.appendChild(el('span', 'social-name', nm));
      var arr = el('span', 'social-arrow', '\u2197'); arr.setAttribute('aria-hidden', 'true');
      a.appendChild(arr);
      a.addEventListener('click', function (e) { e.stopPropagation(); setTimeout(function () { closeSocials(false); }, 0); });
      menu.appendChild(a);
    });

    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      var wasOpen = openSocials && openSocials.btn === btn;
      closeSocials(false);
      if (wasOpen) return;
      menu.hidden = false;
      wrap.classList.add('open');
      btn.setAttribute('aria-expanded', 'true');
      placeSocials(btn, menu);
      openSocials = { wrap: wrap, btn: btn, menu: menu };
    });
    btn.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); if (!openSocials || openSocials.btn !== btn) btn.click(); var f = menu.querySelector('a'); if (f) f.focus(); }
    });
    wrap.addEventListener('click', function (e) { e.stopPropagation(); });
    menu.addEventListener('click', function (e) { e.stopPropagation(); });
    wrap.appendChild(btn);
    wrap.appendChild(menu);
    return wrap;
  }
  document.addEventListener('click', function () { closeSocials(false); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && openSocials) closeSocials(true); });
  window.addEventListener('resize', function () { closeSocials(false); });
  document.addEventListener('scroll', function () { closeSocials(false); }, true);

  /* ---------------- map ---------------- */
  function ensureMap() {
    if (map || !hasLeaflet) return;
    map = L.map(mapEl, { center: BAY_CENTER, zoom: 9, minZoom: 8, maxBounds: BAY_BOUNDS, maxBoundsViscosity: 0.4, zoomControl: true });
    L.tileLayer(TILE_URL, TILE_OPTS).addTo(map);
    // ZIP highlight lives in its own pane below markers/popups and never takes clicks.
    map.createPane('zipPane').style.zIndex = 350;
    map.getPane('zipPane').style.pointerEvents = 'none';
    markerLayer = L.layerGroup().addTo(map);
    map.on('click', function () { if (activeIdx >= 0) { items[activeIdx].pinned = false; setActive(-1); } });
  }

  function refreshMap() {
    if (!map) return;
    setTimeout(function () { map.invalidateSize(); }, 30);
  }

  /* ---- ZIP-area highlight ---- */
  function loadZips() {
    // Fetched once, then served from memory. Resolves to a FeatureCollection, or null if unavailable.
    if (!zipPromise) {
      zipPromise = fetch(ZIP_GEOJSON_URL)
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
        .then(function (fc) { return fc && Array.isArray(fc.features) ? fc : null; })
        .catch(function () { return null; });
    }
    return zipPromise;
  }

  function clearZipArea() {
    if (zipLayer && map) map.removeLayer(zipLayer);
    zipLayer = null;
  }

  // Draws the searched ZIP's area (faint green). Returns its LatLngBounds when a real polygon was drawn.
  function drawZipArea(data, fc) {
    clearZipArea();
    if (!map || data.outside_sf || !data.zip_code) return null;
    var feats = fc ? fc.features.filter(function (f) { return f.properties && f.properties.zip === data.zip_code; }) : [];
    if (feats.length) {
      zipLayer = L.geoJSON({ type: 'FeatureCollection', features: feats }, { pane: 'zipPane', style: function () { return ZIP_STYLE; }, interactive: false }).addTo(map);
      return zipLayer.getBounds();
    }
    // No saved outline (every ZIP outside San Francisco, plus a few PO-box ZIPs): a green disk around the centre.
    var center = (Array.isArray(data.zip_center) && data.zip_center.length === 2) ? data.zip_center : null;
    if (center) {
      zipLayer = L.circle(center, { pane: 'zipPane', radius: 2200, fillColor: ZIP_STYLE.fillColor, fillOpacity: ZIP_STYLE.fillOpacity, color: ZIP_STYLE.color, weight: ZIP_STYLE.weight, opacity: ZIP_STYLE.opacity, dashArray: ZIP_STYLE.dashArray, interactive: false }).addTo(map);
      return zipLayer.getBounds();
    }
    return null;
  }

  function milesApart(a, b) {
    var r = Math.PI / 180;
    var dLat = (b[0] - a[0]) * r, dLng = (b[1] - a[1]) * r;
    var h = Math.sin(dLat / 2) * Math.sin(dLat / 2) + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 3958.8 * 2 * Math.asin(Math.min(1, Math.sqrt(h)));
  }

  // A small "you're here" house for a geocoded street address.
  function drawHome(data) {
    if (homeMarker && map) map.removeLayer(homeMarker);
    homeMarker = null;
    if (!map || data.outside_sf || !Array.isArray(data.search_point) || data.search_point.length !== 2) return;
    homeMarker = L.marker(data.search_point, {
      icon: L.divIcon({ className: 'pin-wrap', html: '<div class="home-pin" title="Your address"><span>\uD83C\uDFE0</span></div>', iconSize: [30, 30], iconAnchor: [15, 15] }),
      keyboard: false, interactive: false, zIndexOffset: -500
    }).addTo(map);
  }

  /* ---- numbered "wrapped present" pins ---- */
  // Design: bow + ribbon band live on the LID only; the number sits alone on the plain box body underneath,
  // so the ribbon never crosses (or busies) the digits. Colours: crimson = in your ZIP, pine green = nearby.
  var PRESENT_SVG =
    '<svg class="present-svg" viewBox="0 0 34 38" width="34" height="38" aria-hidden="true" focusable="false">' +
      '<ellipse cx="17" cy="36.4" rx="11" ry="1.6" fill="rgba(0,0,0,.22)"/>' +
      '<rect class="p-body" x="3.5" y="16" width="27" height="19.5" rx="4" />' +
      '<rect class="p-lid" x="1.5" y="11.5" width="31" height="7.5" rx="3" />' +
      '<rect class="p-rib" x="14.6" y="11.5" width="4.8" height="7.5" />' +
      '<path class="p-bow" d="M17 11.2C13.2 11.8 8.8 10.6 8.6 7.2C8.4 4 12.6 3 14.8 5.2C16 6.4 16.8 8.6 17 11.2Z"/>' +
      '<path class="p-bow" d="M17 11.2C20.8 11.8 25.2 10.6 25.4 7.2C25.6 4 21.4 3 19.2 5.2C18 6.4 17.2 8.6 17 11.2Z"/>' +
      '<circle class="p-knot" cx="17" cy="9.6" r="2.3"/>' +
    '</svg>';

  function pinIcon(it, active) {
    var n = String(it.num); // integer we generated ourselves - safe to inline
    return L.divIcon({
      className: 'pin-wrap',
      html: '<div class="pin ' + it.tier + (active ? ' active' : '') + (n.length > 2 ? ' wide' : '') + '">' + PRESENT_SVG + '<span class="pin-num">' + n + '</span></div>',
      iconSize: [34, 38],
      iconAnchor: [17, 36],
      popupAnchor: [0, -34]
    });
  }

  function popupContent(it, idx) {
    var c = it.c;
    var box = el('div', 'map-popup');
    var head = el('div', 'card-head');
    head.appendChild(el('span', 'num-badge ' + it.tier, String(it.num)));
    head.appendChild(el('span', 'tier-badge ' + it.tier, it.tier === 'in' ? 'In your ZIP' : 'Nearby'));
    box.appendChild(head);
    box.appendChild(el('h4', null, c.program_name));
    box.appendChild(el('p', 'pp-org', c.organization + (c.zip_code ? ' \u00B7 ' + c.zip_code : '')));
    var pills = agePills(c);
    if (pills) box.appendChild(pills);
    // Full text everywhere: the popup wraps instead of truncating.
    if (c.address) box.appendChild(el('p', 'pp-line', '\uD83D\uDCCD ' + c.address));
    if (c.dates_or_deadline) box.appendChild(el('p', 'pp-line', '\uD83D\uDDD3 ' + c.dates_or_deadline));
    if (c.eligibility) box.appendChild(el('p', 'pp-line', '\uD83D\uDC9B ' + c.eligibility));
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
      m.bindPopup(function () { return popupContent(it, idx); }, POPUP_OPTS);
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

  var refitMap = function () {};

  function fitPins(zipCenter, zipBounds) {
    if (!map) return;
    var anchor = (Array.isArray(zipCenter) && zipCenter.length === 2) ? zipCenter : null;
    var pts = items.filter(function (it) { return it.marker; }).map(function (it) { return [it.c.lat, it.c.lng]; });
    if (homeMarker) pts.push([homeMarker.getLatLng().lat, homeMarker.getLatLng().lng]);
    var chosen = pts;
    if (anchor) {
      var close = pts.filter(function (p) { return milesApart(anchor, p) <= 10; });
      if (!close.length && pts.length) {
        close = pts.slice().sort(function (a, b) { return milesApart(anchor, a) - milesApart(anchor, b); }).slice(0, 4);
      }
      chosen = close.concat([anchor]);
    }
    var b = chosen.length ? L.latLngBounds(chosen) : null;
    if (zipBounds && zipBounds.isValid()) b = b ? b.extend(zipBounds) : zipBounds;
    refitMap = function () {
      if (!map) return;
      map.invalidateSize();
      if (b && b.isValid()) {
        map.fitBounds(b, { padding: [48, 48], maxZoom: 13, animate: false });
        // A bay-wide fit turns the numbered pins into specks. Stay close enough to read each one.
        if (map.getZoom() < 11) map.setView(anchor || b.getCenter(), 11, { animate: false });
      } else if (anchor) map.setView(anchor, 12, { animate: false });
      else map.setView(BAY_CENTER, 10, { animate: false });
    };
    var tries = 0;
    (function waitForSize() {
      if (!map) return;
      map.invalidateSize();
      var sz = map.getSize();
      if ((!sz || sz.x < 40) && tries < 10) { tries += 1; setTimeout(waitForSize, 60); return; }
      refitMap();
    })();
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
      // Open the popup once the fly-to has settled so Leaflet's auto-pan frames the whole (roomy) bubble.
      var opened = false;
      var openIt = function () { if (opened) return; opened = true; if (activeIdx === idx) it.marker.openPopup(); };
      map.once('moveend', openIt);
      map.flyTo([it.c.lat, it.c.lng], Math.max(map.getZoom(), 14), { duration: 0.7 });
      setTimeout(openIt, 1100);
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
    if (v === 'map') setTimeout(refitMap, 80);
  }
  toggleBtns.forEach(function (b) {
    b.addEventListener('click', function () { setView(b.getAttribute('data-view-toggle')); });
  });
  if (resetBtn) resetBtn.addEventListener('click', function () {
    if (!map) return;
    if (map.closePopup) map.closePopup();
    refitMap();
  });
  window.addEventListener('tab-shown', function (e) { if (e.detail === 'find') refreshMap(); });
  loadZips(); // warm the cache so the ZIP highlight appears instantly on first search
  window.addEventListener('resize', function () { if (map) map.invalidateSize(); });

  /* ---------------- render ---------------- */
  function render(data) {
    items = []; activeIdx = -1;
    closeSocials(false);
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
    var ended = data.ended || [];
    inZip.forEach(function (c) { items.push({ c: c, tier: 'in' }); });
    nearby.forEach(function (c) { items.push({ c: c, tier: 'near' }); });
    items.forEach(function (it, i) { it.num = i + 1; }); // 1-based: in_zip first, then nearby_sf

    var pinCount = items.filter(function (it) { return hasCoords(it.c); }).length;
    summary.textContent = '';
    enteredAges = data.kids_ages || [];
    var heading = data.outside_sf ? 'Bay Area programs near you'
      : data.searched_address ? 'Toy drives near ' + data.searched_address + ' (' + data.zip_code + ')'
      : 'Toy drives for ' + data.zip_code;
    summary.appendChild(el('h2', 'text-lg font-bold text-rose-800', '\uD83C\uDF84 ' + heading));
    if (enteredAges.length) {
      var matches = items.filter(function (it) { return it.c.age_match; }).length;
      summary.appendChild(el('p', 'text-sm text-amber-800 font-semibold',
        '\u2728 ' + matches + ' of ' + items.length + ' drives fit ages ' + agesLabel(enteredAges) + ' \u2014 shown first'));
    }
    summary.appendChild(el('p', 'text-sm text-stone-600',
      (data.outside_sf ? '' : inZip.length + ' in your ZIP \u00B7 ') + nearby.length + ' nearby in the Bay Area \u00B7 ' + online.length + ' online / mail-in' +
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
    section('Nearby in the Bay Area', 'A short trip away, still in the nine-county Bay Area.', 'near', nearby, inZip.length, 'No nearby listings right now.');
    if (ended.length) {
      var endedSec = el('section', 'mt-4');
      endedSec.appendChild(el('h3', 'tier-title', 'Past deadlines'));
      endedSec.appendChild(el('p', 'tier-sub', 'These dates have already passed, so they are kept separate from current drives.'));
      var endedBox = el('div', 'mt-3');
      ended.forEach(function (c) { endedBox.appendChild(card(c, 'ended', null)); });
      endedSec.appendChild(endedBox);
      listEl.appendChild(endedSec);
    }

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
      clearZipArea();
      buildMarkers();
      drawHome(data);
      var token = ++renderToken;
      var finish = function (fc) {
        if (token !== renderToken) return; // a newer search replaced this one
        var zb = drawZipArea(data, fc);
        map.invalidateSize();
        fitPins(data.zip_center, zb);
        refreshMap();
      };
      loadZips().then(finish);
    } else {
      show(document.getElementById('map-fallback'), true);
    }
    shell.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function errorText(status, body) {
    var d = body && body.detail;
    if (d && typeof d === 'object' && !Array.isArray(d) && d.message) return d.message;
    if (Array.isArray(d) && d.length) return 'Please enter a Bay Area address, neighborhood or 5-digit ZIP code (like 94110 or 94607).';
    if (typeof d === 'string') return d;
    return 'Something went wrong (error ' + status + '). Please try again, or use \u201CNeed Human Help?\u201D.';
  }

  /* ---- quick-tap age buttons: 0-4 / 5-11 / 12-17 toggle into the (still typeable) ages box ---- */
  function ageTokens() {
    return agesInput.value.split(/[,;]+/).map(function (t) { return t.trim(); }).filter(Boolean);
  }
  function syncPicks() {
    var toks = ageTokens().map(function (t) { return t.replace(/[\u2013\u2014]/g, '-').replace(/\s+/g, ''); });
    agePicks.forEach(function (ch) {
      var on = toks.indexOf(ch.getAttribute('data-ages')) !== -1;
      ch.classList.toggle('on', on);
      ch.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  agePicks.forEach(function (ch) {
    ch.addEventListener('click', function () {
      var v = ch.getAttribute('data-ages');
      var toks = ageTokens();
      var i = toks.findIndex(function (t) { return t.replace(/[\u2013\u2014]/g, '-').replace(/\s+/g, '') === v; });
      if (i === -1) toks.push(v); else toks.splice(i, 1);
      agesInput.value = toks.join(', ');
      syncPicks();
    });
  });
  agesInput.addEventListener('input', syncPicks);

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var where = zipInput.value.trim();
    show(errBox, false);
    if (!where) {
      errBox.textContent = 'Please enter your Bay Area address, neighborhood or 5-digit ZIP code (like 94110 or 94607).';
      show(errBox, true); zipInput.focus(); return;
    }
    btn.disabled = true; btn.classList.add('opacity-60');
    show(loading, true); show(shell, false);
    // A bare ZIP keeps the original {zip_code} request; anything else is sent as free text for the server to resolve.
    var payload = /^\d{5}(-\d{4})?$/.test(where) ? { zip_code: where.slice(0, 5) } : { query: where };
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

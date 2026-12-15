/* "Need Human Help?" escalation flow + flag-a-listing dialog (window.HR.openFlag). */
(function () {
  'use strict';
  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function post(url, payload) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, body: b }; }); });
  }
  function errText(body) {
    var d = body && body.detail;
    if (Array.isArray(d) && d.length) return d.map(function (e) { return (e.loc ? e.loc[e.loc.length - 1] + ': ' : '') + e.msg; }).join('; ');
    return typeof d === 'string' ? d : 'Something went wrong. Please try again.';
  }
  var SLACK_HELP_URL = 'https://app.slack.com/t/forthekids-california/join/V8xMT2tqWff';

  // ---------- Talk to a person: Slack, not an email form ----------
  var root = document.getElementById('hr-root');
  if (root) {
    var intro = el('div', 'rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-900');
    intro.appendChild(el('p', 'font-semibold', 'We\u2019re here to help \uD83D\uDC9B'));
    intro.appendChild(el('p', 'mt-1 text-sm', 'Can\u2019t find a drive, live outside the Bay Area, or need a person to look with you? Message us on Slack and someone on the team will follow up.'));
    intro.appendChild(el('p', 'mt-2 text-sm font-medium', 'In an emergency call 911. For urgent food, shelter, or family help, dial 211.'));
    root.appendChild(intro);

    var card = el('div', 'mt-4 rounded-2xl bg-white p-4 text-center shadow-sm ring-1 ring-rose-100 sm:p-6');
    card.appendChild(el('h2', 'text-lg font-semibold text-rose-800', 'Talk to a person'));
    card.appendChild(el('p', 'mt-2 text-sm text-stone-600', 'We don\u2019t take these requests by email. Join the For the Kids Slack and send us a note there.'));
    var link = el('a', 'mt-4 inline-block w-full rounded-xl bg-rose-600 px-4 py-3 font-semibold text-white hover:bg-rose-700', 'Open Slack');
    link.href = SLACK_HELP_URL;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    card.appendChild(link);
    root.appendChild(card);
  }

  // ---------- Flag-a-listing dialog ----------
  var dlg = document.getElementById('flag-dialog');
  var current = null;
  function openFlag(card) {
    if (!dlg) return;
    current = card;
    document.getElementById('flag-listing-name').textContent = card.program_name + ' \u2013 ' + card.organization;
    var s = document.getElementById('flag-status'); s.classList.add('hidden'); s.textContent = '';
    document.getElementById('flag-details').value = '';
    document.getElementById('flag-submit').disabled = false;
    if (typeof dlg.showModal === 'function') dlg.showModal(); else dlg.setAttribute('open', '');
  }
  if (dlg) {
    document.getElementById('flag-cancel').addEventListener('click', function () { if (dlg.close) dlg.close(); else dlg.removeAttribute('open'); });
    document.getElementById('flag-form').addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (!current) return;
      var btn = document.getElementById('flag-submit'); btn.disabled = true;
      var payload = { program_name: current.program_name, reason: document.getElementById('flag-reason').value };
      if (current.organization) payload.organization = current.organization;
      if (current.zip_code) payload.zip_code = current.zip_code;
      if (current.direct_link) payload.direct_link = current.direct_link;
      var det = document.getElementById('flag-details').value.trim(); if (det) payload.details = det;
      var s = document.getElementById('flag-status');
      post('/api/hr/flags', payload).then(function (res) {
        s.classList.remove('hidden');
        s.textContent = res.ok ? (res.body.message || 'Thank you!') : errText(res.body);
        if (!res.ok) btn.disabled = false;
      }).catch(function () { s.classList.remove('hidden'); s.textContent = 'Could not send the flag right now.'; btn.disabled = false; });
    });
  }
  window.HR = { openFlag: openFlag };
})();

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
  var INPUT = 'mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-rose-500 focus:outline-none focus:ring-2 focus:ring-rose-200';

  // ---------- One-way notes. Families never see or join the team's channel. ----------
  var root = document.getElementById('hr-root');
  if (root) {
    var intro = el('div', 'rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-900');
    intro.appendChild(el('p', 'font-semibold', 'We\u2019re here to help \uD83D\uDC9B'));
    intro.appendChild(el('p', 'mt-1 text-sm', 'Write what you need and send it to Santa\u2019s helpers. A person on our team reads every note. You don\u2019t need an account.'));
    intro.appendChild(el('p', 'mt-2 text-sm font-medium', 'In an emergency call 911. For urgent food, shelter, or family help, dial 211.'));
    root.appendChild(intro);

    var form = el('form', 'mt-4 space-y-3 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-rose-100 sm:p-6');
    form.noValidate = true;
    function lab(text, control) { var l = el('label', 'block text-sm font-medium', text); l.appendChild(control); return l; }
    var category = el('select', INPUT);
    [['general', 'I have a question'], ['urgent_need', 'I have an urgent need'], ['out_of_area', 'I live outside the Bay Area'], ['listing_problem', 'A listing looks wrong']].forEach(function (o) {
      var opt = el('option', null, o[1]); opt.value = o[0]; category.appendChild(opt);
    });
    var message = el('textarea', INPUT); message.rows = 4; message.maxLength = 3000; message.placeholder = 'How can we help?';
    var name = el('input', INPUT); name.maxLength = 200; name.autocomplete = 'name';
    var contact = el('input', INPUT); contact.maxLength = 200; contact.placeholder = 'Phone number, if you want a call back';
    var zip = el('input', INPUT); zip.maxLength = 10; zip.inputMode = 'numeric'; zip.placeholder = 'e.g. 94110';
    var ages = el('input', INPUT); ages.maxLength = 60; ages.placeholder = 'e.g. 3, 7, 12';
    var urgent = el('input'); urgent.type = 'checkbox'; urgent.className = 'mr-2 h-5 w-5 align-middle accent-rose-600';
    var urgentLabel = el('label', 'flex items-center text-sm font-medium'); urgentLabel.appendChild(urgent); urgentLabel.appendChild(document.createTextNode('This is urgent'));

    form.appendChild(el('h2', 'text-lg font-semibold text-rose-800', 'Talk to a person'));
    form.appendChild(lab('What is this about?', category));
    form.appendChild(lab('Your message', message));
    var two = el('div', 'grid gap-3 sm:grid-cols-2');
    two.appendChild(lab('Your name (optional)', name));
    two.appendChild(lab('How can we reach you? (optional)', contact));
    two.appendChild(lab('ZIP code (optional)', zip));
    two.appendChild(lab('Kids\u2019 ages (optional)', ages));
    form.appendChild(two);
    form.appendChild(urgentLabel);
    var status = el('div', 'hidden rounded-lg p-3 text-sm'); status.setAttribute('role', 'status');
    form.appendChild(status);
    var submit = el('button', 'w-full rounded-xl bg-rose-600 px-4 py-3 font-semibold text-white hover:bg-rose-700', 'Send to Santa!');
    submit.type = 'submit';
    form.appendChild(submit);
    root.appendChild(form);

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var msg = message.value.trim();
      if (msg.length < 3) { status.className = 'rounded-lg bg-red-50 p-3 text-sm text-red-800'; status.textContent = 'Please tell us a little about what you need.'; return; }
      var payload = { category: category.value, message: msg, urgent: urgent.checked };
      if (name.value.trim()) payload.name = name.value.trim();
      if (contact.value.trim()) payload.contact = contact.value.trim();
      if (zip.value.trim()) payload.zip_code = zip.value.trim();
      if (ages.value.trim()) payload.kids_ages = ages.value.trim();
      submit.disabled = true;
      post('/api/hr/escalations', payload).then(function (res) {
        status.textContent = '';
        if (!res.ok) { status.className = 'rounded-lg bg-red-50 p-3 text-sm text-red-800'; status.textContent = errText(res.body); return; }
        status.className = 'rounded-lg bg-green-50 p-3 text-sm text-green-900';
        var posted = res.body && res.body.slack_posted;
        status.appendChild(el('p', 'font-semibold', posted
          ? 'Sent to Santa\u2019s helpers. A real person will read it and call you if you left a number.'
          : 'We saved your note, but the helpers aren\u2019t connected yet, so the team may not see it. If it\u2019s urgent, dial 211.'));
        var ul = el('ul', 'mt-2 list-disc space-y-1 pl-5');
        (res.body.guidance || []).forEach(function (g) { ul.appendChild(el('li', null, g)); });
        status.appendChild(ul);
        message.value = '';
      }).catch(function () {
        status.className = 'rounded-lg bg-red-50 p-3 text-sm text-red-800';
        status.textContent = 'We couldn\u2019t send that right now. If it\u2019s urgent, please dial 211.';
      }).then(function () { submit.disabled = false; });
    });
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

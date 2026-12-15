/* "Donate Toys": demo of an AI-assisted donor / nonprofit listing form (below the donor account + pledge section). */
(function () {
  'use strict';
  var panel = document.getElementById('panel-donate');
  if (panel && panel.dataset.comingSoon === 'true') return;
  var root = document.getElementById('donor-root');
  if (!root) return;

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  var INPUT = 'mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-rose-500 focus:outline-none focus:ring-2 focus:ring-rose-200';
  var fields = {};

  function labeled(key, label, opts) {
    opts = opts || {};
    var wrap = el('label', 'block text-sm font-medium ' + (opts.span ? 'sm:col-span-2' : ''));
    wrap.appendChild(document.createTextNode(label));
    var input = opts.textarea ? el('textarea', INPUT) : el('input', INPUT);
    if (opts.textarea) input.rows = 3;
    if (opts.placeholder) input.placeholder = opts.placeholder;
    input.maxLength = opts.max || 200;
    input.addEventListener('input', renderPreview);
    fields[key] = input;
    wrap.appendChild(input);
    return wrap;
  }

  // --- layout ---
  var banner = el('div', 'rounded-2xl border border-amber-300 bg-amber-100 p-4 text-amber-900');
  banner.appendChild(el('p', 'font-semibold', '\uD83C\uDF84 Preview: list a toy drive'));
  banner.appendChild(el('p', 'mt-1 text-sm', 'Organizing a toy drive or a larger donation? Nonprofits and donors can draft a listing here. This is a preview you can try: nothing is published, and saved entries are demo submissions.'));
  root.appendChild(banner);

  var form = el('form', 'mt-4 rounded-2xl bg-white p-4 shadow-sm ring-1 ring-rose-100 sm:p-6');
  form.noValidate = true;
  form.appendChild(el('h2', 'text-lg font-semibold text-rose-800', 'Describe your toy drive or donation'));
  form.appendChild(el('p', 'mt-1 text-sm text-stone-600', 'Write a few sentences in your own words, then let the AI helper fill in the form for you.'));
  var desc = el('textarea', INPUT + ' text-base');
  desc.rows = 4; desc.maxLength = 3000;
  desc.placeholder = 'e.g. We are Sunset Community Church. We are collecting new toys for kids 0-12 at 850 Judah St, 94122 from Dec 1-18. Contact toys@example.org';
  desc.setAttribute('aria-label', 'Describe your toy drive');
  form.appendChild(desc);
  var assistBtn = el('button', 'mt-3 w-full rounded-xl bg-amber-500 px-4 py-3 font-semibold text-white hover:bg-amber-600', '\u2728 Draft my listing with AI');
  assistBtn.type = 'button';
  form.appendChild(assistBtn);
  var notes = el('ul', 'mt-3 list-disc space-y-1 pl-5 text-sm text-stone-600 hidden');
  form.appendChild(notes);

  var grid = el('div', 'mt-4 grid gap-3 sm:grid-cols-2');
  var kind = el('select', INPUT);
  [['toy_drive_event', 'A toy drive or event'], ['toy_donation', 'A toy donation'], ['program_listing', 'An assistance program']].forEach(function (o) {
    var opt = el('option', null, o[1]); opt.value = o[0]; kind.appendChild(opt);
  });
  kind.addEventListener('change', renderPreview);
  var kindWrap = el('label', 'block text-sm font-medium sm:col-span-2', 'What are you listing?');
  kindWrap.appendChild(kind);
  grid.appendChild(kindWrap);
  grid.appendChild(labeled('program_name', 'Program / drive name'));
  grid.appendChild(labeled('organization', 'Organization'));
  grid.appendChild(labeled('zip_code', 'ZIP code', { placeholder: '94110', max: 10 }));
  grid.appendChild(labeled('address', 'Address', { max: 300 }));
  grid.appendChild(labeled('dates_or_deadline', 'Dates / deadline', { max: 300 }));
  grid.appendChild(labeled('direct_link', 'Website link', { placeholder: 'https://', max: 2000 }));
  grid.appendChild(labeled('contact_name', 'Contact name'));
  grid.appendChild(labeled('contact_email', 'Contact email'));
  grid.appendChild(labeled('description', 'Description', { textarea: true, span: true, max: 3000 }));
  form.appendChild(grid);

  var status = el('p', 'mt-3 hidden rounded-lg p-3 text-sm', '');
  status.setAttribute('role', 'status');
  form.appendChild(status);
  var saveBtn = el('button', 'mt-4 w-full rounded-xl bg-rose-600 px-4 py-3 font-semibold text-white hover:bg-rose-700', 'Save demo submission');
  saveBtn.type = 'submit';
  form.appendChild(saveBtn);
  root.appendChild(form);

  var previewWrap = el('section', 'mt-6');
  previewWrap.appendChild(el('h2', 'tier-title', 'Preview'));
  previewWrap.appendChild(el('p', 'tier-sub', 'This is how your listing could look to families.'));
  var preview = el('div', 'mt-3');
  previewWrap.appendChild(preview);
  root.appendChild(previewWrap);

  var savedWrap = el('section', 'mt-8');
  savedWrap.appendChild(el('h2', 'tier-title', 'Saved demo submissions'));
  var saved = el('div', 'mt-3');
  savedWrap.appendChild(saved);
  root.appendChild(savedWrap);

  // --- helpers ---
  function setStatus(msg, ok) {
    status.textContent = msg;
    status.className = 'mt-3 rounded-lg p-3 text-sm ' + (ok ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-800');
  }
  function values() {
    var v = { kind: kind.value };
    Object.keys(fields).forEach(function (k) { var s = fields[k].value.trim(); if (s) v[k] = s; });
    return v;
  }
  function previewCard(v) {
    var art = el('article', 'drive-card');
    art.appendChild(el('h3', null, v.program_name || 'Your program name'));
    art.appendChild(el('p', 'org', v.organization || 'Your organization'));
    var dl = el('dl');
    [['Address', v.address ? v.address + (v.zip_code ? ' ' + v.zip_code : '') : v.zip_code],
     ['Dates / deadline', v.dates_or_deadline], ['About', v.description], ['Contact', v.contact_name || v.contact_email]].forEach(function (p) {
      var d = el('div'); d.appendChild(el('dt', null, p[0]));
      var dd = el('dd', p[1] ? null : 'muted', p[1] || 'Not provided yet'); d.appendChild(dd); dl.appendChild(d);
    });
    art.appendChild(dl);
    if (v.direct_link && /^https?:\/\//i.test(v.direct_link)) {
      var a = el('a', 'btn-primary', 'Visit website'); a.href = v.direct_link; a.target = '_blank'; a.rel = 'noopener noreferrer';
      var act = el('div', 'drive-actions'); act.appendChild(a); art.appendChild(act);
    }
    return art;
  }
  function renderPreview() { preview.textContent = ''; preview.appendChild(previewCard(values())); }

  function errText(body) {
    var d = body && body.detail;
    if (Array.isArray(d) && d.length) return d.map(function (e) { return (e.loc ? e.loc[e.loc.length - 1] + ': ' : '') + e.msg; }).join('; ');
    return typeof d === 'string' ? d : 'Something went wrong. Please try again.';
  }
  function post(url, payload) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, body: b }; }); });
  }

  function loadSaved() {
    fetch('/api/donor/submissions?limit=10').then(function (r) { return r.json(); }).then(function (rows) {
      saved.textContent = '';
      if (!rows.length) { saved.appendChild(el('div', 'empty-tier', 'No demo submissions yet.')); return; }
      rows.forEach(function (row) {
        var c = previewCard(row);
        c.appendChild(el('p', 'mt-2 text-xs text-stone-500', 'Demo entry #' + row.id + ' \u00B7 ' + row.created_at + (row.in_sf_proper ? '' : ' \u00B7 outside SF proper')));
        saved.appendChild(c);
      });
    }).catch(function () { saved.textContent = 'Could not load saved submissions.'; });
  }

  assistBtn.addEventListener('click', function () {
    var text = desc.value.trim();
    if (text.length < 3) { setStatus('Tell us a little about your toy drive first.', false); return; }
    assistBtn.disabled = true; assistBtn.textContent = 'Drafting\u2026';
    post('/api/donor/assist', { description: text, zip_code: fields.zip_code.value.trim() || null }).then(function (res) {
      if (!res.ok) { setStatus(errText(res.body), false); return; }
      var d = res.body.draft || {};
      Object.keys(fields).forEach(function (k) { if (d[k]) fields[k].value = d[k]; });
      if (d.kind) kind.value = d.kind;
      notes.textContent = '';
      (res.body.notes || []).forEach(function (n) { notes.appendChild(el('li', null, n)); });
      notes.classList.toggle('hidden', !(res.body.notes || []).length);
      status.classList.add('hidden');
      renderPreview();
    }).catch(function () { setStatus('Could not reach the AI helper.', false); })
      .then(function () { assistBtn.disabled = false; assistBtn.textContent = '\u2728 Draft my listing with AI'; });
  });

  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var v = values();
    if (!v.program_name || !v.organization) { setStatus('Please add a program name and organization.', false); return; }
    saveBtn.disabled = true;
    post('/api/donor/submissions', v).then(function (res) {
      if (!res.ok) { setStatus(errText(res.body), false); return; }
      setStatus('Saved as a demo submission (#' + res.body.id + '). Thank you for helping local families!', true);
      loadSaved();
    }).catch(function () { setStatus('Could not save right now.', false); })
      .then(function () { saveBtn.disabled = false; });
  });

  renderPreview();
  loadSaved();
})();

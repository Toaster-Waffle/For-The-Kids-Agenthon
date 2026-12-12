/* Donate Toys: 1Password-ready donor account (create account / sign in) + toy pledges. */
(function () {
  'use strict';
  var root = document.getElementById('donor-account-root');
  if (!root) return;

  var INPUT = 'mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-rose-500 focus:outline-none focus:ring-2 focus:ring-rose-200';
  var CARD = 'rounded-2xl bg-white p-4 shadow-sm ring-1 ring-rose-100 sm:p-6';
  var options = null;

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function errText(body) {
    var d = body && body.detail;
    if (Array.isArray(d) && d.length) return d.map(function (e) { return (e.loc ? e.loc[e.loc.length - 1] + ': ' : '') + e.msg; }).join('; ');
    return typeof d === 'string' ? d : 'Something went wrong. Please try again.';
  }
  function api(method, url, payload) {
    var opts = { method: method, credentials: 'same-origin', headers: {} };
    if (payload) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(payload); }
    return fetch(url, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, status: r.status, body: b }; });
    });
  }
  function money(n) { return '$' + Number(n || 0).toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 }); }
  function labelFor(list, value) { for (var i = 0; i < list.length; i++) if (list[i].value === value) return list[i].label; return value; }

  // A real, standard form field (label[for] + id + name + autocomplete) so password managers recognise it.
  function field(o) {
    var wrap = el('div', o.span ? 'sm:col-span-2' : '');
    var lab = el('label', 'block text-sm font-medium', o.label); lab.htmlFor = o.id; wrap.appendChild(lab);
    var inp = el('input', INPUT);
    inp.id = o.id; inp.name = o.name; inp.type = o.type || 'text'; inp.required = true;
    inp.setAttribute('autocomplete', o.autocomplete);
    if (o.minlength) inp.minLength = o.minlength;
    inp.maxLength = o.max || 200;
    if (o.placeholder) inp.placeholder = o.placeholder;
    if (o.type === 'email') inp.inputMode = 'email';
    if (o.name === 'username') { inp.setAttribute('autocapitalize', 'none'); inp.spellcheck = false; }
    wrap.appendChild(inp);
    if (o.hint) wrap.appendChild(el('p', 'mt-1 text-xs text-stone-500', o.hint));
    return wrap;
  }
  function statusLine() {
    var p = el('p', 'mt-3 hidden rounded-lg p-3 text-sm'); p.setAttribute('role', 'status'); return p;
  }
  function setStatus(p, msg, ok) {
    p.textContent = msg;
    p.className = 'mt-3 rounded-lg p-3 text-sm ' + (ok ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-800');
  }
  function submitBtn(text, cls) { var b = el('button', cls || 'mt-4 w-full rounded-xl bg-rose-600 px-4 py-3 font-semibold text-white hover:bg-rose-700 focus:outline-none focus:ring-4 focus:ring-rose-200', text); b.type = 'submit'; return b; }

  // ---------- signed-out view ----------
  function renderSignedOut(message) {
    root.textContent = '';
    var intro = el('div', 'rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-900');
    intro.appendChild(el('p', 'font-semibold', '\uD83C\uDF81 Donate toys to San Francisco kids'));
    intro.appendChild(el('p', 'mt-1 text-sm', 'Create a donor account, then tell us which toys you would like to give, roughly what they are worth, and which ages you are hoping to reach.'));
    var op = el('p', 'mt-3 flex items-start gap-2 rounded-xl bg-white/70 p-3 text-sm text-stone-700');
    op.appendChild(el('span', 'text-lg', '\uD83D\uDD10'));
    var opText = el('span');
    opText.appendChild(el('strong', null, '1Password Ready \u2014 '));
    opText.appendChild(document.createTextNode('save your donor account in 1Password for one-click sign-in. Your browser or 1Password will offer to save it when you create your account.'));
    op.appendChild(opText);
    intro.appendChild(op);
    root.appendChild(intro);
    if (message) { var m = el('p', 'mt-3 rounded-lg bg-green-50 p-3 text-sm text-green-800', message); m.setAttribute('role', 'status'); root.appendChild(m); }

    // Create account
    var reg = el('form', 'mt-4 ' + CARD);
    reg.id = 'donor-register-form'; reg.method = 'post'; reg.action = '/api/donor/register';
    var regHead = el('div', 'flex flex-wrap items-center justify-between gap-2');
    regHead.appendChild(el('h2', 'text-lg font-semibold text-rose-800', 'Create your donor account'));
    var demoBtn = el('button', 'rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100', 'Fill demo credentials');
    demoBtn.type = 'button';
    demoBtn.addEventListener('click', function () {
      var n = Math.floor(100 + Math.random() * 900);
      reg.querySelector('#reg-full-name').value = 'Alex Rivera';
      reg.querySelector('#reg-email').value = 'alex.donor' + n + '@example.com';
      reg.querySelector('#reg-address').value = '742 Valencia St, San Francisco, CA 94110';
      reg.querySelector('#reg-username').value = 'sfdonor' + n;
      reg.querySelector('#reg-password').value = 'ToyDrive!2026#' + n;
      setStatus(regStatus, 'Demo credentials filled — click Create account to register and save them in 1Password.', true);
    });
    regHead.appendChild(demoBtn);
    reg.appendChild(regHead);
    var g = el('div', 'mt-3 grid gap-3 sm:grid-cols-2');
    g.appendChild(field({ id: 'reg-full-name', name: 'full_name', label: 'Full name', autocomplete: 'name' }));
    g.appendChild(field({ id: 'reg-email', name: 'email', label: 'Email', type: 'email', autocomplete: 'email' }));
    g.appendChild(field({ id: 'reg-address', name: 'address', label: 'Street address', autocomplete: 'street-address', max: 300, span: true, placeholder: 'e.g. 123 Market St, San Francisco, CA 94103' }));
    g.appendChild(field({ id: 'reg-username', name: 'username', label: 'Username', autocomplete: 'username', max: 40, hint: 'Letters, numbers and . _ - (3\u201340 characters).' }));
    g.appendChild(field({ id: 'reg-password', name: 'password', label: 'Password', type: 'password', autocomplete: 'new-password', minlength: 8, hint: 'At least 8 characters. Let 1Password generate a strong one.' }));
    reg.appendChild(g);
    var regStatus = statusLine(); reg.appendChild(regStatus);
    var regBtn = submitBtn('Create account'); reg.appendChild(regBtn);
    root.appendChild(reg);

    // Sign in (separate form so password managers can tell the two apart)
    var login = el('form', 'mt-4 ' + CARD);
    login.id = 'donor-login-form'; login.method = 'post'; login.action = '/api/donor/login';
    login.appendChild(el('h2', 'text-lg font-semibold text-rose-800', 'Already have an account? Sign in'));
    var lg = el('div', 'mt-3 grid gap-3 sm:grid-cols-2');
    lg.appendChild(field({ id: 'login-username', name: 'username', label: 'Username or email', autocomplete: 'username' }));
    lg.appendChild(field({ id: 'login-password', name: 'password', label: 'Password', type: 'password', autocomplete: 'current-password' }));
    login.appendChild(lg);
    var loginStatus = statusLine(); login.appendChild(loginStatus);
    var loginBtn = submitBtn('Sign in'); login.appendChild(loginBtn);
    root.appendChild(login);

    function wire(form, btn, statusEl, url, busyText, doneText) {
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        if (!form.checkValidity()) { form.reportValidity(); return; }
        var data = {};
        new FormData(form).forEach(function (v, k) { data[k] = v; });
        var label = btn.textContent;
        btn.disabled = true; btn.textContent = busyText;
        api('POST', url, data).then(function (res) {
          if (!res.ok) { setStatus(statusEl, errText(res.body), false); return; }
          // Hint browser / 1Password to store the credentials on SPA submit.
          try {
            if (window.PasswordCredential && navigator.credentials && data.username && data.password) {
              navigator.credentials.store(new window.PasswordCredential({
                id: String(data.username),
                password: String(data.password),
                name: String(data.full_name || data.username)
              })).catch(function () {});
            }
          } catch (_) {}
          // Give the password manager a beat to capture the submit before the form is replaced.
          setTimeout(function () { renderDashboard(res.body, null); }, 400);
          setStatus(statusEl, doneText, true);
        }).catch(function () { setStatus(statusEl, 'Could not reach the server.', false); })
          .then(function () { btn.disabled = false; btn.textContent = label; });
      });
    }
    wire(reg, regBtn, regStatus, '/api/donor/register', 'Creating\u2026', 'Account created \u2014 welcome!');
    wire(login, loginBtn, loginStatus, '/api/donor/login', 'Signing in\u2026', 'Signed in!');
  }

  // ---------- signed-in dashboard ----------
  function chipGroup(name, items, legendText) {
    var fs = el('fieldset', 'sm:col-span-2');
    fs.appendChild(el('legend', 'text-sm font-medium', legendText));
    var box = el('div', 'mt-2 flex flex-wrap gap-2');
    items.forEach(function (it, i) {
      var lab = el('label', 'cursor-pointer');
      var cb = el('input', 'peer sr-only'); cb.type = 'checkbox'; cb.name = name; cb.value = it.value; cb.id = 'pledge-' + name + '-' + i;
      var chip = el('span', 'inline-block select-none rounded-full border border-rose-200 bg-rose-50 px-3 py-1.5 text-sm text-rose-900 peer-checked:border-rose-600 peer-checked:bg-rose-600 peer-checked:text-white peer-focus-visible:ring-4 peer-focus-visible:ring-rose-200', it.label);
      lab.appendChild(cb); lab.appendChild(chip); box.appendChild(lab);
    });
    fs.appendChild(box);
    return fs;
  }

  function renderDashboard(session, message) {
    root.textContent = '';
    var donor = session.donor, stats = session.stats;

    var head = el('div', 'rounded-2xl border border-green-200 bg-green-50 p-4 text-green-900');
    var top = el('div', 'flex items-start justify-between gap-3');
    var who = el('div');
    who.appendChild(el('p', 'font-semibold', '\uD83C\uDF84 Thank you, ' + donor.full_name.split(' ')[0] + '!'));
    who.appendChild(el('p', 'mt-1 text-sm', 'You are signed in as a donor. Pledge toys below and we will help match them to SF kids.'));
    top.appendChild(who);
    var out = el('button', 'btn-ghost shrink-0', 'Sign out'); out.type = 'button'; out.id = 'donor-logout';
    out.addEventListener('click', function () {
      api('POST', '/api/donor/logout').then(function () { renderSignedOut('You are signed out. Use 1Password to sign back in anytime.'); });
    });
    top.appendChild(out);
    head.appendChild(top);
    root.appendChild(head);
    if (message) root.appendChild(el('p', 'mt-3 rounded-lg bg-green-50 p-3 text-sm text-green-800', message));

    // profile + stats
    var prof = el('section', 'mt-4 drive-card');
    prof.appendChild(el('h3', null, 'Your donor profile'));
    var dl = el('dl');
    [['Name', donor.full_name], ['Email', donor.email], ['Address', donor.address], ['Username', donor.username]].forEach(function (p) {
      var d = el('div'); d.appendChild(el('dt', null, p[0])); d.appendChild(el('dd', null, p[1])); dl.appendChild(d);
    });
    prof.appendChild(dl);
    var st = el('div', 'mt-3 flex flex-wrap gap-2');
    var statEls = {};
    [['count', 'Pledges'], ['value', 'Total pledged'], ['items', 'Items']].forEach(function (s) {
      var c = el('span', 'chip'); statEls[s[0]] = el('strong', null, '0'); c.appendChild(statEls[s[0]]); c.appendChild(document.createTextNode(' ' + s[1])); st.appendChild(c);
    });
    prof.appendChild(st);
    root.appendChild(prof);
    function showStats(s) {
      statEls.count.textContent = s.pledge_count; statEls.value.textContent = money(s.total_value); statEls.items.textContent = s.total_items;
    }
    showStats(stats);

    // pledge form
    var form = el('form', 'mt-4 ' + CARD);
    form.id = 'donor-pledge-form'; form.noValidate = true;
    form.appendChild(el('h2', 'text-lg font-semibold text-rose-800', 'Pledge toys'));
    form.appendChild(el('p', 'mt-1 text-sm text-stone-600', 'Pick the kinds of toys, their approximate worth, and who they are for.'));
    var g = el('div', 'mt-3 grid gap-3 sm:grid-cols-2');
    g.appendChild(chipGroup('toy_types', options.toy_types, 'What kinds of toys? (choose one or more)'));
    g.appendChild(chipGroup('age_groups', options.age_groups, 'Which age groups are they for? (choose one or more)'));
    function plain(id, label, input, extra) { var w = el('div'); var l = el('label', 'block text-sm font-medium', label); l.htmlFor = id; input.id = id; w.appendChild(l); w.appendChild(input); if (extra) w.appendChild(el('p', 'mt-1 text-xs text-stone-500', extra)); return w; }
    var value = el('input', INPUT); value.type = 'number'; value.name = 'estimated_value'; value.min = '1'; value.step = '0.01'; value.inputMode = 'decimal'; value.placeholder = 'e.g. 50';
    g.appendChild(plain('pledge-value', 'Estimated worth (USD)', value, 'A rough total is fine, e.g. 25, 50 or 100.'));
    var qty = el('input', INPUT); qty.type = 'number'; qty.name = 'quantity'; qty.min = '1'; qty.step = '1'; qty.placeholder = 'optional';
    g.appendChild(plain('pledge-qty', 'Number of toys (optional)', qty));
    var drop = el('select', INPUT); drop.name = 'dropoff_preference';
    [['either', 'Either works'], ['drop_off', 'I can drop off'], ['pickup', 'Please arrange pickup']].forEach(function (o) { var op = el('option', null, o[1]); op.value = o[0]; drop.appendChild(op); });
    g.appendChild(plain('pledge-drop', 'Drop-off preference', drop));
    var notes = el('textarea', INPUT); notes.rows = 3; notes.maxLength = 1000; notes.name = 'notes'; notes.placeholder = 'Anything else? e.g. new in box, brand names, handmade';
    var nw = plain('pledge-notes', 'Notes (optional)', notes); nw.className = 'sm:col-span-2';
    g.appendChild(nw);
    form.appendChild(g);
    var status = statusLine(); form.appendChild(status);
    var btn = submitBtn('Submit pledge'); form.appendChild(btn);
    root.appendChild(form);

    var listWrap = el('section', 'mt-6');
    listWrap.appendChild(el('h2', 'tier-title', 'Your pledges'));
    var list = el('div', 'mt-3'); listWrap.appendChild(list);
    root.appendChild(listWrap);

    function pledgeCard(p) {
      var art = el('article', 'drive-card');
      art.appendChild(el('h3', null, money(p.estimated_value) + ' of toys' + (p.quantity ? ' \u00B7 ' + p.quantity + ' item' + (p.quantity === 1 ? '' : 's') : '')));
      var dl = el('dl');
      [['Toy types', p.toy_types.map(function (v) { return labelFor(options.toy_types, v); }).join(', ')],
       ['For ages', p.age_groups.map(function (v) { return labelFor(options.age_groups, v); }).join(', ')],
       ['Drop-off', { either: 'Either works', drop_off: 'Donor can drop off', pickup: 'Pickup requested' }[p.dropoff_preference] || p.dropoff_preference],
       ['Notes', p.notes]].forEach(function (r) {
        var d = el('div'); d.appendChild(el('dt', null, r[0])); d.appendChild(el('dd', r[1] ? null : 'muted', r[1] || 'None')); dl.appendChild(d);
      });
      art.appendChild(dl);
      art.appendChild(el('p', 'mt-2 text-xs text-stone-500', 'Pledge #' + p.id + ' \u00B7 ' + p.status + ' \u00B7 ' + p.created_at));
      return art;
    }
    function loadPledges() {
      api('GET', '/api/donor/pledges').then(function (res) {
        if (res.status === 401) { renderSignedOut('Your session expired. Please sign in again.'); return; }
        list.textContent = '';
        var rows = Array.isArray(res.body) ? res.body : [];
        if (!rows.length) { list.appendChild(el('div', 'empty-tier', 'No pledges yet \u2014 your first one will show up here.')); return; }
        rows.forEach(function (p) { list.appendChild(pledgeCard(p)); });
      }).catch(function () { list.textContent = 'Could not load your pledges.'; });
    }
    function refreshStats() { api('GET', '/api/donor/me').then(function (r) { if (r.ok) showStats(r.body.stats); }); }

    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var types = Array.prototype.map.call(form.querySelectorAll('input[name=toy_types]:checked'), function (i) { return i.value; });
      var ages = Array.prototype.map.call(form.querySelectorAll('input[name=age_groups]:checked'), function (i) { return i.value; });
      var worth = parseFloat(value.value);
      if (!types.length) { setStatus(status, 'Please choose at least one type of toy.', false); return; }
      if (!ages.length) { setStatus(status, 'Please choose at least one age group.', false); return; }
      if (!(worth > 0)) { setStatus(status, 'Please enter an estimated worth greater than $0.', false); return; }
      var payload = { toy_types: types, age_groups: ages, estimated_value: worth, dropoff_preference: drop.value };
      if (qty.value) payload.quantity = parseInt(qty.value, 10);
      if (notes.value.trim()) payload.notes = notes.value.trim();
      btn.disabled = true; btn.textContent = 'Saving\u2026';
      api('POST', '/api/donor/pledges', payload).then(function (res) {
        if (res.status === 401) { renderSignedOut('Your session expired. Please sign in again.'); return; }
        if (!res.ok) { setStatus(status, errText(res.body), false); return; }
        setStatus(status, 'Pledge saved (#' + res.body.id + '). Thank you for helping local families!', true);
        form.querySelectorAll('input[type=checkbox]').forEach(function (c) { c.checked = false; });
        value.value = ''; qty.value = ''; notes.value = ''; drop.value = 'either';
        loadPledges(); refreshStats();
      }).catch(function () { setStatus(status, 'Could not save right now.', false); })
        .then(function () { btn.disabled = false; btn.textContent = 'Submit pledge'; });
    });
    loadPledges();
  }

  // ---------- boot ----------
  root.appendChild(el('p', 'text-sm text-stone-500', 'Loading\u2026'));
  api('GET', '/api/donor/options').then(function (o) {
    options = o.body;
    return api('GET', '/api/donor/me');
  }).then(function (res) {
    if (res.ok) renderDashboard(res.body, null); else renderSignedOut(null);
  }).catch(function () { root.textContent = 'Could not load the donor section.'; });
})();

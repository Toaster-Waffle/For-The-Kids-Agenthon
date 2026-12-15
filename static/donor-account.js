/* Donate Toys: single credentials card (Sign In / Create Account tabs, 1Password-ready) + stacked 1Password / Google / X buttons + toy pledges. */
(function () {
  'use strict';
  var panel = document.getElementById('panel-donate');
  if (panel && panel.dataset.comingSoon === 'true') return;
  var root = document.getElementById('donor-account-root');
  if (!root) return;

  var INPUT = 'mt-1 w-full rounded-xl border border-stone-300 px-3 py-2 focus:border-rose-500 focus:outline-none focus:ring-2 focus:ring-rose-200';
  var CARD = 'rounded-2xl bg-white p-4 shadow-sm ring-1 ring-rose-100 sm:p-6';
  var options = null;

  // The "Describe your toy drive..." listing preview (#donor-root, static/donor.js) is only shown to signed-in donors.
  function setDonorExtrasVisible(visible) {
    var extras = document.getElementById('donor-root');
    if (extras) extras.classList.toggle('hidden', !visible);
  }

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


  // ---------- quick sign-in: demo Google / Gmail, X and 1Password ----------
  var GOOGLE_SVG = '<svg viewBox="0 0 48 48" width="20" height="20" aria-hidden="true" focusable="false">' +
    '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>' +
    '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>' +
    '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>' +
    '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/></svg>';
  var X_SVG = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path fill="currentColor" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>';
  // 1Password-style mark: blue disc with a white keyhole.
  var OP_SVG = '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="11" fill="#0572EC"/>' +
    '<circle cx="12" cy="12" r="7.2" fill="none" stroke="#fff" stroke-width="1.6"/>' +
    '<circle cx="12" cy="10.4" r="2.1" fill="#fff"/><path d="M10.9 11.2h2.2l.8 5.3h-3.8z" fill="#fff"/></svg>';
  var DEMO_ADDR = '742 Valencia St, San Francisco, CA 94110';
  var PROVIDERS = {
    google: { label: 'Google / Gmail', button: 'Login/Signup with Google', svg: GOOGLE_SVG,
      btnCls: 'border-stone-300 bg-white text-stone-700 hover:bg-stone-50',
      panelCls: 'border-blue-200 bg-blue-50/40', goCls: 'bg-blue-600 text-white hover:bg-blue-700',
      fields: [
        { key: 'full_name', label: 'Full name', value: 'Alex Rivera', autocomplete: 'name' },
        { key: 'email', label: 'Gmail address', value: 'alex.rivera@gmail.com', autocomplete: 'email', type: 'email' },
        { key: 'address', label: 'Street address', value: DEMO_ADDR, autocomplete: 'street-address', span: true }
      ] },
    x: { label: 'X', button: 'Login/Signup with X', svg: X_SVG,
      btnCls: 'border-black bg-black text-white hover:bg-stone-800',
      panelCls: 'border-stone-300 bg-stone-50', goCls: 'bg-black text-white hover:bg-stone-800',
      fields: [
        { key: 'full_name', label: 'Full name', value: 'Alex Rivera', autocomplete: 'name' },
        { key: 'handle', label: 'X handle', value: '@sftoydonor', autocomplete: 'off' },
        { key: 'email', label: 'Email', value: 'alex.rivera@gmail.com', autocomplete: 'email', type: 'email' },
        { key: 'address', label: 'Street address', value: DEMO_ADDR, autocomplete: 'street-address', span: true }
      ] },
    '1password': { label: '1Password', button: 'Login/Signup with 1Password', svg: OP_SVG,
      btnCls: 'border-[#0572EC] bg-white text-[#0572EC] hover:bg-blue-50',
      panelCls: 'border-blue-300 bg-blue-50/40', goCls: 'bg-[#0572EC] text-white hover:bg-blue-700',
      submit: 'Continue with 1Password demo session',
      fields: [
        { key: 'full_name', label: 'Full name', value: 'Alex Rivera', autocomplete: 'name' },
        { key: 'email', label: 'Email', value: 'alex.rivera@gmail.com', autocomplete: 'email', type: 'email' },
        { key: 'address', label: 'Street address', value: DEMO_ADDR, autocomplete: 'street-address', span: true }
      ] }
  };
  var PROVIDER_BADGE = { password: '1Password / Password', google: 'Google / Gmail', x: 'X', '1password': '1Password' };

  function icon(svg, size) { var s = el('span', 'inline-flex shrink-0'); s.innerHTML = svg.replace(/width="\d+" height="\d+"/, 'width="' + size + '" height="' + size + '"'); return s; }

  function providerBadge(provider) {
    var p = provider || 'password';
    var b = el('span', 'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ' +
      (p === 'x' ? 'border-stone-800 bg-stone-900 text-white' : p === 'google' ? 'border-blue-200 bg-white text-blue-700' : p === '1password' ? 'border-blue-300 bg-white text-[#0572EC]' : 'border-rose-200 bg-white text-rose-700'));
    if (PROVIDERS[p]) b.appendChild(icon(PROVIDERS[p].svg, 12));
    else b.appendChild(el('span', null, '\uD83D\uDD10'));
    b.appendChild(el('span', null, PROVIDER_BADGE[p] || p));
    b.title = 'Signed in with ' + (PROVIDER_BADGE[p] || p);
    return b;
  }

  function quickSignIn() {
    // Stacked branded provider buttons live inside the credentials card (built in renderSignedOut).
    var wrap = el('div', 'mt-1'); wrap.id = 'donor-quick-signin';
    var divider = el('div', 'my-5 flex items-center gap-3 text-sm text-stone-400');
    divider.appendChild(el('span', 'h-px flex-1 bg-stone-200'));
    divider.appendChild(el('span', null, 'or'));
    divider.appendChild(el('span', 'h-px flex-1 bg-stone-200'));
    wrap.appendChild(divider);

    var stack = el('div', 'space-y-3');
    var panel = el('div', 'mt-3 hidden'); panel.id = 'donor-social-panel';
    var buttons = {};
    var BRAND = {
      '1password': 'bg-[#0572EC] hover:bg-[#0460C8]',
      google: 'bg-[#EA4335] hover:bg-[#D33426]',
      x: 'bg-black hover:bg-[#1F2937]'
    };
    var BADGE_SVG = {
      '1password': OP_SVG.replace('<circle cx="12" cy="12" r="11" fill="#0572EC"/>', '').replace(/stroke="#fff"/g, 'stroke="#0572EC"').replace(/fill="#fff"/g, 'fill="#0572EC"'),
      google: GOOGLE_SVG,
      x: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false" class="text-black"><path fill="currentColor" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>'
    };
    ['1password', 'google', 'x'].forEach(function (key) {
      var cfg = PROVIDERS[key];
      var b = el('button', 'relative flex w-full items-center justify-center gap-3 rounded-lg py-2.5 px-4 text-sm font-bold text-white shadow-sm transition focus:outline-none focus:ring-4 focus:ring-blue-200 ' + BRAND[key]);
      b.type = 'button'; b.id = 'donor-social-' + key; b.setAttribute('aria-expanded', 'false'); b.setAttribute('aria-controls', 'donor-social-panel');
      var badge = el('span', 'absolute left-3 inline-flex h-7 w-7 items-center justify-center rounded-full bg-white shadow-sm sm:left-4');
      badge.appendChild(icon(BADGE_SVG[key], key === 'x' ? 14 : 16));
      b.appendChild(badge);
      b.appendChild(el('span', 'pl-8 sm:pl-6', cfg.button));
      b.addEventListener('click', function () {
        var open = panel.dataset.provider === key && !panel.classList.contains('hidden');
        Object.keys(buttons).forEach(function (k) { buttons[k].setAttribute('aria-expanded', 'false'); });
        if (open) { panel.classList.add('hidden'); panel.dataset.provider = ''; panel.textContent = ''; return; }
        b.setAttribute('aria-expanded', 'true');
        renderPanel(key);
        if (key === '1password') onePasswordAssist(panel);
      });
      buttons[key] = b;
      stack.appendChild(b);
    });
    wrap.appendChild(stack);
    wrap.appendChild(panel);

    function renderPanel(key) {
      var cfg = PROVIDERS[key];
      panel.textContent = ''; panel.dataset.provider = key; panel.classList.remove('hidden');
      var box = el('form', 'rounded-xl border p-4 ' + cfg.panelCls);
      box.id = 'donor-social-form';
      var h = el('div', 'flex items-center gap-2');
      h.appendChild(icon(cfg.svg, 20));
      h.appendChild(el('h3', 'font-semibold text-stone-800', cfg.button));
      box.appendChild(h);
      if (key === '1password') {
        var hint = el('p', 'mt-2 rounded-lg border border-blue-200 bg-white p-2 text-xs text-stone-700', 'Click the 1Password icon in the username/password field to autofill your saved donor login, or continue below with a 1Password demo session.');
        hint.id = 'donor-1password-hint'; hint.setAttribute('role', 'status');
        box.appendChild(hint);
        var jump = el('button', 'mt-2 rounded-lg border border-[#0572EC] bg-white px-3 py-1.5 text-xs font-semibold text-[#0572EC] hover:bg-blue-50', 'Go to the Sign In form');
        jump.type = 'button';
        jump.addEventListener('click', function () { focusLogin(); });
        box.appendChild(jump);
      }
      box.appendChild(el('p', 'mt-2 rounded-lg bg-amber-50 p-2 text-xs text-amber-900', 'Demo OAuth sign-in (local MVP \u2014 ready for real OAuth keys via 1Password)'));
      box.appendChild(el('p', 'mt-2 text-xs text-stone-600', 'Check or edit the demo details below, then continue. Returning donors with the same email are signed back in.'));
      var g = el('div', 'mt-3 grid gap-3');
      cfg.fields.forEach(function (f) {
        var w = field({ id: 'social-' + key + '-' + f.key, name: f.key, label: f.label, type: f.type, autocomplete: f.autocomplete, max: f.key === 'address' ? 300 : 200 });
        var inp = w.querySelector('input'); inp.value = f.value;
        if (f.key === 'address') inp.minLength = 5;
        if (f.key === 'full_name') inp.minLength = 2;
        g.appendChild(w);
      });
      box.appendChild(g);
      var st = statusLine(); box.appendChild(st);
      var actions = el('div', 'mt-4 flex flex-wrap gap-2');
      var go = submitBtn(cfg.submit || cfg.button, 'flex-1 rounded-xl px-4 py-2.5 font-semibold focus:outline-none focus:ring-4 focus:ring-rose-200 ' + cfg.goCls);
      var cancel = el('button', 'rounded-xl border border-stone-300 bg-white px-4 py-2.5 font-semibold text-stone-700 hover:bg-stone-50', 'Cancel'); cancel.type = 'button';
      cancel.addEventListener('click', function () { panel.classList.add('hidden'); panel.dataset.provider = ''; panel.textContent = ''; buttons[key].setAttribute('aria-expanded', 'false'); buttons[key].focus(); });
      actions.appendChild(go); actions.appendChild(cancel);
      box.appendChild(actions);
      panel.appendChild(box);
      box.addEventListener('submit', function (ev) {
        ev.preventDefault();
        if (!box.checkValidity()) { box.reportValidity(); return; }
        var data = { provider: key };
        new FormData(box).forEach(function (v, k) { data[k] = v; });
        var label = go.textContent; go.disabled = true; go.textContent = 'Signing in\u2026';
        api('POST', '/api/donor/social-login', data).then(function (res) {
          if (!res.ok) { setStatus(st, errText(res.body), false); return; }
          setStatus(st, 'Signed in with ' + cfg.label + '!', true);
          renderDashboard(res.body, null);
        }).catch(function () { setStatus(st, 'Could not reach the server.', false); })
          .then(function () { go.disabled = false; go.textContent = label; });
      });
      if (key !== '1password') { var first = box.querySelector('input'); if (first) first.focus(); }
    }
    return wrap;
  }

  var activeAuthTab = 'login';
  function loginVisible() { var f = document.getElementById('donor-login-form'); return !!(f && !f.hidden); }

  function focusLogin() {
    if (!loginVisible()) return; // only focus the Sign In form when that tab is showing
    var u = document.getElementById('login-username');
    if (!u) return;
    u.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setTimeout(function () { u.focus({ preventScroll: true }); }, 350);
  }

  // Real 1Password browser-extension path: ask the browser's password manager for a saved login and
  // prefill the Sign In form; the donor then clicks "Sign In". Falls back silently to the demo panel.
  function onePasswordAssist(panel) {
    var prefilled = false;
    try {
      if (navigator.credentials && navigator.credentials.get && window.PasswordCredential) {
        navigator.credentials.get({ password: true, mediation: 'optional' }).then(function (cred) {
          if (!cred || cred.type !== 'password') return;
          var u = document.getElementById('login-username'), p = document.getElementById('login-password');
          if (u && p && cred.id) {
            u.value = cred.id; p.value = cred.password || ''; prefilled = true;
            var hint = document.getElementById('donor-1password-hint');
            if (hint) hint.textContent = 'Your saved login was filled into the Sign In form above \u2014 click Sign In to continue.';
            focusLogin();
          }
        }).catch(function () {});
      }
    } catch (_) {}
    setTimeout(function () { if (!prefilled) focusLogin(); }, 50);
  }

  // ---------- signed-out view: one centered credentials card ----------
  function renderSignedOut(message) {
    setDonorExtrasVisible(false);
    root.textContent = '';
    var intro = el('div', 'mx-auto max-w-md rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-900');
    intro.appendChild(el('p', 'font-semibold', '\uD83C\uDF81 Donate toys to San Francisco kids'));
    intro.appendChild(el('p', 'mt-1 text-sm', 'Sign in or create a donor account, then tell us which toys you would like to give, roughly what they are worth, and which ages you are hoping to reach.'));
    root.appendChild(intro);
    if (message) { var m = el('p', 'mx-auto mt-3 max-w-md rounded-lg bg-green-50 p-3 text-sm text-green-800', message); m.setAttribute('role', 'status'); root.appendChild(m); }

    var card = el('section', 'mx-auto mt-4 max-w-md rounded-2xl border border-stone-200 bg-white p-5 shadow-lg sm:p-6');
    card.id = 'donor-credentials-card';
    card.setAttribute('aria-label', 'Donor sign in or create account');

    // header: segmented tabs + 1Password Ready pill
    var head = el('div', 'flex items-start gap-2');
    var tabs = el('div', 'grid flex-1 grid-cols-2 rounded-xl bg-stone-100 p-1');
    tabs.setAttribute('role', 'tablist');
    function tabBtn(id, text, panelId) {
      var t = el('button', '', text); t.type = 'button'; t.id = id; t.setAttribute('role', 'tab'); t.setAttribute('aria-controls', panelId);
      return t;
    }
    var tabLogin = tabBtn('donor-tab-login', 'Sign In', 'donor-login-form');
    var tabReg = tabBtn('donor-tab-register', 'Create Account', 'donor-register-form');
    tabs.appendChild(tabLogin); tabs.appendChild(tabReg);
    head.appendChild(tabs);
    var pill = el('span', 'mt-1 inline-flex shrink-0 items-center gap-1 rounded-full border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-[#0572EC]', '');
    pill.appendChild(icon(OP_SVG, 12)); pill.appendChild(el('span', null, '1Password Ready'));
    pill.title = 'Save your donor login in 1Password for one-click sign-in.';
    head.appendChild(pill);
    card.appendChild(head);

    var PRIMARY = 'mt-4 w-full rounded-lg bg-rose-600 px-4 py-2.5 font-bold text-white shadow-sm hover:bg-rose-700 focus:outline-none focus:ring-4 focus:ring-rose-200';

    // Sign In form
    var login = el('form', 'mt-5 space-y-3');
    login.id = 'donor-login-form'; login.method = 'post'; login.action = '/api/donor/login';
    login.setAttribute('role', 'tabpanel'); login.setAttribute('aria-labelledby', 'donor-tab-login');
    login.appendChild(field({ id: 'login-username', name: 'username', label: 'Username or email Address *', autocomplete: 'username' }));
    login.appendChild(field({ id: 'login-password', name: 'password', label: 'Password *', type: 'password', autocomplete: 'current-password' }));
    var loginStatus = statusLine(); login.appendChild(loginStatus);
    var loginBtn = submitBtn('Sign In', PRIMARY); login.appendChild(loginBtn);
    var toReg = el('p', 'mt-3 text-center text-xs text-stone-500');
    toReg.appendChild(document.createTextNode('New donor? '));
    var toRegLink = el('button', 'font-semibold text-rose-700 hover:underline', 'Create an account'); toRegLink.type = 'button';
    toReg.appendChild(toRegLink);
    login.appendChild(toReg);
    card.appendChild(login);

    // Demo login (local MVP showcase): one click signs in as the seeded demo_donor account.
    var demoBox = el('div', 'mt-4 rounded-xl border border-dashed border-stone-300 bg-stone-50 p-3 text-center');
    demoBox.id = 'donor-demo-login-box';
    var demoLoginBtn = el('button', 'w-full rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm font-semibold text-stone-700 shadow-sm hover:bg-stone-100 focus:outline-none focus:ring-4 focus:ring-rose-200', '\u2728 Try Demo Login');
    demoLoginBtn.type = 'button'; demoLoginBtn.id = 'donor-demo-login';
    var demoCaption = el('p', 'mt-2 text-xs text-stone-500', 'Demo account: demo_donor / DemoToys2026!');
    demoCaption.id = 'donor-demo-caption';
    var demoStatus = statusLine();
    demoLoginBtn.addEventListener('click', function () {
      demoLoginBtn.disabled = true; var lbl = demoLoginBtn.textContent; demoLoginBtn.textContent = 'Signing in as demo donor\u2026';
      api('POST', '/api/donor/demo-login', {}).then(function (res) {
        if (!res.ok) { setStatus(demoStatus, errText(res.body), false); return; }
        renderDashboard(res.body, 'Signed in with the demo donor account.');
      }).catch(function () { setStatus(demoStatus, 'Could not reach the server.', false); })
        .then(function () { demoLoginBtn.disabled = false; demoLoginBtn.textContent = lbl; });
    });
    demoBox.appendChild(demoLoginBtn); demoBox.appendChild(demoCaption); demoBox.appendChild(demoStatus);
    login.appendChild(demoBox);

    // Create account (separate form so password managers can tell the two apart)
    var reg = el('form', 'mt-5 space-y-3');
    reg.id = 'donor-register-form'; reg.method = 'post'; reg.action = '/api/donor/register';
    reg.setAttribute('role', 'tabpanel'); reg.setAttribute('aria-labelledby', 'donor-tab-register');
    reg.appendChild(field({ id: 'reg-full-name', name: 'full_name', label: 'Full name *', autocomplete: 'name' }));
    reg.appendChild(field({ id: 'reg-email', name: 'email', label: 'Email *', type: 'email', autocomplete: 'email' }));
    reg.appendChild(field({ id: 'reg-address', name: 'address', label: 'Street address *', autocomplete: 'street-address', max: 300, placeholder: 'e.g. 123 Market St, San Francisco, CA 94103' }));
    reg.appendChild(field({ id: 'reg-username', name: 'username', label: 'Username *', autocomplete: 'username', max: 40, hint: 'Letters, numbers and . _ - (3\u201340 characters).' }));
    reg.appendChild(field({ id: 'reg-password', name: 'password', label: 'Password *', type: 'password', autocomplete: 'new-password', minlength: 8, hint: 'At least 8 characters. Let 1Password generate a strong one.' }));
    var regStatus = statusLine();
    var demoRow = el('div', 'flex justify-end');
    var demoBtn = el('button', 'rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-semibold text-rose-700 hover:bg-rose-100', 'Fill demo credentials');
    demoBtn.type = 'button'; demoBtn.id = 'donor-fill-demo';
    demoBtn.addEventListener('click', function () {
      var n = Math.floor(100 + Math.random() * 900);
      reg.querySelector('#reg-full-name').value = 'Alex Rivera';
      reg.querySelector('#reg-email').value = 'alex.donor' + n + '@example.com';
      reg.querySelector('#reg-address').value = '742 Valencia St, San Francisco, CA 94110';
      reg.querySelector('#reg-username').value = 'sfdonor' + n;
      reg.querySelector('#reg-password').value = 'ToyDrive!2026#' + n;
      setStatus(regStatus, 'Demo credentials filled \u2014 click Create Account to register and save them in 1Password.', true);
    });
    demoRow.appendChild(demoBtn);
    reg.appendChild(demoRow);
    reg.appendChild(regStatus);
    var regBtn = submitBtn('Create Account', PRIMARY); reg.appendChild(regBtn);
    var toLogin = el('p', 'mt-3 text-center text-xs text-stone-500');
    toLogin.appendChild(document.createTextNode('Already have an account? '));
    var toLoginLink = el('button', 'font-semibold text-rose-700 hover:underline', 'Sign In'); toLoginLink.type = 'button';
    toLogin.appendChild(toLoginLink);
    reg.appendChild(toLogin);
    card.appendChild(reg);

    // "or" divider + stacked 1Password / Google / X buttons + inline demo panel, same card
    card.appendChild(quickSignIn());
    root.appendChild(card);

    function showTab(which) {
      activeAuthTab = which === 'register' ? 'register' : 'login';
      var isLogin = activeAuthTab === 'login';
      login.hidden = !isLogin; reg.hidden = isLogin;
      var on = 'rounded-lg bg-white py-2 text-sm font-semibold text-stone-900 shadow-sm focus:outline-none focus:ring-2 focus:ring-rose-200';
      var off = 'rounded-lg py-2 text-sm font-medium text-stone-500 hover:text-stone-800 focus:outline-none focus:ring-2 focus:ring-rose-200';
      tabLogin.className = isLogin ? on : off; tabReg.className = isLogin ? off : on;
      tabLogin.setAttribute('aria-selected', String(isLogin)); tabReg.setAttribute('aria-selected', String(!isLogin));
    }
    window.__donorShowAuthTab = showTab;
    tabLogin.addEventListener('click', function () { showTab('login'); });
    tabReg.addEventListener('click', function () { showTab('register'); });
    toRegLink.addEventListener('click', function () { showTab('register'); var i = reg.querySelector('input'); if (i) i.focus(); });
    toLoginLink.addEventListener('click', function () { showTab('login'); var i = login.querySelector('input'); if (i) i.focus(); });
    showTab('login'); // Sign In is the default tab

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
    setDonorExtrasVisible(true);
    root.textContent = '';
    var donor = session.donor, stats = session.stats;

    var head = el('div', 'rounded-2xl border border-green-200 bg-green-50 p-4 text-green-900');
    var top = el('div', 'flex items-start justify-between gap-3');
    var who = el('div');
    who.appendChild(el('p', 'font-semibold', '\uD83C\uDF84 Thank you, ' + donor.full_name.split(' ')[0] + '!'));
    var idLine = el('p', 'mt-1 flex flex-wrap items-center gap-2 text-sm');
    idLine.appendChild(el('span', null, 'Signed in as'));
    idLine.appendChild(el('strong', null, donor.username));
    idLine.appendChild(providerBadge(donor.auth_provider));
    who.appendChild(idLine);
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

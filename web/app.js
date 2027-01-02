(function () {
  var $ = function (id) { return document.getElementById(id); };
  var root = document.documentElement;
  var f = $('f'), host = $('host'), go = $('go'), statusEl = $('status'), prog = $('prog'), results = $('results');
  var baseTitle = document.title, last = null, map = null, tiles = null, layer = null, markersByHop = {};
  var ISSUES = 'https://github.com/mhmtkcn/menzil/issues/new';
  var cmpWith = null, liveN = 0, routeSegs = [], pins = [];
  var SRC = { label: '', asn: '', city: '', you: '', cables: false }, traces = null, CONTACT = 'https://github.com/mhmtkcn/menzil/issues', fam = '';

  /* ---------- language ---------- */
  var STR = window.MENZIL_STRINGS, LANGS = ['en', 'tr', 'es', 'pt'];
  function pickLang() {
    var q = new URLSearchParams(location.search).get('lang'), saved = null;
    try { saved = localStorage.getItem('menzil-lang'); } catch (e) {}
    var want = [q, saved].concat(navigator.languages || [navigator.language || '']);
    for (var i = 0; i < want.length; i++) { var l = (want[i] || '').slice(0, 2).toLowerCase(); if (LANGS.indexOf(l) >= 0) return l; }
    return 'en';
  }
  var lang = pickLang();
  function t(key, vars, lng) {
    lng = lng || lang;
    if (vars && vars.n === 1 && (STR[lng] || STR.en)[key + '_one'] != null) key += '_one';
    var s = (STR[lng] && STR[lng][key] != null) ? STR[lng][key] : STR.en[key];
    if (s == null) return key;
    return s.replace(/\{(\w+)\}/g, function (_, k) { return vars && vars[k] != null ? vars[k] : ''; });
  }
  function applyLang() {
    root.lang = lang; $('lang').value = lang;
    document.querySelectorAll('[data-t]').forEach(function (el) { el.textContent = t(el.getAttribute('data-t')); });
    document.querySelectorAll('[data-t-html]').forEach(function (el) { el.innerHTML = t(el.getAttribute('data-t-html')); });
    document.querySelectorAll('[data-t-ph]').forEach(function (el) { el.placeholder = t(el.getAttribute('data-t-ph')); });
    document.querySelectorAll('[data-t-aria]').forEach(function (el) { el.setAttribute('aria-label', t(el.getAttribute('data-t-aria'))); });
    ['backFrame', 'nextFrame'].forEach(function (id) { $(id).title = $(id).getAttribute('aria-label'); });
    document.querySelectorAll('footer a.contact').forEach(function (a) { a.href = CONTACT; });
    $('cable-credit').innerHTML = SRC.cables ? t('cable_credit') : '';
    if (active) setGo(true); else if (statusMsg) { var counting = coolShown; setStatus(statusMsg.s, statusMsg.err, true); coolShown = counting; }
    baseTitle = t('home_title'); if (!last) document.title = baseTitle;
    document.querySelectorAll('.leaflet-control-zoom a').forEach(zoomName);
    var place = [SRC.city, SRC.asn].filter(Boolean).join(' · ') || t('this_server');
    $('live').textContent = t('live', { place: place });
    $('sub').innerHTML = t('sub', { from: SRC.city ? t('from_city', { city: esc(SRC.city) }) : t('from_server') });
    $('legend-start').textContent = SRC.city || t('start');
    if (matchMedia('(hover: none)').matches) document.querySelector('[data-t="hops_note"]').textContent = t('hops_note_touch');
    var pm = t('private_mode').split(' · '); document.querySelector('.privacy span').innerHTML = esc(pm[0]) + (pm[1] ? ' <small class="dim">· ' + esc(pm[1]) + '</small>' : '');
    showCount(traces);
    drawChips();
    if (last) render(last, true); else if (example && !results.hidden) drawExample(true);
  }
  $('lang').addEventListener('change', function () {
    lang = this.value; try { localStorage.setItem('menzil-lang', lang); } catch (e) {}
    var u = new URL(location.href); if (u.searchParams.has('lang')) { u.searchParams.delete('lang'); history.replaceState(history.state, '', u.pathname + u.search); }   // the visitor's pick wins over the link's
    applyLang();
  });

  /* ---------- traces run on this server, shown above the footer ---------- */
  function showCount(n, from) {
    if (n == null) return;
    var el = $('counter-text'), parts = t('traces_run', { n: '\u0000' }).split('\u0000');
    $('counter').style.visibility = 'visible';
    function put(v) { el.innerHTML = esc(parts[0]) + '<b>' + Math.round(v).toLocaleString(lang) + '</b>' + esc(parts[1] || ''); }
    if (from == null || matchMedia('(prefers-reduced-motion: reduce)').matches) return put(n);
    var t0 = performance.now(), dur = 1200;
    (function step(now) { var k = Math.min(1, (now - t0) / dur); put(from + (n - from) * (1 - Math.pow(1 - k, 3))); if (k < 1) requestAnimationFrame(step); })(t0);
  }

  /* ---------- helpers ---------- */
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function dec(v, n, lng) { return v.toLocaleString(lng || lang, { minimumFractionDigits: n, maximumFractionDigits: n, useGrouping: false }); }
  function ms(v, lng) { return v == null ? '' : dec(v, v < 10 ? 2 : 1, lng); }
  function isDark() { return (root.getAttribute('data-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark'; }
  var MKEY = { exchange: 'm_exchange', 'router name': 'm_router', measured: 'm_measured', estimated: 'm_estimated', registered: 'm_registered', server: 'm_start' };
  var EN_METHOD = { exchange: 'exchange', 'router name': 'router name', measured: 'measured', estimated: 'estimated', registered: 'registered', server: 'start' };
  function methodTag(g) { if (!g || !g.method) return ''; return '<span class="m m-' + g.method.split(' ')[0] + '" title="' + esc(detail(g)) + '">' + esc(MKEY[g.method] ? t(MKEY[g.method]) : g.method) + '</span>'; }
  function detail(g) { var m = /^near hop (\d+)$/.exec(g.detail || ''); return m ? t('near_hop', { n: m[1] }) : g.detail || ''; }
  function weak(g) { return g && (g.method === 'estimated' || g.method === 'registered'); }
  host.addEventListener('input', function () { if (host.hasAttribute('aria-invalid')) setStatus(''); });
  function say(s) { if ($('say').textContent !== s) $('say').textContent = s; }   // screen readers hear results and errors, not every tick
  var statusMsg = null, coolShown = false;
  function setStatus(msg, err, quiet) {   // msg can be a function, so the same message can be said again in another language
    var s = typeof msg === 'function' ? msg() : msg;
    statusMsg = { s: msg, err: err }; coolShown = false;
    statusEl.textContent = s; if (!quiet) say(s); statusEl.className = 'status' + (err ? ' err' : '');
    if (err === 'host') { host.setAttribute('aria-invalid', 'true'); host.setAttribute('aria-describedby', 'status'); } else { host.removeAttribute('aria-invalid'); host.removeAttribute('aria-describedby'); }
    $('f').classList.toggle('invalid', err === 'host'); note(s, err);
  }
  /* The status line is above the screen once a result is open, so runs started beside the result report there too. */
  var besideResult = false;
  function note(s, err) {
    $('runnote').hidden = !besideResult || !s; $('runnote').classList.toggle('err', !!err);
    if ($('runtext').textContent !== s) $('runtext').textContent = s;
    $('runstop').hidden = !active;
  }
  var loading = false;   // a saved trace or the example is on its way
  function runButtons(on) {   // during a limit's countdown only the buttons that would trace stay off
    document.querySelectorAll('.toolbar [data-act]').forEach(function (b) { b.disabled = on || (!!coolTimer && /^(again|dual)$/.test(b.getAttribute('data-act'))); });
    document.querySelectorAll('.chip, .traceme').forEach(function (b) { b.disabled = on || loading || !!active || !!coolTimer; });
    ['seeall', 'scrub', 'play'].forEach(function (id) { $(id).disabled = on; });
  }
  function toast(s) { var el = $('toast'); el.textContent = s; el.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(function () { el.classList.remove('on'); }, 1600); }
  function base() { return location.origin + location.pathname; }
  function hostUrl(target, fm) { return base() + '?host=' + encodeURIComponent(target) + (fm ? '&fam=' + fm : ''); }
  function shareUrl(d) { return d.private || d.stopped ? '' : d.example ? base() + '?example=1' : d.id ? base() + '?r=' + d.id : hostUrl(d.target, d.fam); }
  function utc(sec) { return new Date(sec * 1000).toISOString().replace('T', ' ').slice(0, 16) + ' UTC'; }
  function localTime(sec) { try { return new Date(sec * 1000).toLocaleString(lang, { dateStyle: 'medium', timeStyle: 'short' }); } catch (e) { return utc(sec); } }
  function age(sec) {   // "19 days ago", in the visitor's language
    var s = Math.max(0, Date.now() / 1000 - sec), u = s < 60 ? ['second', s, 0] : s < 3600 ? ['minute', s, 60] : s < 86400 ? ['hour', s, 3600] : s < 86400 * 60 ? ['day', s, 86400] : s < 86400 * 730 ? ['month', s, 2629800] : ['year', s, 31557600];
    try { return new Intl.RelativeTimeFormat(lang, { numeric: 'auto' }).format(u[2] ? -Math.round(u[1] / u[2]) : 0, u[0]); } catch (e) { return ''; }
  }
  function ago(s) { return s < 60 ? t('sec', { n: s }) : t('min', { n: Math.round(s / 60) }); }
  var km = MenzilMetrics.km;
  function copy(text, label) {
    function ok() { toast(label || t('copied')); }
    if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(text).then(ok, fallback); } else { fallback(); }
    function fallback() { var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.appendChild(ta); ta.select(); try { document.execCommand('copy'); ok(); } catch (e) { toast(t('copy_failed')); } ta.remove(); }
  }
  function why(n) {   // the server explains odd placements; say it in the visitor's language
    var w = n.why; if (!w) return n.note || '';
    var key = { registered: 'why_registered', measured: 'why_measured', 'router name': 'why_router', exchange: 'why_exchange' }[w.method];
    var was = key ? t(key, { label: w.label }) : '';
    if (w.kind === 'too_far') return t('too_far', { was: was, rtt: w.rtt });
    if (w.kind === 'timing') return was ? t('timing_was', { was: was, n: w.hop }) : t('timing', { n: w.hop });
    if (w.kind === 'unplaced') return t('unplaced', { n: w.hop });
    return n.note || '';
  }
  function short(x) { return x.length > 60 ? x.slice(0, 60) + '…' : x; }
  var HOST_ERRORS = /^(bad_host|no_resolve|not_public|no_family|wrong_family)$/;
  function told(say, code) { var e = new Error(say()); e.say = say; e.about = HOST_ERRORS.test(code || '') ? 'host' : true; return e; }   // already worded for the visitor
  function problem(e) { return e && e.say || function () { return t('e_unreachable'); }; }   // anything else is the browser's own text, in English
  function errText(j, fm, target) { return j && j.code && STR.en['e_' + j.code] ? t('e_' + j.code, { f: fm || '', t: short(target || '') }) : (j && j.error) || t('e_unexpected'); }

  /* ---------- theme ---------- */
  function setTiles() {
    if (!map) return;
    if (tiles) map.removeLayer(tiles);
    tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 12, crossOrigin: true, className: isDark() ? 'tiles-dark' : 'tiles-light', attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    }).addTo(map);
  }
  $('theme').addEventListener('click', function () {
    var next = isDark() ? 'light' : 'dark';
    root.setAttribute('data-theme', next); try { localStorage.setItem('mtr-theme', next); } catch (e) {}
    retheme();
  });
  function retheme() { setTiles(); if (map && (last || example)) drawMap(last || example, true); }
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () { if (!root.hasAttribute('data-theme')) retheme(); });   // until the visitor picks one, the page follows the system

  /* ---------- IP version ---------- */
  function setFam(v) {
    fam = v || '';
    document.querySelectorAll('#fam input').forEach(function (b) { b.checked = b.value === fam; });
  }
  $('fam').addEventListener('change', function (e) { fam = e.target.value; });

  /* ---------- example + recent chips ---------- */
  var EXAMPLES = [['google.com', 'ex_cdn'], ['8.8.8.8', 'ex_dns'], ['edgeuno.com', ''], ['uol.com.br', '🇧🇷'], ['www.gov.za', 'ex_far'], ['2001:4860:4860::8888', 'IPv6']];
  function examples() { return EXAMPLES.filter(function (x) { return x[1] !== 'IPv6' || !$('fam').hidden; }); }
  function recent() { try { return JSON.parse(localStorage.getItem('mtr-recent') || '[]'); } catch (e) { return []; } }
  function remember(s) { var r = recent().filter(function (x) { return x !== s; }); r.unshift(s); try { localStorage.setItem('mtr-recent', JSON.stringify(r.slice(0, 5))); } catch (e) {} drawChips(); }
  function chip(s, isRecent, tag) {
    var b = document.createElement('button'); b.type = 'button'; b.className = 'chip' + (isRecent ? ' recent' : ''); b.textContent = s;
    if (tag) { var g = document.createElement('span'); g.className = 'tag'; g.textContent = /^ex_/.test(tag) ? t(tag) : tag; b.appendChild(g); }
    b.addEventListener('click', function () { host.value = s; start(s, s.indexOf(':') >= 0 ? '' : null); }); return b;
  }
  function drawChips() {
    var c = $('chips'), r = recent();
    c.innerHTML = '';
    function label(key) { var s = document.createElement('span'); s.textContent = t(key); c.appendChild(s); }
    if (r.length) {
      label('recent'); r.forEach(function (s) { c.appendChild(chip(s, true)); });
      var x = document.createElement('button'); x.type = 'button'; x.className = 'chipclear'; x.textContent = t('clear_recent'); x.setAttribute('aria-label', t('clear_recent_aria'));
      x.addEventListener('click', function () { try { localStorage.removeItem('mtr-recent'); } catch (e) {} drawChips(); host.focus(); });
      c.appendChild(x);
    }
    label('try');
    examples().filter(function (x) { return r.indexOf(x[0]) < 0; }).slice(0, r.length ? 3 : 6).forEach(function (x) { c.appendChild(chip(x[0], false, x[1])); });
    drawMyIp(); runButtons(!!active || loading);
  }
  var infoDone = false;
  function drawMyIp() {   // "Your IP address 2800:1e0:… ⧉ · IPv6 · AS7195 EdgeUno · Miami, US   [Trace my IP]"
    var el = $('myip'), I = SRC.youInfo || {};
    if (!infoDone) return;   // keeps its place until the address is known, so nothing below it jumps
    el.classList.remove('wait'); el.hidden = !SRC.you; if (!SRC.you) return;
    var bits = ['IPv' + (I.fam || (SRC.you.indexOf(':') >= 0 ? 6 : 4)), I.as, I.place].filter(Boolean);
    el.innerHTML = '<span class="k">' + esc(t('my_ip')) + '</span><span class="ip">' + esc(SRC.you) +
      '<button class="cp" type="button" data-copy="' + esc(SRC.you) + '" title="' + esc(t('copy_addr')) + '" aria-label="' + esc(t('copy_addr')) + '"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg></button></span>' +
      '<span class="meta">' + bits.map(esc).join(' · ') + '</span>' +
      '<button class="traceme" type="button" title="' + esc(t('to_me_title', { ip: SRC.you })) + '">' + esc(t('trace_me')) + ' →</button><small>' + esc(t('private_me')) + '</small>';
  }
  $('myip').addEventListener('click', function (e) {
    var b = e.target.closest('button'); if (!b) return;
    if (b.classList.contains('cp')) copy(SRC.you, t('copied_x', { x: SRC.you }));
    else if (b.classList.contains('traceme')) start(SRC.you, '');
  });

  /* ---------- reading the route: big latency jumps, networks, changes since an earlier trace ---------- */
  function answered(d) { return d.hops.filter(function (h) { return h.ip && h.best != null; }); }
  function lastAnswered(d) { var a = d.hops.filter(function (h) { return h.ip; }); return a[a.length - 1] || {}; }
  function jumps(d) {   // {hop: {kind, ms, km, n}} where latency rises a lot and stays up
    var out = {}, A = answered(d);
    for (var i = 1; i < A.length; i++) {
      var h = A[i], p = A[i - 1], delta = h.best - p.best;
      if (delta < 20) continue;
      var rest = A.slice(i + 1).map(function (x) { return x.best; });
      if (rest.length && Math.min.apply(null, rest) < h.best - delta / 2) continue;   // only this router answers slowly
      var dist = p.geo && h.geo ? Math.round(km([p.geo.lat, p.geo.lon], [h.geo.lat, h.geo.lon])) : null;
      // long: an ocean or a continent · slow: far more delay than the distance needs · plain: places unknown or the same
      var kind = dist == null || dist < 100 ? 'plain' : dist >= 2500 ? 'long' : dist < delta * 25 ? 'slow' : null;
      if (kind) out[h.hop] = { kind: kind, ms: Math.round(delta), km: dist, n: p.hop };
    }
    return out;
  }
  function jumpText(j, lng) { return t('jump_' + j.kind, { ms: j.ms, n: j.n, km: j.km == null ? '' : j.km.toLocaleString(lng || lang) }, lng); }
  var CABLE_URL = 'https://www.submarinecablemap.com/submarine-cable/';
  var farCables = new WeakSet();   // guesses whose landing points are far from the places the trace shows
  function cableText(c, lng, html, split) {   // "Possibly via SAT-3 (Sesimbra, Portugal ↔ Melkbosstrand, South Africa) · Liquid ... is an owner · or WACS, ACE"
    var g = c.guesses[0], e = html ? esc : function (x) { return x; };
    var legs = (g.via || [g]).map(function (v) {
      var nm = html ? '<a href="' + esc(CABLE_URL + v.id) + '" target="_blank" rel="noopener">' + esc(v.name) + '</a>' : v.name;
      return nm + ' (' + e(v.from) + ' ↔ ' + e(v.to) + ')';
    }).join(' + ');
    var parts = [t('cable_via', { name: '\u0000' }, lng).split('\u0000').map(e).join(legs)];
    if (g.named) parts.push(e(t('cable_named', null, lng)));
    else if (g.owner) parts.push(e(t('cable_owner', { owner: g.owner }, lng)));
    if (c.guesses.length > 1) parts.push(e(t('cable_or', { names: c.guesses.slice(1).map(function (x) { return x.name; }).join(', ') }, lng)));
    if (c.land) parts.push(e(t('cable_land', null, lng)));
    if (farCables.has(c)) parts.push(e(t('cable_gap', null, lng)));
    return split ? [parts[0], parts.slice(1).join(' · ')] : parts.join(' · ');
  }
  function netPath(d) {   // networks and internet exchanges in the order the packets cross them: [{as} | {ix, city}]
    var out = [], all = [{ as: d.source.geo && d.source.geo.as }].concat(d.hops.map(function (h) { return h.ix ? { ix: h.ix.name, city: h.ix.city } : { as: h.as || h.asn }; }));
    all.forEach(function (x) {
      var p = out[out.length - 1], key = x.ix ? 'ix:' + x.ix : x.as && x.as.split(' ')[0];
      if ((x.ix || x.as) && (!p || (p.ix ? 'ix:' + p.ix : p.as.split(' ')[0]) !== key)) out.push(x);
    });
    return out;
  }
  function pathText(d) { return netPath(d).map(function (x) { return x.ix ? '[' + x.ix + ']' : x.as; }).join(' → ') || 'unknown'; }
  function asName(a) {   // "AS15169 Google LLC" -> "Google LLC", "GOOGLE - Google LLC" -> "Google LLC"
    var p = (a || '').replace(/^AS\d+\s*/, '').split(' - '); if (p.length > 1) p.shift();
    var n = p.join(' - ').slice(0, 48).replace(/\.+$/, '') || a;
    if (/[A-Z]{4}/.test(n) && n === n.toUpperCase()) n = n.replace(/[A-Z]{4,}/g, function (w) { return w[0] + w.slice(1).toLowerCase(); });
    return n;
  }
  function locationLabel(g) {
    if (!g.countryCode) return g.label;
    var flag = Journey.flag(g.countryCode);
    return g.label === g.countryCode ? flag : flag.split(' ')[0] + ' ' + g.label;
  }
  function place(g) { var p = g.label.split(', '); return p.length > 1 && p[0] !== p[p.length - 1] ? p[0] + ', ' + p[p.length - 1] : p[0]; }

  /* Traces saved before 2027 put a hop without a location beside the last known one, however late it answered. */
  function unguess(d) {
    if (!d) return;
    d.hops.forEach(function (h) {
      if (!h.geo || !h.why || h.why.kind !== 'timing' || h.why.method || h.best == null) return;
      var a = d.hops.filter(function (x) { return x.hop === h.why.hop; })[0];
      if (a && a.best != null && Math.abs(h.best - a.best) > 5) { h.geo = null; h.why = { kind: 'unplaced', hop: a.hop }; delete h.cable; }
    });
  }

  /* ---------- the route in a few plain sentences ---------- */
  function story(d, lng) {
    var A = answered(d), L = A[A.length - 1], T = function (k, v) { return t(k, v, lng); };
    if (!L) return [T(d.cut ? 'sum_cut_none' : d.stopped ? 'sum_stopped_none' : 'sum_silent')];
    var lead = [], path = [], detail = [];
    var src = d.source.geo, dstH = d.hops.filter(function (h) { return h.ip === d.ip; })[0], out = [];
    var from = src ? place(src) : location.host;
    var to = dstH && dstH.geo && place(dstH.geo), target = !lng && d.ip === SRC.you ? t('your_conn', { ip: d.target }) : d.target;   // exported reports are read by others
    if (d.stopped) lead.push(dstH ? T(d.cut ? 'sum_cut_end' : 'sum_stopped_end') : T(d.cut ? 'sum_cut' : 'sum_stopped', { from: from, n: L.hop, ms: ms(L.avg, lng) }));
    var unsure = dstH && to && weak(dstH.geo);
    if (unsure) lead.push(T('sum_route_nogeo', { from: from, target: target, ms: ms(dstH.avg, lng) }), T(dstH.geo.method === 'registered' ? 'dst_reg' : 'dst_est', { to: to }));
    else if (dstH) lead.push(to && to !== from ? T('sum_route', { from: from, to: to, target: target, ms: ms(dstH.avg, lng) }) : T('sum_route_nogeo', { from: from, target: target, ms: ms(dstH.avg, lng) }));
    else if (!d.stopped) lead.push(T(d.ip === SRC.you ? 'sum_unreached_me' : 'sum_unreached', { from: from, n: L.hop, where: !L.geo ? L.ip : weak(L.geo) ? T('probably', { x: place(L.geo) }) : place(L.geo), ms: ms(L.avg, lng), target: d.target }));
    if (dstH && !to && dstH.best != null) {
      var reach = dstH.best * 100 + 50;   // km, as on the server: light in fiber, there and back
      lead.push(T('dst_unknown') + (reach < 15000 ? ' ' + T('dst_reach', { km: Number(reach.toPrecision(2)).toLocaleString(lng || lang) }) : ''));
    }
    if (dstH && dstH.loss > 0) detail.push(T('dst_missed', { pct: Math.round(dstH.loss) }));
    else if (dstH && dstH.loss === 0 && d.hops.some(function (h) { return h.loss > 0; })) detail.push(T('mid_missed'));
    var P = netPath(d), N = P.filter(function (x) { return x.as; }), X = P.filter(function (x) { return x.ix; });
    if (N.length === 1) path.push(T('sum_nets_1', { a: asName(N[0].as) }));
    else if (N.length === 2) path.push(T('sum_nets_2', { a: asName(N[0].as), b: asName(N[1].as) }));
    else if (N.length > 2) path.push(T('sum_nets_n', { n: N.length, a: asName(N[0].as), b: asName(N[N.length - 1].as) }));
    if (X.length) path.push(T('sum_ix', { ix: X.map(function (x) { return x.ix; }).join(', ') }));
    var C = d.hops.filter(function (h) { return h.cable; }).map(function (h) { var g = h.cable.guesses[0]; return (g.via || [g]).map(function (v) { return v.name; }).join(' + '); })
      .filter(function (x, i, a) { return a.indexOf(x) === i; });
    if (C.length === 1) path.push(T('sum_sea', { cable: C[0] }));
    else if (C.length > 1) path.push(T('sum_sea_n', { cables: C.slice(0, -1).join(', ') + T('and') + C[C.length - 1] }));
    var efficiency = MenzilMetrics.efficiency(d);
    if (efficiency && efficiency.direct >= 50 && dstH.avg != null) {   // as in verdict(): nothing to say about a nearby destination
      detail.push(T(unsure ? 'direct_note_if' : 'direct_note', { to: to, km: Math.round(efficiency.direct).toLocaleString(lng || lang),
        floor: ms(efficiency.floor, lng) }));
    }
    if (d.route && d.route.rpki === 'invalid') lead.push(T('sum_rpki_bad'));
    out = lead.concat(path, detail); out.groups = [path, detail];
    return out;
  }
  /* One plain judgment: how close the destination latency is to light in fiber. */
  function verdict(d, lng) {
    var e = MenzilMetrics.efficiency(d); if (!e || e.extra == null || e.direct < 50) return null;
    var avg = e.floor + e.extra, x = avg / e.floor, unsure = weak(MenzilMetrics.destination(d).geo);
    function say(kind, text) { return { kind: kind, text: unsure ? t('v_est', { v: text }, lng) : text }; }
    if (e.extra <= 15 || x <= 1.6) return say('good', t('v_direct', null, lng));
    var ok = x <= 2.5;
    return say(ok ? 'ok' : 'slow', t(ok ? 'v_ok' : 'v_detour', { x: x < 10 ? dec(x, 1, lng) : Math.round(x) }, lng));
  }
  function comparison(d, o) {
    var c = MenzilMetrics.compare(d, o);
    if (!c) return null;
    function networks(x) { return netPath(x).map(function (a) { return a.ix || a.as.split(' ')[0]; }).join(' → '); }
    c.oldNets = networks(o); c.newNets = networks(d);
    return c;
  }

  function routeText(d) {   // "8.8.8.0/24 announced by AS15169 GOOGLE - Google LLC, RPKI valid"
    var r = d.route; if (!r) return '';
    return r.prefix + ' announced by AS' + r.asn + (r.holder ? ' ' + r.holder : '') + ', RPKI ' + (r.rpki === 'unknown' ? 'not found' : r.rpki + (r.reason ? ' (' + r.reason.replace('invalid_', 'wrong ') + ')' : ''));
  }

  /* ---------- text / markdown report (English, the common language of network tickets) ---------- */
  function rows(d) {
    return d.hops.map(function (h) {
      return { hop: String(h.hop), ip: h.ip || '???', name: h.name || '', loss: h.loss != null ? h.loss.toFixed(0) + '%' : '', avg: ms(h.avg, 'en'), best: ms(h.best, 'en'), worst: ms(h.worst, 'en'),
        asn: h.asn || '', loc: h.geo ? h.geo.label + ' (' + (EN_METHOD[h.geo.method] || h.geo.method) + ')' : (h.ip ? (h.public === false ? 'private address' : 'unknown') : 'no reply') };
    });
  }
  function textReport(d) {
    var summary = story(d, 'en'), R = rows(d), cols = [['hop', 'Hop', 1], ['ip', 'Address', 0], ['name', 'Host', 0], ['loss', 'Loss', 1], ['avg', 'Avg', 1], ['best', 'Best', 1], ['worst', 'Worst', 1], ['asn', 'ASN', 0], ['loc', 'Location', 0]];
    var w = cols.map(function (c) { return Math.max(c[1].length, Math.max.apply(null, R.map(function (r) { return r[c[0]].length; }).concat([0]))); });
    function line(get) { return cols.map(function (c, i) { var v = get(c); return c[2] ? (' '.repeat(w[i]) + v).slice(-w[i]) : (v + ' '.repeat(w[i])).slice(0, w[i]); }).join('  ').replace(/\s+$/, ''); }
    var src = d.source.geo ? d.source.geo.label : location.host;
    return ['Menzil traceroute to ' + d.target + (d.target !== d.ip ? ' (' + d.ip + ')' : ''),
      'From ' + (d.source.ip || location.host) + ', ' + src + ' · ' + d.when + ' · ' + (d.stopped ? 'stopped early, may be incomplete' : d.cycles + ' probes per hop') + ' · times in ms',
      shareUrl(d) || (d.private ? 'Private trace' : 'Not saved'), 'Networks: ' + pathText(d)].concat(routeText(d) ? ['Destination: ' + routeText(d)] : []).concat(summary.length ? ['Summary: ' + summary.join(' ')] : []).concat(['',
      line(function (c) { return c[1]; })]).concat(R.map(function (r) { return line(function (c) { return r[c[0]]; }); })).concat(notes(d)).join('\n');
  }
  function notes(d) {   // English, like the rest of the report
    var J = jumps(d), out = [], c = comparison(d, cmpWith);
    out.push('  Estimated country sequence: ' + routeLabel(d) + ' (unknown hops marked ?)');
    d.hops.forEach(function (h) {
      if (J[h.hop]) out.push('  hop ' + h.hop + ': ' + jumpText(J[h.hop], 'en'));
      if (h.cable) out.push('  hop ' + h.cable.from + ' -> ' + h.hop + ': ' + cableText(h.cable, 'en') + ' (a guess from TeleGeography data)');
    });
    if (c) out.push('  compared with ' + (shareUrl(c.old) || 'previous trace') + ': ' +
      t(c.state, { n: c.at }, 'en') + ', destination RTT ' + (ms(c.oldMs, 'en') || 'N/A') + ' -> ' + (ms(c.newMs, 'en') || 'N/A') + ' ms');
    return out.length ? ['', 'Notes:'].concat(out) : [];
  }
  function mdNotes(N) { return N.length ? ['', '**Notes:**'].concat(N.slice(2).map(function (x) { return '- ' + x.trim(); })) : []; }
  function mdReport(d) {
    var summary = story(d, 'en'), R = rows(d);
    return ['**Traceroute to `' + d.target + '`**' + (d.target !== d.ip ? ' (`' + d.ip + '`)' : '') + ' from ' + (d.source.geo ? d.source.geo.label : location.host) + (SRC.asn ? ', ' + SRC.asn : '') + ' · ' + d.when + (d.private ? ' · Private trace' : shareUrl(d) ? ' · [open map](' + shareUrl(d) + ')' : ' · stopped early'), '',
      '| # | Address | Host | Loss | Avg ms | Best / worst | ASN | Location |', '|--:|---|---|--:|--:|--:|---|---|']
      .concat(R.map(function (r) { return '| ' + [r.hop, '`' + r.ip + '`', r.name ? '`' + r.name + '`' : '', r.loss, r.avg, r.best ? r.best + ' / ' + r.worst : '', r.asn, r.loc].join(' | ') + ' |'; }))
      .concat(['', '**Networks:** ' + pathText(d)]).concat(routeText(d) ? ['', '**Destination:** ' + routeText(d)] : [])
      .concat(summary.length ? ['', '**Summary:** ' + summary.join(' ')] : []).concat(mdNotes(notes(d))).join('\n');
  }

  /* ---------- toolbar ---------- */
  var okToExport = null;
  document.querySelector('.toolbar').addEventListener('click', function (e) {
    var b = e.target.closest('button[data-act]'); if (!b || !last) return;
    var a = b.getAttribute('data-act');
    if ($('export').contains(b)) { $('export').querySelector('summary').focus({ preventScroll: true }); $('export').open = false; }   // the chosen item is about to disappear
    if (a === 'preview') { $('report').open = true; $('report').querySelector('summary').focus({ preventScroll: true }); $('report').scrollIntoView({ block: 'start' }); return; }
    if (last.private && okToExport !== last && a !== 'again' && a !== 'dual') {   // ask once per private trace
      if (!window.confirm(t('export_warning'))) return;
      okToExport = last;
    }
    if (a === 'text') copy(textReport(last), t('t_text'));
    else if (a === 'md') copy(mdReport(last), t('t_md'));
    else if (a === 'link') copy(shareUrl(last) + (last.id && cmpWith && cmpWith.id && comparison(last, cmpWith) ? '&vs=' + cmpWith.id : ''), t('t_link'));   // the comparison on screen goes with it
    else if (a === 'json') copy(JSON.stringify(last, null, 2), t('t_json'));
    else if (a === 'again') start(last.target, last.ip.includes(':') ? '6' : '4', last);
    else if (a === 'dual') start(last.target, last.ip.includes(':') ? '4' : '6', last);
    else if (a === 'image') saveImage();
    else if (a === 'download') {
      var blob = new Blob([textReport(last) + '\n'], { type: 'text/plain' }), u = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = u; link.download = 'traceroute-' + last.target.replace(/[^a-z0-9.-]/gi, '_') + '.txt'; document.body.appendChild(link); link.click(); link.remove();
      setTimeout(function () { URL.revokeObjectURL(u); }, 1000);
    }
  });

  document.addEventListener('click', function (e) { if ($('export').open && !e.target.closest('#export')) $('export').open = false; });
  $('export').addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && this.open) { this.open = false; this.querySelector('summary').focus(); }
    var items = [].slice.call(this.querySelectorAll('.menuitem')), i = items.indexOf(document.activeElement);
    if (this.open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); items[(i + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length].focus(); }
    if (this.open && (e.key === 'Home' || e.key === 'End')) { e.preventDefault(); items[e.key === 'Home' ? 0 : items.length - 1].focus(); }
  });
  $('export').querySelector('summary').addEventListener('click', function (e) { if (this.getAttribute('aria-disabled') === 'true') e.preventDefault(); });
  $('export').addEventListener('focusout', function (e) { if (e.relatedTarget && !this.contains(e.relatedTarget)) this.open = false; });
  $('export').addEventListener('toggle', function () { if (this.open) this.querySelector('.menuitem').focus(); });

  /* ---------- map ---------- */
  function calm() { return matchMedia('(prefers-reduced-motion: reduce)').matches; }
  function zoomName(a) { var s = t(a.classList.contains('leaflet-control-zoom-in') ? 'zoom_in' : 'zoom_out'); a.title = s; a.setAttribute('aria-label', s); }
  function ensureMap() {
    if (map) return;
    map = L.map('map', { worldCopyJump: true, zoomControl: true, attributionControl: true, zoomSnap: 0.25, zoomAnimation: !calm(), fadeAnimation: !calm(),
      scrollWheelZoom: false, dragging: !matchMedia('(pointer: coarse)').matches }).setView([15, -60], 2);
    map.on('popupopen', function (e) { var x = e.popup.getElement().querySelector('.leaflet-popup-close-button'); if (x) x.setAttribute('aria-label', t('close_popup')); });
    map.on('dragstart zoomstart', function () { if (!fitting) offRoute(); });
    map.on('autopanstart', function () { if (!fitting) map.once('moveend', function () { if (cutOff()) offRoute(); }); });   // making room for a popup can push pins out
    /* The map must not trap the page: a plain wheel or one finger scrolls past it, Ctrl/⌘ + wheel or two fingers move the map. */
    $('map').addEventListener('wheel', function (e) {
      if (e.ctrlKey || e.metaKey) { map.scrollWheelZoom.enable(); return; }
      map.scrollWheelZoom.disable();
      if (!e.target.closest('.leaflet-popup')) mapHint(t('zoom_hint', { key: /Mac/.test(navigator.platform) ? '⌘' : 'Ctrl' }));
    }, { capture: true, passive: true });
    $('map').addEventListener('touchmove', function (e) { if (e.touches.length === 1 && !map.dragging.enabled() && !e.target.closest('.leaflet-popup')) mapHint(t('touch_hint')); }, { passive: true });
    $('map').addEventListener('keydown', function (e) { if (/^Arrow/.test(e.key) && e.target === this) offRoute(); });
    map.on('zoomend', function () { if (pinGroups) drawPins(); });   // pins that overlapped may now have room, or the reverse
    document.querySelectorAll('.leaflet-control-zoom a').forEach(zoomName);
    setTiles(); layer = L.layerGroup().addTo(map);
  }
  function arc(a, b) {   // gentle curve between two points, so overlapping legs stay readable
    var pts = [], dx = b[1] - a[1], dy = b[0] - a[0], d = Math.sqrt(dx * dx + dy * dy), bend = Math.min(d * 0.18, 12);
    var cx = (a[1] + b[1]) / 2 - dy / (d || 1) * bend, cy = (a[0] + b[0]) / 2 + dx / (d || 1) * bend;
    for (var s = 0; s <= 1.0001; s += 0.05) pts.push([(1 - s) * (1 - s) * a[0] + 2 * (1 - s) * s * cy + s * s * b[0], (1 - s) * (1 - s) * a[1] + 2 * (1 - s) * s * cx + s * s * b[1]]);
    return pts;
  }
  function mapHint(s) { var el = $('maphint'); el.textContent = s; el.classList.add('on'); clearTimeout(mapHint.t); mapHint.t = setTimeout(function () { el.classList.remove('on'); }, 1200); }
  var fitting = false;
  function settle(move) { fitting = true; try { move(); } finally { fitting = false; } $('whole').hidden = true; }   // the page, not the visitor, is moving the map: at once, so no later event looks like the visitor's
  function fitPoints(pts) { if (pts.length > 1) fitRoute(L.latLngBounds(pts)); else if (pts.length) settle(function () { map.setView(pts[0], 5, { animate: false }); }); }
  function cutOff() {
    var size = map.getSize();
    return !!pinGroups && pinGroups.list.some(function (g) { var p = map.latLngToContainerPoint([g.lat, g.lon]); return p.x < 14 || p.y < 14 || p.x > size.x - 14 || p.y > size.y - 14; });
  }
  function offRoute() { $('whole').hidden = !!last && last.type === 'start'; }   // the view has left the route: offer the way back
  function fitRoute(bounds) {   // as close as the pins and the legend allow, and never so far out that the world repeats
    var size = map.getSize(), side = Math.min(70, size.x * .12), foot = size.x < 600 ? 95 : 65;   // the legend wraps on phones
    settle(function () {
      map.setMinZoom(0);
      var fit = map.getBoundsZoom(bounds, false, L.point(side + (size.x < 600 ? 78 : side), 45 + foot));
      map.fitBounds(bounds, { paddingTopLeft: [size.x < 600 ? 78 : side, 45], paddingBottomRight: [side, foot], maxZoom: 6, animate: false });
      map.setMinZoom(Math.min(fit, Math.ceil(Math.log2(size.x / 256) * 4) / 4));   // last: raising it first would start a zoom of its own
    });
  }

  /* ---------- pins: places too close to tell apart at this zoom share one pin ---------- */
  var pinGroups = null, openHop = null;
  /* One hop can be picked, from its row or its pin. The row and the popup line stay marked until the popup closes. */
  var picked = null, marked = [], redrawing = false;
  function markHops(hops) {
    marked = hops;
    document.querySelectorAll('#tbody tr, .leaflet-popup [data-hop]').forEach(function (el) {
      var on = hops.indexOf(Number(el.getAttribute('data-hop'))) >= 0;
      el.classList.toggle('picked', on); if (on) el.setAttribute('aria-current', 'true'); else el.removeAttribute('aria-current');
    });
  }
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape' || openHop == null || $('export').open) return;
    var inMap = $('map').contains(document.activeElement), pin = markersByHop[openHop], row = picked != null && hopButton(picked);
    map.closePopup(); if (!inMap) return;
    if (!row) { if (pin) pin.getElement().focus({ preventScroll: true }); return; }   // back to whatever opened the popup
    row.focus({ preventScroll: true });
    var at = row.getBoundingClientRect(); if (at.top < 0 || at.bottom > innerHeight) scrollTo(row, 'center');
  });
  $('whole').addEventListener('click', function () { $('map').focus({ preventScroll: true }); this.hidden = true; map.closePopup(); fitPoints(drawMap.pts || []); });
  function hopButton(hop) { return document.querySelector('#tbody tr[data-hop="' + hop + '"] button.hopnum'); }
  function hopOf(n) { return n.src ? 0 : n.hop; }
  function pinLabel(items) {   // S · 1, 3 · 4, 9–12: a dash only for hops in an unbroken row
    var out = [], i = 0;
    while (i < items.length) {
      var j = i; while (!items[i].src && j + 1 < items.length && items[j + 1].hop === items[j].hop + 1) j++;
      if (j - i > 1) out.push(items[i].hop + '–' + items[j].hop);
      else for (var k = i; k <= j; k++) out.push(items[k].src ? 'S' : items[k].hop);
      i = j + 1;
    }
    return out.join(' · ');
  }
  function clusterPins() {
    var C = pinGroups.list.map(function (g) { return { places: [g], items: g.items, at: [g.lat, g.lon] }; });
    function measure(c) { c.text = pinLabel(c.items); c.p = map.latLngToLayerPoint(c.at); c.w = Math.max(28, c.text.length * 7 + 20); }
    function ends(c) { return c.items.some(function (n) { return n.src; }) ? 2 : c.items.some(function (n) { return n.ip === pinGroups.target; }) ? 1 : 0; }
    C.forEach(measure);
    for (var i = 0; i < C.length; i++) for (var j = i + 1; j < C.length; j++) {
      var a = C[i], b = C[j];
      if (Math.abs(a.p.x - b.p.x) > (a.w + b.w) * .42 || Math.abs(a.p.y - b.p.y) > 24) continue;
      var keep = ends(b) > ends(a) ? b : a;
      C[i] = { places: a.places.concat(b.places), at: keep.at,
        items: a.items.concat(b.items).sort(function (x, y) { return hopOf(x) - hopOf(y); }) };
      measure(C[i]); C.splice(j, 1); i = -1; break;
    }
    return C.sort(function (a, b) { return ends(a) - ends(b); });
  }
  function drawPins() {
    var reopen = openHop; redrawing = true; openHop = null;
    Object.keys(markersByHop).forEach(function (h) { layer.removeLayer(markersByHop[h]); });
    markersByHop = {}; pins = [];
    clusterPins().forEach(function (c) {
      var isSrc = c.items.some(function (n) { return n.src; }), isDst = c.items.some(function (n) { return n.ip === pinGroups.target; });
      var kind = isSrc && isDst ? (c.items.some(function (n) { return n.ip === pinGroups.target && weak(n.geo); }) ? 'both weak' : 'both') : isSrc ? 'src' : isDst ? (c.items.some(function (n) { return n.ip === pinGroups.target && weak(n.geo); }) ? 'dst weak' : 'dst') : c.items.every(function (n) { return weak(n.geo); }) ? 'weak' : c.items.some(function (n) { return weak(n.geo); }) ? 'mix' : 'hop';
      var icon = L.divIcon({ className: '', html: '<div class="pin' + (kind === 'hop' ? '' : ' ' + kind) + '">' + esc(c.text) + '</div>', iconSize: [0, 0] });
      var named = [];   // one heading per place name, even when its hops sit at slightly different points
      c.places.forEach(function (g) {
        var label = locationLabel(g.items[0].geo), same = named.filter(function (x) { return x.label === label; })[0];
        if (same) same.items = same.items.concat(g.items).sort(function (x, y) { return hopOf(x) - hopOf(y); }); else named.push({ label: label, items: g.items });
      });
      var html = named.map(function (g) {
        return '<b>' + esc(g.label) + '</b><br>' + g.items.map(function (n) {
          return '<span data-hop="' + hopOf(n) + '">' + esc(n.src ? t('p_start') : t('p_hop', { n: n.hop })) + ' · <code>' + esc(n.ip) + '</code>' + (n.avg != null ? ' · ' + ms(n.avg) + ' ms' : '') + ' ' + methodTag(n.geo) + (n.name ? '<br><small class="dim">' + esc(n.name) + '</small>' : '') + '</span>';
        }).join('<br>');
      }).join('<hr>') + '<button type="button" class="totable">' + esc(t('in_table')) + '</button>';
      pins.push({ at: c.at, text: c.text, kind: kind });
      var name = named.map(function (g) {
        return g.items.map(function (n) { return n.src ? t('p_start') : t('p_hop', { n: n.hop }); }).join(', ') + ' · ' + g.label.replace(/[\u{1F1E6}-\u{1F1FF}]/gu, '').trim();
      }).join('; ');
      var m = L.marker(c.at, { icon: icon, riseOnHover: true, title: name, zIndexOffset: isSrc || isDst ? 1000 : 0 }).bindPopup(html, { maxWidth: Math.min(360, map.getSize().x - 70), maxHeight: 260, autoPanPaddingTopLeft: matchMedia('(max-width: 640px)').matches ? [5, 5] : [56, 52] }).addTo(layer);   // clear of the zoom buttons and "Whole route"
      m.on('popupopen', function () {
        var all = c.items.map(hopOf); openHop = all[0]; markHops(all.indexOf(picked) >= 0 ? [picked] : all);
        var go = m.getPopup().getElement().querySelector('.totable');
        go.onclick = function () { var b = hopButton(marked.length ? marked[0] : all[0]); if (!b) return; scrollTo(b, 'center'); b.focus({ preventScroll: true }); };
      }).on('popupclose', function () {
        if (redrawing) return;
        var box = m.getPopup().getElement(); if (box && box.contains(document.activeElement)) m.getElement().focus({ preventScroll: true });   // closed with its own button
        openHop = picked = null; markHops([]); });
      var el = m.getElement(); if (el) {
        el.setAttribute('role', 'button'); el.setAttribute('aria-label', name);
        el.addEventListener('keydown', function (e) {   // from the keyboard, go into the popup: otherwise it comes after every other pin
          if (e.key !== 'Enter' && e.key !== ' ') return;
          e.preventDefault(); m.openPopup();
          var box = m.getPopup().getElement(), go = box.querySelector('.totable');
          (go.offsetParent ? go : box.querySelector('.leaflet-popup-close-button')).focus({ preventScroll: true });
        });
      }
      c.items.forEach(function (n) { markersByHop[hopOf(n)] = m; });
    });
    if (picked != null) reopen = picked;
    if (reopen != null && markersByHop[reopen]) markersByHop[reopen].openPopup();
    redrawing = false;
  }
  function flashPin(hop) {
    var el = markersByHop[hop] && markersByHop[hop].getElement(), pin = el && el.querySelector('.pin');
    if (pin) { pin.classList.remove('flash'); void pin.offsetWidth; pin.classList.add('flash'); }
  }
  function drawMap(d, keepView) {
    ensureMap(); pinGroups = null; redrawing = true; layer.clearLayers(); redrawing = false;
    if (!keepView) { picked = openHop = null; markHops([]); }
    routeSegs = [];
    var live = d.type === 'start';
    var css = getComputedStyle(root), accent = css.getPropertyValue('--accent').trim(), accent2 = css.getPropertyValue('--accent2').trim();
    var nodes = [{ hop: 0, ip: d.source.ip, geo: d.source.geo, src: true }].concat(d.hops);
    var pts = [], gaps = {}, groups = {}, prevLon = null, shownLon = {};
    nodes.forEach(function (n) {
      var g = n.geo; if (!g || g.lat == null) return;
      var lon = g.lon;   // unwrap longitude so a leg like Los Angeles -> Tokyo crosses the Pacific, not the Atlantic
      if (prevLon != null) { while (lon - prevLon > 180) lon -= 360; while (lon - prevLon < -180) lon += 360; }
      prevLon = lon; shownLon[n.src ? 0 : n.hop] = lon;
      var key = g.lat.toFixed(2) + ',' + lon.toFixed(2);
      (groups[key] = groups[key] || { lat: g.lat, lon: lon, items: [] }).items.push(n);
      if (live && weak(g)) { gaps[pts.length] = true; return; }   // names are still arriving: a guess gets a pin, but no line to it or past it yet
      var p = pts[pts.length - 1]; if (!p || p[0] !== g.lat || p[1] !== lon) pts.push([g.lat, lon]);
    });
    var anyCable = false;
    d.hops.forEach(function (h) {   // the guessed cable, drawn under the route
      var g = h.cable && h.cable.guesses[0], from = h.cable && shownLon[h.cable.from];
      if (!g || !g.route || from == null) return;
      var line = [], prev = null;
      g.route.forEach(function (p) { var lon = p[1]; if (prev != null) { while (lon - prev > 180) lon -= 360; while (lon - prev < -180) lon += 360; } prev = lon; line.push([p[0], lon]); });
      var off = Math.round((from - line[0][1]) / 360) * 360;
      line = line.map(function (p) { return [p[0], p[1] + off]; });
      function at(hop) { var n = nodes.filter(function (x) { return x.hop === hop; })[0]; return [n.geo.lat, shownLon[hop]]; }
      [[at(h.cable.from), line[0]], [line[line.length - 1], at(h.hop)]].forEach(function (leg) {   // the unknown way to and from the landing points, dotted
        var far = L.latLng(leg[0]).distanceTo(leg[1]);
        if (Math.abs(leg[0][1] - leg[1][1]) > 180 || far < 200e3) return;
        if (far > 500e3) farCables.add(h.cable);   // far enough to need words too
        leg = arc(leg[0], leg[1]); routeSegs.push({ pts: leg, link: true });
        L.polyline(leg, { color: css.getPropertyValue('--amber').trim(), weight: 2, opacity: .8, dashArray: '1 6', interactive: false }).addTo(layer);
      });
      L.polyline(line, { color: css.getPropertyValue('--amber').trim(), weight: 3, opacity: .8, dashArray: '6 7' })
        .bindPopup('<b>' + cableText(h.cable, null, true) + '</b><br><small class="dim">' + esc(t('m_estimated')) + ' · TeleGeography</small>', { maxWidth: 340 }).addTo(layer);
      routeSegs.push({ pts: line, cable: true }); anyCable = true;
    });
    $('legend-cable').hidden = !anyCable;
    // One multi-line layer per stroke, independent of the number of hops.
    if (pts.length > 1) {
      var segments = pts.slice(1).map(function (pt, i) { return gaps[i + 1] ? null : arc(pts[i], pt); }).filter(Boolean);
      segments.forEach(function (seg) { routeSegs.push({ pts: seg }); });
      L.polyline(segments, { color: accent2, weight: 7, opacity: .18 }).addTo(layer);
      L.polyline(segments, { color: accent, weight: 3, opacity: .95, className: 'route' }).addTo(layer);
    }
    pinGroups = { target: d.ip, list: Object.keys(groups).map(function (k) { return groups[k]; }) };
    drawPins();
    var path = JSON.stringify(pts);
    var box = $('map').clientWidth + 'x' + $('map').clientHeight;
    if (keepView === 'grow') keepView = path === drawMap.path && !drawMap.timer;
    if (box !== drawMap.box) keepView = false;
    drawMap.missed = false; drawMap.path = path; drawMap.box = box; drawMap.pts = pts;
    if (d.type === 'start') $('whole').hidden = true;
    if (!keepView) {
      clearTimeout(drawMap.timer);
      drawMap.timer = setTimeout(function () {
        drawMap.timer = null;
        if (!$('map').clientWidth) { drawMap.missed = true; return; }   // hidden behind the looking glass: fit when it is shown again
        map.invalidateSize(); fitPoints(pts);
      }, 30);
    }
    return pts;
  }

  /* ---------- map as a PNG: tiles, route and pins redrawn on a canvas, with a caption (English, like the reports) ---------- */
  function rrect(x, X, Y, w, h, r) { x.beginPath(); x.moveTo(X + r, Y); x.arcTo(X + w, Y, X + w, Y + h, r); x.arcTo(X + w, Y + h, X, Y + h, r); x.arcTo(X, Y + h, X, Y, r); x.arcTo(X, Y, X + w, Y, r); x.closePath(); }
  function saveImage() {
    try {
      var el = $('map'), W = el.clientWidth, H = el.clientHeight, cap = 58, dpr = Math.min(2, window.devicePixelRatio || 1), box = el.getBoundingClientRect();
      var css = getComputedStyle(root), v = function (n) { return css.getPropertyValue(n).trim(); };
      var c = document.createElement('canvas'); c.width = W * dpr; c.height = (H + cap) * dpr;
      var x = c.getContext('2d'); x.scale(dpr, dpr);
      x.fillStyle = v('--sea'); x.fillRect(0, 0, W, H);
      var tl = el.querySelector('.leaflet-tile-pane .leaflet-layer'), filt = tl ? getComputedStyle(tl).filter : 'none';
      if (filt && filt !== 'none') x.filter = filt;
      el.querySelectorAll('.leaflet-tile-pane img.leaflet-tile-loaded').forEach(function (img) {
        var r = img.getBoundingClientRect(); x.drawImage(img, r.left - box.left, r.top - box.top, r.width, r.height);
      });
      x.filter = 'none'; x.lineCap = 'round'; x.lineJoin = 'round';
      routeSegs.forEach(function (seg) {
        var P = seg.pts.map(function (p) { return map.latLngToContainerPoint(p); });
        (seg.cable ? [[v('--amber'), 3, .8, [6, 7]]] : seg.link ? [[v('--amber'), 2, .8, [1, 6]]] : [[v('--accent2'), 7, .25], [v('--accent'), 3, 1]]).forEach(function (s) {
          x.strokeStyle = s[0]; x.lineWidth = s[1]; x.globalAlpha = s[2]; x.setLineDash(s[3] || []); x.beginPath();
          P.forEach(function (q, i) { i ? x.lineTo(q.x, q.y) : x.moveTo(q.x, q.y); }); x.stroke();
        });
      });
      x.setLineDash([]);
      x.globalAlpha = 1; x.font = '700 12px system-ui, sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle';
      pins.forEach(function (p) {
        var both, q = map.latLngToContainerPoint(p.at), w = Math.max(28, x.measureText(p.text).width + 18);
        if (q.x < -w || q.y < -20 || q.x > W + w || q.y > H + 20) return;
        rrect(x, q.x - w / 2, q.y - 14, w, 28, 14);
        if (/^both/.test(p.kind)) { both = x.createLinearGradient(q.x - w / 2, 0, q.x + w / 2, 0); both.addColorStop(.5, v('--ok-fill')); both.addColorStop(.5, v('--warn')); }
        var faint = /weak$/.test(p.kind) && !both, edge = p.kind === 'dst weak' ? v('--warn-ink') : v('--accent');
        x.fillStyle = both || (faint ? v('--panel') : p.kind === 'src' ? v('--ok-fill') : p.kind === 'dst' ? v('--warn') : v('--accent')); x.fill();
        x.setLineDash(faint ? [4, 3] : []); x.strokeStyle = faint ? edge : '#fff'; x.lineWidth = 2; x.stroke();
        if (p.kind === 'mix') { x.strokeStyle = v('--accent'); x.setLineDash([4, 3]); x.stroke(); }
        x.setLineDash([]);
        x.fillStyle = faint ? edge : v('--on-fill'); x.fillText(p.text, q.x, q.y + .5);
      });
      x.fillStyle = v('--panel'); x.fillRect(0, H, W, cap); x.fillStyle = v('--line'); x.fillRect(0, H, W, 1);
      x.textAlign = 'left'; x.textBaseline = 'alphabetic'; x.fillStyle = v('--ink'); x.font = '600 14px system-ui, sans-serif';
      x.fillText('Traceroute to ' + last.target + (last.target !== last.ip ? ' (' + last.ip + ')' : '') + ' from ' + (last.source.geo ? last.source.geo.label : location.host), 14, H + 24);
      x.fillStyle = v('--muted'); x.font = '12px system-ui, sans-serif';
      x.fillText([last.when, shareUrl(last), 'Map © OpenStreetMap contributors', 'Menzil'].filter(Boolean).join(' · '), 14, H + 44);
      c.toBlob(function (b) {
        if (!b) return toast(t('image_failed'));
        var u = URL.createObjectURL(b), a = document.createElement('a');
        a.href = u; a.download = 'menzil-' + last.target.replace(/[^a-z0-9.-]/gi, '_') + '.png'; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(u); }, 1000); toast(t('t_image'));
      }, 'image/png');
    } catch (e) { toast(t('image_failed')); }
  }

  /* ---------- "wrong location?" link: a prefilled GitHub issue ---------- */
  function wrongUrl(d, n) {
    var placed = n.geo ? n.geo.label + ' (' + (EN_METHOD[n.geo.method] || n.geo.method) + (n.geo.detail ? ', ' + n.geo.detail : '') + ')' : 'not placed';
    var body = ['**Address:** `' + n.ip + '`', n.name ? '**Router name:** `' + n.name + '`' : null, n.asn ? '**ASN:** ' + n.asn : null,
      '**Menzil placed it in:** ' + placed, n.best != null ? '**Fastest reply:** ' + ms(n.best, 'en') + ' ms from ' + (d.source.geo ? d.source.geo.label : location.host) : null,
      '**Trace:** ' + shareUrl(d), '', '**Where it actually is:** ', '', '**How you know (optional):** ', ''].filter(function (x) { return x !== null; }).join('\n');
    return ISSUES + '?title=' + encodeURIComponent('Wrong location: ' + n.ip + (n.name ? ' (' + n.name + ')' : '')) + '&labels=location&body=' + encodeURIComponent(body);
  }

  /* Geographic transitions are estimates, including gaps and weak evidence. */
  function routeLabel(d, b) { return (b || Journey.borders(d)).route.map(Journey.flag).join(' → '); }
  function drawBorders(d) {
    var b = Journey.borders(d);
    $('borders').hidden = !b.crossings && !b.returns && !b.partial;
    var notes = [b.returns && t('return_home'), b.partial && t('geo_gap'), b.weak && t('weak_geo')].filter(Boolean);
    $('borders').innerHTML = '<h2 class="k">' + esc(t('borders')) + '</h2><b>' + esc(routeLabel(d, b)) + '</b>' +
      '<span>' + esc(t('transitions', { n: b.crossings })) + '</span>' +
      (notes.length ? '<span class="dim">' + esc(notes.join(' · ')) + '</span>' : '');
  }

  /* Keep only pointers locally. No API enumerates another visitor's saved IDs. */
  var historyKey = 'menzil-history:' + location.pathname;
  var records = [], frames = [], frameIndex = -1, playing = false, playTimer, generation = 0;
  function readHistory() {   // again before every change: another tab may have added traces
    try {
      var raw = JSON.parse(localStorage.getItem(historyKey));
      if (Array.isArray(raw)) records = raw.filter(Journey.valid).slice(-200);
    } catch (_) {}
  }
  readHistory();
  function persistHistory() {
    try { localStorage.setItem(historyKey, JSON.stringify(records)); } catch (_) {}
  }
  function record(d) {
    if (d.private) return;
    readHistory(); var before = records;
    for (var item of [cmpWith, d]) {
      if (item && item.ip !== SRC.you) records = Journey.index(records, item);
    }
    if (records !== before) persistHistory();
  }
  function latencyChange(d, c) {   // colour only for a change the jitter cannot explain
    var dm = c.old.ip === d.ip && c.oldMs != null && c.newMs != null ? c.newMs - c.oldMs : null, same = dm != null && Math.abs(dm) <= c.noise;
    return esc(ms(c.oldMs) || '—') + ' → ' + esc(ms(c.newMs) || '—') + ' ms' + (dm == null ? '' :
      ' <span class="' + (same ? 'dim' : dm > 0 ? 'up' : 'down') + '">(' + (dm > 0 ? '+' : dm < 0 ? '−' : '') + ms(Math.abs(dm)) + (same ? ', ' + esc(t('cmp_noise')) : '') + ')</span>');
  }
  function twoFamilies(c) { return c.state === 'cmp_dual' || c.state === 'new_ip'; }
  function changes(d, c) {   // everything that changed, in one place; only two different addresses get a card of their own
    if (!c) return '';
    var o = c.old, lines = ['<b>' + esc(t(c.state, { n: c.at })) + '</b> <span class="dim">' + esc(t('cmp_title', { when: localTime(o.time) })) + '</span>'];
    function both(label, a, b) { lines.push('<span class="dim">' + esc(label) + '</span><br>' + esc(t('tm_before')) + ' ' + esc(a || '—') + '<br>' + esc(t('tm_after')) + ' ' + esc(b || '—')); }
    if (!twoFamilies(c)) {
      lines.push('<span class="dim">' + esc(t('th_avg')) + '</span> ' + latencyChange(d, c) + ' · <span class="dim">' + esc(t('cmp_hops')) + '</span> ' + c.oldHops + ' → ' + c.newHops);
      if (c.oldNets !== c.newNets) both(t('cmp_nets'), c.oldNets, c.newNets);
    }
    var from = routeLabel(o), to = routeLabel(d);
    if (from !== to) both(t('borders'), from, to);
    var oldCable = Journey.cables(o), newCable = Journey.cables(d);
    if (oldCable !== newCable) both(t('cable_legend'), oldCable, newCable);
    return lines.map(function (x) { return '<div>' + x + '</div>'; }).join('');
  }
  var cleared = null;   // what Clear removed, until another result opens
  function drawTimeline(d, c) {
    if (cleared && cleared.id !== d.id) cleared = null;
    $('clearHistory').textContent = t(cleared ? 'undo' : 'forget');
    $('transport').hidden = $('frame').hidden = !!cleared;
    if (cleared) { $('machine').hidden = false; $('changes').textContent = t('cleared'); changes.html = null; return; }
    frames = Journey.timeline(records, d);
    frameIndex = frames.findIndex(function (x) { return x.id === d.id; });
    $('machine').hidden = frameIndex < 0 || d.ip === SRC.you || frames.length < 2;
    if ($('machine').hidden) return;
    $('frame').textContent = (frameIndex + 1) + ' / ' + frames.length + ' · ' + localTime(d.time);
    $('scrub').max = frames.length - 1; $('scrub').value = frameIndex; $('scrub').setAttribute('aria-valuetext', $('frame').textContent);
    var at = document.activeElement;
    $('backFrame').disabled = frameIndex === 0;
    $('nextFrame').disabled = frameIndex === frames.length - 1;
    if (at && at.disabled && $('transport').contains(at)) $('scrub').focus({ preventScroll: true });   // the last step turned this button off
    $('play').textContent = t(playing ? 'pause' : 'play');
    var said = c ? changes(d, c) : esc(t(frameIndex ? 'tm_none' : 'tm_first'));
    if (changes.html !== said) $('changes').innerHTML = changes.html = said;
  }
  function stopReplay() {
    generation++; playing = false; clearTimeout(playTimer);
    $('play').textContent = t('play');
  }
  async function frameData(row) {
    if (!row) return null;
    if (last && row.id === last.id) return last;
    if (cmpWith && row.id === cmpWith.id) return cmpWith;
    var x = await getJSON('api/r/' + row.id);
    if (!x.ok || !x.j || x.j.id !== row.id || x.j.private || x.j.target !== row.target ||
        x.j.ip.includes(':') !== row.v6) throw new Error(t('history_error'));
    return x.j;
  }
  /* The trace before this one on the visitor's own timeline, so opening a result shows what changed. */
  function earlier(d) {
    if (d.private || !d.id || d.ip === SRC.you) return Promise.resolve(null);
    readHistory();
    var rows = Journey.timeline(Journey.index(records, d), d), i = rows.findIndex(function (x) { return x.id === d.id; });
    return Promise.race([frameData(rows[i - 1]), new Promise(function (ok) { setTimeout(ok, 1500, null); })]).catch(function () { return null; });
  }
  async function seek(i, auto) {
    if (!auto) stopReplay();
    if (!frames[i] || active || (go.disabled && !coolTimer)) { stopReplay(); return; }
    var ticket = ++generation;
    try {
      var pair = await Promise.all([frameData(frames[i]), frameData(frames[i - 1])]);
      if (ticket !== generation) return;
      var d = pair[0]; cmpWith = pair[1];
      d.when = utc(d.time); host.value = d.target;
      visit(d, '?r=' + d.id + (cmpWith ? '&vs=' + cmpWith.id : ''), false);
      render(d, false);
      setStatus(function () { return t('saved', { t: d.target, when: localTime(d.time) }); });
      if (playing && i + 1 < frames.length) playTimer = setTimeout(function () { seek(i + 1, true); }, 3200);
      else stopReplay();
    } catch (_) {
      if (ticket !== generation) return;
      stopReplay(); $('scrub').value = frameIndex; $('changes').textContent = t('history_error'); changes.html = null;
    }
  }
  $('scrub').addEventListener('change', function () { seek(Number(this.value)); });
  $('backFrame').addEventListener('click', function () { seek(frameIndex - 1); });
  $('nextFrame').addEventListener('click', function () { seek(frameIndex + 1); });
  $('play').addEventListener('click', function () {
    if (playing) { stopReplay(); return; }
    playing = true; $('play').textContent = t('pause');
    seek(frameIndex === frames.length - 1 ? 0 : frameIndex + 1, true);
  });
  $('clearHistory').addEventListener('click', function () {
    stopReplay();
    readHistory();
    function redraw() { var C = comparison(last, cmpWith); drawTimeline(last, C); drawComparison(last, C); }
    if (cleared) {
      var back = cleared.rows; cleared = null;
      records = records.filter(function (x) { return !back.some(function (r) { return r.id === x.id; }); }).concat(back).sort(function (a, b) { return a.time - b.time; }).slice(-200);
      persistHistory(); redraw(); return;
    }
    var rows = Journey.timeline(records, last);
    cleared = { id: last.id, rows: rows };
    records = records.filter(function (x) { return rows.indexOf(x) < 0; });
    persistHistory(); redraw();
  });

  /* ---------- summary + table ---------- */
  function pageTitle(d) { return d.private ? baseTitle : d.target + ' · ' + t('n_hops', { n: d.hops.length }) + ' · Menzil'; }
  function render(d, again) {
    d.hops.forEach(function (h) { if (!h.ip) { h.avg = h.best = h.worst = null; } });
    unguess(d); unguess(cmpWith);
    if (d !== last) { picked = openHop = null; marked = []; $('backhop').hidden = true; }
    last = d; results.hidden = false; $('skip').hidden = d.type === 'start'; results.classList.remove('example'); root.classList.add('compact');
    var live = d.type === 'start';
    results.classList.toggle('live', live);
    var pts = drawMap(d, again);
    if (live) { drawLive(d); return; }

    var C = comparison(d, cmpWith);
    document.title = pageTitle(d);
    drawSummary(d, pts);
    drawBorders(d);
    drawTimeline(d, C);
    drawPath(d);
    drawComparison(d, C); sayComparison(d, C);
    drawHops(d, C);
    $('txt').textContent = $('report').open ? textReport(d) : '';
  }

  function drawLive(d) {
    $('livelist').innerHTML = d.hops.map(function (h) {
      return '<li><span class="hopnum' + (h.ip ? h.ip === d.ip ? ' dst' : '' : ' none') + '">' + h.hop + '</span><span>' + (h.ip ? esc(h.geo ? locationLabel(h.geo) : h.ip) + (h.geo ? '<small>' + esc(h.ip) + '</small>' : '') : '<span class="dim">' + esc(t('no_reply')) + '</span>') + '</span><b>' + (h.avg != null ? ms(h.avg) + ' ms' : '') + '</b></li>';
    }).join('');
  }

  /* The empty page shows a saved trace, so a first visitor sees what they will get. */
  var example = null;
  function drawExample(keep) {
    $('extext').textContent = t('example', { from: place(example.source.geo), to: example.target });
    drawMap(example, keep);
  }
  function loadExample() {
    if (example) return Promise.resolve(example);
    return fetch('example.json').then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (d) { d.example = true; d.when = utc(d.time); return example = d; });
  }
  /* Cable guesses come from data that may not be redistributed, so example.json has none. The server that saved this trace can add them. */
  function exampleCables(d) {
    if (!d.saved || d.cabled) return d;
    d.cabled = true;
    return Promise.race([getJSON('api/r/' + d.saved), new Promise(function (ok) { setTimeout(ok, 1500); })]).then(function (x) {
      if (x && x.ok && x.j.hops) d.hops.forEach(function (h, i) { var s = x.j.hops[i]; if (s && s.ip === h.ip && s.cable) h.cable = s.cable; });
      return d;
    }, function () { return d; });
  }
  function openExample(push) {
    var ticket = ++opening;
    loadExample().then(exampleCables).then(function (d) {
      if (ticket !== opening) return;   // the visitor moved on while it loaded
      cmpWith = null; host.value = d.target; visit(d, '?example=1', push); render(d, false);
      setStatus(function () { return t('example', { from: place(d.source.geo), to: d.target }); });
      scrollTo($('story'), 'start'); if (push) $('story').focus({ preventScroll: true });
    }).catch(function () { if (ticket !== opening) return; showHome(); setStatus(function () { return t('e_unreachable'); }, true); });
  }
  $('seeall').addEventListener('click', function () { openExample(true); });
  function toHops() { $('hops-h').focus({ preventScroll: true }); scrollTo($('hops-h'), 'start'); }
  $('skip').addEventListener('click', toHops); $('tohops').addEventListener('click', toHops);
  function showHome() {
    last = null; cmpWith = null; $('skip').hidden = true; results.className = 'results example'; root.classList.remove('compact');
    document.title = baseTitle; $('backhop').hidden = true;
    results.hidden = false;
    if (example) return drawExample(false);
    loadExample().then(function () { if (!last) drawExample(false); })
      .catch(function () { if (!last) results.hidden = true; });
  }

  function drawSummary(d, pts) {
    document.querySelector('[data-act="link"]').hidden = !shareUrl(d);
    $('dual').hidden = $('fam').hidden || d.target.includes(':') || /^[0-9.]+$/.test(d.target);
    $('dual').textContent = t('dual', { v: d.ip.includes(':') ? 4 : 6 });
    var dist = 0; for (var i = 1; i < pts.length; i++) dist += km(pts[i - 1], pts[i]);
    var lastH = d.hops[d.hops.length - 1] || {}, reached = lastH.ip === d.ip, eff = MenzilMetrics.efficiency(d), tiles = [];
    function tile(key, value, unit, hint, vars) {
      tiles.push('<div><div class="k">' + esc(t(key)) + '</div><div class="v">' + esc(value) + ' <small>' + esc(unit) + '</small></div>' + (hint ? '<div class="why">' + esc(t(hint, vars)) + '</div>' : '') + '</div>');
    }
    if (reached && lastH.avg != null) tile('th_avg', ms(lastH.avg), 'ms', lastH.loss == null ? '' : 'lost_pct', { pct: Math.round(lastH.loss) });
    else tile('k_hops', d.hops.length, d.stopped ? '' : t('not_reached'));
    if (eff && eff.extra != null && eff.direct >= 50) tile('extra', (eff.extra >= 0 ? '+' : '−') + ms(Math.abs(eff.extra)), 'ms', weak(MenzilMetrics.destination(d).geo) ? 'hint_extra_est' : 'hint_extra');
    if (reached && lastH.jitter != null) tile('jitter_label', ms(lastH.jitter), 'ms', 'hint_jitter');
    if (pts.length > 1 && (!reached || lastH.geo)) tile('mapped', Math.round(dist).toLocaleString(lang), 'km', 'hint_mapped');
    $('summary').innerHTML = tiles.join('');
    $('privnote').hidden = !d.private;
    if (d.private) $('privnote').innerHTML = '<span class="k">' + esc(t('private_mode').split(' · ')[0]) + '</span><span>' + esc(t('no_link')) + '</span>';
  }

  function drawPath(d) {
    var P = netPath(d), pathEl = $('path');
    pathEl.hidden = !P.length;
    pathEl.innerHTML = '<h2 class="k">' + esc(t('k_path')) + '</h2>' + P.map(function (x) {
      if (x.ix) return '<span class="as ix" title="' + esc(t('ix_title', { ix: x.ix, city: x.city })) + '">⇄ ' + esc(x.ix) + '</span>';
      var a = x.as, sp = a.indexOf(' '), num = sp > 0 ? a.slice(0, sp) : a, nm = sp > 0 ? a.slice(sp + 1) : '';
      return '<span class="as" title="' + esc(a) + '"><b>' + esc(num) + '</b>' + (nm ? ' ' + esc(nm) : '') + '</span>';
    }).join('<i>→</i>');
    var R = d.route, routeEl = $('route');
    routeEl.hidden = !R;
    var same = R && P.filter(function (x) { return x.as && x.as.split(' ')[0] === 'AS' + R.asn && x.as.indexOf(' ') > 0; })[0];   // one name per network on the page
    if (R) routeEl.innerHTML = '<h2 class="k">' + esc(t('k_route')) + '</h2><span>' + esc(t('route_line', { prefix: R.prefix, as: same ? same.as : 'AS' + R.asn + (R.holder ? ' ' + asName(R.holder) : '') })) + '</span>' +
      '<span class="rpki rpki-' + esc(R.rpki) + '">' + esc(t('rpki_' + R.rpki)) + '</span>' +
      '<small class="dim">' + esc(t('rpki_' + R.rpki + '_t')) + ' <a href="https://stat.ripe.net/' + encodeURIComponent(R.prefix) + '" target="_blank" rel="noopener">RIPEstat ↗</a></small>';
    var S = story(d), storyEl = $('story');
    storyEl.hidden = false;
    var lead = S.slice(0, S.length - (S.groups || []).reduce(function (n, g) { return n + g.length; }, 0)), more = (S.groups || []).filter(function (g) { return g.length; });
    var V = verdict(d), A = lastAnswered(d), rtt = esc(ms(A.avg) + ' ms');
    storyEl.innerHTML = '<h2><span class="k">' + esc(t('k_story')) + '</span> <span class="tgt">' + esc(d.target) + '</span>' +
      (d.target !== d.ip ? ' <small>' + esc(d.ip) + '</small>' : '') + (V ? ' <span class="verdict v-' + V.kind + '">' + esc(V.text) + '</span>' : '') + (d.private ? ' <span class="verdict v-private">' + esc(t('private_tag')) + '</span>' : '') + '</h2>' +
      (d.time ? '<div class="ran">' + esc(t('ran', { when: localTime(d.time) })) + ' · <b>' + esc(age(d.time)) + '</b></div>' : '') +
      '<p>' + (S.length ? esc(lead.join(' ')).replace(rtt, '<b>' + rtt + '</b>') : esc(t('not_reached'))) + '</p>' +
      (more.length ? '<div class="more">' + more.map(function (g) { return '<p>' + esc(g.join(' ')) + '</p>'; }).join('') + '</div>' : '');
  }

  function compareText(d, C) {   // one plain answer: which was faster
    function name(x) { return C.state === 'new_ip' ? x.ip : x.ip.includes(':') ? 'IPv6' : 'IPv4'; }
    var a = name(d), b = name(C.old), dm = C.newMs - C.oldMs;
    if (C.oldMs == null || C.newMs == null) return t('cmpv_none', { a: a, b: b });
    if (Math.abs(dm) <= C.noise) return t('cmpv_equal', { a: a, b: b, x: ms(C.newMs), y: ms(C.oldMs) });
    return t('cmpv_faster', { a: dm < 0 ? a : b, b: dm < 0 ? b : a, ms: ms(Math.abs(dm)) });
  }
  function sayComparison(d, C) {   // the card is below the map, so the answer also stands in the summary
    if (!C || !twoFamilies(C)) return;
    var p = document.createElement('p'), b = document.createElement('button');
    p.textContent = compareText(d, C) + ' '; b.type = 'button'; b.className = 'seecmp'; b.textContent = t('see_cmp');
    b.onclick = function () { scrollTo($('cmp'), 'start'); $('cmp').focus({ preventScroll: true }); };
    p.appendChild(b); $('story').querySelector('p').after(p);
  }
  function drawComparison(d, C) {
    var cmpEl = $('cmp');
    cmpEl.hidden = !C || (!$('machine').hidden && !cleared && !twoFamilies(C));   // Time Machine already says it all
    if (C) {
      var two = twoFamilies(C);
      cmpEl.innerHTML = '<div class="head"><span>' + esc(t('cmp_title', { when: localTime(C.old.time) })) + '</span>' +
        (C.old.id ? '<a href="?r=' + esc(C.old.id) + '">' + esc(t('cmp_open')) + '</a>' : '') + '</div>' + (two ? '<b class="answer">' + esc(compareText(d, C)) + '</b>' :
        ($('machine').hidden || cleared ? '<div><span class="k">' + esc(t('cmp_path')) + '</span>' + esc(t(C.state, { n: C.at })) + '</div>' : '') +   // otherwise Time Machine says it
        '<div><span class="k">' + esc(t('th_avg')) + '</span>' + latencyChange(d, C) + '</div>' +
        '<div><span class="k">' + esc(t('cmp_hops')) + '</span>' + C.oldHops + ' → ' + C.newHops + '</div>' +
        (C.oldNets !== C.newNets ? '<div><span class="k">' + esc(t('cmp_nets')) + '</span>' + esc(C.oldNets) + '  ⇒  ' + esc(C.newNets) + '</div>' : ''));
    }
    if (two) {
      cmpEl.innerHTML += '<div class="comparison-grid">' + [C.old, d].map(function (x) {
        var dest = MenzilMetrics.destination(x);
        return '<section><b>' + esc(C.state === 'new_ip' ? t(x === d ? 'tm_after' : 'tm_before') : x.ip.includes(':') ? 'IPv6' : 'IPv4') + '</b> ' + esc(x.ip) +
          '<p>' + (dest.avg == null ? esc(t('not_reached')) : ms(dest.avg) + ' ms') + ' · ' + esc(t('n_hops', { n: x.hops.length })) +
          (dest.ip ? '<br>' + (dest.geo ? esc(locationLabel(dest.geo)) + ' ' + methodTag(dest.geo) : esc(t('loc_unknown'))) : '') +
          '</p>' + esc(pathText(x)) + '<details><summary>' + esc(t('hops')) + '</summary>' +
          x.hops.map(function (h) { return h.hop + '. ' + esc(h.ip ? [h.ip, h.geo && locationLabel(h.geo), h.avg != null && ms(h.avg) + ' ms'].filter(Boolean).join(' · ') : t('no_reply')); }).join('<br>') + '</details></section>';
      }).join('') + '</div>';
    }
  }

  function drawHops(d, C) {
    var J = jumps(d), O = {}; if (C && C.old.ip === d.ip) C.old.hops.forEach(function (h) { O[h.hop] = h; });
    var maxAvg = Math.max.apply(null, d.hops.map(function (h) { return h.avg || 0; }).concat([1]));
    var tb = $('tbody'); tb.innerHTML = '';
    $('probes').textContent = [t('n_hops', { n: d.hops.length }), d.cycles && !d.stopped && t('probes_n', { n: d.cycles })].filter(Boolean).join(' · ');
    [{ hop: 0, ip: d.source.ip, geo: d.source.geo, as: d.source.geo && d.source.geo.as, src: true }].concat(d.hops).forEach(function (n) {
      var tr = document.createElement('tr'), noReply = !n.ip, isDst = !n.src && n.ip === d.ip;
      var onMap = n.geo && n.geo.lat != null, cls = 'hopnum' + (n.src ? ' src' : noReply ? ' none' : isDst ? ' dst' : ''), label = n.src ? 'S' : n.hop;
      var num = onMap ? '<button type="button" class="' + cls + '" aria-label="' + esc(t(n.src ? 'show_start' : 'show_hop', { n: n.hop })) + '">' + label + '</button>' : '<span class="' + cls + '">' + label + '</span>';
      var addr = noReply ? '<span class="dim">' + esc(t('no_reply')) + '</span>' : '<span class="ip"><span>' + esc(n.ip).replace(/:/g, ':<wbr>') + '</span><button class="cp" type="button" data-copy="' + esc(n.ip) + '" title="' + esc(t('copy_addr')) + '" aria-label="' + esc(t('copy_addr')) + ' ' + esc(n.ip) + '"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg></button></span>' + (n.name ? '<div class="name">' + esc(n.name).replace(/[.-]/g, '$&<wbr>') + '</div>' : '');
      var loc = n.geo ? '<span class="loc">' + esc(locationLabel(n.geo)) + '</span>' + methodTag(n.geo) : (n.ip && n.public === false ? '<span class="dim">' + esc(t('private')) + '</span>' : '<span class="dim">—</span>');
      if (shareUrl(d) && !n.src && n.ip && n.public) loc += ' <a class="wrong" href="' + esc(wrongUrl(d, n)) + '" target="_blank" rel="noopener" title="' + esc(t('wrong_title')) + '">' + esc(t('wrong')) + '</a>';
      var note = why(n); if (note) loc += '<div class="why">' + esc(note) + '</div>';
      if (!n.src && J[n.hop]) loc += '<div class="jump">' + esc(jumpText(J[n.hop])) + '</div>';
      if (!n.src && n.ix) loc += '<div class="ixnote">⇄ ' + esc(t('ix_hop', { ix: n.ix.name, city: n.ix.city })) + '</div>';
      if (!n.src && n.cable) {
        var cab = cableText(n.cable, null, true, true);
        loc += '<div class="cable">' + cab[0] + ' <span class="m m-estimated" style="margin-left:2px">' + esc(t('m_estimated')) + '</span>' +
          (cab[1] ? '<details><summary>' + esc(t('cable_more')) + '</summary>' + cab[1] + '</details>' : '') + '</div>';
      }
      var was = !n.src && O[n.hop]; if (was && was.ip && n.ip && was.ip !== n.ip) addr += '<div class="was">' + esc(t('was_ip', { ip: was.ip })) + '</div>';
      var lat = n.src || n.avg == null ? '' : '<div class="lat"><span class="latbar"><i style="width:' + Math.max(3, Math.round(n.avg / maxAvg * 100)) + '%"></i></span><b>' + ms(n.avg) + '</b></div>';
      if (!n.src && n.ip && n.jitter != null) lat += '<div class="why" title="' + esc(t('jitter_label')) + '">' + esc(t('jitter_short')) + ' <span class="nb">' + ms(n.jitter) + '</span></div>';
      // red only when the loss carries on past this hop; a router that just ignores probes is not a fault
      var passes = d.hops.some(function (h) { return h.hop > n.hop && h.ip && (!n.ip || h.loss === 0); });
      var lossCls = n.src || !(n.loss > 0) ? '' : passes ? ' dim' : ' loss-bad';
      tr.setAttribute('role', 'row'); tr.setAttribute('data-hop', hopOf(n));
      tr.innerHTML = '<td role="cell" class="c-num">' + num + '</td><td role="cell" class="c-addr">' + addr + '</td><td role="cell" class="c-loc">' + loc + '</td><td role="cell" class="c-net dim">' + esc(n.as || n.asn || '') + '</td>' +
        '<td role="cell" data-l="' + esc(t('th_loss')) + '" class="num c-loss' + lossCls + '"' + (lossCls === ' dim' ? ' title="' + esc(t('loss_ok')) + '"' : '') + '>' + (n.src || n.loss == null ? (d.stopped && n.ip ? '—' : '') : n.loss.toFixed(0) + '%') + '</td>' +
        '<td role="cell" class="num c-lat">' + lat + '</td><td role="cell" data-l="' + esc(t('th_bw')) + '" class="num c-bw dim">' + (n.src || n.best == null ? '' : '<span class="nb">' + ms(n.best) + ' /</span> <span class="nb">' + ms(n.worst) + '</span>') + '</td>';
      if (onMap) {
        var show = function (byKey) {
          var hop = hopOf(n); if (!markersByHop[hop]) return;
          var at = markersByHop[hop].getLatLng();
          markersByHop[hop].openPopup(); openHop = picked = hop; markHops([hop]);
          offRoute(); say(t('shown_hop', { hop: n.src ? t('p_start') : t('p_hop', { n: n.hop }), place: n.geo.label }));
          map.once('moveend', function () { flashPin(hop); });
          if (calm()) map.setView(at, Math.max(map.getZoom(), 4), { animate: false }); else map.flyTo(at, Math.max(map.getZoom(), 4), { duration: .6 });
          if (matchMedia('(min-width: 1360px)').matches) return;   // the map is already beside the table
          $('backhop').hidden = false; $('backhop').onclick = function () { this.hidden = true; var b = hopButton(hop); if (b) { scrollTo(b, 'center'); b.focus({ preventScroll: true }); } };   // found again: a language change rebuilds the rows
          scrollTo($('map'), 'center'); if (byKey) $('backhop').focus({ preventScroll: true });
        };
        tr.className = 'clickable';
        tr.addEventListener('click', function (e) { if (e.target.closest('.cp, a, details')) return; show(e.detail === 0); });
      }
      tb.appendChild(tr);
    });
    if (marked.length) markHops(marked);
  }
  $('report').addEventListener('toggle', function () {
    if (this.open && last && last.type !== 'start') $('txt').textContent = textReport(last);
  });
  $('tbody').addEventListener('click', function (e) { var b = e.target.closest('.cp'); if (b) { e.stopPropagation(); copy(b.getAttribute('data-copy'), t('copied_x', { x: b.getAttribute('data-copy') })); } });

  /* ---------- run ---------- */
  var timer = null;
  function progress(on) {
    runButtons(on);
    document.querySelector('.toolbar').classList.toggle('busy', on); if (on) $('export').open = false;
    $('export').querySelector('summary').setAttribute('aria-disabled', on);
    clearInterval(timer); clearTimeout(progress.t); var bar = prog.querySelector('i');
    if (!on) { bar.style.width = '100%'; progress.t = setTimeout(function () { prog.classList.remove('on'); bar.style.width = '0'; }, 300); return; }
    prog.classList.add('on'); var t0 = Date.now();
    timer = setInterval(function () { var s = (Date.now() - t0) / 1000; bar.style.width = $('livefill').style.width = Math.min(95, s / 12 * 100) + '%';
      if (!active) return;   // a saved trace is loading: nothing is being sent
      var now = liveN ? t('live_hops', { n: liveN }) : solving && hardPow ? t('pow_harder') : s < 7 ? t('sending', { t: current }) : s < 11 ? t('locating') : t('almost');
      if (statusEl.textContent !== now) { statusEl.textContent = now; note(now); }
      if ($('livetext').textContent !== now) $('livetext').textContent = now; }, 250);
  }
  /* ---------- browser check: a small proof-of-work puzzle instead of a CAPTCHA ---------- */
  var enc = new TextEncoder();
  function zeroBits(buf) { var b = new Uint8Array(buf), n = 0; for (var i = 0; i < b.length; i++) { if (b[i]) { return n + Math.clz32(b[i]) - 24; } n += 8; } return n; }
  function solve(c, signal) {
    if (!c.bits) return Promise.resolve(c.challenge + ':0');
    var n = 0;
    function batch() {
      if (signal && signal.aborted) return Promise.reject(new Error('stopped'));
      var ps = [];
      for (var i = 0; i < 2000; i++, n++) ps.push(crypto.subtle.digest('SHA-256', enc.encode(c.challenge + ':' + n)));
      var b0 = n - 2000;
      return Promise.all(ps).then(function (hs) {
        for (var i = 0; i < hs.length; i++) if (zeroBits(hs[i]) >= c.bits) return c.challenge + ':' + (b0 + i);
        return batch();
      });
    }
    return batch();
  }
  function token(signal) {
    return fetch('api/challenge', { signal: signal }).then(function (r) { if (!r.ok) throw new Error(); return r.json(); })
      .then(function (c) { hardPow = c.bits > (c.base || c.bits); return solve(c, signal); });
  }
  var hardPow = false, solving = false, coolTimer = null;
  function cooldown(msg, secs) {   // a limit was hit: count down, then let the visitor try again
    clearInterval(coolTimer); if (document.activeElement === go) statusEl.focus({ preventScroll: true });
    go.disabled = true; coolShown = true; say(msg());
    var end = Date.now() + secs * 1000;
    function tick() {
      var left = Math.ceil((end - Date.now()) / 1000);
      function text() { return msg() + ' ' + t('retry_in', { s: left >= 120 ? t('min', { n: Math.ceil(left / 60) }) : t('sec', { n: left }) }); }
      function ready() { return t('ready_again'); }
      var mine = coolShown || !last, done = left <= 0; besideResult = true;
      if (done) { clearInterval(coolTimer); coolTimer = null; go.disabled = false; runButtons(!!active); }
      if (mine) { setStatus(done ? ready : text, !done, !done); coolShown = true; }
      else note(done ? ready() : text(), !done);   // another result opened meanwhile: leave its status line alone
    }
    tick(); coolTimer = setInterval(tick, 1000);
  }
  async function getJSON(url, onPart, signal) {
    const response = await fetch(url, { signal });
    if (onPart && /ndjson/.test(response.headers.get('content-type') || '') && response.body)
      return readStream(response, onPart, signal);
    const j = await response.json().catch(() => null);
    return { ok: response.ok && !!j, j: j || {} };
  }
  function readStream(r, onPart, signal) {   // newline-delimited JSON: start, hops..., then done or error
    var rd = r.body.getReader(), dec = new TextDecoder(), buf = '', part = null;
    if (signal) signal.addEventListener('abort', function () { rd.cancel().catch(function () {}); });
    function step() {
      return rd.read().then(function (x) {
        buf += dec.decode(x.value || new Uint8Array(), { stream: !x.done });
        var lines = buf.split('\n'); buf = x.done ? '' : lines.pop();
        var updated = false;
        for (var i = 0; i < lines.length; i++) {
          if (!lines[i].trim()) continue;
          var e = JSON.parse(lines[i]);
          if (e.type === 'start') { part = e; part.hops = []; part.time = Date.now() / 1000; }
          else if (e.type === 'hops' && part) { part.hops = e.hops; updated = true; }
          else if (e.type === 'done') return { ok: true, j: e.result };
          else if (e.type === 'error') return { ok: false, j: e };
        }
        if (updated) onPart(part);
        return x.done ? { ok: false, cut: true, j: {} } : step();
      });
    }
    return step();
  }
  function show(d, msg) {
    d.time = d.time || Date.now() / 1000 - (d.age || 0); d.when = utc(d.time);
    setStatus(function () { return d.private ? msg() : msg() + ' ' + t('tail'); });
    record(d);
    render(d, liveN ? 'grow' : false);
    if (!d.private && d.target !== SRC.you) remember(d.target);
    scrollTo($('story'), 'start');
  }

  function scrollTo(el, block) { el.scrollIntoView({ behavior: calm() ? 'auto' : 'smooth', block: block }); }

  /* ---------- browser history: each trace is one step, and Back shows it again without new probes ---------- */
  var seen = new Map(), opening = 0, step = history.state && history.state.n || 0;
  function visit(d, url, push) {
    var ask = new URLSearchParams(location.search).get('lang'), to = new URL(url, location.href);
    if (ask && !to.searchParams.has('lang')) { to.searchParams.set('lang', ask); url = to.pathname + to.search; }   // a link's language lasts for the visit
    var k = Date.now().toString(36) + Math.random().toString(36).slice(2);
    seen.set(k, { d: d, cmp: cmpWith }); besideResult = false;
    if (d.id && new URL(url, location.href).href === location.href) push = false;
    if (push) step++;
    history[push ? 'pushState' : 'replaceState']({ k: k, n: step }, '', url);
  }
  window.addEventListener('popstate', function (e) {
    var s = e.state && seen.get(e.state.k), q = new URLSearchParams(location.search), n = e.state && e.state.n || 0;
    var onStop = [$('runstop'), $('livestop')].indexOf(document.activeElement) >= 0, back = active && n < step;
    if (active) active.abort();
    active = null; opening++; stopReplay(); idle(); besideResult = false;
    if (onStop) go.focus({ preventScroll: true });
    if (back) { history.forward(); return; }   // Back during a trace only cancels it: return to the result it started from
    step = n;
    if (s) {
      cmpWith = s.cmp; host.value = s.d.target; render(s.d, false);
      setStatus(function () { return s.d.example ? t('example', { from: place(s.d.source.geo), to: s.d.target }) : s.d.stopped ? story(s.d)[0] || '' : s.d.id ? t('saved', { t: s.d.target, when: localTime(s.d.time) }) : t('done', { n: s.d.hops.length, t: s.d.target }); });
    } else if (q.has('example')) openExample(false);
    else if (q.get('r')) openSaved(q.get('r'), q.get('vs'), true);
    else { showHome(); host.value = ''; setStatus(''); }
  });

  /* ---------- the Trace button becomes "Stop watching" while a trace runs ---------- */
  var active = null, startedAt = 0;
  function setGo(on) { go.classList.toggle('stop', on); go.querySelector('span').textContent = t(on ? 'stop_watching' : 'trace'); go.querySelector('kbd').hidden = on; }
  function idle() { loading = false; results.classList.remove('stale'); liveN = 0; solving = false; setGo(false); if (!coolTimer) go.disabled = false; progress(false); }

  var current = '', pressed = false;
  function start(target, fm, vs, auto) {
    if (go.disabled || coolTimer || active) return;
    var typed = target || '';
    target = MenzilMetrics.target(typed);
    if (!target || target.length > 255 || /[\s/?#@]/.test(target) || !/[.:]/.test(target)) {
      if (!last) { var ask = new URLSearchParams(location.search).get('lang'); history.replaceState(history.state, '', location.pathname + (ask ? '?lang=' + encodeURIComponent(ask) : '')); }
      if (root.classList.contains('compact') && !last) showHome();
      setStatus(function () { return typed.trim() ? t('e_bad_host', { t: short(typed.trim()) }) : t('e_empty'); }, 'host'); host.focus(); return;   // an open result stays open
    }
    stopReplay(); document.title = baseTitle; opening++;
    var selfTrace = target === SRC.you, privateTrace = selfTrace || $('private').checked || !!(vs && vs.private);
    if (!vs) results.classList.add('stale');   // the old result stays, dimmed, until the first hop answers
    var useFam = fm != null ? fm : fam, first = true;   // a version asked for by a button counts for this run only
    var asked = document.activeElement && document.activeElement.closest('.toolbar') ? document.activeElement : null;
    var fromChip = document.activeElement && document.activeElement.closest('.chip, .traceme');
    var previous = last, previousCmp = cmpWith;
    current = target; host.value = target; liveN = 0; cmpWith = vs || null;
    var ctl = active = new AbortController(); startedAt = Date.now();
    besideResult = !!vs; setGo(true); setStatus(function () { return t('sending', { t: target }); }); progress(true);
    var typing = document.activeElement === host, landed = false;
    pressed = !!(fromChip || typing); if (pressed) go.focus({ preventScroll: true });   // the pressed suggestion is off while a trace runs, and stray keys must not change the address
    if (asked) $('runstop').focus({ preventScroll: true });   // the pressed button is now disabled: wait on Stop, then go back to it
    function attempt(pw) {
      solving = false;
      return getJSON('api?stream=1' + (selfTrace ? '&me=1' : '&host=' + encodeURIComponent(target)) +
        (privateTrace ? '&private=1' : '') + (vs ? '&fresh=1' : '') + (useFam ? '&fam=' + useFam : '') + '&pow=' + encodeURIComponent(pw), function (part) {
        if (active !== ctl || ctl.signal.aborted) return;
        liveN = part.hops.filter(function (h) { return h.ip; }).length;
        $('livetext').textContent = t('live_hops', { n: liveN });
        part.when = utc(part.time); part.fam = useFam; results.classList.remove('stale'); render(part, first ? false : 'grow');
        if (first) { first = false; if (asked && document.activeElement === $('runstop')) $('livestop').focus({ preventScroll: true }); scrollTo($('mapcard'), 'start'); }
      }, ctl.signal);
    }
    var waiting = false;   // was the keyboard on a Stop button that is about to go away?
    function leaving() { waiting = waiting || [$('runstop'), $('livestop')].indexOf(document.activeElement) >= 0; }
    solving = true;
    token(ctl.signal).catch(function () { return ''; }).then(attempt)
      .then(function (x) {   // retry once if the required difficulty changed
        if (x.ok || !x.j || x.j.code !== 'pow') return x;
        solving = true; return token(ctl.signal).catch(function () { return ''; }).then(attempt);
      })
      .then(function (x) {
        if (active !== ctl) return;
        leaving();
        if (!x.ok || !x.j.hops) { var err = told(function () { return errText(x.j, useFam, target); }, x.j && x.j.code); err.retry = x.j && x.j.retry; err.cut = x.cut; throw err; }
        var d = x.j; d.fam = useFam;
        if (vs && vs.id && vs.id === d.id) throw told(function () { return t('cached', { age: ago(d.age || 0) }); });
        if (!d.cached && traces != null) { traces += 1; showCount(traces); }
        return (vs ? Promise.resolve(null) : earlier(d)).then(function (old) {
          if (active !== ctl) return;
          leaving();
          if (old) cmpWith = old;
          var C = comparison(d, cmpWith);
          visit(d, d.private ? location.pathname : d.id ? '?r=' + d.id + (C && C.old.id ? '&vs=' + C.old.id : '') : '?host=' + encodeURIComponent(target) + (useFam ? '&fam=' + useFam : ''), !auto);
          show(d, function () { return t('done', { n: d.hops.length, t: d.target }) + (d.cached ? ' ' + t('cached', { age: ago(d.age) }) : ''); }); landed = true;
        });
      })
      .catch(function (e) {
        if (active !== ctl) return;   // the visitor went Back
        leaving();
        var halted = ctl.signal.aborted, cut = !halted && (e && e.cut || !(e && e.say));   // ended without a word from the server
        if ((halted || cut) && liveN && last && last.type === 'start') {   // keep what was found; Back returns to the earlier result
          var found = Object.assign({}, last, { stopped: true, cut: cut, private: privateTrace }); delete found.type;
          cmpWith = null; visit(found, location.pathname, !auto); render(found, false); scrollTo($('story'), 'start'); landed = true;
          return setStatus(function () { return t(cut ? 'e_cut' : 'stopped', { t: target }); }, cut);
        }
        cmpWith = previousCmp;
        if (previous) {
          render(previous, first);
          if (vs) host.value = previous.target;
        } else showHome();
        if (!first) scrollTo(vs ? $('story') : host, vs ? 'start' : 'center');
        if (ctl.signal.aborted) return setStatus(function () { return t('stopped', { t: target }); });
        setStatus(problem(e), e && e.about || true); if (typing && e && e.about === 'host') host.focus({ preventScroll: true }); if (e && e.retry) cooldown(e.say, e.retry); })
      .then(function () {
        if (active !== ctl) return;
        active = null; idle(); $('runstop').hidden = true;
        if (landed && !asked && (waiting || document.activeElement === go)) $('story').focus({ preventScroll: true });   // on to the result, not left above it
        else if (waiting) (asked && !asked.disabled && asked.offsetParent ? asked : !go.disabled ? go : $('runnote')).focus({ preventScroll: true });
      });
  }
  function openSaved(rid, vsId, back) {
    var ticket = ++opening; loading = true;
    go.disabled = true; setStatus(function () { return t('loading_saved'); }); progress(true);
    var older = vsId ? getJSON('api/r/' + encodeURIComponent(vsId)).then(function (x) { return x.ok ? x.j : null; }, function () { return null; }) : Promise.resolve(null);
    Promise.all([getJSON('api/r/' + encodeURIComponent(rid)), older]).then(function (both) {
      if (ticket !== opening) return;
      var x = both[0];
      if (!x.ok || !x.j.hops) throw told(function () { return errText(x.j) + (x.j.retry ? ' ' + t('retry_in', { s: t('sec', { n: x.j.retry }) }) : ''); });
      var d = x.j;
      return (vsId ? Promise.resolve(both[1]) : earlier(d)).then(function (old) {
        if (ticket !== opening) return;
        host.value = d.target; cmpWith = old; visit(d, old && !vsId ? '?r=' + d.id + '&vs=' + old.id : location.href, false);
        show(d, function () { return t('saved', { t: d.target, when: localTime(d.time) }); });
      });
    }).catch(function (e) {
        if (ticket !== opening) return;
        if (!last || back) showHome();   // never leave another trace under this address
        setStatus(problem(e), true); })
      .then(function () { if (ticket === opening) idle(); });
  }
  f.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!active) return start(host.value);
    if (Date.now() - startedAt > 700) active.abort();   // a double click on Trace is not a wish to stop
  });
  $('livestop').addEventListener('click', function () { if (active) active.abort(); });
  $('runstop').addEventListener('click', function () { if (active && Date.now() - startedAt > 700) active.abort(); });
  host.addEventListener('keydown', function (e) { if (e.key === 'Enter' && active) e.preventDefault(); });   // nor is Enter in the field
  go.addEventListener('keydown', function (e) { if (e.key === 'Enter' && active && (e.repeat || (pressed && Date.now() - startedAt < 1500))) e.preventDefault(); });   // or a second Enter, now that the button holds the focus: Space and a click still stop
  document.addEventListener('keydown', function (e) {
    if (e.key === '/' && $('lg').hidden && document.activeElement !== host && !/input|textarea|select/i.test(document.activeElement.tagName)) { e.preventDefault(); host.focus(); host.select(); }
  });

  applyLang();
  if (!root.classList.contains('compact')) showHome();
  fetch('api/info').then(function (r) { return r.json(); }).then(function (i) {
    SRC.asn = i.asn || ''; SRC.label = i.label || ''; SRC.city = i.city || ''; SRC.you = i.you || ''; SRC.youInfo = i.you_info || null; SRC.cables = !!i.cables;
    if (i.version) { var v = $('ver'); v.innerHTML = '<a href="https://github.com/mhmtkcn/menzil/releases">Menzil v' + esc(i.version) + '</a>'; v.hidden = false; }
    if (typeof i.traces === 'number') { showCount(i.traces, Math.max(0, i.traces - 400)); traces = i.traces; }
    if (i.contact) CONTACT = /^[^\s@\/]+@[^\s@\/]+$/.test(i.contact) ? 'mailto:' + i.contact : /^https:\/\//.test(i.contact) ? i.contact : CONTACT;
    $('fam').hidden = !i.ipv6;
    $('measuredInfo').hidden = $('measuredKey').hidden = !i.ipmap; infoDone = true;
    applyLang();
    if (i.locations && i.locations.length) {
      import('./looking-glass.js').then(({ mount }) => {
        mount(i.locations, { $, solve, copy, t, applyLang, utc, resize: () => { if (map) { map.invalidateSize(); if (drawMap.missed && (last || example)) drawMap(last || example, true); } } });
        if (i.map === false) { $('lg-mode').click(); $('modes').hidden = true; }
      }).catch(() => setStatus(() => t('e_unexpected'), true));
    }
    if (wantMe) { if (SRC.you) start(SRC.you, '', null, true); else showHome(); }
  }).catch(function () { infoDone = true; drawMyIp(); if (wantMe) showHome(); });
  var P = new URLSearchParams(location.search), wantMe = false;
  setFam({ '4': '4', '6': '6' }[P.get('fam')] || '');
  if (P.get('r')) openSaved(P.get('r'), P.get('vs'));
  else if (P.get('host')) start(P.get('host'), null, null, true);
  else if (P.has('me')) wantMe = true;
  else if (P.has('example')) openExample(false);
  else host.focus();
})();

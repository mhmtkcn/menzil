import { summarize, changes, anycast } from './insights.js';
// Optional panel. Only the operator's published locations supply request paths.
const queries = {
  ping: ['Ping', '1.1.1.1'],
  mtr: ['MTR', '1.1.1.1'],
  compare: ['BGP × Traceroute', '1.1.1.1'],
  traceroute: ['Traceroute', '2606:4700:4700::1111'],
  bgp_route: ['BGP route', '1.1.1.0/24'],
  bgp_aspath: ['BGP AS path', '13335'],
  bgp_community: ['BGP community', '64500:100'],
};

async function request(url, signal, body) {
  const options = { signal, mode: 'same-origin', redirect: 'error', cache: 'no-store' };
  if (body) Object.assign(options, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  });
  const response = await fetch(url, options);
  const data = await response.json().catch(() => null);
  if (!response.ok || !data || data.level === 'danger' || data.level === 'warning') {
    const error = new Error(data?.error || data?.detail || data?.output || 'HTTP ' + response.status);
    if (response.status === 403 && data?.code === 'pow') error.retryPuzzle = true;
    throw error;
  }
  return data;
}

async function query(site, type, target, family, solve, signal) {
  const api = site.base + 'api/';
  if (site.driver === 'hg1') {
    return request(api + 'query/', signal, {
      query_location: site.id, query_type: type, query_target: target, query_vrf: site.vrf
    });
  }
  if (site.driver === 'hg3') {
    return request(api + 'query', signal, {
      queryLocation: site.id, queryType: site.directives[type], queryTarget: target, queryVariables: {}
    });
  }
  const args = new URLSearchParams({ type, target });
  if (site.driver === 'router') args.set('site', site.id);
  if (family) args.set('fam', family);
  // A concurrent location can raise the visitor's puzzle difficulty.
  for (let attempt = 0; ; attempt++) {
    args.set('pow', await solve(await request(api + 'challenge', signal)));
    try {
      return await request(api + 'lg?' + args, signal);
    } catch (e) {
      if (!e.retryPuzzle || attempt >= 2 || signal.aborted) throw e;
    }
  }
}

function format(data, t) {
  if (data.paths?.length || data.prefixes?.length) {
    return [...(data.prefixes || []), ...(data.paths || []).map(p => 'AS path   ' + p.join(' '))].join('\n');
  }
  if (data.rtt) return 'RTT (ms)   ' + [data.rtt.best, data.rtt.avg, data.rtt.worst].join(' / ');
  if (data.hops) {
    return ['Hop   IP   AS / IXP / CC   Loss   Best / Avg / Worst (ms)', ...data.hops.map(h =>
      [h.hop, h.ip || '*', h.as || h.asn || '', h.ix?.name || '', h.geo?.countryCode || '', (h.loss ?? '—') + '%', [h.best, h.avg, h.worst].map(x => x ?? '—').join(' / ')].join('   ')
    )].join('\n');
  }
  if (data.routes) {
    if (!data.routes.length) return t('lg_empty');
    const lines = data.routes.map(r => [
      (r.best ? '★ ' : '') + r.prefix, r.next_hop && 'Next hop  ' + r.next_hop,
      'AS path   ' + (r.as_path.join(' ') || '—'),
      r.rpki && 'RPKI      ' + r.rpki,
      r.local_pref != null && 'Local preference   ' + r.local_pref,
      r.med != null && 'MED   ' + r.med,
      r.communities.length && 'Communities   ' + r.communities.join(' ')
    ].filter(Boolean).join('\n'));
    if (data.truncated) lines.push(t('lg_limited'));
    return lines.join('\n\n');
  }
  if (data.output == null) throw new Error(t('e_unexpected'));
  return typeof data.output === 'string' ? data.output : JSON.stringify(data.output, null, 2);
}

export function mount(sites, { $, solve, copy, t, applyLang, utc, resize }) {
  sites = sites.map(s => ['menzil', 'router'].includes(s.driver) &&
    s.queries.includes('traceroute') && s.queries.includes('bgp_route') ?
    { ...s, queries: [...s.queries, 'compare'] } : s);
  const root = $('lg');
  root.innerHTML = `
    <h1 data-t="lg_title"></h1><p class="sub" data-t="lg_sub"></p>
    <form class="card" autocomplete="off">
      <fieldset>
        <label><span data-t="lg_type"></span><select id="lg-kind"></select></label>
        <label><span data-t="lg_target"></span><input id="lg-target" required maxlength="253" spellcheck="false"></label>
        <label id="lg-family">IP<select><option value="">Auto</option><option value="4">IPv4</option><option value="6">IPv6</option></select></label>
        <div id="lg-sources"></div>
        <button type="button" class="iconbtn" id="lg-add" data-t="lg_compare"></button>
        <button class="go" type="submit" data-t="lg_run"></button>
      </fieldset>
      <button class="iconbtn" type="button" id="lg-stop" data-t="lg_stop" hidden></button>
    </form>
    <div class="tools">
      <label><input type="checkbox" id="lg-save"><span data-t="lg_save"></span></label>
      <button class="iconbtn" id="lg-clear" data-t="lg_clear"></button>
      <button class="iconbtn" id="lg-export" hidden data-t="lg_export"></button>
    </div>
    <p id="lg-summary" role="status"></p>
    <div id="lg-results" aria-live="polite"></div>
    <details hidden><summary data-t="lg_history"></summary><div class="tools"></div></details>`;
  const fields = root.querySelector('fieldset'), kind = $('lg-kind'), target = $('lg-target');
  const sources = $('lg-sources'), results = $('lg-results'), add = $('lg-add');
  const family = $('lg-family'), history = root.querySelector('details');
  const selected = () => Array.from(sources.querySelectorAll('select'), s => sites[Number(s.value)]);
  const available = () => sites.filter(site => site.queries.includes(kind.value));
  for (const [key, [name]] of Object.entries(queries)) {
    if (sites.some(s => s.queries.includes(key))) kind.add(new Option(name, key));
  }
  function drawSources(chosen) {
    const options = available();
    if (!chosen.length) chosen = [options[0]];
    sources.replaceChildren();
    chosen.forEach((site, index) => {
      const row = document.createElement('div');
      row.innerHTML = '<label><span data-t="lg_location"></span><select></select></label>';
      row.querySelector('span').textContent = t('lg_location');
      const select = row.querySelector('select');
      for (const s of options) {
        const opt = new Option(s.label + (s.vrf === 'global' ? '' : ' · ' + s.vrf), sites.indexOf(s), false, s === site);
        opt.disabled = site !== s && chosen.includes(s);
        select.add(opt);
      }
      select.onchange = () => drawSources(selected());
      if (chosen.length > 1) {
        const remove = document.createElement('button');
        remove.type = 'button';
        remove.className = 'iconbtn';
        remove.textContent = '−';
        remove.setAttribute('aria-label', '− ' + site.label);
        remove.onclick = () => drawSources(chosen.filter((_, i) => i !== index));
        row.append(remove);
      }
      sources.append(row);
    });
    add.hidden = chosen.length >= Math.min(3, options.length);
    family.hidden = kind.value === 'bgp_route' || (kind.value.startsWith('bgp_') ?
      chosen.some(s => s.driver !== 'router') : chosen.some(s => s.driver.startsWith('hg')));
    const bgp = kind.value.startsWith('bgp_'), select = family.querySelector('select');
    select.options[0].disabled = bgp;
    if (bgp && !family.hidden && !select.value) select.value = '4';
  }
  add.onclick = () => drawSources([...selected(), available().find(s => !selected().includes(s))]);
  kind.onchange = () => {
    target.placeholder = queries[kind.value][1];
    drawSources(selected().filter(s => s.queries.includes(kind.value)));
  };
  kind.onchange();
  function switchMode(lg) {
    root.hidden = !lg;
    document.querySelector('main').hidden = lg;
    document.querySelector('footer').hidden = lg;
    $('lg-mode').setAttribute('aria-pressed', String(lg));
    $('map-mode').setAttribute('aria-pressed', String(!lg));
    if (!lg) resize();
    (lg ? target : $('host')).focus();
  }
  $('modes').hidden = false;
  $('lg-mode').onclick = () => switchMode(true);
  $('map-mode').onclick = () => switchMode(false);
  applyLang();

  const storeKey = 'menzil:lg:' + location.pathname;
  const save = $('lg-save'), download = $('lg-export'), summary = $('lg-summary');
  let past = [];
  try {
    const stored = JSON.parse(localStorage.getItem(storeKey));
    if (Array.isArray(stored)) { past = stored.slice(-40); save.checked = true; }
  } catch {}
  function persist() {
    try {
      if (save.checked) localStorage.setItem(storeKey, JSON.stringify(past));
      else localStorage.removeItem(storeKey);
    } catch { summary.textContent = t('lg_storage'); }
  }
  save.onchange = () => { if (!save.checked) past = []; persist(); };
  $('lg-clear').onclick = () => {
    past = [];
    persist();
    history.querySelector('div').replaceChildren();
    history.hidden = true;
    summary.textContent = t('lg_clear') + ' ✓';
  };
  function diagram(card, label, path) {
    const row = document.createElement('div');
    row.className = 'lg-path';
    row.textContent = label + ' ';
    for (const asn of path.slice(0, 64)) {
      const node = document.createElement('span');
      node.textContent = 'AS' + asn;
      if (row.childElementCount) row.append(' → ');
      row.append(node);
    }
    if (path.length > 64) row.append(' …');
    card.querySelector('pre').before(row);
  }
  async function run(site, type, value, fam, controller) {
    const card = document.createElement('article');
    card.className = 'card';
    card.innerHTML = '<strong></strong><small></small><pre></pre><button class="iconbtn" hidden></button>';
    const heading = site.label + ' · ' + site.vrf + ' · ' + queries[type][0] + ' · ' + value;
    card.querySelector('strong').textContent = heading;
    const pre = card.querySelector('pre'), button = card.querySelector('button');
    pre.textContent = t('lg_wait');
    results.append(card);
    const timer = setTimeout(() => controller.abort('timeout'), 245000);
    try {
      const paired = type === 'compare';
      const data = await query(site, paired ? 'traceroute' : type, value, fam, solve, controller.signal);
      let bgp, warning;
      if (paired && data.ip) {
        try { bgp = await query(site, 'bgp_route', data.ip, '', solve, controller.signal); }
        catch (e) {
          if (controller.signal.aborted) throw e;
          warning = e.message;
        }
      }
      const subtitle = [site.driver.startsWith('hg') ? 'Hyperglass' : 'Menzil',
        data.collected ? t('lg_snapshot') : data.cached ? t('lg_cached') :
          type.startsWith('bgp_') ? queries[type][0] : t('lg_live'),
        data.collected || data.time ? utc(data.collected || data.time) : data.timestamp,
        data.ip].filter(Boolean).join(' · ');
      card.querySelector('small').textContent = subtitle;
      const info = summarize(site, data, bgp);
      const key = JSON.stringify([site.base, site.id, site.vrf, site.label, type, value, fam]);
      const notes = [];
      if (paired) notes.push(t('lg_' + (info.comparison || 'unknown')));
      if (warning) notes.push(warning);
      if (info.via.length) notes.push(t('lg_detour') + ' · ' + info.via.join(', '));
      if (info.observed.length) diagram(card, t('lg_observed'), info.observed);
      for (const path of info.paths.slice(0, 5)) if (path.length) diagram(card, 'BGP', path);
      const time = new Date().toISOString();
      const previous = past.filter(p => p?.key === key && p.ip === info.ip).reverse();
      for (const old of previous.slice(0, 3)) {
        const diff = changes(old, info);
        const detail = [old.time, diff.changed && t('lg_changed'),
          diff.delta != null && 'Δ RTT ' + (diff.delta > 0 ? '+' : '') + diff.delta + ' ms'].filter(Boolean);
        if (detail.length > 1) notes.push(detail.join(' · '));
      }
      if (save.checked && (info.links.length || info.route.length || info.avg != null)) {
        past.push({key, time, ip: info.ip, route: info.route, links: info.links, avg: info.avg});
        past = past.slice(-40);
        persist();
      }
      if (bgp?.collected) notes.push(t('lg_snapshot') + ' · ' + utc(bgp.collected));
      pre.textContent = [...notes, format(data, t), bgp && format(bgp, t)].filter(Boolean).join('\n\n');
      const raw = [data.output, bgp?.output].filter(x => typeof x === 'string').join('\n\n');
      if (raw && (data.hops || data.rtt || data.paths || data.prefixes || bgp?.paths || bgp?.prefixes)) {
        const details = document.createElement('details');
        const label = document.createElement('summary'), text = document.createElement('pre');
        label.textContent = t('lg_raw');
        text.textContent = raw;
        details.append(label, text);
        pre.after(details);
      }
      button.textContent = t('lg_copy');
      button.hidden = false;
      button.onclick = () => copy([heading, subtitle, pre.textContent].join('\n'));
      return {heading, location: site.label, subtitle, time, notes, info, data, bgp};
    } catch (error) {
      pre.textContent = controller.signal.reason === 'timeout' ? t('lg_timeout') :
        controller.signal.aborted ? t('lg_cancelled') : error instanceof TypeError ? t('e_unreachable') : error.message;
      pre.style.color = 'var(--warn-ink)';
      return {heading, error: pre.textContent};
    } finally {
      clearTimeout(timer);
    }
  }
  fields.form.onsubmit = async event => {
    event.preventDefault();
    const value = target.value.trim(), type = kind.value, chosen = selected();
    if (!value || fields.disabled) return;
    const fam = family.hidden ? '' : family.querySelector('select').value;
    const controllers = chosen.map(() => new AbortController());
    const stop = $('lg-stop');
    stop.onclick = () => controllers.forEach(c => c.abort());
    stop.hidden = false;
    fields.disabled = true;
    history.hidden = true;
    results.replaceChildren();
    summary.textContent = '';
    download.hidden = true;
    download.onclick = null;
    // One request per agent at a time. Independent locations may finish in any order.
    const chains = new Map();
    const report = await Promise.all(chosen.map((s, i) => {
      const key = s.driver === 'menzil' ? s.base : i;
      const job = (chains.get(key) || Promise.resolve()).then(() => run(s, type, value, fam, controllers[i]));
      chains.set(key, job);
      return job;
    }));
    const valid = report.filter(r => r.info);
    const findings = [];
    for (const [i, a] of valid.entries()) for (const b of valid.slice(i + 1)) {
      if (anycast(a.info, b.info)) findings.push(t('lg_anycast') + ' · ' + a.info.ip + ' · ' +
        a.location + ' / ' + b.location);
    }
    if (findings.length) summary.textContent = findings.join(' · ');
    download.hidden = false;
    download.onclick = () => {
      const file = new Blob([JSON.stringify({findings, report}, null, 2)], {type:'application/json'});
      const a = document.createElement('a');
      a.download = 'menzil-' + Date.now() + '.json';
      a.href = URL.createObjectURL(file);
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    };
    fields.disabled = false;
    stop.hidden = true;
    const item = document.createElement('button');
    item.className = 'iconbtn';
    item.textContent = queries[type][0] + ' · ' + value;
    item.onclick = () => {
      kind.value = type; target.value = value; kind.onchange(); drawSources(chosen);
      family.querySelector('select').value = fam;
      target.focus();
    };
    const list = history.querySelector('div');
    list.prepend(item);
    if (list.children.length > 8) list.lastChild.remove();
    history.hidden = false;
  };
}

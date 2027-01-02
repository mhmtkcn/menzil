// Served only by browser_smoke.py, before the production scripts.
(() => {
  const saved = new Map();
  let count = 0, challenges = 0, fam, limit = false;
  const node = id => document.getElementById(id);
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const assert = (ok, why) => { if (!ok) throw new Error(why); };
  const geo = cc => ({ lat: cc === 'BR' ? -23 : 25, lon: cc === 'BR' ? -46 : -80,
    label: cc, countryCode: cc, method: 'measured' });
  let sent;
  const locations = [
    { label: 'West', driver: 'hg1', id: 'west', base: '/routers/', vrf: 'global', queries: ['bgp_route'] },
    { label: 'East', driver: 'menzil', base: './', vrf: 'global', queries: ['bgp_route'] }
  ];
  window.fetch = async (url, options) => {
    if (url === '/routers/api/query/') {
      sent = JSON.parse(options.body);
      return Response.json({ output: '<b>example</b>', cached: true });
    }
    if (url === './api/challenge') return Response.json({ bits: 0, challenge: 'fixture' });
    if (url.startsWith('./api/lg?')) return Response.json({ collected: 1700000000,
      routes: [{ prefix: '192.0.2.0/24', as_path: [64500], communities: ['64500:7'] }] });
    if (url === 'api/info') return Response.json({ you: '192.0.2.4', ipv6: true, locations });
    if (url === 'example.json') return Response.json({ target: 'example.net', ip: '192.0.2.9', source: { ip: '192.0.2.5', geo: geo('BR') }, time: 1700000000, hops: [{ hop: 1, ip: '192.0.2.9', avg: 9, best: 9, geo: geo('US') }] });
    if (url === 'api/challenge') { challenges++; return Response.json({ bits: 0, challenge: 'fixture' }); }
    if (url === 'api/r/zzzzzzzzzz') return Response.json({ code: 'no_result' }, { status: 404 });
    if (url.startsWith('api/r/')) return Response.json(saved.get(url.slice(6)));
    const q = new URL(url, location.href).searchParams;
    fam = q.get('fam');
    if (limit) return Response.json({ code: 'limit_you', retry: 1 }, { status: 429 });
    if (q.get('host') === 'slow.example') {   // answers one hop, then nothing more
      const line = obj => new TextEncoder().encode(JSON.stringify(obj) + '\n');
      return new Response(new ReadableStream({ start(c) {
        c.enqueue(line({ type: 'start', target: 'slow.example', ip: '192.0.2.8', source: { ip: '192.0.2.5', geo: geo('BR') } }));
        c.enqueue(line({ type: 'hops', hops: [{ hop: 1, ip: '192.0.2.3', geo: geo('US'), loss: 0, avg: 80, best: 79, worst: 81 }] }));
      } }), { headers: { 'Content-Type': 'application/x-ndjson' } });
    }
    if (q.get('host') === 'cut.example') {   // the connection ends after one hop
      const line = obj => new TextEncoder().encode(JSON.stringify(obj) + '\n');
      return new Response(new ReadableStream({ start(c) {
        c.enqueue(line({ type: 'start', target: 'cut.example', ip: '192.0.2.8', source: { ip: '192.0.2.5', geo: geo('BR') } }));
        c.enqueue(line({ type: 'hops', hops: [{ hop: 1, ip: '2600:1700:abcd:1230:9c4f:12ab:34cd:56ef', name: 'edge-1.example.net', as: 'AS64500 Example Telecommunications Ltd', geo: { ...geo('US'), label: 'Example City, Example Province, US' },
          loss: 0, avg: 314.5, best: 292.3, worst: 358.8, jitter: 33.3, cable: { from: 0, land: true, guesses: [{ id: 'a', name: 'Example-1', from: 'Example Beach, United States', to: 'Example Bay, United Kingdom' }, { name: 'Example-2' }] } }] }));
        setTimeout(() => c.close(), 50);
      } }), { headers: { 'Content-Type': 'application/x-ndjson' } });
    }
    if (q.get('host') === 'early.example') {   // one address, no reply times yet
      const line = obj => new TextEncoder().encode(JSON.stringify(obj) + '\n');
      return new Response(new ReadableStream({ start(c) {
        c.enqueue(line({ type: 'start', target: 'early.example', ip: '192.0.2.8', source: { ip: '192.0.2.5', geo: geo('BR') } }));
        c.enqueue(line({ type: 'hops', hops: [{ hop: 1, ip: '192.0.2.3', geo: geo('US') }] }));
      } }), { headers: { 'Content-Type': 'application/x-ndjson' } });
    }
    if (q.get('host') === 'two.example') {   // as saved before 2027: a late hop without a location was drawn beside hop 1
      const ip = fam === '6' ? '2001:db8::9' : '192.0.2.9', late = fam === '6' ? 30 : 11.9;
      return Response.json({ target: 'two.example', ip, cycles: 3, time: 1700000000, source: { ip: '192.0.2.5', geo: geo('BR') }, hops: [
        { hop: 1, ip: '192.0.2.3', geo: geo('US'), loss: 0, avg: 0.3, best: 0.2, worst: 0.4 },
        { hop: 2, ip, geo: { ...geo('US'), method: 'estimated', detail: 'near hop 1' }, why: { kind: 'timing', hop: 1, method: null, label: null }, loss: 0, avg: late, best: late, worst: late, jitter: 1 }] });
    }
    if (q.get('host') === 'proxy.example') return new Response('<html>', { status: 200 });
    if (q.get('host') === 'offline.example') throw new TypeError('Failed to fetch');
    if (q.get('host') === 'typo') return Response.json({ code: 'bad_host', error: 'bad' }, { status: 400 });
    const ip = q.has('me') ? '192.0.2.4' : '192.0.2.1';
    const d = { target: q.get('host') || ip, ip, private: q.has('private'), cycles: 3,
      time: 1700000000 + (++count * 86400), source: { ip: '192.0.2.5', geo: geo('BR') },
      hops: [{ hop: 1, ip: '192.0.2.3', geo: geo('US'), loss: 33.3, avg: 80, best: 79, worst: 81, asn: 'AS64500' },
             { hop: 2, ip, geo: geo('BR'), loss: count === 2 ? 33.3 : 0, avg: 130 + count, best: 125, worst: 140, jitter: 5 }] };
    if (!d.private) {
      d.id = 'aaaaaaaaa' + String.fromCharCode(96 + count);
      saved.set(d.id, d);
    }
    if (count !== 1) return Response.json(d);
    const line = obj => new TextEncoder().encode(JSON.stringify(obj) + '\n');
    return new Response(new ReadableStream({
      start(controller) {
        controller.enqueue(line({ ...d, type: 'start' }));
        controller.enqueue(line({ type: 'hops', hops: d.hops.slice(0, 1) }));
        setTimeout(() => {
          controller.enqueue(line({ type: 'done', result: d }));
          controller.close();
        }, 400);
      }
    }), { headers: { 'Content-Type': 'application/x-ndjson' } });
  };
  const uncaught = [];
  window.addEventListener('error', e => uncaught.push(e.message));
  window.addEventListener('unhandledrejection', e => uncaught.push(String(e.reason)));
  window.addEventListener('load', async () => {
    try {
      await wait(100);
      assert(challenges === 0, 'idle browser work');
      assert(node('map').querySelector('.pin.dst') && node('excap').textContent.includes('example.net'), 'example map');
      node('go').click();
      assert(/^Enter a hostname/.test(node('status').textContent), 'an empty field gets the page\'s own message');
      node('host').value = 'https://example.com/test?q=secret';
      node('host').focus(); node('go').click();
      const second = new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true });
      node('go').dispatchEvent(second); assert(second.defaultPrevented, 'a second Enter does not stop the trace');
      await wait(150);
      assert(document.activeElement === node('go'), 'stray keys cannot change the address during a trace');
      assert(node('results').classList.contains('live') && node('map').querySelector('.pin'), 'live map');
      const stop = node('livestop').getBoundingClientRect();
      assert(stop.height > 0 && node('livetext').textContent.includes('1 hop'), 'progress and Stop stay with the map');
      assert(!node('tbody').children.length, 'no table rebuild while streaming');
      await wait(400);
      assert(node('tbody').children.length === 3, 'completed hops');
      assert(document.activeElement === node('story'), 'focus moves on to the result');
      assert(node('tbody').textContent.includes('🇺🇸'), 'per-hop flag');
      assert(!node('tbody').querySelector('.loss-bad'), 'harmless loss is not red');
      assert(node('probes').textContent.includes('3') && node('story').querySelector('.tgt').textContent === 'example.com', 'target and probes');
      assert(node('story').textContent.includes('intermediate hops'), 'intermediate replies');
      assert(challenges === 1, 'one challenge per trace');
      assert(!node('txt').textContent, 'lazy report');
      history.back(); await wait(150);
      assert(node('results').classList.contains('example') && !location.search, 'Back to the start page');
      history.forward(); await wait(150);
      assert(node('tbody').children.length === 3 && location.search === '?r=aaaaaaaaaa' && count === 1, 'Forward without new probes');
      history.replaceState({ n: 1 }, '', '?r=zzzzzzzzzz'); history.pushState({ n: 2 }, '', '?r=aaaaaaaaaa');
      history.back(); await wait(100);
      assert(node('results').classList.contains('example'), 'an expired trace does not show another one');
      history.forward(); await wait(150);
      assert(node('tbody').children.length === 3, 'saved trace reopens');
      node('report').open = true; await wait(50);
      assert(node('txt').textContent.includes('example.com'), 'report on demand');
      node('report').open = false;
      assert(node('host').value === 'example.com', 'URL');
      assert(node('borders').textContent.includes('2 country changes'), 'borders');
      const before = location.href;
      node('host').value = 'typo'; node('go').click(); await wait(50);
      assert(!node('results').hidden && node('tbody').children.length === 3 && location.href === before, 'typo keeps the result');
      assert(node('host').getAttribute('aria-invalid') === 'true', 'typo is reported');
      node('host').value = '   '; node('go').click(); await wait(50);
      assert(/^Enter a hostname/.test(node('status').textContent), 'spaces ask for an address');
      node('host').value = 'offline.example'; node('go').click(); await wait(50);
      assert(/Check your connection/.test(node('status').textContent), 'a lost connection is explained');
      assert(!node('f').classList.contains('invalid'), 'a lost connection does not blame the address');
      node('host').value = 'proxy.example'; node('go').click(); await wait(50);
      assert(location.href === before && /Unexpected response/.test(node('status').textContent), 'a reply that is not a trace changes nothing');
      node('host').value = 'slow.example'; node('go').click(); await wait(100);
      assert(node('livelist').children.length === 1 && document.querySelector('.chip').disabled, 'live hop list');
      history.back(); await wait(150);
      assert(location.href === before && node('story').querySelector('.tgt').textContent === 'example.com', 'Back during a trace only cancels it');
      node('host').value = 'slow.example'; node('go').click(); await wait(100);
      node('livestop').click(); await wait(100);
      assert(node('tbody').children.length === 2 && node('story').textContent.includes('You stopped'), 'Stop keeps the hops found');
      assert(!location.search && document.querySelector('[data-act=link]').hidden, 'a stopped trace has no link');
      history.back(); await wait(150);
      assert(location.href === before, 'Back returns to the earlier result');
      node('host').value = 'cut.example'; node('go').click(); await wait(250);
      assert(node('tbody').children.length === 2 && /connection dropped/.test(node('story').textContent) && /connection dropped/.test(node('status').textContent), 'a lost connection keeps the hops found');
      assert(node('tbody').querySelector('.name wbr') && node('tbody').querySelector('.name').textContent === 'edge-1.example.net', 'router names break at dots');
      for (const lang of ['tr', 'es', 'pt', 'en']) {
        node('lang').value = lang; node('lang').dispatchEvent(new Event('change')); await wait(20);
        const hold = node('tbody').closest('div');
        assert(hold.scrollWidth <= hold.clientWidth + 1, 'a long hop fits its table ' + lang + ' ' + hold.scrollWidth + '/' + hold.clientWidth);
      }
      history.back(); await wait(150);
      assert(location.href === before, 'Back after a lost connection');
      node('host').value = 'early.example'; node('go').click(); await wait(100);
      node('livestop').click(); await wait(100);
      assert(/You stopped this trace before/.test(node('story').textContent) && !/not reached/.test(node('results').textContent), 'an early stop is not reported as unreachable');
      history.back(); await wait(150);
      node('host').value = 'two.example'; node('go').click(); await wait(150);
      assert(/location is unknown.*up to about 1,200 km/.test(node('story').textContent) && !/Miami/.test(node('story').textContent), 'a late hop is not placed by guesswork');
      assert(!node('map').querySelector('.pin.dst') && !node('summary').textContent.includes('km'), 'no pin or path length for an unknown place');
      node('dual').click(); await wait(150);
      assert(node('story').textContent.includes('IPv4 was 18.1 ms faster than IPv6'), 'the summary says which version was faster');
      assert(!node('cmp').hidden && node('cmp').textContent.includes('2 hops') && node('cmp').textContent.includes('location unknown') && !node('cmp').textContent.includes('→ 2'), 'the comparison answers once');
      assert(node('cmp').getBoundingClientRect().top < node('summary').getBoundingClientRect().top, 'the comparison comes before the facts');
      node('story').querySelector('.seecmp').click();
      assert(document.activeElement === node('cmp'), 'the summary leads to the comparison');
      history.back(); await wait(150); history.back(); await wait(150);
      assert(location.href === before, 'Back after a comparison');
      assert(node('map').querySelector('.pin') && node('whole').hidden, 'the page moving the map is not the visitor leaving the route');
      // CI runs on a fast clock that may skip animation frames, so the map moves at once until the popup position is checked.
      const media = window.matchMedia, pan = L.Map.prototype.panBy;
      window.matchMedia = q => /reduced-motion/.test(q) ? { matches: true } : media.call(window, q);
      L.Map.prototype.panBy = function (by, how) { return pan.call(this, by, { ...how, animate: false }); };
      const pick = node('tbody').children[1].querySelector('button.hopnum');
      pick.focus(); pick.click(); await wait(50);
      assert(pick.closest('tr').getAttribute('aria-current') === 'true' && /Hop 1/.test(node('say').textContent), 'the picked hop is marked and announced');
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(300);
      assert(!node('tbody').querySelector('.picked'), 'Escape closes the popup');
      await wait(300);
      const pinIcon = node('map').querySelector('.leaflet-marker-icon');
      pinIcon.click(); await wait(300);
      const popup = () => [...document.querySelectorAll('.leaflet-popup')].pop();
      const gap = Math.round(popup().getBoundingClientRect().top - node('map').getBoundingClientRect().top);
      assert(gap >= -1, 'the popup stays inside the map: top at ' + gap + ', height ' + popup().offsetHeight);
      assert(getComputedStyle(popup().querySelector('.picked')).fontWeight === '400', 'marking a hop does not widen its popup');
      const close = popup().querySelector('.leaflet-popup-close-button');
      close.focus(); close.click();
      assert(document.activeElement.classList.contains('leaflet-marker-icon'), 'closing a popup leads back to its pin');
      const mapPin = document.activeElement;
      mapPin.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true })); await wait(50);
      assert(popup().contains(document.activeElement), 'a pin opened from the keyboard leads into its popup');
      const zoom = document.querySelector('.leaflet-control-zoom'), zb = zoom.getBoundingClientRect(), pb = popup().getBoundingClientRect();
      assert(getComputedStyle(zoom).visibility === 'hidden' || pb.left >= zb.right || pb.top >= zb.bottom, 'the zoom buttons do not cover the popup');
      document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(50);
      assert(document.activeElement === mapPin, 'Escape leads back to the pin');
      window.matchMedia = media; L.Map.prototype.panBy = pan;
      await wait(300);
      pick.click(); await wait(700);
      const fading = document.querySelector('.leaflet-popup .totable');
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      fading.click();
      assert(document.activeElement.closest('#tbody'), 'the table button works while its popup fades');
      pick.click(); await wait(700);
      node('lang').value = 'tr'; node('lang').dispatchEvent(new Event('change')); node('theme').click(); await wait(50);
      assert(node('tbody').querySelectorAll('.picked').length === 1 && document.querySelector('.leaflet-popup .totable'), 'language and theme keep the picked hop');
      assert([...document.querySelectorAll('.leaflet-popup-close-button')].pop().getAttribute('aria-label') === 'Kapat', 'the popup close button is translated');
      assert(node('backhop').hidden === (innerWidth >= 1360), 'the way back to the table survives a language change');
      node('theme').click(); node('lang').value = 'en'; node('lang').dispatchEvent(new Event('change'));
      document.querySelector('.leaflet-popup .totable').click();
      assert(document.activeElement.closest('#tbody'), 'the popup leads back to the table');
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      const wheel = new WheelEvent('wheel', { deltaY: 100, bubbles: true, cancelable: true });
      node('map').dispatchEvent(wheel);
      assert(!wheel.defaultPrevented && node('maphint').classList.contains('on'), 'the wheel scrolls the page past the map');
      const face = (el, size, weight) => { const c = getComputedStyle(el); return c.fontSize === size && c.fontWeight === weight; };
      assert(face(node('go'), '15px', '650') && face(document.querySelector('[data-act=again]'), '13px', '500') && face(document.querySelector('#export summary'), '13px', '500'), 'button fonts');
      assert(node('map').getAttribute('role') === 'region' && node('map').getAttribute('aria-label'), 'the map has a name');
      assert(node('host').clientWidth > 180, 'target field is usable');
      const frame = node('tbody').closest('div');
      assert(frame.scrollWidth <= frame.clientWidth + 1, 'hops fit without sideways scrolling');
      assert(node('map').querySelector('.pin.both'), 'start and destination share a pin');
      const again = document.querySelector('[data-act=again]');
      assert(/2023/.test(node('story').querySelector('.ran').textContent) && /years? ago/.test(node('story').querySelector('.ran').textContent), 'a result shows its age');
      limit = true; again.click();
      assert(!node('runnote').hidden && !node('runstop').hidden, 'a run beside the result reports there');
      await wait(100);
      assert(node('runnote').classList.contains('err') && /Try again in/.test(node('runtext').textContent) && again.disabled && node('runstop').hidden, 'a limit is explained beside the result');
      limit = false; await wait(1200);
      assert(!again.disabled, 'the limit ends');
      again.focus(); again.click();
      assert(document.activeElement === node('runstop'), 'focus waits on Stop');
      await wait(150);
      assert(node('runnote').hidden, 'the note leaves with the run');
      assert(document.activeElement === again, 'focus returns to Run again');
      assert(fam === '4' && document.querySelector('#fam input:checked').value === '', 'Run again keeps Auto selected');
      assert(!node('story').textContent.includes(' 0 km'), 'no fiber note for a nearby destination');
      assert(node('story').textContent.includes('33%'), 'destination replies');
      assert(!node('transport').hidden, 'timeline');
      node('play').click(); await wait(200);
      assert(location.search === '?r=aaaaaaaaaa', 'first frame');
      await wait(3400);
      assert(location.search.includes('vs=aaaaaaaaaa') && count === 2 && challenges === 11, 'replay');
      assert(node('changes').children.length > 0 && !/⇒/.test(node('changes').textContent), 'each change has its own line');
      assert(node('mapcard').nextElementSibling === node('machine'), 'Time Machine sits with the map');
      assert(node('cmp').hidden && node('changes').textContent.includes('Avg latency'), 'one place says what changed');
      assert(/within normal variation/.test(node('changes').textContent) && !node('changes').querySelector('.up, .down'), 'a change within the jitter is not coloured');
      let copied = ''; Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: x => { copied = x; return Promise.resolve(); } } });
      document.querySelector('[data-act=link]').click(); await wait(20);
      assert(/r=aaaaaaaaab&vs=aaaaaaaaaa$/.test(copied), 'the copied link keeps the comparison');
      const replayed = history.state;
      history.replaceState({ n: replayed.n }, '', '?lang=en&r=aaaaaaaaab'); history.pushState({ n: replayed.n + 1 }, '', '?r=zzzzzzzzzz');
      history.back(); await wait(250);
      assert(location.search.includes('vs=aaaaaaaaaa') && /Avg latency/.test(node('changes').textContent), 'opening a later trace shows what changed');
      assert(location.search.includes('lang=en'), 'the link keeps its language');
      history.replaceState(history.state, '', location.search.replace(/&?lang=en/, ''));
      node('clearHistory').click();
      assert(node('cmp').textContent.includes('Path'), 'a cleared timeline leaves the path to the comparison');
      node('clearHistory').click();
      const english = node('status').textContent;
      for (const lang of ['tr', 'es', 'pt', 'en']) {
        node('lang').value = lang;
        node('lang').dispatchEvent(new Event('change'));
        assert(node('borders').innerText.includes('BR'), lang);
        assert((node('status').textContent === english) === (lang === 'en'), 'the status follows the language ' + lang);
        if (lang !== 'en') assert(/\d,\d/.test(node('summary').innerText), 'decimal comma ' + lang);
        assert(document.documentElement.scrollWidth <= innerWidth + 1, 'overflow ' + lang);
      }
      document.querySelector('.traceme').click(); await wait(150);
      assert(/Private · not saved/.test(node('story').textContent) && /your connection \(/.test(node('story').textContent), 'a private trace of the visitor says so');
      assert(node('machine').hidden && !location.search && !document.title.includes('192.0.2.4'), 'privacy');
      assert(!localStorage.getItem('menzil-history:/').includes('192.0.2.4'), 'local history');
      assert([...node('chips').querySelectorAll('span')].some(x => x.textContent === 'Try:'), 'examples have their own label');
      node('chips').querySelector('.chipclear').click();
      assert(!localStorage.getItem('mtr-recent') && !node('chips').querySelector('.chip.recent'), 'recent targets can be cleared');
      node('lg-mode').click();
      node('lg-target').value = '192.0.2.0/24';
      node('lg-add').click();
      node('lg').querySelector('.go').click();
      await wait(150);
      assert(sent.query_location === 'west' && sent.query_vrf === 'global', 'router source');
      assert(sent.query_type === 'bgp_route' && sent.query_target === '192.0.2.0/24', 'route request');
      assert(node('lg-results').innerText.includes('64500:7'), 'native route');
      assert(node('lg-results').innerText.includes('<b>example</b>'), 'plain router output');
      assert(document.documentElement.scrollWidth <= innerWidth + 1, 'comparison overflow');
      node('map-mode').click();
      assert(node('lg').hidden, 'map mode');
      assert(getComputedStyle(document.querySelector('.myip .cp')).opacity === '1', 'the address copy button is visible');
      assert(!uncaught.length, 'page error: ' + uncaught[0]);
      document.title = 'PASS';
    } catch (e) { document.title = 'FAIL ' + e.message; }
  });
})();

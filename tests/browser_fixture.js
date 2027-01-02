// Served only by browser_smoke.py, before the production scripts.
(() => {
  const saved = new Map();
  let count = 0, challenges = 0;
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
    if (url === 'example.json') return Response.json({ target: 'example.net', ip: '192.0.2.9', source: { ip: '192.0.2.5', geo: geo('BR') }, hops: [{ hop: 1, ip: '192.0.2.9', avg: 9, geo: geo('US') }] });
    if (url === 'api/challenge') { challenges++; return Response.json({ bits: 0, challenge: 'fixture' }); }
    if (url === 'api/r/zzzzzzzzzz') return Response.json({ code: 'no_result' }, { status: 404 });
    if (url.startsWith('api/r/')) return Response.json(saved.get(url.slice(6)));
    const q = new URL(url, location.href).searchParams;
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
  window.addEventListener('load', async () => {
    try {
      await wait(100);
      assert(challenges === 0, 'idle browser work');
      assert(node('map').querySelector('.pin.dst') && node('excap').textContent.includes('example.net'), 'example map');
      node('host').value = 'https://example.com/test?q=secret';
      node('go').click(); await wait(150);
      assert(node('results').classList.contains('live') && node('map').querySelector('.pin'), 'live map');
      const stop = node('livestop').getBoundingClientRect();
      assert(stop.height > 0 && node('livetext').textContent.includes('1 hop'), 'progress and Stop stay with the map');
      assert(!node('tbody').children.length, 'no table rebuild while streaming');
      await wait(400);
      assert(node('tbody').children.length === 3, 'completed hops');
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
      history.replaceState(null, '', '?r=zzzzzzzzzz'); history.pushState(null, '', '?r=aaaaaaaaaa');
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
      assert(node('host').clientWidth > 180, 'target field is usable');
      const frame = node('tbody').closest('div');
      assert(frame.scrollWidth <= frame.clientWidth + 1, 'hops fit without sideways scrolling');
      assert(node('map').querySelector('.pin.both'), 'start and destination share a pin');
      document.querySelector('[data-act=again]').click(); await wait(150);
      assert(node('story').textContent.includes('33%'), 'destination replies');
      assert(!node('transport').hidden, 'timeline');
      node('play').click(); await wait(200);
      assert(location.search === '?r=aaaaaaaaaa', 'first frame');
      await wait(3400);
      assert(location.search.includes('vs=aaaaaaaaaa') && count === 2 && challenges === 3, 'replay');
      for (const lang of ['tr', 'es', 'pt', 'en']) {
        node('lang').value = lang;
        node('lang').dispatchEvent(new Event('change'));
        assert(node('borders').innerText.includes('BR'), lang);
        if (lang !== 'en') assert(/\d,\d/.test(node('summary').innerText), 'decimal comma ' + lang);
        assert(document.documentElement.scrollWidth <= innerWidth + 1, 'overflow ' + lang);
      }
      document.querySelector('.traceme').click(); await wait(150);
      assert(node('machine').hidden && !location.search && !document.title.includes('192.0.2.4'), 'privacy');
      assert(!localStorage.getItem('menzil-history:/').includes('192.0.2.4'), 'local history');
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
      document.title = 'PASS';
    } catch (e) { document.title = 'FAIL ' + e.message; }
  });
})();

// Served only by browser_smoke.py, before the production scripts.
(() => {
  const saved = new Map();
  let count = 0;
  const node = id => document.getElementById(id);
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const assert = (ok, why) => { if (!ok) throw new Error(why); };
  const geo = cc => ({ lat: cc === 'BR' ? -23 : 25, lon: cc === 'BR' ? -46 : -80,
    label: cc, countryCode: cc, method: 'measured' });
  window.fetch = async url => {
    if (url === 'api/info') return Response.json({ you: '192.0.2.4', ipv6: true });
    if (url === 'api/challenge') return Response.json({ bits: 0, challenge: 'fixture' });
    if (url.startsWith('api/r/')) return Response.json(saved.get(url.slice(6)));
    if (url.startsWith('api/anycast/')) return Response.json({ state: 'unknown', count: 0, probes: [], checked: 1700000000 });
    const q = new URL(url, location.href).searchParams;
    const ip = q.has('me') ? '192.0.2.4' : '192.0.2.1';
    const d = { target: q.get('host') || ip, ip, private: q.has('private'), cycles: 3,
      time: 1700000000 + (++count * 86400), source: { ip: '192.0.2.5', geo: geo('BR') },
      hops: [{ hop: 1, ip: '192.0.2.3', geo: geo('US'), avg: 80, best: 79, worst: 81, asn: 'AS64500' },
             { hop: 2, ip, geo: geo('BR'), avg: 130 + count, best: 125, worst: 140, jitter: 5 }] };
    if (!d.private) {
      d.id = 'aaaaaaaaa' + String.fromCharCode(96 + count);
      saved.set(d.id, d);
    }
    return Response.json(d);
  };
  window.addEventListener('load', async () => {
    try {
      await wait(100);
      node('host').value = 'https://example.com/test?q=secret';
      node('go').click(); await wait(150);
      assert(node('host').value === 'example.com', 'URL');
      assert(node('borders').textContent.includes('2 country changes'), 'borders');
      node('checkAtlas').click(); await wait(100);
      assert(node('atlasAnswer').textContent.includes('Inconclusive'), 'Atlas');
      document.querySelector('[data-act=again]').click(); await wait(150);
      assert(!node('transport').hidden, 'timeline');
      node('play').click(); await wait(200);
      assert(location.search === '?r=aaaaaaaaaa', 'first frame');
      await wait(3400);
      assert(location.search.includes('vs=aaaaaaaaaa') && count === 2, 'replay');
      for (const lang of ['tr', 'es', 'pt', 'en']) {
        node('lang').value = lang;
        node('lang').dispatchEvent(new Event('change'));
        assert(node('borders').innerText.includes('BR'), lang);
        assert(document.documentElement.scrollWidth <= innerWidth + 1, 'overflow ' + lang);
      }
      document.querySelector('.traceme').click(); await wait(150);
      assert(node('machine').hidden && node('anycast').hidden && !location.search, 'privacy');
      assert(!localStorage.getItem('menzil-history:/').includes('192.0.2.4'), 'local history');
      document.title = 'PASS';
    } catch (e) { document.title = 'FAIL ' + e.message; }
  });
})();

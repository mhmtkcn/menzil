// Pure functions shared by the optional panel and its fixture tests.
const compact = path => path.filter((asn, i) => !i || asn !== path[i - 1]);

export function summarize(site, data, bgp) {
  const hops = data.hops || [];
  const source = site.source || data.source;
  const end = hops.at(-1);
  const reached = !!data.ip && end?.ip === data.ip;
  const observed = compact(hops.filter(h => !h.ix && h.asn)
    .map(h => Number(String(h.asn).replace(/^AS/i, ''))).filter(Number.isInteger));
  const table = bgp || data;
  const routes = table.routes || [];
  const paths = table.paths || routes.map(r => r.as_path);
  const best = routes.find(r => r.best)?.as_path || (paths.length === 1 ? paths[0] : null);
  const route = best && compact(best);
  // Interface ASNs and the BGP control plane can differ legitimately.
  let comparison;
  if (bgp) {
    comparison = 'unknown';
    if (route?.length && observed.length && reached) {
      comparison = route.join() === observed.join() ? 'same' : 'different';
    }
  }
  const country = source?.countryCode;
  const reliable = h => h?.geo?.method !== 'estimated' && h?.geo?.countryCode;
  const via = reached && country && reliable(end) === country ?
    [...new Set(hops.slice(0, -1).map(reliable).filter(c => c && c !== country))] : [];
  const rtt = data.rtt || (reached ? end : {});
  return { source, ip: data.ip, observed, paths, comparison, via, avg: rtt.avg, best: rtt.best,
    route: routes.length ? routes.map(r => [r.prefix, r.as_path, r.next_hop, !!r.best]) : [...(table.prefixes || []), ...paths],
    links: hops.map(h => h.ip) };
}

export function anycast(a, b) {
  if (!a.ip || a.ip !== b.ip || !a.source || !b.source ||
      ![a.best, b.best].every(x => Number.isFinite(x) && x > 0)) return false;
  const rad = n => n * Math.PI / 180;
  const x = a.source, y = b.source;
  const h = Math.sin(rad(x.lat - y.lat) / 2) ** 2 +
    Math.cos(rad(x.lat)) * Math.cos(rad(y.lat)) * Math.sin(rad(x.lon - y.lon) / 2) ** 2;
  // Even a vacuum round trip covers at most 150 km one way per ms.
  // Use the straight chord and allow 300 km for imprecise site coordinates.
  return 12742 * Math.sqrt(h) > 150 * (a.best + b.best) + 300;
}

export function changes(prev, next) {
  if (!prev || prev.ip !== next.ip) return {};
  return {
    changed: JSON.stringify([prev.route, prev.links]) !== JSON.stringify([next.route, next.links]),
    delta: Number.isFinite(prev.avg) && Number.isFinite(next.avg) ?
      Math.round((next.avg - prev.avg) * 100) / 100 : null
  };
}

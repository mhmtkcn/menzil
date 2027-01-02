/* Shared by the browser and offline regression tests. All timings are in ms. */
const MenzilMetrics = (function () {
  function target(value) {
    value = value.trim();
    if (!/^https?:\/\//i.test(value))   // a pasted path is dropped; 192.0.2.0/24 is a network, not a target
      return /^[\d.]+\/\d+$|^[\da-f:.]*:[\da-f:.]*\/\d+$/i.test(value) ? value : value.replace(/[/?#].*$/s, '');
    try { return new URL(value).hostname.replace(/^\[|\]$/g, ''); }
    catch (_) { return ''; }
  }

  function km(a, b) {
    const r = Math.PI / 180;
    const h = Math.sin((b[0] - a[0]) * r / 2) ** 2 +
      Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin((b[1] - a[1]) * r / 2) ** 2;
    return 12742 * Math.asin(Math.sqrt(Math.min(1, h)));
  }

  /* How far the average may move without meaning anything: the larger jitter of the two traces, and never under 2 ms. */
  function noise(a, b) { return Math.max(2, destination(a).jitter || 0, destination(b).jitter || 0); }

  function destination(d) {
    return d.hops.find(h => h.ip && h.ip === d.ip) || {};
  }

  function efficiency(d) {
    const src = d.source.geo, dst = destination(d);
    if (![src, dst.geo].every(g => g && Number.isFinite(g.lat) && Number.isFinite(g.lon))) return null;
    const direct = km([src.lat, src.lon], [dst.geo.lat, dst.geo.lon]);
    const floor = direct / 100;
    return { direct, floor, extra: dst.avg == null ? null : dst.avg - floor };
  }

  function compare(d, o) {
    if (!o || o === d || d.type === 'start' || (o.id && o.id === d.id) || o.target !== d.target) return null;
    const oldMs = destination(o).avg, newMs = destination(d).avg;
    const family = o.ip.includes(':') !== d.ip.includes(':');
    let at = null, incomplete = oldMs == null || newMs == null;
    for (let i = 0; i < Math.max(d.hops.length, o.hops.length); i++) {
      const a = d.hops[i], b = o.hops[i];
      if (!a || !b || !a.ip || !b.ip) incomplete = true;
      else if (a.ip !== b.ip && at == null) at = i + 1;
    }
    const state = family ? 'cmp_dual' : o.ip !== d.ip ? 'new_ip' :
      at ? 'cmp_changed' : incomplete ? 'partial' : 'cmp_same';
    return { at, state, oldMs, newMs, noise: noise(o, d), oldHops: o.hops.length, newHops: d.hops.length, old: o };
  }

  return { target, km, destination, efficiency, compare };
})();
if (typeof module !== 'undefined') module.exports = MenzilMetrics;

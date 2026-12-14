/* Trace geography and the browser's index of saved public measurements. */
const Journey = (function () {
  function borders(d) {
    const route = [];
    let previous = null, crossings = 0, weak = false;
    for (const h of [d.source, ...d.hops]) {
      const g = h.geo;
      const cc = g && /^[A-Z]{2}$/.test(g.countryCode) ? g.countryCode : '?';
      if (g && ['estimated', 'registered'].includes(g.method)) weak = true;
      if (route[route.length - 1] !== cc) route.push(cc);
      if (cc === '?') continue;
      if (previous && previous !== cc) crossings++;
      previous = cc;
    }
    const dst = d.hops[d.hops.length - 1];
    const reached = !!dst && dst.ip === d.ip;
    return { route, crossings, weak, partial: route.includes('?') || !reached,
      returns: reached && crossings >= 2 && route[0] !== '?' && route[0] === route[route.length - 1] };
  }

  function flag(cc) {
    return /^[A-Z]{2}$/.test(cc) ? String.fromCodePoint(...[...cc].map(c => c.charCodeAt(0) + 127397)) + ' ' + cc : '?';
  }

  function valid(x) {
    return x && /^[a-z2-7]{10}$/.test(x.id) && Number.isFinite(x.time) && typeof x.target === 'string';
  }

  function index(rows, d) {
    if (!valid(d) || d.private || d.type === 'start') return rows;
    return rows.filter(x => valid(x) && x.id !== d.id)
      .concat({ id: d.id, time: d.time, target: d.target, v6: d.ip.includes(':') })
      .sort((a, b) => a.time - b.time).slice(-200);
  }

  function timeline(rows, d) {
    if (!valid(d) || d.private) return [];
    return rows.filter(x => valid(x) && x.target === d.target && x.v6 === d.ip.includes(':'));
  }

  function cables(d) {
    return d.hops.flatMap(h => {
      const guess = h.cable && h.cable.guesses[0];
      return guess ? (guess.via || [guess]).map(x => x.name) : [];
    }).join(' + ');
  }

  return { borders, flag, index, timeline, cables, valid };
})();
if (typeof module !== 'undefined') module.exports = Journey;

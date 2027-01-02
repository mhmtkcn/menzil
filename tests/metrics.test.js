const test = require('node:test');
const assert = require('node:assert/strict');
const { target, compare, efficiency } = require('../web/metrics.js');

const old = { target: 'example.com', ip: '192.0.2.2', id: 'one',
  source: { geo: { lat: 0, lon: 0 } }, hops: [
    { ip: '192.0.2.1', avg: 5 },
    { ip: '192.0.2.2', avg: 190, best: 15, geo: { lat: 0, lon: 9 } }
  ] };
const next = { ...old, id: 'two' };

test('only the hostname of pasted URLs is used', () => {
  assert.equal(target(' https://EXAMPLE.com:443/path?key=secret#fragment '), 'example.com');
  assert.equal(target('http://[2001:db8::1]/'), '2001:db8::1');
  assert.equal(target('2001:db8::1'), '2001:db8::1');
  assert.equal(target('https://'), '');
  assert.equal(target('example.com/path?q=1#x'), 'example.com');
  assert.equal(target('2001:db8::1'), '2001:db8::1');
  assert.equal(target('192.0.2.0/24'), '192.0.2.0/24');   // a network stays an error
  assert.equal(target('2001:db8::/32'), '2001:db8::/32');
  assert.equal(target('user@example.com/x'), 'user@example.com');
});

test('fiber estimate compares the displayed mean, not the fastest sample', () => {
  const m = efficiency(old);
  assert.equal(Math.round(m.direct), 1001);
  assert.equal(Math.round(m.extra), 180);
  assert.equal(efficiency({ ...old, source: {} }), null);
});

test('missing destination is not a latency improvement', () => {
  const lost = { ...next, hops: [old.hops[0], {}] };
  const c = compare(lost, old);
  assert.equal(c.state, 'partial');
  assert.equal(c.newMs, undefined);
  assert.equal(efficiency(lost), null);
});

test('silent intermediate hop makes an otherwise matching route uncertain', () => {
  assert.equal(compare({ ...next, hops: [{}, old.hops[1]] }, old).state, 'partial');
  assert.equal(compare(next, old).state, 'cmp_same');
  assert.equal(compare({ ...old }, old), null);
});

test('changes in family, destination and hop have separate labels', () => {
  assert.equal(compare({ ...next, ip: '2001:db8::1' }, old).state, 'cmp_dual');
  assert.equal(compare({ ...next, ip: '192.0.2.3' }, old).state, 'new_ip');
  assert.equal(compare({ ...next, hops: [{ ip: '192.0.2.5' }, old.hops[1]] }, old).at, 1);
});

test('a latency change is judged against the larger jitter, and never under 2 ms', () => {
  const trace = (id, avg, jitter) => ({ id, target: 'x.example', ip: '192.0.2.1', source: {}, hops: [{ hop: 1, ip: '192.0.2.1', avg, jitter }] });
  assert.equal(compare(trace('b', 314.5, 33.3), trace('a', 292.9, 4)).noise, 33.3);
  assert.equal(compare(trace('b', 10, 0.1), trace('a', 9)).noise, 2);
});

test('every comparison result has its own text in every language', () => {
  const window = {};
  new Function('window', require('node:fs').readFileSync(require('node:path').join(__dirname, '../web/i18n.js'), 'utf8'))(window);
  for (const [lang, text] of Object.entries(window.MENZIL_STRINGS))
    for (const state of ['cmp_dual', 'new_ip', 'cmp_changed', 'partial', 'cmp_same'])
      assert.ok(text[state] && !/\{(?!n\})/.test(text[state]), lang + ' ' + state);
});

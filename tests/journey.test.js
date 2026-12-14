const test = require('node:test');
const assert = require('node:assert/strict');
const j = require('../web/journey.js');

const hop = (cc, ip, method = 'measured') => ({ ip, geo: { countryCode: cc, method } });
const trace = { id: 'abcdefghij', ip: '192.0.2.2', time: 1000, target: 'test.example',
  source: hop('BR', '192.0.2.1'), hops: [hop('BR', 'a'), {}, hop('US', 'b'), hop('BR', '192.0.2.2', 'registered')] };

test('domestic endpoints with intermediate foreign hops and a gap', () => {
  assert.deepEqual(j.borders(trace), { route: ['BR','?','US','BR'], crossings: 2, returns: true, weak: true, partial: true });
  assert.equal(j.flag('BR'), '🇧🇷 BR');
});
test('unknown locations and missing destination cannot establish a return', () => {
  assert.equal(j.borders({ ...trace, source: {} }).returns, false);
  assert.equal(j.borders({ ...trace, ip: '192.0.2.3' }).returns, false);
  assert.equal(j.borders({ ...trace, hops: [{}, hop('BR', trace.ip)] }).crossings, 0);
});
test('timeline excludes private, unsaved, duplicate and live frames', () => {
  let rows = j.index([], trace);
  for (const patch of [{ private: true }, { type: 'start' }, { id: null }, {}]) {
    rows = j.index(rows, { ...trace, ...patch });
  }
  assert.equal(rows.length, 1);
  assert.deepEqual(j.timeline(rows, { ...trace, private: true }), []);
  assert.deepEqual(j.timeline(rows, { ...trace, ip: '2001:db8::1' }), []);
  assert.deepEqual(j.timeline(rows, { ...trace, target: 'other.example' }), []);
  assert.deepEqual(Object.keys(rows[0]).sort(), ['id','target','time','v6']);
});
test('timeline sorts snapshots, keeps a bounded index and tracks cable changes', () => {
  const rows = j.index(j.index([],trace), { ...trace, id: 'bcdefghijk', time: 900 });
  assert.equal(rows[0].time, 900);
  assert.equal(j.index(Array(210).fill(rows[0]), trace).length, 200);
  assert.equal(j.cables({ hops: [{ cable: { guesses: [{ via: [{name:'A'}, {name:'B'}] }] } }] }), 'A + B');
});

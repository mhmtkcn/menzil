const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const moduleReady = import('data:text/javascript;base64,' +
  fs.readFileSync('web/insights.js').toString('base64'));

const site = {source:{countryCode:'BR', lat:-23, lon:-46}};
const ip = '198.51.100.1';
const trace = {ip, hops:[
  {ip:'192.0.2.1', asn:'AS123', geo:{countryCode:'BR'}},
  {ip:'192.0.2.2', asn:'AS444', ix:{name:'Exchange'}, geo:{countryCode:'US'}},
  {ip, asn:'AS456', best:9, avg:12, geo:{countryCode:'BR'}}
]};

test('comparison removes prepends and omits exchange interface ASNs', async () => {
  const {summarize} = await moduleReady;
  const r = summarize(site, trace, {routes:[{best:true, as_path:[123,123,456]}]});
  assert.equal(r.comparison, 'same');
  assert.deepEqual(r.via, ['US']);
  assert.equal(summarize(site, trace, {paths:[[789]]}).comparison, 'different');
  assert.equal(summarize(site, trace, {paths:[[123],[456]]}).comparison, 'unknown');
  const partial = summarize(site, {...trace, ip:'192.0.2.4'}, {paths:[[123]]});
  assert.equal(partial.comparison, 'unknown');
  assert.deepEqual(partial.via, []);
  assert.equal(partial.best, undefined);
});
test('anycast requires the same responding address and sufficiently distant origins', async () => {
  const {summarize, anycast} = await moduleReady;
  const a = summarize(site, trace), b = {...a, source:{lat:40, lon:30}};
  assert.ok(anycast(a,b));
  for (const v of [a, {...b, best:100}, {...b, best:0}, {...b, ip:'192.0.2.1'}, {...b, source:null}])
    assert.equal(anycast(a,v),false);
});
test('history tracks routes and delay without comparing different destinations', async () => {
  const {changes, summarize} = await moduleReady;
  const a = summarize(site, trace);
  assert.deepEqual(changes(a, {...a, avg:14.5, links:[]}), {changed:true, delta:2.5});
  assert.deepEqual(changes(a, {...a, ip:'192.0.2.1'}), {});
  assert.deepEqual(changes(a, a), {changed:false, delta:0});
});

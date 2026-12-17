"""Exercise the opt-in API with local exports and no external measurements."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import looking_glass as lg
import menzil
import probes
from tools.import_hyperglass import convert


class Routing(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "routes.sqlite"
        self.now = int(time.time())
        self.rows = [
            dict(prefix="192.0.0.0/16", as_path=[64510]),
            dict(prefix="192.0.2.0/24", as_path=[64500, 64501, 64501], best=True,
                 next_hop="192.0.2.1", communities=["64500:22"], internal_note="omit"),
            dict(prefix="192.0.2.0/24", as_path=[64502], best=False),
            dict(prefix="2001:db8::/32", as_path=[64501], communities=["64500:1:2"]),
        ]
        self.publish()

    def publish(self):
        lg.build(map(json.dumps, self.rows), self.db, self.now)

    def routes(self, kind, target):
        return lg.search(self.db, kind, target)["routes"]

    def test_lookup(self):
        routes = self.routes("bgp_route", "192.0.2.9")
        self.assertEqual(len(routes), 2)
        self.assertNotIn("internal_note", routes[0])
        self.assertTrue(routes[0]["best"])
        self.assertEqual(self.routes("bgp_route", "192.0.2.0/24"), routes)
        self.assertEqual(self.routes("bgp_route", "192.0.2.0/25"), [])
        self.assertEqual(self.routes("bgp_route", "192.0.3.1")[0]["prefix"], "192.0.0.0/16")
        self.assertEqual(self.routes("bgp_route", "2001:db8::7")[0]["prefix"], "2001:db8::/32")
        self.assertEqual(self.routes("bgp_route", "2001:db9::7"), [])

    def test_filters(self):
        self.assertEqual(len(self.routes("bgp_aspath", "AS64501")), 2)
        self.assertEqual(self.routes("bgp_aspath", "6450"), [])
        self.assertEqual(len(self.routes("bgp_aspath", "^64500 64501 64501$")), 1)
        self.assertEqual(len(self.routes("bgp_aspath", "_64501_")), 2)
        self.assertEqual(len(self.routes("bgp_aspath", "^64501$")), 1)
        with self.assertRaises(ValueError):
            self.routes("bgp_aspath", ".*")
        self.assertEqual(len(self.routes("bgp_community", "64500:22")), 1)
        self.assertEqual(len(self.routes("bgp_community", "64500:1:2")), 1)
        for target in ("65536:2", "1:2:4294967296", "1:", "1:2:3:4"):
            with self.assertRaises(ValueError):
                self.routes("bgp_community", target)

    def test_atomic_replacement_and_expiry(self):
        for invalid in ([], ["{"], [json.dumps(dict(prefix="bad", as_path=[]))]):
            with self.assertRaises(ValueError):
                lg.build(invalid, self.db, self.now)
        self.assertEqual(len(self.routes("bgp_aspath", "64501")), 2)
        with patch.object(lg.time, "time", return_value=self.now + 301):
            with self.assertRaises(RuntimeError):
                self.routes("bgp_aspath", "64501")

    def test_truncation(self):
        self.rows = [self.rows[0]] * (lg.LIMIT + 1)
        self.publish()
        data = lg.search(self.db, "bgp_aspath", "64510")
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["routes"]), lg.LIMIT)

    def test_import_only_public_fields(self):
        loc = dict(name="Lab", _id="lab", vrfs=[dict(_id="global")], ignored="omit")
        cfg = dict(hyperglass_version="1.0.4", networks=[dict(display_name="Test", locations=[loc])],
                   queries=dict(ping=dict(enable=True), traceroute=dict(enable=False), lists=[]))
        text = json.dumps(dict(props=dict(appProps=dict(config=cfg))))
        rows = convert('<script id="__NEXT_DATA__">' + text + '</script>', "/routers/")
        self.assertEqual(rows[0]["queries"], ["ping"])
        self.assertNotIn("omit", json.dumps(rows))
        self.db.write_text(json.dumps(rows))
        self.assertEqual(lg.location_list(self.db)[0]["id"], "lab")
        for bad in ("//remote/", "../", "https://example.com/"):
            self.db.write_text(json.dumps([dict(base=bad, label="Lab")]))
            with self.assertRaises(ValueError):
                lg.location_list(self.db)


class API(unittest.TestCase):
    def setUp(self):
        self.h = object.__new__(menzil.Handler)
        self.h.headers = {}
        self.h.client_address = ("192.0.2.14", 12345)
        self.h.send_json = Mock()
        self.h.fail = Mock()
        mocks = patch.multiple(menzil, routers=__import__("routers"), NODE=True, RIB="example", looking_glass=lg,
                               pow_ok=Mock(return_value=True), check_limits=Mock(return_value=None),
                               ping=Mock(return_value="sample"), trace=Mock(return_value=[]),
                               store=Mock(), save_result=Mock(), create=True)
        mocks.start()
        self.addCleanup(mocks.stop)

    def request(self, kind, target):
        self.h.path = "/api/lg?type=" + kind + "&target=" + target
        self.h.do_GET()

    def test_agent(self):
        self.request("ping", "2606:4700:4700::1111")
        menzil.ping.assert_called_once_with("2606:4700:4700::1111", "-6")
        self.request("traceroute", "1.1.1.1")
        menzil.trace.assert_called_once_with("1.1.1.1", "-4", cycles="1", raw=[])
        menzil.store.assert_not_called()
        menzil.save_result.assert_not_called()

    def test_disabled(self):
        with patch.multiple(menzil, NODE=False, RIB=None):
            self.request("ping", "1.1.1.1")
        self.assertEqual(self.h.send_json.call_args.args[0], 404)
        menzil.ping.assert_not_called()

    def test_rejected(self):
        for invalid in ("127.0.0.1", "ff02::1", "224.0.0.1", "::1"):
            self.request("ping", invalid)
            self.assertEqual(self.h.fail.call_args.args[0], 400)
        menzil.pow_ok.return_value = False
        self.request("ping", "1.1.1.1")
        self.assertEqual(self.h.fail.call_args.args[0], 403)
        menzil.pow_ok.return_value = True
        menzil.check_limits.return_value = ("busy", "Please wait", 2)
        self.request("ping", "1.1.1.1")
        self.assertEqual(self.h.fail.call_args.args[0], 429)
        menzil.ping.assert_not_called()

    def test_bgp_does_not_probe(self):
        with patch.object(lg, "search", return_value={"routes": []}) as search:
            self.request("bgp_route", "192.0.2.0/24")
            search.assert_called_once_with("example", "bgp_route", "192.0.2.0/24", menzil.RIB_AGE)
        menzil.ping.assert_not_called()
        menzil.trace.assert_not_called()

    def test_ping_no_response_is_still_a_measurement(self):
        with patch.object(probes.subprocess, "run", return_value=Mock(returncode=1, stdout="100% loss")):
            self.assertEqual(probes.ping("192.0.2.1", "-4"), "100% loss")

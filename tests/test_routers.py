"""Offline HTTP integration with a local SSH stand-in, no network devices."""
import http.client
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import looking_glass
import menzil
import routers


class Adapter(unittest.TestCase):
    def test_commands(self):
        for vendor in ("junos", "iosxr", "eos", "frr"):
            for family, ip in (("4", "1.1.1.1"), ("6", "2606:4700:4700::1111")):
                for vrf in ("global", "blue"):
                    row = dict(vendor=vendor, queries=looking_glass.QUERIES, vrf=vrf)
                    for kind in row["queries"]:
                        target = {"bgp_aspath": "123 456", "bgp_community": "123:45"}.get(kind, ip)
                        with self.subTest(vendor=vendor, family=family, vrf=vrf, kind=kind):
                            cmd = routers.command(row, kind, target, family)
                            self.assertIn("123" if kind == "bgp_aspath" else target, cmd)
                            self.assertEqual("blue" in cmd, vrf == "blue")
                            if kind.startswith("bgp_"):
                                self.assertIn(("inet6" if vendor == "junos" else "ipv6") if family == "6"
                                              else ("inet" if vendor == "junos" else "ip"), cmd)

    def test_invalid(self):
        row = dict(vendor="junos", queries=looking_glass.QUERIES)
        for kind, value in [("bgp_aspath", ".*"), ("bgp_aspath", "123;"), ("bgp_community", "1:2:3"),
                            ("bgp_route", "1.1.1.1/24"), ("ping", "::1%lo"), ("mtr", "1.1.1.1")]:
            with self.assertRaises(ValueError):
                routers.command(row, kind, value, "")
        with self.assertRaises(ValueError):
            routers.command(row, "traceroute", "1.1.1.1", "6")

    def test_transcripts(self):
        for text in ("  AS path: 123 456 I", "  123 456", "    123 456 i", "  AS_PATH: 123 456"):
            self.assertEqual(routers.parse(text, "bgp_route")["paths"], [[123, 456]])
        self.assertEqual(routers.parse("unrecognized", "bgp_route"), {"output": "unrecognized"})
        self.assertRaises(RuntimeError, routers.parse, "% Invalid input", "ping")
        hops = routers.parse(" 1  * * *\n 2  edge (2001:db8::1) 1.2 ms 3.4 ms", "traceroute")["hops"]
        self.assertEqual(hops[1]["avg"], 2.3)
        self.assertIsNone(hops[0]["ip"])


class Integration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        tmp = Path(folder.name)
        self.ssh = tmp / "ssh"
        self.script('print("BGP routing table entry for 1.1.1.0/24\\n  123 456")')
        env = patch.dict(os.environ, PATH=str(tmp))
        env.start()
        self.addCleanup(env.stop)
        self.cfg = tmp / "config"
        self.cfg.write_text(json.dumps([dict(label="East", id="east", host="secret-alias",
            vendor="frr", queries=["bgp_route", "ping", "traceroute"], vrf="blue",
            deny=["8.8.8.0/24"], source=dict(lat=1, lon=2, countryCode="BR"))]))
        devices, sites = routers.inventory(self.cfg)
        updates = patch.multiple(menzil, routers=routers, looking_glass=looking_glass, DEVICES=devices,
            LOCATIONS=sites, MAP=False, NODE=False, RIB=None, POW_BITS=0, create=True)
        updates.start()
        self.addCleanup(updates.stop)
        for item in (patch.object(routers, "CONFIG", str(self.cfg)),
                     patch.object(menzil, "check_limits", return_value=None),
                     patch.object(menzil, "source_geo", return_value=(None, None))):
            item.start()
            self.addCleanup(item.stop)
        server = menzil.ThreadingHTTPServer(("127.0.0.1", 0), menzil.Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addr = server.server_address

    def script(self, code):
        self.ssh.write_text("#!" + sys.executable + "\nimport sys, time\n" + code + "\n")
        self.ssh.chmod(0o700)

    def get(self, path, status=200, headers=None):
        conn = http.client.HTTPConnection(*self.addr, timeout=4)
        try:
            conn.request("GET", path, headers=headers or {})
            r = conn.getresponse()
            body = r.read().decode()
            self.assertEqual(r.status, status, body)
            return body
        finally:
            conn.close()

    def test_router(self):
        info = self.get("/api/info")
        self.assertNotIn("secret-alias", info)
        self.assertEqual(json.loads(info)["locations"][0]["vrf"], "blue")
        path = "/api/lg?" + urlencode(dict(site="east", type="bgp_route", target="1.1.1.1"))
        body = json.loads(self.get(path))
        self.assertEqual(body["paths"], [[123, 456]])
        self.assertEqual(body["prefixes"], ["1.1.1.0/24"])
        self.get(path.replace("east", "west"), 400)
        self.get(path.replace("bgp_route", "bgp_aspath"), 400)
        self.get(path.replace("1.1.1.1", "8.8.8.8"), 400)
        self.get(path.replace("bgp_route", "ping").replace("1.1.1.1", "127.0.0.1"), 400)
        self.get("/api?host=1.1.1.1", 404)
        self.script('print("round-trip min/avg/max = 1/2/3 ms")')
        self.assertEqual(json.loads(self.get(path.replace("bgp_route", "ping")))["rtt"]["avg"], 2)
        self.script('print(" 1  1.1.1.1  5 ms")')
        self.assertEqual(json.loads(self.get(path.replace("bgp_route", "traceroute")))["hops"][0]["best"], 5)
        with patch.object(menzil, "POLICY", {"ping"}):
            self.get(path, 400)
        with patch.object(menzil, "POW_BITS", 12):
            self.get(path, 403)

    def test_limits(self):
        path = "/api/lg?site=east&type=bgp_route&target=1.1.1.1"
        with menzil.DEVICES["east"][1]:
            self.get(path, 429)
        self.script('print("x"*300000)')
        self.get(path, 502)
        self.script("time.sleep(1)")
        with self.assertRaises(TimeoutError):
            routers.execute("lab", "show", .05)
        self.script("sys.exit(1)")
        self.get(path, 502)

    def test_monitoring(self):
        self.get("/health")
        self.get("/metrics", 404, {"X-Real-IP": "127.0.0.1"})
        self.assertIn("menzil_ready 1", self.get("/metrics"))
        with patch.object(menzil, "RIB", "missing.db"):
            self.get("/health", 503)
            self.assertIn("menzil_ready 0", self.get("/metrics"))

    def test_mtr(self):
        with patch.multiple(menzil, NODE=True), patch.object(menzil, "trace", return_value=[]) as trace:
            self.get("/api/lg?type=mtr&target=1.1.1.1")
            trace.assert_called_once_with("1.1.1.1", "-4", cycles=None, raw=[])

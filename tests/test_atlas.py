"""Synthetic Atlas responses only. No probes or network calls."""
import ipaddress
import unittest
from unittest.mock import patch, Mock
import atlas_evidence as atlas
import menzil

IP = ipaddress.ip_address("1.1.1.1")
NOW = 100000


def probe(pid, lon):
    return {"id": pid, "geometry": {"coordinates": [lon, 0]}, "country_code": "US"}


def ping(pid, **changes):
    return dict({"prb_id": pid, "timestamp": NOW, "dst_addr": str(IP),
                 "result": [{"rtt": 3}, {"rtt": 1}, {"x": "*"}]}, **changes)


class AtlasTests(unittest.TestCase):
    def test_exact_target_fresh_replies_only(self):
        data = [ping(1), ping(2, dst_addr="8.8.8.8"), ping(3, timestamp=NOW-3601),
                ping(4, timestamp=NOW+1), ping(5, result=[{"rtt": 1}]), {}]
        self.assertEqual(atlas.samples(data, IP, NOW), {1: (NOW, 2)})
        self.assertEqual(atlas.samples({"1": [ping(1)]}, IP, NOW), {1: (NOW, 2)})

    def test_disjoint_pairs_needed_for_likely(self):
        points = {i: (NOW, 2) for i in range(4)}
        probes = [probe(0, 0), probe(1, 90), probe(2, 90.1), probe(3, 0.1)]
        self.assertEqual(atlas.evaluate(points, probes[:3])["state"], "possible")
        self.assertEqual(atlas.evaluate(points, probes)["state"], "likely")

    def test_missing_locations_skew_and_long_rtts(self):
        probes = [probe(1, 0), probe(2, 90), {"id": 3, "geometry": None}]
        for points in ({1: (NOW, 1), 2: (NOW-301, 1)}, {1: (NOW, 100), 2: (NOW, 100)}, {}):
            self.assertEqual(atlas.evaluate(points, probes)["state"], "unknown")

    def test_lookup_and_cache(self):
        responses = [{"results": [{"id": 42}]}, {"1": [ping(1)], "2": [ping(2)]},
                     {"results": [probe(1, 0), probe(2, 90)]}]
        with patch.object(atlas, "read", side_effect=responses) as read, patch.object(atlas.time, "time", return_value=NOW), \
             patch.object(atlas, "_cache", {}), patch.object(atlas, "_budget", []):
            result = atlas.check(str(IP))
            self.assertEqual(result["measurement"], 42)
            self.assertEqual(result["state"], "possible")
            self.assertEqual(atlas.check(str(IP)), result)
            self.assertEqual(read.call_count, 3)
            self.assertIsNone(atlas.check("127.0.0.1"))

    def test_private_and_missing_results_do_not_call_atlas(self):
        h = object.__new__(menzil.Handler)
        h.path = "/api/anycast/abcdefghij"
        h.headers = {"X-Real-IP": "8.8.8.8"}
        h.send_json = Mock()
        with patch.object(atlas, "check") as check:
            for saved in (None, {"ip": str(IP), "private": True}, {"ip": "8.8.8.8"}):
                with patch.object(menzil, "load_result", return_value=saved):
                    h.do_GET()
                    self.assertEqual(h.send_json.call_args.args[0], 404)
            check.assert_not_called()

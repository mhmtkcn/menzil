"""Offline tests for Menzil's parsing and placement logic. Run: python3 -m unittest -v"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import menzil  # noqa: E402

MIAMI = (25.77, -80.19)


def hop(n, ip, name=None, best=1.0):
    return {"hop": n, "ip": ip, "name": name, "best": best, "public": True}


class RouterNames(unittest.TestCase):
    def city(self, name):
        c = menzil.from_router_name(name)
        return c and c["label"]

    def test_codes(self):
        self.assertTrue(self.city("ae-1.r20.miamfl02.us.bb.gin.ntt.net").startswith("Miami"))
        self.assertTrue(self.city("be2.mia1.example.net").startswith("Miami"))
        self.assertTrue(self.city("xe-0-0-1.dfw01.example.net").startswith("Dallas"))
        self.assertTrue(self.city("ae-5.r24.londen12.uk.bb.gin.ntt.net").startswith("London"))

    def test_operator_domain_ignored(self):
        self.assertIsNone(self.city("router.mia.net"))      # "mia" here is the domain, not a city

    def test_nothing_to_find(self):
        self.assertIsNone(self.city(None))
        self.assertIsNone(self.city("host-12-34.example.com"))


class SpeedOfLight(unittest.TestCase):
    london = {"lat": 51.5, "lon": -0.12}

    def test_too_far_for_rtt(self):
        self.assertFalse(menzil.fits(self.london, MIAMI, 5))     # ~7,100 km can't answer in 5 ms

    def test_possible(self):
        self.assertTrue(menzil.fits(self.london, MIAMI, 95))

    def test_unknown_rtt(self):
        self.assertTrue(menzil.fits(self.london, MIAMI, None))
        self.assertFalse(menzil.fits(None, MIAMI, 10))


class Resolve(unittest.TestCase):
    def test_rejects_private_and_special(self):
        for t in ("10.0.0.1", "192.168.1.1", "127.0.0.1", "::1", "169.254.1.1", "100.64.0.1", "fe80::1", "0.0.0.0"):
            with self.assertRaises(ValueError, msg=t):
                menzil.resolve(t)

    def test_rejects_bad_input(self):
        for t in ("", "-c 100 1.1.1.1", "a;b", "foo..bar", "x" * 300, "localhost"):
            with self.assertRaises(ValueError, msg=t):
                menzil.resolve(t)

    def test_public_literals(self):
        self.assertEqual(menzil.resolve(" 1.1.1.1 "), ("1.1.1.1", "-4"))
        self.assertEqual(menzil.resolve("[2606:4700:4700::1111]"), ("2606:4700:4700::1111", "-6"))


class ParseMtr(unittest.TestCase):
    report = {"hubs": [
        {"count": 1, "host": "_gateway (10.0.0.1)", "Loss%": 0.0, "Avg": 0.4, "Best": 0.3, "Wrst": 0.6, "ASN": "AS???"},
        {"count": 2, "host": "???", "Loss%": 100.0, "Avg": 0.0, "Best": 0.0, "Wrst": 0.0},
        {"count": 3, "host": "be2.mia1.example.net (8.8.4.4)", "Loss%": 0.0, "Avg": 1.2, "Best": 1.0, "Wrst": 1.5, "ASN": "AS15169"},
        {"count": 4, "host": "8.8.8.8", "Loss%": 0.0, "Avg": 1.3, "Best": 1.1, "Wrst": 1.4, "ASN": "AS15169"},
    ]}

    def test_parse(self):
        h = menzil.parse_mtr(self.report)
        self.assertEqual([x["ip"] for x in h], ["10.0.0.1", None, "8.8.4.4", "8.8.8.8"])
        self.assertEqual([x["public"] for x in h], [False, False, True, True])
        self.assertIsNone(h[0]["asn"])
        self.assertIsNone(h[1]["best"])                  # a silent hop has no timing, not 0 ms
        self.assertEqual(h[2]["name"], "be2.mia1.example.net")
        self.assertIsNone(h[3]["name"])
        self.assertEqual(h[3]["asn"], "AS15169")


class Placement(unittest.TestCase):
    def test_registered_location_rejected_when_impossible(self):
        reg = {"8.8.8.8": {"city": "Mountain View", "regionName": "California", "countryCode": "US", "lat": 37.4, "lon": -122.1}}
        h = menzil.place_hops([hop(1, "8.8.8.8", best=1.0)], MIAMI, reg, {})[0]
        self.assertIsNone(h["geo"])
        self.assertIn("Registered in Mountain View", h["note"])

    def test_weak_hop_pulled_to_anchor(self):
        reg = {"9.9.9.9": {"city": "Berkeley", "countryCode": "US", "lat": 37.87, "lon": -122.27}}
        hops = [hop(1, "8.8.4.4", "be2.mia1.example.net", 1.0), hop(2, "9.9.9.9", None, 60.0)]
        # 60 ms is slow enough for California, so the registered location stands.
        out = menzil.place_hops(hops, MIAMI, reg, {})
        self.assertEqual(out[0]["geo"]["method"], "router name")
        self.assertEqual(out[1]["geo"]["method"], "registered")

        hops = [hop(1, "8.8.4.4", "be2.mia1.example.net", 1.0), hop(2, "9.9.9.9", None, 1.5)]
        out = menzil.place_hops(hops, MIAMI, reg, {})
        self.assertEqual(out[1]["geo"]["method"], "estimated")
        self.assertTrue(out[1]["geo"]["label"].startswith("Miami"))
        self.assertIn("timing matches hop 1", out[1]["note"])

    def test_private_hops_untouched(self):
        h = dict(hop(1, "10.0.0.1"), public=False)
        out = menzil.place_hops([h], MIAMI, {}, {})[0]
        self.assertIsNone(out["geo"])


if __name__ == "__main__":
    unittest.main()

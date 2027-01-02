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
        for t in ("", "-c 100 8.8.8.8", "a;b", "foo..bar", "x" * 300, "localhost"):
            with self.assertRaises(ValueError, msg=t):
                menzil.resolve(t)

    def test_public_literals(self):
        self.assertEqual(menzil.resolve(" 8.8.8.8 "), ("8.8.8.8", "-4"))
        self.assertEqual(menzil.resolve("[2001:4860:4860::8888]"), ("2001:4860:4860::8888", "-6"))


class RawTrace(unittest.TestCase):
    lines = ["x 0 1", "h 0 10.0.0.1", "p 0 400 1", "x 1 2", "x 2 3", "h 2 8.8.4.4", "p 2 1200 3", "x 3 4", "h 3 8.8.8.8", "p 3 1100 4",
             "x 4 5", "h 4 8.8.8.8", "p 4 1000 5", "d 2 be2.mia1.example.net", "d 3 8.8.8.8", "x 0 6", "p 0 300 6", "x 1 7", "junk", "p x 1"]

    def feed(self, target="8.8.8.8"):
        rt = menzil.RawTrace(target)
        for line in self.lines:
            rt.feed(line)
        return rt

    def test_hops(self):
        h = self.feed().hops(final=True)
        self.assertEqual([x["ip"] for x in h], ["10.0.0.1", None, "8.8.4.4", "8.8.8.8"])   # stops at the target
        self.assertEqual([x["public"] for x in h], [False, False, True, True])
        self.assertEqual((h[0]["best"], h[0]["worst"], h[0]["avg"]), (0.3, 0.4, 0.35))
        self.assertIsNone(h[1]["best"])                  # a silent hop has no timing, not 0 ms
        self.assertEqual(h[1]["loss"], 100.0)
        self.assertEqual(h[0]["loss"], 0.0)
        self.assertEqual(h[2]["name"], "be2.mia1.example.net")
        self.assertIsNone(h[3]["name"])                  # mtr gives the address when there is no name
        self.assertIsNone(h[0]["asn"])

    def test_partial_and_unreached(self):
        rt = self.feed()
        self.assertIsNone(rt.hops()[0]["loss"])          # probes may still be in flight
        self.assertEqual(rt.named(), {"8.8.4.4", "8.8.8.8"})
        h = self.feed("1.1.1.1").hops(final=True)        # target never answered
        self.assertEqual([x["hop"] for x in h], [1, 2, 3, 4, 5, 6])
        self.assertIsNone(h[-1]["ip"])
        self.assertEqual(len(self.feed("1.1.1.1").hops()), 5)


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
        self.assertIn("shown beside hop 1", out[1]["note"])

    def test_late_hop_without_location_is_not_guessed(self):
        hops = [hop(1, "8.8.4.4", "be2.mia1.example.net", 0.2), hop(2, "9.9.9.9", None, 4.0), hop(3, "9.9.9.10", None, 11.9)]
        out = menzil.place_hops(hops, MIAMI, {}, {})
        self.assertEqual(out[1]["geo"]["method"], "estimated")
        self.assertIsNone(out[2]["geo"])
        self.assertEqual(out[2]["why"]["kind"], "unplaced")

    def test_private_hops_untouched(self):
        h = dict(hop(1, "10.0.0.1"), public=False)
        out = menzil.place_hops([h], MIAMI, {}, {})[0]
        self.assertIsNone(out["geo"])


def solve(challenge, bits):
    import hashlib
    n = 0
    while menzil.leading_zero_bits(hashlib.sha256(f"{challenge}:{n}".encode()).digest()) < bits:
        n += 1
    return f"{challenge}:{n}"


class ProofOfWork(unittest.TestCase):
    def setUp(self):
        self.bits, menzil.POW_BITS = menzil.POW_BITS, 8
        menzil.recent.seen.clear()

    def tearDown(self):
        menzil.POW_BITS = self.bits
        menzil.recent.seen.clear()

    def test_solved_puzzle_works_once(self):
        c = menzil.pow_challenge("203.0.113.0/24")["challenge"]
        tok = solve(c, 8)
        self.assertTrue(menzil.pow_ok(tok, "203.0.113.0/24"))
        self.assertFalse(menzil.pow_ok(tok, "203.0.113.0/24"))   # no replay

    def test_bound_to_client_network(self):
        tok = solve(menzil.pow_challenge("203.0.113.0/24")["challenge"], 8)
        self.assertFalse(menzil.pow_ok(tok, "198.51.100.0/24"))

    def test_rejects_garbage_and_unsolved(self):
        c = menzil.pow_challenge("203.0.113.0/24")["challenge"]
        for tok in ("", "x", "a:b", c, c + ":abc", "1.2.3:4"):
            self.assertFalse(menzil.pow_ok(tok, "203.0.113.0/24"), tok)

    def test_expired(self):
        stamp = f"{int(menzil.time.time()) - 3600}.00.8"
        c = f"{stamp}.{menzil.pow_sign(stamp, 'n')}"
        self.assertFalse(menzil.pow_ok(solve(c, 8), "n"))


    def test_harder_for_busy_networks(self):
        net = "203.0.113.0/24"
        self.assertEqual(menzil.pow_challenge(net)["bits"], 8)
        cheap = solve(menzil.pow_challenge(net)["challenge"], 8)    # solved while the network was quiet
        for _ in range(4):
            menzil.recent.add(net)
        c = menzil.pow_challenge(net)
        self.assertEqual((c["bits"], c["base"]), (11, 8))            # 4 recent traces: 2^3 times the work
        self.assertFalse(menzil.pow_ok(cheap, net))                  # saved-up easy puzzles stop working
        self.assertTrue(menzil.pow_ok(solve(c["challenge"], 11), net))
        self.assertEqual(menzil.pow_challenge("198.51.100.0/24")["bits"], 8)   # other networks are not affected

    def test_difficulty_cannot_be_lowered(self):
        c = menzil.pow_challenge("n")["challenge"]
        ts, rnd, bits, sig = c.split(".")
        self.assertFalse(menzil.pow_ok(solve(f"{ts}.{rnd}.0.{sig}", 0), "n"))


class Limits(unittest.TestCase):
    def setUp(self):
        menzil.per_minute.seen.clear(); menzil.per_hour.seen.clear()
        menzil.per_target.seen.clear(); menzil.overall.seen.clear()

    def test_client_limit(self):
        for i in range(menzil.RATE):
            self.assertIsNone(menzil.check_limits("c", f"t{i}"))
        self.assertEqual(menzil.check_limits("c", "t-new")[0], "limit_you")

    def test_target_limit(self):
        for i in range(menzil.TARGET_RATE):
            self.assertIsNone(menzil.check_limits(f"c{i}", "victim"))
        self.assertEqual(menzil.check_limits("someone-else", "victim")[0], "limit_target")

    def test_refused_trace_does_not_count(self):
        for i in range(menzil.TARGET_RATE):
            menzil.check_limits(f"c{i}", "victim")
        menzil.check_limits("me", "victim")
        self.assertEqual(len(menzil.per_minute.seen.get("me", [])), 0)

    def test_networks(self):
        self.assertEqual(menzil.network_of("203.0.113.77"), "203.0.113.0/24")
        self.assertEqual(menzil.network_of("2001:db8:1:2::5"), "2001:db8:1::/48")


class Cache(unittest.TestCase):
    def test_reuse_then_expire(self):
        menzil.store("192.0.2.9", {"hops": []})
        self.assertIsNotNone(menzil.cached("192.0.2.9"))
        menzil.cache["192.0.2.9"] = (menzil.time.time() - menzil.CACHE_TTL - 1, {})
        self.assertIsNone(menzil.cached("192.0.2.9"))


class Families(unittest.TestCase):
    def test_literal_must_match(self):
        self.assertEqual(menzil.resolve("1.1.1.1", 4)[1], "-4")
        with self.assertRaises(menzil.InputError) as e:
            menzil.resolve("1.1.1.1", 6)
        self.assertEqual(e.exception.code, "wrong_family")

    def test_codes(self):
        for target, code in (("10.0.0.1", "not_public"), ("a;b", "bad_host")):
            with self.assertRaises(menzil.InputError) as e:
                menzil.resolve(target)
            self.assertEqual(e.exception.code, code)


class SavedResults(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.old = menzil.RESULTS_DIR, menzil.SAVE
        menzil.RESULTS_DIR, menzil.SAVE = self.dir, True

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir)
        menzil.RESULTS_DIR, menzil.SAVE = self.old

    def test_save_and_load(self):
        rid = menzil.save_result({"target": "example.com", "hops": []})
        self.assertRegex(rid, r"^[a-z2-7]{10}$")
        self.assertEqual(menzil.load_result(rid)["target"], "example.com")
        self.assertEqual(menzil.load_result(rid)["id"], rid)

    def test_bad_ids(self):
        for rid in ("", "../../etc/x", "ABCDEFGHIJ", "abc", "abcdefghij/"):
            self.assertIsNone(menzil.load_result(rid), rid)
        self.assertIsNone(menzil.load_result("aaaaaaaaaa"))    # well formed but missing

    def test_off(self):
        menzil.SAVE = False
        self.assertIsNone(menzil.save_result({"hops": []}))


class Explanations(unittest.TestCase):
    def test_structured_reasons(self):
        reg = {"8.8.8.8": {"city": "Mountain View", "countryCode": "US", "lat": 37.4, "lon": -122.1}}
        h = menzil.place_hops([hop(1, "8.8.8.8", best=1.0)], MIAMI, reg, {})[0]
        self.assertEqual(h["why"]["kind"], "too_far")
        self.assertEqual(h["why"]["method"], "registered")
        reg = {"9.9.9.9": {"city": "Berkeley", "countryCode": "US", "lat": 37.87, "lon": -122.27}}
        out = menzil.place_hops([hop(1, "8.8.4.4", "be2.mia1.example.net", 1.0), hop(2, "9.9.9.9", None, 1.5)], MIAMI, reg, {})
        self.assertEqual(out[1]["why"], {"kind": "timing", "hop": 1, "method": None, "label": None})


class Exchanges(unittest.TestCase):
    def setUp(self):
        self.old = menzil.ix_nets
        menzil.ix_nets = menzil.index_exchanges([(menzil.ipaddress.ip_network("80.81.192.0/21"), "DE-CIX Frankfurt", "Frankfurt", "DE")])

    def tearDown(self):
        menzil.ix_nets = self.old

    def test_exchange_of(self):
        self.assertEqual(menzil.exchange_of("80.81.194.10"), {"name": "DE-CIX Frankfurt", "city": "Frankfurt", "cc": "DE"})
        self.assertIsNone(menzil.exchange_of("8.8.8.8"))
        self.assertIsNone(menzil.exchange_of("2001:db8::1"))

    def test_hops_are_tagged(self):
        hops = [{"hop": 1, "ip": "80.81.194.10", "name": None, "public": True, "best": 90.0},
                {"hop": 2, "ip": "8.8.8.8", "name": None, "public": True, "best": 91.0}]
        menzil.place_hops(hops, (25.76, -80.19), {}, {})
        self.assertEqual(hops[0]["ix"]["name"], "DE-CIX Frankfurt")
        self.assertIsNone(hops[1]["ix"])


class Route(unittest.TestCase):
    def setUp(self):
        self.old, menzil.route_cache = menzil.fetch_json, {}

    def tearDown(self):
        menzil.fetch_json = self.old
        menzil.route_cache = {}

    def fake(self, status, announced=True):
        def f(url, timeout=8):
            if "prefix-overview" in url:
                return {"data": {"resource": "192.0.2.0/24", "announced": announced, "asns": [{"asn": 64500, "holder": "EXAMPLE"}] if announced else []}}
            return {"data": {"status": status}}
        menzil.fetch_json = f

    def test_statuses(self):
        for raw, want, reason in (("valid", "valid", None), ("invalid_asn", "invalid", "invalid_asn"), ("unknown", "unknown", None)):
            menzil.route_cache = {}
            self.fake(raw)
            r = menzil.route_of("192.0.2.1")
            self.assertEqual((r["prefix"], r["asn"], r["rpki"], r["reason"]), ("192.0.2.0/24", 64500, want, reason))

    def test_not_announced(self):
        self.fake("valid", announced=False)
        self.assertIsNone(menzil.route_of("192.0.2.1"))

    def test_failure_not_cached(self):
        def boom(url, timeout=8):
            raise OSError("down")
        menzil.fetch_json = boom
        self.assertIsNone(menzil.route_of("192.0.2.1"))
        self.assertNotIn("192.0.2.1", menzil.route_cache)


if __name__ == "__main__":
    unittest.main()


class TraceCounter(unittest.TestCase):
    def test_survives_restart(self):
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "count.json")
        c = menzil.Counter(path)
        self.assertEqual(c.n, 0)
        c.add()
        c.add()
        self.assertEqual(menzil.Counter(path).n, 2)       # read back after a "restart"
        with open(path, "w") as f:
            f.write("not json")
        self.assertEqual(menzil.Counter(path).n, 0)       # a damaged file starts again rather than failing


class OneAtATime(unittest.TestCase):
    def test_second_trace_from_same_network_waits(self):
        self.assertTrue(menzil.start_running("n1"))
        self.assertFalse(menzil.start_running("n1"))
        self.assertTrue(menzil.start_running("n2"))
        menzil.stop_running("n1")
        self.assertTrue(menzil.start_running("n1"))
        menzil.stop_running("n1"); menzil.stop_running("n2")


class RetryTimes(unittest.TestCase):
    def test_wait_until_oldest_expires(self):
        lim = menzil.Limiter(2, 60)
        self.assertEqual(lim.wait("k"), 0)
        lim.add("k"); lim.add("k")
        self.assertTrue(55 <= lim.wait("k") <= 60)
        self.assertEqual(lim.count("k"), 2)

    def test_empty_and_expired_buckets_are_not_retained(self):
        lim = menzil.Limiter(2, 60)
        for i in range(100):
            self.assertTrue(lim.peek(str(i)))
        self.assertEqual(lim.seen, {})
        lim.seen["expired"] = [menzil.time.time() - 61]
        self.assertEqual(lim.count("expired"), 0)
        self.assertNotIn("expired", lim.seen)

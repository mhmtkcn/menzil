import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cables  # noqa: E402

LISBON, CAPE_TOWN, LONDON = (38.72, -9.14), (-33.92, 18.42), (51.51, -0.13)


def cable(cid, name, owners, a, b, bend=(10.0, -20.0)):
    """A two-landing cable from a to b that swings out to sea through `bend`."""
    line = [[a[1], a[0]], [bend[1], bend[0]], [b[1], b[0]]]
    return cables.Cable({"id": cid, "name": name, "owners": owners, "year": 2012, "lines": [line],
                         "landings": [{"name": "A", "lat": a[0], "lon": a[1]}, {"name": "B", "lat": b[0], "lon": b[1]}]})


def hop(n, best, geo, name=None, as_=None):
    return {"hop": n, "ip": f"192.0.2.{n}", "best": best, "geo": geo, "name": name, "as": as_}


def geo(pt, cc):
    return {"lat": pt[0], "lon": pt[1], "countryCode": cc, "method": "router name"}


class Route(unittest.TestCase):
    def test_follows_the_cable(self):
        c = cable("x", "X", "", LISBON, CAPE_TOWN)
        r = c.route(0, 1)
        straight = cables.km(LISBON, CAPE_TOWN)
        self.assertGreater(r[0], straight)                # the bend makes it longer than a straight line
        self.assertAlmostEqual(r[0], cables.km(LISBON, (10, -20)) + cables.km((10, -20), CAPE_TOWN), delta=5)
        self.assertEqual(r[1][0], [LISBON[0], LISBON[1]])
        self.assertEqual(c.route(1, 0)[1][0], [CAPE_TOWN[0], CAPE_TOWN[1]])

    def test_tags(self):
        self.assertEqual(cable("w", "West Africa Cable System (WACS)", "", LISBON, CAPE_TOWN).tags, {"wacs"})
        self.assertEqual(cable("e", "Equiano", "", LISBON, CAPE_TOWN).tags, {"equiano"})
        self.assertEqual(cable("s", "SAT-3/WASC", "", LISBON, CAPE_TOWN).tags, {"sat3", "wasc"})


class Guess(unittest.TestCase):
    def setUp(self):
        self.cs = [cable("wacs", "West Africa Cable System (WACS)", "Liquid Intelligent Technologies, Vodafone", LISBON, CAPE_TOWN),
                   cable("other", "Other", "Someone Else", LISBON, CAPE_TOWN, bend=(5.0, -22.0))]

    def trace(self, delta, as_=None, name=None):
        return [hop(1, 100.0, geo(LONDON, "GB")), hop(2, 100.0 + delta, geo(CAPE_TOWN, "ZA"), name, as_)]

    def test_fits_and_owner_ranks_first(self):
        hops = cables.guess(self.trace(150, "AS30844 Liquid Telecommunications Ltd"), None, self.cs)
        g = hops[1]["cable"]["guesses"]
        self.assertEqual(hops[1]["cable"]["from"], 1)
        self.assertEqual(g[0]["id"], "wacs")
        self.assertEqual(g[0]["owner"], "Liquid Intelligent Technologies")
        self.assertIn("route", g[0])
        self.assertNotIn("route", g[-1] if len(g) > 1 else {})

    def test_too_fast_for_any_cable(self):
        hops = cables.guess(self.trace(80), None, self.cs)    # 80 ms cannot cover London -> Lisbon -> sea -> Cape Town
        self.assertNotIn("cable", hops[1])

    def test_router_name_wins(self):
        hops = cables.guess(self.trace(150, name="ae1.wacs-yzf.example.net"), None, self.cs)
        self.assertTrue(hops[1]["cable"]["guesses"][0]["named"])

    def test_short_or_domestic_jumps_ignored(self):
        hops = [hop(1, 1.0, geo((25.76, -80.19), "US")), hop(2, 30.0, geo((39.04, -77.49), "US"))]   # Miami -> Ashburn
        self.assertNotIn("cable", cables.guess(hops, None, self.cs)[1])

    def test_two_cables_when_no_single_one_fits(self):
        dakar, dakar2 = (14.69, -17.44), (14.75, -17.35)      # two landing stations a few km apart
        cs = [cable("north", "North", "", LISBON, dakar, bend=(30.0, -15.0)), cable("south", "South", "", dakar2, CAPE_TOWN, bend=(0.0, 0.0))]
        hops = cables.guess([hop(1, 10.0, geo(LISBON, "PT")), hop(2, 160.0, geo(CAPE_TOWN, "ZA"))], None, cs)
        g = hops[1]["cable"]["guesses"][0]
        self.assertEqual([v["id"] for v in g["via"]], ["north", "south"])
        self.assertEqual(g["name"], "North + South")
        self.assertEqual(g["route"][0], [LISBON[0], LISBON[1]])
        self.assertEqual(g["route"][-1], [CAPE_TOWN[0], CAPE_TOWN[1]])

    def test_land_only_on_one_landmass(self):
        cs = [cable("x", "X", "", (-23.96, -46.33), (-36.36, -56.72), bend=(-30.0, -49.0))]   # Santos -> Las Toninas
        hops = cables.guess([hop(1, 100.0, geo((-23.55, -46.63), "BR")), hop(2, 125.0, geo((-34.6, -58.38), "AR"))], None, cs)
        self.assertTrue(hops[1]["cable"]["land"])
        cs = [cable("y", "Y", "", (26.35, -80.08), (10.96, -74.8), bend=(18.0, -76.0))]       # Boca Raton -> Barranquilla
        hops = cables.guess([hop(1, 1.0, geo((25.76, -80.19), "US")), hop(2, 36.0, geo((10.96, -74.8), "CO"))], None, cs)
        self.assertFalse(hops[1]["cable"]["land"])

    def test_org_words(self):
        self.assertEqual(cables.org_words("AS30844 Liquid Telecommunications Ltd"), {"liquid"})
        self.assertEqual(cables.org_words(None), set())


if __name__ == "__main__":
    unittest.main()

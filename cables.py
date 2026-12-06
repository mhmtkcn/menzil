"""Guesses which submarine cable a long jump in a trace may have crossed.

Data: TeleGeography's Submarine Cable Map (https://www.submarinecablemap.com),
CC BY-NC-SA 3.0, so non-commercial use only. Menzil downloads it to its state
directory when MENZIL_CABLES=1; it is not part of this repository.

For a jump from hop A to hop B, a cable fits when getting from A to one of its
landing stations over land, along the cable to another landing station, and on
over land to B fits inside the extra latency between A and B (light in fiber:
about 100 km per ms of round trip). Fitting cables are ranked by how close
their landing stations are to the two hops; a cable named in a router name,
or owned by a network seen at the jump, moves up. When no single cable fits,
two cables meeting at nearby landing stations are tried (Miami to Fortaleza
to Buenos Aires, say). Every crossing in a trace gets its own guess.
It is a guess: traceroute never sees the cable.
"""
import heapq, json, math, os, re, threading, time, urllib.request

API = "https://www.submarinecablemap.com/api/v3/"
KM_PER_MS = 100          # round trip
LAND_DETOUR = 1.25       # roads and fiber on land are longer than the straight line
MAX_LAND_KM = 2500       # landing station at most this far from a hop
MIN_KM = 300             # shorter jumps are not worth guessing about
TOLERANCE_MS = 8         # routers often answer a few ms late, and cable drawings are not survey-exact
LAND_COST = 4 / 1000     # ms of score per km on land: we cannot tell land from sea, so prefer landings near the hops
# Countries joined by land (and by fiber across it). Islands and unlisted countries are never "over land".
LANDMASS = {}
for _group, _codes in (
        ("north america", "US CA MX GT BZ SV HN NI CR PA"),
        ("south america", "AR BO BR CL CO EC GY PE PY SR UY VE GF"),
        ("eurasia", "PT ES AD FR BE NL LU DE CH LI AT IT SM VA MC DK NO SE FI EE LV LT PL CZ SK HU SI HR BA RS ME MK AL GR BG RO MD UA "
                    "BY RU TR GE AM AZ KZ UZ TM KG TJ AF IR IQ SY LB JO IL PS SA AE OM QA KW BH YE PK IN NP BT BD MM TH LA KH VN MY SG "
                    "CN MN KP KR HK MO"),
        ("africa", "EG LY TN DZ MA EH MR ML NE TD SD SS ER DJ ET SO KE UG RW BI TZ CD CG CF CM NG BJ TG GH CI LR SL GN GW SN GM BF "
                   "GA GQ AO ZM MW MZ ZW BW NA ZA LS SZ")):
    LANDMASS.update(dict.fromkeys(_codes.split(), _group))
STOP = {"the", "telecom", "telecommunications", "communications", "communication", "network", "networks", "global",
        "international", "limited", "ltd", "inc", "corp", "corporation", "group", "company", "holdings", "services",
        "data", "systems", "cable", "cables", "telecomunicacoes", "telecomunicaciones", "comunicaciones"}


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(min(1, h)))


def words(s):
    return re.findall(r"[a-z0-9]+", (s or "").lower())


# ---------------------------------------------------------------- data
def download(path, ua, pause=0.15):
    """Fetch every cable's route, landing stations and owners into one compact file."""
    def get(u):
        with urllib.request.urlopen(urllib.request.Request(API + u, headers={"User-Agent": ua}), timeout=60) as r:
            return json.load(r)
    geo = {}
    for f in get("cable/cable-geo.json")["features"]:
        g = f.get("geometry") or {}
        lines = g.get("coordinates") if g.get("type") == "MultiLineString" else [g.get("coordinates")] if g.get("type") == "LineString" else []
        geo.setdefault(f["properties"]["id"], []).extend(lines)
    points = {f["properties"]["id"]: f["geometry"]["coordinates"] for f in get("landing-point/landing-point-geo.json")["features"]}
    out = []
    for c in get("cable/all.json"):
        try:
            d = get(f"cable/{c['id']}.json")
        except Exception:
            continue
        time.sleep(pause)
        if d.get("is_planned") or c["id"] not in geo:
            continue
        lands = [{"name": p["name"], "lon": points[p["id"]][0], "lat": points[p["id"]][1]} for p in d.get("landing_points") or [] if p.get("id") in points]
        if len(lands) >= 2:
            out.append({"id": c["id"], "name": d.get("name") or c["name"], "owners": d.get("owners") or "", "year": d.get("rfs_year"),
                        "landings": lands, "lines": [[[round(x, 4), round(y, 4)] for x, y in ln] for ln in geo[c["id"]] if ln]})
    if len(out) < 100:
        raise RuntimeError("cable data looks incomplete")
    tmp = path + ".part"
    with open(tmp, "w") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.replace(tmp, path)


class Cable:
    def __init__(self, d):
        self.id, self.name, self.owners, self.landings = d["id"], d["name"], d["owners"], d["landings"]
        self.owner_words = set(words(self.owners))
        short = re.findall(r"\(([^)]+)\)", self.name) + ([self.name] if " " not in self.name.strip() else [])
        self.tags = {re.sub(r"[^a-z0-9]", "", t.lower()) for s in short for t in re.split(r"[/,]", s)} - {""}
        self.tags = {t for t in self.tags if len(t) >= 4}
        self.lines, self.graph, self.routes = d["lines"], None, {}

    def _build(self):
        """Vertices of the cable drawing joined into a graph, so distances follow the cable."""
        key = lambda p: (round(p[1], 3), round(180.0 if p[0] == -180 else p[0], 3))
        g = {}
        for ln in self.lines:
            for a, b in zip(ln, ln[1:]):
                ka, kb = key(a), key(b)
                w = km(ka, kb)
                g.setdefault(ka, []).append((kb, w))
                g.setdefault(kb, []).append((ka, w))
        self.graph = g
        self.snap = []                                   # each landing's nearest point on the drawing
        for L in self.landings:
            v = min(g, key=lambda v: km(v, (L["lat"], L["lon"])), default=None)
            self.snap.append(v if v and km(v, (L["lat"], L["lon"])) < 150 else None)

    def reach(self, i):
        """{landing j: (km along the cable from landing i, [[lat, lon], ...])} for every landing reachable from i."""
        if i in self.routes:
            return self.routes[i]
        if self.graph is None:
            self._build()
        out, a = {}, self.snap[i]
        if a:
            dist, prev, todo = {a: 0.0}, {}, [(0.0, a)]
            while todo:
                d, v = heapq.heappop(todo)
                if d > dist.get(v, 1e18):
                    continue
                for w, c in self.graph[v]:
                    if d + c < dist.get(w, 1e18):
                        dist[w], prev[w] = d + c, v
                        heapq.heappush(todo, (d + c, w))
            for j, b in enumerate(self.snap):
                if j != i and b in dist:
                    path, v = [b], b
                    while v != a:
                        v = prev[v]
                        path.append(v)
                    path.reverse()
                    step = max(1, len(path) // 80)               # enough points to draw it
                    out[j] = (dist[b], [list(p) for p in path[::step]] + ([list(path[-1])] if (len(path) - 1) % step else []))
        self.routes[i] = out
        return out

    def route(self, i, j):
        """(km along the cable between landings i and j, [[lat, lon], ...]) or None."""
        return self.reach(i).get(j)

    def point(self, i):
        return (self.landings[i]["lat"], self.landings[i]["lon"])


class Cables:
    """Loads the cable file and reloads it when it is replaced."""

    def __init__(self, path):
        self.path, self.mtime, self.items, self.lock = path, None, [], threading.Lock()

    def get(self):
        with self.lock:
            try:
                m = os.stat(self.path).st_mtime
                if m != self.mtime:
                    with open(self.path) as fh:
                        self.items, self.mtime = [Cable(d) for d in json.load(fh)], m
            except (OSError, ValueError):
                pass
            return self.items


# ---------------------------------------------------------------- guessing
def org_words(as_name):
    """Distinctive words of a network's name: 'AS30844 Liquid Telecommunications Ltd' -> {'liquid'}."""
    return {w for w in words(as_name)[1:] if len(w) >= 4 and w not in STOP}


def clues(c, near_names, near_orgs):
    """(named in a router name, matching owner) for one cable."""
    word = next((o for o in sorted(near_orgs) if o in c.owner_words), None)
    return bool(c.tags & near_names), word and next((o.strip() for o in c.owners.split(",") if word in words(o)), word)


def leg(c, i, j):
    return {"id": c.id, "name": c.name, "from": c.landings[i]["name"], "to": c.landings[j]["name"]}


def single(cables, a, b, budget, near_names, near_orgs):
    """One cable from near a to near b."""
    found = []
    for c in cables:
        la = [(i, km(a, c.point(i)) * LAND_DETOUR) for i in range(len(c.landings)) if km(a, c.point(i)) <= min(MAX_LAND_KM, budget)]
        lb = [(j, km(b, c.point(j)) * LAND_DETOUR) for j in range(len(c.landings)) if km(b, c.point(j)) <= min(MAX_LAND_KM, budget)]
        best = None
        for i, land_a in la:
            for j, land_b in lb:
                if i == j or land_a + land_b + km(c.point(i), c.point(j)) > budget:
                    continue                                   # cannot fit, even in a straight line
                r = c.route(i, j)
                if r and land_a + r[0] + land_b <= budget:
                    cost = (land_a + land_b) * LAND_COST
                    if best is None or cost < best[0]:
                        best = (cost, land_a + r[0] + land_b, [leg(c, i, j)], r[1])
        if best:
            named, owner = clues(c, near_names, near_orgs)
            found.append((best, named, owner))
    return found


def chained(cables, a, b, budget, near_names, near_orgs, join_km=150):
    """Two cables, joined where a landing of one is near a landing of the other (Fortaleza, Marseille, ...)."""
    def ends(pt):                                          # (landing point, km so far, cable, near landing, far landing, route)
        out = []
        for c in cables:
            for i in range(len(c.landings)):
                land = km(pt, c.point(i)) * LAND_DETOUR
                if land > min(MAX_LAND_KM, budget):
                    continue
                for j, (d, pts) in c.reach(i).items():
                    if land + d <= budget:
                        out.append((c.point(j), land + d, c, i, j, pts, land))
        return out
    starts, finishes = ends(a), ends(b)
    grid = {}
    for f in finishes:
        grid.setdefault((round(f[0][0]), round(f[0][1])), []).append(f)
    best = {}
    for s in starts:
        for dy in (-2, -1, 0, 1, 2):
            for dx in (-2, -1, 0, 1, 2):
                for f in grid.get((round(s[0][0]) + dy, round(s[0][1]) + dx), []):
                    if f[2] is s[2]:
                        continue
                    hop_km = km(s[0], f[0])
                    total = s[1] + hop_km * LAND_DETOUR + f[1]
                    if hop_km > join_km or total > budget:
                        continue
                    cost = (s[6] + f[6] + hop_km) * LAND_COST + 2         # a second cable is a little less likely
                    key = (s[2].id, f[2].id)
                    if key not in best or cost < best[key][0][0]:
                        route = s[5] + f[5][::-1]
                        best[key] = ((cost, total, [leg(s[2], s[3], s[4]), leg(f[2], f[4], f[3])], route), s[2], f[2])
    found = []
    for (cost, total, legs, route), c1, c2 in best.values():
        n1, o1 = clues(c1, near_names, near_orgs)
        n2, o2 = clues(c2, near_names, near_orgs)
        found.append(((cost, total, legs, route), n1 or n2, o1 or o2))
    return found


def candidates(cables, a, b, delta, near_names, near_orgs, limit=3):
    """Cables, or pairs of cables, that could carry a jump from point a to point b that added `delta` ms."""
    budget = (delta + TOLERANCE_MS) * KM_PER_MS
    found = single(cables, a, b, budget, near_names, near_orgs) or chained(cables, a, b, budget, near_names, near_orgs)
    out = []
    for (cost, total, legs, route), named, owner in found:
        out.append({"score": cost - (40 if named else 0) - (15 if owner else 0), "id": legs[0]["id"],
                    "name": " + ".join(x["name"] for x in legs), "from": legs[0]["from"], "to": legs[-1]["to"],
                    "via": legs, "km": round(total), "spare": round(delta - total / KM_PER_MS, 1),
                    "named": named, "owner": owner, "route": route})
    out.sort(key=lambda x: x["score"])
    if not out:
        return []
    keep = [x for x in out if x["score"] <= out[0]["score"] + 10][:limit]   # close runners-up only
    for x in keep[1:]:
        x.pop("route")
    for x in keep:
        x.pop("score")
    return keep


def guess(hops, src_geo, cables):
    """Add `cable` guesses to hops where the trace probably crossed the sea: every crossing gets its own."""
    if not cables:
        return hops
    prev = {"hop": 0, "geo": src_geo, "best": 0.0, "name": None, "as": src_geo and src_geo.get("as")} if src_geo else None
    names, orgs = set(), set()
    for h in hops:
        if h.get("name"):
            parts = re.split(r"[.\-_]", h["name"].lower())
            names |= set(parts) | {re.sub(r"\d+$", "", t) for t in parts}
        orgs |= org_words(h.get("as"))
        g = h.get("geo")
        if not h.get("ip") or h.get("best") is None or not g or g.get("method") == "estimated":
            continue
        if prev and prev["geo"]:
            a, b = (prev["geo"]["lat"], prev["geo"]["lon"]), (g["lat"], g["lon"])
            delta = h["best"] - prev["best"]
            far = km(a, b)
            cross = prev["geo"].get("countryCode") != g.get("countryCode") or far >= 3000
            if far >= MIN_KM and cross and delta + TOLERANCE_MS > far / KM_PER_MS:
                c = candidates(cables, a, b, delta, names, orgs | org_words(prev.get("as")))
                if c:
                    lm = LANDMASS.get(prev["geo"].get("countryCode"))
                    h["cable"] = {"from": prev["hop"], "guesses": c,       # land: a route over land would fit too
                                  "land": bool(lm) and lm == LANDMASS.get(g.get("countryCode")) and far * LAND_DETOUR <= (delta + TOLERANCE_MS) * KM_PER_MS}
            names, orgs = set(), set()                         # clues start again from this hop
            if h.get("name"):
                names |= set(re.split(r"[.\-_]", h["name"].lower()))
            orgs |= org_words(h.get("as"))
        prev = h
    return hops

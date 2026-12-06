"""Guesses which submarine cable a long jump in a trace may have crossed.

Data: TeleGeography's Submarine Cable Map (https://www.submarinecablemap.com),
CC BY-NC-SA 3.0, so non-commercial use only. Menzil downloads it to its state
directory when MENZIL_CABLES=1; it is not part of this repository.

For a jump from hop A to hop B, a cable fits when getting from A to one of its
landing stations over land, along the cable to another landing station, and on
over land to B fits inside the extra latency between A and B (light in fiber:
about 100 km per ms of round trip). Fitting cables are ranked by how close
their landing stations are to the two hops; a cable named in a router name,
or owned by a network seen at the jump, moves up. It is a guess: traceroute never sees the cable.
"""
import heapq, json, math, os, re, threading, time, urllib.request

API = "https://www.submarinecablemap.com/api/v3/"
KM_PER_MS = 100          # round trip
LAND_DETOUR = 1.25       # roads and fiber on land are longer than the straight line
MAX_LAND_KM = 2500       # landing station at most this far from a hop
MIN_KM = 300             # shorter jumps are not worth guessing about
LAND_COST = 4 / 1000     # ms of score per km on land: we cannot tell land from sea, so prefer landings near the hops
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

    def route(self, i, j):
        """(km along the cable between landings i and j, [[lat, lon], ...]) or None."""
        if (i, j) in self.routes:
            return self.routes[(i, j)]
        if self.graph is None:
            self._build()
        snap = lambda L: min(self.graph, key=lambda v: km(v, (L["lat"], L["lon"])), default=None)
        a, b, res = snap(self.landings[i]), snap(self.landings[j]), None
        if a and b and km(a, (self.landings[i]["lat"], self.landings[i]["lon"])) < 150 and km(b, (self.landings[j]["lat"], self.landings[j]["lon"])) < 150:
            dist, prev, todo = {a: 0.0}, {}, [(0.0, a)]
            while todo:
                d, v = heapq.heappop(todo)
                if v == b:
                    break
                if d > dist.get(v, 1e18):
                    continue
                for w, c in self.graph[v]:
                    if d + c < dist.get(w, 1e18):
                        dist[w], prev[w] = d + c, v
                        heapq.heappush(todo, (d + c, w))
            if b in dist:
                path, v = [b], b
                while v != a:
                    v = prev[v]
                    path.append(v)
                path.reverse()
                step = max(1, len(path) // 80)                   # enough points to draw it
                res = (dist[b], [list(p) for p in path[::step]] + ([list(path[-1])] if (len(path) - 1) % step else []))
        self.routes[(i, j)], self.routes[(j, i)] = res, res and (res[0], res[1][::-1])
        return res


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


def candidates(cables, a, b, delta, near_names, near_orgs, limit=3):
    """Cables that could carry a jump from point a to point b that added `delta` ms."""
    budget = (delta + 3) * KM_PER_MS
    found = []
    for c in cables:
        la = [(i, L) for i, L in enumerate(c.landings) if km(a, (L["lat"], L["lon"])) <= min(MAX_LAND_KM, budget)]
        lb = [(j, L) for j, L in enumerate(c.landings) if km(b, (L["lat"], L["lon"])) <= min(MAX_LAND_KM, budget)]
        best = None
        for i, Li in la:
            land_a = km(a, (Li["lat"], Li["lon"])) * LAND_DETOUR
            for j, Lj in lb:
                if i == j:
                    continue
                land_b = km(b, (Lj["lat"], Lj["lon"])) * LAND_DETOUR
                if land_a + land_b + km((Li["lat"], Li["lon"]), (Lj["lat"], Lj["lon"])) > budget:
                    continue                                   # cannot fit, even in a straight line
                r = c.route(i, j)
                if not r:
                    continue
                total = land_a + r[0] + land_b
                # Spare delay cannot tell cables apart (routers add their own), so prefer landings near the hops.
                cost = (land_a + land_b) * LAND_COST + max(0.0, delta - total / KM_PER_MS) * 0.1
                if total <= budget and (best is None or cost < best[0]):
                    best = (cost, total, i, j, r[1])
        if not best:
            continue
        cost, total, i, j, pts = best
        named = bool(c.tags & near_names)
        word = next((o for o in sorted(near_orgs) if o in c.owner_words), None)
        owner = word and next((o.strip() for o in c.owners.split(",") if word in words(o)), word)
        spare = delta - total / KM_PER_MS                      # delay the route does not explain
        score = cost - (40 if named else 0) - (15 if owner else 0)
        found.append({"score": score, "id": c.id, "name": c.name, "km": round(total), "spare": round(spare, 1),
                      "from": c.landings[i]["name"], "to": c.landings[j]["name"], "named": named, "owner": owner, "route": pts})
    found.sort(key=lambda x: x["score"])
    if not found:
        return []
    top = found[0]["score"]
    keep = [x for x in found if x["score"] <= top + 10][:limit]  # close runners-up only
    for x in keep[1:]:
        x.pop("route")
    for x in keep:
        x.pop("score")
    return keep


def guess(hops, src_geo, cables):
    """Add `cable` guesses to hops where the trace probably crossed the sea."""
    if not cables:
        return hops
    prev = {"hop": 0, "geo": src_geo, "best": 0.0, "name": None, "as": src_geo and src_geo.get("as")} if src_geo else None
    names, orgs = set(), set()
    for h in hops:
        if h.get("name"):
            names |= {re.sub(r"\d+$", "", t) for t in re.split(r"[.\-_]", h["name"].lower())} | {t for t in re.split(r"[.\-_]", h["name"].lower())}
        orgs |= org_words(h.get("as"))
        g = h.get("geo")
        if not h.get("ip") or h.get("best") is None or not g or g.get("method") == "estimated":
            continue
        if prev and prev["geo"]:
            a, b = (prev["geo"]["lat"], prev["geo"]["lon"]), (g["lat"], g["lon"])
            delta = h["best"] - prev["best"]
            far = km(a, b)
            cross = prev["geo"].get("countryCode") != g.get("countryCode") or far >= 3000
            if far >= MIN_KM and cross and delta > far / KM_PER_MS * 0.8:
                near_orgs = orgs | org_words(prev.get("as"))
                c = candidates(cables, a, b, delta, names, near_orgs)
                if c:
                    h["cable"] = {"from": prev["hop"], "guesses": c}
            names, orgs = set(), set()                         # clues start again from this hop
            if h.get("name"):
                names |= set(re.split(r"[.\-_]", h["name"].lower()))
            orgs |= org_words(h.get("as"))
        prev = h
    return hops

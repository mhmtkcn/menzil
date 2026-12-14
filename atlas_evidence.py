"""Read existing public Atlas ping results. Never submit measurements."""
import ipaddress
import json
import math
import statistics
import threading
import time
import urllib.parse
import urllib.request

from itertools import combinations

BASE = "https://atlas.ripe.net/api/v2/"
MAX_BYTES = 6 * 1024 * 1024
MAX_AGE = 3600
MAX_SKEW = 300
MARGIN = 300  # km of combined allowance for imprecise probe locations
_lock = threading.Lock()
_cache = {}
_inflight = set()
_budget = []


def read(path, **query):
    url = BASE + path + "?" + urllib.parse.urlencode(query)
    req = urllib.request.Request(url, headers={"User-Agent": "menzil (+https://github.com/mhmtkcn/menzil)"})
    with urllib.request.urlopen(req, timeout=5) as response:
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Atlas response too large")
    return json.loads(raw)


def samples(latest, ip, now):
    """One recent median per probe. Reject DNS drift and single replies."""
    rows = latest.values() if isinstance(latest, dict) else latest
    out = {}
    for group in rows:
        if not group:
            continue
        row = group[0] if isinstance(group, list) else group
        try:
            pid, ts = int(row["prb_id"]), int(row["timestamp"])
            if pid <= 0 or not 0 <= now - ts <= MAX_AGE or ipaddress.ip_address(row["dst_addr"]) != ip:
                continue
            rtts = sorted(p["rtt"] for p in row["result"]
                          if isinstance(p.get("rtt"), (float, int)) and 0 < p["rtt"] < 2000)
            if len(rtts) >= 2:
                out[pid] = (ts, statistics.median(rtts))
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return out


def position(lat, lon):
    """Earth-centered coordinates in km. Compute once per probe, not per pair."""
    phi, theta = math.radians(lat), math.radians(lon)
    radius = 6371 * math.cos(phi)
    return radius * math.cos(theta), radius * math.sin(theta), 6371 * math.sin(phi)


def evaluate(points, probes):
    """Compare lower bounds on separation with upper bounds on RTT reach."""
    located = {}
    for probe in probes:
        try:
            pid = int(probe["id"])
            ts, rtt = points[pid]
            lon, lat = probe["geometry"]["coordinates"]
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            located[pid] = position(lat, lon), {
                "probe": pid, "cc": probe.get("country_code") or "?", "time": ts, "ms": round(rtt, 3)
            }
        except (KeyError, ValueError, TypeError):
            continue
    pairs = []
    for (a, x), (b, y) in combinations(located.values(), 2):
        if abs(x["time"] - y["time"]) > MAX_SKEW:
            continue
        reach = (points[x["probe"]][1] + points[y["probe"]][1]) * 150
        chord = math.dist(a, b)
        if chord > reach + MARGIN:
            pairs.append((chord - reach, chord, reach, x, y))
    out = {"count": len(located), "state": "unknown", "probes": []}
    if pairs:
        _, chord, reach, x, y = max(pairs, key=lambda pair: pair[0])
        # A single misplaced probe can conflict with many others. Require
        # corroboration from a pair sharing neither endpoint with the first.
        strongest = {x["probe"], y["probe"]}
        independent = any(strongest.isdisjoint((u["probe"], v["probe"])) for _, _, _, u, v in pairs)
        out.update(state="likely" if independent else "possible",
                   distance=math.floor(chord), reach=math.ceil(reach), probes=[x, y])
    return out


def lookup(ip, now):
    data = read("measurements/", target_ip=str(ip), type="ping", status=2, is_public="true", page_size=25)
    measurements = sorted(data["results"], key=lambda m: m.get("participant_count") or 0, reverse=True)
    best = {"state": "unknown", "count": 0, "probes": []}
    for m in measurements[:2]:
        mid = int(m["id"])
        latest = read(f"measurements/{mid}/latest/", public_only="true", lookback_days=1)
        points = samples(latest, ip, now)
        if not points:
            continue
        ids = sorted(points, key=lambda pid: points[pid][1])[:80]
        probes = read("probes/", id__in=",".join(map(str, ids)), page_size=80, is_public="true")
        result = evaluate(points, probes["results"])
        result["measurement"] = mid
        if result["state"] != "unknown":
            return result
        if result["count"] > best["count"]:
            best = result
    return best


def check(address):
    """Bound remote work separately from live traces. A busy lookup returns None."""
    ip = ipaddress.ip_address(address)
    if not ip.is_global:
        return None
    now = time.time()
    with _lock:
        hit = _cache.get(ip)
        if hit and hit["checked"] > now - 900:
            return hit
        _budget[:] = [t for t in _budget if t > now - 60]
        if ip in _inflight or len(_inflight) >= 2 or len(_budget) >= 6:
            return None
        _budget.append(now)
        _inflight.add(ip)
    try:
        result = lookup(ip, now)
        result["checked"] = int(now)
        with _lock:
            if len(_cache) >= 512:
                _cache.pop(next(iter(_cache)))
            _cache[ip] = result
        return result
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        return None
    finally:
        with _lock:
            _inflight.discard(ip)

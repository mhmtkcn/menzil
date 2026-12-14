"""Geographic evidence helpers for Menzil; no network or database access."""
import math
import re
import unicodedata

from cities import CITIES, CODES

KM_PER_MS_RTT = 100      # light in fiber covers ~200 km per ms one way, so ~100 km per ms of round trip
SLACK_KM = 50

def norm(city):
    city = unicodedata.normalize("NFKD", city or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", city)


def city_candidate(key, method, detail):
    c = CITIES.get(key)
    if not c:
        return None
    return {"label": f"{c[0]}, {c[1]}", "countryCode": c[1], "lat": c[2], "lon": c[3], "method": method, "detail": detail}


def from_router_name(name):
    """City from codes operators put in router names: mia1, baq1, dfw01, londen12, sao-paulo."""
    if not name:
        return None
    for label in name.lower().split(".")[:-2]:          # ignore the operator's own domain
        parts = [re.sub(r"\d+$", "", t) for t in re.split(r"[-_]", label)]
        joined = ["".join(parts[i:j]) for i in range(len(parts)) for j in range(i + 2, min(len(parts), i + 3) + 1)]
        for tok in joined + parts:                       # multi-word names first ("sao-paulo")
            tok = re.sub(r"\d+", "", tok)
            if len(tok) >= 3 and tok in CODES:
                return city_candidate(CODES[tok], "router name", tok)
    return None


def registered_candidate(reg):
    if not reg or reg.get("lat") is None:
        return None
    label = ", ".join(dict.fromkeys(x for x in (reg.get("city"), reg.get("regionName"), reg.get("countryCode")) if x))
    return {"label": label, "countryCode": reg.get("countryCode"), "lat": reg["lat"], "lon": reg["lon"],
            "method": "registered", "detail": "DB-IP"}


def describe(cand):
    return {"registered": "Registered in ", "measured": "RIPE IPmap says ", "router name": "Its name points to ",
            "exchange": "PeeringDB lists it in "}.get(cand["method"], "") + cand["label"]


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(min(1.0, h)))


def fits(cand, src, rtt):
    """True if a reply in `rtt` ms could physically come from `cand` (speed of light in fiber)."""
    if not cand or src is None or rtt is None:
        return bool(cand)
    return km(src, (cand["lat"], cand["lon"])) <= rtt * KM_PER_MS_RTT + SLACK_KM

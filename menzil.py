#!/usr/bin/env python3
"""Menzil: a visual traceroute.

Runs mtr from this server to a public host and returns every hop with the most
trustworthy location it can find for it. The web page in web/ draws the result
on a map.

    GET <prefix>/api/challenge                a proof-of-work puzzle, JSON
    GET <prefix>/api?host=<host>&pow=<puzzle>:<nonce>[&fam=4|6]   trace a host, JSON
    GET <prefix>/api/r/<id>                   a saved trace, JSON
    GET <prefix>/api/info                     server and public sources, JSON
    GET <prefix>/api/lg?type=...&target=...&pow=...   optional node queries

It listens on 127.0.0.1 by default; put nginx (or another proxy) in front.
"""
import shutil
from collections import Counter
import base64, gzip, hashlib, hmac, ipaddress, json, math, os, re, socket, subprocess, sys, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

# Trust forwarding headers only when the immediate peer is explicitly allowed.
TRUSTED_PROXIES = tuple(ipaddress.ip_network(n.strip(), strict=True) for n in
                        os.environ.get("MENZIL_TRUSTED_PROXIES", "").split(",") if n.strip())
HTTP_CONNECTIONS = int(os.environ.get("MENZIL_HTTP_CONNECTIONS", "48"))
if HTTP_CONNECTIONS < 1:
    raise ValueError("MENZIL_HTTP_CONNECTIONS must be positive")

def visitor_address(peer, forwarded, trusted=None):
    trusted = TRUSTED_PROXIES if trusted is None else trusted
    address = ipaddress.ip_address(peer)
    if forwarded and any(address in network for network in trusted):
        try:
            if "%" not in forwarded:
                return str(ipaddress.ip_address(forwarded.strip()))
        except ValueError:
            pass
    return str(address)

class BoundedHTTPServer(ThreadingHTTPServer):
    def __init__(self, *args, **kwargs):
        self.connections = threading.BoundedSemaphore(HTTP_CONNECTIONS)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            request.settimeout(15)
            super().process_request(request, client_address)
        except BaseException:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cities import CITIES  # noqa: E402
from geo import (KM_PER_MS_RTT, SLACK_KM, city_candidate, describe, fits,  # noqa: E402
                 from_router_name, km, norm, registered_candidate)
import mmdb  # noqa: E402
import cables  # noqa: E402
from probes import RawTrace, trace, ping, CYCLES  # noqa: E402,F401

VERSION = "2.0.0-dev"
IPMAP = os.environ.get("MENZIL_IPMAP", "0") == "1"
ENRICH_SECONDS = 1.0  # shared post-mtr wait for optional IPmap and RIPEstat data
LISTEN = (os.environ.get("MENZIL_ADDR", "127.0.0.1"), int(os.environ.get("MENZIL_PORT", "8090")))
MAX_CONCURRENT = int(os.environ.get("MENZIL_MAX_TRACES", "3"))  # mtr runs at once, server-wide
RATE = int(os.environ.get("MENZIL_RATE", "6"))                 # fresh traces per client network per minute
RATE_HOUR = int(os.environ.get("MENZIL_RATE_HOUR", "30"))      # ... and per hour
TARGET_RATE = int(os.environ.get("MENZIL_TARGET_RATE", "10"))  # fresh traces into one target network per hour
GLOBAL_RATE = int(os.environ.get("MENZIL_GLOBAL_RATE", "300")) # fresh traces per hour, server-wide
CACHE_TTL = int(os.environ.get("MENZIL_CACHE", "300"))         # seconds a result is reused for the same target
POW_BITS = int(os.environ.get("MENZIL_POW_BITS", "16"))        # proof-of-work difficulty; 0 turns it off
POW_TTL = 600
GEO_TTL = 24 * 3600
ROUTE_TTL = int(os.environ.get("MENZIL_ROUTE_TTL", "300"))
LG_CONFIG = os.environ.get("MENZIL_LG")
NODE = os.environ.get("MENZIL_NODE") == "1"
RIB = os.environ.get("MENZIL_RIB")
RIB_AGE = int(os.environ.get("MENZIL_RIB_AGE", "300"))
LOCATIONS = []
ROUTER_CONFIG = os.environ.get("MENZIL_ROUTERS")
DEVICES = {}
POLICY = set(os.environ.get("MENZIL_QUERIES", "ping traceroute mtr bgp_route bgp_aspath bgp_community").split())
MAP = os.environ.get("MENZIL_MAP", "1") != "0"
if NODE or RIB or LG_CONFIG or ROUTER_CONFIG:
    import routers
    import looking_glass
    if LG_CONFIG:
        LOCATIONS = looking_glass.location_list(LG_CONFIG)
    elif NODE or RIB:
        enabled = list(looking_glass.BGP) if RIB else []
        if NODE:
            enabled.extend(("ping", "traceroute", "mtr"))
        LOCATIONS = [dict(label=os.environ.get("MENZIL_LABEL", "Local"), base="./",
                          driver="menzil", vrf="global", queries=enabled)]
    if ROUTER_CONFIG:
        DEVICES, public_sites = routers.inventory(ROUTER_CONFIG)
        LOCATIONS.extend(public_sites)
    for site in LOCATIONS:
        if site["base"] == "./" and site["driver"] in ("menzil", "router"):
            site["queries"] = [k for k in site["queries"] if k in POLICY]
    LOCATIONS = [s for s in LOCATIONS if s["queries"]]


def ready():
    if not MAP and not LOCATIONS:
        return False
    if MAP or (NODE and POLICY.intersection(("mtr", "traceroute"))):
        if not shutil.which("mtr"):
            return False
    if NODE and "ping" in POLICY and not shutil.which("ping"):
        return False
    if DEVICES and not (shutil.which("ssh") and os.access(routers.CONFIG, os.R_OK)):
        return False
    if RIB:
        try:
            looking_glass.search(RIB, "bgp_route", "0.0.0.0/0", RIB_AGE)
        except Exception:
            return False
    return True


responses = Counter()
metrics_lock = threading.Lock()

# Registered locations come from local MaxMind-format databases. By default Menzil keeps
# DB-IP's free "Lite" databases (CC BY 4.0) in its state directory and refreshes them monthly.
DB_DIR = os.environ.get("MENZIL_DB_DIR") or os.environ.get("STATE_DIRECTORY", "/var/lib/menzil").split(":")[0]
CITY_DB = os.environ.get("MENZIL_CITY_DB") or os.path.join(DB_DIR, "dbip-city-lite.mmdb")
ASN_DB = os.environ.get("MENZIL_ASN_DB") or os.path.join(DB_DIR, "dbip-asn-lite.mmdb")
DB_UPDATE = os.environ.get("MENZIL_DB_UPDATE", "0" if os.environ.get("MENZIL_CITY_DB") else "1") == "1"
HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}\.?$")
UA = "menzil (+https://github.com/mhmtkcn/menzil)"
# Finished traces are saved so a shared link shows the same result later.
SAVE = os.environ.get("MENZIL_SAVE", "1") == "1"
KEEP_DAYS = int(os.environ.get("MENZIL_KEEP_DAYS", "0"))  # 0 keeps saved traces forever
RESULTS_DIR = os.path.join(DB_DIR, "results")
RESULT_ID_RE = re.compile(r"^[a-z2-7]{10}$")
# The page shows how many traces this server has run. COUNT_START is added to the count,
# for an instance that ran traces before it kept count.
COUNT_START = int(os.environ.get("MENZIL_COUNT_START", "0"))
COUNT_FILE = os.path.join(DB_DIR, "count.json")
# Submarine cable guesses use TeleGeography's map data, which is licensed for non-commercial
# use only (CC BY-NC-SA 3.0), so they are off unless you turn them on.
CABLES = os.environ.get("MENZIL_CABLES", "0") == "1"
CABLE_FILE = os.path.join(DB_DIR, "cables.json")
# Where people report misuse or problems with this instance: a URL or an email address.
CONTACT = os.environ.get("MENZIL_CONTACT", "https://github.com/mhmtkcn/menzil/issues")
CONFIDENT = ("exchange", "router name", "measured")
NEAR_MS = 5              # a hop without a location is drawn beside the last confident hop only when it answers this close to it

slots = threading.BoundedSemaphore(MAX_CONCURRENT)
ipmap_cache, ipmap_lock = {}, threading.Lock()
route_cache, route_lock = {}, threading.Lock()   # destination prefix and RPKI status from RIPEstat
ix_nets = {4: (), 6: ()}   # immutable snapshots, replaced on a successful refresh
pool = ThreadPoolExecutor(16)     # RIPE IPmap and RIPEstat lookups
# Never let stalled libc DNS lookups occupy every HTTP connection, or queue
# unbounded work after requests have timed out. Slots belong to futures until
# those futures actually finish, not to the waiting HTTP handler.
DNS_WORKERS = max(1, min(4, HTTP_CONNECTIONS // 2))
DNS_TIMEOUT = 3.0
dns_slots = threading.BoundedSemaphore(DNS_WORKERS)
dns_pool = ThreadPoolExecutor(DNS_WORKERS)
dns_lock = threading.Lock()


# ---------------------------------------------------------------- input and limits
class Limiter:
    """Sliding-window counter per key. The table is bounded, so forged keys cannot grow it forever."""

    def __init__(self, limit, window):
        self.limit, self.window, self.seen, self.lock = limit, window, {}, threading.Lock()

    def _active(self, key, now):
        # Called under self.lock. Empty buckets are not retained.
        q = [t for t in self.seen.get(key, []) if now - t < self.window]
        if q:
            self.seen[key] = q
        else:
            self.seen.pop(key, None)
        return q

    def peek(self, key):
        return self.count(key) < self.limit

    def count(self, key):
        with self.lock:
            return len(self._active(key, time.time()))

    def wait(self, key):
        """Seconds until `key` is under its limit again (0 if it is now)."""
        now = time.time()
        with self.lock:
            q = sorted(self._active(key, now))
        return 0 if len(q) < self.limit else max(1, math.ceil(q[-self.limit] + self.window - now))

    def add(self, key):
        now = time.time()
        with self.lock:
            self.seen[key] = self._active(key, now) + [now]
            if len(self.seen) > 20000:
                for k in [k for k, v in self.seen.items() if not v or now - v[-1] > self.window]:
                    self.seen.pop(k, None)


per_minute, per_hour = Limiter(RATE, 60), Limiter(RATE_HOUR, 3600)
per_target, overall = Limiter(TARGET_RATE, 3600), Limiter(GLOBAL_RATE, 3600)
dns_client = Limiter(20, 60)
dns_total = Limiter(120, 60)
recent = Limiter(10 ** 9, 600)           # only counted: makes the browser check harder for busy networks
running, running_lock = set(), threading.Lock()
cache, cache_lock = {}, threading.Lock()
pow_secret, pow_used, pow_lock = os.urandom(32), {}, threading.Lock()


def is_public(addr):
    try:
        return ipaddress.ip_address(addr).is_global
    except ValueError:
        return False


def network_of(addr):
    """Group addresses the way one user or one site usually holds them: a /24, or a /48 for IPv6."""
    try:
        a = ipaddress.ip_address(addr)
    except ValueError:
        return addr
    return str(ipaddress.ip_network(f"{a}/{24 if a.version == 4 else 48}", strict=False))


limit_lock = threading.Lock()


def check_limits(client_net, target_net):
    # Charge all windows together, including when several clients share a destination.
    with limit_lock:
        return _charge(client_net, target_net)


def _charge(client_net, target_net):
    """None if a fresh trace may run now (and counts it), else (code, message, seconds to wait)."""
    if not (per_minute.peek(client_net) and per_hour.peek(client_net)):
        return "limit_you", "Too many traces from your network. Please wait and try again.", max(per_minute.wait(client_net), per_hour.wait(client_net))
    if target_net and not per_target.peek(target_net):
        return "limit_target", "That network has been traced a lot in the last hour. Please try again later.", per_target.wait(target_net)
    if not overall.peek("all"):
        return "limit_server", "This server has run its hourly share of traces. Please try again later.", overall.wait("all")
    for lim, key in ((per_minute, client_net), (per_hour, client_net), (per_target, target_net), (overall, "all"), (recent, client_net)):
        if key is not None:
            lim.add(key)
    return None


def start_running(client_net):
    """One trace at a time per visitor network: False if this network already has one running."""
    with running_lock:
        if client_net in running:
            return False
        running.add(client_net)
        return True


def stop_running(client_net):
    with running_lock:
        running.discard(client_net)


def new_result_id():
    return base64.b32encode(os.urandom(10)).decode().lower()[:10]


def result_path(rid):
    return os.path.join(RESULTS_DIR, rid[:2], rid + ".json")


def save_result(result):
    """Write a finished trace to disk and return its id, or None if saving is off or fails."""
    if not SAVE:
        return None
    rid = new_result_id()
    path = result_path(rid)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w") as f:
            json.dump(dict(result, id=rid), f, separators=(",", ":"))
        os.replace(tmp, path)
        return rid
    except OSError:
        return None


def load_result(rid):
    if not RESULT_ID_RE.match(rid or ""):
        return None
    try:
        with open(result_path(rid)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def prune_results():
    """Delete saved traces older than KEEP_DAYS, once a day."""
    while True:
        cutoff = time.time() - KEEP_DAYS * 86400
        try:
            for d in os.scandir(RESULTS_DIR):
                if d.is_dir():
                    for f in os.scandir(d.path):
                        if f.stat().st_mtime < cutoff:
                            os.remove(f.path)
        except OSError:
            pass
        time.sleep(24 * 3600)


class Counter:
    """Traces run, kept on disk so a restart does not reset it."""

    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        try:
            with open(path) as f:
                self.n = int(json.load(f)["traces"])
        except (OSError, ValueError, KeyError, TypeError):
            self.n = 0

    def add(self):
        with self.lock:
            self.n += 1
            try:
                tmp = self.path + ".part"
                with open(tmp, "w") as f:
                    json.dump({"traces": self.n}, f)
                os.replace(tmp, self.path)
            except OSError:
                pass
            return self.n


counter = Counter(COUNT_FILE)


def traces_run():
    return COUNT_START + counter.n


def cached(ip):
    with cache_lock:
        c = cache.get(ip)
        if c and time.time() - c[0] < CACHE_TTL:
            return c
        return None


def store(ip, result):
    now = time.time()
    with cache_lock:
        cache[ip] = (now, result)
        if len(cache) > 5000:
            for k in [k for k, v in cache.items() if now - v[0] >= CACHE_TTL]:
                cache.pop(k, None)


# A small proof-of-work puzzle stands in for a CAPTCHA: the browser spends about a second
# of CPU finding a nonce, which is nothing for one visitor and expensive for a bot
# sending thousands of traces. No third party sees the visitor.
def pow_bits_for(client_net):
    """The first traces cost the base difficulty; each further one within ten minutes doubles the work."""
    if POW_BITS <= 0:
        return 0
    return POW_BITS + min(8, max(0, recent.count(client_net) - 1))


def pow_sign(stamp, client_net):
    return hmac.new(pow_secret, f"{stamp}|{client_net}".encode(), hashlib.sha256).hexdigest()[:32]


def pow_challenge(client_net):
    bits = pow_bits_for(client_net)
    stamp = f"{int(time.time())}.{os.urandom(8).hex()}.{bits}"   # the difficulty is signed, so it cannot be lowered
    return {"challenge": f"{stamp}.{pow_sign(stamp, client_net)}", "bits": bits, "base": POW_BITS}


def leading_zero_bits(digest):
    n = 0
    for b in digest:
        if b:
            return n + 8 - b.bit_length()
        n += 8
    return n


def pow_ok(token, client_net):
    if POW_BITS <= 0:
        return True
    try:
        challenge, nonce = token.rsplit(":", 1)
        ts, rnd, bits, sig = challenge.split(".")
        if not token.isascii() or not nonce.isdigit() or len(nonce) > 12 or not bits.isdigit():
            return False
    except ValueError:
        return False
    now = time.time()
    if not ts.isdigit() or not 0 <= now - int(ts) < POW_TTL:
        return False
    if not hmac.compare_digest(sig, pow_sign(f"{ts}.{rnd}.{bits}", client_net)):
        return False
    if int(bits) < pow_bits_for(client_net):
        return False                                     # solved while this network was quieter: puzzles saved up don't help
    if leading_zero_bits(hashlib.sha256(f"{challenge}:{nonce}".encode()).digest()) < int(bits):
        return False
    with pow_lock:
        if challenge in pow_used:
            return False                                 # each puzzle buys one trace
        pow_used[challenge] = now
        if len(pow_used) > 20000:
            for k in [k for k, t in pow_used.items() if now - t > POW_TTL]:
                pow_used.pop(k, None)
    return True


class InputError(ValueError):
    """A bad target. `code` lets the page show the message in the visitor's language."""

    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def eligible_target(ip):
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and "%" not in str(ip)


def dns_lookup(target, client):
    if not dns_slots.acquire(blocking=False):
        raise InputError("dns_busy", "DNS lookups are busy. Try again shortly.", 503)
    try:
        with dns_lock:
            if not dns_client.peek(client) or not dns_total.peek("all"):
                raise InputError("dns_limit", "Too many DNS lookups. Please wait.", 429)
            dns_client.add(client)
            dns_total.add("all")
        future = dns_pool.submit(socket.getaddrinfo, target, None, type=socket.SOCK_DGRAM)
    except BaseException:
        dns_slots.release()
        raise
    future.add_done_callback(lambda _: dns_slots.release())
    try:
        return future.result(timeout=DNS_TIMEOUT)
    except FutureTimeout:
        raise InputError("dns_timeout", "DNS lookup timed out. Try again.", 503)


def resolve(target, family=None, client=None):
    """Return (ip, mtr family flag) for a public target, or raise InputError.

    family: None for automatic (IPv4 first), or 4 or 6 to insist on one."""
    target = target.strip()
    try:
        ip = ipaddress.ip_address(target.strip("[]"))
        if family and ip.version != family:
            raise InputError("wrong_family", f"That is not an IPv{family} address.")
    except InputError:
        raise
    except ValueError:
        if not HOSTNAME_RE.match(target):
            raise InputError("bad_host", "Enter a valid hostname or IP address.")
        try:
            infos = dns_lookup(target, client if client is not None else 'local')
        except socket.gaierror:
            raise InputError("no_resolve", "That hostname does not resolve.")
        addrs = sorted(dict.fromkeys(ipaddress.ip_address(i[4][0]) for i in infos), key=lambda a: a.version)  # resolver order, IPv4 first
        if family:
            addrs = [a for a in addrs if a.version == family]
            if not addrs:
                raise InputError("no_family", f"That hostname has no IPv{family} address.")
        public = [a for a in addrs if eligible_target(a)]
        if not public:
            raise InputError("not_public", "Only public internet addresses can be traced.")
        ip = public[0]
    if not eligible_target(ip):
        raise InputError("not_public", "Only public internet addresses can be traced.")
    return str(ip), ("-4" if ip.version == 4 else "-6")


# ---------------------------------------------------------------- location sources
def fetch_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class GeoDB:
    """Opens the databases lazily and reopens them when the files are replaced."""

    def __init__(self, path):
        self.path, self.reader, self.mtime, self.checked, self.lock = path, None, None, 0, threading.Lock()

    def get(self, ip):
        now = time.time()
        with self.lock:
            if now - self.checked > 60:
                self.checked = now
                try:
                    m = os.stat(self.path).st_mtime
                    if m != self.mtime:
                        self.reader, self.mtime = mmdb.Reader(self.path), m
                except (OSError, ValueError):
                    self.reader, self.mtime = None, None
            r = self.reader
        try:
            return r.get(ip) if r else None
        except ValueError:
            return None


city_db, asn_db = GeoDB(CITY_DB), GeoDB(ASN_DB)


def _en(x):
    return ((x or {}).get("names") or {}).get("en")


def geolocate(ips):
    """Registered location and network owner of each address, from the local databases."""
    out = {}
    for ip in ips:
        c, a = city_db.get(ip) or {}, asn_db.get(ip) or {}
        loc = c.get("location") or {}
        if loc.get("latitude") is None and not a:
            continue
        subs = c.get("subdivisions") or [{}]
        asn = a.get("autonomous_system_number")
        out[ip] = {"country": _en(c.get("country")), "countryCode": (c.get("country") or {}).get("iso_code"),
                   "regionName": _en(subs[0]), "city": _en(c.get("city")),
                   "lat": loc.get("latitude"), "lon": loc.get("longitude"),
                   "as": f"AS{asn} {a.get('autonomous_system_organization') or ''}".strip() if asn else None,
                   "org": a.get("autonomous_system_organization")}
    return out


def download_db(kind, dest):
    """Fetch DB-IP's free Lite database for this month (or last month, early in a month)."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    now = time.gmtime()
    months = [(now.tm_year, now.tm_mon), (now.tm_year - (now.tm_mon == 1), (now.tm_mon - 2) % 12 + 1)]
    for y, m in months:
        url = f"https://download.db-ip.com/free/dbip-{kind}-lite-{y}-{m:02d}.mmdb.gz"
        tmp = dest + ".part"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r, gzip.GzipFile(fileobj=r) as z, open(tmp, "wb") as f:
                while chunk := z.read(1 << 20):
                    f.write(chunk)
            mmdb.Reader(tmp).close()                     # make sure it opens before it replaces anything
            os.replace(tmp, dest)
            stamp = time.mktime((y, m, 1, 12, 0, 0, 0, 0, -1))
            os.utime(dest, (stamp, stamp))               # file date = data month, so a late release is retried
            return True
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return False


def keep_dbs_fresh():
    """Download the databases if missing, then refresh them once a month."""
    while True:
        for kind, path in (("city", CITY_DB), ("asn", ASN_DB)):
            try:
                stale = time.strftime("%Y-%m", time.gmtime(os.stat(path).st_mtime)) != time.strftime("%Y-%m", time.gmtime())
            except OSError:
                stale = True
            if stale:
                download_db(kind, path)
        time.sleep(24 * 3600)


cable_db = cables.Cables(CABLE_FILE)


def keep_cables_fresh():
    """Download the cable map if missing, then refresh it once a month."""
    while True:
        try:
            age = time.time() - os.stat(CABLE_FILE).st_mtime
        except OSError:
            age = None
        if age is None or age > 30 * 86400:
            try:
                cables.download(CABLE_FILE, UA)
            except Exception:
                pass
        time.sleep(24 * 3600)


def index_exchanges(networks):
    """Group by address family and mask, most specific match first."""
    groups = {4: {}, 6: {}}
    for net, name, city, cc in networks:
        by_prefix = groups[net.version].setdefault(int(net.netmask), {})
        by_prefix.setdefault(int(net.network_address), {"name": name, "city": city, "cc": cc})
    return {v: sorted(masks.items(), reverse=True) for v, masks in groups.items()}


def load_peeringdb():
    """Refresh internet exchange prefixes from PeeringDB once a day."""
    global ix_nets
    while True:
        try:
            base = "https://www.peeringdb.com/api/"
            ixs = {x["id"]: x for x in fetch_json(base + "ix?fields=id,name,city,country", 60)["data"]}
            lans = {x["id"]: x["ix_id"] for x in fetch_json(base + "ixlan?fields=id,ix_id", 60)["data"]}
            nets = []
            for p in fetch_json(base + "ixpfx?fields=prefix,ixlan_id", 60)["data"]:
                ix = ixs.get(lans.get(p["ixlan_id"]))
                if ix:
                    try:
                        nets.append((ipaddress.ip_network(p["prefix"]), ix["name"], ix["city"], ix["country"]))
                    except ValueError:
                        pass
            if nets:
                ix_nets = index_exchanges(nets)
            time.sleep(24 * 3600)
        except Exception:
            time.sleep(600)


def exchange_of(ip):
    """The internet exchange whose peering LAN holds this address: {name, city, cc} or None."""
    a = ipaddress.ip_address(ip)
    value = int(a)
    for mask, by_prefix in ix_nets[a.version]:
        ix = by_prefix.get(value & mask)
        if ix:
            return ix
    return None


def from_exchange(ip):
    ix = exchange_of(ip)
    if not ix:
        return None
    key = norm(ix["city"])
    if key == "sanjose" and ix["cc"] == "CR":
        key = "sanjosecr"
    c = city_candidate(key, "exchange", ix["name"])
    return c if c and c["countryCode"] == ix["cc"] else None


def route_of(ip):
    """How the destination is announced and whether RPKI allows it, from RIPEstat (short-lived cache):
    {prefix, asn, holder, rpki: valid | invalid | unknown, reason}. None when unknown."""
    now = time.time()
    with route_lock:
        c = route_cache.get(ip)
        if c and now - c[0] < ROUTE_TTL:
            return c[1]
    base = "https://stat.ripe.net/data/"
    try:
        d = fetch_json(f"{base}prefix-overview/data.json?resource={ip}&sourceapp=menzil", 8)["data"]
        if not d.get("announced") or not d.get("asns"):
            out = None
        else:
            a = d["asns"][0]
            v = fetch_json(f"{base}rpki-validation/data.json?resource={a['asn']}&prefix={d['resource']}&sourceapp=menzil", 8)["data"]
            st = (v.get("status") or "unknown").lower()
            out = {"prefix": d["resource"], "asn": a["asn"], "holder": a.get("holder") or "", "more": len(d["asns"]) - 1,
                   "rpki": "valid" if st == "valid" else "invalid" if st.startswith("invalid") else "unknown",
                   "reason": st if st.startswith("invalid_") else None}
    except Exception:
        return None                                      # don't cache failures
    with route_lock:
        route_cache[ip] = (now, out)
        if len(route_cache) > 20000:
            route_cache.clear()
    return out


def from_ipmap(ip):
    """Latency-based location from RIPE IPmap (cached for a day)."""
    now = time.time()
    with ipmap_lock:
        c = ipmap_cache.get(ip)
        if c and now - c[0] < GEO_TTL:
            return c[1]
    loc = None
    try:
        d = fetch_json(f"https://ipmap-api.ripe.net/v1/locate/{ip}/best", 6).get("location")
        if d and d.get("latitude") is not None:
            label = ", ".join(dict.fromkeys(x for x in (d.get("cityNameAscii") or d.get("cityName"), d.get("stateName"), d.get("countryCodeAlpha2")) if x))
            loc = {"label": label, "countryCode": d.get("countryCodeAlpha2"), "lat": d["latitude"],
                   "lon": d["longitude"], "method": "measured", "detail": "RIPE IPmap"}
    except Exception:
        return None                                      # don't cache failures
    with ipmap_lock:
        ipmap_cache[ip] = (now, loc)
        if len(ipmap_cache) > 50000:
            for k in [k for k, v in ipmap_cache.items() if now - v[0] >= GEO_TTL]:
                ipmap_cache.pop(k, None)
    return loc


# ---------------------------------------------------------------- placement
def needs_ipmap(hop, src):
    """False when PeeringDB or the router name already places the hop, so RIPE IPmap is not asked."""
    return hop["public"] and not any(fits(c, src, hop.get("best")) for c in (from_exchange(hop["ip"]), from_router_name(hop["name"])) if c)


def locate(hop, src, registered, ipmap):
    """The most trustworthy location that is physically possible for one hop: (geo, note, why)."""
    rtt = hop.get("best")
    rejected = []
    for cand in (from_exchange(hop["ip"]), from_router_name(hop["name"]), ipmap, registered_candidate(registered)):
        if cand:
            if fits(cand, src, rtt):
                return cand, None, None
            rejected.append(cand)
    if rejected:
        r = rejected[-1]
        why = {"kind": "too_far", "method": r["method"], "label": r["label"], "rtt": rtt}
        return None, f"{describe(r)}, but a {rtt:g} ms reply can't come from that far away", why
    return None, None, None


def place_hops(hops, src_pt, registered, ipmaps):
    """Locate every public hop, then pull weakly placed hops next to an earlier hop with matching timing."""
    anchor = None                                        # (geo, rtt, hop number) of the last confident hop
    for h in hops:
        reg = registered.get(h["ip"]) if h["ip"] else None
        h["geo"], h["note"], h["why"] = None, None, None
        if h["public"]:
            g, note, why = locate(h, src_pt, reg, ipmaps.get(h["ip"]))
            # A weak or unplaced hop that answers about as fast as the last confidently placed
            # hop cannot be thousands of km from it, so it is put beside that hop.
            if (g is None or g["method"] in ("registered", "measured")) and anchor and h.get("best") is not None:
                ag, artt, an = anchor
                close = abs(h["best"] - artt) <= NEAR_MS
                limit = (abs(h["best"] - artt) + 5) * KM_PER_MS_RTT + SLACK_KM
                if g is None and not close:              # nothing says where it is, so it is not drawn anywhere
                    if not why:
                        why = {"kind": "unplaced", "hop": an, "method": None, "label": None}
                        note = f"No usable location of its own, and its reply time is too different from hop {an}'s to place it there"
                elif g is None or km((ag["lat"], ag["lon"]), (g["lat"], g["lon"])) > limit:
                    was = describe(g) if g else None
                    why = {"kind": "timing", "hop": an, "method": g and g["method"], "label": g and g["label"]}
                    g = dict(ag, method="estimated", detail=f"near hop {an}")
                    note = (f"{was}, but it answers too close in time to hop {an} to be that far from it; " if was
                            else "No usable location of its own; ") + f"shown beside hop {an}"
            h["geo"], h["note"], h["why"] = g, note, why
            h["ix"] = exchange_of(h["ip"])
            if g and g["method"] in CONFIDENT and h.get("best") is not None:
                anchor = (g, h["best"], h["hop"])
        h["as"] = reg.get("as") if reg else None
        h["asn"] = h["as"].split()[0] if h["as"] else h.get("asn")
    return hops


# ---------------------------------------------------------------- tracing
def optional_result(job, deadline):
    """Use completed work immediately, even after the shared deadline."""
    try:
        return job.result(timeout=max(0, deadline - time.monotonic()) if deadline is not None else 0)
    except Exception:
        job.cancel()  # discard work still queued behind slow upstream requests
        return None


class Locator:
    """Use local data first. Remote hop lookups require explicit operator opt-in."""

    def __init__(self, src_geo):
        self.src_geo, self.jobs, self.registered = src_geo, {}, {}
        self.src = (src_geo["lat"], src_geo["lon"]) if src_geo else None

    def ask(self, hops, named=None):
        for h in hops:
            if h["ip"] and h["ip"] not in self.jobs and h["best"] is not None and (named is None or h["ip"] in named) and needs_ipmap(h, self.src):
                self.jobs[h["ip"]] = pool.submit(from_ipmap, h["ip"])

    def place(self, hops, deadline=None):
        final = deadline is not None
        if final and IPMAP:
            self.ask(hops)
        # Remember misses too. Hop timing may change, but local records do not.
        missing = {h["ip"] for h in hops if h["public"]} - self.registered.keys()
        if missing:
            self.registered.update(dict.fromkeys(missing))
            self.registered.update(geolocate(missing))
        ipmaps = {ip: optional_result(job, deadline) for ip, job in self.jobs.items()
                  if final or job.done()}
        hops = place_hops(hops, self.src, self.registered, ipmaps)
        if final and CABLES:
            try:
                cables.guess(hops, self.src_geo, cable_db.get())
            except Exception:
                pass                                     # a guess is never worth failing a trace for
        return hops


def source_ip(version=4):
    fam, probe = (socket.AF_INET, "192.0.2.1") if version == 4 else (socket.AF_INET6, "2001:db8::1")
    try:
        with socket.socket(fam, socket.SOCK_DGRAM) as s:
            s.connect((probe, 53))                        # no packet is sent; this just picks the outbound address
            a = s.getsockname()[0]
            return a if ipaddress.ip_address(a).is_global else None
    except OSError:
        return None


def source_geo(version=4):
    ip = source_ip(version)
    g = geolocate([ip]).get(ip) if ip else None
    if not g or g.get("lat") is None:
        return ip, None
    city, region = g.get("city"), g.get("regionName")
    # Databases often name a suburb ("Coral Gables"); people know the metro area ("Miami").
    near = min(CITIES.values(), key=lambda c: km((g["lat"], g["lon"]), (c[2], c[3])))
    if km((g["lat"], g["lon"]), (near[2], near[3])) <= 40 and near[1] == g.get("countryCode"):
        city, region = near[0].split(", ")[0], (near[0].split(", ") + [region])[1]
    label = ", ".join(x for x in (city, region, g.get("countryCode")) if x)
    return ip, {"label": label, "countryCode": g.get("countryCode"), "city": city, "lat": g["lat"], "lon": g["lon"], "method": "server", "as": g.get("as")}


def visitor_info(ip):
    """Network and registered place of a visitor's address, from the local DB-IP files: {as, place, fam}."""
    if not ip:
        return None
    g = geolocate([ip]).get(ip) or {}
    city = re.sub(r"\s*\(.*?\)", "", g.get("city") or "")    # "Miami (Coconut Grove)" -> "Miami"
    place = ", ".join(x for x in (city, g.get("countryCode")) if x)
    return {"as": g.get("as"), "place": place or None, "fam": ipaddress.ip_address(ip).version}


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "menzil/" + VERSION

    def send_response(self, code, message=None):
        with metrics_lock:
            responses[code] += 1
        super().send_response(code, message)

    def monitoring(self, path):
        if self.client_address[0] not in ("127.0.0.1", "::1") or "X-Real-IP" in self.headers:
            return self.send_json(404, {"error": "not found"})
        ok = ready()
        if path == "/health":
            return self.send_json(200 if ok else 503, {"ready": ok, "version": VERSION})
        with metrics_lock:
            lines = ['# TYPE menzil_http_responses_total counter']
            lines.extend(f'menzil_http_responses_total{{status="{code}"}} {n}' for code, n in responses.items())
        with running_lock:
            active = len(running)
        lines.extend([f"menzil_ready {int(ok)}", f"menzil_active_queries {active}",
                      f"menzil_locations {len(LOCATIONS)}"])
        body = ("\n".join(lines) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj, cache="no-store", retry=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", cache)
        if retry:
            self.send_header("Retry-After", str(int(retry)))
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def fail(self, status, code, message, **extra):
        return self.send_json(status, dict(extra, error=message, code=code), retry=extra.get("retry"))

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path.rstrip("/")
        if path in ("/health", "/metrics"):
            return self.monitoring(path)
        visitor = visitor_address(self.client_address[0], self.headers.get("X-Real-IP"))
        if path.endswith("/api/info"):
            ip, g = source_geo()
            asn = (g.get("as") or "").split(" ")[0] if g else None
            you = visitor if is_public(visitor) else None
            return self.send_json(200, {"ip": ip, "city": g and g.get("city"), "label": g and g["label"], "asn": asn or None,
                                        "contact": CONTACT, "ipv6": bool(source_ip(6)), "saves": SAVE, "you": you, "you_info": visitor_info(you),
                                        "cables": CABLES, "ipmap": IPMAP, "traces": traces_run(), "version": VERSION, "locations": LOCATIONS, "map": MAP})
        if path.endswith("/api/ip"):                     # `curl .../mtr/api/ip` prints your address
            b = (visitor + "\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        m = re.search(r"/api/r/([^/]*)$", path)
        if m:                                            # a saved trace never changes, so browsers may keep it
            r = load_result(m.group(1))
            if not r:
                return self.fail(404, "no_result", "That saved trace does not exist or has expired.")
            return self.send_json(200, dict(r, saved=True), "public, max-age=31536000, immutable")
        client = network_of(visitor)
        if path.endswith("/api/challenge"):
            return self.send_json(200, pow_challenge(client))
        if path.endswith("/api/lg") and (NODE or RIB or DEVICES):
            return self.looking_glass(parse_qs(u.query), client)
        if not MAP or not path.endswith("/api"):
            return self.send_json(404, {"error": "not found"})
        q = parse_qs(u.query)
        self_trace = "1" in q.get("me", [])
        target = visitor if self_trace else (q.get("host") or [""])[0].strip()
        fam = {"4": 4, "6": 6}.get((q.get("fam") or [""])[0])
        try:
            ip, flag = resolve(target, fam, client)
        except InputError as e:
            return self.fail(e.status, e.code, str(e))
        # Decide before cache lookup, even for aliases or manually entered addresses.
        private = "1" in q.get("private", []) or self_trace or (
            is_public(visitor) and ipaddress.ip_address(visitor) == ipaddress.ip_address(ip))
        hit = None if private or q.get("fresh") == ["1"] else cached(ip)
        if hit:                                          # no new packets: same answer for everyone for a few minutes
            answer = dict(hit[1], target=target, cached=True, age=int(time.time() - hit[0]))
            if (hit[1].get("target") or "").lower() != target.lower():
                answer.pop("id", None)                   # that saved trace shows the name someone else typed
            return self.send_json(200, answer)
        return self.guarded(q, client, network_of(ip),
                            lambda: self.run_trace(q, target, ip, flag, private))

    def guarded(self, q, client, destination, run, scope=None):
        """Share the same budget and concurrency limits across all measurement modes."""
        key = (client, scope) if scope else client
        if not start_running(key):
            return self.fail(429, "busy_you", "A query is already running from your network.", retry=5)
        try:
            if not pow_ok(q.get("pow", [""])[0][:200], client):
                return self.fail(403, "pow", "The browser check failed or expired. Try again.", pow=True)
            reason = check_limits(client, destination)
            if reason:
                return self.fail(429, reason[0], reason[1], retry=reason[2])
            if not slots.acquire(blocking=False):
                return self.fail(503, "busy", "The server is busy. Try again shortly.", retry=5)
            try:
                return run()
            finally:
                slots.release()
        finally:
            stop_running(key)

    def looking_glass(self, q, client):
        kind = q.get("type", [""])[0]
        target = q.get("target", [""])[0].strip()
        if not target or len(target) > 253 or "%" in target:
            return self.fail(400, "bad_target", "Enter a valid query target.")
        fam = q.get("fam", [""])[0]
        site = q.get("site", [""])[0]
        if kind not in POLICY or fam not in ("", "4", "6"):
            return self.fail(400, "unsupported", "This query is not enabled here.")
        if site:
            if site not in DEVICES or kind not in DEVICES[site][0]["queries"]:
                return self.fail(400, "unsupported", "Unknown location or query.")
            row, lock = DEVICES[site]
            active = kind in ("ping", "traceroute")
            try:
                if active:
                    target, _ = resolve(target, int(fam) if fam else None, client)
                cmd = routers.command(row, kind, target, fam)
            except InputError as e:
                return self.fail(e.status, e.code, str(e))
            except ValueError:
                return self.fail(400, "bad_target", "Check the query target and family.")

            def remote():
                if not lock.acquire(blocking=False):
                    return self.fail(429, "busy", "This location is busy.", retry=5)
                try:
                    raw = routers.execute(row["host"], cmd, row.get("timeout", 35))
                    result = routers.parse(raw, kind)
                    if active:
                        result["ip"] = target
                    if result.get("hops"):
                        result["hops"] = Locator(row.get("source")).place(result["hops"])
                except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
                    return self.fail(502, "failed", "Router query failed or exceeded its limit.")
                finally:
                    lock.release()
                return self.send_json(200, dict(result, site=site, time=int(time.time())))
            return self.guarded(q, client, network_of(target) if active else None, remote, scope=row["host"])
        if kind in looking_glass.BGP and RIB:
            def routes():
                try:
                    result = looking_glass.search(RIB, kind, target, RIB_AGE)
                except ValueError:
                    return self.fail(400, "bad_target", "Check the prefix, AS number or community.")
                except RuntimeError:
                    return self.fail(503, "expired", "The routing snapshot has expired.")
                except Exception:
                    return self.fail(503, "unavailable", "No routing snapshot is available.")
                return self.send_json(200, result)
            return self.guarded(q, client, None, routes)
        if not NODE or kind not in ("ping", "traceroute", "mtr"):
            return self.fail(400, "unsupported", "This query is not enabled here.")
        try:
            ip, flag = resolve(target, {"4": 4, "6": 6}.get(q.get("fam", [""])[0]), client)
        except InputError as e:
            return self.fail(e.status, e.code, str(e))

        def measure():
            try:
                if kind == "ping":
                    result = routers.parse(ping(ip, flag), kind)
                else:
                    lines = []
                    hops = trace(ip, flag, cycles="1" if kind == "traceroute" else None, raw=lines)
                    _, source = source_geo(int(flag[-1]))
                    result = dict(hops=Locator(source).place(hops), source=source, output="".join(lines))
            except (OSError, RuntimeError, subprocess.SubprocessError):
                return self.fail(502, "failed", "The measurement could not be completed.")
            return self.send_json(200, dict(result, ip=ip, time=int(time.time())))
        return self.guarded(q, client, network_of(ip), measure)

    def run_trace(self, q, target, ip, flag, private):
        live = False
        try:
            src, src_g = source_geo(6 if flag == "-6" else 4)
            loc = Locator(src_g)
            route = pool.submit(route_of, ip)               # asked while mtr runs
            result = {"target": target, "ip": ip, "source": {"ip": src, "geo": src_g}, "cycles": int(CYCLES)}
            result["private"] = private
            if q.get("stream") == ["1"]:
                try:
                    self.open_stream()
                except (BrokenPipeError, ConnectionResetError):
                    return
                live = True
                self.emit(dict(result, type="start"))

            def update(rt):
                hops = rt.hops()
                if IPMAP:
                    loc.ask(hops, rt.named())
                self.emit({"type": "hops", "hops": loc.place(hops)})

            hops = trace(ip, flag, update if live else None)
        except Exception:
            if live:
                return self.emit({"type": "error", "code": "trace_failed", "error": "The trace could not be completed."})
            return self.fail(502, "trace_failed", "The trace could not be completed.")
        deadline = time.monotonic() + ENRICH_SECONDS
        result.update(time=int(time.time()), hops=loc.place(hops, deadline),
                      route=optional_result(route, deadline))
        if not private:
            rid = save_result(result)
            if rid:
                result["id"] = rid
            store(ip, result)
        counter.add()
        final = dict(result, cached=False, age=0)
        if live:
            return self.emit({"type": "done", "result": final})
        self.send_json(200, final)

    def open_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")    # nginx passes each line on at once
        self.end_headers()
        self.gone = False

    def emit(self, obj):
        """Send one line of a stream. A visitor who leaves does not stop the trace; normal saving rules still apply."""
        if self.gone:
            return
        try:
            self.wfile.write((json.dumps(obj, separators=(",", ":")) + "\n").encode())
            self.wfile.flush()
        except OSError:
            self.gone = True

    def log_message(self, fmt, *args):
        pass  # don't log visitors' addresses or what they trace


if __name__ == "__main__":
    threading.Thread(target=load_peeringdb, daemon=True).start()
    if DB_UPDATE:
        threading.Thread(target=keep_dbs_fresh, daemon=True).start()
    if CABLES:
        threading.Thread(target=keep_cables_fresh, daemon=True).start()
    if SAVE and KEEP_DAYS > 0:
        threading.Thread(target=prune_results, daemon=True).start()
    BoundedHTTPServer(LISTEN, Handler).serve_forever()

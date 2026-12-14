"""Read-only looking glass adapters. Only operator-configured SSH aliases are used."""
import ipaddress
import json
import os
import re
import selectors
import subprocess
import threading
import time

from looking_glass import QUERIES, community, number

CONFIG = os.environ.get("MENZIL_SSH_CONFIG", "/etc/menzil/ssh_config")
MAX_BYTES = 256 * 1024


def inventory(filename):
    with open(filename) as stream:
        rows = json.load(stream)
    devices, locks, sites = {}, {}, []
    for row in rows:
        key, host, vendor = row["id"], row["host"], row["vendor"]
        vrf, queries = row.get("vrf", "global"), row["queries"]
        if (vendor not in ("junos", "iosxr", "eos", "frr") or key in devices
                or not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", x)
                           for x in (key, host, vrf))
                or not isinstance(queries, list) or not queries or not set(queries) <= set(QUERIES)
                or not row["label"].strip() or not 1 <= row.get("timeout", 35) <= 90):
            raise ValueError("Invalid router configuration")
        row["blocked"] = tuple(ipaddress.ip_network(x) for x in row.get("deny", []))
        devices[key] = (row, locks.setdefault(host, threading.Lock()))
        point = row.get("source")
        if point is not None:
            if not (-90 <= point["lat"] <= 90 and -180 <= point["lon"] <= 180
                    and re.fullmatch("[A-Z]{2}", point["countryCode"])):
                raise ValueError("Invalid site coordinates")
            point = {k: point[k] for k in ("lat", "lon", "countryCode")}
        sites.append(dict(id=key, label=row["label"], driver="router", base="./",
                          queries=queries, vrf=vrf, source=point))
    return devices, sites


def command(row, kind, target, family):
    vendor = row["vendor"]
    vrf = row.get("vrf", "global")
    instance = "" if vrf == "global" else " vrf " + vrf
    if kind not in row["queries"] or family not in ("", "4", "6") or "%" in target:
        raise ValueError
    if kind in ("ping", "traceroute", "bgp_route"):
        addr = (ipaddress.ip_network(target) if kind == "bgp_route" and "/" in target
                else ipaddress.ip_address(target))
        net = ipaddress.ip_network(addr)
        if any(net.overlaps(block) for block in row.get("blocked", ())):
            raise ValueError
        if family and family != str(addr.version):
            raise ValueError
        family, target = str(addr.version), str(addr)
    elif kind == "bgp_community":
        target = community(target)
        if target.count(":") != 1:
            raise ValueError
        target = "community " + target
    elif kind == "bgp_aspath":
        asns = [number(n) for n in target.split()]
        if not 1 <= len(asns) <= 8:
            raise ValueError
        target = ('aspath-regex ".* ' + " ".join(asns) + ' .*"' if vendor == "junos"
                  else "regexp _" + "_".join(asns) + "_")
    else:
        raise ValueError
    v = family or "4"
    inet = "inet6" if v == "6" else "inet"
    ip = "ipv6" if v == "6" else "ip"
    if kind in ("ping", "traceroute"):
        ping = kind == "ping"
        if vendor == "junos":
            suffix = " count 3" if ping else " wait 1 no-resolve"
            return f"{kind} {inet} {target}{suffix}" + (f" routing-instance {vrf}" if instance else "")
        if vendor == "iosxr":
            return f"{kind}{instance} ipv{v} {target}" + (" count 3" if ping else " timeout 1 probe 2")
        if vendor == "eos":
            return f"{kind}{instance} {ip} {target}" + (" repeat 3" if ping else "")
        prefix = f"ip vrf exec {vrf} " if instance else ""
        opts = "-c 3 -w 15" if ping else "-q 1 -w 1 -m 30"
        return f"{prefix}{kind} -{v} -n {opts} {target}"
    if vendor == "junos":
        table = (vrf + "." if instance else "") + inet + ".0"
        return f"show route protocol bgp table {table} {target} detail | no-more"
    if vendor == "eos":
        base = "bgp ipv6 unicast" if v == "6" and kind == "bgp_community" else ip + " bgp"
        return f"show {base} {target}{instance}"
    cmd = f"show bgp{instance} ipv{v} unicast {target}"
    return f'vtysh -c "{cmd}"' if vendor == "frr" else cmd


def execute(host, cmd, timeout):
    argv = ["ssh", "-F", CONFIG, "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
            "-oClearAllForwardings=yes", "-oForwardAgent=no", "-oConnectTimeout=6", host, cmd]
    end = time.monotonic() + timeout
    buf = bytearray()
    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc, selectors.DefaultSelector() as sel:
        try:
            sel.register(proc.stdout, selectors.EVENT_READ)
            while sel.select(max(0, end - time.monotonic())):
                chunk = os.read(proc.stdout.fileno(), 16384)
                if not chunk:
                    if proc.wait(timeout=max(0, end - time.monotonic())):
                        raise RuntimeError
                    return buf.decode("utf-8", "replace").strip()
                buf.extend(chunk)
                if len(buf) > MAX_BYTES or time.monotonic() >= end:
                    raise RuntimeError
            raise TimeoutError
        finally:
            if proc.poll() is None:
                proc.kill()


def parse(raw, kind):
    if not raw or re.search(r"(?im)^\s*(?:% *(?:invalid|error|unknown|incomplete|authorization|ambiguous)|error:|syntax error|permission denied)", raw):
        raise RuntimeError
    result = {"output": raw}
    if kind == "traceroute":
        hops = []
        for line in raw.splitlines():
            m = re.match(r"\s*(\d{1,2})\s+(.+)", line)
            if not m:
                continue
            ip = None
            for token in m[2].split():
                try:
                    ip = ipaddress.ip_address(token.strip("()"))
                    break
                except ValueError:
                    pass
            times = [float(x) for x in re.findall(r"(\d{1,6}(?:\.\d{1,6})?)\s*(?:ms|msec)", m[2])]
            hops.append(dict(hop=int(m[1]), ip=str(ip) if ip else None, public=bool(ip and ip.is_global),
                             name=None, best=min(times, default=None), worst=max(times, default=None),
                             avg=round(sum(times)/len(times), 3) if times else None))
        if hops:
            result["hops"] = hops
    elif kind.startswith("bgp_"):
        prefixes = []
        for token in re.findall(r"(?<![\w.:])([0-9a-fA-F:.]{2,45}/[0-9]{1,3})\b", raw):
            try:
                prefixes.append(str(ipaddress.ip_network(token)))
            except ValueError:
                continue
        if prefixes:
            result["prefixes"] = list(dict.fromkeys(prefixes))
        paths = []
        for line in raw.splitlines():
            m = re.fullmatch(r"(?:\s*AS[ _]path:\s*| {2,})(\d+(?: +\d+)*)(?: +[IE?i])?\s*", line, re.I)
            if m and len(m[1]) < 2048:
                path = [int(x) for x in m[1].split() if len(x) <= 10]
                if path and len(path) == len(m[1].split()) and max(path) <= 4294967295:
                    paths.append(path)
        if paths:
            result["paths"] = paths
    else:
        match = re.search(r"min/avg/max[^=\n]*=\s*(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)", raw)
        if match:
            result["rtt"] = dict(zip(("best", "avg", "worst"), map(float, match.groups())))
    return result

"""Menzil measurement runners. Callers supply an already resolved address."""
import ipaddress
import os
import subprocess
import threading
import time

CYCLES = os.environ.get("MENZIL_CYCLES", "3")           # probes per hop


def ping(ip, family):
    """Linux iputils. A destination that does not reply still has useful statistics."""
    p = subprocess.run(["ping", family, "-n", "-c", CYCLES, "-w", "15", ip],
                       capture_output=True, text=True, timeout=18)
    if p.returncode not in (0, 1):
        raise RuntimeError("ping failed")
    return p.stdout


class RawTrace:
    """Collects `mtr --raw` lines into hops, so partial results can be shown while mtr runs.

    x <pos> <seq>: probe sent · h <pos> <ip>: who answered · d <pos> <name>: its DNS name
    p <pos> <usec> <seq>: a reply and its round trip. pos 0 is hop 1."""

    def __init__(self, target):
        self.target, self.ip, self.name, self.sent, self.rtts = target, {}, {}, {}, {}

    def feed(self, line):
        """Take one line; True if it changed what a visitor would see."""
        f = line.split()
        if len(f) < 3 or not f[1].isdigit() or int(f[1]) > 64:
            return False
        kind, pos = f[0], int(f[1])
        if kind == "x":
            self.sent[pos] = self.sent.get(pos, 0) + 1
        elif kind == "h":
            try:
                self.ip.setdefault(pos, str(ipaddress.ip_address(f[2])))
            except ValueError:
                return False
        elif kind == "d":
            self.name.setdefault(pos, f[2])
        elif kind == "p" and f[2].isdigit():
            self.rtts.setdefault(pos, []).append(int(f[2]) / 1000)
        else:
            return False
        return kind != "x"

    def named(self):
        """Addresses whose reverse DNS lookup is done (a name, or none)."""
        return {ip for pos, ip in self.ip.items() if pos in self.name}

    def hops(self, final=False):
        end = next((pos for pos in sorted(self.ip) if self.ip[pos] == self.target), None)
        if end is None:                                  # not reached: show one silent hop past the last reply
            end = max(self.ip) + (1 if final else 0) if self.ip else -1
        out = []
        for pos in range(end + 1):
            ip, rtts, sent = self.ip.get(pos), self.rtts.get(pos, []), self.sent.get(pos, 0)
            public = bool(ip) and ipaddress.ip_address(ip).is_global
            name = self.name.get(pos)
            # Mean absolute difference of consecutive successful RTT samples (ms).
            jitter = sum(abs(b - a) for a, b in zip(rtts, rtts[1:])) / (len(rtts) - 1) if len(rtts) > 1 else None
            out.append({"jitter": round(jitter, 3) if jitter is not None else None, "hop": pos + 1, "ip": ip, "name": name if name and name != ip else None, "asn": None,
                        "loss": round(100 * max(sent - len(rtts), 0) / sent, 1) if final and sent else (100.0 if final else None),
                        "avg": round(sum(rtts) / len(rtts), 3) if rtts else None, "best": min(rtts) if rtts else None,
                        "worst": max(rtts) if rtts else None, "public": public})
        return out


def trace(ip, fam, on_update=None, every=0.5, *, cycles=None, raw=None):
    """Run mtr and return the hops; on_update(raw_trace) is called as replies come in."""
    p = subprocess.Popen(["mtr", fam, "--raw", "-c", cycles or CYCLES, "-m", "30", "--gracetime", "1", ip],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    killer = threading.Timer(90, p.kill)
    killer.start()
    rt, shown, changed = RawTrace(ip), 0.0, False
    try:
        for line in p.stdout:
            if raw is not None:
                raw.append(line)
            changed |= rt.feed(line)
            if on_update and changed and time.monotonic() - shown >= every:
                on_update(rt)
                shown, changed = time.monotonic(), False
        p.wait()
    finally:
        killer.cancel()
        p.stdout.close()
    if p.returncode != 0:
        raise RuntimeError("mtr failed")
    return rt.hops(final=True)

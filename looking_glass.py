"""Optional looking glass. Build a local, read-only index from a public route export."""
import argparse
import contextlib
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import time

BGP = ("bgp_route", "bgp_aspath", "bgp_community")
QUERIES = ("ping", "traceroute", *BGP)
LIMIT = 100


def location_list(filename):
    """Return only public fields. Each row describes one source and routing table."""
    with open(filename, encoding="utf-8") as f:
        rows = json.load(f)
    locations = []
    for row in rows:
        driver = row.get("driver", "menzil")
        base = row.get("base", "./")
        if driver not in ("menzil", "hg1", "hg3"):
            raise ValueError("Unknown looking glass driver")
        if base != "./" and not re.fullmatch(r"/(?:[a-zA-Z0-9_-]+/)*", base):
            raise ValueError("Expected a same-origin path ending in /")
        if driver != "menzil" and not row.get("id"):
            raise ValueError("Missing router identifier")
        queries = row.get("queries", list(QUERIES))
        if not queries or not set(queries) <= (set(QUERIES) | ({"mtr"} if driver == "menzil" else set())):
            raise ValueError("Invalid query list")
        directives = {}
        if driver == "hg3":
            directives = {q: row["directives"][q] for q in queries}
        if not isinstance(row["label"], str) or not row["label"].strip():
            raise ValueError("Missing location label")
        locations.append(dict(label=row["label"], base=base, driver=driver, directives=directives,
                              id=row.get("id", ""), vrf=row.get("vrf", "global"),
                              queries=queries))
    return locations


def number(value, maximum=4294967295):
    if not re.fullmatch(r"[0-9]{1,10}", str(value)) or int(value) > maximum:
        raise ValueError("Expected an unsigned routing number")
    return str(int(value))


def community(value):
    parts = value.split(":")
    if len(parts) not in (2, 3):
        raise ValueError("Expected a standard or large BGP community")
    return ":".join(number(p, 65535 if len(parts) == 2 else 4294967295) for p in parts)


def build(source, destination, collected):
    """Publish only after the entire JSON Lines export and its indexes are valid."""
    if not 0 < collected <= int(time.time()):
        raise ValueError("Expected the original collection time in Unix seconds")
    destination = Path(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        new = Path(tmp) / "routes.db"
        with contextlib.closing(sqlite3.connect(new)) as db:
            db.executescript("""
                CREATE TABLE metadata(collected INTEGER);
                CREATE TABLE routes(id INTEGER PRIMARY KEY, prefix TEXT, path TEXT, data TEXT);
                CREATE TABLE terms(term TEXT, route INTEGER);
            """)
            db.execute("INSERT INTO metadata VALUES (?)", (collected,))
            count = 0
            for line in source:
                record = json.loads(line)
                prefix = str(ipaddress.ip_network(record["prefix"]))
                path = record["as_path"]
                tags = record.get("communities", [])
                if not isinstance(path, list) or not isinstance(tags, list):
                    raise ValueError("Expected arrays for as_path and communities")
                path = [number(asn) for asn in path]
                tags = [community(tag) for tag in tags]
                data = dict(prefix=prefix, as_path=list(map(int, path)), communities=tags)
                if "next_hop" in record:
                    data["next_hop"] = str(ipaddress.ip_address(record["next_hop"]))
                if "best" in record:
                    if not isinstance(record["best"], bool):
                        raise ValueError("best must be a boolean")
                    data["best"] = record["best"]
                for key in ("local_pref", "med"):
                    if key in record:
                        data[key] = int(number(record[key]))
                if "rpki" in record:
                    if record["rpki"] not in ("valid", "invalid", "not-found", "unverified"):
                        raise ValueError("Unsupported origin validation state")
                    data["rpki"] = record["rpki"]
                raw = json.dumps(data, separators=(",", ":"))
                if len(raw) > 8192:
                    raise ValueError("Route too large")
                count = db.execute("INSERT INTO routes(prefix,path,data) VALUES (?,?,?)",
                                   (prefix, " " + " ".join(path) + " ", raw)).lastrowid
                db.executemany("INSERT INTO terms VALUES (?,?)", ((v, count) for v in set(path + tags)))
            if not count:
                raise ValueError("Empty export")
            db.executescript("""
                CREATE INDEX prefixes ON routes(prefix);
                CREATE INDEX postings ON terms(term,route);
            """)
        os.replace(new, destination)


def search(filename, kind, target, max_age=300):
    """An address gets the longest covering prefix. A CIDR requests that exact prefix."""
    with contextlib.closing(sqlite3.connect(Path(filename).resolve().as_uri() + "?mode=ro",
                                          uri=True, timeout=1)) as db:
        deadline = time.monotonic() + 2
        db.set_progress_handler(lambda: time.monotonic() > deadline, 10000)
        collected, = db.execute("SELECT collected FROM metadata").fetchone()
        if not 0 <= time.time() - collected <= max_age:
            raise RuntimeError("Route snapshot expired")
        if kind == "bgp_route":
            net = ipaddress.ip_network(target, strict=False)
            rows = []
            while True:
                rows = db.execute("SELECT data FROM routes WHERE prefix=? LIMIT ?",
                                  (str(net), LIMIT + 1)).fetchall()
                if rows or "/" in target or not net.prefixlen:
                    break
                net = net.supernet()
        else:
            # Match entire ASN tokens. Only optional edge anchors and numeric
            # sequences are supported. No user-provided regular expressions.
            pattern = "%"
            if kind == "bgp_aspath":
                tokens = target.removeprefix("^").removesuffix("$").strip("_").replace("_", " ").split()
                path = [number(token.upper().removeprefix("AS")) for token in tokens]
                if not path:
                    raise ValueError("Expected an AS number")
                term = path[-1]
                pattern = ("" if target.startswith("^") else "%") + " " + " ".join(path) + " "
                if not target.endswith("$"):
                    pattern += "%"
            elif kind == "bgp_community":
                term = community(target)
            else:
                raise ValueError("Unknown BGP query")
            rows = db.execute("""SELECT data FROM terms JOIN routes ON routes.id=terms.route
                                 WHERE term=? AND path LIKE ? LIMIT ?""",
                              (term, pattern, LIMIT + 1)).fetchall()
        return dict(collected=collected, truncated=len(rows) > LIMIT,
                    routes=[json.loads(row[0]) for row in rows[:LIMIT]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=argparse.FileType("r", encoding="utf-8"))
    parser.add_argument("destination")
    parser.add_argument("--collected", type=int, required=True)
    args = parser.parse_args()
    build(args.source, args.destination, args.collected)

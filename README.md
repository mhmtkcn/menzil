# Menzil

A visual traceroute. Type a hostname or IP address, and Menzil runs `mtr`
from your server and draws every hop on a map, with the evidence for where
each one is. A few Python files and one HTML page, no dependencies outside
the Python standard library and `mtr`.

Try it at <https://miami.akcin.net/mtr/>.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img alt="A trace from Miami to www.gov.za: Ashburn, New York and London on the way to Cape Town and Johannesburg, with every hop on the map and the hop table below" src="docs/screenshot.png">
</picture>

*Menzil* is Turkish for a stage of a journey, the stop where a caravan rests
for the night. Each hop is a menzil. It is a sibling of
[Ferman DNS](https://github.com/mhmtkcn/ferman-dns),
[Peyk DNS](https://github.com/mhmtkcn/peyk-dns) and
[Zamantp](https://github.com/mhmtkcn/zamantp).

> **Before production use.** Use this software at your own risk. We
> recommend testing each release in a staging environment that mirrors
> production. In particular, check probe traffic and verify inferred locations
> against known routes.

## Optional looking glass

[Compare sources and query routes](docs/looking-glass.md) in the separate
Looking glass view. Run Linux ping and MTR on an enabled node, search a
timestamped routing export, query an allowlisted Junos, IOS-XR, EOS or FRR
device over SSH, or use a configured Hyperglass HTTP backend. Direct drivers
are experimental. See the [operator guide](docs/looking-glass.md) for limits,
diagnostics, testing and the remaining Hyperglass differences.
The visual map still starts at the local Menzil server. A router in another
city can have a different path. The extra view loads only when configured.

## How it places hops

Most traceroute maps put each router where its IP address is *registered*.
That is often the company's head office, thousands of kilometres from the
router. Menzil tries stronger evidence first and keeps the first answer that
passes a physics check:

1. **Internet exchanges.** If the address is on an exchange's peering LAN,
   PeeringDB says which city that exchange is in.
2. **Router names.** Operators name routers after the city they are in:
   `mia1`, `dfw01`, `londen12`, `sao-paulo`, `miamfl02`. Menzil knows about
   120 cities by their airport, CLLI and common operator codes.
3. **Optional measurements.** With `MENZIL_IPMAP=1`, unresolved public hops
   can use RIPE IPmap. The default skips per-hop web requests, so fewer
   locations may be available on paths with little router-name evidence.
4. **Registration.** The registered location, from a local copy of DB-IP's
   free database, as a last resort.

**Speed-of-light check.** Light in fiber covers about 100 km per
millisecond of round trip. A hop that answers in 5 ms cannot be more than
about 550 km away, so a candidate further than that is rejected, and the
page says why.

**Estimated hops.** A hop with only weak evidence that answers about as fast
as the last confidently placed hop is drawn beside that hop and marked
*estimated*. A hop with no location of its own is drawn there only when its
reply time is within 5 ms of that hop; otherwise its location is shown as
unknown.

Every hop on the page shows which method placed it.

## Standards and measurement limitations

Menzil interprets observations produced by `mtr` and external data sources;
it does not implement an IP router, BGP speaker or RPKI validator.

| Area | IETF references | Menzil scope |
|---|---|---|
| IPv4 hop discovery | [RFC 792](https://www.rfc-editor.org/info/rfc792), [RFC 1812](https://www.rfc-editor.org/info/rfc1812) | ICMP and IPv4 router behavior provide the protocol context for `mtr` observations |
| IPv6 hop discovery | [RFC 8200](https://www.rfc-editor.org/info/rfc8200), [RFC 4443](https://www.rfc-editor.org/info/rfc4443) | IPv6 hop limit and ICMPv6 provide the corresponding IPv6 context |
| Destination routing | [RFC 4271](https://www.rfc-editor.org/info/rfc4271) | BGP context for routing information reported by RIPEstat |
| Origin validation | [RFC 6811](https://www.rfc-editor.org/info/rfc6811), [RFC 8481](https://www.rfc-editor.org/info/rfc8481) | Displays external origin-validation results; does not validate RPKI locally |

These standards do not establish the physical location of a router, the
cable carrying a packet, or its return path. Geographic placement uses
evidence and timing heuristics, not protocol guarantees. Round-trip latency
alone does not establish one-way delay, and the observed path can differ
between measurements.

## The page

- Map with the route, hop table with latency bars, and a plain-text report
- **In short.** A few plain sentences on top: where the traffic went and how
  long it took, which networks carried it, where they swapped it, which sea
  it probably crossed and how mean destination RTT compares with an ideal
  straight fiber path (~100 km per ms of round trip). Mapped distance sums
  arcs between located hops. It is not measured cable length. Location
  confidence describes the source of evidence, not a calibrated probability.
- **Jitter.** Mean absolute difference between consecutive successful RTTs
  in ms. Omitted in the UI with fewer than two replies. Three probes give
  a snapshot, not a long-term estimate.
- Paste an HTTP or HTTPS URL to trace just the hostname. The browser strips
  credentials, port, path, query and fragment before requesting the trace.
- **Estimated border crossings.** Flags show the countries of mapped points
  in order, including the source when known. Consecutive repeats collapse.
  A question mark marks a gap. Changes between known points can miss transit
  countries and mislocated hops can add apparent crossings. A return to the
  origin country is flagged only if the destination replied. This is not
  evidence of a legal jurisdiction, a specific cable path or a routing fault.
- **Time Machine.** Open saved public links or run a fresh comparison.
  Use the slider, step buttons or Play below the map to compare consecutive
  snapshots for one target and IP family. The timeline highlights changes in
  responding hops, networks, countries, mean destination RTT and likely cables.
  Playback only reads existing results. The local index keeps up to 200
  result IDs, targets, times and IP versions per browser and deployment path.
  Clearing a timeline removes its local entries only. No global search of
  saved destinations is exposed. Private and unsaved traces are excluded.
- **Hop context.** Flags appear in the hop table and map popups. The summary
  distinguishes missing ICMP replies at intermediate hops from missed replies
  at the destination. Neither establishes application packet loss.
- **Browser work.** The proof-of-work challenge runs only when requesting
  a trace. Opening a saved link and replaying history require no puzzle.
- **Live.** The map updates as hops answer. The table and analysis appear
  once the trace finishes. Plain text is generated on demand. All optional
  RIPE IPmap and RIPEstat lookups share one second of waiting after `mtr`
  exits. Slow upstreams can leave the saved result with fewer measured
  locations or no route metadata. The probe count and timing are unchanged.
- **Big jumps explained.** Where latency rises sharply and stays up, the hop
  says so: a long-haul link (London to Cape Town, about 9,700 km), or far
  more delay than the distance needs (a detour or a busy link). Routers that
  are only slow to answer pings themselves are not flagged.
- **Which subsea cable?** (optional, `MENZIL_CABLES=1`) When a jump crosses
  the sea, Menzil guesses the cable: one whose landing stations are near both
  hops and whose route (over land to a landing station, along the cable, over
  land again) fits in the measured latency. A cable owned by a network seen at
  the jump, or named in a router name, ranks first. Every crossing gets its
  own guess (Miami → São Paulo, then São Paulo → Buenos Aires), and when no
  single cable fits a jump, two cables meeting at nearby landing stations are
  tried. Routers often answer a few ms late, so the check allows 8 ms of
  slack. The best guess is drawn on the map, dashed, with up to two
  runners-up, and the page says when a route over land would fit too.
  Traceroute never sees the cable itself, so this is always labelled a guess.
- **Networks on the way,** in order: `AS7195 EdgeUno → ⇄ DE-CIX Frankfurt → AS30844 Liquid → …`.
  Hops on an internet exchange's peering LAN (from PeeringDB) are shown as
  the exchange, so you can see where two networks hand traffic over.
- **Destination route and RPKI.** The address block the target is announced
  in, the network announcing it, and whether RPKI says that network may
  announce it (valid, invalid, or no record), from RIPEstat.
- **What is my IP.** Under the search box: the visitor's address as this
  server sees it (with a copy button), IPv4 or IPv6, their network and
  registered city. *Trace my IP* traces from the server back to that
  connection, and `/mtr/?me` opens the page and starts that trace at once.
  When the home router doesn't answer, the summary says that's normal.
  `curl https://your.host/mtr/api/ip` prints just the address.
- Copy link, or from the Export menu copy as text, Markdown or JSON, download a `.txt`, or save the map as a
  PNG with a caption
- **Private traces.** Tracing the requesting IP is automatically private.
  The private checkbox extends this to other targets. Private traces bypass
  shared results, create no saved trace or recent entry and have no permalink.
  Exports still contain IP addresses. Reverse proxy logs and external lookups
  may still process addresses. Existing saved links keep their original retention.
- **Permanent links.** By default, public traces are saved under a short id
  (`/mtr/?r=k3f9x2abcd`), so a link pasted into a ticket shows the same
  result next month instead of tracing again. Saved traces never change, so
  browsers cache them.
- **Compare.** *Run again and compare* takes a fresh sample and shows what
  changed: where the path differs, the latency and the networks. The link
  (`?r=NEW&vs=OLD`) keeps the comparison when both results are saved.
  Missing replies may make a comparison inconclusive. Latency deltas require
  replies from the same destination IP. Compare IPv4 and IPv6 runs the other
  family for a hostname and displays the two paths side by side.
- **IPv4 or IPv6.** When the server has both, visitors can pick one or let
  Menzil choose
- **English, Turkish, Spanish and Portuguese,** picked from the browser's
  language or chosen on the page. Copied reports stay in English, the
  common language of network tickets. Translations live in `web/i18n.js`.
- **"Wrong?" link** on each hop opens a prefilled GitHub issue, so people
  can correct a location
- Light and dark themes
- Recent hosts are kept in the browser's local storage, nowhere else

## Security

Menzil limits public measurements as follows. The optional looking glass
shares the native query limits. Hyperglass enforces its own policy.

- **Tiny, fixed probes.** Each trace is `mtr` with 3 ICMP probes per hop
  and at most 30 hops: about 90 small packets, sent one second apart.
  Visitors can't change the count, size, rate or protocol.
- **Results are reused.** Normal public requests reuse the last result for
  five minutes by default. Private and fresh traces still require the browser
  check and are subject to the same limits as any uncached trace.
- **Per-target limit.** At most 10 fresh traces an hour into one target
  network (a /24, or a /48 for IPv6), whoever asks. Sweeping a network
  stops there.
- **Per-visitor limits.** 6 traces a minute and 30 an hour per visitor
  network, and 300 an hour for the whole server. No more than 3 traces run
  at once by default. The map and node share one slot per visitor network.
  Direct router queries can run concurrently on separate devices, with one
  command per SSH alias at a time. A busy server can return a retry interval.
- **Browser check instead of a CAPTCHA.** Before a fresh trace, the page
  solves a proof-of-work puzzle when the visitor requests a trace. Each puzzle is signed for the
  visitor's network, expires in 10 minutes, and buys one trace. The puzzle
  gets harder with use: after two traces in ten minutes, each further one
  doubles the work (up to 256 times), and puzzles solved earlier while the
  network was quiet stop working. That costs a person nothing but makes
  scripted mass use expensive. No third-party CAPTCHA service sees the
  visitor.
- **Input is checked before anything runs.** A target must be an IP address
  or a valid hostname. It is passed to `mtr` as one argument, never through
  a shell.
- **Public targets only.** Private, loopback, link-local, CGNAT and other
  special addresses are refused, after DNS resolution, so a hostname cannot
  point Menzil into your own network.
- **Sandboxed.** The systemd unit runs it as a throwaway user with a
  read-only filesystem. Its only extra right is raw sockets for `mtr`.
- **No logs.** Menzil does not log visitors' addresses or what they trace.
  The limit counters hold network prefixes in memory for at most an hour.
  Saved traces hold the target and its hops, nothing about who asked, and
  are kept until you delete them, or for `MENZIL_KEEP_DAYS`.

The nginx example adds one more request limit in front of all of this.

## What it does not do

- Infer a remote router path from a local trace. Each source needs its own
  measurement node or configured router backend.
- TCP or UDP probes. `mtr` sends ICMP.
- Guarantee locations. They are the best available evidence, and the page
  shows what that evidence is.

## Install

On Debian or Ubuntu:

    apt install mtr-tiny python3
    mkdir -p /opt/menzil /var/www/menzil
    cp menzil.py probes.py looking_glass.py routers.py geo.py mmdb.py cities.py cables.py /opt/menzil/
    cp -r web/. /var/www/menzil/
    cp menzil.service /etc/systemd/system/     # set MENZIL_CONTACT
    systemctl enable --now menzil

On first start Menzil downloads DB-IP's free city and ASN databases
(about 135 MB unpacked) into `/var/lib/menzil` and refreshes them monthly.
Until they arrive, hops are placed without registration data.

Link previews (in chat apps and social sites) use this project's image,
`web/og.png`, from GitHub. Point the `og:image` tag in `web/index.html` at
your own copy if you prefer.

Then put a web server in front. `nginx.conf.example` serves the page at
`/mtr/` and forwards `/mtr/api` to Menzil. The page uses relative paths,
so any prefix works.

## Configuration

Environment variables, set in the systemd unit:

    MENZIL_ADDR         address to listen on (default 127.0.0.1)
    MENZIL_PORT         port (default 8090)
    MENZIL_ROUTE_TTL    RIPEstat route metadata cache in seconds (default 300)
    MENZIL_IPMAP        1 to allow external hop geolocation (default 0)
    MENZIL_CYCLES       probes per hop (default 3)
    MENZIL_MAX_TRACES   traces running at once, server-wide (default 3)
    MENZIL_RATE         fresh traces per visitor network per minute (default 6)
    MENZIL_RATE_HOUR    ... and per hour (default 30)
    MENZIL_TARGET_RATE  fresh traces into one target network per hour (default 10)
    MENZIL_GLOBAL_RATE  fresh traces per hour, server-wide (default 300)
    MENZIL_CACHE        seconds a result is reused for the same target (default 300)
    MENZIL_POW_BITS     browser check difficulty; each bit doubles the work,
                        0 turns it off (default 16)
    MENZIL_CONTACT      where people report misuse of your instance: a URL
                        or an email address, linked in the page footer
                        (default: this project's GitHub issues)
    MENZIL_DB_DIR       where the downloaded databases live (default /var/lib/menzil)
    MENZIL_CITY_DB      use your own city database instead, in MaxMind format
    MENZIL_ASN_DB       ... and ASN database (for example MaxMind GeoLite2)
    MENZIL_DB_UPDATE    1 to download and refresh DB-IP's databases; defaults
                        to 0 when MENZIL_CITY_DB is set
    MENZIL_CABLES       1 to guess subsea cables from TeleGeography's map data,
                        downloaded to MENZIL_DB_DIR and refreshed monthly
                        (default 0: the data is licensed for non-commercial
                        use only, so turn it on only if that fits your site)
    MENZIL_COUNT_START  added to the "traces run" counter at the bottom of the
                        page, for an instance that ran traces before it kept
                        count (default 0). The count itself is kept in
                        MENZIL_DB_DIR/count.json.
    MENZIL_SAVE         1 to save traces for permanent links (default), 0 not to
    MENZIL_KEEP_DAYS    days to keep saved traces (default 0: forever). A saved
                        trace is a few kilobytes.

## API

The optional node endpoint and location catalog are documented in [Looking glass](docs/looking-glass.md).

    GET /mtr/api/challenge                        a puzzle: {"challenge", "bits", "base"}
    GET /mtr/api?host=example.com&pow=CHALLENGE:N  trace a host; add &fam=4 or &fam=6
                                                  to pick the IP version, and &stream=1
                                                  to get hops as they answer
    GET /mtr/api?me=1&pow=CHALLENGE:N            private trace to the visitor
    Add &private=1 to skip cache reads, writes and saving for any target.
    Add &fresh=1 to request a new sample and update the public cache.
    GET /mtr/api/r/ID                             a saved trace
    GET /mtr/api/info                             where this server is, whether it
                                                  can trace over IPv6, and the
                                                  visitor's address ("you") with its
                                                  network and city ("you_info")
    GET /mtr/api/ip                               the visitor's address as plain text

`N` is a number such that SHA-256 of `CHALLENGE:N` starts with `bits`
zero bits. Results reused from the last 5 minutes and saved traces don't
need a solved puzzle. Errors come with a `code` (for example `not_public`,
`limit_target` or `busy_you`) as well as an English `error` message; refusals
because of a limit also carry `retry` (seconds) and a `Retry-After` header.

With `&stream=1` a fresh trace answers with newline-delimited JSON
(`application/x-ndjson`): one `start` line, `hops` lines with the route so
far, then `done` with the full result (or `error`).

Each public hop carries `ix` (`{name, city, cc}`) when its address is on an
internet exchange, and a result carries `route`: `{prefix, asn, holder,
rpki, reason}` with `rpki` one of `valid`, `invalid` or `unknown`, or `null`
when RIPEstat had no answer. Cached results and
errors before the trace starts come back as plain JSON, as without it.

## Test

    python3 -m unittest discover -v -s tests
    node --test tests/*.test.js
    python3 tests/browser_smoke.py  # requires Chrome or Chromium

Offline tests for router-name parsing, the speed-of-light check, input
checks, `mtr` output parsing, hop placement and geographic evidence, the browser check, the limits,
the result cache, the database reader and the cable guesses. They run on
every push.

## Data sources

- [PeeringDB](https://www.peeringdb.com/) for exchange prefixes and cities,
  loaded at start and refreshed daily
- [RIPE IPmap](https://ipmap.ripe.net/) optionally receives unresolved public
  hop addresses, which can include the target IP even on private traces.
- [RIPEstat](https://stat.ripe.net/) for the target's announced prefix and
  RPKI status, queried once per fresh trace with the target address only
- [DB-IP](https://db-ip.com) IP to City Lite and IP to ASN Lite for
  registered locations and network names. They are kept on your server, so
  lookups don't leave it. Free for any use, including commercial, under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); the page
  footer carries the required credit.
- [OpenStreetMap](https://www.openstreetmap.org/) map tiles, under the
  [tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
  Heavy use needs your own tile server.
- [TeleGeography Submarine Cable Map](https://www.submarinecablemap.com/)
  for cable routes, landing stations and owners, only with
  `MENZIL_CABLES=1`. Licensed
  [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/):
  non-commercial use, with credit (the page footer adds it). Not included in
  this repository; your server downloads it.
- [Leaflet](https://leafletjs.com/) 1.9.4, included in `web/vendor/`
  (BSD 2-Clause), so visitors' browsers only talk to your server and the
  map tiles

## License

BSD 3-Clause. See LICENSE. Security reports: see SECURITY.md.

### HTTP proxy trust

Forwarded client addresses are ignored unless the immediate peer belongs to an explicitly trusted CIDR. For the supplied local nginx configuration, set MENZIL_TRUSTED_PROXIES=127.0.0.1/32,::1/128; nginx must overwrite X-Real-IP. Direct deployments should leave this empty. MENZIL_HTTP_CONNECTIONS bounds concurrent HTTP connections (default 48); idle socket reads time out after 15 seconds.

## Project information

Project overview: [Menzil](https://mehmet.akcin.net/tools/menzil/), an open-source project by [Mehmet Akcin](https://mehmet.akcin.net/).

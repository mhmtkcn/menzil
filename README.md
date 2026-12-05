# Menzil

A visual traceroute. Type a hostname or IP address, and Menzil runs `mtr`
from your server and draws every hop on a map, with the evidence for where
each one is. One Python file and one HTML page, no dependencies outside the
Python standard library and `mtr`.

Try it at <https://miami.akcin.net/mtr/>.

*Menzil* is Turkish for a stage of a journey, the stop where a caravan rests
for the night. Each hop is a menzil. It is a sibling of
[Ferman DNS](https://github.com/mhmtkcn/ferman-dns),
[Peyk DNS](https://github.com/mhmtkcn/peyk-dns) and
[Zamantp](https://github.com/mhmtkcn/zamantp).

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
3. **Measurements.** RIPE IPmap locates addresses by pinging them from RIPE
   Atlas probes around the world.
4. **Registration.** The registered location, as a last resort.

**Speed-of-light check.** Light in fiber covers about 100 km per
millisecond of round trip. A hop that answers in 5 ms cannot be more than
about 550 km away, so a candidate further than that is rejected, and the
page says why.

**Estimated hops.** A hop with only weak evidence that answers about as fast
as the last confidently placed hop is drawn beside that hop and marked
*estimated*.

Every hop on the page shows which method placed it.

## The page

- Map with the route, hop table with latency bars, and a plain-text report
- Copy as text, Markdown or JSON, copy a share link, or download a `.txt`
- Light and dark themes
- Recent hosts are kept in the browser's local storage, nowhere else

## Security

- **Input is checked before anything runs.** A target must be an IP address
  or a valid hostname. It is passed to `mtr` as one argument, never through
  a shell.
- **Public targets only.** Private, loopback, link-local, CGNAT and other
  special addresses are refused, after DNS resolution, so a hostname cannot
  point Menzil into your own network.
- **Limits.** Each client gets 6 traces a minute and the server runs at most
  3 at once. The nginx example adds a second limit in front.
- **Sandboxed.** The systemd unit runs it as a throwaway user with a
  read-only filesystem. Its only extra right is raw sockets for `mtr`.
- **No logs.** Menzil does not log visitors' addresses or what they trace.

## What it does not do

- Trace from more than one place. The trace starts at the server Menzil
  runs on.
- TCP or UDP probes. `mtr` sends ICMP.
- Guarantee locations. They are the best available evidence, and the page
  shows what that evidence is.

## Install

On Debian or Ubuntu:

    apt install mtr-tiny python3
    mkdir -p /opt/menzil /var/www/menzil
    cp menzil.py cities.py /opt/menzil/
    cp web/index.html /var/www/menzil/
    cp menzil.service /etc/systemd/system/
    systemctl enable --now menzil

Then put a web server in front. `nginx.conf.example` serves the page at
`/mtr/` and forwards `/mtr/api` to Menzil. The page uses relative paths,
so any prefix works.

## Configuration

Environment variables, set in the systemd unit:

    MENZIL_ADDR         address to listen on (default 127.0.0.1)
    MENZIL_PORT         port (default 8090)
    MENZIL_CYCLES       probes per hop (default 3)
    MENZIL_MAX_TRACES   traces running at once, server-wide (default 3)
    MENZIL_RATE         traces per client per minute (default 6)

## API

    GET /mtr/api?host=example.com    trace a host
    GET /mtr/api/info                where this server is

## Test

    python3 -m unittest -v

Offline tests for router-name parsing, the speed-of-light check, input
checks, `mtr` output parsing and hop placement.

## Data sources

Menzil queries these services while it runs. Check their terms for your use:

- [PeeringDB](https://www.peeringdb.com/) for exchange prefixes and cities,
  loaded at start
- [RIPE IPmap](https://ipmap.ripe.net/) for measured locations
- [ip-api.com](https://ip-api.com/) for registered locations and AS names.
  The free tier is for non-commercial use and only over HTTP. For
  commercial use, get a key or replace `geolocate()` with another source.
- [OpenStreetMap](https://www.openstreetmap.org/) map tiles, under the
  [tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
  Heavy use needs your own tile server.
- [Leaflet](https://leafletjs.com/) from unpkg, pinned with an integrity hash

## License

BSD 3-Clause. See LICENSE.

# Menzil looking glass

The default installation still runs visual traces from one server. The optional
Looking glass view compares up to three sources side by side. Opening it sends
no probes. It keeps eight recent query inputs in tab memory, never stores router
responses in the public trace archive, and can copy each result as plain text.
Backends and reverse proxies can independently log or cache queries. Stop cancels
the browser request, though an already running measurement can finish.

## Choose the source of each result

| Source | Data | Requirements |
| --- | --- | --- |
| Direct router | Live BGP, ping and traceroute | Read-only SSH account on Junos, IOS-XR, EOS or FRR |
| Native measurement | Ping or MTR from the node's network namespace | Linux iputils-ping, mtr and MENZIL_NODE=1 |
| Native routing table | Timestamped IPv4 and IPv6 routes | Periodically supplied JSON Lines export indexed with SQLite |
| Hyperglass 1.x | Router query using the selected location and VRF | Existing public API with free-text targets |
| Hyperglass 3.x | Router query using a device and a mapped directive | Existing public API with single-target directives and no required extra variables |

An agent and a border router in the same city can use different forwarding
tables. Label networks and sites explicitly. The visual map still traces from
its local node. Each direct location selects exactly one routing instance.

## Single node

Use MENZIL_NODE=1 for active measurements, MENZIL_RIB=/path/to/public.sqlite
for routing lookups, or both. MENZIL_LABEL sets the local display name. These
options default to off. Installing the optional ping binary is only necessary
for native ping. Install iputils-ping and mtr-tiny on Debian. The node uses\none MTR cycle for traceroute and MENZIL_CYCLES (default 3) for MTR.\nEach native source exposes one routing view. To publish
separate tables, configure separate node paths and label each view accurately.

Native requests use GET api/lg with type, target, pow and optional fam=4 or
fam=6 for probes. The browser obtains a challenge at api/challenge on the same
node. Keep both requests on the same process. Native lookups share the
server-wide and visitor budgets with traces. Active measurements also use the
destination budget. No recording, enrichment calls or saved links are made by
the native looking glass endpoint. The visual trace still performs its usual
enrichment. Its RIPEstat cache defaults to 300 seconds independently of the
snapshot age and the result cache.

## Supply a routing snapshot

Use an operator-approved public export. Exclude private routes, next hops and
communities before indexing. All supported fields can be returned to visitors.
Each line represents one path. Include multiple lines for alternative paths.

```json
{"prefix":"192.0.2.0/24","as_path":[64500,64501],"communities":["64500:20","64500:1:2"],"next_hop":"192.0.2.1","best":true,"local_pref":100,"med":20,"rpki":"valid"}
{"prefix":"2001:db8::/32","as_path":[64502]}
```

Only prefix and as_path are required. Origin validation comes from the export.
Allowed states are valid, invalid, not-found and unverified. The indexer accepts
plain ASN sequences. Do not flatten AS sets or confederations into a sequence.

```sh
python3 looking_glass.py public.jsonl public.sqlite --collected "$COLLECTION_UNIX_SECONDS"
```

Pass the original observation time, in seconds since the Unix epoch. Refresh
the file from a trusted external collector. This project does not collect or
schedule route exports. The importer builds beside the destination and replaces
it atomically after validation. Give the service read access to each new file.
A failed import leaves the previous file in place. Older snapshots are refused
after MENZIL_RIB_AGE seconds (default 300). The database stays outside the web root.

- BGP route accepts an IP for longest-prefix match or a CIDR for exact match.
- BGP AS path accepts an ASN, AS-prefixed number or contiguous sequence. Spaces
  and underscores separate tokens. Use ^ and $ for start and end. For example,
  64501$ matches a final ASN. Arbitrary vendor regular expressions are unsupported.
- BGP community matches exact standard or large numeric communities.

At most 100 paths are returned, with a truncation indicator. A two-second SQLite
execution budget bounds broad searches. Results preserve the supplied best flag.

## Multiple sources and migration

MENZIL_LG points to a JSON file containing the entire public source menu.
Restart the local process after changing the catalog. Example entries follow.

```json
[
  {"label":"Local node","base":"./","queries":["ping","traceroute"]},
  {"label":"West","base":"/west/","queries":["bgp_route","bgp_community","bgp_aspath"]},
  {"label":"Router A","driver":"hg1","base":"/routers/","id":"router_a","vrf":"global"},
  {"label":"Router B","driver":"hg3","base":"/next/","id":"router_b","queries":["ping"],"directives":{"ping":"ping"}}
]
```

Only public fields belong in the file. Each base is a same-origin application
path, ending in a slash. The web server must already map each base to its
intended service. Catalog entries do not create upstream connections or grant
access. Restrict the reverse proxy to the specific public endpoints it needs.
Use separate paths for Menzil and Hyperglass. The browser sends native requests
to the selected node, version 1 POST requests to api/query/ and version 3 POST
requests to api/query. Use the actual configured version 3 directive IDs.
The displayed VRF in v3 is descriptive. Bind that routing view on the backend.

To prepare a catalog from a saved public Hyperglass 1.x landing page offline:

```sh
python3 tools/import_hyperglass.py public-page.html --base /routers/ > locations.json
```

Review enabled queries and table names before using the file. The importer
only copies public location metadata. It cannot establish live reachability,
per-device capabilities or that a backend enforces the same terms of use.

Before a cutover, compare known IPv4 and IPv6 targets for every query at each
source, including no-match, timeout, rate-limit and stale-data behavior. Check
that users see the correct source, routing table, measurement time and result.
Preserve any required terms, attribution, privacy notices and API compatibility.
Keep the previous UI available until these checks pass. Reverting the UI does
not require changes to routers.

## Direct routers (experimental)

Use Python 3.10+ and the [base installation](../README.md#install). Copy the
entire web directory including app.js, looking-glass.js and insights.js.
The backend requires routers.py, looking_glass.py and probes.py alongside
the base modules. No new Python or JavaScript packages are required.
Install openssh-client on the service host. Keep router configuration and
keys outside the web root and the repository.

Example /etc/menzil/routers.json with fictional sites and public views only

~~~json
[
  {"id":"east","host":"edge-a","vendor":"junos","vrf":"global",
   "label":"AS64500 · East","timeout":35,"deny":["192.0.2.0/24"],
   "source":{"lat":-23.55,"lon":-46.63,"countryCode":"BR"},
   "queries":["ping","traceroute","bgp_route","bgp_community","bgp_aspath"]},
  {"id":"west-blue","host":"edge-b","vendor":"iosxr","vrf":"blue",
   "label":"AS64501 · West","queries":["ping","traceroute","bgp_route"]}
]
~~~

Supported vendor values are junos, iosxr, eos and frr. Give each public VRF
a unique id. The UI includes the VRF in the source picker. Reuse the same host
alias for views of the same device so they share a lock. Source coordinates
are optional public data. Supply coordinates for the actual probe origin.
Names, aliases and VRFs use letters, digits, dots, underscores and hyphens
and must start with a letter or digit. Do not put credentials in this file.

Example /etc/menzil/ssh_config

~~~text
Host edge-a
    HostName router-a.example.net
Host edge-b
    HostName router-b.example.net
Host *
    User looking-glass
    IdentitiesOnly yes
    IdentityFile /run/credentials/menzil.service/router_key
    UserKnownHostsFile /etc/menzil/known_hosts
    UpdateHostKeys no
~~~

Verify and provision host keys out of band. Only permit the published
commands on the device, use a dedicated read-only account, disable paging
and apply device-side resource limits. The service uses noninteractive SSH
exec without a PTY. FRR requires vtysh plus Linux ping and traceroute for
active measurements. Only enable VRF probes where a restricted wrapper
already permits the specified ip vrf exec command. Never grant unrestricted
shell or administrator access. Devices requiring interactive prompts need
a different backend. Inspect all returned text for private addresses, names
and other internal data before enabling a query. Raw output is public.

Example systemd override for a router-only lab

~~~ini
[Service]
LoadCredential=router_key:/etc/menzil/keys/readonly
Environment=MENZIL_MAP=0
Environment=MENZIL_ROUTERS=/etc/menzil/routers.json
Environment=MENZIL_SSH_CONFIG=/etc/menzil/ssh_config
Environment="MENZIL_QUERIES=ping traceroute bgp_route bgp_community bgp_aspath"
Environment=MENZIL_MAX_TRACES=3
Environment=MENZIL_RATE=6
Environment=MENZIL_RATE_HOUR=30
Environment=MENZIL_TARGET_RATE=10
Environment=MENZIL_GLOBAL_RATE=300
~~~

Use a root-only credential source. Ensure the service can read the public
configuration and host pins. Check the credential path against the unit name.
After installing the override in a lab, reload systemd and restart the unit.
Keep the listener on loopback. Use the nginx example with HTTPS, trusted
client IP replacement and a read timeout longer than the query timeout.
Only expose the public API and static assets. Redact query strings from logs.

MENZIL_MAP=0 disables the main trace handler independently of MENZIL_NODE.
MENZIL_QUERIES is a space-separated server allowlist for native looking glass
requests. It defaults to all six types including mtr. The catalog controls
display. Configure each upstream's own policy. The optional deny list rejects
overlapping individual address and prefix targets on that router. It cannot
filter the contents of community or AS-path results. Use a public routing
view and disable any query that could return private data. All active targets
are resolved to a single public IP before dispatch. The browser supplies
site=id and never selects a host, a VRF string or command text directly.

Direct BGP route accepts an address or canonical network. AS-path accepts
one to eight space-separated decimal ASNs. Community accepts standard
numeric A:B. Choose fam=4 (default) or 6 for these two filters. Device
queries terminate locally on timeout (1–90 seconds, default 35) or over
256 KiB of stdout. These failures return 502. A device may continue work
after disconnect. Disable expensive filters until tested on representative
tables. The server limits apply per process. Use a single process per node.

## Diagnostics and privacy

- Compare up to three independent locations. Requests to one node queue.
  BGP × Traceroute requests the route for the actual resolved IP after the
  trace. It costs two queries per site. The comparison uses the best marked
  route or a sole parsed path, collapses repeats and skips IXP LAN addresses.
  Missing replies, MPLS and interface ASN ownership can change the result.
  A mismatch alone does not diagnose a routing fault.
- AS chips show up to five paths and 64 ASNs each. The report retains raw
  native device output. Text extraction is best effort. Unknown formats can
  remain raw. A one-cycle trace cannot measure sustained packet loss.
- Hop operators and exchange names depend on local DB-IP and PeeringDB data.
  A foreign intermediate hop between same-country endpoints suggests a
  possible detour. Geolocation is an estimate. An anycast hint requires the
  same responding IP and a straight-line distance exceeding 150 km times
  the sum of minimum RTTs in milliseconds plus 300 km. Locations and timing
  can be wrong. No hint does not rule out anycast.
- History is opt-in. It keeps up to 40 summaries per browser path and shows
  differences against up to three prior matching results. Clearing history
  removes local summaries and recent inputs. Reports download locally as
  JSON and may contain hostnames, IPs, queries and raw output. Review before
  sharing. No looking glass report is automatically uploaded.
- GET /health on loopback returns 200 or 503 for local dependencies and
  snapshot freshness. GET /metrics exposes Prometheus readiness, location
  count, active queries and HTTP status counts. Neither opens SSH sessions
  nor verifies upstreams. Do not proxy these endpoints publicly.

## Acceptance and remaining differences

Run the [offline tests](../README.md#test) from the source root. The HTTP
tests use loopback and a temporary stand-in for SSH. They do not validate a
router OS. Before enabling a device, compare its actual CLI responses and
selected VRF against known answers on that exact software version. Include
IPv4, IPv6, empty results, multiple paths, slow commands, paging, permissions,
device load, rate limits and all intended source combinations. Verify the
previous service remains available for rollback.

Compared with [Hyperglass 3.0 source](https://github.com/hyperglass-community/hyperglass/tree/caae53fbba700d5966b82a40dfa5e3970f113252),
this implementation has four direct adapters. It lacks the broader platform
catalog, custom directive and plugin engine, per-rule multi-input workflows,
full vendor-specific structured parsing and RPKI enrichment, Hyperglass API
compatibility for existing clients, server-side cached query snapshots with
revocable URLs, and equivalent logging, dashboard and UI customization
options. The optional Hyperglass clients consume selected upstream APIs.
Menzil does not serve those APIs. The local map's saved links and cache are
separate from looking glass queries.

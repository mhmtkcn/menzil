# Security

Menzil sends packets to hosts that strangers name, so misuse matters as much
as bugs. The limits it enforces are described in the README.

## Reporting a vulnerability

Please report security problems privately through GitHub:
**Security → Report a vulnerability** on
<https://github.com/mhmtkcn/menzil/security/advisories/new>.
Include what you did, what happened and, if you can, a way to reproduce it.
Please don't open a public issue for these.

Examples of what counts:

- getting Menzil to trace a private, loopback or otherwise non-public address
- getting it to send more, larger or faster probes than the README says
- getting past the per-target, per-visitor or server-wide limits, or the
  browser check, at scale
- injecting script into the page through a hostname, router name or API
  response

## Misuse of a running instance

Each instance is run by its operator, not by this project. The page footer
links to that operator's contact. For the instance at
<https://miami.akcin.net/mtr/>, open an issue at
<https://github.com/mhmtkcn/menzil/issues>.

## Supported versions

Fixes go into the latest release only.

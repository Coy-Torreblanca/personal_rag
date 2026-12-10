# 0003: Login through Cloudflare Tunnel and Access

- Status: accepted
- Date: 2026-12-07
- Decided by: owner (issue #8)

## Context

The web page and API have no login, and cloud-hosted Claude needs a public
HTTPS address with OAuth to connect later.

## Decision

- A Cloudflare Tunnel carries one hostname to the host. `/api/*` goes to the
  API and everything else to the web page. No port is published.
- Cloudflare Access, with managed OAuth, is the login. Its policy is the
  only list of who may log in.
- The API also verifies the Access token on every route (`access.py`). The
  check is on unless `API_AUTH=none`, and incomplete settings stop the API.
- At most 32 logged-in requests are handled at once. The server's own
  connection limit is not used: idle connections count against it.
- `docker-compose.yml` sets `API_AUTH=none` and only the dev override
  publishes ports. `docker-compose.prod.yml` turns the check on, publishes
  nothing and runs the tunnel.
- The MCP server is a later feature (decisions/0004).
- Post-deploy tests (issue #21) log in with a Cloudflare Access service token
  allowed by its own Service Auth policy on the same application. The API
  accepts it like the owner's token, so it is a second way in with full access;
  it is kept in a private env file on the machine that runs the tests, expires
  after a year and can be revoked in Cloudflare.

## Alternatives

- **A second email list in the API:** the owner rejected it. It would have
  kept access closed if the Access policy were loosened.
- **Login inside the app:** more security code, and unauthenticated traffic
  would reach the host.
- **Tailscale only:** no OAuth, so cloud-hosted Claude could not connect.

## Consequences

- Loosening the Access policy gives whoever it admits full access.
- Upload and download links go straight to object storage and work for
  anyone holding them until they expire.

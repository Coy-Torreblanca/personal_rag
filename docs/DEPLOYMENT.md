# Installation and Deployment

## Installation

```bash
brew install podman
brew install podman-compose
```

## Compose file layout

The project follows a single base file + overrides pattern, so dev and prod
share one config without duplication:

| File                          | Purpose                                            |
| ----------------------------- | -------------------------------------------------- |
| `docker-compose.yml`          | Base config, shared by both environments           |
| `docker-compose.override.yml` | Dev overrides — auto-loaded by `podman-compose up` |
| `docker-compose.prod.yml`     | Prod overrides — loaded explicitly with `-f`       |

Dev runs the base + override files. Prod runs the base + prod files; the dev
override file is **not** loaded when explicit `-f` flags are given.

## Configuration

### Dev

Create a `.env` file in the repo root (gitignored). Example:

```
## 30AI
R2_ACCOUNT_ID=<some_value>
R2_S3_API=<some_value>
R2_TOKEN_VALUE=<some_value>
R2_ACCESS_ID=<some_value>
R2_SECRET_ACCESS_KEY=<some_value>
BUCKET_NAME=30aidev
MODAL_TOKEN_ID=<some_value>
MODAL_TOKEN_SECRET=<some_value>
OPENAI_API_KEY=<some_value>
COHERE_API_KEY=<some_value>
LOG_LEVEL=DEBUG
DEEPSEEK_API_KEY=<some_value>
NEXT_PUBLIC_API_URL=http://localhost:8000
CORS_ALLOWED_ORIGINS=http://localhost:3000
```

`NEXT_PUBLIC_API_URL` and `CORS_ALLOWED_ORIGINS` default to
`http://localhost:8000` / `http://localhost:3000`; set them to your Tailscale
IP if you browse the dev site from other machines, e.g.
`CORS_ALLOWED_ORIGINS=http://<tailscale-ip>:3000` (comma-separated list
allowed, and the API matches full origins exactly).

### Production

Create a `.env.prod` file in the repo root (gitignored). It needs everything
from the dev example except `NEXT_PUBLIC_API_URL`, plus:

- `CORS_ALLOWED_ORIGINS` — the site's own origin, e.g. `https://files.example.com`
- `ACCESS_TEAM_DOMAIN` — `https://<team>.cloudflareaccess.com`
- `ACCESS_AUD` — the Access application's audience tag
- `TUNNEL_TOKEN` — the token of this host's Cloudflare Tunnel
- `MCP_ORGANIZATION_ID` and `MCP_USER_ID` — the organization and user rows that
  files saved through Claude belong to (the owner's own, as in the web page)

### Reaching the site

Production publishes no port. A Cloudflare Tunnel carries one hostname to the
containers, and Cloudflare Access is the login
(`decisions/0003-login-through-cloudflare-access.md`). The API also checks the
Access token on every route.

Set up once at Cloudflare, in this order, so the hostname is never open:

1. An Access application for the hostname, with a policy that allows only the
   owner, and managed OAuth on.
2. A tunnel with these routes, in order:
   - hostname, path `^/api/` -> `http://api:8000`
   - hostname -> `http://web:3000`
   - everything else -> `http_status:404`
3. A rate-limiting rule for the hostname.
4. The hostname's origin in the storage bucket's CORS rules (methods `GET`,
   `PUT`, `HEAD`), so the browser can upload and download.
5. The hostname's DNS record, pointing at the tunnel.

### After every deploy: post-deploy tests

CI mocks storage, the database and the login, so after each deploy run the
tests that use the real site (`apps/api/postdeploy/`, issue #21):

```bash
scripts/postdeploy.sh <env-file>
```

They upload a random text file and search, list, read, download and delete it
through the web API, then do the same through the MCP server (including the
refusals and overwrite). Every file they make starts with `postdeploy-` and is
removed afterwards, also after a failure. They take about a minute. Never run
them in CI: they use the real site and a real credential.

The env file lives outside the repo (mode 600) and holds
`SMOKE_BASE_URL`, `SMOKE_ACCESS_CLIENT_ID` and `SMOKE_ACCESS_CLIENT_SECRET`
(optionally `SMOKE_ORGANIZATION_ID` and `SMOKE_USER_ID`; otherwise they are
read from the first stored document).

The login for the tests is a Cloudflare Access service token. To set it up
once: create a service token (Zero Trust, Access, Service credentials), add a
policy to the Access application with action Service Auth that includes only
that token, and keep the client id and secret in the env file. The token is a
second way in with the owner's full access, including delete, so keep the file
private and set a one-year expiry. To revoke it, delete the token or remove the
policy; the site then refuses it again.

### Connecting Claude

The API serves an MCP server at `https://<hostname>/api/mcp`, behind the same
Access login (`decisions/0004-mcp-server-for-claude.md`). In claude.ai, open
Settings, Connectors, Add custom connector, and enter that address. The first
connection sends the owner to the Access login. Nothing else is set up at
Cloudflare: managed OAuth (step 1) and the `^/api/` route (step 2) cover it.

### Dev ports

Dev publishes its ports on `127.0.0.1` only, with the login check off, so never
set `BIND_ADDRESS` to `0.0.0.0`. To reach a dev site from your other machines,
set `BIND_ADDRESS` to this host's Tailscale IP (`tailscale ip -4`), and use the
same IP in `NEXT_PUBLIC_API_URL` and `CORS_ALLOWED_ORIGINS`.

## Deployment

From the repo root.

### Dev

```bash
podman-compose down
podman-compose up -d --build
```

The dev override file is picked up automatically; nothing else to pass.

### Production

```bash
podman-compose --env-file .env.prod -f docker-compose.yml -f docker-compose.prod.yml down
podman-compose --env-file .env.prod -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Validate the merged config before deploying:

```bash
podman-compose --env-file .env.prod -f docker-compose.yml -f docker-compose.prod.yml config
```

### Every container runs an init process

Every service sets `init: true`, so podman runs a small init process (catatonit)
as PID 1. Without it, PID 1 is the app itself (celery, crond, ...), which never
collects dead child processes. Each health check run through `podman exec`
leaves one behind, and each keeps a kernel session keyring, until the podman
VM hits `kernel.keys.maxkeys` and no container can start or run a health
check (`crun: join keyctl: Disk quota exceeded`; #36). A test
(`apps/api/tests/test_compose_init.py`) fails if a service, in the dev or the
prod file set, lacks it. A service defined only in an override file must set
it there.

To check a running host, after a few hours, there should be no dead
processes: `ps -eo ppid,stat,comm | awk '$2 ~ /Z/'` (run on the podman VM).

### What production changes vs dev

- No bind mounts — containers run the code baked in at build time
- No published ports; the `tunnel` service is the way in, with login on
- `web` is built with `apps/web/Dockerfile.prod` (`next build` + `next start`)
  instead of the dev server
- `ENVIRONMENT=production` on api/workers
- Postgres and Redis are **not** exposed on host ports
- Postgres data lives in `./docker_data/postgres_data` — the **same bind
  mount in dev and prod** (gitignored; back it up separately)
- Services restart automatically (`restart: unless-stopped`)

## Backup of the file bucket

A nightly job (`files-backup`, 04:15) copies the file bucket into a staging folder and snapshots it with restic
into a second bucket, `personal-rag-backup`, keeping 7 daily and 4 weekly snapshots. Why and how it is built:
`decisions/0005-file-bucket-backup.md`. How to check it, restore a file as of a day and move it to another host:
`packages/files-backup/RUNBOOK.md`.

Before the first start on a host, create the env file the compose service reads (names in
`packages/files-backup/files-backup.env.example`; mode 600; it lives outside the repo, next to the other services'
secrets) and the staging folder:

```bash
mkdir -p ~/.config/ai-services/personal-rag ~/services-data/personal-rag/files-backup/staging
```

Without the env file `podman-compose ... -f docker-compose.prod.yml up` fails for every service. Build it like the
others, one at a time: `podman-compose ... up -d --build files-backup`.

## Testing

Run the following to load env vars in this terminal.

```bash
export $(grep -v '^#' .env | xargs)
```


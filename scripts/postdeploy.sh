#!/usr/bin/env bash
# Run the post-deploy tests against the live site (decision 0003, issue #21).
# Usage: scripts/postdeploy.sh <env-file> [pytest options]
# The env file (private, outside the repo) sets SMOKE_BASE_URL,
# SMOKE_ACCESS_CLIENT_ID and SMOKE_ACCESS_CLIENT_SECRET; see docs/DEPLOYMENT.md.
set -euo pipefail
env_file=${1:?usage: scripts/postdeploy.sh <env-file> [pytest options]}
shift
set -a
# shellcheck disable=SC1090
. "$env_file"
set +a
cd "$(dirname "$0")/../apps/api"
exec uv run --locked pytest postdeploy -v "$@"

# Nightly backup of the file bucket (issue #34, decision 0005): sync the bucket into /staging, snapshot
# it with restic into the backup bucket, prune. Build context: the repo root (the image installs
# vendor/wheels). Same base and layout as the AI repo's backup jobs (standards/jobs.md).
FROM docker.io/library/python:3.12-alpine3.22@sha256:a190708a2dec1bd18b1decb539f8e8f5407abaa9bf39cacda583f7f8c11db322

RUN apk add --no-cache tzdata restic
COPY --from=ghcr.io/astral-sh/uv:0.10.7 /uv /usr/local/bin/uv

# Same layout as the repo, so the lockfile's relative path to the wheels holds.
WORKDIR /repo/packages/files-backup
COPY vendor/wheels /repo/vendor/wheels
COPY packages/files-backup/pyproject.toml packages/files-backup/uv.lock ./
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
RUN uv sync --frozen --no-dev
ENV PATH="/repo/packages/files-backup/.venv/bin:$PATH"

COPY --chmod=755 packages/files-backup/files_backup.py /usr/local/bin/files-backup
COPY packages/files-backup/crontab /etc/crontabs/root
# busybox crond starts jobs with an empty environment: snapshot it at start.
CMD export -p > /root/project_env.sh && chmod 600 /root/project_env.sh && crond -f -l 2

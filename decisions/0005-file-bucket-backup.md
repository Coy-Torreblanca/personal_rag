# 0005: A nightly, versioned backup of the file bucket

- Status: accepted
- Date: 2026-12-12
- Decided by: owner (issue #34: scope on 2026-12-11; bucket, 10 GB cap and password handling answered 2026-12-12)

## Context

The stored files live in one R2 bucket. Nothing could bring back a file that was deleted (Claude's
`delete_file` is permanent) or overwritten, or a bucket that was lost. The database has its own hourly
dump, stored in the same bucket.

## Decision

- **A job container, `files-backup`,** next to `postgres-backup` (`docker-compose.prod.yml`), following the
  AI repo's job standard (`standards/jobs.md`, `standards/patterns/r2-backup.md`, "The bucket shape").
  Nightly at 04:15: `ai-r2 sync-bucket` copies the bucket into a staging folder (only new or changed
  objects are downloaded; downloads from R2 are free), `ai-r2 backup-tree` snapshots the folder with
  restic into a second bucket, `ai-r2 prune-tree` keeps 7 daily and 4 weekly snapshots. Sundays 05:30:
  `restic check`.
- **A second bucket, `personal-rag-backup`,** in the same Cloudflare account, with its own token limited to
  that bucket (object read and write). The job reads the file bucket with a second token limited to
  read on that bucket, so neither token can touch the other bucket.
- **Mass-delete guard** (in `sync-bucket`, tested there): a run that would remove more than 100 objects
  or a quarter of the folder stops and fails; an emptied or unreachable bucket can never wipe the
  staging folder, so it never reaches a snapshot. A new, non-empty folder with files the bucket does not
  have is refused too.
- **Staging folder: 10 GB cap.** `sync-bucket --max-bytes 10G` (`ai-r2` 1.6.0): a bucket that holds more
  fails the job before anything is downloaded, so the monitor alerts and the folder cannot fill the
  disk. The folder is `${HOME}/services-data/personal-rag/files-backup/staging` on the host, the AI
  repo's standard place for a service's data (`standards/jobs.md`, "Host-agnostic").
- **Deterministic.** `files-backup run` is a pure list of `ai-r2` commands from settings and a date
  argument (the snapshot's day tag); each command is idempotent (a second sync moves nothing, a second
  snapshot of an unchanged folder adds no data). Fetch (sync) and process (snapshot) are separate steps and
  a failed fetch is never snapshotted. `files-backup drill` restores a snapshot and checks every file
  against the manifest that came back with it (size, and MD5 where the bucket's ETag is one).
- **Secrets** are in `~/.config/ai-services/personal-rag/files-backup.env` (mode 600), the AI repo's
  place for them, so the encrypted secrets backup covers them. That includes the restic password.
  There is no bootstrap loop: the secrets backup is encrypted with the owner's one recovery password,
  which lives in a password manager and on paper and depends on nothing here. This job's restic
  password is one of the secrets inside that backup; restoring the secrets backup needs only the
  recovery password, and restoring the files then needs the restic password it returns. Losing the host
  loses neither. (`.env.prod`, the app's own secrets, is not under that folder yet: a known deviation,
  see `AGENTS.md`.)
- **Monitoring** is a heartbeat per run (`ai-r2 run --service personal-rag --job files-backup`), read by
  the AI repo's one monitor; a failed run, a late run, or a size cap reached alerts.

## Alternatives

- **R2 object versioning** on the file bucket: not confirmed in R2's documentation (2026-12-11), and a
  versioned bucket still has one owner and one token.
- **The restic repository in the existing backup bucket (`ai-backups`):** no new bucket, but an R2
  token cannot be limited to a folder, so this job's token could overwrite every other service's backups.
- **rclone sync and no history:** a mirror, so a delete or an overwrite replicates and the old file is gone.

## Consequences

- The staging folder holds a second full copy on the host (3 GB at the time of writing, capped at 10 GB).
- The database dumps are stored in the file bucket (`backups/postgres*`), so they are copied and snapshotted
  too: a restore brings back the files and a dump from the same night. They add about 3 GB of
  snapshots; the dump prefix could be left out later.
- The second bucket is in the same Cloudflare account, so it is not a copy outside Cloudflare (still open in #3).
- Restoring is a manual runbook step (`packages/files-backup/RUNBOOK.md`); there is no button yet.

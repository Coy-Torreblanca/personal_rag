# Runbook: backup of the file bucket

What it is: `decisions/0005-file-bucket-backup.md`. The program: `files_backup.py`. The schedule: `crontab`.
Run it on the host that runs personal_rag (the container is `30ai-files-backup-cron`).

## Is it healthy?

- `podman logs --tail 50 30ai-files-backup-cron` shows the last runs: `files-backup ok: ...` or a failure.
- The AI repo's monitor reads the heartbeats `heartbeats/personal-rag/files-backup.json` and
  `.../files-check.json` in the backup bucket and alerts on a failed or late run.
- Run it now: `podman exec 30ai-files-backup-cron sh -c '. /root/project_env.sh && ai-r2 run --service personal-rag --job files-backup -- files-backup run'`.

## What a failure means

| Message in the log or the alert | Meaning | What to do |
|---|---|---|
| `SizeLimitError ... over the limit` | the file bucket outgrew the 10 GB staging budget | decide: more disk and a higher `FILES_BACKUP_MAX_BYTES` in the env file, or delete files. Nothing was changed. |
| `MassDeleteError ... listing is empty` or `... would remove` | the bucket looks emptied, or more than 100 objects / a quarter left it at once | check the bucket in Cloudflare. If the removal is real, run once with `--allow-mass-delete` (add it to the command by hand). If not, restore from the last snapshot (below). Nothing was snapshotted. |
| `MassDeleteError ... no manifest` | the staging folder holds files the bucket does not | the folder must be dedicated: empty it, or run once with `--allow-mass-delete` |
| `SyncError ... same file on disk` | two keys differ only by case or Unicode form, or a key is both a file and a folder | rename one of them in the app; the backup cannot represent both |
| restic `repository ... is already locked` | a run was killed | `restic unlock` with the env below |
| `Fatal: wrong password` | the restic password in the env file is not the repository's | restore the right one from the secrets backup; never `init` a new repository over an old one |

## Restore

restic needs these in the shell (from `~/.config/ai-services/personal-rag/files-backup.env`):
`AWS_ACCESS_KEY_ID` = `R2_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` = `R2_SECRET_ACCESS_KEY`,
`RESTIC_PASSWORD`, and the repository
`s3:https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com/<R2_BUCKET>/<FILES_BACKUP_REPO>`.

1. List the days: `restic snapshots` (a snapshot per night, tagged `day-YYYY-MM-DD`).
2. Restore one file, or the folder, as of a day, into a scratch folder:
   `restic restore <snapshot-id> --target /var/tmp/restore --include /staging/<org>/<file>` (leave out
   `--include` for everything; the files are under `/var/tmp/restore/staging/`).
3. Put the files back with the app (upload) or into the file bucket with the `ai-r2 put` / S3 tools. The
   database rows are separate: restore the dump from the same night
   (`podman exec -it 30ai-postgres-backup-cron restore_backup.sh <key>`), then the files.

Inside the container the same works with `ai-r2 restore-tree <snapshot> --repo "$FILES_BACKUP_REPO" --target /tmp/restore`.

## The restore drill

`podman exec 30ai-files-backup-cron sh -c '. /root/project_env.sh && files-backup drill'` restores the latest
snapshot to a temporary folder and checks every file against its manifest (size, and MD5 where the
bucket's ETag is one). It prints `drill ok: N objects, B bytes` or names each file that does not match.
Run it after the first nightly run and after any change to the job, and record the result in the issue.

## Moving the job to another host

The job has no host name in it. On the new host: create `~/.config/ai-services/personal-rag/files-backup.env`
(from the secrets backup; give it its **own** `FILES_BACKUP_REPO`, such as `files-studio`, never the old
host's), create `~/services-data/personal-rag/files-backup/staging`, and start the compose project. The first
run downloads the whole bucket once. Stop the job on the old host first: two hosts must not run it at once.

## Secrets and rotation

The two R2 tokens and the restic password are in the env file only. To rotate a token: create the new one in
Cloudflare (R2 > Manage API tokens), edit the env file, recreate the container
(`podman stop` then `podman rm` `30ai-files-backup-cron`, then bring the project up), run the job once, delete the
old token. The restic password is never rotated by editing the file: use `restic key add` then `restic key remove`.

# vendor/wheels

Released wheels of the owner's shared packages (`ai-r2`, `ai-data`), copied unchanged from the
`AI` repo's `shared/wheels/` and installed by `packages/files-backup` (`uv sync --frozen`). They
hold no secrets. To update one: copy the new wheel from `shared/wheels/` of the `AI` repo, change
the path in `packages/files-backup/pyproject.toml`, run `uv lock` there, and commit both.

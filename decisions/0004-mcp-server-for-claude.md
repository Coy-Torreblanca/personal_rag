# 0004: An MCP server in the API for Claude

- Status: accepted
- Date: 2026-12-09
- Decided by: owner (issue #16)

## Context

Claude should be able to find, read and save the owner's files. The site
already has a public address and a login (decision 0003).

## Decision

- The MCP server runs inside the API process, at `/api/mcp`. The tunnel
  already sends `^/api/` to the API, and the login check covers every route,
  so no new service, port, route or login is needed.
- Tools: `search_files`, `list_files`, `read_file`, `get_download_link`,
  `save_file`, `delete_file`.
- `save_file` takes text and Markdown only (`.md`, `.txt`, up to 1 MB). A
  name that already exists, in any status, is refused unless the call passes
  `overwrite=true` (the owner asked for this on 2026-12-09, as an upsert). An
  overwrite replaces the old contents for good and marks the old record
  stale, because files have no versions yet (#3); it is still refused while
  the old file is processing.
- `delete_file` (#32, owner's request 2026-12-10; this reverses the first
  version of this decision, which had no delete tool) deletes through the web
  route's delete: record, jobs, indexed chunks, original and converted file.
  It does nothing without `confirm=true` and then answers with the file's name
  and a warning, so Claude has to ask the owner. The confirm step guards
  against an accidental call, not a wrong decision: nothing is kept after a
  delete until backups and undo exist (#3).
- `read_file` returns content with a notice that it is data, not
  instructions, and cuts it at 50,000 characters.
- `get_download_link` (#28) returns the web route's presigned R2 link, valid
  for one hour, with the file name and expiry; storage keys stay hidden. It
  is a bearer link: anyone holding it can fetch the file until it expires.
- Saved files belong to the organization and user in `MCP_ORGANIZATION_ID`
  and `MCP_USER_ID`, which production requires. The app has one owner.
- The tools call the same functions as the web routes, so the web page and
  Claude cannot drift apart.
- The MCP library's Host-header check is off: the Access login is the guard,
  and the Host is the public name behind the tunnel.

## Alternatives

- **A separate MCP service:** another container, token and route for no gain,
  since the API already has the login and the storage code.
- **Never letting Claude overwrite:** the first scope. The owner wanted
  upserts, so overwriting is allowed but must be asked for. Delete stays out:
  a mistake would be permanent, because files have no versions or backup (#3).

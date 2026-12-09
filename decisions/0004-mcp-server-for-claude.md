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
- Tools: `search_files`, `list_files`, `read_file`, `save_file`.
- `save_file` takes text and Markdown only (`.md`, `.txt`, up to 1 MB). A
  name that already exists, in any status, is refused, so nothing is
  overwritten (#3). There is no delete tool; deleting stays in the web page.
- `read_file` returns content with a notice that it is data, not
  instructions, and cuts it at 50,000 characters.
- Saved files belong to the organization and user in `MCP_ORGANIZATION_ID`
  and `MCP_USER_ID`, which production requires. The app has one owner.
- The tools call the same functions as the web routes, so the web page and
  Claude cannot drift apart.
- The MCP library's Host-header check is off: the Access login is the guard,
  and the Host is the public name behind the tunnel.

## Alternatives

- **A separate MCP service:** another container, token and route for no gain,
  since the API already has the login and the storage code.
- **Letting Claude overwrite or delete:** rejected for now. A mistake would
  be permanent, because files have no versions or backup (#3).

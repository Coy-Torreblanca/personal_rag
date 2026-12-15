# personal_rag: the files service

## Charter

- **Purpose:** Store, search and link files.
- **Is:** Coy's file storage: upload a file (including one an AI agent writes), it is parsed,
  summarized and indexed, then found by meaning; it has a web UI and an MCP server for Claude, behind
  a Cloudflare Access login. Other services link to a file by its ID here.
- **Is not:**
  - A store of structured data: nothing structured lives here; structured records go to the
    collections service (planned, `Coy-Torreblanca/AI` #742).
  - A todo list: todos go to the todo service (`Coy-Torreblanca/AI`, `agents/todo`).
- **Graduates when:** TBD 2026-12-14: Coy has not said.
- **Decided by:** Coy, 2026-12-14 (`Coy-Torreblanca/AI` #743): "store, search and link files; nothing
  structured; structured data goes to collections". Recorded in `decisions/0005-service-charter.md`.

A charter changes only through a decision record that Coy approves. A request that falls under "Is not"
gets pushed back on with this charter quoted (`Coy-Torreblanca/AI`, `AGENTS.md`, "Push back").

## The rest

This repo has no fuller `SERVICE.md` yet (`AGENTS.md`, "Where this differs from the standards"). Until
it does: how to run and deploy it is `docs/DEPLOYMENT.md`, the stack is `docs/STACK.md`, and the layout
is `docs/PROJECT_STRUCTURE.md`.

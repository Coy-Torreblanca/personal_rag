# 0005: personal_rag has a charter; structured data goes to collections

- Status: proposed (Coy merges the pull request that carries this record, which accepts it)
- Date: 2026-12-14
- Decided by: Coy, 2026-12-14, in `Coy-Torreblanca/AI` #743 (relayed by the repo's coordinating
  session): files service charter reads "store, search and link files; nothing structured;
  structured data goes to collections". The wording of the rest is the agent's, from this
  repo's own docs.

## Context

The AI repo now requires every service to state a charter (its decision 0035), so a later request
cannot change what a service is by accident. personal_rag is public and has no `SERVICE.md`.

## Decision

`SERVICE.md` holds personal_rag's charter. It is a file store: store, search and link files, and
nothing structured. Structured data goes to the collections service (`Coy-Torreblanca/AI` #742),
which may link a record to a file by this service's file ID. The charter changes only through a
decision record that Coy approves.

## Consequences

- An agent asked to make personal_rag hold structured records pushes back with the charter quoted
  and points to collections.

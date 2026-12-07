# 0001: Stay a separate repo that follows the AI repo's standards

- Status: accepted
- Date: 2026-12-07
- Decided by: owner

## Context

The owner's `AI` repo has engineering standards, and its
`standards/services.md` expected personal_rag to move into it when next
reworked. That rework is starting.

## Decision

personal_rag stays in its own repo. Its `AGENTS.md` points to the AI
repo's standards, and `master` only changes through a pull request.

## Alternatives

- **Move the code into the AI repo** (the agent proposed this): the rules,
  CI and deploy script would apply directly, but layout, secrets, backups
  and web tests would need adapting first.

## Consequences

- Agents must have read access to the AI repo.
- The AI repo's CI, review gate and deploy script do not cover this repo.

# 0002: Only the owner merges into `master`

- Status: accepted
- Date: 2026-12-07
- Decided by: owner

## Context

Agents had been working with the owner's own GitHub account, so nothing
stopped an agent from merging its own pull request.

## Decision

Agents use the `CoysAI` account, a collaborator with write access. Only
the owner can merge into `master`.

GitHub settings that enforce it (they are not files in this repo):

- Ruleset `only-owner-updates-master`: restricts updates, deletion and
  force pushes of `master`. The repository admin role may bypass, through
  a pull request only.
- Branch protection on `master`: a pull request is required, admins
  included.

Tested the same day on a temporary branch: `CoysAI` could open a pull
request but could neither merge it nor move the branch; the owner could
merge it.

## Alternatives

- **Require the owner's approval** (the agent first proposed this): works,
  but adds an approval step before every merge.
- **Make the repo private:** the ruleset and branch protection would then
  need a paid GitHub plan.

## Consequences

- The owner merges every pull request.
- The limit holds only against an agent that cannot use the owner's own
  credentials.
- The review comment that the standards require is not checked by GitHub;
  the owner looks for it before merging.

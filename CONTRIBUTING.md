# Contributing

<!-- Managed by jessiqa1118/standards. Do not edit here: put repository-specific
notes in REPO_RULES.md. -->

The binding rules are in `AGENTS.md`. This file describes the procedure.

## Flow

1. Open or pick an issue. Write the purpose and acceptance criteria.
2. Branch from `develop` as `if/<issue>-<topic>`.
3. Make the change and run `./scripts/check.sh`.
4. Open a pull request into `develop` and fill in the template.
5. The `std-review` workflow reviews the pull request with Claude and posts
   one review comment, updated in place on each new commit.
6. If the review has findings, `std-fix` lets Claude fix them in the same
   branch, at most `STANDARDS_AUTOFIX_MAX_ROUNDS` consecutive times (default
   2). Each fix is checked by `./scripts/check.sh` in a job without write
   access before it is pushed.
7. `std-gate` turns green when the latest review of the head commit has no
   `important` findings and `std-validate` passed on that commit.
8. With a green gate, `std-automerge` squash-merges into `develop`, unless
   the pull request touches a protected or `manual_merge` path. Then a person
   merges it. Each review run labels the pull request `merge: auto` or
   `merge: manual` (and prefixes the `std-gate` description the same way), so
   the pull request list shows which ones wait for a person. Adding
   `std:manual` takes effect on the label at the next review run. A pull
   request that only waits for a person never shows a red `std-gate`: it is
   green with a `manual merge:` description. For a `merge: manual` pull
   request (including the first standards pull request), once `std-gate` is
   green and every other check on the head commit has passed, the `ready`
   job mentions the merger
   (`STANDARDS_MERGE_OWNER`, default the repository owner) in one comment per
   head commit.
9. Releases: a person opens a pull request from `develop` to `main`. It is
   reviewed the same way but never fixed or merged by automation.

## Review

The reviewer, human or Claude, reports only problems introduced or made worse
by the change, each with a concrete failure scenario.

- `important`: a correctness bug, a security or trust-boundary regression,
  a broken `AGENTS.md` or `REPO_RULES.md` rule, a missing test for new
  behavior, or an unmet acceptance criterion. Blocks `std-gate`; autofix
  runs.
- `nit`: a minor clarity or consistency issue. Reported only.

The machine-readable result follows `.github/standards/review.schema.json`.
Autofix runs only when there is at least one `important` finding. It fixes
those, and may also fix `nit` findings that are cheap and safe.

A person can always override: comment on the pull request, push a fix, or
merge by hand. A pull request labelled `std:manual` is never merged
automatically.

## Settings per repository

Repository variables (Settings, Secrets and variables, Actions):

- `STANDARDS_REVIEW_ENABLED` (default `true`): `false` turns off Claude
  review, fix and automerge.
- `STANDARDS_AUTOFIX_MAX_ROUNDS` (default `2`): consecutive autofix commits
  before stopping. `0` disables autofix.
- `STANDARDS_AUTO_MERGE` (default `true`): `false` leaves every merge to a
  person.
- `STANDARDS_MERGE_OWNER` (default the repository owner): the GitHub login
  mentioned when a `merge: manual` pull request is ready to merge.
- `STANDARDS_RUNNER` (default `"ubuntu-latest"`): JSON for `runs-on` of the
  jobs that hold no write permission (`std-validate`, the Claude review and
  the Claude fix), for example `"factorio-mcp-pr"` for the repository's ARC
  scale set.
- `WRITE_RUNNER` (default `"ubuntu-latest"`): JSON for `runs-on` of the jobs
  that hold a write permission (context, comment, gate, merge, fix push and
  report), for example `"factorio-mcp-write"` for the repository's write-only
  ARC scale set. Never point it at the set named in `STANDARDS_RUNNER`, which
  runs pull request code.
- `STANDARDS_APP_SLUG` (optional): the standards sync app, whose pull
  requests are then reviewed.

Secret: `CLAUDE_CODE_OAUTH_TOKEN` (repository or organization secret).

Repository-owned files that the standard calls but never overwrites:

- `REPO_RULES.md`: rules specific to this repository.
- `scripts/check.sh`: all checks for this repository.
- `.github/actions/repo-setup/action.yml`: toolchain setup (Go, Node,
  Unity and so on) used before `scripts/check.sh`.
- `.github/standards.local.json`: extra `protected` and `manual_merge` globs.

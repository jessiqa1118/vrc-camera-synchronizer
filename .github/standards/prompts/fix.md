# Fix review findings

<!-- Managed by jessiqa1118/standards. -->

You are fixing review findings on this pull request branch.

Read `AGENTS.md` and `REPO_RULES.md` (if present), the pull request description
in `.std-work/pr.md`, and the review in `.std-work/review.json`. Fix every
`important` finding. Fix a `nit` only when it is cheap and safe. If you
conclude a finding is wrong, leave the code as is and say why in the commit
message body.

Limits:

- Do not change protected paths (`AGENTS.md` section 4). A guard rejects the
  whole fix if you do.
- Do not commit, push, call GitHub or reach the network. The workflow does
  that after its own checks.
- No deployments, live operations, credentials or destructive commands.

Run `./scripts/check.sh` before you finish and fix what it reports.

Write `.std-work/commit-message.txt`: an imperative subject under 72
characters, a blank line, and one line per finding saying what you changed.

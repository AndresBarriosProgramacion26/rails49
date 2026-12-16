# A plan run

A plan is an issue that lists issues and specs in the order they are worked. "Work the plan #n" starts a run: one session works every item, with no one watching.

The session orchestrates. Building, merging and reviewing each go to a subagent with a fresh context, briefed by pointers: the issue or ticket, the spec, the branch.

## Steps

1. Read the plan issue. Find each item's state: closed, ready, or waiting. An item is ready when it is labelled `ready-for-agent`, every blocker is closed and it has no assignee.
2. Take the first ready item in the plan's order and assign it to yourself. Work it as [An issue](#an-issue) or [A spec](#a-spec) says.
3. When its pull request has merged and the item is closed, tick it in the plan issue. Go to step 2.
4. The run is done when every item is closed or set aside. Comment on the plan issue: each pull request merged, each item set aside with its reason, and what the owner should look at on a box or a railroad.

## An issue

1. Read its folder's `AGENTS.md`. Make a worktree `<issue>-<slug>` from `origin/main`.
2. An implementer builds it test-first with the `tdd` skill and gets the folder's gate green. A bug fix carries a test that fails without the fix.
3. Review the change with the `code-review` skill. An implementer fixes what it finds.
4. Open the pull request with the `pr` skill, closing the issue. Merge it as the root `AGENTS.md` says under Landing work. Wait until it has merged.
5. Remove the worktree once no process runs in it.

## A spec

A spec's tickets are its sub-issues, and their blocking edges make a graph. A ticket is ready when every ticket that blocks it has merged into the integration branch.

1. Read the spec and every ticket. Make the integration branch `<spec>-<slug>` from `origin/main`.
2. Give each ready ticket a fresh implementer in its own worktree, on its own branch from the integration branch. Ready tickets are built at the same time. The implementer builds test-first with the `tdd` skill, gets the gate of each folder it changed green, merges the integration branch's tip into its branch, and reports.
3. A merger merges each finished ticket into the integration branch and runs the gate as the root `AGENTS.md` says under Workflow. A ticket whose merge broke the gate goes back to an implementer.
4. Repeat 2 and 3 until no ticket is ready.
5. Review the integration branch with the `code-review` skill. One fresh implementer fixes what it finds.
6. Open one pull request with the `pr` skill, closing the spec and each ticket that landed. Merge it as an issue's is merged and wait until it has merged. Remove each worktree once no process runs in it.

## A ticket in a sibling repository

Work it in a worktree of the sibling, under the sibling's `AGENTS.md`, and land it by the sibling's own pull request. Release the sibling only where the plan issue authorises that release and names the ticket. A ticket that waits for a pin starts once the bump PR has merged here.

## Setting an item aside

An item that cannot be finished is set aside, and the run goes on with the next one. A ticket set aside takes with it every ticket it blocks. The rest of its spec lands: the pull request closes the tickets that landed and leaves the spec open.

| What stops the item | What to do |
| :-- | :-- |
| It needs a decision | Write the question in a comment. Replace `ready-for-agent` with `needs-grilling`. |
| It needs a box, a layout or other hardware | Replace `ready-for-agent` with `needs-hardware`. |
| It needs a release the plan does not authorise | Comment what is ready to release. Replace `ready-for-agent` with `ready-for-human`. |

Work found on the way that the item does not ask for becomes an issue of its own, labelled `needs-triage`.

One case ends the run early: the gate is red on `main` for a reason outside the change. File an issue, comment on the plan as step 4 says, and stop.

## Limits

A run deploys nothing to a box and runs nothing on a layout.

## Subagent models

| Task | Model | Effort |
| :-- | :-- | :-- |
| Finding facts, timing runs | Sonnet | low |
| A ticket that changes docs alone | Sonnet | medium |
| An implementer, a code review, a merge with conflicts | Opus | high |
| A merge without conflicts and its gate run | Sonnet | low |
| A bug that resisted a first diagnosis, the review of a large move | the session's model | high |

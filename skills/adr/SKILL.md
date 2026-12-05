---
name: adr
description: Why is this code like this? Records architecture decisions (ADRs) that agents actually see — one screen per decision (context, decision, alternatives rejected, consequences, source), tied to the code it governs through `applies_to`, harvested from the Claude Code sessions, diff and PR where the decision was made, and surfaced by a hook whenever an agent reads a covered file. Use it when the user says "/adr", "adr", "запиши решение", "зафиксируй почему", "record this decision", "why is this code like this", at the end of a PR or feature that settled something, or when setting up decision records in a repo (including backfilling them from old plans, specs and sessions). Not for: cleaning up or deleting docs, fixing code or rules, filing issues, changelogs, plans, specs, task lists.
---

# adr

One job: **decisions that outlive a change get written down, and agents see them when they touch the
code.** One command, `/adr [#PR | branch]`:

| Situation | What `/adr` does |
|---|---|
| The repo has no ADR folder | **Set up** (below), then offer a backfill |
| On a branch with work (or given `#PR` / `branch`) | **Harvest**: sessions, diff and PR → candidates → write the approved ones |
| The user asks "why is X like this?" | Answer from the records whose `applies_to` covers X; no command needed |

The hook notes covering records to the agent automatically; `adr_check.py` runs after every write.

Scripts live next to this file in `scripts/` (Python 3.10+, standard library only). Call them as
`python3 <skill-dir>/scripts/<name>.py`.

## Scope

**Writes only:** the ADR folder (records + index) and, at setup, one line in `CLAUDE.md` (or `AGENTS.md`).
In a repo that syncs to a public copy, also the one exclude that keeps the ADR folder private.

**Does not**, even when it would be easy or useful:

| Not this | Instead |
|---|---|
| Delete, move or rewrite docs, plans or specs | List which sources each record now covers (**coverage list**), for whoever cleans up docs |
| Edit code, comments, rules, runbooks, `CLAUDE.md` beyond the one line | A rule or comment that contradicts a record goes in the report, one line |
| Install pre-commit hooks or CI steps in the repo | One line suggesting it |
| Investigate bugs or security issues, draft or file issues, touch the tracker | **Noticed, not handled**: one line per finding, at most five, in the report |
| Make decisions for the owner | Open questions become `proposed` records; agent defaults are marked as such |

Reading is unrestricted: read whatever the decisions are buried in. Writing stays inside the scope.

## What is worth a record

A decision that **outlives the change that made it**. All three must hold:
1. Someone later could reasonably undo it without knowing why (a fix that looks like a bug, a rejected
   "obvious" option, a deliberate limit).
2. There were real alternatives, and the reason for the pick is not visible in the code.
3. It governs code that will keep changing.

Most PRs produce **zero** records. That is the expected answer, not a failure. Do not record: what the
code does, task plans, bug fixes without a trade-off, style a linter enforces, anything already recorded.

## Harvest (the main loop)

1. **Target.** `#N` → that PR; a branch name → that branch; nothing → the current branch. On a base
   branch (`main`, `dev`…) with no target, ask which PR or branch.
2. **Sessions.** `python3 scripts/sessions.py --repo . --pr N` (or `--branch B`) `--out /tmp/adr-trail.md`.
   The digest opens with the matched sessions, strongest first, and why each matched. Drop weak matches
   that are about something else (`--session id` to narrow). Read: user messages, Claude's prose,
   questions and answers, plans, **rejected tool calls with the user's reason**, subagent reports.
3. **Code and PR.** `git log --oneline <base>..<branch>`, `git diff --stat <base>...<branch>`, the PR
   body and review comments (`gh pr view N --comments`) when `gh` can reach the repo.
4. **Candidates.** Per decision: one line, the alternatives and why they lost, **who decided**
   (`owner` — the user chose; `owner-corrected` — the user overrode Claude; `agent` — Claude's default
   the user never ruled on, or no record of who decided), the files it governs, the evidence (session
   id + timestamp, commit, PR comment). Apply the three-part test.
5. **Gate.** Show the user the full candidate table — every row, not counts:

   | # | Decision (one line) | Decided by | Evidence | Proposed state |
   |---|---|---|---|---|

   `agent` rows go last, under their own heading: they are defaults nobody reviewed. The user may
   rule on them now, record them as `agent`, or drop them. Write nothing before the user picks.
6. **Write** each approved record (format below), add its row to the index, run
   `python3 scripts/adr_check.py --root .`, fix every error.
7. **Supersede, never rewrite.** A new record that replaces an old one: old one gets
   `state: superseded`, `superseded_by: <new>`; the new one says so in Context.
8. **Report** (and nothing else): records written · open `proposed` records · records that are
   `agent` defaults · coverage list (source → record) when sources were docs · noticed, not handled.

## Record format

File `NNNN-kebab-slug.md` (next free number, 4 digits) in the repo's ADR folder. Template:
`templates/adr.md`. Index: `templates/README.md`.

```markdown
---
status: decision
applies_to:                   # repo-relative files, dirs or globs this decision governs; each must exist
  - path/to/file.py
adr: {number: 7, decided: 2026-10-01, state: accepted, superseded_by: null, decided_by: owner}
---
# 7. The decision, stated as a sentence

Accepted.                      # "Accepted (retro)." when backfilled; then `decided` is the original date

**Context** — the forces: what was true, what hurt, what constrained the choice. Numbers when they exist.

**Decision** — what we do, specific enough to check against code.

**Alternatives rejected**
- Option — why it lost.

**Consequences**
- What this costs or rules out. Where the swap point is if it ever changes. Open risks.

**Source** — PR #, commits, the doc or ticket it came from.
```

Rules:
- **One screen.** If it needs more, it is two decisions.
- **The title is the decision** ("Payment webhooks go through the job queue, never inline"), not the topic ("Webhooks").
- **`applies_to` makes the hook work.** List the files where someone would make the change this record
  warns about. Specific files over whole directories.
- **`decided_by` is about the decision, not the details.** If the owner chose the direction and Claude
  chose the implementation details, record the owner's part as `owner` and the details as a separate
  `agent` record only if they pass the three-part test.
- **No invented facts.** Every claim traces to the session, the code, a commit or the PR. Unknown
  reason → "reason not recorded".
- **Transcripts stay private.** Paraphrase; never paste session text, pasted emails, tokens or personal
  details into a record. Cite PRs and commits; a session id only in a private repo the user works in alone.
- **Public repos:** show the user every new record in full before the commit.
- States: `accepted` · `proposed` (open; needs only Context + Source) · `superseded` · `deprecated` ·
  `rejected`.

## Set up (first run in a repo)

1. Folder: reuse an existing one (`docs/adr`, `docs/architecture/adr`, `docs/decisions`, `adr/`…);
   otherwise `docs/architecture/adr/` if `docs/architecture/` exists, else `docs/adr/`. Copy
   `templates/README.md` there as the index.
2. One line in the repo's `CLAUDE.md` (or `AGENTS.md`):
   `Decisions that outlive a change are ADRs in <folder>/ — read the ones covering a file before changing what they govern.`
3. If a script syncs this repo to a public copy, check whether it would carry the ADR folder; if so,
   exclude the folder (ask first if the sync is shared with others).
4. Hook: as a plugin it is already active. Otherwise point the user at `references/hook.md`.
5. Offer a **backfill** (`references/backfill.md`) and start it only when the user says so.

## Answering "why"

Find the records whose `applies_to` covers the file (or grep the folder for the topic), answer from them,
and name the record. If none covers it, say so; if the answer turns up in a session or commit, offer to
record it.

## Checks

`python3 scripts/adr_check.py --root .` — names, front-matter, `applies_to` paths exist, sections, index
rows, links. `--drift` lists live records whose files have commits after the record was last committed
(and after `last_verified` / `decided`, when later). Re-read those against the code, then add or bump a
top-level `last_verified: YYYY-MM-DD` in the front-matter, or write a superseding record.

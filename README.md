# adr

**Your agents write code fast and forget why it is the way it is. This keeps the why where they'll see it.**

An agent skill for architecture decision records that actually get read. One command, `/adr`, reads the
Claude Code sessions, diff and PR where a decision was made and proposes records: the decision, the
alternatives that lost, who decided, what it costs. A hook then puts the matching record in front of
any agent that opens a file the decision governs.

Built after cleaning up a production monorepo whose `docs/` had rotted into 488 files (43 MB) of
agent-written plans, specs and handoffs. Agents found them through search and followed six-month-old
plans as if they were current. The decisions in those plans were real and written down nowhere else;
lifting 50 of them into one-screen records is what made deleting the rest safe. Then it turned out
nobody, human or agent, opened the records unless they already knew to look. The hook fixes that part.
This skill does the records and the hook; the cleanup is a separate job.

**Status: early (0.2.2).** Used on one production monorepo (72 records, checked on every commit since). The
scripts are tested; the `/adr #PR` harvest loop is still being tuned on real PRs. Issues welcome.

## Install

**Claude Code**

```bash
claude plugin marketplace add tonysafonov/skills
claude plugin install adr@tonysafonov
```

The plugin brings the skill and the hook. The hook is silent in repos without an ADR folder. Run `/adr:adr`,
or ask in plain words ("record this decision", "why is this code like this?").

**Updates:** Claude Code starts third-party marketplaces with auto-update off. Turn it on in `/plugin` →
Marketplaces → tonysafonov → Enable auto-update, or update by hand with `claude plugin update adr@tonysafonov`.

**Any agent that reads `SKILL.md`** (Codex, Cursor, others): copy `skills/adr/` into the agent's skills
folder. Records, the index and `adr_check.py` work anywhere. Two parts are Claude Code only: the hook
([`references/hook.md`](skills/adr/references/hook.md) shows how to wire it by hand), and reading past
sessions, because `sessions.py` reads Claude Code transcripts. Elsewhere `/adr` works from the diff, the
PR and the docs, and can't tell who made a decision.

The scripts need Python 3.10+ and nothing else. `gh` is optional (PR bodies and review comments).

## How it works

**`/adr [#PR | branch]`** — one command; what it does depends on the repo. Installed as a plugin, Claude Code
namespaces it as `/adr:adr`; asking in plain words ("record this decision", "why is this code like this") works too.

- **No ADR folder yet:** creates one with an index, adds a line to `CLAUDE.md`, and offers a backfill:
  read-only agents find the decisions buried in old plans, specs and past sessions, you pick from the
  full list, the picked ones become records.
- **On a branch with work:** finds the sessions behind it and boils them down to the decision trail,
  reads the diff and the PR, and shows every candidate in a table: decision · who decided · evidence.
  Most PRs give zero records, and that is the expected answer. Nothing is written before you pick.

**The hook** runs after every `Read`, `Edit` and `Write`. When the file is covered by a record's
`applies_to`, the agent gets:

```
Architecture decision records cover app/billing/webhooks.py (files: docs/adr/NNNN-*.md):
- ADR 0007 (accepted, 2026-10-01, owner's decision): Payment webhooks go through the job queue, never inline
- ADR 0009 (accepted, 2026-10-03, agent default, not reviewed by the owner): A failed renewal retries three times, then downgrades
Each record states why this code is the way it is and what changing it costs.
A change against an owner's decision is the owner's call.
Agent defaults were never reviewed by the owner: they explain the code, they are not rules.
```

Once per file per session, about 0.1 s, plain text matching, no model call. It never blocks.

### What it doesn't do

It writes the ADR folder (records and index) and one line in `CLAUDE.md`. Nothing else: it does not
delete or rewrite docs, edit code or rules, install repo hooks, triage bugs or file issues. A backfill
ends with a coverage list (source file → records) for whoever cleans up the docs, and anything it
noticed on the way is one line in the report, not a task.

### Who decided

Every record carries `decided_by`: `owner` (a person chose), `owner-corrected` (a person overrode the
agent), or `agent` (an agent's default that nobody ruled on). The sessions are the only place this is
visible. On the first PR it was tried on, every structural decision turned out to be `agent`: the user
had approved the plan as a whole and later asked what two of the choices even were. Those are the
decisions to review, not to file. The hook says so too: an owner's decision is the owner's call to
change; an agent default explains the code but is not a rule.

## A record

```markdown
---
status: decision
applies_to:
  - app/billing/webhooks.py
  - app/jobs/billing.py
adr: {number: 7, decided: 2026-10-01, state: accepted, superseded_by: null, decided_by: owner}
---
# 7. Payment webhooks go through the job queue, never inline

Accepted.

**Context** — The provider resends a webhook that takes longer than 10 s to answer. During a renewal spike
the inline handler took 12 s, and some payments were credited twice.

**Decision** — The endpoint checks the signature, stores the raw event by its id, answers 200 and enqueues
a job. The job is idempotent on the event id.

**Alternatives rejected**
- A faster inline handler — still one slow query away from a double credit.
- Trusting the provider's retry order — it isn't guaranteed.

**Consequences**
- Credits land a few seconds after payment; the success page polls.
- `billing_events` only grows: prune by age, never by status.

**Source** — PR #212.
```

One screen. The title is the decision. Records are never rewritten: a new decision supersedes the old
one.

## Scripts

| Script | What it does |
|---|---|
| `sessions.py` | Finds a repo's sessions in `~/.claude/projects` (worktrees included) by PR link, branch, or mentions, ranks them, and writes a digest: user messages, Claude's prose, questions and answers, plans, rejected tool calls with the reason, subagent reports. A 2.1 MB transcript becomes ~55 KB. `--list` shows every session with its branch and PRs. |
| `adr_check.py` | Names, front-matter, `applies_to` paths that exist, sections, index rows, links. `--drift` lists records whose files changed after the record was last written (or after `last_verified`), so a fresh backfill starts clean. |
| `adr_note.py` | The hook. |

## Privacy

Session transcripts hold whatever went into them: pasted emails, tokens, personal details. The digest
is for the agent to read during `/adr`; records paraphrase and cite PRs and commits, never transcript
text. In a public repo the skill shows you every new record before the commit.

Part of [tonysafonov/skills](https://github.com/tonysafonov/skills): agent skills that measure before they claim.

## License

MIT

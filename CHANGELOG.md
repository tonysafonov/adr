# Changelog

## 0.2.2 — 2026-12-05

- The skill description now opens with the question it answers, so it reads well in the `/` menu.

## 0.2.1 — 2026-12-05

- `adr_check.py --drift` counts from the commit that last wrote the record (narrowed by `last_verified` or
  `decided` when later), not from `decided` alone. Before, a backfill of old decisions flagged every
  record as drifted on day one. Superseded, deprecated and rejected records are skipped.
- `adr_check.py` closes the index file it reads.
- README: generic example record; says which parts are Claude Code only (the hook, reading sessions);
  status note.

## 0.2.0 — 2026-11-11

Scope: the skill records decisions and surfaces them. Nothing else.

- `SKILL.md`: a Scope section. Writes only the ADR folder and one `CLAUDE.md` line (plus the exclude that
  keeps records out of a public sync). Does not delete or rewrite docs, edit code or rules, install repo
  hooks, triage bugs or file issues; findings outside scope are one line each in the report.
- Gate shows every candidate (decision · decided by · evidence · state), `agent` defaults last under their
  own heading, instead of counts.
- Backfill is read-only and ends with a coverage list (source → records) for a separate docs cleanup;
  the file verdicts, deletions, rewiring and repo guard are gone from it. Commits only when asked.
- Hook: labels each record (`owner's decision` / `agent default, not reviewed by the owner` /
  `proposed, open`) and says agent defaults are not rules; exact-file matches first, then globs, then
  directories; compact lines, up to six.
- `decided_by` is about the decision, not its implementation details.


## 0.1.0 — 2026-11-11

First release.

- `SKILL.md`: one command, `/adr [#PR | branch]`. Sets up an ADR folder on first run (and offers a
  backfill); otherwise harvests decisions from the branch's sessions, diff and PR, shows candidates with
  who decided and the evidence, and writes the approved ones.
- Record format: one screen, `applies_to` paths, `decided_by` (`owner` / `agent` / `owner-corrected`),
  Alternatives rejected.
- Hook (`PostToolUse` on `Read|Edit|Write`, shipped with the plugin): notes the covering records to the
  agent, once per file per session; silent without an ADR folder.
- `scripts/sessions.py`: finds a repo's Claude Code sessions (worktrees included) by PR link, branch or
  mentions, ranks them, and writes a decision-trail digest.
- `scripts/adr_check.py`: names, front-matter, `applies_to`, sections, index, links; `--drift`.
- `references/backfill.md`: the audit method for lifting decisions out of rotted docs.

# Backfill: record the decisions buried in old plans, specs and sessions

A one-off pass for a repo that has been making decisions for months without recording them. They sit in
dated plans, implementation specs, handoffs, audits, task folders and the sessions behind merged PRs. The
backfill finds them and writes the records. **It only reads; the only thing it writes is the ADR folder.**

It does not clean up docs. The sources stay where they are. The backfill ends with a **coverage list**
(source file → records that now hold its decisions), which is what a separate docs cleanup needs to
delete safely. Whether and when that cleanup happens is the user's call, outside this skill.

Start only when the user says so. It costs parallel agents.

## 1. Sources (no model needed)

List the candidate sources, newest last:
- tracked prose outside code: `docs/`, task and plan folders, `*.md` / `*.txt` next to apps, ADR-like
  files with other names (`WHY_*.md`, `DECISIONS.md`, `ARCHITECTURE.md`);
- for each: last commit date, whether it is dated, and whether it still describes code that exists
  (spot-check a few paths it names);
- the sessions: `python3 scripts/sessions.py --repo . --list`. Merged PRs that settled something are
  harvest targets.

Skip generated output (reports, JSON baselines, screenshots) and machine-read data.

## 2. Find candidates (parallel agents, read-only)

Split the sources into 4–8 slices by folder or topic; give the merged PRs to 1–2 harvest agents
(`sessions.py --pr N` per PR). One shared brief, in short:

- **Read-only.** Write only to a scratch folder outside the repo.
- Find decisions that pass the three-part test in `SKILL.md`. For each: one-line decision, alternatives
  and why they lost, **who decided** (`owner` / `owner-corrected` / `agent`), files it governs (checked to
  exist in today's code), source (file + section, commit, PR, session timestamp).
- Check each against current code: shipped as written, shipped differently, or never built. Never-built
  plans are not decisions; drop them.
- Note contradictions between sources, or between a source and the code. A contradiction the owner has to
  settle becomes a `proposed` candidate.
- Anything else noticed along the way (a bug, a security issue, a stale rule): one line in a separate
  "noticed" list. No investigation, no fix, no issue draft.
- Return: candidates, contradictions, noticed, and the coverage list for the slice.

## 3. Merge and gate

Deduplicate across slices (the same decision often shows up in a doc and a session; keep the stronger
evidence). Then show the user **every candidate**, in the table from `SKILL.md` step 5, grouped:
1. `owner` and `owner-corrected` — the user's rulings, to record;
2. `proposed` — contradictions and open questions, to record as open;
3. `agent` — defaults nobody reviewed. The user rules on them, records them as `agent`, or drops them.

For a long list, write it to a file in the scratch folder, show the first group in chat and give the path.
Write nothing before the user answers.

## 4. Write

Number the approved records by decision date. Each is `Accepted (retro).` (or `proposed`) with the
original `decided` date, and its Source cites the files it came from (with a commit, so it still resolves
if the file is deleted later). Write the index, run `adr_check.py`, fix every error. Commit (records and
index together) only when the user asks.

## 5. Report

- records written, by `decided_by`;
- open `proposed` records, one line each;
- the coverage list (source → records), saved as `coverage.md` in the scratch folder and its path shown;
- noticed, not handled: at most five lines.

Nothing else: no cleanup plan, no follow-up tasks, no fixes.

# Architecture decision records

One record per decision that outlives the change that made it: the context, the decision, the
alternatives rejected and the consequences, on one screen. A record is never rewritten: to change a
decision, write a new record and set the old one to `state: superseded` with `superseded_by`.
Records marked *retro* were backfilled later; their `decided` is the original date.

**State:** `accepted` = in force · `proposed` = open, not yet ruled · `superseded` = replaced.
**Decided by:** `owner` = a person chose · `agent` = an agent's default nobody ruled on ·
`owner-corrected` = a person overrode the agent.

| # | Decision | State | Decided | By |
|---|---|---|---|---|

**New record:** next free number, `NNNN-kebab-slug.md`, the shape of an existing record, a row here,
then `adr_check.py`.

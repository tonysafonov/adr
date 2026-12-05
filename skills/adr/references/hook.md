# The hook

`scripts/adr_note.py` runs after every `Read`, `Edit` and `Write` (Claude Code `PostToolUse`). It finds
the repo's ADR folder, matches the file against each live record's `applies_to`, and on a match adds a
short note to the agent's context through `hookSpecificOutput.additionalContext`. No match, no ADR
folder, or any error: no output. Each file is noted once per session. Parsing is plain text, no model
call; it takes about 0.1 s.

Installed as a plugin (`claude plugin install adr@tonysafonov`), the hook comes with it: active in
every repo for whoever installed the plugin, and silent in repos without ADRs.

## Without the plugin

Put the scripts somewhere stable and add this to `~/.claude/settings.json` (you, all repos) or to the
repo's `.claude/settings.json` (everyone who works in the repo with Claude Code; hooks from a repo's
settings run without a separate approval, so agree it with the team):

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Read|Edit|Write",
        "hooks": [
          { "type": "command", "command": "python3 /path/to/adr/scripts/adr_note.py", "timeout": 10 }
        ]
      }
    ]
  }
}
```

For a copy committed inside the repo, use `"$CLAUDE_PROJECT_DIR"/path/to/adr_note.py`.

Claude Code watches its settings files, so edits apply to the running session; if not, restart it.
`/hooks` lists what is active. `claude --debug` shows hook runs; "Hook JSON output had unrecognized
keys" means the output shape is wrong.

## What the agent sees

```
Architecture decision records cover app/billing/webhooks.py (files: docs/adr/NNNN-*.md):
- ADR 0007 (accepted, 2026-10-01, owner's decision): Payment webhooks go through the job queue, never inline
- ADR 0009 (accepted, 2026-10-03, agent default, not reviewed by the owner): A failed renewal retries three times, then downgrades
Each record states why this code is the way it is and what changing it costs.
A change against an owner's decision is the owner's call.
Agent defaults were never reviewed by the owner: they explain the code, they are not rules.
```

Records naming the file come first, then globs, then whole directories; at most six are listed.

The wording is factual on purpose: imperative text injected into context can trip prompt-injection
defences.

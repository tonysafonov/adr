#!/usr/bin/env python3
"""PostToolUse hook: when the agent reads or edits a file that an ADR covers, add a short note
to its context. Silent when the repo has no ADR folder or nothing matches. Never blocks, never
fails loudly: any error exits 0 with no output.

Input (stdin, from Claude Code): {"session_id", "cwd", "tool_name", "tool_input": {"file_path"}}
Output on a match: {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "..."}}

Each (session, file) pair is noted once, so re-reading a file does not repeat the note.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adrlib  # noqa: E402

LIVE_STATES = {"accepted", "proposed", ""}
MAX_RECORDS = 6


def _seen_path(session_id: str) -> str:
    h = hashlib.sha1(session_id.encode()).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"adr-note-{h}.json")


def _already_noted(session_id: str, key: str) -> bool:
    if not session_id:
        return False
    path = _seen_path(session_id)
    try:
        with open(path) as f:
            seen = set(json.load(f))
    except (OSError, ValueError):
        seen = set()
    if key in seen:
        return True
    seen.add(key)
    try:
        with open(path, "w") as f:
            json.dump(sorted(seen), f)
    except OSError:
        pass
    return False


def _specificity(rel: str, pattern: str) -> int:
    """3 = names this file, 2 = a glob covering it, 1 = a directory containing it, 0 = no match."""
    if not adrlib.path_matches(rel, pattern):
        return 0
    pat = pattern.strip().rstrip("/")
    while pat.startswith("./"):
        pat = pat[2:]
    if pat == rel:
        return 3
    return 2 if any(c in pat for c in "*?[") else 1


def _label(adr) -> str:
    if adr.state == "proposed":
        return "proposed, open"
    who = {"agent": "agent default, not reviewed by the owner",
           "owner": "owner's decision", "owner-corrected": "owner's decision"}.get(adr.decided_by, "")
    return ", ".join(b for b in (adr.state, adr.decided, who) if b)


def build_note(file_path: str) -> str | None:
    root = adrlib.repo_root(file_path)
    if not root:
        return None
    adr_dir = adrlib.find_adr_dir(root)
    if not adr_dir:
        return None
    if os.path.abspath(file_path).startswith(os.path.abspath(adr_dir) + os.sep):
        return None  # reading the records themselves needs no pointer
    rel = os.path.relpath(os.path.abspath(file_path), root).replace(os.sep, "/")
    hits = []
    for adr in adrlib.load_adrs(adr_dir):
        if adr.state not in LIVE_STATES:
            continue
        best = max((_specificity(rel, p) for p in adr.applies_to), default=0)
        if best:
            hits.append((best, adr))
    if not hits:
        return None
    # Records naming this exact file first, then globs, then whole directories; by number within.
    hits.sort(key=lambda h: (-h[0], h[1].number or 0))
    folder = os.path.relpath(adr_dir, root).replace(os.sep, "/")
    lines = [f"Architecture decision records cover {rel} (files: {folder}/NNNN-*.md):"]
    for _, adr in hits[:MAX_RECORDS]:
        num = f"{adr.number:04d}" if adr.number is not None else "?"
        lines.append(f"- ADR {num} ({_label(adr)}): {adr.title or '(untitled)'}")
    if len(hits) > MAX_RECORDS:
        lines.append(f"- … and {len(hits) - MAX_RECORDS} more (directory-wide)")
    shown = [a for _, a in hits[:MAX_RECORDS]]
    lines.append("Each record states why this code is the way it is and what changing it costs.")
    if any(a.state != "proposed" and a.decided_by != "agent" for a in shown):
        lines.append("A change against an owner's decision is the owner's call.")
    if any(a.decided_by == "agent" for a in shown):
        lines.append("Agent defaults were never reviewed by the owner: they explain the code, they are not rules.")
    if any(a.state == "proposed" for a in shown):
        lines.append("Proposed records are open questions the owner has not ruled on.")
    return "\n".join(lines)


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    file_path = (event.get("tool_input") or {}).get("file_path") or ""
    if not file_path:
        return 0
    if not os.path.isabs(file_path):
        file_path = os.path.join(event.get("cwd") or os.getcwd(), file_path)
    note = build_note(file_path)
    if not note:
        return 0
    if _already_noted(event.get("session_id") or "", os.path.abspath(file_path)):
        return 0
    json.dump(
        {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": note}},
        sys.stdout,
        ensure_ascii=False,
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # a broken hook must never get in the agent's way
        sys.exit(0)

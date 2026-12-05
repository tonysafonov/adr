#!/usr/bin/env python3
"""Find the Claude Code sessions behind a branch or PR and boil them down to the decision trail.

    python3 sessions.py --list                       # every session of this repo: date, branch, PRs, title
    python3 sessions.py --branch feat/x              # digest of the sessions that worked on a branch
    python3 sessions.py --pr 42                      # sessions linked to a PR (+ others on its branch)
    python3 sessions.py --session <id> [--session …] # specific sessions
    options: --repo PATH (default: cwd) · --out FILE (default: stdout) · --max-chars N

Sessions live in ~/.claude/projects/<path with / and . replaced by ->/<session-id>.jsonl, one folder
per working directory, so a repo's worktrees have their own folders; all of them are searched.
A session is matched by its `pr-link` records (PR number) and by the `gitBranch` of its messages.

The digest keeps what carries decisions and drops the rest (tool output, file dumps):
user messages, Claude's prose, AskUserQuestion questions + answers, plans, rejected tool calls with
the user's reason, and subagent reports. Transcripts are private: the digest is for reading, never
for pasting into a record verbatim.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter

PROJECTS = os.path.expanduser("~/.claude/projects")
MIN_MENTIONS = 5  # lines naming the target branch or PR before a session counts as working on it
BRANCH_RE = re.compile(r'"gitBranch":\s*"([^"]*)"')
META_RE = re.compile(r'"type":\s*"(pr-link|ai-title)"')
TS_RE = re.compile(r'"timestamp":\s*"([^"]{16})')
MSG_RE = re.compile(r'"type":\s*"(user|assistant)"')
REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
PASTE_RE = re.compile(r"(<pasted_content[^>]*>)(.*?)(</pasted_content>)", re.S)
CAPS = {"user": 4000, "claude": 1500, "ask": 1500, "plan": 3000, "rejected": 1200, "report": 3000,
        "agent": 300, "paste": 1500}


def encode(path: str) -> str:
    return re.sub(r"[/.]", "-", os.path.abspath(path))


def worktrees(repo: str) -> list[str]:
    try:
        out = subprocess.run(["git", "-C", repo, "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, timeout=30).stdout
        paths = [l[9:] for l in out.splitlines() if l.startswith("worktree ")]
    except (OSError, subprocess.SubprocessError):
        paths = []
    return paths or [repo]


def project_dirs(repo: str) -> list[str]:
    """Session folders for the repo, its worktrees, and nested worktree dirs (.claude/worktrees/x)."""
    if not os.path.isdir(PROJECTS):
        return []
    prefixes = {encode(p) for p in worktrees(repo)}
    out = []
    for name in sorted(os.listdir(PROJECTS)):
        if any(name == p or name.startswith(p + "-") for p in prefixes):
            out.append(os.path.join(PROJECTS, name))
    return out


def scan(path: str, needles: tuple[str, ...] = ()) -> dict:
    """Cheap pass over one transcript: branches, PR links, time span, title, and how often the
    target branch / PR URL is mentioned. No full JSON parse of message lines, so gigabyte folders
    stay fast."""
    branches, prs, title, first, last = Counter(), set(), "", "", ""
    mentions = 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if needles and any(n in line for n in needles):
                mentions += 1
            m = BRANCH_RE.search(line)
            if m and m.group(1):
                branches[m.group(1)] += 1
            if META_RE.search(line):
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("type") == "pr-link" and rec.get("prNumber"):
                    prs.add(int(rec["prNumber"]))
                elif rec.get("type") == "ai-title":
                    title = rec.get("aiTitle") or title
            ts = TS_RE.search(line)
            if ts:
                first = first or ts.group(1)
                last = ts.group(1)
    return {"id": os.path.basename(path)[:-6], "path": path, "branches": branches, "prs": prs,
            "title": title, "first": first, "last": last, "size": os.path.getsize(path),
            "mentions": mentions}


def all_sessions(repo: str, needles: tuple[str, ...] = ()) -> list[dict]:
    out = []
    for d in project_dirs(repo):
        for name in os.listdir(d):
            if name.endswith(".jsonl"):
                out.append(scan(os.path.join(d, name), needles))
    return sorted(out, key=lambda s: s["first"])


def cap(text: str, n: int) -> str:
    text = text.strip()
    return text if len(text) <= n else text[:n].rstrip() + f" […+{len(text) - n} chars]"


def clean_user(text: str) -> str:
    text = REMINDER_RE.sub("", text)
    text = PASTE_RE.sub(lambda m: f"{m.group(1)}{cap(m.group(2), CAPS['paste'])}{m.group(3)}", text)
    return text.strip()


def tool_result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict))
    return str(c or "")


def digest(session: dict) -> list[str]:
    out = []
    pending: dict[str, str] = {}  # tool_use_id -> kind, for tools whose result carries a decision
    with open(session["path"], encoding="utf-8", errors="replace") as f:
        for line in f:
            if not MSG_RE.search(line):
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("type") not in ("user", "assistant") or rec.get("isSidechain"):
                continue
            if rec.get("isMeta") and "<agent-message" not in line:
                continue  # meta records are harness chatter, except subagent hand-backs
            ts = (rec.get("timestamp") or "")[5:16].replace("T", " ")
            msg = rec.get("message") or {}
            content = msg.get("content")
            if rec.get("type") == "user":
                if isinstance(content, str):
                    text = clean_user(content)
                    if not text or text.startswith("<local-command") or text.startswith("<command-name>"):
                        continue
                    if "<agent-message" in text or "<task-notification>" in text:
                        if "<task-notification>" in text and ("<result>" not in text or "delivered to you" in text):
                            continue  # completion ping; the report itself arrives as an agent-message
                        text = re.sub(r"^.*?(The report follows:|<agent-message[^>]*>)", "", text, count=1, flags=re.S)
                        text = re.sub(r"</agent-message>.*$", "", text, flags=re.S)
                        out.append(f"[{ts}] SUBAGENT REPORT: {cap(text, CAPS['report'])}")
                    elif rec.get("isCompactSummary"):
                        out.append(f"[{ts}] (context compacted; summary) {cap(text, CAPS['report'])}")
                    else:
                        out.append(f"[{ts}] USER: {cap(text, CAPS['user'])}")
                    continue
                for block in content or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text":
                        text = clean_user(block.get("text", ""))
                        if text:
                            out.append(f"[{ts}] USER: {cap(text, CAPS['user'])}")
                    elif block.get("type") == "tool_result":
                        text = tool_result_text(block)
                        kind = pending.pop(block.get("tool_use_id"), None)
                        if text.startswith("The user doesn't want to proceed"):
                            reason = text.split("the user said:", 1)[-1] if "the user said:" in text else ""
                            out.append(f"[{ts}] USER REJECTED {kind or 'a tool call'}: "
                                       f"{cap(reason, CAPS['rejected']) or '(no reason given)'}")
                        elif kind == "AskUserQuestion":
                            out.append(f"[{ts}] USER ANSWERED: {cap(text, CAPS['ask'])}")
                        elif kind == "ExitPlanMode":
                            out.append(f"[{ts}] PLAN RESULT: {cap(text, 400)}")
            else:
                for block in content or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text" and block.get("text", "").strip():
                        out.append(f"[{ts}] CLAUDE: {cap(block['text'], CAPS['claude'])}")
                    elif block.get("type") == "tool_use":
                        name, inp = block.get("name"), block.get("input") or {}
                        if name == "AskUserQuestion":
                            pending[block.get("id")] = name
                            qs = []
                            for q in inp.get("questions") or []:
                                opts = " | ".join(o.get("label", "") for o in q.get("options") or [])
                                qs.append(f"{q.get('question', '')} [{opts}]")
                            out.append(f"[{ts}] CLAUDE ASKED: {cap(' / '.join(qs), CAPS['ask'])}")
                        elif name == "ExitPlanMode":
                            pending[block.get("id")] = name
                            out.append(f"[{ts}] PLAN: {cap(str(inp.get('plan', '')), CAPS['plan'])}")
                        elif name == "Skill" and inp.get("args"):
                            out.append(f"[{ts}] SKILL /{inp.get('skill', '')}: {cap(str(inp['args']), CAPS['user'])}")
                        elif name in ("Agent", "Task"):
                            out.append(f"[{ts}] DELEGATED: {inp.get('description', '')} — "
                                       f"{cap(str(inp.get('prompt', '')), CAPS['agent'])}")
                        elif name in ("Edit", "Write", "Bash", "NotebookEdit", "Workflow"):
                            pending[block.get("id")] = name  # only to catch a rejection
    return out


BASE_BRANCHES = {"main", "master", "dev", "develop", "staging", "release"}


def pr_head_branch(repo: str, pr: int) -> str | None:
    try:
        r = subprocess.run(["gh", "pr", "view", str(pr), "--json", "headRefName", "-q", ".headRefName"],
                           cwd=repo, capture_output=True, text=True, timeout=20)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def pick(sessions: list[dict], branch: str | None, pr: int | None, ids: list[str]) -> list[dict]:
    """Rank sessions by how strongly they point at the target, strongest first:
    1. named with --session;
    2. carries a pr-link to the PR (a triage session linking many PRs ranks lower);
    3. its messages ran on the target branch (by share of lines);
    4. mentions the branch or PR URL at least MIN_MENTIONS times (worked on it from another checkout).
    """
    ranked = []
    for s in sessions:
        lines = sum(s["branches"].values()) or 1
        on_branch = s["branches"].get(branch, 0) if branch and branch not in BASE_BRANCHES else 0
        if any(i and s["id"].startswith(i) for i in ids):
            score, why = 1000, "named"
        elif pr is not None and pr in s["prs"]:
            triage = len(s["prs"]) > 3
            score = 300 if triage else 900
            why = f"pr-link #{pr}" + (f" (links {len(s['prs'])} PRs: likely triage)" if triage else "")
        elif on_branch:
            share = on_branch / lines
            score, why = 500 + int(300 * share), f"on branch {branch} ({share:.0%} of messages)"
        elif s["mentions"] >= MIN_MENTIONS:
            score, why = 100 + min(s["mentions"], 199), f"mentions target {s['mentions']}×"
        else:
            continue
        s["score"], s["matched_by"] = score, why
        ranked.append(s)
    return sorted(ranked, key=lambda s: -s["score"])


def current_branch(repo: str) -> str | None:
    try:
        b = subprocess.run(["git", "-C", repo, "branch", "--show-current"],
                           capture_output=True, text=True, timeout=10).stdout.strip()
        return b or None
    except (OSError, subprocess.SubprocessError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--branch")
    ap.add_argument("--pr", type=int)
    ap.add_argument("--session", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--max-chars", type=int, default=200_000)
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    branch = args.branch
    if not (args.list or branch or args.pr is not None or args.session):
        branch = current_branch(repo)
    if args.pr is not None and not branch:
        branch = pr_head_branch(repo, args.pr)  # None when gh can't see the repo; mentions still work
    needles = tuple(n for n in (branch if branch not in BASE_BRANCHES else None,
                                f"/pull/{args.pr}" if args.pr is not None else None) if n)
    sessions = all_sessions(repo, needles)
    out = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout

    if args.list:
        print(f"{len(sessions)} sessions in {len(project_dirs(repo))} folders", file=out)
        for s in sessions:
            br = ",".join(b for b, _ in s["branches"].most_common(2)) or "-"
            prs = ",".join(f"#{p}" for p in sorted(s["prs"])) or "-"
            print(f"{s['first'][:10]}  {s['id'][:8]}  {s['size'] / 1e6:6.1f}MB  {br:<32}  {prs:<12}  {s['title']}",
                  file=out)
        return 0

    chosen = pick(sessions, branch, args.pr, args.session)
    if not chosen:
        target = f"PR #{args.pr}" if args.pr is not None else f"branch {branch}" if branch else "the given ids"
        print(f"no sessions found for {target} (searched {len(sessions)} sessions; try --list)", file=sys.stderr)
        return 1

    print(f"# Decision trail: {('PR #' + str(args.pr)) if args.pr is not None else ''} "
          f"{('branch ' + branch) if branch else ''}".rstrip(), file=out)
    print(f"\n{len(chosen)} sessions, strongest match first:\n", file=out)
    for s in chosen:
        print(f"- {s['id'][:8]} {s['first'][:10]} {s['size'] / 1e6:.1f}MB — {s['title'] or 'untitled'} "
              f"— {s['matched_by']}", file=out)
    total = 0
    for s in chosen:
        lines = digest(s)
        br = ", ".join(b for b, _ in s["branches"].most_common(3)) or "-"
        head = (f"\n## Session {s['id']} — {s['title'] or 'untitled'}\n"
                f"{s['first'][:10]} → {s['last'][:10]} · branch {br} · "
                f"PRs {', '.join('#' + str(p) for p in sorted(s['prs'])) or '-'} · "
                f"{os.path.basename(os.path.dirname(s['path']))} · {s['matched_by']}\n")
        print(head, file=out)
        total += len(head)
        for l in lines:
            if total + len(l) > args.max_chars:
                print(f"\n[digest cut at {args.max_chars} chars; narrow with --session or raise --max-chars]",
                      file=out)
                return 0
            print(l, file=out)
            total += len(l) + 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

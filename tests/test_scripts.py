"""Run: python3 -m unittest discover -s tests"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

SCRIPTS = os.path.join(os.path.dirname(__file__), "..", "skills", "adr", "scripts")
sys.path.insert(0, os.path.abspath(SCRIPTS))
import adr_check  # noqa: E402
import adr_note  # noqa: E402
import adrlib  # noqa: E402
import sessions  # noqa: E402

RECORD = """---
status: decision
applies_to:
  - {applies}
adr: {{number: {n}, decided: 2026-10-01, state: {state}, superseded_by: {sb}, decided_by: owner}}
---
# {n}. {title}

Accepted.

**Context** — c.

**Decision** — d.

**Consequences**
- x

**Source** — PR #1.
"""


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class Repo:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        write(os.path.join(self.root, "app/billing/products.py"), "WEEK = 1\n")
        write(os.path.join(self.root, ".github/workflows/ci.yml"), "on: push\n")
        write(os.path.join(self.root, "app/other.py"), "x = 1\n")
        self.adr = os.path.join(self.root, "docs/adr")
        self.record(1, "Reading packs first; no weekly plan", "app/billing/products.py")
        self.record(2, "CI runs one script", ".github/workflows/*.yml")
        self.record(3, "Old pricing", "app/billing/", state="superseded", sb="1")
        write(os.path.join(self.adr, "README.md"),
              "".join(f"| [{n}](000{n}-r{n}.md) |\n" for n in (1, 2, 3)))

    def record(self, n, title, applies, state="accepted", sb="null"):
        write(os.path.join(self.adr, f"000{n}-r{n}.md"),
              RECORD.format(n=n, title=title, applies=applies, state=state, sb=sb))


class TestLib(unittest.TestCase):
    def test_path_matches(self):
        m = adrlib.path_matches
        self.assertTrue(m("a/b.py", "a/b.py"))
        self.assertTrue(m("a/b/c.py", "a/b"))
        self.assertTrue(m("a/b/c.py", "a/b/"))
        self.assertTrue(m(".github/workflows/ci.yml", ".github/workflows/*.yml"))
        self.assertTrue(m(".env.example", ".env.example"))
        self.assertTrue(m("a/x/y/z.py", "a/**/*.py"))
        self.assertTrue(m("a/z.py", "a/**/*.py"))
        self.assertFalse(m("a/bc.py", "a/b"))
        self.assertFalse(m("a/x/y.py", "a/*.py"))

    def test_frontmatter_flow_and_block(self):
        fm, _, ok = adrlib.parse_frontmatter(
            "---\nowner: \"@me\"\napplies_to:\n  - a.py\n  - b/  # dir\nadr: {number: 5, state: accepted}\n---\n# 5. T\n")
        self.assertTrue(ok)
        self.assertEqual(fm["applies_to"], ["a.py", "b/"])
        self.assertEqual(fm["adr"]["number"], "5")
        self.assertEqual(fm["owner"], "@me")


class TestHook(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.tmp.cleanup()

    def run_hook(self, path, session="s-" + str(os.getpid())):
        event = {"session_id": session, "tool_name": "Read", "tool_input": {"file_path": path}}
        sys.stdin = io.StringIO(json.dumps(event))
        buf = io.StringIO()
        with redirect_stdout(buf):
            adr_note.main()
        sys.stdin = sys.__stdin__
        return buf.getvalue()

    def test_match_once_per_session(self):
        f = os.path.join(self.repo.root, "app/billing/products.py")
        session = f"t-{os.getpid()}-{id(self)}"
        out = json.loads(self.run_hook(f, session))
        note = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        self.assertIn("ADR 0001", note)
        self.assertNotIn("ADR 0003", note)  # superseded records stay quiet
        self.assertEqual(self.run_hook(f, session), "")

    def test_labels_and_order(self):
        self.repo.record(5, "Agent picked this", "app/billing/", state="accepted")
        p = os.path.join(self.repo.adr, "0005-r5.md")
        with open(p) as f:
            text = f.read().replace("decided_by: owner", "decided_by: agent")
        with open(p, "w") as f:
            f.write(text)
        note = adr_note.build_note(os.path.join(self.repo.root, "app/billing/products.py"))
        self.assertLess(note.index("ADR 0001"), note.index("ADR 0005"))  # exact file before directory
        self.assertIn("ADR 0005 (accepted, 2026-10-01, agent default, not reviewed by the owner)", note)
        self.assertIn("they are not rules", note)
        self.assertIn("owner's call", note)

    def test_glob_and_silence(self):
        self.assertIn("ADR 0002", adr_note.build_note(os.path.join(self.repo.root, ".github/workflows/ci.yml")))
        self.assertIsNone(adr_note.build_note(os.path.join(self.repo.root, "app/other.py")))
        self.assertIsNone(adr_note.build_note(os.path.join(self.repo.adr, "0001-r1.md")))

    def test_no_adr_folder(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            write(os.path.join(d, "x.py"), "")
            self.assertIsNone(adr_note.build_note(os.path.join(d, "x.py")))

    def test_garbage_input_is_silent(self):
        sys.stdin = io.StringIO("not json")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(adr_note.main(), 0)
        sys.stdin = sys.__stdin__
        self.assertEqual(buf.getvalue(), "")


class TestCheck(unittest.TestCase):
    def test_clean_then_broken(self):
        repo = Repo()
        try:
            errors, _, _ = adr_check.check(repo.root, drift=False)
            self.assertEqual(errors, [])
            repo.record(4, "Gone", "app/deleted.py")
            errors, _, _ = adr_check.check(repo.root, drift=False)
            self.assertTrue(any("matches no file" in e for e in errors))
            self.assertTrue(any("no row for 0004-r4.md" in e for e in errors))
        finally:
            repo.tmp.cleanup()

    def test_drift_counts_from_when_the_record_was_written(self):
        repo = Repo()
        git = ["git", "-C", repo.root, "-c", "user.name=t", "-c", "user.email=t@t"]

        def commit(msg):
            subprocess.run(git + ["add", "-A"], check=True)
            subprocess.run(git + ["commit", "-qm", msg], check=True)

        try:
            # Records decided 2026-10-01 but written today (a backfill): code committed before them is not drift.
            commit("code and records")
            _, _, info = adr_check.check(repo.root, drift=True)
            self.assertEqual(info, [])
            write(os.path.join(repo.root, "app/billing/products.py"), "WEEK = 2\n")
            commit("change pricing")
            _, _, info = adr_check.check(repo.root, drift=True)
            self.assertEqual(len(info), 1)
            self.assertIn("ADR 0001: 1 commit touch", info[0])
            # Re-writing the record (re-read and confirmed) resets the baseline.
            with open(os.path.join(repo.adr, "0001-r1.md"), "a") as f:
                f.write("\nRe-read.\n")
            commit("confirm ADR 1")
            _, _, info = adr_check.check(repo.root, drift=True)
            self.assertEqual(info, [])
        finally:
            repo.tmp.cleanup()


class TestSessions(unittest.TestCase):
    def test_digest_and_pick(self):
        repo = Repo()
        projects = tempfile.TemporaryDirectory()
        try:
            folder = os.path.join(projects.name, sessions.encode(repo.root))
            os.makedirs(folder)
            ask_id = "toolu_1"
            lines = [
                {"type": "ai-title", "aiTitle": "Pricing"},
                {"type": "pr-link", "prNumber": 42},
                {"type": "user", "gitBranch": "feat/packs", "timestamp": "2026-10-01T10:00:00Z",
                 "message": {"role": "user", "content": "drop the weekly plan<system-reminder>x</system-reminder>"}},
                {"type": "assistant", "gitBranch": "feat/packs", "timestamp": "2026-10-01T10:01:00Z",
                 "message": {"content": [
                     {"type": "text", "text": "Weekly at 222 undercuts the 10-pack."},
                     {"type": "tool_use", "id": ask_id, "name": "AskUserQuestion",
                      "input": {"questions": [{"question": "Keep legacy renewals?",
                                               "options": [{"label": "Yes"}, {"label": "No"}]}]}},
                     {"type": "tool_use", "id": "toolu_2", "name": "Edit", "input": {}}]}},
                {"type": "user", "gitBranch": "feat/packs", "timestamp": "2026-10-01T10:02:00Z",
                 "message": {"content": [
                     {"type": "tool_result", "tool_use_id": ask_id, "content": "User answered: Yes"},
                     {"type": "tool_result", "tool_use_id": "toolu_2",
                      "content": "The user doesn't want to proceed with this tool use. ... the user said:\nnot in this file"}]}},
                {"type": "user", "isSidechain": True, "gitBranch": "feat/packs",
                 "message": {"content": "subagent chatter"}},
            ]
            with open(os.path.join(folder, "abc123.jsonl"), "w") as f:
                for rec in lines:
                    f.write(json.dumps(rec) + "\n")
            sessions.PROJECTS = projects.name
            found = sessions.all_sessions(repo.root)
            self.assertEqual(len(found), 1)
            self.assertEqual(sessions.pick(found, None, 42, [])[0]["matched_by"], "pr-link #42")
            self.assertEqual(len(sessions.pick(found, "feat/packs", None, [])), 1)
            self.assertEqual(sessions.pick(found, "dev", None, []), [])
            text = "\n".join(sessions.digest(found[0]))
            self.assertIn("USER: drop the weekly plan", text)
            self.assertNotIn("system-reminder", text)
            self.assertIn("CLAUDE ASKED: Keep legacy renewals? [Yes | No]", text)
            self.assertIn("USER ANSWERED: User answered: Yes", text)
            self.assertIn("USER REJECTED Edit:", text)
            self.assertIn("not in this file", text)
            self.assertNotIn("subagent chatter", text)
        finally:
            repo.tmp.cleanup()
            projects.cleanup()


if __name__ == "__main__":
    unittest.main()

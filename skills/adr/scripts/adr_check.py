#!/usr/bin/env python3
"""Check a repo's ADR folder: names, front-matter, applies_to paths, sections, index, links.

    python3 adr_check.py [--root REPO] [--drift] [--quiet]

Exit 1 on errors, 0 otherwise (warnings don't fail). --drift also lists records whose
applies_to files have commits since the record was last written or verified, to re-read and confirm.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adrlib  # noqa: E402

SECTIONS = ("Context", "Decision", "Consequences", "Source")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LINK = re.compile(r"\]\(([^)\s]+)\)")
NON_RECORD = {"readme.md", "index.md", "template.md", "0000-template.md"}


def tracked_files(root: str) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", root, "ls-files", "-co", "--exclude-standard"],
            capture_output=True, text=True, check=True, timeout=60,
        ).stdout
        return [p for p in out.splitlines() if p]
    except (OSError, subprocess.SubprocessError):
        files = []
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules", ".venv", "dist", "build")]
            files += [os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/") for n in names]
        return files


def has_section(body: str, name: str) -> bool:
    return bool(re.search(rf"^(#+\s*{name}\b|\*\*{name}\*\*)", body, re.M | re.I))


def check(root: str, drift: bool) -> tuple[list[str], list[str], list[str]]:
    errors, warnings, info = [], [], []
    adr_dir = adrlib.find_adr_dir(root)
    if not adr_dir:
        return [f"no ADR folder found (looked in: {', '.join(adrlib.CANDIDATE_DIRS)})"], [], []
    rel_dir = os.path.relpath(adr_dir, root)
    files = tracked_files(root)
    fileset = set(files)

    for name in sorted(os.listdir(adr_dir)):
        if name.endswith(".md") and not adrlib.ADR_NAME.match(name) and name.lower() not in NON_RECORD:
            warnings.append(f"{rel_dir}/{name}: not named NNNN-kebab-slug.md, so it is not read as a record")

    adrs = adrlib.load_adrs(adr_dir)
    numbers: dict[int, str] = {}
    for a in adrs:
        name = os.path.basename(a.path)
        where = f"{rel_dir}/{name}"
        file_num = int(adrlib.ADR_NAME.match(name).group(1))
        if file_num in numbers:
            errors.append(f"{where}: number {file_num} is also used by {numbers[file_num]}")
        numbers[file_num] = name
        if not a.has_frontmatter:
            errors.append(f"{where}: no front-matter")
            continue
        if a.number is not None and a.number != file_num:
            errors.append(f"{where}: adr.number {a.number} differs from the file name ({file_num})")
        if a.state not in adrlib.STATES:
            errors.append(f"{where}: state '{a.state}' is not one of {sorted(adrlib.STATES)}")
        if not DATE.match(a.decided or ""):
            errors.append(f"{where}: decided '{a.decided}' is not YYYY-MM-DD")
        if a.state == "superseded" and not a.superseded_by:
            errors.append(f"{where}: superseded without superseded_by")
        if not a.title:
            errors.append(f"{where}: no '# N. Title' heading")
        # A proposed record has no ruling yet, so only its context and source are required.
        required = ("Context", "Source") if a.state == "proposed" else SECTIONS
        for s in required:
            if not has_section(a.body, s):
                errors.append(f"{where}: missing section {s}")
        if not a.applies_to:
            warnings.append(f"{where}: applies_to is empty, so the hook can't point at it")
        for p in a.applies_to:
            if not any(adrlib.path_matches(f, p) for f in fileset):
                errors.append(f"{where}: applies_to '{p}' matches no file")
        if not a.decided_by:
            warnings.append(f"{where}: no decided_by (owner | agent | owner-corrected)")
        for target in LINK.findall(a.body):
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            path = target.split("#", 1)[0]
            if path and not os.path.exists(os.path.normpath(os.path.join(adr_dir, path))):
                errors.append(f"{where}: broken link {target}")

    for a in adrs:
        sb = str(a.superseded_by or "")
        if sb and sb.isdigit() and int(sb) not in numbers:
            errors.append(f"{rel_dir}/{os.path.basename(a.path)}: superseded_by {sb} does not exist")

    index = next((os.path.join(adr_dir, n) for n in ("README.md", "index.md")
                  if os.path.exists(os.path.join(adr_dir, n))), None)
    if not index:
        warnings.append(f"{rel_dir}/: no README.md index")
    else:
        with open(index, encoding="utf-8") as f:
            text = f.read()
        linked = set(re.findall(r"\(\.?/?(\d{3,5}-[a-z0-9-]+\.md)\)", text))
        for name in numbers.values():
            if name not in linked:
                errors.append(f"{rel_dir}/{os.path.basename(index)}: no row for {name}")
        for name in sorted(linked - set(numbers.values())):
            errors.append(f"{rel_dir}/{os.path.basename(index)}: links {name}, which does not exist")

    if drift:
        for a in adrs:
            paths = [p for p in a.applies_to if not any(c in p for c in "*?[")]
            if not paths or a.state in ("superseded", "deprecated", "rejected"):
                continue
            # Baseline: the last commit that wrote the record (a record is checked against the code when
            # written), narrowed by last_verified / decided when those are later. An uncommitted record
            # has no drift yet.
            base = _git(root, "log", "-1", "--format=%H|%cs", "--", os.path.relpath(a.path, root))
            if not base:
                continue
            commit, written = base.split("|", 1)
            since = max([str(d) for d in (a.decided, a.last_verified) if DATE.match(str(d))] + [written])
            out = _git(root, "log", f"{commit}..HEAD", f"--since={since}", "--format=%h", "--", *paths)
            if out:
                n = len(out.split())
                info.append(f"ADR {a.number:04d}: {n} commit{'s' if n > 1 else ''} touch its files since "
                            f"{since} — re-read it against the code ({os.path.basename(a.path)})")
    return errors, warnings, info


def _git(root: str, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                              timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="any path inside the repo (default: cwd)")
    ap.add_argument("--drift", action="store_true", help="list records whose files changed since the record was written or verified")
    ap.add_argument("--quiet", action="store_true", help="print errors only")
    args = ap.parse_args()
    root = adrlib.repo_root(args.root)
    if not root:
        print("not inside a git repo", file=sys.stderr)
        return 1
    errors, warnings, info = check(root, args.drift)
    for e in errors:
        print(f"ERROR  {e}")
    if not args.quiet:
        for w in warnings:
            print(f"warn   {w}")
        for i in info:
            print(f"drift  {i}")
        adr_dir = adrlib.find_adr_dir(root)
        n = len(adrlib.load_adrs(adr_dir)) if adr_dir else 0
        print(f"{n} records · {len(errors)} errors · {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

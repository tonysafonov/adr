"""Shared helpers for the adr skill: find the repo and its ADR folder, parse records, match paths.

Standard library only. Kept small and forgiving: the hook imports it on every Read/Edit/Write,
so nothing here may raise on a malformed record or be slow on a large repo.
"""
from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field

# Where ADR folders usually live, checked in order. The first one that holds a numbered record wins.
CANDIDATE_DIRS = (
    "docs/architecture/adr",
    "docs/adr",
    "docs/decisions",
    "docs/architecture/decisions",
    "doc/adr",
    "adr",
    "architecture/adr",
    "decisions",
)

ADR_NAME = re.compile(r"^(\d{3,5})-([a-z0-9][a-z0-9-]*)\.md$")
STATES = {"accepted", "proposed", "superseded", "deprecated", "rejected"}


@dataclass
class Adr:
    path: str                      # absolute
    number: int | None
    title: str
    state: str
    decided: str
    decided_by: str
    superseded_by: str
    last_verified: str = ""
    applies_to: list[str] = field(default_factory=list)
    has_frontmatter: bool = False
    body: str = ""


def repo_root(start: str) -> str | None:
    """Walk up from a file or directory to the first folder holding .git (dir or worktree file)."""
    path = os.path.abspath(start)
    if not os.path.isdir(path):
        path = os.path.dirname(path)
    while True:
        if os.path.exists(os.path.join(path, ".git")):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def find_adr_dir(root: str) -> str | None:
    for rel in CANDIDATE_DIRS:
        d = os.path.join(root, rel)
        if os.path.isdir(d) and any(ADR_NAME.match(n) for n in os.listdir(d)):
            return d
    return None


def default_adr_dir(root: str) -> str:
    """Where a new ADR folder should go when the repo has none yet."""
    if os.path.isdir(os.path.join(root, "docs", "architecture")):
        return os.path.join(root, "docs", "architecture", "adr")
    return os.path.join(root, "docs", "adr")


def _scalar(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        v = v[1:-1]
    return "" if v in ("null", "~") else v


def _flow_map(text: str) -> dict[str, str]:
    """Parse a one-line YAML flow mapping like {number: 5, state: accepted}."""
    inner = text.strip().lstrip("{").rstrip("}")
    out = {}
    for part in inner.split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip()] = _scalar(v)
    return out


def parse_frontmatter(text: str) -> tuple[dict, str, bool]:
    """A YAML subset: scalars, `key:` + `  - item` lists, `key: {a: b}` flow maps, and a nested
    block map one level deep. Enough for ADR front-matter without a YAML dependency."""
    if not text.startswith("---"):
        return {}, text, False
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text, False
    block = text[3:end].strip("\n")
    body = text[end + 4:].lstrip("\n")
    data: dict = {}
    key = None
    for raw in block.splitlines():
        line = raw.split(" #", 1)[0].rstrip() if not raw.lstrip().startswith("#") else ""
        if not line.strip():
            continue
        if line.startswith((" ", "\t")) and key:
            s = line.strip()
            if s.startswith("- "):
                if not isinstance(data.get(key), list):
                    data[key] = []
                data[key].append(_scalar(s[2:]))
            elif ":" in s:
                if not isinstance(data.get(key), dict):
                    data[key] = {}
                k, v = s.split(":", 1)
                data[key][k.strip()] = _scalar(v)
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            v = v.strip()
            if v.startswith("{"):
                data[key] = _flow_map(v)
            elif v.startswith("[") and v.endswith("]"):
                data[key] = [_scalar(x) for x in v[1:-1].split(",") if x.strip()]
            elif v == "":
                data[key] = None
            else:
                data[key] = _scalar(v)
    return data, body, True


def parse_adr(path: str) -> Adr:
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = ""
    fm, body, has_fm = parse_frontmatter(text)
    meta = fm.get("adr") if isinstance(fm.get("adr"), dict) else {}
    m = ADR_NAME.match(os.path.basename(path))
    number = None
    raw_num = meta.get("number") or (m.group(1) if m else "")
    if str(raw_num).isdigit():
        number = int(raw_num)
    title = ""
    for line in body.splitlines():
        if line.startswith("# "):
            title = re.sub(r"^#\s+(\d+\.\s+)?", "", line).strip()
            break
    applies = fm.get("applies_to") or []
    if isinstance(applies, str):
        applies = [applies]
    return Adr(
        path=path,
        number=number,
        title=title,
        state=(meta.get("state") or fm.get("state") or "").lower(),
        decided=meta.get("decided") or fm.get("decided") or "",
        decided_by=meta.get("decided_by") or fm.get("decided_by") or "",
        superseded_by=meta.get("superseded_by") or fm.get("superseded_by") or "",
        last_verified=fm.get("last_verified") or "",
        applies_to=[a for a in applies if a],
        has_frontmatter=has_fm,
        body=body,
    )


def load_adrs(adr_dir: str) -> list[Adr]:
    out = []
    for name in sorted(os.listdir(adr_dir)):
        if ADR_NAME.match(name):
            out.append(parse_adr(os.path.join(adr_dir, name)))
    return out


def _glob_to_regex(pattern: str) -> re.Pattern:
    """fnmatch with `**` crossing directories and `*` staying inside one."""
    i, out = 0, ""
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif c == "*":
            out += "[^/]*"
            i += 1
        elif c == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(c)
            i += 1
    return re.compile(out + r"\Z")


def path_matches(rel: str, pattern: str) -> bool:
    """True when a repo-relative path is covered by an applies_to entry: exact file, a directory
    prefix (with or without a trailing slash), or a glob."""
    rel = rel.strip("/")
    pat = pattern.strip()
    while pat.startswith("./"):
        pat = pat[2:]
    pat = pat.lstrip("/").rstrip("/")
    if not pat:
        return False
    if "[" in pat:
        return fnmatch.fnmatch(rel, pat)  # character classes: fnmatch semantics (`*` crosses `/`)
    if "*" in pat or "?" in pat:
        return bool(_glob_to_regex(pat).match(rel))
    return rel == pat or rel.startswith(pat + "/")

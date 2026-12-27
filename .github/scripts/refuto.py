#!/usr/bin/env python3
"""The two halves of refuto.yml that are not shell: which theorems to test, and the comment.

Usage:
  refuto.py targets --base SHA [--package DIR]
      Prints JSON {"targets": [...], "why": "..."}: the theorems of the package's
      comparator.json whose declaration this branch changes against SHA.
  refuto.py comment --state DIR --targets FILE --run-url URL [--package DIR] [--version V]
                    [--minutes N]
      Prints the PR comment's Markdown from what the run step left in DIR.

A theorem is a target when its declaration (statement or proof) changed, or it
is new to comparator.json. A change to anything else Lean reads -- a definition,
an import, a namespace, lakefile, lake-manifest.json or lean-toolchain -- can
change what every statement means, so it makes every listed theorem a target.
Comments, docstrings and blank lines are ignored. Declarations are found by
text: a top-level command starts at column 0, and its body is everything up to
the next one.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

MARK = "<!-- refuto-report {} -->"  # one comment per package
SETTINGS = {"lakefile.toml", "lakefile.lean", "lake-manifest.json", "lean-toolchain"}
THEOREM = re.compile(r"^(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|nonrec|noncomputable)\s+)*"
                     r"(?:theorem|lemma)\s+([^\s:({\[]+)")
# A string or a quoted '"' is matched whole, so a comment mark inside it is not one.
TOKEN = re.compile(r'''"(?:\\.|[^"\\])*"|'\\?"'|--|(?<!/)/-''', re.DOTALL)
LIMIT = 60000  # a comment holds 65536 characters


def git(*args):
    done = subprocess.run(["git", *args], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def block_comment_end(text, start):
    """Where the block comment opening at `start` ends, nesting counted; None if it never does."""
    depth = 0
    for mark in re.compile(r"/-|-/").finditer(text, start):
        depth += 1 if mark[0] == "/-" else -1
        if not depth:
            return mark.end()
    return None


def uncommented(text):
    """Lean source without its comments and docstrings."""
    out, at = "", 0
    while token := TOKEN.search(text, at):
        if token[0] == "--":
            end = text.find("\n", token.end())
            end = len(text) if end < 0 else end
        else:
            end = block_comment_end(text, token.start()) if token[0] == "/-" else None
        if end is None:  # a string, or a "/-" that opens no comment
            out, at = out + text[at:token.end()], token.end()
            continue
        out, at = out + text[at:token.start()], end
        if token[0] == "/-" and out and not out[-1].isspace():
            out += " "  # a block comment separates tokens: `a/- c -/b` is not `ab`
        if not out or out[-1].isspace():  # what follows a comment at column 0 is still at column 0
            at = re.compile(r"[ \t]*").match(text, at).end()
    return out + text[at:]


def blocks(text):
    """(theorem name -> declaration text, every other line) of one Lean file."""
    theorems, other, current = {}, [], None
    for line in uncommented(text or "").splitlines():
        if not line.strip():
            continue
        if line[:1].strip():  # column 0: a new top-level command
            found = THEOREM.match(line)
            current = found.group(1).rstrip(".") if found else None  # `u.{v}`
            if current:
                theorems.setdefault(current, "")  # A.foo and B.foo share a key
        if current:
            theorems[current] += line.rstrip() + "\n"
        else:
            other.append(line.rstrip())
    return theorems, other


def named(short, names):
    return {n for n in names if n == short or n.endswith("." + short)}


def targets(base, package):
    package = Path(package.strip("/") or ".").as_posix()  # git prints no "./"
    prefix = "" if package == "." else package + "/"
    comparator = Path(package) / "comparator.json"
    if not comparator.exists():
        return [], f"no {comparator}, so no theorem is listed for Refuto"
    names = json.loads(comparator.read_text())["theorem_names"]
    old = git("show", f"{base}:{prefix}comparator.json")
    old_names = set(json.loads(old)["theorem_names"]) if old else set()
    changed = [p for p in (git("diff", "--name-only", "-z", base, "HEAD", "--", package) or "").split("\0") if p]
    local = [p[len(prefix):] for p in changed]
    if settings := sorted(p for p in local if p in SETTINGS):
        return names, f"{', '.join(settings)} changed, so every listed theorem"
    picked, why = set(n for n in names if n not in old_names), []
    if picked:
        why.append("new to comparator.json")
    for path in (p for p in changed if p.endswith(".lean")):
        before, before_other = blocks(git("show", f"{base}:{path}"))
        after, after_other = blocks(Path(path).read_text() if Path(path).exists() else "")
        if before_other != after_other:
            return names, f"{path} changed outside a theorem, so every listed theorem"
        hit = set()
        for short, text in after.items():
            if before.get(short) != text:
                hit |= named(short, names)
        if hit:
            picked |= hit
            why.append(f"changed in {path}")
    picked = [n for n in names if n in picked]
    if not picked:
        return [], "no listed theorem changed"
    return picked, "; ".join(why)


def read(state, name, default=""):
    path = Path(state) / name
    return path.read_text().strip() if path.exists() else default


HEADLINES = {
    "0": "Nothing refuted.",
    "1": "**Refuted.** Refuto found a certificate against at least one statement below.",
    "2": "**Not checked.** Refuto stopped on invalid input or a worker failure; its output is below.",
    "3": "**Incomplete.** Some planned checks got no verdict.",
}


def comment(state, targets_file, run_url, package, version, minutes):
    picked = json.loads(Path(targets_file).read_text()) if Path(targets_file).exists() else {}
    names, why = picked.get("targets", []), picked.get("why", "")
    stage, code = read(state, "stage", "setup"), read(state, "exit", "")
    seconds = read(state, "seconds", "?")
    where = "" if package == "." else f" in `{package}`"
    out = [MARK.format(package), f"### Refuto: mechanical search on the statements this PR changes{where}", ""]
    if stage == "none":
        out.append(f"Nothing to test: {why}.")
    elif code == "124":
        out.append(f"**Unfinished.** Stopped at its {minutes}-minute limit, during {stage}; "
                   "whatever finished is below.")
    elif stage == "search":
        out.append(HEADLINES.get(code, f"Refuto exited {code}."))
    else:
        out.append(f"**Not checked.** {stage} failed (exit {code or '?'}); its output is below.")
    if names:
        listed = ", ".join(f"`{n}`" for n in names)
        out += ["", f"Targets ({len(names)}, {why}): {listed}"]
    log = read(state, "output")
    if log:
        if len(log) > LIMIT:
            log = "…" + log[-LIMIT:]
        out += ["", "```text", log.replace("```", "'''"), "```"]
    out += ["", f"Refuto {version}, mechanical search only: no model is called. "
            f"This informs and never blocks a merge. {seconds} s. [Run]({run_url})"]
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    t = sub.add_parser("targets")
    t.add_argument("--base", required=True)
    t.add_argument("--package", default=".")
    c = sub.add_parser("comment")
    c.add_argument("--state", required=True)
    c.add_argument("--targets", required=True)
    c.add_argument("--run-url", required=True)
    c.add_argument("--package", default=".")
    c.add_argument("--version", default="?")
    c.add_argument("--minutes", default="5")
    args = parser.parse_args()
    if args.command == "targets":
        names, why = targets(args.base, args.package)
        print(json.dumps({"targets": names, "why": why}))
    else:
        sys.stdout.write(comment(args.state, args.targets, args.run_url, args.package,
                                 args.version, args.minutes))


if __name__ == "__main__":
    main()

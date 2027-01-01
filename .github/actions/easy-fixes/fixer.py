#!/usr/bin/env python3
"""The fixer job's mechanics, one subcommand per step of claude-review.yml's
`fixer` job. The agent and the GitHub calls live in the workflow; everything
that decides which thread is taken and which path may be committed lives here,
where the tests reach it.

  plan    the review threads (GraphQL nodes) -> this head's open, unanswered
          threads from a trusted source, each routed to a lane (below),
          suggestion fences applied to the checkout and
          the agent's line numbers moved past them; a suggestion that
          reads as a rewrite of other lines than its thread's (misplaced)
          is not applied but goes to its lane's agent, its line marked in
          doubt; a body-old/body-new
          fence pair replaced in the pull request's body text; on a head
          the fixer itself committed, a bot's threads too, until the
          fixer's rounds are spent (loop_cap); an open one on an earlier
          head is not taken, and its reply says so; a thread where a trusted
          person has replied last (below), on any head; and the
          pull request's top-level comments that ask for a change (asks,
          below)
  second  after the lanes' agents: each file an agent edited, finishing some
          of its threads and not others, goes back to how the agent found it,
          and the finished threads become the tasks of one more agent pass
  gate    after the agents: every changed tracked path named by a
          taken thread is kept, every other one reverted; a file the agent
          edited while leaving one of its threads unfinished (after the
          second pass, one of that pass's) goes back to how
          the agent found it, suggestion fixes and all; the kept
          files become
          createCommitOnBranch additions
  land    before each try at the commit: the gate's files carried onto the
          head the commit will sit on. A file that head changed since the
          checkout is merged three ways, so its change stays; where the two
          touch the same lines the fix is held back and its threads are
          `raced`
  report  the commit's sha (or why there is none) -> one reply per thread,
          which threads to resolve (the fixed, the rejected and the deferred ones) and the
          roll-up for the job summary
  nits    when the job broke before the plan: this head's open nits as a gate
          result, for report to defer
  github-error  GitHub's own words out of a failed `gh api`'s output, one line
          a reply can carry
  head-line  after the fixer's own push: the pull request's body with its
          one `Head: <sha>` line naming that push
  parses  in CI: exits 1 naming each given file that does not parse, or whose
          embedded scripts do not (parse_problem); plan refuses a suggestion
          by the same check

A thread ends one of five ways, a replied one also `answered` or `quiet`. `fixed`: the change is committed, and the
thread is resolved. `rejected`: the agent is sure the finding is moot or
invalid, gives its reason, made no edit to the file, and saw the file as the
head has it (no suggestion applied to it in this run); the reply says
rejected and why, and the thread is resolved, so the rejection is on the
record like a fix. A body edit whose new text the body already has, and whose
old text it no longer has, is moot the same way; so is a fix the branch turns
out to hold already when it is about to be committed. `raced`: the fix was made but
the branch moved under it on every try, or moved on the same lines; the reply
says so and carries RETRY_MARK, which leaves the thread to the next fixer run
on any later head, MAX_RACES times before it is `left`. `left` and `not-taken`: a reply says why, and the
thread stays open. `owner`: no reply, and the thread stays open; its
[decide] tag already says whose it is.

A review's `[nit]` (see is_nit) never ends `left`, `not-taken` or `raced`: report
makes each of those `deferred`, a reply opening `Deferred:` with the reason, and
the thread is resolved. What was deferred is collected later from those threads.

A trusted source is a person the repository names (author association
OWNER, MEMBER or COLLABORATOR) who can write to it (the API's permission,
read by the workflow), or a review bot in TRUSTED_BOTS or the caller's list; every other thread is passed over in silence, since anyone
can comment on a public pull request and the fixer edits on the text. A thread is replied when its last comment from a trusted source (or the
fixer) is a trusted person's, unsigned (it does not open with 🤖) and not the thread's first:
that reply is the instruction, so it is taken on any head, whatever the
thread's tags. Its agent is given the conversation, trusted and the fixer's
own comments only, and no fence is applied by script. A change asked for ends
`fixed`, as any thread does. A question ends `answered`: a reply in words, the
thread left open unless the person's reply says to resolve or close it. A
reply that asks for nothing ends `quiet`: nothing is posted. It is mechanical
or careful by its path, never easy or owner, and neither round cap holds it.

Each
taken thread gets a lane, which picks the model that works it:

  easy        tagged [easy]: a fence the script applies, or the small model
  mechanical  any other finding on code: the mid model
  careful     prose (markdown and text), a [blocker], or any finding on a
              governing document: the large model, told to keep what a rule
              requires as it is and to leave, with why, a fix that would not
              (reviewer, author and fixer settle a governing document's
              wording between them; only a change to what it requires is the
              owner's)
  owner       a [decide], [judgment] or `Judgment (` finding: no fix and no reply

A top-level comment or a review body on the pull request from a person
with write access is an ask on the whole pull request: posted since the head's last commit that
is not the fixer's, and not yet answered (the fixer's reply carries
ASK_MARK; a `raced` one carries ASK_RETRY_MARK, and is taken again whatever
was pushed since). An agent's signed note (it opens with 🤖) and a command to another bot (a
comment opening with `/` or `@`) are not asks. An ask is routed like a
thread, by its tags; on a pull request that touches a governing document,
or only prose, it goes to careful. Its agent may edit any file the pull
request changes, and its one reply goes on the pull request, since a
top-level comment has no thread to reply in or resolve.

All of a file's agent threads go to the highest lane among them, so no two
agents edit one file; with an ask, which may edit every file, all the agent
threads go to one lane. The mechanical and careful lanes stop at a round cap
counted from the fixer's own commits on the pull request. On a head that is
the fixer's own commit, a bot's thread in any lane stops at the same number
of rounds, [easy] ones counted; its reply says so.

When the branch conflicts with its base, the job merges the base in first and
these decide whether a small model may resolve what git left:

  conflicts  after `git merge`: the conflicted files, or the rule that sends
             the conflict to the author instead (see conflict_problem)
  resolved   after the model: whether every conflict is gone and nothing else
             changed, and the model's note per file
  merge-tree the merged commit as the Git Data API's tree entries
  merge-comment  the one signed PR comment on how the conflict went

No path is off limits by its name: a hook, a workflow or a config file is
fixed like any other. A path is refused only when it is unsafe to edit (see
path_problem). A push touching .github/workflows/ needs the agent App to hold
the `workflows` permission; without it GitHub rejects the commit and the
roll-up says so.
"""
import argparse
import base64
import difflib
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

EASY = re.compile(r"^\s*(?:🤖\s*)?\[(?:nit|should)\]\s*\[easy\]")
FENCE = re.compile(r"^```suggestion[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.S | re.M)
# A fix to the pull request's body: the reviewer gives the exact text there
# now and the text to put in its place. No model writes the body.
BODY_FENCE = re.compile(r"^```body-(old|new)[ \t]*\r?\n(.*?)^```[ \t]*\r?$", re.S | re.M)
# Review bots whose threads are taken, by GraphQL login (no `[bot]`): the
# ones that post review threads on these repositories today, the review, the
# agent App's sessions and code scanning. A caller adds its own with
# `--trusted-bots`.
TRUSTED_BOTS = {"claude", "mark-brannan-agent", "github-advanced-security"}
TRUSTED_PEOPLE = {"OWNER", "MEMBER", "COLLABORATOR"}
# A person is trusted only with write access: in an organisation a member or
# collaborator may be read-only. The workflow reads each one's permission
# from the API (`collaborators/<login>/permission`) and passes the writers in.
WRITE_ROLES = {"admin", "maintain", "write"}
# The owner's call: `[decide]`, critical-review's `[judgment]` tag, or the
# `Judgment (<which>):` opening claude-review.yml's brief asks for, each only
# where a finding opens, so one quoting them is still fixed.
DECIDE = re.compile(r"^(?:🤖|\s|\*)*(?:\[\w+\][\s*]*)*(?:\[(?:decide|judgment)\]|judgment\s*\()", re.I)
# The tags a finding opens with, past its 🤖 and any bold.
TAGS = re.compile(r"^(?:🤖|\s|\*)*((?:\[\w+\][\s*]*)+)")
BLOCKER = re.compile(r"^\s*(?:🤖\s*)?\[blocker\]")
# The governing-document class: claude-review.yml's design_path and the
# claude repo's DESIGN in bin/nit-sweep, as fnmatch globs (`*` crosses `/`).
GOVERNING = ("CLAUDE.md", "*/CLAUDE.md", "AGENTS.md", ".claude/rules/*", ".claude/docs/*",
             "rules/*", "docs/decisions.md", "docs/references.md", "docs/adr/*", "*.adr.md",
             "docs/curia/*", "skills/curia/*", "skills/agora/*", ".claude/skills/curia/*",
             ".claude/skills/agora/*", "hooks/*-requirements.md")
PROSE = (".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc")
LANES = ("easy", "mechanical", "careful")
# Every fixer commit carries this trailer. On a head that does, a bot's word
# counts only until loop_cap: past it, fixer and reviewer could go on for ever.
TRAILER = "Claude-Fixer-Run:"
# Beside it on a fix carried onto a push that landed while the fixer worked:
# that push's own findings come on this head, so loop_cap does not hold there.
CARRIED_TRAILER = "Claude-Fixer-Carried-Onto:"
# A fix commit's lanes; round_cap counts the commits whose lanes go past easy,
# loop_cap every one.
LANES_TRAILER = "Claude-Fixer-Lanes:"
# The fixer's reply to an ask carries this, so a later run does not take the
# ask again. Only the workflow token's replies count: anyone can comment.
ASK_MARK = "<!-- claude-fixer-ask {} -->"
ASK_ANSWERED = re.compile(r"<!-- claude-fixer-ask (r?\d+) -->")
ASK_REPLIER = "github-actions[bot]"
NOT_AN_ASK = re.compile(r"^\s*[/@]")
# In the fixer's reply to a thread or an ask whose fix lost to a moving
# branch: not an answer, so a later run takes it again, at most MAX_RACES
# times. Counted only in the workflow token's replies.
RETRY_MARK = "<!-- claude-fixer-retry -->"
ASK_RETRY_MARK = "<!-- claude-fixer-ask-retry {} -->"
ASK_RACED = re.compile(r"<!-- claude-fixer-ask-retry (r?\d+) -->")
MAX_RACES = 2
# A person's reply must say one of these before an answer may resolve a thread.
SAYS_RESOLVE = re.compile(r"(?<!not )(?<!n't )(?<!n’t )(?<!never )\b(?:resolv|clos(?:e|ed|ing)\b)", re.I)
# A quoted line is an earlier message's words, not the reply's.
QUOTED = re.compile(r"^[ \t]*>.*$", re.M)


def signed(body):
    """An agent's post opens with 🤖; a person's Quote reply only holds one."""
    return (body or "").lstrip().startswith("🤖")


# A thread's path reaches the agent's --allowedTools, so only plain path
# characters pass: a `,`, `(`, `)` or space could forge a tool grant.
SAFE_PATH = re.compile(r"^[A-Za-z0-9._/-]+$")


def path_problem(root, path):
    """Why the fixer will not touch this path, or None. Checked before any
    edit and again at commit: a symlink could carry an edit to wherever it
    points."""
    if not SAFE_PATH.match(path) or path.startswith("/") or ".." in path.split("/"):
        return "its path has characters the fixer does not pass on"
    parts = path.split("/")
    for i in range(1, len(parts) + 1):
        if os.path.islink(os.path.join(root, *parts[:i])):
            return "its path goes through a symlink"
    real_root = os.path.realpath(root)
    real = os.path.realpath(os.path.join(root, path))
    if os.path.commonpath([real_root, real]) != real_root:
        return "its path resolves outside the checkout"
    try:
        staged = git(root, "ls-files", "-s", "--", path).decode()
    except subprocess.CalledProcessError:
        staged = ""
    if staged.startswith("120000 "):
        return "its path is a symlink in git"
    return None


def suggestions(body):
    return [m.group(1) for m in FENCE.finditer(body)]


def body_edit(body):
    """(old, new) from a thread's body-old/body-new fences, None when it has
    neither, or a string saying why the pair cannot be used."""
    found = [(m.group(1), m.group(2).replace("\r\n", "\n").rstrip("\n"))
             for m in BODY_FENCE.finditer(body)]
    if not found:
        return None
    if sorted(k for k, _ in found) != ["new", "old"]:
        return "a body edit needs one body-old fence and one body-new fence"
    pair = dict(found)
    if not pair["old"].strip():
        return "the body-old fence is empty, so there is nothing to find in the body"
    if suggestions(body):
        return "a body edit and a suggestion in one thread"
    return pair["old"], pair["new"]


def whole_lines(text):
    return re.compile(r"(?<![^\n])" + text + r"(?![^\n])")


def rendered(text):
    """A pattern for `text` as whole lines, a backslash allowed before each backtick."""
    return whole_lines(re.escape(text).replace("`", r"\\?`"))


def find_old(body, old, to):
    """Where a body edit's old text is in the body: (pattern, the old text,
    the new text, how many times). When it is not there word for word, two differences are
    allowed for: a backslash the body has before a backtick, which the
    reviewer read rendered; and, where the pair only uses the `Head:` line as
    its anchor, the sha there, which every push moves (the body's is kept)."""
    pat = whole_lines(re.escape(old))
    n = len(pat.findall(body))
    if n:
        return pat, old, to, n
    heads = [HEAD_LINE.findall(x) for x in (old, to, body)]
    if all(len(h) == 1 for h in heads) and heads[0] == heads[1]:
        was, now = heads[0][0], heads[2][0]
        old, to = (HEAD_LINE.sub(lambda m: m.group(0).replace(was, now), x) for x in (old, to))
    pat = rendered(old)
    return pat, old, to, len(pat.findall(body))


def apply_body(threads, text):
    """Replace each `body` thread's old text in the pull request's body, in
    thread order. The old text must be there exactly once, as whole lines
    (part of a longer line does not count; see find_old); otherwise the
    thread is left, or rejected as moot when the body already had the new
    text. `text` None means the body could not be read. Returns the
    new body, or None when nothing changed."""
    new = None if text is None else text.replace("\r\n", "\n")
    before = new
    changed = False
    for t in threads:
        if t.get("status") != "body":
            continue
        old, to = t.pop("old"), t.pop("new")
        if new is None:
            t.update(status="left", why="the pull request's body could not be read")
            continue
        pat, old, to, n = find_old(new, old, to)
        # An addition is written as its anchor line, then that line and more, so
        # the old text is still there once the author has made the edit.
        kept = old != to and whole_lines(re.escape(old)).search(to)
        # A deletion is the reverse, so its new text was always there: with the
        # old text gone, the line may have been dropped or only reworded.
        cut = old != to and whole_lines(re.escape(to)).search(old)
        if (kept or n == 0 and not cut) and to.strip() and len(rendered(to).findall(before)) == 1:
            t.update(status="rejected", why="the pull request's body already has the body-new text"
                     + ("" if kept else ", and no longer the body-old text"))
        elif n != 1:
            t.update(status="left", why="the body-old text is not in the pull request's body as whole lines" if n == 0
                     else f"the body-old text is in the pull request's body {n} times, not once")
        elif old == to:
            t.update(status="left", why="the body already reads as the body-new text")
        else:
            new = pat.sub(lambda _: to, new, count=1)
            changed = True
    return new if changed else None


# The body's `Head: <sha>` line names the branch's last push; a session sets it
# after each of its own pushes, and the fixer after its own.
HEAD_LINE = re.compile(r"^Head:[ \t]*`?([0-9a-f]{7,40})`?[ \t]*\r?$", re.M)


def head_line(text, sha):
    """The body with its one `Head:` line naming `sha`, at the length the line
    had (seven characters at the least), or None when the body has no such
    line, has more than one, or already names `sha`."""
    if not text or not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        return None
    found = list(HEAD_LINE.finditer(text))
    if len(found) != 1 or sha.startswith(found[0].group(1)):
        return None
    m = found[0]
    return text[:m.start(1)] + sha[:len(m.group(1))] + text[m.end(1):]


def source(first, trusted_bots=TRUSTED_BOTS, writers=frozenset()):
    """`person`, `bot`, or None for a comment from no trusted source. A login
    alone is not enough: `claude` is also a User account, and anyone can
    comment on a public PR. A person needs both a trusted association and a
    place in `writers`, the logins the API says can write here."""
    author = first.get("author") or {}
    login = author.get("login") or ""
    if author.get("__typename") == "Bot":
        return "bot" if login.removesuffix("[bot]") in trusted_bots else None
    if (author.get("__typename") == "User" and first.get("authorAssociation") in TRUSTED_PEOPLE
            and login in writers):
        return "person"
    return None


def trusted_bots(extra=""):
    """TRUSTED_BOTS and a caller's own, comma- or space-separated."""
    return TRUSTED_BOTS | {b.removesuffix("[bot]") for b in (extra or "").replace(",", " ").split()}


def governing(path):
    return bool(path) and any(fnmatch.fnmatchcase(path, g) for g in GOVERNING)


def lane(body, path):
    """The lane a finding goes to (see the module's docstring), or `owner`."""
    if EASY.match(body):
        return "easy"
    if DECIDE.search(body):
        return "owner"
    return path_lane(body, path)


def path_lane(body, path):
    """careful or mechanical, for a finding no tag sends elsewhere."""
    if governing(path):
        return "careful"
    if (path or "").lower().endswith(PROSE) or BLOCKER.match(body):
        return "careful"
    return "mechanical"


def is_nit(body, path, who):
    """Whether a finding is a review's nit, which the fixer ends itself, fixed
    or deferred. A second tag that asks for more ([should], [blocker]) or for
    the owner wins over [nit]. A person's own comment is never one; an agent's
    posted from a person's account opens with 🤖."""
    m = TAGS.match(body)
    tags = set(re.findall(r"\w+", m.group(1).lower())) if m else set()
    return ("nit" in tags and not tags & {"should", "blocker", "decide", "judgment"}
            and lane(body, path) != "owner" and (who == "bot" or body.lstrip().startswith("🤖")))


def review_threads(nodes, head, skipped=None, trusted_bots=TRUSTED_BOTS, writers=frozenset(), shas=()):
    """This head's unresolved threads from a trusted source, with no reply yet
    (a reply means someone, or an earlier fixer run, has already answered
    it), each with its lane, and every unresolved thread, on any head, that a
    trusted person has replied to last (`reply`, with its `conversation`; see
    the module's docstring). One on an earlier head comes back `stale`, to be
    told so rather than fixed, unless it is the owner's. One on a later head
    is passed over with no reply, which would keep that head's own run from
    taking it: `shas` is the pull request's commits in order, and when a
    force-push has dropped `head` from them, any other commit may be later. A thread whose only replies are the fixer's
    own RETRY_MARK ones is taken on any head, with the line GitHub now gives
    it (none once its code changed) and how many `races` it has lost.
    `skipped`, when given, collects a (url,
    reason) for each trusted thread that is passed over; an untrusted one is
    passed over unlisted."""
    later = set(shas[shas.index(head) + 1:]) if head in shas else None
    out = []
    for n in nodes:
        comments = (n.get("comments") or {}).get("nodes") or []
        if not comments:
            continue
        first = comments[0]
        who = source(first, trusted_bots, writers)
        total = (n.get("comments") or {}).get("totalCount", len(comments))
        # A reply from a trusted source answers the thread; anyone else's is
        # neither read nor counted, since anyone may reply on a public PR.
        # The fixer's own reply (the workflow token's) answers it too.
        own = [c for c in comments[1:]
               if ((c.get("author") or {}).get("login") or "") == ASK_REPLIER.removesuffix("[bot]")]
        raced = [c for c in own if RETRY_MARK in (c.get("body") or "")]
        said = [c for c in comments[1:]
                if c not in raced and (c in own or source(c, trusted_bots, writers))]
        # A person's unsigned word, last, is unanswered and is the instruction.
        last = said[-1] if said else None
        asked = bool(last and last not in own and source(last, trusted_bots, writers) == "person"
                     and not signed(last.get("body")))
        if who is None and not asked:
            continue
        # An untrusted first comment is not read, tags and fences included.
        body = (first.get("body") or "") if who else ""
        if asked:
            # Only the tries lost since this reply count against it.
            raced = [c for c in raced if comments.index(c) > comments.index(last)]
        repliers = [] if asked else sorted({(c.get("author") or {}).get("login") or "?" for c in said})
        why = None
        oid = (first.get("originalCommit") or {}).get("oid")
        stale = oid != head and not raced and not asked
        if n.get("isResolved"):
            why = "resolved"
        elif repliers:
            why = "replied by " + ", ".join(repliers)
        elif total > len(comments):
            why = "more replies than the fixer reads"
        elif stale and lane(body, n.get("path")) == "owner":
            why = "not this head"
        elif stale and shas and (later is None or oid in later):
            why = "the branch moved on, and a later run takes it"
        if why:
            if skipped is not None:
                skipped.append((first.get("url", ""), why))
            continue
        start, end = (("startLine", "line") if raced or asked else ("originalStartLine", "originalLine"))
        out.append({
            "thread_id": n["id"],
            "comment_id": first["databaseId"],
            "url": first.get("url", ""),
            "path": n.get("path"),
            "start": n.get(start) or n.get(end),
            "end": n.get(end),
            "side": n.get("diffSide") or "RIGHT",
            "body": body,
            "source": "person" if asked else who,
            "lane": path_lane(body, n.get("path")) if asked else lane(body, n.get("path")),
            **({"nit": True} if not asked and is_nit(body, n.get("path"), who) else {}),
            **({"reply": True,
                "may_resolve": bool(SAYS_RESOLVE.search(QUOTED.sub("", last.get("body") or ""))),
                "conversation": [{"from": (c.get("author") or {}).get("login"), "text": c.get("body") or ""}
                                 for c in ([first] if who else []) + said]} if asked else {}),
            **({"races": len(raced)} if raced else {}),
            **({"stale": True} if stale else {}),
        })
    return out


def broken_nits(nodes, head, trusted_bots=TRUSTED_BOTS, writers=frozenset()):
    """This head's open nits as a gate result, for a job that broke before its
    plan. One on another head is left out: with no commit list, it may be on a
    later one, whose own run takes it."""
    return {"threads": [dict(t, status="left", why="the fixer's job failed before it got to this")
                        for t in review_threads(nodes, head, None, trusted_bots, writers)
                        if t.get("nit") and not t.get("stale")],
            "additions": [], "reverted": []}


def when(stamp):
    try:
        return datetime.fromisoformat((stamp or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def since_of(commits):
    """When the pull request's newest commit that is not the fixer's was
    made (its `date`), or None. A comment older than that was written
    against an earlier head; the fixer's own commit does not age one out."""
    for c in reversed(commits):
        if isinstance(c, dict) and not by_fixer(c.get("message")):
            return when(c.get("date"))
    return None


def pr_asks(comments, since, writers, skipped=None):
    """The pull request's top-level comments (REST issue comments) and review
    bodies (id `r<id>`) that ask the fixer for a change, as plan's threads, path None. See the module's
    docstring for which count. `skipped` collects (url, reason) for a
    person's ask that is passed over for its age."""
    answered = {m for c in comments if (c.get("user") or {}).get("login") == ASK_REPLIER
                for m in ASK_ANSWERED.findall(c.get("body") or "")}
    raced = [m for c in comments if (c.get("user") or {}).get("login") == ASK_REPLIER
             for m in ASK_RACED.findall(c.get("body") or "")]
    out = []
    for c in comments:
        user = c.get("user") or {}
        first = {"author": {"login": user.get("login"), "__typename": user.get("type")},
                 "authorAssociation": c.get("author_association")}
        body = c.get("body") or ""
        if (source(first, frozenset(), writers) != "person" or not body.strip() or signed(body)
                or NOT_AN_ASK.match(body) or str(c.get("id")) in answered):
            continue
        made = when(c.get("created_at"))
        races = raced.count(str(c.get("id")))
        if since is not None and (made is None or made < since) and not races:
            if skipped is not None:
                skipped.append((c.get("html_url", ""), "posted before the head's last commit"))
            continue
        out.append({
            "thread_id": f"ask-{c['id']}",
            "comment_id": c["id"],
            "url": c.get("html_url", ""),
            "path": None, "start": None, "end": None, "side": "RIGHT",
            "body": body,
            "source": "person",
            "lane": lane(body, None),
            "ask": True,
            **({"races": races} if races else {}),
        })
    return out


def eol_of(line):
    if line.endswith("\r\n"):
        return "\r\n"
    return "\n" if line.endswith("\n") else ""


class Broken(Exception):
    """Why a text does not parse, in one line."""


# A script fed to node or python on stdin. Only a quoted delimiter: the shell
# rewrites the body of an unquoted one, so its text is not the script's.
HEREDOC = re.compile(r"""(?:^|[\s;|&(])(?P<cmd>node|python3?)\b(?P<args>[^\n|;&<]*)(?<!<)<<(?P<dash>-?)[ \t]*"""
                     r"""(?P<q>['"])(?P<end>\w+)(?P=q)[^\n]*\n(?P<body>.*?)^(?P<tabs>\t*)(?P=end)$""", re.S | re.M)
EXPRESSION = re.compile(r"\$\{\{.*?\}\}", re.S)


def run_checker(cmd, text, suffix):
    """Run a parse-only command on `text` in a temporary file; raise Broken
    with the line that names the error."""
    with tempfile.TemporaryDirectory() as d:
        f = Path(d, "script" + suffix)
        f.write_text(text, encoding="utf-8")
        try:
            got = subprocess.run([*cmd, str(f)], capture_output=True, text=True, errors="replace")
        except OSError as e:
            raise Broken(f"{cmd[0]} is not here to check it") from e
    if got.returncode:
        lines = [ln.strip() for ln in got.stderr.replace(str(f), "script").splitlines() if ln.strip()]
        raise Broken(next((ln for ln in lines if "Error:" in ln), lines[0] if lines else f"{cmd[0]} exited {got.returncode}"))


def check_node(text, suffixes=(".cjs", ".mjs")):
    """Node picks CommonJS or a module by things outside the text, so either will do."""
    for i, suffix in enumerate(suffixes):
        try:
            return run_checker(["node", "--check"], text, suffix)
        except Broken:
            if i == len(suffixes) - 1:
                raise


def check_python(text):
    try:
        compile(text, "script", "exec", dont_inherit=True)
    except (SyntaxError, ValueError) as e:
        raise Broken(f"{e.__class__.__name__}: {e}") from e


def check_shell(text):
    run_checker(["bash", "-n"], text, ".sh")
    for m in HEREDOC.finditer(text):
        body = re.sub(r"^\t+", "", m["body"], flags=re.M) if m["dash"] else m["body"]
        if m["cmd"] == "node":
            check_node(body, (".mjs",) if "--input-type=module" in m["args"] else (".cjs", ".mjs"))
        else:
            check_python(body)


def check_json(text):
    try:
        json.loads(text)
    except ValueError as e:
        raise Broken(f"not JSON: {e}") from e


def check_yaml(text):
    """The YAML itself, a key given twice in one mapping (GitHub refuses the
    file; PyYAML keeps the last), and a workflow's or action's `run:` scripts."""
    try:
        import yaml
    except ImportError as e:
        raise Broken("PyYAML is not here to check it") from e

    class Loader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            seen = set()
            for k, _ in node.value:
                if isinstance(k, yaml.ScalarNode) and k.value != "<<":
                    if k.value in seen:
                        raise Broken(f"line {k.start_mark.line + 1}: the key {k.value} is given twice")
                    seen.add(k.value)
            return super().construct_mapping(node, deep)

    try:
        docs = list(yaml.load_all(text, Loader))
    except (yaml.YAMLError, ValueError) as e:
        raise Broken("not YAML: " + " ".join(str(e).split())) from e
    for doc in docs:
        if isinstance(doc, dict):
            check_steps(doc)


def mapping(value):
    return value if isinstance(value, dict) else {}


def default_shell(doc):
    return mapping(mapping(mapping(doc).get("defaults")).get("run")).get("shell")


def check_steps(doc):
    jobs = [j for j in mapping(doc.get("jobs")).values() if isinstance(j, dict)]
    for job in [*jobs, mapping(doc.get("runs"))]:
        windows = "windows" in str(job.get("runs-on"))
        fallback = default_shell(job) or default_shell(doc) or ("pwsh" if windows else "bash")
        steps = job.get("steps")
        for step in steps if isinstance(steps, list) else []:
            run = mapping(step).get("run")
            if not isinstance(run, str):
                continue
            # An expression is filled in before the shell reads the script.
            script = EXPRESSION.sub("__expression__", run)
            shell = str(step.get("shell") or fallback).split()[0]
            try:
                if shell in ("bash", "sh"):
                    check_shell(script)
                elif shell == "python":
                    check_python(script)
            except Broken as e:
                raise Broken(f"step {step.get('name') or step.get('id') or run.strip().splitlines()[0]}: {e}") from e


CHECKS = {".py": check_python, ".sh": check_shell, ".bash": check_shell, ".js": check_node, ".cjs": check_node,
          ".mjs": lambda text: check_node(text, (".mjs",)), ".json": check_json, ".yml": check_yaml, ".yaml": check_yaml}


def parse_problem(path, text):
    """Why this file's text, or a script embedded in it, does not parse, or
    None. Nothing in it is run; a kind of file not in CHECKS always passes."""
    check = CHECKS.get(os.path.splitext(path)[1].lower())
    try:
        if check:
            check(text)
    except Broken as e:
        return str(e)
    return None


def apply_file(root, path, threads):
    """Apply each thread's single suggestion to one file, bottom-up so earlier
    line numbers stay true; an overlapping or out-of-range one is not taken,
    nor one that stops a file that parsed from parsing.
    Returns what was replaced, (start, end, new line count) each, so the
    agent's line numbers on the same file can be moved to match."""
    p = Path(root) / path
    try:
        text = p.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        for t in threads:
            t.update(status="not-taken", why=f"cannot read {path}: {e.__class__.__name__}")
        return []
    new, done = replace_lines(path, text, threads)
    if done and parse_problem(path, new) and not parse_problem(path, text):
        new, done = replace_lines(path, text, threads, check_each=True)
    if done:
        p.write_bytes(new.encode("utf-8"))
    return done


def replace_lines(path, text, threads, check_each=False):
    """apply_file's edit: the new text and what was replaced, with each
    thread's status set. `check_each` refuses each suggestion after which the
    text no longer parses."""
    lines = text.splitlines(keepends=True)
    floor = None  # lowest start line already replaced
    done = []
    for t in sorted(threads, key=lambda t: (t["start"], t["end"]), reverse=True):
        s, e = t["start"], t["end"]
        if not (1 <= s <= e <= len(lines)):
            t.update(status="not-taken", why=f"lines {s}-{e} are not in {path} at this head")
            continue
        if floor is not None and e >= floor:
            t.update(status="not-taken", why="its lines overlap another suggestion's")
            continue
        eol = eol_of(lines[e - 1])
        raw = t["suggestion"]
        # An empty fence deletes the lines; "\n" alone is one blank line.
        new = raw[:-1].split("\n") if raw else []
        repl = [ln.rstrip("\r") + (eol or "\n") for ln in new]
        if repl and not eol:
            repl[-1] = repl[-1][:-1]
        if repl == lines[s - 1:e]:
            t.update(status="left", why="the file already reads as the suggestion")
            floor = s
            continue
        edited = lines[:s - 1] + repl + lines[e:]
        problem = parse_problem(path, "".join(edited)) if check_each else None
        if problem:
            t.update(status="not-taken", why=f"with it on lines {s}-{e}, {path} no longer parses ({plain(problem)})")
            continue
        lines = edited
        floor = s
        done.append((s, e, len(repl)))
        t.update(status="fixed", how="suggestion")
    return "".join(lines), done


# A suggestion is misplaced when some other lines are at least CLOSE to its
# text (difflib's ratio) and nearer to it than its own by NEARER. Set on 336
# past suggestions: these flag 20, and each of those did sit on the wrong lines.
CLOSE, NEARER = 0.6, 0.2
# The comparison's time grows with the square of the text, so a suggestion of
# more characters than this is not checked.
LONGEST = 400


def misplaced(root, path, start, end, new):
    """Whether a suggestion's text reads as a rewrite of other lines of the
    file than the ones its thread names. A reviewer can miscount, and a
    comment posted after a push is pinned to the new head with the old head's
    line number; nothing in the thread says so. An empty suggestion, one
    longer than LONGEST, and one that keeps every line it replaces are taken
    at their word. Indentation is
    not compared: it makes short lines look alike."""
    try:
        lines = [ln.strip() for ln in (Path(root) / path).read_bytes().decode("utf-8").splitlines()]
    except (OSError, UnicodeDecodeError):
        return False  # apply_file says why
    if not new.strip() or not start or not 1 <= start <= end <= len(lines):
        return False
    text = [ln.strip() for ln in new.splitlines()]
    if len("\n".join(text)) > LONGEST:
        return False
    if all(ln in text for ln in lines[start - 1:end]):
        return False
    match = difflib.SequenceMatcher(None, autojunk=False)
    match.set_seq2("\n".join(text))
    size = end - start + 1
    match.set_seq1("\n".join(lines[start - 1:end]))
    bar = max(CLOSE, match.ratio() + NEARER)
    for i in range(len(lines) - size + 1):
        match.set_seq1("\n".join(lines[i:i + size]))
        # The first two are cheap upper bounds of the third.
        if match.real_quick_ratio() >= bar and match.quick_ratio() >= bar and match.ratio() >= bar:
            return True
    return False


def shift(t, replaced):
    """Move an agent thread's lines past the suggestions applied above it, or
    say why it cannot be: its own lines were replaced."""
    s, e = t.get("start"), t.get("end")
    if e is None:
        return None
    s = s or e
    delta = 0
    for rs, rend, n in replaced:
        if rs <= e and s <= rend:
            return "a suggestion on the same lines was applied first"
        if rend < s:
            delta += n - (rend - rs + 1)
    t.update(start=s + delta, end=e + delta)
    return None


def digest(root, path):
    try:
        return hashlib.sha256((Path(root) / path).read_bytes()).hexdigest()
    except OSError:
        return None


def by_fixer(message, trailer=TRAILER):
    return any(ln.strip().startswith(trailer) for ln in (message or "").splitlines())


def round_cap(commits, max_rounds):
    """Why the mechanical and careful lanes sit this run out, or None.
    `commits` is the pull request's commit messages; a round is a fixer
    commit whose lanes go past easy."""
    rounds = 0
    for msg in commits:
        for ln in (msg or "").splitlines():
            if ln.strip().startswith(LANES_TRAILER):
                if set(ln.split(":", 1)[1].replace(",", " ").split()) - {"easy"}:
                    rounds += 1
                break
    if rounds < max_rounds:
        return None
    return f"the fixer's round cap for this pull request is spent ({rounds} of {max_rounds})"


def loop_cap(commits, max_rounds):
    """Why a bot's finding on the fixer's own commit is left, or None. Each
    fix commit may draw a review and so another fix; every one counts here,
    [easy] ones included, so that ends."""
    rounds = sum(by_fixer(msg, LANES_TRAILER) for msg in commits)
    if rounds < max_rounds:
        return None
    return ("the last commit is the fixer's own, and its rounds for this pull request are spent "
            f"({rounds} of {max_rounds}, [easy] ones included)")


def action_reset(path):
    return any(path == p or path.startswith(p + "/") for p in ACTION_RESETS)


def plan(nodes, head, root, head_message="", moved=(), skipped=None, trusted_bots=TRUSTED_BOTS, cap_why=None,
         writers=frozenset(), asks=(), files=(), loop_why=None, shas=()):
    """`moved` is the paths a merge with the base changed in the checkout
    before the plan: the review's line numbers on them may no longer hold.
    `cap_why`, when set, is why the lanes past easy are not run (round_cap);
    `loop_why`, why no bot's thread is taken on the fixer's own head (loop_cap).
    `asks` are pr_asks' threads; `files` the pull request's changed paths,
    the files an ask's agent may edit; `shas` its commits, oldest first."""
    own_work = by_fixer(head_message) and not by_fixer(head_message, CARRIED_TRAILER)
    threads = review_threads(nodes, head, skipped, trusted_bots, writers=writers, shas=shas)
    for t in asks:
        if t["lane"] != "owner" and files and (any(governing(f) for f in files)
                                               or all(f.lower().endswith(PROSE) for f in files)):
            t["lane"] = "careful"
        threads.append(t)
    by_path = {}
    for t in threads:
        # On a replied thread the reply is the instruction, not the finding's
        # fences: its agent reads both.
        fences = [] if t.get("reply") else suggestions(t["body"])
        path = t["path"]
        edit = None if t.get("reply") else body_edit(t["body"])
        problem = path_problem(root, path) if path else None
        # The script applies an [easy] fence, or a person's; a bot's other
        # fence is a proposal its lane's agent weighs. On a thread taken
        # again the fence's lines are an older head's, so an agent places it.
        scripted = (t["lane"] == "easy" or t["source"] == "person") and not t.get("races")
        if (scripted and len(fences) == 1 and path and not problem and t["end"] and t["side"] == "RIGHT"
                and misplaced(root, path, t["start"], t["end"], fences[0])):
            scripted = False
            t["line_in_doubt"] = True
        if t["lane"] == "owner":
            t.update(status="owner", why="it asks for a decision, which is the owner's")
        elif isinstance(edit, str):
            t.update(status="not-taken", why=edit)
        elif edit:
            # The body does not depend on the head, so a body edit is taken on any commit.
            t.update(status="body", old=edit[0], new=edit[1])
        elif t.pop("stale", False):
            t.update(status="not-taken", why="it was posted on an earlier commit, and the fixer works only findings on the latest one")
        elif own_work and loop_why and t["source"] != "person" and not t.get("races"):
            t.update(status="left", why=loop_why)
        elif problem:
            t.update(status="not-taken", why=problem)
        elif path in moved:
            t.update(status="not-taken", why="the merge with the base changed this file, so the review's lines may not hold")
        elif t["lane"] != "easy" and cap_why and not t.get("reply") and (t.get("ask") or not fences or not scripted):
            # The cap counts agent rounds, so it holds only what would run one.
            t.update(status="left", why=cap_why)
        elif t.get("ask") or not fences or not scripted:
            t.update(status="agent")
        elif len(fences) > 1:
            t.update(status="not-taken", why="more than one suggestion fence")
        elif not path or t["end"] is None:
            t.update(status="not-taken", why="a suggestion with no line to apply it to")
        elif t["side"] != "RIGHT":
            t.update(status="not-taken", why="the suggestion is on the old side of the diff")
        else:
            t["suggestion"] = fences[0]
            by_path.setdefault(path, []).append(t)
    # claude-code-action puts the base branch's copy of these paths in the
    # checkout before its model starts, so an agent would edit the base's
    # text, and a suggestion applied here would be overwritten under it.
    reset = "claude-code-action puts the base branch's copy of this path in place before its model runs"
    # An ask becomes one entry per file its agent may edit (gate and report
    # join them back): the pull request's files, less the unsafe, the moved,
    # the deleted and those the action resets.
    expanded = []
    for t in threads:
        if not (t.get("ask") and t.get("status") == "agent"):
            expanded.append(t)
            continue
        own = [f for f in files if not path_problem(root, f) and f not in moved and not action_reset(f)
               and (Path(root) / f).is_file()]
        if not own:
            t.update(status="left", why="the pull request changes no file the fixer's agent can edit")
            expanded.append(t)
        expanded += [dict(t, path=f) for f in own]
    threads = expanded
    for t in threads:
        if t.get("status") == "agent" and action_reset(t["path"] or ""):
            t.update(status="left", why=f"{reset}, so the fixer's agent cannot edit the pull request's version")
    agents = [t for t in threads if t.get("status") == "agent"]
    if agents:
        for path in [p for p in by_path if action_reset(p)]:
            for t in by_path.pop(path):
                t.pop("suggestion", None)
                t.update(status="left", why=f"an agent runs in this job, and {reset}, which would undo the suggestion")
    # One agent per file: every agent thread on it goes to its highest lane;
    # with an ask, which may edit every file, every agent thread goes to one.
    top = {}
    for t in agents:
        top[t["path"]] = max(top.get(t["path"], 0), LANES.index(t["lane"]))
    if any(t.get("ask") for t in agents):
        top = dict.fromkeys(top, max(top.values()))
    for t in agents:
        t["lane"] = LANES[top[t["path"]]]
    replaced = {path: apply_file(root, path, ts) for path, ts in by_path.items()}
    for t in threads:
        t.pop("suggestion", None)
        if t.get("status") == "agent":
            why = shift(t, replaced.get(t["path"], []))
            if why and t.get("line_in_doubt"):
                t.update(start=None, end=None)  # those lines are gone, and may never have been the ones meant
                why = None
            if why:
                t.update(status="left", why=why)
            else:
                # The file as the agent finds it, so the gate can tell
                # whether the agent touched it, and, where a suggestion
                # changed it, undo the agent without undoing the suggestion.
                t["base"] = digest(root, t["path"])
                if replaced.get(t["path"]):
                    t["base_contents"] = base64.b64encode(
                        (Path(root) / t["path"]).read_bytes()).decode()
    return threads


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], check=True,
                          capture_output=True).stdout


def changed_tracked(root):
    """Tracked paths modified or deleted in the worktree: (path, deleted)."""
    out = git(root, "-c", "core.quotepath=off", "diff", "--no-renames",
              "--name-status", "-z", "HEAD")
    parts = out.decode("utf-8").split("\0")
    pairs = []
    for i in range(0, len(parts) - 1, 2):
        pairs.append((parts[i + 1], parts[i] == "D"))
    return pairs


# Why a finished thread's edit is not kept: which edit was whose cannot be told.
UNDONE = "the agent fixed it but left another thread on the same file unfinished, so its edits to the file were undone"


def plain(text):
    """Model text as one plain line a comment can carry: no control
    characters, no @-mention, at most NOTE_MAX characters."""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", str(text or "")).strip().replace("@", "@\u200b")
    return text[:NOTE_MAX]


# A token never belongs in a comment; Actions masks its log, not what is posted.
SECRET = re.compile(r"\b(?:gh[a-z]_|github_pat_)[\w.-]+|(?i:\b(?:bearer|basic|token)\s+)[\w.+/=-]{16,}")


def github_error(out, limit=150):
    """GitHub's message from a failed `gh api`'s output. gh prints the response,
    then `gh: <message>`, with no line break between; without that, the output
    itself is the message."""
    text = (out or "").rsplit("gh: ", 1)[-1]
    return plain(SECRET.sub("[redacted]", text))[:limit].rstrip(" .") or "no message"


def by_thread(agent):
    return {a.get("thread_id"): a for a in agent if isinstance(a, dict)}


def is_done(answer):
    return (answer or {}).get("done") is True


def is_words(t, answer):
    """A replied thread's answer that needs no edit: words, or nothing to say."""
    answer = answer or {}
    return bool(t.get("reply")) and not is_done(answer) and (
        answer.get("nothing") is True or answer.get("rejected") is True or bool(prose(answer.get("answer"))))


def prose(text):
    """Model text as a reply in words: lines kept, no @-mention, no token, no
    HTML comment (the fixer's marks are those), at most ANSWER_MAX characters."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", str(text or "").replace("\r\n", "\n")).strip()
    text = SECRET.sub("[redacted]", text).replace("<!--", "&lt;!--").replace("@", "@\u200b")
    return text[:ANSWER_MAX]


def is_unfinished(t, answer):
    """A rejected thread counts as unfinished: a rejection says the file
    needs no change for it, so an edit to that file is not trusted either.
    A rejected ask does not: it spans every file, and says only that the
    comment asked for no change; it lets no edit in either. A replied
    thread answered in words is unfinished too: its answer asked for no edit."""
    return not is_done(answer) and not (t.get("ask") and (answer or {}).get("rejected") is True)


def second(threads, agent, root):
    """The one more pass that keeps a finished thread from being undone with
    an unfinished one on its file. Which edit was whose cannot be told, so
    each such file goes back to how the agent found it and its finished
    threads alone are asked for again. Returns `files` (path -> the thread
    ids asked again), the highest `lane` among them and the agent's `tasks`."""
    answers = by_thread(agent)
    on = {}
    for t in threads:
        if t.get("status") == "agent":
            on.setdefault(t["path"], []).append(t)
    files, again = {}, []
    for path, ts in on.items():
        finished = [t for t in ts if is_done(answers.get(t["thread_id"]))]
        if (not finished or not any(is_unfinished(t, answers.get(t["thread_id"])) for t in ts)
                or ts[0].get("base") == digest(root, path) or path_problem(root, path)):
            continue
        snap = next((t["base_contents"] for t in ts if t.get("base_contents")), None)
        if snap is not None:
            (Path(root) / path).write_bytes(base64.b64decode(snap))
        else:
            git(root, "checkout", "HEAD", "--", path)
        files[path] = [t["thread_id"] for t in finished]
        again += finished
    tasks = {}
    for t in again:
        if t.get("ask"):
            tasks.setdefault(t["thread_id"], {"thread_id": t["thread_id"], "scope": "the whole pull request",
                                              "paths": [], "finding": t["body"]})["paths"].append(t["path"])
        else:
            tasks[t["thread_id"]] = {"thread_id": t["thread_id"], "path": t["path"], "line": t["end"],
                                     "finding": t["body"],
                                     **({"line_in_doubt": True} if t.get("line_in_doubt") else {}),
                                     **({"conversation": t["conversation"]} if t.get("reply") else {})}
    top = max((LANES.index(t["lane"]) for t in again), default=0)
    return {"files": files, "lane": LANES[top], "tasks": list(tasks.values())}


def gate(threads, agent, root, redo=None, second_agent=()):
    """Keep only changes a taken thread names; revert the
    rest. `redo` is what `second` returned and `second_agent` that pass's
    answers: on its files only the threads asked again count, by those
    answers. Returns the threads with final statuses
    and the files to commit."""
    answers, answers_again = by_thread(agent), by_thread(second_agent)
    redone = (redo or {}).get("files") or {}
    agent_threads = [t for t in threads if t.get("status") == "agent"]

    def again(t):
        return t["thread_id"] in redone.get(t["path"], ())

    def answer(t):
        return (answers_again if again(t) else answers).get(t["thread_id"])

    def done(t):
        return is_done(answer(t))

    for t in agent_threads:
        if again(t):
            t["lane"] = redo["lane"]  # the model that made the edit
    unfinished = {t["path"] for t in agent_threads
                  if is_unfinished(t, answer(t)) and (again(t) or t["path"] not in redone)}
    # A file the agent edited while leaving one of its threads unfinished
    # loses all the agent's edits: a half edit must not ride in on another
    # thread's fix.
    touched_unfinished = {p for p in unfinished
                          if any(t["path"] == p and t.get("base") != digest(root, p)
                                 for t in agent_threads)}
    # Where a suggestion changed the file first, put back the file as the
    # agent found it, so the suggestion fixes stay; elsewhere, back to HEAD.
    undone = {}
    for p in list(touched_unfinished):
        snap = next((t["base_contents"] for t in agent_threads
                     if t["path"] == p and t.get("base_contents")), None)
        if snap is not None and not path_problem(root, p):
            (Path(root) / p).write_bytes(base64.b64decode(snap))
            undone[p] = UNDONE
            touched_unfinished.discard(p)
    allowed = {t["path"] for t in threads if t.get("status") == "fixed"}
    allowed |= {t["path"] for t in agent_threads
                if t["path"] not in unfinished and (done(t) or not t.get("ask"))}
    kept, reverted = [], {}
    for path, deleted in changed_tracked(root):
        if path in touched_unfinished:
            why = UNDONE
        elif path not in allowed:
            why = "no taken thread names this path"
        elif deleted:
            why = "a deletion"
        else:
            why = path_problem(root, path)
        if why:
            git(root, "checkout", "HEAD", "--", path)
            reverted[path] = why
        else:
            kept.append(path)
    for t in threads:
        st = t.get("status")
        if st == "fixed" and t["path"] not in kept:
            t.update(status="not-taken", why=f"its change was reverted: {reverted.get(t['path'], 'no change')}")
        elif st == "agent":
            t["agent"] = True
            a = answer(t)
            if a is None:
                t.update(status="left", why="the agent gave no answer for it"
                         + (" when asked again without the file's unfinished threads" if again(t) else ""))
            elif is_words(t, a):
                # Nothing here resolves unless the person's own reply said to.
                said = prose(a.get("answer"))
                if not said and a.get("rejected") is True:
                    said = "No change made: " + (plain(a.get("why")) or "no reason was given")
                if said:
                    t.update(status="answered", answer=said,
                             resolve=a.get("resolve") is True and bool(t.get("may_resolve")))
                else:
                    t.update(status="quiet", why="the reply asks for nothing")
            elif a.get("rejected") is True and a.get("done") is not True:
                why = plain(a.get("why"))
                if not why:
                    t.update(status="left", why="the agent rejected it without saying why")
                elif t["path"] in undone or t["path"] in touched_unfinished or (t["path"] in redone and not again(t)):
                    t.update(status="left", why="the agent rejected it but edited its file, so the edit was undone")
                elif "base_contents" in t:
                    # The agent judged the file with a suggestion applied,
                    # which the gate or the commit may yet drop.
                    t.update(status="left", why="the agent rejected it on the file with a suggestion applied, "
                             "which may not be committed")
                else:
                    t.update(status="rejected", why=why)
            elif a.get("done") is not True:
                t.update(status="left", why=plain(a.get("why")) or "the agent did not take it")
            elif t["path"] in undone:
                t.update(status="left", why=undone[t["path"]])
            elif t["path"] in kept and not (t.get("ask") and t.get("base") == digest(root, t["path"])):
                # An ask spans files; one only a suggestion changed is not its fix.
                t.update(status="fixed", how="agent")
                if t.get("reply") and prose(a.get("answer")):
                    t["answer"] = prose(a.get("answer"))
            else:
                why = reverted.get(t["path"])
                t.update(status="left", why=why if why == UNDONE else f"the agent said done but {'its edit was reverted: ' + why if why else 'changed nothing'}")
    additions = [{"path": p,
                  "contents": base64.b64encode((Path(root) / p).read_bytes()).decode()}
                 for p in kept]
    return {"threads": collapse(threads), "additions": additions,
            "reverted": [{"path": p, "why": w} for p, w in reverted.items()]}


def blob_at(root, rev, path):
    """(mode, sha) of a path in a commit, or None."""
    out = git(root, "-c", "core.quotepath=off", "ls-tree", "-z", rev, "--", path).decode("utf-8")
    return (out.split()[0], out.split()[2]) if out else None


ALREADY = "the branch already has this change, pushed while the fixer worked"


def carry(root, path, fixed, onto):
    """The file to commit on `onto` so that it holds the fix and everything
    `onto` has: (bytes, None), or (None, why). `fixed` was edited from the
    checkout's HEAD. The commit carries whole files, so a file `onto` has
    changed is merged three ways, never written over."""
    was, now = blob_at(root, "HEAD", path), blob_at(root, onto, path)
    if was is None or now is None or not now[0].startswith("100"):
        return None, "the branch removed or replaced the file meanwhile"
    if was[1] == now[1]:
        return fixed, None
    theirs = git(root, "cat-file", "blob", now[1])
    with tempfile.TemporaryDirectory() as tmp:
        sides = []
        for name, data in (("now", theirs), ("was", git(root, "cat-file", "blob", was[1])), ("fixed", fixed)):
            Path(tmp, name).write_bytes(data)
            sides.append(str(Path(tmp, name)))
        got = subprocess.run(["git", "merge-file", "-p", *sides], capture_output=True)
    if got.returncode:
        return None, "the branch changed the same lines meanwhile"
    if got.stdout == theirs:
        return None, ALREADY
    text, before = (b.decode("utf-8", errors="replace") for b in (got.stdout, theirs))
    if parse_problem(path, text) and not parse_problem(path, before):
        return None, "with the branch's new changes and the fix together the file no longer parses"
    return got.stdout, None


def land(doc, root, onto):
    """The gate's result carried onto the commit `onto` (see carry). A thread
    whose file cannot be is `raced`; an ask is when any file it changed is, and
    its other files are then held back too, unless another fix is in them. One
    whose fix the branch already holds is moot: `rejected`."""
    additions, lost = [], {}
    for a in doc["additions"]:
        data, why = carry(root, a["path"], base64.b64decode(a["contents"]), onto)
        if why:
            lost[a["path"]] = why
        else:
            additions.append({"path": a["path"], "contents": base64.b64encode(data).decode()})
    threads = [dict(t) for t in doc["threads"]]
    for t in threads:
        own = (t.get("fixed_paths") or []) if t.get("ask") else [t.get("path")]
        hit = [p for p in own if p in lost and lost[p] != ALREADY]
        if t.get("status") != "fixed":
            continue
        if hit:
            t.update(status="raced", why=f"{lost[hit[0]]} ({hit[0]})")
        elif any(p in lost for p in own) and not any(a["path"] in own for a in additions):
            t.update(status="rejected", why=ALREADY)
    # Half an ask's fix can break the branch, so none of it goes in.
    needed = {p for t in threads if t.get("status") == "fixed" for p in [t.get("path"), *(t.get("fixed_paths") or [])]}
    half = {p for t in threads if t.get("ask") and t.get("status") == "raced" for p in t.get("fixed_paths") or []} - needed
    lost.update({a["path"]: "another file of the same fix was held back" for a in additions if a["path"] in half})
    additions = [a for a in additions if a["path"] not in half]
    return {**doc, "threads": threads, "additions": additions,
            "reverted": doc["reverted"] + [{"path": p, "why": w} for p, w in lost.items()]}


def collapse(threads):
    """Each ask's per-file entries joined back into one, in place of the
    first: fixed when any file was, rejected when every one was, else the
    first other outcome. Its files are listed in `paths`, those of them it
    changed in `fixed_paths`."""
    out, parts = [], {}
    for t in threads:
        if not t.get("ask"):
            out.append(t)
            continue
        if t["thread_id"] not in parts:
            parts[t["thread_id"]] = []
            out.append(t["thread_id"])
        parts[t["thread_id"]].append(t)
    res = []
    for x in out:
        if isinstance(x, dict):
            res.append(x)
            continue
        ps = parts[x]
        one = {k: v for k, v in ps[0].items() if k not in ("base", "base_contents", "why", "how")}
        one["path"] = None
        one["paths"] = sorted({p["path"] for p in ps if p.get("path")} | {q for p in ps for q in p.get("paths") or []})
        one["fixed_paths"] = sorted({p["path"] for p in ps if p.get("path") and p["status"] == "fixed"}
                                    | {q for p in ps for q in p.get("fixed_paths") or []})
        fixed = next((p for p in ps if p["status"] == "fixed"), None)
        if fixed:
            one.update(status="fixed", how=fixed.get("how"))
        elif all(p["status"] == "rejected" for p in ps):
            one.update(status="rejected", why=ps[0].get("why"))
        else:
            p = next(p for p in ps if p["status"] != "rejected")
            one.update(status=p["status"], why=p.get("why"))
            if p.get("how"):
                one["how"] = p["how"]
        res.append(one)
    return res


def lane_answers(lane_dir):
    """The lanes' answer files as the one list the gate reads, each lane's
    answers kept only for the threads in that lane's task file: no lane's
    agent answers for a thread routed to another. An unreadable file counts
    as no answers, so its threads are left."""
    out = []
    for lane in LANES:
        try:
            ids = {t.get("thread_id") for t in json.loads((Path(lane_dir) / f"tasks-{lane}.json").read_text())}
            got = json.loads((Path(lane_dir) / f"agent-{lane}.json").read_text())
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(got, list):
            out += [a for a in got if isinstance(a, dict) and a.get("thread_id") in ids]
    return out


def report(threads, sha, failure, sign, note="", body_failure="", signs=None, raced=False):
    """One reply per thread and the roll-up. A fix without a commit is `left`,
    or `raced` when only the moving branch stopped it (`raced`), until it has
    lost MAX_RACES times before; so is a body edit that was not saved. A nit
    that would end `left`, `not-taken` or `raced` is `deferred` instead. A
    fixed, rejected or deferred thread is marked to be resolved; every other
    one stays open for the author. An owner thread gets no reply.
    `signs` maps a lane to the signature of the model that worked it; a
    thread no agent worked is signed `sign`."""
    signs = signs or {}
    replies = []
    threads = collapse(threads)
    for t in threads:
        if t["status"] == "body":
            if body_failure:
                t.update(status="left", why=f"the pull request's body was not saved: {body_failure}")
            else:
                t.update(status="fixed", how="body")
        elif t["status"] == "fixed" and not sha and raced:
            t.update(status="raced", why=failure or "the branch moved")
        elif t["status"] == "fixed" and not sha:
            t.update(status="left", why=f"fixed in the runner but not committed: {failure or 'no commit'}")
        if t["status"] == "raced" and t.get("races", 0) >= MAX_RACES:
            t.update(status="left", why=f"fixed in the runner but not committed, {t['races'] + 1} runs in a row: {t['why']}")
        if t.get("nit") and t["status"] not in ("fixed", "rejected"):
            t.update(status="deferred", why=t.get("why") or failure or "not attempted")
        mark = ""
        if t["status"] == "answered":
            text = f"🤖 {t['answer']}"
        elif t["status"] == "fixed" and t.get("how") == "body":
            text = "🤖 Fixed in the pull request's body (the body-old text replaced by the body-new text)."
        elif t["status"] == "fixed":
            text = f"🤖 Fixed in {sha} ({'suggestion applied' if t.get('how') == 'suggestion' else 'agent edit'})."
        elif t["status"] == "rejected" and t.get("ask"):
            text = f"🤖 Rejected by the fixer: {t['why'].rstrip('.')}. No change made."
        elif t["status"] == "rejected":
            text = (f"🤖 Rejected by the fixer: {t['why'].rstrip('.')}. No change made; the fixer resolves the "
                    "thread, so reopen it if the finding stands.")
        elif t["status"] == "deferred":
            text = f"🤖 Deferred: {t['why'].rstrip('.')}."
        elif t["status"] == "raced":
            text = (f"🤖 Not landed yet: {t['why']}. "
                    "The fixer's next run behind a review or a comment here takes it again; until then it stays open.")
            mark = f"\n\n{RETRY_MARK}"
        elif t["status"] == "not-taken":
            text = f"🤖 Not taken by the fixer: {t['why']}."
        elif t["status"] == "quiet":
            continue
        elif t["status"] == "owner":
            # A [decide] finding already says whose it is; a reply would only
            # put one more comment in front of the owner.
            continue
        else:
            text = f"🤖 Left for the author: {t.get('why') or 'not attempted'}."
        if t["status"] == "fixed" and t.get("answer"):
            text += f"\n\n{t['answer']}"
        if note:
            text += f"\n\n{note}"
        signed = signs.get(t.get("lane"), sign) if t.get("agent") else sign
        if t.get("ask"):
            # No thread to reply in: a comment on the pull request, naming
            # the ask, with the mark that keeps a later run off it.
            text = f"🤖 On {t.get('url') or 'a comment'}: " + text.removeprefix("🤖 ")
            end = (ASK_RETRY_MARK if mark else ASK_MARK).format(t["comment_id"])
            replies.append({"comment_id": t["comment_id"], "kind": "ask", "thread_id": t["thread_id"],
                            "body": f"{text}\n\n{signed}\n\n{end}", "resolve": False})
            continue
        replies.append({"comment_id": t["comment_id"], "body": f"{text}\n\n{signed}{mark}",
                        "thread_id": t["thread_id"],
                        "resolve": t["status"] in ("fixed", "rejected", "deferred") or bool(t.get("resolve"))})
    counts = {k: sum(t["status"] == k for t in threads) for k in ("fixed", "answered", "rejected", "deferred", "not-taken", "raced", "left", "owner", "quiet")}
    md = ["### Claude fixer", "",
          f"fixed {counts['fixed']}, rejected {counts['rejected']}, deferred {counts['deferred']}, not taken {counts['not-taken']}, "
          f"raced {counts['raced']}, left {counts['left']}, "
          f"for the owner {counts['owner']}, answered {counts['answered']}, nothing asked {counts['quiet']}"
          + (f"; commit {sha}" if sha else "") + (f"; {note}" if note else ""), ""]
    if threads:
        md += ["| thread | path | lane | outcome | why |", "|---|---|---|---|---|"]
        for t in threads:
            why = (t.get("why") or t.get("how") or "").replace("|", "\\|")
            md.append(f"| [{t['comment_id']}]({t.get('url', '')}) | {t.get('path') or ('whole PR' if t.get('ask') else '')} | {t.get('lane', '')} "
                      f"| {t['status']} | {why} |")
    return {"replies": replies, "summary": "\n".join(md) + "\n", "counts": counts}


# The conflict path. A file a program writes needs no model: npm rebuilds its
# lockfile, and a golden takes the base's picture (a redraw is the branch's
# next step, and its goldens check says which). A small plain-text conflict
# goes to the model; every rule below sends the rest to the author, with the
# branch left as it was. MAX_CONFLICTS counts only the model's files.
MAX_CONFLICTS = 5
NPM_LOCKS = {"package-lock.json", "npm-shrinkwrap.json"}
GOLDEN = re.compile(r"(?:^|/)goldens?/.*\.(?:png|jpe?g|webp)$", re.I)
NPM_NOTE = "rebuilt by npm, keeping both sides' packages and the base's version where both moved one"
GOLDEN_NOTE = "took the base's picture; redraw it if this branch changes what it shows"
LOCKFILES = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
             "poetry.lock", "Pipfile.lock", "uv.lock", "Cargo.lock", "Gemfile.lock",
             "composer.lock", "flake.lock"}
GENERATED = re.compile(r"(?:^|/)(?:vendor|vendored|third_party|node_modules|dist|generated)/"
                       r"|\.min\.(?:js|css)$|\.pb\.go$|_pb2\.py$|\.snap$")
# `=======` is left out: it is also a Markdown heading underline.
MARKER = re.compile(rb"^(?:<{7}|>{7}|\|{7})(?: |\r?$)", re.M)
NOTE_MAX = 200
ANSWER_MAX = 3000
# claude-code-action checks these out from the base and resets them in the
# index before the model starts (its restore-config), so a conflict in one
# would reach the model already overwritten.
ACTION_RESETS = (".claude", ".mcp.json", ".claude.json", ".gitmodules", ".ripgreprc",
                 "CLAUDE.md", "CLAUDE.local.md", ".husky")


def unmerged(root):
    """git's unmerged index entries: {path: {stage: (mode, sha)}}."""
    out = git(root, "-c", "core.quotepath=off", "ls-files", "-u", "-z").decode("utf-8")
    entries = {}
    for rec in filter(None, out.split("\0")):
        meta, path = rec.split("\t", 1)
        mode, sha, stage = meta.split()
        entries.setdefault(path, {})[int(stage)] = (mode, sha)
    return entries


def attrs(root, paths):
    """{path: {attr: value}} for the attributes that bear on a merge."""
    if not paths:
        return {}
    out = git(root, "check-attr", "-z", "binary", "merge", "linguist-generated",
              "linguist-vendored", "--", *paths).decode("utf-8").split("\0")
    res = {}
    for i in range(0, len(out) - 2, 3):
        res.setdefault(out[i], {})[out[i + 1]] = out[i + 2]
    return res


def conflict_problem(root, path, stages, attr):
    """Why this conflicted file goes to the author, not the model, or None."""
    problem = path_problem(root, path)
    if problem:
        return problem
    if any(path == p or path.startswith(p + "/") for p in ACTION_RESETS):
        return "a path claude-code-action resets from the base before the model runs"
    if 2 not in stages or 3 not in stages:
        return "one side deleted or renamed it"
    if any(mode in ("120000", "160000") for mode, _ in stages.values()):
        return "a symlink or submodule conflict"
    name = path.rsplit("/", 1)[-1]
    if name in LOCKFILES or name.endswith(".sum"):
        return "a lockfile, regenerated rather than merged"
    if GENERATED.search(path) or attr.get("linguist-generated") in ("set", "true") \
            or attr.get("linguist-vendored") in ("set", "true"):
        return "a vendored or generated file"
    if attr.get("binary") == "set" or attr.get("merge") in ("unset", "binary"):
        return "a binary file"
    for _, sha in stages.values():
        blob = git(root, "cat-file", "blob", sha)
        if b"\0" in blob[:8000]:
            return "a binary file"
        if MARKER.search(blob):
            return "it has conflict-marker lines of its own, so a leftover could not be told"
    try:
        text = (Path(root) / path).read_bytes()
    except OSError:
        return "git left no file to resolve"
    if not MARKER.search(text):
        return "git left no conflict markers in it"
    return None


def written_by(root, path, stages):
    """`npm` or `golden` for a conflicted file a program writes, else None."""
    if path_problem(root, path) or not {2, 3} <= set(stages) \
            or any(mode in ("120000", "160000") for mode, _ in stages.values()):
        return None
    if path.rsplit("/", 1)[-1] in NPM_LOCKS:
        return "npm"
    return "golden" if GOLDEN.search(path) else None


def rebuild_lock(root, path, stages):
    """npm's own lockfile merge; why it failed, or None. npm keeps its first
    side where both moved a package, so the base goes first: a merge never
    takes a version back from the base. No package script runs."""
    where = Path(root, path)
    with tempfile.TemporaryDirectory() as tmp:
        sides = []
        for stage in (3, 1, 2):
            f = Path(tmp, str(stage))
            f.write_bytes(git(root, "cat-file", "blob", stages[stage][1]) if stage in stages else b"")
            sides.append(str(f))
        where.write_bytes(subprocess.run(["git", "merge-file", "-p", "--diff3", *sides],
                                         capture_output=True).stdout)
    try:
        r = subprocess.run(["npm", "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund"],
                           cwd=where.parent, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"npm could not rebuild it: {type(e).__name__}"
    if r.returncode:
        err = next((ln for ln in r.stderr.splitlines() if ln.strip()), "no message")
        return "npm could not rebuild it: " + plain(err)
    try:
        json.loads(where.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "npm left it unreadable"
    return None


def conflicts(root, max_files=MAX_CONFLICTS):
    """After `git merge --no-commit`: the conflicted files, and whether the
    fixer may resolve them (`resolve`: `model` for the model, `npm` and
    `golden` for the check after it), git merged cleanly (`clean`), or a rule
    sends them to the author (`escalate`, with the rule and each file's why)."""
    entries = unmerged(root)
    files = sorted(entries)
    if not files:
        return {"status": "clean", "files": []}
    kinds = {f: written_by(root, f, entries[f]) for f in files}
    model = [f for f in files if not kinds[f]]
    if len(model) > max_files:
        return {"status": "escalate", "files": files,
                "rule": f"more than {max_files} conflicted files ({len(model)})", "problems": {}}
    at = attrs(root, [f for f in model if SAFE_PATH.match(f)])
    problems = {}
    for f in model:
        why = conflict_problem(root, f, entries[f], at.get(f, {}))
        if why:
            problems[f] = why
    if problems:
        return {"status": "escalate", "files": files, "problems": problems,
                "rule": "a conflicted file the fixer leaves to the author"}
    hunks = {f: len(re.findall(rb"^<{7}(?: |\r?$)", (Path(root) / f).read_bytes(), re.M))
             for f in model}
    return {"status": "resolve", "files": files, "model": model, "hunks": hunks,
            "npm": [f for f in files if kinds[f] == "npm"],
            "golden": [f for f in files if kinds[f] == "golden"]}


def notes(answers, files):
    """The model's one line per file, as plain text a comment can carry."""
    out = {}
    for ln in (answers or "").splitlines():
        path, sep, text = ln.partition(":")
        path = path.strip().strip("`")
        if sep and path in files and path not in out:
            out[path] = plain(text).replace("|", "\\|") or "no note"
    return {f: out.get(f, "no note from the model") for f in files}


def resolved(root, files, answers="", npm=(), golden=()):
    """After the model: every conflicted file still there, free of markers and
    safe to commit. Any other tracked file changed in the worktree goes back
    to the merge's version in the index, as the gate reverts what no thread
    names: the model can edit only the conflicted files, so such a change is
    the action's own (its restore-config) or nobody's to make. The goldens and
    then the lockfiles are settled here, the latter off the package.json the
    model left."""
    problems = {}
    entries = unmerged(root) if npm or golden else {}
    for f in golden:
        Path(root, f).write_bytes(git(root, "cat-file", "blob", entries[f][3][1]))
    for f in npm:
        manifest = Path(root, f).with_name("package.json")
        if manifest.is_file() and MARKER.search(manifest.read_bytes()):
            why = "its package.json is still conflicted"
        else:
            why = rebuild_lock(root, f, entries[f])
        if why:
            problems[f] = why
    for f in files:
        if f in problems:
            continue
        why = path_problem(root, f)
        if not why:
            try:
                if MARKER.search((Path(root) / f).read_bytes()):
                    why = "the model left conflict markers in it"
            except OSError:
                why = "the model deleted it"
        if why:
            problems[f] = why
    out = git(root, "-c", "core.quotepath=off", "diff", "--name-only", "-z").decode("utf-8")
    reverted = sorted(set(filter(None, out.split("\0"))) - set(files))
    for p in reverted:
        git(root, "-c", "core.hooksPath=/dev/null", "checkout", "--", p)
    if problems:
        rule = ("the model left a conflict unresolved"
                if any("markers" in w for w in problems.values())
                else "npm could not rebuild a lockfile" if set(problems) <= set(npm)
                else "the resolved tree failed the fixer's gate")
        return {"ok": False, "files": files, "rule": rule, "problems": problems, "reverted": reverted}
    said = {**notes(answers, files), **dict.fromkeys(npm, NPM_NOTE), **dict.fromkeys(golden, GOLDEN_NOTE)}
    return {"ok": True, "files": files, "notes": said, "reverted": reverted}


def merge_tree(root, base, head):
    """The local merge commit (HEAD) as Git Data API input: tree entries on
    top of the base's tree for every path the merge's tree differs from it,
    and the blobs neither parent holds, which must be uploaded first."""
    out = git(root, "-c", "core.quotepath=off", "diff", "--no-renames", "--raw", "--full-index", "--no-abbrev", "-z",
              base, "HEAD").decode("utf-8").split("\0")
    entries, upload = [], []
    paths = []
    for i in range(0, len(out) - 1, 2):
        if not out[i].startswith(":"):
            break
        old_mode, new_mode, _, sha, status = out[i][1:].split()
        path = out[i + 1]
        paths.append(path)
        if status == "D":
            entries.append({"path": path, "mode": old_mode,
                            "type": "commit" if old_mode == "160000" else "blob", "sha": None})
        else:
            entries.append({"path": path, "mode": new_mode,
                            "type": "commit" if new_mode == "160000" else "blob", "sha": sha})
    in_head = {}
    if paths:
        ls = git(root, "-c", "core.quotepath=off", "ls-tree", "-z", head, "--", *paths).decode("utf-8")
        for rec in filter(None, ls.split("\0")):
            meta, path = rec.split("\t", 1)
            in_head[path] = meta.split()[2]
    upload = [e["path"] for e in entries
              if e["sha"] and e["type"] == "blob" and in_head.get(e["path"]) != e["sha"]]
    return {"base_tree": git(root, "rev-parse", f"{base}^{{tree}}").decode().strip(),
            "tree": git(root, "rev-parse", "HEAD^{tree}").decode().strip(),
            "entries": entries, "upload": upload}


def merge_comment(state, base, sign, marker, sha="", failure=""):
    """The one PR comment on the conflict: resolved and pushed, resolved but
    not pushed, or left to the author with the rule that stopped it."""
    files = state.get("files") or []
    if state.get("ok") and sha:
        lines = [f"🤖 The fixer merged `{base}` into this branch in {sha} and resolved "
                 f"the conflicts in {len(files)} file(s):", "", "| file | how |", "|---|---|"]
        lines += [f"| `{f}` | {n} |" for f, n in (state.get("notes") or {}).items()]
        lines += ["", "The merge runs CI and the review like any other push."]
    else:
        if state.get("ok"):
            head = (f"🤖 The fixer resolved the conflicts with `{base}` but could not push "
                    f"the merge: {failure or 'no commit'}.")
            rows = [(f, n) for f, n in (state.get("notes") or {}).items()]
        else:
            head = (f"🤖 The fixer did not resolve this branch's conflicts with `{base}`: "
                    f"{state.get('rule') or 'the fixer stopped before checking a resolution'}.")
            probs = state.get("problems") or {}
            rows = [(f, probs.get(f, "conflicted")) for f in files]
            rows += [(f, w) for f, w in probs.items() if f not in files]
        lines = [head, "", "| file | why |", "|---|---|"] + [f"| `{f}` | {w} |" for f, w in rows]
        lines += ["", "The branch is as it was; the conflicts are the author's to resolve."]
    return "\n".join(lines + ["", marker, sign]) + "\n"


def read_list(path):
    """An agent's answer file; anything but a JSON list counts as no answers."""
    try:
        got = json.loads(Path(path).read_text()) if path else []
    except (OSError, ValueError):
        return []
    return got if isinstance(got, list) else []


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--threads", required=True)
    p.add_argument("--head", required=True)
    p.add_argument("--root", default=".")
    p.add_argument("--head-message", default="", help="file holding the head commit's message")
    p.add_argument("--moved", help="file of paths (one per line) a merge with the base changed")
    p.add_argument("--pr-body", help="file holding the pull request's body")
    p.add_argument("--body-out", help="where to write the body after the body edits; not written when none applied")
    p.add_argument("--trusted-bots", default="", help="review bot logins trusted on top of TRUSTED_BOTS, comma- or space-separated")
    p.add_argument("--commits", help="file holding the pull request's commit messages as a JSON array")
    p.add_argument("--files", help="file of the pull request's changed paths, one per line")
    p.add_argument("--max-rounds", type=int, default=3, help="fixer rounds on one pull request: past easy (round_cap), and of any lane on the fixer's own head (loop_cap)")
    p.add_argument("--writers", help="file of the people's logins (one per line) the API says can write here")
    p.add_argument("--asks", help="file holding the pull request's top-level comments (REST issue comments) as a JSON array")
    p.add_argument("--out", required=True)
    g = sub.add_parser("gate")
    g.add_argument("--plan", required=True)
    g.add_argument("--agent", required=True)
    g.add_argument("--root", default=".")
    g.add_argument("--second", help="what `second` wrote; no such file means no second pass")
    g.add_argument("--second-agent", help="the second pass's answers")
    g.add_argument("--out", required=True)
    s = sub.add_parser("second", help="undo the files left half done and list the finished threads to ask for again")
    s.add_argument("--plan", required=True)
    s.add_argument("--agent", required=True)
    s.add_argument("--root", default=".")
    s.add_argument("--out", required=True)
    d = sub.add_parser("land", help="the gate's files carried onto the commit the fix will sit on")
    d.add_argument("--gate", required=True)
    d.add_argument("--onto", required=True, help="a commit in the checkout's object store")
    d.add_argument("--root", default=".")
    d.add_argument("--out", required=True)
    r = sub.add_parser("report")
    r.add_argument("--gate", required=True)
    r.add_argument("--sha", default="")
    r.add_argument("--failure", default="")
    r.add_argument("--raced", action="store_true", help="the failure is only that the branch kept moving")
    r.add_argument("--note", default="")
    r.add_argument("--body-failure", default="", help="why the edited body was not saved")
    r.add_argument("--sign", required=True)
    r.add_argument("--signs", default="{}", help="JSON object: lane -> the signature of the model that worked it")
    r.add_argument("--out", required=True)
    b = sub.add_parser("nits", help="this head's open nits as a gate result, for a job that broke before its plan")
    b.add_argument("--threads", required=True)
    b.add_argument("--head", required=True)
    b.add_argument("--trusted-bots", default="")
    b.add_argument("--writers", help="as plan's; no such file means none")
    b.add_argument("--out", required=True)
    sub.add_parser("github-error", help="GitHub's message from a failed gh api's output, stdin to stdout")
    c = sub.add_parser("conflicts")
    c.add_argument("--root", default=".")
    c.add_argument("--max-files", type=int, default=MAX_CONFLICTS)
    c.add_argument("--out", required=True)
    v = sub.add_parser("resolved")
    v.add_argument("--conflicts", required=True)
    v.add_argument("--answers", default="")
    v.add_argument("--root", default=".")
    v.add_argument("--out", required=True)
    t = sub.add_parser("merge-tree")
    t.add_argument("--base", required=True)
    t.add_argument("--head", required=True)
    t.add_argument("--root", default=".")
    t.add_argument("--out", required=True)
    m = sub.add_parser("merge-comment")
    m.add_argument("--state", required=True, help="conflicts.json or resolved.json")
    m.add_argument("--base", required=True)
    m.add_argument("--sign", required=True)
    m.add_argument("--marker", required=True)
    m.add_argument("--sha", default="")
    m.add_argument("--failure", default="")
    m.add_argument("--out", required=True)
    w = sub.add_parser("trusted", help="whether an event's author is a trusted source; prints trusted=true|false")
    w.add_argument("--login", default="")
    w.add_argument("--kind", default="", help="the user's type: User or Bot")
    w.add_argument("--association", default="", help="the comment's author_association")
    w.add_argument("--trusted-bots", default="")
    w.add_argument("--permission", default="", help="a person's permission here, from the collaborators API")
    n = sub.add_parser("answers", help="the lanes' answers, each kept only for its own lane's threads")
    n.add_argument("--dir", required=True, help="the directory holding tasks-<lane>.json and agent-<lane>.json")
    n.add_argument("--out", required=True)
    h = sub.add_parser("head-line")
    h.add_argument("--pr-body", required=True, help="file holding the pull request's body")
    h.add_argument("--sha", required=True, help="the fixer's last push")
    h.add_argument("--out", required=True, help="where to write the new body; not written when it would not change")
    q = sub.add_parser("parses", help="exit 1 naming each file that does not parse, embedded scripts included")
    q.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "parses":
        bad = [(f, why) for f in a.files if (why := parse_problem(f, Path(f).read_text(encoding="utf-8")))]
        for f, why in bad:
            print(f"::error file={f}::{why}")
        return 1 if bad else 0
    if a.cmd == "github-error":
        print(github_error(sys.stdin.read()))
        return 0
    if a.cmd == "trusted":
        writers = {a.login} if a.permission in WRITE_ROLES else set()
        who = source({"author": {"login": a.login, "__typename": a.kind}, "authorAssociation": a.association},
                     trusted_bots(a.trusted_bots), writers)
        print(f"trusted={'true' if who else 'false'}")
        return 0
    if a.cmd == "head-line":
        # Bytes, so the body's line endings come back as they went in.
        new_body = head_line(Path(a.pr_body).read_bytes().decode(errors="replace"), a.sha)
        if new_body is not None:
            Path(a.out).write_bytes(new_body.encode())
        return 0
    if a.cmd == "conflicts":
        res = conflicts(a.root, a.max_files)
    elif a.cmd == "resolved":
        try:
            answers = Path(a.answers).read_text(errors="replace") if a.answers else ""
        except OSError:
            answers = ""
        c = json.loads(Path(a.conflicts).read_text())
        res = resolved(a.root, c["files"], answers, c.get("npm", ()), c.get("golden", ()))
    elif a.cmd == "merge-tree":
        res = merge_tree(a.root, a.base, a.head)
    elif a.cmd == "merge-comment":
        Path(a.out).write_text(merge_comment(json.loads(Path(a.state).read_text()), a.base,
                                             a.sign, a.marker, a.sha, a.failure))
        return 0
    elif a.cmd == "plan":
        nodes = json.loads(Path(a.threads).read_text())
        msg = Path(a.head_message).read_text() if a.head_message else ""
        try:
            moved = set(Path(a.moved).read_text().splitlines()) if a.moved else set()
        except OSError:
            moved = set()
        skipped = []
        bots = trusted_bots(a.trusted_bots)
        # Commits are messages, or {sha, message, date} objects (the date dates
        # the asks; the sha tells a later head from an earlier one).
        commits = json.loads(Path(a.commits).read_text()) if a.commits else []
        messages = [c if isinstance(c, str) else (c or {}).get("message", "") for c in commits]
        files = Path(a.files).read_text().splitlines() if a.files else []
        cap_why = round_cap(messages, a.max_rounds)
        writers = set(Path(a.writers).read_text().split()) if a.writers else set()
        asks = pr_asks(json.loads(Path(a.asks).read_text()), since_of(commits), writers, skipped) if a.asks else []
        res = plan(nodes, a.head, a.root, msg, moved, skipped, bots, cap_why, writers, asks, files,
                   loop_cap(messages, a.max_rounds),
                   [c["sha"] for c in commits if isinstance(c, dict) and c.get("sha")])
        if skipped and os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
                f.write("".join(f"- skipped {u}: {w}\n" for u, w in skipped))
        try:
            pr_body = Path(a.pr_body).read_text() if a.pr_body else None
        except OSError:
            pr_body = None
        new_body = apply_body(res, pr_body)
        if new_body is not None and a.body_out:
            Path(a.body_out).write_text(new_body)
    elif a.cmd == "nits":
        try:
            writers = set(Path(a.writers).read_text().split()) if a.writers else set()
        except OSError:
            writers = set()
        res = broken_nits(json.loads(Path(a.threads).read_text()), a.head, trusted_bots(a.trusted_bots), writers)
    elif a.cmd == "answers":
        res = lane_answers(a.dir)
    elif a.cmd == "second":
        res = second(json.loads(Path(a.plan).read_text()), read_list(a.agent), a.root)
    elif a.cmd == "gate":
        redo = json.loads(Path(a.second).read_text()) if a.second and Path(a.second).exists() else None
        res = gate(json.loads(Path(a.plan).read_text()), read_list(a.agent), a.root, redo, read_list(a.second_agent))
    elif a.cmd == "land":
        res = land(json.loads(Path(a.gate).read_text()), a.root, a.onto)
    else:
        doc = json.loads(Path(a.gate).read_text())
        res = report(doc["threads"], a.sha, a.failure, a.sign, a.note, a.body_failure, json.loads(a.signs), a.raced)
    Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Hold two labels on a repository's open pull requests in the state their
rules describe. Run by .github/workflows/pr-labels.yml; it did the job of two
Mergify pull_request_rules, which Mergify removes on 2027-12-31.

  Has Conflict  on while the pull request conflicts with its base, off once it
                does not. The conflict sweep wakes on the label going on.
  fixup-hard    removed once the pull request is green and every review thread
                is resolved: base main, not a draft, no conflict, not from
                dependabot, not labelled `blocked`, `ci-gate / gate` green, no
                red check of any kind, no unresolved thread, no review asking
                for changes. Never added here; a fixer session adds it.

Every run reads every open pull request, so a run woken by one event also
catches what an earlier, missed event left behind.

usage: pr_labels.py owner/repo [--dry-run]
"""
import json
import subprocess
import sys
import time

CONFLICT = "Has Conflict"
FIXUP = "fixup-hard"
GATE = "ci-gate / gate"
RED = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}

QUERY = """
query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: OPEN, first: 50, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number isDraft mergeable baseRefName
        author { login }
        labels(first: 50) { nodes { name } }
        reviewThreads(first: 100) { pageInfo { hasNextPage } nodes { isResolved } }
        latestOpinionatedReviews(first: 50) { nodes { state } }
        commits(last: 1) { nodes { commit { statusCheckRollup { contexts(first: 100) { pageInfo { hasNextPage } nodes {
          __typename
          ... on CheckRun { name conclusion }
          ... on StatusContext { context state }
        } } } } } }
      }
    }
  }
}"""


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def open_prs(repo):
    owner, name = repo.split("/")
    prs, after = [], None
    while True:
        args = ["api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"]
        if after:
            args += ["-f", f"after={after}"]
        page = json.loads(gh(*args))["data"]["repository"]["pullRequests"]
        prs += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return prs
        after = page["pageInfo"]["endCursor"]


def read(repo, tries=6, wait=10):
    """GitHub works out mergeability lazily: a pull request reads UNKNOWN until
    someone asks, and the asking starts the work. Ask again until it settles."""
    for _ in range(tries):
        prs = open_prs(repo)
        if not any(p["mergeable"] == "UNKNOWN" for p in prs):
            return prs
        time.sleep(wait)
    return prs


def contexts(pr):
    rollup = (pr["commits"]["nodes"] or [{}])[0].get("commit", {}).get("statusCheckRollup") or {}
    return rollup.get("contexts") or {}


def checks(pr):
    out = {}
    for c in contexts(pr).get("nodes", []):
        key, val = (c["name"], c["conclusion"] or "PENDING") if c["__typename"] == "CheckRun" else (c["context"], c["state"])
        if out.get(key) not in RED:  # two runs with one name: a green one never hides a red one
            out[key] = val
    return out


def truncated(pr):
    """More threads or checks than one page holds: judged unseen, so not done."""
    return (pr["reviewThreads"].get("pageInfo", {}).get("hasNextPage")
            or contexts(pr).get("pageInfo", {}).get("hasNextPage"))


def fixup_done(pr):
    labels = {l["name"] for l in pr["labels"]["nodes"]}
    ran = checks(pr)
    return (not truncated(pr)
            and pr["baseRefName"] == "main"
            and not pr["isDraft"]
            and pr["mergeable"] == "MERGEABLE"
            and (pr["author"] or {}).get("login") != "dependabot"
            and "blocked" not in labels
            and ran.get(GATE) == "SUCCESS"
            and not any(v in RED for v in ran.values())
            and all(t["isResolved"] for t in pr["reviewThreads"]["nodes"])
            and not any(r["state"] == "CHANGES_REQUESTED" for r in pr["latestOpinionatedReviews"]["nodes"]))


def plan(prs):
    """(number, verb, label) for each change the rules call for."""
    for pr in prs:
        labels = {l["name"] for l in pr["labels"]["nodes"]}
        if pr["mergeable"] == "CONFLICTING" and CONFLICT not in labels:
            yield pr["number"], "add", CONFLICT
        if pr["mergeable"] == "MERGEABLE" and CONFLICT in labels:
            yield pr["number"], "remove", CONFLICT
        if FIXUP in labels and fixup_done(pr):
            yield pr["number"], "remove", FIXUP


def apply(repo, number, verb, label):
    if verb == "add":
        # The issues API creates a label the repository lacks; `gh pr edit` would refuse.
        gh("api", f"repos/{repo}/issues/{number}/labels", "-f", f"labels[]={label}")
    else:
        gh("api", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/{label.replace(' ', '%20')}")


def main(argv):
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__.strip().splitlines()[-1])
    repo, dry = argv[0], "--dry-run" in argv
    for number, verb, label in plan(read(repo)):
        print(f"#{number}: {verb} {label}{' (dry run)' if dry else ''}")
        if not dry:
            try:
                apply(repo, number, verb, label)
            except subprocess.CalledProcessError as e:
                print(f"::warning::#{number}: {verb} {label} failed: {e.stderr.strip()}")


if __name__ == "__main__":
    main(sys.argv[1:])

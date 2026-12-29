#!/usr/bin/env python3
"""Count the open pull requests of the owner's public repos by state.

Prints a JSON object with one entry per public, non-archived repository:

    {"SomeRepo": {"ready": 1, "in_progress": 0, "failed": 2}, ...}

Drafts are left out; every other open pull request is counted exactly once:
  * failed: a check failed, or there is a merge conflict,
  * ready: all checks passed, no conflict, and no review is outstanding,
  * in_progress: everything else, including pull requests without any checks.

This asks for the check results themselves. GitHub's search (`status:success`)
lists many pull requests with only green checks as pending.

The data is fetched with `gh api`, so GH_TOKEN must be set. Only public
repositories are queried, so private names never reach the output.
"""

import json
import os
import subprocess
import sys
import time

QUERY = """
query($owner: String!, $endCursor: String) {
  repositoryOwner(login: $owner) {
    repositories(first: 50, after: $endCursor, privacy: PUBLIC,
                 ownerAffiliations: OWNER) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        isArchived
        pullRequests(states: OPEN, first: 100) {
          totalCount
          nodes {
            number
            isDraft
            mergeable
            reviewDecision
            commits(last: 1) {
              nodes { commit { statusCheckRollup { state } } }
            }
          }
        }
      }
    }
  }
}
"""

# GitHub works out `mergeable` in the background and says UNKNOWN until then.
ATTEMPTS = 5
WAIT_SECONDS = 5


def fetch(owner):
    """All public, non-archived repositories with their open pull requests."""
    out = subprocess.run(
        ["gh", "api", "graphql", "--paginate",
         "-f", "query=" + QUERY, "-f", "owner=" + owner,
         "--jq", ".data.repositoryOwner.repositories.nodes[]"],
        check=True, stdout=subprocess.PIPE, text=True,
    ).stdout
    repos = [json.loads(line) for line in out.splitlines() if line.strip()]
    return [r for r in repos if not r["isArchived"]]


def pull_requests(repo):
    return [p for p in repo["pullRequests"]["nodes"] if not p["isDraft"]]


def classify(pr):
    rollup = pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
    checks = rollup["state"] if rollup else None
    if checks in ("FAILURE", "ERROR") or pr["mergeable"] == "CONFLICTING":
        return "failed"
    if (checks == "SUCCESS" and pr["mergeable"] == "MERGEABLE"
            and pr["reviewDecision"] in (None, "", "APPROVED")):
        return "ready"
    return "in_progress"


def main():
    owner = os.environ.get("REPO_OWNER") or os.environ["GITHUB_REPOSITORY_OWNER"]
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(WAIT_SECONDS)
        repos = fetch(owner)
        if all(p["mergeable"] != "UNKNOWN" for r in repos for p in pull_requests(r)):
            break

    counts = {}
    for repo in sorted(repos, key=lambda r: r["name"].lower()):
        if repo["pullRequests"]["totalCount"] > len(repo["pullRequests"]["nodes"]):
            print("::warning::%s: only the first 100 pull requests are counted"
                  % repo["name"], file=sys.stderr)
        count = {"ready": 0, "in_progress": 0, "failed": 0}
        for pr in pull_requests(repo):
            count[classify(pr)] += 1
        counts[repo["name"]] = count
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()

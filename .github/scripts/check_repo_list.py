#!/usr/bin/env python3
"""Check the repository table in README.md against the owner's public repos.

Fails if the table
  * misses a public, non-archived, non-fork repository,
  * lists a repository that is private, archived or gone, or
  * is not sorted alphabetically (case-insensitive).

The repository list is fetched with `gh api`, so GH_TOKEN must be set. Only
public repositories are queried, so private names never reach the output.
"""

import json
import os
import re
import subprocess
import sys

BEGIN = "<!-- BEGIN repositories"
END = "<!-- END repositories -->"


def table_repos(readme, owner):
    start, end = readme.find(BEGIN), readme.find(END)
    if start < 0 or end < start:
        sys.exit("README.md: repository block markers not found")
    row = re.compile(
        r"^\|\s*\[([^\]]+)\]\(https://github\.com/%s/([^)/]+)\)" % re.escape(owner),
        re.IGNORECASE,
    )
    names = []
    for line in readme[start:end].splitlines():
        m = row.match(line)
        if m:
            if m.group(1) != m.group(2):
                print("::error::Link text %r does not match URL %r" % m.groups())
            names.append(m.group(2))
    return names


def public_repos(owner):
    out = subprocess.run(
        ["gh", "api", "--paginate", "--jq", ".[]",
         "users/%s/repos?type=owner&per_page=100" % owner],
        check=True, capture_output=True, text=True,
    ).stdout
    repos = [json.loads(line) for line in out.splitlines() if line.strip()]
    return {r["name"]: r for r in repos if r["visibility"] == "public"}


def main():
    owner = os.environ.get("REPO_OWNER") or os.environ["GITHUB_REPOSITORY_OWNER"]
    with open("README.md", encoding="utf-8") as f:
        listed = table_repos(f.read(), owner)

    public = public_repos(owner)
    expected = {n for n, r in public.items() if not r["archived"] and not r["fork"]}

    errors = []
    lower = {n.lower(): n for n in listed}
    for name in sorted(expected, key=str.lower):
        if name.lower() not in lower:
            errors.append("Missing public repository: %s" % name)
    by_lower = {n.lower(): r for n, r in public.items()}
    for name in listed:
        repo = by_lower.get(name.lower())
        if repo is None:
            errors.append("Listed repository is private or does not exist: %s" % name)
        elif repo["archived"]:
            errors.append("Listed repository is archived: %s" % name)
        elif repo["fork"]:
            errors.append("Listed repository is a fork: %s" % name)
    dupes = {n for n in listed if [x.lower() for x in listed].count(n.lower()) > 1}
    for name in sorted(dupes):
        errors.append("Repository listed more than once: %s" % name)
    if listed != sorted(listed, key=str.lower):
        errors.append("Table is not sorted alphabetically. Expected order: %s"
                      % ", ".join(sorted(listed, key=str.lower)))

    for e in errors:
        print("::error file=README.md::%s" % e)
    if errors:
        return 1
    print("README.md lists all %d public repositories in order." % len(expected))
    return 0


if __name__ == "__main__":
    sys.exit(main())

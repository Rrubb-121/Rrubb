#!/usr/bin/env python3
"""Commit indexes and generated depictions from the exact tree the job built."""

import os
import sys
from pathlib import Path

from github_repo import BranchMoved, Repository

INDEX_FILES = ("Packages", "Packages.gz", "Packages.bz2", "Release")


def without_date(data):
    return [line for line in data.splitlines() if not line.startswith(b"Date: ")]


def publish(repo, root, expected):
    if repo.head() != expected:
        raise BranchMoved
    snapshot = repo.snapshot(expected)
    files = {name: (root / name).read_bytes() for name in INDEX_FILES}
    changes = snapshot.changes(files)
    if set(changes) == {"Release"} and "Release" in snapshot.files:
        if without_date(repo.read(snapshot, "Release")) == without_date(files["Release"]):
            changes.clear()
    for path in (root / "depictions").glob("*.json"):
        changes[path.relative_to(root).as_posix()] = path.read_bytes()
    result = repo.commit(snapshot, changes, "Rebuild APT index and versioned Sileo details")
    print(f"Index ready at {result}")


if __name__ == "__main__":
    try:
        publish(Repository(), Path(sys.argv[1]), os.environ.get("SOURCE_SHA") or os.environ["GITHUB_SHA"])
    except BranchMoved:
        print("The source changed during this build. Rebuild the latest main.")
        sys.exit(75)

#!/usr/bin/env python3
"""Publish generated APT index files without a Git object-format dependency."""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path


INDEX_FILES = ("Packages", "Packages.gz", "Packages.bz2", "Release")


def request_json(url: str, token: str, method: str = "GET", payload: dict | None = None):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Rrubb-APT-index-workflow",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json; charset=utf-8"
        data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as response:
        return json.load(response)


def main() -> None:
    root = Path(sys.argv[1]).resolve()
    repository = os.environ["GITHUB_REPOSITORY"]
    expected_sha = os.environ["GITHUB_SHA"]
    token = os.environ["GITHUB_TOKEN"]
    api = f"https://api.github.com/repos/{repository}"

    ref = request_json(f"{api}/git/ref/heads/main", token)
    if ref["object"]["sha"] != expected_sha:
        print("main advanced after this workflow started, leaving index publication to the newer run")
        return

    current_commit = request_json(f"{api}/git/commits/{expected_sha}", token)
    tree_entries = []
    for relative_path in INDEX_FILES:
        content = (root / relative_path).read_bytes()
        blob = request_json(
            f"{api}/git/blobs",
            token,
            method="POST",
            payload={"content": base64.b64encode(content).decode("ascii"), "encoding": "base64"},
        )
        tree_entries.append(
            {"path": relative_path, "mode": "100644", "type": "blob", "sha": blob["sha"]}
        )

    updated_tree = request_json(
        f"{api}/git/trees",
        token,
        method="POST",
        payload={"base_tree": current_commit["tree"]["sha"], "tree": tree_entries},
    )
    updated_commit = request_json(
        f"{api}/git/commits",
        token,
        method="POST",
        payload={
            "message": "Rebuild APT package index",
            "tree": updated_tree["sha"],
            "parents": [expected_sha],
        },
    )

    try:
        request_json(
            f"{api}/git/refs/heads/main",
            token,
            method="PATCH",
            payload={"sha": updated_commit["sha"], "force": False},
        )
    except urllib.error.HTTPError:
        latest_ref = request_json(f"{api}/git/ref/heads/main", token)
        if latest_ref["object"]["sha"] != expected_sha:
            print("main advanced while publishing, leaving index publication to the newer run")
            return
        raise

    print(f"Published APT index commit {updated_commit['sha']}")


if __name__ == "__main__":
    main()

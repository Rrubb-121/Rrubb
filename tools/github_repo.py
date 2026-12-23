"""Small GitHub Git Data client shared by the Rrubb publisher and its index job."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "Rrubb-121/Rrubb"
API = f"https://api.github.com/repos/{REPOSITORY}"
PAGES = "https://rrubb-121.github.io/Rrubb/"


class BranchMoved(Exception):
    """A different commit won the race to update main."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def github_token() -> str:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    result = subprocess.run(
        ["git", "-c", "credential.interactive=false", "credential", "fill"],
        input=f"protocol=https\nhost=github.com\npath={REPOSITORY}.git\n\n",
        cwd=Path.home(), capture_output=True, text=True, timeout=30,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"},
    )
    for line in result.stdout.splitlines():
        if line.startswith("password=") and line[9:]:
            return line[9:]
    raise RuntimeError("请先使用 Git Credential Manager 登录 GitHub。")


@dataclass(frozen=True)
class Snapshot:
    head: str
    tree: str
    files: dict[str, str]

    def blob_id(self, data: bytes) -> str:
        # Existing GitHub repositories can use either Git object format.
        algorithm = "sha256" if len(self.tree) == 64 else "sha1"
        digest = hashlib.new(algorithm, f"blob {len(data)}\0".encode())
        digest.update(data)
        return digest.hexdigest()

    def changes(self, updates: dict[str, bytes | str | None]) -> dict:
        changes = {}
        for path, value in updates.items():
            oid = self.blob_id(value) if isinstance(value, bytes) else value
            if self.files.get(path) != oid:
                changes[path] = value
        return changes


class Repository:
    def __init__(self):
        self._opener = build_opener(NoRedirect())
        self._token = github_token()
        self._blobs = {}
        self._uploaded = set()

    def request(self, path, method="GET", payload=None):
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + self._token,
            "User-Agent": "Rrubb-Publisher",
            "X-GitHub-Api-Version": "2022-11-28",
            "Cache-Control": "no-cache",
        }
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = Request(API + path, headers=headers, data=body, method=method)
        for attempt in range(3):
            try:
                with self._opener.open(request, timeout=45) as response:
                    return json.load(response)
            except (URLError, TimeoutError, ConnectionError) as exc:
                if method == "PATCH" or attempt == 2:
                    raise
                if isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504):
                    raise
                time.sleep(2 ** attempt)

    def head(self):
        return self.request("/git/ref/heads/main")["object"]["sha"]

    def snapshot(self, head=None):
        head = head or self.head()
        if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", head):
            raise ValueError("需要完整的 Git 提交 ID。")
        tree = self.request("/git/commits/" + head)["tree"]["sha"]
        listing = self.request(f"/git/trees/{tree}?recursive=1")
        if listing["truncated"] or listing["sha"] != tree:
            raise RuntimeError("GitHub 文件清单不完整，请稍后重试。")
        files = {e["path"]: e["sha"] for e in listing["tree"] if e["type"] == "blob"}
        return Snapshot(head, tree, files)

    def read(self, snapshot, path):
        oid = snapshot.files[path]
        if oid not in self._blobs:
            blob = self.request("/git/blobs/" + oid)
            data = base64.b64decode(blob["content"])
            if snapshot.blob_id(data) != oid:
                raise RuntimeError(f"GitHub 文件校验失败 {path}")
            self._blobs[oid] = data
        return self._blobs[oid]

    def _upload(self, snapshot, data):
        oid = snapshot.blob_id(data)
        if oid not in self._uploaded and oid not in snapshot.files.values():
            encoded = base64.b64encode(data).decode("ascii")
            result = self.request("/git/blobs", "POST", {"encoding": "base64", "content": encoded})
            if result["sha"] != oid:
                raise RuntimeError("GitHub 上传后内容校验失败。")
            self._uploaded.add(oid)
        return oid

    def commit(self, snapshot, updates, message):
        """Stage immutable blobs, then publish one non-forced, fast-forward commit."""
        entries = []
        for path, value in snapshot.changes(updates).items():
            if isinstance(value, bytes):
                value = self._upload(snapshot, value)
            elif value is not None and value not in snapshot.files.values():
                raise ValueError(f"目标文件引用无效 {path}")
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": value})
        if not entries:
            return snapshot.head
        tree = self.request("/git/trees", "POST", {"base_tree": snapshot.tree, "tree": entries})
        commit = self.request("/git/commits", "POST", {
            "message": message, "tree": tree["sha"], "parents": [snapshot.head],
        })["sha"]
        # If the connection drops after GitHub accepts the update, read main
        # before retrying. A concurrent update must never be force-pushed away.
        for attempt in range(3):
            try:
                self.request("/git/refs/heads/main", "PATCH", {"sha": commit, "force": False})
                return commit
            except (URLError, TimeoutError, ConnectionError) as exc:
                current = self.head()
                if current == commit:
                    return commit
                if current != snapshot.head:
                    raise BranchMoved from exc
                if attempt == 2 or (isinstance(exc, HTTPError) and exc.code < 500):
                    raise
                time.sleep(2 ** attempt)

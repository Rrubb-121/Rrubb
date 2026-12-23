#!/usr/bin/env python3
"""Publish one Rrubb package or edit its Sileo information without a checkout."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from github_repo import BranchMoved, PAGES, Repository, Snapshot
from rrubb_package import (
    CATEGORIES, CONTROL_CENTER, Deb, check_id, edit_documents, json_bytes,
    log_sections, log_tag, package_files, package_rows, plan_files, version_key,
)


def read_object(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} 必须是 JSON 对象。")
    return value


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", help="Package 标识，上传时自动从 deb 读取")
    parser.add_argument("--show", action="store_true", help="只读，显示版本、详情及基准提交")
    parser.add_argument("--verify", action="store_true", help="只读，核对线上索引、详情及所选包")
    parser.add_argument("--base", help="编辑所依据的提交，由 --show 提供")
    parser.add_argument("--deb", type=Path, action="append", default=[], help="同一包的各架构可重复传入")
    parser.add_argument("--category", choices=CATEGORIES, help="新包默认自用，单独指定时移动该包的所有版本")
    parser.add_argument("--keep-version", action="append", default=[], help="额外保留的完整版本号，可重复")
    parser.add_argument("--keep-previous-versions", action="store_true", help="保留全部旧版")
    parser.add_argument("--remove-version", action="append", default=[], help="按索引中的完整版本号移除，可重复")
    parser.add_argument("--architecture", help="仅移除所选架构")
    parser.add_argument("--metadata-file", type=Path, help="仅含待修改字段的 JSON 对象")
    parser.add_argument("--depiction-file", type=Path, help="完整 Sileo 详情 JSON，需 --base")
    parser.add_argument("--description", help="软件包索引中的中文简介")
    parser.add_argument("--details-file", type=Path, help="UTF-8 Markdown，仅替换详情标签正文")
    parser.add_argument("--log-file", type=Path, help="UTF-8 Markdown，单个版本的更新正文")
    parser.add_argument("--log-version", help="日志版本，如 v35-1")
    parser.add_argument("--log-title", help="版本号后的标题文字")
    parser.add_argument("--edit-stdin", action="store_true", help="从标准输入读取 UTF-8 JSON，可含 metadata、details、log")
    parser.add_argument("--message", help="提交说明")
    parser.add_argument("--dry-run", action="store_true", help="仅预览变更清单")
    parser.add_argument("--timeout", type=int, default=900, help="等待索引及 Pages 的秒数")
    args = parser.parse_args(argv)
    inline = json.loads(sys.stdin.buffer.read().decode("utf-8-sig")) if args.edit_stdin else {}
    if not isinstance(inline, dict) or set(inline) - {"metadata", "details", "log"}:
        parser.error("输入对象仅支持 metadata、details、log")
    if args.edit_stdin and (args.metadata_file or args.details_file or args.log_file):
        parser.error("--edit-stdin 与正文文件参数请选择一种")
    has_log = args.log_file is not None or "log" in inline
    if has_log != bool(args.log_version) or (args.log_title and not has_log):
        parser.error("--log-file 与 --log-version 必须一起使用")
    if args.depiction_file and (not args.base or has_log or args.details_file or "details" in inline):
        parser.error("完整详情 JSON 需要 --base，不能和局部编辑混用")
    if args.remove_version and (args.deb or args.category):
        parser.error("指定删除版本时请单独执行")
    if args.architecture and not args.remove_version:
        parser.error("--architecture 仅与 --remove-version 一起使用")
    if (args.keep_version or args.keep_previous_versions) and not args.deb:
        parser.error("版本保留参数仅用于发布 deb")
    if args.timeout <= 0:
        parser.error("等待时间必须大于零")
    edits = any([args.deb, args.category, args.remove_version, args.metadata_file, args.depiction_file, inline,
                 args.details_file, args.log_file, args.description is not None])
    if sum([args.show, args.verify, edits]) != 1:
        parser.error("请选择 --show、--verify 或指定发布内容")
    args.metadata = read_object(args.metadata_file) if args.metadata_file else inline.get("metadata", {})
    args.depiction = read_object(args.depiction_file) if args.depiction_file else None
    args.details = args.details_file.read_text(encoding="utf-8-sig").strip() if args.details_file else inline.get("details")
    args.log = args.log_file.read_text(encoding="utf-8-sig").strip() if args.log_file else inline.get("log")
    if not isinstance(args.metadata, dict):
        parser.error("metadata 应为 JSON 对象")
    for key in ("details", "log", "description"):
        value = getattr(args, key)
        if (key in inline or value is not None) and (not isinstance(value, str) or not value.strip()):
            parser.error(f"{key} 需要非空文本")
    return args


@dataclass
class State:
    snapshot: Snapshot
    package: str
    rows: dict
    metadata: dict
    depiction: dict

    @property
    def metadata_path(self):
        return f"metadata/{self.package}.json"

    @property
    def depiction_path(self):
        return f"depictions/{self.package}.json"

    @classmethod
    def read(cls, repo, snapshot, package):
        def document(directory):
            path = f"{directory}/{package}.json"
            return json.loads(repo.read(snapshot, path)) if path in snapshot.files else {}

        return cls(snapshot, package, package_rows(repo.read(snapshot, "Packages"), package),
                   document("metadata"), document("depictions"))

    def indexed(self):
        files = package_files(self.snapshot, self.package)
        return set(files).issubset(self.rows) and self.rows.keys() <= self.snapshot.files.keys()

    def show(self):
        fields = ("Version", "Architecture", "Section", "Size", "SHA256")
        return {"base": self.snapshot.head, "Package": self.package, "indexed": self.indexed(),
                "versions": {p: {k: row.get(k) for k in fields} for p, row in self.rows.items()},
                "metadata": self.metadata, "depiction": self.depiction}


def markdown(document, tab):
    return [v.get("markdown", "") for t in document.get("tabs", []) if t.get("tabname") == tab
            for v in t.get("views", []) if v.get("class") == "DepictionMarkdownView"]


def log_entry(document, version):
    key = version.lower().removeprefix("v")
    return [s.strip() for text in markdown(document, "更新日志") for s in log_sections(text) if log_tag(s) == key]


def check_conflicts(args, base, state, changes, meta, detail):
    """Reapply disjoint edits, but never overwrite another edit to the same field."""
    def compare(label, old, now, wanted):
        if now != old and now != wanted:
            raise RuntimeError(f"{label} 已被另一会话修改，请重新 --show 并合并后提交。")

    for path, content in changes.items():
        wanted = state.snapshot.blob_id(content) if isinstance(content, bytes) else content
        compare(path, base.snapshot.files.get(path), state.snapshot.files.get(path), wanted)
    for key in meta:
        if meta[key] != state.metadata.get(key):
            compare(key, base.metadata.get(key), state.metadata.get(key), meta[key])
    if args.depiction is not None:
        compare("详情 JSON", base.depiction, state.depiction, detail)
    if args.details is not None:
        compare("介绍", *(markdown(doc, "详情") for doc in (base.depiction, state.depiction, detail)))
    if args.log is not None:
        compare("更新日志", *(log_entry(doc, args.log_version) for doc in (base.depiction, state.depiction, detail)))


def plan(args, base, state, debs):
    if not state.rows and not debs and not args.remove_version:
        raise ValueError(f"源中未找到 {args.package}，请先核对 Package。")
    changes, expected = plan_files(args, state.snapshot, state.rows, debs)
    latest = max((r["Version"] for r in expected.values()), key=version_key, default=None)
    meta, detail = edit_documents(args, state.metadata, state.depiction, latest, bool(debs))
    if base.snapshot.head != state.snapshot.head:
        check_conflicts(args, base, state, changes, meta, detail)
    if meta != state.metadata:
        changes[state.metadata_path] = json_bytes(meta)
    if detail != state.depiction:
        changes[state.depiction_path] = json_bytes(detail)
    if state.package == CONTROL_CENTER and latest and detail:
        tag = latest.rsplit(".", 1)[-1]
        if tag.startswith("v") and (state.depiction_path in changes or debs or args.remove_version):
            changes[f"depictions/{state.package}-{tag}.json"] = json_bytes(detail)
    return state.snapshot.changes(changes), expected, meta, detail


def online(path):
    url = PAGES + quote(path, safe="/.-_~") + "?rrubb=" + str(time.time_ns())
    return urlopen(Request(url, headers={"Cache-Control": "no-cache"}), timeout=35)


def fetch(path):
    with online(path) as response:
        return response.read()


def check_download(path, row):
    digest = hashlib.sha256()
    with online(path) as response:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest() == row["SHA256"]


def release_matches(release, packages):
    section = release.decode().partition("\nSHA256:\n")[2]
    expected = [hashlib.sha256(packages).hexdigest(), str(len(packages)), "Packages"]
    return any(line.split() == expected for line in section.splitlines() if line.startswith(" "))


def index_matches(rows, expected, meta):
    if set(rows) != set(expected):
        return False
    latest = max((row["Version"] for row in rows.values()), key=version_key, default="")
    for path, row in rows.items():
        for key in ("Version", "Architecture", "Section", "Size", "SHA256"):
            if row.get(key) != expected[path].get(key):
                return False
        for key, value in meta.items():
            if key == "Section":
                continue
            if key == "Description":
                value = value.replace("自动对应版本号", latest)
            if key == "Name" and path.endswith("_roothide.deb") and row["Package"] == CONTROL_CENTER:
                value = value.removesuffix(" (RootHide)") + " (RootHide)"
            if (row.get(key) or "").rstrip() != value.rstrip():
                return False
    return True


def verify(args, expected, meta, detail, paths, *, repo=None, head=None, debs=()):
    deadline = time.monotonic() + args.timeout
    reason = "等待部署"
    while True:
        try:
            packages = fetch("Packages")
            rows = package_rows(packages, args.package)
            if not index_matches(rows, expected, meta):
                reason = "Packages 版本、文件、分类、简介或校验值暂未同步"
            elif not release_matches(fetch("Release"), packages):
                reason = "Release 与 Packages 暂未同步"
            elif meta and json.loads(fetch(f"metadata/{args.package}.json")) != meta:
                reason = "metadata 暂未同步"
            elif detail and json.loads(fetch(f"depictions/{args.package}.json")) != detail:
                reason = "Sileo 详情暂未同步"
            elif any(not check_download(p, rows[p]) for p in paths):
                reason = "下载的 deb 与索引校验值不一致"
            else:
                print(f"Pages 验证通过，{args.package} 共 {len(rows)} 条索引，本次核对了 {len(paths)} 个 deb 的 SHA-256。")
                return

            # Pages can skip an intermediate deployment. A later publication is
            # acceptable only if replaying our edit would change nothing.
            if repo is not None and (current := repo.head()) != head:
                latest = State.read(repo, repo.snapshot(current), args.package)
                if latest.indexed():
                    pending, new_rows, new_meta, new_detail = plan(args, latest, latest, debs)
                    if pending or not set(paths).issubset(new_rows):
                        raise RuntimeError(
                            f"提交后 {args.package} 又被修改。请先用 --show 检查最新版本和资料。"
                        )
                    expected, meta, detail = new_rows, new_meta, new_detail
                head = current
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            reason = str(exc)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Pages 验证超时，{reason}。可重试 --verify --package {args.package}")
        time.sleep(min(10, remaining))


def run(args):
    debs = [Deb.read(p) for p in args.deb]
    args.package = check_id(args.package or (debs[0].package if debs else None))
    if any(deb.package != args.package or deb.version != debs[0].version for deb in debs):
        raise ValueError("同一次上传请使用同一 Package 和版本的不同架构。")
    if len({deb.architecture for deb in debs}) != len(debs):
        raise ValueError("同一次上传的架构重复。")
    repo = Repository()
    base = None
    if args.base:
        base = State.read(repo, repo.snapshot(args.base), args.package)
    deadline = time.monotonic() + args.timeout
    while True:
        state = State.read(repo, repo.snapshot(), args.package)
        if args.show:
            print(json.dumps(state.show(), ensure_ascii=False, indent=2))
            return
        if not state.indexed():
            if args.dry_run or time.monotonic() >= deadline:
                raise RuntimeError("上一批同包变动还在生成索引，请检查 GitHub Actions。")
            time.sleep(8)
            continue
        if args.verify:
            if not state.rows:
                raise ValueError("源中未找到所选 Package。")
            verify(args, state.rows, state.metadata, state.depiction, list(state.rows))
            return
        base = base or state
        changes, expected, meta, detail = plan(args, base, state, debs)
        print(f"基准 {state.snapshot.head}")
        for path, value in changes.items():
            print("移除" if value is None else "写入", path)
        if args.dry_run:
            print(f"预览完成，涉及 {len(changes)} 个文件。")
            return
        try:
            message = args.message or f"更新 {args.package}" + (f" {debs[0].version}" if debs else "")
            commit = repo.commit(state.snapshot, changes, message)
            break
        except BranchMoved:
            if time.monotonic() >= deadline:
                raise RuntimeError("源持续更新，请重新执行。") from None
            print("main 已更新，正在合并独立变更。", flush=True)
    print("已提交" if changes else "内容已同步", commit, flush=True)
    paths = {p for p in changes if p.endswith(".deb") and p in expected}
    paths.update(p for p in expected if any(Path(p).name == deb.name for deb in debs))
    verify(args, expected, meta, detail, sorted(paths), repo=repo, head=commit, debs=debs)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        run(arguments())
    except HTTPError as exc:
        sys.exit(f"GitHub 或 Pages 请求失败，HTTP {exc.code} {exc.reason}")
    except (RuntimeError, ValueError, OSError) as exc:
        sys.exit(str(exc))

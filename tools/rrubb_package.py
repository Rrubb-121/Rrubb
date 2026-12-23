"""Rrubb package metadata, version retention and Sileo detail edits."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import runpy
from dataclasses import dataclass
from pathlib import Path

from github_repo import PAGES

# Use the exact same Debian control parser as the GitHub Actions indexer.
_index = runpy.run_path(str(Path(__file__).with_name("build-apt-index.py")))
version_key = _index["version_sort_key"]
replace_version = _index["replace_version_placeholder"]
SECTIONS = {"self-use": "自用", "plugins": "Tweaks"}
CATEGORIES = {"自用": "self-use", "插件": "plugins", "plugins": "plugins", "self-use": "self-use"}
CONTROL_CENTER = "com.evgeniy558.controlcenter18"
KEEP_REFRESH = "com.rrubb.controlcenterkeeprefresh"


def check_id(package):
    if not package or not re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", package):
        raise ValueError("请指定有效的 Debian Package 标识符。")
    return package


def package_rows(data: bytes, package: str):
    rows = {}
    for stanza in data.decode("utf-8").replace("\r\n", "\n").split("\n\n"):
        fields = {}
        key = None
        for line in stanza.splitlines():
            if line.startswith((" ", "\t")) and key:
                fields[key] += "\n" + ("" if line == " ." else line[1:])
            elif ":" in line:
                key, value = line.split(":", 1)
                fields[key] = value.lstrip()
        if fields.get("Package") == package:
            rows[fields["Filename"].removeprefix("./")] = fields
    return rows


@dataclass(frozen=True)
class Deb:
    name: str
    data: bytes
    package: str
    version: str
    architecture: str

    @classmethod
    def read(cls, path):
        if path.suffix != ".deb" or not path.is_file():
            raise ValueError(f"找不到 deb 文件 {path}")
        data = path.read_bytes()
        fields = dict(_index["read_control_bytes"](data, path.name))
        package = check_id(fields["Package"])
        version = fields["Version"]
        arch = fields["Architecture"]
        if not version or not arch or not path.name.startswith(f"{package}_{version}_"):
            raise ValueError(f"文件名应以 {package}_{version}_ 开头，实际架构为 {arch}。")
        suffix = path.name[len(package) + len(version) + 2:]
        named_arch = re.match(r"(iphoneos-arm64e|iphoneos-arm64|iphoneos-arm|all)(?=[_.+(-])", suffix)
        if named_arch and named_arch.group(1) != arch:
            raise ValueError(f"{path.name} 与实际架构 {arch} 不符。")
        return cls(path.name, data, package, version, arch)

    def fields(self, category):
        return {
            "Version": self.version, "Architecture": self.architecture,
            "Section": SECTIONS[category], "Size": str(len(self.data)),
            "SHA256": hashlib.sha256(self.data).hexdigest(),
        }


def package_files(snapshot, package):
    return {p: oid for p, oid in snapshot.files.items()
            if p.startswith("pool/") and p.endswith(".deb") and Path(p).name.startswith(package + "_")}


def plan_files(args, snapshot, rows, debs):
    """Return path mutations and the expected index rows, without reading existing debs."""
    expected = dict(rows)
    changes = {}
    package = args.package
    category = CATEGORIES.get(args.category, "self-use")
    if args.remove_version:
        for path, row in rows.items():
            if row["Version"] in args.remove_version and (
                not args.architecture or row["Architecture"] == args.architecture
            ):
                changes[path] = None
                del expected[path]
        return changes, expected

    if not debs:
        if args.category:
            for path, row in rows.items():
                target = f"pool/{category}/{Path(path).name}"
                if path == target:
                    continue
                if target in snapshot.files or target in changes:
                    raise ValueError(f"目标目录存在同名包 {target}")
                changes[path] = None
                changes[target] = snapshot.files[path]
                del expected[path]
                expected[target] = {**row, "Section": SECTIONS[category], "Filename": target}
        return changes, expected

    keep = set(args.keep_version) | {"1.0.1"}
    if package == KEEP_REFRESH:
        keep.add("1.1.1")
    keep_all = args.keep_previous_versions or package == CONTROL_CENTER
    for deb in debs:
        target = f"pool/{category}/{deb.name}"
        if target in snapshot.files and target not in rows:
            raise ValueError(f"目标文件尚未进入索引或属于其他 Package {target}")
        for path, row in rows.items():
            if row["Architecture"] != deb.architecture:
                continue
            version = row["Version"]
            # Only supersede the uploaded architecture. Keep the other build usable.
            if version != deb.version and (
                keep_all or version in keep or version_key(version) >= version_key(deb.version)
            ):
                continue
            if path != target:
                changes[path] = None
                expected.pop(path, None)
        changes[target] = deb.data
        expected[target] = deb.fields(category)
    return changes, expected


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def markdown_view(depiction, tab_name):
    tabs = depiction.setdefault("tabs", [])
    matches = [t for t in tabs if t.get("tabname") == tab_name]
    if not matches:
        tab = {"tabname": tab_name, "class": "DepictionStackView", "views": []}
        tabs.append(tab)
    elif len(matches) == 1:
        tab = matches[0]
    else:
        raise ValueError(f"存在多个{tab_name}标签，请指定完整详情 JSON。")
    views = tab.setdefault("views", [])
    markdown = [v for v in views if v.get("class") == "DepictionMarkdownView"]
    if not markdown:
        view = {"class": "DepictionMarkdownView", "markdown": ""}
        views.insert(0, view)
        return view
    if len(markdown) > 1:
        raise ValueError(f"{tab_name}包含多个正文块，请指定完整详情 JSON。")
    return markdown[0]


def log_sections(markdown):
    return re.split(r"(?m)(?=^#\s+\S)", markdown)


def log_tag(section):
    match = re.match(r"^#\s+([^\s]+)", section)
    return match.group(1).lower().removeprefix("v") if match else ""


def update_log(existing, version, body, title=None):
    key = version.lower().removeprefix("v")
    if not re.fullmatch(r"[a-z0-9.+:~-]+", key) or not body.strip():
        raise ValueError("更新日志需要版本号及正文。")
    if re.search(r"(?m)^#\s", body) or (title and len(title.splitlines()) != 1):
        raise ValueError("请把标题与正文分开，每次编辑一个版本。")
    sections = log_sections(existing)
    matches = [i for i, section in enumerate(sections) if log_tag(section) == key]
    if len(matches) > 1:
        raise ValueError("该版本存在多个日志标题，请用完整详情 JSON 精确编辑。")
    if matches:
        index = matches[0]
        heading = sections[index].splitlines()[0]
        sections.pop(index)
    else:
        heading = f"# {version} 更新内容"
        index = next((i for i, section in enumerate(sections) if log_tag(section)
                      and version_key(log_tag(section)) < version_key(key)), len(sections))
    if title:
        heading = f"# {version} {title.strip()}"
    sections.insert(index, f"{heading}\n\n{body.strip()}")
    return "\n\n".join(s.rstrip() for s in sections if s.strip())


def edit_documents(args, metadata, depiction, latest, has_debs):
    meta = dict(metadata)
    for key, value in args.metadata.items():
        if key not in _index["OVERRIDE_FIELDS"] or not isinstance(value, str):
            raise ValueError(f"不支持的元数据字段或类型 {key}")
        meta[key] = value
    if args.description is not None:
        meta["Description"] = args.description
    if has_debs or args.category:
        meta["Section"] = SECTIONS[CATEGORIES.get(args.category, "self-use")]
    detail = copy.deepcopy(args.depiction if args.depiction is not None else depiction)
    if args.details is not None or args.log is not None:
        if not detail:
            detail = {"minVersion": "0.1", "class": "DepictionTabView", "tabs": []}
        if args.details is not None:
            markdown_view(detail, "详情")["markdown"] = args.details
        if args.log is not None:
            view = markdown_view(detail, "更新日志")
            view["markdown"] = update_log(view["markdown"], args.log_version, args.log, args.log_title)
    if detail and (args.depiction is not None or args.details is not None or args.log is not None):
        if detail.get("class") != "DepictionTabView" or not isinstance(detail.get("tabs"), list) or not detail["tabs"]:
            raise ValueError("Sileo 详情必须包含有效的 DepictionTabView 及 tabs。")
        url = f"{PAGES}depictions/{args.package}.json"
        if not depiction or not meta.get("SileoDepiction"):
            meta["SileoDepiction"] = url
            meta.setdefault("Depiction", url)
    if detail and latest and (has_debs or args.remove_version or detail != depiction):
        detail = replace_version(detail, latest)
    return meta, detail

#!/usr/bin/env python3
"""Build Debian-style indexes for the Rrubb iOS package source."""

from __future__ import annotations

import bz2
import gzip
import hashlib
import io
import json
import re
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

OVERRIDE_FIELDS = {
    "Name",
    "Description",
    "Author",
    "Maintainer",
    "Section",
    "Icon",
    "Depiction",
    "SileoDepiction",
    "Native-Depiction",
}

PATH_SECTIONS = {
    "self-use": "自用",
    "self": "自用",
    "自用": "自用",
    "plugins": "Tweaks",
    "plugin": "Tweaks",
    "插件": "Tweaks",
}


def read_ar_members(data: bytes):
    if not data.startswith(b"!<arch>\n"):
        raise ValueError("not a Debian ar archive")
    offset = 8
    while offset + 60 <= len(data):
        header = data[offset : offset + 60]
        if header[58:60] != b"\x60\n":
            raise ValueError("invalid ar member header")
        name = header[:16].decode("ascii").strip().rstrip("/")
        size = int(header[48:58].decode("ascii").strip())
        start = offset + 60
        end = start + size
        if end > len(data):
            raise ValueError("truncated ar member")
        yield name, data[start:end]
        offset = end + (size % 2)


def read_control(package_path: Path) -> list[tuple[str, str]]:
    return read_control_bytes(package_path.read_bytes(), package_path.name)


def read_control_bytes(data: bytes, package_path: str) -> list[tuple[str, str]]:
    control_member = next(
        (
            (name, payload)
            for name, payload in read_ar_members(data)
            if name.startswith("control.tar")
        ),
        None,
    )
    if control_member is None:
        raise ValueError(f"{package_path}: control archive is missing")
    control_name, control_archive = control_member
    if control_name.endswith(".zst"):
        try:
            import zstandard
        except ImportError as exc:
            raise RuntimeError(
                "reading control.tar.zst requires the Python 'zstandard' package"
            ) from exc
        control_archive = zstandard.ZstdDecompressor().decompress(control_archive)
    with tarfile.open(fileobj=io.BytesIO(control_archive), mode="r:*") as archive:
        control_member = next(
            (
                member
                for member in archive.getmembers()
                if member.name.lstrip("./") == "control"
            ),
            None,
        )
        if control_member is None:
            raise ValueError(f"{package_path}: control file is missing")
        raw_control = archive.extractfile(control_member).read()

    fields: list[tuple[str, str]] = []
    current_index: int | None = None
    text = raw_control.decode("utf-8", errors="replace").replace("\r\n", "\n")
    for line in text.splitlines():
        if line.startswith((" ", "\t")) and current_index is not None:
            key, value = fields[current_index]
            fields[current_index] = (key, value + "\n" + line)
            continue
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields.append((key, value.lstrip()))
        current_index = len(fields) - 1

    required = {key for key, _ in fields}
    missing = [key for key in ("Package", "Version", "Architecture") if key not in required]
    if missing:
        raise ValueError(f"{package_path}: missing control fields {', '.join(missing)}")
    return fields


def format_field(key: str, value: str) -> list[str]:
    lines = value.splitlines() or [""]
    continuation = [
        " ." if not line else line if line.startswith((" ", "\t")) else " " + line
        for line in lines[1:]
    ]
    return [f"{key}: {lines[0]}", *continuation]


def version_sort_key(version: str) -> tuple[tuple[int, object], ...]:
    parts = re.findall(r"\d+|\D+", version)
    return tuple((1, int(part)) if part.isdigit() else (0, part.lower()) for part in parts)


def latest_package_versions(package_paths: list[Path]) -> dict[str, str]:
    latest: dict[str, str] = {}
    for path in package_paths:
        fields = dict(read_control(path))
        package_name = fields["Package"]
        version = fields["Version"]
        if package_name not in latest or version_sort_key(version) > version_sort_key(latest[package_name]):
            latest[package_name] = version
    return latest


def replace_version_placeholder(value: object, current_version: str) -> object:
    if isinstance(value, str):
        replaced = value.replace("自动对应版本号", current_version)
        return re.sub(
            r"(?m)(当前发布版本：)[^\r\n]+",
            lambda match: match.group(1) + current_version,
            replaced,
        )
    if isinstance(value, list):
        return [replace_version_placeholder(item, current_version) for item in value]
    if isinstance(value, dict):
        return {key: replace_version_placeholder(item, current_version) for key, item in value.items()}
    return value


def synchronize_depiction_versions(root: Path, latest_versions: dict[str, str]) -> None:
    directory = root / "depictions"
    if not directory.exists():
        return
    for path in directory.glob("*.json"):
        package_name = path.stem
        current_version = latest_versions.get(package_name)
        if not current_version:
            continue
        original = path.read_text(encoding="utf-8")
        data = json.loads(original)
        updated = replace_version_placeholder(data, current_version)
        rendered = original
        if updated != data:
            rendered = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
            path.write_text(rendered, encoding="utf-8", newline="\n")
        # Imported debs must keep their own footer when a newer build is published.
        if package_name == "com.evgeniy558.controlcenter18":
            tag = current_version.rsplit(".", 1)[-1]
            if re.fullmatch(r"v\d+-\d+", tag):
                snapshot = path.with_name(f"{package_name}-{tag}.json")
                snapshot.write_text(rendered, encoding="utf-8", newline="\n")


def read_overrides(root: Path, package_name: str) -> list[tuple[str, str]]:
    path = root / "metadata" / f"{package_name}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: metadata must be a JSON object")
    unknown = set(data) - OVERRIDE_FIELDS
    if unknown:
        raise ValueError(f"{path}: unsupported fields {', '.join(sorted(unknown))}")
    return [(str(key), str(value)) for key, value in data.items()]


def section_from_path(root: Path, package_path: Path) -> str | None:
    parts = package_path.relative_to(root).parts
    if len(parts) >= 3 and parts[0] == "pool":
        return PATH_SECTIONS.get(parts[1])
    return None


def package_stanza(root: Path, package_path: Path, latest_versions: dict[str, str]) -> str:
    data = package_path.read_bytes()
    original_fields = read_control_bytes(data, package_path.name)
    package_name = next(value for key, value in original_fields if key == "Package")
    architecture = next(value for key, value in original_fields if key == "Architecture")
    version = next(value for key, value in original_fields if key == "Version")
    overrides = read_overrides(root, package_name)
    override_map = dict(overrides)
    current_version = latest_versions.get(package_name, version)
    if "Description" in override_map:
        override_map["Description"] = override_map["Description"].replace(
            "自动对应版本号", current_version
        )
    path_section = section_from_path(root, package_path)
    if path_section is not None:
        override_map["Section"] = path_section
    skip = {"Filename", "Size", "MD5sum", "SHA1", "SHA256"}
    lines: list[str] = []
    existing_keys = set()
    for key, value in original_fields:
        if key not in skip:
            value = override_map.get(key, value)
            if (
                key == "Name"
                and package_name == "com.evgeniy558.controlcenter18"
                and architecture == "iphoneos-arm64e"
                and package_path.name.endswith("_roothide.deb")
                and not value.endswith(" (RootHide)")
            ):
                value += " (RootHide)"
            lines.extend(format_field(key, value))
            existing_keys.add(key)
    for key, value in override_map.items():
        if key not in existing_keys:
            lines.extend(format_field(key, value))
            existing_keys.add(key)
    relative = package_path.relative_to(root).as_posix()
    lines.extend(
        [
            f"Filename: {relative}",
            f"Size: {len(data)}",
            f"MD5sum: {hashlib.md5(data).hexdigest()}",
            f"SHA1: {hashlib.sha1(data).hexdigest()}",
            f"SHA256: {hashlib.sha256(data).hexdigest()}",
        ]
    )
    return "\n".join(lines)


def write_release(root: Path, files: dict[str, bytes]) -> None:
    lines = [
        "Origin: Rrubb-121",
        "Label: Rrubb自用源",
        "Suite: stable",
        "Codename: rrubb",
        "Architectures: iphoneos-arm iphoneos-arm64 iphoneos-arm64e all",
        "Components: main",
        "Date: " + datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000"),
        "Description: Rrubb自用源",
    ]
    for algorithm, title in (("md5", "MD5Sum"), ("sha1", "SHA1"), ("sha256", "SHA256"), ("sha512", "SHA512")):
        lines.append(title + ":")
        for name, data in files.items():
            digest = hashlib.new(algorithm, data).hexdigest()
            lines.append(f" {digest} {len(data):>10} {name}")
    (root / "Release").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    pool = root / "pool"
    package_paths = sorted(pool.rglob("*.deb")) if pool.exists() else []
    latest_versions = latest_package_versions(package_paths)
    synchronize_depiction_versions(root, latest_versions)
    stanzas = [package_stanza(root, path, latest_versions) for path in package_paths]
    stanzas.sort(key=lambda stanza: tuple(
        next((line.split(": ", 1)[1] for line in stanza.splitlines() if line.startswith(prefix)), "")
        for prefix in ("Package:", "Version:", "Filename:")
    ))
    packages = ("\n\n".join(stanzas) + ("\n" if stanzas else "")).encode("utf-8")
    files = {
        "Packages": packages,
        "Packages.gz": gzip.compress(packages, compresslevel=9, mtime=0),
        "Packages.bz2": bz2.compress(packages, compresslevel=9),
    }
    for name, data in files.items():
        (root / name).write_bytes(data)
    write_release(root, files)


if __name__ == "__main__":
    main()

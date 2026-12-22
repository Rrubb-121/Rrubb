#!/usr/bin/env python3
"""Keep ControlCenter18 package metadata and Sileo depiction wording aligned."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "com.evgeniy558.controlcenter18"
VERSION_PLACEHOLDER = "自动对应版本号"

SUMMARY = (
    "将 iOS 18 风格的完整控制中心带到 iOS 16 和 iOS 17，适用于 iPhone。"
    "模块、页面和手势均按 iOS 18 的方式运行。"
)
PARAGRAPHS = [
    SUMMARY,
    "可创建多个控制中心页面并滑动切换，也可调整模块尺寸；部分模块支持更灵活的尺寸。"
    "可直接在控制中心添加、移动或移除模块，无需进入设置。连接模块集中管理 Wi-Fi、蓝牙、"
    "隔空投送、蜂窝数据、个人热点、VPN 和飞行模式。",
    "音乐播放器显示专辑封面与匹配歌曲颜色的光效；还包括专注模式、手电筒、计时器、"
    "计算器、相机、扫码器、静音、听力、快捷指令和打开应用等模块。",
    "设置位于“设置 → ControlCenter18”。安装后默认关闭，请手动启用并注销 SpringBoard；"
    "设置中可保存和导入布局预设，也可提交崩溃日志（日志保留 3 天）。使用前请关闭其他会更改"
    "控制中心主题、模块样式或布局的插件，以免冲突。本插件仍为测试版；遇到问题时可从设置中提交崩溃日志。",
]
FOOTER = "原作者：evgeniy558\\\n后续维护：Rrubb"

V32_CHANGELOG = """# v32-1 尝试修复以下问题

1、（未确认）尝试修复部分 iOS 16/17 机型打开控制中心后，偶发上滑关闭失灵、需要点击空白处才能关闭的问题。
2、（未确认）尝试修复部分 iOS 16/17 机型打开控制中心后，偶发冻屏几秒（像卡死一样，约五秒后恢复）的问题。
3、（未确认）尝试修复部分 iOS 16/17 机型控制中心智能家居模块点击和长按均无反应的问题。
4、（未确认）尝试修复部分 CCLess++ 插件在 iOS 16/17 上的第三方模块长按后内容消失或偏移的问题。
5、（未确认）尝试修复部分 iOS 16/17 注销后首次打开控制中心无法上滑关闭、只能点击空白处关闭，以及电源按钮需等待约一秒才能长按打开的问题。"""

V33_CHANGELOG = """# v33-1 修复以下问题

1、修复 CCLess++ 的振动模块状态刷新的问题。"""


def detail_markdown(version: str) -> str:
    body = "\n\n".join(PARAGRAPHS)
    return f"# ControlCenter18\n\n{body}\n\n{FOOTER}\n\n当前发布版本：{version}"


def detail_description(version: str = VERSION_PLACEHOLDER) -> str:
    return "\n\n".join(["ControlCenter18", *PARAGRAPHS, FOOTER, f"当前发布版本：{version}"])


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def replace_tab_markdown(data: dict, tab_name: str, markdown: str) -> None:
    tab = next(tab for tab in data["tabs"] if tab.get("tabname") == tab_name)
    view = next(view for view in tab["views"] if view.get("class") == "DepictionMarkdownView")
    view["markdown"] = markdown


def main() -> None:
    metadata_path = ROOT / "metadata" / f"{PACKAGE}.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["Description"] = detail_description()
    write_json(metadata_path, metadata)

    depiction_path = ROOT / "depictions" / f"{PACKAGE}.json"
    depiction = json.loads(depiction_path.read_text(encoding="utf-8"))
    replace_tab_markdown(depiction, "详情", detail_markdown(VERSION_PLACEHOLDER))
    changelog_tab = next(tab for tab in depiction["tabs"] if tab.get("tabname") == "更新日志")
    changelog_view = next(
        view for view in changelog_tab["views"] if view.get("class") == "DepictionMarkdownView"
    )
    existing = changelog_view["markdown"].rstrip()
    for section in (V32_CHANGELOG, V33_CHANGELOG):
        heading = section.splitlines()[0]
        start = existing.find(heading)
        if start < 0:
            existing += "\n\n" + section
            continue
        end = existing.find("\n# ", start + len(heading))
        if end < 0:
            existing = existing[:start] + section
        else:
            existing = existing[:start] + section + "\n" + existing[end:]
    changelog_view["markdown"] = existing
    write_json(depiction_path, depiction)

    v29_path = ROOT / "depictions" / f"{PACKAGE}-v29-1.json"
    if v29_path.exists():
        v29 = json.loads(v29_path.read_text(encoding="utf-8"))
        replace_tab_markdown(v29, "详情", detail_markdown("3.0-beta+ccborderpower.v29-1"))
        write_json(v29_path, v29)


if __name__ == "__main__":
    main()

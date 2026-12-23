# Rrubb 源发布规则

Rrubb-121/Rrubb 是公开 GitHub Pages 软件源，地址为 https://rrubb-121.github.io/Rrubb/ 。仅供本机或私人使用的包只保存在本地。

## Codex 增量发布

- 使用 Python 3.10+ 和 GitHub API。优先调用本机共用入口 `~/.codex/tools/rrubb/publish.py`。已有本仓库的环境可直接运行 `tools/publish.py`。新环境只取同一提交的 `tools/{publish.py,rrubb_package.py,github_repo.py,build-apt-index.py}` 四个文件。发布、改介绍、补日志和验证均无需克隆仓库、下载整仓压缩包、创建工作树或在本地重建索引。
- GitHub 鉴权使用已登录的 Git Credential Manager 或环境中的 GH_TOKEN / GITHUB_TOKEN。不要输出或保存令牌。带 control.tar.zst 的包需要 Python zstandard。
- 先执行 `python -B <入口> --show --package <Package>` 获取当前版本、介绍、日志和 base。编辑时传 `--base <base>`，保留无关字段和历史内容。独立变更由工具合并，同一段冲突时重新读取并合并后再提交。
- 上传使用 `--deb <绝对路径>`，同版本不同架构重复传入。核对实际 Package、Version、Architecture 与文件名。默认发布到自用，明确指定插件时加 `--category 插件`。只调整分类用 `--package <包名> --category 自用` 或 `--category 插件`，移动该包的全部版本。
- 只改源资料时使用 `--package <包名>`。通过 `--edit-stdin` 传 UTF-8 JSON 对象，按需提供 metadata（只传要改的字段）、details（“详情”标签完整 Markdown）和 log（指定版本日志正文）。日志须加 `--log-version v35-1` 等版本标识，标题后缀可用 `--log-title 修复内容`。仅补一个版本日志时只传 log。已有文件也可用 --metadata-file、--details-file、--log-file。若用户要改简介和详情，分别同步 metadata.Description 与 details。新 deb 与资料可一次提交。
- 发布时仅清理本次上传架构中被替换的旧版。保留 1.0.1，com.rrubb.controlcenterkeeprefresh 另保留 1.1.1。遵循各项目额外保留约定，使用 `--keep-version <版本>` 或 `--keep-previous-versions`。用户明确指定删除时用 `--package <包名> --remove-version <完整Version>`，可通过 `--architecture <架构>` 限定。仅修改资料时保留现有 deb。
- 用 `--dry-run` 预览变动。正式发布由同一工具原子提交到 main，GitHub Actions 生成索引和版本详情。等待工具完成 Pages 校验再报告，上传时按 SHA-256 核对公开下载。独立复核可用 `--verify --package <包名>`。发布失败先检查远端及工作流，避免重复提交。清理本次创建的临时文件，保留源码、交付包和用户资料。
- 旧调用可用同目录的 publish-deb.ps1 兼容入口。发布完成后提示刷新 Sileo。

## 快捷指令分类

快捷指令上传时让用户选择“自用”或“插件”，然后把 GitHub Contents API 的 path 设置为：

- 自用：pool/self-use/<文件名>.deb
- 插件：pool/plugins/<文件名>.deb

索引脚本会按这两个目录自动写入 Section: 自用 或 Section: Tweaks。直接上传到 pool/<文件名>.deb 时，默认沿用 deb control 或 metadata 中的分类。

## RootHide 包显示名称

- 即时通知横幅和自定义通知声音构建为 RootHide 包时，用户可见的 Debian Name（Sileo 包名）紧接追加“(roothide)”。
- 同步更新项目 control 或打包生成逻辑、发布源 metadata 和详情页标题；不要修改 Debian Package 标识符或插件设置页名称。

## ControlCenter18 详情

- ControlCenter18 安装包的 Debian Description 与 Sileo 详情页使用相同的功能说明、作者维护署名和段落顺序；仅在纯文本格式不支持粗体时保留标题文字和换行。
- Sileo 详情页底部显示当前发布版本。发布索引时从该 Package 的最新 Debian Version 自动替换“自动对应版本号”，并生成 Packages 索引。
- 更新 ControlCenter18 详情时，不改动历史版本的运行文件；只需同步更新 Debian Description、源 metadata、详情页和版本索引。
- 发布 ControlCenter18 使用 --keep-previous-versions，保留两种架构的全部旧包。仅在用户明确指定时移除指定版本。
- 用户确认后才补充更新日志。各版本按版本号降序排列，沿用 v29-1 的标题和数字列表样式：标题后空一行，每条使用“1. 内容”连续编号，条目之间不留空行，版本之间空一行。

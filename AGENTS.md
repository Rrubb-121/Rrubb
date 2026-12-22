# Rrubb 源发布规则

这个仓库是 Rrubb 自用源的公开 GitHub Pages 仓库，源地址是 https://rrubb-121.github.io/Rrubb/。

当用户要求把当前会话生成的 deb 发布到 Rrubb 源时，构建完成后必须完成完整发布流程：

1. 确认 deb 的 Package、Version、Architecture 和文件名。
2. 默认使用 tools/publish-deb.ps1 -DebPath <deb 文件路径> -Category 自用。脚本会把包放入 pool/self-use/，并在 Sileo 中归类到“自用”。
3. 如果用户明确要求归类到“插件”，使用 -Category 插件。脚本会把包放入 pool/plugins/，并写入 Section: Tweaks，Sileo 中文界面显示为“插件”。
4. 如果用户给了本次包的名称、中文简介、分类或 Sileo 详情内容，先更新 metadata/<Package>.json 和 depictions/<Package>.json。
5. 脚本会生成 Packages、Packages.gz、Packages.bz2 和 Release，提交并推送到 main。
6. 等待 GitHub Pages 部署完成，再验证 Packages 中有对应包，Filename 指向可下载的 deb，Section 是用户指定的分类。
7. 告知用户刷新 Sileo 软件源。这个仓库是公开的，上传的 deb 和详情页任何能访问源地址的人都可以下载或查看。

## 快捷指令分类

快捷指令上传时让用户选择“自用”或“插件”，然后把 GitHub Contents API 的 path 设置为：

- 自用：pool/self-use/<文件名>.deb
- 插件：pool/plugins/<文件名>.deb

索引脚本会按这两个目录自动写入 Section: 自用 或 Section: Tweaks。直接上传到 pool/<文件名>.deb 时，默认沿用 deb control 或 metadata 中的分类。

如果用户要求只保存在本地或只供私有设备使用，不得执行发布脚本。

## RootHide 包显示名称

- 即时通知横幅和自定义通知声音构建为 RootHide 包时，用户可见的 Debian Name（Sileo 包名）紧接追加“(roothide)”。
- 同步更新项目 control 或打包生成逻辑、发布源 metadata 和详情页标题；不要修改 Debian Package 标识符或插件设置页名称。

## ControlCenter18 详情

- ControlCenter18 安装包的 Debian Description 与 Sileo 详情页使用相同的功能说明、作者维护署名和段落顺序；仅在纯文本格式不支持粗体时保留标题文字和换行。
- Sileo 详情页底部显示当前发布版本。发布索引时从该 Package 的最新 Debian Version 自动替换“自动对应版本号”，并生成 Packages 索引。
- 更新 ControlCenter18 详情时，不改动历史版本的运行文件；只需同步更新 Debian Description、源 metadata、详情页和版本索引。
- 发布 ControlCenter18 使用 -KeepPreviousVersions，保留两种架构的全部旧包。仅在用户明确指定时移除指定版本。
- 用户确认后才补充更新日志。各版本按版本号降序排列，沿用 v29-1 的标题和数字列表样式：标题后空一行，每条使用“1. 内容”连续编号，条目之间不留空行，版本之间空一行。

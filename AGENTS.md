# Rrubb 源发布规则

这个仓库是 Rrubb 自用源的公开 GitHub Pages 仓库，源地址是 https://rrubb-121.github.io/Rrubb/。

当用户要求把当前会话生成的 deb 发布到 Rrubb 源时，构建完成后必须完成完整发布流程：

1. 确认 deb 的 Package、Version、Architecture 和文件名。
2. 使用 tools/publish-deb.ps1 -DebPath <deb 文件路径> 发布，不要只把 deb 文件单独上传到 GitHub。
   如果用户给了本次包的名称、中文简介、分类或 Sileo 详情内容，先更新 metadata/<Package>.json 和 depictions/<Package>.json。
3. 默认情况下，脚本会把文件放进 pool/，删除同一 Package 的旧版本但永久保留 1.0.1，然后生成 Packages、Packages.gz、Packages.bz2 和 Release，并提交推送到 main。只有显式指定 -KeepPreviousVersions 时才保留其他旧版本。
4. 等待 GitHub Pages 部署完成，再验证 Packages 中有对应包、Filename 指向可下载的 deb。
5. 告知用户刷新 Sileo 软件源。这个仓库是公开的，上传的 deb 和详情页任何能访问源地址的人都可以下载或查看。

如果用户要求只保存在本地或只供私有设备使用，不得执行发布脚本。

## RootHide 包显示名称

- 即时通知横幅和自定义通知声音构建为 RootHide 包时，用户可见的 Debian Name（Sileo 包名）紧接追加“(roothide)”。
- 同步更新项目 control 或打包生成逻辑、发布源 metadata 和详情页标题；不要修改 Debian Package 标识符或插件设置页名称。

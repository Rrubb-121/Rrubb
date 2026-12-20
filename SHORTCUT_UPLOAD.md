# 快捷指令上传分类

Sileo 的分类来自 APT 索引里的 Section 字段。仓库目录本身不会在 Sileo 中显示成文件夹，但快捷指令可以用上传路径选择分类。

在快捷指令里加入“从菜单中选取”操作，菜单项目设置为“自用”和“插件”。给每个菜单分支设置一个文本变量：

自用    pool/self-use/
插件    pool/plugins/

把 GitHub Contents API 请求中的 path 改成：

所选目录 + deb 文件名

例如：

pool/self-use/com.example.demo_1.0.0_iphoneos-arm64e.deb
pool/plugins/com.example.demo_1.0.0_iphoneos-arm64e.deb

推送后 GitHub Actions 会重新生成 Packages。Sileo 中会分别显示在“自用”和“插件”分类里。快捷指令仍然可以上传到 pool/<文件名>.deb，这种路径会沿用 deb control 或 metadata 中的 Section，通常显示为“插件”。

# 可选的私有备份 · Optional private backup

默认只在本地入库。新用户无需 GitHub 账号即可使用本地片段库。Agent 解析可能另外发送对白和采样画面，具体取决于你选择的 Agent。

## 启用

1. 用自己的账号准备一个单独的 GitHub.com **私有仓库**，至少有一次提交，例如初始化 README。只存放允许上传到该处的素材。仓库成员可访问原视频、音轨、缩略图、分析内容和处理记录，请检查访问权限。
2. 在本机安装 GitHub CLI 并用自己的账号登录。用 `gh auth status --hostname github.com` 检查登录。不要在项目中放入令牌。
3. 退出 EnglishX，把下面的 `OWNER/REPO` 换成仓库全名，写入个人配置。已有配置时先核对，不要覆盖。

```sh
archive="${ENGLISHX_HOME:-$HOME/Library/Application Support/EnglishX}/Archive"
mkdir -p "$archive"
( set -C && printf '%s\n' 'OWNER/REPO' > "$archive/repository.txt" )
```

启动进程的 `ENGLISHX_ARCHIVE_REPOSITORY` 环境变量优先于该文件。一个数据目录绑定一个备份仓库，已有索引与配置不一致时会禁用新的备份。旧版用户未显式配置时仍可按已有索引播放和恢复资料。

## 备份与验收

重启后打开设置，勾选「私有备份」并核对仓库名，再点「解析并备份」。仅想本地保存时取消勾选。启用后应用启动会尝试刷新远端索引。每次备份先校验仓库名称与私有状态，将媒体和资料分片存入 Releases，回下载校验，验证播放和跳转，再写入并读回 `catalog.json`。首次备份自动生成索引。

**清理需要另行确认**。默认保留拖入的源文件。清理后播放依赖网络和 GitHub 登录，建议在其他位置保留原件。不要将私有仓库改为公开或删除其 Releases。

## 在另一台 Mac 恢复

先配置同一私有仓库并登录，退出应用，在项目根目录执行以下命令。它恢复学习资料和缩略图，保留已有文件，视频按需读取。

```sh
python3 scripts/restore_archive.py --destination "${ENGLISHX_HOME:-$HOME/Library/Application Support/EnglishX}/Library"
```

## English

Local imports need no GitHub account. For optional backups, initialize a dedicated private GitHub.com repository with a first commit, sign in with GitHub CLI and set `OWNER/REPO` using the first command block above. Restart EnglishX and check the destination before choosing **解析并备份**. Repository readers can access the original media and processing records. Cleanup requires separate confirmation. To restore on a new Mac, configure the same private repository and run the second command block with EnglishX closed. Existing files are preserved. Streaming requires GitHub access.

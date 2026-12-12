[English](GUIDE.md) · [返回首页](README.zh-CN.md)

# 从空片库开始

## 本地运行

在 macOS 14 或更新版本安装 Xcode 命令行工具（Swift 5.10+）、Git 和 Python 3.9+。如果使用 Homebrew，可以用下面的命令准备音视频工具。

```sh
brew install ffmpeg whisper-cpp
git clone https://github.com/anjing-le/anjing-englishx.git
cd anjing-englishx
```

需要能找到 `ffmpeg`、`ffprobe`、支持英文 DTW 词时的 `whisper-cli`。客户端使用 `/usr/bin/python3`。首次实际加工会下载约 488 MB 的 Whisper small.en 权重，核对 SHA256 后使用。请给原视频副本、转码视频、音轨和处理记录预留空间。

## 选择分析模型

- **Codex**　安装并登录自己的 Codex CLI。缺省模型为 `gpt-6.1-sol`，只有自己账号能使用时才可用。若目录不含该模型，按[接入说明](docs/agent-protocol.md)在个人 `agent.json` 中选择可访问且支持结构化输出的模型。不会静默切换到其他服务。
- **其他 Agent**　支持[自定义命令](docs/agent-protocol.md)或[兼容 Chat Completions 的服务](examples/README.md)。命令适配器是本机程序，具有当前用户权限，请先检查代码。密钥交给本机凭据管理工具，不要粘进仓库。
- 解析服务会收到对白、标题等上下文。影视角色分析还会发送抽样图片和文件名。模型可能消耗自己的额度。仅查看已有片段不会发起生成。

```sh
python3 scripts/englishx.py doctor --kind speech
bash scripts/preview.sh
```

第一条检查工具和 Agent 声明的能力，不生成内容。第二条构建本地签名的 `dist/preview/EnglishX.app` 并打开。播放本地片段无需 GitHub。新安装首页点击一句话即可进入设置。

## 导入和学习

**用 Agent 找片**　把[收集步骤](.agents/skills/englishx/SKILL.md)交给自己的 Agent，说明作品、场景或记得的一句台词。具体能否获得视频取决于来源的使用许可和下载能力。导入时保留来源，不要将含临时签名或身份信息的链接写进署名。

**在客户端操作**　按 ⌘,，拖入有权处理的影片，选「影视对白」「演讲」或「比赛解说」。点击「解析到本地」，等待出现「查看片段」。影视需要支持图片的模型。悬停「解析原理」可查看实际使用的提示词。需要纠错时进入「校对片段」，保存会重新调用模型并保留旧版。

**从命令行导入**　以下例子请替换成本机路径。完整桥段只生成一条学习记录。

```sh
python3 scripts/englishx.py import "$HOME/Movies/talk.mp4" --kind speech --title "My talk"
```

可选 `--work` 提供作品提示，`--effort` 指定模型支持的推理强度，`--attribution` 指向[来源 JSON](.agents/skills/englishx/SKILL.md)。未指定时自动读取同名的 `talk.attribution.json`。命令行默认只存本地，末行应返回 `ok=true` 和 `stage=verified`，进程退出码为 0。用返回的 `package` 路径可再次运行 `python3 scripts/englishx.py verify "/path/to/clip.json"`。切回应用后在片库中选择片段。

| 操作 | 快捷键 |
| --- | --- |
| 播放、暂停 | 空格 |
| 按选定步长跳转 | ← / → |
| 打开片库 | ⌘⇧L |
| 首页 | ⌘⇧H |
| 设置 | ⌘, |
| 关闭窗口、退出程序 | ⌘W、⌘Q |

## 数据与准确性

数据目录为 `~/Library/Application Support/EnglishX`。开发测试可在命令和应用进程中设置相同的绝对路径 `ENGLISHX_HOME`。从 Finder 启动不会自动继承当前终端变量。

| 目录 | 保存内容 |
| --- | --- |
| `Library/<id>/` | 原件副本、播放视频、音轨、缩略图、`clip.json`、抽帧和中间结果 |
| `Library/.staging/` | 未完成的加工，失败时保留 |
| `Models/` | 本机听写模型 |
| `Jobs/` | 设置页任务进度和验收记录 |
| `Archive/` | 可选私有备份的配置与索引 |

默认不上传媒体。需要跨设备恢复时，按[私有备份](docs/private-backup.md)设置自己的私有仓库。备份会包含素材和分析记录，清理需另外确认。公开代码时只提交源文件，勿打包个人应用目录、资料或含个人图标的预览包。

通过校验只说明资料结构、词 ID、时间范围及音视频轨道符合要求。请试听开头和结尾，检查长停顿、人名、重叠说话和专业术语。音标是标准参考读音，不表示检测了实际口音。影视角色是模型建议，不做声纹识别。详见[加工过程](docs/ingestion-plan.md)和[校对](docs/review-workflow.md)。

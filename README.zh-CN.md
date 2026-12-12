[English](README.md) · **简体中文** · [安装与使用](GUIDE.zh-CN.md) · [接入自己的 Agent](docs/agent-protocol.md) · [MIT](LICENSE)

# EnglishX

把喜欢的一段英文，变成可以反复听、逐句回放、逐词理解的私人片库。

听到 *take a break* 时，左侧显示整个短语的意思。读到 *tomorrow* 时，中文译文里的「明天」跟着亮起，哪怕它在句首。暂停、变速或跳回上一句，中英文都跟着视频走。

## 把第一条视频交给 Agent

在项目目录打开你常用的 Agent，把下面这段发给它。

> 读一下 .agents/skills/englishx/SKILL.md。帮我找一段有明确下载和学习使用许可的原创英文演讲，保留完整英文原声，记下来源。检查我的本机环境，用我配置的模型解析到 EnglishX。入库后核对开头、结尾和中英文跟读，告诉我是否通过。只存本地。

也可以直接指定本地文件。找片需要 Agent 具备搜索和下载能力。已有视频可以直接拖进 Mac 客户端。

| 谁负责 | 做什么 |
| --- | --- |
| [收集视频的 Agent](.agents/skills/englishx/SKILL.md) | 找到指定桥段，确认可用范围，保留来源和署名，调用导入命令 |
| EnglishX | 本地提取音轨、听写和估算词时，校验结果，保存到自己的片库 |
| [你选的分析模型](docs/agent-protocol.md) | 结合语境解释单词和短语，标注英美音标，翻译整句，关联中英文意群。影视还会结合抽帧给出角色建议 |

## 在 Mac 上运行

需要 macOS 14+、Swift 5.10+、Python 3.9+、ffmpeg、ffprobe 和 whisper-cli。

```sh
git clone https://github.com/anjing-le/anjing-englishx.git
cd anjing-englishx
python3 scripts/englishx.py doctor --kind speech
bash scripts/preview.sh
```

默认使用本机已登录的 Codex CLI。模型名可以修改，也可以换成[兼容 Chat Completions 的服务](examples/README.md)或自己的命令行适配器。初次设置请读[使用指南](GUIDE.zh-CN.md)。

**每个人从空片库开始**。仓库不提供视频、个人学习记录、模型权重或账号。解析会将文本和必要的影视抽帧交给你选的服务，自动结果可校对。日常学习无需再次调用模型。媒体默认保存在本地，[私有备份](docs/private-backup.md)由你选择开启。

[开发与验证](AGENTS.md) · [提示词](Sources/EnglishX/Resources/Processing) · [素材与许可](NOTICE.md)

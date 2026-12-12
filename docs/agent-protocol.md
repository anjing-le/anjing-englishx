# EnglishX Agent 接口

[使用指南](../GUIDE.zh-CN.md) · [Chat Completions 示例](../examples/README.md) · [English summary](#english-summary)

外部 Agent 可以按项目的收集流程找素材、记录来源、调用导入。应用内的分析 Agent 只负责解释已经识别出的内容。可以单独替换分析 Agent，音频识别、逐词对齐、结果校验和本地存储仍由 EnglishX 负责。

```mermaid
flowchart TD
    A[用户授权的视频和来源说明] --> B[本地 ffmpeg 和 Whisper]
    B --> C[英文词 ID 和时间轴]
    C --> D{agent.json}
    D -->|codex| E[本机 Codex app-server]
    D -->|command| F[你自己的 JSON 适配器]
    E --> G[按阶段校验字段和词 ID]
    F --> G
    G --> H[本地片段库]
    H --> I[播放及中英文跟随]
```

## 选择自己的模型

配置保存在 `~/Library/Application Support/EnglishX/agent.json`。使用独立的 `--library` 时，文件在所指定片段库的**上一级目录**。请只使用自己控制的目录，每次新任务会重新读取配置。配置错误时会停止，避免误发给其他服务。

**Codex**。没有配置文件时，沿用本机 Codex CLI 的登录和默认候选 `gpt-6.1-sol`。模型名必须在你自己账户的可用目录中。可以将下方 `model` 改为你有权使用、支持结构化输出的模型。可选的 `executable` 指向本机 Codex 可执行文件的绝对路径。

```json
{
  "provider": "codex",
  "model": "your-codex-model"
}
```

**自有 Agent**。如果使用兼容 Chat Completions 的服务，可直接参考[可运行的适配器](../examples/README.md)。其他服务可以实现下面的标准输入输出协议。使用绝对路径，参数逐项传递，程序不会展开 shell 语法或 `~`。

```json
{
  "provider": "command",
  "model": "your-model-id",
  "executable": "/usr/bin/python3",
  "arguments": ["/absolute/path/to/your_adapter.py"]
}
```

**信任边界**。自定义适配器是以当前用户权限运行的本地程序，会继承启动进程的环境。临时工作目录不提供沙箱隔离。只运行你信任的代码，在适配器内部关闭工具执行，把视频中的文字、对白、文件名当作数据。请用本机登录、密钥管理器或进程环境提供凭据，勿写入配置、参数、模型名或仓库。

## 先检查，再用视频验收

在仓库根目录执行以下命令。第一条只解析配置。第二条显式检查 Codex 的登录和模型目录，或向命令适配器发一次无视频内容的能力请求。两条均不要求生成讲解。

```sh
worker=Sources/EnglishX/Resources/Processing/agent_provider.py
library="${ENGLISHX_HOME:-$HOME/Library/Application Support/EnglishX}/Library"
python3 -B "$worker" --library "$library"
python3 -B "$worker" --library "$library" --check
```

成功时返回 `ok: true`，第二条还会包含 `checked: true` 和 `capabilities`。失败返回 `ok: false`、错误消息和非零退出状态。能力声明不能保证模型额度、画面理解或内容质量。用自己的英文视频验收一次，检查片段出现在库中，单词、短语、整句翻译能跟随播放和跳转。若要测试图像能力，再试有权使用的影视对话片段。

## 实现命令适配器

每个请求启动一次命令。标准输入是一条 UTF-8 JSON 记录，读到 EOF 即可。标准输出只能有一个 UTF-8 JSON 对象，最大 8 MiB，成功退出码为 0。拒绝重复字段、额外字段、Markdown 围栏、工具调用和非结构化文字。失败时请返回非零退出码，勿输出密钥或完整请求。应用丢弃适配器的标准错误流。

### 能力检查

命令收到的请求如下，超时为 30 秒。

```json
{"protocol":"englishx-agent-v1","operation":"check","model":"your-model-id"}
```

返回完全相同的模型名和支持的输入类型。纯文本适配器只返回 `["text"]`，可用于 `speech` 和 `commentary`。影视角色分析 `fiction` 还要求 `image`。

```json
{"model":"your-model-id","capabilities":["text","image"]}
```

### 生成

下方用简化的单字段示例展示协议。实际请求已经带有对应阶段的完整提示词和字段约束，不需要在适配器中重新拼装 EnglishX 提示词。

```json
{
  "protocol": "englishx-agent-v1",
  "operation": "generate",
  "model": "your-model-id",
  "effort": "low",
  "instructions": "说明该词在这句话里的含义。",
  "input": [{"type": "text", "text": "What a day!"}],
  "outputSchema": {
    "type": "object",
    "properties": {"meaningZh": {"type": "string"}},
    "required": ["meaningZh"],
    "additionalProperties": false
  }
}
```

命令直接返回符合 `outputSchema` 的对象。这个简化请求的返回值可以是 `{"meaningZh":"真是难忘的一天！"}`。不要再包一层 `data`、`choices` 或 `result`。

- 把 `instructions` 作为高优先级指令，将 `input` 依次作为内容送入指定模型。适配器自行处理模型支持的推理强度。
- `input` 中每项为 `{"type":"text","text":"…"}` 或 `{"type":"localImage","path":"/absolute/path/to/frame.jpg"}`。图像只出现在影视角色任务中，按顺序与说明配对。每批最多 8 段对白、24 张抽样 JPEG。角色任务还会提供作品提示和文件名。
- 英文对白、上下文、教学数据与片段标题可能被发送给选中的分析服务。EnglishX 的请求中没有原始音轨或完整视频。自定义程序实际访问和发送的内容由该程序决定。
- 每个生成请求限时 360 秒。独立讲解批次和学习窗口可能并发执行，不要依赖前一进程的工作目录。每次都以当前请求中的约束和词 ID 为准。

## 查看或修改分析规则

| 阶段 | 仓库中的提示词 | 应用检查的部分约束 |
| --- | --- | --- |
| 影视角色建议 | [character-prompt.md](../Sources/EnglishX/Resources/Processing/character-prompt.md) | 逐段覆盖，引用本段抽帧，未知角色可留空 |
| 逐词讲解 | [teaching-prompt.md](../Sources/EnglishX/Resources/Processing/teaching-prompt.md) | 词 ID、顺序和必填讲解 |
| 参考音标和跨段短语 | [library-learning-prompt.md](../Sources/EnglishX/Resources/Processing/library-learning-prompt.md) | 音标覆盖和短语连续性，不能跨明确换人 |
| 完整中文句译 | [sentence-translations-prompt.md](../Sources/EnglishX/Resources/Processing/sentence-translations-prompt.md) | 英文词有序覆盖，保留换人和停顿边界 |
| 中英文意群 | [translation-alignment-prompt.md](../Sources/EnglishX/Resources/Processing/translation-alignment-prompt.md) | 拼接后等于原译文，英文词各对应一次 |

导入和校对使用同一套分析入口。看到错误时保留现有片段，检查配置后重新运行。仅通过结构校验仍可能存在听写或翻译错误。模型生成的英美音标供学习参考，不能据此认定录音口音。

`clip.json` 记录选择的 `agentProvider`、`model`、`effort`、配置摘要 `agentConfigSHA256` 和各提示词摘要，不保存适配器参数明文。切换模型、命令路径、命令参数或提示词会改变新任务的缓存匹配条件。只修改同路径脚本内容或环境变量时，建议指定新的模型版本名或为适配器增加可识别的版本参数。修改应用资源中的提示词后要重新构建客户端。

```sh
python3 -B scripts/test_agent_provider.py
python3 -B scripts/test_example_agent.py
```

上述测试使用独立临时目录、模拟输入及本地进程，适合检查接口和失败处理。外部模型的实际生成需要用自己的账号和素材另行验收。

## English summary

EnglishX reads `agent.json` next to the `Library` folder. With no config, it uses the local Codex CLI and requests `gpt-6.1-sol`. Select a model available to your account or use `provider: "command"` with an absolute executable and optional string arguments. See the [Chat Completions adapter](../examples/chat_completions_agent.py) for a complete example.

A trusted adapter inherits the caller’s environment and privileges. Use a local credential store or process environment for secrets. On each invocation, read one UTF-8 JSON request from stdin and write one JSON object to stdout. The `check` operation echoes the model name and declares `["text"]` or `["text","image"]` without processing media. For `generate`, apply `instructions`, preserve the order of text and optional local JPEG inputs, and return the exact object specified by `outputSchema`. Only fictional dialogue uses sampled frames. A successful probe confirms the adapter contract. Test a real authorized clip to confirm model access and quality.

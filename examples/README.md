# 用自己的 Chat Completions 服务

已有本地模型服务或可信的 HTTPS 接口时，可以通过这个适配器接入 EnglishX。只需 Python 3.9+ 标准库。请保留完整源码目录，脚本会复用 EnglishX 的结构校验。

## 配置

在项目根目录执行 `printf '%s\n' "$PWD/examples/chat_completions_agent.py"` 获取脚本绝对路径。将以下配置保存到 `~/Library/Application Support/EnglishX/agent.json`，替换脚本路径和服务提供的模型名。已有配置请先备份。

```json
{
  "provider": "command",
  "model": "your-model-id",
  "executable": "/usr/bin/python3",
  "arguments": ["/absolute/path/to/anjing-englishx/examples/chat_completions_agent.py"]
}
```

默认请求本机 `http://127.0.0.1:1234/v1/chat/completions`。也可通过启动 EnglishX 的进程环境配置以下变量。

| 变量 | 用途 |
| --- | --- |
| `ENGLISHX_CHAT_BASE_URL` | API 基址，例如 `https://example.org/v1`。脚本自动追加 `/chat/completions`。HTTP 仅限回环地址。 |
| `ENGLISHX_CHAT_API_KEY` | 可选的 Bearer 密钥。请从本机密钥管理工具注入进程环境，不要写入仓库、`agent.json` 或启动参数。 |

从 Finder 打开的应用可能收不到终端环境变量。若使用自定义变量，在配置好环境的终端直接运行已构建的 `dist/preview/EnglishX.app/Contents/MacOS/EnglishX`，先退出旧实例。确认服务地址可信，收到请求的服务能看到模型指令、对白和上下文，影视分析还会收到抽样画面。脚本不跟随重定向，也不使用系统代理。

## 验证

```sh
python3 Sources/EnglishX/Resources/Processing/agent_provider.py \
  --library "$HOME/Library/Application Support/EnglishX/Library" --check
python3 scripts/test_example_agent.py
```

第一条只检查适配器配置并声明它能编码文本和图片，不向模型发请求。第二条使用本机临时 HTTP 测试服务。实际验证请先用一小段自己有权使用的英文视频，在 EnglishX 里完成一次解析和回放。

服务需要按 [Chat Completions](https://developers.openai.com/api/reference/resources/chat) 接收非流式请求，支持严格的 `response_format.json_schema` 并返回包含 JSON 对象的 `message.content`。影视角色分析还需要接受 JPEG 数据 URL。推理强度沿用服务默认值。要接其他格式，参见 [Agent 协议](../docs/agent-protocol.md)。

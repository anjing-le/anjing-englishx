# 独立验收一次本地导入

准备一段自己有权处理、可以核对原文的英文视频。只在接受模型处理相关文本的情况下运行。初次导入会准备听写权重，并消耗所选模型的额度。以下命令使用独立的空片库。

```sh
export ENGLISHX_HOME="$(mktemp -d)"
# 如需自定义模型，在此目录配置 agent.json
python3 scripts/englishx.py doctor --kind speech
python3 scripts/englishx.py import "$HOME/Movies/talk.mp4" --kind speech
ENGLISHX_SENTENCE_AUDIT="$ENGLISHX_HOME/check.json" ENGLISHX_EXPECTED_CLIPS=1 \
  ENGLISHX_REQUIRE_SENTENCES=1 ENGLISHX_REQUIRE_ALIGNMENT=1 \
  swift test --disable-keychain --filter SentenceTranslationTests/testActualTranslationLibraryWhenRequested
swift run --disable-keychain EnglishX
```

- 检查导入退出码和最后一行 JSON 回执。提供署名时，确认 `hasAttribution` 为真，另核对 `clip.json` 的署名内容。
- 在客户端试听开头、中间和最后几句，检查是否有漏句、专名误识别或明显错位。暂停、变速、前后跳转时，确认当前词和中文意群跟随同一处语音。
- 原样重复导入一次，核对相同视频、模型、参数、来源和提示词应复用已完成的记录。
- 测试目录会保留媒体、生成内容和模型缓存。它不应被添加到源码仓库。

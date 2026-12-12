**English** · [简体中文](README.zh-CN.md) · [Setup](GUIDE.md) · [Bring your own agent](docs/agent-protocol.md#english-summary) · [MIT](LICENSE)

# EnglishX

Learn English from the scenes, talks and commentary you keep coming back to. A native Mac player pairs the original English audio with a transcript and Chinese explanations.

Hear *take a break* and see the whole phrase explained. Reach *tomorrow* and watch 明天 light up, even if the translation puts it at the beginning. Pause, change speed or jump back and both languages follow the video.

## Ask your agent for a first lesson

Open this checkout with your agent and try this prompt.

> Read .agents/skills/englishx/SKILL.md. Find a complete short English talk licensed for download and personal study. Keep the original English audio and record the source. Check my setup, import it into EnglishX with my configured model, and verify the opening, ending and bilingual alignment. Keep everything local.

Finding a video requires an agent with search and download tools. You can also point it at a file you own or drop the file into the app.

| Component | What it does |
| --- | --- |
| [Collection skill](.agents/skills/englishx/SKILL.md) | Locate a permitted source, keep attribution and run the import |
| EnglishX | Extract audio, transcribe speech, estimate word timing, validate and store each lesson locally |
| [Your analysis provider](docs/agent-protocol.md#english-summary) | Explain words and phrases, generate UK and US IPA, translate sentences, match Chinese meanings to English words and suggest fictional speakers from sampled frames |

## Run on macOS

Requires macOS 14+, Swift 5.10+, Python 3.9+, ffmpeg, ffprobe and whisper-cli.

```sh
git clone https://github.com/anjing-le/anjing-englishx.git
cd anjing-englishx
python3 scripts/englishx.py doctor --kind speech
bash scripts/preview.sh
```

Use a signed-in Codex CLI, choose a different Codex model, or connect your own command adapter. A [Chat Completions example](examples/README.md) is included. See [setup](GUIDE.md) for dependencies and model selection.

**Start with an empty library.** No lessons, user credentials, media or model weights are bundled. Analysis sends text and, for fictional dialogue, sampled frames to your chosen provider. Saved lessons play without new model calls. Storage is local by default with [optional private backup](docs/private-backup.md#english).

[Contributing](AGENTS.md) · [Prompts](Sources/EnglishX/Resources/Processing) · [Attribution and licenses](NOTICE.md)

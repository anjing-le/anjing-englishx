[简体中文](GUIDE.zh-CN.md) · [Home](README.md)

# From an empty library to a first lesson

## Setup

Use macOS 14 or newer with Xcode Command Line Tools, Swift 5.10+, Git and Python 3.9+. The app uses `/usr/bin/python3`. Install ffmpeg, ffprobe and a whisper-cli build with English DTW support. With Homebrew:

```sh
brew install ffmpeg whisper-cpp
git clone https://github.com/anjing-le/anjing-englishx.git
cd anjing-englishx
```

First processing downloads the small.en Whisper weights (about 488 MB) and verifies their SHA256. Leave space for the original copy, normalized playback file, audio and learning records.

## Pick a provider

The default is your signed-in local Codex CLI. If your account lacks the default model, select a model that you can use and that supports structured output. Save this JSON with the actual model ID in `~/Library/Application Support/EnglishX/agent.json` outside the checkout. Create its parent directory if needed. Existing settings should be preserved.

```json
{"provider":"codex","model":"your-model-id"}
```

For another agent, see the [command protocol](docs/agent-protocol.md#english-summary) or [Chat Completions adapter](examples/README.md). A custom executable runs with your local privileges. Review it first. Use a credential manager or process environment for secrets.

```sh
python3 scripts/englishx.py doctor --kind speech
bash scripts/preview.sh
```

The probe checks tools and declared capabilities without requesting a generation. The preview script builds, signs locally and opens `dist/preview/EnglishX.app`. The UI and generated study notes are in Chinese.

## Add a video

- Give a search-capable agent [the collection instructions](.agents/skills/englishx/SKILL.md). Identify a scene, talk or event. Only use media you have permission to process.
- Or click the home quote and drop a local video into Settings (⌘,). Select 影视对白 for fiction, 演讲 for speech or 比赛解说 for commentary. Click 解析到本地 and then 查看片段. 校对片段 lets you edit words, timing and speakers. Saving creates a new analysis and retains the original.
- Or run the following command, replacing the path. The CLI imports locally even when optional backup is configured.

```sh
python3 scripts/englishx.py import "$HOME/Movies/talk.mp4" --kind speech --title "My talk"
```

Use `--work` for context, `--effort` for a supported reasoning setting and `--attribution` for a [source record](.agents/skills/englishx/SKILL.md). Otherwise a neighboring `talk.attribution.json` is used when present. Never save private signed links. Check for exit code 0 and the final `verified` JSON receipt with `ok=true`. To check again, run `python3 scripts/englishx.py verify "/absolute/path/to/clip.json"` using the returned package path.

Activate EnglishX and use ⌘⇧L to open the library. Space toggles playback. The arrow keys seek by the selected interval. Scrolling previews a position and clicking jumps. ⌘⇧H returns home. ⌘W closes the window and ⌘Q quits.

## Data and accuracy

Under `~/Library/Application Support/EnglishX`, each `Library/<id>/` holds local media, processing records and `clip.json`. Incomplete work stays in `Library/.staging/`. Weights are under `Models/`, app checkpoints in `Jobs/` and optional backup configuration in `Archive/`. For isolated development set the same absolute `ENGLISHX_HOME` in both processes. Finder may not inherit terminal variables.

Processing shares text and context with your selected provider. Fiction also shares the filename and sampled frames. Service charges may apply. A [private backup](docs/private-backup.md#english) separately transfers media and analysis to a private repository you configure. Cleanup requires another confirmation.

Structural validation cannot establish transcription or translation accuracy. Check audio at both ends and around gaps, proper nouns or overlapping dialogue. IPA is a dictionary-style reference. Suggested fictional speakers can be corrected. No voiceprint matching or accent detection is claimed. See [tests and development](AGENTS.md).

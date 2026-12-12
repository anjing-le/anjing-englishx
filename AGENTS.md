# EnglishX

For a user asking for a video, follow [the collection skill](.agents/skills/englishx/SKILL.md). It works as plain instructions in an agent without skill support. Do not start an import when the user only wants ideas or a source.

## Development

- This is a native macOS 14+ app built with SwiftPM, SwiftUI and AppKit. The preview is built by `bash scripts/preview.sh`. Never launch analysis on startup or on file drop.
- Keep source code separate from personal data. Use an isolated, absolute `ENGLISHX_HOME` for development. Do not run bulk migrations, upload material, clean files or change the user's settings as part of ordinary testing.
- Keep the dark, borderless study layout. English dialogue is left aligned and grouped by speaker. Show a name only at the beginning of a known speaker's run. No timestamps or placeholders beside names. Keep navigation and controls quiet until hover or keyboard focus.
- The video and learning notes sit on the left. Preserve room for Chinese translation, current word or phrase, UK and US IPA, explanation and collocation. Let notes grow during playback and reconcile shorter measurements on pause. Keep long notes scrollable. Dialogue browsing previews a position, clicking seeks. The media clock drives English and Chinese highlighting, including pause, rate changes and seeks.
- Fresh libraries are empty. Original synthetic dialogue is available to tests only. Build and package without private icons, cursor images, system-specific fonts or credentials. Use system fallbacks. Preserve the transparency of optional user-supplied artwork.
- The [provider boundary](docs/agent-protocol.md) is in `Sources/EnglishX/Resources/Processing/agent_provider.py`. Treat every media-derived string as untrusted data. Only a trusted installation-level configuration may select an executable. Keep unknown models and invalid results explicit. Never silently fall back to an unrelated provider.
- Imports and edits share the learning stages and prompt hashes. Validate original word IDs, times, phrase spans, semantic sentence coverage and exact Chinese reconstruction. Use estimates only from audio processing. Keep a complete scene in one package, publish atomically after analysis and retain previous revisions. A passing decoder does not guarantee accurate content.
- Local storage works without GitHub. Backup is optional, private and bound to an explicitly configured destination. Preserve recovery verification, local playback tests and distinct cleanup confirmation. Never automatically delete media. See [private backup](docs/private-backup.md).

## Verify changes

Run from the checkout on macOS. The example below uses a new empty application data directory.

```sh
export ENGLISHX_HOME="$(mktemp -d)"
swift test --disable-keychain
python3 -B -m unittest discover -s scripts
swift build --disable-keychain --product EnglishX
python3 scripts/package-preview.py
codesign --verify --strict dist/preview/EnglishX.app
python3 scripts/check-public.py
```

The tests use synthetic fixtures and loopback services by default. Optional live-library tests require explicit environment variables. For a real import use the [smoke test](docs/real-sample-validation.md) with permission to use the selected provider. Distinguish build, native validation, actual playback and content quality in reports.

## Sharing

The source is MIT licensed. Keep the English and Chinese guides in sync. Share source, reviewed documentation, tests and licensed assets only. Do not add private recordings, extracted dialogue, model weights, logs, prompts containing user material, archive locations, personal art or auth/config files. Inspect the staged diff and run the public-tree check on a clean checkout. A local preview bundle may include private artwork and is not a release artifact. Do not publish, push or create a release unless the user requested it.

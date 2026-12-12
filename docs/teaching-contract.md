# 教学数据与同步

[教学提示词](../Sources/EnglishX/Resources/Processing/teaching-prompt.md)和[完整阶段列表](agent-protocol.md)随应用构建。每条片段按完整视频保存，讲解每批最多 80 个目标词，并附带邻近语境。校验要求词 ID 完整、顺序一致。原文和词时由本地听写或显式校对提供。

单词的 `analysis` 保存原形、词性、语境释义、讲解和适用搭配。读音和短语见[学习单元](learning-units.md)。分析服务、模型、配置摘要和提示词哈希参与缓存判定。相同素材修改模型或规则后可以保存新版本。

Whisper small.en 提供自动词时估计。折叠的 DTW 时间可尝试识别器返回的有效词时。仍失败时可选用 [CTC 声学对齐](../Sources/EnglishX/Resources/Processing/align_audio.py)，需在数据目录的 `Tools/alignment/bin/python` 单独准备可用的 PyTorch、TorchAudio 和 num2words 环境。该步骤不会自动修正听错的原话。

### Whole-sentence translation

`sentenceTranslations` is optional for legacy manifests. New imports include complete ordered spoken-word coverage: each item has `wordIDs`, reconstructed original `text`, and `translationZh`. A sentence may span ASR segments or end inside one. Known speaker changes and non-speech boundaries start a new unit. Original transcript, audio timestamps, learning units and IPA remain authoritative. Left notes show only the current Chinese sentence followed by the current word/phrase, separated by 12pt; the AVPlayer clock controls both. Generated translations remain automatic and reviewable, not human-verified.

The prompt hash `sentenceTranslationPromptSHA256` participates in cache and settings-rule checks. Sentence-only bulk upgrades create new revisions, validate them with the native decoder and retain originals. Metadata archive increments can list multiple `packageIDs`; recovery selects the matching shared index and reuses verified immutable media hashes. They do not trigger local cleanup.

### Chinese semantic progress

`sentenceTranslations[].semanticParts` contains `{text, wordIDs}` meaning groups. Chinese substrings concatenate exactly to the saved translation. Source English word IDs are covered exactly once across parts, but the Chinese parts may reorder or join noncontiguous English words. No Chinese character timing is synthesized. Current English word membership, derived from the existing media clock, selects the active Chinese meaning; pause, playback rates, gaps and seeking do not create a separate timer. A single wrapping Text keeps the original typography and spacing. Standard generation remains automatic and reviewable. New imports and transcript edits must finish this correspondence stage before publishing; cache/rules compare `translationAlignmentPromptSHA256`.

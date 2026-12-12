import SwiftUI
import CryptoKit

@MainActor
final class ProcessingRulesPresentation: ObservableObject {
    @Published private(set) var isVisible = false
    @Published private(set) var pinned = false
    private var badgeHovered = false
    private var panelHovered = false
    private var dismissTask: Task<Void, Never>?

    func hoverBadge(_ inside: Bool) { badgeHovered = inside; reconcile() }
    func hoverPanel(_ inside: Bool) { panelHovered = inside; reconcile() }
    func togglePin() {
        if pinned { close() }
        else { dismissTask?.cancel(); pinned = true; isVisible = true }
    }
    func pinForReading() { dismissTask?.cancel(); pinned = true; isVisible = true }
    func close() {
        dismissTask?.cancel(); pinned = false; badgeHovered = false; panelHovered = false; isVisible = false
    }
    private func reconcile() {
        dismissTask?.cancel()
        if pinned || badgeHovered || panelHovered { isVisible = true; return }
        dismissTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(220))
            guard !Task.isCancelled else { return }
            self?.isVisible = false
        }
    }
}

struct ProcessingRulesAnchor: PreferenceKey {
    static var defaultValue: Anchor<CGRect>?
    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = nextValue() ?? value
    }
}

struct ProcessingRulesBadge: View {
    @ObservedObject var presentation: ProcessingRulesPresentation
    var body: some View {
        Button { presentation.togglePin() } label: {
            HStack(spacing: 6) {
                Image(systemName: "info.circle")
                Text("解析原理")
            }
            .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
            .padding(.horizontal, 10).padding(.vertical, 7)
            .background(Palette.sage.opacity(presentation.isVisible ? 0.3 : 0.13), in: Capsule())
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .onHover { presentation.hoverBadge($0) }
        .anchorPreference(key: ProcessingRulesAnchor.self, value: .bounds) { $0 }
        .accessibilityLabel("解析原理与当前规则")
        .accessibilityHint("悬停查看，或点击固定展开；Escape 关闭")
        .accessibilityValue(presentation.isVisible ? "已展开" : "已收起")
    }
}

@MainActor
private struct BundledTeachingPrompt {
    let text: String
    let version: String
    let hash: String
    init(resource: String) {
        text = PaperResources.resources.url(forResource: resource, withExtension: "md")
            .flatMap { try? String(contentsOf: $0, encoding: .utf8) } ?? ""
        version = text.split(separator: "\n").first.map { String($0).replacingOccurrences(of: "EnglishX ", with: "") } ?? "未读取到版本"
        hash = text.isEmpty ? "" : SHA256.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
    }
}

// Reads the actual completed package, never estimates a version from its creation date.
private struct CompletedProcessingRecipe: Decodable {
    let model: String?
    let effort: String?
    let promptVersion: String?
    let promptSHA256: String?
    let characterPromptVersion: String?
    let characterPromptSHA256: String?
    let revisionSource: String?
    let alignmentMethod: String?
    let contentKind: String?
    let asrModel: String?
    let asrRecipeVersion: String?
    let learningRecipeVersion: String?
    let learningPromptSHA256: String?
    let sentenceTranslationPromptSHA256: String?
    let translationAlignmentPromptSHA256: String?
    let pronunciationReferenceAccent: String?
}

struct ProcessingRulesLayer: View {
    @ObservedObject var presentation: ProcessingRulesPresentation
    let anchor: Anchor<CGRect>?
    let effort: String
    let agentLabel: String
    let completedPackage: String?
    let recipeTitle: String
    var body: some View {
        GeometryReader { geometry in
            if presentation.isVisible, let anchor {
                let trigger = geometry[anchor]
                let width = min(CGFloat(470), max(0, geometry.size.width - 32))
                let below = max(0, geometry.size.height - trigger.maxY - 16)
                let above = max(0, trigger.minY - 40)
                let showBelow = below >= above
                let height = min(CGFloat(540), max(120, showBelow ? below : above))
                let x = min(max(16, trigger.maxX - width), max(16, geometry.size.width - width - 16))
                let proposedY = showBelow ? trigger.maxY + 8 : trigger.minY - height - 8
                let y = min(max(16, proposedY), max(16, geometry.size.height - height - 16))
                if presentation.pinned {
                    Color.clear.contentShape(Rectangle()).onTapGesture { presentation.close() }
                }
                ProcessingRulesCard(presentation: presentation, effort: effort, agentLabel: agentLabel, completedPackage: completedPackage, recipeTitle: recipeTitle)
                    .frame(width: width, height: height)
                    .position(x: x + width / 2, y: y + height / 2)
                    .onHover { presentation.hoverPanel($0) }
            }
        }
        .allowsHitTesting(presentation.isVisible)
    }
}

@MainActor
private struct ProcessingRulesCard: View {
    @ObservedObject var presentation: ProcessingRulesPresentation
    let effort: String
    let agentLabel: String
    let completedPackage: String?
    let recipeTitle: String
    @State private var showPrompts = false
    @State private var recipe: CompletedProcessingRecipe?
    private let teaching = BundledTeachingPrompt(resource: "teaching-prompt")
    private let characters = BundledTeachingPrompt(resource: "character-prompt")
    private let learning = BundledTeachingPrompt(resource: "library-learning-prompt")
    private let sentences = BundledTeachingPrompt(resource: "sentence-translations-prompt")
    private let translationAlignment = BundledTeachingPrompt(resource: "translation-alignment-prompt")

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("解析原理").font(EditorialTypography.text(17)).handwrittenInk()
                Spacer()
                Button { presentation.close() } label: { Image(systemName: "xmark").font(EditorialTypography.text(12)).handwrittenInk() }
                    .buttonStyle(.plain).accessibilityLabel("关闭解析原理")
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 17) {
                    Text("\(agentLabel) · \(effort) · 讲解 \(teaching.version.replacingOccurrences(of: "teaching-", with: "")) · 角色 \(characters.version.replacingOccurrences(of: "characters-", with: ""))")
                        .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                    VStack(alignment: .leading, spacing: 13) {
                        capability("1 · 提取声音", "ffmpeg：从视频分离音轨，原片保留。", state: "本地")
                        capability("2 · 听写对白", "Whisper small.en：听声音，并参考当前作品的专名。", state: "本地")
                        capability("3 · 对齐单词", "音频 DTW / ASR：估计词时；可选本地声学对齐兜底，无效就拦截。", state: "本地")
                        capability("4 · 判断角色", "影视对白才抽帧，结合对白与作品名给出角色建议。", state: "模型")
                        capability("5 · 解释词义", "结合上下文分批生成讲解，完整桥段仍保存为一条。", state: "模型")
                        capability("6 · 音标与短语", "补齐英美参考音标，按连续语义组合短语，不受听写分段限制。", state: "模型")
                        capability("7 · 整句翻译", "按完整语义翻译，衔接识别碎片；随当前句切换。", state: "模型")
                        capability("8 · 中文跟读", "关联中英文意群；使用原词时间同步强调对应中文。", state: "模型")
                        capability("9 · 存入片段库", "全部完成并校验后一次入库；失败保留中间结果，不发布半成品。", state: "本地")
                    }
                    Text("Agent 接收对白和相关文字，影视还会附抽帧。自定义程序有本机权限，请只使用可信程序。时间与角色仍需核对。")
                        .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                    if let method = recipe?.alignmentMethod {
                        Text("此片段词时：" + (method.contains("WAV2VEC2") ? "本地 CTC 声学对齐 · 待核对" : method.contains("fallback") ? "ASR 词时估计 · 待核对" : "音频 DTW 估计 · 待核对"))
                            .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                    }
                    if let kind = recipe?.contentKind, kind == "speech" || kind == "commentary" {
                        Text("此片段为演讲或解说，未做影视角色识别。")
                            .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                    }
                    Text("本地步骤不耗模型 token；看图和讲解会消耗。已有结果直接复用，日常播放不再调用模型。")
                        .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                    divider
                    VStack(alignment: .leading, spacing: 7) {
                        Text("规则版本").font(EditorialTypography.text(13)).handwrittenInk()
                        versionRow("讲解", teaching)
                        versionRow("角色", characters)
                        versionRow("音标与短语", learning)
                        versionRow("整句翻译", sentences)
                        versionRow("中文跟读", translationAlignment)
                        Text("只解释语境，不改原话和时间；角色结果保留依据，自动结果均待核对。")
                            .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted).fixedSize(horizontal: false, vertical: true)
                    }
                    if let recipe {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(recipeTitle).font(EditorialTypography.text(13)).handwrittenInk()
                            if let version = recipe.learningRecipeVersion {
                                Text("\(version) · 英美参考音标与整组短语")
                                Text("参考读音由模型生成，待核对；未检测视频实际口音或连读。")
                                    .foregroundStyle(Palette.muted)
                            }
                            Text("\(recipe.model ?? "未记录模型") · \(recipe.effort ?? "未记录强度")")
                            Text("\(recipe.promptVersion ?? "未记录讲解版本") · \(recipe.characterPromptVersion ?? "未记录角色版本")")
                            if let asr = recipe.asrModel {
                                Text("听写：\(asr) · \(recipe.asrRecipeVersion ?? "未记录版本")").foregroundStyle(Palette.muted)
                            }
                            if recipe.revisionSource == "manual-editor-v1" {
                                Text("包含校对修改 · 编辑器 v1").foregroundStyle(Palette.muted)
                            } else if recipe.revisionSource == "assisted-transcript-correction-v1" {
                                Text("字幕 / 音频支持的校对版本 · 待核对").foregroundStyle(Palette.muted)
                            }
                            if recipe.promptSHA256 == teaching.hash && recipe.characterPromptSHA256 == characters.hash && recipe.learningPromptSHA256 == learning.hash && recipe.learningRecipeVersion == learning.version && recipe.sentenceTranslationPromptSHA256 == sentences.hash && recipe.translationAlignmentPromptSHA256 == translationAlignment.hash {
                                Text("与当前提示词一致").foregroundStyle(Palette.muted)
                            } else {
                                Text("与当前提示词不同或版本未记录，需重新加工才能应用新规则。")
                                    .foregroundStyle(Palette.spoken)
                            }
                        }.font(EditorialTypography.text(12)).handwrittenInk().fixedSize(horizontal: false, vertical: true)
                    }
                    divider
                    Button { showPrompts.toggle(); presentation.pinForReading() } label: {
                        HStack(spacing: 6) {
                            Text(showPrompts ? "收起完整提示词" : "查看完整提示词")
                            Image(systemName: showPrompts ? "chevron.up" : "chevron.down").font(EditorialTypography.text(9)).handwrittenInk()
                        }.font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.ink)
                    }.buttonStyle(.plain)
                    if showPrompts {
                        Text("讲解").font(EditorialTypography.text(13)).handwrittenInk()
                        promptText(teaching.text)
                        Text("角色").font(EditorialTypography.text(13)).handwrittenInk()
                        promptText(characters.text)
                        Text("音标与短语").font(EditorialTypography.text(13)).handwrittenInk()
                        promptText(learning.text)
                        Text("整句翻译").font(EditorialTypography.text(13)).handwrittenInk()
                        promptText(sentences.text)
                        Text("中文意群对应").font(EditorialTypography.text(13)).handwrittenInk()
                        promptText(translationAlignment.text)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.trailing, 3).padding(.bottom, 4)
                .background { QuietScrollChrome() }
            }.scrollIndicators(.hidden)
        }
        .padding(20).foregroundStyle(Palette.ink)
        .background {
            PencilOutline(radius: 17).fill(Palette.ink.opacity(0.18)).offset(x: 3, y: 4)
            CrayonFill(color: Palette.paper).clipShape(PencilOutline(radius: 17))
            PencilOutline(radius: 17).stroke(Palette.ink.opacity(0.65), lineWidth: 1.3)
        }
        .task(id: completedPackage) {
            recipe = completedPackage.flatMap { try? Data(contentsOf: URL(fileURLWithPath: $0)) }
                .flatMap { try? JSONDecoder().decode(CompletedProcessingRecipe.self, from: $0) }
        }
    }
    private var divider: some View { Rectangle().fill(Palette.ink.opacity(0.12)).frame(height: 1) }
    private func capability(_ title: String, _ detail: String, state: String, missing: Bool = false) -> some View {
        HStack(alignment: .top, spacing: 10) {
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(EditorialTypography.text(13)).handwrittenInk()
                Text(detail).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 5)
            Text(state).font(EditorialTypography.text(10)).handwrittenInk().foregroundStyle(Palette.muted)
                .padding(.horizontal, 7).padding(.vertical, 4)
                .background((missing ? Palette.peach : Palette.sage).opacity(0.35), in: Capsule())
                .fixedSize()
        }
    }
    private func versionRow(_ title: String, _ prompt: BundledTeachingPrompt) -> some View {
        Text("\(title)  \(prompt.version)\(prompt.hash.isEmpty ? "" : " · " + prompt.hash.prefix(8))")
            .font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted).textSelection(.enabled)
    }
    private func promptText(_ value: String) -> some View {
        Text(value.isEmpty ? "未能读取提示词文件" : value)
            .font(EditorialTypography.text(12)).handwrittenInk().lineSpacing(4).foregroundStyle(Palette.muted)
            .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
    }
}

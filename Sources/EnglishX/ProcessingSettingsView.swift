import AppKit
import SwiftUI
import AVFoundation
import UniformTypeIdentifiers

@MainActor
final class EnglishXRoute: ObservableObject {
    @Published var settingsVisible = false
    @Published var homeVisible = true

    func showHome(learning: LearningMockModel) {
        learning.isPlaying = false
        learning.libraryVisible = false
        learning.dialoguePreviewTime = nil
        settingsVisible = false
        homeVisible = true
    }
}

struct SelectedVideo {
    let url: URL
    let seconds: Double
    let audioTracks: Int
    let subtitleTracks: Int
}

@MainActor
final class ProcessingSettingsModel: ObservableObject {
    let rules = ProcessingRulesPresentation()
    @Published var connectionStatus = "尚未检查连接"
    @Published var checkingConnection = false
    @Published var report: AgentConnectionReport?
    @Published var agent = AgentSelection.read()
    @Published var kind = "fiction"
    @Published var backupEnabled = RemoteMedia.backupRepository != nil
    var destination: String? { backupEnabled ? RemoteMedia.backupRepository : nil }
    func reloadSelection() {
        let selected = AgentSelection.read()
        if agent != selected { report = nil; connectionFailed = false; agent = selected }
    }
    @Published var connectionFailed = false
    @Published var video: SelectedVideo?
    @Published var thumbnail: NSImage?
    @Published var videoStatus = "选择想练习的视频，先检查时长和音轨。"
    @Published var inspectingVideo = false
    @Published var videoFailed = false
    @Published var processing = false
    @Published var processingStatus = ""
    @Published var processingFailed = false
    @Published var completedPackage: String?
    @Published var workHint = ""
    @Published var review: ClipReviewModel?
    @Published var reviewVisible = false
    var onImported: ((String) -> Void)?
    let pipeline: ImportPipeline
    init(restoreTask: Bool = true) {
        pipeline = ImportPipeline(restore: restoreTask)
        pipeline.changed = { [weak self] in self?.syncPipeline() }
        pipeline.imported = { [weak self] id in self?.onImported?(id) }
        syncPipeline()
        kind = pipeline.state?.kind ?? "fiction"
        if let source = pipeline.state?.source, FileManager.default.fileExists(atPath: source) { inspect(URL(fileURLWithPath: source), restoring: true) }
    }
    private func syncPipeline() {
        processing = pipeline.running
        processingStatus = pipeline.state?.message ?? ""
        processingFailed = pipeline.state?.failed ?? false
        completedPackage = pipeline.state?.package
        if pipeline.state?.phase == "done", let video, !FileManager.default.fileExists(atPath: video.url.path) { self.video = nil; thumbnail = nil }
    }
    var resumeAvailable: Bool { pipeline.canResume && (video == nil || video?.url.path == pipeline.state?.source) }
    func startProcessing(effort: String) {
        guard !processing, review?.saving != true, !pipeline.needsDecision else { return }
        if resumeAvailable { pipeline.resume(); return }
        guard let video, video.audioTracks > 0 else { return }
        reloadSelection()
        pipeline.start(source: video.url, effort: effort,
                       workHint: String(workHint.trimmingCharacters(in: .whitespacesAndNewlines).prefix(160)),
                       kind: kind, archiveRepository: destination)
    }
    func cancelProcessing() { pipeline.cancel(); review?.cancel() }
    func openReview(_ path: String) {
        guard !processing, review?.saving != true else { return }
        rules.close()
        if review?.packageURL.path == path { reviewVisible = true; return }
        do {
            review?.close()
            review = try ClipReviewModel(packageURL: URL(fileURLWithPath: path)); reviewVisible = true
        } catch { processingFailed = true; processingStatus = "无法打开这个片段的校对资料。" }
    }
    func checkConnection() {
        guard !checkingConnection else { return }
        reloadSelection()
        checkingConnection = true; connectionFailed = false
        connectionStatus = "正在检查 Agent…"
        Task {
            defer { checkingConnection = false }
            do {
                let report = try await AgentProbe.check()
                self.report = report
                connectionStatus = report.capabilities.contains("image") ? "支持文字与画面" : "仅文字 · 适合演讲和解说"
            } catch {
                report = nil; connectionFailed = true
                connectionStatus = (error as? CodexProbeError)?.errorDescription ?? "连接检查失败，请重试。"
            }
        }
    }
    func chooseVideo() {
        guard !processing, !inspectingVideo, !pipeline.needsDecision else { return }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.movie, .mpeg4Movie, .quickTimeMovie]
        panel.allowsMultipleSelection = false; panel.canChooseDirectories = false
        panel.prompt = "选择视频"
        guard let window = NSApp.keyWindow ?? NSApp.windows.first(where: { $0 is PaperWindow && $0.isVisible }) else { return }
        panel.beginSheetModal(for: window) { [weak self] result in
            guard result == .OK, let url = panel.url else { return }
            Task { @MainActor in self?.inspect(url) }
        }
    }
    func acceptDrop(_ providers: [NSItemProvider], accepted: @escaping () -> Void = {}) -> Bool {
        guard !processing, !inspectingVideo, !pipeline.needsDecision else { return false }
        guard providers.count == 1, let provider = providers.first,
              provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) else {
            videoFailed = true; videoStatus = "请一次拖入一个本地视频。"; return false
        }
        provider.loadItem(forTypeIdentifier: UTType.fileURL.identifier, options: nil) { [weak self] value, _ in
            let url: URL?
            if let file = value as? URL { url = file }
            else if let data = value as? Data { url = URL(dataRepresentation: data, relativeTo: nil) }
            else { url = nil }
            Task { @MainActor in
                guard let self else { return }
                guard let url, url.isFileURL else {
                    self.videoFailed = true; self.videoStatus = "暂时无法读取拖入的文件。"; return
                }
                accepted(); self.inspect(url)
            }
        }
        return true
    }
    private func inspect(_ url: URL, restoring: Bool = false) {
        guard !processing, !inspectingVideo, (!pipeline.needsDecision || restoring) else { return }
        let continuing = !restoring && pipeline.canResume && pipeline.state?.source == url.path
        if !restoring && !continuing { pipeline.resetPresentation() }
        inspectingVideo = true; videoFailed = false; video = nil; thumbnail = nil
        workHint = restoring || continuing ? pipeline.state?.workHint ?? "" : ""
        if !restoring && !continuing { processingStatus = ""; completedPackage = nil }
        videoStatus = "正在读取视频信息…"
        Task {
            defer { inspectingVideo = false }
            do {
                let values = try url.resourceValues(forKeys: [.isRegularFileKey])
                guard values.isRegularFile == true else { videoFailed = true; videoStatus = "请选择一个视频文件。"; return }
                let asset = AVURLAsset(url: url)
                let duration = try await asset.load(.duration)
                let seconds = CMTimeGetSeconds(duration)
                let videos = try await asset.loadTracks(withMediaType: .video)
                let audio = try await asset.loadTracks(withMediaType: .audio)
                let subtitles = try await asset.loadTracks(withMediaType: .subtitle)
                guard seconds.isFinite, seconds > 0, !videos.isEmpty else {
                    videoFailed = true; videoStatus = "这个文件没有可用的视频轨道或时长。"; return
                }
                video = SelectedVideo(url: url, seconds: seconds, audioTracks: audio.count, subtitleTracks: subtitles.count)
                let generator = AVAssetImageGenerator(asset: asset)
                generator.appliesPreferredTrackTransform = true
                generator.maximumSize = CGSize(width: 520, height: 320)
                if let frame = try? await generator.image(at: CMTime(seconds: min(1, seconds / 2), preferredTimescale: 600)) {
                    thumbnail = NSImage(cgImage: frame.image, size: .zero)
                }
                videoFailed = audio.isEmpty
                videoStatus = audio.isEmpty ? "未找到音轨，不能识别对白。" : "视频已选择，尚未开始加工。原文件保持不变。"
            } catch {
                videoFailed = true; videoStatus = "暂时无法读取这个视频，请检查文件格式和访问权限。"
            }
        }
    }
}

struct EnglishXRootView: View {
    @ObservedObject var route: EnglishXRoute
    @ObservedObject var learning: LearningMockModel
    @ObservedObject var processing: ProcessingSettingsModel
    @ObservedObject var menus: PaperMenus
    var returnHome: () -> Void
    var body: some View {
        ZStack {
            Group {
                if route.homeVisible || learning.clips.isEmpty {
                    EnglishXHomeView {
                        if learning.clips.isEmpty { route.settingsVisible = true }
                        else { route.homeVisible = false }
                    }
                        .onDrop(of: [.fileURL], isTargeted: nil) { providers in
                            processing.acceptDrop(providers) { route.settingsVisible = true }
                        }
                } else {
                    LearningMockView(model: learning, importVideo: { providers in
                        processing.acceptDrop(providers) {
                            learning.isPlaying = false
                            menus.close()
                            route.settingsVisible = true
                        }
                    }, acceptingVideo: !processing.processing && !processing.inspectingVideo,
                       interactionEnabled: !route.settingsVisible, returnHome: returnHome)
                }
            }
                .opacity(route.settingsVisible ? 0 : 1)
                .allowsHitTesting(!route.settingsVisible)
                .accessibilityHidden(route.settingsVisible)
            if route.settingsVisible {
                ProcessingSettingsView(model: processing,
                    studyPackage: learning.clips.isEmpty ? nil : learning.clip.mediaURL?.deletingLastPathComponent().appendingPathComponent("clip.json").path,
                    back: { route.settingsVisible = false },
                    showStudy: { route.homeVisible = false; route.settingsVisible = false })
            }
        }
        .environmentObject(menus)
        .overlayPreferenceValue(PaperMenuAnchors.self) { anchors in PaperMenuLayer(menus: menus, anchors: anchors) }
        .onChange(of: menus.isOpen) { _, open in
            learning.menuTracking = open
            if !open { learning.revealControls(for: 0.6) }
        }
        .onChange(of: route.settingsVisible) { _, _ in menus.close() }
    }
}

struct ProcessingSettingsView: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var model: ProcessingSettingsModel
    let studyPackage: String?
    let back: () -> Void
    var showStudy: (() -> Void)? = nil
    @AppStorage("processing.effort") private var effort = "low"
    var body: some View {
        Group {
            if model.reviewVisible, let review = model.review {
                ClipReviewView(model: review, effort: effort, back: {
                    guard !review.saving else { return }
                    review.stopPreview(); model.reviewVisible = false
                }, completed: { file, id in
                    review.close(); model.review = nil; model.reviewVisible = false
                    model.completedPackage = file; model.processingFailed = false
                    model.processingStatus = "校对已保存，分析已更新。"
                    model.onImported?(id)
                })
            } else { settingsContent }
        }
    }
    private var settingsContent: some View {
        GeometryReader { geometry in
            ScrollView {
                VStack(alignment: .leading, spacing: 38) {
                    HStack(spacing: 16) {
                        Button(action: back) { Image(systemName: "arrow.left") }
                            .buttonStyle(PaintedButtonStyle(color: Palette.sage)).accessibilityLabel("返回学习")
                        Text("设置").font(Palette.handwriting(30))
                    }
                    if geometry.size.width >= 780 {
                        HStack(alignment: .top, spacing: 0) {
                            modelSection.frame(width: 240, alignment: .leading).padding(.trailing, 30)
                            SettingsPencilDivider()
                                .stroke(Palette.ink.opacity(0.23), style: StrokeStyle(lineWidth: 1, lineCap: .round))
                                .frame(width: 6, height: max(330, geometry.size.height - 195))
                                .padding(.vertical, 18).padding(.trailing, 34)
                                .accessibilityHidden(true)
                            videoSection.frame(maxWidth: .infinity, alignment: .leading)
                        }
                    } else {
                        VStack(alignment: .leading, spacing: 30) {
                            modelSection
                            RoundedRectangle(cornerRadius: 1).fill(Palette.ink.opacity(0.18))
                                .frame(height: 1).padding(.horizontal, 12).padding(.vertical, 2)
                            videoSection
                        }
                    }
                }
                .frame(maxWidth: 1000, alignment: .leading).frame(maxWidth: .infinity, alignment: .top)
                .padding(.horizontal, geometry.size.width >= 780 ? 48 : 30)
                .padding(.top, 46).padding(.bottom, 40)
                .background { QuietScrollChrome() }
            }
            .scrollIndicators(.hidden)
        }
        .foregroundStyle(Palette.ink)
        .overlayPreferenceValue(ProcessingRulesAnchor.self) { anchor in
            ProcessingRulesLayer(presentation: model.rules, anchor: anchor, effort: effort, agentLabel: model.agent.label,
                completedPackage: model.completedPackage ?? studyPackage,
                recipeTitle: model.completedPackage == nil ? "当前学习片段使用" : "这份结果使用")
        }
        .onAppear { model.reloadSelection() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in model.reloadSelection() }
        .onDisappear { model.rules.close() }
    }
    private var modelSection: some View {
        VStack(alignment: .leading, spacing: 24) {
            Text("模型").font(Palette.handwriting(23))
            Text(model.agent.label).font(EditorialTypography.text(19)).handwrittenInk().textSelection(.enabled)
            HStack(spacing: 12) {
                if let report = model.report, !report.efforts.isEmpty {
                    PaperChoice(title: "推理强度", value: effort,
                                options: report.efforts.map { PaperOption(value: $0, label: $0) }) { effort = $0 }
                } else {
                    Text(effort).font(EditorialTypography.text(13)).handwrittenInk().foregroundStyle(Palette.muted)
                        .padding(.horizontal, 10).padding(.vertical, 8)
                        .background(Palette.sage.opacity(0.16), in: Capsule())
                }
                Button(model.checkingConnection ? "检查中…" : (model.report == nil ? "检查" : "已检查")) { model.checkConnection() }
                    .buttonStyle(PaintedButtonStyle(color: model.report == nil ? Palette.yellow : Palette.sage))
                    .disabled(model.checkingConnection)
            }
            if let report = model.report {
                Text(model.connectionStatus).font(EditorialTypography.text(13)).handwrittenInk()
                    .foregroundStyle(Palette.muted)
                    .help(report.provider == "command" ? "仅检查适配器声明的能力，尚未生成内容。" : "只检查本机登录和模型目录。")
            }
            if model.connectionFailed {
                Text(model.connectionStatus).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.spoken)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .onChange(of: model.report?.efforts) { _, efforts in
            if let efforts, !efforts.contains(effort), let suggested = model.report?.defaultEffort { effort = suggested }
        }
    }
    private var videoSection: some View {
        VStack(alignment: .leading, spacing: 22) {
            HStack {
                Text("视频").font(Palette.handwriting(23))
                Spacer()
                ProcessingRulesBadge(presentation: model.rules)
            }
            VideoImportZone(model: model)
            if model.video != nil {
                HStack(spacing: 12) {
                    PaperChoice(title: "视频类型", value: model.kind, options: [
                        PaperOption(value: "fiction", label: "影视对白"),
                        PaperOption(value: "speech", label: "演讲"),
                        PaperOption(value: "commentary", label: "比赛解说")
                    ]) { model.kind = $0 }
                    TextField("作品名（选填）", text: $model.workHint)
                    .textFieldStyle(.plain).font(EditorialTypography.text(14)).handwrittenInk().tint(Palette.ink)
                    .padding(.horizontal, 16).padding(.vertical, 13)
                    .background(Palette.paper.opacity(model.workHint.isEmpty ? 0 : 0.8), in: RoundedRectangle(cornerRadius: 18))
                    .overlay(RoundedRectangle(cornerRadius: 18).stroke(.white.opacity(0.7), lineWidth: 0.8))
                    .shadow(color: Palette.ink.opacity(0.04), radius: 6, y: 2)
                    .animation(reduceMotion ? nil : .easeInOut(duration: 0.26), value: model.workHint.isEmpty)
                    .disabled(model.processing || model.resumeAvailable)
                    .accessibilityLabel("作品名，可选，帮助识别剧中角色")
                }.disabled(model.processing || model.resumeAvailable)
                if !model.processing, !model.resumeAvailable, !model.pipeline.needsDecision, let repo = RemoteMedia.backupRepository {
                    Button { model.backupEnabled.toggle() } label: {
                        Label("私有备份 · " + repo, systemImage: model.backupEnabled ? "checkmark.square" : "square")
                    }.buttonStyle(.plain).font(EditorialTypography.text(13)).handwrittenInk().foregroundStyle(Palette.muted)
                }
            }
            if model.videoFailed {
                Text(model.videoStatus).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.spoken)
            }
            HStack(spacing: 15) {
                if model.processing {
                    Button("暂停任务") { model.cancelProcessing() }.buttonStyle(PaintedButtonStyle(color: Palette.peach))
                } else {
                    Button(model.resumeAvailable ? "继续任务" : (model.destination == nil ? "解析到本地" : "解析并备份")) { model.startProcessing(effort: effort) }.buttonStyle(PaintedButtonStyle(color: Palette.yellow))
                        .disabled(model.pipeline.needsDecision || (!model.resumeAvailable && (model.video == nil || model.videoFailed || model.inspectingVideo)))
                }
                if model.resumeAvailable, !model.processing {
                    Button("重新开始") { model.pipeline.resetPresentation() }
                        .buttonStyle(.plain).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                }
                if model.completedPackage != nil {
                    Button("查看片段") {
                        if let path = model.completedPackage { model.onImported?(URL(fileURLWithPath: path).deletingLastPathComponent().lastPathComponent) }
                        (showStudy ?? back)()
                    }.buttonStyle(PaintedButtonStyle(color: Palette.sage))
                }
                if let path = model.completedPackage ?? studyPackage {
                    Button(model.review?.changed == true ? "继续校对" : "校对片段") { model.openReview(path) }
                        .buttonStyle(.plain).font(EditorialTypography.text(12)).handwrittenInk().foregroundStyle(Palette.muted)
                        .accessibilityLabel(model.review?.changed == true ? "继续校对当前学习片段" : "校对当前学习片段")
                        .disabled(model.processing)
                }
                Spacer(minLength: 0)
            }
            ImportPipelinePanel(pipeline: model.pipeline)

        }
    }
}

private struct SettingsPencilDivider: Shape {
    func path(in rect: CGRect) -> Path {
        var path = Path()
        path.move(to: CGPoint(x: rect.midX - 0.4, y: 0))
        path.addCurve(to: CGPoint(x: rect.midX + 0.4, y: rect.height),
                      control1: CGPoint(x: rect.midX + 0.7, y: rect.height * 0.34),
                      control2: CGPoint(x: rect.midX - 0.7, y: rect.height * 0.7))
        return path
    }
}

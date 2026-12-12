import AVFoundation
import CryptoKit
import Foundation

struct ImportTaskState: Codable {
    let id: String, source: String, effort: String, workHint: String
    var kind: String?  // Legacy tasks used fiction.
    var archiveRepository: String?
    var phase = "analysis"
    var package: String?
    var message = "正在准备…"
    var failed = false
    var usesBackup: Bool { archiveRepository != nil || ["backup", "verification", "ready"].contains(phase) }
    var stages: [String] { usesBackup ? ["解析", "备份", "验收"] : ["本地入库"] }
    mutating func finishAnalysis(packagePath: String) {
        package = packagePath
        phase = archiveRepository == nil ? "done" : "backup"
        if phase == "done" { message = "已加入本地片段库。" }
    }
}
struct ImportCleanupPlan: Decodable {
    struct File: Decodable {
        let path: String, sha256: String
        let bytes: Int64, allocatedBytes: Int64, device: UInt64, inode: UInt64, links: Int
    }
    let packageID: String, packageSHA256: String
    let owned: [File]
    let external: File?
    func estimatedBytes(includeSource: Bool) -> Int64 {
        let files = owned + (includeSource ? external.map { [$0] } ?? [] : [])
        let groups = Dictionary(grouping: files, by: { "\($0.device):\($0.inode)" })
        return groups.values.reduce(0) { $0 + ($1.count == $1[0].links ? $1[0].allocatedBytes : 0) }
    }
}

@MainActor
final class ImportPipeline: ObservableObject {
    @Published private(set) var state: ImportTaskState?
    @Published private(set) var running = false
    @Published private(set) var cleanupPlan: ImportCleanupPlan?
    @Published var confirmingCleanup = false
    @Published var includeSource = false
    @Published private(set) var freedBytes: Int64?
    var changed: (() -> Void)?
    var imported: ((String) -> Void)?
    private var cleanupPlanHash: String?
    private var process: Process?
    private var task: Task<Void, Never>?
    static var directory: URL { ClipLibrary.directory.deletingLastPathComponent().appendingPathComponent("Jobs") }
    var job: URL? { state.map { Self.directory.appendingPathComponent($0.id) } }
    var needsDecision: Bool { state?.phase == "ready" }
    var canResume: Bool { state != nil && !running && !["ready", "done"].contains(state!.phase) }
    var step: Int {
        switch state?.phase { case "backup": return 1; case "verification": return 2; case "ready", "done": return 3; default: return 0 }
    }
    init(restore: Bool = true) {
        guard restore else { return }
        let files = (try? FileManager.default.contentsOfDirectory(at: Self.directory, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
        let latest = files.sorted { a,b in
            ((try? a.appendingPathComponent("task.json").resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast) >
            ((try? b.appendingPathComponent("task.json").resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast)
        }.first
        guard let latest, let data = try? Data(contentsOf: latest.appendingPathComponent("task.json")),
              var saved = try? JSONDecoder().decode(ImportTaskState.self, from: data), saved.id == latest.lastPathComponent,
              saved.id.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil,
              ["analysis", "backup", "verification", "ready", "done"].contains(saved.phase) else { return }
        if !["ready", "done"].contains(saved.phase) { saved.message = "上次任务已暂停，可继续。" }
        state = saved; loadPlan()
        if saved.phase == "ready", cleanupPlan == nil {
            state?.phase = FileManager.default.fileExists(atPath: latest.appendingPathComponent("preview-videos.json").path) ? "verification" : "backup"
            state?.message = "清理记录不完整，请继续验收。"
        }
        if let data = try? Data(contentsOf: latest.appendingPathComponent("cleanup-result.json")),
           let result = try? JSONSerialization.jsonObject(with: data) as? [String: Any] { freedBytes = (result["freedBytes"] as? NSNumber)?.int64Value }
    }
    @discardableResult private func save() -> Bool {
        guard let job, let state else { return false }
        var success = true
        do {
            try FileManager.default.createDirectory(at: job, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            try JSONEncoder().encode(state).write(to: job.appendingPathComponent("task.json"), options: .atomic)
        } catch { self.state?.failed = true; self.state?.message = "无法保存任务进度。"; success = false }
        changed?(); return success
    }
    func resetPresentation() {
        guard !running, !needsDecision else { return }
        state = nil; cleanupPlan = nil; cleanupPlanHash = nil; freedBytes = nil; changed?()
    }
    func start(source: URL, effort: String, workHint: String, kind: String, archiveRepository: String?) {
        guard !running, !needsDecision else { return }
        state = ImportTaskState(id: UUID().uuidString.replacingOccurrences(of: "-", with: "").lowercased(), source: source.path, effort: effort, workHint: workHint, kind: kind, archiveRepository: archiveRepository)
        cleanupPlan = nil; includeSource = false; freedBytes = nil; guard save() else { return }; resume()
    }
    func cancel() { task?.cancel(); if process?.isRunning == true { process?.terminate() } }
    func keepLocal() {
        guard needsDecision, !running else { return }
        confirmingCleanup = false; state?.phase = "done"; state?.message = "已验收，本地文件已保留。"; save()
    }
    private func loadPlan() {
        guard let job else { return }
        guard let data = try? Data(contentsOf: job.appendingPathComponent("cleanup-plan.json")),
              let plan = try? JSONDecoder().decode(ImportCleanupPlan.self, from: data),
              plan.packageID == state?.package.map({ URL(fileURLWithPath: $0).deletingLastPathComponent().lastPathComponent }) else {
            cleanupPlan = nil; cleanupPlanHash = nil; return
        }
        cleanupPlan = plan
        cleanupPlanHash = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
    }
    private func worker(_ action: String, extra: [String] = []) async throws {
        guard let job, let script = Bundle.englishXResources.url(forResource: "pipeline_archive", withExtension: "py") else { throw CodexProbeError.invalid }
        try Task.checkCancellation()
        guard let repo = state?.archiveRepository, repo == RemoteMedia.backupRepository else {
            state?.failed = true
            state?.message = "备份配置已变化，请核对目标仓库。已保留本地文件。"
            throw CodexProbeError.invalid
        }
        let p = Process()
        p.environment = ProcessInfo.processInfo.environment.merging(["ENGLISHX_ARCHIVE_REPOSITORY": repo]) { _, pinned in pinned }
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = ["-B", "-u", script.path, action, "--job", job.path, "--library", ClipLibrary.directory.path] + extra
        process = p
        try await ProcessingJobRunner.run(process: p) { [weak self] event in self?.receive(event) }
        try Task.checkCancellation()
    }
    private func receive(_ event: ProcessingEvent) {
        state?.message = event.message ?? state?.message ?? ""
        if event.stage == "failed" { state?.failed = true }
        if let freed = event.freedBytes { freedBytes = freed }
        if !save(), process?.isRunning == true { process?.terminate() }
    }
    func resume() {
        guard canResume, let job, let saved = state else { return }
        guard save() else { return }; running = true; state?.failed = false; changed?()
        task = Task { [weak self] in
            guard let self else { return }
            defer { self.running = false; self.process = nil; self.task = nil; self.changed?() }
            do {
                if saved.usesBackup { try await worker("check") }
                if state?.phase == "analysis" {
                    guard let script = Bundle.englishXResources.url(forResource: "ingest", withExtension: "py") else { throw CodexProbeError.invalid }
                    let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
                    p.arguments = ["-B", "-u", script.path, "--source", saved.source, "--library", ClipLibrary.directory.path, "--model", ClipLibrary.modelURL.path, "--kind", saved.kind ?? "fiction", "--effort", saved.effort, "--work", saved.workHint]
                    process = p; var completed: String?
                    try await ProcessingJobRunner.run(process: p) { [weak self] event in
                        self?.receive(event)
                        if event.stage == "completed", let path = event.package { completed = path }
                    }
                    try Task.checkCancellation()
                    guard let completed, let data = try? Data(contentsOf: URL(fileURLWithPath: completed)), let package = try? JSONDecoder().decode(ClipPackage.self, from: data), package.validated() else { throw CodexProbeError.invalid }
                    state?.finishAnalysis(packagePath: completed)
                    imported?(package.id)
                    guard save() else { throw CodexProbeError.invalid }
                }
                if state?.phase == "backup" { try await worker("prepare"); state?.phase = "verification"; guard save() else { throw CodexProbeError.invalid } }
                if state?.phase == "verification" {
                    state?.message = "验证真实播放与后段跳转…"; save()
                    let data = try Data(contentsOf: job.appendingPathComponent("preview-videos.json"))
                    guard let asset = try JSONDecoder().decode([RemoteVideoAsset].self, from: data).first else { throw CodexProbeError.invalid }
                    let proof = try await NativeArchiveProbe.verify(asset, manifest: job.appendingPathComponent("preview-videos.json"), packageID: asset.videoID)
                    try proof.write(to: job.appendingPathComponent("native-proof.json"), options: .atomic)
                    try await worker("publish"); state?.phase = "ready"; state?.failed = false; loadPlan(); save()
                    if let path = state?.package { imported?(URL(fileURLWithPath: path).deletingLastPathComponent().lastPathComponent) }
                }
            } catch {
                if Task.isCancelled { state?.message = "已暂停，可从已完成的步骤继续。"; state?.failed = false }
                else if state?.failed != true { state?.message = "这一步未完成，资料已保留，可继续重试。"; state?.failed = true }
                save()
            }
        }
    }
    func requestCleanup() {
        loadPlan()
        guard cleanupPlan != nil else { state?.phase = "verification"; state?.message = "清理记录发生变化，请继续验收。"; save(); return }
        includeSource = false
        if let job, let data = try? Data(contentsOf: job.appendingPathComponent("cleanup-progress.json")),
           let value = try? JSONSerialization.jsonObject(with: data) as? [String: Any] { includeSource = value["includeSource"] as? Bool ?? false }
        confirmingCleanup = true
    }
    func cleanup() {
        guard needsDecision, confirmingCleanup, !running, cleanupPlan != nil, let hash = cleanupPlanHash else { return }
        let include = includeSource
        confirmingCleanup = false; running = true; state?.failed = false; changed?()
        task = Task { [weak self] in
            guard let self else { return }
            defer { running = false; process = nil; task = nil; changed?() }
            do {
                // The confirmation hashes the exact displayed plan; no silent rebuild.
                try await worker("cleanup", extra: ["--confirm", hash] + (include ? ["--include-source"] : []))
                state?.phase = "done"; state?.failed = false; save()
            } catch {
                if state?.failed != true { state?.failed = true; state?.message = "清理未完成，剩余文件已保留，请查看任务状态。" }
                save()
            }
        }
    }
}

enum NativeArchiveProbe {
    @MainActor static func verify(_ asset: RemoteVideoAsset, manifest: URL, packageID: String) async throws -> Data {
        let stream = try await RemoteVideoStream.start(asset, manifest: manifest)
        defer { stream.stop() }
        let player = AVPlayer(url: stream.url); player.isMuted = true
        player.currentItem?.preferredForwardBufferDuration = 3
        defer { player.pause(); player.replaceCurrentItem(with: nil) }
        guard let item = player.currentItem else { throw CodexProbeError.invalid }
        let duration = try await item.asset.load(.duration).seconds
        guard duration.isFinite, duration > 0 else { throw CodexProbeError.invalid }
        player.playImmediately(atRate: 1)
        let threshold = min(0.6, duration * 0.1)
        for _ in 0..<160 {
            try await Task.sleep(for: .milliseconds(250))
            if item.status == .failed { throw CodexProbeError.invalid }
            if player.currentTime().seconds > threshold { break }
        }
        guard player.currentTime().seconds > threshold else { throw CodexProbeError.invalid }
        let target = duration * 0.85
        let sought = await player.seek(to: CMTime(seconds: target, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
        guard sought else { throw CodexProbeError.invalid }
        player.playImmediately(atRate: 1)
        for _ in 0..<160 {
            try await Task.sleep(for: .milliseconds(250))
            if item.status == .failed { throw CodexProbeError.invalid }
            if player.currentTime().seconds > target + min(0.2, duration * 0.02) { break }
        }
        guard player.currentTime().seconds > target + min(0.2, duration * 0.02) else { throw CodexProbeError.invalid }
        return try JSONSerialization.data(withJSONObject: ["packageID":packageID,"sha256":asset.sha256,"nativeAVPlayerVerified":true,"duration":duration,"seekTarget":target,"playbackAfterSeek":player.currentTime().seconds])
    }
}

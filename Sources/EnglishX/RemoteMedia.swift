import Foundation

struct RemoteVideoPart: Codable {
    let asset: String, sha256: String
    let offset: Int64, bytes: Int64
}
struct RemoteVideoAsset: Codable {
    let videoID: String, repository: String, tag: String, asset: String, sha256: String
    let bytes: Int64
    let parts: [RemoteVideoPart]
    var valid: Bool {
        guard ArchiveConfiguration.valid(repository), videoID.range(of: "^[a-f0-9]{32}$", options: .regularExpression) != nil,
              sha256.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
              tag == "object-" + sha256, bytes > 0, !parts.isEmpty else { return false }
        var offset: Int64 = 0
        for part in parts {
            guard part.offset == offset, part.bytes > 0, part.bytes <= 1_900_000_000,
                  part.bytes <= bytes - offset,
                  part.sha256.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
                  !part.asset.contains("/"), part.asset.hasSuffix(".bin") else { return false }
            offset += part.bytes
        }
        return offset == bytes
    }
}

/// Bind each installation to its own archive. An existing catalog grants
/// playback compatibility only, never consent to upload newly imported media.
struct ArchiveConfiguration {
    private(set) var readableRepository: String?
    private(set) var backupRepository: String?

    static func valid(_ name: String) -> Bool {
        name.range(of: #"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}\z"#, options: .regularExpression) != nil
    }

    init(directory: URL, environment: [String: String]) {
        let catalog = directory.appendingPathComponent("catalog.json")
        if FileManager.default.fileExists(atPath: catalog.path) {
            struct Header: Decodable { let schemaVersion: Int, repository: String }
            guard let data = try? Data(contentsOf: catalog),
                  let header = try? JSONDecoder().decode(Header.self, from: data),
                  header.schemaVersion == 1, Self.valid(header.repository) else { return }
            readableRepository = header.repository
        }
        let file = directory.appendingPathComponent("repository.txt")
        guard let raw = environment["ENGLISHX_ARCHIVE_REPOSITORY"] ?? (try? String(contentsOf: file, encoding: .utf8)) else { return }
        let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard Self.valid(name) else { readableRepository = nil; return }
        guard readableRepository == nil || readableRepository == name else { return }
        readableRepository = name
        backupRepository = name
    }
}

enum RemoteMedia {
    private static let configuration = ArchiveConfiguration(directory: directory, environment: ProcessInfo.processInfo.environment)
    static var backupRepository: String? { configuration.backupRepository }
    static var readableRepository: String? { configuration.readableRepository }
    static var directory: URL { ClipLibrary.directory.deletingLastPathComponent().appendingPathComponent("Archive") }
    static var manifest: URL { directory.appendingPathComponent("remote-videos.json") }
    private static let lock = NSLock()
    private static var date = Date.distantPast
    private static var cached: [String: RemoteVideoAsset] = [:]
    static func asset(for packageID: String) -> RemoteVideoAsset? {
        guard let repository = readableRepository else { return nil }
        lock.lock(); defer { lock.unlock() }
        let modified = (try? manifest.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
        if modified != date {
            let assets = (try? Data(contentsOf: manifest)).flatMap { try? JSONDecoder().decode([RemoteVideoAsset].self, from: $0) } ?? []
            cached = [:]
            for asset in assets where asset.valid && asset.repository == repository { cached[asset.videoID] = asset }
            date = modified
        }
        return cached[packageID]
    }
    static func merging(local: [RemoteVideoAsset], cloud: [RemoteVideoAsset], repository: String) -> [RemoteVideoAsset] {
        // Immutable local revision aliases may not have reached the cloud catalog yet.
        var rows: [String: RemoteVideoAsset] = [:]
        for asset in local + cloud where asset.valid && asset.repository == repository { rows[asset.videoID] = asset }
        return rows.values.sorted { $0.videoID < $1.videoID }
    }
    static func refresh() async {
        guard let repository = backupRepository else { return }
        await Task.detached(priority: .utility) {
            guard let gh = ["/opt/homebrew/bin/gh", "/usr/local/bin/gh"].first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else { return }
            func read(_ suffix: String) throws -> Data? {
                let process = Process(), pipe = Pipe()
                process.executableURL = URL(fileURLWithPath: gh)
                let headers = suffix.isEmpty ? [] : ["-H", "Accept: application/vnd.github.raw+json"]
                process.arguments = ["api", "--hostname", "github.com", "repos/" + repository + suffix] + headers
                process.standardOutput = pipe; process.standardError = FileHandle.nullDevice
                try process.run(); RemoteMediaProcesses.shared.add(process)
                defer { RemoteMediaProcesses.shared.remove(process) }
                let timeout = DispatchWorkItem { if process.isRunning { process.terminate() } }
                DispatchQueue.global().asyncAfter(deadline: .now() + 45, execute: timeout)
                let data = pipe.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit(); timeout.cancel()
                return process.terminationStatus == 0 ? data : nil
            }
            do {
                guard let info = try read(""),
                      let repo = try JSONSerialization.jsonObject(with: info) as? [String: Any],
                      repo["private"] as? Bool == true, repo["visibility"] as? String == "private",
                      (repo["full_name"] as? String)?.lowercased() == repository.lowercased(),
                      let data = try read("/contents/catalog.json"),
                      let object = try JSONSerialization.jsonObject(with: data) as? [String: Any],
                      object["repository"] as? String == repository, object["schemaVersion"] as? Int == 1,
                      let rows = object["videos"] as? [[String: Any]] else { return }
                let videos = try JSONSerialization.data(withJSONObject: rows)
                let decoded = try JSONDecoder().decode([RemoteVideoAsset].self, from: videos)
                guard decoded.allSatisfy({ $0.valid && $0.repository == repository }), Set(decoded.map(\.videoID)).count == decoded.count else { return }
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
                let local = (try? Data(contentsOf: manifest)).flatMap { try? JSONDecoder().decode([RemoteVideoAsset].self, from: $0) } ?? []
                let merged = try JSONEncoder().encode(merging(local: local, cloud: decoded, repository: repository))
                if (try? Data(contentsOf: manifest)) != merged { try merged.write(to: manifest, options: .atomic) }
                try data.write(to: directory.appendingPathComponent("catalog.json"), options: .atomic)
            } catch { /* Keep the last verified local index when offline. */ }
        }.value
    }
}

final class RemoteMediaProcesses: @unchecked Sendable {
    static let shared = RemoteMediaProcesses()
    private let lock = NSLock()
    private var processes: [Process] = []
    func add(_ p: Process) { lock.lock(); defer { lock.unlock() }; processes.append(p) }
    func remove(_ p: Process) { lock.lock(); defer { lock.unlock() }; processes.removeAll { $0 === p } }
    func stop() { lock.lock(); let list = processes; lock.unlock(); for p in list where p.isRunning { p.terminate() } }
}

final class RemoteVideoStream {
    let url: URL
    private let process: Process
    private init(url: URL, process: Process) { self.url = url; self.process = process }
    func stop() { if process.isRunning { process.terminate() }; RemoteMediaProcesses.shared.remove(process) }
    deinit { stop() }
    private final class Start: @unchecked Sendable {
        let lock = NSLock(); var process: Process?; var cancelled = false
        func begin(_ p: Process) throws {
            lock.lock(); defer { lock.unlock() }
            if cancelled { throw CancellationError() }
            try p.run(); process = p
        }
        func cancel() { lock.lock(); defer { lock.unlock() }; cancelled = true; if let process, process.isRunning { process.terminate() } }
    }
    static func start(_ asset: RemoteVideoAsset, manifest: URL = RemoteMedia.manifest) async throws -> RemoteVideoStream {
        let start = Start()
        return try await withTaskCancellationHandler {
            try await Task.detached(priority: .userInitiated) {
                guard asset.valid, asset.repository == RemoteMedia.readableRepository, let script = Bundle.englishXResources.url(forResource: "video_stream", withExtension: "py"),
                      let gh = ["/opt/homebrew/bin/gh", "/usr/local/bin/gh"].first(where: { FileManager.default.isExecutableFile(atPath: $0) }) else { throw MediaError.unavailable }
                let root = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Caches/EnglishX/Streaming/" + asset.videoID + "-" + asset.sha256)
                let process = Process(), pipe = Pipe()
                process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
                process.arguments = ["-B", script.path, "--manifest", manifest.path, "--video", asset.videoID, "--cache", root.path, "--gh", gh, "--repository", asset.repository]
                process.standardOutput = pipe; process.standardError = FileHandle.nullDevice
                try start.begin(process); RemoteMediaProcesses.shared.add(process)
                let timeout = DispatchWorkItem { if process.isRunning { process.terminate() } }
                DispatchQueue.global().asyncAfter(deadline: .now() + 60, execute: timeout)
                let data = pipe.fileHandleForReading.availableData; timeout.cancel()
                guard process.isRunning, let object = try? JSONSerialization.jsonObject(with: data) as? [String: String],
                      let text = object["url"], let url = URL(string: text), url.host == "127.0.0.1" else {
                    if process.isRunning { process.terminate() }; RemoteMediaProcesses.shared.remove(process); throw MediaError.unavailable
                }
                return RemoteVideoStream(url: url, process: process)
            }.value
        } onCancel: { start.cancel() }
    }
    enum MediaError: LocalizedError {
        case unavailable
        var errorDescription: String? { "视频连接失败，请检查网络及 GitHub 登录，点击重试。" }
    }
}

import XCTest
@testable import EnglishX

final class RemoteMediaTests: XCTestCase {
    func testPrivateArchiveIsOptInAndOldCatalogOnlyEnablesPlayback() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        func config(_ repo: String? = nil) -> ArchiveConfiguration {
            ArchiveConfiguration(directory: root, environment: repo.map { ["ENGLISHX_ARCHIVE_REPOSITORY": $0] } ?? [:])
        }
        XCTAssertNil(config().backupRepository)
        XCTAssertNil(config().readableRepository)
        XCTAssertEqual(config("owner/archive").backupRepository, "owner/archive")
        for invalid in ["", "../path", "owner/repo?x=1", "owner/repo/extra", "https://github.com/x/y", "user/.."] {
            XCTAssertNil(config(invalid).backupRepository)
        }
        let catalog = ["schemaVersion": 1, "repository": "reader/lessons"] as [String: Any]
        try JSONSerialization.data(withJSONObject: catalog).write(to: root.appendingPathComponent("catalog.json"))
        XCTAssertEqual(config().readableRepository, "reader/lessons")
        XCTAssertNil(config().backupRepository)
        XCTAssertNil(config("other/library").backupRepository)
        try "reader/lessons\n".write(to: root.appendingPathComponent("repository.txt"), atomically: true, encoding: .utf8)
        XCTAssertEqual(config().backupRepository, "reader/lessons")
        XCTAssertNil(config("").readableRepository)
    }
    func testCloudRefreshRetainsPendingImmutableRevisionAliases() {
        let sha = String(repeating: "b", count: 64)
        func asset(_ id: String) -> RemoteVideoAsset {
            RemoteVideoAsset(videoID: String(repeating: id, count: 32), repository: "reader/lessons", tag: "object-" + sha, asset: "part.bin", sha256: sha, bytes: 3,
                parts: [RemoteVideoPart(asset: "part.bin", sha256: sha, offset: 0, bytes: 3)])
        }
        let pending = asset("a"), cloud = asset("c")
        let merged = RemoteMedia.merging(local: [pending, cloud], cloud: [cloud], repository: "reader/lessons")
        XCTAssertEqual(Set(merged.map(\.videoID)), Set([pending.videoID, cloud.videoID]))
        XCTAssertTrue(merged.allSatisfy(\.valid))
    }
    func testAuthorizedCleanupKeepsActualLibraryUsable() throws {
        guard ProcessInfo.processInfo.environment["ENGLISHX_CLEANUP_PROBE"] == "1" else { throw XCTSkip("Optional actual cleanup acceptance") }
        let clips = ClipLibrary.load()
        XCTAssertFalse(clips.isEmpty)
        if let raw = ProcessInfo.processInfo.environment["ENGLISHX_EXPECTED_CLIPS"] {
            XCTAssertEqual(clips.count, try XCTUnwrap(Int(raw)))
        }
        for clip in clips {
            XCTAssertNotNil(clip.remoteAsset)
            XCTAssertFalse(FileManager.default.fileExists(atPath: clip.mediaURL!.path))
            XCTAssertTrue(FileManager.default.fileExists(atPath: clip.thumbnailURL!.path))
            XCTAssertFalse(clip.notes!.isEmpty)
            XCTAssertFalse(clip.lines.isEmpty)
        }
    }
    func testPortableRecoveredLibraryLoadsWithoutLocalMedia() throws {
        guard let path = ProcessInfo.processInfo.environment["ENGLISHX_ARCHIVE_PROBE"] else { throw XCTSkip("Optional real-archive recovery probe") }
        let work = URL(fileURLWithPath: path)
        let catalog = try JSONSerialization.jsonObject(with: Data(contentsOf: work.appendingPathComponent("catalog.json"))) as! [String: Any]
        let assets = try JSONDecoder().decode([RemoteVideoAsset].self, from: JSONSerialization.data(withJSONObject: catalog["videos"]!))
        let byID = Dictionary(uniqueKeysWithValues: assets.map { ($0.videoID, $0) })
        let clips = ClipLibrary.load(from: work.appendingPathComponent("portable-restore/Library"), remoteAsset: { byID[$0] })
        XCTAssertFalse(clips.isEmpty)
        if let raw = ProcessInfo.processInfo.environment["ENGLISHX_EXPECTED_CLIPS"] {
            XCTAssertEqual(clips.count, try XCTUnwrap(Int(raw)))
        }
        XCTAssertTrue(clips.allSatisfy { $0.remoteAsset != nil && $0.notes != nil })
        XCTAssertTrue(clips.allSatisfy { !FileManager.default.fileExists(atPath: $0.mediaURL!.path) })
    }
    func testMissingMediaRemainsInLibraryOnlyWithValidRemoteMapping() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let id = String(repeating: "a", count: 32), sha = String(repeating: "b", count: 64)
        let folder = root.appendingPathComponent(id)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let data: [String: Any] = ["schemaVersion":1,"id":id,"name":"Remote fixture","media":"media.mp4","reviewStatus":"needs-review","duration":1,
            "segments":[["id":0,"speaker":"未标注","text":"Hello.","start":0,"end":1,
                "words":[["id":"s0-w0","text":"Hello.","start":0,"end":1,
                    "analysis":["id":"s0-w0","lemma":"hello","partOfSpeech":"感叹词","meaningZh":"你好","explanationZh":"问候。","phrase":""]]]]]]
        try JSONSerialization.data(withJSONObject: data).write(to: folder.appendingPathComponent("clip.json"))
        XCTAssertTrue(ClipLibrary.load(from: root, remoteAsset: { _ in nil }).isEmpty)
        let asset = RemoteVideoAsset(videoID: id, repository: "reader/lessons", tag: "object-" + sha, asset: "part.bin", sha256: sha, bytes: 3,
            parts: [RemoteVideoPart(asset: "part.bin", sha256: sha, offset: 0, bytes: 3)])
        XCTAssertTrue(asset.valid)
        let clip = try XCTUnwrap(ClipLibrary.load(from: root, remoteAsset: { _ in asset }).first)
        XCTAssertEqual(clip.name, "Remote fixture"); XCTAssertEqual(clip.remoteAsset?.sha256, sha)
        XCTAssertEqual(clip.notes?.first?.first?.meaning, "你好")
        let other = RemoteVideoAsset(videoID: id, repository: "other/repo", tag: "object-" + sha, asset: "part.bin", sha256: sha, bytes: 3, parts: asset.parts)
        XCTAssertTrue(RemoteMedia.merging(local: [other], cloud: [other], repository: "reader/lessons").isEmpty)
        let invalid = RemoteVideoAsset(videoID: id, repository: "other/../repo", tag: "object-" + sha, asset: "part.bin", sha256: sha, bytes: 3, parts: asset.parts)
        XCTAssertFalse(invalid.valid)
        XCTAssertTrue(ClipLibrary.load(from: root, remoteAsset: { _ in invalid }).isEmpty)
    }
}

import AppKit
import SwiftUI
import XCTest
@testable import EnglishX

final class SentenceTranslationTests: XCTestCase {
    func testActualTranslationLibraryWhenRequested() throws {
        guard let output = ProcessInfo.processInfo.environment["ENGLISHX_SENTENCE_AUDIT"] else { throw XCTSkip("Actual library audit is opt-in") }
        let root = ProcessInfo.processInfo.environment["ENGLISHX_SENTENCE_LIBRARY"].map { URL(fileURLWithPath: $0) }
        let clips = ClipLibrary.load(from: root)
        let rows = clips.map { ["name": $0.name, "packageID": $0.packageID ?? "", "sentences": String($0.sentenceTranslations.count), "alignmentParts": String($0.sentenceTranslations.reduce(0) { $0 + $1.parts.count })] }
        try JSONSerialization.data(withJSONObject: rows, options: [.prettyPrinted, .sortedKeys]).write(to: URL(fileURLWithPath: output))
        XCTAssertFalse(clips.isEmpty)
        if let count = ProcessInfo.processInfo.environment["ENGLISHX_EXPECTED_CLIPS"].flatMap(Int.init) {
            XCTAssertEqual(clips.count, count)
        }
        if ProcessInfo.processInfo.environment["ENGLISHX_REQUIRE_ALIGNMENT"] == "1" {
            XCTAssertTrue(clips.flatMap(\.sentenceTranslations).allSatisfy { !$0.parts.isEmpty })
        }
        if ProcessInfo.processInfo.environment["ENGLISHX_REQUIRE_SENTENCES"] == "1" {
            XCTAssertTrue(clips.allSatisfy { !$0.sentenceTranslations.isEmpty && ($0.remoteAsset?.valid == true || $0.mediaURL.map { FileManager.default.fileExists(atPath: $0.path) } == true) })
            XCTAssertTrue(clips.filter { $0.remoteAsset != nil }.allSatisfy { $0.thumbnailURL.map { FileManager.default.fileExists(atPath: $0.path) } == true })
        }
    }
    @MainActor func testRenderActualTranslationWhenRequested() throws {
        guard let output = ProcessInfo.processInfo.environment["ENGLISHX_SENTENCE_RENDER"] else { throw XCTSkip("Actual translated view rendering is opt-in") }
        var clip = try XCTUnwrap(ClipLibrary.load().first { !$0.sentenceTranslations.isEmpty })
        clip.mediaURL = nil; clip.remoteAsset = nil
        let model = LearningMockModel(loadLibrary: false)
        model.updateLibrary(with: [clip]); model.time = clip.sentenceTranslations[0].start
        XCTAssertEqual(model.currentSentenceTranslation, clip.sentenceTranslations[0].translation)
        let view = NSHostingView(rootView: WordStudyDetail(model: model).frame(width: 720, height: 260).background(Palette.paper).environment(\.colorScheme, .dark))
        view.frame = NSRect(x: 0, y: 0, width: 720, height: 260)
        view.layoutSubtreeIfNeeded()
        let image = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
        view.cacheDisplay(in: view.bounds, to: image)
        try XCTUnwrap(image.representation(using: .png, properties: [:])).write(to: URL(fileURLWithPath: output))
    }
    private func fixture(ids: [String] = ["a", "b"], secondSpeaker: String = "未标注") throws -> Data {
        let words: [[String: Any]] = ["Of", "course."].enumerated().map { index, text in
            let id = index == 0 ? "a" : "b"
            return ["id": id, "text": text, "start": index, "end": index + 1,
                    "analysis": ["id": id, "lemma": text, "partOfSpeech": "词", "meaningZh": "当然", "explanationZh": "表示同意。", "phrase": ""]]
        }
        return try JSONSerialization.data(withJSONObject: ["schemaVersion": 1, "id": "fixture", "name": "fixture", "media": "media.mp4", "reviewStatus": "needs-review", "duration": 2,
            "segments": [["id": 0, "speaker": "Walter", "text": "Of", "start": 0, "end": 1, "words": [words[0]]],
                         ["id": 1, "speaker": secondSpeaker, "text": "course.", "start": 1, "end": 2, "words": [words[1]]]],
            "sentenceTranslations": [["wordIDs": ids, "text": "Of course.", "translationZh": "当然。"]]])
    }
    func testSemanticSentenceCrossesRawSegmentsButRequiresCompleteOrderedCoverage() throws {
        XCTAssertTrue(try JSONDecoder().decode(ClipPackage.self, from: fixture()).validated())
        for ids in [["a"], ["b", "a"], ["a", "a"], ["a", "missing"]] {
            XCTAssertFalse(try JSONDecoder().decode(ClipPackage.self, from: fixture(ids: ids)).validated())
        }
        XCTAssertFalse(try JSONDecoder().decode(ClipPackage.self, from: fixture(secondSpeaker: "Skyler")).validated())
    }
    @MainActor func testTranslationLookupStaysStableAcrossRawSegmentsAndRewinds() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let folder = root.appendingPathComponent("fixture")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try fixture().write(to: folder.appendingPathComponent("clip.json"))
        try Data().write(to: folder.appendingPathComponent("media.mp4"))
        let clip = try XCTUnwrap(ClipLibrary.load(from: root).first)
        XCTAssertEqual(clip.sentenceTranslations.count, 1)
        // Test clock lookup on the same decoded data without triggering playback.
        XCTAssertEqual(clip.translation(at: 0.3), "当然。")
        XCTAssertEqual(clip.translation(at: 1.8), "当然。")
        XCTAssertEqual(clip.translation(at: 0), "当然。")
        var changed = clip
        changed.sentenceTranslations.append(StudySentence(start: 3, translation: "下一句。"))
        XCTAssertEqual(changed.translation(at: 3), "下一句。")
        XCTAssertEqual(changed.translation(at: 1), "当然。")
    }
}

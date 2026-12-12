import XCTest
@testable import EnglishX

final class LearningUnitTests: XCTestCase {
    private func crossPackage(secondSpeaker: String = "未标注", gap: Double = 0) throws -> Data {
        var root = try JSONSerialization.jsonObject(with: package()) as! [String: Any]
        let original = (root["segments"] as! [[String: Any]])[0]
        var words = original["words"] as! [[String: Any]]
        words[1]["start"] = 1 + gap; words[1]["end"] = 2 + gap
        root["duration"] = 2 + gap
        root["learningUnits"] = original["learningUnits"]
        root["segments"] = [
            ["id": 0, "speaker": "Walter", "text": "Of", "start": 0, "end": 1, "words": [words[0]]],
            ["id": 1, "speaker": secondSpeaker, "text": "course.", "start": 1 + gap, "end": 2 + gap, "words": [words[1]]]
        ]
        return try JSONSerialization.data(withJSONObject: root)
    }
    func testCrossSegmentPhraseAllowsSameSpeakerButRejectsActualBoundaries() throws {
        XCTAssertTrue(try JSONDecoder().decode(ClipPackage.self, from: crossPackage()).validated())
        XCTAssertFalse(try JSONDecoder().decode(ClipPackage.self, from: crossPackage(secondSpeaker: "Skyler")).validated())
        XCTAssertFalse(try JSONDecoder().decode(ClipPackage.self, from: crossPackage(gap: 4)).validated())
    }
    @MainActor func testCrossSegmentWordsResolveToTheSameLearningUnit() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let folder = root.appendingPathComponent("fixture")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try Data().write(to: folder.appendingPathComponent("media.mp4"))
        try crossPackage().write(to: folder.appendingPathComponent("clip.json"))
        let clip = try XCTUnwrap(ClipLibrary.load(from: root).first)
        XCTAssertEqual(clip.notes?.map { $0.first?.learningUnit?.text }, ["Of course", "Of course"])
        XCTAssertEqual(clip.lines.map(\.start), [0, 1])
    }
    private func package(unitIDs: [String] = ["a", "b"]) throws -> Data {
        let words: [[String: Any]] = ["Of", "course."].enumerated().map { index, text in
            let id = index == 0 ? "a" : "b"
            return ["id": id, "text": text, "start": Double(index), "end": Double(index + 1),
                    "analysis": ["id": id, "lemma": text, "partOfSpeech": "短语组成部分", "meaningZh": "当然", "explanationZh": "整体回答", "phrase": "of course", "pronunciationUK": "əv", "pronunciationUS": "əv"]]
        }
        let unit: [String: Any] = ["wordIDs": unitIDs, "text": "Of course", "meaningZh": "当然", "explanationZh": "表示同意和肯定。", "ipaUK": "əv kɔːs", "ipaUS": "əv kɔːrs"]
        return try JSONSerialization.data(withJSONObject: ["schemaVersion": 1, "id": "abc123", "name": "fixture", "media": "media.mp4", "duration": 2, "reviewStatus": "needs-review", "pronunciationReferenceAccent": "us", "segments": [["id": 0, "speaker": "未标注", "text": "Of course.", "start": 0, "end": 2, "words": words, "learningUnits": [unit]]]])
    }
    func testRejectsReorderedOrUnknownPhraseWords() throws {
        for ids in [["b", "a"], ["a", "missing"]] {
            XCTAssertFalse(try JSONDecoder().decode(ClipPackage.self, from: package(unitIDs: ids)).validated())
        }
    }
    @MainActor func testBothWordsResolveTheSamePhraseWithoutChangingTiming() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let folder = root.appendingPathComponent("fixture")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try Data().write(to: folder.appendingPathComponent("media.mp4"))
        try package().write(to: folder.appendingPathComponent("clip.json"))
        let clip = try XCTUnwrap(ClipLibrary.load(from: root).first)
        XCTAssertEqual(clip.pronunciationReferenceAccent, "us")
        XCTAssertEqual(clip.notes?[0].map { $0.learningUnit?.text }, ["Of course", "Of course"])
        XCTAssertEqual(clip.lines[0].words.map(\.start), [0, 1])
        XCTAssertEqual(clip.notes?[0][0].learningUnit?.meaningZh, "当然")
    }
}

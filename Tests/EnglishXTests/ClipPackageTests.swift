import XCTest
@testable import EnglishX

final class ClipPackageTests: XCTestCase {
    private func fixture(start: Double = 0.2, end: Double = 0.8, analysisID: String = "s0-w0", media: String = "media.mp4") throws -> ClipPackage {
        let data: [String: Any] = ["schemaVersion":1,"id":"abcdef1234","name":"fixture","media":media,"reviewStatus":"needs-review","duration":1.0,
            "segments":[["id":0,"speaker":"未标注","text":"Hello.","start":0.0,"end":1.0,
                         "words":[["id":"s0-w0","text":"Hello.","start":start,"end":end,
                                   "analysis":["id":analysisID,"lemma":"hello","partOfSpeech":"感叹词","meaningZh":"你好","explanationZh":"用来打招呼。","phrase":""]]]]]]
        return try JSONDecoder().decode(ClipPackage.self, from: JSONSerialization.data(withJSONObject: data))
    }
    func testValidUnreviewedPackageIsLoadable() throws { XCTAssertTrue(try fixture().validated()) }
    func testWrongWordAssociationCannotEnterPlayer() throws { XCTAssertFalse(try fixture(analysisID: "other-word").validated()) }
    func testInvalidTimeCannotEnterPlayer() throws {
        XCTAssertFalse(try fixture(start: -0.1).validated())
        XCTAssertFalse(try fixture(start: 0.8, end: 0.2).validated())
        XCTAssertFalse(try fixture(end: 1.1).validated())
    }
    func testMediaPathCannotEscapePackage() throws { XCTAssertFalse(try fixture(media:"../other.mp4").validated()) }
    @MainActor
    func testLegacySoundFilteringKeepsWordNotesAndDisplayIDsTogether() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let folder = root.appendingPathComponent("fixture")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try Data().write(to: folder.appendingPathComponent("media.mp4"))
        let segments = ["[MUSIC]", "Hello.", "(audience laughing)", "Again."].enumerated().map { index, text -> [String: Any] in
            let id = "s\(index)-w0"
            return ["id": index, "speaker": "未标注", "text": text, "start": Double(index), "end": Double(index + 1),
                    "words": [["id": id, "text": text, "start": Double(index), "end": Double(index + 1),
                               "analysis": ["id": id, "lemma": text, "partOfSpeech": "fixture", "meaningZh": "meaning-\(index)", "explanationZh": "context-\(index)", "phrase": ""]]]]
        }
        let data: [String: Any] = ["schemaVersion": 1, "id": "fixture", "name": "fixture", "media": "media.mp4", "reviewStatus": "needs-review", "duration": 4.0, "segments": segments]
        try JSONSerialization.data(withJSONObject: data).write(to: folder.appendingPathComponent("clip.json"))
        let clip = try XCTUnwrap(ClipLibrary.load(from: root).first)
        XCTAssertEqual(clip.lines.map(\.id), [0, 1])
        XCTAssertEqual(clip.lines.map(\.text), ["Hello.", "Again."])
        XCTAssertEqual(clip.notes?.map { $0.first?.meaning }, ["meaning-1", "meaning-3"])
        XCTAssertEqual(clip.lines.map(\.start), [1, 3])
    }
}

import XCTest
@testable import EnglishX

final class DialogueWheelTests: XCTestCase {
    func testUnknownCuesDoNotRepeatTheCurrentRunHeaderOrChangeTheirIdentity() {
        func line(_ id: Int, _ name: String) -> DialogueLine {
            DialogueLine(id: id, start: Double(id), end: Double(id + 1), speaker: name, text: "Hello", words: [])
        }
        let lines = [line(0, "Skyler"), line(1, "Walter"), line(2, "未标注"),
                     line(3, "Walter"), line(4, "未标注"), line(5, "Skyler")]
        XCTAssertEqual(DialogueSpeakerRun.starts(in: lines), Set([0, 1, 5]))
        XCTAssertEqual(lines[2].speaker, "未标注")
    }
    func testSpeakerRunsUseIdentityAndDoNotMergeUnassignedNames() {
        func line(_ name: String, _ identity: String? = nil) -> DialogueLine {
            DialogueLine(id: 0, start: 0, end: 1, speaker: name, text: "Hello", words: [], speakerID: identity)
        }
        XCTAssertFalse(DialogueSpeakerRun.continues(line("Walter"), after: nil))
        XCTAssertTrue(DialogueSpeakerRun.continues(line("Walter"), after: line("Walter")))
        XCTAssertFalse(DialogueSpeakerRun.continues(line("Skyler"), after: line("Walter")))
        XCTAssertTrue(DialogueSpeakerRun.continues(line("Walt", "w"), after: line("Walter", "w")))
        XCTAssertFalse(DialogueSpeakerRun.continues(line("Walter", "a"), after: line("Walter", "b")))
        XCTAssertFalse(DialogueSpeakerRun.continues(line("未标注"), after: line("未标注")))
    }
    func testNeedleSelectsContainingLongSentenceInsteadOfCloserNeighborCenter() {
        let frames = [0: CGRect(x: 0, y: 0, width: 200, height: 500),
                      1: CGRect(x: 0, y: 510, width: 200, height: 30)]
        XCTAssertEqual(DialogueWheelSelection.nearest(frames: frames, needleY: 490, preferred: 1), 0)
    }
    func testGapSelectionHasSmallHysteresisAndStableTieBreaking() {
        let frames = [0: CGRect(x: 0, y: 85, width: 200, height: 10),
                      1: CGRect(x: 0, y: 105, width: 200, height: 10)]
        XCTAssertEqual(DialogueWheelSelection.nearest(frames: frames, needleY: 100, preferred: nil), 0)
        XCTAssertEqual(DialogueWheelSelection.nearest(frames: frames, needleY: 100, preferred: 1), 1)
        XCTAssertEqual(DialogueWheelSelection.nearest(frames: frames, needleY: 101, preferred: 0), 0)
        XCTAssertEqual(DialogueWheelSelection.nearest(frames: frames, needleY: 103, preferred: 0), 1)
    }
    func testUnlaidOutOrInvalidFramesDoNotProduceASelection() {
        XCTAssertNil(DialogueWheelSelection.nearest(frames: [:], needleY: 100, preferred: 0))
        XCTAssertNil(DialogueWheelSelection.nearest(frames: [0: .zero], needleY: 100, preferred: 0))
        XCTAssertNil(DialogueWheelSelection.nearest(frames: [0: CGRect(x: 0, y: 0, width: 10, height: 20)], needleY: .nan, preferred: 0))
    }
}

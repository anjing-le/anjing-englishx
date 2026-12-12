import XCTest
@testable import EnglishX

final class StudyOpeningLayoutTests: XCTestCase {
    func testNotesCanOutgrowSavedBottomAllowanceWithoutClipping() {
        let metrics = StudySplitMetrics(contentHeight: 714)
        let preferred = metrics.topHeight(fraction: 0.85)
        let layout = StudyNoteLayout(metrics: metrics, preferredTop: preferred, contentHeight: 260)
        XCTAssertEqual(layout.noteHeight, 260)
        XCTAssertLessThan(layout.topHeight, preferred)
        XCTAssertLessThanOrEqual(layout.topHeight + layout.noteHeight, metrics.availableHeight)
        let huge = StudyNoteLayout(metrics: metrics, preferredTop: preferred, contentHeight: 2000)
        XCTAssertEqual(huge.topHeight, metrics.minimumTop)
        XCTAssertEqual(huge.topHeight + huge.noteHeight, metrics.availableHeight)
    }
    func testLandscapeOpeningAlignsDialogueWithTheFittedVideoTop() {
        let layout = StudyOpeningLayout(videoWidth: 600, topHeight: 500, aspectRatio: 2, paneHeight: 700, noteHeight: 80)
        XCTAssertEqual(layout.videoSize, CGSize(width: 600, height: 300))
        XCTAssertEqual(layout.dialogueTopInset, 149)
        let bottomMargin = 700 - layout.dialogueTopInset - layout.videoSize.height - 22 - 80
        XCTAssertEqual(layout.dialogueTopInset, bottomMargin, accuracy: 0.001)
        XCTAssertEqual(layout.dialogueHeight, 402)
        XCTAssertEqual((700 - layout.dialogueHeight) / 2, layout.dialogueTopInset)
    }
    func testPortraitAndInvalidAspectKeepAnUncroppedFittedSize() {
        let portrait = StudyOpeningLayout(videoWidth: 600, topHeight: 500, aspectRatio: 0.75, paneHeight: 700, noteHeight: 100)
        XCTAssertEqual(portrait.videoSize, CGSize(width: 375, height: 500))
        XCTAssertEqual(portrait.dialogueTopInset, 39)
        XCTAssertEqual(portrait.dialogueHeight, 622)
        let fallback = StudyOpeningLayout(videoWidth: 640, topHeight: 500, aspectRatio: .nan, paneHeight: 700, noteHeight: 100)
        XCTAssertEqual(fallback.videoSize.height, 360, accuracy: 0.001)
        XCTAssertTrue(fallback.dialogueTopInset.isFinite)
    }
}

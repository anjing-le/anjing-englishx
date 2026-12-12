import XCTest
@testable import EnglishX

final class HomeNavigationTests: XCTestCase {
    @MainActor
    func testReturningHomePausesWithoutDiscardingLearningPosition() {
        let route = EnglishXRoute()
        let model = LearningMockModel(loadLibrary: false)
        model.select(1)
        model.time = 9.5
        model.speed = 0.75
        model.isPlaying = true
        model.libraryVisible = true
        model.dialoguePreviewTime = 18
        route.homeVisible = false
        route.settingsVisible = true
        route.showHome(learning: model)
        XCTAssertTrue(route.homeVisible)
        XCTAssertFalse(route.settingsVisible)
        XCTAssertFalse(model.isPlaying)
        XCTAssertFalse(model.libraryVisible)
        XCTAssertNil(model.dialoguePreviewTime)
        XCTAssertEqual(model.clipIndex, 1)
        XCTAssertEqual(model.time, 9.5)
        XCTAssertEqual(model.speed, 0.75)
        route.homeVisible = false
        XCTAssertEqual(model.time, 9.5)
        XCTAssertFalse(model.isPlaying)
    }
}

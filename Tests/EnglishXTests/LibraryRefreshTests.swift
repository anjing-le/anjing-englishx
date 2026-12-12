import Combine
import XCTest
@testable import EnglishX

final class LibraryRefreshTests: XCTestCase {
    @MainActor
    func testSlowRefreshLeavesMainActorFreeAndPreservesNewSelection() async {
        let model = LearningMockModel(loadLibrary: false)
        let stored = model.clips
        let started = expectation(description: "background read started")
        let installed = expectation(description: "updated catalog installed")
        let gate = DispatchSemaphore(value: 0)
        defer { gate.signal() }
        let subscription = model.$clips.dropFirst().sink { _ in installed.fulfill() }
        defer { subscription.cancel() }
        model.refreshLibraryInBackground {
            XCTAssertFalse(Thread.isMainThread)
            started.fulfill()
            _ = gate.wait(timeout: .now() + 5)
            return stored
        }
        await fulfillment(of: [started], timeout: 2)
        // The disk read is still blocked, but interaction and clip selection work.
        model.libraryVisible = true
        model.select(1)
        XCTAssertTrue(model.libraryVisible)
        XCTAssertEqual(model.clipIndex, 1)
        gate.signal()
        await fulfillment(of: [installed], timeout: 2)
        XCTAssertEqual(model.clip.id, stored[1].id)
        XCTAssertTrue(model.libraryVisible)
    }
}

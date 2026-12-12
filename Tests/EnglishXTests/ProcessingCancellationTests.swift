import XCTest
@testable import EnglishX

final class ProcessingCancellationTests: XCTestCase {
    @MainActor func testCancellationStopsRunningWorker() async throws {
        let process = Process(); process.executableURL = URL(fileURLWithPath: "/bin/sleep"); process.arguments = ["30"]
        let task = Task { try await ProcessingJobRunner.run(process: process) { _ in } }
        for _ in 0..<100 { if process.isRunning { break }; try await Task.sleep(for: .milliseconds(10)) }
        XCTAssertTrue(process.isRunning); task.cancel()
        do { try await task.value; XCTFail("Cancelled worker must fail") } catch { }
        XCTAssertFalse(process.isRunning)
    }
    @MainActor func testCancellationBeforeLaunchDoesNotLeaveAWorker() async {
        let process = Process(); process.executableURL = URL(fileURLWithPath: "/bin/sleep"); process.arguments = ["30"]
        let task = Task { try await ProcessingJobRunner.run(process: process) { _ in } }; task.cancel()
        do { try await task.value; XCTFail("Cancelled worker must fail") } catch { }
        XCTAssertFalse(process.isRunning)
    }
}

import AppKit
import SwiftUI
import XCTest
@testable import EnglishX

final class WordDetailLayoutTests: XCTestCase {
    @MainActor
    func testShortNoteReportsContentHeightInsteadOfReservedPaneHeight() async {
        let measured = expectation(description: "intrinsic word-note size")
        measured.assertForOverFulfill = false
        let model = LearningMockModel(loadLibrary: false)
        model.select(0)
        model.time = 0.2
        var height: CGFloat = 0
        let view = NSHostingView(rootView: WordStudyDetail(model: model) { size in
            if size.height > 0 { height = size.height; measured.fulfill() }
        }.frame(width: 640, height: 220))
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 640, height: 220),
                              styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = view
        window.orderFront(nil)
        defer { window.close() }
        await fulfillment(of: [measured], timeout: 3)
        XCTAssertGreaterThan(height, 40)
        XCTAssertLessThan(height, 150)
    }
}

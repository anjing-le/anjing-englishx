import AppKit
import XCTest
@testable import EnglishX

final class WindowShortcutTests: XCTestCase {
    @MainActor
    func testCommandWClosesRetainedBorderlessWindowWithTextFocus() throws {
        _ = NSApplication.shared
        let window = PaperWindow(contentRect: NSRect(x: 0, y: 0, width: 440, height: 440))
        let field = NSTextField(frame: NSRect(x: 10, y: 10, width: 200, height: 30))
        window.contentView = field
        var closes = 0
        window.onClose = { closes += 1 }
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(field)
        defer { window.orderOut(nil) }
        XCTAssertTrue(window.isVisible)
        let event = try XCTUnwrap(NSEvent.keyEvent(with: .keyDown, location: .zero,
            modifierFlags: .command, timestamp: 0, windowNumber: window.windowNumber,
            context: nil, characters: "w", charactersIgnoringModifiers: "w", isARepeat: false, keyCode: 13))
        XCTAssertTrue(window.performKeyEquivalent(with: event))
        XCTAssertFalse(window.isVisible)
        XCTAssertEqual(closes, 1)
        XCTAssertFalse(window.isReleasedWhenClosed)
        window.makeKeyAndOrderFront(nil)
        XCTAssertTrue(window.isVisible)
        XCTAssertTrue(window.contentView === field)
    }
}

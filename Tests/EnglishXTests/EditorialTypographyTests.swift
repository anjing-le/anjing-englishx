import AppKit
import CoreText
import XCTest
@testable import EnglishX

final class EditorialTypographyTests: XCTestCase {
    func testCreateXHandwritingResolvesBothEnglishAndChinese() {
        let font = EditorialTypography.native(24)
        let preferred = ["HanziPenSC-W3", "STKaitiSC-Regular", "STSongti-SC-Regular"]
            .compactMap { NSFont(name: $0, size: 24) }.first ?? NSFont.systemFont(ofSize: 24)
        XCTAssertEqual(font.fontName, preferred.fontName)
        let chinese = CTFontCreateForString(font as CTFont, "中文讲解" as CFString, CFRange(location: 0, length: 4))
        let name = CTFontCopyPostScriptName(chinese) as String
        XCTAssertFalse(name.isEmpty)
        if preferred.fontName == "HanziPenSC-W3" { XCTAssertTrue(name.contains("HanziPen"), name) }
    }
}

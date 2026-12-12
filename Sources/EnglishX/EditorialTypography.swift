import AppKit
import SwiftUI

/// Matches createX's handwritten typeface and native fallback order.
enum EditorialTypography {
    static func native(_ size: CGFloat) -> NSFont {
        ["HanziPenSC-W3", "STKaitiSC-Regular", "STSongti-SC-Regular"]
            .compactMap { NSFont(name: $0, size: size) }.first ?? NSFont.systemFont(ofSize: size)
    }

    static func text(_ size: CGFloat) -> Font { Font(native(size)) }
}

/// Subpixel, unblurred edge reinforcement: no changes to text metrics or wrapping.
private struct HandwrittenInk: ViewModifier {
    func body(content: Content) -> some View {
        content
            .shadow(color: Palette.ink.opacity(0.14), radius: 0, x: 0.15, y: 0)
            .shadow(color: Palette.ink.opacity(0.14), radius: 0, x: -0.15, y: 0)
    }
}

extension View {
    func handwrittenInk() -> some View { modifier(HandwrittenInk()) }
}

import AppKit
import SwiftUI

struct StudySplitMetrics {
    let availableHeight: CGFloat
    init(contentHeight: CGFloat) { availableHeight = max(1, contentHeight - 22) }
    var minimumTop: CGFloat { min(180, availableHeight * 0.6) }
    var minimumBottom: CGFloat { min(112, availableHeight * 0.4) }
    func topHeight(fraction: Double) -> CGFloat {
        clampTop(availableHeight * (fraction.isFinite ? fraction : 0.735))
    }
    func clampTop(_ height: CGFloat) -> CGFloat {
        min(availableHeight - minimumBottom, max(minimumTop, height))
    }
    func fraction(for height: CGFloat) -> Double { Double(clampTop(height) / availableHeight) }
}

struct StudyColumnMetrics {
    let availableWidth: CGFloat
    init(contentWidth: CGFloat) { availableWidth = max(1, contentWidth - 18) }
    var minimumVideo: CGFloat { min(300, availableWidth * 0.5) }
    var minimumDialogue: CGFloat { min(280, availableWidth * 0.45) }
    func videoWidth(fraction: Double) -> CGFloat {
        clampWidth(availableWidth * (fraction.isFinite ? fraction : 0.55))
    }
    func clampWidth(_ width: CGFloat) -> CGFloat {
        min(availableWidth - minimumDialogue, max(minimumVideo, width))
    }
    func fraction(for width: CGFloat) -> Double { Double(clampWidth(width) / availableWidth) }
}

/// Notes have first claim on their measured content height; the saved split is
/// a video preference, not a hard clipping limit on the learning material.
struct StudyNoteLayout {
    let noteHeight: CGFloat
    let topHeight: CGFloat
    init(metrics: StudySplitMetrics, preferredTop: CGFloat, contentHeight: CGFloat) {
        let requested = contentHeight.isFinite && contentHeight > 0 ? contentHeight : 112
        noteHeight = min(requested, max(1, metrics.availableHeight - metrics.minimumTop))
        topHeight = min(preferredTop, max(1, metrics.availableHeight - noteHeight))
    }
}

enum StudySplitAxis { case vertical, horizontal }

struct StudyOpeningLayout {
    let videoSize: CGSize
    let dialogueTopInset: CGFloat
    let dialogueHeight: CGFloat
    init(videoWidth: CGFloat, topHeight: CGFloat, aspectRatio: CGFloat, paneHeight: CGFloat, noteHeight: CGFloat) {
        let ratio = aspectRatio.isFinite && aspectRatio > 0 ? aspectRatio : 16.0 / 9.0
        let height = min(topHeight, videoWidth / ratio)
        videoSize = CGSize(width: min(videoWidth, topHeight * ratio), height: height)
        // Center the visible group, not a notes frame containing unused space.
        // Include the 18pt resize hit area and two 2pt stack gaps.
        dialogueTopInset = max(0, (paneHeight - height - noteHeight - 22) / 2)
        dialogueHeight = max(1, paneHeight - 2 * dialogueTopInset)
    }
}

struct StudySplitHandle: NSViewRepresentable {
    var axis: StudySplitAxis = .vertical
    let topHeight: CGFloat
    let fraction: Double
    let resize: (CGFloat) -> Void
    let finish: () -> Void
    func makeNSView(context: Context) -> SplitHandleView { SplitHandleView() }
    func updateNSView(_ view: SplitHandleView, context: Context) {
        view.axis = axis
        view.primarySize = topHeight
        view.resize = resize
        view.finish = finish
        view.setAccessibilityLabel(axis == .vertical ? "上下区域分隔线" : "视频与对白分隔线")
        view.setAccessibilityHelp(axis == .vertical
            ? "上下拖动调整视频对白与单词解析的空间，也可用上下方向键调整。"
            : "左右拖动调整视频和对白的宽度，也可用左右方向键调整。")
        view.setAccessibilityValue("\(axis == .vertical ? "上方" : "视频") \(Int(fraction * 100))%")
    }
}

final class SplitHandleView: NSView, WritingCursorProviding {
    var axis: StudySplitAxis = .vertical
    var primarySize: CGFloat = 0
    var resize: ((CGFloat) -> Void)?
    var finish: (() -> Void)?
    private var cursorTracking: WritingCursorTracking!
    private var startCoordinate: CGFloat = 0
    private var startSize: CGFloat = 0
    private var dragging = false
    private var hovered = false
    var writingCursorRole: WritingCursorRole { axis == .vertical ? .splitResize : .columnResize }
    private var resizeCursor: NSCursor { axis == .vertical ? .resizeUpDown : .resizeLeftRight }
    private func coordinate(_ event: NSEvent) -> CGFloat {
        axis == .vertical ? -event.locationInWindow.y : event.locationInWindow.x
    }
    override var acceptsFirstResponder: Bool { true }
    override init(frame: NSRect) {
        super.init(frame: frame)
        cursorTracking = WritingCursorTracking(view: self)
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseEnteredAndExited, .activeInKeyWindow, .inVisibleRect], owner: self))
        setAccessibilityElement(true)
        setAccessibilityRole(.splitter)
        setAccessibilityLabel("上下区域分隔线")
        setAccessibilityHelp("上下拖动调整视频对白与单词解析的空间，也可用上下方向键调整。")
    }
    required init?(coder: NSCoder) { nil }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        startCoordinate = coordinate(event)
        startSize = primarySize
        dragging = true
        needsDisplay = true
        resizeCursor.push()
    }
    override func mouseDragged(with event: NSEvent) {
        guard dragging else { return }
        // Window coordinates stay fixed even while this handle changes position.
        resize?(startSize + coordinate(event) - startCoordinate)
    }
    override func mouseUp(with event: NSEvent) {
        guard dragging else { return }
        resize?(startSize + coordinate(event) - startCoordinate)
        dragging = false
        needsDisplay = true
        finish?()
        NSCursor.pop()
        if let window { WritingCursors.update(in: window, at: window.mouseLocationOutsideOfEventStream) }
    }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == (axis == .vertical ? 126 : 123) {
            resize?(primarySize - 18); finish?()
        } else if event.keyCode == (axis == .vertical ? 125 : 124) {
            resize?(primarySize + 18); finish?()
        } else {
            super.keyDown(with: event)
        }
    }
    override func accessibilityPerformIncrement() -> Bool {
        resize?(primarySize + 18); finish?(); return true
    }
    override func accessibilityPerformDecrement() -> Bool {
        resize?(primarySize - 18); finish?(); return true
    }
    override func viewDidChangeEffectiveAppearance() { super.viewDidChangeEffectiveAppearance(); needsDisplay = true }
    override func mouseEntered(with event: NSEvent) { hovered = true; needsDisplay = true }
    override func mouseExited(with event: NSEvent) { hovered = false; needsDisplay = true }
    override func becomeFirstResponder() -> Bool { needsDisplay = true; return true }
    override func resignFirstResponder() -> Bool { needsDisplay = true; return true }
}

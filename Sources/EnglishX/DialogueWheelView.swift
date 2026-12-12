import AppKit
import SwiftUI

enum DialogueSpeakerRun {
    static func starts(in lines: [DialogueLine]) -> Set<Int> {
        var previous: DialogueLine?
        var starts = Set<Int>()
        for line in lines {
            let name = line.speaker.trimmingCharacters(in: .whitespacesAndNewlines)
            // Unassigned cues retain their data; they do not repeat a known header.
            guard !name.isEmpty, name != "未标注" else { continue }
            if !continues(line, after: previous) { starts.insert(line.id) }
            previous = line
        }
        return starts
    }
    static func continues(_ line: DialogueLine, after previous: DialogueLine?) -> Bool {
        guard let previous else { return false }
        let currentID = line.speakerID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let previousID = previous.speakerID?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        if !currentID.isEmpty && !previousID.isEmpty { return currentID == previousID }
        let name = line.speaker.trimmingCharacters(in: .whitespacesAndNewlines)
        return !name.isEmpty && name != "未标注" && name == previous.speaker.trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

struct DialogueWheelSelection {
    static func nearest(frames: [Int: CGRect], needleY: CGFloat, preferred: Int?) -> Int? {
        guard needleY.isFinite else { return nil }
        let valid = frames.filter { $0.value.midY.isFinite && $0.value.height > 0 }
        if let containing = valid.filter({ $0.value.minY <= needleY && needleY <= $0.value.maxY }).min(by: { $0.key < $1.key }) {
            return containing.key
        }
        guard let nearest = valid.min(by: {
            let a = abs($0.value.midY - needleY), b = abs($1.value.midY - needleY)
            return a == b ? $0.key < $1.key : a < b
        }) else { return nil }
        if let preferred, let frame = valid[preferred],
           abs(frame.midY - needleY) <= abs(nearest.value.midY - needleY) + 2 { return preferred }
        return nearest.key
    }
}

private struct DialogueWheelFrames: PreferenceKey {
    static var defaultValue: [Int: CGRect] = [:]
    static func reduce(value: inout [Int: CGRect], nextValue: () -> [Int: CGRect]) {
        value.merge(nextValue(), uniquingKeysWith: { _, new in new })
    }
}

struct DialogueWheelView: View {
    @ObservedObject var model: LearningMockModel
    var enabled = true
    var initialTopInset: CGFloat = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var frames: [Int: CGRect] = [:]
    @State private var manual = false
    @State private var candidate: Int?
    @State private var hideMarkerTask: Task<Void, Never>?
    @State private var edges = ScrollEdges()
    private let coordinateSpace = "dialogue-wheel-viewport"

    var body: some View {
        GeometryReader { viewport in
            let speakerStarts = DialogueSpeakerRun.starts(in: model.clip.lines)
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(model.clip.lines.enumerated()), id: \.element.id) { index, line in
                            let continuation = !speakerStarts.contains(line.id)
                            row(line, width: viewport.size.width, showName: !continuation, focused: line.id == (manual ? candidate : model.activeID)) {
                                cancelPreview()
                                model.time = line.start
                                align(proxy, to: line.id)
                            }
                            .padding(.top, index == 0 ? 0 : (continuation || model.clip.isSpeech ? 2 : 24))
                            .id(line.id)
                        }
                    }
                    // Start beside the video. Native scroll bounds hold early rows in place;
                    // once a row reaches the middle, center-following scrolls the content.
                    .padding(.horizontal, 0)
                    .padding(.top, initialTopInset)
                    .padding(.bottom, viewport.size.height / 2)
                    .background { QuietScrollChrome { edges = $0 } }
                    .background {
                        DialogueWheelScrollProbe(enabled: enabled,
                            began: {
                                guard enabled else { return }
                                hideMarkerTask?.cancel()
                                manual = true; candidate = DialogueWheelSelection.nearest(frames: frames, needleY: viewport.size.height / 2, preferred: candidate) ?? model.activeID
                                showPreview()
                            }, settled: {
                                guard manual, enabled else { return }
                                let id = candidate ?? DialogueWheelSelection.nearest(
                                    frames: frames, needleY: viewport.size.height / 2, preferred: nil) ?? model.activeID
                                candidate = id
                                showPreview()
                                hideMarkerTask = Task { @MainActor in
                                    do { try await Task.sleep(for: .seconds(1.8)) } catch { return }
                                    guard !Task.isCancelled, enabled else { return }
                                    cancelPreview()
                                    align(proxy, to: model.activeID)
                                }
                                // Browsing is independent of playback; only a row click seeks.
                                // A long utterance must remain readable; do not trap scrolling at its middle.
                                if frames[id].map({ $0.height <= viewport.size.height * 0.85 }) ?? true {
                                    align(proxy, to: id)
                                }
                            })
                    }
                }
                .coordinateSpace(name: coordinateSpace)
                .accessibilityLabel("台词轮盘")
                .accessibilityValue(manual ? "浏览台词，点击句子跳转" : "当前 " + timestamp(model.time))
                .scrollIndicators(.hidden)
                .mask {
                    VStack(spacing: 0) {
                        LinearGradient(colors: [.black.opacity(edges.above ? 0.1 : 1), .black], startPoint: .top, endPoint: .bottom)
                            .frame(height: viewport.size.height * 0.2)
                        Color.black
                        LinearGradient(colors: [.black, .black.opacity(edges.below ? 0.1 : 1)], startPoint: .top, endPoint: .bottom)
                            .frame(height: viewport.size.height * 0.2)
                    }.allowsHitTesting(false).accessibilityHidden(true)
                }
                .overlay {
                    if model.dialoguePreviewTime != nil {
                    Rectangle()
                        .fill(LinearGradient(stops: [
                            .init(color: Palette.spoken.opacity(manual ? 0.28 : 0.12), location: 0),
                            .init(color: Palette.spoken.opacity(0.06), location: 0.18),
                            .init(color: .clear, location: 0.34),
                            .init(color: .clear, location: 0.66),
                            .init(color: Palette.spoken.opacity(0.06), location: 0.82),
                            .init(color: Palette.spoken.opacity(manual ? 0.28 : 0.12), location: 1)
                        ], startPoint: .leading, endPoint: .trailing))
                        .frame(height: 1)
                        .padding(.horizontal, 4)
                        .allowsHitTesting(false).accessibilityHidden(true)
                    }
                }

                .onPreferenceChange(DialogueWheelFrames.self) { value in
                    frames = value
                    guard manual, enabled,
                          let id = DialogueWheelSelection.nearest(frames: value,
                            needleY: viewport.size.height / 2, preferred: candidate), id != candidate else { return }
                    candidate = id
                    showPreview()
                }
                .onAppear { DispatchQueue.main.async { align(proxy, to: model.activeID, animated: false) } }
                .onChange(of: model.activeID) { _, id in
                    guard !manual else { return }
                    align(proxy, to: id)
                }
                .onChange(of: model.isPlaying) { _, playing in
                    // Space keeps its playback meaning and never commits a browsed candidate.
                    guard playing, manual else { return }
                    cancelPreview()
                    align(proxy, to: model.activeID)
                }
                .onChange(of: enabled) { _, enabled in if !enabled { cancelPreview() } }
                .onChange(of: viewport.size) { _, _ in
                    guard !manual else { return }
                    DispatchQueue.main.async { align(proxy, to: model.activeID, animated: false) }
                }
                .onChange(of: initialTopInset) { _, _ in
                    guard !manual else { return }
                    DispatchQueue.main.async { align(proxy, to: model.activeID, animated: false) }
                }
                .onDisappear { cancelPreview() }
            }
        }
    }

    private func showPreview() {
        guard let candidate, let line = model.clip.lines.first(where: { $0.id == candidate }) else { return }
        model.dialoguePreviewTime = line.start
    }
    private func cancelPreview() {
        hideMarkerTask?.cancel(); hideMarkerTask = nil
        model.dialoguePreviewTime = nil
        manual = false; candidate = nil
    }
    private func align(_ proxy: ScrollViewProxy, to id: Int, animated: Bool = true) {
        if frames[id] == nil {
            // Lazy rows know their outer IDs before their inner text anchors exist.
            proxy.scrollTo(id, anchor: .center)
            DispatchQueue.main.async { proxy.scrollTo("wheel-target-\(id)", anchor: .center) }
        } else {
            withAnimation(animated && !reduceMotion ? .easeOut(duration: 0.20) : nil) {
                proxy.scrollTo("wheel-target-\(id)", anchor: .center)
            }
        }
    }
    private func row(_ line: DialogueLine, width: CGFloat, showName: Bool, focused: Bool, select: @escaping () -> Void) -> some View {
        let unknown = line.speaker == "未标注"
        let showSpeaker = showName && !unknown && !line.speaker.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return HStack(alignment: .top, spacing: 0) {
            VStack(alignment: .leading, spacing: 3) {
                if showSpeaker {
                    Text(line.speaker)
                        .font(EditorialTypography.text(16)).handwrittenInk()
                        .foregroundStyle(Palette.spoken.opacity(0.78))
                        .padding(.leading, 6)
                }
                Button(action: select) {
                    KaraokeLine(words: line.words,
                                time: line.id == model.activeID ? model.time : 0,
                                active: line.id == model.activeID, completed: line.id != model.activeID && line.end <= model.time).equatable()
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.leading, 6).padding(.vertical, 2)
                        .background {
                            if focused {
                                CrayonFill(color: Palette.spoken.opacity(0.018), textureOpacity: 0.004)
                                    .clipShape(DialogueBubble(trailing: false))
                            }
                        }
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .id("wheel-target-\(line.id)")
                .background {
                    GeometryReader { geometry in
                        Color.clear.preference(key: DialogueWheelFrames.self,
                            value: [line.id: geometry.frame(in: .named(coordinateSpace))])
                    }
                }
                .accessibilityLabel("\(unknown ? "" : line.speaker + "，")\(timestamp(line.start))，\(line.text)")
                .help(line.speakerEvidence.map { (unknown ? "未确定说话人：" : "自动角色建议：") + $0 } ?? "")
                .accessibilityAddTraits(focused ? [.isSelected] : [])
            }
            .frame(width: max(0, width), alignment: .leading)
        }
    }
    private func timestamp(_ value: Double) -> String {
        let seconds = max(0, Int(value))
        return String(format: "%02d:%02d", seconds / 60, seconds % 60)
    }
}

/// Observe real wheel gestures only in this owning scroll view. Programmatic following
/// updates bounds too, but must never become a video seek feedback loop.
private struct DialogueWheelScrollProbe: NSViewRepresentable {
    let enabled: Bool
    let began: () -> Void
    let settled: () -> Void
    func makeNSView(context: Context) -> DialogueWheelScrollView { DialogueWheelScrollView() }
    func updateNSView(_ view: DialogueWheelScrollView, context: Context) {
        view.enabled = enabled; view.began = began; view.settled = settled
        view.attachIfNeeded()
    }
    static func dismantleNSView(_ view: DialogueWheelScrollView, coordinator: ()) { view.detach() }
}

private final class DialogueWheelScrollView: NSView {
    var enabled = true { didSet { if !enabled { pendingEnd?.cancel(); inGesture = false } } }
    var began: (() -> Void)?
    var settled: (() -> Void)?
    private weak var scroll: NSScrollView?
    private var eventMonitor: Any?
    private var pendingEnd: DispatchWorkItem?
    private var inGesture = false
    override init(frame: NSRect) { super.init(frame: frame); setAccessibilityElement(false) }
    required init?(coder: NSCoder) { nil }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
    override func viewDidMoveToWindow() { super.viewDidMoveToWindow(); attachIfNeeded() }
    override func viewDidMoveToSuperview() { super.viewDidMoveToSuperview(); attachIfNeeded() }
    func attachIfNeeded() {
        DispatchQueue.main.async { [weak self] in
            guard let self, self.window != nil else { return }
            var ancestor = self.superview
            while let view = ancestor, !(view is NSScrollView) { ancestor = view.superview }
            guard let owner = ancestor as? NSScrollView else { return }
            self.scroll = owner
            guard self.eventMonitor == nil else { return }
            self.eventMonitor = NSEvent.addLocalMonitorForEvents(matching: .scrollWheel) { [weak self] event in
                guard let self, self.enabled, let scroll = self.scroll,
                      event.window === scroll.window,
                      !event.modifierFlags.contains(.command), !event.modifierFlags.contains(.control),
                      scroll.bounds.contains(scroll.convert(event.locationInWindow, from: nil)),
                      event.scrollingDeltaY != 0 || self.inGesture else { return event }
                if !self.inGesture || event.phase == .began {
                    self.inGesture = true; self.began?()
                }
                self.pendingEnd?.cancel()
                let work = DispatchWorkItem { [weak self] in
                    guard let self, self.inGesture, self.enabled else { return }
                    self.inGesture = false; self.settled?()
                }
                self.pendingEnd = work
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.24, execute: work)
                return event
            }
        }
    }
    func detach() {
        pendingEnd?.cancel(); pendingEnd = nil
        if let eventMonitor { NSEvent.removeMonitor(eventMonitor); self.eventMonitor = nil }
        scroll = nil; inGesture = false
    }
}

import AVFoundation
import SwiftUI

struct ClipLibrarySidebar: View {
    @ObservedObject var model: LearningMockModel
    @State private var edges = ScrollEdges()

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(spacing: 3) {
                        ForEach(Array(model.clips.enumerated()), id: \.element.id) { index, clip in
                            LibraryClipRow(clip: clip, selected: index == model.clipIndex) {
                                model.select(index)
                            }.id(clip.id)
                        }
                    }.padding(.vertical, 4)
                        .background { QuietScrollChrome { edges = $0 } }
                }
                .scrollIndicators(.hidden)
                .mask { QuietScrollEdgeMask(edges: edges) }
                .task {
                    // Wait for row layout; thumbnail loading never changes row height.
                    await Task.yield()
                    guard !Task.isCancelled else { return }
                    proxy.scrollTo(model.clip.id, anchor: .center)
                }
                .onChange(of: model.clip.id) { _, id in
                    proxy.scrollTo(id, anchor: .center)
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.top, 76)
        .padding(.bottom, 16)
        .foregroundStyle(Palette.ink)
        .background(Color.black.opacity(0.10))
    }
}

private struct LibraryClipRow: View {
    let clip: StudyClip
    let selected: Bool
    let select: () -> Void
    @State private var hovered = false
    @State private var thumbnail: NSImage?

    var body: some View {
        Button(action: select) {
            HStack(spacing: 11) {
                Group {
                    if let thumbnail {
                        Image(nsImage: thumbnail).resizable().aspectRatio(contentMode: .fill)
                    } else if clip.mediaURL == nil {
                        Image(nsImage: PaperResources.scene).resizable().aspectRatio(contentMode: .fill)
                    } else {
                        Rectangle().fill(Palette.blue.opacity(0.16))
                            .overlay { Image(systemName: "film").foregroundStyle(Palette.muted.opacity(0.5)) }
                    }
                }
                .frame(width: 76, height: 43).clipped()
                .clipShape(RoundedRectangle(cornerRadius: 5))
                .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text(clip.name).font(EditorialTypography.text(13)).handwrittenInk()
                        .lineLimit(2).multilineTextAlignment(.leading)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if clip.mediaURL == nil { Text("示例").font(EditorialTypography.text(9)).handwrittenInk().foregroundStyle(Palette.muted) }
                }
            }
            .padding(.horizontal, 8).padding(.vertical, 7)
            .frame(maxWidth: .infinity, minHeight: 57, alignment: .leading)
            .contentShape(Rectangle())
            .background {
                RoundedRectangle(cornerRadius: 8)
                    .fill(selected ? Palette.spoken.opacity(0.12) : Palette.ink.opacity(hovered ? 0.04 : 0))
            }
        }
        .buttonStyle(.plain)
        .onHover { hovered = $0 }
        .accessibilityLabel(clip.name + (clip.mediaURL == nil ? "，示例" : "，" + clip.subtitle))
        .accessibilityAddTraits(selected ? [.isSelected] : [])
        .help(clip.name)
        .task(id: clip.mediaURL) {
            if let url = clip.thumbnailURL, let local = NSImage(contentsOf: url) { thumbnail = local; return }
            guard let url = clip.mediaURL, FileManager.default.fileExists(atPath: url.path) else { return }
            let image = await LibraryThumbnails.shared.image(url: url, firstSpeech: clip.lines.first?.start ?? 0)
            guard !Task.isCancelled else { return }
            thumbnail = image
        }
    }
}

@MainActor
private final class LibraryThumbnails {
    static let shared = LibraryThumbnails()
    private let cache = NSCache<NSURL, NSImage>()
    init() { cache.totalCostLimit = 20 * 1024 * 1024 }
    func image(url: URL, firstSpeech: Double) async -> NSImage? {
        if let image = cache.object(forKey: url as NSURL) { return image }
        let generator = AVAssetImageGenerator(asset: AVURLAsset(url: url))
        generator.appliesPreferredTrackTransform = true
        generator.maximumSize = CGSize(width: 240, height: 135)
        generator.requestedTimeToleranceBefore = .zero
        generator.requestedTimeToleranceAfter = .zero
        do {
            // Prefer the beginning of actual dialogue over black slates or uploader intros.
            var frame = try await generator.image(at: CMTime(seconds: max(0, firstSpeech), preferredTimescale: 600)).image
            if isBlack(frame) {
                frame = try await generator.image(at: CMTime(seconds: max(0, firstSpeech) + 0.8, preferredTimescale: 600)).image
            }
            let image = NSImage(cgImage: frame, size: NSSize(width: frame.width, height: frame.height))
            cache.setObject(image, forKey: url as NSURL, cost: frame.width * frame.height * 4)
            return image
        } catch { return nil }
    }
    private func isBlack(_ image: CGImage) -> Bool {
        var pixels = [UInt8](repeating: 0, count: 64)
        return pixels.withUnsafeMutableBytes { bytes in
            guard let context = CGContext(data: bytes.baseAddress, width: 8, height: 8, bitsPerComponent: 8,
                                          bytesPerRow: 8, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: 0) else { return false }
            context.draw(image, in: CGRect(x: 0, y: 0, width: 8, height: 8))
            return bytes.allSatisfy { $0 < 12 }
        }
    }
}

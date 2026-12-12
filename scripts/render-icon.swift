// Transparent PNG -> native iconset. Never draw an opaque background.
import Foundation
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers

guard CommandLine.arguments.count == 3,
      let source = CGImageSourceCreateWithURL(URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL, nil),
      let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else { fatalError("Expected PNG and iconset directory") }
let directory = URL(fileURLWithPath: CommandLine.arguments[2])
let space = image.colorSpace ?? CGColorSpace(name: CGColorSpace.sRGB)!
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        guard let context = CGContext(data: nil, width: pixels, height: pixels,
            bitsPerComponent: 8, bytesPerRow: pixels * 4, space: space,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fatalError("RGBA context") }
        context.clear(CGRect(x: 0, y: 0, width: pixels, height: pixels))
        context.interpolationQuality = .high
        // At 16px, one transparent pixel prevents filtering tails reaching the canvas edge.
        let inset: CGFloat = pixels == 16 ? 1 : 0
        context.draw(image, in: CGRect(x: inset, y: inset, width: CGFloat(pixels) - inset * 2,
                                       height: CGFloat(pixels) - inset * 2))
        let suffix = scale == 2 ? "@2x" : ""
        let url = directory.appendingPathComponent("icon_\(size)x\(size)\(suffix).png")
        guard let result = context.makeImage(),
              let output = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) else { fatalError("PNG destination") }
        CGImageDestinationAddImage(output, result, nil)
        guard CGImageDestinationFinalize(output) else { fatalError("PNG export") }
    }
}

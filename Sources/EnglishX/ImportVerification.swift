import Foundation

/// Stream a small receipt to the calling agent without exposing the transcript.
/// This path does not instantiate the app delegate, restore jobs or contact GitHub.
struct ImportVerification: Encodable {
    let ok = true
    let stage = "verified"
    let id: String
    let duration: Double
    let words: Int
    let phrases: Int
    let sentences: Int
    let semanticParts: Int
    let hasAttribution: Bool

    static func inspect(_ url: URL) throws -> Self {
        let package = try JSONDecoder().decode(ClipPackage.self, from: Data(contentsOf: url))
        let folder = url.deletingLastPathComponent()
        guard url.lastPathComponent == "clip.json", package.id == folder.lastPathComponent,
              package.validated(), let translations = package.sentenceTranslations, !translations.isEmpty,
              translations.allSatisfy({ !($0.semanticParts ?? []).isEmpty }),
              let units = package.learningUnits else { throw CodexProbeError.invalid }
        let words = package.segments.filter { !$0.isNonSpeechAnnotation }.flatMap(\.words)
        guard words.allSatisfy({ $0.analysis.pronunciationUK != nil && $0.analysis.pronunciationUS != nil }) else {
            throw CodexProbeError.invalid
        }
        return Self(id: package.id, duration: package.duration, words: words.count, phrases: units.count,
                    sentences: translations.count, semanticParts: translations.reduce(0) { $0 + ($1.semanticParts?.count ?? 0) },
                    hasAttribution: package.attribution != nil)
    }
}

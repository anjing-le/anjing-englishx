import SwiftUI

/// Highlight semantic meaning, without claiming character-level Chinese audio timing.
/// One Text preserves native Chinese wrapping and metrics even when meanings reorder.
struct ChineseTranslationLine: View {
    let sentence: StudySentence
    let time: Double
    var activePart: Int? { sentence.activePart(at: time) }
    var body: some View {
        translatedText
            .transaction { $0.animation = nil }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(sentence.translation)
    }
    private var translatedText: Text {
        guard !sentence.parts.isEmpty else { return Text(sentence.translation).foregroundColor(Palette.ink) }
        let active = activePart
        return sentence.parts.enumerated().reduce(Text("")) { text, entry in
            let (index, part) = entry
            let color: Color
            if index == active { color = Palette.spoken.opacity(0.9) }
            else { color = Palette.ink.opacity(part.words.allSatisfy { time >= $0.end } ? 0.72 : 0.94) }
            return text + Text(part.text).foregroundColor(color)
        }
    }
}

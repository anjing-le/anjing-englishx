import Foundation
import AVFoundation
import SwiftUI

struct ClipPackage: Decodable {
    struct Analysis: Decodable {
        let id: String, lemma: String, partOfSpeech: String, meaningZh: String, explanationZh: String, phrase: String
        let pronunciationUK: String?
        let pronunciationUS: String?
    }
    struct LearningUnit: Decodable {
        let wordIDs: [String]
        let text: String, meaningZh: String, explanationZh: String, ipaUK: String, ipaUS: String
    }
    struct TranslationPart: Decodable {
        let text: String
        let wordIDs: [String]
    }
    struct SentenceTranslation: Decodable {
        let wordIDs: [String]
        let text: String
        let translationZh: String
        var semanticParts: [TranslationPart]? = nil
    }
    struct Word: Decodable { let id: String, text: String; let start: Double, end: Double; let analysis: Analysis }
    struct Character: Decodable { let id: String, name: String, work: String, evidence: String }
    struct CharacterAssignment: Decodable, Equatable {
        let segmentID: Int, characterID: String, confidence: String, evidence: String
        let frameIDs: [String]
        let reviewSource: String?
    }
    struct CharacterAnalysis: Decodable { let characters: [Character]; let assignments: [CharacterAssignment] }
    struct CharacterFrame: Decodable { let id: String; let segmentID: Int; let time: Double }
    struct Segment: Decodable {
        let id: Int, speaker: String, text: String
        let start: Double, end: Double
        let words: [Word]
        let speakerID: String?
        let characterAssignment: CharacterAssignment?
        let learningUnits: [LearningUnit]?
        var isNonSpeechAnnotation: Bool {
            let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
            if !text.isEmpty && text.allSatisfy({ "♪♫♬♩ ".contains($0) }) { return true }
            guard (text.hasPrefix("[") && text.hasSuffix("]")) || (text.hasPrefix("(") && text.hasSuffix(")")) else { return false }
            return text.range(of: "blank_audio|music|applause|silence|laugh|scream|sob|crying|knock|thunder|rumbl|phone|ringing|rings|chuckl|sigh|gasp|breath|groan|cheer|cough|bark|gunshot|explosion|footstep|squeak", options: [.regularExpression, .caseInsensitive]) != nil
        }
    }
    struct Attribution: Decodable { let title: String, author: String, credit: String, source: String, license: String, licenseURL: String, modification: String }
    let schemaVersion: Int
    let id: String, name: String, media: String, reviewStatus: String
    let duration: Double
    let contentKind: String?
    let sourceSHA256: String?
    let segments: [Segment]
    let attribution: Attribution?
    let characterAnalysis: CharacterAnalysis?
    let characterFrames: [CharacterFrame]?
    let revisionSource: String?
    let pronunciationReferenceAccent: String?
    let learningRecipeVersion: String?
    let learningUnits: [LearningUnit]?
    var sentenceTranslations: [SentenceTranslation]? = nil

    func validated() -> Bool {
        guard schemaVersion == 1, duration.isFinite, duration > 0, !segments.isEmpty,
              media == "media.mp4", !id.isEmpty else { return false }
        guard pronunciationReferenceAccent == nil || ["uk", "us"].contains(pronunciationReferenceAccent!) else { return false }
        var ids = Set<String>(), previousStart = -Double.infinity
        var grouped = Set<String>()
        var speakers: [String: String] = [:]
        var nonSpeech = Set<String>()
        for (index, segment) in segments.enumerated() {
            guard segment.id == index, !segment.words.isEmpty, segment.start.isFinite, segment.end.isFinite,
                  segment.start >= 0, segment.end > segment.start, segment.end <= duration + 0.02,
                  segment.start >= previousStart,
                  segment.text == segment.words.map(\.text).joined(separator: " ") else { return false }
            previousStart = segment.start
            var previousEnd = segment.start
            for word in segment.words {
                guard ids.insert(word.id).inserted, word.analysis.id == word.id, !word.text.isEmpty,
                      word.start.isFinite, word.end.isFinite, word.start >= previousEnd - 0.0001,
                      word.end > word.start, word.end <= segment.end + 0.0001,
                      !word.analysis.partOfSpeech.isEmpty, !word.analysis.meaningZh.isEmpty,
                      !word.analysis.explanationZh.isEmpty else { return false }
                previousEnd = word.end
                let name = segment.speakerID ?? segment.speaker.trimmingCharacters(in: .whitespacesAndNewlines)
                speakers[word.id] = ["未标注", "待确认"].contains(name) ? "" : name
                if segment.isNonSpeechAnnotation { nonSpeech.insert(word.id) }
            }
            let wordIDs = segment.words.map(\.id)
            for unit in segment.learningUnits ?? [] {
                guard unit.wordIDs.count >= 2, let first = wordIDs.firstIndex(of: unit.wordIDs[0]),
                      first + unit.wordIDs.count <= wordIDs.count,
                      Array(wordIDs[first..<(first + unit.wordIDs.count)]) == unit.wordIDs,
                      grouped.isDisjoint(with: unit.wordIDs), !unit.meaningZh.isEmpty, !unit.explanationZh.isEmpty,
                      unit.text == segment.words[first..<(first + unit.wordIDs.count)].map(\.text).joined(separator: " ").trimmingCharacters(in: CharacterSet(charactersIn: " .,!?;:\"")) else { return false }
                grouped.formUnion(unit.wordIDs)
            }
        }
        let allWords = segments.flatMap(\.words)
        let positions = Dictionary(uniqueKeysWithValues: allWords.enumerated().map { ($0.element.id, $0.offset) })
        for unit in learningUnits ?? [] {
            guard unit.wordIDs.count >= 2, let firstID = unit.wordIDs.first, let first = positions[firstID],
                  first + unit.wordIDs.count <= allWords.count,
                  Array(allWords[first..<(first + unit.wordIDs.count)]).map(\.id) == unit.wordIDs,
                  grouped.isDisjoint(with: unit.wordIDs), nonSpeech.isDisjoint(with: unit.wordIDs),
                  !unit.meaningZh.isEmpty, !unit.explanationZh.isEmpty else { return false }
            let words = Array(allWords[first..<(first + unit.wordIDs.count)])
            guard unit.text == words.map(\.text).joined(separator: " ").trimmingCharacters(in: CharacterSet(charactersIn: " .,!?;:\"")),
                  Set(unit.wordIDs.compactMap { speakers[$0] }.filter { !$0.isEmpty }).count <= 1,
                  zip(words, words.dropFirst()).allSatisfy({ $1.start - $0.end <= 3 }) else { return false }
            grouped.formUnion(unit.wordIDs)
        }
        if let translations = sentenceTranslations {
            let spoken = allWords.filter { !nonSpeech.contains($0.id) }
            guard translations.flatMap(\.wordIDs) == spoken.map(\.id) else { return false }
            var cursor = 0
            for sentence in translations {
                let count = sentence.wordIDs.count
                guard count > 0, cursor + count <= spoken.count,
                      !sentence.translationZh.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return false }
                let words = Array(spoken[cursor..<(cursor + count)])
                guard sentence.text == words.map(\.text).joined(separator: " "),
                      let first = words.first, let offset = positions[first.id],
                      Array(allWords[offset..<(offset + count)]).map(\.id) == sentence.wordIDs,
                      Set(sentence.wordIDs.compactMap { speakers[$0] }.filter { !$0.isEmpty }).count <= 1 else { return false }
                if let parts = sentence.semanticParts {
                    let associated = parts.flatMap(\.wordIDs)
                    let indices = Dictionary(uniqueKeysWithValues: sentence.wordIDs.enumerated().map { ($0.element, $0.offset) })
                    guard !parts.isEmpty, parts.map(\.text).joined() == sentence.translationZh,
                          associated.count == count, Set(associated) == Set(sentence.wordIDs),
                          parts.allSatisfy({ part in
                              !part.text.isEmpty && !part.wordIDs.isEmpty &&
                              part.wordIDs.compactMap { indices[$0] } == part.wordIDs.compactMap { indices[$0] }.sorted()
                          }) else { return false }
                }
                cursor += count
            }
        }
        return validCharacters()
    }
    private func validCharacters() -> Bool {
        guard let analysis = characterAnalysis else {
            return characterFrames == nil && segments.allSatisfy { $0.speakerID == nil && $0.characterAssignment == nil }
        }
        guard let frames = characterFrames,
              Set(analysis.characters.map(\.id)).count == analysis.characters.count,
              Set(analysis.assignments.map(\.segmentID)) == Set(segments.map(\.id)),
              analysis.assignments.count == segments.count,
              Set(frames.map(\.id)).count == frames.count else { return false }
        for character in analysis.characters {
            guard !character.id.isEmpty, !character.name.isEmpty, !character.work.isEmpty, !character.evidence.isEmpty else { return false }
        }
        for frame in frames {
            guard segments.indices.contains(frame.segmentID), frame.time.isFinite, !frame.id.isEmpty,
                  frame.time >= segments[frame.segmentID].start, frame.time <= segments[frame.segmentID].end else { return false }
        }
        for segment in segments {
            guard let a = segment.characterAssignment,
                  analysis.assignments.first(where: { $0.segmentID == segment.id }) == a,
                  ["high", "manual", "uncertain", "unknown"].contains(a.confidence), !a.evidence.isEmpty,
                  a.characterID.isEmpty || analysis.characters.contains(where: { $0.id == a.characterID }),
                  a.frameIDs.allSatisfy({ id in frames.contains { $0.id == id && $0.segmentID == segment.id } }) else { return false }
            if a.confidence == "high" || a.confidence == "manual" {
                if a.confidence == "high", Set(a.frameIDs).count < 2 { return false }
                if a.confidence == "manual", revisionSource != "manual-editor-v1" || a.reviewSource != "user" { return false }
                guard let character = analysis.characters.first(where: { $0.id == a.characterID }),
                      segment.speakerID == character.id, segment.speaker == character.name else { return false }
            } else if segment.speakerID != nil || segment.speaker != "未标注" { return false }
        }
        return true
    }
}

enum ClipLibrary {
    static var directory: URL {
        if let home = ProcessInfo.processInfo.environment["ENGLISHX_HOME"], home.hasPrefix("/") {
            return URL(fileURLWithPath: home, isDirectory: true).appendingPathComponent("Library", isDirectory: true)
        }
        return FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("EnglishX/Library", isDirectory: true)
    }
    static var modelURL: URL { directory.deletingLastPathComponent().appendingPathComponent("Models/ggml-small.en.bin") }
    static func load(from root: URL? = nil, remoteAsset: (String) -> RemoteVideoAsset? = RemoteMedia.asset) -> [StudyClip] {
        let folders = (try? FileManager.default.contentsOfDirectory(at: root ?? directory, includingPropertiesForKeys: nil, options: .skipsHiddenFiles)) ?? []
        var seenSources = Set<String>()
        return folders.sorted {
            let a = (try? $0.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            let b = (try? $1.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            return a > b
        }.compactMap { folder in
            guard let data = try? Data(contentsOf: folder.appendingPathComponent("clip.json")),
                  let package = try? JSONDecoder().decode(ClipPackage.self, from: data), package.validated() else { return nil }
            let remote = remoteAsset(package.id)
            guard FileManager.default.fileExists(atPath: folder.appendingPathComponent(package.media).path) || remote?.valid == true else { return nil }
            if let source = package.sourceSHA256, !seenSources.insert(source).inserted { return nil }
            let spoken = package.segments.filter { !$0.isNonSpeechAnnotation }
            guard !spoken.isEmpty else { return nil }
            let lines = spoken.enumerated().map { index, segment in
                DialogueLine(id: index, start: segment.start, end: segment.end, speaker: segment.speaker, text: segment.text,
                    words: segment.words.enumerated().map { index, word in
                        TimedWord(id: index, text: word.text, start: word.start, end: word.end)
                    }, speakerID: segment.speakerID, speakerEvidence: segment.characterAssignment?.evidence,
                    speakerNeedsReview: segment.speakerID != nil && segment.characterAssignment?.confidence != "manual")
            }
            var clip = StudyClip(id: Int(String(package.id.prefix(7)), radix: 16) ?? 100, name: package.name,
                                 subtitle: package.reviewStatus == "needs-review" ? "待核对" : "已核对",
                                 duration: package.duration, tint: Palette.blue, lines: lines)
            clip.isSpeech = package.contentKind == "speech"
            clip.pronunciationReferenceAccent = package.pronunciationReferenceAccent
            clip.mediaURL = folder.appendingPathComponent(package.media)
            clip.remoteAsset = remote?.valid == true ? remote : nil
            clip.thumbnailURL = folder.appendingPathComponent("thumbnail.jpg")
            let allUnits = (package.learningUnits ?? []) + spoken.flatMap { $0.learningUnits ?? [] }
            let unitsByWord = Dictionary(uniqueKeysWithValues: allUnits.flatMap { unit in unit.wordIDs.map { ($0, unit) } })
            clip.notes = spoken.map { segment in
                segment.words.map { word in
                    let a = word.analysis
                    let unit = unitsByWord[word.id]
                    return WordExplanation(partOfSpeech: a.partOfSpeech, meaning: a.meaningZh,
                        explanation: a.explanationZh, lemma: a.lemma, phrase: a.phrase,
                        pronunciationUK: a.pronunciationUK, pronunciationUS: a.pronunciationUS, learningUnit: unit)
                }
            }
            clip.attribution = package.attribution
            let wordByID = Dictionary(uniqueKeysWithValues: package.segments.flatMap(\.words).map { ($0.id, $0) })
            clip.sentenceTranslations = (package.sentenceTranslations ?? []).compactMap { sentence in
                guard let id = sentence.wordIDs.first, let word = wordByID[id] else { return nil }
                let indices = Dictionary(uniqueKeysWithValues: sentence.wordIDs.enumerated().map { ($0.element, $0.offset) })
                let parts = (sentence.semanticParts ?? []).map { part in
                    StudyTranslationPart(text: part.text, words: part.wordIDs.compactMap { id in
                        guard let w = wordByID[id], let index = indices[id] else { return nil }
                        return TimedWord(id: index, text: w.text, start: w.start, end: w.end)
                    })
                }
                return StudySentence(start: word.start, translation: sentence.translationZh, parts: parts)
            }
            clip.packageID = package.id
            return clip
        }
    }
}

struct LocalVideoView: NSViewRepresentable {
    let player: AVPlayer
    func makeNSView(context: Context) -> VideoLayerView { let view = VideoLayerView(); view.video.player = player; return view }
    func updateNSView(_ view: VideoLayerView, context: Context) { if view.video.player !== player { view.video.player = player } }
    static func dismantleNSView(_ view: VideoLayerView, coordinator: ()) { view.video.player = nil }
}
final class VideoLayerView: NSView {
    let video = AVPlayerLayer()
    override init(frame: NSRect) {
        super.init(frame: frame); wantsLayer = true
        layer?.backgroundColor = NSColor.clear.cgColor
        video.videoGravity = .resizeAspect; layer?.addSublayer(video)
        setAccessibilityElement(false)
    }
    required init?(coder: NSCoder) { nil }
    override func layout() { super.layout(); CATransaction.begin(); CATransaction.setDisableActions(true); video.frame = bounds; CATransaction.commit() }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

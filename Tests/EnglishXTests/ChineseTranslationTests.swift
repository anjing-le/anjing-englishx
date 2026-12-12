import AppKit
import SwiftUI
import XCTest
@testable import EnglishX

final class ChineseTranslationTests: XCTestCase {
    private var sentence: StudySentence {
        let words = ["I", "like", "this", "book."].enumerated().map { TimedWord(id: $0.offset, text: $0.element, start: Double($0.offset), end: Double($0.offset) + 0.7) }
        return StudySentence(start: 0, translation: "这本书我喜欢。", parts: [
            StudyTranslationPart(text: "这本书", words: Array(words[2...3])),
            StudyTranslationPart(text: "我", words: [words[0]]),
            StudyTranslationPart(text: "喜欢。", words: [words[1]])])
    }
    func testNativeDecoderRejectsIncompleteOrChangedChineseCorrespondence() throws {
        let ids = ["a", "b", "c", "d"]
        let words: [[String: Any]] = ["I", "like", "this", "book."].enumerated().map { i, text in
            ["id": ids[i], "text": text, "start": i, "end": i + 1,
             "analysis": ["id": ids[i], "lemma": text, "partOfSpeech": "词", "meaningZh": "释义", "explanationZh": "讲解", "phrase": ""]]
        }
        let parts: [[String: Any]] = [["text": "这本书", "wordIDs": ["c", "d"]], ["text": "我", "wordIDs": ["a"]], ["text": "喜欢。", "wordIDs": ["b"]]]
        func valid(_ parts: [[String: Any]]) throws -> Bool {
            let root: [String: Any] = ["schemaVersion": 1, "id": "fixture", "name": "fixture", "media": "media.mp4", "reviewStatus": "needs-review", "duration": 4,
                "segments": [["id": 0, "speaker": "未标注", "text": "I like this book.", "start": 0, "end": 4, "words": words]],
                "sentenceTranslations": [["wordIDs": ids, "text": "I like this book.", "translationZh": "这本书我喜欢。", "semanticParts": parts]]]
            return try JSONDecoder().decode(ClipPackage.self, from: JSONSerialization.data(withJSONObject: root)).validated()
        }
        XCTAssertTrue(try valid(parts))
        for ids in [["d", "c"], ["c"], ["c", "c"], ["c", "missing"]] {
            var changed = parts; changed[0]["wordIDs"] = ids
            XCTAssertFalse(try valid(changed))
        }
        var changed = parts; changed[0]["text"] = "这书"
        XCTAssertFalse(try valid(changed))
    }
    @MainActor func testRenderRealAlignedDialogueWhenRequested() throws {
        guard let output = ProcessInfo.processInfo.environment["ENGLISHX_ALIGNMENT_RENDER"] else { throw XCTSkip("Actual view rendering is opt-in") }
        var clip = try XCTUnwrap(ClipLibrary.load().first { !$0.sentenceTranslations.isEmpty && $0.sentenceTranslations.allSatisfy { !$0.parts.isEmpty } })
        clip.mediaURL = nil; clip.remoteAsset = nil
        let model = LearningMockModel(loadLibrary: false)
        model.updateLibrary(with: [clip]); model.time = clip.sentenceTranslations[0].start
        XCTAssertNotNil(model.currentSentence?.activePart(at: model.time))
        let view = NSHostingView(rootView: WordStudyDetail(model: model).frame(width: 720, height: 260).background(Palette.paper).environment(\.colorScheme, .dark))
        view.frame = NSRect(x: 0, y: 0, width: 720, height: 260);view.layoutSubtreeIfNeeded()
        let image = try XCTUnwrap(view.bitmapImageRepForCachingDisplay(in: view.bounds))
        view.cacheDisplay(in: view.bounds, to: image)
        try XCTUnwrap(image.representation(using: .png, properties: [:])).write(to: URL(fileURLWithPath: output))
    }
    func testMeaningFollowsOriginalWordsInsteadOfChineseReadingOrder() {
        XCTAssertNil(sentence.activePart(at: -0.1))
        XCTAssertEqual(sentence.activePart(at: 0.4), 1)
        XCTAssertEqual(sentence.activePart(at: 1.4), 2)
        XCTAssertEqual(sentence.activePart(at: 2.4), 0)
        XCTAssertEqual(sentence.activePart(at: 3.4), 0)
        XCTAssertEqual(sentence.activePart(at: 0.4), 1) // rewind has no retained state
        XCTAssertEqual(sentence.activePart(at: 0.9), 1) // speech gap holds the current meaning
    }
    @MainActor func testPauseRateChangesAndSeekUseTheSameClock() {
        let model = LearningMockModel(loadLibrary: false)
        var clip = model.clip
        clip.sentenceTranslations = [sentence]
        model.updateLibrary(with: [clip]);model.time = 1.4
        model.isPlaying = false
        for speed in [0.5, 0.75, 1, 1.25, 1.5, 2] {
            model.speed = speed
            XCTAssertEqual(model.currentSentence?.activePart(at: model.time), 2)
        }
        model.jump(1)
        XCTAssertEqual(model.currentSentence?.activePart(at: model.time), 0)
        model.jump(-2)
        XCTAssertEqual(model.currentSentence?.activePart(at: model.time), 1)
    }
}

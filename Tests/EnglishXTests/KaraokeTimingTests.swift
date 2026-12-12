import XCTest
@testable import EnglishX

final class KaraokeTimingTests: XCTestCase {
    func testWordBoundariesAndPartialFill() {
        let word = TimedWord(id: 0, text: "umbrella?", start: 2, end: 4)
        XCTAssertEqual(word.progress(at: -1), 0)
        XCTAssertEqual(word.progress(at: 2), 0)
        XCTAssertEqual(word.progress(at: 2.5), 0.25)
        XCTAssertEqual(word.progress(at: 3), 0.5)
        XCTAssertEqual(word.progress(at: 4), 1)
        XCTAssertEqual(word.progress(at: 8), 1)
    }

    func testGoldTracksOnlyCurrentWordAcrossPausesAndSeeking() {
        let words = [TimedWord(id: 0, text: "Stay", start: 1, end: 2),
                     TimedWord(id: 1, text: "curious.", start: 3, end: 5)]
        var line = KaraokeLine(words: words, time: 1.5, active: true)
        XCTAssertEqual(line.currentWordID, 0)
        XCTAssertEqual(line.goldProgress(for: words[0]), 0.5)
        XCTAssertEqual(line.goldProgress(for: words[1]), 0)
        line = KaraokeLine(words: words, time: 2.5, active: true)
        XCTAssertEqual(line.currentWordID, 0) // keep the current-word detail through a speech gap
        XCTAssertEqual(line.goldProgress(for: words[0]), 1)
        line = KaraokeLine(words: words, time: 4, active: true)
        XCTAssertEqual(line.currentWordID, 1)
        XCTAssertEqual(line.goldProgress(for: words[0]), 0) // already-read words lose gold
        XCTAssertEqual(line.goldProgress(for: words[1]), 0.5)
        line = KaraokeLine(words: words, time: 1.5, active: true)
        XCTAssertEqual(line.currentWordID, 0) // rewind has no retained color state
        line = KaraokeLine(words: words, time: 4, active: false, completed: true)
        XCTAssertNil(line.currentWordID)
        XCTAssertTrue(words.allSatisfy { line.goldProgress(for: $0) == 0 })
    }

    func testAllMockWordsPreserveTextAndFitTheirLine() async {
        await MainActor.run {
            XCTAssertEqual(MockWordNotes.clips.count, StudyClip.examples.count)
            for (clipIndex, clip) in StudyClip.examples.enumerated() {
                XCTAssertEqual(MockWordNotes.clips[clipIndex].count, clip.lines.count)
                for line in clip.lines {
                    XCTAssertEqual(MockWordNotes.clips[clipIndex][line.id].count, line.words.count)
                    for note in MockWordNotes.clips[clipIndex][line.id] {
                        XCTAssertFalse(note.partOfSpeech.isEmpty)
                        XCTAssertFalse(note.meaning.isEmpty)
                        XCTAssertFalse(note.explanation.isEmpty)
                    }
                    XCTAssertEqual(line.words.map(\.text).joined(separator: " "), line.text)
                    var end = line.start
                    for word in line.words {
                        XCTAssertGreaterThanOrEqual(word.start, end)
                        XCTAssertGreaterThan(word.end, word.start)
                        XCTAssertLessThanOrEqual(word.end, line.end)
                        end = word.end
                    }
                }
            }
        }
    }

    func testPauseSpeedSeekAndRewindUseTheSameTime() async {
        await MainActor.run {
            let model = LearningMockModel(loadLibrary: false)
            model.time = 10.4
            let firstWord = model.clip.lines[2].words[0]
            XCTAssertEqual(firstWord.progress(at: model.time), 0.5, accuracy: 0.00001)
            model.advance(by: 1)
            XCTAssertEqual(model.time, 10.4) // paused: the half-filled word stays still
            model.toggle()
            model.speed = 0.5
            model.advance(by: 1)
            XCTAssertEqual(model.time, 10.9, accuracy: 0.00001)
            let secondWord = model.clip.lines[2].words[1]
            XCTAssertEqual(secondWord.progress(at: model.time), 1.0 / 6, accuracy: 0.00001)
            model.speed = 1.25
            model.advance(by: 0.4)
            XCTAssertEqual(model.time, 11.4, accuracy: 0.00001)
            XCTAssertEqual(secondWord.progress(at: model.time), 1, accuracy: 0.00001)
            model.toggle()
            model.advance(by: 3)
            XCTAssertEqual(model.time, 11.4, accuracy: 0.00001)
            model.jump(-1)
            XCTAssertEqual(firstWord.progress(at: model.time), 0.5, accuracy: 0.00001)
            XCTAssertEqual(secondWord.progress(at: model.time), 0)
            model.jump(7)
            XCTAssertEqual(model.activeID, 3)
            model.time = 11.1 // slider or sentence positioning changes the same source of truth
            XCTAssertEqual(model.activeID, 2)
            XCTAssertEqual(secondWord.progress(at: model.time), 0.5, accuracy: 0.00001)
            model.select(1)
            XCTAssertEqual(model.time, 0)
            XCTAssertFalse(model.isPlaying)
            XCTAssertEqual(model.clip.lines[0].words[0].progress(at: model.time), 0)
        }
    }

    func testNewLibraryItemsPreserveCurrentPlaybackWhenOpeningLibrary() async {
        await MainActor.run {
            let model = LearningMockModel(loadLibrary: false)
            var active = StudyClip(id: 100, name: "Imported", subtitle: "待核对", duration: 32,
                                   tint: Palette.blue, lines: StudyClip.examples[0].lines)
            active.packageID = "active-package"
            model.updateLibrary(with: [active], selectPackage: active.packageID)
            model.time = 12.3; model.speed = 1.25; model.isPlaying = true
            var incoming = StudyClip(id: 101, name: "Incoming", subtitle: "待核对", duration: 32,
                                     tint: Palette.blue, lines: StudyClip.examples[0].lines)
            incoming.packageID = "incoming-package"
            model.updateLibrary(with: [incoming, active], preservingPlayback: true)
            XCTAssertEqual(model.clip.packageID, "active-package")
            XCTAssertEqual(model.time, 12.3)
            XCTAssertEqual(model.speed, 1.25)
            XCTAssertTrue(model.isPlaying)
            XCTAssertEqual(model.clips.count, 2)
            model.isPlaying = false
        }
    }

    @MainActor
    func testEmptyLibraryHasNoDemoFallbackAndPlaybackDoesNothing() {
        let model = LearningMockModel(loadLibrary: false)
        model.updateLibrary(with: [])
        XCTAssertTrue(model.clips.isEmpty)
        model.toggle(); model.jump(1)
        XCTAssertFalse(model.isPlaying)
        XCTAssertEqual(model.time, 0)
        XCTAssertEqual(model.activeID, 0)
    }

    func testOrdinaryPlaybackOutsideVideoKeepsChromeHidden() async {
        await MainActor.run {
            let model = LearningMockModel(loadLibrary: false)
            model.toggle()
            XCTAssertFalse(model.controlsVisible)
            model.hoverVideo(true)
            XCTAssertTrue(model.controlsVisible)
            model.hoverVideo(false)
            XCTAssertFalse(model.controlsVisible)
            model.controlFocused = true; model.keyboardNavigating = true
            XCTAssertTrue(model.controlsVisible)
            model.keyboardNavigating = false
            XCTAssertFalse(model.controlsVisible)
            model.scrubbing = true
            XCTAssertTrue(model.controlsVisible)
            model.isPlaying = false
        }
    }

    func testEndOfClipStopsAndReplayResetsWordFill() async {
        await MainActor.run {
            let model = LearningMockModel(loadLibrary: false)
            model.time = model.clip.duration - 0.1
            model.toggle()
            model.advance(by: 1)
            XCTAssertEqual(model.time, model.clip.duration)
            XCTAssertFalse(model.isPlaying)
            XCTAssertEqual(model.clip.lines.last!.words.last!.progress(at: model.time), 1)
            model.toggle()
            XCTAssertEqual(model.time, 0)
            XCTAssertTrue(model.isPlaying)
            XCTAssertEqual(model.clip.lines[0].words[0].progress(at: model.time), 0)
        }
    }
}

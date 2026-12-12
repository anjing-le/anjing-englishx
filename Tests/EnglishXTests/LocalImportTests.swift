import XCTest
@testable import EnglishX

final class LocalImportTests: XCTestCase {
    func testNoConfigurationMeansLocalOnly() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let library = directory.appendingPathComponent("Library")
        XCTAssertTrue(ClipLibrary.load(from: library, remoteAsset: { _ in nil }).isEmpty)
        XCTAssertEqual(AgentSelection.read(library: library).provider, "codex")
        XCTAssertNil(ArchiveConfiguration(directory: directory, environment: [:]).backupRepository)
        XCTAssertFalse(FileManager.default.fileExists(atPath: directory.path))
        var local = ImportTaskState(id: "task", source: "file", effort: "low", workHint: "", kind: "speech")
        local.finishAnalysis(packagePath: "clip.json")
        XCTAssertEqual(local.phase, "done")
        XCTAssertFalse(local.usesBackup)
        XCTAssertEqual(local.stages.count, 1)
        var backup = ImportTaskState(id: "task", source: "file", effort: "low", workHint: "", kind: "speech", archiveRepository: "owner/example")
        backup.finishAnalysis(packagePath: "clip.json")
        let restored = try JSONDecoder().decode(ImportTaskState.self, from: JSONEncoder().encode(backup))
        XCTAssertEqual(restored.phase, "backup")
        XCTAssertEqual(restored.archiveRepository, "owner/example")
        XCTAssertEqual(restored.kind, "speech")
        XCTAssertEqual(restored.stages.count, 3)
    }

    func testCommandProbeUsesBundledProviderWithoutCodex() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let library = directory.appendingPathComponent("Library")
        let program = """
        import sys, json
        r=json.load(sys.stdin)
        assert r['operation']=='check' and 'input' not in r
        print(json.dumps(dict(model=r['model'], capabilities=['text'])))
        """
        let config: [String: Any] = ["provider":"command", "model":"local-test", "executable":"/usr/bin/python3", "arguments":["-c", program]]
        let file = directory.appendingPathComponent("agent.json")
        try JSONSerialization.data(withJSONObject: config).write(to: file)
        XCTAssertEqual(AgentSelection.read(library: library).label, "Agent · local-test")
        let report = try await AgentProbe.check(library: library)
        XCTAssertEqual(report.provider, "command")
        XCTAssertEqual(report.capabilities, ["text"])
        XCTAssertFalse(FileManager.default.fileExists(atPath: library.path))
        try Data("broken".utf8).write(to: file)
        do { _ = try await AgentProbe.check(library: library); XCTFail("Must fail closed") }
        catch { XCTAssertTrue(error.localizedDescription.contains("agent.json")) }
    }
}

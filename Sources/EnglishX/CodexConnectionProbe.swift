import Foundation

enum CodexProbeError: LocalizedError {
    case closed, invalid, unavailable(String)
    var errorDescription: String? {
        switch self {
        case .closed: return "处理进程已结束，请重试。"
        case .invalid: return "无法读取处理结果，请检查本机工具。"
        case .unavailable(let message): return message
        }
    }
}

/// The UI can display the local selection without starting an agent.
struct AgentSelection: Decodable, Equatable {
    let provider: String
    let model: String?
    static func read(library: URL = ClipLibrary.directory) -> Self {
        let file = library.deletingLastPathComponent().appendingPathComponent("agent.json")
        if !FileManager.default.fileExists(atPath: file.path) { return Self(provider: "codex", model: nil) }
        return (try? JSONDecoder().decode(Self.self, from: Data(contentsOf: file))) ?? Self(provider: "", model: nil)
    }
    var label: String {
        switch provider {
        case "codex": return "Codex · " + (model ?? "gpt-6.1-sol")
        case "command": return "Agent · " + (model ?? "请检查配置")
        default: return "请检查 agent.json"
        }
    }
}

struct AgentConnectionReport: Decodable, Sendable {
    let provider: String, model: String, defaultEffort: String
    let efforts: [String], capabilities: [String]
}

enum AgentProbe {
    /// Use the same configuration parser and capability check as ingestion.
    static func check(library: URL = ClipLibrary.directory) async throws -> AgentConnectionReport {
        guard let worker = Bundle.englishXResources.url(forResource: "agent_provider", withExtension: "py") else {
            throw CodexProbeError.invalid
        }
        return try await Task.detached(priority: .userInitiated) {
            let p = Process(), output = Pipe()
            p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            p.arguments = ["-B", worker.path, "--library", library.path, "--check"]
            p.standardInput = FileHandle.nullDevice
            p.standardOutput = output
            p.standardError = FileHandle.nullDevice
            try p.run()
            let data = output.fileHandleForReading.readDataToEndOfFile()
            p.waitUntilExit()
            guard p.terminationStatus == 0,
                  let response = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  response["ok"] as? Bool == true, response["checked"] as? Bool == true else {
                let failure = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
                throw CodexProbeError.unavailable(failure?["error"] as? String ?? "无法检查 Agent。")
            }
            return try JSONDecoder().decode(AgentConnectionReport.self, from: data)
        }.value
    }
}

import Foundation

struct ProcessingEvent: Decodable, Sendable {
    let stage: String
    let message: String?
    let package: String?
    let plan: String?
    let done: Int?
    let total: Int?
    let freedBytes: Int64?
}

enum ProcessingJobRunner {
    private final class Lifetime: @unchecked Sendable {
        private let lock = NSLock()
        private var cancelled = false
        private var process: Process?
        func begin(_ process: Process) throws {
            lock.lock(); defer { lock.unlock() }
            guard !cancelled else { throw CancellationError() }
            try process.run(); self.process = process
        }
        func cancel() {
            lock.lock(); defer { lock.unlock() }
            cancelled = true
            if let process, process.isRunning { process.terminate() }
        }
    }
    static func run(process: Process, receive: @escaping @MainActor @Sendable (ProcessingEvent) -> Void) async throws {
        let lifetime = Lifetime()
        try await withTaskCancellationHandler {
        try await Task.detached(priority: .userInitiated) {
            let output = Pipe(), errors = Pipe()
            process.standardInput = FileHandle.nullDevice
            process.standardOutput = output; process.standardError = errors
            errors.fileHandleForReading.readabilityHandler = { handle in _ = handle.availableData }
            defer { errors.fileHandleForReading.readabilityHandler = nil }
            try lifetime.begin(process)
            var buffer = Data()
            while true {
                let bytes = output.fileHandleForReading.availableData
                if bytes.isEmpty { break }
                buffer.append(bytes)
                guard buffer.count < 2 * 1024 * 1024 else { process.terminate(); throw CodexProbeError.invalid }
                while let newline = buffer.firstIndex(of: 0x0a) {
                    let row = Data(buffer[..<newline]); buffer.removeSubrange(...newline)
                    if let event = try? JSONDecoder().decode(ProcessingEvent.self, from: row) { await receive(event) }
                }
            }
            process.waitUntilExit()
            if process.terminationStatus != 0 { throw CodexProbeError.closed }
        }.value
        } onCancel: { lifetime.cancel() }
    }
}

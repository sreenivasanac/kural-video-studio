import Foundation
import KuralAppleBridgeCore
import os

private let logger = Logger(subsystem: "com.pragnyalabs.kural", category: "apple-bridge-main")

private func parsePort(from args: [String], env: [String: String]) -> UInt16 {
    if let idx = args.firstIndex(of: "--port"), idx + 1 < args.count, let parsed = UInt16(args[idx + 1]) {
        return parsed
    }
    if let envPort = env["KURAL_APPLE_BRIDGE_PORT"], let parsed = UInt16(envPort) {
        return parsed
    }
    return 8743
}

let env = ProcessInfo.processInfo.environment
let secret = env["KURAL_APPLE_BRIDGE_SECRET"] ?? ""
if secret.isEmpty {
    logger.error("KURAL_APPLE_BRIDGE_SECRET must be set to authenticate loopback requests.")
    exit(1)
}

let port = parsePort(from: CommandLine.arguments, env: env)
let server = LoopbackBridgeServer(
    config: BridgeConfig(port: port, bearerSecret: secret),
    onTerminalFailure: { error in
        logger.fault("Terminal listener failure, exiting: \(error.localizedDescription, privacy: .public)")
        exit(1)
    }
)

do {
    try server.start()
} catch {
    logger.fault("Failed to start kural-apple-bridge: \(error.localizedDescription, privacy: .public)")
    exit(1)
}

dispatchMain()

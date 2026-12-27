import Foundation
import Network
import os

#if canImport(FoundationModels)
import FoundationModels
#endif

public struct BridgeConfig: Sendable {
    public let host: String
    public let port: UInt16
    public let bearerSecret: String

    public init(host: String = "127.0.0.1", port: UInt16 = 8743, bearerSecret: String) {
        self.host = host
        self.port = port
        self.bearerSecret = bearerSecret
    }
}

public struct CompletionRequest: Codable, Sendable, Equatable {
    public let system: String?
    public let prompt: String
    public let maxTokens: Int?

    public enum CodingKeys: String, CodingKey {
        case system
        case prompt
        case maxTokens = "max_tokens"
    }

    public init(system: String? = nil, prompt: String, maxTokens: Int? = nil) {
        self.system = system
        self.prompt = prompt
        self.maxTokens = maxTokens
    }
}

public struct CompletionResponse: Codable, Sendable, Equatable {
    public let content: String
    public let model: String

    public init(content: String, model: String = "apple-foundation-model") {
        self.content = content
        self.model = model
    }
}

public struct HealthResponse: Codable, Sendable, Equatable {
    public let status: String
    public let service: String
    public let modelAvailable: Bool
    public let availabilityDetail: String

    public enum CodingKeys: String, CodingKey {
        case status
        case service
        case modelAvailable = "model_available"
        case availabilityDetail = "availability_detail"
    }
}

public enum BridgeError: Error, Sendable {
    case modelUnavailable(String)
    case invalidRequest(String)
}

public protocol AppleFMResponder: Sendable {
    func availability() -> (available: Bool, detail: String)
    func respond(system: String?, prompt: String, maxTokens: Int?) async throws -> String
}

/// Live responder backed by macOS 26 on-device Foundation Models.
public struct FoundationModelsResponder: AppleFMResponder {
    public init() {}

    public func availability() -> (available: Bool, detail: String) {
        #if canImport(FoundationModels)
        switch SystemLanguageModel.default.availability {
        case .available:
            return (true, "available")
        case .unavailable(let reason):
            return (false, String(describing: reason))
        }
        #else
        return (false, "FoundationModels framework not available in this build.")
        #endif
    }

    public func respond(system: String?, prompt: String, maxTokens: Int?) async throws -> String {
        _ = maxTokens
        #if canImport(FoundationModels)
        let status = availability()
        guard status.available else {
            throw BridgeError.modelUnavailable(status.detail)
        }
        let instructions = (system ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let session = instructions.isEmpty
            ? LanguageModelSession()
            : LanguageModelSession(instructions: instructions)
        let result = try await session.respond(to: prompt)
        return result.content
        #else
        throw BridgeError.modelUnavailable("FoundationModels framework not available.")
        #endif
    }
}

public struct HTTPRequest: Sendable, Equatable {
    public let method: String
    public let path: String
    public let headers: [String: String]
    public let body: Data

    public init(method: String, path: String, headers: [String: String] = [:], body: Data = Data()) {
        self.method = method
        self.path = path
        self.headers = headers
        self.body = body
    }
}

public struct HTTPResponse: Sendable, Equatable {
    public let statusCode: Int
    public let reason: String
    public let contentType: String
    public let body: Data

    public init(statusCode: Int, reason: String, contentType: String = "application/json", body: Data) {
        self.statusCode = statusCode
        self.reason = reason
        self.contentType = contentType
        self.body = body
    }

    public func serialized() -> Data {
        var head = "HTTP/1.1 \(statusCode) \(reason)\r\n"
        head += "Content-Type: \(contentType)\r\n"
        head += "Content-Length: \(body.count)\r\n"
        head += "Connection: close\r\n"
        head += "X-Content-Type-Options: nosniff\r\n\r\n"
        var data = Data(head.utf8)
        data.append(body)
        return data
    }

    public static func json<T: Encodable>(_ statusCode: Int, _ reason: String, _ value: T) -> HTTPResponse {
        let encoded = (try? JSONEncoder().encode(value)) ?? Data("{\"error\":\"encode_failed\"}".utf8)
        return HTTPResponse(statusCode: statusCode, reason: reason, body: encoded)
    }

    public static func error(_ statusCode: Int, _ reason: String, message: String) -> HTTPResponse {
        json(statusCode, reason, ["detail": message])
    }
}

/// Constant-time comparison guarding bearer token checks against timing leaks.
public func constantTimeEquals(_ lhs: String, _ rhs: String) -> Bool {
    let a = Array(lhs.utf8)
    let b = Array(rhs.utf8)
    guard a.count == b.count else { return false }
    var diff: UInt8 = 0
    for idx in a.indices {
        diff |= a[idx] ^ b[idx]
    }
    return diff == 0
}

public func isAuthorized(authHeader: String?, expectedSecret: String) -> Bool {
    guard !expectedSecret.isEmpty, let header = authHeader else { return false }
    let prefix = "Bearer "
    guard header.count > prefix.count,
          header.prefix(prefix.count).caseInsensitiveCompare(prefix) == .orderedSame
    else {
        return false
    }
    let token = String(header.dropFirst(prefix.count)).trimmingCharacters(in: .whitespaces)
    return constantTimeEquals(token, expectedSecret)
}

public enum HTTPParseResult: Sendable, Equatable {
    case incomplete
    case request(HTTPRequest)
    case invalid(String)
}

public func parseHTTPRequest(_ buffer: Data) -> HTTPParseResult {
    let separator = Data("\r\n\r\n".utf8)
    guard let headerEnd = buffer.range(of: separator) else {
        return buffer.count > 65_536 ? .invalid("Headers too large") : .incomplete
    }
    let headerData = buffer[..<headerEnd.lowerBound]
    guard let headerText = String(data: headerData, encoding: .utf8) else {
        return .invalid("Headers are not valid UTF-8")
    }
    let lines = headerText.components(separatedBy: "\r\n")
    guard let requestLine = lines.first else {
        return .invalid("Missing request line")
    }
    let parts = requestLine.split(separator: " ", maxSplits: 2)
    guard parts.count >= 2 else {
        return .invalid("Malformed request line")
    }
    let method = String(parts[0]).uppercased()
    let rawTarget = String(parts[1])
    let path = rawTarget.split(separator: "?", maxSplits: 1).first.map(String.init) ?? rawTarget

    var headers: [String: String] = [:]
    for line in lines.dropFirst() {
        guard let colon = line.firstIndex(of: ":") else { continue }
        let name = line[..<colon].trimmingCharacters(in: .whitespaces).lowercased()
        let value = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
        headers[name] = value
    }

    let contentLength = Int(headers["content-length"] ?? "0") ?? -1
    if contentLength < 0 || contentLength > 1_048_576 {
        return .invalid("Invalid Content-Length")
    }
    let bodyStart = headerEnd.upperBound
    let available = buffer.count - bodyStart
    guard available >= contentLength else {
        return .incomplete
    }
    let body = buffer.subdata(in: bodyStart..<(bodyStart + contentLength))
    return .request(HTTPRequest(method: method, path: path, headers: headers, body: body))
}

public func handleBridgeRequest(
    _ req: HTTPRequest,
    bearerSecret: String,
    responder: some AppleFMResponder
) async -> HTTPResponse {
    if req.method == "GET" && req.path == "/health" {
        let avail = responder.availability()
        return .json(
            200,
            "OK",
            HealthResponse(
                status: "ok",
                service: "kural-apple-bridge",
                modelAvailable: avail.available,
                availabilityDetail: avail.detail
            )
        )
    }

    if req.method == "POST" && req.path == "/v1/complete" {
        guard isAuthorized(authHeader: req.headers["authorization"], expectedSecret: bearerSecret) else {
            return .error(401, "Unauthorized", message: "Missing or invalid bearer token.")
        }
        guard let payload = try? JSONDecoder().decode(CompletionRequest.self, from: req.body) else {
            return .error(400, "Bad Request", message: "Invalid JSON body.")
        }
        guard !payload.prompt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return .error(422, "Unprocessable Entity", message: "prompt cannot be empty.")
        }
        do {
            let content = try await responder.respond(
                system: payload.system,
                prompt: payload.prompt,
                maxTokens: payload.maxTokens
            )
            return .json(200, "OK", CompletionResponse(content: content))
        } catch let BridgeError.modelUnavailable(detail) {
            return .error(503, "Service Unavailable", message: "FoundationModels unavailable: \(detail)")
        } catch {
            return .error(500, "Internal Server Error", message: error.localizedDescription)
        }
    }

    return .error(404, "Not Found", message: "Route not found.")
}

/// Loopback-only NWListener HTTP server for the Kural Apple FM bridge.
public final class LoopbackBridgeServer: @unchecked Sendable {
    private let config: BridgeConfig
    private let responder: any AppleFMResponder
    private let logger = Logger(subsystem: "com.pragnyalabs.kural", category: "apple-bridge")
    private let queue = DispatchQueue(label: "com.pragnyalabs.kural.apple-bridge")
    private let onTerminalFailure: (@Sendable (Error) -> Void)?
    private var listener: NWListener?

    public init(
        config: BridgeConfig,
        responder: any AppleFMResponder = FoundationModelsResponder(),
        onTerminalFailure: (@Sendable (Error) -> Void)? = nil
    ) {
        self.config = config
        self.responder = responder
        self.onTerminalFailure = onTerminalFailure
    }

    public func start() throws {
        guard let nwPort = NWEndpoint.Port(rawValue: config.port) else {
            throw BridgeError.invalidRequest("Invalid port \(config.port)")
        }
        let params = NWParameters.tcp
        params.requiredLocalEndpoint = NWEndpoint.hostPort(
            host: NWEndpoint.Host("127.0.0.1"),
            port: nwPort
        )
        let listener = try NWListener(using: params)
        listener.stateUpdateHandler = { [logger, port = config.port, onTerminalFailure] state in
            switch state {
            case .ready:
                logger.notice("kural-apple-bridge listening on http://127.0.0.1:\(port, privacy: .public)")
            case .failed(let error):
                logger.error("kural-apple-bridge listener failed: \(error.localizedDescription, privacy: .public)")
                onTerminalFailure?(error)
            default:
                break
            }
        }
        listener.newConnectionHandler = { [weak self] connection in
            self?.handleConnection(connection)
        }
        listener.start(queue: queue)
        self.listener = listener
    }

    public func stop() {
        listener?.cancel()
        listener = nil
    }

    private func handleConnection(_ connection: NWConnection) {
        connection.start(queue: queue)
        receiveLoop(connection: connection, accumulated: Data())
    }

    private func receiveLoop(connection: NWConnection, accumulated: Data) {
        connection.receive(minimumIncompleteLength: 1, maximumLength: 65_536) { [weak self] chunk, _, isComplete, error in
            guard let self else {
                connection.cancel()
                return
            }
            var buffer = accumulated
            if let chunk {
                buffer.append(chunk)
            }
            switch parseHTTPRequest(buffer) {
            case .request(let req):
                let secret = self.config.bearerSecret
                let responder = self.responder
                Task {
                    let resp = await handleBridgeRequest(req, bearerSecret: secret, responder: responder)
                    let bytes = resp.serialized()
                    connection.send(content: bytes, completion: .contentProcessed { _ in
                        connection.cancel()
                    })
                }
            case .invalid(let reason):
                let bytes = HTTPResponse.error(400, "Bad Request", message: reason).serialized()
                connection.send(content: bytes, completion: .contentProcessed { _ in
                    connection.cancel()
                })
            case .incomplete:
                if error != nil || isComplete || buffer.count > 1_114_112 {
                    connection.cancel()
                    return
                }
                self.receiveLoop(connection: connection, accumulated: buffer)
            }
        }
    }
}

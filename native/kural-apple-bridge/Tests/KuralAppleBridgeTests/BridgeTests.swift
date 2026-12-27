import Foundation
import Testing
@testable import KuralAppleBridgeCore

private struct StubResponder: AppleFMResponder {
    let available: Bool
    let detail: String
    let reply: String

    func availability() -> (available: Bool, detail: String) {
        (available, detail)
    }

    func respond(system: String?, prompt: String, maxTokens: Int?) async throws -> String {
        _ = (system, maxTokens)
        guard available else {
            throw BridgeError.modelUnavailable(detail)
        }
        return "\(reply): \(prompt)"
    }
}

@Test func `constant-time comparison validates matching secrets and rejects mismatches`() {
    #expect(constantTimeEquals("secret-123", "secret-123"))
    #expect(!constantTimeEquals("secret-123", "secret-124"))
    #expect(!constantTimeEquals("secret-123", "secret-12"))
    #expect(isAuthorized(authHeader: "Bearer secret-123", expectedSecret: "secret-123"))
    #expect(!isAuthorized(authHeader: "Bearer wrong", expectedSecret: "secret-123"))
    #expect(!isAuthorized(authHeader: "Basic secret-123", expectedSecret: "secret-123"))
    #expect(!isAuthorized(authHeader: "Bearer secret-123", expectedSecret: ""))
    #expect(!isAuthorized(authHeader: nil, expectedSecret: "secret-123"))
}

@Test func `HTTP parser decodes GET health and POST complete requests`() {
    let healthRaw = Data("GET /health HTTP/1.1\r\nHost: 127.0.0.1:8743\r\n\r\n".utf8)
    let healthParsed = parseHTTPRequest(healthRaw)
    guard case .request(let healthReq) = healthParsed else {
        Issue.record("Expected parsed GET /health request")
        return
    }
    #expect(healthReq.method == "GET")
    #expect(healthReq.path == "/health")

    let body = #"{"system":"be concise","prompt":"Advaita"}"#
    let bodyData = Data(body.utf8)
    let postRaw = Data(
        "POST /v1/complete HTTP/1.1\r\nAuthorization: Bearer topsecret\r\nContent-Length: \(bodyData.count)\r\n\r\n\(body)".utf8
    )
    let postParsed = parseHTTPRequest(postRaw)
    guard case .request(let postReq) = postParsed else {
        Issue.record("Expected parsed POST /v1/complete request")
        return
    }
    #expect(postReq.method == "POST")
    #expect(postReq.path == "/v1/complete")
    #expect(postReq.headers["authorization"] == "Bearer topsecret")
    #expect(postReq.body == bodyData)
}

@Test func `bridge router enforces bearer auth and dispatches to responder`() async throws {
    let responder = StubResponder(available: true, detail: "available", reply: "OK")
    let health = await handleBridgeRequest(
        HTTPRequest(method: "GET", path: "/health"),
        bearerSecret: "my-secret",
        responder: responder
    )
    #expect(health.statusCode == 200)
    let healthJSON = try JSONDecoder().decode(HealthResponse.self, from: health.body)
    #expect(healthJSON.service == "kural-apple-bridge")
    #expect(healthJSON.modelAvailable)

    let body = try JSONEncoder().encode(CompletionRequest(system: "Sys", prompt: "Namaste"))
    let unauth = await handleBridgeRequest(
        HTTPRequest(method: "POST", path: "/v1/complete", headers: [:], body: body),
        bearerSecret: "my-secret",
        responder: responder
    )
    #expect(unauth.statusCode == 401)

    let authed = await handleBridgeRequest(
        HTTPRequest(
            method: "POST",
            path: "/v1/complete",
            headers: ["authorization": "Bearer my-secret"],
            body: body
        ),
        bearerSecret: "my-secret",
        responder: responder
    )
    #expect(authed.statusCode == 200)
    let decoded = try JSONDecoder().decode(CompletionResponse.self, from: authed.body)
    #expect(decoded.content == "OK: Namaste")

    let missing = await handleBridgeRequest(
        HTTPRequest(method: "GET", path: "/unknown"),
        bearerSecret: "my-secret",
        responder: responder
    )
    #expect(missing.statusCode == 404)
}

@Test func `FoundationModelsResponder reports availability safely`() {
    let responder = FoundationModelsResponder()
    let status = responder.availability()
    #expect(!status.detail.isEmpty)
}

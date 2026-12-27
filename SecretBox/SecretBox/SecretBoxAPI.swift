import Foundation

enum SecretBoxAPIError: LocalizedError {
    case invalidURL, invalidToken, invalidResponse, unauthorized, unavailable, notFound, readOnly
    case serverError(Int)

    var errorDescription: String? {
        switch self {
        case .invalidURL:
            "Use an HTTPS server origin or HTTP on localhost. Omit paths, credentials and query parameters."
        case .invalidToken:
            "Enter the server’s owner token."
        case .invalidResponse:
            "Unexpected response. Check the server address and version."
        case .unauthorized:
            "The server rejected this token. Reconnect in Settings with the current owner token."
        case .unavailable:
            "Cannot reach the server. Check the connection and try again."
        case .notFound:
            "This item is no longer available. Refresh the server list."
        case .readOnly:
            "This item is read-only. Review its permissions first."
        case .serverError(let status):
            "The server rejected the request (HTTP \(status)). Check the input and try again."
        }
    }
}

/// Persist the credential and its destination together in Keychain. A value
/// typed in Settings cannot redirect the current vault's requests.
struct ServerConnection: Codable, Equatable {
    let origin: String
    let token: String

    init(url: String, token: String) throws {
        let input = url.trimmingCharacters(in: .whitespacesAndNewlines)
        guard var parts = URLComponents(string: input, encodingInvalidCharacters: false),
              let scheme = parts.scheme?.lowercased(), let host = parts.host?.lowercased(),
              !host.isEmpty, !input.contains("\\"), !input.contains("%"),
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.path.isEmpty || parts.path == "/",
              parts.port.map({ (1...65535).contains($0) }) ?? true,
              scheme == "https" || (scheme == "http" && ["localhost", "127.0.0.1", "[::1]", "::1"].contains(host))
        else { throw SecretBoxAPIError.invalidURL }
        parts.path = ""
        parts.scheme = scheme
        guard let origin = parts.url?.absoluteString else { throw SecretBoxAPIError.invalidURL }
        let value = token.trimmingCharacters(in: .whitespacesAndNewlines)
        guard value.utf8.count >= 32, value.utf8.allSatisfy({ (33...126).contains($0) }) else {
            throw SecretBoxAPIError.invalidToken
        }
        self.origin = origin
        self.token = value
    }

    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        try self.init(url: values.decode(String.self, forKey: .origin), token: values.decode(String.self, forKey: .token))
    }
}

nonisolated final class RejectRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}

struct SecretBoxAPI {
    private struct SessionStatus: Decodable { let access: String }
    private struct Deletion: Decodable { let deleted: Bool }

    let connection: ServerConnection
    private let session: URLSession
    private let delegate = RejectRedirects()
    private let encoder = JSONEncoder()
    private let decoder = JSONDecoder()

    init(connection: ServerConnection, configuration: URLSessionConfiguration = .ephemeral) {
        self.connection = connection
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.timeoutIntervalForRequest = 30
        configuration.timeoutIntervalForResource = 60
        session = URLSession(configuration: configuration)
        encoder.keyEncodingStrategy = .convertToSnakeCase
        decoder.keyDecodingStrategy = .convertFromSnakeCase
    }

    func cancel() {
        session.invalidateAndCancel()
    }

    func verifyOwner() async throws {
        let result: SessionStatus = try await request("/api/session")
        guard result.access == "owner" else { throw SecretBoxAPIError.unauthorized }
    }

    func fetchProviderSettings() async throws -> ProviderSettingsViewData {
        try await request("/api/provider")
    }

    func fetchAIStatus() async throws -> AIGatewayStatusData {
        try await request("/api/ai/status")
    }

    func saveProviderSettings(payload: ProviderSettingsPayload) async throws -> ProviderSettingsViewData {
        try await request("/api/provider", method: "PUT", body: encoder.encode(payload))
    }

    func removeProvider() async throws {
        let settings: ProviderSettingsViewData = try await request("/api/provider", method: "DELETE")
        guard !settings.configured else { throw SecretBoxAPIError.invalidResponse }
    }

    func inventory() async throws -> [VaultRecord] {
        try await request("/api/records?include_strength=false")
    }

    func record(id: String) async throws -> VaultRecord {
        try await request(recordPath(id))
    }

    func deleteRecord(id: String) async throws {
        let result: Deletion = try await request(recordPath(id), method: "DELETE")
        guard result.deleted else { throw SecretBoxAPIError.invalidResponse }
    }

    func saveRecord(payload: VaultItemCreateRequest) async throws -> VaultRecord {
        try await request("/api/records", method: "POST", body: encoder.encode(payload))
    }

    func updateRecord(recordID: String, payload: VaultItemCreateRequest) async throws -> VaultRecord {
        try await request(recordPath(recordID), method: "PUT", body: encoder.encode(payload))
    }

    func search(payload: PasswordSearchRequest) async throws -> PasswordSearchResponse {
        try await request("/api/search", method: "POST", body: encoder.encode(payload))
    }

    private func recordPath(_ id: String) throws -> String {
        guard !id.isEmpty, id.utf8.allSatisfy({ byte in
            (48...57).contains(byte) || (65...90).contains(byte) || (97...122).contains(byte) || byte == 45 || byte == 95
        }) else { throw SecretBoxAPIError.invalidResponse }
        return "/api/records/" + id
    }

    private func request<Response: Decodable>(
        _ path: String, method: String = "GET", body: Data? = nil
    ) async throws -> Response {
        guard let url = URL(string: connection.origin + path) else { throw SecretBoxAPIError.invalidURL }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)
        request.httpMethod = method
        request.setValue("Bearer \(connection.token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request, delegate: delegate)
        } catch {
            throw SecretBoxAPIError.unavailable
        }
        guard let http = response as? HTTPURLResponse else { throw SecretBoxAPIError.invalidResponse }
        switch http.statusCode {
        case 200..<300: break
        case 401, 403: throw SecretBoxAPIError.unauthorized
        case 404: throw SecretBoxAPIError.notFound
        case 409: throw SecretBoxAPIError.readOnly
        default: throw SecretBoxAPIError.serverError(http.statusCode)
        }
        // Neither raw server bodies nor DecodingError payloads belong in UI.
        do { return try decoder.decode(Response.self, from: data) }
        catch { throw SecretBoxAPIError.invalidResponse }
    }
}

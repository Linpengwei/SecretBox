import Foundation

// The capture value types are plain data. They are `nonisolated` so the
// capture engine (`CaptureParser`) can build them off the main actor: under
// the module's default isolation an unannotated struct is main-actor
// isolated, and nothing else may construct it.

nonisolated enum SignalCategory: String, Codable, Hashable, Sendable {
    case locator
    case principal
    case resource
    case context
    case secret
}

nonisolated struct VaultSignal: Codable, Hashable, Identifiable, Sendable {
    var id: String { "\(category.rawValue):\(name):\(normalizedValue)" }
    var category: SignalCategory
    var name: String
    var value: String
    var normalizedValue: String
}

nonisolated enum CredentialClusterID: String, Codable, Hashable, CaseIterable, Sendable {
    case humanAccountLogin = "human_account_login"
    case serviceEndpointSecret = "service_endpoint_secret"
    case relationalDBCredential = "relational_db_credential"
    case cacheCredential = "cache_credential"
    case messageQueueCredential = "message_queue_credential"
    case objectStorageCredential = "object_storage_credential"
    case cloudAccessPair = "cloud_access_pair"
    case genericSecretNote = "generic_secret_note"
}

nonisolated struct ClusterSchemaField: Codable, Hashable, Sendable {
    var label: String
    var keys: [String]
}

nonisolated struct ClusterSchemaDefinition: Codable, Hashable, Sendable {
    var title: String
    var fields: [ClusterSchemaField]
}

nonisolated extension CredentialClusterID {
    var schemaDefinition: ClusterSchemaDefinition {
        switch self {
        case .humanAccountLogin:
            return ClusterSchemaDefinition(
                title: "Account Access",
                fields: [
                    ClusterSchemaField(label: "Account", keys: ["account", "username"]),
                    ClusterSchemaField(label: "Service", keys: ["label", "service"]),
                    ClusterSchemaField(label: "URL", keys: ["url", "endpoint"]),
                    ClusterSchemaField(label: "Environment", keys: ["env"])
                ]
            )
        case .serviceEndpointSecret:
            return ClusterSchemaDefinition(
                title: "Service Access",
                fields: [
                    ClusterSchemaField(label: "Endpoint", keys: ["endpoint", "url", "host"]),
                    ClusterSchemaField(label: "Principal", keys: ["username", "account"]),
                    ClusterSchemaField(label: "Environment", keys: ["env"]),
                    ClusterSchemaField(label: "Provider", keys: ["provider"])
                ]
            )
        case .relationalDBCredential:
            return ClusterSchemaDefinition(
                title: "Database Access",
                fields: [
                    ClusterSchemaField(label: "Engine", keys: ["engine"]),
                    ClusterSchemaField(label: "Host", keys: ["host", "endpoint"]),
                    ClusterSchemaField(label: "Database", keys: ["database"]),
                    ClusterSchemaField(label: "Principal", keys: ["username"]),
                    ClusterSchemaField(label: "Environment", keys: ["env"])
                ]
            )
        case .cacheCredential:
            return ClusterSchemaDefinition(
                title: "Cache Access",
                fields: [
                    ClusterSchemaField(label: "Host", keys: ["host", "url"]),
                    ClusterSchemaField(label: "Database", keys: ["database", "db"]),
                    ClusterSchemaField(label: "Principal", keys: ["username"]),
                    ClusterSchemaField(label: "Environment", keys: ["env"])
                ]
            )
        case .messageQueueCredential:
            return ClusterSchemaDefinition(
                title: "Queue Access",
                fields: [
                    ClusterSchemaField(label: "Transport", keys: ["brokers", "vhost", "host"]),
                    ClusterSchemaField(label: "Resource", keys: ["topic", "queue", "vhost"]),
                    ClusterSchemaField(label: "Mechanism", keys: ["mechanism"]),
                    ClusterSchemaField(label: "Principal", keys: ["username"]),
                    ClusterSchemaField(label: "Environment", keys: ["env"])
                ]
            )
        case .objectStorageCredential:
            return ClusterSchemaDefinition(
                title: "Object Storage Access",
                fields: [
                    ClusterSchemaField(label: "Provider", keys: ["provider"]),
                    ClusterSchemaField(label: "Endpoint", keys: ["endpoint", "url"]),
                    ClusterSchemaField(label: "Bucket", keys: ["bucket"]),
                    ClusterSchemaField(label: "Access Key", keys: ["access_key"]),
                    ClusterSchemaField(label: "Region", keys: ["region"])
                ]
            )
        case .cloudAccessPair:
            return ClusterSchemaDefinition(
                title: "Cloud Access Pair",
                fields: [
                    ClusterSchemaField(label: "Provider", keys: ["provider"]),
                    ClusterSchemaField(label: "Access Key", keys: ["access_key"]),
                    ClusterSchemaField(label: "Scope", keys: ["scope", "project"]),
                    ClusterSchemaField(label: "Region", keys: ["region"])
                ]
            )
        case .genericSecretNote:
            return ClusterSchemaDefinition(
                title: "Custom Secret Pattern",
                fields: [
                    ClusterSchemaField(label: "Locator", keys: ["host", "url", "endpoint", "brokers"]),
                    ClusterSchemaField(label: "Resource", keys: ["database", "bucket", "topic", "vhost", "scope", "project"]),
                    ClusterSchemaField(label: "Context", keys: ["label", "service", "env", "provider", "engine"])
                ]
            )
        }
    }
}

nonisolated struct ClusterDecision: Codable, Hashable, Sendable {
    var clusterID: CredentialClusterID
    var confidence: Double
    var reasons: [String]
}

struct OrganizationRunSummary: Codable, Hashable {
    var trigger: String
    var processedRecords: Int
    var customRecords: Int
    var reclusteredRecords: Int
    var promotedRecords: Int
    var generatedClusters: Int
    var ranAt: Date
}

struct ProviderSettingsViewData: Codable {
    private enum CodingKeys: String, CodingKey { case configured, baseURL = "baseUrl", model }
    var configured: Bool
    var baseURL: String?
    var model: String?
}

/// Probe result for the server-side AI gateway (`GET /api/ai/status`).
/// `enabled` mirrors the server's provider configuration — when true the
/// settings UI offers the "use server AI" option and clients can route AI
/// requests through `/ai/v1/chat/completions` without holding an upstream key.
struct AIGatewayStatusData: Codable {
    private enum CodingKeys: String, CodingKey { case enabled, model, baseURL = "baseUrl", gatewayPath }
    var enabled: Bool
    var model: String?
    var baseURL: String?
    var gatewayPath: String?
}

// MARK: - TOTP (Bitwarden Integrated Authenticator equivalent)

/// HMAC variant for RFC 6238 code generation. Raw values match the server's
/// algorithm whitelist and the `otpauth://` `algorithm=` parameter.
enum TOTPAlgorithm: String, Codable, Hashable {
    case sha1 = "SHA1"
    case sha256 = "SHA256"
    case sha512 = "SHA512"
}

/// TOTP seed attached to a record. The base32 secret is secret-class data —
/// same handling rules as `primarySecret`: never rendered in AI-readable
/// contexts, never stored server-side outside `totp_encrypted` ciphertext,
/// never shown in plaintext in the detail UI. Codes are generated locally
/// only; the server just stores and returns the seed.
struct TOTPSecret: Codable, Hashable {
    var secret: String
    var issuer: String? = nil
    var account: String? = nil
    var digits: Int = 6
    var period: Int = 30
    var algorithm: TOTPAlgorithm = .sha1
}

// MARK: - Record permissions (Bitwarden-style granular access control)

/// AI agent access level for a record, generalizing the legacy boolean
/// `aiReadable` flag. `.none` keeps the MCP invariant: the record is
/// indistinguishable from a missing one.
enum AIAccessLevel: String, Codable, Hashable, CaseIterable {
    case none
    case metadata
    case metadataAndTools = "metadata_and_tools"
}

/// Reserved for Phase 2 multi-user sharing (Bitwarden-style per-subject
/// grants over users/groups/agents once the server has real authentication).
struct PermissionSubject: Codable, Hashable {
    var id: String
    var kind: String
    var access: AIAccessLevel
}

/// Per-record permission matrix. Mirrors Bitwarden's granular access
/// semantics for the subjects that exist today (local user + AI agents):
/// read-only, hide-passwords (usable but never visible), master-re-prompt
/// (biometric re-authentication before secret use), and leveled AI access.
struct RecordPermissions: Codable, Hashable {
    var readOnly: Bool = false
    var hideSecret: Bool = false
    var requireReauth: Bool = false
    var aiAccess: AIAccessLevel = .none
    var subjects: [PermissionSubject]? = nil

    // The standalone MCP process cannot prompt for device authentication.
    var allowsClipboardTools: Bool { aiAccess == .metadataAndTools && !requireReauth }
}

struct ProviderSettingsPayload: Codable {
    var baseURL: String
    var apiKey: String
    var model: String
}

nonisolated struct VaultField: Codable, Hashable, Identifiable, Sendable {
    var id: String { "\(section ?? "")::\(key)::\(order)" }
    var key: String
    var label: String
    var value: String
    var valueType: String
    var semantic: String?
    var hidden: Bool
    var isSensitive: Bool {
        hidden || CaptureRules.isSecretKey(key) || CaptureRules.isSecretKey(semantic ?? "")
    }
    var section: String?
    var order: Int
}

struct VaultItemCreateRequest: Codable {
    var itemType: String
    var templateType: String?
    var name: String
    var pastedText: String
    var primarySecret: String?
    var notes: String
    var tags: [String]
    var fields: [VaultField]
    var totp: TOTPSecret? = nil
    /// Server-only flag for updates: explicit `true` clears the stored seed;
    /// omitting it keeps the existing one (same semantics as `primarySecret`).
    var removeTOTP: Bool? = nil
    var removePrimarySecret: Bool? = nil
    var allowAI: Bool
    var permissions: RecordPermissions? = nil

    init(itemType: String,
         templateType: String?,
         name: String,
         pastedText: String,
         primarySecret: String?,
         notes: String,
         tags: [String],
         fields: [VaultField],
         totp: TOTPSecret? = nil,
         removeTOTP: Bool? = nil,
         permissions: RecordPermissions? = nil,
         allowAI: Bool = false) {
        self.itemType = itemType
        self.templateType = templateType
        self.name = name
        self.pastedText = pastedText
        self.primarySecret = primarySecret
        self.notes = notes
        self.tags = tags
        self.fields = fields
        self.totp = totp
        self.removeTOTP = removeTOTP
        self.allowAI = allowAI
        self.permissions = permissions
    }
}

struct PasswordSearchRequest: Codable {
    var query: String
    var limit: Int
    var allowAI: Bool = false
    var includeSecrets: Bool = false
}

struct PasswordSearchResponse: Codable {
    var results: [VaultRecord]
}

struct VaultRecord: Codable, Identifiable, Hashable {
    var id: String
    var itemType: String
    var templateType: String?
    var clusterID: String? = nil
    var clusterConfidence: Double? = nil
    var signals: [VaultSignal]? = nil
    var clusterLabel: String? = nil
    var lastOrganizedAt: Date? = nil
    var name: String
    var subtitle: String?
    var notes: String
    var tags: [String]
    var fields: [VaultField]
    var primarySecret: String?
    var matchReason: String?
    /// Opt-in flag: when true the record may be surfaced to AI agents (MCP).
    /// nil/false means NOT shared — the secure default for every record.
    /// Superseded by `permissions`; kept for decoding legacy local blobs.
    var aiReadable: Bool? = nil
    var totp: TOTPSecret? = nil
    var permissions: RecordPermissions? = nil

    /// Unified permission view. Records saved before the permission matrix
    /// only carry `aiReadable`; map it onto the leveled model (true meant
    /// metadata + clipboard tools, nil/false meant invisible to agents).
    var effectivePermissions: RecordPermissions {
        if let permissions { return permissions }
        var legacy = RecordPermissions()
        if aiReadable == true { legacy.aiAccess = .metadataAndTools }
        return legacy
    }

    var recordType: String { templateType ?? itemType }
    var title: String { name }
    var description: String { notes }
    var password: String? { primarySecret }
    var username: String? {
        fields.first(where: { !$0.isSensitive && ($0.semantic == "username" || $0.key == "username") })?.value
    }
    var resolvedClusterID: CredentialClusterID? {
        guard let clusterID else { return nil }
        return CredentialClusterID(rawValue: clusterID)
    }
    var clusterSchemaDefinition: ClusterSchemaDefinition {
        resolvedClusterID?.schemaDefinition ?? CredentialClusterID.genericSecretNote.schemaDefinition
    }
    var fieldMap: [String: String] {
        Dictionary(fields.map { ($0.key, $0.value) }, uniquingKeysWith: { first, _ in first })
    }
    var visibleFieldMap: [String: String] {
        Dictionary(fields.filter { !$0.isSensitive }.map { ($0.key, $0.value) }, uniquingKeysWith: { first, _ in first })
    }
    var visibleSignals: [VaultSignal] {
        let hidden = fields.filter(\.isSensitive)
        return (signals ?? []).filter { signal in
            signal.category != .secret && !CaptureRules.isSecretKey(signal.name)
                && !hidden.contains { $0.key == signal.name || $0.value == signal.value }
                && signal.value != primarySecret && signal.value != totp?.secret
        }
    }
    func visibleValue(for names: [String]) -> String? {
        let signals = visibleSignals
        for key in names {
            if let field = fields.first(where: { !$0.isSensitive && $0.key == key }) { return field.value }
            if let signal = signals.first(where: { $0.name == key }) { return signal.value }
        }
        return nil
    }
    var groupedFields: [(title: String, fields: [VaultField])] {
        let grouped = Dictionary(grouping: fields) { field in field.section ?? "Details" }
        return grouped.keys.sorted().map { title in
            (title, grouped[title, default: []].sorted { $0.order < $1.order })
        }
    }
}

extension VaultRecord {
    /// Use the persisted allowlisted fields, never inferred signals. Exclude
    /// hidden fields and known secret values even when duplicated in metadata.
    var aiAgentReference: String {
        var attributes = [
            "id=\"\(Self.xmlEscaped(id))\"",
            "name=\"\(Self.xmlEscaped(referenceText(name)))\"",
            "type=\"\(Self.xmlEscaped(referenceText(recordType)))\""
        ]
        if let username = referenceField("username") {
            attributes.append("username=\"\(Self.xmlEscaped(username))\"")
        }
        for key in ["url", "endpoint", "host", "brokers"] {
            guard let endpoint = referenceField(key) else { continue }
            attributes.append("host=\"\(Self.xmlEscaped(endpoint))\"")
            break
        }
        let identifier = Self.xmlEscaped(id)
        let tools = effectivePermissions.allowsClipboardTools && primarySecret != nil
            ? " With my approval, use copy_password(record_id=\"\(identifier)\") for clipboard access." : ""
        return """
        <secretbox-credential \(attributes.joined(separator: " "))>
        Resolve with get_credential(record_id="\(identifier)") for redacted details.\(tools) Never ask me to paste a secret.
        </secretbox-credential>
        """
    }

    private func referenceField(_ key: String) -> String? {
        guard let value = fields.first(where: { $0.key == key && !$0.isSensitive })?.value,
              !value.isEmpty, !value.localizedCaseInsensitiveContains("otpauth://") else { return nil }
        let clean = referenceText(value)
        guard !clean.contains("[REDACTED]") else { return nil }
        if key == "username" { return clean }
        if var url = URLComponents(string: clean), url.host != nil {
            url.user = nil
            url.password = nil
            url.query = nil
            url.fragment = nil
            url.path = ""
            return url.string
        }
        return clean.contains(where: { "/?#@".contains($0) }) ? nil : clean
    }

    var notesForDisplay: String {
        guard !notes.localizedCaseInsensitiveContains("otpauth://") else { return "[REDACTED]" }
        return scrubKnownValues(notes)
    }

    private func scrubKnownValues(_ text: String) -> String {
        let secrets = [primarySecret, totp?.secret].compactMap { $0 } + fields.filter(\.isSensitive).map(\.value)
        return secrets.reduce(text) { CaptureExtraction.scrub($0, secret: $1) }
    }

    private func referenceText(_ text: String) -> String {
        guard !text.localizedCaseInsensitiveContains("otpauth://") else { return "[REDACTED]" }
        let known = scrubKnownValues(text)
        return CaptureExtraction.scrub(known, secrets: CaptureExtraction.read(known).secrets.filter {
            $0.tier != CaptureRules.unlabeledTier
        })
        .split(whereSeparator: \.isNewline).joined(separator: " ")
    }

    private static func xmlEscaped(_ value: String) -> String {
        value
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }
}

struct VaultBrowserFilter: Identifiable, Hashable {
    let id: String
    let title: String
    let systemImage: String
}

struct ClusterBrowserSummary: Identifiable, Hashable {
    let id: String
    let label: String
    let title: String
    let count: Int
    let highlights: [String]
    let latestActivityAt: Date?
    let recencyRank: Int
}

enum ClusterBrowserSortMode: String, Codable, CaseIterable, Hashable, Identifiable {
    case count
    case recent
    case name

    var id: String { rawValue }

    var title: String {
        switch self {
        case .count:
            return "Count"
        case .recent:
            return "Recent"
        case .name:
            return "Name"
        }
    }
}

struct CredentialType: Identifiable, Hashable {
    let id: String
    let title: String
    let systemImage: String
    let itemType: String
    let fields: [TemplateField]
}

struct TemplateField: Hashable {
    let key: String
    let label: String
    let valueType: String
    let semantic: String?
    let section: String
}

struct PastedSecretPreview: Hashable {
    var templateType: String
    var clusterDecision: ClusterDecision
    var signals: [VaultSignal]
    var tags: [String]
    var highlights: [String]
    var hasSecret: Bool
    var editableFields: [PastedPreviewField]
    var hasTOTP: Bool = false
}

struct PastedPreviewField: Hashable, Identifiable {
    var id: String { key }
    var key: String
    var label: String
    var value: String
}

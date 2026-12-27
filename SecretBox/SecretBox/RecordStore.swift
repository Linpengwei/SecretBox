import Foundation
import Security

/// Persistence boundary for the encoded local vault blob.
protocol RecordStoring {
    func loadData() throws -> Data?
    func save(_ data: Data) throws
    func clear() throws
}

enum VaultStorageError: LocalizedError {
    case keychain(OSStatus)
    case invalidData
    case verificationFailed

    var errorDescription: String? {
        switch self {
        case .keychain(let status):
            "Keychain is unavailable (\(status)). Check device access and try again."
        case .invalidData:
            "The vault could not be decoded. The original data is unchanged."
        case .verificationFailed:
            "Could not verify the migrated vault. The original data was kept."
        }
    }
}

/// Stores the vault in the login Keychain so records are not readable
/// from a plaintext plist on disk.
struct KeychainRecordStore: RecordStoring {
    let service: String
    let account: String

    init(service: String = "Hendrix.SecretBox", account: String = "localVault") {
        self.service = service
        self.account = account
    }

    private var baseQuery: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
    }

    func loadData() throws -> Data? {
        var query = baseQuery
        query[kSecReturnData as String] = kCFBooleanTrue
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw VaultStorageError.keychain(status) }
        guard let data = result as? Data else { throw VaultStorageError.invalidData }
        return data
    }

    func save(_ data: Data) throws {
        let update: [String: Any] = [kSecValueData as String: data]
        let status = SecItemUpdate(baseQuery as CFDictionary, update as CFDictionary)
        if status == errSecSuccess { return }
        guard status == errSecItemNotFound else { throw VaultStorageError.keychain(status) }
        var addQuery = baseQuery
        addQuery[kSecValueData as String] = data
        addQuery[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        let added = SecItemAdd(addQuery as CFDictionary, nil)
        guard added == errSecSuccess else { throw VaultStorageError.keychain(added) }
    }

    func clear() throws {
        let status = SecItemDelete(baseQuery as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else {
            throw VaultStorageError.keychain(status)
        }
    }
}

/// Only remove the original defaults blob after decoding and verifying the
/// complete Keychain write. A failed read is not an empty vault.
struct LocalVault {
    private static let legacyKey = "SecretBox.localRecords"
    let store: RecordStoring
    let defaults: UserDefaults

    func read() throws -> [VaultRecord] {
        let current = try store.loadData()
        let legacy = defaults.data(forKey: Self.legacyKey)
        guard let data = current ?? legacy else { return [] }
        guard let records = try? JSONDecoder().decode([VaultRecord].self, from: data),
              Set(records.map(\.id)).count == records.count else {
            throw VaultStorageError.invalidData
        }
        if current == nil {
            try store.save(data)
            guard try store.loadData() == data else { throw VaultStorageError.verificationFailed }
        }
        if legacy == data {
            defaults.removeObject(forKey: Self.legacyKey)
        }
        return records
    }

    func write(_ records: [VaultRecord]) throws {
        try store.save(JSONEncoder().encode(records))
    }
}

/// Non-persisting store for unit tests.
/// `nonisolated` keeps the compiler from inferring MainActor isolation from the
/// module default; an isolated deinit would hop executors on release and trip a
/// malloc abort in the Swift 6.2 concurrency runtime.
nonisolated final class InMemoryRecordStore: RecordStoring {
    private var data: Data?

    init(data: Data? = nil) {
        self.data = data
    }

    nonisolated deinit {}

    func loadData() -> Data? {
        data
    }

    func save(_ data: Data) {
        self.data = data
    }

    func clear() {
        data = nil
    }
}

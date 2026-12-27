import CryptoKit
import Foundation

nonisolated enum BackupError: LocalizedError {
    case authentication, empty, notEmpty, invalid, unsupported, tooLarge, read, write, unverified

    var errorDescription: String? {
        switch self {
        case .authentication: "Unlock the local vault and confirm your identity to continue."
        case .empty: "Add a local item before making a backup."
        case .notEmpty: "Restore needs an empty local vault. Existing items were kept."
        case .invalid: "Check the backup and its matching recovery key. Nothing was restored."
        case .unsupported: "This backup format isn’t supported by this version of SecretBox."
        case .tooLarge: "The file exceeds the 16 MB local backup limit."
        case .read: "Couldn’t read the file. Choose a downloaded SecretBox backup."
        case .write: "Couldn’t write to Keychain. Keep the file and recovery key and check device access."
        case .unverified: "Couldn’t verify the Keychain write. Unlock again to check the vault before retrying."
        }
    }
}

/// The only data written to a user-selected file is the versioned envelope.
/// Each export has an independent random key, never stored alongside the file.
struct LocalVaultBackup {
    private struct Envelope: Codable {
        let format: String
        let sealed: Data
    }

    private static let format = "SecretBox.local.v1"
    nonisolated static let maxBytes = 16 * 1024 * 1024
    let encryptedFile: Data
    let recoveryKey: String

    init(records: [VaultRecord]) throws {
        guard !records.isEmpty else { throw BackupError.empty }
        try Self.validate(records)
        let key = SymmetricKey(size: .bits256)
        let plaintext = try JSONEncoder().encode(records)
        let sealed = try AES.GCM.seal(plaintext, using: key, authenticating: Data(Self.format.utf8))
        guard let combined = sealed.combined else { throw BackupError.invalid }
        let envelope = Envelope(format: Self.format, sealed: combined)
        let file = try JSONEncoder().encode(envelope)
        guard file.count <= Self.maxBytes else { throw BackupError.tooLarge }
        encryptedFile = file
        recoveryKey = key.withUnsafeBytes { Data($0).base64EncodedString() }
    }

    static func open(_ file: Data, recoveryKey: String) throws -> [VaultRecord] {
        guard file.count <= maxBytes else { throw BackupError.tooLarge }
        guard let envelope = try? JSONDecoder().decode(Envelope.self, from: file) else {
            throw BackupError.invalid
        }
        guard envelope.format == format else { throw BackupError.unsupported }
        let text = recoveryKey.filter { !$0.isWhitespace }
        guard let bytes = Data(base64Encoded: text), bytes.count == 32,
              bytes.base64EncodedString() == text,
              let box = try? AES.GCM.SealedBox(combined: envelope.sealed),
              let plaintext = try? AES.GCM.open(box, using: SymmetricKey(data: bytes), authenticating: Data(format.utf8)),
              let records = try? JSONDecoder().decode([VaultRecord].self, from: plaintext) else {
            throw BackupError.invalid
        }
        try validate(records)
        return records
    }

    private static func validate(_ records: [VaultRecord]) throws {
        guard !records.isEmpty, Set(records.map(\.id)).count == records.count else { throw BackupError.invalid }
        for record in records {
            guard !record.id.isEmpty else { throw BackupError.invalid }
            if let totp = record.totp {
                guard (6...8).contains(totp.digits), (15...120).contains(totp.period),
                      TOTPEngine.base32Decode(totp.secret) != nil else { throw BackupError.invalid }
            }
        }
    }

    /// Read at most one byte past the limit, even for a file provider that
    /// doesn't report a size. The security-scoped URL never leaves this call.
    @concurrent
    static func read(_ url: URL) async throws -> Data {
        guard url.isFileURL else { throw BackupError.read }
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        guard try url.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else {
            throw BackupError.read
        }
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var data = Data()
        while let chunk = try handle.read(upToCount: min(64 * 1024, maxBytes + 1 - data.count)), !chunk.isEmpty {
            try Task.checkCancellation()
            data.append(chunk)
            guard data.count <= maxBytes else { throw BackupError.tooLarge }
        }
        return data
    }
}

extension LocalVault {
    /// Check the persisted state again after authentication. Never merge into
    /// a different vault or automatically reinstate another device's agent grants.
    func restoreToEmptyVault(_ records: [VaultRecord]) throws -> [VaultRecord] {
        guard try read().isEmpty else { throw BackupError.notEmpty }
        let restored = records.map { record in
            var local = record
            var permissions = record.effectivePermissions
            permissions.aiAccess = .none
            permissions.subjects = nil
            local.permissions = permissions
            local.aiReadable = false
            return local
        }
        let bytes = try JSONEncoder().encode(restored)
        do { try store.save(bytes) } catch { throw BackupError.write }
        guard (try? store.loadData()) == bytes else { throw BackupError.unverified }
        return restored
    }
}

import Foundation

/// Compiled with the production model, without Debug hooks. Only disposable
/// in-memory stores are injected. No real accounts or clipboard writes.
private struct AllowTestDevice: ReauthGate {
    func authenticate(reason: String) async -> Bool { true }
}

@main
@MainActor
struct ServerContract {
    static func main() async throws {
        let address = CommandLine.arguments[1]
        guard address.hasPrefix("http://127.0.0.1:"), let owner = readLine(), let audit = readLine() else {
            throw SecretBoxAPIError.invalidURL
        }
        let suite = "Hendrix.SecretBox.contract." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let local = InMemoryRecordStore()
        let credentials = InMemoryRecordStore()
        let model = SecretBoxAppModel(
            defaults: defaults, recordStore: local, reauthGate: AllowTestDevice(), connectionStore: credentials
        )
        precondition(!model.isAuthenticated)
        await model.unlock()
        model.pastedText = "service=LocalFixture username=owner password=LocalFixture!99"
        await model.saveFromPastedText()
        let original = local.loadData()
        precondition(original != nil)
        let backup = try await model.prepareLocalBackup()
        await model.connectServer(url: address, token: audit)
        precondition(!model.serverEnabled && credentials.loadData() == nil)
        await model.connectServer(url: address, token: owner)
        precondition(model.serverEnabled && model.searchResults.isEmpty)
        precondition(model.selectedSearchRecord == nil && !model.useServerAI)
        do {
            _ = try await model.prepareLocalBackup()
            preconditionFailure("A local backup must never include the server vault")
        } catch BackupError.authentication {}
        do {
            _ = try await model.checkLocalBackup(file: backup.encryptedFile, key: backup.recoveryKey, restore: true)
            preconditionFailure("Server mode cannot restore a local backup")
        } catch BackupError.authentication {}
        precondition(!String(describing: defaults.persistentDomain(forName: suite)).contains(owner))

        // Configure and remove a synthetic provider without contacting it.
        model.providerBaseURL = "http://127.0.0.1:9797/v1"
        model.providerAPIKey = "fixture-only"
        model.providerModel = "test-server-model"
        await model.saveProviderSettings()
        precondition(model.providerConfigured && model.providerAPIKey.isEmpty && model.serverAIAvailable)
        model.providerBaseURL = ""
        await model.loadProviderSettings()
        precondition(model.providerBaseURL == "http://127.0.0.1:9797/v1" && model.serverAIModel == "test-server-model")
        model.useServerAI = true
        await model.removeServerProvider()
        precondition(!model.serverAIAvailable && !model.providerConfigured && !model.useServerAI)
        await model.loadProviderSettings()
        precondition(model.providerBaseURL.isEmpty && model.serverAIModel == nil)

        let password = "BillingOps#2026"
        let seed = "JBSWY3DPEHPK3PXP"
        model.recordPermissions = RecordPermissions(hideSecret: true, requireReauth: true, aiAccess: .metadata)
        model.pastedText = "service=Billing username=ops password=\(password) url=https://billing.example otpauth://totp/Billing:ops?secret=\(seed)"
        await model.saveFromPastedText()
        guard let saved = model.latestSavedRecord else { throw SecretBoxAPIError.invalidResponse }
        precondition(saved.password == password && saved.totp?.secret == seed)
        precondition(model.searchResults.count == 1 && model.searchResults[0].password == nil)
        precondition(model.searchResults[0].totp == nil)
        precondition(!model.searchResults[0].fields.contains(where: \.isSensitive))
        precondition(saved.effectivePermissions.hideSecret && saved.effectivePermissions.requireReauth)
        precondition(saved.effectivePermissions.aiAccess == .metadata)
        precondition(!saved.notes.contains(seed) && !saved.notes.contains(password))
        precondition(local.loadData() == original)
        model.searchQuery = password
        await model.searchPasswords()
        precondition(model.searchResults.count == 1 && model.searchResults[0].password == nil)
        precondition(model.searchResults[0].totp == nil && model.selectedSearchRecord == nil)
        await model.selectRecord(model.searchResults[0])
        precondition(model.selectedSearchRecord?.password == password)
        precondition(model.selectedSearchRecord?.totp?.secret == seed)
        model.beginEditing(model.searchResults[0])
        precondition(!model.editorPresented)
        model.beginEditing(saved)
        model.recordPassword = ""
        await model.saveRecord()
        guard let verificationOnly = model.selectedSearchRecord else { throw SecretBoxAPIError.invalidResponse }
        precondition(verificationOnly.password == nil && verificationOnly.totp?.secret == seed)
        model.beginEditing(verificationOnly)
        model.recordPassword = password
        model.recordTitle = "Updated fixture"
        model.recordTOTPRemoveRequested = true
        await model.saveRecord()
        precondition(model.selectedSearchRecord?.id == saved.id)
        precondition(model.selectedSearchRecord?.name == "Updated fixture" && model.selectedSearchRecord?.totp == nil)
        precondition(model.selectedSearchRecord?.password == password)
        let padded = " \(password) "
        guard let updated = model.selectedSearchRecord else { throw SecretBoxAPIError.invalidResponse }
        model.beginEditing(updated)
        model.recordPassword = padded
        await model.saveRecord()
        precondition(model.selectedSearchRecord?.password == padded)
        model.searchQuery = padded
        await model.searchPasswords()
        precondition(model.searchResults.map(\.id) == [saved.id])
        precondition(model.searchResults.first?.primarySecret == nil)
        model.lock()
        precondition(model.filteredResults.isEmpty && model.recordPassword.isEmpty)
        await model.unlock()
        precondition(model.serverEnabled && model.filteredResults.count == 1)
        precondition(model.filteredResults[0].primarySecret == nil)
        await model.deleteConfirmedRecord(id: saved.id)
        precondition(model.filteredResults.isEmpty)
        model.pastedText = "otpauth://totp/TotpOnly:ops?secret=\(seed)"
        await model.saveFromPastedText()
        precondition(model.latestSavedRecord?.totp?.secret == seed && model.latestSavedRecord?.password == nil)
        model.disconnectServer()
        precondition(local.loadData() == original && credentials.loadData() == nil)
        precondition(model.filteredResults.count == 1 && !model.serverEnabled)
        let count = try await model.checkLocalBackup(file: backup.encryptedFile, key: backup.recoveryKey, restore: false)
        precondition(count == 1 && local.loadData() == original)
        model.lock()
    }
}

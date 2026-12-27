import XCTest
@testable import SecretBox

@MainActor
private final class TestVaultStore: RecordStoring {
    var data: Data?
    var loadCount = 0
    var saveCount = 0
    var failReads = false
    var failWrites = false
    var dropWrite = false

    func loadData() throws -> Data? {
        loadCount += 1
        if failReads { throw VaultStorageError.invalidData }
        return data
    }

    func save(_ data: Data) throws {
        saveCount += 1
        if failWrites { throw VaultStorageError.verificationFailed }
        if !dropWrite { self.data = data }
    }

    func clear() { data = nil }
    nonisolated deinit {}
}

@MainActor
private final class DelayedDeviceGate: ReauthGate {
    private var continuation: CheckedContinuation<Bool, Never>?
    var pending: Bool { continuation != nil }

    func authenticate(reason: String) async -> Bool {
        await withCheckedContinuation { continuation = $0 }
    }

    func waitForPrompt() async -> Bool {
        let deadline = ContinuousClock.now + .seconds(3)
        while !pending && ContinuousClock.now < deadline { await Task.yield() }
        return pending
    }

    func grant() {
        continuation?.resume(returning: true)
        continuation = nil
    }

    nonisolated deinit {}
}

@MainActor
final class VaultSessionTests: XCTestCase {
    private var suite: String!
    private var defaults: UserDefaults!
    private let legacyKey = "SecretBox.localRecords"

    override func setUp() {
        super.setUp()
        suite = "Hendrix.SecretBox.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
        super.tearDown()
    }

    private func makeModel(_ store: TestVaultStore) -> SecretBoxAppModel {
        SecretBoxAppModel(defaults: defaults, recordStore: store, reauthGate: StubReauthGate(nextResult: true))
    }

    func testNoVaultOrConnectionReadsBeforeDeviceAuthentication() async {
        let vault = TestVaultStore()
        let connections = TestVaultStore()
        defaults.set(true, forKey: "SecretBox.serverEnabled")
        let gate = StubReauthGate(nextResult: false)
        let app = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1"], defaults: defaults,
            recordStore: vault, reauthGate: gate, connectionStore: connections
        )
        await app.bootstrap()
        await app.unlock()
        XCTAssertFalse(app.isAuthenticated)
        XCTAssertEqual(vault.loadCount, 0)
        XCTAssertEqual(connections.loadCount, 0)
        XCTAssertTrue(defaults.bool(forKey: "SecretBox.serverEnabled"))
        gate.nextResult = true
        await app.unlock()
        XCTAssertTrue(app.isAuthenticated)
        XCTAssertFalse(app.serverEnabled)
        XCTAssertTrue(app.connectionMessage.contains("Reconnect"))
        XCTAssertEqual(vault.loadCount, 1)
        XCTAssertEqual(connections.loadCount, 1)
    }

    func testLockInvalidatesInFlightUnlock() async {
        let store = TestVaultStore()
        let gate = DelayedDeviceGate()
        let app = SecretBoxAppModel(defaults: defaults, recordStore: store, reauthGate: gate)
        let task = Task { await app.unlock() }
        guard await gate.waitForPrompt() else { return XCTFail("Expected device authentication") }
        app.lock()
        gate.grant()
        await task.value
        XCTAssertFalse(app.isAuthenticated)
        XCTAssertFalse(app.isUnlocking)
        XCTAssertEqual(store.loadCount, 0)
    }

    func testUnreadableOrCorruptVaultIsNeverOverwritten() async {
        let store = TestVaultStore()
        store.data = Data("invalid".utf8)
        defaults.set(Data("[]".utf8), forKey: legacyKey)
        let app = makeModel(store)
        for fail in [true, false] {
            store.failReads = fail
            await app.unlock()
            XCTAssertFalse(app.isAuthenticated)
            XCTAssertNotNil(app.unlockError)
            app.recordPassword = "synthetic"
            await app.saveRecord()
            XCTAssertEqual(store.saveCount, 0)
            XCTAssertEqual(store.data, Data("invalid".utf8))
            XCTAssertNotNil(defaults.data(forKey: legacyKey))
        }
    }

    func testMigrationRequiresVerifiedWrite() async {
        let store = TestVaultStore()
        let data = Data("[]".utf8)
        defaults.set(data, forKey: legacyKey)
        let app = makeModel(store)
        store.failWrites = true
        await app.unlock()
        XCTAssertFalse(app.isAuthenticated)
        XCTAssertEqual(defaults.data(forKey: legacyKey), data)
        store.failWrites = false
        store.dropWrite = true
        await app.unlock()
        XCTAssertFalse(app.isAuthenticated)
        XCTAssertEqual(defaults.data(forKey: legacyKey), data)
        store.dropWrite = false
        await app.unlock()
        XCTAssertTrue(app.isAuthenticated)
        XCTAssertEqual(store.data, data)
        XCTAssertNil(defaults.data(forKey: legacyKey))
    }

    func testWriteFailuresKeepDraftAndLastCommittedState() async throws {
        let store = TestVaultStore()
        let app = makeModel(store)
        await app.unlock()
        app.beginCreate()
        app.pastedText = "service=example username=demo password=OnlyFixture1!"
        store.failWrites = true
        await app.saveFromPastedText()
        XCTAssertTrue(app.editorPresented)
        XCTAssertFalse(app.pastedText.isEmpty)
        XCTAssertTrue(app.localRecords.isEmpty)
        XCTAssertNil(app.latestSavedRecord)
        XCTAssertTrue(app.statusMessage.contains("Keychain"))
        store.failWrites = false
        await app.saveFromPastedText()
        let record = try XCTUnwrap(app.latestSavedRecord)
        let previous = try XCTUnwrap(store.data)
        store.failWrites = true
        XCTAssertFalse(app.setAIAccess(id: record.id, level: .metadataAndTools))
        XCTAssertEqual(app.localRecords.first?.effectivePermissions.aiAccess, AIAccessLevel.none)
        app.deleteRecord(id: record.id)
        await app.runSmartOrganizationNow()
        XCTAssertNil(app.organizationSummary)
        XCTAssertEqual(store.data, previous)
        XCTAssertEqual(app.localRecords, [record])
        XCTAssertEqual(app.selectedSearchRecord?.id, record.id)
    }

    func testLockClearsSelectionsDraftSecretsAndOwnedClipboard() async throws {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        app.recordPassword = "synthetic-key!"
        app.recordNote = "private draft"
        await app.saveRecord()
        let record = try XCTUnwrap(app.latestSavedRecord)
        await app.toggleSecretReveal(record, key: "password", label: "Password")
        app.beginEditing(record)
        app.recordTOTPInput = "JBSWY3DPEHPK3PXP"
        app.providerAPIKey = "provider fixture"
        app.searchQuery = "synthetic"
        app.settingsPresented = true
        app.copyPassword("synthetic")
        app.lock()
        XCTAssertNil(PlatformClipboard.string)
        XCTAssertFalse(app.isAuthenticated)
        XCTAssertTrue(app.localRecords.isEmpty && app.filteredResults.isEmpty)
        XCTAssertFalse(app.isSecretRevealed(record, key: "password"))
        XCTAssertNil(app.selectedSearchRecord)
        XCTAssertNil(app.latestSavedRecord)
        XCTAssertFalse(app.settingsPresented || app.editorPresented)
        XCTAssertTrue(app.recordPassword.isEmpty && app.recordNote.isEmpty && app.recordTOTPInput.isEmpty)
        XCTAssertTrue(app.providerAPIKey.isEmpty && app.pastedText.isEmpty && app.searchQuery.isEmpty)
        await app.toggleSecretReveal(record, key: "password", label: "Password")
        XCTAssertFalse(app.isSecretRevealed(record, key: "password"))
        await app.unlock()
        XCTAssertEqual(app.localRecords, [record])
        XCTAssertFalse(app.isSecretRevealed(record, key: "password"))
    }

    func testLaterCopyOfSameTextSurvivesLock() {
        let app = SecretBoxAppModel(defaults: defaults, recordStore: InMemoryRecordStore())
        app.copyPassword("test clipboard")
        #if os(macOS)
        PlatformClipboard.pasteboard.clearContents()
        PlatformClipboard.pasteboard.setString("test clipboard", forType: .string)
        #else
        PlatformClipboard.pasteboard.string = "test clipboard"
        #endif
        app.lock()
        XCTAssertEqual(PlatformClipboard.string, "test clipboard")
        PlatformClipboard.clear()
    }

    #if os(macOS)
    func testIdleDeadlineResetsOnlyForActivityBeforeTimeout() async {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        let start = ContinuousClock.now
        app.noteActivity(at: start + .seconds(299))
        XCTAssertFalse(app.lockIfIdle(at: start + .seconds(301)))
        app.noteActivity(at: start + .seconds(600))
        XCTAssertFalse(app.isAuthenticated)
    }
    #endif

    func testMissingSearchDoesNotFallBackToLatestRecord() async {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        app.pastedText = "service=demo username=demo password=Example#566"
        await app.saveFromPastedText()
        app.searchQuery = "a-query-that-does-not-exist"
        await app.searchPasswords()
        XCTAssertNil(app.selectedSearchRecord)
        XCTAssertTrue(app.filteredResults.isEmpty)
        app.searchQuery = ""
        await app.searchPasswords()
        XCTAssertEqual(app.filteredResults.count, 1)
    }

    func testMultipleOrMalformedAuthenticatorURIsStayInDraft() async {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        let valid = "otpauth://totp/Account?secret=JBSWY3DPEHPK3PXP"
        for text in ["otpauth://broken", valid + " " + valid] {
            app.pastedText = text
            XCTAssertNil(app.pastedSecretPreview)
            await app.saveFromPastedText()
            XCTAssertTrue(app.localRecords.isEmpty)
            XCTAssertEqual(app.pastedText, text)
        }
    }

    func testServerCredentialsRequireASingleSafeOrigin() throws {
        let token = String(repeating: "A", count: 40)
        let connection = try ServerConnection(url: "http://127.0.0.1:8000/", token: token)
        XCTAssertEqual(connection.origin, "http://127.0.0.1:8000")
        XCTAssertNoThrow(try ServerConnection(url: "https://vault.example", token: token))
        XCTAssertNoThrow(try ServerConnection(url: "http://[::1]:8000", token: token))
        for url in ["http://192.0.2.1", "http://localhost.example", "file:///tmp/vault", "https://u:p@vault.example",
                    "https://vault.example/api", "https://vault.example?token=1", "https://vault.example/#other",
                    "http://127.0.0.1:70000", "http://localhost%2f.example"] {
            XCTAssertThrowsError(try ServerConnection(url: url, token: token))
        }
        for invalid in ["short", token + "\nINJECT", token + " other"] {
            XCTAssertThrowsError(try ServerConnection(url: "https://vault.example", token: invalid))
        }
        let data = Data(#"{"origin":"http://vault.example","token":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}"#.utf8)
        XCTAssertThrowsError(try JSONDecoder().decode(ServerConnection.self, from: data))
    }

    func testReferenceNeverUsesHiddenOrDuplicatedValues() {
        let fields = [
            VaultField(key: "host", label: "Host", value: "hidden.example", valueType: "text", hidden: true, order: 1),
            VaultField(key: "username", label: "User", value: "secret%23value", valueType: "text", hidden: false, order: 2),
            VaultField(key: "url", label: "URL", value: "https://user:pass@safe.example/trace?secret=other",
                       valueType: "url", hidden: false, order: 3),
        ]
        let record = VaultRecord(
            id: "probe", itemType: "login", name: "Demo hidden.example", notes: "See hidden.example or secret%23value", tags: [],
            fields: fields, primarySecret: "secret#value",
            permissions: RecordPermissions(requireReauth: true, aiAccess: .metadataAndTools)
        )
        let reference = record.aiAgentReference
        for leaked in ["hidden.example", "secret%23value", "pass@", "trace", "other", "copy_password"] {
            XCTAssertFalse(reference.contains(leaked))
        }
        XCTAssertNil(record.visibleValue(for: ["host"]))
        XCTAssertEqual(record.notesForDisplay, "See [REDACTED] or [REDACTED]")
    }

    func testOrganizationSkipsReadOnlyAndConcealedFields() async throws {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        app.selectType("redis")
        app.recordTitle = "Read only fixture"
        app.recordPassword = "DoNotRewrite"
        app.recordPermissions.readOnly = true
        await app.saveRecord()
        let locked = try XCTUnwrap(app.latestSavedRecord)
        app.selectType("custom")
        app.recordTitle = "Custom fixture"
        app.recordPassword = "LookupExact!17"
        app.concealField("field_1")
        app.updateField("field_1", value: "hidden.host.example")
        await app.saveRecord(manualTemplate: "custom")
        let other = try XCTUnwrap(app.latestSavedRecord)
        XCTAssertFalse(other.notes.contains("hidden.host.example"))
        XCTAssertTrue(other.fields.contains { $0.key == "field_1" && $0.hidden })
        await app.runSmartOrganizationNow()
        XCTAssertEqual(app.localRecords.first { $0.id == locked.id }, locked)
        XCTAssertEqual(app.organizationSummary?.processedRecords, 1)
        XCTAssertFalse(app.clusterBrowserSummaries.flatMap(\.highlights).joined().contains("hidden.host.example"))
        XCTAssertTrue(app.quickAccessResults(for: "hidden.host").isEmpty)
        XCTAssertEqual(app.quickAccessResults(for: "LookupExact!17").map(\.id), [other.id])
        XCTAssertTrue(app.quickAccessResults(for: "lookupexact").isEmpty)
    }

    func testPasswordLookupPreservesSpacesAndUnicodeBytesBeforeNormalizingMetadata() async throws {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        let examples = [" demo-lookup ", "demo-lookup", "caf\u{E9}-probe", "cafe\u{301}-probe", "  "]
        var ids: [String] = []
        for (index, password) in examples.enumerated() {
            app.beginCreate()
            app.recordTitle = "Fixture \(index)"
            app.recordPassword = password
            await app.saveRecord()
            ids.append(try XCTUnwrap(app.latestSavedRecord?.id))
        }
        XCTAssertEqual(Set(ids).count, examples.count)
        for (query, id) in zip(examples, ids) {
            app.searchQuery = query
            await app.searchPasswords()
            XCTAssertEqual(app.searchResults.map(\.id), [id])
            XCTAssertEqual(app.quickAccessResults(for: query).map(\.id), [id])
        }
        app.searchQuery = "  fixture 2  "
        await app.searchPasswords()
        XCTAssertEqual(app.searchResults.map(\.id), [ids[2]])
    }

    func testCredentialsInManualMetadataAreRejectedWithoutLosingDraft() async {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        app.selectType("account")
        app.recordPassword = "Fixture"
        app.updateField("url", value: "https://user:should-not-be-stored@example.test")
        await app.saveRecord()
        XCTAssertTrue(app.localRecords.isEmpty)
        XCTAssertEqual(app.recordPassword, "Fixture")
        app.updateField("url", value: "https://example.test")
        app.recordNote = "otpauth://totp/Demo?secret=JBSWY3DPEHPK3PXP"
        await app.saveRecord()
        XCTAssertTrue(app.localRecords.isEmpty)
        XCTAssertFalse(app.recordNote.isEmpty)
    }

    func testCaptureNeedsASecretAndCannotReuseAnEditSession() async throws {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        app.beginCreate()
        app.pastedText = "team contact list: ops, dev, pm with no credentials inside"
        XCTAssertFalse(app.canSavePastedCapture)
        await app.saveFromPastedText()
        XCTAssertTrue(app.localRecords.isEmpty)
        XCTAssertTrue(app.editorPresented)
        XCTAssertFalse(app.pastedText.isEmpty)

        app.pastedText = "service=demo username=ops password=DemoOnly#24"
        await app.saveFromPastedText()
        let saved = try XCTUnwrap(app.latestSavedRecord)
        app.beginEditing(saved)
        app.recordPermissions.aiAccess = .metadataAndTools
        app.pastedText = "service=other password=DemoOnly#25"
        await app.saveFromPastedText()
        XCTAssertEqual(app.localRecords, [saved])
        XCTAssertEqual(app.editingRecordID, saved.id)
    }

    func testClearedDetailCanBeRetypedAndConcealedUsernameStaysHidden() async throws {
        let app = makeModel(TestVaultStore())
        await app.unlock()
        app.selectType("account")
        app.recordPassword = "TestCredential#01"
        app.updateField("url", value: "https://service.example")
        app.updateField("username", value: "synthetic_user")
        app.concealField("username")
        await app.saveRecord(manualTemplate: "account")
        let record = try XCTUnwrap(app.latestSavedRecord)
        app.beginEditing(record)
        XCTAssertTrue(app.isFieldHidden("username"))
        XCTAssertTrue(app.recordUsername.isEmpty)
        app.updateField("url", value: "")
        XCTAssertTrue(app.editingFieldGroups.flatMap(\.keys).contains("url"))
        app.updateField("url", value: "https://updated.example")
        await app.saveRecord()
        let updated = try XCTUnwrap(app.latestSavedRecord)
        XCTAssertEqual(updated.fieldMap["url"], "https://updated.example")
        XCTAssertEqual(updated.fieldMap["username"], "synthetic_user")
        XCTAssertNil(updated.username)
        XCTAssertFalse(updated.aiAgentReference.contains("synthetic_user"))
    }

    func testDeletionHonorsDeviceVerification() async throws {
        let gate = StubReauthGate(nextResult: true)
        let app = SecretBoxAppModel(defaults: defaults, recordStore: TestVaultStore(), reauthGate: gate)
        await app.unlock()
        app.recordPassword = "DisposalFixture"
        app.recordPermissions.requireReauth = true
        await app.saveRecord()
        let record = try XCTUnwrap(app.latestSavedRecord)
        gate.nextResult = false
        await app.deleteConfirmedRecord(id: record.id)
        XCTAssertEqual(app.localRecords, [record])
        gate.nextResult = true
        await app.deleteConfirmedRecord(id: record.id)
        XCTAssertTrue(app.localRecords.isEmpty)
    }

    private func backupRecord() -> VaultRecord {
        VaultRecord(
            id: UUID().uuidString, itemType: "login", name: "Archive fixture", notes: "Synthetic note", tags: ["fixture"],
            fields: [VaultField(key: "token", label: "Secondary", value: UUID().uuidString,
                                valueType: "text", hidden: true, order: 1)],
            primarySecret: UUID().uuidString, aiReadable: true,
            totp: TOTPSecret(secret: "JBSWY3DPEHPK3PXP", issuer: "Example", digits: 8, period: 45, algorithm: .sha256),
            permissions: RecordPermissions(readOnly: true, hideSecret: true, requireReauth: true, aiAccess: .metadataAndTools,
                                           subjects: [PermissionSubject(id: "former", kind: "agent", access: .metadata)])
        )
    }

    func testPasswordRotationPreservesCustomMetadataAndDropsTheDraftOnLock() async throws {
        let store = TestVaultStore()
        var record = backupRecord()
        record.permissions = RecordPermissions()
        record.fields.append(VaultField(key: "line", label: "Second factor hint", value: "  ",
                                       valueType: "text", hidden: true, section: "My fields", order: 8))
        record.notes = ""
        store.data = try JSONEncoder().encode([record])
        let app = makeModel(store)
        await app.unlock()
        app.beginEditing(record)
        app.recordPassword = UUID().uuidString
        await app.saveRecord()
        let updated = try XCTUnwrap(app.latestSavedRecord)
        XCTAssertTrue(updated.fields == record.fields)
        XCTAssertTrue(updated.tags.contains("fixture"))
        XCTAssertTrue(updated.notes.isEmpty)
        app.beginEditing(updated)
        app.updateField("line", value: "")
        await app.saveRecord()
        XCTAssertTrue(app.latestSavedRecord?.fields == [record.fields[0]])
        app.beginEditing(updated)
        app.lock()
        XCTAssertNil(app.editingRecordID)
        XCTAssertTrue(app.recordFields.values.allSatisfy(\.isEmpty))
        await app.unlock()
        app.beginCreate()
        app.recordPassword = UUID().uuidString
        await app.saveRecord()
        XCTAssertFalse(try XCTUnwrap(app.latestSavedRecord).tags.contains("fixture"))
    }

    func testClearingPasswordRequiresRetainedVerificationAndNeverReusesAnOldEdit() async throws {
        let store = TestVaultStore()
        var record = backupRecord()
        record.permissions = RecordPermissions()
        store.data = try JSONEncoder().encode([record])
        let app = makeModel(store)
        await app.unlock()
        app.beginEditing(record)
        XCTAssertFalse(app.willRemovePassword)
        app.recordPassword = ""
        XCTAssertTrue(app.willRemovePassword)
        app.recordTOTPRemoveRequested = true
        XCTAssertFalse(app.willRemovePassword)
        await app.saveRecord()
        XCTAssertTrue(app.editorPresented)
        XCTAssertEqual(store.saveCount, 0)
        app.recordTOTPRemoveRequested = false
        await app.saveRecord()
        XCTAssertNil(app.latestSavedRecord?.primarySecret)
        XCTAssertTrue(app.latestSavedRecord?.totp == record.totp)
        app.beginCreate()
        XCTAssertFalse(app.willRemovePassword)
    }

    func testEncryptedBackupRoundTripAcrossEmptyStoresResetsOnlyExternalGrants() async throws {
        let records = [backupRecord(), backupRecord()]
        let source = TestVaultStore()
        source.data = try JSONEncoder().encode(records)
        let original = makeModel(source)
        await original.unlock()
        let backup = try await original.prepareLocalBackup()
        let another = try await original.prepareLocalBackup()
        XCTAssertTrue(backup.recoveryKey != another.recoveryKey)
        XCTAssertTrue(backup.encryptedFile != another.encryptedFile)
        let text = String(decoding: backup.encryptedFile, as: UTF8.self)
        for value in [backup.recoveryKey, records[0].name, records[0].primarySecret!,
                      records[0].fields[0].value, records[0].totp!.secret, records[0].notes] {
            XCTAssertFalse(text.contains(value))
        }

        let path = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString + ".json")
        defer { try? FileManager.default.removeItem(at: path) }
        try backup.encryptedFile.write(to: path, options: .withoutOverwriting)
        let file = try await LocalVaultBackup.read(path)
        let count = try await original.checkLocalBackup(file: file, key: backup.recoveryKey, restore: false)
        XCTAssertEqual(count, 2)
        XCTAssertEqual(source.saveCount, 0)
        XCTAssertTrue(original.localRecords == records)

        let destination = TestVaultStore()
        let restored = makeModel(destination)
        await restored.unlock()
        let restoredCount = try await restored.checkLocalBackup(file: file, key: backup.recoveryKey + "\n", restore: true)
        XCTAssertEqual(restoredCount, 2)
        XCTAssertEqual(destination.saveCount, 1)
        XCTAssertEqual(restored.searchResults.count, 2)
        restored.lock()
        await restored.unlock()
        var expected = records
        for index in expected.indices {
            expected[index].aiReadable = false
            expected[index].permissions?.aiAccess = AIAccessLevel.none
            expected[index].permissions?.subjects = nil
        }
        XCTAssertTrue(restored.localRecords == expected)
    }

    func testBackupRejectsWrongKeyCorruptionNewerVersionAndInvalidRecords() throws {
        let record = backupRecord()
        let backup = try LocalVaultBackup(records: [record])
        let other = try LocalVaultBackup(records: [record])
        XCTAssertThrowsError(try LocalVaultBackup.open(backup.encryptedFile, recoveryKey: other.recoveryKey))
        XCTAssertThrowsError(try LocalVaultBackup.open(backup.encryptedFile, recoveryKey: "bad-key"))
        XCTAssertThrowsError(try LocalVaultBackup.open(backup.encryptedFile.dropLast(), recoveryKey: backup.recoveryKey))
        var envelope = try XCTUnwrap(JSONSerialization.jsonObject(with: backup.encryptedFile) as? [String: String])
        var sealed = try XCTUnwrap(Data(base64Encoded: envelope["sealed"] ?? ""))
        sealed[sealed.count - 1] ^= 1
        envelope["sealed"] = sealed.base64EncodedString()
        let corrupted = try JSONSerialization.data(withJSONObject: envelope)
        XCTAssertThrowsError(try LocalVaultBackup.open(corrupted, recoveryKey: backup.recoveryKey))
        envelope["format"] = "SecretBox.local.v2"
        let newer = try JSONSerialization.data(withJSONObject: envelope)
        XCTAssertThrowsError(try LocalVaultBackup.open(newer, recoveryKey: backup.recoveryKey)) {
            XCTAssertEqual($0 as? BackupError, .unsupported)
        }
        XCTAssertThrowsError(try LocalVaultBackup(records: []))
        XCTAssertThrowsError(try LocalVaultBackup(records: [record, record]))
        var bad = record
        bad.totp?.period = 0
        XCTAssertThrowsError(try LocalVaultBackup(records: [bad]))
    }

    func testBackupRequiresFreshAuthenticationAndDoesNotReplaceExistingRecords() async throws {
        let backup = try LocalVaultBackup(records: [backupRecord()])
        let target = TestVaultStore()
        let gate = StubReauthGate(nextResult: true)
        let app = SecretBoxAppModel(defaults: defaults, recordStore: target, reauthGate: gate)
        await app.unlock()
        gate.nextResult = false
        do {
            _ = try await app.prepareLocalBackup()
            XCTFail("Must authenticate before reading the vault")
        } catch BackupError.authentication {}
        do {
            _ = try await app.checkLocalBackup(file: backup.encryptedFile, key: backup.recoveryKey, restore: true)
            XCTFail("Must authenticate before restore")
        } catch BackupError.authentication {}
        XCTAssertEqual(gate.challengeCount, 3)
        gate.nextResult = true
        let unrelated = try JSONEncoder().encode([backupRecord()])
        target.data = unrelated
        do {
            _ = try await app.checkLocalBackup(file: backup.encryptedFile, key: backup.recoveryKey, restore: true)
            XCTFail("A separate writer populated the vault after it was opened")
        } catch BackupError.notEmpty {}
        XCTAssertEqual(target.saveCount, 0)
        XCTAssertTrue(target.data == unrelated)
    }

    func testLockDuringBackupAuthorizationDoesNotExposeOrRestoreRecords() async throws {
        let gate = DelayedDeviceGate()
        let target = InMemoryRecordStore(data: try JSONEncoder().encode([backupRecord()]))
        let app = SecretBoxAppModel(defaults: defaults, recordStore: target, reauthGate: gate)
        let attempt = Task { try await app.prepareLocalBackup() }
        guard await gate.waitForPrompt() else { return XCTFail("Expected device authentication") }
        app.lock()
        gate.grant()
        do {
            _ = try await attempt.value
            XCTFail("Late authentication result must be discarded")
        } catch BackupError.authentication {}
        XCTAssertTrue(app.localRecords.isEmpty)
        XCTAssertFalse(app.isWorking)
    }

    func testRestoreOnlyPublishesAConfirmedKeychainWrite() async throws {
        let backup = try LocalVaultBackup(records: [backupRecord()])
        let target = TestVaultStore()
        let app = makeModel(target)
        await app.unlock()
        for dropped in [false, true] {
            target.failWrites = !dropped
            target.dropWrite = dropped
            do {
                _ = try await app.checkLocalBackup(file: backup.encryptedFile, key: backup.recoveryKey, restore: true)
                XCTFail("An unconfirmed write cannot be reported as success")
            } catch let error as BackupError {
                XCTAssertEqual(error, dropped ? .unverified : .write)
            }
            XCTAssertTrue(app.localRecords.isEmpty)
            XCTAssertNil(target.data)
        }
        XCTAssertFalse(app.isAuthenticated)
    }

    func testGeneratedPasswordsMeetCommonSiteRequirements() {
        for _ in 0..<32 {
            let value = PasswordGenerator.generate()
            XCTAssertEqual(value.count, 24)
            XCTAssertTrue(value.contains(where: \.isUppercase))
            XCTAssertTrue(value.contains(where: \.isLowercase))
            XCTAssertTrue(value.contains(where: \.isNumber))
            XCTAssertTrue(value.contains { !$0.isLetter && !$0.isNumber })
        }
    }
}

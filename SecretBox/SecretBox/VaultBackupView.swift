import SwiftUI
import UniformTypeIdentifiers

/// File previews and system share sheets receive ciphertext only.
private nonisolated struct EncryptedVaultDocument: FileDocument {
    static var readableContentTypes: [UTType] { [.json] }
    let data: Data

    init(data: Data) { self.data = data }

    init(configuration: ReadConfiguration) throws {
        guard let data = configuration.file.regularFileContents else { throw BackupError.read }
        self.data = data
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: data)
    }
}

struct VaultBackupView: View {
    @ObservedObject var model: SecretBoxAppModel

    private enum Request: Equatable {
        case create
        case load(URL)
        case verify
        case restore
    }

    @State private var request: Request?
    @State private var backup: LocalVaultBackup?
    @State private var importedFile: Data?
    @State private var recoveryKey = ""
    @State private var showKey = false
    @State private var exporting = false
    @State private var importing = false
    @State private var message = ""

    var body: some View {
        Form {
            if !message.isEmpty {
                Section { Text(message).accessibilityIdentifier("backup.message") }
            }
            if let backup {
                exportSection(backup)
            } else if importedFile != nil {
                importSection
            } else {
                startSection
            }
            if request != nil { ProgressView() }
        }
        .formStyle(.grouped)
        .scrollDismissesKeyboard(.immediately)
        .navigationTitle("Local backups")
        .disabled(model.isWorking || request != nil)
        .task(id: request) { if let request { await perform(request) } }
        .fileExporter(
            isPresented: $exporting, document: backup.map { EncryptedVaultDocument(data: $0.encryptedFile) },
            contentType: .json, defaultFilename: "SecretBox-\(Date.now.formatted(.iso8601.year().month().day()))"
        ) { result in
            switch result {
            case .success:
                reset()
                message = "Backup saved. Check the file and its recovery key before relying on them."
            case .failure:
                message = "Couldn’t save the backup. Choose another location."
            }
        }
        .fileImporter(isPresented: $importing, allowedContentTypes: [.json]) { result in
            switch result {
            case .success(let url): request = .load(url)
            case .failure: message = BackupError.read.localizedDescription
            }
        }
        .onChange(of: model.isAuthenticated) { _, unlocked in if !unlocked { reset() } }
        .onDisappear { reset() }
    }

    private var startSection: some View {
        Section {
            Button("Create encrypted backup", systemImage: "lock.doc") { request = .create }
                .disabled(model.localRecords.isEmpty)
                .accessibilityIdentifier("backup.create")
            Button("Open backup file", systemImage: "folder") { importing = true }
                .accessibilityIdentifier("backup.open")
        } header: {
            Text("\(model.localRecords.count) items on this device")
        } footer: {
            Text("Backups include local passwords, hidden fields and verification keys. Server connections are excluded. Check a backup anytime. Restore requires an empty local vault.")
        }
    }

    private func exportSection(_ backup: LocalVaultBackup) -> some View {
        Section {
            Text("Store the recovery key separately before saving the file. Anyone with both can read the vault. This key cannot be recovered after leaving this page.")
            if showKey {
                Text(backup.recoveryKey)
                    .font(.body.monospaced())
                    .privacySensitive()
                    .fixedSize(horizontal: false, vertical: true)
            }
            Button(showKey ? "Hide recovery key" : "Show recovery key",
                   systemImage: showKey ? "eye.slash" : "eye") { showKey.toggle() }
            Button("Copy recovery key", systemImage: "doc.on.doc") {
                guard model.isAuthenticated, !model.serverEnabled else { return }
                message = PlatformClipboard.copySecret(backup.recoveryKey)
                    ? "Recovery key copied for up to 30 seconds. Locking clears the copy."
                    : "Couldn’t copy. Show the recovery key to record it privately."
            }
            Button("Save encrypted backup", systemImage: "square.and.arrow.up") {
                showKey = false
                exporting = true
            }
            .accessibilityIdentifier("backup.save")
            Button("Cancel", role: .cancel) { reset() }
        } header: {
            Text("Recovery key for this file")
        }
    }

    private var importSection: some View {
        Section {
            SecureField("Recovery key", text: $recoveryKey)
                .autocorrectionDisabled()
                #if os(iOS)
                .textInputAutocapitalization(.never)
                #endif
                .accessibilityIdentifier("backup.key")
            Button("Verify without restoring", systemImage: "checkmark.shield") { request = .verify }
                .disabled(recoveryKey.isEmpty)
            if model.localRecords.isEmpty {
                Button("Restore to this device", systemImage: "arrow.down.doc") { request = .restore }
                    .disabled(recoveryKey.isEmpty)
                    .accessibilityIdentifier("backup.restore")
            }
            Button("Cancel", role: .cancel) { reset() }
        } header: {
            Text("Selected backup")
        } footer: {
            Text("Verify checks the file and key without changing your items. Restored records retain their protections. AI access starts off for every restored item.")
        }
    }

    private func perform(_ action: Request) async {
        defer { request = nil }
        message = ""
        do {
            switch action {
            case .create:
                backup = try await model.prepareLocalBackup()
            case .load(let url):
                let data = try await LocalVaultBackup.read(url)
                guard !Task.isCancelled, model.isAuthenticated, !model.serverEnabled else { return }
                importedFile = data
            case .verify, .restore:
                guard let importedFile else { return }
                PlatformKeyboard.resignActiveResponder()
                let restore = action == .restore
                let count = try await model.checkLocalBackup(file: importedFile, key: recoveryKey, restore: restore)
                reset()
                message = restore ? "Restored \(count) items. AI access is off." : "Verified \(count) items. Your vault is unchanged."
            }
        } catch {
            recoveryKey = ""
            message = (error as? BackupError)?.localizedDescription ?? "Couldn’t open the vault or file. Check access and try again."
        }
    }

    private func reset() {
        request = nil
        backup = nil
        importedFile = nil
        recoveryKey = ""
        showKey = false
        message = ""
    }
}

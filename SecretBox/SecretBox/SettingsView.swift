import SwiftUI

struct SettingsView: View {
    @ObservedObject var model: SecretBoxAppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Form {
                Section("Active vault") {
                    Label(model.activeVaultName, systemImage: model.serverEnabled ? "server.rack" : "lock.shield")
                        .textSelection(.enabled)
                    if !model.serverEnabled {
                        NavigationLink {
                            VaultBackupView(model: model)
                        } label: {
                            Label("Local backups", systemImage: "externaldrive.badge.timemachine")
                        }
                        .accessibilityIdentifier("settings.backups")
                    }
                    Button("Lock now", systemImage: "lock") { model.lock() }
                }
                ServerConnectionSettings(model: model)
                if model.serverEnabled {
                    ProviderSettings(model: model)
                } else {
                    Section("Local organization") {
                        Stepper(value: $model.organizationIntervalDays, in: 1...30, step: 1) {
                            Text("Review \(model.reviewFrequency)")
                        }
                        Text(model.organizationSummaryText)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        Button("Organize now") { Task { await model.runSmartOrganizationNow() } }
                            .disabled(model.isWorking)
                            .accessibilityIdentifier("settings.organizeNow")
                    }
                }
            }
            .formStyle(.grouped)
            .scrollDismissesKeyboard(.immediately)
            .navigationTitle("Settings")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Close") { dismiss() }
                }
            }
        }
        #if os(macOS)
        .frame(width: 540, height: 620)
        #endif
        .onDisappear { model.providerAPIKey = "" }
    }
}

private struct ServerConnectionSettings: View {
    @ObservedObject var model: SecretBoxAppModel
    @State private var address = ""
    @State private var token = ""

    var body: some View {
        Section {
            if model.serverEnabled {
                if let dashboard = URL(string: model.serverURL + "/dashboard") {
                    Link("Open server dashboard", destination: dashboard)
                }
                Button("Disconnect and use local vault") { model.disconnectServer() }
                    .disabled(model.isWorking)
            }
            TextField("Server URL", text: $address, prompt: Text("http://127.0.0.1:8000"))
                #if os(iOS)
                .keyboardType(.URL)
                .textInputAutocapitalization(.never)
                #endif
                .autocorrectionDisabled()
                .accessibilityIdentifier("settings.serverURL")
                .onChange(of: address) { _, _ in token = "" }
            SecureField("Owner token", text: $token)
                .accessibilityIdentifier("settings.ownerToken")
            Button(model.serverEnabled ? "Reconnect" : "Connect to server") {
                let destination = address
                let credential = token
                token = ""
                Task { await model.connectServer(url: destination, token: credential) }
            }
            .disabled(model.isWorking || address.isEmpty || token.isEmpty)
            .accessibilityIdentifier("settings.connect")
            if !model.connectionMessage.isEmpty {
                Text(model.connectionMessage)
                    .font(.callout)
                    .accessibilityIdentifier("settings.connectionMessage")
            }
        } header: {
            Text("Optional server")
        } footer: {
            Text("Use a server you trust. It receives and can read the records you save there. Your local items stay on this device. Connecting switches vaults and stores the verified token in Keychain. Get it with ./scripts/secretbox token on the server.")
        }
        .onAppear { address = model.serverURL }
        .onDisappear { token = "" }
    }
}

private struct ProviderSettings: View {
    @ObservedObject var model: SecretBoxAppModel
    @State private var confirmRemoval = false

    var body: some View {
        Section {
            Toggle("Allow AI on this server", isOn: $model.useServerAI)
                .disabled(!model.serverAIAvailable)
            Text(model.serverAIAvailable
                 ? "Only permitted record metadata and eligible search queries may reach the provider."
                 : "No provider available. Metadata can be organized locally without one.")
                .font(.caption)
                .foregroundStyle(.secondary)
            DisclosureGroup("Server provider settings") {
                TextField("Base URL", text: $model.providerBaseURL)
                SecureField("New API key", text: $model.providerAPIKey)
                TextField("Model", text: $model.providerModel)
                Button("Save provider") { Task { await model.saveProviderSettings() } }
                    .disabled(model.isWorking || model.providerAPIKey.isEmpty)
                Button("Reload") { Task { await model.loadProviderSettings() } }
                    .disabled(model.isWorking)
                if model.providerConfigured {
                    Button("Remove provider", role: .destructive) { confirmRemoval = true }
                        .disabled(model.isWorking)
                        .confirmationDialog("Remove this provider for the whole server?",
                                            isPresented: $confirmRemoval, titleVisibility: .visible) {
                            Button("Remove provider", role: .destructive) {
                                Task { await model.removeServerProvider() }
                            }
                            Button("Cancel", role: .cancel) {}
                        } message: {
                            Text("New AI requests will stop. Revoke the key at the provider separately.")
                        }
                }
            }
        } header: {
            Text("AI provider")
        } footer: {
            Text("Provider changes apply to the whole server. The AI switch controls requests from this device. Saving new settings turns the switch off.")
        }
        .autocorrectionDisabled()
        #if os(iOS)
        .textInputAutocapitalization(.never)
        #endif
    }
}

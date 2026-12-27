import SwiftUI

struct ContentView: View {
    @ObservedObject var model: SecretBoxAppModel

    // Test-only layout hook, compiled out of release builds like every other
    // SECRETBOX_UI_TEST* switch.
    private var showsMenuBarTestPanel: Bool {
        #if DEBUG
        let environment = ProcessInfo.processInfo.environment
        return SecretBoxApp.isTestHost && environment["SECRETBOX_UI_TEST_MENU_BAR"] == "1"
        #else
        return false
        #endif
    }

    var body: some View {
        Group {
            if model.isAuthenticated {
                Group {
                    if showsMenuBarTestPanel {
                        HStack(spacing: 0) {
                            RecordVaultView(model: model, compact: true)
                                .frame(width: 318)
                                .padding(16)

                            Divider()

                            SearchVaultView(model: model)
                        }
                    } else {
                        SearchVaultView(model: model)
                    }
                }
                    #if os(macOS)
                    .toolbar {
                        ToolbarItem(placement: .automatic) {
                            Button {
                                Task { await model.runSmartOrganizationNow() }
                            } label: {
                                Label("Organize locally", systemImage: "wand.and.stars")
                            }
                            .disabled(model.serverEnabled)
                            .accessibilityIdentifier("toolbar.organize")
                        }
                        ToolbarItem {
                            Button("Lock vault", systemImage: "lock") { model.lock() }
                                .accessibilityIdentifier("toolbar.lock")
                        }
                        ToolbarItem(placement: .primaryAction) {
                            Button {
                                model.settingsPresented = true
                            } label: {
                                Label("Settings", systemImage: "slider.horizontal.3")
                            }
                            .accessibilityIdentifier("toolbar.settings")
                        }
                    }
                    #endif
                    .sheet(isPresented: $model.settingsPresented) {
                        SettingsView(model: model).vaultPrivacy()
                    }
                    .sheet(isPresented: $model.editorPresented, onDismiss: model.discardDraft) {
                        VaultItemEditorView(model: model).vaultPrivacy()
                    }
            } else {
                LoginView(model: model)
            }
        }
        .vaultPrivacy()
        #if DEBUG
        .task {
            if SecretBoxApp.isTestHost { await model.bootstrap() }
        }
        #endif
    }
}

extension View {
    /// Keep record data out of iOS's app switcher snapshot, including sheets.
    @ViewBuilder
    func vaultPrivacy() -> some View {
        #if os(iOS)
        modifier(VaultPrivacy())
        #else
        self
        #endif
    }
}

#if os(iOS)
private struct VaultPrivacy: ViewModifier {
    @Environment(\.scenePhase) private var phase

    func body(content: Content) -> some View {
        content
            .privacySensitive()
            .accessibilityHidden(phase != .active)
            .overlay {
                if phase != .active {
                    ZStack {
                        Color(uiColor: .systemBackground).ignoresSafeArea()
                        Label("SecretBox", systemImage: "lock.shield.fill").font(.title)
                    }
                }
            }
    }
}
#endif

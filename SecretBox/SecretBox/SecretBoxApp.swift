import SwiftUI

@main
struct SecretBoxApp: App {
    static var isTestHost: Bool {
        #if DEBUG
        let environment = ProcessInfo.processInfo.environment
        return environment["XCTestConfigurationFilePath"] != nil
            || environment["SECRETBOX_UI_TEST"] == "1"
        #else
        return false
        #endif
    }

    private static func makeModel() -> SecretBoxAppModel {
        #if DEBUG
        if isTestHost {
            guard let defaults = UserDefaults(suiteName: "Hendrix.SecretBox.uitests") else {
                preconditionFailure("A private preferences suite is required for test launches.")
            }
            return SecretBoxAppModel(
                defaults: defaults, recordStore: InMemoryRecordStore(), reauthGate: StubReauthGate(nextResult: true)
            )
        }
        #endif
        let model = SecretBoxAppModel()
        #if os(macOS)
        model.monitorDevice()
        #endif
        return model
    }

    @StateObject private var model = makeModel()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        #if os(macOS)
        Window("SecretBox", id: "main") {
            ContentView(model: model)
        }
        .defaultSize(width: 1200, height: 780)
        .commands {
            CommandGroup(after: .appSettings) {
                Button("Lock SecretBox") { model.lock() }
                    .keyboardShortcut("l", modifiers: [.command, .control])
                    .disabled(!model.isAuthenticated)
            }
        }
        MenuBarExtra("SecretBox", systemImage: "key.fill") {
            if !Self.isTestHost {
                MenuBarVault(model: model)
            }
        }
        .menuBarExtraStyle(.window)
        #else
        WindowGroup {
            ContentView(model: model)
        }
        .onChange(of: phase) { _, phase in
            if phase == .background { model.lock() }
        }
        #endif
    }
}

#if os(macOS)
private struct MenuBarVault: View {
    @ObservedObject var model: SecretBoxAppModel
    @Environment(\.openWindow) private var openWindow

    private var panelTitle: String {
        guard model.isAuthenticated else { return "SecretBox is locked" }
        return model.editorPresented ? "Editing in the main window" : model.activeVaultName
    }

    var body: some View {
        if model.isAuthenticated && !model.serverEnabled && !model.editorPresented {
            RecordVaultView(model: model, compact: true)
        } else {
            VStack(spacing: 12) {
                Label(panelTitle,
                      systemImage: model.isAuthenticated ? "key.fill" : "lock.fill")
                    .font(.headline)
                    .lineLimit(2)
                Button("Open SecretBox") {
                    openWindow(id: "main")
                    NSApp.activate()
                }
                .buttonStyle(.borderedProminent)
            }
            .padding()
            .frame(width: 300)
        }
        if model.isAuthenticated {
            Button("Lock now", systemImage: "lock") { model.lock() }
                .padding(.bottom, 10)
        }
    }
}
#endif

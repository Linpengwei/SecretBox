import SwiftUI

struct LoginView: View {
    @ObservedObject var model: SecretBoxAppModel
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        ViewThatFits(in: .vertical) {
            unlockCard
            ScrollView { unlockCard }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(AppTheme.surfaceBackground(scheme))
        #if os(macOS)
        .frame(minWidth: 380, minHeight: 420)
        #endif
    }

    private var unlockCard: some View {
        VStack(spacing: 20) {
            Image(systemName: "lock.shield.fill")
                .font(.system(size: 52))
                .symbolRenderingMode(.hierarchical)
                .foregroundStyle(Color.accentColor)
                .accessibilityHidden(true)
            VStack(spacing: 8) {
                Text("SecretBox is locked")
                    .font(.title.bold())
                    .accessibilityAddTraits(.isHeader)
                Text("Verify your identity on this device to open your vault.")
                    .foregroundStyle(.secondary)
            }
            if let error = model.unlockError {
                Label(error, systemImage: "exclamationmark.triangle")
                    .font(.callout)
                    .accessibilityIdentifier("lock.error")
            }
            Button {
                Task { await model.unlock() }
            } label: {
                Label(model.isUnlocking ? "Verifying…" : "Unlock vault", systemImage: "lock.open")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
            }
            .controlSize(.large)
            .buttonStyle(.borderedProminent)
            .keyboardShortcut(.defaultAction)
            .disabled(model.isUnlocking)
            .accessibilityIdentifier("lock.unlock")
        }
        .multilineTextAlignment(.center)
        .padding(28)
        .frame(maxWidth: 370)
        .background(AppTheme.cardBackground(scheme), in: .rect(cornerRadius: 24))
        .overlay { RoundedRectangle(cornerRadius: 24).stroke(AppTheme.border(scheme)) }
        .padding(16)
    }
}

#if DEBUG
#Preview {
    LoginView(model: SecretBoxAppModel())
}
#endif

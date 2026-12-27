import Foundation
import LocalAuthentication

#if canImport(AppKit)
import AppKit
#elseif canImport(UIKit)
import UIKit
#endif

/// Drops whatever field/text view currently holds the keyboard. Programmatic
/// sheet dismissal on iOS can silently lose the race against an attached
/// keyboard, so the editor closes its inputs before flipping the presented
/// binding.
@MainActor
enum PlatformKeyboard {
    static func resignActiveResponder() {
        #if canImport(UIKit)
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        #endif
    }
}

/// A change count identifies our own write without reading clipboard text
/// again. A later copy, even of the same text, belongs to the user.
@MainActor
enum PlatformClipboard {
    nonisolated static let secretClearDelay: Duration = .seconds(30)
    private static var ownedChange: Int?
    private static var expiry: Task<Void, Never>?

    #if canImport(AppKit)
    static let pasteboard: NSPasteboard = {
        #if DEBUG
        let env = ProcessInfo.processInfo.environment
        if env["SECRETBOX_UI_TEST"] == "1", let name = env["SECRETBOX_UI_TEST_PASTEBOARD"],
           name.hasPrefix("Hendrix.SecretBox.uitests.") {
            return NSPasteboard(name: NSPasteboard.Name(name))
        }
        if SecretBoxApp.isTestHost || ProcessInfo.processInfo.processName == "xctest" { return .withUniqueName() }
        #endif
        return .general
    }()
    static var string: String? { pasteboard.string(forType: .string) }
    #else
    static let pasteboard: UIPasteboard = {
        #if DEBUG
        if SecretBoxApp.isTestHost { return .withUniqueName() }
        #endif
        return .general
    }()
    static var string: String? { pasteboard.string }
    #endif

    static func copy(_ text: String) {
        _ = write(text, concealed: false)
    }

    @discardableResult
    static func copySecret(_ secret: String, clearAfter: Duration = secretClearDelay) -> Bool {
        guard write(secret, concealed: true) else { return false }
        ownedChange = pasteboard.changeCount
        expiry = Task {
            try? await Task.sleep(for: clearAfter)
            if !Task.isCancelled { clearOwnedSecret() }
        }
        return true
    }

    static func clearOwnedSecret() {
        if let ownedChange, ownedChange == pasteboard.changeCount {
            clear()
        } else {
            cancelExpiry()
        }
    }

    private static func cancelExpiry() {
        expiry?.cancel()
        expiry = nil
        ownedChange = nil
    }

    static func clear() {
        cancelExpiry()
        #if canImport(AppKit)
        pasteboard.clearContents()
        #else
        pasteboard.items = []
        #endif
    }

    private static func write(_ text: String, concealed: Bool) -> Bool {
        #if canImport(AppKit)
        let item = NSPasteboardItem()
        guard item.setString(text, forType: .string) else { return false }
        if concealed {
            guard item.setData(Data(), forType: .init("org.nspasteboard.ConcealedType")),
                  item.setData(Data(), forType: .init("org.nspasteboard.TransientType")) else { return false }
        }
        cancelExpiry()
        pasteboard.clearContents()
        return pasteboard.writeObjects([item])
        #else
        cancelExpiry()
        if concealed {
            pasteboard.setItems(
                [["public.utf8-plain-text": text]],
                options: [
                    .localOnly: true,
                    .expirationDate: Date().addingTimeInterval(TimeInterval(secretClearDelay.components.seconds))
                ]
            )
        } else {
            pasteboard.string = text
        }
        return true
        #endif
    }
}

/// Gate for the per-record "re-prompt" permission (Bitwarden's master
/// password re-prompt equivalent): Touch ID / Face ID / device passcode
/// before a protected secret is revealed or copied. Injectable so tests can
/// simulate enrolled / not-enrolled / cancelled devices. LAContext is safe
/// off the main actor, so the gate stays nonisolated to allow use as a
/// default argument.
protocol ReauthGate: Sendable {
    /// Returns true when the user authenticated successfully. A device with
    /// no biometrics or passcode enrolled simply reports false — callers
    /// surface that as "unlock unavailable" instead of bypassing the gate.
    func authenticate(reason: String) async -> Bool
}

struct BiometricReauthGate: ReauthGate {
    func authenticate(reason: String) async -> Bool {
        let context = LAContext()
        var evaluationError: NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &evaluationError) else {
            return false
        }
        return await withCheckedContinuation { continuation in
            context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason) { success, _ in
                continuation.resume(returning: success)
            }
        }
    }
}

#if DEBUG
/// Test double: scripted outcomes with a tally of the challenges issued.
final class StubReauthGate: ReauthGate {
    private(set) var challengeCount = 0
    var nextResult: Bool

    init(nextResult: Bool) {
        self.nextResult = nextResult
    }

    func authenticate(reason: String) async -> Bool {
        challengeCount += 1
        return nextResult
    }
}
#endif

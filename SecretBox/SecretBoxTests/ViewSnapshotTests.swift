#if canImport(AppKit)
import SwiftUI
import XCTest
@testable import SecretBox

@MainActor
final class ViewSnapshotTests: XCTestCase {
    private func freshDefaults() -> UserDefaults {
        let suite = "ViewSnapshotTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        return defaults
    }

    func testLoginViewSnapshot() {
        let model = SecretBoxAppModel(defaults: freshDefaults(), recordStore: InMemoryRecordStore())
        model.lock()

        assertViewSnapshot(
            of: LoginView(model: model),
            size: CGSize(width: 460, height: 540),
            appearance: NSAppearance(named: .aqua),
            named: "login-light"
        )
        assertViewSnapshot(
            of: LoginView(model: model),
            size: CGSize(width: 460, height: 540),
            appearance: NSAppearance(named: .darkAqua),
            named: "login-dark"
        )
    }

    func testMenuBarCompactCardSnapshot() {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )

        assertViewSnapshot(
            of: RecordVaultView(model: model, compact: true),
            size: CGSize(width: 330, height: 520),
            named: "menu-bar-capture"
        )
    }

    /// Quick-access (检索) mode: search field + the recent list. The mode is
    /// pinned via launch environment; the vault is seeded after construction
    /// (UI-test init wipes the store) and the recent list is built by driving
    /// quick copies, which also leaves the feedback capsule in place.
    func testMenuBarQuickAccessSnapshot() async {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in",
                          "SECRETBOX_UI_TEST_MENU_BAR_MODE": "search"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        model.pastedText = "redis://default:RedisProd%232026@redis-prod.internal:6379/0 env=prod service=order-cache"
        await model.saveFromPastedText()
        model.pastedText = "service=Billing Console username=billing-ops password=BillingOps#2026 url=https://billing.internal otpauth://totp/Billing%20Console:billing-ops?secret=JBSWY3DPEHPK3PXP&issuer=Billing%20Console&period=30"
        await model.saveFromPastedText()
        model.pastedText = "service=GitHub username=ops-bot@example.com password=GhOpsBot@2026 url=https://github.com env=prod"
        await model.saveFromPastedText()
        for record in model.localRecords.reversed() {
            await model.quickAccessCopyPassword(for: record)
        }

        assertViewSnapshot(
            of: RecordVaultView(model: model, compact: true),
            size: CGSize(width: 330, height: 520),
            named: "menu-bar-search"
        )
    }

    func testVaultFitsNarrowMacWindow() throws {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        // Leave room for window edges and the Dock on a 1024-point desktop.
        let host = NSHostingController(rootView: SearchVaultView(model: model))
        let window = NSWindow(contentViewController: host)
        defer { window.contentViewController = nil }

        func findSplitView(in view: NSView) -> NSSplitView? {
            if let split = view as? NSSplitView { return split }
            for child in view.subviews {
                if let split = findSplitView(in: child) { return split }
            }
            return nil
        }

        // A hosting view can accept the proposal while clipping its AppKit split view.
        for width in [1180, 960, 1024, 1180] as [CGFloat] {
            let available = CGSize(width: width, height: 680)
            window.setContentSize(available)
            window.layoutIfNeeded()
            host.view.layoutSubtreeIfNeeded()
            XCTAssertLessThanOrEqual(host.sizeThatFits(in: available).width, width)
            let split = try XCTUnwrap(findSplitView(in: host.view))
            XCTAssertEqual(split.bounds.width, width, accuracy: 1)
        }
    }

    func testSearchVaultWithSeededResultsSnapshot() async {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        model.searchQuery = "billing"
        await model.searchPasswords()

        assertViewSnapshot(
            of: SearchVaultView(model: model),
            size: CGSize(width: 1180, height: 780),
            named: "search-seeded"
        )
    }

    /// The detail pane's Secret section, taller than `search-seeded` so the
    /// password row is in frame: masked, with the Show control beside it. The
    /// pixel tolerance makes this a layout check only; the masking itself is
    /// asserted by the model tests (`displayedSecret`, `toggleSecretReveal`).
    func testDetailSecretSectionSnapshot() async {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        model.searchQuery = "billing"
        await model.searchPasswords()

        assertViewSnapshot(
            of: SearchVaultView(model: model),
            size: CGSize(width: 1180, height: 1120),
            named: "detail-secret-masked"
        )
    }

    func testVaultEditorCaptureSheetSnapshot() {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        model.pastedText = "redis://default:RedisProd#2026@redis-prod.internal:6379/0 env=prod service=order-cache"

        assertViewSnapshot(
            of: VaultItemEditorView(model: model),
            size: CGSize(width: 820, height: 620),
            named: "editor-capture"
        )
    }

    /// Fixed reference date (RFC 6238 vector instant) keeps the digits and
    /// the countdown ring byte-stable across runs.
    private let snapshotInstant = Date(timeIntervalSince1970: 1_111_111_109)

    func testTOTPCodeViewSnapshot() {
        let secret = TOTPSecret(
            secret: "JBSWY3DPEHPK3PXP",
            issuer: "GitHub",
            account: "ops-bot@example.com"
        )
        assertViewSnapshot(
            of: TOTPCodeView(secret: secret, date: snapshotInstant, onCopy: {}),
            size: CGSize(width: 420, height: 96),
            named: "totp-code"
        )
    }

    func testTOTPCodeViewMaskedSnapshot() {
        let secret = TOTPSecret(secret: "JBSWY3DPEHPK3PXP", issuer: "GitHub")
        assertViewSnapshot(
            of: TOTPCodeView(secret: secret, date: snapshotInstant, masked: true, onCopy: {}),
            size: CGSize(width: 420, height: 96),
            named: "totp-code-masked"
        )
    }
}
#endif

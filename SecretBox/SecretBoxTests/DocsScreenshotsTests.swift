#if canImport(AppKit)
import SwiftUI
import XCTest
@testable import SecretBox

/// Render the shipping SwiftUI views in an offscreen window using only
/// synthetic records. The explicit docs mode never runs in normal tests.
@MainActor
final class DocsScreenshotsTests: XCTestCase {
    @MainActor
    private static var screenshotsDirectory: URL {
        let testsDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        return testsDir
            .deletingLastPathComponent()      // SecretBox/
            .deletingLastPathComponent()      // repo root
            .appendingPathComponent("docs/screenshots")
    }

    private func freshDefaults() -> UserDefaults {
        let suite = "DocsScreenshots.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suite)!
        defaults.removePersistentDomain(forName: suite)
        return defaults
    }

    private func makeDemoModel(store: RecordStoring = InMemoryRecordStore()) async -> SecretBoxAppModel {
        let model = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: store
        )
        await seedDemoVault(into: model)
        return model
    }

    /// Seeds the demo vault. UI-test mode wipes the store at init (hermetic
    /// runs), so records must be saved AFTER the model is constructed.
    private func seedDemoVault(into model: SecretBoxAppModel) async {
        model.pastedText = "redis://default:RedisProd%232026@redis-prod.internal:6379/0 env=prod service=order-cache"
        await model.saveFromPastedText()
        model.pastedText = "service=GitHub username=ops-bot@example.com password=GhOpsBot@2026 url=https://github.com env=prod"
        await model.saveFromPastedText()
        model.pastedText = "access_key=AKIAIOSFODNN7EXAMPLE secret_key=wJalrXUtnFEMI7example env=prod bucket=release-artifacts endpoint=https://s3.internal"
        await model.saveFromPastedText()
        // A record with two-step verification attached (fake demo seed).
        model.pastedText = "service=Billing Console username=billing-ops password=BillingOps#2026 url=https://billing.internal otpauth://totp/Billing%20Console:billing-ops?secret=JBSWY3DPEHPK3PXP&issuer=Billing%20Console&period=30"
        await model.saveFromPastedText()
    }

    private func save<V: View>(_ view: V, size: CGSize, appearance: NSAppearance? = nil, named name: String) throws {
        let directory = Self.screenshotsDirectory
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let (image, _) = SnapshotLite.render(view.frame(width: size.width, height: size.height), size: size, appearance: appearance)
        let data = try XCTUnwrap(SnapshotLite.pngData(image))
        try data.write(to: directory.appendingPathComponent("\(name).png"))
    }

    func testGenerateDocumentationScreenshots() async throws {
        guard ProcessInfo.processInfo.environment["SECRETBOX_DOCS_RENDER"] == "1" else {
            throw XCTSkip("Use ./scripts/test-macos.sh docs to regenerate documentation images.")
        }
        // Documentation captures use the dark appearance — it matches the
        // product's night-vault aesthetic and the dark ops dashboard.
        let dark = NSAppearance(named: .darkAqua)

        // 1. Login screen.
        let loggedOut = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_out"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        try save(LoginView(model: loggedOut), size: CGSize(width: 460, height: 540), appearance: dark, named: "login")

        // 2. Vault browser and selected item, without a ticking verification code.
        let model = await makeDemoModel()
        model.searchQuery = ""
        await model.searchPasswords()
        model.selectedSearchRecord = model.filteredResults.first(where: { $0.totp == nil })
        try save(SearchVaultView(model: model), size: CGSize(width: 1240, height: 850), appearance: dark, named: "vault-main")

        // 3. Quick capture sheet with detected preview.
        let captureModel = await makeDemoModel()
        captureModel.beginCreate()
        captureModel.pastedText = "redis://default:RedisProd%232026@redis-cache.internal:6379/0 env=prod service=session-cache"
        try save(VaultItemEditorView(model: captureModel), size: CGSize(width: 820, height: 620), appearance: dark, named: "quick-capture")

        // 4. Editor: TOTP + permission matrix on an existing record.
        if let record = model.filteredResults.first(where: { $0.totp != nil }) ?? model.filteredResults.first {
            model.beginEditing(record)
        }
        try save(VaultItemEditorView(model: model), size: CGSize(width: 820, height: 920), appearance: dark, named: "edit-totp-permissions")

        // 5. Settings sheet.
        let settingsModel = await makeDemoModel()
        try save(SettingsView(model: settingsModel), size: CGSize(width: 540, height: 620), appearance: dark, named: "settings")

        // 6. macOS menu bar panel: capture (left) and quick access (right).
        //    Render an empty capture panel and a populated list of recent copies.
        let menubarCaptureModel = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )

        let menubarSearchModel = SecretBoxAppModel(
            environment: ["SECRETBOX_UI_TEST": "1", "SECRETBOX_UI_TEST_AUTH": "logged_in",
                          "SECRETBOX_UI_TEST_MENU_BAR_MODE": "search"],
            defaults: freshDefaults(),
            recordStore: InMemoryRecordStore()
        )
        await seedDemoVault(into: menubarSearchModel)
        for record in menubarSearchModel.localRecords.reversed() {
            await menubarSearchModel.quickAccessCopyPassword(for: record)
        }

        let panelSize = CGSize(width: 320, height: 520)
        try save(RecordVaultView(model: menubarCaptureModel, compact: true),
                 size: panelSize, appearance: dark, named: "menubar-capture")
        try save(RecordVaultView(model: menubarSearchModel, compact: true),
                 size: panelSize, appearance: dark, named: "menubar-retrieve")
    }
}
#endif

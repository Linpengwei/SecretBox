import XCTest

final class SecretBoxUITests: XCTestCase {
    override func setUpWithError() throws {
        continueAfterFailure = false
    }

    /// Focus helper: tap on iOS, click on macOS (brings the element into
    /// focus without an app-activation dance).
    private func activate(_ element: XCUIElement) {
        #if os(iOS)
        // Wait through presentation transitions and hold touch-down for a
        // few frames, even when the simulator is rendering slowly on CI.
        XCTAssertTrue(element.wait(for: \.isHittable, toEqual: true, timeout: 5))
        element.press(forDuration: 0.12)
        #else
        element.click()
        #endif
    }

    /// The compact toolbar groups adjacent items in one glass control.
    /// Tap the center of the requested item once after the browser is active.
    private func openFromBrowserToolbar(_ id: String, in app: XCUIApplication) {
        #if os(iOS)
        let bar = app.navigationBars["SecretBox"]
        let button = bar.buttons[id]
        // During launch XCTest can fail while asking a grouped item for its
        // default activation point. Wait for the actual tap target instead.
        let ready = NSPredicate { candidate, _ in
            guard app.state == .runningForeground, bar.exists,
                  let item = candidate as? XCUIElement, item.exists, item.isEnabled else { return false }
            let frame = item.frame
            guard !frame.isEmpty, !frame.isInfinite else { return false }
            return bar.frame.contains(CGPoint(x: frame.midX, y: frame.midY))
        }
        wait(for: [expectation(for: ready, evaluatedWith: button)], timeout: 15)
        // Hold through a few frames on slow simulators, just as activate(_:) does.
        button.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).press(forDuration: 0.12)
        #else
        let button = app.buttons[id].firstMatch
        XCTAssertTrue(button.wait(for: \.isHittable, toEqual: true, timeout: 8))
        button.click()
        #endif
    }

    private func launchApp(auth: String = "logged_in",
                           query: String? = nil,
                           extraEnvironment: [String: String] = [:]) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = auth
        if let query {
            app.launchEnvironment["SECRETBOX_UI_TEST_QUERY"] = query
        }
        for (key, value) in extraEnvironment {
            app.launchEnvironment[key] = value
        }
        app.launch()
        return app
    }

    /// Scrolls the detail scroll view until the element is hittable.
    private func scrollTo(_ element: XCUIElement, in app: XCUIApplication, maxSwipes: Int = 6) {
        var swipes = 0
        while (!element.exists || !element.isHittable) && swipes < maxSwipes {
            app.swipeUp()
            swipes += 1
        }
    }

    /// Types into an editor that lives in a sheet: the first tap can land
    /// mid-presentation-animation without granting focus, so retry until the
    /// keyboard actually appears before typing.
    private func focusAndType(_ text: String, into element: XCUIElement, app: XCUIApplication) {
        for _ in 0..<3 {
            element.tap()
            if app.keyboards.firstMatch.waitForExistence(timeout: 4) {
                break
            }
        }
        element.typeText(text)
    }

    /// Dismisses an attached keyboard by scrolling the editor form (it uses
    /// `scrollDismissesKeyboard(.immediately)`). Tapping sheet buttons while
    /// the keyboard avoidance animation is active can silently drop the tap,
    /// so capture flows close the keyboard before saving.
    private func dismissKeyboard(in app: XCUIApplication) {
        guard app.keyboards.firstMatch.exists else { return }
        let editorScroll = app.scrollViews["editor.scroll"]
        if editorScroll.exists {
            editorScroll.swipeUp(velocity: .fast)
        }
        let keyboardGone = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: app.keyboards.firstMatch)
        wait(for: [keyboardGone], timeout: 4)
    }

    private func statusTextContains(_ app: XCUIApplication, _ needle: String, timeout: TimeInterval = 8) -> Bool {
        let predicate = NSPredicate(format: "label CONTAINS[c] %@ OR value CONTAINS[c] %@", needle, needle)
        let match = app.staticTexts.matching(predicate).firstMatch
        return match.waitForExistence(timeout: timeout)
    }

    /// Failure-diagnostics screenshot (exported from the xcresult bundle).
    private func snap(_ app: XCUIApplication, _ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }

    func testUnlockFlowOpensDashboard() throws {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = "logged_out"
        app.launch()

        let unlock = app.buttons["lock.unlock"]
        XCTAssertTrue(unlock.waitForExistence(timeout: 5))
        activate(unlock)

        openFromBrowserToolbar("toolbar.lock", in: app)
        XCTAssertTrue(unlock.waitForExistence(timeout: 5))
        XCTAssertFalse(app.textFields["dashboard.searchField"].exists)
        activate(unlock)

        XCTAssertTrue(app.textFields["dashboard.searchField"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["dashboard.capture"].waitForExistence(timeout: 5))
    }

    func testSearchFiltersSeededRecords() throws {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = "logged_in"
        app.launchEnvironment["SECRETBOX_UI_TEST_QUERY"] = "billing"
        app.launch()

        // The UI-test bootstrap auto-runs the seeded search, which auto-pushes
        // the detail on iPhone; pop back so the search button is tappable.
        let backButton = app.navigationBars.buttons.firstMatch
        if backButton.waitForExistence(timeout: 3) {
            activate(backButton)
        }

        let searchButton = app.buttons["dashboard.searchButton"]
        XCTAssertTrue(searchButton.waitForExistence(timeout: 5))
        activate(searchButton)

        let resultTitle = app.staticTexts["detail.title"]
        XCTAssertTrue(resultTitle.waitForExistence(timeout: 5))

        let predicate = NSPredicate(format: "value == %@", "Billing Postgres")
        expectation(for: predicate, evaluatedWith: resultTitle)
        waitForExpectations(timeout: 5)
    }

    #if os(macOS)
    func testMenuBarSmokeFlowCanSaveAndOpenDashboard() throws {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = "logged_in"
        app.launchEnvironment["SECRETBOX_UI_TEST_MENU_BAR"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTO_SAVE_PASTED_TEXT"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_PASTED_TEXT"] = "redis://:demo-only@cache.internal:6379"
        app.launch()

        let dashboardButton = app.buttons["menubar.dashboard"]
        XCTAssertTrue(dashboardButton.waitForExistence(timeout: 5))
        activate(dashboardButton)

        let searchField = app.textFields["dashboard.searchField"]
        XCTAssertTrue(searchField.waitForExistence(timeout: 5))

        let selectedResult = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@ AND selected == 1", "results.row.")).firstMatch
        XCTAssertTrue(selectedResult.waitForExistence(timeout: 5))

        let detailTitle = app.staticTexts["detail.title"]
        XCTAssertTrue(detailTitle.waitForExistence(timeout: 5))

        let predicate = NSPredicate(format: "value == %@", "REDIS cache.internal")
        expectation(for: predicate, evaluatedWith: detailTitle)
        waitForExpectations(timeout: 5)
    }

    func testMenuBarPreviewCanEditAndSaveLocally() throws {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = "logged_in"
        app.launchEnvironment["SECRETBOX_UI_TEST_MENU_BAR"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_PASTED_TEXT"] = "service=GitHub username=ops-bot@example.com password=GhOpsBot@2026 url=https://github.com env=prod"
        app.launch()

        let preview = app.scrollViews["menubar.preview"]
        XCTAssertTrue(preview.waitForExistence(timeout: 5))

        let field = app.textFields["menubar.previewField.account"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        activate(field)
        field.typeKey("a", modifierFlags: [.command])
        field.typeText("ops-bot-override@example.com")

        let saveButton = app.buttons["menubar.save"]
        XCTAssertTrue(saveButton.waitForExistence(timeout: 5))
        activate(saveButton)

        let dashboardButton = app.buttons["menubar.dashboard"]
        XCTAssertTrue(dashboardButton.waitForExistence(timeout: 5))
        activate(dashboardButton)

        let detailTitle = app.staticTexts["detail.title"]
        XCTAssertTrue(detailTitle.waitForExistence(timeout: 5))

        XCTAssertTrue(app.staticTexts["ops-bot-override@example.com"].waitForExistence(timeout: 5))
    }

    func testMenuBarPreviewFieldOverrideCanSaveEditedHost() throws {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = "logged_in"
        app.launchEnvironment["SECRETBOX_UI_TEST_MENU_BAR"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_PASTED_TEXT"] = "redis://default:RedisProd#2026@redis-prod.internal:6379/0 env=prod service=order-cache"
        app.launch()

        let preview = app.scrollViews["menubar.preview"]
        XCTAssertTrue(preview.waitForExistence(timeout: 5))

        let hostField = app.textFields["menubar.previewField.host"]
        XCTAssertTrue(hostField.waitForExistence(timeout: 5))
        activate(hostField)
        hostField.typeKey("a", modifierFlags: [.command])
        hostField.typeText("redis-override.internal")

        let saveButton = app.buttons["menubar.save"]
        XCTAssertTrue(saveButton.waitForExistence(timeout: 5))
        activate(saveButton)

        let dashboardButton = app.buttons["menubar.dashboard"]
        XCTAssertTrue(dashboardButton.waitForExistence(timeout: 5))
        activate(dashboardButton)

        let detailTitle = app.staticTexts["detail.title"]
        XCTAssertTrue(detailTitle.waitForExistence(timeout: 5))

        let hostText = app.staticTexts["redis-override.internal"]
        XCTAssertTrue(hostText.waitForExistence(timeout: 5))
    }

    func testMenuBarPreviewFieldsCanExpand() throws {
        let app = XCUIApplication()
        app.launchEnvironment["SECRETBOX_UI_TEST"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_AUTH"] = "logged_in"
        app.launchEnvironment["SECRETBOX_UI_TEST_MENU_BAR"] = "1"
        app.launchEnvironment["SECRETBOX_UI_TEST_PASTED_TEXT"] = "service=GitHub username=ops-bot@example.com password=GhOpsBot@2026 url=https://github.com env=prod"
        app.launch()

        let preview = app.scrollViews["menubar.preview"]
        XCTAssertTrue(preview.waitForExistence(timeout: 5))

        let hiddenField = app.textFields["menubar.previewField.env"]
        XCTAssertFalse(hiddenField.exists)

        let toggle = app.buttons["menubar.previewFieldsToggle"]
        XCTAssertTrue(toggle.waitForExistence(timeout: 5))
        activate(toggle)

        XCTAssertTrue(hiddenField.waitForExistence(timeout: 5))
    }

    // MARK: - Menu bar quick access (检索 mode)

    /// Searches from the menu bar and presses ↩: the selected record's
    /// password must land on the clipboard (through the permission gates).
    func testMenuBarSearchCopiesSeededPasswordOnReturn() throws {
        #if canImport(AppKit)
        let name = "Hendrix.SecretBox.uitests.\(UUID().uuidString)"
        let board = NSPasteboard(name: NSPasteboard.Name(name))
        defer { board.releaseGlobally() }
        let app = launchApp(extraEnvironment: [
            "SECRETBOX_UI_TEST_MENU_BAR": "1",
            "SECRETBOX_UI_TEST_MENU_BAR_MODE": "search",
            "SECRETBOX_UI_TEST_PASTEBOARD": name,
        ])

        let searchField = app.textFields["menubar.search.field"]
        XCTAssertTrue(searchField.waitForExistence(timeout: 5))
        activate(searchField)
        searchField.typeText("billing")

        let row = app.buttons["menubar.search.row.0"]
        XCTAssertTrue(row.waitForExistence(timeout: 5), "query must surface the matching seeded record")

        searchField.typeText("\n")

        XCTAssertTrue(statusTextContains(app, "Password copied"), "the panel must confirm the copy")

        var copied = false
        for _ in 0..<20 {
            if board.string(forType: .string) == "seed-secret-db" {
                copied = true
                break
            }
            Thread.sleep(forTimeInterval: 0.2)
        }
        XCTAssertTrue(copied, "↩ in the quick-access field must copy the selected record's password")
        #endif
    }

    /// ⌘↩ from the quick-access list reveals the selected record in the main
    /// window instead of copying.
    func testMenuBarSearchOpensRecordInDashboardOnCommandReturn() throws {
        let app = launchApp(extraEnvironment: [
            "SECRETBOX_UI_TEST_MENU_BAR": "1",
            "SECRETBOX_UI_TEST_MENU_BAR_MODE": "search",
        ])

        let searchField = app.textFields["menubar.search.field"]
        XCTAssertTrue(searchField.waitForExistence(timeout: 5))
        activate(searchField)
        searchField.typeText("billing")

        let row = app.buttons["menubar.search.row.0"]
        XCTAssertTrue(row.waitForExistence(timeout: 5))

        searchField.typeKey(XCUIKeyboardKey.return, modifierFlags: .command)

        let detailTitle = app.staticTexts["detail.title"]
        XCTAssertTrue(detailTitle.waitForExistence(timeout: 5))
        let predicate = NSPredicate(format: "value == %@", "Billing Postgres")
        expectation(for: predicate, evaluatedWith: detailTitle)
        waitForExpectations(timeout: 5)
    }

    /// ⌘↩ in capture mode saves the prefilled paste without clicking 保存.
    func testMenuBarCaptureSavesWithCommandReturn() throws {
        let app = launchApp(extraEnvironment: [
            "SECRETBOX_UI_TEST_MENU_BAR": "1",
            "SECRETBOX_UI_TEST_PASTED_TEXT": "redis://default:RedisProd#2026@redis-prod.internal:6379/0 env=prod service=order-cache",
        ])

        let saveButton = app.buttons["menubar.save"]
        XCTAssertTrue(saveButton.waitForExistence(timeout: 5))
        XCTAssertTrue(saveButton.isEnabled, "a paste with a detected secret must make 保存 actionable")

        app.typeKey(XCUIKeyboardKey.return, modifierFlags: .command)

        XCTAssertTrue(statusTextContains(app, "Saved"), "⌘↩ must trigger the save")

        // The capture state resets with the save: the preview disappears and
        // the button falls back to its disabled state.
        let disabled = expectation(for: NSPredicate(format: "isEnabled == false"), evaluatedWith: saveButton)
        wait(for: [disabled], timeout: 5)
        XCTAssertFalse(app.otherElements["menubar.preview"].exists, "the preview must clear after the save")
    }

    #endif

    func testQuickCaptureSheetCanOpen() throws {
        let app = launchApp()
        defer { app.terminate() }

        openFromBrowserToolbar("dashboard.capture", in: app)

        XCTAssertTrue(app.textViews["capture.paste"].waitForExistence(timeout: 15))
        XCTAssertTrue(app.buttons["capture.save"].waitForExistence(timeout: 15))
    }

    func testPrefilledCaptureHidesTheOriginalUntilEdited() {
        let app = launchApp(extraEnvironment: [
            "SECRETBOX_UI_TEST_CAPTURE_SHEET": "1",
            "SECRETBOX_UI_TEST_PASTED_TEXT": "service=Example username=test password=DemoSecret!25",
        ])
        defer { app.terminate() }
        let show = app.buttons["capture.show"]
        let source = app.textViews["capture.paste"]
        XCTAssertTrue(show.waitForExistence(timeout: 8))
        XCTAssertFalse(source.exists)
        activate(show)
        XCTAssertTrue(source.waitForExistence(timeout: 5))
        let hide = app.buttons["capture.hide"]
        XCTAssertTrue(hide.waitForExistence(timeout: 5))
        activate(hide)
        let concealed = show.waitForExistence(timeout: 5)
        if !concealed { snap(app, "capture-concealment") }
        XCTAssertTrue(concealed)
        XCTAssertFalse(source.exists)
    }

    func testCreateManualCredentialAndGeneratePassword() throws {
        let app = launchApp()
        defer { app.terminate() }
        openFromBrowserToolbar("dashboard.capture", in: app)
        let manual = app.buttons["capture.manual"]
        XCTAssertTrue(manual.waitForExistence(timeout: 8))
        activate(manual)
        let generate = app.buttons["entry.generate"]
        XCTAssertTrue(generate.waitForExistence(timeout: 5))
        activate(generate)
        XCTAssertTrue(generate.waitForNonExistence(timeout: 5))
        let save = app.buttons["entry.save"]
        XCTAssertTrue(save.waitForExistence(timeout: 5))
        activate(save)
        XCTAssertTrue(save.waitForNonExistence(timeout: 8))
        XCTAssertTrue(app.buttons["detail.copyPassword"].waitForExistence(timeout: 8))
    }

    #if os(iOS)
    // MARK: - Compact navigation

    /// Roadmap phase-1 acceptance flow: paste capture → save → search →
    /// detail → copy password, end to end on a compact-width device.
    func testCaptureSaveSearchDetailCopyFlow() throws {
        let app = launchApp()
        defer { app.terminate() }

        openFromBrowserToolbar("dashboard.capture", in: app)

        let pasteEditor = app.textViews["capture.paste"]
        XCTAssertTrue(pasteEditor.waitForExistence(timeout: 5))
        focusAndType("redis://default:RedisCompact2026@redis-compact.internal:6379/0 env=prod service=compact-flow", into: pasteEditor, app: app)

        dismissKeyboard(in: app)
        let saveButton = app.buttons["capture.save"]
        XCTAssertTrue(saveButton.waitForExistence(timeout: 5))
        scrollTo(saveButton, in: app)
        activate(saveButton)

        // Saving auto-selects the new record: the detail view pushes with the
        // copy action already available.
        let copyPassword = app.buttons["detail.copyPassword"]
        let detailPushed = copyPassword.waitForExistence(timeout: 8)
        if !detailPushed {
            snap(app, "after-save-no-detail")
            let hierarchy = XCTAttachment(string: app.debugDescription)
            hierarchy.name = "hierarchy-after-save"
            hierarchy.lifetime = .keepAlways
            add(hierarchy)
        }
        XCTAssertTrue(detailPushed, "detail must auto-push after saving the capture")

        // Back to the browser, then find the record again through search.
        let backButton = app.navigationBars.buttons.firstMatch
        XCTAssertTrue(backButton.waitForExistence(timeout: 5))
        activate(backButton)

        let searchField = app.textFields["dashboard.searchField"]
        XCTAssertTrue(searchField.waitForExistence(timeout: 5))
        activate(searchField)
        searchField.typeText("compact")
        activate(app.buttons["dashboard.searchButton"])

        // Search auto-selects the first hit, pushing the detail view again.
        XCTAssertTrue(copyPassword.waitForExistence(timeout: 8))
        scrollTo(copyPassword, in: app)
        activate(copyPassword)
        XCTAssertTrue(statusTextContains(app, "Password copied"), "copy status must surface after copying the secret")
    }

    /// Phase-MP chain: pasting credentials with an `otpauth://` URI captures
    /// the TOTP seed, and the detail page renders the live verification code.
    func testCaptureWithOTPAuthShowsLiveCodeAndCopies() throws {
        let app = launchApp()
        defer { app.terminate() }

        openFromBrowserToolbar("dashboard.capture", in: app)

        let pasteEditor = app.textViews["capture.paste"]
        XCTAssertTrue(pasteEditor.waitForExistence(timeout: 5))
        focusAndType("service=CompactAuth username=ops@example.com password=AuthSecret2026 otpauth://totp/CompactAuth:ops@example.com?secret=JBSWY3DPEHPK3PXP&issuer=CompactAuth", into: pasteEditor, app: app)

        dismissKeyboard(in: app)
        let saveButton = app.buttons["capture.save"]
        XCTAssertTrue(saveButton.waitForExistence(timeout: 5))
        scrollTo(saveButton, in: app)
        activate(saveButton)

        // Wait for the sheet to finish dismissing before interacting with
        // the detail. A SwiftUI transition can expose both accessibility trees.
        XCTAssertTrue(saveButton.waitForNonExistence(timeout: 8))
        // The detail pushes and renders the live code from the captured seed.
        let totpCode = app.staticTexts["detail.totpCode"]
        let rendered = totpCode.waitForExistence(timeout: 8)
        if !rendered {
            snap(app, "verification-code-not-rendered")
            let hierarchy = XCTAttachment(string: app.debugDescription)
            hierarchy.name = "verification-detail"
            hierarchy.lifetime = .keepAlways
            add(hierarchy)
        }
        XCTAssertTrue(rendered, "detail must render the live verification code")

        let copyTOTP = app.buttons["detail.totpCopy"]
        scrollTo(copyTOTP, in: app)
        XCTAssertTrue(copyTOTP.exists)
        activate(copyTOTP)
        let confirmed = statusTextContains(app, "Verification code copied")
        if !confirmed {
            snap(app, "verification-copy-status")
            let hierarchy = XCTAttachment(string: app.debugDescription)
            hierarchy.name = "verification-copy-hierarchy"
            hierarchy.lifetime = .keepAlways
            add(hierarchy)
        }
        XCTAssertTrue(confirmed, "a tap on the live code button must confirm the copy")
    }

    /// Permission matrix in the editor: enabling read-only locks editing and
    /// deletion from the detail page.
    func testReadOnlyPermissionLocksEditing() throws {
        let app = launchApp()
        defer { app.terminate() }

        openFromBrowserToolbar("dashboard.capture", in: app)

        let pasteEditor = app.textViews["capture.paste"]
        XCTAssertTrue(pasteEditor.waitForExistence(timeout: 5))
        focusAndType("service=LockedService username=ops@example.com password=LockedSecret2026", into: pasteEditor, app: app)

        dismissKeyboard(in: app)
        let saveButton = app.buttons["capture.save"]
        XCTAssertTrue(saveButton.waitForExistence(timeout: 5))
        scrollTo(saveButton, in: app)
        activate(saveButton)

        // Saving auto-selects the record and pushes its detail; open the
        // editor from it.
        let editButton = app.buttons["detail.edit"]
        XCTAssertTrue(editButton.waitForExistence(timeout: 8))
        scrollTo(editButton, in: app)
        activate(editButton)

        let readOnlyToggle = app.switches["entry.permissionReadOnly"]
        XCTAssertTrue(readOnlyToggle.waitForExistence(timeout: 5), "editor must expose the read-only permission toggle")
        scrollTo(readOnlyToggle, in: app)
        activate(readOnlyToggle)

        let updateButton = app.buttons["entry.save"]
        XCTAssertTrue(updateButton.waitForExistence(timeout: 5))
        scrollTo(updateButton, in: app)
        activate(updateButton)

        // Back on the detail of the now-locked record: edit and delete refuse.
        let lockedEdit = app.buttons["detail.edit"]
        XCTAssertTrue(lockedEdit.waitForExistence(timeout: 8))
        XCTAssertFalse(lockedEdit.isEnabled, "edit must be disabled on a read-only record")

        let lockedDelete = app.buttons["detail.delete"]
        scrollTo(lockedDelete, in: app)
        XCTAssertTrue(lockedDelete.waitForExistence(timeout: 5))
        XCTAssertFalse(lockedDelete.isEnabled, "delete must be disabled on a read-only record")
    }

    #endif

    func testLocalBackupRequiresASeparateRecoveryKeyBeforeExport() {
        let app = launchApp(extraEnvironment: [
            "SECRETBOX_UI_TEST_AUTO_SAVE_PASTED_TEXT": "1",
            "SECRETBOX_UI_TEST_PASTED_TEXT": "service=Fixture password=DemoOnly!8",
            "SECRETBOX_UI_TEST_SETTINGS_SHEET": "1",
        ])
        defer { app.terminate() }
        let backups = app.descendants(matching: .any)["settings.backups"].firstMatch
        XCTAssertTrue(backups.waitForExistence(timeout: 8))
        activate(backups)
        let create = app.buttons["backup.create"].firstMatch
        XCTAssertTrue(create.waitForExistence(timeout: 8))
        XCTAssertTrue(create.isEnabled)
        activate(create)
        XCTAssertTrue(app.buttons["backup.save"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["Show recovery key"].exists)
        activate(app.buttons["Cancel"].firstMatch)
        XCTAssertTrue(create.waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["backup.save"].exists)
    }

    /// Settings sheet opens from the compact toolbar and closes cleanly.
    func testSettingsSheetOpensAndCloses() throws {
        let app = launchApp()
        defer { app.terminate() }

        openFromBrowserToolbar("toolbar.settings", in: app)

        let opened = app.textFields["settings.serverURL"].waitForExistence(timeout: 8)
        if !opened { snap(app, "settings-sheet") }
        XCTAssertTrue(opened)
        XCTAssertTrue(app.buttons["Close"].waitForExistence(timeout: 5))
        activate(app.buttons["Close"])

        XCTAssertTrue(app.textFields["dashboard.searchField"].waitForExistence(timeout: 5))
    }
}

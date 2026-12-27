import SwiftUI

struct VaultItemEditorView: View {
    @ObservedObject var model: SecretBoxAppModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var showDeleteConfirmation = false
    @State private var manualEntry = false
    @State private var saveError: String?
    @State private var previewFieldsExpanded = false
    @State private var showOriginal = false
    @FocusState private var editingOriginal: Bool
    #if os(iOS)
    @State private var showTOTPScanner = false
    #endif

    var body: some View {
        Group {
            if model.isEditingRecord || manualEntry {
                editBody
            } else {
                captureBody
            }
        }
        #if os(macOS)
        .frame(minWidth: 760, minHeight: 560, alignment: .topLeading)
        #else
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        #endif
        .background(AppTheme.pageBackground(colorScheme))
        .interactiveDismissDisabled(model.isWorking)
        .disabled(model.isWorking)
        .autocorrectionDisabled()
        #if os(iOS)
        .textInputAutocapitalization(.never)
        #endif
        .alert("Couldn’t save", isPresented: Binding(
            get: { saveError != nil }, set: { if !$0 { saveError = nil } }
        )) {
            Button("OK") { saveError = nil }
        } message: {
            Text(saveError ?? "")
        }
    }

    private func submit(capture: Bool) {
        Task {
            if capture { await model.saveFromPastedText() }
            else { await model.saveRecord(manualTemplate: manualEntry ? model.selectedTypeID : nil) }
            if model.editorPresented { saveError = model.statusMessage }
        }
    }

    private var captureBody: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Quick Capture")
                            .font(.title2.weight(.semibold))
                        Text(model.serverEnabled
                            ? "Saving to \(model.serverURL). Paste a credential to preview its fields."
                            : "Saving on this device. Paste a credential to preview its fields.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }

                    let preview = model.pastedSecretPreview
                    if preview?.hasSecret != true && preview?.hasTOTP != true {
                        Button("Enter manually", systemImage: "square.and.pencil") {
                            model.selectType("account")
                            model.recordTitle = ""
                            manualEntry = true
                        }
                        .accessibilityIdentifier("capture.manual")
                    }

                    pasteInput

                    // Least privilege: opening a record to AI *reading* grants
                    // metadata only. Clipboard tools for agents are a separate,
                    // explicit choice in the item's permissions.
                    Toggle(isOn: Binding(
                        get: { model.recordPermissions.aiAccess != .none },
                        set: { model.recordPermissions.aiAccess = $0 ? .metadata : .none }
                    )) {
                        Text(model.serverEnabled ? "Allow provider metadata" : "Open to AI reading")
                            .font(.callout.weight(.medium))
                        Text(model.serverEnabled
                             ? "Metadata may be sent to the configured AI provider if you also enable AI in Settings."
                             : "MCP can look up this record’s redacted metadata. Clipboard tools stay disabled.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    .toggleStyle(.switch)
                    .accessibilityIdentifier("capture.aiReadable")

                    if let preview {
                        if !preview.hasSecret && !preview.hasTOTP {
                            Text("No password or setup key detected. Add a password= label or enter the item manually.")
                                .font(.callout)
                                .foregroundStyle(.secondary)
                        }
                        previewCard(preview)
                            .accessibilityIdentifier("capture.preview")
                    }
                }
                .padding(24)
                .frame(maxWidth: .infinity, alignment: .topLeading)
            }
            .accessibilityIdentifier("editor.scroll")
            .scrollDismissesKeyboard(.immediately)

            HStack {
                Spacer()
                Button("Cancel") {
                    model.dismissEditor()
                }
                .keyboardShortcut(.cancelAction)

                Button("Save capture") {
                    submit(capture: true)
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .accessibilityIdentifier("capture.save")
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 14)
            .background(.ultraThinMaterial)
        }
    }

    @ViewBuilder
    private var pasteInput: some View {
        if model.pastedText.isEmpty || editingOriginal || showOriginal {
            VStack(alignment: .trailing, spacing: 6) {
                // Keep the action above the editor on compact displays.
                // A software keyboard can cover controls below a long paste.
                HStack {
                    Text("Original text")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Hide original", systemImage: "eye.slash") {
                        PlatformKeyboard.resignActiveResponder()
                        editingOriginal = false
                        showOriginal = false
                    }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("capture.hide")
                    .disabled(model.pastedText.isEmpty)
                }
                TextEditor(text: $model.pastedText)
                    .focused($editingOriginal)
                    .onAppear { if showOriginal { editingOriginal = true } }
                    .onChange(of: editingOriginal) { _, isEditing in
                        if !isEditing { showOriginal = false }
                    }
                    .scrollContentBackground(.hidden)
                    .frame(minHeight: 120)
                    .padding(10)
                    .background(AppTheme.controlBackground(colorScheme), in: .rect(cornerRadius: 12))
                    .overlay(RoundedRectangle(cornerRadius: 12).stroke(AppTheme.border(colorScheme)))
                    .overlay(alignment: .topLeading) {
                        if model.pastedText.isEmpty {
                            Text("Paste a password, connection string or sign-in details")
                                .foregroundStyle(.secondary)
                                .padding(15)
                                .allowsHitTesting(false)
                        }
                    }
                    .privacySensitive()
                    .accessibilityLabel("Original text")
                    .accessibilityIdentifier("capture.paste")
            }
        } else {
            HStack {
                Label("Original text hidden", systemImage: "eye.slash")
                    .foregroundStyle(.secondary)
                Spacer()
                Button("Show and edit") { showOriginal = true }
                    .buttonStyle(.bordered)
                    .accessibilityIdentifier("capture.show")
            }
            .padding()
            .background(AppTheme.controlBackground(colorScheme), in: .rect(cornerRadius: 12))
        }
    }

    private var editBody: some View {
        ScrollViewReader { scrollProxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(manualEntry ? "New item" : "Edit Item")
                            .font(.title2.weight(.semibold))
                        Text(model.serverEnabled ? "Saving to \(model.serverURL)" : "Saving on this device")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }

                    if !model.editingSignals.isEmpty || model.editingClusterSummary != nil {
                        editingContextCard
                    }

                    if manualEntry {
                        Picker("Template", selection: Binding(
                            get: { model.selectedTypeID }, set: { model.selectType($0) }
                        )) {
                            ForEach(SecretBoxAppModel.supportedTypes, id: \.id) { Text($0.title).tag($0.id) }
                        }
                    }
                    identityFields

                    ForEach(model.editingFieldGroups, id: \.title) { group in
                        fieldSection(group)
                    }

                    labeledField("Notes") {
                        TextField("Description or note", text: $model.recordNote, axis: .vertical)
                            .textFieldStyle(.roundedBorder)
                            .accessibilityIdentifier("entry.note")
                    }

                    totpSection
                        .id("totp")

                    permissionSection
                        .id("permissions")
                }
                .padding(24)
                .frame(maxWidth: .infinity, alignment: .topLeading)
            }
            .accessibilityIdentifier("editor.scroll")
            .scrollDismissesKeyboard(.immediately)
            .task {
                if let anchor = model.uiTestEditorScrollAnchor {
                    try? await Task.sleep(nanoseconds: 400_000_000)
                    withAnimation { scrollProxy.scrollTo(anchor, anchor: .center) }
                }
            }

            HStack {
                if model.isEditingRecord, let editingID = model.editingRecordID {
                    Button("Delete record", role: .destructive) {
                        showDeleteConfirmation = true
                    }
                    .disabled(model.editingRecordIsLocked)
                    .accessibilityIdentifier("editor.delete")
                    .confirmationDialog(
                        "Delete this record?",
                        isPresented: $showDeleteConfirmation,
                        titleVisibility: .visible
                    ) {
                        Button("Delete", role: .destructive) {
                            Task { await model.deleteConfirmedRecord(id: editingID) }
                        }
                        Button("Cancel", role: .cancel) {}
                    } message: {
                        Text(model.deletionNotice)
                    }
                }

                Spacer()

                Button("Cancel") {
                    model.dismissEditor()
                }
                .keyboardShortcut(.cancelAction)

                Button(manualEntry ? "Save item" : "Update item") {
                    submit(capture: false)
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .accessibilityIdentifier("entry.save")
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 14)
            .background(.ultraThinMaterial)
        }
    }

    private func labeledField<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption)
                .foregroundStyle(.secondary)
                .accessibilityHidden(true)
            content()
        }
    }

    private var identityFields: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 12)], alignment: .leading, spacing: 12) {
            labeledField("Item title") { titleField }
            // An existing concealed username is editable only in its secure field.
            if !model.isFieldHidden("username") {
                labeledField("Username") { usernameField }
            }
            labeledField("Password") {
                passwordField
                if model.willRemovePassword {
                    Text("Saving removes the password and keeps two-step verification.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("entry.passwordRemoval")
                }
            }
        }
    }

    private var editingContextCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Classification")
                    .font(.headline)
                Spacer()
                if let summary = model.editingClusterSummary {
                    Text(summary)
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                }
            }

            let tags = editingContextTags
            if !tags.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(tags, id: \.self) { tag in
                            Text(tag)
                                .font(.caption2.weight(.medium))
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(AppTheme.pageBackground(colorScheme), in: Capsule())
                        }
                    }
                }
            }
        }
        .padding(18)
        .background(AppTheme.controlBackground(colorScheme), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
    }

    private func previewCard(_ preview: PastedSecretPreview) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Detected Preview")
                    .font(.headline)
                Spacer()
                if preview.hasSecret {
                    Text("Secret detected")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(.secondary)
                }
            }

            if !preview.tags.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(preview.tags, id: \.self) { tag in
                            Text(tag)
                                .font(.caption2.weight(.medium))
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(AppTheme.pageBackground(colorScheme), in: Capsule())
                        }
                    }
                }
            }

            if preview.hasTOTP {
                Label("A setup link was detected. This device will generate verification codes.", systemImage: "timer")
                    .font(.caption.weight(.medium))
                    .foregroundStyle(AppTheme.brand)
            }

            if !preview.editableFields.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text("Detected Fields")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.secondary)
                        Spacer()
                        if preview.editableFields.count > 4 {
                            Button(previewFieldsExpanded ? "Collapse" : "Show all") {
                                previewFieldsExpanded.toggle()
                            }
                            .buttonStyle(.plain)
                            .font(.caption2.weight(.medium))
                            .foregroundStyle(.secondary)
                            .accessibilityIdentifier("capture.previewFieldsToggle")
                        }
                    }

                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 220), spacing: 12)], spacing: 12) {
                        ForEach(previewFields(for: preview)) { field in
                            VStack(alignment: .leading, spacing: 4) {
                                Text(field.label)
                                    .font(.caption2.weight(.medium))
                                    .foregroundStyle(.secondary)
                                TextField(field.label, text: model.bindingForPastedField(field))
                                    .textFieldStyle(.roundedBorder)
                                    .accessibilityIdentifier("capture.previewField.\(field.key)")
                            }
                        }
                    }
                }
            }
        }
        .padding(18)
        .background(AppTheme.controlBackground(colorScheme), in: RoundedRectangle(cornerRadius: 22, style: .continuous))
    }

    private func previewFields(for preview: PastedSecretPreview) -> [PastedPreviewField] {
        if previewFieldsExpanded || preview.editableFields.count <= 4 {
            return preview.editableFields
        }
        return Array(preview.editableFields.prefix(4))
    }

    private var titleField: some View {
        TextField("Item title", text: $model.recordTitle)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("entry.title")
    }

    private var usernameField: some View {
        TextField("Username", text: $model.recordUsername)
            .textFieldStyle(.roundedBorder)
            .accessibilityIdentifier("entry.username")
    }

    private var passwordField: some View {
        HStack(spacing: 6) {
            SecureField("Password", text: $model.recordPassword)
                .textFieldStyle(.roundedBorder)
                .accessibilityIdentifier("entry.password")
            if model.recordPassword.isEmpty {
                Button("Generate password", systemImage: "dice") {
                    model.recordPassword = PasswordGenerator.generate()
                }
                .labelStyle(.iconOnly)
                .help("Generate a 24-character password on this device")
                .accessibilityIdentifier("entry.generate")
            }
        }
    }

    private func fieldSection(_ group: (title: String, keys: [String])) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(group.title)
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)

            LazyVGrid(columns: [GridItem(.adaptive(minimum: 200), spacing: 12)], spacing: 12) {
                ForEach(group.keys, id: \.self) { key in
                    let label = model.humanizedFieldName(key)
                    let value = Binding(
                        get: { model.recordFields[key, default: ""] },
                        set: { model.updateField(key, value: $0) }
                    )
                    labeledField(label) {
                        if model.isFieldHidden(key) {
                            SecureField(label, text: value)
                                .textFieldStyle(.roundedBorder)
                                .accessibilityIdentifier("entry.hidden.\(key)")
                        } else {
                            HStack(spacing: 6) {
                                TextField(label, text: value)
                                    .textFieldStyle(.roundedBorder)
                                    .accessibilityIdentifier("entry.field.\(key)")
                                Button("Conceal \(label)", systemImage: "eye.slash") {
                                    model.concealField(key)
                                }
                                .labelStyle(.iconOnly)
                                .help("Keep this value masked and out of shared metadata")
                                .accessibilityIdentifier("entry.conceal.\(key)")
                            }
                        }
                    }
                }
            }
        }
    }

    // MARK: - Two-step verification (TOTP)

    /// Parsed preview of the draft input; nil with non-empty input means the
    /// seed/URI is invalid and saving is blocked.
    private var draftTOTPParsed: TOTPSecret? {
        let trimmed = model.recordTOTPInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        return TOTPSecret.fromUserInput(trimmed)
    }

    private var totpSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Two-step verification (TOTP)")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)

            if model.recordTOTPRemoveRequested {
                HStack {
                    Label("Removing the seed stops code generation", systemImage: "minus.circle")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                    Spacer()
                    Button("Undo") {
                        model.recordTOTPRemoveRequested = false
                    }
                }
            } else if model.recordTOTPInput.isEmpty, let existing = model.recordExistingTOTP {
                HStack(spacing: 12) {
                    Image(systemName: "timer")
                        .foregroundStyle(AppTheme.brand)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Configured — rotates every \(existing.period)s")
                            .font(.callout.weight(.medium))
                        Text("The setup key stays hidden. Removing it stops code generation.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button("Remove", role: .destructive) {
                        model.recordTOTPRemoveRequested = true
                    }
                    .accessibilityIdentifier("entry.totpRemove")
                }
            } else {
                HStack(spacing: 12) {
                    SecureField("Base32 seed or otpauth:// link", text: $model.recordTOTPInput)
                        .font(.system(.callout, design: .monospaced))
                        .textFieldStyle(.roundedBorder)
                        .lineLimit(1...3)
                        .accessibilityIdentifier("entry.totpInput")
                    #if os(iOS)
                    Button {
                        showTOTPScanner = true
                    } label: {
                        Image(systemName: "qrcode.viewfinder")
                    }
                    .buttonStyle(.bordered)
                    .accessibilityLabel("Scan QR code")
                    .accessibilityIdentifier("entry.totpScan")
                    .sheet(isPresented: $showTOTPScanner) {
                        TOTPQRScannerView { uri in
                            model.recordTOTPInput = uri
                            showTOTPScanner = false
                        }
                        .vaultPrivacy()
                    }
                    #endif
                }

                let trimmedInput = model.recordTOTPInput.trimmingCharacters(in: .whitespacesAndNewlines)
                if trimmedInput.isEmpty {
                    Text("Paste the service's base32 seed, or a full otpauth://totp/… link.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                } else if let parsed = draftTOTPParsed {
                    Label(totpSummary(parsed), systemImage: "checkmark.shield")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(AppTheme.brand)
                        .accessibilityIdentifier("entry.totpParsed")
                } else {
                    Label("Enter a valid Base32 key or otpauth:// link", systemImage: "exclamationmark.triangle")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.red)
                        .accessibilityIdentifier("entry.totpInvalid")
                }
            }
        }
        .padding(16)
        .background(AppTheme.controlBackground(colorScheme), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
    }

    private func totpSummary(_ parsed: TOTPSecret) -> String {
        var parts: [String] = []
        if let issuer = parsed.issuer, !issuer.isEmpty {
            parts.append(issuer)
        }
        if let account = parsed.account, !account.isEmpty {
            parts.append(account)
        }
        parts.append("\(parsed.digits) digits · \(parsed.period)s · \(parsed.algorithm.rawValue)")
        return parts.joined(separator: " · ")
    }

    // MARK: - Permissions

    private var permissionSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Permissions")
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)

            Toggle(isOn: $model.recordPermissions.readOnly) {
                Text("Read-only lock")
                    .font(.callout.weight(.medium))
                Text(model.serverEnabled ? "Unlock read-only items in the server dashboard." : "Unlock here before editing or deleting this item.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .toggleStyle(.switch)
            .accessibilityIdentifier("entry.permissionReadOnly")

            Toggle(isOn: $model.recordPermissions.hideSecret) {
                Text("Hidden password")
                    .font(.callout.weight(.medium))
                Text("Allow copying while keeping passwords and codes concealed.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .toggleStyle(.switch)
            .accessibilityIdentifier("entry.permissionHideSecret")

            Toggle(isOn: $model.recordPermissions.requireReauth) {
                Text("Verify identity again")
                    .font(.callout.weight(.medium))
                Text("Require device verification to edit, reveal or copy. MCP clipboard tools will be unavailable.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .toggleStyle(.switch)
            .accessibilityIdentifier("entry.permissionReauth")

            VStack(alignment: .leading, spacing: 6) {
                Text("AI access")
                    .font(.callout.weight(.medium))
                Picker("AI access", selection: $model.recordPermissions.aiAccess) {
                    Text("Deny").tag(AIAccessLevel.none)
                    Text("Metadata").tag(AIAccessLevel.metadata)
                    if !model.serverEnabled || model.recordPermissions.aiAccess == .metadataAndTools {
                        Text("Metadata + tools").tag(AIAccessLevel.metadataAndTools)
                    }
                }
                .labelsHidden()
                .pickerStyle(.segmented)
                .accessibilityIdentifier("entry.aiAccess")
                Text(aiAccessDescription)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
        .padding(16)
        .background(AppTheme.controlBackground(colorScheme), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
    }

    private var aiAccessDescription: String {
        if model.serverEnabled {
            return "Server AI can use permitted metadata when enabled. MCP only reads the local vault."
        }
        if model.recordPermissions.requireReauth && model.recordPermissions.aiAccess == .metadataAndTools {
            return "Only metadata is available to agents while device verification is required."
        }
        switch model.recordPermissions.aiAccess {
        case .none:
            return "The MCP agent cannot see this record at all (default)."
        case .metadata:
            return "Agents can query redacted metadata. Copy tools stay disabled."
        case .metadataAndTools:
            return "Agents can query metadata and copy passwords/codes via the clipboard."
        }
    }

    private var editingContextTags: [String] {
        model.editingSignals
            .filter { $0.category != .secret }
            .sorted { lhs, rhs in
                editingPriority(for: lhs.name) > editingPriority(for: rhs.name)
            }
            .compactMap(renderedSignalTag)
            .prefix(6)
            .map { $0 }
    }

    private func editingPriority(for key: String) -> Int {
        switch key {
        case "url", "endpoint": return 120
        case "host", "brokers": return 110
        case "label", "service": return 100
        case "account", "username": return 90
        case "database", "bucket", "topic", "scope", "project", "vhost": return 80
        case "env", "region", "provider", "engine", "mechanism", "access_key": return 70
        default: return 0
        }
    }

    private func renderedSignalTag(_ signal: VaultSignal) -> String? {
        switch signal.name {
        case "url", "endpoint":
            if let host = URL(string: signal.value)?.host, !host.isEmpty {
                return "url:\(host)"
            }
            return "\(signal.name):\(signal.value)"
        case "service":
            return "label:\(signal.value)"
        case "database":
            return "db:\(signal.value)"
        case "username":
            return "user:\(signal.value)"
        case "access_key":
            return "ak:\(signal.value)"
        default:
            return "\(signal.name):\(signal.value)"
        }
    }
}

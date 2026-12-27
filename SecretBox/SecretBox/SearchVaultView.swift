import SwiftUI

struct SearchVaultView: View {
    @ObservedObject var model: SecretBoxAppModel
    @Environment(\.colorScheme) private var colorScheme
    @FocusState private var isSearchFocused: Bool
    @State private var recordPendingDeletion: VaultRecord?
    @State private var recordPendingAIReference: VaultRecord?

    var body: some View {
        #if os(macOS)
        // Fit the whole split view before positioning the window's trailing
        // toolbar items. Keep the full detail width on larger displays.
        let sidebarMinimum: CGFloat = 220
        let browserMinimum: CGFloat = 320
        let detailMinimum: CGFloat = 400
        let otherColumns = sidebarMinimum + browserMinimum + 2 // two dividers
        GeometryReader { proxy in
            HSplitView {
                vaultSidebar
                    .frame(minWidth: sidebarMinimum, idealWidth: 236, maxWidth: 252)

                itemBrowser
                    .frame(minWidth: browserMinimum, idealWidth: 360, maxWidth: 420)

                itemDetail
                    .frame(minWidth: min(560, max(detailMinimum, proxy.size.width - otherColumns)))
            }
        }
        .frame(minWidth: otherColumns + detailMinimum, minHeight: 420)
        .background(windowBackground)
        .onChange(of: model.searchFocusToken) { _, _ in
            isSearchFocused = true
        }
        #else
        NavigationStack {
            VStack(spacing: 0) {
                filterChips
                Divider()
                itemBrowser
            }
            .navigationTitle("SecretBox")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Lock vault", systemImage: "lock") { model.lock() }
                        .accessibilityIdentifier("toolbar.lock")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        model.beginCreate()
                    } label: {
                        Label("Quick capture", systemImage: "plus")
                    }
                    .accessibilityIdentifier("dashboard.capture")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        Task { await model.runSmartOrganizationNow() }
                    } label: {
                        Label("Organize locally", systemImage: "wand.and.stars")
                    }
                    .disabled(model.serverEnabled)
                    .accessibilityIdentifier("toolbar.organize")
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        model.settingsPresented = true
                    } label: {
                        Label("Settings", systemImage: "slider.horizontal.3")
                    }
                    .accessibilityIdentifier("toolbar.settings")
                }
            }
            .navigationDestination(isPresented: Binding(
                get: { model.selectedSearchRecord != nil },
                set: { if !$0 { model.selectedSearchRecord = nil } }
            )) {
                itemDetail
                    .navigationTitle(model.selectedSearchRecord?.title ?? "Item")
                    .navigationBarTitleDisplayMode(.inline)
            }
        }
        // ToolbarItem(placement: .status) does not render on iPhone — surface
        // the model's status line as a floating capsule instead (copy/save
        // confirmations are part of the smoke-test acceptance chain).
        .overlay(alignment: .bottom) {
            Text(model.statusMessage)
                .font(.caption.weight(.medium))
                .foregroundStyle(.primary)
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .background(.ultraThinMaterial, in: Capsule())
                .clipShape(Capsule())
                .padding(.bottom, 14)
                .frame(maxWidth: 320)
                .allowsHitTesting(false)
                .accessibilityIdentifier("app.status")
                .animation(.easeInOut(duration: 0.2), value: model.statusMessage)
        }
        .onChange(of: model.searchFocusToken) { _, _ in
            isSearchFocused = true
        }
        #endif
    }

    private var windowBackground: some View {
        LinearGradient(
            colors: [
                AppTheme.pageBackground(colorScheme),
                AppTheme.underPageBackground(colorScheme),
            ],
            startPoint: .topLeading,
            endPoint: .bottomTrailing
        )
    }

    private var filterChips: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(SecretBoxAppModel.browserFilters) { filter in
                    Button {
                        model.selectBrowserFilter(filter.id)
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: filter.systemImage)
                                .font(.caption)
                            Text(filter.title)
                                .font(.caption.weight(.medium))
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 8)
                        .background(selectionFill(for: filter.id), in: Capsule())
                        .foregroundStyle(.primary)
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("sidebar.type.\(filter.id)")
                }

                if !model.clusterBrowserSummaries.isEmpty {
                    Divider()
                        .frame(height: 20)

                    Menu {
                        Picker("Cluster sort", selection: $model.clusterBrowserSortMode) {
                            ForEach(ClusterBrowserSortMode.allCases) { mode in
                                Text(mode.title).tag(mode)
                            }
                        }
                    } label: {
                        Image(systemName: "arrow.up.arrow.down")
                            .font(.caption)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 8)
                            .background(Color.accentColor.opacity(0.10), in: Capsule())
                    }
                    .accessibilityIdentifier("sidebar.clusterSortMode")

                    ForEach(model.clusterBrowserSummaries) { cluster in
                        Button {
                            model.browseCluster(model.selectedClusterBrowserID == cluster.id ? nil : cluster.id)
                        } label: {
                            HStack(spacing: 4) {
                                Text(cluster.label)
                                    .font(.caption.weight(.medium))
                                    .lineLimit(1)
                                Text("\(cluster.count)")
                                    .font(.caption2)
                                    .foregroundStyle(.secondary)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 8)
                            .background(sidebarClusterFill(for: cluster.id), in: Capsule())
                            .foregroundStyle(.primary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("sidebar.cluster.\(cluster.id)")
                    }
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
        }
    }

    private var vaultSidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 6) {
                Text("SecretBox")
                    .font(.title2.weight(.semibold))
                Text("Vault")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
            }
            .padding(.horizontal, 18)
            .padding(.top, 18)
            .padding(.bottom, 14)

            Divider()

            ScrollView {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(SecretBoxAppModel.browserFilters) { filter in
                        Button {
                            model.selectBrowserFilter(filter.id)
                        } label: {
                            HStack(spacing: 12) {
                                Image(systemName: filter.systemImage)
                                    .font(.headline)
                                    .frame(width: 30, height: 30)
                                    .background(selectionFill(for: filter.id), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                                VStack(alignment: .leading, spacing: 2) {
                                    Text(filter.title)
                                        .font(.body.weight(model.browserFilterID == filter.id ? .semibold : .regular))
                                    if filter.id == "all" {
                                        Text("\(model.searchResults.isEmpty ? (model.latestSavedRecord == nil ? 0 : 1) : model.searchResults.count) total")
                                            .font(.caption)
                                            .foregroundStyle(.secondary)
                                    }
                                }

                                Spacer()
                            }
                            .foregroundStyle(.primary)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(sidebarRowFill(for: filter.id), in: RoundedRectangle(cornerRadius: 16, style: .continuous))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("sidebar.type.\(filter.id)")
                    }

                    if !model.clusterBrowserSummaries.isEmpty {
                        Divider()
                            .padding(.vertical, 6)

                        HStack(spacing: 8) {
                            Text("Clusters")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                            Spacer()
                            Picker("Cluster sort", selection: $model.clusterBrowserSortMode) {
                                ForEach(ClusterBrowserSortMode.allCases) { mode in
                                    Text(mode.title).tag(mode)
                                }
                            }
                            .pickerStyle(.menu)
                            .labelsHidden()
                            .accessibilityIdentifier("sidebar.clusterSortMode")
                        }
                        .padding(.horizontal, 12)

                        ForEach(model.clusterBrowserSummaries) { cluster in
                            Button {
                                model.browseCluster(model.selectedClusterBrowserID == cluster.id ? nil : cluster.id)
                            } label: {
                                VStack(alignment: .leading, spacing: 4) {
                                    HStack {
                                        Text(cluster.label)
                                            .font(.caption.weight(model.selectedClusterBrowserID == cluster.id ? .semibold : .medium))
                                            .lineLimit(1)
                                        Spacer()
                                        Text("\(cluster.count)")
                                            .font(.caption2)
                                            .foregroundStyle(.secondary)
                                    }

                                    if let highlight = cluster.highlights.first {
                                        Text(highlight)
                                            .font(.caption2)
                                            .foregroundStyle(.secondary)
                                            .lineLimit(2)
                                    }
                                }
                                .foregroundStyle(.primary)
                                .padding(.horizontal, 12)
                                .padding(.vertical, 10)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .background(sidebarClusterFill(for: cluster.id), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                            }
                            .buttonStyle(.plain)
                            .accessibilityIdentifier("sidebar.cluster.\(cluster.id)")
                        }
                    }
                }
                .padding(12)
            }
        }
        .background(sidebarBackground)
    }

    private var sidebarBackground: some View {
        AppTheme.underPageBackground(colorScheme)
    }

    private func selectionFill(for id: String) -> some ShapeStyle {
        model.browserFilterID == id ? Color.accentColor.opacity(0.22) : Color.black.opacity(0.05)
    }

    private func sidebarRowFill(for id: String) -> some ShapeStyle {
        model.browserFilterID == id ? Color.accentColor.opacity(0.14) : Color.clear
    }

    private func sidebarClusterFill(for id: String) -> some ShapeStyle {
        model.selectedClusterBrowserID == id ? Color.accentColor.opacity(0.12) : Color.clear
    }

    private var itemBrowser: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 12) {
                    TextField("Search vault", text: $model.searchQuery)
                        .autocorrectionDisabled()
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        #endif
                        .privacySensitive()
                        .textFieldStyle(.roundedBorder)
                        .focused($isSearchFocused)
                        .accessibilityIdentifier("dashboard.searchField")
                        .onSubmit {
                            Task { await model.searchPasswords() }
                        }

                    Button("Search") {
                        Task { await model.searchPasswords() }
                    }
                    .buttonStyle(.borderedProminent)
                    .accessibilityIdentifier("dashboard.searchButton")
                }

                VStack(alignment: .leading, spacing: 2) {
                    Label(model.activeVaultName, systemImage: model.serverEnabled ? "server.rack" : "lock.shield")
                        .font(.caption)
                        .lineLimit(1)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("dashboard.activeVault")
                    Text(model.browserTitle)
                        .font(.title3.weight(.semibold))
                    Text(model.browserSubtitle)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                tagRow
            }
            .padding(18)

            Divider()

            ScrollView {
                LazyVStack(spacing: 10) {
                    ForEach(model.filteredResults) { record in
                        Button {
                            Task { await model.selectRecord(record) }
                        } label: {
                            VStack(alignment: .leading, spacing: 8) {
                                HStack(alignment: .top) {
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(record.title)
                                            .font(.headline)
                                            .accessibilityIdentifier("results.title.\(record.id)")
                                            .accessibilityLabel(record.title)
                                            .accessibilityValue(record.title)
                                    }
                                    Spacer()
                                }

                                Text(browserDescription(for: record))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(3)

                                if let contextLine = browserContextLine(for: record) {
                                    Text(contextLine)
                                        .font(.caption2)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .padding(14)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(itemRowBackground(isSelected: model.selectedSearchRecord?.id == record.id))
                        }
                        .buttonStyle(.plain)
                        .accessibilityIdentifier("results.row.\(record.id)")
                        .accessibilityLabel(record.title)
                        .accessibilityAddTraits(model.selectedSearchRecord?.id == record.id ? .isSelected : [])
                    }
                }
                .padding(16)
            }
            .scrollDismissesKeyboard(.immediately)
            .overlay {
                if model.filteredResults.isEmpty {
                    if model.searchQuery.isEmpty {
                        ContentUnavailableView {
                            Label("No items", systemImage: "tray")
                        } description: {
                            Text("Use Quick capture to add a credential.")
                        } actions: {
                            if model.serverEnabled {
                                Button("Refresh") { Task { await model.searchPasswords() } }
                            }
                        }
                    } else {
                        ContentUnavailableView {
                            Label("No matches", systemImage: "magnifyingglass")
                        } actions: {
                            Button("Clear search") {
                                model.searchQuery = ""
                                Task { await model.searchPasswords() }
                            }
                        }
                    }
                }
            }
            #if os(macOS)
            Divider()
            Text(model.statusMessage)
                .font(.caption)
                .foregroundStyle(.secondary)
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityIdentifier("app.status")
            #endif
        }
        .background(browserBackground)
    }

    private var browserBackground: some View {
        AppTheme.controlBackground(colorScheme).opacity(0.62)
    }

    private func itemRowBackground(isSelected: Bool) -> some View {
        RoundedRectangle(cornerRadius: 18, style: .continuous)
            .fill(isSelected ? Color.accentColor.opacity(0.14) : AppTheme.pageBackground(colorScheme).opacity(0.9))
            .overlay {
                RoundedRectangle(cornerRadius: 18, style: .continuous)
                    .strokeBorder(Color.black.opacity(isSelected ? 0.10 : 0.05), lineWidth: 1)
            }
    }

    private var itemDetail: some View {
        VStack(spacing: 0) {
            detailHeader
                .padding(.horizontal, 18)
                .padding(.vertical, 12)

            Divider()

            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    detailCard
                }
                .padding(16)
                .frame(maxWidth: .infinity, alignment: .topLeading)
            }
            .scrollDismissesKeyboard(.immediately)
        }
        .background(detailBackground)
    }

    private var detailBackground: some View {
        AppTheme.pageBackground(colorScheme)
    }

    private var detailHeader: some View {
        #if os(macOS)
        ViewThatFits(in: .horizontal) {
            detailActions
            detailActions.labelStyle(.iconOnly)
        }
        #else
        detailActions
            .labelStyle(.iconOnly)
            .controlSize(.large)
        #endif
    }

    private var detailActions: some View {
        HStack(spacing: 8) {
            #if os(macOS)
            quickCaptureButton
            #endif
            Spacer(minLength: 0)
            editButton
            copyAIRefButton
            copyPasswordButton
        }
    }

    private var quickCaptureButton: some View {
        Button("Quick capture") {
            model.beginCreate()
        }
        .buttonStyle(.bordered)
        .accessibilityIdentifier("dashboard.capture")
    }

    @ViewBuilder
    private var editButton: some View {
        if let selectedRecord = detailRecord {
            Button("Edit", systemImage: "pencil") {
                Task {
                    guard await model.requestSecretUse(for: selectedRecord, action: "edit this item") else { return }
                    model.beginEditing(selectedRecord)
                }
            }
            .buttonStyle(.bordered)
            .disabled(selectedRecord.effectivePermissions.readOnly)
            .help("Edit")
            .accessibilityIdentifier("detail.edit")
        }
    }

    @ViewBuilder
    private var copyPasswordButton: some View {
        if let record = detailRecord, let password = record.password {
            Button("Copy password", systemImage: "doc.on.doc") {
                Task {
                    guard await model.requestSecretUse(for: record, action: "copy the password") else { return }
                    model.copyPassword(password)
                }
            }
            .buttonStyle(.borderedProminent)
            .help("Copy password")
            .accessibilityIdentifier("detail.copyPassword")
        }
    }

    /// Copies a redacted `<secretbox-credential>` reference (record id +
    /// metadata, never the plaintext) for pasting into an AI agent chat; the
    /// agent resolves it through the SecretBox MCP server. Records that are
    /// not yet AI-visible get a confirmation dialog first — pasting a
    /// reference the agent cannot see would silently fail. The dialog grants
    /// the least access that makes the reference resolvable (metadata only);
    /// clipboard tools for agents stay off until the user asks for them.
    @ViewBuilder
    private var copyAIRefButton: some View {
        if !model.serverEnabled, let record = detailRecord, record.password != nil {
            Button("Copy AI reference", systemImage: "link") {
                if record.effectivePermissions.aiAccess != .none {
                    model.copyAIReference(for: record)
                } else {
                    recordPendingAIReference = record
                }
            }
            .buttonStyle(.bordered)
            .help("Copy AI reference")
            .accessibilityIdentifier("detail.copyAIRef")
            .confirmationDialog(
                "This record is not shared with AI yet",
                isPresented: Binding(
                    get: { recordPendingAIReference?.id == record.id },
                    set: { if !$0 { recordPendingAIReference = nil } }
                ),
                titleVisibility: .visible
            ) {
                Button("Share metadata only and copy reference") {
                    if model.setAIAccess(id: record.id, level: .metadata) {
                        model.copyAIReference(for: record)
                    }
                    recordPendingAIReference = nil
                }
                Button("Cancel", role: .cancel) {
                    recordPendingAIReference = nil
                }
            } message: {
                Text("Agents will be able to look up this record's redacted metadata — hosts, usernames, tags — so the reference resolves. They will not be able to copy its password. Records not shared with AI are invisible to the MCP agent, and plaintext never enters the conversation.")
            }
        }
    }

    private var detailRecord: VaultRecord? {
        model.selectedSearchRecord ?? (model.serverEnabled ? nil : model.filteredResults.first)
    }

    private var detailCard: some View {
        VStack(alignment: .leading, spacing: 18) {
            if let record = detailRecord {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(record.title)
                            .font(.largeTitle.weight(.semibold))
                            .accessibilityIdentifier("detail.title")
                            .accessibilityLabel(record.title)
                            .accessibilityValue(record.title)
                    }
                    Spacer()
                    if let reason = record.matchReason {
                        Text(reason)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }

                if let cluster = record.clusterLabel, !cluster.isEmpty {
                    Label(cluster, systemImage: "folder")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                        .accessibilityIdentifier("detail.clusterLabel")
                }

                let tags = displayTags(for: record)
                if !tags.isEmpty {
                    FlowTagRow(tags: tags)
                }

                Divider()

                if let user = record.username ?? preferredValue(for: record, names: ["account"]), !user.isEmpty {
                    detailRow("Username", user)
                }

                if let password = record.password {
                    itemSection(title: "Secret") {
                        if record.effectivePermissions.hideSecret {
                            VStack(alignment: .leading, spacing: 4) {
                                detailRow("Password", SecretBoxAppModel.secretMask, monospaced: true)
                                Text("Hidden. You can still copy this password.")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        } else {
                            concealableRow(record, key: "password", label: "Password", value: password)
                        }
                    }
                }

                if let totp = record.totp {
                    itemSection(title: "Two-step verification") {
                        TOTPCodeView(
                            secret: totp,
                            masked: record.effectivePermissions.hideSecret || record.effectivePermissions.requireReauth
                        ) {
                            Task { await model.copyVerificationCode(for: record) }
                        }
                    }
                }

                ForEach(record.groupedFields, id: \.title) { group in
                    let fields = group.fields.filter { field in
                        !field.value.isEmpty && field.key != "source_excerpt"
                            && (field.isSensitive || !["username", "account"].contains(field.key)
                                || (field.key == "account" && record.username != nil))
                    }
                    if !fields.isEmpty {
                        itemSection(title: group.title) {
                            ForEach(fields) { field in
                                if field.isSensitive {
                                    concealableRow(record, key: "field.\(field.key)", label: field.label, value: field.value)
                                } else {
                                    detailRow(field.label, field.value)
                                }
                            }
                        }
                    }
                }

                if !record.notes.isEmpty {
                    itemSection(title: "Notes") {
                        Text(record.notesForDisplay)
                            .textSelection(.enabled)
                    }
                }

                classificationDetails(record)
                Divider()

                itemSection(title: "AI Access") {
                    let aiLevel = record.effectivePermissions.aiAccess
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(aiAccessTitle(aiLevel))
                                .font(.callout.weight(.medium))
                            Text(model.serverEnabled
                                 ? "Server metadata sharing is managed in the editor. MCP only uses the local vault."
                                 : record.effectivePermissions.requireReauth
                                     ? "Device verification prevents MCP clipboard access."
                                     : aiAccessDetail(aiLevel))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        if !model.serverEnabled {
                            Menu {
                                Button("Deny") { model.setAIAccess(id: record.id, level: .none) }
                                Button("Metadata") { model.setAIAccess(id: record.id, level: .metadata) }
                                if !record.effectivePermissions.requireReauth {
                                    Button("Metadata + tools") { model.setAIAccess(id: record.id, level: .metadataAndTools) }
                                }
                            } label: {
                                Text(aiAccessShortLabel(aiLevel))
                            }
                            .fixedSize()
                            .accessibilityIdentifier("detail.aiToggle")
                        }
                    }
                }

                if record.effectivePermissions.readOnly || record.effectivePermissions.hideSecret || record.effectivePermissions.requireReauth {
                    Label(permissionBadgeText(record), systemImage: "lock.shield")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Divider()

                if record.effectivePermissions.readOnly {
                    if model.serverEnabled {
                        Text("Turn off read-only access in the server dashboard before editing.")
                            .font(.callout)
                    } else {
                        Button("Review read-only lock", systemImage: "lock.open") {
                            Task {
                                guard await model.requestSecretUse(for: record, action: "review the read-only lock") else { return }
                                model.beginEditing(record)
                            }
                        }
                    }
                }

                Button("Delete record", role: .destructive) {
                    recordPendingDeletion = record
                }
                .disabled(record.effectivePermissions.readOnly)
                .accessibilityIdentifier("detail.delete")
                .confirmationDialog(
                    "Delete “\(record.name)”?",
                    isPresented: Binding(
                        get: { recordPendingDeletion != nil },
                        set: { if !$0 { recordPendingDeletion = nil } }
                    ),
                    titleVisibility: .visible
                ) {
                    Button("Delete", role: .destructive) {
                        if let id = recordPendingDeletion?.id {
                            Task { await model.deleteConfirmedRecord(id: id) }
                        }
                        recordPendingDeletion = nil
                    }
                    Button("Cancel", role: .cancel) {
                        recordPendingDeletion = nil
                    }
                } message: {
                    Text(model.deletionNotice)
                }
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    Text("No item selected")
                        .font(.title3.weight(.semibold))
                    Text("Pick an item from the browser, or create a new one from the detail header.")
                        .foregroundStyle(.secondary)
                }
            }
        }
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .background(detailSectionBackground)
    }

    private var detailSectionBackground: some View {
        RoundedRectangle(cornerRadius: 24, style: .continuous)
            .fill(AppTheme.controlBackground(colorScheme).opacity(0.84))
            .overlay {
                RoundedRectangle(cornerRadius: 24, style: .continuous)
                    .strokeBorder(AppTheme.border(colorScheme), lineWidth: 1)
            }
    }

    private var tagRow: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(model.displayedTags, id: \.self) { tag in
                    Text(tag)
                        .font(.caption.weight(.medium))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(AppTheme.pageBackground(colorScheme).opacity(0.95), in: Capsule())
                }
            }
        }
        .frame(height: 32)
    }

    private func itemSection<Content: View>(title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(title)
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
            content()
        }
    }

    private func detailRow(_ key: String, _ value: String, monospaced: Bool = false) -> some View {
        HStack(alignment: .top, spacing: 18) {
            Text(key)
                .font(.callout)
                #if os(macOS)
                .frame(width: 112, alignment: .leading)
                #else
                .frame(maxWidth: 84, alignment: .leading)
                #endif
                .foregroundStyle(.secondary)
            if monospaced && value == SecretBoxAppModel.secretMask {
                Text(value)
                    .font(.system(.body, design: .monospaced))
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .accessibilityLabel("Concealed")
            } else if monospaced {
                Text(value)
                    .font(.system(.body, design: .monospaced))
                    .privacySensitive()
                    .textSelection(.enabled)
            } else {
                Text(value)
                    .textSelection(.enabled)
            }
            Spacer()
        }
    }

    /// A secret-class value — the password, or a field flagged hidden — stays
    /// masked until the user asks to see it, so a shared screen or a passing
    /// glance shows nothing. The masking and its re-auth gate live in the model
    /// (`toggleSecretReveal`), where they are unit-tested.
    private func concealableRow(_ record: VaultRecord, key: String, label: String, value: String) -> some View {
        let revealed = model.isSecretRevealed(record, key: key)
        return HStack(alignment: .firstTextBaseline, spacing: 12) {
            detailRow(label, model.displayedSecret(record, key: key, value: value), monospaced: true)
            if !record.effectivePermissions.hideSecret {
                Button(revealed ? "Hide" : "Show") {
                    Task { await model.toggleSecretReveal(record, key: key, label: label) }
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("detail.reveal.\(key)")
            }
        }
    }

    @ViewBuilder
    private func classificationDetails(_ record: VaultRecord) -> some View {
        let schema = clusterSchemaRows(for: record)
        let context = signalRows(for: record)
        if !schema.isEmpty || !context.isEmpty {
            DisclosureGroup("Classification details") {
                VStack(alignment: .leading, spacing: 12) {
                    if !schema.isEmpty {
                        itemSection(title: "Cluster") {
                            ForEach(schema, id: \.key) { row in
                                detailRow(row.label, row.value)
                            }
                        }
                    }
                    if !context.isEmpty {
                        itemSection(title: "Detected context") {
                            ForEach(context, id: \.key) { row in
                                detailRow(row.label, row.value)
                            }
                        }
                    }
                }
                .padding(.top, 8)
            }
            .font(.callout)
            .id(record.id)
        }
    }

    private func aiAccessTitle(_ level: AIAccessLevel) -> String {
        switch level {
        case .none: return "Not shared with AI"
        case .metadata: return "Metadata only"
        case .metadataAndTools: return "Shared with AI"
        }
    }

    private func aiAccessDetail(_ level: AIAccessLevel) -> String {
        switch level {
        case .none: return "The MCP agent cannot see this record at all."
        case .metadata: return "Agents can query redacted metadata; copy tools stay disabled."
        case .metadataAndTools: return "Agents can query metadata and copy passwords/codes via the clipboard."
        }
    }

    private func aiAccessShortLabel(_ level: AIAccessLevel) -> String {
        switch level {
        case .none: return "Deny"
        case .metadata: return "Metadata"
        case .metadataAndTools: return "Metadata + tools"
        }
    }

    private func permissionBadgeText(_ record: VaultRecord) -> String {
        var badges: [String] = []
        let permissions = record.effectivePermissions
        if permissions.readOnly { badges.append("Read-only") }
        if permissions.hideSecret { badges.append("Hidden password") }
        if permissions.requireReauth { badges.append("Re-auth required") }
        return badges.joined(separator: " · ")
    }

    private func browserDescription(for record: VaultRecord) -> String {
        if let summary = browserSchemaSummary(for: record) {
            return summary
        }
        if let summary = signalSummary(for: record) {
            return summary
        }
        return record.notesForDisplay
    }

    private func signalSummary(for record: VaultRecord) -> String? {
        let parts = [
            preferredValue(for: record, names: ["label", "service"]),
            preferredValue(for: record, names: ["host", "url", "endpoint", "brokers"]),
            preferredValue(for: record, names: ["database", "bucket", "topic", "scope", "vhost"]),
            preferredValue(for: record, names: ["env"])
        ].compactMap { $0 }

        guard !parts.isEmpty else { return nil }
        return parts.joined(separator: " / ")
    }

    private func browserContextLine(for record: VaultRecord) -> String? {
        var parts: [String] = []
        if let clusterLabel = record.clusterLabel, !clusterLabel.isEmpty {
            parts.append(clusterLabel)
        }
        parts.append(contentsOf: displayTags(for: record).prefix(3))
        guard !parts.isEmpty else { return nil }
        return parts.joined(separator: " · ")
    }

    private func browserSchemaSummary(for record: VaultRecord) -> String? {
        let schema = record.clusterSchemaDefinition
        let summaryParts = schema.fields.compactMap { field -> String? in
            guard let value = preferredValue(for: record, names: field.keys), !value.isEmpty else { return nil }
            return "\(field.label): \(value)"
        }

        guard !summaryParts.isEmpty else { return nil }
        return Array(summaryParts.prefix(3)).joined(separator: "  ·  ")
    }

    private func clusterSchemaRows(for record: VaultRecord) -> [(key: String, label: String, value: String)] {
        var rows: [(key: String, label: String, value: String)] = []
        if let clusterLabel = record.clusterLabel, !clusterLabel.isEmpty {
            rows.append(("cluster", "Cluster", clusterLabel))
        }
        if let confidence = record.clusterConfidence {
            rows.append(("confidence", "Confidence", "\(Int(confidence * 100))%"))
        }

        let schema = record.clusterSchemaDefinition
        for field in schema.fields {
            if let value = preferredValue(for: record, names: field.keys) {
                rows.append((field.keys.first ?? field.label.lowercased(), field.label, value))
            }
        }
        return rows
    }

    private func displayTags(for record: VaultRecord) -> [String] {
        let signals = record.visibleSignals
        if !signals.isEmpty {
            return Array(prioritizedSignals(for: signals).compactMap(renderedSignalTag).prefix(4))
        }
        return Array(record.tags.prefix(4))
    }

    private func signalRows(for record: VaultRecord) -> [(key: String, label: String, value: String)] {
        let orderedKeys = ["label", "service", "url", "endpoint", "host", "brokers", "database", "bucket", "topic", "scope", "env", "region", "provider"]
        return orderedKeys.compactMap { key in
            guard let value = preferredValue(for: record, names: [key]), !value.isEmpty else { return nil }
            return (key, humanized(key), value)
        }
    }

    private func preferredValue(for record: VaultRecord, names: [String]) -> String? {
        record.visibleValue(for: names)
    }

    private func prioritizedSignals(for signals: [VaultSignal]) -> [VaultSignal] {
        let priority: [String: Int] = [
            "url": 120, "endpoint": 120, "host": 115, "brokers": 110,
            "label": 105, "service": 105, "account": 95,
            "database": 90, "bucket": 90, "topic": 90, "scope": 85, "project": 85, "vhost": 85,
            "env": 80, "region": 75, "provider": 75, "engine": 70, "mechanism": 65,
            "username": 60, "access_key": 55
        ]
        return signals
            .filter { $0.category != .secret }
            .sorted { lhs, rhs in
                let lp = priority[lhs.name, default: 0]
                let rp = priority[rhs.name, default: 0]
                if lp != rp { return lp > rp }
                return lhs.name < rhs.name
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

    private func humanized(_ key: String) -> String {
        key
            .replacingOccurrences(of: "_", with: " ")
            .split(separator: " ")
            .map { $0.capitalized }
            .joined(separator: " ")
    }
}

private struct FlowTagRow: View {
    let tags: [String]

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(Array(tags.enumerated()), id: \.offset) { _, tag in
                    Text(tag)
                        .font(.caption.weight(.medium))
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(Color.accentColor.opacity(0.12), in: Capsule())
                }
            }
        }
        .fixedSize(horizontal: false, vertical: true)
    }
}

/// Keep the button outside the ticking content so a timer update during
/// a press cannot replace its action. Snapshots supply a fixed date.
struct TOTPCodeView: View {
    let secret: TOTPSecret
    var date: Date? = nil
    var masked: Bool = false
    var onCopy: () -> Void

    var body: some View {
        HStack(spacing: 16) {
            ticking { now in
                let code = masked ? nil : TOTPEngine.code(for: secret, at: now)
                let remaining = TOTPEngine.secondsRemaining(period: secret.period, at: now)
                VStack(alignment: .leading, spacing: 4) {
                    Text(formattedCode(code ?? String(repeating: "–", count: min(8, max(6, secret.digits)))))
                        .font(.system(size: 28, weight: .semibold, design: .monospaced))
                        .kerning(3)
                        .foregroundStyle(masked ? Color.secondary : Color.primary)
                        .privacySensitive()
                        .accessibilityIdentifier("detail.totpCode")
                    Text(codeSubtitle(remaining: remaining))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            Spacer()
            Button(action: onCopy) {
                ZStack {
                    ticking { now in
                        let remaining = TOTPEngine.secondsRemaining(period: secret.period, at: now)
                        Circle()
                            .trim(from: 0, to: CGFloat(remaining) / CGFloat(max(1, secret.period)))
                            .stroke(remaining <= 5 ? Color.red : AppTheme.brand,
                                    style: StrokeStyle(lineWidth: 3, lineCap: .round))
                            .rotationEffect(.degrees(-90))
                            .animation(.linear(duration: 1), value: remaining)
                    }
                    .allowsHitTesting(false)
                    Image(systemName: "doc.on.doc")
                        .font(.system(size: 15, weight: .semibold))
                }
                .frame(width: 44, height: 44)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Copy verification code")
            .accessibilityIdentifier("detail.totpCopy")
        }
    }

    @ViewBuilder
    private func ticking<Content: View>(@ViewBuilder content: @escaping (Date) -> Content) -> some View {
        if let date {
            content(date)
        } else {
            TimelineView(.periodic(from: .now, by: 1)) { context in
                content(context.date)
            }
        }
    }

    /// "123 456" — split the digits in the middle for readability.
    private func formattedCode(_ code: String) -> String {
        guard !masked else { return String(repeating: "•", count: code.count) }
        guard code.count > 3 else { return code }
        let midpoint = code.count / 2 + code.count % 2
        return "\(code.prefix(midpoint)) \(code.suffix(code.count - midpoint))"
    }

    private func codeSubtitle(remaining: Int) -> String {
        var parts: [String] = []
        if let issuer = secret.issuer, !issuer.isEmpty { parts.append(issuer) }
        if let account = secret.account, !account.isEmpty { parts.append(account) }
        parts.append("Refreshes in \(remaining)s")
        return parts.joined(separator: " · ")
    }
}

import AppKit
import SwiftUI

// Preferences one page at a time, as the Mac's own Settings are (look2.js prefsPages, web/app.js
// PREF_GROUPS): the pages down the left under their groups with a search at the top, the one that's
// open beside it. The connected devices and the browser extension have a page of their own.

enum PrefPage: String, CaseIterable, Identifiable, Hashable {
    case account, devices, mac
    case goals, counts, review, reader, days
    case appearance, sidebar, keyboard
    case phone, podcasts, hardcover, newsletters, email, anilist, readerapps
    case ai, tags, imports = "import", feedback

    var id: String { rawValue }

    static let groups: [(String?, [PrefPage])] = [
        (nil, [.account, .devices, .mac]),
        ("Reading", [.goals, .counts, .review, .reader, .days]),
        ("Look", [.appearance, .sidebar, .keyboard]),
        ("Connections", [.phone, .podcasts, .hardcover, .newsletters, .email, .anilist, .readerapps]),
        ("More", [.ai, .tags, .imports, .feedback]),
    ]

    /// A page by its name, or by an older one: Settings' tabs before the pages, and the web's #prefs/<name>.
    init(asked: String?) {
        let old = ["general": "mac", "reading": "reader", "connections": "phone", "keys": "keyboard", "digest": "email",
                   "appear": "appearance", "look": "appearance", "gra": "readerapps", "al": "anilist", "fb": "feedback"]
        let k = asked ?? ""
        self = PrefPage(rawValue: old[k] ?? k) ?? .account
    }

    var name: String {
        switch self {
        case .account: "Account"
        case .devices: "Devices & extension"
        case .mac: "This Mac"
        case .goals: "Goals"
        case .counts: "What counts"
        case .review: "Daily review"
        case .reader: "Reader"
        case .days: "Days"
        case .appearance: "Appearance"
        case .sidebar: "Sidebar"
        case .keyboard: "Keyboard"
        case .phone: "Phone"
        case .podcasts: "Podcasts"
        case .hardcover: "Hardcover"
        case .newsletters: "Newsletters"
        case .email: "Morning email"
        case .anilist: "AniList"
        case .readerapps: "Reader apps"
        case .ai: "AI"
        case .tags: "Library tags"
        case .imports: "Import"
        case .feedback: "Feedback"
        }
    }

    var icon: String {
        switch self {
        case .account: "person.fill"
        case .devices: "laptopcomputer.and.iphone"
        case .mac: "desktopcomputer"
        case .goals: "target"
        case .counts: "checkmark"
        case .review: "rectangle.stack.fill"
        case .reader: "book.fill"
        case .days: "calendar"
        case .appearance: "circle.lefthalf.filled"
        case .sidebar: "sidebar.left"
        case .keyboard: "keyboard.fill"
        case .phone: "iphone"
        case .podcasts: "mic.fill"
        case .hardcover: "book.closed.fill"
        case .newsletters: "envelope.fill"
        case .email: "sun.horizon.fill"
        case .anilist: "books.vertical.fill"
        case .readerapps: "dot.radiowaves.up.forward"
        case .ai: "sparkles"
        case .tags: "tag.fill"
        case .imports: "square.and.arrow.down.fill"
        case .feedback: "exclamationmark.bubble.fill"
        }
    }

    /// The mockup's colours, one a page.
    var colour: Color {
        let h: UInt32 = switch self {
        case .account, .keyboard: 0x6e6e73
        case .devices: 0x3a7bd5
        case .mac: 0x4f6f8f
        case .goals, .ai: 0x2b4c8c
        case .counts, .tags: 0x5a8f5c
        case .review: 0xc08a2c
        case .reader: 0x8a4f6a
        case .days: 0xc0563a
        case .appearance: 0x7d5bbf
        case .sidebar, .imports: 0x4f6f8f
        case .phone: 0x3f8f5f
        case .podcasts: 0x9a4fb0
        case .hardcover: 0x5c4b3a
        case .newsletters: 0x2f8a8a
        case .email: 0xd0882a
        case .anilist: 0x2f6fb0
        case .readerapps: 0x3a3a3c
        case .feedback: 0xb0503f
        }
        return Color(red: Double(h >> 16 & 0xff) / 255, green: Double(h >> 8 & 0xff) / 255, blue: Double(h & 0xff) / 255)
    }

    /// What's on the page, for the search (the page's own search: a page shows when its name or
    /// anything on it has the words).
    var words: String {
        switch self {
        case .account: "username password other browsers sign out address signed in"
        case .devices: "connected devices kindle phone mac android safari browser extension token disconnect"
        case .mac: "menu bar minutes notifications new posts alerts offline no connection waiting"
        case .goals: "goals ring target minutes pages books days streak highlights reviews presets start from"
        case .counts: "what counts reading time kindle books manga audiobooks articles paper videos podcasts"
        case .review: "daily review highlights a day flashcards"
        case .reader: "read aloud voice speed articles archive later next feed lets go unseen"
        case .days: "home time zone days"
        case .appearance: "appearance themes light dark mode rooms wood rustic gothic cyber"
        case .sidebar: "sidebar full mini hidden pinned pins under feed"
        case .keyboard: "keyboard shortcuts keys"
        case .phone: "phone nudge tasker widget token shared"
        case .podcasts: "podcasts antennapod sync password transcribe episodes"
        case .hardcover: "hardcover progress reading want to read"
        case .newsletters: "newsletters emails senders proton"
        case .email: "morning email digest proton send"
        case .anilist: "anilist manga client connect sign-in"
        case .readerapps: "reader apps rss google reader api server password"
        case .ai: "ai model summaries tags ready questions ask what daf asks prompts"
        case .tags: "library tags rename merge remove tidy"
        case .imports: "import instapaper readwise raindrop pocket opml file"
        case .feedback: "feedback send bug idea problem"
        }
    }

    func matches(_ q: String) -> Bool {
        let t = q.trimmingCharacters(in: .whitespaces)
        if t.isEmpty { return true }
        let hay = name + " " + words
        return t.split(separator: " ").allSatisfy { hay.localizedCaseInsensitiveContains($0) }
    }
}

/// A page's icon, white on its colour, as the Mac's Settings draw theirs.
struct PrefIcon: View {
    let page: PrefPage
    var body: some View {
        Image(systemName: page.icon)
            .font(.system(size: 11, weight: .semibold))
            .foregroundStyle(.white)
            .frame(width: 20, height: 20)
            .background(page.colour.gradient, in: RoundedRectangle(cornerRadius: 5, style: .continuous))
    }
}

/// Settings: the pages down the left, one open beside them.
struct PrefsView: View {
    @Environment(AppModel.self) private var model
    @AppStorage("prefsTab") private var tab = "account"
    @State private var q = ""

    private var page: PrefPage { PrefPage(asked: tab) }

    private var shown: [(String?, [PrefPage])] {
        PrefPage.groups.map { ($0.0, $0.1.filter { $0.matches(q) }) }.filter { !$0.1.isEmpty }
    }

    var body: some View {
        NavigationSplitView {
            List(selection: Binding(get: { Optional(page) }, set: { if let p = $0 { tab = p.rawValue } })) {
                ForEach(Array(shown.enumerated()), id: \.offset) { _, g in
                    if let name = g.0 {
                        Section(name) { rows(g.1) }
                    } else {
                        Section { rows(g.1) }
                    }
                }
            }
            .searchable(text: $q, placement: .sidebar, prompt: "Search")
            .navigationSplitViewColumnWidth(min: 200, ideal: 220, max: 260)
            .toolbar(removing: .sidebarToggle)
            .overlay {
                if shown.isEmpty { Text("No Results").font(.callout).foregroundStyle(.secondary) }
            }
        } detail: {
            pageView(page)
                .id(page)
                .navigationTitle(page.name)
        }
        .frame(width: 800, height: 660)
        .onChange(of: q) { _, now in
            // the open page steps aside for the first one with the words
            let hits = PrefPage.groups.flatMap(\.1).filter { $0.matches(now) }
            if let first = hits.first, !hits.contains(page) { tab = first.rawValue }
        }
    }

    private func rows(_ pages: [PrefPage]) -> some View {
        ForEach(pages) { p in
            Label { Text(p.name) } icon: { PrefIcon(page: p) }.tag(p)
        }
    }

    @ViewBuilder private func pageView(_ p: PrefPage) -> some View {
        switch p {
        case .account: AccountPrefs()
        case .devices: DevicesPrefs()
        case .mac: ThisMacPrefs()
        case .goals: GoalsPrefs()
        case .counts: CountsPrefs()
        case .review: ReviewPrefs()
        case .reader: ReaderPrefs()
        case .days: DaysPrefs()
        case .appearance: AppearancePrefs()
        case .sidebar: SidebarPrefs()
        case .keyboard: KeyboardPrefs()
        case .phone, .podcasts, .hardcover, .email: ConnectionsPrefs(page: p)
        case .newsletters: Form { NewslettersSection() }.formStyle(.grouped)
        case .anilist: Form { AniListSection() }.formStyle(.grouped)
        case .readerapps: Form { ReaderAppsSection() }.formStyle(.grouped)
        case .ai: AIPrefs()
        case .tags: TagsPrefs()
        case .imports: ImportPrefs()
        case .feedback: FeedbackPrefs()
        }
    }

    /// How long the Feed keeps what's unseen, as the page offers it (and whatever's set now).
    static func windows(_ now: Int) -> [(Int, String)] {
        let w = [(7, "a week"), (14, "2 weeks"), (21, "3 weeks"), (30, "a month"), (60, "2 months"), (90, "3 months"), (180, "6 months"), (365, "a year"), (3650, "never")]
        return w.contains { $0.0 == now } ? w : (w + [(now, "\(now) days")]).sorted { $0.0 < $1.0 }
    }

    static func zones(_ now: String?) -> [String] {
        var z = ["America/Phoenix", "Asia/Jerusalem"]
        for x in [now, TimeZone.current.identifier].compactMap({ $0 }) where !z.contains(x) { z.append(x) }
        return z
    }

    /// Kokoro's voices as the page names them: "Heart · American woman".
    static let kinds = ["af", "am", "bf", "bm"]
    static func voiceName(_ id: String) -> String {
        let kind = ["af": "American woman", "am": "American man", "bf": "British woman", "bm": "British man"][String(id.prefix(2))]
        let name = id.split(separator: "_").last.map { $0.prefix(1).uppercased() + $0.dropFirst() } ?? id
        return kind.map { name + " · " + $0 } ?? name
    }
}

/// A page of Daf's own settings (/api/settings): they're loaded with the page, and a change goes up at once.
struct SettingsForm<Content: View>: View {
    @Environment(AppModel.self) private var model
    @State private var s: J?
    let content: (J, @escaping ([String: Any]) -> Void) -> Content

    init(@ViewBuilder _ content: @escaping (J, @escaping ([String: Any]) -> Void) -> Content) { self.content = content }

    var body: some View {
        Form {
            if let s { content(s, put) } else { ProgressView() }
        }
        .formStyle(.grouped)
        .task { s = try? await API.shared.json("/api/settings") }
    }

    private func put(_ change: [String: Any]) {
        guard var raw = s?.raw else { return }
        for (k, v) in change { raw[k] = v }
        s = J(raw)
        Task {
            do { try await API.shared.send("PUT", "/api/settings", change) } catch { model.error = error.localizedDescription }
        }
    }
}

// MARK: the pages

/// This Mac: the menu bar, the feeds' notifications, and what's kept for no connection.
struct ThisMacPrefs: View {
    @AppStorage("menuBar") private var menuBar = MenuBarSetting.byDefault
    @AppStorage("keepOffline") private var keepOffline = true
    @State private var alerts = FeedNews.shared.on

    var body: some View {
        Form {
            Section("Menu bar") {
                Toggle("Today's minutes", isOn: $menuBar)
            }
            Section("Notifications") {
                Toggle("New posts in the feeds I choose", isOn: Binding(get: { alerts }, set: { on in
                    alerts = on
                    if on { Task { await FeedNews.shared.enable() } } else { FeedNews.shared.disable() }
                }))
            }
            Section("With no connection") {
                Toggle("Keep the Inbox, Later and the nightstand's books", isOn: $keepOffline)
                if !Outbox.shared.ops.isEmpty {
                    LabeledContent("Waiting to go to Daf", value: plural(Outbox.shared.ops.count, "change"))
                }
            }
        }
        .formStyle(.grouped)
    }
}

/// Daily review: how many highlights, and how many new flashcards.
struct ReviewPrefs: View {
    var body: some View {
        SettingsForm { s, put in
            Section {
                Stepper("Highlights a day: \(s.i("review_size") ?? 5)", value: Binding(get: { s.i("review_size") ?? 5 }, set: { put(["review_size": $0]) }), in: 1...20)
                Stepper("New flashcards a day: \(s.i("cards_per_day") ?? 5)", value: Binding(get: { s.i("cards_per_day") ?? 5 }, set: { put(["cards_per_day": $0]) }), in: 0...30)
            }
        }
    }
}

/// Reader: the voice that reads aloud and its speed, what Archive and Later do next, and how long the Feed keeps what's unseen.
struct ReaderPrefs: View {
    @AppStorage("autoAdvance") private var autoAdvance = true
    @State private var voices: [String] = []

    var body: some View {
        SettingsForm { s, put in
            Section("Read aloud") {
                if !voices.isEmpty {
                    Picker("Voice", selection: Binding(get: { s.s("tts_voice") ?? "af_heart" }, set: { put(["tts_voice": $0]) })) {
                        ForEach(voices, id: \.self) { v in Text(PrefsView.voiceName(v)).tag(v) }
                    }
                }
                LabeledContent("Speed") {
                    Slider(value: Binding(get: { s.d("tts_speed") ?? 1 }, set: { v in put(["tts_speed": (v * 20).rounded() / 20]) }), in: 0.5...2, step: 0.05)
                        .frame(width: 200)
                    Text(String(format: "%.2f×", s.d("tts_speed") ?? 1)).monospacedDigit().frame(width: 50)
                }
            }
            Section("Articles") {
                Toggle("After Archive or Later, open the next one", isOn: $autoAdvance)
            }
            Section("The Feed") {
                Picker("Lets go of what's unseen after", selection: Binding(get: { s.i("feed_expire_days") ?? 30 }, set: { put(["feed_expire_days": $0]) })) {
                    ForEach(PrefsView.windows(s.i("feed_expire_days") ?? 30), id: \.0) { w in Text(w.1).tag(w.0) }
                }
            }
        }
        .task {
            let all = (try? await API.shared.json("/api/voices"))?.strings("voices") ?? []
            voices = all.filter { $0.range(of: "^[ab][fm]_[a-z]+$", options: .regularExpression) != nil }
                .sorted { (PrefsView.kinds.firstIndex(of: String($0.prefix(2))) ?? 9, $0) < (PrefsView.kinds.firstIndex(of: String($1.prefix(2))) ?? 9, $1) }
        }
    }
}

/// Days: the home time zone, which decides when a day starts and ends.
struct DaysPrefs: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        SettingsForm { s, put in
            Section {
                Picker("Home time zone", selection: Binding(get: { s.s("home_tz") ?? TimeZone.current.identifier }, set: { z in
                    put(["home_tz": z])
                    model.say("Days now follow " + z)
                    model.reload()
                })) {
                    ForEach(PrefsView.zones(s.s("home_tz")), id: \.self) { Text($0).tag($0) }
                }
            }
        }
    }
}

/// Sidebar: full, mini or hidden on this Mac, what's pinned (for every device), and what's under Feed.
struct SidebarPrefs: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Form {
            Section {
                Picker("On this Mac", selection: Binding(get: { Side.shared.mode }, set: { Side.shared.mode = $0 })) {
                    ForEach(Side.modes, id: \.0) { Text($0.1).tag($0.0) }
                }
                .pickerStyle(.segmented)
            }
            Section("Pinned") {
                let pins = Side.shared.pins(model.today?.o("settings"))
                ForEach(Side.pinnable, id: \.0) { p in
                    Toggle(p.1, isOn: Binding(get: { pins.contains(p.0) }, set: { on in
                        Task { await Side.shared.setPins(on ? pins + [p.0] : pins.filter { $0 != p.0 }) }
                    }))
                }
            }
            FeedPinsSettings()
        }
        .formStyle(.grouped)
    }
}

/// Keyboard: the keys, each beside what it does; the menus' own can be changed in the Mac's Settings.
struct KeyboardPrefs: View {
    var body: some View {
        Form {
            ForEach(ShortcutsSheet.groups, id: \.0) { g in
                Section(g.0) {
                    ForEach(g.1, id: \.0) { k in
                        LabeledContent(k.1) { Text(k.0).font(.callout.monospaced()) }
                    }
                }
            }
            Section {
                HStack {
                    Spacer()
                    Button("App Shortcuts…") {
                        if let u = URL(string: "x-apple.systempreferences:com.apple.Keyboard-Settings.extension") { NSWorkspace.shared.open(u) }
                    }
                }
            }
        }
        .formStyle(.grouped)
    }
}

/// Feedback: Send Feedback, and what went before with its issue.
struct FeedbackPrefs: View {
    @Environment(AppModel.self) private var model
    @State private var sent: [J] = []
    @State private var writing = false

    var body: some View {
        Form {
            Section {
                HStack { Spacer(); Button("Send Feedback…") { writing = true } }
            }
            if !sent.isEmpty {
                Section("Sent") {
                    ForEach(sent, id: \.self) { f in
                        LabeledContent {
                            if let i = f.s("issue"), let u = URL(string: i) { Link("#" + (i.split(separator: "/").last.map(String.init) ?? ""), destination: u) }
                            else if f.s("error") != nil { Text("Waiting for GitHub").foregroundStyle(.secondary) }
                        } label: {
                            Text(String((f.s("text") ?? "").split(separator: "\n").first ?? "").prefix(120))
                            Text(TodayView.ago(f.d("at")))
                        }
                    }
                }
            }
        }
        .formStyle(.grouped)
        .task { await load() }
        .sheet(isPresented: $writing, onDismiss: { Task { await load() } }) { FeedbackSheet().environment(model) }
    }

    private func load() async { sent = (try? await API.shared.json("/api/feedback"))?.a("feedback") ?? [] }
}

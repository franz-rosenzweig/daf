import AppKit
import SwiftUI

/// Where the manga Sources page is (web/msources.js's #msrc routes).
enum SrcNav: Hashable {
    case home                                       // the series I follow, the sources, what's downloading
    case ext                                        // repos, extensions, languages, 18+, new chapters downloaded
    case source(String, kind: String, q: String)    // a source's popular or latest series, or a search in it
    case find(String)                               // one search through every source
    case series(Int)                                // a series and its chapters

    /// From the page's route after "msrc/": ext, s/<source>[/latest|/search/<q>], find/<q>, m/<series>.
    init(route p: [String]) {
        switch p.first {
        case "ext": self = .ext
        case "s" where p.count > 1:
            self = .source(p[1], kind: p.count > 2 && p[2] == "search" ? "search" : p.count > 2 && p[2] == "latest" ? "latest" : "popular",
                           q: p.count > 3 && p[2] == "search" ? p[3...].joined(separator: "/") : "")
        case "find" where p.count > 1: self = .find(p[1...].joined(separator: "/"))
        case "m" where p.count > 1 && Int(p[1]) != nil: self = .series(Int(p[1])!)
        default: self = .home
        }
    }
}

extension Notification.Name {
    /// A manga volume or chapter was closed (its id): a source's series page shows where I got to.
    static let dafMangaClosed = Notification.Name("dafMangaClosed")
}

/// Manga Sources (daf/msources.py): Mihon/Tachiyomi extensions, run by the engine beside Daf, with every
/// screen here. Repos are added by their address, extensions installed from them; each gives a source to
/// browse and search; a series' chapters are read in the manga reader (as src-<chapter>), downloaded into
/// Komga's Sources library (so the Kindle has them), followed for new chapters.
@MainActor
@Observable
final class Msrc {
    static let shared = Msrc()

    var home: J?
    var homeError: String?
    var ext: J?
    var extError: String?
    /// Extensions being installed, updated or removed now.
    var busy: Set<String> = []
    /// The series on screen, and its chapters (oldest first, as the engine orders them).
    var series: J?
    var chapters: [J] = []
    var seriesError: String?
    /// Its chapters in the engine's download queue, by id; and the ones just asked for, which may not be in it yet.
    var dl: [Int: J] = [:]
    @ObservationIgnored var asked: [Int: Date] = [:]
    var newest = UserDefaults.standard.object(forKey: "msrcNewest") as? Bool ?? true {
        didSet { UserDefaults.standard.set(newest, forKey: "msrcNewest") }
    }
    /// Asked of the series page by the ⋯ menu: a question first (Delete Downloads, Mark All Unread), the AniList link.
    var confirm: String?
    var askAniList = false

    /// Chapters chosen to act on together (Finder's way: click, ⌘-click, shift-click).
    let picks = Picks()

    /// How many series a page of a source or a search showed, by its place (for the self-test).
    @ObservationIgnored var seen: [SrcNav: Int] = [:]

    var sources: [J] { home?.a("sources") ?? [] }
    func source(_ id: String) -> J? { sources.first { $0.s("id") == id } }

    // MARK: talking to Daf

    /// An answer not kept on this Mac: a source's pages and searches change, and can take a minute.
    static func get(_ path: String) async throws -> J {
        var r = URLRequest(url: API.shared.url(path))
        r.timeoutInterval = 300
        r.cachePolicy = .reloadIgnoringLocalCacheData
        let (data, response) = try await API.shared.slowSession.data(for: r)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        let parsed = try? JSONSerialization.jsonObject(with: data)
        guard (200..<300).contains(status), let j = J(parsed) else {
            throw APIError(status: status, message: ((parsed as? [String: Any])?["detail"] as? String) ?? "Daf answered \(status).")
        }
        return j
    }

    @discardableResult
    static func send(_ method: String, _ path: String, _ body: [String: Any]? = nil) async throws -> J? {
        J(try await API.shared.send(method, path, body, slow: true))
    }

    private func fail(_ e: Error) { AppModel.shared.error = e.localizedDescription }

    // MARK: home

    func loadHome() async {
        do { home = try await API.shared.json("/api/msrc"); homeError = nil }
        catch { homeError = error.localizedDescription }
    }

    /// While something downloads, the queue every 2.5 s; when it's done, the page again (the counts).
    func pollHome() async {
        while !Task.isCancelled, !(home?.o("queue")?.a("items") ?? []).isEmpty {
            try? await Task.sleep(nanoseconds: 2_500_000_000)
            guard !Task.isCancelled, var raw = home?.raw, let q = try? await Self.get("/api/msrc/downloads") else { continue }
            if q.a("items").isEmpty { await loadHome(); return }
            raw["queue"] = q.raw
            home = J(raw)
        }
    }

    func checkNew() async {
        do { try await Self.send("POST", "/api/msrc/check"); AppModel.shared.say("Checking for new chapters") } catch { fail(error) }
    }

    func cancelDownloads() async {
        do { try await Self.send("DELETE", "/api/msrc/downloads"); await loadHome() } catch { fail(error) }
    }

    // MARK: extensions

    func loadExt(refresh: Bool = false) async {
        do {
            async let repos = Self.get("/api/msrc/repos")
            async let list = Self.get("/api/msrc/extensions" + (refresh ? "?refresh=1" : ""))
            let (r, e) = try await (repos, list)
            var raw = e.raw
            raw["repos"] = r.list("repos")
            if let p = try? await Self.get("/api/msrc/prefs") { raw["prefs"] = p.raw }
            ext = J(raw)
            extError = nil
        } catch { extError = error.localizedDescription }
    }

    func addRepo(_ url: String) async -> Bool {
        do {
            let r = try await Self.send("POST", "/api/msrc/repos", ["url": url.trimmingCharacters(in: .whitespacesAndNewlines)])
            AppModel.shared.say("Added " + (r?.s("name") ?? "the repo"))
            home = nil
            await loadExt(refresh: true)
            return true
        } catch { fail(error); return false }
    }

    func removeRepo(_ url: String) async {
        do { try await Self.send("DELETE", "/api/msrc/repos?url=" + API.enc(url)); await loadExt(refresh: true) } catch { fail(error) }
    }

    func change(_ pkg: String, _ action: String) async {
        busy.insert(pkg)
        defer { busy.remove(pkg) }
        do {
            try await Self.send("POST", "/api/msrc/extensions/" + API.enc(pkg), ["action": action])
            home = nil
            if let e = try? await Self.get("/api/msrc/extensions"), var raw = ext?.raw { raw["extensions"] = e.list("extensions"); ext = J(raw) }
        } catch { fail(error) }
    }

    func setPrefs(_ body: [String: Any]) async {
        do {
            guard let p = try await Self.send("PUT", "/api/msrc/prefs", body), var raw = ext?.raw else { return }
            raw["prefs"] = p.raw
            if body["langs"] != nil || body["nsfw"] != nil, let e = try? await Self.get("/api/msrc/extensions") { raw["extensions"] = e.list("extensions") }
            ext = J(raw)
            home = nil
        } catch { fail(error) }
    }

    // MARK: a series

    func loadSeries(_ mid: Int, refresh: Bool = false) async {
        if series?.i("id") != mid { series = nil; chapters = []; dl = [:]; asked = [:]; picks.clear() }
        seriesError = nil
        do {
            let s = try await Self.get("/api/msrc/series/\(mid)" + (refresh ? "?refresh=1" : ""))
            guard case .series(mid) = AppModel.shared.srcNav else { return }
            series = s
            chapters = s.a("chapters")
            picks.keep(only: chapters.compactMap { $0.i("id").map(String.init) })
        } catch { seriesError = error.localizedDescription }
    }

    func reloadSeries() async {
        if let mid = series?.i("id") { await loadSeries(mid) }
    }

    /// The series' chapters marked read or unread (read: to AniList too, for a series followed or linked).
    func mark(_ ids: [Int], read: Bool) async {
        guard !ids.isEmpty, let mid = series?.i("id") else { return }
        var body: [String: Any] = ["ids": ids, "read": read]
        if read { body["series"] = mid }
        do { try await Self.send("POST", "/api/msrc/chapters", body) } catch { fail(error); return }
        await reloadSeries()
    }

    /// Chapters bookmarked, or their bookmark taken off (the engine keeps it, as Suwayomi does).
    func bookmark(_ ids: [Int], _ on: Bool) async {
        guard !ids.isEmpty else { return }
        let want = Set(ids)
        chapters = chapters.map { c in
            guard let id = c.i("id"), want.contains(id) else { return c }
            var raw = c.raw
            raw["bookmark"] = on
            return J(raw)
        }
        do { try await Self.send("POST", "/api/msrc/chapters", ["ids": ids, "bookmark": on]) } catch { fail(error) }
        await reloadSeries()
    }

    /// The chosen chapters, as the series has them.
    func chosen(_ keys: Set<String>) -> [J] { chapters.filter { $0.i("id").map { keys.contains(String($0)) } ?? false } }

    /// What the bar and a chosen chapter's menu can do to the chosen (the page's PICK.acts): only what
    /// applies to one of them at least, and each to the ones it applies to.
    func actions(_ keys: Set<String>) -> [(String, () -> Void)] {
        let cs = chosen(keys)
        func pick(_ f: (J) -> Bool) -> [Int] { cs.filter(f).compactMap { $0.i("id") } }
        let unread = pick { !$0.b("read") }, started = pick { $0.b("read") || ($0.i("page") ?? 0) > 0 }
        let unmarked = pick { !$0.b("bookmark") }, marked = pick { $0.b("bookmark") }
        let notHere = pick { !$0.b("downloaded") && dl[$0.i("id") ?? 0] == nil }, here = pick { $0.b("downloaded") }
        var out: [(String, () -> Void)] = []
        func add(_ label: String, _ ids: [Int], _ run: @escaping ([Int]) async -> Void) {
            if !ids.isEmpty { out.append((label, { self.picks.clear(); Task { await run(ids) } })) }
        }
        add("Mark Read", unread) { await self.mark($0, read: true) }
        add("Mark Unread", started) { await self.mark($0, read: false) }
        add("Bookmark", unmarked) { await self.bookmark($0, true) }
        add("Remove Bookmark", marked) { await self.bookmark($0, false) }
        add("Download", notHere) { await self.download($0) }
        add("Delete Download", here) { await self.deleteDownloads($0) }
        return out
    }

    func download(_ ids: [Int]) async {
        guard !ids.isEmpty else { return }
        let now = Date()
        for id in ids where dl[id] == nil { dl[id] = J(["id": id, "state": "queued", "progress": 0]); asked[id] = now }
        do { try await Self.send("POST", "/api/msrc/chapters", ["ids": ids, "download": true]) }
        catch { for id in ids { dl[id] = nil; asked[id] = nil }; fail(error) }
    }

    func deleteDownloads(_ ids: [Int]) async {
        guard !ids.isEmpty else { return }
        do { try await Self.send("POST", "/api/msrc/chapters", ["ids": ids, "download": false]) } catch { fail(error); return }
        await reloadSeries()
    }

    /// The rows being downloaded follow the engine's queue, and a finished one becomes Downloaded.
    func watchDownloads() async {
        while !Task.isCancelled, let mid = series?.i("id"), !dl.isEmpty {
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            guard !Task.isCancelled, let q = try? await Self.get("/api/msrc/downloads"), series?.i("id") == mid else { continue }
            let now = Date()
            var next: [Int: J] = [:]
            for x in q.a("items") where x.i("manga") == mid { if let id = x.i("id") { next[id] = x; asked[id] = nil } }
            var done = Set<Int>(), lost = false
            for (id, v) in dl where next[id] == nil {
                if let t = asked[id], now.timeIntervalSince(t) < 8 { next[id] = v; continue }   // just asked for: not in the queue yet
                if asked[id] != nil || v.s("state") == "error" { lost = true; asked[id] = nil; continue }
                done.insert(id)
            }
            if !done.isEmpty {
                chapters = chapters.map { c in
                    guard let id = c.i("id"), done.contains(id) else { return c }
                    var raw = c.raw
                    raw["downloaded"] = true
                    return J(raw)
                }
            }
            dl = next
            if lost && next.isEmpty { await reloadSeries() }
        }
    }

    func follow(_ on: Bool) async {
        guard let mid = series?.i("id") else { return }
        do {
            try await Self.send("PUT", "/api/msrc/series/\(mid)", ["follow": on])
            if var raw = series?.raw { raw["following"] = on; series = J(raw) }
            home = nil
        } catch { fail(error) }
    }

    func linkAniList(_ address: String) async {
        guard let mid = series?.i("id") else { return }
        do { try await Self.send("PUT", "/api/msrc/series/\(mid)", ["anilist": address.trimmingCharacters(in: .whitespacesAndNewlines)]) }
        catch { fail(error); return }
        await reloadSeries()
    }

    /// Ids of the chapters: all of them (oldest first), or those that pass.
    func ids(_ keep: (J) -> Bool = { _ in true }) -> [Int] { chapters.filter(keep).compactMap { $0.i("id") } }

    /// Download's choices: the next five from where I am, the unread ones, all of them.
    func downloadNext() async {
        let at = series?.o("next")?.i("id").flatMap { n in chapters.firstIndex { $0.i("id") == n } } ?? 0
        await download(Array(chapters[at...].prefix(5)).filter { !$0.b("downloaded") }.compactMap { $0.i("id") })
    }
}

// MARK: the page

/// Library | Sources, at the top of Manga (the page's tabs).
struct MangaTabs: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Picker("Manga", selection: Binding(get: { model.place == .msrc ? "src" : "lib" }, set: { v in
            if v == "src" { model.srcNav = .home; model.place = .msrc } else { model.place = .manga }
        })) {
            Text("Library").tag("lib")
            Text("Sources").tag("src")
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .fixedSize()
        .help("Manga in Komga, or from the sources")
    }
}

struct MangaSourcesView: View {
    @Environment(AppModel.self) private var model
    /// The words in the search field, kept for each page while Daf is open.
    @State private var queries: [String: String] = [:]
    private var m: Msrc { .shared }

    private var key: String {
        switch model.srcNav {
        case .home: return "home"
        case .ext: return "ext"
        case .source(let id, let kind, let q): return "src:\(id):\(kind):\(q)"
        case .find(let q): return "find:" + q
        case .series(let id): return "series:\(id)"
        }
    }

    private var initial: String {
        switch model.srcNav {
        case .find(let q): return q
        case .source(_, "search", let q): return q
        default: return ""
        }
    }

    var body: some View {
        let text = Binding(get: { queries[key] ?? initial }, set: { queries[key] = $0 })
        let words = text.wrappedValue.trimmingCharacters(in: .whitespacesAndNewlines)
        Group {
            switch model.srcNav {
            case .home: SrcHome()
            case .ext: SrcExtensions(q: words)
            case .source(let id, let kind, let q): SrcBrowse(sid: id, kind: kind, q: q).id(model.srcNav)
            case .find(let q): SrcFind(q: q).id(model.srcNav)
            case .series(let id): SrcSeries(mid: id, q: words).id(id)
            }
        }
        .navigationTitle(title)
        .toolbar {
            switch model.srcNav {
            case .home:
                ToolbarItem { MangaTabs() }
                ToolbarItem {
                    Button { model.srcNav = .ext } label: { Label("Extensions", systemImage: "puzzlepiece.extension") }
                        .help("Repos and extensions")
                }
            case .source(let id, let kind, _) where kind != "search":
                ToolbarItem {
                    Picker("Show", selection: Binding(get: { kind }, set: { model.srcNav = .source(id, kind: $0, q: "") })) {
                        Text("Popular").tag("popular")
                        if m.source(id)?.b("latest") ?? true { Text("Latest").tag("latest") }
                    }
                    .pickerStyle(.segmented)
                    .fixedSize()
                }
            case .ext:
                ToolbarItem {
                    Button { Task { await m.loadExt(refresh: true) } } label: { Label("Refresh", systemImage: "arrow.clockwise") }
                        .help("Ask the repos again")
                }
            default:
                ToolbarItem { EmptyView() }
            }
        }
        .searchable(text: text, placement: .toolbar, prompt: prompt)
        .onSubmit(of: .search) {
            guard !words.isEmpty else { return }
            switch model.srcNav {
            case .home, .find: model.srcNav = .find(words)
            case .source(let id, _, _): model.srcNav = .source(id, kind: "search", q: words)
            default: break
            }
        }
        .task(id: model.srcNav) { if m.home == nil { await m.loadHome() } }      // the sources' names, for the titles
    }

    private var title: String {
        switch model.srcNav {
        case .home: return "Manga"
        case .ext: return "Extensions"
        case .source(let id, _, _): return m.source(id)?.s("label") ?? "Source"
        case .find: return "Search"
        case .series: return m.series?.s("title") ?? "Series"
        }
    }

    private var prompt: String {
        switch model.srcNav {
        case .home, .find: return "Search every source"
        case .ext: return "Search extensions"
        case .source(let id, _, _): return "Search " + (m.source(id)?.s("name") ?? "this source")
        case .series: return "Search chapters"
        }
    }
}

/// What the ⋯ menu has on the Sources page.
struct MsrcMenu: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        let m = Msrc.shared
        switch model.srcNav {
        case .home:
            Button("Extensions") { model.srcNav = .ext }
            Button("Check for New Chapters") { Task { await m.checkNew() } }
        case .ext:
            Button("Refresh Extensions") { Task { await m.loadExt(refresh: true) } }
        case .series:
            if let s = m.series {
                Button("Check for New Chapters") { if let mid = s.i("id") { Task { await m.loadSeries(mid, refresh: true) } } }
                if !m.chapters.isEmpty { Button("Select All") { m.picks.all(m.ids().map(String.init)) } }
                Button("Mark All Read") { Task { await m.mark(m.ids { !$0.b("read") }, read: true) } }
                Button("Mark All Unread…") { m.confirm = "unread" }
                Divider()
                if let u = s.s("url"), let url = URL(string: u) { Button("Open on the Web") { NSWorkspace.shared.open(url) } }
                if let a = s.o("anilist"), let u = a.s("url").flatMap(URL.init(string:)) {
                    Button("AniList: " + (a.s("title") ?? "")) { NSWorkspace.shared.open(u) }
                    Button("Change AniList Link…") { m.askAniList = true }
                } else {
                    Button("Link to AniList…") { m.askAniList = true }
                }
            }
        default:
            EmptyView()
        }
    }
}

// MARK: home: what I follow, the sources, downloads

struct SrcHome: View {
    @Environment(AppModel.self) private var model
    private var m: Msrc { .shared }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 26) {
                if let h = m.home {
                    if !h.b("ready") {
                        ContentUnavailableView("The sources engine isn't running", systemImage: "powerplug")
                    } else {
                        downloading(h.o("queue")?.a("items") ?? [])
                        following(h.a("following"))
                        sourcesList(h.a("sources"))
                    }
                } else if let e = m.homeError {
                    ContentUnavailableView("Sources didn't answer", systemImage: "exclamationmark.triangle", description: Text(e))
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(60)
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task { await m.loadHome() }
        .task(id: (m.home?.o("queue")?.a("items") ?? []).isEmpty) { await m.pollHome() }
    }

    @ViewBuilder
    private func downloading(_ q: [J]) -> some View {
        if !q.isEmpty {
            Section2("Downloading", trailing: AnyView(Button("Cancel All") { Task { await m.cancelDownloads() } }.buttonStyle(.link))) {
                Rows(items: Array(q.prefix(30))) { x in
                    Button { if let id = x.i("manga") { model.srcNav = .series(id) } } label: {
                        HStack {
                            Text(x.s("series") ?? "").fontWeight(.medium)
                            Text(x.s("name") ?? "").foregroundStyle(.secondary)
                            Spacer()
                            Text(x.s("state") == "error" ? "Failed" : x.s("state") == "queued" ? "Waiting" : "\(Int((x.d("progress") ?? 0) * 100))%")
                                .font(.caption).monospacedDigit().foregroundStyle(.secondary)
                        }
                        .padding(.vertical, 5)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                if q.count > 30 { Text("+ \(q.count - 30)").font(.caption).foregroundStyle(.secondary) }
            }
        }
    }

    @ViewBuilder
    private func following(_ f: [J]) -> some View {
        if !f.isEmpty {
            Section2("Following", trailing: AnyView(Button("Check for New Chapters") { Task { await m.checkNew() } }.buttonStyle(.link))) {
                Tiles(min: 120) {
                    ForEach(f, id: \.self) { s in
                        SrcCard(id: s.i("id") ?? 0, title: s.s("title") ?? "", sub: s.s("source") ?? "", badge: s.i("unread") ?? 0)
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func sourcesList(_ list: [J]) -> some View {
        Section2("Sources", trailing: list.isEmpty ? nil : AnyView(Text("\(list.count)").font(.caption).foregroundStyle(.secondary))) {
            if list.isEmpty {
                VStack(alignment: .leading, spacing: 10) {
                    Text("No sources").foregroundStyle(.secondary)
                    Button("Extensions") { model.srcNav = .ext }.buttonStyle(.borderedProminent)
                }
            } else {
                Rows(items: list) { s in
                    Button { model.srcNav = .source(s.s("id") ?? "", kind: "popular", q: "") } label: {
                        HStack(spacing: 10) {
                            SrcIcon(pkg: s.s("pkg"))
                            VStack(alignment: .leading, spacing: 1) {
                                Text(s.s("name") ?? "").fontWeight(.medium)
                                Text(s.s("lang") ?? "").font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            Image(systemName: "chevron.right").foregroundStyle(.tertiary)
                        }
                        .padding(.vertical, 6)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }
}

/// A series' cover, its title and a line under it; the whole of it opens the series.
struct SrcCard: View {
    @Environment(AppModel.self) private var model
    let id: Int
    let title: String
    var sub = ""
    var badge = 0

    var body: some View {
        Button { model.srcNav = .series(id) } label: {
            VStack(alignment: .leading, spacing: 5) {
                AsyncImage(url: API.shared.url("/api/msrc/thumb/\(id)")) { p in
                    if let i = p.image { i.resizable().aspectRatio(contentMode: .fill) } else { Color.secondary.opacity(0.08) }
                }
                .frame(width: 120, height: 174)
                .clipShape(RoundedRectangle(cornerRadius: 6))
                .overlay(alignment: .topTrailing) {
                    if badge > 0 {
                        Text("\(badge)").font(.caption2.weight(.bold)).monospacedDigit().foregroundStyle(.white)
                            .padding(.horizontal, 6).padding(.vertical, 2)
                            .background(Color.daf, in: Capsule())
                            .padding(6)
                    }
                }
                Text(title).font(.callout.weight(.medium)).lineLimit(2).multilineTextAlignment(.leading)
                if !sub.isEmpty { Text(sub).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            }
            .frame(width: 120, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(title)
    }
}

/// An extension's icon (its source's).
struct SrcIcon: View {
    let pkg: String?
    var size: CGFloat = 28

    var body: some View {
        Group {
            if let pkg {
                AsyncImage(url: API.shared.url("/api/msrc/icon/" + API.enc(pkg))) { p in
                    if let i = p.image { i.resizable().aspectRatio(contentMode: .fit) } else { Color.secondary.opacity(0.1) }
                }
            } else {
                Color.secondary.opacity(0.1)
            }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: size * 0.22))
    }
}

// MARK: a source: popular, latest, a search in it

struct SrcBrowse: View {
    let sid: String
    let kind: String
    let q: String
    @State private var items: [J] = []
    @State private var page = 0
    @State private var more = true
    @State private var loading = false
    @State private var error: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Tiles(min: 120) {
                    ForEach(items, id: \.self) { s in
                        SrcCard(id: s.i("id") ?? 0, title: s.s("title") ?? "", sub: s.b("following") ? "Following" : "")
                    }
                }
                if loading {
                    ProgressView().frame(maxWidth: .infinity).padding(30)
                } else if let error {
                    VStack(alignment: .leading, spacing: 8) {
                        Text(error).foregroundStyle(.secondary)
                        Button("Try Again") { Task { await next() } }
                    }
                } else if items.isEmpty {
                    Text("Nothing found").foregroundStyle(.secondary)
                } else if more {
                    Button("More") { Task { await next() } }.frame(maxWidth: .infinity)
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task { if page == 0 { await next() } }
    }

    private func next() async {
        guard !loading else { return }
        loading = true
        defer { loading = false }
        do {
            let r = try await Msrc.get("/api/msrc/sources/\(API.enc(sid))?kind=\(kind)&page=\(page + 1)" + (q.isEmpty ? "" : "&q=" + API.enc(q)))
            page += 1
            more = r.b("more")
            let seen = Set(items.compactMap { $0.i("id") })
            items += r.a("items").filter { !seen.contains($0.i("id") ?? -1) }
            error = nil
            Msrc.shared.seen[.source(sid, kind: kind, q: q)] = items.count
        } catch { self.error = error.localizedDescription }
    }
}

// MARK: one search through every source

struct SrcFind: View {
    @Environment(AppModel.self) private var model
    let q: String
    @State private var rows: [J]?
    @State private var error: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 26) {
                if let rows {
                    let hit = rows.filter { !$0.a("items").isEmpty }, none = rows.filter { $0.a("items").isEmpty }
                    ForEach(Array(hit.enumerated()), id: \.offset) { _, r in
                        let src = r.o("source")
                        Section2(src?.s("label") ?? "", trailing: AnyView(Button("More") {
                            model.srcNav = .source(src?.s("id") ?? "", kind: "search", q: q)
                        }.buttonStyle(.link))) {
                            ScrollView(.horizontal) {
                                LazyHStack(alignment: .top, spacing: 16) {
                                    ForEach(r.a("items"), id: \.self) { s in SrcCard(id: s.i("id") ?? 0, title: s.s("title") ?? "", sub: s.b("following") ? "Following" : "") }
                                }
                            }
                            .scrollIndicators(.automatic)
                        }
                    }
                    if !none.isEmpty {
                        Text((hit.isEmpty ? "Nothing found in " : "Nothing in ") + none.map { r in
                            (r.o("source")?.s("label") ?? "") + (r.s("error").map { " (\($0))" } ?? "")
                        }.joined(separator: ", "))
                        .font(.caption).foregroundStyle(.secondary)
                    }
                    if rows.isEmpty { Text("No sources").foregroundStyle(.secondary) }
                } else if let error {
                    ContentUnavailableView("The search didn't answer", systemImage: "exclamationmark.triangle", description: Text(error))
                } else {
                    ProgressView("Searching…").frame(maxWidth: .infinity).padding(60)
                }
            }
            .padding(24)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task {
            do {
                let r = try await Msrc.get("/api/msrc/search?q=" + API.enc(q)).a("rows")
                rows = r
                Msrc.shared.seen[.find(q)] = r.reduce(0) { $0 + $1.a("items").count }
            } catch { self.error = error.localizedDescription }
        }
    }
}

// MARK: a series and its chapters

struct SrcSeries: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    let mid: Int
    let q: String
    @State private var anilist = ""
    private var m: Msrc { .shared }

    var body: some View {
        @Bindable var m = m
        ScrollView {
            if let s = m.series, s.i("id") == mid {
                VStack(alignment: .leading, spacing: 24) {
                    header(s)
                    chapterList(s)
                }
                .padding(24)
                .frame(maxWidth: .infinity, alignment: .leading)
            } else if let e = m.seriesError {
                ContentUnavailableView("It didn't open", systemImage: "exclamationmark.triangle", description: Text(e))
            } else {
                ProgressView().frame(maxWidth: .infinity).padding(60)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if !m.picks.isEmpty, m.series?.i("id") == mid { PickBar(picks: m.picks, order: order, actions: m.actions(m.picks.on)) }
        }
        .task(id: mid) { await m.loadSeries(mid) }
        .task(id: m.dl.isEmpty) { await m.watchDownloads() }
        .onReceive(NotificationCenter.default.publisher(for: .dafMangaClosed)) { n in
            if (n.object as? String)?.hasPrefix("src-") == true { Task { await m.reloadSeries() } }
        }
        .confirmationDialog(m.confirm == "unread" ? "Mark every chapter unread?" : "Delete every downloaded chapter of this series?",
                            isPresented: Binding(get: { m.confirm != nil }, set: { if !$0 { m.confirm = nil } })) {
            if m.confirm == "unread" {
                Button("Mark All Unread", role: .destructive) { Task { await m.mark(m.ids(), read: false) } }
            } else {
                Button("Delete Downloads", role: .destructive) { Task { await m.deleteDownloads(m.ids { $0.b("downloaded") }) } }
            }
        }
        .alert("AniList", isPresented: $m.askAniList) {
            TextField("AniList address", text: $anilist)
            Button("Link") { Task { await m.linkAniList(anilist) } }
            Button("Cancel", role: .cancel) {}
        }
        .onChange(of: m.askAniList) { _, on in if on { anilist = m.series?.o("anilist")?.s("url") ?? "" } }
    }

    private func read(_ id: Int) { openWindow(id: "route", value: "#mread/src-\(id)") }

    @ViewBuilder
    private func header(_ s: J) -> some View {
        HStack(alignment: .top, spacing: 22) {
            AsyncImage(url: API.shared.url("/api/msrc/thumb/\(mid)")) { p in
                if let i = p.image { i.resizable().aspectRatio(contentMode: .fill) } else { Color.secondary.opacity(0.08) }
            }
            .frame(width: 150, height: 218)
            .clipShape(RoundedRectangle(cornerRadius: 8))
            VStack(alignment: .leading, spacing: 8) {
                Text(s.s("title") ?? "").font(.system(.title, design: .serif).weight(.semibold)).textSelection(.enabled)
                let status = (s.s("status") ?? "").replacingOccurrences(of: "_", with: " ").lowercased()
                let meta = [s.s("author"), s.o("source")?.s("displayName"), status.isEmpty || status == "unknown" ? nil : status.capitalized].compactMap { $0 }
                if !meta.isEmpty { Text(meta.joined(separator: " · ")).foregroundStyle(.secondary) }
                if let sum = s.s("summary") { Text(sum).font(.callout).foregroundStyle(.secondary).lineLimit(6).textSelection(.enabled) }
                HStack(spacing: 10) {
                    if let n = s.o("next"), let nid = n.i("id") {
                        Button { read(nid) } label: {
                            Label(((n.i("page") ?? 0) > 0 ? "Keep Reading " : "Read ") + (n.s("name") ?? ""), systemImage: "book")
                                .lineLimit(1).truncationMode(.tail)
                        }
                        .buttonStyle(.borderedProminent)
                    }
                    Button { Task { await m.follow(!s.b("following")) } } label: {
                        Label(s.b("following") ? "Following" : "Follow", systemImage: s.b("following") ? "checkmark" : "plus")
                    }
                    Menu {
                        Button("Next 5") { Task { await m.downloadNext() } }
                        Button("Unread") { Task { await m.download(m.ids { !$0.b("read") && !$0.b("downloaded") }) } }
                        Button("All") { Task { await m.download(m.ids { !$0.b("downloaded") }) } }
                        if m.chapters.contains(where: { $0.b("downloaded") }) {
                            Divider()
                            Button("Delete Downloads…") { m.confirm = "delete" }
                        }
                    } label: { Label("Download", systemImage: "arrow.down.circle") }
                    .fixedSize()
                }
                .padding(.top, 6)
            }
        }
    }

    /// The chapters as shown: newest or oldest first, and those the search finds.
    private var shown: [J] {
        let words = q.lowercased()
        let all = m.newest ? Array(m.chapters.reversed()) : m.chapters
        return words.isEmpty ? all : all.filter { ($0.s("name") ?? "").lowercased().contains(words) }
    }
    private var order: [String] { shown.compactMap { $0.i("id").map(String.init) } }

    @ViewBuilder
    private func chapterList(_ s: J) -> some View {
        let shown = shown, order = order
        let readCount = m.chapters.filter { $0.b("read") }.count, got = m.chapters.filter { $0.b("downloaded") }.count
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Heading(plural(m.chapters.count, "chapter"))
                Text([readCount > 0 ? "\(readCount) read" : "", got > 0 ? "\(got) downloaded" : ""].filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(.secondary)
                Spacer()
                Picker("Order", selection: Binding(get: { Msrc.shared.newest }, set: { Msrc.shared.newest = $0 })) {
                    Text("Newest First").tag(true)
                    Text("Oldest First").tag(false)
                }
                .pickerStyle(.segmented).labelsHidden().fixedSize().controlSize(.small)
            }
            if shown.isEmpty {
                Text(m.chapters.isEmpty ? "No chapters" : "Nothing matches").foregroundStyle(.secondary).padding(.vertical, 8)
            } else {
                LazyVStack(spacing: 0) {
                    ForEach(Array(shown.enumerated()), id: \.element) { k, c in
                        if k > 0 { Divider() }
                        ChapterRow(c: c, order: order, open: { if let id = c.i("id") { read(id) } })
                    }
                }
            }
        }
    }
}

/// A chapter: its name (a bookmark before it when it has one), when, who and where I got to; download it;
/// its menu. A click chooses it (⌘-click and shift-click several), a double-click reads it.
struct ChapterRow: View {
    let c: J
    let order: [String]
    let open: () -> Void
    private var m: Msrc { .shared }

    var body: some View {
        let id = c.i("id") ?? 0, isRead = c.b("read"), key = String(id), on = m.picks.has(key)
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 5) {
                    if c.b("bookmark") {
                        Image(systemName: "bookmark.fill").font(.caption).foregroundStyle(Color.accentColor)
                            .accessibilityLabel("Bookmarked")
                    }
                    Text(c.s("name") ?? "").fontWeight(isRead ? .regular : .medium).foregroundStyle(isRead ? .secondary : .primary).lineLimit(1)
                }
                Text(sub).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 7)
            .contentShape(Rectangle())
            .onTapGesture { if m.picks.click(key, in: order) { open() } }
            downloadButton(id)
            Menu { actions(id) } label: { Image(systemName: "ellipsis") }
                .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                .help("More")
        }
        .padding(.horizontal, 8)
        .picked(on)
        .padding(.horizontal, -8)
        .contextMenu {
            if on && m.picks.count > 1 {
                ForEach(Array(m.actions(m.picks.on).enumerated()), id: \.offset) { _, a in Button(a.0, action: a.1) }
            } else {
                Button("Read", action: open)
                Divider()
                actions(id)
                if !c.b("downloaded") && m.dl[id] == nil { Button("Download") { Task { await m.download([id]) } } }
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(c.s("name") ?? "")
        .accessibilityAddTraits(on ? .isSelected : [])
    }

    private var sub: String {
        let date = (c.d("date") ?? 0) > 0 ? Date(timeIntervalSince1970: c.d("date")!).formatted(date: .abbreviated, time: .omitted) : ""
        let page = c.i("page") ?? 0, pages = c.i("pages") ?? 0
        let at = c.b("read") ? "Read" : page > 0 ? "Page \(page)" + (pages > 0 ? " of \(pages)" : "") : ""
        return [date, c.s("group") ?? "", at].filter { !$0.isEmpty }.joined(separator: " · ")
    }

    /// A chapter's own menu (the page's chmore): the marks, its bookmark, its download, its page on the web.
    @ViewBuilder
    private func actions(_ id: Int) -> some View {
        let before = m.chapters.prefix { $0.i("id") != id }.filter { !$0.b("read") }.compactMap { $0.i("id") }
        if !c.b("read") { Button("Mark Read") { Task { await m.mark([id], read: true) } } }
        if c.b("read") || (c.i("page") ?? 0) > 0 { Button("Mark Unread") { Task { await m.mark([id], read: false) } } }
        if !before.isEmpty { Button("Mark the Ones Before Read") { Task { await m.mark(Array(before), read: true) } } }
        if c.b("bookmark") { Button("Remove Bookmark") { Task { await m.bookmark([id], false) } } }
        else { Button("Bookmark") { Task { await m.bookmark([id], true) } } }
        if c.b("downloaded") { Button("Delete Download") { Task { await m.deleteDownloads([id]) } } }
        if let u = c.s("url"), !u.isEmpty, let url = URL(string: u) {
            Divider()
            Button("Open on the Web") { NSWorkspace.shared.open(url) }
        }
    }

    @ViewBuilder
    private func downloadButton(_ id: Int) -> some View {
        if c.b("downloaded") {
            Menu { Button("Delete Download") { Task { await m.deleteDownloads([id]) } } } label: {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(.tint)
            }
            .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
            .help("Downloaded")
            .accessibilityLabel("Downloaded")
        } else if let q = m.dl[id] {
            if q.s("state") == "error" {
                Button { Task { await m.download([id]) } } label: { Image(systemName: "exclamationmark.circle").foregroundStyle(.orange) }
                    .buttonStyle(.borderless).help("Failed")
            } else {
                Text("\(Int((q.d("progress") ?? 0) * 100))%").font(.caption).monospacedDigit().foregroundStyle(.secondary)
                    .frame(minWidth: 30)
                    .help("Downloading")
                    .accessibilityLabel("Downloading")
            }
        } else {
            Button { Task { await m.download([id]) } } label: { Image(systemName: "arrow.down.circle") }
                .buttonStyle(.borderless)
                .help("Download")
                .accessibilityLabel("Download")
        }
    }
}

// MARK: repos, extensions, languages

struct SrcExtensions: View {
    let q: String
    @State private var repoURL = ""
    @State private var adding = false
    @State private var removing: String?
    private var m: Msrc { .shared }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 26) {
                if let x = m.ext {
                    repos(x.a("repos"))
                    settings(x)
                    lists(x)
                } else if let e = m.extError {
                    ContentUnavailableView("Extensions didn't answer", systemImage: "exclamationmark.triangle", description: Text(e))
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(60)
                }
            }
            .padding(24)
            .frame(maxWidth: 820, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task { await m.loadExt() }
        .confirmationDialog("Remove this repo?", isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } })) {
            Button("Remove", role: .destructive) { if let u = removing { Task { await m.removeRepo(u) } } }
        } message: { Text(removing ?? "") }
    }

    @ViewBuilder
    private func repos(_ list: [J]) -> some View {
        Section2("Repos") {
            Rows(items: list) { r in
                HStack {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(r.s("name") ?? "").fontWeight(.medium)
                        Text(r.s("url") ?? "").font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle).textSelection(.enabled)
                    }
                    Spacer()
                    Button("Remove") { removing = r.s("url") }
                }
                .padding(.vertical, 5)
            }
            HStack {
                TextField("Repo address", text: $repoURL).textFieldStyle(.roundedBorder).onSubmit(add)
                Button("Add", action: add).buttonStyle(.borderedProminent)
                    .disabled(adding || repoURL.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .padding(.top, list.isEmpty ? 0 : 6)
        }
    }

    private func add() {
        let u = repoURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !u.isEmpty, !adding else { return }
        adding = true
        Task {
            if await m.addRepo(u) { repoURL = "" }
            adding = false
        }
    }

    @ViewBuilder
    private func settings(_ x: J) -> some View {
        let p = x.o("prefs")
        let langs = p?.strings("langs") ?? []
        Section2("Settings") {
            VStack(alignment: .leading, spacing: 12) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Languages").fontWeight(.medium)
                    Flow(spacing: 6) {
                        ForEach(x.strings("langs").filter { $0 != "localsourcelang" }, id: \.self) { l in
                            Toggle(l, isOn: Binding(get: { langs.contains(l) }, set: { on in
                                Task { await m.setPrefs(["langs": on ? langs + [l] : langs.filter { $0 != l }]) }
                            }))
                            .toggleStyle(.button)
                            .controlSize(.small)
                        }
                    }
                }
                Toggle("18+", isOn: Binding(get: { p?.b("nsfw") ?? false }, set: { on in Task { await m.setPrefs(["nsfw": on]) } }))
                    .toggleStyle(.switch)
                Toggle("Download new chapters", isOn: Binding(get: { p?.b("autodl") ?? false }, set: { on in Task { await m.setPrefs(["autodl": on]) } }))
                    .toggleStyle(.switch)
            }
        }
    }

    @ViewBuilder
    private func lists(_ x: J) -> some View {
        let words = q.lowercased()
        let match: (J) -> Bool = { e in words.isEmpty || [e.s("name"), e.s("lang"), e.s("repo")].compactMap { $0 }.joined(separator: " ").lowercased().contains(words) }
        let all = x.a("extensions")
        let installed = all.filter { $0.b("installed") && match($0) }, available = all.filter { !$0.b("installed") && match($0) }
        let cap = words.isEmpty ? 150 : 400
        if !installed.isEmpty {
            Section2("Installed", trailing: AnyView(Text("\(installed.count)").font(.caption).foregroundStyle(.secondary))) {
                Rows(items: installed) { e in ExtRow(e: e) }
            }
        }
        Section2("Available", trailing: AnyView(Text("\(available.count)").font(.caption).foregroundStyle(.secondary))) {
            if available.isEmpty {
                Text(x.a("repos").isEmpty ? "No repos" : "Nothing").foregroundStyle(.secondary)
            } else {
                Rows(items: Array(available.prefix(cap))) { e in ExtRow(e: e) }
                if available.count > cap { Text("+ \(available.count - cap)").font(.caption).foregroundStyle(.secondary) }
            }
        }
    }
}

struct ExtRow: View {
    let e: J
    private var m: Msrc { .shared }

    var body: some View {
        let pkg = e.s("pkg") ?? ""
        HStack(spacing: 12) {
            SrcIcon(pkg: pkg, size: 34)
            VStack(alignment: .leading, spacing: 1) {
                Text(e.s("name") ?? "").fontWeight(.medium)
                Text([e.s("lang"), e.s("version").map { "v" + $0 }, e.s("repo"), e.b("nsfw") ? "18+" : nil, e.b("obsolete") ? "Gone from its repo" : nil]
                        .compactMap { $0 }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer()
            if m.busy.contains(pkg) {
                ProgressView().controlSize(.small)
            } else if e.b("installed") {
                if e.b("update") { Button("Update") { Task { await m.change(pkg, "update") } }.buttonStyle(.borderedProminent) }
                Button("Remove") { Task { await m.change(pkg, "uninstall") } }
            } else {
                Button("Install") { Task { await m.change(pkg, "install") } }
            }
        }
        .padding(.vertical, 5)
    }
}

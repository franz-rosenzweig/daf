import AppKit
import Foundation
import Observation

/// A place in the sidebar.
/// Where the Podcasts page is (web/podcasts.js): a category ("" is Listening), a show by its feed, or
/// one of Audiobookshelf's recordings by its item.
enum PodNav: Hashable {
    case cat(String)
    case show(String)
    case abs(String)
}

enum Place: Hashable {
    case today
    case edition                      // the day's paper (Edition.swift)
    case recents                      // what was read, watched and listened to, a day at a time (Recents.swift)
    case areas                        // Learn › Areas (Learn.swift)
    case courses                      // Learn › Courses: the areas that are courses
    case area(String)                 // an area's page, or a course's (its classroom)
    case music                        // every album in the music catalogue, to hear and sort into moods (MusicPage.swift)
    case home                         // the Library's home: its shelves
    case review
    case library(String)              // inbox, later, archive
    case kind(String)                 // a kind of the Library (article, email, video, tweet, pdf), in AppModel.libraryTab
    case shortlist
    case feed(String?)                // nil: everything unseen; else a category
    case feedSource(String)           // one feed ("feed/12")
    case feeds                        // the Feeds page: what shows where (FeedShow.swift)
    case view(String)                 // a saved view, by its id
    case shelf(String)                // a shelf of books
    case paper                        // photos of paper pages
    case onPaper                      // books on paper: the ones being read, then the shelf (Paper.swift)
    case recovery
    case books
    case catalog                      // All Books: the Calibre library as a spreadsheet (Catalog.swift)
    case otherLibrary                 // the other Calibre library's own page, and search inside its books (OtherLibrary.swift)
    case manga
    case msrc                         // manga Sources: Mihon extensions, through the engine beside Daf (MangaSources.swift; where in it: srcNav)
    case torah
    case podcasts
    case listen(String)               // a row of the sidebar only: one of Listen's pages. Being there is .podcasts at that category (podNav)
    case highlights
    case stats
    case sources
    case search

    /// A page of its own across the window (sidebar and page), rather than a list and what's open.
    var isPage: Bool { isLearn || self == .today || self == .edition || self == .recents || self == .music || self == .feeds || self == .catalog || self == .review || self == .stats || self == .podcasts || self == .sources || self == .home || self == .recovery || self == .msrc || self == .otherLibrary }

    /// Learn's own pages: Areas, Courses, and an area's or a course's page.
    var isLearn: Bool {
        switch self {
        case .areas, .courses, .area: return true
        default: return false
        }
    }

    /// A list of the Library's (Inbox, Later, Archive, or a kind).
    var isLibrary: Bool {
        switch self {
        case .library, .kind: return true
        default: return false
        }
    }

    /// The Library's kinds, as the sidebar has them: the kind, its name, its icon.
    static let kinds = [("article", "Articles", "doc.text"), ("email", "Emails", "envelope"), ("video", "Videos", "play.rectangle"),
                        ("tweet", "Tweets", "bubble.left"), ("pdf", "PDFs", "doc.richtext")]

    var title: String {
        switch self {
        case .today: return "Today"
        case .edition: return "Edition"
        case .recents: return "Recents"
        case .areas: return "Areas"
        case .courses: return "Courses"
        case .area: return "Learn"
        case .music: return "Music"
        case .listen(let c): return PodcastCategories.cats.first { $0.0 == c }?.1 ?? "Podcasts"
        case .home: return "Home"
        case .review: return "Review"
        case .shortlist: return "Shortlist"
        case .highlights: return "Highlights"
        case .stats: return "Stats"
        case .manga: return "Manga"
        case .msrc: return "Manga Sources"
        case .torah: return "Torah"
        case .podcasts: return "Podcasts"
        case .sources: return "Sources"
        case .library(let tab): return ["inbox": "Inbox", "later": "Later", "archive": "Archive"][tab] ?? tab.capitalized
        case .kind(let k): return Self.kinds.first { $0.0 == k }?.1 ?? k.capitalized
        case .feed(let cat): return cat ?? "All Feeds"
        case .feedSource: return "Feed"
        case .feeds: return "Feeds"
        case .view: return "View"
        case .shelf: return "Shelf"
        case .paper: return "Paper Pages"
        case .onPaper: return "On Paper"
        case .recovery: return "Recovery"
        case .books: return "Books"
        case .catalog: return "All Books"
        case .otherLibrary: return "Other Library"
        case .search: return "Search"
        }
    }
}

/// Something that can be opened: an article, a PDF, a video, a book.
struct Item: Identifiable, Hashable {
    let id: String
    let j: J
    var type: String { j.s("type") ?? (id.hasPrefix("cal:") ? "book" : "doc") }
    var kind: String { j.s("kind") ?? (type == "book" ? "book" : "article") }
    var title: String { j.b("private") ? "Private reading" : (j.s("title") ?? j.s("url") ?? "Untitled") }
    var source: String? { j.s("source") ?? j.s("author") }
    var mins: Int? { j.i("mins") }
    var progress: Double { j.d("progress") ?? 0 }
    var thumb: String? {
        if type == "book" { return j.b("has_cover") ? "/api/cover/" + API.enc(id) : nil }
        return j.s("thumb")
    }
    var whereIn: String? { j.s("where_") }
    var status: String? { j.s("status") }
    var isBook: Bool { type == "book" || kind == "book" }
    var isSeries: Bool { type == "series" }
    var isPaper: Bool { type == "paper" }
    var isDoc: Bool { !isBook && !isSeries && !isPaper }

    init(_ j: J) {
        self.j = j
        id = j.s("id") ?? UUID().uuidString
    }
}

@MainActor
@Observable
final class AppModel {
    var place: Place? = .today { didSet { if place != oldValue { visited() } } }
    var items: [Item] = []
    /// The one item open; several chosen at once are `chosen`, and then nothing is open.
    var selection: Item.ID? {
        didSet {
            if let s = selection { if multi != [s] { multi = [s] } } else if multi.count == 1 { multi = [] }
        }
    }
    var multi: Set<Item.ID> = [] {
        didSet {
            let one = multi.count == 1 ? multi.first : nil
            if selection != one { selection = one }
        }
    }
    var chosen: [Item] { items.filter { multi.contains($0.id) } }
    /// The list as shown: a Library tag picked in the filters keeps only what has it.
    var shown: [Item] {
        let list = tag.map { t in items.filter { $0.j.strings("tags").contains(t) } } ?? items
        let q = findWords
        guard !q.isEmpty, let p = place, !Self.serverFinds(p) else { return list }
        return list.filter { Find.match(q, $0.title, $0.j.s("author"), $0.j.s("source"), $0.j.s("name")) }
    }

    // MARK: the list's search (find.js)

    /// The words searched in the list: the Library and the Feed (and Books) ask the server, which also reads
    /// the text; the rest (manga, a shelf, paper pages, Torah) filter what's here. A new place starts fresh.
    var findQ = "" { didSet { if findQ != oldValue { findChanged() } } }
    /// Searching past the kind, the folder or the feed: the whole Library or the whole Feed.
    var findEvery = false { didSet { if findEvery != oldValue, !findWords.isEmpty { reload() } } }
    /// How many the search finds in each tab (inbox, later, archive; unseen, seen).
    var found: J?
    var findWords: String { findQ.trimmingCharacters(in: .whitespacesAndNewlines) }
    @ObservationIgnored private var findTask: Task<Void, Never>?

    static func serverFinds(_ p: Place) -> Bool {
        switch p {
        case .library, .kind, .shortlist, .feed, .feedSource, .view, .books: return true
        default: return false
        }
    }

    private func findChanged() {
        findTask?.cancel()
        guard let p = place, Self.serverFinds(p) else { return }
        findTask = Task {
            try? await Task.sleep(nanoseconds: 300_000_000)      // a moment after the words stop changing
            guard !Task.isCancelled else { return }
            reload()
        }
    }

    /// The search's prompt, for the place.
    var findPrompt: String {
        switch place {
        case .books: return "Search books"
        case .manga: return "Search manga"
        case .shelf: return "Search this shelf"
        case .paper: return "Search paper pages"
        case .onPaper: return "Search paper books"
        case .torah: return "Search Torah"
        case .feed(nil): return "Search the Feed"
        case .view(let id): return "Search " + (view(id)?.s("name") ?? "this view")
        case let p?: return "Search " + title(p)
        default: return "Search"
        }
    }

    /// Where a search can widen from, by name: a kind, a folder, a feed (nil: it's the whole Library or Feed already).
    var findHere: String? {
        switch place {
        case .kind, .shortlist, .feedSource, .view: return title(place)
        case .feed(let c?): return c
        case .library: return kind.isEmpty ? nil : Place.kinds.first { $0.0 == kind }?.1
        default: return nil
        }
    }

    /// Books: the search as the page has it.
    var booksQuery: String {
        get { findQ }
        set { findQ = newValue }
    }
    /// Books by section, in the page's order: the nightstand, on paper, Want to Read, opened lately, the library
    /// (and On Paper's: Reading, then the shelf).
    var bookSections: [(String, [Item])] {
        var out: [(String, [Item])] = []
        for item in shown {
            let s = item.j.s("section") ?? "Books"
            if out.last?.0 == s { out[out.count - 1].1.append(item) } else { out.append((s, [item])) }
        }
        return out
    }

    // the list's order and filters, as the page has them
    var sortLibrary = UserDefaults.standard.string(forKey: "sort.library") ?? "new" { didSet { UserDefaults.standard.set(sortLibrary, forKey: "sort.library") } }
    var sortFeed = UserDefaults.standard.string(forKey: "sort.feed") ?? "new" { didSet { UserDefaults.standard.set(sortFeed, forKey: "sort.feed") } }
    var listFilter = ListFilter()
    var tag: String?
    var feedTab = "unseen"
    static let sorts = [("new", "Newest"), ("old", "Oldest"), ("published", "Published"), ("short", "Shortest"), ("long", "Longest"), ("progress", "Started First")]
    /// Saved views and shelves, for the sidebar.
    var views: [J] = []
    var shelves: [J] = []
    var counts: J?
    var today: J?
    var home: J?
    var torah: J?
    var loading = false
    var error: String? { didSet { if let error { recentErrors = Array((recentErrors + [error]).suffix(20)) } } }
    /// What went wrong lately, for Send Feedback.
    @ObservationIgnored var recentErrors: [String] = []
    var needsSignIn = false
    var query = ""
    /// The Library's kind: "" for everything, else article, video, tweet, pdf, email.
    var kind = ""
    /// A kind of the Library's tab: Inbox, Later or Archive, as the page's list has them.
    var libraryTab = UserDefaults.standard.string(forKey: "libraryTab") ?? "inbox" {
        didSet {
            UserDefaults.standard.set(libraryTab, forKey: "libraryTab")
            if case .kind? = place { reload() }
        }
    }
    /// A short word at the bottom of the window ("Saved to the Library"), with Undo when it can be undone.
    var toast: String?
    var toastUndo = false
    @ObservationIgnored private var toastTask: Task<Void, Never>?
    @ObservationIgnored private var pendingUndo: (id: UUID, run: () async -> Void)?
    /// The window's, so Edit › Undo (⌘Z) undoes what the toast offers.
    @ObservationIgnored weak var undoManager: UndoManager?

    func say(_ s: String, undo name: String? = nil, _ action: (() async -> Void)? = nil) {
        toast = s
        toastUndo = action != nil
        if let action {
            let id = UUID()
            pendingUndo = (id, action)
            undoManager?.removeAllActions(withTarget: self)
            undoManager?.registerUndo(withTarget: self) { m in MainActor.assumeIsolated { if m.pendingUndo?.id == id { m.undoLast() } } }
            if let name { undoManager?.setActionName(name) }
        }
        toastTask?.cancel()
        let wait: UInt64 = action != nil ? 6_000_000_000 : 2_600_000_000
        toastTask = Task { try? await Task.sleep(nanoseconds: wait); if !Task.isCancelled { toast = nil; toastUndo = false } }
    }

    func undoLast() {
        guard let p = pendingUndo else { return }
        pendingUndo = nil
        undoManager?.removeAllActions(withTarget: self)
        toast = nil
        toastUndo = false
        Task { await p.run() }
    }

    /// Article › Tags…: the inspector's tag field takes the keys.
    var focusTags = 0
    /// Article › Ask…: the inspector's question field takes the keys.
    var focusAsk = 0
    /// A themed review to start (the query /api/review/themed takes), when Review opens.
    var reviewTheme: String?

    /// Review some highlights by theme: Review These, Review More, a tag, favorites, a colour, a book.
    func startReview(themed q: String) {
        reviewTheme = q
        if place != .review { place = .review }
    }

    /// N: the inspector's note takes the keys.
    var focusNote = 0
    /// Article › Edit the Title and Author…
    var editMeta = false
    @ObservationIgnored private var keptBooks = false
    /// The Feed's folders and feeds with their counts (/api/feed/sources).
    var sources: J?
    /// A feed to unfollow, once that's confirmed.
    var confirmUnfollow: String?
    var showInspector = false
    /// The article open in the reader, kept so the inspector and the toolbar can act on it.
    var reader: ReaderModel?
    let highlights = HighlightsModel()
    var review = ReviewModel()
    var sheet: Sheet?
    /// A route to open in a window of its own ("#ebook/…", "#mread/…"), from code (menus, the self-test).
    var openRoute: String?
    /// Learn › Courses shows once Daf has a lecture folder or a course (GET /api/areas "courses").
    var hasCourses = false
    /// Words the search palette opens with.
    var paletteSeed: String?

    func learnCheck() async {
        guard let j = try? await API.shared.json("/api/areas") else { return }
        hasCourses = j.b("courses") || j.a("areas").contains { $0.b("course") }
    }
    /// Where the Podcasts page is: a category, a show (its feed), or one of Audiobookshelf's recordings.
    var podNav: PodNav = .cat("") {
        didSet {
            if case .cat(let c) = podNav { podCat = c }
            if podNav != oldValue, place == .podcasts { visited() }
        }
    }
    /// The Podcasts page's last category, for Back from a show.
    var podCat = ""
    /// Where the manga Sources page is: its home, Extensions, a source, a search, a series.
    var srcNav: SrcNav = .home {
        didSet { if srcNav != oldValue, place == .msrc { visited() } }
    }

    // MARK: Back and Forward

    /// Somewhere I've been: a place, and on the Podcasts page which part of it (a page of Listen, a show).
    struct Visit: Equatable { let place: Place; let pod: PodNav; var src: SrcNav = .home }
    /// Where I've been, oldest first, and where in it I am now: Back and Forward step through it, as a
    /// browser's do through the page's.
    private(set) var visits: [Visit] = [Visit(place: .today, pod: .cat(""))]
    private(set) var visitAt = 0
    @ObservationIgnored private var stepping = false
    var canGoBack: Bool { visitAt > 0 }
    var canGoForward: Bool { visitAt < visits.count - 1 }

    /// Somewhere new: it goes after where I am, and what was ahead (after going back) is forgotten.
    private func visited() {
        guard !stepping, let place else { return }
        let v = Visit(place: place, pod: place == .podcasts ? podNav : .cat(""), src: place == .msrc ? srcNav : .home)
        guard visits[visitAt] != v else { return }
        visits = Array(visits.prefix(visitAt + 1).suffix(59)) + [v]
        visitAt = visits.count - 1
    }

    /// Back (⌘[) or Forward (⌘]).
    func go(back: Bool) {
        let to = visitAt + (back ? -1 : 1)
        guard visits.indices.contains(to) else { return }
        stepping = true
        defer { stepping = false }
        visitAt = to
        if visits[to].place == .podcasts { podNav = visits[to].pod }
        if visits[to].place == .msrc { srcNav = visits[to].src }
        place = visits[to].place
    }
    /// The show open on the Podcasts page (its feed), or nil.
    var podcastShow: String? {
        get { if case .show(let f) = podNav { return f } else { return nil } }
        set { podNav = newValue.map { .show($0) } ?? .cat("") }
    }
    /// For Add to Daf: a link dropped or pasted, books and PDFs dropped or pasted.
    @ObservationIgnored var addURL: String?
    @ObservationIgnored var addFiles: [URL] = []
    /// Settings, opened from code (the self-test; ⌘, opens it by hand).
    var showSettings = false

    enum Sheet: Identifiable, Hashable {
        case addLink, paper, paperBook(String), addPaper, follow, renameFeed(String), saveView, newShelf(String?), renameShelf(String), feedback, palette, shortcuts
        case editBooks([Int])                // Calibre ids: one book's details, or several at once (BookEdit.swift)
        case mergeBooks([Int]), calibreTrash
        case fillBooks([Int]), calibreNames    // Find details for many; tags, authors and series (CalibreNames.swift)
        var id: String {
            switch self {
            case .addLink: return "addLink"
            case .palette: return "palette"
            case .shortcuts: return "shortcuts"
            case .feedback: return "feedback"
            case .paper: return "paper"
            case .paperBook(let id): return "paper " + id
            case .addPaper: return "addPaper"
            case .follow: return "follow"
            case .renameFeed(let f): return "rename " + f
            case .saveView: return "saveView"
            case .newShelf(let b): return "newShelf " + (b ?? "")
            case .renameShelf(let s): return "renameShelf " + s
            case .editBooks(let ids): return "edit " + ids.map(String.init).joined(separator: ",")
            case .mergeBooks(let ids): return "merge " + ids.map(String.init).joined(separator: ",")
            case .calibreTrash: return "calibreTrash"
            case .fillBooks(let ids): return "fill " + ids.map(String.init).joined(separator: ",")
            case .calibreNames: return "calibreNames"
            }
        }
    }

    /// The list's title: a feed by its name.
    func title(_ p: Place?) -> String {
        switch p {
        case .feedSource(let id)?: return feed(id)?.s("title") ?? "Feed"
        case .view(let id)?: return view(id)?.s("name") ?? "View"
        case .shelf(let id)?: return shelves.first { $0.s("id") == id }?.s("name") ?? "Shelf"
        default: return p?.title ?? "Daf"
        }
    }

    var selected: Item? {
        items.first { $0.id == selection } ?? continueItems.first { $0.id == selection } ?? (held?.id == selection ? held : nil)
    }
    /// A book opened from All Books that Books doesn't list (one without a file, say): open all the same.
    var held: Item?

    /// A book from All Books: its page, in Books.
    func open(book b: J) {
        guard let id = b.s("id") else { return }
        var raw = b.raw
        raw["type"] = "book"
        raw["kind"] = "book"
        raw["has_cover"] = b.b("cover")
        let by = b.strings("authors").joined(separator: " & ")
        if !by.isEmpty { raw["author"] = by; raw["source"] = by }
        held = Item(J(raw))
        place = .books
        Task { try? await Task.sleep(nanoseconds: 300_000_000); selection = id }
    }

    /// The vault's essays on this week's parasha (Reference/torah/<parasha>/), as the reader opens
    /// them: Daf makes each readable when it's first opened, and its highlights go into the same note.
    static func essays(_ t: J) -> [J] {
        t.a("essays").map { e in
            var raw: [String: Any] = ["id": e.s("id") ?? "", "type": "doc", "kind": "article", "title": e.s("title") ?? "", "vault_essay": e.s("path") ?? "",
                                      "source": e.s("author") ?? e.s("series") ?? "Your vault"]
            if let w = e.i("words") { raw["mins"] = max(1, Int((Double(w) / 238).rounded())) }
            if let p = e.d("progress") { raw["progress"] = p }
            if let h = e.i("highlights"), h > 0 { raw["highlights"] = h }
            return J(raw)
        }
    }

    /// A book's page, on Books (from Today, Recovery, a notice).
    func showBook(_ id: String) {
        place = .books
        Task {
            _ = await until(6) { self.items.contains { $0.id == id } }
            selection = id
        }
    }

    private func until(_ timeout: Double, _ cond: () -> Bool) async -> Bool {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if cond() { return true }
            try? await Task.sleep(nanoseconds: 100_000_000)
        }
        return cond()
    }
    var continueItems: [Item] { (home?.a("continue") ?? []).map(Item.init) }

    private var loadTask: Task<Void, Never>?

    init() {
        NotificationCenter.default.addObserver(forName: .dafSignedOut, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.needsSignIn = true }
        }
        needsSignIn = API.shared.cookie == nil
        startClock()
    }

    func reload() {
        loadTask?.cancel()
        loadTask = Task { await load() }
    }

    func load() async {
        guard let place else { return }
        loading = true
        error = nil
        defer { loading = false }
        let pinsAt = pinsChanged
        do {
            async let c = API.shared.json("/api/docs/counts")
            async let t = API.shared.json("/api/today")
            switch place {
            case .today:
                async let h = API.shared.json("/api/home")
                home = try await h
                items = []
            case .library(let tab):
                items = try await docs("library", tab: tab, arg: kind, sort: sortLibrary, filter: listFilter.dict)
                if tab != "archive" { keepForLater(items) }
            case .kind(let k):
                items = try await docs("library", tab: libraryTab, arg: k, sort: sortLibrary, filter: listFilter.dict)
                if libraryTab != "archive" { keepForLater(items) }
            case .shortlist:
                items = try await docs("library", tab: "inbox", arg: "starred", sort: sortLibrary, filter: listFilter.dict)
            case .view(let id):
                if views.isEmpty { await loadViews() }
                guard let v = view(id) else { items = []; break }
                let w = v.s("where") == "feed" ? "feed" : "library"
                items = try await docs(w, tab: v.s("tab") ?? (w == "feed" ? "unseen" : "inbox"), arg: v.s("arg") ?? "", sort: viewSort, filter: viewFilter.dict)
            case .paper:
                items = try await API.shared.json("/api/paper/pages").a("pages").map(PaperPages.item)
            case .onPaper:
                let j = try await API.shared.json("/api/onpaper")
                items = [("Reading", j.a("reading")), ("On the Shelf", j.a("shelf"))].flatMap { section, list in
                    list.map { b in
                        var raw = b.raw
                        raw["type"] = "book"
                        raw["kind"] = "book"
                        raw["source"] = Paper.line(b.o("paper")) ?? b.s("author")
                        raw["section"] = section
                        return Item(J(raw))
                    }
                }
            case .shelf(let id):
                let j = try await API.shared.json("/api/shelves/" + API.enc(id))
                items = j.a("books").map { b in
                    var raw = b.raw
                    raw["type"] = "book"
                    raw["kind"] = "book"
                    raw["source"] = b.s("author") ?? b.s("progress_note")
                    return Item(J(raw))
                }
            case .home:
                home = try await API.shared.json("/api/home")
                items = []
            case .recovery:
                items = []
            case .review, .highlights, .stats, .podcasts, .listen, .sources, .edition, .recents, .music, .feeds, .catalog, .otherLibrary, .areas, .courses, .area, .msrc:
                items = []
            case .manga:
                let j = try await API.shared.json("/api/manga")
                var seen = Set<String>(), out: [Item] = []
                for s in j.a("continue") + j.a("series") {
                    guard let id = s.s("id"), seen.insert(id).inserted else { continue }
                    var raw = s.raw
                    raw["type"] = "series"
                    raw["kind"] = "series"
                    raw["title"] = s.s("name")
                    raw["source"] = plural(s.i("count") ?? 0, "volume") + ((s.i("read") ?? 0) > 0 ? " · \(s.i("read")!) read" : "")
                    raw["thumb"] = s.s("cover").map { "/api/manga/thumb/b/" + API.enc($0) }
                    out.append(Item(J(raw)))
                }
                items = out
            case .torah:
                let t = try await API.shared.json("/api/torah")
                torah = t
                items = (t.a("week") + t.a("divrei") + t.a("listen") + Self.essays(t) + t.a("earlier")).map(Item.init)
            case .feed(let cat):
                if sources == nil { await loadSources() }
                items = try await docs("feed", tab: feedTab, arg: cat, sort: sortFeed, filter: listFilter.dict)
            case .feedSource(let f):
                items = try await docs("feed", tab: feedTab, arg: f, sort: sortFeed, filter: listFilter.dict)
            case .books where !findWords.isEmpty:
                // every word somewhere in a book's title, its author, its series or a shelf it's on
                items = try await API.shared.json("/api/books/search?q=" + API.enc(findWords)).a("books").map { b in
                    var raw = b.raw
                    raw["type"] = "book"
                    raw["kind"] = "book"
                    raw["source"] = b.s("author") ?? b.s("progress_note")
                    raw["section"] = "Found"
                    return Item(J(raw))
                }
            case .books:
                // Each book once, in the first section it's in. Hardcover's Want to Read: the ones Daf has.
                async let hc = try? API.shared.json("/api/hardcover/shelf?status=1")
                async let lib = try? API.shared.json("/api/ebooks")
                let j = try await API.shared.json("/api/books")
                var seen = Set<String>(), out: [Item] = []
                func add(_ b: J, _ section: String, id: String? = nil) {
                    guard let id = id ?? b.s("id"), seen.insert(id).inserted else { return }
                    var raw = b.raw
                    raw["id"] = id
                    raw["type"] = "book"
                    raw["kind"] = "book"
                    raw["source"] = b.s("author") ?? b.s("progress_note")
                    raw["section"] = section
                    out.append(Item(J(raw)))
                }
                let stand = j.a("nightstand")
                for b in stand.isEmpty ? j.a("suggested") : stand { add(b, stand.isEmpty ? "Suggested for the nightstand" : "Nightstand") }
                for b in j.a("paper") { add(b, "On Paper") }              // being read on paper (paperbooks.py)
                for b in await hc?.a("books") ?? [] { if let d = b.s("daf_id") { add(b, "Want to Read", id: d) } }
                for b in j.a("others") { add(b, "Opened lately") }
                for b in await lib?.a("books") ?? [] { add(b, "Your library") }
                items = out
            case .search:
                let q = query.trimmingCharacters(in: .whitespaces)
                guard q.count >= 2 else { items = []; break }
                let j = try await API.shared.json("/api/search?q=" + API.enc(q))
                items = j.a("docs").map(Item.init) + j.a("books").map { b in
                    var raw = b.raw
                    raw["type"] = "book"
                    raw["kind"] = "book"
                    return Item(J(raw))
                }
            }
            counts = try await c
            let fresh = try await t
            if pinsChanged != pinsAt, let mine = today?.o("settings")?.raw["nav_pins"] {   // pinned here while it loaded
                var r = fresh.raw, st = r["settings"] as? [String: Any] ?? [:]
                st["nav_pins"] = mine
                r["settings"] = st
                today = J(r)
            } else { today = fresh }
            Theme.shared.adopt(today?.o("settings")?.o("appearance"))
            needsSignIn = false
            if !keptBooks { keptBooks = true; keepNightstand() }
        } catch is CancellationError {
        } catch let e as APIError where e.status == 401 {
            needsSignIn = true
        } catch {
            if (error as? URLError)?.code != .cancelled { self.error = error.localizedDescription }
        }
    }

    /// A list from Daf as the page asks for it: the Library by kind ("starred" for the Shortlist), the
    /// Feed by folder or by feed, in an order, with the filters.
    private func docs(_ w: String, tab: String, arg: String?, sort: String, filter: [String: Any]) async throws -> [Item] {
        var q = "/api/docs?where=\(w)&tab=\(API.enc(tab))&sort=\(API.enc(sort))&limit=200"
        if let arg, !arg.isEmpty {
            q += w == "feed" ? (arg.hasPrefix("feed/") ? "&feed=" : "&cat=") + API.enc(arg) : "&kind=" + API.enc(arg)
        }
        for (k, v) in filter.sorted(by: { $0.key < $1.key }) { q += "&\(k)=" + API.enc((v as? Bool).map { $0 ? "1" : "0" } ?? "\(v)") }
        let words = findWords
        if !words.isEmpty { q += "&q=" + API.enc(words) + (findEvery ? "&every=1" : "") }
        let j = try await API.shared.json(q)
        found = words.isEmpty ? nil : j.o("found")
        return j.a("items").map(Item.init)
    }

    /// A new place: nothing chosen, a saved view's tag (or none), the list again.
    func placeChanged() {
        multi = []
        if !findQ.isEmpty || findEvery { findQ = ""; findEvery = false; findTask?.cancel() }
        found = nil
        if case .view? = place { viewAsSaved(load: false) } else { tag = nil }
        reload()
    }

    // a saved view's order and filters, as changed here before Update the View
    var viewSort = "new"
    var viewFilter = ListFilter()

    /// The view open, as it was saved.
    func viewAsSaved(load: Bool = true) {
        guard case .view(let id)? = place, let v = view(id) else { return }
        viewSort = v.s("sort") ?? "new"
        viewFilter = ListFilter(v.o("filter")?.raw ?? [:])
        tag = v.s("tag").flatMap { $0.isEmpty ? nil : $0 }
        if load { reload() }
    }

    var viewChanged: Bool {
        guard case .view(let id)? = place, let v = view(id) else { return false }
        return viewSort != (v.s("sort") ?? "new") || viewFilter != ListFilter(v.o("filter")?.raw ?? [:]) || (tag ?? "") != (v.s("tag") ?? "")
    }

    /// Update the View: its order, filters and tag, as they are now, for every device.
    func updateView() async {
        guard case .view(let id)? = place else { return }
        let list: [[String: Any]] = views.map { v in
            guard v.s("id") == id else { return v.raw }
            var raw = v.raw
            raw["sort"] = viewSort
            raw["filter"] = viewFilter.dict
            raw["tag"] = tag ?? ""
            return raw
        }
        if await saveViews(list) { say("The view is updated") }
    }

    // MARK: saved views and shelves

    func view(_ id: String) -> J? { views.first { $0.s("id") == id } }

    func loadViews() async { if let v = try? await API.shared.json("/api/views") { views = v.a("views") } }
    func loadShelves() async { if let s = try? await API.shared.json("/api/shelves") { shelves = s.a("shelves") } }

    /// The list as it is now, as a view (nil where there's no list to keep: Today, Books, …).
    func currentView(named name: String) -> [String: Any]? {
        var v: [String: Any] = ["name": name, "tag": tag ?? "", "filter": listFilter.dict]
        switch place {
        case .library(let tab)?: v["where"] = "library"; v["arg"] = kind; v["tab"] = tab; v["sort"] = sortLibrary
        case .kind(let k)?: v["where"] = "library"; v["arg"] = k; v["tab"] = libraryTab; v["sort"] = sortLibrary
        case .shortlist?: v["where"] = "library"; v["arg"] = "starred"; v["tab"] = "inbox"; v["sort"] = sortLibrary
        case .feed(let cat)?: v["where"] = "feed"; v["arg"] = cat ?? ""; v["tab"] = feedTab; v["sort"] = sortFeed
        case .feedSource(let f)?: v["where"] = "feed"; v["arg"] = f; v["tab"] = feedTab; v["sort"] = sortFeed
        default: return nil
        }
        return v
    }

    func saveViews(_ list: [[String: Any]]) async -> Bool {
        do {
            let r = J(try await API.shared.send("PUT", "/api/views", ["views": list]))
            views = r?.a("views") ?? views
            return true
        } catch { self.error = error.localizedDescription; return false }
    }

    func saveCurrentView(named name: String) async -> Bool {
        guard let v = currentView(named: name) else { return false }
        let before = Set(views.compactMap { $0.s("id") })
        guard await saveViews(views.map(\.raw) + [v]) else { return false }
        if let new = views.first(where: { !before.contains($0.s("id") ?? "") })?.s("id") { place = .view(new) }
        say("Saved in the sidebar")
        return true
    }

    func removeView(_ id: String) async {
        guard await saveViews(views.filter { $0.s("id") != id }.map(\.raw)) else { return }
        if place == .view(id) { place = .library("inbox") }
        say("View removed")
    }

    @discardableResult
    func newShelf(_ name: String, with book: String? = nil) async -> Bool {
        var body: [String: Any] = ["name": name]
        if let book { body["book"] = book }
        do {
            let r = J(try await API.shared.send("POST", "/api/shelves", body))
            shelves = r?.a("shelves") ?? shelves
            say(book == nil ? "Shelf made" : "On the new shelf")
            return true
        } catch { self.error = error.localizedDescription; return false }
    }

    @discardableResult
    func renameShelf(_ id: String, to name: String) async -> Bool {
        do {
            let r = J(try await API.shared.send("PUT", "/api/shelves/" + API.enc(id), ["name": name]))
            shelves = r?.a("shelves") ?? shelves
            return true
        } catch { self.error = error.localizedDescription; return false }
    }

    func deleteShelf(_ id: String) async {
        do {
            let r = J(try await API.shared.send("DELETE", "/api/shelves/" + API.enc(id), nil))
            shelves = r?.a("shelves") ?? shelves
            if place == .shelf(id) { place = .books }
            say("Shelf deleted")
        } catch { self.error = error.localizedDescription }
    }

    /// A book on a shelf, or off it.
    func shelve(_ book: String, on shelf: String, _ on: Bool) async -> Bool {
        do {
            let r = J(try await API.shared.send(on ? "PUT" : "DELETE", "/api/shelves/\(API.enc(shelf))/books/\(API.enc(book))", nil))
            switch r?.s("kindle") {           // a Kindle shelf: it moves, or goes, at the Kindle's next sync
            case "moves": say("It moves there on the Kindle at its next sync")
            case "sent": say("It goes to the Kindle at its next sync")
            default: break
            }
            await loadShelves()
            if place == .shelf(shelf) { await load() }
            return true
        } catch { self.error = error.localizedDescription; return false }
    }

    // MARK: several at once

    /// Several chosen, all moved at once (/api/docs/bulk), with Undo putting each back where it was.
    func bulk(_ chosen: [Item], _ status: String) async {
        let docs = chosen.filter(\.isDoc)
        guard !docs.isEmpty else { return }
        let back = Dictionary(grouping: docs, by: { $0.status ?? ($0.whereIn == "feed" ? "unseen" : "inbox") }).mapValues { $0.map(\.id) }
        do {
            let r = J(try await API.shared.send("POST", "/api/docs/bulk", ["ids": docs.map(\.id), "status": status]))
            let done = Set((r?.list("done") ?? []).compactMap { $0 as? String })
            let failed = (r?.list("failed") ?? []).count
            items.removeAll { done.contains($0.id) && $0.status != status }
            multi = []
            counts = try? await API.shared.json("/api/docs/counts")
            let verb = ["archive": "archived", "later": "moved to Later", "inbox": "back in the Inbox", "seen": "marked seen",
                        "unseen": "marked unseen", "deleted": "deleted"][status] ?? status
            let action = ["archive": "Archive", "later": "Read Later", "inbox": "Back to Inbox", "seen": "Mark Seen", "unseen": "Mark Unseen", "deleted": "Delete"][status]
            say("\(done.count) \(verb)" + (failed > 0 ? "; \(failed) didn't move" : ""), undo: action) { [weak self] in
                guard let self else { return }
                for (st, ids) in back { _ = try? await API.shared.send("POST", "/api/docs/bulk", ["ids": ids, "status": st]) }
                self.say("Put back")
                await self.load()
            }
        } catch { self.error = error.localizedDescription }
    }

    /// Articles to the Kindle: one book of them, by way of the folder it shares (/api/kindle/send).
    func sendToKindle(_ ids: [String]) async {
        guard !ids.isEmpty else { return }
        do {
            let r = J(try await API.shared.send("POST", "/api/kindle/send", ["ids": ids]))
            let n = r?.i("count") ?? 0, skipped = (r?.list("skipped") ?? []).count
            say((n <= 1 ? "Sent to the Kindle" : "\(n) sent to the Kindle, as one book") + (skipped > 0 ? "; \(skipped) had no text to send" : ""))
        } catch { self.error = error.localizedDescription }
    }

    // MARK: acting on an item

    /// Done in the Library (archive), seen in the Feed.
    func done(_ item: Item) async {
        let to = item.whereIn == "feed" ? (item.status == "seen" ? "unseen" : "seen") : (item.status == "archive" ? "inbox" : "archive")
        await move(item, to: to, saying: ["seen": "Marked seen", "unseen": "Back in Unseen", "archive": "Archived", "inbox": "Back in the Inbox"][to] ?? "Done")
    }
    func later(_ item: Item) async {
        let to = item.status == "later" ? "inbox" : "later"
        await move(item, to: to, saying: to == "later" ? "Later" : "Back in the Inbox")
    }

    /// A status change with Undo putting it back, as every change on the page has.
    func move(_ item: Item, to status: String, saying: String) async {
        let was = item.status ?? (item.whereIn == "feed" ? "unseen" : "inbox")
        guard await setStatus(item, status) else { return }
        say(saying, undo: saying) { [weak self] in
            guard let self else { return }
            _ = try? await API.shared.send("POST", "/api/docs/\(API.enc(item.id))/status", ["status": was])
            await self.load()
            self.selection = item.id
        }
    }

    /// The Shortlist (a star), on or off (/api/docs/{id}/star).
    func star(_ item: Item) async {
        let on = !item.j.b("starred")
        do {
            try await API.shared.send("PUT", "/api/docs/\(API.enc(item.id))/star", ["starred": on])
            if let k = items.firstIndex(where: { $0.id == item.id }) {
                var raw = items[k].j.raw
                raw["starred"] = on
                items[k] = Item(J(raw))
            }
            counts = try? await API.shared.json("/api/docs/counts")
            say(on ? "On the Shortlist" : "Off the Shortlist")
        } catch { self.error = error.localizedDescription }
    }

    /// The next (1) or previous (-1) in the list, opened.
    func step(_ d: Int) {
        let list = shown
        guard !list.isEmpty else { return }
        let k = list.firstIndex { $0.id == selection } ?? (d > 0 ? -1 : list.count)
        let n = k + d
        guard list.indices.contains(n) else { say(d > 0 ? "That's the last one" : "That's the first one"); return }
        selection = list[n].id
    }

    /// Sync Now: Daf reads every source again (/api/sync).
    func syncNow() async {
        do {
            try await API.shared.send("POST", "/api/sync", [:])
            say("Synced")
            await load()
        } catch { self.error = error.localizedDescription }
    }

    @discardableResult
    func setStatus(_ item: Item, _ status: String) async -> Bool {
        do {
            try await API.shared.send("POST", "/api/docs/\(API.enc(item.id))/status", ["status": status])
            if let i = items.firstIndex(where: { $0.id == item.id }) {
                let next = items.indices.contains(i + 1) ? items[i + 1].id : (i > 0 ? items[i - 1].id : nil)
                items.remove(at: i)
                // as Mail does: the next one opens (Settings › Reader turns it off)
                if selection == item.id { selection = (UserDefaults.standard.object(forKey: "autoAdvance") as? Bool ?? true) ? next : nil }
            }
            counts = try? await API.shared.json("/api/docs/counts")
            return true
        } catch { self.error = error.localizedDescription; return false }
    }

    /// Where an item opens in a window of its own (a double-click, Open in a New Window).
    func route(for item: Item) -> String? {
        let id = API.enc(item.id)
        if item.isSeries || item.isPaper { return nil }
        if item.isBook { return item.j.b("readable") ? "#ebook/" + id : nil }
        switch item.kind {
        case "pdf": return "#pdf/" + id
        case "video", "podcast": return "#read/" + id
        case "manga": return "#mread/" + id
        default: return "#read/" + id
        }
    }

    /// Delete, with Undo putting it back where it was.
    func delete(_ item: Item) async {
        let was = item.status ?? (item.whereIn == "feed" ? "unseen" : "inbox")
        guard await setStatus(item, "deleted") else { return }
        if reader?.id == item.id { reader?.stop() }
        say("Deleted", undo: "Delete") { [weak self] in
            guard let self else { return }
            do {
                try await API.shared.send("POST", "/api/docs/\(API.enc(item.id))/status", ["status": was])
                self.say("Back in \(["later": "Later", "archive": "the Archive", "unseen": "the Feed", "seen": "the Feed"][was] ?? "the Inbox")")
                await self.load()
                self.selection = item.id
            } catch { self.error = error.localizedDescription }
        }
    }

    func saveToLibrary(_ item: Item) async {
        if item.whereIn == "podcast", let r = reader, r.id == item.id { await r.saveToLibrary(); reload(); return }   // the episode plays on
        do {
            try await API.shared.send("POST", "/api/docs/\(API.enc(item.id))/save", [:])
            counts = try? await API.shared.json("/api/docs/counts")
        } catch { self.error = error.localizedDescription }
    }

    /// The places pinned in the sidebar, changed here (Settings › Sidebar): kept with today's settings.
    /// Bumped when the pins change here: a load that started before keeps them, not the server's older answer.
    @ObservationIgnored private var pinsChanged = 0

    func pinned(_ keys: [String]) {
        pinsChanged += 1
        guard var t = today?.raw else { return }
        var s = t["settings"] as? [String: Any] ?? [:]
        s["nav_pins"] = keys
        t["settings"] = s
        today = J(t)
    }

    /// A show's page on the Podcasts page (episodes.show).
    func showPodcast(_ feed: String) {
        podNav = .show(feed)
        place = .podcasts
        NSApp.activate()
    }

    /// Go to It (the player): an episode's or an article's page, a book's, or the Podcasts page.
    func goTo(_ route: String) {
        let parts = route.drop { $0 == "#" }.split(separator: "/").map { $0.removingPercentEncoding.map(String.init) ?? String($0) }
        switch parts.first {
        case "podcasts":
            podNav = parts.count > 2 && parts[1] == "abs" ? .abs(parts[2]) : .cat(parts.count > 1 ? parts[1] : "")
            place = .podcasts
            NSApp.activate()
        case "edition":
            place = .edition
            NSApp.activate()
        case "learn":
            place = parts.count < 2 ? .areas : parts[1] == "courses" ? .courses : .area(parts[1])
        case "msrc":
            srcNav = SrcNav(route: Array(parts.dropFirst()))
            place = .msrc
            NSApp.activate()
        case "feeds":
            place = .feeds
            NSApp.activate()
        case "catalog":
            place = .catalog
            NSApp.activate()
        case "otherlibrary":
            place = .otherLibrary
            if parts.count > 2, parts[1] == "t" { OtherLib.shared.open(parts.dropFirst(2).joined(separator: "/")) }
            else if parts.count > 1, parts[1] == "all" { OtherLib.shared.open("") }
            NSApp.activate()
        case "book" where parts.count > 1:
            place = .books
            let id = parts[1]
            Task { try? await Task.sleep(nanoseconds: 300_000_000); selection = id }
            NSApp.activate()
        default:
            openRoute = route
        }
    }

    /// Settings at one of its pages (PrefPage: "appearance", "podcasts"…).
    func openSettings(_ page: String) {
        UserDefaults.standard.set(page, forKey: "prefsTab")
        showSettings = true
    }

    // MARK: counts for the sidebar

    func count(_ p: Place) -> Int? {
        guard let counts else { return nil }
        switch p {
        case .shortlist: return counts.i("starred").flatMap { $0 > 0 ? $0 : nil }
        case .catalog: return Catalog.shared.loaded && Catalog.shared.total > 0 ? Catalog.shared.total : nil     // once All Books has been opened
        case .review:
            guard let r = today?.o("review"), let total = r.i("total") else { return nil }
            let left = total - (r.i("done") ?? 0)
            return left > 0 ? left : nil
        case .library(let tab):
            if tab == "inbox" { return counts.o("library")?.raw.values.compactMap { ($0 as? NSNumber)?.intValue }.reduce(0, +) }
            return nil
        case .home:
            return counts.o("library")?.raw.values.compactMap { ($0 as? NSNumber)?.intValue }.reduce(0, +)
        case .kind(let k):
            return counts.o("library")?.i(k).flatMap { $0 > 0 ? $0 : nil }
        case .feed(let cat):
            if let cat { return counts.o("feed")?.i(cat) }
            return counts.i("feed_total")
        case .feedSource(let id):
            return feed(id)?.i("count")
        default: return nil
        }
    }

    var feedCategories: [String] { (counts?.o("feed")?.raw.keys.map { $0 } ?? []).sorted() }
}

import AppKit
import SwiftUI

// Sefaria's library (web/sefaria.js, daf/sefaria.py, docs/torah.md): the Torah page's Library, a book's chapters,
// and in the reader a verse's connections and the chapters on either side. A chapter opens in the reader as the
// week's parasha does, so highlights and reading time work the same.

@MainActor
@Observable
final class SefariaLib {
    static let shared = SefariaLib()

    enum Spot: Hashable { case shelf([String]), book(String) }

    /// The Torah page's half: "week" or "lib".
    var tab = UserDefaults.standard.string(forKey: "torahTab") ?? "week" {
        didSet { UserDefaults.standard.set(tab, forKey: "torahTab") }
    }
    var spot: Spot = .shelf([])
    /// Where Back goes.
    var trail: [Spot] = []
    var shelf: J?
    var book: J?
    var failed: String?
    /// What Sefaria made of the search (GET /api/sefaria/find), and the words it was for.
    var found: J?
    var foundQ = ""
    var finding = false
    /// The ref being opened.
    var opening: String?
    /// A long book's parts that are open, by book.
    var unfolded: [String: Set<String>] = [:]
    @ObservationIgnored private var findN = 0
    @ObservationIgnored private var enterQ: String?
    /// A verse to bring into view once its chapter is laid out: the doc and the block.
    @ObservationIgnored var pendingAt: (id: String, at: Int)?

    func go(_ s: Spot) {
        if s != spot { trail.append(spot) }
        spot = s
        AppModel.shared.findQ = ""
    }

    func back() {
        guard let s = trail.popLast() else { return }
        spot = s
    }

    func load() async {
        failed = nil
        do {
            switch spot {
            case .shelf(let p):
                if shelf?.list("path").count != p.count || (shelf?.a("path").compactMap { $0.s("c") } ?? []) != p { shelf = nil }
                let j = try await API.shared.json("/api/sefaria/toc?path=" + API.enc(p.joined(separator: "/")))
                if spot == .shelf(p) { shelf = j }
            case .book(let t):
                if book?.s("title") != t { book = nil }
                let j = try await API.shared.json("/api/sefaria/book?title=" + API.enc(t))
                if spot == .book(t) { book = j }
            }
        } catch { failed = error.localizedDescription }
    }

    /// What's typed, searched a moment after it stops changing; Enter opens the first answer to what's in the
    /// box once it's here.
    func search(_ q: String) async {
        let n = { findN += 1; return findN }()
        let words = q.trimmingCharacters(in: .whitespaces)
        guard !words.isEmpty else { found = nil; foundQ = ""; finding = false; enterQ = nil; return }
        finding = true
        try? await Task.sleep(nanoseconds: 220_000_000)
        guard n == findN else { return }
        do {
            let r = try await API.shared.json("/api/sefaria/find?q=" + API.enc(words))
            guard n == findN else { return }
            found = r
            foundQ = q
            finding = false
            if enterQ == q { enterQ = nil; await first() }
        } catch {
            if n == findN { found = nil; failed = error.localizedDescription; finding = false; enterQ = nil }
        }
    }

    func enter(_ q: String) {
        if foundQ == q, found != nil, !finding { Task { await first() } } else { enterQ = q }
    }

    /// The search's answers as rows: what to show, what's under it, and what it does.
    enum Act: Hashable { case open(String), node(String), book(String), shelf([String]) }
    var answers: [(label: String, sub: String, act: Act)] {
        guard let r = found else { return [] }
        var out: [(label: String, sub: String, act: Act)] = []
        if let ref = r.s("ref") { out.append((ref, "Read", .open(ref))) }
        if let b = r.s("book") { out.append((b, "", .book(b))) }
        if let g = r.s("go") { out.append((g, "", .node(g))) }
        for x in r.a("hits") {
            let t = x.s("t") ?? ""
            if let path = x.list("path") as? [String], !path.isEmpty {
                out.append((t, path.dropLast().joined(separator: " › "), .shelf(path)))
            } else if let ref = x.s("ref"), ref != r.s("book"), ref != r.s("go") {
                out.append((t, t != ref && !Self.isHe(t) ? ref : "", .node(ref)))
            }
        }
        return out
    }

    private func first() async {
        if let a = answers.first { await act(a.act) }
    }

    func act(_ a: Act) async {
        switch a {
        case .open(let ref): await open(ref)
        case .node(let ref): await node(ref)
        case .book(let t): go(.book(t))
        case .shelf(let p): go(.shelf(p))
        }
    }

    /// A chapter (or a verse: its chapter, at the verse), opened in the reader.
    func open(_ ref: String) async {
        opening = ref
        defer { opening = nil }
        do {
            let r = try await API.shared.json("/api/sefaria/open?ref=" + API.enc(ref))
            guard let id = r.s("id") else { return }
            await Self.show(id, at: r.i("at"))
        } catch { AppModel.shared.say(error.localizedDescription) }
    }

    /// A title from the search: a book opens its page, a part of one (a Siddur's prayer) opens to read.
    func node(_ ref: String) async {
        opening = ref
        defer { opening = nil }
        do {
            let r = try await API.shared.json("/api/sefaria/go?ref=" + API.enc(ref))
            if let b = r.s("book") { go(.book(b)) }
            else if let id = r.s("id") { await Self.show(id, at: r.i("at")) }
        } catch { AppModel.shared.say(error.localizedDescription) }
    }

    /// A Sefaria doc in the reader beside the list, on the Torah page.
    static func show(_ id: String, at: Int?) async {
        let m = AppModel.shared
        guard let d = try? await API.shared.json("/api/docs/" + API.enc(id)) else { return }
        shared.pendingAt = at.map { (id, $0) }
        if m.place != .torah { m.place = .torah }
        m.held = Item(d)
        if m.selection == id, let r = m.reader, r.id == id, let at {          // already open: to the verse
            shared.pendingAt = nil
            r.reveal(block: at)
        }
        m.selection = id
    }

    /// The book's page, from a chapter (its Library half).
    func showBook(_ title: String) {
        let m = AppModel.shared
        if m.place != .torah { m.place = .torah }
        tab = "lib"
        go(.book(title))
    }

    static func isHe(_ s: String?) -> Bool { (s ?? "").unicodeScalars.contains { (0x0590...0x05FF).contains($0.value) } }

    /// "…, Preparatory Prayers, Netilat Yadayim" → its last part.
    static func short(_ r: String) -> String { r.count > 26 && r.contains(", ") ? String(r.components(separatedBy: ", ").last ?? r) : r }

    /// Sefaria's bits of HTML as plain words.
    static func plain(_ html: String?) -> String {
        let s = (html ?? "").replacingOccurrences(of: "<br\\s*/?>", with: "\n", options: .regularExpression)
            .replacingOccurrences(of: "<[^>]+>", with: "", options: .regularExpression)
        return InlineHTML.decode(s).trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

/// The Torah page's Library half: Recent and Sefaria's shelves, a shelf, a book's chapters, and the search.
struct SefariaLibrary: View {
    @Environment(AppModel.self) private var model
    @State private var lib = SefariaLib.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            if !model.findWords.isEmpty { finding }
            else {
                switch lib.spot {
                case .shelf(let p): shelfView(p)
                case .book(let t): bookView(t)
                }
            }
            if let f = lib.failed { Text(f).foregroundStyle(.secondary) }
            Text("Sefaria").font(.caption).foregroundStyle(.tertiary)
        }
        .task(id: lib.spot) { await lib.load() }
        .task(id: model.findQ) { await lib.search(model.findQ) }
    }

    // MARK: the search

    @ViewBuilder private var finding: some View {
        let rows = lib.answers
        if lib.finding && lib.foundQ != model.findQ { ProgressView().frame(maxWidth: .infinity) }
        else if rows.isEmpty { Text("Nothing on Sefaria by that name").foregroundStyle(.secondary) }
        else {
            sefCard {
                ForEach(Array(rows.enumerated()), id: \.offset) { _, a in
                    sefRow(a.label, nil, tail: a.sub, chevron: a.sub != "Read") { Task { await lib.act(a.act) } }
                }
            }
        }
    }

    // MARK: a shelf

    private func crumbs(_ path: [String]) -> some View {
        HStack(spacing: 4) {
            if !lib.trail.isEmpty {
                Button { lib.back() } label: { Image(systemName: "chevron.left") }.buttonStyle(.borderless).help("Back")
            }
            Button("Library") { lib.go(.shelf([])) }.buttonStyle(.link)
            ForEach(Array(path.enumerated()), id: \.offset) { i, p in
                Text("›").foregroundStyle(.tertiary)
                Button(p) { lib.go(.shelf(Array(path.prefix(i + 1)))) }.buttonStyle(.link)
            }
        }
        .font(.callout)
        .lineLimit(1)
    }

    @ViewBuilder private func shelfView(_ path: [String]) -> some View {
        if let t = lib.shelf {
            let here = t.a("path")
            if here.isEmpty {
                let recent = t.a("recent")
                if !recent.isEmpty {
                    Text("Recent").font(.headline)
                    sefCard {
                        ForEach(recent, id: \.self) { r in
                            sefRow(r.s("title") ?? "", r.s("he"), tail: (r.d("progress") ?? 0) > 0 ? "\(Int((r.d("progress") ?? 0).rounded()))%" : "", chevron: false) {
                                Task { if let id = r.s("id") { await SefariaLib.show(id, at: nil) } }
                            }
                        }
                    }
                }
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 130), spacing: 10)], spacing: 10) {
                    ForEach(t.a("items").filter { $0.s("c") != nil }, id: \.self) { x in
                        Button { lib.go(.shelf([x.s("c") ?? ""])) } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(x.s("c") ?? "").fontWeight(.semibold)
                                if let he = x.s("he") { Text(he).font(.callout).foregroundStyle(.secondary).environment(\.layoutDirection, .rightToLeft) }
                            }
                            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
                            .padding(10)
                            .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.08)))
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
            } else {
                let names = here.compactMap { $0.s("c") }
                crumbs(Array(names.dropLast()))
                heading(names.last ?? "", here.last?.s("he"))
                sefCard {
                    ForEach(t.a("items"), id: \.self) { x in
                        if let c = x.s("c") {
                            sefRow(c, x.s("he"), tail: "\(x.i("count") ?? 0)", chevron: true) { lib.go(.shelf(names + [c])) }
                        } else if let b = x.s("b") {
                            sefRow(b, x.s("he"), tail: "", chevron: true) { lib.go(.book(b)) }
                        }
                    }
                }
            }
        } else if lib.failed == nil { ProgressView().frame(maxWidth: .infinity) }
    }

    // MARK: a book

    @ViewBuilder private func bookView(_ title: String) -> some View {
        if let b = lib.book {
            crumbs(b.strings("cats"))
            heading(b.s("title") ?? title, b.s("he"))
            if let n = b.o("node") {
                let kids = n.a("kids")
                let fold = kids.count > 1 && Self.size(n) > 80              // a long book (the Siddur, the Zohar): its parts fold
                NodeView(node: n, read: b.o("read"), depth: 0, fold: fold ? (b.s("title") ?? title) : nil)
            }
        } else if lib.failed == nil { ProgressView().frame(maxWidth: .infinity) }
    }

    static func size(_ n: J) -> Int {
        let kids = n.a("kids")
        if !kids.isEmpty { return kids.reduce(0) { $0 + size($1) } }
        return n.b("open") ? 1 : n.list("secs").count
    }

    private func heading(_ t: String, _ he: String?) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(t).font(.title2.weight(.semibold))
            Spacer()
            if let he { Text(he).font(.title3).foregroundStyle(.secondary) }
        }
    }
}

/// A card of rows, as the Library's lists are.
@ViewBuilder func sefCard<C: View>(@ViewBuilder _ c: () -> C) -> some View {
    VStack(alignment: .leading, spacing: 0) { c() }
        .padding(.horizontal, 10).padding(.vertical, 4)
        .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.06)))
}

/// A row of the Library: its name (and the Hebrew), what's at its end, and a chevron for a place to go.
func sefRow(_ label: String, _ he: String?, tail: String, chevron: Bool, busy: Bool = false, _ go: @escaping () -> Void) -> some View {
    Button(action: go) {
        HStack(spacing: 8) {
            Text(label).fontWeight(.medium).lineLimit(2)
            if let he, !he.isEmpty { Text(he).foregroundStyle(.secondary).lineLimit(1) }
            Spacer(minLength: 6)
            if busy { ProgressView().controlSize(.small) }
            if !tail.isEmpty { Text(tail).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            if chevron { Image(systemName: "chevron.right").font(.caption).foregroundStyle(.tertiary) }
        }
        .padding(.vertical, 7)
        .contentShape(Rectangle())
    }
    .buttonStyle(.plain)
}

/// A book's parts: a part of parts gets a heading, a part with chapters a grid of them, a part that's one text a row.
struct NodeView: View {
    @State private var lib = SefariaLib.shared
    let node: J
    let read: J?
    let depth: Int
    let fold: String?

    var body: some View {
        let kids = node.a("kids")
        if !kids.isEmpty {
            let inner = VStack(alignment: .leading, spacing: 10) {
                ForEach(Array(groups(kids).enumerated()), id: \.offset) { _, g in
                    if g.allSatisfy({ $0.b("open") }) {
                        sefCard { ForEach(g, id: \.self) { k in openRow(k) } }
                    } else {
                        ForEach(g, id: \.self) { k in NodeView(node: k, read: read, depth: depth + 1, fold: depth == 0 ? fold : nil) }
                    }
                }
            }
            titled(inner)
        } else if node.b("open") {
            sefCard { openRow(node) }
        } else {
            titled(grid)
        }
    }

    /// Rows that are one text each stay together in one card; a part with parts or chapters stands alone.
    private func groups(_ kids: [J]) -> [[J]] {
        var out: [[J]] = [], cur: [J] = []
        for k in kids {
            if k.b("open") { cur.append(k) } else { if !cur.isEmpty { out.append(cur); cur = [] }; out.append([k]) }
        }
        if !cur.isEmpty { out.append(cur) }
        return out
    }

    @ViewBuilder private func titled<C: View>(_ inner: C) -> some View {
        if let t = node.s("t") {
            let ref = node.s("ref") ?? t
            if let fold {
                DisclosureGroup(isExpanded: Binding(get: { lib.unfolded[fold]?.contains(ref) == true }, set: { on in
                    var s = lib.unfolded[fold] ?? []
                    if on { s.insert(ref) } else { s.remove(ref) }
                    lib.unfolded[fold] = s
                })) { inner.padding(.top, 6) } label: { head(t, size: .headline, count: SefariaLibrary.size(node)) }
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    head(t, size: depth > 1 ? .subheadline : .headline, count: nil)
                    inner
                }
            }
        } else {
            VStack(alignment: .leading, spacing: 6) {
                if let name = node.s("name"), node.a("kids").isEmpty, depth > 0 { Text(name).font(.subheadline).foregroundStyle(.secondary) }
                inner
            }
        }
    }

    private func head(_ t: String, size: Font, count: Int?) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(t).font(size.weight(.semibold))
            if let he = node.s("he") { Text(he).foregroundStyle(.secondary) }
            Spacer()
            if let count { Text("\(count)").font(.caption).foregroundStyle(.secondary) }
        }
    }

    private func openRow(_ k: J) -> some View {
        let ref = k.s("ref") ?? "", pr = read?.d(ref)
        let opened = read?.raw[ref] != nil
        return sefRow(k.s("t") ?? ref, k.s("he"), tail: opened ? ((pr ?? 0) > 0 ? "\(Int((pr ?? 0).rounded()))%" : "·") : "", chevron: false,
                   busy: lib.opening == ref) { Task { await lib.open(ref) } }
    }

    /// The chapters: a tractate's two sides of each daf together, 7a beside 7b.
    @ViewBuilder private var grid: some View {
        let secs = node.strings("secs"), base = node.s("ref") ?? ""
        let daf = !secs.isEmpty && secs.allSatisfy { $0.range(of: "^\\d+[ab]$", options: .regularExpression) != nil }
        if daf {
            let pairs = Self.pairs(secs)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 96), spacing: 8)], alignment: .leading, spacing: 8) {
                ForEach(Array(pairs.enumerated()), id: \.offset) { _, p in
                    HStack(spacing: 2) {
                        if let a = p.1 { sec(base, a) } else { Color.clear.frame(width: 44, height: 30) }
                        if let b = p.2 { sec(base, b) } else { Color.clear.frame(width: 44, height: 30) }
                    }
                }
            }
        } else {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 44), spacing: 6)], alignment: .leading, spacing: 6) {
                ForEach(secs, id: \.self) { s in sec(base, s) }
            }
        }
    }

    static func pairs(_ secs: [String]) -> [(Int, String?, String?)] {
        var out: [(Int, String?, String?)] = []
        for s in secs {
            let k = Int(s.dropLast()) ?? 0
            if let i = out.firstIndex(where: { $0.0 == k }) {
                if s.hasSuffix("a") { out[i].1 = s } else { out[i].2 = s }
            } else { out.append((k, s.hasSuffix("a") ? s : nil, s.hasSuffix("b") ? s : nil)) }
        }
        return out
    }

    private func sec(_ base: String, _ s: String) -> some View {
        let ref = base + " " + s, opened = read?.raw[ref] != nil, done = (read?.d(ref) ?? 0) >= 95
        return Button { Task { await lib.open(ref) } } label: {
            Text(s)
                .font(.callout.monospacedDigit())
                .frame(width: 44, height: 30)
                .background(RoundedRectangle(cornerRadius: 6).fill(done ? Color.daf.opacity(0.28) : opened ? Color.daf.opacity(0.12) : Color.secondary.opacity(0.08)))
                .overlay { if lib.opening == ref { ProgressView().controlSize(.small) } }
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(ref + (done ? ", read" : opened ? ", opened" : ""))
    }
}

/// A verse's connections, three levels: the categories, a category's books, a book's words on the verse
/// (each with Open). Back goes up a level; Escape closes it.
struct SefariaLinks: View {
    let ref: String
    let close: () -> Void
    @State private var cats: [J]?
    @State private var failed: String?
    @State private var cat: Int?
    @State private var book: Int?
    @State private var shown = 8
    @State private var texts: [J?] = []
    @AppStorage("torahLang") private var lang = "both"

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            head
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if let failed { Text(failed).foregroundStyle(.secondary).padding(12) }
                    else if let cats {
                        if let c = cat, c < cats.count {
                            let books = cats[c].a("books")
                            if let b = book, b < books.count { words(books[b]) }
                            else {
                                ForEach(Array(books.enumerated()), id: \.offset) { i, bk in
                                    line(bk.s("t") ?? "", bk.s("he"), "\(bk.list("refs").count)") { book = i; shown = 8; Task { await loadTexts(bk) } }
                                }
                            }
                        } else if cats.isEmpty { Text("No connections").foregroundStyle(.secondary).padding(12) }
                        else {
                            ForEach(Array(cats.enumerated()), id: \.offset) { i, c in
                                line(c.s("cat") ?? "", nil, "\(c.i("n") ?? 0)") { cat = i }
                            }
                        }
                    } else { ProgressView().frame(maxWidth: .infinity).padding(20) }
                }
                .padding(.horizontal, 6)
            }
        }
        .frame(width: 440, height: 480)
        .task {
            do { cats = try await API.shared.json("/api/sefaria/links?ref=" + API.enc(ref)).a("cats") }
            catch { failed = error.localizedDescription }
        }
    }

    private var title: (String, String?) {
        guard let cats, let c = cat, c < cats.count else { return (ref, nil) }
        if let b = book, b < cats[c].a("books").count { return (cats[c].a("books")[b].s("t") ?? "", ref) }
        return (cats[c].s("cat") ?? "", ref)
    }

    private var head: some View {
        HStack(spacing: 8) {
            if cat != nil {
                Button { if book != nil { book = nil; texts = [] } else { cat = nil } } label: { Image(systemName: "chevron.left") }
                    .buttonStyle(.borderless).help("Back")
            }
            VStack(alignment: .leading, spacing: 1) {
                Text(title.0).fontWeight(.semibold).lineLimit(1)
                if let s = title.1 { Text(s).font(.caption).foregroundStyle(.secondary) }
            }
            Spacer()
            Button { close() } label: { Image(systemName: "xmark") }.buttonStyle(.borderless).help("Close").keyboardShortcut(.cancelAction)
        }
        .padding(12)
    }

    private func line(_ t: String, _ he: String?, _ n: String, _ go: @escaping () -> Void) -> some View {
        sefRow(t, he, tail: n, chevron: true, go).padding(.horizontal, 6)
    }

    @ViewBuilder private func words(_ bk: J) -> some View {
        let refs = bk.list("refs").compactMap { ($0 as? [Any])?.first as? String }
        if texts.isEmpty { ProgressView().frame(maxWidth: .infinity).padding(20) }
        ForEach(Array(texts.enumerated()), id: \.offset) { i, x in
            if let x {
                let he = SefariaLib.plain(x.s("he")), en = SefariaLib.plain(x.s("en"))
                let showHe = !he.isEmpty && (lang != "en" || en.isEmpty), showEn = !en.isEmpty && (lang != "he" || he.isEmpty)
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(x.s("ref") ?? "").font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        Button("Open") { let r = refs[i]; close(); Task { await SefariaLib.shared.open(r) } }.controlSize(.small)
                    }
                    if showHe {
                        Text(he).font(.custom("Taamey Frank CLM", size: 19)).multilineTextAlignment(.trailing)
                            .frame(maxWidth: .infinity, alignment: .trailing).environment(\.layoutDirection, .rightToLeft)
                    }
                    if showEn { Text(en).font(.system(.body, design: .serif)).fixedSize(horizontal: false, vertical: true) }
                }
                .padding(10)
                Divider()
            }
        }
        if refs.count > shown, !texts.isEmpty {
            Button("\(refs.count - shown) More") { shown += 8; Task { await loadTexts(bk) } }.controlSize(.small).padding(10)
        }
    }

    private func loadTexts(_ bk: J) async {
        let refs = bk.list("refs").compactMap { ($0 as? [Any])?.first as? String }.prefix(shown)
        let got = await withTaskGroup(of: (Int, J?).self) { g in
            for (i, r) in refs.enumerated() { g.addTask { (i, try? await API.shared.json("/api/sefaria/text?ref=" + API.enc(r))) } }
            var out = [J?](repeating: nil, count: refs.count)
            for await (i, j) in g { out[i] = j }
            return out
        }
        texts = got
    }
}

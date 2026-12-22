import SwiftUI

/// The other Calibre library's page (web/otherlib.js; daf/otherlibrary.py, daf/booktext.py): Model's
/// .otherLibrary, under Books, called after the library's folder (Today's other_library). Daf only reads
/// that library; a book from it is mine to read once it's been added (Add to My Books, as Add a book does).
///
/// The search looks inside the books (every passage Daf has read of them) or, with Titles, at their
/// titles, authors and tags. Inside answers with the books whose passages fit best, a few passages each
/// with the words marked. A passage opens in a sheet with the text around it, Earlier and Later to read
/// on, and Open at This Passage (my copy: an EPUB at the words, a PDF at the page) or Add to My Books.
/// With no search: the tags as groups (an age, then its countries), each opening its books, and a book
/// opens a sheet with its details and a search inside it alone.
@MainActor @Observable
final class OtherLib {
    static let shared = OtherLib()
    var shelf: J?
    /// How far search inside has read: {books, words, total, building}.
    var inside: J?
    /// Books being added: the file's name in the import folder, or "held" when the import is waiting on me.
    var adding: [Int: String] = [:]
    /// Books added here, once Calibre has them: "cal:<id>".
    var added: [Int: String] = [:]

    // The page's state, here so the page keeps it while I'm elsewhere (and the self-test can drive it).
    var q = ""
    var mode = UserDefaults.standard.string(forKey: "otherLibMode") ?? "inside" { didSet { UserDefaults.standard.set(mode, forKey: "otherLibMode") } }
    var sort = UserDefaults.standard.string(forKey: "otherLibSort") ?? "author" { didSet { UserDefaults.standard.set(sort, forKey: "otherLibSort") } }
    /// The search's answer, the mode it was asked in, and its books (more come with More Books).
    var res: J?
    var resMode = ""
    var books: [J] = []
    var searching = false
    @ObservationIgnored private var finder: Task<Void, Never>?
    /// A tag's page: nil is the shelf, "" every book.
    var tag: String?
    var tagBooks: [J] = []
    var tagTotal = 0
    var kids: [J] = []
    var sheet: OLSheet?

    var name: String { AppModel.shared.today?.s("other_library") ?? shelf?.s("name") ?? "Other Library" }

    func load() async {
        if let j = try? await API.shared.json("/api/otherlibrary/shelf") { shelf = j; inside = j.o("inside") }
    }

    /// My copy of one of its books, if there is one.
    func have(_ b: J) -> String? { b.i("id").flatMap { added[$0] } ?? b.s("have") }

    /// "Reading the books · 1,234 of 4,871" while the index is being made, then nothing.
    var state: String? {
        guard let i = inside, let total = i.i("total"), total > 0 else { return nil }
        let n = i.i("books") ?? 0
        if i.b("building") { return "Reading the books · " + n.formatted() + " of " + total.formatted() }
        return n < total ? "Inside: " + n.formatted() + " of " + total.formatted() + " books" : nil
    }

    /// Into my library: true once it's on its way. 409 (Calibre has a book like it) throws, with its words.
    func add(_ id: Int, force: Bool = false) async throws {
        let r = J(try await API.shared.send("POST", "/api/otherlibrary/add", ["id": id, "force": force]))
        guard let file = r?.s("name") else { return }
        adding[id] = file
        follow(id, file)
    }

    /// The import folder takes a few seconds: once Calibre has the book, Open takes Add's place.
    private func follow(_ id: Int, _ file: String) {
        Task {
            for n in 0..<60 {
                try? await Task.sleep(for: .seconds(n < 5 ? 2 : 4))
                guard adding[id] == file else { return }
                guard let l = try? await API.shared.json("/api/catalog/imports") else { continue }
                if l.a("need").contains(where: { $0.s("name") == file }) { adding[id] = "held"; return }
                if let row = l.a("done").first(where: { $0.s("name") == file }), let cal = row.s("cal_id") {
                    added[id] = "cal:" + cal
                    adding[id] = nil
                    return
                }
            }
        }
    }

    func find(now: Bool) {
        finder?.cancel()
        let words = q.trimmingCharacters(in: .whitespaces), m = mode
        guard !words.isEmpty else { res = nil; books = []; return }
        finder = Task {
            if !now { try? await Task.sleep(for: .milliseconds(380)) }
            guard !Task.isCancelled else { return }
            searching = true
            defer { searching = false }
            let path = m == "inside" ? "/api/otherlibrary/inside?q=" + API.enc(words) : "/api/otherlibrary/books?n=120&q=" + API.enc(words)
            guard let j = try? await API.shared.json(path), !Task.isCancelled else { return }
            res = j; resMode = m; books = j.a("books")
            if let i = j.o("inside") { inside = i }
        }
    }

    func moreBooks() async {
        guard let res else { return }
        searching = true
        defer { searching = false }
        guard let j = try? await API.shared.json("/api/otherlibrary/inside?q=" + API.enc(res.s("q") ?? q) + "&offset=\(books.count)") else { return }
        books += j.a("books")
        var raw = res.raw
        raw["more_books"] = j.b("more_books")
        self.res = J(raw)
    }

    /// A tag's books ("" every book), from the start.
    func open(_ path: String) {
        if !q.isEmpty { q = "" }
        tag = path
        tagBooks = []; kids = []; tagTotal = 0
        Task { await loadTag(fresh: true) }
    }

    func loadTag(fresh: Bool) async {
        guard let t = tag else { return }
        let path = "/api/otherlibrary/books?n=90&tag=" + API.enc(t) + "&sort=" + sort + "&offset=\(fresh ? 0 : tagBooks.count)"
        guard let j = try? await API.shared.json(path), tag == t else { return }
        tagBooks = fresh ? j.a("books") : tagBooks + j.a("books")
        tagTotal = j.i("total") ?? tagBooks.count
        if fresh { kids = j.a("kids") }
    }

    /// Where my copy opens at a passage: an EPUB finds its words, a PDF opens at its page.
    static func route(_ have: String, page: Int?, find: String?) -> String {
        if let page { return "#ebook/" + API.enc(have) + "/pg:\(page)" }
        if let find, !find.isEmpty { return "#ebook/" + API.enc(have) + "/q:" + API.enc(find) }
        return "#ebook/" + API.enc(have)
    }

    /// A passage's lines with their marks ([[start, end]], counted as Python counts, in Unicode scalars)
    /// on a highlight.
    static func lines(_ text: String, _ marks: [Any]) -> [AttributedString] {
        let sc = Array(text.unicodeScalars)
        let ms: [(Int, Int)] = marks.compactMap { m in
            guard let p = m as? [Any], p.count == 2, let a = (p[0] as? NSNumber)?.intValue, let b = (p[1] as? NSNumber)?.intValue else { return nil }
            return (a, b)
        }
        func piece(_ a: Int, _ b: Int) -> String {
            var v = String.UnicodeScalarView()
            v.append(contentsOf: sc[max(0, a)..<min(sc.count, max(a, b))])
            return String(v)
        }
        var out: [AttributedString] = [], start = 0
        for i in 0...sc.count where i == sc.count || sc[i] == "\n" {
            var line = AttributedString(), at = start
            for (s0, e0) in ms {
                let s = max(s0, at), e = min(e0, i)
                guard e > s else { continue }
                line += AttributedString(piece(at, s))
                var h = AttributedString(piece(s, e))
                h.backgroundColor = Color.yellow.opacity(0.38)
                line += h
                at = e
            }
            line += AttributedString(piece(at, i))
            out.append(line)
            start = i + 1
        }
        return out
    }

    /// A passage's chapter and page, as one line.
    static func whereIn(_ h: J) -> String {
        [h.s("chapter"), h.i("page").map { "p. \($0)" }].compactMap { $0 }.joined(separator: " · ")
    }
}

/// What's open over the page: a book, or a passage of one (with the words it was found by).
enum OLSheet: Identifiable {
    case book(Int, String)
    case passage(Int, String)
    var id: String {
        switch self {
        case .book(let n, let q): return "b\(n)|" + q
        case .passage(let n, let q): return "p\(n)|" + q
        }
    }
}

struct OtherLibraryPage: View {
    @Environment(AppModel.self) private var model
    @State private var lib = OtherLib.shared

    private let grid = [GridItem(.adaptive(minimum: 118, maximum: 150), spacing: 18, alignment: .top)]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if let tag = lib.tag { tagPage(tag) } else { home }
            }
            .padding(28)
            .frame(maxWidth: 980, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .searchable(text: $lib.q, placement: .toolbar, prompt: "Search")
        .onSubmit(of: .search) { lib.find(now: true) }
        .onChange(of: lib.q) { _, v in
            if !v.trimmingCharacters(in: .whitespaces).isEmpty { lib.tag = nil }
            lib.find(now: false)
        }
        .navigationTitle(lib.tag.map { $0.isEmpty ? "All Books" : $0.components(separatedBy: " / ").last ?? $0 } ?? lib.name)
        .task { await lib.load() }
        .sheet(item: $lib.sheet) { s in
            switch s {
            case .book(let id, let words): OLBookSheet(id: id, words: words).environment(model)
            case .passage(let id, let words): OLPassageSheet(part: id, words: words).environment(model)
            }
        }
    }

    // MARK: the shelf, and the search

    @ViewBuilder private var home: some View {
        HStack(spacing: 12) {
            Picker("", selection: $lib.mode) {
                Text("Inside the Books").tag("inside")
                Text("Titles").tag("titles")
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()
            .onChange(of: lib.mode) { _, _ in lib.res = nil; lib.books = []; lib.find(now: true) }
            if let s = lib.state { Text(s).font(.caption).foregroundStyle(.secondary) }
            Spacer()
            if let n = lib.shelf?.i("total") { Text(n.formatted() + " books").font(.caption).foregroundStyle(.secondary) }
        }
        if !lib.q.trimmingCharacters(in: .whitespaces).isEmpty {
            results
        } else if let sh = lib.shelf {
            ForEach(sh.a("groups"), id: \.self) { g in
                group(g.s("name") ?? "", count: g.i("count") ?? 0, path: g.s("name") ?? "", kids: g.a("kids"))
            }
            group("Tags", count: sh.i("total") ?? 0, path: "", kids: sh.a("tags").map { J(["name": $0.s("name") ?? "", "path": $0.s("name") ?? "", "count": $0.i("count") ?? 0]) })
        } else {
            ProgressView().frame(maxWidth: .infinity).padding(.top, 40)
        }
    }

    private func group(_ name: String, count: Int, path: String, kids: [J]) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                CardTitle(name)
                Spacer()
                Button("All \(count.formatted())") { lib.open(path) }.buttonStyle(.link)
            }
            Flow(spacing: 7) {
                ForEach(kids, id: \.self) { k in OLChip(name: k.s("name") ?? "", n: k.i("count")) { lib.open(k.s("path") ?? "") } }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(18)
        .dafCard(16)
    }

    @ViewBuilder private var results: some View {
        if let res = lib.res, lib.resMode == lib.mode {
            if lib.mode == "titles" {
                let bs = res.a("books")
                if bs.isEmpty { Text("Nothing Found").foregroundStyle(.secondary) }
                else {
                    Text((res.i("total") ?? bs.count).formatted() + ((res.i("total") ?? bs.count) == 1 ? " book" : " books")).font(.caption).foregroundStyle(.secondary)
                    LazyVGrid(columns: grid, alignment: .leading, spacing: 22) { ForEach(bs, id: \.self) { card($0) } }
                }
            } else if (res.raw["ready"] as? Bool) == false {
                Text("Not Read Yet").foregroundStyle(.secondary)
            } else if lib.books.isEmpty {
                Text("Nothing Found").foregroundStyle(.secondary)
            } else {
                let n = res.i("count") ?? 0
                Text(n.formatted() + (res.b("more") ? "+ passages" : n == 1 ? " passage" : " passages")).font(.caption).foregroundStyle(.secondary)
                LazyVStack(alignment: .leading, spacing: 14) {
                    ForEach(lib.books, id: \.self) { bookResult($0) }
                }
                if res.b("more_books") { Button("More Books") { Task { await lib.moreBooks() } }.disabled(lib.searching) }
            }
        } else {
            ProgressView().frame(maxWidth: .infinity).padding(.top, 30)
        }
    }

    private func bookResult(_ b: J) -> some View {
        let id = b.i("id") ?? 0, hits = b.a("hits"), found = b.i("found") ?? 0
        return VStack(alignment: .leading, spacing: 0) {
            Button { lib.sheet = .book(id, lib.q) } label: { OLBookLine(b: b, found: found) }.buttonStyle(.plain)
            ForEach(hits, id: \.self) { h in
                Divider().padding(.vertical, 8)
                Button { lib.sheet = .passage(h.i("id") ?? 0, lib.q) } label: { OLHit(h: h) }.buttonStyle(.plain)
            }
            if found > hits.count {
                Button("All \(found.formatted()) Passages") { lib.sheet = .book(id, lib.q) }.buttonStyle(.link).padding(.top, 8)
            }
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .dafCard(14)
    }

    private func card(_ b: J) -> some View {
        Button { lib.sheet = .book(b.i("id") ?? 0, "") } label: {
            VStack(alignment: .leading, spacing: 5) {
                OLCover(b: b)
                Text(PaperPages.short(b.s("title"))).font(.callout.weight(.semibold)).lineLimit(2)
                if let a = b.s("author") { Text(a).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
                if lib.have(b) != nil { Text("In My Books").font(.caption2).foregroundStyle(Color.daf) }
            }
            .frame(width: 118, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(b.s("title") ?? "")
    }

    // MARK: a tag's books

    @ViewBuilder private func tagPage(_ t: String) -> some View {
        let parts = t.isEmpty ? [] : t.components(separatedBy: " / ")
        HStack(spacing: 4) {
            Button(lib.name) { lib.tag = nil }.buttonStyle(.link)
            ForEach(Array(parts.dropLast().enumerated()), id: \.offset) { i, p in
                Text("›").foregroundStyle(.secondary)
                Button(p) { lib.open(parts.prefix(i + 1).joined(separator: " / ")) }.buttonStyle(.link)
            }
            Spacer()
            Picker("Sort", selection: $lib.sort) {
                Text("Author").tag("author")
                Text("Title").tag("title")
                Text("Added").tag("added")
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()
            .onChange(of: lib.sort) { _, _ in Task { await lib.loadTag(fresh: true) } }
        }
        .font(.callout)
        if !lib.kids.isEmpty {
            Flow(spacing: 7) {
                ForEach(lib.kids, id: \.self) { k in OLChip(name: k.s("name") ?? "", n: k.i("count")) { lib.open(k.s("path") ?? "") } }
            }
        }
        if lib.tagTotal > 0 { Text(lib.tagTotal.formatted() + (lib.tagTotal == 1 ? " book" : " books")).font(.caption).foregroundStyle(.secondary) }
        LazyVGrid(columns: grid, alignment: .leading, spacing: 22) {
            ForEach(lib.tagBooks, id: \.self) { card($0) }
        }
        if lib.tagBooks.count < lib.tagTotal {
            Button("More") { Task { await lib.loadTag(fresh: false) } }
        } else if lib.tagBooks.isEmpty {
            ProgressView().frame(maxWidth: .infinity).padding(.top, 30)
        }
    }
}

/// A tag, with how many books it has.
struct OLChip: View {
    let name: String
    let n: Int?
    let go: () -> Void

    var body: some View {
        Button(action: go) {
            HStack(spacing: 5) {
                Text(name)
                if let n { Text(n.formatted()).foregroundStyle(.secondary).font(.caption) }
            }
            .padding(.horizontal, 11).padding(.vertical, 5)
            .background(Capsule().fill(Color.secondary.opacity(0.1)))
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
    }
}

/// A book's cover from the other library, a smaller copy; a book without one (or with a blank one) is its title.
struct OLCover: View {
    let b: J
    var w: CGFloat = 118
    var h: CGFloat = 177

    var body: some View {
        Group {
            if let c = b.s("cover") {
                AsyncImage(url: API.shared.url(c + "?w=\(w > 60 ? 240 : 120)")) { p in
                    if let i = p.image { i.resizable().aspectRatio(contentMode: .fill) }
                    else if p.error != nil { tile }
                    else { Color.secondary.opacity(0.08) }
                }
            } else { tile }
        }
        .frame(width: w, height: h)
        .clipShape(RoundedRectangle(cornerRadius: 4))
        .shadow(color: .black.opacity(0.15), radius: 2, y: 1)
    }

    private var tile: some View {
        ZStack {
            Color.daf.opacity(0.14)
            Text(PaperPages.short(b.s("title"))).font(.system(size: w > 60 ? 13 : 8, weight: .semibold, design: .serif))
                .multilineTextAlignment(.center).foregroundStyle(Color.daf).padding(w > 60 ? 8 : 3)
        }
    }
}

/// A book in the search's answer: its cover, title, author and how many passages.
struct OLBookLine: View {
    let b: J
    var found: Int?

    var body: some View {
        HStack(spacing: 12) {
            OLCover(b: b, w: 40, h: 60)
            VStack(alignment: .leading, spacing: 2) {
                Text(b.s("title") ?? "").font(.headline).lineLimit(2)
                if let a = b.s("author") { Text(a).font(.callout).foregroundStyle(.secondary) }
                HStack(spacing: 6) {
                    if let found { Text(found.formatted() + (found == 1 ? " passage" : " passages")) }
                    if OtherLib.shared.have(b) != nil { Text("In My Books").foregroundStyle(Color.daf) }
                }
                .font(.caption).foregroundStyle(.secondary)
            }
            Spacer(minLength: 0)
        }
        .contentShape(Rectangle())
    }
}

/// A passage found: where it is, and its words with the ones searched for marked.
struct OLHit: View {
    let h: J

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            let w = OtherLib.whereIn(h)
            if !w.isEmpty { Text(w).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            Text(OtherLib.lines(h.s("text") ?? "", h.list("marks")).reduce(into: AttributedString()) { all, line in
                if !all.characters.isEmpty { all += AttributedString(" ") }
                all += line
            })
                .font(.system(.body, design: .serif))
                .foregroundStyle(Color.primary.opacity(0.85))
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// Add to My Books, Adding…, or Open (at the passage, when there's one).
struct OLAddButton: View {
    @Environment(AppModel.self) private var model
    let b: J
    var page: Int? = nil
    var find: String? = nil
    var atPassage = false
    @State private var lib = OtherLib.shared
    @State private var asking: String?

    var body: some View {
        let id = b.i("id") ?? 0
        Group {
            if let have = lib.have(b) {
                Button(atPassage ? "Open at This Passage" : "Open") {
                    lib.sheet = nil
                    model.openRoute = atPassage ? OtherLib.route(have, page: page, find: find) : "#ebook/" + API.enc(have)
                }
                .keyboardShortcut(.defaultAction)
            } else if lib.adding[id] == "held" {
                Button("In All Books’ Imports") { lib.sheet = nil; model.place = .catalog }
            } else if lib.adding[id] != nil {
                Button("Adding…") {}.disabled(true)
            } else {
                Button("Add to My Books") { Task { await add(id, force: false) } }
            }
        }
        .alert(asking ?? "", isPresented: Binding(get: { asking != nil }, set: { if !$0 { asking = nil } })) {
            Button("Add This One Too") { Task { await add(id, force: true) } }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func add(_ id: Int, force: Bool) async {
        do { try await lib.add(id, force: force) }
        catch let e as APIError where e.status == 409 { asking = e.message }
        catch { model.error = error.localizedDescription }
    }
}

/// A book of the other library: its details, Add or Open, and a search inside it alone.
struct OLBookSheet: View {
    @Environment(\.dismiss) private var dismiss
    let id: Int
    let words: String
    @State private var lib = OtherLib.shared
    @State private var b: J?
    @State private var q = ""
    @State private var found: J?
    @State private var finder: Task<Void, Never>?
    @State private var error: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            if let b {
                HStack(alignment: .top, spacing: 16) {
                    OLCover(b: b, w: 104, h: 156)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(b.s("title") ?? "").font(.title2.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
                        let meta = [b.s("author"), b.i("year").map(String.init), b.s("publisher")].compactMap { $0 }.joined(separator: " · ")
                        if !meta.isEmpty { Text(meta).foregroundStyle(.secondary) }
                        if let s = b.o("series"), let n = s.s("name") {
                            Text(n + (s.d("index").map { " #" + ($0 == $0.rounded() ? String(Int($0)) : String($0)) } ?? "")).font(.caption).foregroundStyle(.secondary)
                        }
                        Text(b.strings("formats").joined(separator: ", ")).font(.caption).foregroundStyle(.secondary)
                        OLAddButton(b: b).padding(.top, 6)
                    }
                    Spacer(minLength: 0)
                }
                let tags = b.strings("tags")
                if !tags.isEmpty {
                    Flow(spacing: 6) {
                        ForEach(tags, id: \.self) { t in
                            Button(t) { lib.sheet = nil; lib.open(t) }.buttonStyle(.bordered).controlSize(.small)
                        }
                    }
                }
                if let d = b.s("description") {
                    ScrollView { Text(Self.plain(d)).font(.callout).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled) }
                        .frame(maxHeight: 150)
                }
                inside(b)
            } else if let error {
                Text(error).foregroundStyle(.secondary)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .padding(20)
        .frame(width: 620)
        .frame(minHeight: 300, maxHeight: 760)
        .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } } }
        .task {
            do { b = try await API.shared.json("/api/otherlibrary/book/\(id)") } catch { self.error = error.localizedDescription }
            if b?.o("words") != nil && b?.o("words")?.s("error") == nil, !words.isEmpty { q = words; search(now: true) }
        }
    }

    @ViewBuilder private func inside(_ b: J) -> some View {
        let w = b.o("words")
        VStack(alignment: .leading, spacing: 6) {
            TextField("Search This Book", text: $q)
                .textFieldStyle(.roundedBorder)
                .disabled(w == nil || w?.s("error") != nil)
                .onSubmit { search(now: true) }
                .onChange(of: q) { _, _ in search(now: false) }
            if w == nil { Text("Not Read Yet").font(.caption).foregroundStyle(.secondary) }
            else if w?.s("error") != nil { Text("No Words to Search").font(.caption).foregroundStyle(.secondary) }
            if let one = found?.a("books").first {
                let hits = one.a("hits")
                let n = one.i("found") ?? hits.count
                Text(n.formatted() + (n == 1 ? " passage" : " passages")).font(.caption).foregroundStyle(.secondary)
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        ForEach(hits, id: \.self) { h in
                            Button { lib.sheet = .passage(h.i("id") ?? 0, q) } label: { OLHit(h: h).padding(.vertical, 8) }.buttonStyle(.plain)
                            Divider()
                        }
                    }
                }
                .frame(maxHeight: 320)
            } else if found != nil {
                Text("Nothing Found").font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private func search(now: Bool) {
        finder?.cancel()
        let words = q.trimmingCharacters(in: .whitespaces)
        guard !words.isEmpty else { found = nil; return }
        finder = Task {
            if !now { try? await Task.sleep(for: .milliseconds(380)) }
            guard !Task.isCancelled, let j = try? await API.shared.json("/api/otherlibrary/inside?book=\(id)&q=" + API.enc(words)), !Task.isCancelled else { return }
            found = j
        }
    }

    /// Calibre's description (HTML) as plain paragraphs.
    static func plain(_ html: String) -> String {
        var s = html.replacingOccurrences(of: "(?i)<br\\s*/?>|</p>|</div>|</li>|</h[1-6]>", with: "\n", options: .regularExpression)
        s = s.replacingOccurrences(of: "<[^>]+>", with: "", options: .regularExpression)
        s = InlineHTML.decode(s)
        return s.components(separatedBy: "\n").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }.joined(separator: "\n\n")
    }
}

/// A passage with the text around it, Earlier and Later to read on, and Open at This Passage or Add.
struct OLPassageSheet: View {
    @Environment(\.dismiss) private var dismiss
    let part: Int
    let words: String
    @State private var lib = OtherLib.shared
    @State private var r: J?
    @State private var parts: [J] = []
    @State private var prev: Int?
    @State private var next: Int?
    @State private var error: String?
    @State private var busy = false

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let r, let b = r.o("book") {
                Button { lib.sheet = .book(b.i("id") ?? 0, words) } label: { OLBookLine(b: b) }.buttonStyle(.plain)
                Divider()
                ScrollViewReader { proxy in
                    ScrollView {
                        VStack(alignment: .leading, spacing: 10) {
                            if prev != nil { Button("Earlier") { Task { await near(prev: true) } }.buttonStyle(.link).disabled(busy).frame(maxWidth: .infinity) }
                            ForEach(Array(parts.enumerated()), id: \.offset) { i, p in
                                if i == 0 || parts[i - 1].s("chapter") != p.s("chapter") {
                                    let w = OtherLib.whereIn(p)
                                    if !w.isEmpty { Text(w).font(.caption).foregroundStyle(.secondary).padding(.top, i == 0 ? 0 : 8) }
                                }
                                VStack(alignment: .leading, spacing: 9) {
                                    ForEach(Array(OtherLib.lines(p.s("text") ?? "", p.list("marks")).enumerated()), id: \.offset) { _, line in
                                        Text(line).fixedSize(horizontal: false, vertical: true)
                                    }
                                }
                                .font(.system(size: 15.5, design: .serif))
                                .lineSpacing(3)
                                .foregroundStyle(p.i("id") == part ? HierarchicalShapeStyle.primary : HierarchicalShapeStyle.secondary)
                                .textSelection(.enabled)
                                .id(p.i("id") ?? -i)
                            }
                            if next != nil { Button("Later") { Task { await near(prev: false) } }.buttonStyle(.link).disabled(busy).frame(maxWidth: .infinity) }
                        }
                        .padding(.horizontal, 4)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .onAppear { DispatchQueue.main.async { proxy.scrollTo(part, anchor: .top) } }
                }
                Divider()
                HStack {
                    Spacer()
                    Button("Close") { dismiss() }
                    OLAddButton(b: b, page: r.o("at")?.i("page"), find: r.s("find"), atPassage: true)
                }
            } else if let error {
                Text(error).foregroundStyle(.secondary)
            } else {
                ProgressView().frame(maxWidth: .infinity, minHeight: 200)
            }
        }
        .padding(20)
        .frame(width: 640, height: 640)
        .task {
            do {
                let j = try await API.shared.json("/api/otherlibrary/passage/\(part)?before=1&after=1&q=" + API.enc(words))
                r = j; parts = j.a("parts"); prev = j.i("prev"); next = j.i("next")
            } catch { self.error = error.localizedDescription }
        }
    }

    private func near(prev earlier: Bool) async {
        guard let at = earlier ? prev : next else { return }
        busy = true
        defer { busy = false }
        guard let j = try? await API.shared.json("/api/otherlibrary/passage/\(at)?before=\(earlier ? 2 : 0)&after=\(earlier ? 0 : 2)&q=" + API.enc(words)) else { return }
        if earlier { parts = j.a("parts") + parts; prev = j.i("prev") } else { parts += j.a("parts"); next = j.i("next") }
    }
}

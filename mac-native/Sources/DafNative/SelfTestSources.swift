import AppKit
import SwiftUI

extension SelfTest {
    /// A series' volumes chosen and marked (POST /api/manga/read); the sandbox never sends it to Komga
    /// (tools/sandbox.py's manga.mark), and what was read before is marked read again at the end.
    static func mangaMarks(_ m: AppModel, _ sid: String) async {
        let v = MangaVols.shared
        _ = await until(15) { v.series?.s("id") == sid }
        let order = v.order
        if order.count >= 3 {
            let had = v.books.prefix(3).map { ($0.s("id") ?? "", $0.b("completed")) }
            v.picks.clear()
            v.picks.toggle(order[0])
            v.picks.extend(to: order[2], in: order)
            check(v.picks.count == 3, "⌘-click then shift-click chooses the volumes between", "\(v.picks.count)")
            await pause(1)
            capture("12b-series-chosen")
            if let read = v.actions(v.picks.on).first(where: { $0.0 == "Mark Read" }) {
                read.1()
                let done = await until(15) { v.books.prefix(3).allSatisfy { $0.b("completed") } && v.picks.isEmpty }
                check(done, "Mark Read marks the chosen volumes read, and the choosing ends", v.books.prefix(3).map { $0.b("completed") ? "read" : "not" }.joined(separator: " "))
            }
            await v.mark(Array(order.prefix(3)), read: false)
            check(v.books.prefix(3).allSatisfy { !$0.b("completed") && ($0.d("page") ?? 0) == 0 }, "Mark Unread takes them back")
            check(v.before(order[2]) == Array(order.prefix(2)), "Mark the Ones Before Read takes the unread volumes before it", v.before(order[2]).joined(separator: ","))
            let back = had.filter { $0.1 }.map { $0.0 }
            if !back.isEmpty { await v.mark(back, read: true) }
        }
    }

    /// Manga's Sources, against the sandbox's made-up engine (tools/sandbox_sources.py): a repo, its
    /// extensions, a source, the searches, a series, a download, the reader, AniList by hand, and
    /// everything taken away again. No real source, no download and no AniList are ever reached.
    static func mangaSources(_ m: AppModel) async {
        let s = Msrc.shared
        let repo = "https://example.com/sandbox/index.min.json", lantern = "eu.kanade.tachiyomi.extension.en.lanternpress"
        let mid = 103, first = 10301                          // the made-up "A Quiet Orbit", a long strip, and its chapters

        // Manga's Library | Sources
        await go(m, .manga)
        await pause(1)
        let bar = main?.toolbar?.items.map { $0.label.isEmpty ? $0.itemIdentifier.rawValue : $0.label } ?? []
        log("INFO  manga's toolbar: " + bar.joined(separator: " · "))
        capture("60-manga-library-tabs")
        m.srcNav = .home
        await go(m, .msrc)
        let home = await until(20) { s.home != nil }
        check(home && s.home?.b("ready") == true, "Sources answers (the sandbox's made-up engine)", s.homeError ?? "")
        guard home, s.home?.b("ready") == true else { return }

        // Extensions: none to start with (a sandbox used before is cleared first)
        m.srcNav = .ext
        _ = await until(20) { s.ext != nil }
        for e in s.ext?.a("extensions") ?? [] where e.b("installed") { await s.change(e.s("pkg") ?? "", "uninstall") }
        for r in s.ext?.a("repos") ?? [] { if let u = r.s("url") { await s.removeRepo(u) } }
        await s.loadExt()
        await s.loadHome()
        check((s.ext?.a("repos") ?? []).isEmpty && s.sources.isEmpty, "with no repo, there are no sources", "\(s.ext?.a("repos").count ?? -1) repos")
        await pause(1)
        capture("61-extensions-empty")

        // a repo by its address, its extensions in my languages, one installed
        let added = await s.addRepo(repo)
        check(added && s.ext?.a("repos").count == 1, "a repo is added by its address", s.ext?.a("repos").first?.s("name") ?? "")
        let offered = s.ext?.a("extensions").compactMap { $0.s("name") } ?? []
        check(offered == ["Lantern Press", "Paper Kite"], "its extensions, in my languages only (en and all)", offered.joined(separator: ", "))
        await s.setPrefs(["langs": ["en", "all", "fr"]])
        let withFrench = s.ext?.a("extensions").count ?? 0
        await s.setPrefs(["langs": ["en", "all"]])
        check(withFrench == 3 && s.ext?.a("extensions").count == 2, "a language turned on brings its extensions, turned off takes them away", "\(withFrench) with French")
        await s.change(lantern, "install")
        check(s.ext?.a("extensions").first { $0.s("pkg") == lantern }?.b("installed") == true, "Install installs an extension")
        await pause(1)
        capture("61-extensions")

        // the source on Sources' home
        m.srcNav = .home
        await s.loadHome()
        check(s.sources.compactMap { $0.s("label") } == ["Lantern Press (EN)"], "an installed extension is a source", s.sources.compactMap { $0.s("label") }.joined(separator: ", "))
        await pause(1)
        capture("62-sources-home")

        // a source: Popular, Latest, a search in it; then every source at once
        for (kind, q, want, what) in [("popular", "", 6, "a source's Popular page lists its series"), ("latest", "", 6, "and Latest"),
                                      ("search", "moon", 1, "a search in a source finds its series")] {
            m.srcNav = .source("1000", kind: kind, q: q)
            _ = await until(20) { s.seen[.source("1000", kind: kind, q: q)] != nil }
            check(s.seen[.source("1000", kind: kind, q: q)] == want, what, "\(s.seen[.source("1000", kind: kind, q: q)] ?? -1)")
            if kind == "popular" { await pause(1.5); capture("63-source-popular") }
        }
        m.srcNav = .find("orbit")
        _ = await until(30) { s.seen[.find("orbit")] != nil }
        check(s.seen[.find("orbit")] == 1, "a search through every source finds it", "\(s.seen[.find("orbit")] ?? -1)")
        await pause(1.5)
        capture("64-find")
        m.go(back: true)
        let backed = m.place == .msrc && m.srcNav == .source("1000", kind: "search", q: "moon")
        m.go(back: false)
        check(backed && m.srcNav == .find("orbit"), "Back and Forward step through Sources' pages")

        // a series and its chapters
        m.srcNav = .series(mid)
        let opened = await until(20) { s.series?.i("id") == mid && !s.chapters.isEmpty }
        check(opened && s.chapters.count == 12, "a series opens with its chapters", "\(s.series?.s("title") ?? "") · \(s.chapters.count)")
        await pause(1.5)
        capture("65-series")

        // a download: the row shows it at once, follows the queue, and ends Downloaded
        await s.download([first + 1])
        check(s.dl[first + 1] != nil, "Download shows at once")
        let got = await until(25) { s.chapters.first { $0.i("id") == first + 1 }?.b("downloaded") == true }
        check(got && s.dl.isEmpty, "and becomes Downloaded when the engine has it")

        // read and unread; follow
        await s.mark([first + 4], read: true)
        let wasRead = s.chapters.first { $0.i("id") == first + 4 }?.b("read") == true
        await s.mark([first + 4], read: false)
        check(wasRead && s.chapters.first { $0.i("id") == first + 4 }?.b("read") == false, "Mark Read and Mark Unread")
        await s.follow(true)
        await s.loadHome()
        check(s.series?.b("following") == true && s.home?.a("following").contains { $0.i("id") == mid } == true, "Follow puts the series under Following")
        await pause(1)
        capture("66-series-downloaded")

        // a chapter in the manga reader: a long strip whose pages came with no size
        m.openRoute = "#mread/src-\(first + 2)"
        let shown = await until(25) { MangaModel.last?.id == "src-\(first + 2)" && MangaModel.last?.book != nil }
        let drawn = await until(30) { MangaModel.last.map { mm in !mm.shownPages.isEmpty && mm.shownPages.allSatisfy { mm.image($0) != nil } } ?? false }
        await pause(1.5)
        if let mm = MangaModel.last, shown {
            let a = mm.aspect(mm.shownPages.first ?? 0)
            log("INFO  source chapter: \(mm.title) shown \(mm.shownPages) mode \(mm.p.mode) aspect \(String(format: "%.3f", a)) next \(mm.book?.s("next") ?? "-")")
            check(drawn && mm.unitWord == "chapter" && mm.fromSource, "a chapter opens in the manga reader, its page drawn", mm.title)
            check(!mm.p.paged && abs(a - 1.0 / 3.0) < 0.05, "a long strip, its pages as tall as their pictures (Daf sent no sizes)", String(format: "mode %@, %.2f", mm.p.mode, a))
            check(mm.book?.s("next") == "src-\(first + 3)" && mm.book?.s("prev") == "src-\(first + 1)", "the chapters before and after are the series' own")
            if let w = mm.window {
                // my music's note button, as the article reader and the PDF viewer have it
                let asked = await until(10) { Music.shared.has != nil }
                log("INFO  Music: asked \(asked), has \(String(describing: Music.shared.has))")
                let items = (w.toolbar?.items ?? []).flatMap { i -> [NSToolbarItem] in
                    if let g = i as? NSToolbarItemGroup, !g.subitems.isEmpty { return g.subitems }
                    return [i]
                }
                let names = items.map { $0.label.isEmpty ? ($0.toolTip ?? $0.itemIdentifier.rawValue) : $0.label }
                check(names.contains("Music") || items.contains { $0.toolTip == "Music" }, "the reader's toolbar has Music, as the other readers do", names.joined(separator: " · "))
                capture("67-reader-strip", w)
            }
            mm.go(to: 4)
            await mm.save(false)
            closeOthers()
            let kept = await until(15) { (s.chapters.first { $0.i("id") == first + 2 }?.i("page") ?? 0) >= 5 }
            check(kept, "closed, the series shows the page I got to", "page \(s.chapters.first { $0.i("id") == first + 2 }?.i("page") ?? 0)")
        } else {
            check(false, "a chapter opens in the manga reader, its page drawn")
            closeOthers()
        }

        // AniList by hand (the sandbox's engine never asks AniList), Delete Download, Mark All Read and Unread
        await s.linkAniList("https://anilist.co/manga/12345")
        let linked = s.series?.o("anilist")?.i("id") == 12345
        await s.linkAniList("")
        check(linked && s.series?.o("anilist") == nil, "a series is linked to AniList by hand, and unlinked")
        await s.deleteDownloads([first + 1])
        check(s.chapters.first { $0.i("id") == first + 1 }?.b("downloaded") == false, "Delete Download")
        await s.mark(s.ids { !$0.b("read") }, read: true)
        let allRead = s.chapters.allSatisfy { $0.b("read") }
        await s.mark(s.ids(), read: false)
        check(allRead && s.chapters.allSatisfy { !$0.b("read") }, "Mark All Read and Mark All Unread")

        // several chapters chosen (Finder's way), the bar, bookmarks; a chapter's menu
        let keys = s.ids().map(String.init)                // oldest first, as the list shows them with Oldest First
        let wasNewest = s.newest
        s.newest = false
        s.picks.clear()
        s.picks.toggle(keys[1])
        s.picks.extend(to: keys[4], in: keys)
        check(s.picks.count == 4, "⌘-click then shift-click chooses the chapters between", "\(s.picks.count)")
        let onBar = s.actions(s.picks.on).map(\.0)
        check(onBar == ["Mark Read", "Bookmark", "Download"], "the bar has only what applies to the chosen", onBar.joined(separator: ", "))
        await pause(1)
        capture("68-chapters-chosen")
        s.actions(s.picks.on).first { $0.0 == "Bookmark" }?.1()
        let marked = await until(10) { s.chapters.filter { $0.b("bookmark") }.count == 4 && s.picks.isEmpty }
        check(marked, "Bookmark bookmarks the chosen chapters, and the choosing ends", "\(s.chapters.filter { $0.b("bookmark") }.count) bookmarked")
        s.picks.all(keys)
        let after = s.actions(s.picks.on).map(\.0)
        check(after.contains("Remove Bookmark") && after.contains("Bookmark"), "with some bookmarked, the bar has Bookmark and Remove Bookmark", after.joined(separator: ", "))
        await pause(1)
        capture("69-chapters-bookmarked")
        s.picks.clear()
        await s.bookmark(s.ids { $0.b("bookmark") }, false)
        check(!s.chapters.contains { $0.b("bookmark") }, "Remove Bookmark")
        check(s.chapters.allSatisfy { ($0.s("url") ?? "").hasPrefix("https://") }, "each chapter has its page on the web, for Open on the Web")
        s.newest = wasNewest

        // taken away again: unfollowed, the extension removed, the repo removed
        await s.follow(false)
        m.srcNav = .ext
        await s.loadExt()
        await s.change(lantern, "uninstall")
        await s.removeRepo(repo)
        await s.loadHome()
        check(s.sources.isEmpty && (s.ext?.a("repos") ?? []).isEmpty && (s.home?.a("following") ?? []).isEmpty,
              "removing the extension and the repo leaves no sources")
        await go(m, .manga)
    }
}

extension SelfTest {
    /// Books on paper (Paper.swift): On Paper's Reading and shelf, a book's paper copy and its page's line,
    /// Log Paper for that book (a sitting with its pages, POST /api/paper), Add a Paper Book, Books' On Paper
    /// section and All Books' Paper. Everything written goes to the sandbox and its scratch vault.
    static func paperBooks(_ m: AppModel) async {
        await go(m, .onPaper)
        _ = await until(8) { !m.items.isEmpty }
        check(!m.items.isEmpty, "On Paper lists the paper books", m.bookSections.map { "\($0.0) \($0.1.count)" }.joined(separator: ", "))
        capture("p1-onpaper")
        guard let first = m.items.first else { return }
        let id = first.id
        // Reading on Paper: the book moves up to Reading
        let was = (try? await API.shared.json("/api/books/" + API.enc(id)))?.o("paper")
        let r = try? await Paper.set(id, ["on": true, "reading": true])
        check(r?.b("reading") == true, "Reading on Paper is kept (PUT /api/books/…/paper)", id)
        await go(m, .onPaper)
        check(m.bookSections.first?.0 == "Reading" && m.bookSections.first?.1.contains { $0.id == id } == true, "and the book is under Reading",
              m.bookSections.map(\.0).joined(separator: ", "))
        m.selection = id
        _ = await until(6) { m.selected?.id == id }
        await pause(2.5)
        capture("p2-book")
        // Log Paper for this book: the sheet, then a sitting with its pages
        m.sheet = .paperBook(id)
        await pause(2)
        capture("p3-sheet")
        check(m.sheet == .paperBook(id), "Log Paper… opens for the book")
        m.sheet = nil
        await pause(0.5)
        let at = (r?.i("page") ?? 10)
        let logged = J(try? await API.shared.send("POST", "/api/paper", ["minutes": 0, "from": at, "to": at + 12, "book": id, "note": "self-test"]))
        check(logged?.o("paper")?.i("page") == at + 12 && (logged?.i("minutes") ?? 0) > 0, "a sitting with its pages moves the place, and the minutes come from the pace",
              "\(logged?.o("paper")?.i("page") ?? -1), \(logged?.i("minutes") ?? -1) min")
        NotificationCenter.default.post(name: Paper.changed, object: id)
        await pause(2)
        capture("p4-book-after")
        // Books: the On Paper section, after the nightstand
        await go(m, .books)
        _ = await until(8) { !m.items.isEmpty }
        check(m.bookSections.contains { $0.0 == "On Paper" } || m.items.first { $0.id == id }?.j.s("section") == "Nightstand",
              "Books has the paper book under On Paper", m.bookSections.map(\.0).joined(separator: ", "))
        // Add a Paper Book
        m.sheet = .addPaper
        await pause(1.5)
        capture("p5-add")
        check(m.sheet == .addPaper, "Add a Paper Book opens")
        m.sheet = nil
        await pause(0.5)
        // All Books: Paper
        let cat = Catalog.shared
        cat.resetAll()
        await go(m, .catalog)
        _ = await until(15) { cat.loaded }
        // `total` is the whole library; `books` is what the search matches (the window's "2 of 269")
        cat.flip(Catalog.paper)
        _ = await until(10) { cat.loaded && !cat.books.isEmpty && cat.books.count < cat.total }
        await pause(1)
        capture("p6-allbooks-paper")
        check(cat.has(Catalog.paper) && !cat.books.isEmpty && cat.books.count < cat.total, "All Books' Paper shows only the paper copies", "\(cat.books.count) of \(cat.total)")
        cat.flip(Catalog.paper)
        _ = await until(10) { cat.loaded && cat.books.count == cat.total }
        check(!cat.has(Catalog.paper) && cat.books.count == cat.total, "and Paper again shows them all", "\(cat.books.count) of \(cat.total)")
        // as it was
        _ = try? await Paper.set(id, ["on": true, "reading": was?.b("reading") ?? false])
    }

    /// The other library's page (OtherLibrary.swift): its groups, search inside, a passage, a book, a tag,
    /// and Titles. Only reads: nothing is added to my books.
    static func otherLibrary(_ m: AppModel) async {
        let lib = OtherLib.shared
        guard let name = m.today?.s("other_library") else { log("SKIP  no other library on this Daf"); return }
        let q0 = lib.q, mode0 = lib.mode
        lib.q = ""; lib.tag = nil; lib.mode = "inside"
        await go(m, .otherLibrary)
        _ = await until(10) { lib.shelf != nil }
        let groups = lib.shelf?.a("groups") ?? []
        check(!groups.isEmpty, "\(name) shows its tags as groups", groups.compactMap { $0.s("name") }.prefix(4).joined(separator: ", "))
        capture("o1-shelf")
        // search inside
        lib.q = "whale"
        lib.find(now: true)
        _ = await until(15) { lib.res != nil && lib.resMode == "inside" }
        let first = lib.books.first, hit = first?.a("hits").first
        check(hit != nil && !(hit?.list("marks").isEmpty ?? true), "Inside the Books finds passages with the words marked",
              "\(lib.res?.i("count") ?? -1) passages, \(lib.books.count) books, first: \(first?.s("title") ?? "none")")
        await pause(1)
        capture("o2-inside")
        guard let first, let hit, let part = hit.i("id"), let bid = first.i("id") else { return }
        let marked = OtherLib.lines(hit.s("text") ?? "", hit.list("marks")).contains { line in line.runs.contains { $0.backgroundColor != nil } }
        check(marked, "and a passage's words are drawn marked")
        // a passage, then its book
        lib.sheet = .passage(part, "whale")
        await pause(2.5)
        capture("o3-passage")
        let pj = try? await API.shared.json("/api/otherlibrary/passage/\(part)?q=whale")
        check(lib.sheet != nil && (pj?.a("parts").count ?? 0) >= 1, "a passage opens with the text around it", "\(pj?.a("parts").count ?? 0) parts")
        lib.sheet = .book(bid, "whale")
        await pause(3)
        capture("o4-book")
        check(lib.sheet != nil, "its book opens with a search inside it")
        lib.sheet = nil
        await pause(0.8)
        // a tag's books
        if let kid = groups.first?.a("kids").first?.s("path") {
            lib.open(kid)
            _ = await until(10) { !lib.tagBooks.isEmpty }
            check(!lib.tagBooks.isEmpty && lib.tagTotal >= lib.tagBooks.count, "a tag opens its books", "\(kid): \(lib.tagBooks.count) of \(lib.tagTotal)")
            await pause(1.5)
            capture("o5-tag")
            lib.tag = nil
        }
        // Titles
        lib.mode = "titles"
        lib.q = "odyssey"
        lib.find(now: true)
        _ = await until(10) { lib.res != nil && lib.resMode == "titles" }
        check(!(lib.res?.a("books").isEmpty ?? true), "Titles finds books by their titles", "\(lib.res?.i("total") ?? -1)")
        await pause(1)
        capture("o6-titles")
        // a passage of a PDF opens my copy at its page; of an EPUB, at its words
        check(OtherLib.route("cal:7", page: 12, find: "the whale") == "#ebook/cal%3A7/pg:12" && OtherLib.route("cal:7", page: nil, find: "the whale") == "#ebook/cal%3A7/q:the%20whale",
              "Open at This Passage goes to the page or the words")
        lib.q = q0; lib.mode = mode0
    }
}

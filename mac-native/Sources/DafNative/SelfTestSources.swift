import AppKit
import SwiftUI

extension SelfTest {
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
            if let w = mm.window { capture("67-reader-strip", w) }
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

import AppKit
import SwiftUI
import WebKit
import PDFKit

/// The app testing itself against a sandbox Daf, never the real one:
///   DafNative -SelfTestBase http://… -SelfTestCookie c:<cookie> -SelfTestOut <dir>
/// With -SelfTestOnly frame it stops after the window's frame (Today, the Library, the sidebar): under a minute;
/// with -SelfTestOnly msrc, the frame and then manga's Sources.
/// Each check is a PASS or FAIL line in <dir>/log.txt, with a picture of the window at each step;
/// it ends with "SELFTEST passed" or "SELFTEST n failed" and quits.
@MainActor
enum SelfTest {
    private static var out: URL!
    private static var lines: [String] = []
    private static var failures = 0

    static func startIfAsked() {
        let d = UserDefaults.standard
        guard let base = d.string(forKey: "SelfTestBase"), let cookie = d.string(forKey: "SelfTestCookie"), let dir = d.string(forKey: "SelfTestOut") else { return }
        out = URL(fileURLWithPath: dir, isDirectory: true)
        try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        UserDefaults.standard.set(base, forKey: API.baseKey)
        API.shared.setCookie(String(cookie.dropFirst(cookie.hasPrefix("c:") ? 2 : 0)))
        AppModel.shared.needsSignIn = false
        Task { await run(AppModel.shared) }
    }

    static func log(_ s: String) {
        lines.append(s)
        try? lines.joined(separator: "\n").appending("\n").write(to: out.appendingPathComponent("log.txt"), atomically: true, encoding: .utf8)
    }

    static func check(_ ok: Bool, _ what: String, _ detail: String = "") {
        if !ok { failures += 1 }
        log((ok ? "PASS  " : "FAIL  ") + what + (detail.isEmpty ? "" : "  [\(detail)]"))
    }

    static func pause(_ s: Double) async { try? await Task.sleep(nanoseconds: UInt64(s * 1e9)) }

    static func until(_ timeout: Double, _ cond: () -> Bool) async -> Bool {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end { if cond() { return true }; await pause(0.2) }
        return cond()
    }

    /// This Mac account is the one on the screen (not one switched away from, still logged in behind it):
    /// only that one's windows go full screen, and only it plays sound.
    static let onScreen: Bool = (CGSessionCopyCurrentDictionary() as? [String: Any])?[kCGSessionOnConsoleKey as String] as? Bool ?? true

    static var window: NSWindow? { main ?? NSApp.windows.first { $0.isVisible && $0.contentView != nil && $0.title != "" } }
    static var main: NSWindow?

    /// The windows other than the main one go (a book or a volume opened by a check).
    static func closeOthers() {
        for w in NSApp.windows where w.isVisible && w != main && w.level == .normal { w.close() }
    }

    /// The article reaches the top of the window, and what's there over its column is the article's own.
    static func atTop(_ w: NSWindow, _ tv: NSTextView?) -> Bool {
        guard let tv, let sv = tv.enclosingScrollView, let frame = w.contentView?.superview else { return false }
        let r = sv.convert(sv.bounds, to: nil), top = frame.bounds.height
        guard r.maxY >= top - 1 else { return false }
        let hit = frame.hitTest(NSPoint(x: r.midX, y: top - 12))
        return hit == nil || hit!.isDescendant(of: sv)
    }

    /// What's at the top of a full-screen window, for the log: where the article starts, what a click
    /// there would land on, the views across the top 60 points, and the windows.
    static func topReport(_ w: NSWindow, _ tv: NSTextView?) -> String {
        guard let frame = w.contentView?.superview else { return "-" }
        let top = frame.bounds.height, band = NSRect(x: 0, y: top - 60, width: frame.bounds.width, height: 60)
        var bits: [String] = []
        if let sv = tv?.enclosingScrollView {
            let r = sv.convert(sv.bounds, to: nil)
            bits.append("article \(Int(r.minY))-\(Int(r.maxY)) of \(Int(top)), inset \(Int(sv.contentInsets.top)), layout \(Int(w.contentLayoutRect.maxY))")
            var hit = frame.hitTest(NSPoint(x: r.midX, y: top - 12)), chain: [String] = []
            while let h = hit, chain.count < 5 { chain.append(String(describing: type(of: h))); hit = h.superview }
            bits.append("hit " + chain.joined(separator: "<"))
        }
        var views: [String] = []
        func walk(_ v: NSView, _ depth: Int) {
            let r = v.convert(v.bounds, to: nil)
            guard depth < 10, r.intersects(band), !v.isHidden, v.alphaValue > 0.01, (v.layer?.opacity ?? 1) > 0.01 else { return }
            if r.height <= 120 { views.append("\(type(of: v)) \(Int(r.minX))-\(Int(r.maxX))x\(Int(r.minY))-\(Int(r.maxY))") }
            for s in v.subviews { walk(s, depth + 1) }
        }
        walk(frame, 0)
        bits.append("top views: " + views.prefix(24).joined(separator: ", "))
        bits.append("windows: " + NSApp.windows.filter(\.isVisible).map { "\(type(of: $0)) \(Int($0.frame.minY))-\(Int($0.frame.maxY)) a\(String(format: "%.1f", $0.alphaValue))" }.joined(separator: ", "))
        return bits.joined(separator: " | ")
    }

    /// A colour as the view draws it now (Daf's colours change with light and dark).
    static func drawn(_ c: NSColor?, in v: NSView?) -> NSColor? {
        guard let c else { return nil }
        var out: NSColor?
        (v?.effectiveAppearance ?? NSApp.effectiveAppearance).performAsCurrentDrawingAppearance { out = c.usingColorSpace(.sRGB) }
        return out
    }

    static func rgb(_ c: NSColor) -> String { String(format: "%.0f,%.0f,%.0f", c.redComponent * 255, c.greenComponent * 255, c.blueComponent * 255) }

    static func capture(_ name: String, _ which: NSWindow? = nil) {
        guard let w = which ?? window, let v = w.contentView?.superview ?? w.contentView, let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds) else { return }
        v.cacheDisplay(in: v.bounds, to: rep)
        try? rep.representation(using: .png, properties: [:])?.write(to: out.appendingPathComponent(name + ".png"))
        if let sheet = w.attachedSheet { capture(name + "-sheet", sheet) }        // a sheet is a window of its own
    }

    /// Daf's book reader in the window's web view has laid out a page.
    private static var bookAnswer = false
    static func bookOpen() -> Bool {
        func find(_ v: NSView) -> WKWebView? { (v as? WKWebView) ?? v.subviews.lazy.compactMap(find).first }
        guard let web = NSApp.windows.lazy.compactMap({ $0.contentView.flatMap(find) }).first else { return false }
        web.evaluateJavaScript("!!(document.querySelector('foliate-view') && document.querySelector('foliate-view').lastLocation)") { r, _ in
            MainActor.assumeIsolated { bookAnswer = (r as? Bool) == true }
        }
        return bookAnswer
    }

    static func go(_ m: AppModel, _ p: Place) async {
        m.place = p
        m.selection = nil
        await m.load()
        await pause(0.8)
    }

    static func run(_ m: AppModel) async {
        log("SELFTEST against \(API.shared.base.absoluteString)")
        _ = await until(10) { NSApp.windows.contains { $0.isVisible && $0.title != "" } }
        main = NSApp.windows.first { $0.isVisible && $0.title != "" }
        window?.setContentSize(NSSize(width: 1280, height: 820))
        await pause(1)

        // Today
        await go(m, .today)
        check(m.today?.d("counted") != nil, "Today opens: the minutes and the goal", m.today?.o("main")?.s("text") ?? m.error ?? "")
        check(!m.continueItems.isEmpty, "and what to keep reading", "\(m.continueItems.count)")
        check(m.today?.o("year30")?.list("days").count == 365 && m.today?.o("review") != nil, "with Year 30's days and the day's review", "\(m.today?.o("year30")?.list("days").count ?? -1)")
        await pause(1)
        capture("01-today")
        check(m.place?.isPage == true, "Today is a page across the window")
        // the Edition (Edition.swift): a page of its own, with the day's paper or the way to make it
        let edJ = try? await API.shared.json("/api/edition")
        await go(m, .edition)
        await pause(2.5)
        capture("02d-edition")
        check(m.place == .edition && m.place?.isPage == true && edJ?.s("day") != nil, "the Edition is a page of its own",
              edJ?.o("edition").map { "\($0.a("items").count) pieces" } ?? (edJ?.b("building") == true ? "being made" : "none yet"))
        await go(m, .today)
        let y29 = try? await API.shared.json("/api/year/29")
        check(y29?.list("days").count == 365, "and Year 29 is there to show", "\(y29?.i("days_read") ?? -1) days read")
        // the whole page, in a tall window
        window?.setContentSize(NSSize(width: 1280, height: 2000))
        await pause(2)
        capture("01b-today-whole")
        window?.setContentSize(NSSize(width: 1280, height: 820))
        await pause(1)
        let stand = (m.today?.a("nightstand") ?? []) + (m.today?.a("nightstand_suggested") ?? [])
        if let id = stand.first?.s("id") {
            m.showBook(id)
            let opened = await until(8) { m.place == .books && m.selected?.id == id }
            check(opened, "a nightstand book opens its page on Books", stand.first?.s("title") ?? id)
            await pause(1.5)
            capture("50-today-nightstand")
            await go(m, .today)
        }

        // daf:// links (this build's are daf-selftest://): a place for Shortcuts, a link from the share menu
        Links.handle(URL(string: "daf-selftest://go/review")!)
        await pause(1)
        check(m.place == .review, "daf://go/review opens Review", String(describing: m.place))
        Links.handle(URL(string: "daf-selftest://save?url=https%3A%2F%2Fexample.com%2Fdaf-selftest&title=A%20link%20from%20the%20share%20menu")!)
        let savedLink = await until(20) { Links.saved.contains("https://example.com/daf-selftest") }
        check(savedLink && m.error == nil, "daf://save (Save to Daf in the share menu) saves the link to the Library", m.error ?? "")
        m.error = nil

        // the new-post alerts ask Daf with the Mac's own device token; Safari needs the signed build
        await FeedNews.shared.check(force: true)
        check(FeedNews.shared.last?.i("cursor") != nil, "the new-post alerts ask Daf with this Mac's device token", "\(FeedNews.shared.last?.i("feeds") ?? -1) feeds to tell me about")
        let safari = await Safari.connect(again: false) ?? ""
        check(safari.contains("isn't signed"), "and Daf for Safari says when the build isn't signed for it", safari)
        await go(m, .today)

        // the Library
        await go(m, .library("inbox"))
        check(!m.items.isEmpty, "the Library's Inbox lists its articles", "\(m.items.count)")
        check(m.count(.library("inbox")) != nil, "with the counts beside the sidebar")
        capture("02-library")
        // the sidebar's own rows are in the window: a picture of the frontmost window leaves them out
        if let w = main, let side = Focus.split(w)?.splitViewItems.first?.viewController.view {
            func table(_ v: NSView) -> NSTableView? { (v as? NSTableView) ?? v.subviews.lazy.compactMap(table).first }
            let t = table(side), rows = t?.numberOfRows ?? 0
            let shown = (0..<min(rows, 12)).filter { r in
                guard let rv = t?.rowView(atRow: r, makeIfNecessary: false) else { return false }
                return !rv.isHiddenOrHasHiddenAncestor && rv.alphaValue > 0.01 && rv.frame.height > 8 && rv.frame.width > 40
            }.count
            check(rows >= 5 && shown >= 5, "the sidebar lists its places", "\(rows) rows, \(shown) of the first \(min(rows, 12)) laid out")
        }
        await captureSidebar("02s-sidebar", m)

        // the sidebar: ⌘\ hides it and shows it again; full or mini when it shows
        if let w = main, let s = Focus.split(w), let side = s.splitViewItems.first {
            let mode0 = Side.shared.mode
            let wide = { side.viewController.view.frame.width }
            Side.shared.mode = "full"
            _ = await until(3) { !side.isCollapsed && wide() > 150 }
            Side.shared.size = "mini"
            let mini = await until(3) { !side.isCollapsed && wide() < 90 }
            await pause(0.8)
            capture("02b-sidebar-mini")
            await captureSidebar("02t-sidebar-mini", m)
            Side.shared.toggle()
            let hidden = await until(3) { side.isCollapsed }
            Side.shared.toggle()
            let back = await until(3) { !side.isCollapsed && wide() < 90 }
            let backWide = side.isCollapsed ? -1 : Int(wide())
            let backState = "hidden \(Side.shared.hidden), shown \(Side.shared.shown), thickness \(Int(side.minimumThickness))–\(Int(side.maximumThickness)), split \(Focus.split(w) === s), item \(Focus.split(w)?.splitViewItems.first === side)"
            await pause(2)
            let later = side.isCollapsed ? "still collapsed" : "\(Int(wide())) wide"
            Side.shared.size = "full"
            let full = await until(3) { !side.isCollapsed && wide() > 150 }
            check(mini && hidden && back && full, "the sidebar goes mini and full, ⌘\\ hides it, and ⌘\\ brings it back as it was",
                  "mini \(mini), hidden \(hidden), back \(back) (\(backWide) wide; \(backState); 2 s later \(later)), full \(full) (\(Int(wide())) wide)")
            Side.shared.mode = mode0 == "hidden" ? "full" : mode0         // shown for what follows
        }
        // the web's map on its side: its tabs as the headings, Recents under Today, Listen's pages as rows
        if let w = main, let side = Focus.split(w)?.splitViewItems.first?.viewController.view {
            func table(_ v: NSView) -> NSTableView? { (v as? NSTableView) ?? v.subviews.lazy.compactMap(table).first }
            func has(_ v: NSView, _ name: String) -> Bool { String(describing: type(of: v)).contains(name) || v.subviews.contains { has($0, name) } }
            // the sidebar's list as it is now: a page and a list have different split views, each with its own
            let now = { (Focus.split(w)?.splitViewItems.first?.viewController.view).flatMap(table) }
            _ = await until(3) { (table(side)?.numberOfRows ?? 0) > 10 }
            let rows = now()?.numberOfRows ?? 0
            let heads = (0..<rows).filter { r in now()?.rowView(atRow: r, makeIfNecessary: true).map { has($0, "HeaderView") } ?? false }.count
            let listens = Side.shared.pins(m.today?.o("settings")).contains("podcasts")
            check(heads == (listens ? 6 : 5), "the sidebar's headings are the web's tabs (Today, Books, Library, Feed, Learn, Listen)", "\(heads) headings over \(rows) rows")
            await go(m, .recents)
            let rc = try? await API.shared.json("/api/recents?n=7")
            await pause(1.5)
            capture("02r-recents")
            check(m.place == .recents && m.place?.isPage == true && rc?.raw["days"] != nil, "Recents is a page under Today, a day at a time",
                  "\(rc?.a("days").count ?? -1) days, \(rc?.a("days").first?.a("items").count ?? 0) things in the newest")
            if listens {
                m.podNav = .cat("")
                m.place = .podcasts
                await pause(1)
                _ = await until(3) { (now()?.selectedRow ?? -1) >= 0 }
                let listening = now()?.selectedRow ?? -1
                m.podNav = .cat("shows")
                _ = await until(3) { (now()?.selectedRow ?? -1) == listening + 1 }
                let shows = now()?.selectedRow ?? -1
                now()?.selectRowIndexes([listening + 4], byExtendingSelection: false)
                let books = await until(3) { m.podNav == .cat("audiobooks") && m.place == .podcasts }
                await pause(0.8)
                capture("02u-listen-audiobooks")
                await captureSidebar("02u-sidebar-listen", m)
                check(listening >= 0 && shows == listening + 1 && books, "Listen's pages are rows of their own, each opening the Podcasts page at its part",
                      "rows \(listening) and \(shows), then Audiobooks \(books)")
                m.podNav = .cat("")
            }
            await go(m, .library("inbox"))
        }
        // the frame's toolbar: Back and Forward step through where I've been, Listen's pages too
        await go(m, .today)
        await go(m, .stats)
        m.podNav = .cat("shows")
        m.place = .podcasts
        await pause(0.4)
        m.podNav = .cat("clips")
        await pause(0.4)
        func trail() -> String { m.visits.enumerated().suffix(5).map { "\($0.offset == m.visitAt ? "*" : "")\($0.element.place)\($0.element.place == .podcasts ? "/\($0.element.pod)" : "")" }.joined(separator: " ") }
        let had = trail()
        m.go(back: true)
        let toShows = m.place == .podcasts && m.podNav == .cat("shows")
        m.go(back: true)
        let toStats = m.place == .stats
        m.go(back: false)
        let forwardAgain = m.place == .podcasts && m.podNav == .cat("shows") && m.canGoBack && m.canGoForward
        await go(m, .recents)                    // somewhere new: what was ahead is forgotten
        check(toShows && toStats && forwardAgain && !m.canGoForward && m.canGoBack, "Back and Forward step through where I've been, Listen's pages too",
              "back to Shows \(toShows), to Stats \(toStats), forward again \(forwardAgain), nothing ahead after somewhere new \(!m.canGoForward) | before: \(had)")
        m.podNav = .cat("")
        await go(m, .today)
        await pause(1)
        let barItems = main?.toolbar?.items.map { $0.label.isEmpty ? $0.itemIdentifier.rawValue : $0.label } ?? []
        capture("02v-toolbar-today")
        check(barItems.contains("Add to Daf") && barItems.contains("More") && barItems.contains("Search"), "the toolbar has Search, Add and the ⋯ menu on Today", barItems.joined(separator: " · "))
        await go(m, .library("inbox"))
        m.selection = m.items.first?.id
        await pause(2)
        capture("02w-toolbar-reading")
        m.selection = nil
        await go(m, .feed(nil))
        m.selection = m.items.first?.id
        await pause(2)
        capture("02x-toolbar-feed")
        m.selection = nil
        await go(m, .library("inbox"))
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "music" { await music(m); return finish(nil, only: "the frame and Music") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "frame" { return finish(nil, only: "the frame") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "edition" { await desks(m); return finish(nil, only: "the frame and the Edition's desks") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "video" { await lectures(m); return finish(nil, only: "the frame, a lecture and View") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "learn" { await learn(m); return finish(nil, only: "the frame and a course") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "newer" { await newer(m); return finish(nil, only: "the frame, Bold Word Starts, Imports and Sefaria's library") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "look" { await look(m); return finish(nil, only: "the frame and the new look") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "notebook" { await notebook(m); return finish(nil, only: "the frame and the Notebook") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "paper" { await paperBooks(m); return finish(nil, only: "the frame and books on paper") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "otherlib" { await otherLibrary(m); return finish(nil, only: "the frame and the other library") }
        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "msrc" {
            await go(m, .manga)
            if let first = m.items.first { m.selection = first.id; await pause(2); await mangaMarks(m, first.id) }
            await mangaSources(m)
            return finish(nil, only: "the frame and manga's sources")
        }
        // Library › Articles, with Inbox, Later and Archive
        await go(m, .kind("article"))
        let arts = m.items
        let tab0 = m.libraryTab
        m.libraryTab = "later"
        await m.load()
        let later = m.items
        m.libraryTab = tab0
        await m.load()
        check(!arts.isEmpty && arts.allSatisfy { $0.kind == "article" } && later.allSatisfy { $0.status == "later" && $0.kind == "article" },
              "Library › Articles lists the articles, and Later the ones saved for later", "\(arts.count), later \(later.count)")
        // what's pinned, kept in Daf for every device
        let pins0 = Side.shared.pins(m.today?.o("settings"))
        await Side.shared.setPins(pins0.filter { $0 != "torah" } + ["sources"])
        let keptPins = (try? await API.shared.json("/api/settings"))?.raw["nav_pins"] as? [String] ?? []
        await pause(0.6)
        capture("02c-sidebar-pins")
        await captureSidebar("02c-sidebar-pins-side", m)
        check(keptPins.contains("sources") && !keptPins.contains("torah") && Side.shared.pins(m.today?.o("settings")) == keptPins, "the sidebar's pins are kept in Daf", keptPins.joined(separator: ", "))
        await Side.shared.setPins(pins0)
        await go(m, .library("inbox"))

        // its order and filters
        let sort0 = m.sortLibrary
        m.sortLibrary = "short"
        await m.load()
        let lens = m.items.compactMap(\.mins)
        check(!lens.isEmpty && lens == lens.sorted(), "Shortest First puts the short ones at the top", "\(lens.prefix(6))")
        m.sortLibrary = sort0
        m.listFilter.length = "0-10"
        await m.load()
        let short = m.items.compactMap(\.mins)
        check(!short.isEmpty && short.allSatisfy { $0 <= 10 }, "the Under 10 Minutes filter keeps only those", "\(m.items.count): \(short.prefix(6))")
        m.listFilter = ListFilter()
        await m.load()

        // an article, natively
        guard let article = m.items.first(where: { $0.kind == "article" && ($0.j.i("words") ?? 0) > 300 }) else { return finish("no article to read") }
        m.selection = article.id
        let opened = await until(15) { (m.reader?.storage.length ?? 0) > 500 && m.reader?.textView != nil }
        check(opened, "an article opens in the native reader", "\(m.reader?.storage.length ?? 0) characters")
        await pause(1.5)
        capture("03-reader")
        guard let r = m.reader, let tv = r.textView else { return finish("the reader didn't open") }
        check(!r.blocks.isEmpty, "its blocks are laid out", "\(r.blocks.count) blocks")
        // the sidebar stays while it's read (it went, and there was no getting it back); ⌘\ still hides and shows it
        if let w = main, let s = Focus.split(w), let side = s.splitViewItems.first {
            let stays = await until(2) { !side.isCollapsed } && !Side.shared.hidden
            await pause(0.6)
            capture("03b-reading-sidebar")
            Side.shared.toggle()
            let away = await until(3) { side.isCollapsed }
            Side.shared.toggle()
            let back = await until(3) { !side.isCollapsed }
            check(stays && away && back && m.reader?.textView === tv, "opening an article keeps the sidebar, and ⌘\\ hides it and brings it back",
                  "stays \(stays), hidden \(away), back \(back)")
        }
        check(r.minutesLeft?.hasSuffix("left") == true || r.minutesLeft == "The end", "the time left shows under the text", r.minutesLeft ?? "-")
        // Themes & Settings: the text larger, a look picked, both kept
        let type0 = ArticleType.current
        var bigger = type0
        bigger.size += 2
        bigger.save()
        await pause(0.8)
        // a paragraph's type (a caption's stays its own size)
        let docBlocks = r.doc?.a("blocks") ?? []
        func para() -> Int {
            (r.blocks.first { $0.range.length > 60 && $0.i < docBlocks.count && docBlocks[$0.i].s("t") == "p" } ?? r.blocks.first { $0.range.length > 60 })?.range.location ?? 0
        }
        let size1 = (r.storage.attribute(.font, at: para(), effectiveRange: nil) as? NSFont)?.pointSize ?? 0
        type0.save()
        await pause(0.5)
        let size2 = (r.storage.attribute(.font, at: para(), effectiveRange: nil) as? NSFont)?.pointSize ?? 0
        check(abs(size1 - (type0.size + 2)) < 0.5 && abs(size2 - type0.size) < 0.5, "Themes & Settings makes the text larger, and back", "\(Int(type0.size)) → \(Int(size1)) → \(Int(size2))")
        let th0 = (Theme.shared.mode, Theme.shared.light, Theme.shared.dark)
        Theme.shared.choose(mode: "light", light: "paper")
        await pause(0.8)
        let paperLook = Theme.rgb(Theme.family("paper").light.bg).usingColorSpace(.sRGB)
        let pageBG = drawn(r.textView?.backgroundColor, in: r.textView)
        let sheet = NSWindow(contentRect: NSRect(x: 80, y: 80, width: 342, height: 640), styleMask: [.titled], backing: .buffered, defer: false)
        sheet.isReleasedWhenClosed = false          // ours to let go: left as it is, closing it lets it go too, and the test crashed at its very end
        sheet.contentView = NSHostingView(rootView: ThemesPanel().environment(m))
        sheet.orderFront(nil)
        await pause(1)
        capture("03c-themes", sheet)
        sheet.close()
        capture("03d-paper-look")
        Theme.shared.choose(mode: th0.0, light: th0.1, dark: th0.2)
        await pause(0.5)
        check(paperLook != nil && pageBG.map { abs($0.redComponent - paperLook!.redComponent) < 0.02 && abs($0.blueComponent - paperLook!.blueComponent) < 0.02 } == true,
              "a look (Paper) sets the day's theme, and the article takes it", "\(pageBG.map(rgb) ?? "-") for \(paperLook.map(rgb) ?? "-")")
        // as it opened, the article is as tall as its text, and the wheel scrolls it and it stays
        // (on macOS 27 the view stopped growing to its text: one screen tall, springing back)
        if let sv = tv.enclosingScrollView, let w = tv.window {
            check(tv.frame.height > sv.contentView.bounds.height * 1.5, "the article is as tall as its text", "view \(Int(tv.frame.height)), window \(Int(sv.contentView.bounds.height))")
            if let cg = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: -600, wheel2: 0, wheel3: 0) {
                let y0 = sv.contentView.bounds.origin.y
                let onScreen = w.convertPoint(toScreen: sv.convert(NSPoint(x: sv.bounds.midX, y: sv.bounds.midY), to: nil))
                cg.location = CGPoint(x: onScreen.x, y: (w.screen?.frame.maxY ?? 0) - onScreen.y)
                if let e = NSEvent(cgEvent: cg) { w.sendEvent(e) }
                await pause(0.8)
                let y1 = sv.contentView.bounds.origin.y
                await pause(2.5)
                let y2 = sv.contentView.bounds.origin.y
                check(y1 > y0 + 100 && abs(y2 - y1) < 2, "as it opened, the wheel scrolls the article, and it stays", "\(Int(y0)) → \(Int(y1)) → \(Int(y2))")
            }
        }

        // focus mode (Focus.swift): the article on the whole screen, the toolbar away until the top
        if !onScreen { log("SKIP  focus mode and full screen: this Mac account isn't the one on the screen, so its windows can't go full screen") }
        if let w = main, onScreen {
            // the panes the window shows, by the split view's subviews wider than nothing
            func panes() -> Int {
                func split(_ v: NSView) -> NSSplitView? { (v as? NSSplitView) ?? v.subviews.lazy.compactMap(split).first }
                return w.contentView.flatMap(split)?.arrangedSubviews.filter { !$0.isHidden && $0.frame.width > 2 }.count ?? -1
            }
            let panesBefore = panes(), textView = r.textView
            Focus.shared.enter(w)
            // the panes over the next seconds, for the check below: SwiftUI has brought the sidebar back late
            var seen: [String] = []
            let watch = Task { @MainActor in
                let t0 = Date()
                var last = ""
                while !Task.isCancelled && Date().timeIntervalSince(t0) < 8 {
                    let now = Focus.split(w)?.splitViewItems.map { $0.isCollapsed ? "shut" : "open" }.joined(separator: " ") ?? "-"
                    if now != last { seen.append(String(format: "%.1f", Date().timeIntervalSince(t0)) + "s " + now); last = now }
                    try? await Task.sleep(nanoseconds: 50_000_000)
                }
            }
            let full = await until(10) { w.styleMask.contains(.fullScreen) }
            await pause(1.5)
            check(full && Focus.shared.main && Focus.shared.barTucked(w), "focus mode puts the article on the whole screen, the toolbar hidden till the top",
                  "full screen \(full), options \(NSApp.presentationOptions.rawValue), toolbar shown \(w.toolbar?.isVisible ?? false)")
            // the pointer away from the screen's left edge, where full screen brings a hidden sidebar out
            let pointer = NSEvent.mouseLocation, edge = pointer.x - (w.screen?.frame.minX ?? 0) < 40
            if let s = w.screen { CGWarpMouseCursorPosition(CGPoint(x: s.frame.midX, y: s.frame.midY)) }
            await pause(1.5)
            check(panes() == 1 && m.reader?.textView === textView, "with only the article, the sidebar and the list gone, and the same reader still open",
                  "panes \(panesBefore) → \(panes()) (\(Focus.split(w)?.splitViewItems.map { $0.isCollapsed ? "shut" : "open" }.joined(separator: " ") ?? "-")); the pointer was \(edge ? "at the left edge" : "away from the edge") (\(Int(pointer.x)), \(Int(pointer.y)))")
            capture("70-focus")
            await pause(3)              // and it stays so (SwiftUI once brought the sidebar back two seconds in)
            watch.cancel()
            check(panes() == 1, "and it stays so", seen.joined(separator: " → "))
            // nothing over the page at the top of the screen (an empty title bar once stayed, a dark strip)
            check(atTop(w, textView), "in focus mode the article goes to the top of the screen, no bar over it", topReport(w, textView))
            Focus.shared.leave(w)
            let back = await until(10) { !w.styleMask.contains(.fullScreen) }
            await pause(1.5)
            check(back && !Focus.shared.main && w.toolbar?.isVisible != false, "and leaving it gives the window back as it was")
            // full screen without focus mode: the same, the bar there when the pointer goes to the top
            w.toggleFullScreen(nil)
            let plain = await until(10) { w.styleMask.contains(.fullScreen) }
            await pause(1.5)
            check(plain && NSApp.presentationOptions.contains(.autoHideToolbar) && atTop(w, textView),
                  "full screen hides the toolbar till the top, the article up to the top of the screen",
                  "options \(NSApp.presentationOptions.rawValue); " + topReport(w, textView))
            capture("70b-full-screen")
            w.toggleFullScreen(nil)
            _ = await until(10) { !w.styleMask.contains(.fullScreen) }
            await pause(1.5)

            // the window is still when nothing happens: no toolbar item drawn over and over (the
            // focus button once was, and scrolling in the lists and articles broke)
            let drawn0 = FocusButton.drawn
            await pause(3)
            check(FocusButton.drawn - drawn0 <= 3, "the window is still when nothing happens", "\(FocusButton.drawn - drawn0) toolbar draws in 3 s")
            // a scroll of the wheel over the article moves it, and it stays there
            if let sv = tv.enclosingScrollView, let cg = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1, wheel1: -400, wheel2: 0, wheel3: 0) {
                let y0 = sv.contentView.bounds.origin.y
                let mid = sv.convert(NSPoint(x: sv.bounds.midX, y: sv.bounds.midY), to: nil)
                let onScreen = w.convertPoint(toScreen: mid)
                cg.location = CGPoint(x: onScreen.x, y: (w.screen?.frame.maxY ?? 0) - onScreen.y)
                if let e = NSEvent(cgEvent: cg) { w.sendEvent(e) }
                await pause(0.6)
                let y1 = sv.contentView.bounds.origin.y
                await pause(2.5)
                let y2 = sv.contentView.bounds.origin.y
                check(y1 > y0 + 50 && abs(y2 - y1) < 2, "the wheel scrolls an article, and it stays where it was scrolled", "\(Int(y0)) → \(Int(y1)) → \(Int(y2))")
            }
        }

        if UserDefaults.standard.string(forKey: "SelfTestOnly") == "reader" { return finish(nil, only: "the frame and the reader up to focus mode") }
        // a highlight from a selection
        let before = r.highlights.count
        // a paragraph with no highlight yet (a highlight over one would merge into it)
        let highlighted = Set(r.highlights.compactMap { $0.o("pos")?.i("b") })
        let blk = r.blocks.first { $0.range.length > 120 && !highlighted.contains($0.i) } ?? r.blocks.first { $0.range.length > 120 } ?? r.blocks[0]
        tv.setSelectedRange(NSRange(location: blk.range.location + 4, length: 40))
        let pos = r.selectionPosition(tv.selectedRange())
        check(pos != nil, "a selection becomes Daf's position (block, offsets)", pos.map { "b\($0.b) \($0.s)–\($0.e): \($0.text.prefix(30))" } ?? "")
        await r.highlightSelection()
        let fresh = try? await API.shared.json("/api/docs/\(API.enc(r.id))")
        check(r.highlights.count == before + 1 && (fresh?.a("highlights").count ?? 0) >= before + 1, "H highlights it, and Daf keeps the highlight", "\(before) → \(fresh?.a("highlights").count ?? -1)")
        let painted = r.storage.attribute(.dafHighlight, at: blk.range.location + 10, effectiveRange: nil) as? String
        check(!(painted ?? "").isEmpty, "and it's painted in the text")
        capture("04-highlight")

        // the highlight's colour and note
        if let hid = r.highlights.last?.s("id") {
            await r.set(color: "green", of: hid)
            try? await API.shared.send("PUT", "/api/highlights/\(API.enc(hid))/note", ["note": "A note from the self-test"])
            r.changed(hid) { $0["user_note"] = "A note from the self-test" }
            let back = (try? await API.shared.json("/api/docs/\(API.enc(r.id))"))?.a("highlights").first { $0.s("id") == hid }
            let tip = r.storage.attribute(.toolTip, at: blk.range.location + 10, effectiveRange: nil) as? String
            check(back?.s("color") == "green" && back?.s("user_note") == "A note from the self-test" && tip != nil,
                  "a highlight takes a colour and a note, the note shown on hover", "\(back?.s("color") ?? "-") / \(back?.s("user_note") ?? "-") / \(tip ?? "no tip")")
            if let h = r.highlights.first(where: { $0.s("id") == hid }) {
                r.editing = .init(h: h)
                await pause(1.2)
                capture("18-hlnote")
                r.editing = nil
                await pause(0.5)
            }
        }

        // the article's note and tags, in the inspector
        let oldTags = r.tags
        r.write(note: "A note from the self-test")
        await r.flushNote()
        await r.set(tags: oldTags + ["Self Test"])
        let meta = try? await API.shared.json("/api/docs/\(API.enc(r.id))")
        check(meta?.s("note") == "A note from the self-test" && meta?.strings("tags").contains("Self Test") == true,
              "the article keeps a note and a new tag", "\(meta?.s("note") ?? "-") / \(meta?.strings("tags") ?? [])")
        m.showInspector = true
        await pause(1.5)
        capture("19-inspector")
        m.showInspector = false
        r.write(note: "")
        await r.flushNote()
        await r.set(tags: oldTags)
        let clean = try? await API.shared.json("/api/docs/\(API.enc(r.id))")
        check(clean?.s("note") == nil && clean?.strings("tags") == oldTags, "and both go again", "\(clean?.s("note") ?? "-") / \(clean?.strings("tags") ?? [])")

        // overlapping highlights merge into one, as the page merges them
        let hlBlocks = Set(r.highlights.compactMap { $0.o("pos")?.i("b") })     // a paragraph no highlight is in yet
        if let blk2 = r.blocks.first(where: { $0.range.length > 80 && !hlBlocks.contains($0.i) }) {
            let before2 = r.highlights.count
            tv.setSelectedRange(NSRange(location: blk2.range.location + 2, length: 20))
            await r.highlightSelection()
            tv.setSelectedRange(NSRange(location: blk2.range.location + 12, length: 40))
            await r.highlightSelection()
            let after2 = (try? await API.shared.json("/api/docs/\(API.enc(r.id))"))?.a("highlights") ?? []
            let merged = after2.count == before2 + 1 && (after2.last?.s("text")?.count ?? 0) >= 40
            check(merged, "a highlight over another merges them into one", "\(before2) → \(after2.count): “\((after2.last?.s("text") ?? "").prefix(50))”")

            // the highlight's tools: tags, a flashcard, a card to share, a word looked up
            if let hid = r.highlights.last?.s("id"), let hj = r.highlights.last {
                let tags = J(try? await API.shared.send("PUT", "/api/highlights/\(API.enc(hid))/tags", ["tags": ["self-test"]]))?.strings("tags") ?? []
                let fav = await HLTools.fav(hid, true)
                _ = await HLTools.fav(hid, false)
                let word = (hj.s("text") ?? "").split(separator: " ").first(where: { $0.count > 3 }).map(String.init) ?? "reading"
                let front = (hj.s("text") ?? "").replacingOccurrences(of: word, with: "{{" + word + "}}", options: [], range: (hj.s("text") ?? "").range(of: word))
                let card = J(try? await API.shared.send("POST", "/api/highlights/\(API.enc(hid))/cards", ["kind": "cloze", "front": front]))
                let cards = card?.a("cards").count ?? 0
                if let cid = card?.s("id") { _ = try? await API.shared.send("DELETE", "/api/cards/\(API.enc(cid))", nil) }
                let png = ShareCard(h: hj, title: r.title, author: r.shareAuthor).png()
                let size = png.flatMap { NSBitmapImageRep(data: $0) }.map { CGSize(width: $0.pixelsWide, height: $0.pixelsHigh) } ?? .zero
                check(tags == ["self-test"] && fav && cards == 1 && size == CGSize(width: 1080, height: 1350),
                      "a highlight takes tags, a favorite and a flashcard, and makes a card to share", "\(tags), \(cards) card, \(Int(size.width))×\(Int(size.height))")
                if let png { try? png.write(to: out.appendingPathComponent("43-share-card.png")) }
                r.sheet = .cards(hj)
                await pause(1.2)
                capture("44-flashcard")
                r.sheet = nil
                await pause(0.5)
                await r.remove(highlight: hid)
                let gone = (try? await API.shared.json("/api/docs/\(API.enc(r.id))"))?.a("highlights").count ?? -1
                m.undoLast()
                var back = -1
                for _ in 0..<20 { await pause(0.3); back = r.highlights.count; if back == before2 + 1 { break } }
                check(gone == before2 && back == before2 + 1, "Remove Highlight has Undo, which brings it back", "\(before2 + 1) → \(gone) → \(back)")
                await r.remove(highlight: hid)
            }

            // the focused paragraph: j, then h highlights all of it (one with no highlight in it yet)
            r.moveFocus(1)
            r.moveFocus(1)
            let marked = Set(r.highlights.compactMap { h in r.blocks.first { b in (h.o("pos")?.i("b")) == b.i }?.i })
            if let free = r.blocks.first(where: { !marked.contains($0.i) && $0.range.length > 40 }) { r.focus = free.i }
            let f = r.focus
            let b3 = r.highlights.count
            await r.highlightFocus(thenNote: false)
            check(f != nil && r.highlights.count == b3 + 1, "j moves the focus a paragraph on, and h highlights the whole of it", "block \(f ?? -1)")
            if let hid = r.highlights.last?.s("id") { await r.remove(highlight: hid) }
        }

        // the article's own tools: Summarize, the title and author, reset progress
        await r.summarize()
        check((r.doc?.s("ai_summary") ?? "").contains("stand-in"), "Summarize writes a summary (the sandbox's stand-in)")
        let title0 = r.doc?.s("title") ?? "", author0 = r.doc?.s("author") ?? ""
        let edited = await r.editMeta(title: "Edited by the self-test", author: "The self-test")
        let seen = (try? await API.shared.json("/api/docs/\(API.enc(r.id))"))?.s("title")
        _ = await r.editMeta(title: title0, author: author0)
        check(edited && seen == "Edited by the self-test", "Edit the Title and Author changes them", seen ?? "-")
        await r.resetProgress()
        check(((try? await API.shared.json("/api/docs/\(API.enc(r.id))"))?.d("progress") ?? -1) == 0, "Reset Reading Progress starts it again")
        if let sel = m.selected, sel.whereIn != "feed" {
            let item = m.items.first { $0.id == sel.id } ?? sel, was = item.j.b("starred")      // an earlier run may have left it on
            await m.star(item)
            let on = (try? await API.shared.json("/api/docs?where=library&tab=inbox&kind=starred&limit=200"))?.a("items").contains { $0.s("id") == item.id } ?? false
            if let again = m.items.first(where: { $0.id == item.id }) { await m.star(again) }
            check(on != was, "F puts it on the Shortlist (and off again)", was ? "it was on" : "")
        }

        // Ask (the sandbox's stand-in answers; the model is never asked)
        let asked = r.asks.count
        await r.ask("What is this about?")
        check(r.asks.count == asked + 1 && (r.asks.last?.s("a") ?? "").contains("stand-in"), "Ask answers a question about the article", String((r.asks.last?.s("a") ?? r.error ?? "").prefix(60)))
        m.showInspector = true
        await pause(1.5)
        capture("27-ask")
        m.showInspector = false

        // the place
        let scroll = tv.enclosingScrollView!
        tv.layoutManager?.ensureLayout(for: tv.textContainer!)
        let h = tv.frame.height
        scroll.contentView.scroll(to: NSPoint(x: 0, y: max(0, h * 0.6 - scroll.contentView.bounds.height)))
        scroll.reflectScrolledClipView(scroll.contentView)
        await pause(5)                                       // a place goes at most every 4 s, the last one once they're up
        let placed = try? await API.shared.json("/api/docs/\(API.enc(r.id))")
        let keptAt = placed?.d("progress") ?? -1
        check(r.lastFraction > 0.3 && abs(keptAt - r.lastFraction * 100) <= 2, "reading on keeps the place in Daf",
              "\(placed?.d("progress") ?? -1)%; restored \(r.restored), last scroll \(String(format: "%.2f", r.lastFraction)), sent \(r.placeSent)")

        // the reading time
        let t0 = (try? await API.shared.json("/api/today"))?.o("minutes")?.d("article") ?? 0
        r.lastActive = Date()
        r.beat()
        await pause(2)
        let t1 = (try? await API.shared.json("/api/today"))?.o("minutes")?.d("article") ?? 0
        check(t1 > t0, "15 seconds of reading count toward today's minutes", "\(t0) → \(t1)")

        // and the highlight goes again
        if let hid = r.highlights.last?.s("id") {
            await r.remove(highlight: hid)
            let after = try? await API.shared.json("/api/docs/\(API.enc(r.id))")
            check((after?.a("highlights").count ?? -1) == before, "Remove Highlight takes it back", "\(after?.a("highlights").count ?? -1)")
        }

        // read aloud: Daf's speech for each paragraph, the paragraph marked (with the sound off)
        let sp = Speaker.shared
        sp.volume = 0
        sp.start(r, at: 0)                       // from the top: the place test leaves it near the end
        let spoke = await until(90) { sp.started >= 1 }
        check(spoke && sp.playing, "Listen reads the article aloud in Daf's voice", "paragraph \(sp.index + 1) of \(sp.paragraphs.count)")
        var marked = false
        if sp.paragraphs.indices.contains(sp.index), let rg = r.blocks.first(where: { $0.i == sp.paragraphs[sp.index] })?.range, let lm = tv.layoutManager {
            marked = stride(from: rg.location, to: rg.location + rg.length, by: 3).contains { lm.temporaryAttribute(.backgroundColor, atCharacterIndex: $0, effectiveRange: nil) != nil }
        }
        check(marked, "and marks the paragraph it's reading")
        await pause(0.5)
        capture("20-listen")
        let i0 = sp.index
        sp.skip(1)
        let onward = await until(60) { sp.started >= 2 }
        check(onward && sp.index == i0 + 1, "the next-paragraph button goes on to the next one", "\(i0 + 1) → \(sp.index + 1)")
        sp.stop()
        check(!sp.on, "and Stop ends it")

        // no connection: what was seen opens from this Mac, and a change waits until Daf answers
        Connection.shared.forced = true
        await go(m, .library("inbox"))
        check(Connection.shared.offline && !m.items.isEmpty && m.error == nil, "with no connection, the Inbox opens from what this Mac kept", "\(m.items.count) \(m.error ?? "")")
        m.reader = nil
        m.selection = article.id
        let again = await until(15) { m.reader?.id == article.id && (m.reader?.storage.length ?? 0) > 500 }
        check(again, "and so does an article read before")
        let waiting = Outbox.shared.ops.count
        try? await API.shared.send("PUT", "/api/docs/\(API.enc(article.id))/note", ["note": "Written with no connection"])
        check(Outbox.shared.ops.count == waiting + 1, "a change made then waits on this Mac", "\(Outbox.shared.ops.count) waiting")
        await pause(1)
        capture("32-offline")
        Connection.shared.forced = false
        _ = try? await API.shared.get("/api/health")
        let sent = await until(15) { Outbox.shared.ops.isEmpty }
        let note = (try? await API.shared.json("/api/docs/\(API.enc(article.id))"))?.s("note")
        check(sent && note == "Written with no connection", "and goes to Daf when it answers again", note ?? "-")
        try? await API.shared.send("PUT", "/api/docs/\(API.enc(article.id))/note", ["note": ""])
        await go(m, .library("inbox"))

        // the Library's home: its shelves
        await go(m, .home)
        await pause(2)
        check(!(m.home?.a("continue").isEmpty ?? true), "Home has the Library's shelves", (m.home?.raw.keys.sorted() ?? []).joined(separator: ", "))
        capture("42-home")

        // a list filtered by its source
        await go(m, .library("inbox"))
        if let src = m.items.compactMap({ $0.j.s("source") }).first {
            m.listFilter.source = src
            await m.load()
            check(!m.items.isEmpty && m.items.allSatisfy { $0.j.s("source") == src }, "the Source filter keeps only that source", "\(src): \(m.items.count)")
            m.listFilter = ListFilter()
            await m.load()
        }
        let first = m.selection
        m.step(1)
        check(m.selection != nil && m.selection != first, "Next in the List opens the next one")

        // the Feed, its folders and their feeds
        await go(m, .feed(nil))
        await m.markSeen(.feed(nil), older: 400 * 86_400)
        check(m.error == nil, "Mark Seen Older Than leaves what came since", m.toast ?? "")
        if m.toastUndo { m.undoLast(); await pause(1) }
        check(!m.items.isEmpty, "the Feed lists what's unseen", "\(m.items.count)")
        await m.loadSources()
        let feeds = m.feedFolders.flatMap { $0.a("feeds") }
        check(!feeds.isEmpty, "with its folders and their feeds in the sidebar", "\(m.feedFolders.count) folders, \(feeds.count) feeds")
        await pause(1)
        capture("05-feed")

        // what shows where (FeedShow.swift): the Feeds page, and a folder pinned under Feed in the sidebar
        let fm = FeedManage.shared
        await go(m, .feeds)
        let managed = await until(20) { !fm.folders.isEmpty }
        await pause(1.5)
        capture("05c-feeds")
        check(managed && m.place == .feeds, "the Feeds page lists every folder and feed", "\(fm.folders.count) folders, \(fm.folders.flatMap { $0.a("feeds") }.count) feeds")
        if let f = fm.folders.first(where: { $0.s("show") != "hidden" && !($0.s("name") ?? "").isEmpty })?.s("name") {
            let key = "folder:" + f, was = fm.pins
            await fm.setPin(key, !was.contains(key))
            let shown = (m.counts?.a("feed_pins") ?? []).contains { $0.s("key") == key }
            await fm.setPins(was)
            check(shown != was.contains(key) && fm.pins == was, "a folder pinned shows under Feed in the sidebar, and unpinned goes", f)
        }
        await go(m, .feed(nil))

        // several chosen at once: marked seen together, then Undo
        let some = Array(m.items.filter { $0.id.hasPrefix("rss:") || $0.id.hasPrefix("fr:") }.prefix(3))
        if some.count >= 2 {
            m.multi = Set(some.map(\.id))
            await pause(1)
            check(m.selection == nil && m.chosen.count == some.count, "several can be chosen at once", "\(m.chosen.count)")
            capture("25-bulk")
            await m.bulk(some, "seen")
            var seenNow = 0
            for p in some { if (try? await API.shared.json("/api/docs/\(API.enc(p.id))"))?.s("status") == "seen" { seenNow += 1 } }
            m.undoLast()
            var unseenAgain = 0
            for _ in 0..<30 {
                await pause(0.3)
                unseenAgain = 0
                for p in some { if (try? await API.shared.json("/api/docs/\(API.enc(p.id))"))?.s("status") == "unseen" { unseenAgain += 1 } }
                if unseenAgain == some.count { break }
            }
            check(seenNow == some.count && unseenAgain == some.count, "and marked seen together, and Undo puts them back", "\(seenNow) seen, then \(unseenAgain) unseen")
        } else { check(false, "several can be chosen at once", "only \(some.count) posts in the Feed") }

        if let small = feeds.filter({ ($0.i("count") ?? 0) > 0 }).min(by: { ($0.i("count") ?? 0) < ($1.i("count") ?? 0) }), let fid = small.s("id") {
            await go(m, .feedSource(fid))
            check(!m.items.isEmpty && m.items.allSatisfy { $0.j.s("feed") == fid }, "a feed lists only its own posts", "\(small.s("title") ?? ""): \(m.items.count)")
            capture("21-onefeed")

            // all of it seen, then Edit › Undo
            let n0 = m.count(.feedSource(fid)) ?? 0
            await m.markSeen(.feedSource(fid))
            let n1 = m.count(.feedSource(fid)) ?? 0
            check(n0 > 0 && n1 == 0 && m.toastUndo, "Mark All Seen empties it, with Undo offered", "\(n0) → \(n1)")
            capture("22-markseen")
            let viaMenu = m.undoManager?.canUndo == true
            if viaMenu { m.undoManager?.undo() } else { m.undoLast() }
            let back = await until(10) { (m.count(.feedSource(fid)) ?? 0) == n0 }
            check(back && viaMenu, "and Edit › Undo puts it all back", "\(m.count(.feedSource(fid)) ?? -1) of \(n0); the window's undo \(viaMenu)")

            // the list kept as a view in the sidebar, then removed
            if await m.saveCurrentView(named: "Self-test view"), case .view(let vid)? = m.place {
                await m.load()
                check(m.view(vid) != nil && !m.items.isEmpty, "Save as View keeps the list in the sidebar", "\(m.views.count) views, \(m.items.count) in it")
                await pause(0.8)
                capture("28-view")
                // its filters change in place, and Update the View keeps them
                m.viewFilter.fresh = true
                let changed = m.viewChanged
                await m.updateView()
                await m.loadViews()
                let kept = ListFilter(m.view(vid)?.o("filter")?.raw ?? [:]).fresh
                m.viewAsSaved()
                check(changed && kept && !m.viewChanged, "a view's filters change, and Update the View keeps them", "\(m.view(vid)?.o("filter")?.raw ?? [:])")
                await m.removeView(vid)
                check(m.view(vid) == nil, "and Remove the View takes it away")
                await go(m, .feedSource(fid))
            } else { check(false, "Save as View keeps the list in the sidebar", m.error ?? "") }

            // renamed, moved, switched: in the FreshRSS stand-in, and back again
            let oldTitle = small.s("title") ?? "", oldFolder = small.s("folder") ?? ""
            await m.editFeed(fid, ["title": "Renamed by the self-test"])
            check(m.feed(fid)?.s("title") == "Renamed by the self-test", "a feed can be renamed", m.feed(fid)?.s("title") ?? m.error ?? "")
            await m.editFeed(fid, ["title": oldTitle])
            if let other = m.folderNames.first(where: { !$0.isEmpty && $0 != oldFolder }) {
                await m.editFeed(fid, ["folder": other])
                check(m.feed(fid)?.s("folder") == other, "and moved to another folder", other)
                await m.editFeed(fid, ["folder": oldFolder])
            }
            let full0 = small.b("full")
            await m.editFeed(fid, ["full": !full0])
            check(m.feed(fid)?.b("full") == !full0, "and its full-article switch turned")
            await m.editFeed(fid, ["full": full0])

            // a post to the Kindle (the sandbox's own folder)
            if let post = m.items.first {
                await m.sendToKindle([post.id])
                check(m.error == nil && (m.toast ?? "").hasPrefix("Sent to the Kindle"), "Send to Kindle makes it a book for the Kindle", m.toast ?? m.error ?? "")
            }

            // a post deleted, then Undo
            if let post = m.items.first {
                await m.delete(post)
                let gone = (try? await API.shared.json("/api/docs/\(API.enc(post.id))"))?.s("status")
                m.undoLast()
                var again: String?
                for _ in 0..<30 {
                    await pause(0.3)
                    again = (try? await API.shared.json("/api/docs/\(API.enc(post.id))"))?.s("status")
                    if again == "unseen" { break }
                }
                check(gone == "deleted" && again == "unseen", "Delete takes a post out, and Undo puts it back", "\(gone ?? "-") → \(again ?? "-")")
            }
            m.confirmUnfollow = fid
            await pause(1.2)
            capture("23-unfollow")
            m.confirmUnfollow = nil
            await pause(0.5)
        }
        // what it says comes and goes while the Feed loads again, so it's looked for as it works
        let refreshing = Task { await m.refreshFeed() }
        let said = await until(300) { m.error != nil || (m.toast ?? "").range(of: #"^(Nothing|\d+) new$"#, options: .regularExpression) != nil }
        let saidWhat = m.toast ?? m.error ?? ""
        await refreshing.value
        check(said && saidWhat.range(of: #"^(Nothing|\d+) new$"#, options: .regularExpression) != nil, "Check for New Posts looks at the feeds", saidWhat)
        m.sheet = .follow
        await pause(1.2)
        capture("24-follow")
        check(m.sheet == .follow, "Follow a Site… opens its sheet")
        m.sheet = nil
        await pause(0.5)

        // a PDF, in Apple's PDF view
        let lib = (try? await API.shared.json("/api/docs?where=library&tab=inbox&kind=pdf&limit=10"))?.a("items").map(Item.init) ?? []
        if let pdf = lib.first {
            m.place = .library("inbox")
            await m.load()
            if !m.items.contains(where: { $0.id == pdf.id }) { m.items.insert(pdf, at: 0) }
            m.selection = pdf.id
            func findPDF(_ v: NSView) -> PDFView? { (v as? PDFView) ?? v.subviews.lazy.compactMap(findPDF).first }
            let pages = { (window?.contentView.flatMap(findPDF)?.document?.pageCount) ?? 0 }
            let shown = await until(30) { pages() > 0 }
            let first = pages()
            var trace: [String] = []
            for k in 0..<6 {
                await pause(0.5)
                trace.append("\(k): sel \(m.selection == pdf.id ? "pdf" : (m.selection ?? "nil")) in-items \(m.items.contains { $0.id == pdf.id }) n\(m.items.count) pages \(pages()) place \(String(describing: m.place))")
            }
            log("INFO  " + trace.joined(separator: " | "))
            capture("06-pdf")
            check(shown && pages() > 0, "a PDF opens in Apple's PDF view, and stays open", "\(pdf.title): \(first) pages, then \(pages())")
            // a few words on its first page highlighted, kept with the page and its boxes, then removed
            if let pm = PDFModel.last, pm.id == pdf.id, let v = pm.view, let page = v.document?.page(at: 0),
               let text = page.string, (text as NSString).length > 40, let sel = page.selection(for: NSRange(location: 0, length: min(90, (text as NSString).length))) {
                v.setCurrentSelection(sel, animate: false)
                let before = pm.highlights.count, marks0 = pm.marks
                await pm.highlightSelection()
                let made = pm.highlights.last
                let kept = made?.o("pos")?.o("pdf")?.i("pg") == 1 && !(made?.o("pos")?.o("pdf")?.list("r") ?? []).isEmpty
                await pause(1)
                capture("63-pdf-highlight")
                check(pm.highlights.count == before + 1 && pm.marks > marks0 && kept, "a PDF's words highlight on the page, kept with the page and its boxes", "\(marks0) → \(pm.marks) marks: " + String((made?.s("text") ?? "").prefix(60)))
                let server = (try? await API.shared.json("/api/docs/\(API.enc(pdf.id))?prefetch=1"))?.a("highlights").contains { $0.s("id") == made?.s("id") } ?? false
                check(server, "and Daf has it")
                if let hid = made?.s("id") { await pm.remove(highlight: hid) }
                check(pm.marks == marks0, "Remove Highlight takes it off the page")
            } else { log("INFO  the PDF's first page has no words to select") }
            if let route = m.route(for: pdf) {
                m.openRoute = route
                let own = await until(30) { NSApp.windows.contains { $0.isVisible && $0 != main && ($0.contentView.flatMap(findPDF)?.document?.pageCount ?? 0) > 0 } }
                check(own, "and Open in a New Window opens it in a window of its own", route)
                closeOthers()
            }
        } else { log("SKIP  no PDF in the Inbox") }

        // books: the book's page natively; Read opens Daf's own reader in a window of its own
        await go(m, .books)
        check(!m.items.isEmpty, "Books lists the books", "\(m.items.count)")
        if let b = m.items.first {
            m.selection = b.id
            await pause(3)
            capture("07-bookpage")

            // a shelf made with the book on it, shown, then deleted
            if await m.newShelf("Self-test shelf", with: b.id), let sid = m.shelves.first(where: { $0.s("name") == "Self-test shelf" })?.s("id") {
                await go(m, .shelf(sid))
                check(m.items.contains { $0.id == b.id }, "a new shelf holds the book it was made with", "\(m.shelves.count) shelves")
                capture("26-shelf")
                await m.deleteShelf(sid)
                check(!m.shelves.contains { $0.s("id") == sid }, "and Delete the Shelf takes it away")
                await go(m, .books)
                m.selection = b.id
                await pause(1)
            } else { check(false, "a new shelf holds the book it was made with", m.error ?? "") }

            // the Kindle's shelves: a report as its plugin sends it (with the device token), and its
            // folder is a shelf in Daf, with the book on it; a Kindle shelf isn't renamed here
            if let token = DeviceToken.value, let cal = m.items.first(where: { $0.id.hasPrefix("cal:") && !$0.j.b("private") }) {
                let title = (cal.j.s("title") ?? "Book").replacingOccurrences(of: "/", with: " ")
                var req = URLRequest(url: API.shared.base.appendingPathComponent("api/kindle/shelves"))
                req.httpMethod = "POST"
                req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
                req.setValue("application/json", forHTTPHeaderField: "Content-Type")
                let file = "Self-test Kindle shelf/" + title + " (" + cal.id.dropFirst(4) + ").epub"
                req.httpBody = try? JSONSerialization.data(withJSONObject: ["shelves": ["Self-test Kindle shelf"], "files": [["path": file, "md5": ""]]])
                _ = try? await URLSession.shared.data(for: req)
                await m.loadShelves()
                let ks = m.shelves.first { $0.s("kindle") == "Self-test Kindle shelf" }
                var held = false
                if let id = ks?.s("id") { await go(m, .shelf(id)); held = m.items.contains { $0.id == cal.id }; capture("26b-kindle-shelf") }
                let renamed = await m.renameShelf(ks?.s("id") ?? "", to: "Renamed")
                m.error = nil
                check(ks != nil && held && !renamed, "the Kindle's folders are shelves in Daf with its books on them, renamed only on the Kindle",
                      "\(ks?.s("name") ?? "-"), \(held ? "holds" : "without") \(title)")
                await go(m, .books)
                m.selection = b.id
                await pause(1)
            }
            await readBook(m, fallback: b)
            closeOthers()
        }

        await recovery(m)

        // a book's page: a note on it, how often it comes up in review, Hardcover
        let note0 = (try? await API.shared.json("/api/books/cal:45"))?.a("notes").count ?? 0
        _ = try? await API.shared.send("POST", "/api/notes", ["text": "A note from the self-test", "book_id": "cal:45"])
        let note1 = (try? await API.shared.json("/api/books/cal:45"))?.a("notes").count ?? 0
        _ = try? await API.shared.send("PUT", "/api/books/cal:45/review", ["freq": "more"])
        let freq = (try? await API.shared.json("/api/books/cal:45"))?.s("review_freq")
        _ = try? await API.shared.send("PUT", "/api/books/cal:45/review", ["freq": "normal"])
        let hc = try? await API.shared.json("/api/hardcover/book/cal:45")
        check(note1 == note0 + 1 && freq == "more" && hc != nil, "a book's page keeps a note, its review frequency and its Hardcover status", "\(note0) → \(note1) notes, \(freq ?? "-"), Hardcover \(hc?.s("status") ?? "-")")
        await go(m, .books)
        m.selection = "cal:45"
        await pause(4)
        capture("47-bookpage")

        // manga: the series, its volumes, a volume read natively
        await go(m, .manga)
        check(!m.items.isEmpty, "Manga lists the series", "\(m.items.count)")
        if let s = m.items.first {
            m.selection = s.id
            await pause(3)
            capture("12-series")
            await mangaMarks(m, s.id)
            if let vol = (try? await API.shared.json("/api/manga/series/" + API.enc(s.id)))?.a("books").first, let vid = vol.s("id") {
                m.openRoute = "#mread/" + API.enc(vid)
                let shown = await until(25) { NSApp.windows.contains { $0.isVisible && $0.title == (vol.s("name") ?? "") } }
                let drawn = await until(30) { MangaModel.last.map { m in !m.shownPages.isEmpty && m.shownPages.allSatisfy { m.image($0) != nil } } ?? false }
                await pause(1)
                let mw = NSApp.windows.first(where: { $0.isVisible && $0.title == (vol.s("name") ?? "") })
                if let mm = MangaModel.last {
                    log("INFO  manga: shown \(mm.shownPages) loaded \(mm.shownPages.map { mm.image($0) != nil }) sizes \(mm.shownPages.map { mm.image($0)?.size ?? .zero }) stage \(mm.stage) two \(mm.twoUp) unit \(mm.unit) window \(mw?.frame.size ?? .zero)")
                }
                if let mw { capture("13-manga", mw) }
                if let mm = MangaModel.last {                // the same pages drawn by SwiftUI itself, apart from the window
                    let r = ImageRenderer(content: MangaUnitView(m: mm, unit: mm.unit, size: mm.stage, ink: .white).background(Color.black))
                    r.scale = 1
                    if let png = r.nsImage?.tiffRepresentation.flatMap({ NSBitmapImageRep(data: $0)?.representation(using: .png, properties: [:]) }) {
                        try? png.write(to: out.appendingPathComponent("13b-manga-drawn.png"))
                    }
                    let e = ImageRenderer(content: MangaEndCard(m: mm, ink: .white).frame(width: 600, height: 500).background(Color.black))
                    if let png = e.nsImage?.tiffRepresentation.flatMap({ NSBitmapImageRep(data: $0)?.representation(using: .png, properties: [:]) }) {
                        try? png.write(to: out.appendingPathComponent("13c-manga-end-drawn.png"))
                    }
                }
                check(shown && drawn, "a volume opens in the native manga reader, its page drawn", "\(vol.s("name") ?? ""), page \((MangaModel.last?.shownPages.first ?? -1) + 1)")
                if let mm = MangaModel.last {
                    let p0 = mm.shownPages.first ?? 0
                    mm.go(1)
                    await pause(0.6)
                    check((mm.shownPages.first ?? 0) > p0 || mm.unit == .end, "and turns to the next page", "\(p0 + 1) → \((mm.shownPages.first ?? 0) + 1)")

                    // one page or two, as the layout says; the cover alone
                    let mode0 = mm.p.mode, layout0 = mm.p.layout
                    mm.set("mode", "rtl")
                    mm.set("layout", "double")
                    let pairs = mm.units.filter { $0.pages.count == 2 }.count
                    mm.set("layout", "single")
                    let singles = mm.units.allSatisfy { $0.pages.count <= 1 }
                    check(pairs > 0 && singles && mm.units.first(where: { !$0.pages.isEmpty })?.pages == [0], "Two Pages pairs them (the cover alone), One Page doesn't", "\(pairs) pairs")

                    // the settings are the series' own, kept by Daf as the page keeps them
                    mm.set("scale", "width")
                    var kept: J?
                    for _ in 0..<12 {          // the save waits 0.7 s, then goes over the network
                        await pause(0.5)
                        kept = (try? await API.shared.json("/api/manga/prefs"))?.o("series")?.o(mm.seriesID)
                        if kept?.s("scale") == "width" { break }
                    }
                    check(kept?.s("layout") == "single" && kept?.s("scale") == "width", "a series keeps its own reading settings in Daf", "\(kept?.raw ?? [:])")

                    // the long strip
                    mm.set("mode", "strip")
                    await pause(2)
                    if let mw { capture("39-manga-strip", mw) }
                    check(!mm.p.paged && mm.units.last == .end, "Long Strip reads it as one column", "\(mm.count) pages")
                    mm.set("mode", mode0)
                    mm.set("layout", layout0)
                    mm.set("scale", "screen")

                    // the end card, then every page at a glance
                    mm.lastPage()
                    mm.go(1)
                    await pause(0.8)
                    check(mm.unit == .end, "past the last page, the end card (finished, the next volume)")
                    if let mw { capture("40-manga-end", mw) }
                    mm.go(to: 0)
                    await pause(0.5)
                }
                closeOthers()
            }
        }

        // manga's sources (the sandbox's made-up engine)
        await mangaSources(m)

        // Torah: the week's readings, opened in the native reader (a fresh sandbox fetches the week first, slowly)
        await go(m, .torah)
        for _ in 0..<3 where m.torah == nil { await go(m, .torah) }
        check(m.torah?.o("parasha") != nil && !m.items.isEmpty, "Torah has this week's parasha and readings", m.torah?.o("parasha")?.s("name") ?? "")
        if let reading = m.items.first {
            m.selection = reading.id
            let opened = await until(15) { (m.reader?.storage.length ?? 0) > 300 && m.reader?.id == reading.id }
            check(opened, "and a reading opens in the native reader", reading.title)
            await pause(1)
            capture("14-torah")
            // the verses in Hebrew and English, or one of them
            // Hebrew letters in the reading: the verses' (a heading may have some of its own)
            let hebrew = { (m.reader?.storage.string ?? "").unicodeScalars.filter { (0x05D0...0x05EA).contains($0.value) }.count }
            let heBoth = hebrew(), lenBoth = m.reader?.storage.length ?? 0
            let both = heBoth > 200
            UserDefaults.standard.set("en", forKey: "torahLang")
            m.reader?.compose(keepPlace: true)
            let english = hebrew() < heBoth / 10 && (m.reader?.storage.length ?? 0) < lenBoth
            UserDefaults.standard.set("he", forKey: "torahLang")
            m.reader?.compose(keepPlace: true)
            let onlyHebrew = hebrew() > heBoth * 9 / 10 && (m.reader?.storage.length ?? 0) < lenBoth
            await pause(0.8)
            capture("14b-torah-hebrew")
            UserDefaults.standard.removeObject(forKey: "torahLang")
            m.reader?.compose(keepPlace: true)
            check(both && english && onlyHebrew, "its verses show in Hebrew and English, or in one of them", "both \(both), English \(english), Hebrew \(onlyHebrew)")
        }

        // an essay from the vault on this week's parasha (Reference/torah/<parasha>/) opens in the reader
        await go(m, .torah)
        if let t = m.torah, let e = AppModel.essays(t).first, let eid = e.s("id") {
            m.selection = eid
            let opened = await until(20) { m.reader?.id == eid && (m.reader?.storage.length ?? 0) > 200 }
            await pause(1)
            capture("68-torah-essay")
            check(opened, "an essay from the vault on this week's parasha opens in the reader", (e.s("title") ?? "") + ": \(m.reader?.storage.length ?? -1) characters")
        } else { log("INFO  no vault essay on this week's parasha in the sandbox") }

        // a video: the player above its transcript, a line marked as it's said, Clip 30s
        let vids = (try? await API.shared.json("/api/docs?where=library&tab=inbox&kind=video&sort=new&limit=50"))?.a("items") ?? []
        var vidID: String?
        for v in vids.prefix(10) {
            if let id = v.s("id"), let d = try? await API.shared.json("/api/docs/" + API.enc(id)), d.s("kind") == "video",
               d.list("blocks").filter({ J($0)?.s("t") == "cue" }).count >= 2, VideoPlayer.id(d.s("url")) != nil { vidID = id; break }
        }
        if let vid = vidID {
            await go(m, .library("inbox"))
            if !m.items.contains(where: { $0.id == vid }), let v = vids.first(where: { $0.s("id") == vid }) { m.items.insert(Item(v), at: 0) }
            m.selection = vid
            let ready = await until(20) { m.reader?.id == vid && m.reader?.video != nil && (m.reader?.cues.count ?? 0) >= 2 && m.reader?.textView != nil }
            if ready, let r = m.reader, let v = r.video, let c = r.cues.last {
                r.syncCue(c.ts + 1, false)
                let marked = r.textView?.nowRange != nil
                v.time = c.ts + 5
                let before = r.highlights.count
                await r.clip(30)
                let clipped = r.highlights.count > before
                await pause(2)
                capture("66-video")
                check(marked && clipped, "a video opens natively: its player, its transcript marked as it's said, Clip 30s", "\(r.cues.count) cues, \(r.highlights.count - before) clipped")
                for h in r.highlights.dropFirst(before) { if let hid = h.s("id") { await r.remove(highlight: hid) } }
            } else { check(false, "a video opens natively", "\(vid): \(m.reader?.error ?? "not ready")") }
        } else { log("INFO  no video with a transcript in the sandbox's Inbox") }

        // a reel: Daf's own copy standing up, in AVPlayer, its transcript marked as it plays, Clip 30s
        // (sandbox_more.py makes sbx:reel1, a test picture with a tone, and sbx:reel2, waiting for a sign-in)
        if let rd = try? await API.shared.json("/api/docs/" + API.enc("sbx:reel1")), rd.b("reel"), rd.s("media") != nil {
            await go(m, .library("inbox"))
            if !m.items.contains(where: { $0.id == "sbx:reel1" }) { m.items.insert(Item(rd), at: 0) }
            m.selection = "sbx:reel1"
            let ready = await until(20) { m.reader?.id == "sbx:reel1" && m.reader?.video?.kind == .reel && (m.reader?.cues.count ?? 0) >= 2 && m.reader?.textView != nil }
            if ready, let r = m.reader, let v = r.video {
                v.av?.isMuted = true
                v.av?.play()
                let played = await until(15) { v.playing && v.time > 2.5 }
                let marked = await until(3) { r.textView?.nowRange != nil }
                v.av?.pause()
                let tall = (v.aspect ?? 1) < 0.9
                let before = r.highlights.count
                await r.clip(30)
                let clipped = r.highlights.count > before
                await pause(1)
                capture("69-reel")
                check(played && tall && marked && clipped, "a reel plays natively, standing up: its transcript marked as it plays, Clip 30s",
                      String(format: "at %.1f s, %.2f wide to tall, %d clipped", v.time, v.aspect ?? 0, r.highlights.count - before))
                for h in r.highlights.dropFirst(before) { if let hid = h.s("id") { await r.remove(highlight: hid) } }
            } else { check(false, "a reel opens natively", m.reader?.error ?? "not ready") }
            if let wd = try? await API.shared.json("/api/docs/" + API.enc("sbx:reel2")) {
                if !m.items.contains(where: { $0.id == "sbx:reel2" }) { m.items.insert(Item(wd), at: 0) }
                m.selection = "sbx:reel2"
                let shown = await until(10) { m.reader?.id == "sbx:reel2" && m.reader?.doc != nil }
                await pause(1)
                capture("69b-reel-link")
                check(shown && m.reader?.video == nil, "a reel Daf has no video of shows just Open on Instagram (see 69b-reel-link)")
            }
        } else { log("INFO  no sandbox reel (sandbox_more.py makes sbx:reel1)") }
        await lectures(m)
        await learn(m)
        await newer(m)
        await notebook(m)
        await look(m)

        // a podcast episode's page (episodes.py): from where it was left, +30, the speed, where it stops
        // sent back in stretches; its chapters, its transcript marked as it plays, Clip 30s
        var epID: String?
        // in the Feed, or in the Library once a clip on it saved it there
        let feedItems = ((try? await API.shared.json("/api/docs?where=library&tab=inbox&limit=200"))?.a("items") ?? [])
            + ((try? await API.shared.json("/api/docs?where=feed&tab=unseen&limit=400"))?.a("items") ?? [])
        // the one the sandbox gave chapters (sandbox_more.py), else any with a transcript
        var withChapters: String?
        for x in feedItems.filter({ $0.s("kind") == "podcast" }).prefix(20) {
            guard let id = x.s("id"), let d = try? await API.shared.json("/api/docs/" + API.enc(id) + "?prefetch=1"),
                  d.o("episode")?.o("transcript")?.s("status") == "done" else { continue }
            if epID == nil { epID = id }
            if (d.o("episode")?.a("chapters").count ?? 0) >= 2 { withChapters = id; break }
        }
        epID = withChapters ?? epID
        if let eid = epID, let ed = try? await API.shared.json("/api/docs/" + API.enc(eid) + "?prefetch=1") {
            _ = try? await API.shared.send("POST", "/api/podcasts/position", ["doc": eid, "started": 30, "position": 75])
            await go(m, .library("inbox"))
            m.items.insert(Item(ed), at: 0)
            m.selection = eid
            let ready = await until(60) { m.reader?.id == eid && m.reader?.video?.kind == .episode && (m.reader?.video?.duration ?? 0) > 0 && (m.reader?.cues.count ?? 0) > 2 }
            if ready, let r = m.reader, let v = r.video {
                // it plays in Daf's player along the bottom; the page follows it
                let pl = Player.shared
                pl.muted = true
                let resumed = await until(10) { abs(v.time - 75) < 3 }
                v.toggle()
                let playing = await until(20) { v.playing && v.time > 76.5 && pl.is("ep:" + eid) }
                let t0 = v.time
                v.skip(30)
                let jumped = await until(8) { v.time >= t0 + 28 }
                await pause(2.5)
                pl.pause()
                let sent = await until(5) { pl.sent.contains { $0.0 >= Int(t0) + 25 } }
                await pause(1.5)
                let pos = (try? await API.shared.json("/api/docs/" + API.enc(eid) + "?prefetch=1"))?.o("episode")?.o("position")
                check(resumed && playing && jumped && sent && (pos?.d("t") ?? 0) >= t0 + 28,
                      "an episode plays in the player from where it was left; +30 jumps, and where it stops goes back in stretches",
                      String(format: "from %.0f, +30 to %.0f; sent %@; Daf has %.0f", t0, v.time, pl.sent.map { "\($0.0)–\($0.1)" }.joined(separator: " "), pos?.d("t") ?? -1))
                let r0 = v.rate
                v.nextRate()
                let stepped = abs(v.rate - r0) > 0.01 && abs(pl.rate - v.rate) < 0.001 && UserDefaults.standard.double(forKey: "podRate") == v.rate
                for _ in 0..<VideoPlayer.rates.count where abs(v.rate - r0) > 0.01 { v.nextRate() }
                check(stepped && abs(v.rate - r0) < 0.01, "the speed steps on and is kept, and comes back round", VideoPlayer.rateLabel(r0))
                let chapters = r.doc?.o("episode")?.a("chapters").count ?? 0
                v.seek(125)
                let marked = await until(8) { v.playing && r.textView?.nowRange != nil }
                pl.pause()
                await pause(0.8)
                let before = r.highlights.count
                await r.clip(30)
                let clipped = r.highlights.count > before
                await pause(1)
                capture("70-episode")
                check(chapters == 2 && marked && clipped, "an episode's page has its chapters, its transcript marked as it plays, and Clip 30s",
                      "\(chapters) chapters, \(r.highlights.count - before) clipped")
                for h in r.highlights.dropFirst(before) { if let hid = h.s("id") { await r.remove(highlight: hid) } }
            } else if !onScreen { log("SKIP  an episode playing: this Mac account isn't the one on the screen, so it has no sound to play to")
            } else { check(false, "an episode opens natively", m.reader?.error ?? "not ready: \(m.reader?.video?.duration ?? -1)") }
        } else { log("INFO  no episode with a transcript in the sandbox (sandbox_more.py makes one)") }

        // the Podcasts page, and a show's episodes
        await go(m, .podcasts)
        await pause(2.5)
        capture("71-podcasts")
        let pods = try? await API.shared.json("/api/podcasts")
        if let show = pods?.a("subs").first?.s("url") {
            m.podcastShow = show
            let eps = (try? await API.shared.json("/api/podcasts/show?feed=" + API.enc(show)))?.a("episodes").count ?? 0
            await pause(2)
            capture("72-podcast-show")
            check(m.place == .podcasts && m.podcastShow == show && eps > 0, "the Podcasts page, and a show with its episodes", "\(eps) episodes")
            m.podcastShow = nil
        } else { check(pods != nil, "the Podcasts page opens") }

        // a picture highlighted, as the page keeps it (![alt](address)), framed in its colour
        await go(m, .library("inbox"))
        var picDoc: String?
        for it in m.items.prefix(30) where it.kind == "article" {
            if let d = try? await API.shared.json("/api/docs/" + API.enc(it.id)), d.list("blocks").contains(where: { J($0)?.s("t") == "img" }) { picDoc = it.id; break }
        }
        if let pid = picDoc {
            m.selection = pid
            let ready = await until(15) { m.reader?.id == pid && !(m.reader?.pictures.isEmpty ?? true) && m.reader?.restored == true }
            let picked = Set(m.reader?.highlights.compactMap { HLPicture.of($0.s("text"))?.src } ?? [])
            if ready, let r = m.reader, let p = r.pictures.first(where: { !picked.contains($0.src) }) {
                let before = r.highlights.count
                await r.highlightPicture(at: p.at)
                let made = r.highlights.last
                let marked = !r.pictureMarks.isEmpty && HLPicture.of(made?.s("text"))?.src == p.src
                r.textView?.scrollRangeToVisible(NSRange(location: p.at, length: 1))
                await pause(2)
                capture("62-picture-highlight")
                check(r.highlights.count == before + 1 && marked, "a picture is highlighted, as the page keeps it", String((made?.s("text") ?? "").prefix(80)))
                if let hid = made?.s("id") { await r.remove(highlight: hid) }
            } else { check(false, "a picture is highlighted", "the article didn't open: \(pid)") }
        } else { log("INFO  no article with a picture in the sandbox's Inbox") }

        // Podcasts and Sources
        await go(m, .podcasts)
        await pause(2.5)
        capture("15-podcasts")
        await go(m, .sources)
        await pause(2.5)
        capture("16-sources")
        check(true, "Podcasts and Sources open (see 15 and 16)")

        // Settings
        let shownBefore = Set(NSApp.windows.filter(\.isVisible).map(ObjectIdentifier.init))
        UserDefaults.standard.set("reader", forKey: "prefsTab")
        m.showSettings = true
        let prefs = await until(6) { NSApp.windows.contains { $0.isVisible && !shownBefore.contains(ObjectIdentifier($0)) } }
        await pause(2)
        if let w = NSApp.windows.first(where: { $0.isVisible && !shownBefore.contains(ObjectIdentifier($0)) }) { capture("17-settings", w); w.close() }
        UserDefaults.standard.removeObject(forKey: "prefsTab")

        // Settings › Goals: the goals as the page's Preferences has them
        let goals = (try? await API.shared.json("/api/goals"))?.a("goals") ?? []
        UserDefaults.standard.set("goals", forKey: "prefsTab")
        let beforeGoals = Set(NSApp.windows.filter(\.isVisible).map(ObjectIdentifier.init))
        m.showSettings = true
        let goalsShown = await until(6) { NSApp.windows.contains { $0.isVisible && !beforeGoals.contains(ObjectIdentifier($0)) } }
        await pause(2.5)
        if let w = NSApp.windows.first(where: { $0.isVisible && !beforeGoals.contains(ObjectIdentifier($0)) }) { capture("38-goals", w); w.close() }
        UserDefaults.standard.removeObject(forKey: "prefsTab")
        let target0 = goals.first { $0.s("id") == "minutes" }?.i("target") ?? 60
        _ = try? await API.shared.send("PUT", "/api/goals", ["goals": [["id": "minutes", "target": target0 + 5]]])
        let changed = (try? await API.shared.json("/api/goals"))?.a("goals").first { $0.s("id") == "minutes" }?.i("target")
        _ = try? await API.shared.send("PUT", "/api/goals", ["goals": [["id": "minutes", "target": target0]]])
        check(goalsShown && goals.count == 7 && changed == target0 + 5, "Settings › Goals has the seven goals, and a target changes", "\(goals.count) goals; \(target0) → \(changed ?? -1) → \(target0)")

        // a photo of a paper page: read (by the sandbox's stand-in), its lines, a book, kept as highlights
        let photo = NSImage(size: NSSize(width: 900, height: 1200), flipped: false) { r in
            NSColor.white.setFill(); r.fill()
            let a: [NSAttributedString.Key: Any] = [.font: NSFont(name: "Times New Roman", size: 34) ?? NSFont.systemFont(ofSize: 34), .foregroundColor: NSColor.black]
            for (k, line) in ["A page from a paper book,", "photographed for the self-test.", "The pencil marked this line."].enumerated() {
                (line as NSString).draw(at: NSPoint(x: 80, y: r.height - 200 - CGFloat(k) * 60), withAttributes: a)
            }
            return true
        }
        let png = photo.tiffRepresentation.flatMap { NSBitmapImageRep(data: $0)?.representation(using: .png, properties: [:]) } ?? Data()
        await PaperPages.add([png])
        let pid = m.selection ?? ""
        var pageJ: J?
        for _ in 0..<40 {
            pageJ = try? await API.shared.json("/api/paper/pages/" + API.enc(pid))
            if let p = pageJ, !PaperPages.reading(p) { break }
            await pause(0.5)
        }
        check(m.place == .paper && !(pageJ?.a("lines").isEmpty ?? true), "a photo of a page is sent to Daf and read, line by line", "\(pageJ?.a("lines").count ?? 0) lines, \(pageJ?.list("chosen").count ?? 0) marked")
        await pause(5)
        capture("37-paper")
        var kept: J?, why = ""
        do { kept = J(try await API.shared.send("POST", "/api/paper/pages/" + API.enc(pid), ["chosen": [1, 2], "book_id": "cal:45", "page": "12"])) }
        catch { why = error.localizedDescription }
        check((kept?.i("highlights") ?? 0) == 1, "its chosen lines become one highlight in the book", "\(kept?.i("highlights") ?? -1) \(pid) \(why)")
        _ = try? await API.shared.send("DELETE", "/api/paper/pages/" + API.enc(pid), nil)
        await go(m, .today)

        check(prefs, "Settings opens", NSApp.windows.map { "'\($0.title)' \($0.isVisible)" }.joined(separator: ", "))

        // the rest of Daf's preferences, each a page of its own
        for (k, (tab, shot)) in [("account", "52-account"), ("devices", "52b-devices"), ("phone", "53-phone"), ("ai", "54-ai"), ("tags", "55-tags"), ("import", "56-import")].enumerated() {
            UserDefaults.standard.set(tab, forKey: "prefsTab")
            let before = Set(NSApp.windows.filter(\.isVisible).map(ObjectIdentifier.init))
            m.showSettings = true
            let shown = await until(6) { NSApp.windows.contains { $0.isVisible && !before.contains(ObjectIdentifier($0)) } }
            await pause(k == 2 ? 4 : 2.5)
            var title = ""
            if let w = NSApp.windows.first(where: { $0.isVisible && !before.contains(ObjectIdentifier($0)) }) { title = w.title; capture(shot, w); w.close() }
            check(shown, "Settings › \(PrefPage(asked: tab).name) opens (see \(shot))", title)
        }
        // at Podcasts: where the Podcasts page's AntennaPod button sends you
        do {
            let before = Set(NSApp.windows.filter(\.isVisible).map(ObjectIdentifier.init))
            m.openSettings("podcasts")
            let shown = await until(6) { NSApp.windows.contains { $0.isVisible && !before.contains(ObjectIdentifier($0)) } }
            await pause(4)
            var title = ""
            if let w = NSApp.windows.first(where: { $0.isVisible && !before.contains(ObjectIdentifier($0)) }) { title = w.title; capture("53b-podcasts", w); w.close() }
            check(shown && UserDefaults.standard.string(forKey: "prefsTab") == "podcasts", "Settings opens at Podcasts (see 53b-podcasts)", title)
        }
        UserDefaults.standard.removeObject(forKey: "prefsTab")
        let tagList = (try? await API.shared.json("/api/doc-tags"))?.a("tags") ?? []
        if let t = tagList.first?.s("name") {
            let renamed = J(try? await API.shared.send("POST", "/api/doc-tags/rename", ["from": t, "to": t + "-selftest"]))
            _ = try? await API.shared.send("POST", "/api/doc-tags/rename", ["from": t + "-selftest", "to": t])
            check((renamed?.i("changed") ?? 0) > 0, "a Library tag renames (and back)", t)
        }
        m.sheet = .feedback
        await pause(1.5)
        capture("57-feedback")
        check(m.sheet == .feedback, "Help › Send Feedback… opens its sheet")
        m.sheet = nil
        await pause(0.5)

        // Daf's themes: Paper when it's light, Nord dark, kept in Daf; then back as they were
        let was = (Theme.shared.mode, Theme.shared.light, Theme.shared.dark)
        await go(m, .today)
        Theme.shared.choose(mode: "light", light: "paper")
        await pause(1.5)
        var paperBG = ""
        NSAppearance(named: .aqua)?.performAsCurrentDrawingAppearance {
            paperBG = Theme.nsBG.usingColorSpace(.sRGB).map { String(format: "#%02x%02x%02x", Int(($0.redComponent * 255).rounded()), Int(($0.greenComponent * 255).rounded()), Int(($0.blueComponent * 255).rounded())) } ?? ""
        }
        capture("64-theme-paper")
        Theme.shared.choose(mode: "dark", dark: "nord")
        await pause(1.5)
        capture("65-theme-nord")
        var keptTheme: J?
        for _ in 0..<16 {          // the choice reaches Daf in the background
            keptTheme = (try? await API.shared.json("/api/settings"))?.o("appearance")
            if keptTheme?.s("dark") == "nord" && keptTheme?.s("mode") == "dark" { break }
            await pause(0.5)
        }
        check(paperBG == "#f7f0e3" && keptTheme?.s("light") == "paper" && keptTheme?.s("dark") == "nord" && keptTheme?.s("mode") == "dark",
              "a theme for light and one for dark, kept in Daf (see 64 and 65)", "\(paperBG), \(keptTheme?.raw ?? [:])")
        Theme.shared.choose(mode: was.0, light: was.1, dark: was.2)
        await pause(0.5)

        // ⌘K, Add to Daf (a file, a drop, a paste), the shortcuts
        m.sheet = .palette
        await pause(1.5)
        capture("58-palette")
        check(m.sheet == .palette, "⌘K opens the palette")
        m.sheet = nil
        await pause(0.5)
        let found = try? await API.shared.json("/api/search?q=the")
        check(!(found?.a("docs") ?? []).isEmpty && found?.raw["text"] != nil && found?.raw["vault"] != nil,
              "and searches articles, the words in them, books, highlights and the vault", "\((found?.a("docs") ?? []).count) articles, \((found?.a("text") ?? []).count) in the text")
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("Daf self-test.epub")
        try? Data("not really a book".utf8).write(to: file)
        let up = J(try? await API.shared.uploadFile("/api/add/file", name: file.lastPathComponent, data: (try? Data(contentsOf: file)) ?? Data()))
        check(up?.s("where") == "books", "a book sent as a file goes into Calibre (the sandbox's folder)", up?.s("name") ?? "")
        if let provider = NSItemProvider(contentsOf: file) {
            _ = m.dropped([provider])
            let opened = await until(5) { m.sheet == .addLink }
            await pause(2.5)
            capture("59-add-dropped")
            check(opened, "a book dropped on the window opens Add to Daf, and goes")
            m.sheet = nil
            await pause(0.5)
        }
        let pb = NSPasteboard(name: NSPasteboard.Name("daf-selftest"))
        pb.clearContents()
        pb.setString("https://example.com/daf-selftest-paste", forType: .string)
        let took = m.pasted(from: pb)
        await pause(1)
        check(took && m.sheet == .addLink, "a link pasted with nothing to paste into opens Add to Daf with it")
        capture("60-add-pasted")
        m.sheet = nil
        pb.clearContents()
        pb.setString("just words", forType: .string)
        check(!m.pasted(from: pb), "and words that aren't a link are left alone")
        pb.releaseGlobally()
        await pause(0.5)
        m.sheet = .shortcuts
        await pause(1)
        capture("61-shortcuts")
        check(m.sheet == .shortcuts, "Help › Keyboard Shortcuts opens")
        m.sheet = nil
        await pause(0.5)

        // Review
        await go(m, .review)
        let reviewed = await until(10) { m.review.loaded }
        check(reviewed && m.review.error == nil, "Review opens with today's highlights", "\(m.review.items.count) to see")
        await pause(1)
        capture("08-review")
        if m.review.current != nil, !m.review.isCard {
            let first = m.review.current?.s("id")
            await m.review.act("keep", model: m)
            check(m.review.index == 1 && m.review.actions[first ?? ""] == "keep", "Keep takes the next one, and Daf has it kept")
        }

        // Highlights
        await go(m, .highlights)
        await m.highlights.load()
        check(!m.highlights.groups.isEmpty, "Highlights lists the books and articles", "\(m.highlights.groups.count) of \(m.highlights.count) highlights")
        await pause(1.5)
        capture("09-highlights")

        // Highlights' filters, as the page's: a colour, the order, export what they show, Review These
        let allCount = m.highlights.count
        if let c = m.highlights.groups.flatMap({ $0.a("items") }).compactMap({ $0.s("color") }).first {
            m.highlights.color = c
            await m.highlights.load()
            let colours = Set(m.highlights.groups.flatMap { $0.a("items") }.compactMap { $0.s("color") })
            check(colours == [c] && m.highlights.count <= allCount && m.highlights.filtered, "Highlights filters by colour", "\(c): \(m.highlights.count) of \(allCount)")
            let csv = (try? await API.shared.data("/api/highlights/export?fmt=csv&" + m.highlights.filter)).flatMap { String(data: $0, encoding: .utf8) } ?? ""
            check(csv.split(separator: "\n").count >= 2, "and exports what the filters show (CSV)", "\(csv.split(separator: "\n").count) lines")
            m.startReview(themed: "n=30&" + m.highlights.filter)
            let themed = await until(10) { m.place == .review && m.review.loaded && m.review.theme != nil }
            let reviewColours = Set(m.review.items.compactMap { $0.s("color") })
            check(themed && !m.review.items.isEmpty && reviewColours.isSubset(of: [c]), "Review These reviews them", "\(m.review.theme ?? "no theme"): \(m.review.items.count)")
            await pause(1)
            capture("49-review-themed")
            await go(m, .highlights)
            m.highlights.color = ""
        }
        m.highlights.sort = "oldest"
        await m.highlights.load()
        let firstAt = m.highlights.groups.first.flatMap { g in g.a("items").compactMap { $0.d("created") }.min() } ?? 0
        let laterAt = m.highlights.groups.dropFirst().compactMap { g in g.a("items").compactMap { $0.d("created") }.min() }.min() ?? .infinity
        check(m.highlights.count == allCount && firstAt <= laterAt, "and puts the oldest first", "\(firstAt) ≤ \(laterAt)")
        m.highlights.sort = "recent"
        await m.highlights.load()

        // Books, as the page has them: the nightstand, Want to Read, opened lately, the library, and a search
        await go(m, .books)
        let sections = m.bookSections.map(\.0)
        check(sections.contains("Your library") && (sections.contains("Nightstand") || sections.contains("Suggested for the nightstand")), "Books has the nightstand, opened lately and the library", sections.joined(separator: ", "))
        check(Set(m.items.map(\.id)).count == m.items.count, "each book once")
        await pause(1)
        capture("51-books")
        let everyBook = m.shown.count
        if let word = m.items.last?.title.split(separator: " ").first.map(String.init), word.count > 2 {
            m.findQ = word
            let foundIt = await until(8) { m.bookSections.map(\.0) == ["Found"] && m.shown.contains { $0.title.lowercased().contains(word.lowercased()) } }
            check(foundIt && m.shown.count <= everyBook, "and its search finds a book by title (title, author, series and shelves, on the server)", "\(word): \(m.shown.count) of \(everyBook)")
            m.findQ = ""
            _ = await until(8) { m.bookSections.map(\.0).contains("Your library") }
        }

        await allBooks(m)
        await calibreEdit(m)
        await calibreMore(m)

        // Stats
        await go(m, .stats)
        await pause(3)
        capture("10-stats")
        check(window != nil, "Stats opens (see 10-stats)")

        // the File menu's sheets
        m.place = .library("inbox")
        await pause(1)
        m.sheet = .paper
        await pause(1.5)
        capture("11-paper")
        check(m.sheet == .paper, "Log Paper… opens its sheet")
        m.sheet = nil
        await pause(0.5)

        await paperBooks(m)
        await otherLibrary(m)
        await pdfBook(m)
        await music(m)
        await desks(m)

        // search
        m.query = "the"
        await go(m, .search)
        check(!m.items.isEmpty, "search finds things in Daf", "\(m.items.count)")

        finish(nil)
    }

    /// All Books (Catalog.swift): the Calibre library as a spreadsheet, searched, filtered, sorted,
    /// its columns chosen, a view saved and deleted (in the sandbox's settings), exported, a book opened.
    static func allBooks(_ m: AppModel) async {
        let cat = Catalog.shared
        cat.resetAll()
        cat.resetCols()
        await go(m, .catalog)
        let came = await until(20) { cat.loaded && !cat.books.isEmpty }
        func table() -> NSTableView? {
            func find(_ v: NSView) -> NSTableView? { (v as? CatalogTableView) ?? v.subviews.lazy.compactMap(find).first }
            return window?.contentView.flatMap(find)
        }
        _ = await until(5) { (table()?.numberOfRows ?? 0) == cat.books.count }
        await pause(1.5)
        capture("51b-all-books")
        let t = table()
        check(came && m.place?.isPage == true && cat.books.count == cat.total && cat.total > 0, "All Books is a page with every Calibre book", "\(cat.total) books")
        check(t?.numberOfRows == cat.books.count && t?.tableColumns.map(\.identifier.rawValue) == cat.shown.map(\.key) && cat.shown.first?.key == "title",
              "as a table with the default columns", t?.tableColumns.map(\.title).joined(separator: ", ") ?? "no table")
        let byAdded = cat.books.compactMap { $0.s("added") }
        check(cat.sort == "added" && cat.desc && byAdded == byAdded.sorted(by: >), "newest first", byAdded.prefix(2).joined(separator: ", "))

        // sorted by the title, by a click on its name (the table's order, as the header gives it)
        t?.sortDescriptors = [NSSortDescriptor(key: "title", ascending: true)]
        _ = await until(8) { cat.sort == "title" && cat.version > 0 && !cat.desc }
        _ = await until(8) { (cat.books.first?.s("title_sort") ?? "") <= (cat.books.last?.s("title_sort") ?? "") }
        let firstT = cat.books.first?.s("title_sort") ?? "", lastT = cat.books.last?.s("title_sort") ?? ""
        check(cat.sort == "title" && !cat.desc && firstT.lowercased() <= lastT.lowercased(), "a column's name sorts by it", "\(firstT) … \(lastT)")

        // the search, Calibre's: an author exactly
        if let author = cat.books.lazy.compactMap({ $0.strings("authors").first }).first {
            let term = Catalog.term("authors", author)
            cat.setQ(term)
            let found = await until(8) { cat.q == term && !cat.books.isEmpty && cat.books.allSatisfy { $0.strings("authors").contains(author) } }
            check(found && cat.books.count <= cat.total, "the search is Calibre's (authors:\"=…\")", "\(term): \(cat.books.count) of \(cat.total)")
        }
        cat.setQ("added:someday")
        let bad = await until(8) { cat.searchError != nil }
        await pause(0.5)
        capture("51c-all-books-bad-search")
        check(bad, "a search Daf can't read says so", cat.searchError ?? "")

        // Filter: a value's clicks put it in, turn it into "not", and take it out
        cat.setQ("")
        cat.side = true
        _ = await until(8) { cat.facets != nil && cat.q.isEmpty && cat.searchError == nil }
        if let f = cat.facets?.first(where: { $0.s("key") == "tags" }) ?? cat.facets?.first,
           let v = (f.list("values").first as? [Any])?.first, let key = f.s("key") {
            let t1 = Catalog.term(key, v)
            cat.cycle(t1)
            let inIt = await until(8) { cat.state(t1) == "in" && cat.q == t1 && cat.books.count <= cat.total }
            await pause(1)
            capture("51d-all-books-filter")
            cat.cycle(t1)
            let outIt = await until(8) { cat.state(t1) == "out" && cat.q.hasPrefix("not ") }
            cat.cycle(t1)
            let gone = await until(8) { cat.q.isEmpty && cat.books.count == cat.total }
            check(inIt && outIt && gone, "Filter: a value's first click puts it in the search, the second makes it \"not\", the third takes it out", t1)
        } else { check(false, "Filter has values to filter by", "\(cat.facets?.count ?? -1) fields") }
        cat.side = false

        // Columns: one more shown, then moved first after the title, then the default again
        let more = cat.columns.first { !cat.shown.contains($0) }?.key ?? "publisher"
        cat.toggle(more)
        _ = await until(5) { table()?.tableColumns.contains { $0.identifier.rawValue == more } == true }
        let added = table()?.tableColumns.last?.identifier.rawValue == more
        var keys = cat.shown.map(\.key)
        keys.removeAll { $0 == more }
        keys.insert(more, at: 1)
        cat.setCols(keys)
        _ = await until(5) { table()?.tableColumns.map(\.identifier.rawValue) == keys }
        let moved = table()?.tableColumns.map(\.identifier.rawValue) == keys
        cat.resetCols()
        _ = await until(5) { table()?.tableColumns.contains { $0.identifier.rawValue == more } == false }
        check(added && moved && table()?.tableColumns.contains { $0.identifier.rawValue == more } == false, "Columns: one shown, moved, and the default columns back", more)

        // a view saved (on the sandbox's server), chosen, and deleted
        let name = "Self-test view"
        cat.setQ("formats:false")
        _ = await until(8) { cat.q == "formats:false" }
        do {
            try await cat.save(as: name)
            let kept = cat.views.contains { $0.s("name") == name } && cat.view == name
            cat.resetAll()
            _ = await until(8) { cat.q.isEmpty }
            if let v = cat.views.first(where: { $0.s("name") == name }) { cat.apply(v) }
            let back = await until(8) { cat.q == "formats:false" && cat.view == name }
            try await cat.delete(view: name)
            check(kept && back && !cat.views.contains { $0.s("name") == name } && cat.view == nil, "a view is saved, chosen again, and deleted", "\(cat.views.count) views now")
        } catch { check(false, "a view is saved", error.localizedDescription) }
        cat.resetAll()
        _ = await until(8) { cat.q.isEmpty && cat.books.count == cat.total }

        // Export as CSV: what's on the screen, with its columns
        if let d = try? await API.shared.data(cat.exportPath), let csv = String(data: d, encoding: .utf8) {
            let rows = csv.replacingOccurrences(of: "\r\n", with: "\n").split(separator: "\n")      // "\r\n" is one Character
            let head = rows.first.map(String.init)?.trimmingCharacters(in: CharacterSet(charactersIn: "\u{FEFF}")) ?? ""
            let lines = rows.count
            check(head.hasPrefix("Title,") && lines == cat.books.count + 1, "Export as CSV has the columns showing and a line a book", "\(head.prefix(60))… \(lines - 1) books")
        } else { check(false, "Export as CSV answers") }

        // a book opened from the table: its page in Books; coming back, the same row chosen
        if let b = cat.books.dropFirst(min(3, cat.books.count - 1)).first, let id = b.s("id") {
            if let i = cat.books.firstIndex(where: { $0.s("id") == id }) { table()?.selectRowIndexes([i], byExtendingSelection: false) }
            m.open(book: b)
            let opened = await until(8) { m.place == .books && m.selected?.id == id }
            await pause(2)
            capture("51e-all-books-opened")
            check(opened && m.selected?.isBook == true, "a double-clicked book opens its page in Books", b.s("title") ?? id)
            m.place = .catalog
            _ = await until(8) { (table()?.numberOfRows ?? 0) > 0 }
            await pause(0.8)
            let row = table()?.selectedRow ?? -1
            check(row >= 0 && row < cat.books.count && cat.books[row].s("id") == id, "and coming back, the table is where it was", "row \(row)")
        }
    }

    /// Editing Calibre books (BookEdit.swift) against the sandbox, whose Calibre is a stand-in that only
    /// keeps what it was asked (GET /api/sandbox/calibre): nothing reaches the library.
    static func calibreEdit(_ m: AppModel) async {
        let cat = Catalog.shared
        func ops() async -> [J] {
            guard let d = try? await API.shared.data("/api/sandbox/calibre"), let j = J(try? JSONSerialization.jsonObject(with: d)) else { return [] }
            return j.a("ops")
        }
        guard (try? await API.shared.data("/api/sandbox/calibre")) != nil else {
            log("SKIP  editing Calibre: this Daf isn't the sandbox with Calibre's stand-in, and nothing is changed in a real library")
            return
        }
        func table() -> NSTableView? {
            func find(_ v: NSView) -> NSTableView? { (v as? CatalogTableView) ?? v.subviews.lazy.compactMap(find).first }
            return window?.contentView.flatMap(find)
        }
        func sheet(_ ids: [Int]) async -> BookEdit? {
            m.sheet = .editBooks(ids)
            _ = await until(15) { BookEdit.open?.ids == ids && BookEdit.open?.d != nil }
            await pause(1.2)
            return BookEdit.open?.ids == ids ? BookEdit.open : nil
        }
        func close() async { m.sheet = nil; BookEdit.open = nil; await pause(0.8) }
        cat.resetAll()
        await go(m, .catalog)
        _ = await until(20) { cat.loaded && !cat.books.isEmpty }
        guard let b = cat.books.first(where: { !$0.strings("formats").isEmpty && $0.b("cover") }), let cid = b.i("calibre_id") else {
            check(false, "All Books has a book with a file and a cover to edit"); return
        }

        // one book: its details, and only what changed sent
        guard let e = await sheet([cid]) else { check(false, "Edit Details opens", b.s("title") ?? ""); return }
        capture("51f-edit-details")
        check(e.v.title == b.s("title") && !e.files.isEmpty && !e.custom.isEmpty, "Edit Details opens with the book's details, its files and my own columns",
              "\(e.v.title) · \(e.files.count) files · \(e.custom.map(\.label).joined(separator: ", "))")
        var n = await ops().count
        e.v.publisher = e.v.publisher == "Self-test Press" ? "Self-test Press 2" : "Self-test Press"
        e.v.tags.append("Self-test tag")
        e.v.rating = e.v.rating == 4 ? 3 : 4
        let saved = await e.save()
        var got = await ops()
        let set = got.dropFirst(n).first
        check(saved && set?.s("op") == "set" && set?.list("ids").compactMap({ ($0 as? NSNumber)?.intValue }) == [cid]
              && Set(set?.o("fields")?.raw.keys.map { $0 } ?? []) == ["publisher", "tags", "rating"],
              "Save sends only what changed", set?.o("fields")?.raw.keys.sorted().joined(separator: ", ") ?? "nothing")
        await close()

        // Find details: what came back, beside what the book has; Use These fills the form, the cover at once
        if let f = await sheet([cid]) {
            await f.find()
            await pause(0.8)
            capture("51g-find-details")
            check(f.step == .found && !f.results.isEmpty, "Find details lists what Hardcover and Calibre's sources found (the sandbox's stand-in)", "\(f.results.count)")
            if !f.results.isEmpty {
                f.compare(0)
                await pause(1)
                capture("51h-find-compare")
                let x = f.results[0]
                let ticks = f.comparedFields.allSatisfy { k, _ in
                    f.found(x, k).isEmpty || f.same(x, k) || k == "identifiers" || f.now(k).isEmpty == f.take.contains(k)
                }
                check(ticks, "and beside what the book has now, what it's missing ticked", f.take.sorted().joined(separator: ", "))
                n = await ops().count
                f.take.insert("publisher")
                f.takeCover = true
                await f.use(0)
                got = await ops()
                let new = got.dropFirst(n)
                check(f.step == .form && f.v.publisher == x.s("publisher") && new.count == 1 && new.first?.s("op") == "cover",
                      "Use These fills the form (nothing saved till Save), and a ticked cover is set at once", new.map { $0.s("op") ?? "" }.joined(separator: ", "))
            }
            await close()
        }

        // the files: convert, remove, add; a cover from a link
        let g = BookEdit([cid])
        await g.load()
        if let fmt = g.files.first?.s("format"), let to = g.convertTo.first(where: { $0 != fmt }) {
            n = await ops().count
            await g.convert(fmt, to: to)
            await g.remove(fmt)
            let file = FileManager.default.temporaryDirectory.appendingPathComponent("Daf self-test.epub")
            try? Data("not really a book".utf8).write(to: file)
            await g.addFile(file)
            await g.setCover(url: "https://example.com/self-test-cover.png")
            got = await ops()
            let kinds = got.dropFirst(n).map { "\($0.s("op") ?? "") \($0.s("to") ?? $0.s("fmt") ?? $0.strings("fmts").joined())" }
            check(kinds == ["convert \(to)", "remove_formats \(fmt)", "add_format EPUB", "cover "] && g.problem == nil,
                  "a file converted, removed and added, and a cover from a link, each through Calibre", kinds.joined(separator: " · ") + (g.problem.map { " · " + $0 } ?? ""))
        }

        // several books: chosen in the table, then the same change to all, numbered in the table's order
        await go(m, .catalog)
        _ = await until(10) { (table()?.numberOfRows ?? 0) > 2 }
        table()?.selectRowIndexes([0, 1, 2], byExtendingSelection: false)
        _ = await until(5) { cat.chosen.count == 3 }
        await pause(0.8)
        capture("51i-all-books-chosen")
        let three = cat.chosenCals
        if three.count == 3, let e3 = await sheet(three) {
            capture("51j-edit-books")
            e3.v.series = "Self-test Series"
            e3.number = true
            e3.numberFrom = "1"
            e3.addTags = ["Self-test tag"]
            n = await ops().count
            let ok = await e3.save()
            got = await ops()
            let new = Array(got.dropFirst(n))
            let ids = new.first?.list("ids").compactMap { ($0 as? NSNumber)?.intValue } ?? []
            let f = new.first?.o("fields")
            check(ok && new.count == 2 && ids == three && f?.s("series") == "Self-test Series" && f?.d("series_number") == 1
                  && new.last?.s("op") == "tags" && new.last?.strings("add") == ["Self-test tag"],
                  "three books changed at once, numbered in the table's order, a tag added to each", "\(ids) · \(new.map { $0.s("op") ?? "" })")
            await close()
        } else { check(false, "three rows chosen in the table", "\(cat.chosen.count)") }
        cat.chosen = []
        _ = await until(3) { table()?.selectedRowIndexes.isEmpty == true }
        check(table()?.selectedRowIndexes.isEmpty == true, "Clear lets go of the chosen rows")

        // tidying: the Tidy filter, Merge, Remove, Calibre's trash and Put Back, names turned around
        cat.setQ("duplicate:true")
        let tidied = await until(8) { cat.q == "duplicate:true" && cat.searchError == nil && cat.loaded && cat.books.count < cat.total }
        check(tidied && cat.books.allSatisfy { $0.b("duplicate") }, "Tidy: Possible duplicates is a search of its own", "\(cat.books.count) of \(cat.total)")
        cat.setQ("")
        _ = await until(8) { cat.q.isEmpty && cat.books.count == cat.total }
        table()?.selectRowIndexes([0, 1], byExtendingSelection: false)
        _ = await until(5) { cat.chosen.count == 2 }
        let two = cat.chosenBooks
        if two.count == 2 {
            m.sheet = .mergeBooks(cat.chosenCals)
            await pause(1.5)
            capture("51k-merge")
            await close()
            let keep = BookEdit.best(two)?.i("calibre_id") ?? -1
            n = await ops().count
            do { try await BookEdit.merge(keep: keep, ids: two.compactMap { $0.i("calibre_id") }) } catch { log("merge: \(error.localizedDescription)") }
            got = await ops()
            let mo = got.dropFirst(n).first
            let withCover = two.filter { $0.b("cover") }
            check(mo?.s("op") == "merge" && mo?.i("keep") == keep && mo?.list("ids").count == 2 && (withCover.isEmpty || withCover.contains { $0.i("calibre_id") == keep }),
                  "Merge keeps the copy with a cover and the most files, and the other goes into it", "keep \(keep)")
            n = await ops().count
            do { try await BookEdit.remove([two[1]]) } catch { log("remove: \(error.localizedDescription)") }
            got = await ops()
            check(got.dropFirst(n).first?.s("op") == "remove_books", "Remove sends a book to Calibre's trash", two[1].s("title") ?? "")
        } else { check(false, "two rows chosen for Merge", "\(cat.chosen.count)") }
        cat.chosen = []
        m.sheet = .calibreTrash
        await pause(2)
        capture("51l-calibre-trash")
        await close()
        let trashed = (try? await BookEdit.trash(private: false)) ?? []
        if let tid = trashed.first?.i("id") {
            n = await ops().count
            do { try await BookEdit.putBack(tid) } catch { log("put back: \(error.localizedDescription)") }
            got = await ops()
            let back = got.dropFirst(n).first
            check(back?.s("op") == "restore" && back?.list("trash_ids").compactMap({ ($0 as? NSNumber)?.intValue }) == [tid],
                  "Calibre's trash lists what was removed, and Put Back brings it back", trashed.first?.s("title") ?? "")
        } else { check(false, "Calibre's trash lists what was removed") }
        let fl = BookEdit(cat.books.prefix(2).compactMap { $0.i("calibre_id") })
        await fl.load()
        fl.flip = true
        let ff = fl.bulkFields()
        check(ff["authors_flip"] as? Bool == true && ff["authors"] == nil, "several books' “Last, First” names turned around")
    }

    /// Calibre, the rest (#42): tags, authors and series across the library, Find details for many,
    /// the details into the files. Only against the sandbox, whose Calibre is a stand-in.
    static func calibreMore(_ m: AppModel) async {
        let cat = Catalog.shared
        func ops() async -> [J] {
            guard let d = try? await API.shared.data("/api/sandbox/calibre"), let j = J(try? JSONSerialization.jsonObject(with: d)) else { return [] }
            return j.a("ops")
        }
        guard (try? await API.shared.data("/api/sandbox/calibre")) != nil else {
            log("SKIP  tags, authors and series, and Find details for many: this Daf isn't the sandbox with Calibre's stand-in")
            return
        }
        func table() -> NSTableView? {
            func find(_ v: NSView) -> NSTableView? { (v as? CatalogTableView) ?? v.subviews.lazy.compactMap(find).first }
            return window?.contentView.flatMap(find)
        }
        cat.resetAll()
        await go(m, .catalog)
        _ = await until(20) { cat.loaded && !cat.books.isEmpty }

        // Tags, authors and series: every name with its count; rename, combine, delete, each through Calibre
        CalibreNames.open = nil
        m.sheet = .calibreNames
        _ = await until(15) { CalibreNames.open?.loaded == true }
        await pause(1.2)
        capture("52a-names")
        if let nm = CalibreNames.open, nm.loaded {
            let keys = nm.fields.map(\.key)
            check(nm.items.count > 1 && ["tags", "authors", "series"].allSatisfy(keys.contains), "Tags, Authors and Series lists every tag with its count, and the other fields",
                  "\(nm.items.count) tags · \(nm.fields.map(\.label).joined(separator: ", "))")
            let a = nm.items[0].name, b = nm.items[1].name
            var n = await ops().count
            nm.editing = b
            await pause(1)
            capture("52b-names-rename")
            nm.editing = nil
            await nm.rename([b], to: b + " (self-test)")
            await nm.rename([a, b], to: a)
            await nm.delete([b])
            var got = Array(await ops().dropFirst(n))
            let r1 = got.first?.o("renames")?.raw as? [String: String], r2 = got.dropFirst().first?.o("renames")?.raw as? [String: String]
            check(got.map { $0.s("op") ?? "" } == ["rename_items", "rename_items", "remove_items"] && got.allSatisfy { $0.s("field") == "tags" }
                  && r1 == [b: b + " (self-test)"] && r2 == [b: a] && got.last?.strings("names") == [b],
                  "a tag renamed, two combined into the most used, and one deleted, each through Calibre", got.map { $0.s("op") ?? "" }.joined(separator: ", "))
            nm.q = String(a.prefix(3))
            check(!nm.shown.isEmpty && nm.shown.allSatisfy { $0.name.lowercased().contains(nm.q.lowercased()) }, "Find a Name narrows the list", "\(nm.shown.count) for “\(nm.q)”")
            nm.q = ""
            let q = nm.search(a)                // the tag's own search, made while the sheet is still on tags
            await nm.load("authors")
            await pause(1)
            capture("52c-names-authors")
            n = await ops().count
            let refused = await nm.delete([nm.items.first?.name ?? ""])
            got = Array(await ops().dropFirst(n))
            check(nm.field == "authors" && !nm.items.isEmpty && !refused && got.isEmpty, "authors are listed too, and an author is never deleted",
                  "\(nm.items.count) authors, \(nm.alike.count) look-alike groups")
            if let g = nm.alike.first {
                let to = nm.byUse(g)[0]
                n = await ops().count
                await nm.rename(g, to: to)
                got = Array(await ops().dropFirst(n))
                let r = got.first?.o("renames")?.raw as? [String: String]
                check(got.first?.s("op") == "rename_items" && r == Dictionary(uniqueKeysWithValues: g.filter { $0 != to }.map { ($0, to) }),
                      "Look Alike's Combine puts the group into the most used name", g.joined(separator: " · "))
            }
            m.sheet = nil
            cat.setQ(q)
            _ = await until(8) { cat.q == q && cat.loaded && cat.searchError == nil && cat.books.count < cat.total }
            check(cat.searchError == nil && !cat.books.isEmpty && cat.books.allSatisfy { $0.strings("tags").contains(a) }, "a name's count shows its books in All Books", "\(q): \(cat.books.count)")
            cat.setQ("")
            _ = await until(8) { cat.q.isEmpty && cat.books.count == cat.total }
        } else { check(false, "Tags, Authors and Series opens", CalibreNames.open?.failed ?? "") }
        m.sheet = nil
        await pause(0.8)

        // Find details for many: only what each book is missing; a line taken out stays as the book has it
        _ = await until(10) { (table()?.numberOfRows ?? 0) > 5 }
        table()?.selectRowIndexes(IndexSet(0..<6), byExtendingSelection: false)
        _ = await until(5) { cat.chosen.count == 6 }
        let six = cat.chosenCals
        BookFill.open = nil
        m.sheet = .fillBooks(six)
        _ = await until(10) { BookFill.open?.ids == six }
        await pause(1)
        capture("52d-fill-pick")
        if let f = BookFill.open, f.ids == six {
            await f.look()
            await pause(1)
            capture("52e-fill-results")
            check(f.step == .results && f.failed == nil && f.results.count == six.count && !f.some.isEmpty,
                  "Find Details for six books looks them all up (the sandbox's stand-in for Hardcover)", "\(f.some.count) with something, \(f.none.count) without" + (f.failed.map { " · " + $0 } ?? ""))
            // a book with more than one line: with its only line taken out, a book has nothing to send at all
            let more = f.results.firstIndex { $0.fill.keys.filter { $0 != "series_index" }.count > 1 }
            if let i = more ?? f.results.firstIndex(where: { !$0.fill.isEmpty }) {
                let r = f.results[i], k = r.fill["series"] != nil ? "series" : (r.lines.first ?? "cover")
                f.results[i].off.insert(k)
                let sent = f.chosen.first { ($0["id"] as? Int) == r.id }?["fill"] as? [String: Any]
                check(sent != nil && sent?[k] == nil && (k != "series" || sent?["series_index"] == nil), "a line taken out isn't sent", "\(r.title): \(k)")
                let n = await ops().count
                let want = f.chosen.count
                let wantCovers = f.chosen.filter { (($0["fill"] as? [String: Any])?["cover"]) != nil }.count
                let ok = await f.save()
                let got = Array(await ops().dropFirst(n))
                let sets = got.filter { $0.s("op") == "set" }, covers = got.filter { $0.s("op") == "cover" }
                let mine = sets.first { $0.list("ids").compactMap { ($0 as? NSNumber)?.intValue } == [r.id] }
                check(ok && sets.count == want && covers.count == wantCovers && (mine == nil || mine?.o("fields")?.raw[k] == nil),
                      "Save fills in the ticked books through Calibre, covers too", "\(sets.count) books, \(covers.count) covers")
            }
        } else { check(false, "Find Details for the chosen books opens") }
        m.sheet = nil
        cat.chosen = []
        await pause(0.8)

        // the details into the files: the ⋯ menu says how many are left, then offers it again
        do { try await cat.embedAll() } catch { log("embed: \(error.localizedDescription)") }
        let counting = cat.embedPending > 0
        let n0 = cat.embedPending
        let drained = await until(20) { cat.embedPending == 0 }
        let sent = await ops().last
        check(counting && drained && sent?.s("op") == "embed" && (sent?.i("count") ?? 0) >= cat.total,
              "Write Details into Every File asks for the whole library, and counts down while Calibre works", "\(n0) to go, then \(cat.embedPending)")
    }

    /// A book Calibre has only as a PDF: its pages in the PDF view, its place kept as the book's.
    static func pdfBook(_ m: AppModel) async {
        var pdfID: String?
        for b in ((try? await API.shared.json("/api/ebooks"))?.a("books") ?? []).prefix(400) {
            guard let id = b.s("id"), !b.b("private") else { continue }
            if (try? await API.shared.json("/api/ebooks/" + API.enc(id)))?.s("format") == "PDF" { pdfID = id; break }
        }
        guard let pdfID else { return log("SKIP  no book here is only a PDF") }
        m.openRoute = "#ebook/" + API.enc(pdfID)
        let opened = await until(45) { PDFModel.last?.id == pdfID && PDFModel.last?.book == true && (PDFModel.last?.document?.pageCount ?? 0) > 2 && PDFModel.last?.view != nil }
        guard opened, let pm = PDFModel.last, let v = pm.view, let d = pm.document else {
            return check(false, "a book that's only a PDF opens in the PDF view", pdfID + ": " + (PDFModel.last?.error ?? "nothing"))
        }
        await pause(1.5)
        if let w = v.window { capture("73-pdf-book", w) }
        if let p = d.page(at: 2) { v.go(to: p) }
        await pause(2)
        let kept = (try? await API.shared.json("/api/ebooks/" + API.enc(pdfID)))?.o("position")?.s("cfi")
        check(kept == "pdf:3", "a book that's only a PDF opens in the PDF view, and its page is kept as the book's place", "\(d.pageCount) pages, \(kept ?? "-")")
        closeOthers()
        await pause(0.5)
    }

    /// The native book reader, on a book with a highlight made in the page's reader when there is one.
    static func readBook(_ m: AppModel, fallback: Item) async {
        var bookID = fallback.id
        for candidate in ["cal:45"] + m.items.prefix(8).map(\.id) {
            if let d = try? await API.shared.json("/api/ebooks/" + API.enc(candidate)), ["EPUB", "KEPUB"].contains((d.s("format") ?? "").uppercased()), !d.b("private") {
                bookID = candidate
                if !d.a("highlights").isEmpty { break }
            }
        }
        let det = try? await API.shared.json("/api/ebooks/" + API.enc(bookID))
        m.openRoute = "#ebook/" + API.enc(bookID)
        let opened = await until(45) { BookModel.last?.id == bookID && BookModel.last?.text != nil && (BookModel.last?.pages?.pageCount ?? 0) > 0 }
        guard opened, let bm = BookModel.last, let pages = bm.pages, let epub = bm.epub, let t0 = bm.text else {
            let b = BookModel.last
            log("INFO  book: last \(b?.id ?? "none") epub \(b?.epub != nil) text \(b?.text != nil) pages \(b?.pages != nil) count \(b?.pages?.pageCount ?? -1) error \(b?.error ?? "-") | windows " +
                NSApp.windows.map { "'\($0.title)' \($0.isVisible) \(Int($0.frame.width))x\(Int($0.frame.height)) \(type(of: $0.contentView ?? NSView()))" }.joined(separator: ", "))
            if let w = NSApp.windows.first(where: { $0.isVisible && $0 != main && $0.title != "" }) { capture("29x-book-failed", w) }
            return check(false, "a book opens in the native reader, set as pages", "\(bookID): \(BookModel.last?.error ?? "nothing")")
        }
        await pause(1.5)
        let win = pages.window
        check(true, "a book opens in the native reader, set as pages",
              "\(det?.s("title") ?? bookID): \(epub.sections.count) chapters, \(epub.toc.flatMap(\.flat).count) in the contents, \(pages.pageCount) pages in this one, \(pages.perSpread) side by side")
        capture("29-book", win)

        // at the place Daf kept, read from the page's own CFI; and the same CFI written back
        if let pos = det?.o("position")?.s("cfi") {
            let parsed = CFI.parse(pos)
            let k = epub.section(ofCFI: parsed), at = t0.range(of: parsed)?.location ?? -1, vis = pages.visible
            check(k == bm.section && at >= vis.location && at <= NSMaxRange(vis), "it opens at the place Daf kept", "\(pos) → chapter \(k ?? -1), character \(at); showing \(vis.location)–\(NSMaxRange(vis))")
            let mine = t0.cfi(at).map { CFI.join(epub.sections[bm.section].cfi, $0) } ?? ""
            let theirs = CFI.wrap(CFI.string(parsed.collapse()))
            // one kept from the Kindle is a range on Calibre's page-break marks: that comes back as the same character
            let same = mine == theirs || (pos.contains(",") && at >= 0 && t0.range(of: CFI.parse(mine))?.location == at)
            check(same, "a place written here is the very CFI the page writes", "page \(theirs), here \(mine)")
        }

        // every highlight made in the page's reader lands on its own words
        func norm(_ s: String) -> String { s.split(whereSeparator: { $0.isWhitespace || $0 == "\u{2028}" }).joined(separator: " ") }
        for h in bm.highlights {
            guard let c = h.o("pos")?.s("cfi") else { continue }
            bm.go(cfi: c)
            let p = CFI.parse(c)
            let words = bm.text.flatMap { t in t.range(of: p).map { norm((t.string.string as NSString).substring(with: $0)) } } ?? ""
            check(words == norm(h.s("text") ?? ""), "a highlight made in the page lands on the same words here", "\(c): “\(words.prefix(60))”")
        }

        // places written as CFIs read back to the same characters
        if let t = bm.text {
            let sec = epub.sections[bm.section].cfi
            var same = 0, tried = 0, miss = ""
            for run in t.runs.enumerated().filter({ $0.offset % max(1, t.runs.count / 40) == 0 }).map(\.element) where run.raw.count > 2 {
                let i = run.start + run.raw.count / 2
                tried += 1
                if let c = t.cfi(i), let back = t.range(of: CFI.parse(CFI.join(sec, c)))?.location, back == i { same += 1 } else if miss.isEmpty { miss = "\(i): \(t.cfi(i) ?? "-")" }
            }
            check(tried >= 5 && same == tried, "places written as CFIs read back to the same characters", "\(same) of \(tried) \(miss)")
        }

        // pages turn, and Daf keeps the new place
        let f0 = pages.first, s0 = bm.section
        pages.turn(true)
        await pause(0.6)
        check(pages.first > f0 || bm.section > s0, "→ turns the page", "page \(f0 + 1) → \(pages.first + 1), chapter \(s0) → \(bm.section)")
        await pause(2)                     // the place saved on its own after a turn, then by hand
        await bm.savePosition()
        var kept = "", keptAt = -1
        for _ in 0..<6 {
            kept = (try? await API.shared.json("/api/ebooks/" + API.enc(bookID)))?.o("position")?.s("cfi") ?? ""
            keptAt = bm.text?.range(of: CFI.parse(kept))?.location ?? -1
            if keptAt >= pages.visible.location { break }
            await pause(0.5)
        }
        check(epub.section(ofCFI: CFI.parse(kept)) == bm.section && keptAt >= pages.visible.location && keptAt <= NSMaxRange(pages.visible),
              "and Daf keeps the new place", kept)

        // a highlight made here, kept by Daf, then taken away
        if let t = bm.text, let run = t.runs.first(where: { $0.start >= pages.visible.location && $0.start + $0.raw.count <= NSMaxRange(pages.visible) && $0.raw.count > 40 }) {
            let sel = NSRange(location: run.start + 3, length: 30)
            let before = bm.highlights.count
            await bm.highlight(sel)
            let hid = bm.highlights.last?.s("id") ?? ""
            let back = (try? await API.shared.json("/api/ebooks/" + API.enc(bookID)))?.a("highlights").first { $0.s("id") == hid }
            let painted = pages.storage.attribute(.dafHighlight, at: sel.location + 5, effectiveRange: nil) as? String
            check(bm.highlights.count == before + 1 && back != nil && painted == hid, "H highlights the selection, and Daf keeps it as a CFI", back?.o("pos")?.s("cfi") ?? m.error ?? "")
            capture("30-book-highlight", win)
            await bm.remove(highlight: hid)
            check(bm.highlights.count == before, "and Remove Highlight takes it away")
        } else { check(false, "H highlights the selection", "no text on this page to select") }

        // a bookmark on and off
        await bm.toggleBookmark()
        let on = bm.marked
        await bm.toggleBookmark()
        check(on && !bm.marked, "B bookmarks the page, and takes the bookmark off again")

        // the Kindle's highlights, found in this edition by their words, and drawn like Daf's own
        if !bm.kindle.isEmpty {
            var found = 0, tried = 0
            for h in bm.kindle.prefix(60) {
                guard let k = BookModel.kindleSection(h) else { continue }
                tried += 1
                if bm.kindleRanges(k).contains(where: { $0.id == h.s("id") }) { found += 1 }
            }
            check(tried > 0 && Double(found) >= Double(tried) * 0.8, "the Kindle's highlights are found in this edition by their words", "\(found) of \(tried)")
            if let h = bm.kindle.first(where: { h in BookModel.kindleSection(h).map { k in bm.kindleRanges(k).contains { $0.id == h.s("id") } } ?? false }) {
                await bm.go(kindle: h)
                await pause(0.6)
                let r = bm.kindleRanges(bm.section).first { $0.id == h.s("id") }?.range
                let painted = r.flatMap { pages.storage.attribute(.dafHighlight, at: $0.location + 1, effectiveRange: nil) as? String }
                check(painted == h.s("id") && r.map { NSLocationInRange($0.location, pages.visible) } == true, "and one is drawn on its page", String((h.s("text") ?? "").prefix(50)))
                capture("33-book-kindle", win)
            }
        } else { log("SKIP  no Kindle highlights in this book") }

        // searching the book
        await bm.search("the")
        check(!bm.results.isEmpty, "Search finds the words all through the book", "\(bm.results.count) places")
        if let hit = bm.results.dropFirst(min(5, bm.results.count - 1)).first {
            bm.go(hit)
            await pause(0.6)
            check(bm.section == hit.section && NSLocationInRange(hit.range.location, pages.visible), "and a place found opens at its page", "chapter \(hit.section)")
        }
        bm.sidebar = "search"
        bm.showContents = true
        await pause(1)
        capture("34-book-search", win)

        // Ask (the sandbox's stand-in answers; the model is never asked)
        await bm.ask("What is this chapter about?")
        check((bm.asks.last?.s("a") ?? "").contains("stand-in"), "Ask answers a question about the book", String((bm.asks.last?.s("a") ?? bm.error ?? "").prefix(50)))
        await pause(0.8)
        capture("35-book-ask", win)
        bm.showContents = false

        // read aloud, silently: a paragraph at a time, marked, then the next
        let sp = Speaker.shared
        sp.volume = 0
        let before = sp.started
        sp.start(bm)
        let spoke = await until(90) { sp.started > before }
        let at = sp.paragraphs.indices.contains(sp.index) ? sp.paragraphs[sp.index] : -1
        let ends = (pages.storage.string as NSString).range(of: "\n", range: NSRange(location: max(0, at), length: max(0, pages.storage.length - max(0, at)))).location
        let markedSome = at >= 0 && stride(from: at, to: ends == NSNotFound ? pages.storage.length : ends, by: 2).contains { pages.speaking(at: $0) }
        let anywhere = stride(from: 0, to: pages.storage.length, by: 7).filter { pages.speaking(at: $0) }.count
        let para = at >= 0 && ends != NSNotFound ? (pages.storage.string as NSString).substring(with: NSRange(location: at, length: ends - at)) : ""
        let hl = at >= 0 ? (pages.storage.attribute(.dafHighlight, at: at, effectiveRange: nil) as? String ?? "none") : "-"
        log("INFO  listen: “\(para.prefix(40))” highlight \(hl) last marked \(String(describing: pages.lastMarked)) spoke \(spoke) from \(before)")
        log("INFO  listen: key \(sp.key ?? "-") section \(bm.section) listening \(bm.listenSection) at \(at) ends \(ends) visible \(pages.visible) marked anywhere \(anywhere) playing \(sp.playing) waiting \(sp.waiting) started \(sp.started)")
        check(spoke && sp.key == bm.listenKey && markedSome, "Listen reads the book aloud, the paragraph marked", "paragraph \(sp.index + 1) of \(sp.paragraphs.count) in this chapter")
        await pause(0.5)
        capture("36-book-listen", win)
        sp.skip(1)
        let onward = await until(60) { sp.started > before + 1 }
        check(onward, "and goes on to the next paragraph", "\(sp.index + 1)")
        sp.stop()

        // Sound (Sound.swift): turned on, Daf is asked for the scene on this page; off, it stops
        let bed = SoundBed.shared
        bed.toggleBook()
        let answered = await until(90) { (bed.answer?.s("state") ?? "reading") != "reading" }      // it asks again every 20 s if Daf is busy
        capture("36b-book-sound", win)
        check(bed.mode == .book && answered, "Sound asks Daf for the scene on the page", "\(bed.answer?.s("state") ?? "-"): \(bed.answer?.s("scene") ?? bed.answer?.s("why") ?? "")")
        bed.toggleBook()
        check(bed.mode == nil && !UserDefaults.standard.bool(forKey: "soundOn"), "and Turn Off Sound stops it")
        if onScreen, let first = (try? await API.shared.json("/api/sound/sounds"))?.a("sounds").first?.s("id") {
            bed.testMix([first: 0.3])
            let sounding = await until(60) { bed.sounding == 1 }
            await pause(1)
            bed.testMix([:])
            let quiet = await until(8) { bed.sounding == 0 && bed.fading == 0 }
            check(sounding && quiet, "a sound loops in, fading, and fades out", first)
        } else if !onScreen { log("SKIP  a sound playing: this Mac account isn't the one on the screen") }

        // bigger type: the same place
        let at0 = pages.visible.location
        var look = bm.look
        let size0 = look.size
        look.size += 4
        bm.restyle(look)
        await pause(0.8)
        check(at0 >= pages.visible.location && at0 <= NSMaxRange(pages.visible), "bigger type keeps the place", "\(pages.pageCount) pages now")
        look.size = size0
        bm.restyle(look)

        // the reading time
        let m0 = (try? await API.shared.json("/api/today"))?.d("counted") ?? 0
        bm.beat()
        await pause(2)
        let m1 = (try? await API.shared.json("/api/today"))?.d("counted") ?? 0
        check(m1 > m0, "15 seconds with the book count toward today's minutes", "\(m0) → \(m1)")

        bm.sidebar = "contents"
        bm.showContents = true
        await pause(1)
        capture("31-book-contents", win)

        // the book's own tools: the time left, a percent, the line width, a look just for this book, Forget My Place
        check(bm.footer.contains("left in the book"), "the footer has the time left in the chapter and the book", bm.footer)
        bm.go(fraction: 0.5)
        await pause(0.8)
        check(abs(bm.fraction - 0.5) < 0.06, "Go to a Percent goes there", String(format: "%.2f", bm.fraction))
        bm.sidebar = "info"
        await pause(0.8)
        capture("48-book-info", win)
        bm.showContents = false
        await pause(0.6)
        let pagesWide = pages.pageCount
        var narrow = bm.look
        let width0 = narrow.width
        narrow.width = "narrow"
        bm.ownLook = true
        bm.restyle(narrow)
        await pause(0.8)
        let own = UserDefaults.standard.dictionary(forKey: "book.look." + bookID) != nil
        check(own && pages.pageCount != pagesWide, "a narrower line, kept just for this book", "\(pagesWide) → \(pages.pageCount) pages")
        narrow.width = width0
        bm.ownLook = false
        UserDefaults.standard.removeObject(forKey: "book.look." + bookID)
        bm.restyle(narrow)
        await pause(0.6)
        // the Scroll layout: the chapter as one column, Space a window's worth on
        var scroll = bm.look
        scroll.flow = "scrolled"
        bm.restyle(scroll)
        await pause(1)
        let scrollFrom = pages.visible.location
        pages.turn(true)
        await pause(0.8)
        let scrollTo = pages.visible.location
        capture("67-book-scroll", win)
        check(pages.scrolls && pages.pageCount == 1 && pages.visible.length > 0 && scrollTo > scrollFrom, "the Scroll layout reads the chapter as one column", "\(scrollFrom) → \(scrollTo)")
        scroll.flow = "paginated"
        bm.restyle(scroll)
        await pause(0.6)
        let saves0 = bm.saves
        await bm.forgetPlace()
        let left = (try? await API.shared.json("/api/ebooks/" + API.enc(bookID)))?.o("position")
        check(left == nil, "Forget My Place in Daf forgets it",
              left.map { "kept \(Int(Date().timeIntervalSince1970 - ($0.d("updated") ?? 0))) s ago, saves \(saves0) → \(bm.saves), offline \(Connection.shared.offline), outbox \(Outbox.shared.ops.count), \(bm.error ?? "")" } ?? "")
        Speaker.shared.sleep(after: 15)
        let sleeping = Speaker.shared.sleepAt != nil
        Speaker.shared.sleep(after: nil)
        check(sleeping, "the player's sleep timer sets and clears")
        closeOthers()
        await pause(0.5)

        // opened at a highlight (the page's #ebook/<id>/hl:<id>)
        if let h = bm.highlights.first, let hid = h.s("id") {
            m.openRoute = "#ebook/" + API.enc(bookID) + "/hl:" + API.enc(hid)
            let there = await until(30) { BookModel.last !== bm && BookModel.last?.id == bookID && BookModel.last?.text != nil }
            await pause(1)
            let b2 = BookModel.last
            let r = b2.flatMap { b in h.o("pos")?.s("cfi").flatMap { b.text?.range(of: CFI.parse($0)) } }
            check(there && r.map { r in b2?.pages.map { NSLocationInRange(r.location, $0.visible) } ?? false } == true, "a book opens at a highlight, as the page's addresses do")
            closeOthers()
            await pause(0.5)
        }
    }

    /// Recovery: its readings open at their words in the Big Book.
    static func recovery(_ m: AppModel) async {
        await go(m, .recovery)
        await pause(2)
        capture("45-recovery")
        guard let r = try? await API.shared.json("/api/recovery"), let bid = r.o("book")?.s("id"), let reading = r.a("readings").first, let find = reading.s("find") else {
            return check(false, "Recovery has its readings and the Big Book")
        }
        check(!r.a("first").isEmpty && !r.a("prayers").isEmpty, "Recovery has the readings, the chapters and the prayers", "\(r.a("readings").count) readings, \(r.a("first").count) chapters")
        m.openRoute = "#ebook/" + API.enc(bid) + "/q:" + API.enc(find)
        let opened = await until(40) { BookModel.last?.id == bid && BookModel.last?.text != nil }
        await pause(1.5)
        let words = BookModel.normal(find).text.lowercased.prefix(30)
        let shown = BookModel.last.flatMap { b in b.pages.map { p in BookModel.normal((p.storage.string as NSString).substring(with: p.visible)).text.lowercased } } ?? ""
        check(opened && shown.contains(words), "a reading opens at its words in the Big Book", String(reading.s("title") ?? ""))
        if let w = BookModel.last?.pages?.window { capture("46-recovery-reading", w) }
        closeOthers()
        await pause(0.5)
    }

    /// The sidebar's own pictures. A picture of the window leaves the sidebar's rows out (the sidebar is glass,
    /// and its rows aren't drawn into a bitmap of the window), so they're taken two other ways: `-rows` is the
    /// window's own list drawn alone (its true rows and layout, in black on nothing), and `-look` is the same
    /// Sidebar in a window of its own that never comes to the front (its colours, as a window behind others has them).
    private static var sideWindow: NSWindow?
    static func captureSidebar(_ name: String, _ m: AppModel) async {
        guard let w = main, let side = Focus.split(w)?.splitViewItems.first, !side.isCollapsed else { return }
        let view = side.viewController.view
        func table(_ v: NSView) -> NSTableView? { (v as? NSTableView) ?? v.subviews.lazy.compactMap(table).first }
        func shot(_ v: NSView, _ file: String) {
            guard let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds) else { return }
            v.cacheDisplay(in: v.bounds, to: rep)
            try? rep.representation(using: .png, properties: [:])?.write(to: out.appendingPathComponent(file + ".png"))
        }
        if let t = table(view) { shot(t, name + "-rows") }
        let off = sideWindow ?? NSWindow(contentRect: NSRect(origin: .zero, size: view.frame.size), styleMask: [.borderless], backing: .buffered, defer: false)
        if sideWindow == nil {
            off.isReleasedWhenClosed = false
            // on the window's own colour: the mini sidebar draws no background of its own (the glass is behind it)
            off.contentView = NSHostingView(rootView: Sidebar().environment(m).background(Color(nsColor: .windowBackgroundColor)))
            sideWindow = off
        }
        off.setContentSize(view.frame.size)
        off.contentView?.layoutSubtreeIfNeeded()
        await pause(1.2)
        if let host = off.contentView { shot(host, name + "-look") }
    }

    /// A view drawn alone in a window of its own that never comes to the front: a popover's insides, say.
    static func captureView<V: View>(_ v: V, _ m: AppModel, width: CGFloat, height: CGFloat, _ name: String) async {
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: width, height: height), styleMask: [.borderless], backing: .buffered, defer: false)
        w.isReleasedWhenClosed = false
        let host = NSHostingView(rootView: v.environment(m).frame(width: width, height: height, alignment: .top).background(Color(nsColor: .windowBackgroundColor)))
        w.contentView = host
        host.layoutSubtreeIfNeeded()
        await pause(1.2)
        guard let rep = host.bitmapImageRepForCachingDisplay(in: host.bounds) else { return }
        host.cacheDisplay(in: host.bounds, to: rep)
        try? rep.representation(using: .png, properties: [:])?.write(to: out.appendingPathComponent(name + ".png"))
    }

    /// A lecture (lectures.py) and a video's View (Video.swift), on the sandbox's made-up course
    /// (sandbox_lectures.py: two 45-second test pictures with a tone and subtitles). The video is muted.
    static func lectures(_ m: AppModel) async {
        let id = "lec:393920f5a3e7bf3f"        // Made Up University/Dr. Example/A Test Course/01 A First Lecture.mp4
        guard let ld = try? await API.shared.json("/api/docs/" + API.enc(id)), ld.b("lecture") else {
            return log("SKIP  a lecture: this Daf has no made-up course (sandbox_lectures.py)")
        }
        let vv = VideoView.shared
        let was = (vv.mode, vv.caps, vv.dim, vv.rate)
        vv.mode = .side; vv.caps = true; vv.dim = false; vv.rate = 1
        defer { (vv.mode, vv.caps, vv.dim, vv.rate) = was }
        await go(m, .library("inbox"))
        if !m.items.contains(where: { $0.id == id }) { m.items.insert(Item(ld), at: 0) }
        m.selection = id
        let ready = await until(20) { m.reader?.id == id && m.reader?.video?.kind == .lecture && m.reader?.video?.frame != nil && (m.reader?.cues.count ?? 0) >= 1 }
        guard ready, let r = m.reader, let v = r.video else { return check(false, "a lecture opens natively", m.reader?.error ?? "not ready") }
        v.av?.isMuted = true
        v.av?.play()
        let played = await until(15) { v.playing && v.time > 4 }
        let captioned = await until(4) { !(v.frame?.cap.text.isEmpty ?? true) }
        await pause(0.5)
        capture("90-lecture")
        check(played && (v.aspect ?? 0) > 1.5 && captioned, "a lecture plays natively, wide, with the line being said over the picture (View › Captions)",
              String(format: "at %.1f s, %.2f wide to tall: “%@”", v.time, v.aspect ?? 0, v.frame?.cap.text ?? ""))
        vv.rate = 1.5
        let faster = await until(3) { abs((v.av?.rate ?? 0) - 1.5) < 0.01 }
        vv.rate = 1
        check(faster, "View › Speed plays it at 1.5×", "\(v.av?.rate ?? 0)")
        // the window as wide as the Mac's screen: at 1280 the pane beside the list is narrower than Side by
        // side's video already, so Theater has nothing to grow into
        if let w = window, let scr = w.screen?.visibleFrame {
            w.setFrame(NSRect(x: scr.minX, y: w.frame.minY, width: min(1900, scr.width), height: w.frame.height), display: true)
        }
        await pause(1.2)
        let side = v.frame?.bounds.width ?? 0
        vv.mode = .theater
        await pause(1.2)
        let big = v.frame?.bounds.width ?? 0
        capture("91-lecture-theater")
        vv.mode = .audio
        await pause(1.2)
        let bar = (v.frame?.bounds.height ?? 99) <= 2 && v.playing
        capture("92-lecture-audio")
        vv.mode = .side
        window?.setContentSize(NSSize(width: 1280, height: 820))
        await pause(0.8)
        check(big > side + 40 && bar, "View › Theater makes it bigger, and Audio leaves only the bar, still playing", "\(Int(side)) → \(Int(big)) wide")
        vv.dim = true
        await pause(1.2)
        let dark = window.map { Theme.isDark($0.effectiveAppearance) } ?? false
        capture("93-lecture-dim")
        vv.dim = false
        check(dark, "View › Dim the Room makes the window dark around the video")
        v.fullScreen()
        await pause(2)
        let full = v.fullScreenNow
        v.fullScreen()
        await pause(1.5)
        check(full && !v.fullScreenNow && v.frame?.window === window, "View › Full Screen takes the frame over the screen, and gives it back")
        v.av?.pause()
        await pause(1.5)
        let at = try? await API.shared.json("/api/docs/" + API.enc(id))
        check((at?.d("video_at") ?? 0) >= 3 && (at?.d("progress") ?? 0) > 0, "a lecture keeps where it was stopped, and how far it has played",
              "at \(at?.d("video_at") ?? -1) s, \(at?.d("progress") ?? -1)%")
        m.selection = nil
    }

    /// The Notebook (Notebook.swift): beside an article in the main window, a typed note kept (under the article's
    /// last highlight, if it has one) and T going to Info; the same panel in an article's window of its own, as the
    /// Edition, Today and ⌘K open one, with Notebook on its bar; and beside a lecture, a note carrying the time, the
    /// time taking it back there. The self-test's notes go after.
    static func notebook(_ m: AppModel) async {
        let d = UserDefaults.standard, tabWas = d.string(forKey: "panelTab")
        d.set("notebook", forKey: "panelTab")
        defer { if let tabWas { d.set(tabWas, forKey: "panelTab") } else { d.removeObject(forKey: "panelTab") } }
        func panel(_ w: NSWindow?) -> Bool { (w?.contentView?.superview ?? w?.contentView).map { segmented($0, "Notebook") } ?? false }
        var other: NSWindow? { NSApp.windows.first { $0.isVisible && $0 != main && $0.level == .normal } }

        await go(m, .kind("article"))
        guard let a = m.items.first(where: { !$0.isBook && !($0.j.s("url") ?? "").contains("example.com") && ($0.j.i("words") ?? 1000) > 200 }) else {
            return log("SKIP  the Notebook: no article to write beside")
        }
        m.selection = a.id
        let open = await until(15) { m.reader?.id == a.id && (m.reader?.storage.length ?? 0) > 200 }
        guard open, let r = m.reader else { return check(false, "the Notebook: the article opens", m.reader?.error ?? "") }
        let nb = NotebookModel(item: "doc:" + a.id)
        await nb.load()
        let before = nb.blocks.count, gs = nb.groups(r.highlights), g = NotebookModel.target(nil, in: gs)
        await nb.type("A note from the self-test", under: g, in: gs, at: nil)
        let back = NotebookModel(item: nb.item)
        await back.load()
        let mine = back.blocks.first { $0.s("text") == "A note from the self-test" }
        check(mine != nil && back.blocks.count == before + 1 && (mine?.s("hl") ?? "") == g.id,
              "the Notebook keeps a typed note, under the article's last highlight when it has one", "\(before) → \(back.blocks.count) blocks, under “\(g.id)”")
        m.showInspector = true
        let shown = await until(6) { panel(window) }
        await pause(1.5)
        capture("96-notebook")
        m.focusTags += 1
        let info = await until(3) { d.string(forKey: "panelTab") == "info" }
        await pause(0.8)
        capture("96b-notebook-info")
        m.showInspector = false
        d.set("notebook", forKey: "panelTab")
        check(shown && info, "the panel beside an article opens on the Notebook, and T goes to Info's tags", "panel \(shown), info \(info)")

        // an article in a window of its own, as the Edition opens one
        m.selection = nil
        m.openRoute = "#read/" + API.enc(a.id)
        let routed = await until(20) { ReaderModel.routed?.id == a.id && ReaderModel.routed?.doc != nil && other != nil }
        await pause(0.8)
        let button = other?.toolbar?.items.contains { $0.label == "Notebook" || ($0.toolTip ?? "").hasPrefix("Notebook") } ?? false
        ReaderModel.routed?.showPanel()
        let rshown = await until(6) { panel(other) }
        await pause(1.5)
        if let w = other { capture("97-notebook-window", w) }
        check(routed && button && rshown, "an article in a window of its own (the Edition's, Today's, ⌘K's) has Notebook on its bar, and the panel beside it",
              "opened \(routed), button \(button), panel \(rshown)")
        closeOthers()
        if let id = mine?.s("id") { await back.remove(id) }

        // beside a lecture: a note carrying the time
        let lid = "lec:393920f5a3e7bf3f"
        guard (try? await API.shared.json("/api/docs/" + API.enc(lid)))?.b("lecture") == true else {
            return log("SKIP  the Notebook beside a lecture: this Daf has no made-up course (sandbox_lectures.py)")
        }
        await pause(0.5)
        m.openRoute = "#read/" + API.enc(lid)
        let ready = await until(20) { ReaderModel.routed?.id == lid && ReaderModel.routed?.video?.frame != nil && other != nil }
        guard ready, let lr = ReaderModel.routed, let v = lr.video else { closeOthers(); return check(false, "the Notebook beside a lecture: the lecture opens") }
        v.av?.isMuted = true
        v.av?.play()
        _ = await until(10) { v.time > 5 }
        v.av?.pause()
        let ln = NotebookModel(item: "doc:" + lid)
        await ln.load()
        let lg = ln.groups(lr.highlights)
        await ln.type("A moment from the self-test", under: NotebookModel.target(nil, in: lg), in: lg, at: v.time)
        let lb = NotebookModel(item: ln.item)
        await lb.load()
        let note = lb.blocks.first { $0.s("text") == "A moment from the self-test" }, t = note?.d("t") ?? -1
        lr.showPanel()
        let lshown = await until(6) { panel(other) }
        await pause(1.5)
        if let w = other { capture("98-notebook-lecture", w) }
        v.seek(1, play: false)
        let went = await until(4) { abs(v.time - 1) < 1 }
        check(t > 4 && lshown && went, "beside a lecture, a typed note carries the time, and the time takes it back there", String(format: "at %.1f s, panel %@, back %@", t, "\(lshown)", "\(went)"))
        closeOthers()
        if let id = note?.s("id") { await lb.remove(id) }
    }

    /// A segmented control with this segment, in a view or under it (the side panel's Notebook | Info).
    static func segmented(_ v: NSView, _ label: String) -> Bool {
        if let s = v as? NSSegmentedControl, (0..<s.segmentCount).contains(where: { s.label(forSegment: $0) == label }) { return true }
        return v.subviews.contains { segmented($0, label) }
    }

    /// Learn and a course (Learn.swift, Classroom.swift) on the sandbox's made-up course (sandbox_lectures.py, with an
    /// invented reading list): New Course › Add, the course's band and its classroom's tabs, Pace and Today's row,
    /// and a moment's link opening the lecture there. The sandbox has no model, so nothing is made.
    static func learn(_ m: AppModel) async {
        let folder = "Made Up University/Dr. Example/A Test Course"
        guard let f = (try? await API.shared.json("/api/courses"))?.a("folders").first(where: { $0.s("folder") == folder }) else {
            return log("SKIP  Learn's courses: this Daf has no made-up course (sandbox_lectures.py)")
        }
        // a run before this one left it a course: taken out, so Add is tried for real
        if let old = f.s("area") { _ = try? await API.shared.send("DELETE", "/api/areas/" + API.enc(old), nil) }
        await go(m, .courses)
        await pause(1.5)
        capture("94-courses")
        await captureView(NewCourseSheet { _ in }, m, width: 520, height: 480, "94b-new-course")
        let r = try? await Learn.addCourse(folder)
        guard let id = r?.s("area") else { return check(false, "New Course › Add makes the folder a course", "no area") }
        check(m.hasCourses && r?.i("lectures") == 2, "New Course › Add makes the folder a course, with its two lectures", id)
        m.place = .area(id)
        let opened = await until(15) { ClassRoom.shown?.id == id && ClassRoom.shown?.sum != nil }
        guard opened, let room = ClassRoom.shown else { return check(false, "a course opens as a classroom") }
        await pause(1)
        capture("95-course-syllabus")
        let k = room.course
        check(k.i("total") == 2 && room.lectures.first?.s("go")?.hasPrefix("read/") == true && room.readings.count == 3
              && room.readings(for: 1).count == 1 && room.readings(for: 2).count == 1,
              "a course opens as a classroom: its band, the lectures in order, and each lecture's reading under it",
              "\(k.i("watched") ?? -1) of \(k.i("total") ?? -1), \(room.readings.count) readings")
        // Notes: the lecture has a transcript (its subtitles), so Make Study Notes is there
        room.lec = 1
        room.tab = .notes
        let notes = await until(10) { room.works["L1:notes"] != nil }
        await pause(0.8)
        capture("96-course-notes")
        check(notes && room.works["L1:notes"]?.b("transcript") == true, "Notes has a lecture's transcript to make study notes from")
        room.hw = "L1:homework"
        room.tab = .homework
        _ = await until(10) { room.works["L1:homework"] != nil }
        await pause(0.8)
        capture("97-course-homework")
        room.tab = .readings
        await pause(2)
        capture("98-course-readings")
        room.tab = .ask
        await pause(1)
        capture("99-course-ask")
        room.tab = .overview
        // Pace: every day, one a day → today's lecture on Today
        var saved = true
        do { try await Learn.savePace(id, ["days": [0, 1, 2, 3, 4, 5, 6], "per": 1, "finish": NSNull()]) } catch { saved = false }
        let paced = (try? await API.shared.json("/api/areas/" + API.enc(id)))?.o("course")?.o("pace")
        let today = try? await API.shared.json("/api/today")
        let row = today?.a("courses").first { $0.s("area") == id }
        check(saved && paced?.list("days").count == 7 && row != nil, "Pace saves, and Today has the course's lecture for today",
              row.map { CourseTodayRows.words($0) } ?? "no row")
        await go(m, .today)
        await pause(1.5)
        capture("99b-course-today")
        // a moment's link: the lecture opens in a window of its own, at that moment
        let lec = room.lectures.first
        Learn.open(go: (lec?.s("go") ?? "") + "/t:12", m)
        let there = await until(20) { ReaderModel.routed?.video?.kind == .lecture && abs((ReaderModel.routed?.video?.time ?? 0) - 12) < 2 }
        check(there, "a moment's link opens the lecture at that moment", String(format: "at %.1f s", ReaderModel.routed?.video?.time ?? -1))
        ReaderModel.routed?.video?.stop()
        closeOthers()
        _ = try? await Learn.savePace(id, ["clear": true])
        _ = try? await API.shared.send("DELETE", "/api/areas/" + API.enc(id), nil)
        await m.learnCheck()
    }

    /// What the web got late in November, on the Mac: Bold Word Starts (Looks.swift Bionic), ⋯ › Imports in All Books
    /// (ImportsSheet) and Sefaria's library (Sefaria.swift). Sefaria's own site answers the library's questions.
    /// The new look (Look.swift): a book's own colour on Today, Books, its page and Highlights, the lines
    /// where I left off, the week and the years on Stats, and each Room's materials on the page and the
    /// sidebar. The theme is put back as it was.
    static func look(_ m: AppModel) async {
        // the colour from a picture: a blue cover gives two blues, the darker first
        let blue: [String]? = {
            let w = 12, h = 18
            guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
            ctx.setFillColor(CGColor(srgbRed: 0.13, green: 0.31, blue: 0.75, alpha: 1)); ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
            return ctx.makeImage().flatMap { CoverTint.shades($0) }
        }()
        let b1 = blue.map { Theme.rgb($0[0]) }, b2 = blue.map { Theme.rgb($0[1]) }
        check((b1?.blueComponent ?? 0) > (b1?.redComponent ?? 1) && (b2?.brightnessComponent ?? 0) > (b1?.brightnessComponent ?? 1),
              "a cover's colour is its strongest hue at two depths", blue?.joined(separator: " ") ?? "none")
        // a room's material is the page's noise: wood grain made here, not blank, and the same each time
        let g1 = Texture.grainH.make(), g2 = Texture.grainH.make()
        let d1 = g1?.tiffRepresentation, d2 = g2?.tiffRepresentation
        var lit = 0
        if let cg = g1?.cgImage(forProposedRect: nil, context: nil, hints: nil), let data = cg.dataProvider?.data as Data? {
            for i in stride(from: 3, to: data.count, by: 4 * 97) where data[i] > 8 { lit += 1 }
        }
        check(g1 != nil && d1 == d2 && lit > 20, "a room's wood grain is made on the Mac from the page's noise", "\(lit) of \((d1?.count ?? 0) / (4 * 97)) samples show grain")
        // Today: the panel for the book read last, in its colour, with the lines where I left off
        await go(m, .today)
        let ready = await until(15) { m.today != nil }
        let hero = m.today.flatMap { TodayHero.book($0) }
        var ex = ""
        if let id = hero?.s("id") {
            ex = (try? await API.shared.json("/api/books/" + API.enc(id) + "/excerpt"))?.s("text") ?? ""
            var tint: (Color, Color)?
            if hero?.b("has_cover") == true { tint = await CoverTint.book(id) }
            await pause(2.5)
            capture("90-today")
            check(ready && (hero?.b("has_cover") != true || tint != nil), "Today opens on the book read last, in its cover's colour",
                  (hero?.b("has_cover") == true ? (UserDefaults.standard.stringArray(forKey: "tint." + id)?.joined(separator: " ") ?? "no colour") : "no cover") + "; \(ex.count) characters where I left off")
        } else {
            await pause(2)
            capture("90-today")
            log("INFO  Today: no book on the nightstand, so the panel has the day")
        }
        // Stats: the week and the years, moved from Today
        await go(m, .stats)
        await pause(3)
        capture("90a-stats-years")
        // Books: Reading Now; a book's page in its colour
        await go(m, .books)
        let stand = await until(15) { m.bookSections.first?.0 == "Nightstand" }
        await pause(2)
        capture("90b-books")
        check(!stand || m.bookSections.first?.1.first != nil, "Books has the nightstand's first book as Reading Now", m.bookSections.first.map { $0.0 + ": " + PaperPages.short($0.1.first?.title) } ?? "no sections")
        if let id = m.bookSections.first?.1.first?.id ?? hero?.s("id") {
            m.showBook(id)
            await pause(3)
            capture("90c-book-page")
        }
        await go(m, .highlights)
        await pause(2.5)
        capture("90d-highlights")
        // the Rooms, by day, and the Rustic library by night too; then the theme as it was
        let th = Theme.shared, was = (th.mode, th.light, th.dark)
        for room in ["wood", "rustic", "gothic", "cyber"] {
            th.choose(mode: "light", light: room)
            await go(m, .today)
            let made = await until(20) {
                switch room {
                case "wood": return Materials.shared.image(.grainH) != nil
                case "rustic": return Materials.shared.image(.leather) != nil && Materials.shared.image(.mottle) != nil
                case "gothic": return Materials.shared.image(.stone) != nil && Materials.shared.image(.ashlar) != nil
                default: return true
                }
            }
            await pause(2)
            capture("91-room-" + room)
            await captureSidebar("91-room-" + room + "-side", m)
            check(made && th.palette(dark: false).room == room, "the " + room + " room: its wall behind the cards and its frame as the sidebar")
        }
        th.choose(mode: "dark", dark: "rustic")
        await pause(2.5)
        capture("91-room-rustic-dark")
        th.choose(mode: was.0, light: was.1, dark: was.2)
        await pause(1)

        // 1d: Preferences one page at a time, the pages down the left with a search, Devices & extension its own
        let found = PrefPage.allCases.filter { $0.matches("token") }
        check(found == [.devices, .phone] && PrefPage.allCases.filter { $0.matches("zzz") }.isEmpty && PrefPage(asked: "connections") == .phone,
              "Preferences' search finds a page by what's on it", found.map(\.rawValue).joined(separator: ", "))
        UserDefaults.standard.set("devices", forKey: "prefsTab")
        let before = Set(NSApp.windows.filter(\.isVisible).map(ObjectIdentifier.init))
        m.showSettings = true
        _ = await until(6) { NSApp.windows.contains { $0.isVisible && !before.contains(ObjectIdentifier($0)) } }
        await pause(2.5)
        if let w = NSApp.windows.first(where: { $0.isVisible && !before.contains(ObjectIdentifier($0)) }) {
            func table(_ v: NSView) -> NSTableView? { (v as? NSTableView) ?? v.subviews.lazy.compactMap(table).first }
            let rows = w.contentView.flatMap(table)?.numberOfRows ?? 0
            capture("92-prefs-devices", w)
            check(rows >= PrefPage.allCases.count && w.title == "Devices & extension", "Preferences: every page down the left, Devices & extension open by itself (see 92)", "\(rows) rows, '\(w.title)'")
            UserDefaults.standard.set("keyboard", forKey: "prefsTab")
            await pause(1.5)
            capture("92b-prefs-keyboard", w)
            check(w.title == "Keyboard", "another page opens in its place (see 92b)", w.title)
            UserDefaults.standard.set("appearance", forKey: "prefsTab")
            await pause(1.5)
            capture("92c-prefs-appearance", w)
            w.close()
        } else {
            check(false, "Preferences: every page down the left, Devices & extension open by itself", "no window")
        }
        UserDefaults.standard.removeObject(forKey: "prefsTab")
    }

    static func newer(_ m: AppModel) async {
        // Bold Word Starts: a stroke over the first part of each word, nothing moved
        await go(m, .kind("article"))
        // a real article: the self-test's own saved links (example.com) have no text to mark
        if let a = m.items.first(where: { !$0.isBook && !($0.j.s("url") ?? "").contains("example.com") && ($0.j.i("words") ?? 1000) > 200 }) {
            m.selection = a.id
            let shown = await until(15) { m.reader?.id == a.id && (m.reader?.storage.length ?? 0) > 200 }
            let len = m.reader?.storage.length ?? 0
            Bionic.set(true)
            func strokes() -> Int {
                var n = 0
                if let st = m.reader?.storage { st.enumerateAttribute(.strokeWidth, in: NSRange(location: 0, length: st.length)) { v, _, _ in if v != nil { n += 1 } } }
                return n
            }
            let on = await until(5) { strokes() > 20 }
            await pause(0.8)
            capture("88-bold-word-starts")
            let same = m.reader?.storage.length == len
            Bionic.set(false)
            let off = await until(5) { strokes() == 0 }
            check(shown && on && off && same, "Aa › Bold Word Starts draws the first part of each word heavier, and goes again", "\(strokes()) marked after")
            m.selection = nil
        } else { log("SKIP  Bold Word Starts: no article") }
        // ⋯ › Imports: what Daf's import folder needs me for, what's waiting, what came in
        let imp = try? await API.shared.json("/api/catalog/imports")
        await captureView(ImportsSheet {}, m, width: 640, height: 520, "89-imports")
        check(imp?.raw["need"] != nil && imp?.raw["waiting"] != nil && imp?.raw["done"] != nil, "⋯ › Imports reads Daf's import folder",
              "\(imp?.a("need").count ?? -1) need me, \(imp?.a("waiting").count ?? -1) waiting, \(imp?.a("done").count ?? -1) added")
        // Sefaria's library: the shelves, a book's chapters, a chapter in the reader with its verses' connections
        let lib = SefariaLib.shared, tab = lib.tab
        await go(m, .torah)
        lib.tab = "lib"
        lib.trail = []
        lib.spot = .shelf([])
        let shelves = await until(25) { lib.shelf?.a("items").isEmpty == false && lib.shelf?.a("path").isEmpty == true }
        guard shelves else { lib.tab = tab; return log("SKIP  Sefaria's library: Sefaria didn't answer") }
        capture("87-sefaria-library")
        lib.go(.book("Genesis"))
        let book = await until(25) { lib.book?.s("title") == "Genesis" }
        await pause(1)
        capture("87b-sefaria-book")
        check(book && lib.book?.o("node")?.strings("secs").count == 50, "Torah › Library has Sefaria's shelves, and a book its chapters",
              "\(lib.shelf?.a("items").count ?? 0) shelves; Genesis \(lib.book?.o("node")?.strings("secs").count ?? 0) chapters")
        await lib.open("Genesis 2")
        let opened = await until(25) { m.reader?.doc?.o("sefaria")?.s("ref") == "Genesis 2" && (m.reader?.storage.length ?? 0) > 500 && m.reader?.textView != nil }
        await pause(1)
        capture("87c-sefaria-chapter")
        var verses: [(String, NSRange)] = [], links: [String] = []
        if let st = m.reader?.storage {
            st.enumerateAttribute(.dafVerse, in: NSRange(location: 0, length: st.length)) { v, r, _ in if let v = v as? String { verses.append((v, r)) } }
            st.enumerateAttribute(.dafSefaria, in: NSRange(location: 0, length: st.length)) { v, _, _ in if let v = v as? String { links.append(v) } }
        }
        check(opened && verses.count >= 20 && Set(links) == ["open:Genesis 1", "book:Genesis", "open:Genesis 3"],
              "a chapter from Sefaria opens beside the Library, its verse numbers live, the chapters on either side and its book under it",
              "\(verses.count) verses; " + links.joined(separator: ", "))
        if let v = verses.first, let tv = m.reader?.textView {
            let ref = v.0
            tv.connections(ref, v.1)
            let pop = await until(20) { NSApp.windows.contains { $0.className.contains("Popover") && $0.isVisible } }
            await pause(4)
            if let w = NSApp.windows.first(where: { $0.className.contains("Popover") && $0.isVisible }) { capture("87d-sefaria-connections", w) }
            let ls = try? await API.shared.json("/api/sefaria/links?ref=" + API.enc(ref))
            check(pop && (ls?.a("cats").count ?? 0) > 0, "a verse number opens its connections", "\(ref): " + (ls?.a("cats").compactMap { $0.s("cat") }.joined(separator: ", ") ?? ""))
            NSApp.windows.filter { $0.className.contains("Popover") }.forEach { $0.close() }
        }
        // the search: a ref to read, books and shelves by name
        m.findQ = "Psalms 23"
        let found = await until(20) { lib.found?.s("ref") != nil }
        await pause(0.5)
        capture("87e-sefaria-search")
        check(found, "Search Sefaria finds a chapter by its name", lib.found?.s("ref") ?? "nothing")
        m.findQ = ""
        lib.tab = tab
        m.selection = nil
        m.held = nil
    }

    /// The Edition's news desks (Edition.swift, TasteView): a Mix row for each after Torah, 0 to 3, saved on its own.
    /// The sandbox's desks are made up (sandbox.sh), since the real ones are his own places.
    static func desks(_ m: AppModel) async {
        let t = try? await API.shared.json("/api/edition/taste")
        let had = TasteView.desks(t?.o("settings")?.raw ?? [:])
        guard let first = had.first else { return log("SKIP  the Edition's desks: this Daf has none") }
        await captureView(TasteView(), m, width: 760, height: 2600, "86-taste-desks")
        check(had.count >= 2, "the Taste page's Mix has a row for each news desk", had.map { "\($0.name) \($0.at)" }.joined(separator: ", "))
        let n = first.at == 3 ? 2 : first.at + 1
        let back = try? await TasteView.saveDesk(first.key, n)
        let now = TasteView.desks((try? await API.shared.json("/api/edition/taste"))?.o("settings")?.raw ?? [:])
        check(TasteView.desks(back ?? [:]).first { $0.key == first.key }?.at == n && now.first { $0.key == first.key }?.at == n
              && now.filter { $0.key != first.key }.map(\.at) == had.filter { $0.key != first.key }.map(\.at),
              "a desk's step saves on its own, and the others stay as they were", "\(first.name): \(first.at) → \(n)")
        _ = try? await TasteView.saveDesk(first.key, first.at)
    }

    /// Music (Music.swift, MusicPage.swift) against the sandbox's made-up music: tones under invented names
    /// (sandbox_music.py), so no real track shows in a picture. The players are muted.
    static func music(_ m: AppModel) async {
        let mu = Music.shared
        mu.muted = true
        guard await mu.load(again: true) else { return log("SKIP  Music: this Daf has no music") }
        check(mu.moods.count >= 3 && !mu.albums.isEmpty, "Music has its moods and albums", mu.moods.compactMap { $0.s("id") }.joined(separator: ", ") + " · \(mu.albums.count) albums")
        await go(m, .today)
        await pause(1.5)
        capture("80-music-today")
        // Play on Today's row: no book open, so it plays beside the Kindle or a paper book
        if mu.on { mu.turn(false); await pause(2) }
        mu.turn(true)
        let playing = await until(30) { mu.cur != nil && mu.playingNow.contains(true) }
        check(playing && mu.beside && mu.going, "Play on Today's Music row starts a track with no book open", mu.cur?.s("title") ?? "nothing")
        capture("80b-music-today-playing")
        // a mood picked: a track from it, the last one fading out under it
        let mood = mu.moods.first(where: { $0.s("id") == "epic" })?.s("id") ?? mu.moods.last?.s("id") ?? ""
        mu.mood(mood)
        let changed = await until(15) { mu.cur?.strings("moods").contains(mood) == true }
        await pause(2.5)
        let g = mu.gains, p = mu.playingNow
        check(changed && g.contains(1) && g.contains(0) && p.filter { $0 }.count == 1, "picking a mood fades over to a track from it",
              "\(mood): \(mu.cur?.s("title") ?? "-"), gains \(g.map { String(format: "%.2f", $0) }), playing \(p)")
        let before = mu.cur?.s("id")
        mu.skip()
        let skipped = await until(15) { mu.cur?.s("id") != before && mu.cur != nil }
        check(skipped, "Next plays another", mu.cur?.s("title") ?? "-")
        mu.mood(mood)                                   // no mood picked again
        await pause(1.2)
        // Auto: the scene says what fits, and a track that fits plays. With no book open the music follows the
        // Kindle's page, so the scene is the one Daf has for it; a made-up one only when that one has no music
        mu.setAuto(true)
        let kindle = await until(8) { mu.want != nil }
        if !kindle { mu.scene(J(["state": "ready", "music": ["tags": ["rain", "night"], "energy": 1]])) }
        let fits = { mu.want.map { w in mu.cur.map { w.tags.isEmpty || $0.strings("tags").contains(where: w.tags.contains) } ?? false } ?? false }
        let fit = await until(15) { fits() }
        check(fit, "with Auto, the scene's music picks what plays",
              "\(kindle ? "the Kindle's scene" : "a made-up scene") wants \(mu.want?.tags ?? []): \(mu.cur?.s("title") ?? "-") \(mu.cur?.strings("tags") ?? [])")
        mu.setAuto(false)
        // an album, in its order
        if let al = mu.albums.first(where: { ($0.i("n") ?? 0) >= 3 }), let aid = al.s("id") {
            let order = ((try? await API.shared.json("/api/music/albums/" + aid))?.a("tracks") ?? []).compactMap { $0.s("id") }
            mu.album(aid)
            let inAlbum = await until(15) { mu.cur?.s("album_id") == aid }
            let first = order.firstIndex(of: mu.cur?.s("id") ?? ""), then = order.firstIndex(of: mu.queued.first?.s("id") ?? "")
            check(inAlbum && first == 0 && then == 1, "an album plays from its first track, in its order", "track \((first ?? -2) + 1), then \((then ?? -2) + 1) of \(order.count)")
            await captureView(MusicMenu(), m, width: 330, height: 420, "81-music-menu")
            // the playing track, as I say it is: a mood of my own, then taken off again
            mu.page = .track
            await captureView(MusicMenu().onAppear { Music.shared.page = .track }, m, width: 330, height: 520, "82-music-track")
            mu.page = .main
            await mu.newWord("moods", "selftest")
            let said = mu.moods.contains { $0.s("id") == "selftest" }
            await mu.trackMood("selftest")
            let unsaid = !mu.moods.contains { $0.s("id") == "selftest" }
            check(said && unsaid, "a mood of my own on the playing track, and taken off again", "\(said), \(unsaid)")
            // Not for reading: kept off, and the next one plays
            let off = mu.cur?.s("id") ?? ""
            await mu.notForReading()
            let tracks = (try? await API.shared.json("/api/music/albums/" + aid))?.a("tracks") ?? []
            check(mu.cur?.s("id") != off && tracks.first { $0.s("id") == off }?.b("off") == true, "Not for Reading keeps a track off, and the next plays", mu.cur?.s("title") ?? "-")
            _ = try? await API.shared.send("POST", "/api/music/tracks/" + off, ["off": false])       // the sandbox as it was
            mu.album(nil)
        } else { check(false, "an album to play") }
        // Radio: a station of my own, listed, and taken off again (nothing is played from the web)
        await mu.loadStations()
        let added = await mu.addStation(name: "Self-test Radio", url: "https://radio.example.com/stream.mp3")
        let listed = mu.stations?.first { $0.s("name") == "Self-test Radio" }
        if let id = listed?.s("id") { await mu.removeStation(id) }
        check(added && listed != nil && mu.stations?.contains { $0.s("name") == "Self-test Radio" } == false, "Radio: a station added, listed and taken off", "\(mu.stations?.count ?? -1) left")
        // the Music page: every album, the unsorted ones too
        await go(m, .music)
        let all = (try? await API.shared.json("/api/music/albums"))?.a("albums") ?? []
        await pause(2)
        capture("83-music-page")
        check(all.count > mu.albums.count && all.contains { !$0.b("sorted") }, "the Music page has every album, the unsorted ones too", "\(all.count) albums, \(all.filter { !$0.b("sorted") }.count) not sorted")
        // Stop: both players quiet
        mu.turn(false)
        let quiet = await until(5) { mu.cur == nil && !mu.playingNow.contains(true) }
        check(quiet && !mu.going, "Stop fades the music out")
        // in a book: Music on for books plays while one is open, and stops with it
        UserDefaults.standard.set(true, forKey: "musicOn")
        m.openRoute = "#ebook/" + API.enc("cal:45")
        let inBook = await until(45) { mu.open && mu.cur != nil && mu.playingNow.contains(true) && !mu.beside }
        await pause(1)
        if let w = BookModel.last?.pages?.window { capture("84-music-book", w) }
        await captureView(SoundMenu(), m, width: 330, height: 600, "85-sound-menu-music")
        closeOthers()
        let stopped = await until(8) { !mu.open && mu.cur == nil }
        check(inBook && stopped, "Music on for books plays while a book is open, and stops with it", "\(inBook), \(stopped)")
        UserDefaults.standard.set(false, forKey: "musicOn")
        await go(m, .today)
    }

    static func finish(_ why: String?, only: String? = nil) {
        if let why { check(false, why) }
        log(failures == 0 ? "SELFTEST passed" + (only.map { " (only \($0))" } ?? "") : "SELFTEST \(failures) failed")
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { NSApp.terminate(nil) }
    }
}

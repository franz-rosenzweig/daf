import SwiftUI

// File › Log Paper… is in Paper.swift, with the rest of books on paper.

/// A window for one thing at one spot: "#read/<doc>/hl:<id>" natively, a book or manga as the page.
struct RouteView: View {
    let route: String
    @State private var reader: ReaderModel?
    @State private var panel = false
    @AppStorage("torahLang") private var torahLang = "both"

    private var parts: [String] { route.drop { $0 == "#" }.split(separator: "/").map { $0.removingPercentEncoding.map(String.init) ?? String($0) } }

    /// What the panel (the Notebook and Info) is about: the article or video open, or the PDF.
    private var panelItem: Item? {
        guard parts.count > 1 else { return nil }
        switch parts.first {
        case "read": return reader?.asItem
        case "pdf": return Item(J(["id": parts[1], "type": "doc", "kind": "pdf"]))
        default: return nil
        }
    }

    var body: some View {
        Group {
            if parts.first == "mread", parts.count > 1 {
                MangaReader(id: parts[1])
            } else if parts.first == "ebook", parts.count > 1 {
                BookReaderView(id: parts[1], at: parts.count > 2 ? parts.dropFirst(2).joined(separator: "/") : nil)
            } else if parts.first == "pdf", parts.count > 1 {
                PDFPane(id: parts[1], at: parts.count > 2 ? parts.last : nil)
            } else if parts.first == "page", parts.count > 1 {
                WebPane(route: "#" + parts.dropFirst().map { API.enc($0) }.joined(separator: "/"))
            } else if parts.first == "read", parts.count > 1 {
                if let reader, reader.doc != nil { if reader.playsMedia { VideoArticle(model: reader) } else { ArticleReader(model: reader).overlay(alignment: .bottom) { MinutesLeft(model: reader) } } }
                else if let e = reader?.error { ContentUnavailableView("It didn't open", systemImage: "exclamationmark.triangle", description: Text(e)) }
                else { ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity) }
            } else {
                WebPane(route: route)
            }
        }
        .frame(minWidth: 640, minHeight: 520)
        .inspector(isPresented: $panel) {
            if let it = panelItem { SidePanel(item: it, reader: reader, open: panel).inspectorColumnWidth(min: 240, ideal: 300, max: 420) }
        }
        .themed()
        .tint(Theme.shared.accent)
        .toolbar {
            if let reader, reader.doc?.s("where_") == "podcast" {       // an episode met only in AntennaPod
                ToolbarItem {
                    Button { Task { await reader.saveToLibrary() } } label: { Label("Save to Library", systemImage: "tray.and.arrow.down") }
                }
            }
            if ["read", "pdf"].contains(parts.first ?? "") {
                ToolbarItem { MusicButton() }
                ToolbarItem { FocusButton() }
            }
            if panelItem != nil {
                ToolbarItem {
                    Button { panel.toggle() } label: { Label("Notebook", systemImage: "sidebar.right") }
                        .help("Notebook (⌥⌘I)")
                        .keyboardShortcut("i", modifiers: [.command, .option])
                }
            }
        }
        .navigationTitle(reader?.title ?? "Daf")
        .task(id: route) {
            guard parts.first == "read", parts.count > 1 else { return }
            let r = ReaderModel(id: parts[1])
            r.pendingReveal = parts.last.flatMap { $0.hasPrefix("hl:") ? String($0.dropFirst(3)) : nil }
            r.pendingFind = parts.count > 2 ? parts.last.flatMap { $0.hasPrefix("q:") ? String($0.dropFirst(2)) : nil } : nil
            r.podAt = parts.count > 2 ? parts.last.flatMap { $0.hasPrefix("t:") ? Double($0.dropFirst(2)) : nil } : nil   // a time in an episode
            reader = r
            ReaderModel.routed = r
            await r.load()
        }
        .onDisappear { reader?.stop() }
        .onChange(of: reader?.wantsPanel) { _, w in if w == true { panel = true; reader?.wantsPanel = false } }
        .onChange(of: torahLang) { _, _ in if reader?.doc?.s("kind") == "torah" { reader?.compose(keepPlace: true) } }
        .sheet(item: Binding(get: { reader?.editing }, set: { reader?.editing = $0 })) { e in
            NoteSheet(h: e.h, saved: { n in reader?.changed(e.id) { $0["user_note"] = n } })
        }
    }
}

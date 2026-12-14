import SwiftUI

/// The Notebook's one page for an article, a video, an episode or a PDF (web/sketchbook.js, docs/sketchbook.md),
/// kept on the server (/api/sketchbook, tab ""), and from there in the vault and on the Kindle as the page's is.
/// The pen is the tablet's; here the page is typed on, and what the pen wrote and drew shows as it was written.
@MainActor
@Observable
final class NotebookModel {
    /// "doc:<id>", as the page names it.
    let item: String
    private(set) var marks: [J] = []
    var loaded = false
    var error: String?

    static let inkW = 2000.0, line = 150.0

    init(item: String) { self.item = item }

    private var path: String { "/api/sketchbook/" + API.enc(item) }

    /// The blocks in the server's order (sketchbook.blocks: ord, then when, then id); the strokes are the blocks'.
    var blocks: [J] {
        marks.filter { $0.s("kind") != "stroke" }.sorted {
            let a = ($0.d("ord") ?? 0, $0.d("updated") ?? 0, $0.s("id") ?? ""), b = ($1.d("ord") ?? 0, $1.d("updated") ?? 0, $1.s("id") ?? "")
            return a < b
        }
    }
    func strokes(of b: J) -> [J] { marks.filter { $0.s("kind") == "stroke" && $0.s("blk") == b.s("id") } }

    func load() async {
        do {
            marks = try await API.shared.json(path).a("marks")
            error = nil
        } catch { self.error = error.localizedDescription }
        loaded = true
    }

    /// A mark's id as the page makes them: a letter (t typed, b a block, k a stroke, i a picture) and 20 hex digits.
    static func newID(_ p: String) -> String { p + (0..<10).map { _ in String(format: "%02x", UInt8.random(in: 0...255)) }.joined() }

    /// A typed block written or changed: here at once, then on the server (it goes back as it was if that fails).
    func save(_ m: [String: Any]) async {
        let id = m["id"] as? String, was = marks
        if let k = marks.firstIndex(where: { $0.s("id") == id }) { marks[k] = J(m) } else { marks.append(J(m)) }
        do { _ = try await API.shared.send("POST", path, ["tab": "", "add": [m]]) }
        catch { marks = was; self.error = error.localizedDescription }
    }

    /// A block taken away, its strokes with it (the server does the same).
    func remove(_ id: String) async {
        let was = marks
        marks.removeAll { $0.s("id") == id || ($0.s("kind") == "stroke" && $0.s("blk") == id) }
        do { _ = try await API.shared.send("POST", path, ["tab": "", "remove": [id]]) }
        catch { marks = was; self.error = error.localizedDescription }
    }

    // MARK: the page with its cards (sketchbook.js grouped)

    struct Group: Identifiable {
        let id: String          // the highlight's id; "" for what's above every card
        let key: Double
        let card: J?
        var blocks: [J]
    }

    /// Where a highlight is in the text, as reader.js notebookHls has it.
    static func key(_ h: J) -> Double {
        let p = h.o("pos")
        if let b = p?.d("b") { return b + (p?.d("s") ?? 0) / 1e7 }
        if let t = p?.d("t") { return t / 1e4 }
        return 1e6
    }

    /// First what's above every card, then each highlight with what's written under it; a block whose
    /// highlight is gone stays where its card was.
    func groups(_ highlights: [J]) -> [Group] {
        var gs = [Group(id: "", key: -.infinity, card: nil, blocks: [])]
        for h in highlights { if let id = h.s("id") { gs.append(Group(id: id, key: Self.key(h), card: h, blocks: [])) } }
        for b in blocks {
            let hl = b.s("hl") ?? ""
            if let k = gs.firstIndex(where: { $0.id == hl }) { gs[k].blocks.append(b) }
            else { gs.append(Group(id: hl, key: b.d("hat") ?? .infinity, card: nil, blocks: [b])) }
        }
        return gs.enumerated().sorted { ($0.element.key, $0.offset) < ($1.element.key, $1.offset) }.map(\.element)
    }

    /// The place for a new block at the end of a group: after everything before it, before what's after.
    static func ordEnd(_ g: Group, in gs: [Group]) -> Double {
        let i = gs.firstIndex { $0.id == g.id } ?? 0
        let p = gs[...i].reversed().lazy.compactMap { $0.blocks.last }.first
        let n = gs.dropFirst(i + 1).lazy.compactMap { $0.blocks.first }.first
        let a = p?.d("ord") ?? (p != nil ? 0 : nil), z = n?.d("ord") ?? (n != nil ? 0 : nil)
        switch (a, z) {
        case let (a?, z?): return z > a ? (a + z) / 2 : a + 0.001
        case let (a?, nil): return a + 1
        case let (nil, z?): return z - 1
        default: return 1
        }
    }

    /// A typed note at the end of a group (under its highlight, if it has one), with a video's time if it has one.
    func type(_ text: String, under g: Group, in gs: [Group], at t: Double?) async {
        var m: [String: Any] = ["id": Self.newID("t"), "kind": "text", "text": text, "ord": Self.ordEnd(g, in: gs)]
        if !g.id.isEmpty {
            m["hl"] = g.id
            if g.key.isFinite { m["hat"] = g.key }
        }
        if let t, t > 0 { m["t"] = (t * 10).rounded() / 10 }
        await save(m)
    }

    /// The group a note typed at the bottom goes to: the one picked, else the last (sketchbook.js lastGroup).
    static func target(_ under: String?, in gs: [Group]) -> Group {
        under.flatMap { u in gs.first { $0.id == u } } ?? gs.last ?? Group(id: "", key: -.infinity, card: nil, blocks: [])
    }

    static func stamp(_ t: Double) -> String {
        let s = Int(t), h = s / 3600, m = s % 3600 / 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, s % 60) : String(format: "%d:%02d", m, s % 60)
    }
}

/// The Notebook in the panel beside what's open: the highlights as cards in reading order (a click goes to
/// one in the text), what's typed and written under each, and a field to type the next note. A note typed
/// beside a video or an episode carries its time; a click on the time goes there.
struct NotebookPanel: View {
    let id: String
    let reader: ReaderModel?
    /// Whether the panel is showing: it reads the page each time it opens (written on the tablet meanwhile).
    var open = true
    @State private var nb: NotebookModel?
    @State private var typing = ""
    @State private var under: String?
    @State private var editing: String?
    @State private var draft = ""
    @AppStorage("notebookTime") private var timeOn = true
    @FocusState private var typeField: Bool
    @FocusState private var editField: Bool

    private var video: VideoPlayer? { reader?.video }

    var body: some View {
        VStack(spacing: 0) {
            if let nb {
                let gs = nb.groups(reader?.highlights ?? [])
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 10) {
                            ForEach(gs) { g in
                                if let c = g.card { card(c) }
                                ForEach(g.blocks, id: \.markID) { b in block(b, nb).id(b.markID) }
                            }
                            if nb.loaded, gs.allSatisfy({ $0.card == nil && $0.blocks.isEmpty }) {
                                Text("Nothing yet").foregroundStyle(.secondary).frame(maxWidth: .infinity).padding(.top, 24)
                            }
                            if let e = nb.error { Text(e).font(.caption).foregroundStyle(.red) }
                        }
                        .padding(12)
                    }
                    .onChange(of: nb.marks.count) { old, new in
                        if new > old, let last = nb.marks.last, last.s("kind") == "text" { withAnimation { proxy.scrollTo(last.markID) } }
                    }
                }
                Divider()
                composer(nb, gs)
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .task(id: open ? id : nil) {
            guard open else { return }
            if nb?.item != "doc:" + id { nb = NotebookModel(item: "doc:" + id); under = nil }
            await nb?.load()
        }
    }

    // MARK: what's on the page

    private func card(_ h: J) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(h.s("text") ?? "").font(.system(.callout, design: .serif)).lineLimit(6)
            if let n = h.s("user_note"), !n.isEmpty { Text(n).font(.caption).foregroundStyle(.secondary).lineLimit(4) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.leading, 8)
        .overlay(alignment: .leading) { Rectangle().fill(Color(ReaderModel.colour(h.s("color")).withAlphaComponent(1))).frame(width: 3) }
        .contentShape(Rectangle())
        .onTapGesture { reader?.reveal(highlight: h.s("id") ?? "") }
        .contextMenu {
            Button("Write Under It") { under = h.s("id"); typeField = true }
            Button("Go to It") { reader?.reveal(highlight: h.s("id") ?? "") }
        }
    }

    @ViewBuilder
    private func block(_ b: J, _ nb: NotebookModel) -> some View {
        switch b.s("kind") {
        case "text":
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                stampButton(b)
                if editing == b.markID {
                    TextField("Note", text: $draft, axis: .vertical)
                        .textFieldStyle(.plain)
                        .focused($editField)
                        .onSubmit { Task { await finishEdit(b, nb) } }
                        .onExitCommand { editing = nil }
                        .onChange(of: editField) { _, on in if !on, editing == b.markID { Task { await finishEdit(b, nb) } } }
                } else {
                    Text(b.s("text") ?? "")
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .contentShape(Rectangle())
                        .onTapGesture(count: 2) { startEdit(b) }
                }
            }
            .font(.callout)
            .contextMenu {
                Button("Edit") { startEdit(b) }
                if let t = b.d("t"), video != nil { Button("Play from \(NotebookModel.stamp(t))") { video?.seek(t) } }
                Divider()
                Button("Delete", role: .destructive) { Task { await nb.remove(b.markID) } }
            }
        case "ink":
            let strokes = nb.strokes(of: b)
            VStack(alignment: .leading, spacing: 2) {
                HStack(alignment: .top, spacing: 6) {
                    stampButton(b)
                    if strokes.isEmpty {
                        Label(b.s("transcript") ?? (b.s("type") == "drawing" ? "Drawing" : "Handwriting"), systemImage: "pencil.tip")
                            .font(.callout).foregroundStyle(.secondary)
                    } else {
                        InkBlock(block: b, strokes: strokes)
                    }
                }
            }
            .help(b.s("transcript") ?? "")
            .contextMenu { Button("Delete", role: .destructive) { Task { await nb.remove(b.markID) } } }
        case "image":
            VStack(alignment: .leading, spacing: 3) {
                AsyncImage(url: b.s("file").map { API.shared.url("/api/sketchbook/img/" + API.enc($0)) }) { p in
                    if let img = p.image { img.resizable().scaledToFit() } else { Color.secondary.opacity(0.1).frame(height: 80) }
                }
                .clipShape(RoundedRectangle(cornerRadius: 4))
                if let c = b.s("cap"), !c.isEmpty { Text(c).font(.caption).foregroundStyle(.secondary) }
            }
            .contextMenu { Button("Delete", role: .destructive) { Task { await nb.remove(b.markID) } } }
        default:
            EmptyView()
        }
    }

    @ViewBuilder
    private func stampButton(_ b: J) -> some View {
        if let t = b.d("t") {
            Button(NotebookModel.stamp(t)) { video?.seek(t) }
                .buttonStyle(.borderless)
                .font(.caption.monospacedDigit())
                .disabled(video == nil)
        }
    }

    // MARK: typing

    private func composer(_ nb: NotebookModel, _ gs: [NotebookModel.Group]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if let u = under, let h = gs.first(where: { $0.id == u })?.card {
                HStack(spacing: 6) {
                    Text("“" + (h.s("text") ?? "") + "”").font(.system(.caption, design: .serif)).foregroundStyle(.secondary).lineLimit(1)
                    Spacer(minLength: 4)
                    Button { under = nil } label: { Image(systemName: "xmark.circle.fill") }.buttonStyle(.borderless).foregroundStyle(.secondary)
                }
            }
            HStack(alignment: .bottom, spacing: 6) {
                if video != nil {
                    Toggle(isOn: $timeOn) { Image(systemName: "clock") }
                        .toggleStyle(.button)
                        .help("Time")
                }
                TextField("Note", text: $typing, axis: .vertical)
                    .lineLimit(1...6)
                    .textFieldStyle(.roundedBorder)
                    .focused($typeField)
                    .onSubmit { add(nb, gs) }
            }
        }
        .padding(10)
    }

    /// A typed note at the end of the page (or under the card picked), with the video's time if it has one.
    private func add(_ nb: NotebookModel, _ gs: [NotebookModel.Group]) {
        let text = typing.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        let g = NotebookModel.target(under, in: gs), t = timeOn ? video?.time : nil
        typing = ""
        Task { await nb.type(text, under: g, in: gs, at: t) }
    }

    private func startEdit(_ b: J) {
        draft = b.s("text") ?? ""
        editing = b.markID
        editField = true
    }

    /// The typed block as changed (all of it goes again, as the page sends it); emptied, it goes.
    private func finishEdit(_ b: J, _ nb: NotebookModel) async {
        guard editing == b.markID else { return }
        editing = nil
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        if text == (b.s("text") ?? "") { return }
        if text.isEmpty && b.d("t") == nil { await nb.remove(b.markID); return }
        var m: [String: Any] = ["id": b.markID, "kind": "text", "text": text, "ord": b.d("ord") ?? 0]
        for k in ["t", "hl", "hat"] { if let v = b.raw[k] { m[k] = v } }
        await nb.save(m)
    }
}

/// What the pen wrote or drew on a block, drawn to the panel's width as the page draws it (sketchbook.js frameOf).
struct InkBlock: View {
    let block: J
    let strokes: [J]

    private var points: [[CGPoint]] {
        strokes.map { s in s.list("pts").compactMap { p in (p as? [Any]).flatMap { a in a.count >= 2 ? CGPoint(x: (a[0] as? NSNumber)?.doubleValue ?? 0, y: (a[1] as? NSNumber)?.doubleValue ?? 0) : nil } } }
    }

    /// The part of the block's own units shown: a drawing's box (or its strokes' with a margin), or the
    /// writing's width and whole lines down to the lowest stroke, one to spare.
    private var box: CGRect {
        if block.s("type") == "drawing" {
            let vb = block.list("vb").compactMap { ($0 as? NSNumber)?.doubleValue }
            if vb.count == 4 { return CGRect(x: vb[0], y: vb[1], width: vb[2], height: vb[3]) }
            let all = points.flatMap { $0 }
            guard let x1 = all.map(\.x).min(), let y1 = all.map(\.y).min(), let x2 = all.map(\.x).max(), let y2 = all.map(\.y).max() else {
                return CGRect(x: 0, y: 0, width: NotebookModel.inkW, height: NotebookModel.inkW / 2)
            }
            return CGRect(x: x1 - 16, y: y1 - 16, width: x2 - x1 + 32, height: y2 - y1 + 32)
        }
        var low = 0.0
        for (s, pts) in zip(strokes, points) { for p in pts { low = max(low, p.y + (s.d("size") ?? 6) / 2) } }
        return CGRect(x: 0, y: 0, width: NotebookModel.inkW, height: max(3, (low / NotebookModel.line).rounded(.up) + 1) * NotebookModel.line)
    }

    var body: some View {
        let box = box
        Canvas { ctx, size in
            let k = size.width / box.width
            for (s, pts) in zip(strokes, points) where !pts.isEmpty {
                var path = Path()
                path.move(to: CGPoint(x: (pts[0].x - box.minX) * k, y: (pts[0].y - box.minY) * k))
                for p in pts.dropFirst() { path.addLine(to: CGPoint(x: (p.x - box.minX) * k, y: (p.y - box.minY) * k)) }
                if pts.count == 1 { path.addLine(to: CGPoint(x: (pts[0].x - box.minX) * k + 0.1, y: (pts[0].y - box.minY) * k)) }
                let hi = s.s("tool") == "highlighter"
                ctx.stroke(path, with: .color(Self.colour(s.s("color"), highlighter: hi).opacity((s.d("o") ?? 1) * (hi ? 0.35 : 1))),
                           style: StrokeStyle(lineWidth: max(0.6, (s.d("size") ?? 6) * k), lineCap: .round, lineJoin: .round))
            }
        }
        .aspectRatio(box.width / max(1, box.height), contentMode: .fit)
        .frame(maxWidth: .infinity)
    }

    static func colour(_ c: String?, highlighter: Bool) -> Color {
        if highlighter { return Color(ReaderModel.colour(c).withAlphaComponent(1)) }
        guard let c, c.hasPrefix("#"), let v = UInt64(c.dropFirst(), radix: 16) else { return .primary }
        let six = c.count == 4 ? ((v >> 8 & 0xF) * 17) << 16 | ((v >> 4 & 0xF) * 17) << 8 | (v & 0xF) * 17 : v
        return Color(red: Double(six >> 16 & 0xFF) / 255, green: Double(six >> 8 & 0xFF) / 255, blue: Double(six & 0xFF) / 255)
    }
}

/// The panel beside what's open, as the page's: the Notebook and Info (the web's Info and Ask, together here).
struct SidePanel: View {
    @Environment(AppModel.self) private var model
    let item: Item
    let reader: ReaderModel?
    var open = true
    @AppStorage("panelTab") private var tab = "notebook"

    var body: some View {
        VStack(spacing: 0) {
            Picker("Panel", selection: $tab) {
                Text("Notebook").tag("notebook")
                Text("Info").tag("info")
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
            if tab == "info" { Inspector(item: item, reader: reader) }
            else { NotebookPanel(id: item.id, reader: reader, open: open) }
        }
        // the tags, Ask or the note asked for (T, Ask…, N): Info, and the field once it's there
        .onChange(of: model.focusTags) { _, _ in toInfo { model.focusTags += 1 } }
        .onChange(of: model.focusAsk) { _, _ in toInfo { model.focusAsk += 1 } }
        .onChange(of: model.focusNote) { _, _ in toInfo { model.focusNote += 1 } }
    }

    private func toInfo(_ again: @escaping @MainActor () -> Void) {
        guard tab != "info" else { return }
        tab = "info"
        Task { try? await Task.sleep(nanoseconds: 150_000_000); again() }
    }
}

private extension J {
    var markID: String { s("id") ?? "" }
}

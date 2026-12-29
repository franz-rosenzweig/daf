import SwiftUI

/// Books on paper (web/onpaper.js, daf/paperbooks.py): a book's paper copy on its page, the On Paper list
/// (Model's .onPaper), Add a Paper Book, and Log Paper with the book and the pages. The sittings stay
/// lines in the vault's reading log, which name the book and the pages.
enum Paper {
    /// A book page or the list asks again when a paper copy or a sitting changes (object: the book's id).
    static let changed = Notification.Name("dafPaperChanged")

    /// The list's second line: "p. 136 of 374 · last Dec 21".
    static func line(_ p: J?) -> String? {
        guard let p else { return nil }
        let out = [where_(p), p.s("last_day").map { "last " + short($0) }].compactMap { $0 }
        return out.isEmpty ? nil : out.joined(separator: " · ")
    }

    /// The book page's line, as the web's: "On paper · p. 136 · 48 min on paper · last Dec 21".
    static func bookLine(_ p: J) -> String {
        let mins = p.i("minutes") ?? 0
        return (["On paper", where_(p), mins > 0 ? "\(mins) min on paper" : nil, p.s("last_day").map { "last " + short($0) }]
            .compactMap { $0 }).joined(separator: " · ")
    }

    private static func where_(_ p: J) -> String? {
        if let page = p.i("page") { return "p. \(page)" + (p.i("total").map { " of \($0)" } ?? "") }
        return p.i("total").map { plural($0, "page") }
    }

    static func short(_ iso: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        guard let d = f.date(from: String(iso.prefix(10))) else { return iso }
        return d.formatted(.dateTime.month(.abbreviated).day())
    }

    /// A paper copy on or off, or its reading, page count or finished changed (PUT /api/books/{id}/paper).
    @discardableResult
    static func set(_ id: String, _ body: [String: Any]) async throws -> J? {
        let r = J(try await API.shared.send("PUT", "/api/books/\(API.enc(id))/paper", body))?.o("paper")
        NotificationCenter.default.post(name: changed, object: id)
        return r
    }
}

/// File › Log Paper… (⇧⌘P), Today's Log Paper, On Paper's, and a paper book's own: a sitting on paper
/// with the book and the pages (POST /api/paper). From Page starts where the book's last sitting stopped,
/// and the minutes come from the pages at my own pace (/api/onpaper's pace) until I change them.
struct PaperSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    var book: String?
    @State private var reading: [J] = []
    @State private var extra: J?
    @State private var pick = ""                 // the book's id; "" for no book
    @State private var finding = ""
    @State private var found: [J] = []
    @State private var finder: Task<Void, Never>?
    @State private var from: Int?
    @State private var to: Int?
    @State private var minutes = 30
    @State private var typedMinutes = false
    @State private var pace = 2.0
    @State private var note = ""
    @State private var day = Calendar.current.component(.weekday, from: Date()) == 7 ? "shabbat" : "today"
    @State private var saving = false

    private var books: [J] {
        guard let extra, !reading.contains(where: { $0.s("id") == extra.s("id") }) else { return reading }
        return reading + [extra]
    }
    private var pages: Int? {
        guard let from, let to, to >= from else { return nil }
        return to - from
    }
    private var ready: Bool { !saving && (from == nil) == (to == nil) && (from == nil || pages != nil) && (1...720).contains(minutes) }

    var body: some View {
        Form {
            Section("Log paper") {
                Picker("Book", selection: $pick) {
                    ForEach(books, id: \.self) { b in
                        Text(PaperPages.short(b.s("title")) + (Paper.line(b.o("paper")).map { " · " + $0 } ?? "")).tag(b.s("id") ?? "")
                    }
                    if !books.isEmpty { Divider() }
                    Text("No Book").tag("")
                }
                TextField("Another Book", text: $finding)
                ForEach(found.prefix(6), id: \.self) { b in
                    Button { choose(b) } label: {
                        HStack {
                            Text(PaperPages.short(b.s("title")))
                            if let a = b.s("author") { Text(a).foregroundStyle(.secondary) }
                            Spacer()
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                TextField("From Page", value: $from, format: .number.grouping(.never))
                TextField("To Page", value: $to, format: .number.grouping(.never))
                if let pages { LabeledContent("Pages", value: "\(pages)") }
                LabeledContent("Minutes") {
                    HStack(spacing: 6) {
                        TextField("Minutes", value: typed, format: .number.grouping(.never)).labelsHidden().frame(width: 64)
                        Stepper("Minutes", value: typed, in: 1...720, step: 5).labelsHidden()
                    }
                }
                Picker("When", selection: $day) {
                    Text("Today").tag("today")
                    Text("Yesterday").tag("yesterday")
                    Text("Shabbat").tag("shabbat")
                }
                .pickerStyle(.segmented)
                TextField("Note", text: $note)
            }
        }
        .formStyle(.grouped)
        .frame(width: 460)
        .toolbar {
            ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            ToolbarItem(placement: .confirmationAction) { Button("Log It") { Task { await log() } }.disabled(!ready) }
        }
        .task { await load() }
        .onChange(of: pick) { _, id in
            from = books.first { $0.s("id") == id }?.o("paper")?.i("page")
            to = nil
        }
        .onChange(of: pages) { _, p in
            if !typedMinutes, let p, p > 0 { minutes = min(720, max(1, Int((Double(p) * pace).rounded()))) }
        }
        .onChange(of: finding) { _, q in
            finder?.cancel()
            let q = q.trimmingCharacters(in: .whitespaces)
            guard q.count >= 2 else { found = []; return }
            finder = Task {
                try? await Task.sleep(for: .milliseconds(250))
                guard !Task.isCancelled, let j = try? await API.shared.json("/api/books/search?q=" + API.enc(q)) else { return }
                found = j.a("books")
            }
        }
    }

    /// The minutes as typed: from then on the pages don't fill them in.
    private var typed: Binding<Int> {
        Binding(get: { minutes }, set: { minutes = $0; typedMinutes = true })
    }

    private func load() async {
        if let j = try? await API.shared.json("/api/onpaper") {
            reading = j.a("reading")
            pace = j.d("pace") ?? 2
        }
        if let book {
            if !reading.contains(where: { $0.s("id") == book }), let b = try? await API.shared.json("/api/books/" + API.enc(book)) { extra = b }
            pick = book
        } else if reading.count == 1, let id = reading[0].s("id") {
            pick = id
        }
        from = books.first { $0.s("id") == pick }?.o("paper")?.i("page")
    }

    private func choose(_ b: J) {
        extra = b
        finding = ""
        found = []
        pick = b.s("id") ?? ""
    }

    private func log() async {
        saving = true
        defer { saving = false }
        var body: [String: Any] = ["minutes": minutes, "note": note]
        if let from, let to { body["from"] = from; body["to"] = to }
        if !pick.isEmpty { body["book"] = pick }
        if day == "shabbat" { body["shabbat"] = true; if note.isEmpty { body["note"] = "Shabbat" } }
        if day == "yesterday", let t = Calendar.current.date(byAdding: .day, value: -1, to: Date()) {
            let f = DateFormatter()
            f.locale = Locale(identifier: "en_US_POSIX")
            f.dateFormat = "yyyy-MM-dd"
            body["date"] = f.string(from: t)
        }
        do {
            let r = J(try await API.shared.send("POST", "/api/paper", body))
            let m = r?.i("minutes") ?? minutes
            model.say("Logged \(m) min" + (from.flatMap { a in to.map { " · p. \(a)–\($0)" } } ?? ""))
            NotificationCenter.default.post(name: Paper.changed, object: pick.isEmpty ? nil : pick)
            dismiss()
            model.reload()
        } catch { model.error = error.localizedDescription }
    }
}

/// On Paper's Add a Paper Book: a book Daf knows, found by its title or author, gets a paper copy.
struct AddPaperSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var q = ""
    @State private var found: [J] = []
    @State private var finder: Task<Void, Never>?
    @State private var have: Set<String> = []

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Add a Paper Book").font(.headline)
            TextField("Title or author", text: $q).textFieldStyle(.roundedBorder)
            List(found, id: \.self) { b in
                let id = b.s("id") ?? ""
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(PaperPages.short(b.s("title")))
                        if let a = b.s("author") { Text(a).font(.caption).foregroundStyle(.secondary) }
                    }
                    Spacer()
                    if have.contains(id) {
                        Label("On Paper", systemImage: "checkmark").labelStyle(.titleAndIcon).foregroundStyle(.secondary)
                    } else {
                        Button("Add") { Task { await add(b) } }
                    }
                }
            }
            .frame(height: 260)
            HStack { Spacer(); Button("Done") { dismiss() }.keyboardShortcut(.defaultAction) }
        }
        .padding(20)
        .frame(width: 440)
        .task {
            if let j = try? await API.shared.json("/api/onpaper") {
                have = Set((j.a("reading") + j.a("shelf")).compactMap { $0.s("id") })
            }
        }
        .onChange(of: q) { _, t in
            finder?.cancel()
            let t = t.trimmingCharacters(in: .whitespaces)
            guard t.count >= 2 else { found = []; return }
            finder = Task {
                try? await Task.sleep(for: .milliseconds(250))
                guard !Task.isCancelled, let j = try? await API.shared.json("/api/books/search?q=" + API.enc(t)) else { return }
                found = j.a("books")
            }
        }
    }

    private func add(_ b: J) async {
        guard let id = b.s("id") else { return }
        do {
            try await Paper.set(id, ["on": true])
            have.insert(id)
            model.say("On paper: " + PaperPages.short(b.s("title")))
            if model.place == .onPaper { model.reload() }
        } catch { model.error = error.localizedDescription }
    }
}

/// A book's paper copy on its page: Paper Copy and Reading on Paper (ticked when so), Page Count…,
/// Finished, and Log Paper… beside it when there's a copy.
struct PaperCopyControls: View {
    @Environment(AppModel.self) private var model
    let id: String
    let paper: J?
    @State private var counting = false
    @State private var count = ""

    var body: some View {
        HStack(spacing: 8) {
            Menu {
                Toggle("Paper Copy", isOn: Binding(get: { paper != nil }, set: { on in change(["on": on]) }))
                Toggle("Reading on Paper", isOn: Binding(get: { paper?.b("reading") ?? false }, set: { r in change(["on": true, "reading": r]) }))
                Divider()
                Button("Page Count…") { count = paper?.i("total").map(String.init) ?? ""; counting = true }
                    .disabled(paper == nil)
                Button("Finished") { change(["on": true, "finished": true]) }
                    .disabled(paper?.b("reading") != true)
            } label: {
                Label("Paper", systemImage: paper != nil ? "book.closed.fill" : "book.closed")
            }
            .fixedSize()
            if paper != nil { Button("Log Paper…") { model.sheet = .paperBook(id) } }
        }
        .alert("Page Count", isPresented: $counting) {
            TextField("Pages", text: $count)
            Button("Save") { change(["on": true, "total": Int(count.trimmingCharacters(in: .whitespaces)) ?? 0]) }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func change(_ body: [String: Any]) {
        Task {
            do {
                let p = try await Paper.set(id, body)
                if body["finished"] != nil { model.say("Finished on paper") }
                else if body["on"] as? Bool == false { model.say("No paper copy") }
                else if body["reading"] != nil { model.say(p?.b("reading") == true ? "Reading on paper" : "On the shelf") }
                else if body["total"] == nil, paper == nil { model.say("Paper copy") }
            } catch { model.error = error.localizedDescription }
        }
    }
}

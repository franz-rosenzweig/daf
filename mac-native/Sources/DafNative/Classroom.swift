import AppKit
import SwiftUI

// A course as a classroom (web/classroom.js, daf/classroom.py, docs/learn.md): under the course's band, the
// tabs Syllabus, Notes, Readings, Homework and Ask. What the model makes (study notes, homework, papers, the
// final, a spoken recap, a timeline, a comparison) is made on the server in the background, and looked for
// every three seconds while it's being made, as the page does.

@MainActor
@Observable
final class ClassRoom {
    enum Tab: String, CaseIterable { case overview, notes, readings, homework, ask }
    let id: String
    var course: J
    var area: J
    /// GET /api/areas/<id>/class: each lecture's notes and homework, my work, the papers and the final.
    var sum: J?
    var tab: Tab = .overview
    /// The syllabus row that's open (nil: the next lecture's).
    var open: Int?
    /// The lecture whose notes show, and the homework that shows (L<n>:homework, paper:1, paper:2, final).
    var lec: Int
    var hw: String
    /// GET /api/areas/<id>/class/<key>, by key: {work, lecture, mine, transcript}.
    var works: [String: J] = [:]
    /// The readings free to get (GET /class-free: slow, so once), and those asked for.
    var free: [J]?
    var getting: [Int: String] = [:]
    @ObservationIgnored private var watching: Set<String> = []
    /// The classroom on the screen (for the self-test).
    static weak var shown: ClassRoom?

    init(id: String, area: J, course: J) {
        self.id = id
        self.area = area
        self.course = course
        let ls = course.a("lectures")
        let cur = course.o("next")?.i("n") ?? ls.last?.i("n") ?? 1
        lec = cur
        let lastDone = ls.last { $0.s("st") == "Done" }?.i("n")
        hw = "L\(lastDone ?? cur):homework"
    }

    var lectures: [J] { course.a("lectures") }
    var readings: [J] { course.a("readings") }
    /// Where I am: the next lecture, or the last once they're all watched.
    var cur: Int { course.o("next")?.i("n") ?? lectures.last?.i("n") ?? 1 }
    func lecture(_ n: Int?) -> J? { n.flatMap { n in lectures.first { $0.i("n") == n } } }
    func readings(for n: Int) -> [J] { readings.filter { $0.list("lectures").contains { ($0 as? NSNumber)?.intValue == n } } }
    func work(_ key: String) -> J? { works[key]?.o("work") }
    func data(_ key: String) -> J? { work(key)?.o("data") }
    func making(_ key: String) -> Bool { work(key)?.s("state") == "making" }
    func info(_ n: Int) -> J? { sum?.o("lectures")?.o(String(n)) }

    private var base: String { "/api/areas/\(API.enc(id))/class" }
    private func path(_ key: String) -> String { base + "/" + API.enc(key) }

    func loadSum() async { sum = try? await API.shared.json(base) }

    func load(_ key: String) async {
        guard let j = try? await API.shared.json(path(key)) else { return }
        works[key] = j
        if busy(key) { watch(key) }
    }

    /// Being made, or an answer being checked: looked for again every three seconds.
    func busy(_ key: String) -> Bool {
        guard let w = work(key) else { return false }
        if w.s("state") == "making" { return true }
        let q = w.o("answers")?.o("q")?.raw ?? [:]
        return q.values.contains { J($0)?.s("state") == "checking" }
    }

    func watch(_ key: String) {
        guard watching.insert(key).inserted else { return }
        Task { [weak self] in
            while let self, !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                guard let j = try? await API.shared.json(self.path(key)) else { continue }
                self.works[key] = j
                if !self.busy(key) { break }
            }
            self?.watching.remove(key)
            await self?.loadSum()
        }
    }

    func make(_ key: String) async {
        do {
            let j = J(try await API.shared.send("POST", path(key), ["make": true]))
            var raw = works[key]?.raw ?? [:]
            if let w = j?.o("work") { raw["work"] = w.raw }
            works[key] = J(raw)
            watch(key)
        } catch { AppModel.shared.say(error.localizedDescription) }
    }

    /// What a sheet needs: the row there, or made now.
    func made(_ key: String) async {
        await load(key)
        let w = work(key)
        if w == nil || (w?.o("data") == nil && w?.s("state") != "making") { await make(key) }
    }

    @discardableResult
    func post(_ key: String, _ body: [String: Any]) async -> J? {
        do { return J(try await API.shared.send("POST", path(key), body)) }
        catch { AppModel.shared.say(error.localizedDescription); return nil }
    }

    func reloadCourse() async {
        guard let j = try? await API.shared.json("/api/areas/" + API.enc(id)) else { return }
        area = j
        if let k = j.o("course") { course = k }
    }
}

/// A moment in a lecture, m:ss: it opens the lecture there.
struct Moment: View {
    @Environment(AppModel.self) private var model
    let lecture: J?
    let t: Double?
    var done: (() -> Void)? = nil
    var body: some View {
        if let t, let go = lecture?.s("go") {
            Button(VideoPlayer.clock(t)) { done?(); Learn.open(go: go + "/t:\(Int(t))", model) }
                .buttonStyle(.link)
                .font(.caption.monospacedDigit())
        }
    }
}

struct Classroom: View {
    @Environment(AppModel.self) private var model
    @State private var room: ClassRoom
    let reload: () async -> Void

    init(id: String, data: J, course: J, reload: @escaping () async -> Void) {
        _room = State(initialValue: ClassRoom(id: id, area: data, course: course))
        self.reload = reload
    }

    var body: some View {
        VStack(spacing: 0) {
            Picker("", selection: $room.tab) {
                Text("Syllabus").tag(ClassRoom.Tab.overview)
                Text("Notes").tag(ClassRoom.Tab.notes)
                Text("Readings").tag(ClassRoom.Tab.readings)
                Text("Homework").tag(ClassRoom.Tab.homework)
                Text("Ask").tag(ClassRoom.Tab.ask)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()
            .padding(.bottom, 12)
            Divider()
            Group {
                switch room.tab {
                case .overview: SyllabusTab(room: room)
                case .notes: NotesTab(room: room)
                case .readings: ReadingsTab(room: room)
                case .homework: HomeworkTab(room: room)
                case .ask: AskTab(room: room)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .task { ClassRoom.shown = room; await room.loadSum() }
    }
}

// MARK: Syllabus

struct SyllabusTab: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom

    var body: some View {
        HStack(alignment: .top, spacing: 20) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(room.lectures, id: \.self) { l in
                        let n = l.i("n") ?? 0
                        let finished = room.course.o("next") == nil
                        if room.open == n || (room.open == nil && !finished && room.cur == n) { openRow(l) } else { closedRow(l) }
                        Divider()
                    }
                }
                .padding(.vertical, 8)
            }
            ScrollView {
                VStack(alignment: .leading, spacing: 14) { about; mine; papers }
            }
            .frame(width: 280)
        }
        .padding(.horizontal, 28).padding(.top, 12)
    }

    private func bare(_ l: J) -> String { (l.s("title") ?? "").replacingOccurrences(of: "^\\d+\\.\\s*", with: "", options: .regularExpression) }
    private func done(_ l: J) -> Bool { l.s("st") == "Done" }
    private func when(_ l: J) -> String { done(l) ? "Watched" : (l.s("when") ?? "") }

    private func number(_ l: J) -> some View {
        Group {
            if done(l) { Image(systemName: "checkmark").foregroundStyle(Color.daf) } else { Text("\(l.i("n") ?? 0)").monospacedDigit().foregroundStyle(.secondary) }
        }
        .frame(width: 24, alignment: .trailing)
    }

    /// A reading's name: an essay's in quotes, a book's in italics.
    private func readingName(_ r: J) -> Text {
        let t = r.s("title") ?? ""
        let name = (r.s("in") ?? "").isEmpty ? Text(t).italic() : Text("“" + t + "”")
        if let by = r.s("by"), !by.isEmpty { return name + Text(" · " + by).foregroundColor(.secondary) }
        return name
    }

    private func chip(_ n: Int) -> String? {
        guard let h = room.info(n)?.o("homework") else { return nil }
        if let q = h.s("quiz") { return "Quiz " + q }
        return "\(h.i("answered") ?? 0) of \(h.i("of") ?? 0)"
    }

    private func closedRow(_ l: J) -> some View {
        let n = l.i("n") ?? 0
        let rs = room.readings(for: n).compactMap { $0.s("title") }.joined(separator: " · ")
        return Button { room.open = n } label: {
            HStack(spacing: 10) {
                number(l)
                VStack(alignment: .leading, spacing: 2) {
                    Text(bare(l)).lineLimit(1)
                    if !rs.isEmpty { Text(rs).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
                }
                Spacer()
                if let c = chip(n) { Text(c).font(.caption).padding(.horizontal, 6).padding(.vertical, 2).background(Capsule().fill(Color.secondary.opacity(0.12))) }
                Text([l.s("len"), when(l)].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(l.s("when") == "Today" && !done(l) ? Color.daf : .secondary)
            }
            .padding(.vertical, 8)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func openRow(_ l: J) -> some View {
        let n = l.i("n") ?? 0, rs = room.readings(for: n), info = room.info(n), h = info?.o("homework")
        let go = done(l) ? "Watch Again" : (l.d("pct") ?? 0) >= 1 ? "Continue" : "Watch"
        return VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                number(l)
                Text(bare(l)).font(.headline)
                Spacer()
                Text([l.s("len"), when(l)].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
            }
            if let a = l.s("about"), !a.isEmpty { Text(a).foregroundStyle(.secondary).padding(.leading, 34) }
            HStack(alignment: .top, spacing: 12) {
                if !rs.isEmpty {
                    box("Read") { ForEach(rs, id: \.self) { r in readingName(r).font(.callout) } }
                }
                box("After") {
                    if let h {
                        Text("\(h.i("answered") ?? 0) of \(h.i("of") ?? 0) questions")
                        Text("Quiz · " + (h.s("quiz") ?? "6"))
                    } else {
                        Text("3 questions")
                        Text("Quiz · 6")
                    }
                    Text(info?.b("notes") == true ? "Study notes" : "Study notes · to make")
                }
            }
            .padding(.leading, 34)
            HStack(spacing: 8) {
                Button(go) { Learn.open(go: l.s("go"), model) }.buttonStyle(.borderedProminent)
                if !rs.isEmpty { Button("Read First") { room.tab = .readings } }
                Button("Homework") { room.hw = "L\(n):homework"; room.tab = .homework }
                Button("Notes") { room.lec = n; room.tab = .notes }
            }
            .controlSize(.small)
            .padding(.leading, 34)
        }
        .padding(.vertical, 12)
    }

    private func box<C: View>(_ title: String, @ViewBuilder _ c: () -> C) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            c().font(.callout)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.secondary.opacity(0.07)))
    }

    private var about: some View {
        let k = room.course
        return TodayCard("About") {
            let text = (k.s("about") ?? "").isEmpty ? (room.area.o("area")?.s("goal") ?? "") : (k.s("about") ?? "")
            if !text.isEmpty { Text(text).font(.callout).foregroundStyle(.secondary) }
            fact("Lectures", "\(room.lectures.count)")
            fact("Texts", "\(room.readings.count)")
            if let e = k.o("exam") { fact("Final", "\(e.i("questions") ?? 20) questions · \(e.i("minutes") ?? 90) min") }
            HStack {
                if let u = k.s("url").flatMap(URL.init(string:)) { Link("Course Page", destination: u) }
                if let u = k.s("syllabus").flatMap(URL.init(string:)), u.scheme?.hasPrefix("http") == true { Link("Syllabus", destination: u) }
            }
            .font(.callout)
        }
    }

    private func fact(_ k: String, _ v: String) -> some View {
        HStack { Text(k).foregroundStyle(.secondary); Spacer(); Text(v) }.font(.callout)
    }

    private var mine: some View {
        let s = room.sum
        return TodayCard("My Work") {
            fact("Notes", "\(s?.i("notes") ?? 0)")
            fact("Highlights", "\(s?.i("highlights") ?? 0)")
            fact("Answers", (s?.s("answers")).flatMap { $0.isEmpty ? nil : $0 } ?? "—")
            fact("Quizzes", (s?.s("quizzes")).flatMap { $0.isEmpty ? nil : $0 } ?? "—")
        }
    }

    private var papers: some View {
        let after = room.sum?.list("paper_after").compactMap { ($0 as? NSNumber)?.intValue } ?? []
        return TodayCard {
            paper("Paper 1", "paper:1", room.sum?.o("papers")?.o("1"), after.first)
            if after.count > 1, after[0] != after[1] { paper("Paper 2", "paper:2", room.sum?.o("papers")?.o("2"), after[1]) }
            paper("Final", "final", room.sum?.o("final"), room.lectures.count)
        }
    }

    private func paper(_ name: String, _ key: String, _ st: J?, _ after: Int?) -> some View {
        let line = st?.s("state") == "making" ? "Making…" : st?.b("done") == true ? "Done" : st != nil ? "Ready" : "After lecture \(after ?? 0)"
        return Button { room.hw = key; room.tab = .homework } label: {
            HStack {
                VStack(alignment: .leading, spacing: 1) {
                    Text(name)
                    Text(line).font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

// MARK: Notes

struct NotesTab: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom

    private var key: String { "L\(room.lec):notes" }

    var body: some View {
        HStack(alignment: .top, spacing: 18) {
            List(selection: Binding(get: { room.lec }, set: { if let n = $0 { room.lec = n } })) {
                ForEach(room.lectures, id: \.self) { l in
                    let n = l.i("n") ?? 0
                    HStack {
                        Text(l.s("title") ?? "").lineLimit(2)
                        Spacer()
                        if room.info(n)?.b("notes") == true { Image(systemName: "checkmark").foregroundStyle(Color.daf).font(.caption) }
                    }
                    .tag(n)
                }
            }
            .frame(width: 230)
            ScrollView { notes.frame(maxWidth: .infinity, alignment: .leading).padding(.vertical, 12) }
            ScrollView { mine.padding(.vertical, 12) }.frame(width: 250)
        }
        .padding(.leading, 12).padding(.trailing, 28)
        .task(id: room.lec) { await room.load(key) }
    }

    @ViewBuilder private var notes: some View {
        let g = room.works[key], w = room.work(key), d = room.data(key), l = room.lecture(room.lec)
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Study notes · " + (l?.s("title") ?? "")).font(.headline)
                Spacer()
                if d != nil { Button("Again") { Task { await room.make(key) } }.controlSize(.small).disabled(room.making(key)) }
            }
            if g == nil { ProgressView() }
            else if g?.b("transcript") == false { Text("No transcript yet").foregroundStyle(.secondary) }
            else if let d {
                if room.making(key) { Text("Making again…").foregroundStyle(.secondary) }
                Text("Key ideas").font(.subheadline.weight(.semibold))
                ForEach(Array(d.a("ideas").enumerated()), id: \.offset) { _, x in
                    HStack(alignment: .firstTextBaseline) {
                        Text("•")
                        Text(x.s("text") ?? "").fixedSize(horizontal: false, vertical: true)
                        Moment(lecture: l, t: x.d("t"))
                    }
                }
                let terms = d.a("terms")
                if !terms.isEmpty {
                    Text("Terms").font(.subheadline.weight(.semibold)).padding(.top, 4)
                    ForEach(Array(terms.enumerated()), id: \.offset) { _, x in
                        HStack(alignment: .firstTextBaseline) {
                            (Text(x.s("term") ?? "").bold() + Text(" — " + (x.s("def") ?? ""))).fixedSize(horizontal: false, vertical: true)
                            Moment(lecture: l, t: x.d("t"))
                        }
                    }
                    let uncarded = terms.filter { $0.s("card") == nil && $0.i("card") == nil }.count
                    if uncarded > 0 {
                        Button("Flashcards · \(uncarded)") {
                            Task {
                                if let r = await room.post(key, ["cards": true]) { model.say("\(r.i("made") ?? 0) in Review") }
                                await room.load(key)
                            }
                        }
                    } else {
                        Text("In Review · \(terms.count)").font(.caption).padding(.horizontal, 8).padding(.vertical, 3).background(Capsule().fill(Color.secondary.opacity(0.12)))
                    }
                }
            } else if room.making(key) {
                HStack { ProgressView().controlSize(.small); Text("Reading the lecture…").foregroundStyle(.secondary) }
            } else {
                if let e = w?.s("error"), !e.isEmpty { Text(e).foregroundStyle(.secondary) }
                Button("Make Study Notes") { Task { await room.make(key) } }.buttonStyle(.borderedProminent)
            }
        }
    }

    private var mine: some View {
        let l = room.lecture(room.lec), m = room.works[key]?.a("mine").sorted { ($0.d("t") ?? 0) < ($1.d("t") ?? 0) } ?? []
        return TodayCard("Mine", accessory: { if let go = l?.s("go") { Button("Open") { Learn.open(go: go, model) }.buttonStyle(.link).font(.caption) } }) {
            if m.isEmpty { Text("Nothing yet").foregroundStyle(.secondary).font(.callout) }
            ForEach(Array(m.enumerated()), id: \.offset) { _, h in
                VStack(alignment: .leading, spacing: 3) {
                    Moment(lecture: l, t: h.d("t"))
                    if let n = h.s("note"), !n.isEmpty { Text(n).font(.callout) }
                    Text(h.s("text") ?? "").font(.callout).foregroundStyle(.secondary).lineLimit(4)
                }
            }
        }
    }
}

// MARK: Readings

struct ReadingsTab: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom
    @State private var kindleBusy = false

    var body: some View {
        HStack(alignment: .top, spacing: 20) {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    if room.readings.isEmpty { Text("No reading list").foregroundStyle(.secondary) }
                    let tied = room.lectures.filter { !room.readings(for: $0.i("n") ?? 0).isEmpty }
                    ForEach(tied, id: \.self) { l in
                        let n = l.i("n") ?? 0
                        group("For lecture \(n) · " + ((l.s("title") ?? "").replacingOccurrences(of: "^\\d+\\.\\s*", with: "", options: .regularExpression)),
                              l.s("st") == "Done" ? "Watched" : (l.s("when") ?? ""), room.readings(for: n), now: n == room.cur)
                    }
                    let loose = room.readings.filter { $0.list("lectures").isEmpty }
                    if !loose.isEmpty { group(tied.isEmpty ? "Readings" : "For the course", "", loose, now: false) }
                }
                .padding(.vertical, 12)
            }
            ScrollView { VStack(alignment: .leading, spacing: 14) { all; kindle } .padding(.vertical, 12) }.frame(width: 270)
        }
        .padding(.horizontal, 28)
        .task { if room.free == nil { room.free = (try? await API.shared.json("/api/areas/\(API.enc(room.id))/class-free"))?.a("free") ?? [] } }
    }

    private func group(_ head: String, _ when: String, _ rs: [J], now: Bool) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(head).font(.headline).foregroundStyle(now ? Color.daf : .primary)
                if !when.isEmpty { Text(when).font(.caption).foregroundStyle(.secondary) }
            }
            ForEach(rs, id: \.self) { r in row(r) }
        }
    }

    private func index(_ r: J) -> Int? { room.readings.firstIndex { $0 == r } }

    private func row(_ r: J) -> some View {
        let book = r.o("book")
        let sub = [r.s("by"), (r.s("in") ?? "").isEmpty ? nil : "in " + (r.s("in") ?? ""), r.list("lectures").isEmpty ? r.s("note") : nil]
            .compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
        let i = index(r), fr = i.flatMap { i in room.free?.first { $0.i("i") == i } }
        return HStack(spacing: 10) {
            Cover(path: book?.s("pic"), title: r.s("title") ?? "").frame(width: 34, height: 48).clipShape(RoundedRectangle(cornerRadius: 4))
            VStack(alignment: .leading, spacing: 2) {
                Text(r.s("title") ?? "").lineLimit(2)
                if !sub.isEmpty { Text(sub).font(.caption).foregroundStyle(.secondary).lineLimit(2) }
            }
            Spacer()
            Group {
                if let book {
                    Button(book.s("st") == "New" ? "In Daf" : (book.s("st") ?? "In Daf")) { Learn.open(go: book.s("go"), model) }
                } else if let u = r.s("url").flatMap(URL.init(string:)), !(r.s("url") ?? "").isEmpty {
                    Button("Open") { NSWorkspace.shared.open(u) }
                } else if let fr, let i {
                    Button(room.getting[i] ?? "Get") { Task { await get(fr, i) } }.disabled(room.getting[i] != nil)
                } else {
                    Button("Find") { model.paletteSeed = r.s("find") ?? r.s("title"); model.sheet = .palette }
                }
            }
            .controlSize(.small)
        }
        .padding(.vertical, 3)
    }

    @discardableResult
    private func get(_ f: J, _ i: Int) async -> Bool {
        room.getting[i] = "Getting…"
        do {
            try await API.shared.send("POST", "/api/free/add", ["source": f.s("source") ?? "", "id": f.s("id") ?? "", "title": f.s("title") ?? "", "author": f.s("author") ?? ""])
            room.getting[i] = "Coming"
            return true
        } catch {
            // Daf has it already: as good as got
            if (error as? APIError)?.status == 409 || error.localizedDescription.range(of: "already|have it", options: [.regularExpression, .caseInsensitive]) != nil {
                room.getting[i] = "Coming"; return true
            }
            room.getting[i] = nil
            model.say(error.localizedDescription)
            return false
        }
    }

    private var all: some View {
        let rs = room.readings, have = rs.filter { $0.o("book") != nil }.count
        let urls = rs.filter { $0.o("book") == nil && !($0.s("url") ?? "").isEmpty }.count
        let free = room.free?.count
        return TodayCard("All \(rs.count)") {
            HStack { Text("In Daf").foregroundStyle(.secondary); Spacer(); Text("\(have)") }
            HStack { Text("Free").foregroundStyle(.secondary); Spacer(); Text(free.map(String.init) ?? "…") }
            HStack { Text("To find").foregroundStyle(.secondary); Spacer(); Text("\(max(0, rs.count - have - (free ?? 0) - urls))") }
            if let fs = room.free, !fs.isEmpty {
                Button("Get the Free Ones") {
                    Task {
                        var n = 0
                        for f in fs { if let i = f.i("i"), room.getting[i] == nil, await get(f, i) { n += 1 } }
                        if n > 0 { model.say("\(n) on the way to Books") }
                    }
                }
                .controlSize(.small)
            }
        }
        .font(.callout)
    }

    private var kindle: some View {
        TodayCard("To the Kindle") {
            Toggle("Each lecture’s reading, the day before", isOn: Binding(get: { room.course.b("kindle") }, set: { on in Task { await setKindle(on) } }))
                .disabled(kindleBusy)
        }
        .font(.callout)
    }

    private func setKindle(_ on: Bool) async {
        kindleBusy = true
        defer { kindleBusy = false }
        var raw = room.course.raw
        raw["kindle"] = on
        room.course = J(raw)
        do {
            let r = J(try await API.shared.send("PUT", "/api/areas/\(API.enc(room.id))/kindle", ["on": on]))
            let n = r?.i("sent") ?? 0
            if n > 0 { model.say(n == 1 ? "One reading to the Kindle" : "\(n) readings to the Kindle") }
        } catch {
            raw["kindle"] = !on
            room.course = J(raw)
            model.say(error.localizedDescription)
        }
    }
}

// MARK: Homework

struct HomeworkTab: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom
    @State private var drafts: [String: String] = [:]
    @State private var picked: [String: Int] = [:]
    @State private var why: [String: J] = [:]
    @State private var newQuiz = false

    private var key: String { room.hw }
    private var lecN: Int? { key.hasPrefix("L") ? Int(key.dropFirst().prefix { $0.isNumber }) : nil }

    var body: some View {
        HStack(alignment: .top, spacing: 18) {
            List(selection: Binding(get: { room.hw }, set: { if let k = $0 { room.hw = k } })) {
                ForEach(room.lectures, id: \.self) { l in
                    let n = l.i("n") ?? 0, h = room.info(n)?.o("homework")
                    VStack(alignment: .leading, spacing: 1) {
                        Text(l.s("title") ?? "").lineLimit(1)
                        Text(h.map { "\($0.i("answered") ?? 0) of \($0.i("of") ?? 0)" + ($0.s("quiz").map { " · quiz " + $0 } ?? "") }
                             ?? (l.s("st") == "Done" ? "To make" : (l.s("when") ?? "")))
                            .font(.caption).foregroundStyle(.secondary)
                    }
                    .tag("L\(n):homework")
                }
                let after = room.sum?.list("paper_after").compactMap { ($0 as? NSNumber)?.intValue } ?? []
                ForEach([("Paper 1", "paper:1", after.first), ("Paper 2", "paper:2", after.count > 1 ? after[1] : nil), ("Final", "final", room.lectures.count)], id: \.1) { name, k, n in
                    if k != "paper:2" || (after.count > 1 && after[0] != after[1]) {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(name)
                            if let n { Text("after lecture \(n)").font(.caption).foregroundStyle(.secondary) }
                        }
                        .tag(k)
                    }
                }
            }
            .frame(width: 240)
            ScrollView { page.frame(maxWidth: 720, alignment: .leading).padding(.vertical, 12) }
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.leading, 12).padding(.trailing, 28)
        .task(id: key) { await room.load(key) }
    }

    private var title: String {
        if let n = lecN { return "After lecture \(n) · " + ((room.lecture(n)?.s("title") ?? "").replacingOccurrences(of: "^\\d+\\.\\s*", with: "", options: .regularExpression)) }
        return key == "final" ? "Final" : "Paper " + (key.split(separator: ":").last.map(String.init) ?? "")
    }

    @ViewBuilder private var page: some View {
        let g = room.works[key], w = room.work(key), d = room.data(key)
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text(title).font(.title3.weight(.semibold))
                Spacer()
                if d != nil { Button("Again") { Task { await room.make(key) } }.controlSize(.small).disabled(room.making(key)) }
            }
            if g == nil { ProgressView() }
            else if lecN != nil, g?.b("transcript") == false { Text("No transcript yet").foregroundStyle(.secondary) }
            else if let d, let w {
                if key.hasPrefix("paper") { paper(d, w) }
                questions(d, w)
                quiz(d, w)
            } else if room.making(key) {
                HStack { ProgressView().controlSize(.small); Text(lecN != nil ? "Reading the lecture…" : "Writing it…").foregroundStyle(.secondary) }
            } else {
                if let e = w?.s("error"), !e.isEmpty { Text(e).foregroundStyle(.secondary) }
                Button(lecN != nil ? "Make the Homework" : key == "final" ? "Make the Final" : "Make the Paper") { Task { await room.make(key) } }
                    .buttonStyle(.borderedProminent)
            }
        }
    }

    private func answer(_ w: J, _ i: Int) -> J? { w.o("answers")?.o("q")?.o(String(i)) }

    private func verdict(_ a: J?, moment: Bool) -> some View {
        Group {
            switch a?.s("state") {
            case "checking": Text("Checking…").foregroundStyle(.secondary)
            case "checked":
                VStack(alignment: .leading, spacing: 4) {
                    Text(["good": "Good", "almost": "Almost", "not yet": "Not yet"][a?.s("verdict") ?? ""] ?? (a?.s("verdict") ?? "")).fontWeight(.semibold)
                        .foregroundStyle(a?.s("verdict") == "good" ? Color.green : a?.s("verdict") == "almost" ? Color.orange : Color.red)
                    if let f = a?.s("feedback") { Text(f).fixedSize(horizontal: false, vertical: true) }
                    if moment { Moment(lecture: room.lecture(lecN), t: a?.d("t")) }
                }
            case "error": Text(a?.s("error") ?? "That didn't work").foregroundStyle(.secondary)
            default: EmptyView()
            }
        }
        .font(.callout)
    }

    @ViewBuilder private func questions(_ d: J, _ w: J) -> some View {
        let qs = d.a("questions")
        ForEach(Array(qs.enumerated()), id: \.offset) { i, q in
            let a = answer(w, i), dk = key + "#\(i)"
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline) {
                    Text("\(i + 1). " + (q.s("q") ?? "")).fixedSize(horizontal: false, vertical: true)
                    Moment(lecture: room.lecture(lecN), t: q.d("t"))
                }
                TextEditor(text: Binding(get: { drafts[dk] ?? a?.s("text") ?? "" }, set: { drafts[dk] = $0 }))
                    .font(.body).frame(minHeight: 80).scrollContentBackground(.hidden)
                    .padding(6).background(RoundedRectangle(cornerRadius: 6).fill(Color.secondary.opacity(0.08)))
                    .accessibilityLabel("Answer \(i + 1)")
                HStack {
                    Button("Check") { Task { await check(i, drafts[dk] ?? a?.s("text") ?? "") } }
                        .disabled(a?.s("state") == "checking")
                    Spacer()
                }
                .controlSize(.small)
                verdict(a, moment: true)
            }
        }
    }

    @ViewBuilder private func paper(_ d: J, _ w: J) -> some View {
        let a = answer(w, 0), dk = key + "#0"
        let text = drafts[dk] ?? a?.s("text") ?? ""
        let uses = d.list("uses").compactMap { ($0 as? NSNumber)?.intValue }.map(String.init).joined(separator: ", ")
        Text(d.s("prompt") ?? "").fixedSize(horizontal: false, vertical: true)
        Text("\(d.i("words") ?? 800) words" + (uses.isEmpty ? "" : " · lectures " + uses)).font(.caption).foregroundStyle(.secondary)
        TextEditor(text: Binding(get: { text }, set: { drafts[dk] = $0 }))
            .font(.body).frame(minHeight: 260).scrollContentBackground(.hidden)
            .padding(6).background(RoundedRectangle(cornerRadius: 6).fill(Color.secondary.opacity(0.08)))
        HStack {
            Button("Check") { Task { await check(0, text) } }.disabled(a?.s("state") == "checking")
            Text("\(text.split { $0.isWhitespace }.count) words").font(.caption).foregroundStyle(.secondary)
            Spacer()
        }
        .controlSize(.small)
        verdict(a, moment: false)
    }

    @ViewBuilder private func quiz(_ d: J, _ w: J) -> some View {
        let qs = d.a("quiz")
        if !qs.isEmpty {
            let chosen = { (i: Int) -> Int? in picked[key + "#\(i)"] ?? w.o("answers")?.o("quiz")?.i(String(i)) }
            let answered = qs.indices.filter { chosen($0) != nil }
            let right = answered.filter { chosen($0) == qs[$0].i("answer") }.count
            HStack {
                Text("Quiz").font(.headline)
                Text("\(right) of \(answered.count)").foregroundStyle(.secondary)
                Spacer()
                if lecN != nil {
                    Button(newQuiz ? "Making…" : "New Quiz") {
                        Task {
                            newQuiz = true
                            await room.post(key, ["new_quiz": true])
                            for k in picked.keys where k.hasPrefix(key + "#") { picked[k] = nil }
                            await room.load(key)
                            newQuiz = false
                        }
                    }
                    .controlSize(.small)
                    .disabled(newQuiz)
                }
            }
            .padding(.top, 8)
            ForEach(Array(qs.enumerated()), id: \.offset) { i, q in
                let c = chosen(i), ans = q.i("answer")
                VStack(alignment: .leading, spacing: 6) {
                    Text("\(i + 1). " + (q.s("q") ?? "")).fixedSize(horizontal: false, vertical: true)
                    ForEach(Array(q.strings("options").enumerated()), id: \.offset) { j, o in
                        Button { Task { await pick(i, j) } } label: {
                            HStack {
                                Text(o).fixedSize(horizontal: false, vertical: true)
                                Spacer()
                                if c != nil, j == ans { Image(systemName: "checkmark").foregroundStyle(.green) }
                                else if c == j { Image(systemName: "xmark").foregroundStyle(.red) }
                            }
                            .padding(8)
                            .background(RoundedRectangle(cornerRadius: 6).fill(c != nil && j == ans ? Color.green.opacity(0.12) : c == j ? Color.red.opacity(0.12) : Color.secondary.opacity(0.07)))
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .disabled(c != nil)
                    }
                    if c != nil {
                        HStack(alignment: .firstTextBaseline) {
                            Text(why[key + "#\(i)"]?.s("why") ?? q.s("why") ?? "").font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                            Moment(lecture: room.lecture(q.i("lecture") ?? lecN ?? room.cur), t: why[key + "#\(i)"]?.d("t") ?? q.d("t"))
                        }
                    }
                }
            }
        }
    }

    private func check(_ i: Int, _ text: String) async {
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        if let r = await room.post(key, ["answer": i, "text": text]), let w = r.o("work") {
            var raw = room.works[key]?.raw ?? [:]
            raw["work"] = w.raw
            room.works[key] = J(raw)
            room.watch(key)
        }
    }

    private func pick(_ i: Int, _ j: Int) async {
        picked[key + "#\(i)"] = j
        if let r = await room.post(key, ["quiz": i, "choice": j]) { why[key + "#\(i)"] = r }
        await room.loadSum()
    }
}

// MARK: Ask, and Make

struct AskTab: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom
    @State private var q = ""
    @State private var upTo = false
    @State private var sheet: String?
    @State private var cardsBusy = false

    private var chat: [J] { room.area.a("chat") }

    var body: some View {
        HStack(alignment: .top, spacing: 20) {
            VStack(alignment: .leading, spacing: 10) {
                Picker("", selection: $upTo) {
                    Text("Up to where I am").tag(true)
                    Text("All lectures").tag(false)
                }
                .pickerStyle(.segmented).labelsHidden().fixedSize()
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        ForEach(chat.reversed(), id: \.self) { c in answer(c) }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                HStack {
                    TextField("Ask", text: $q).textFieldStyle(.roundedBorder).onSubmit { Task { await ask() } }
                    Button("Ask") { Task { await ask() } }.disabled(q.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
            make.frame(width: 280)
        }
        .padding(.horizontal, 28).padding(.vertical, 12)
        .onAppear { upTo = UserDefaults.standard.bool(forKey: "lnupto." + room.id) }
        .onChange(of: upTo) { _, v in UserDefaults.standard.set(v, forKey: "lnupto." + room.id) }
        .task { await follow() }
        .sheet(item: Binding(get: { sheet.map(SheetKey.init) }, set: { sheet = $0?.id })) { s in
            MakeSheet(room: room, what: s.id) { sheet = nil }.environment(model)
        }
    }

    struct SheetKey: Identifiable { let id: String }

    private func answer(_ c: J) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text(c.s("q") ?? "").fontWeight(.semibold)
                Spacer()
                Button { Task { await drop(c) } } label: { Image(systemName: "xmark") }.buttonStyle(.borderless).help("Remove")
            }
            switch c.s("state") {
            case "asking": HStack { ProgressView().controlSize(.small); Text("Thinking…").foregroundStyle(.secondary) }
            case "error": Text(c.s("error") ?? "That didn't work").foregroundStyle(.secondary)
            default:
                ForEach(Array(c.a("paras").enumerated()), id: \.offset) { _, p in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(p.s("text") ?? "").fixedSize(horizontal: false, vertical: true)
                        let from = p.a("from")
                        if !from.isEmpty {
                            Flow(spacing: 6) {
                                ForEach(Array(from.enumerated()), id: \.offset) { _, f in
                                    Button(f.s("label") ?? "") { Learn.open(go: f.s("go"), model) }.buttonStyle(.link).font(.caption)
                                }
                            }
                        }
                    }
                }
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10).fill(Color.secondary.opacity(0.06)))
    }

    /// The lectures after where I am are left out when Up to where I am is on.
    private var refs: [String] {
        guard upTo else { return [] }
        let later = Set(room.lectures.filter { ($0.i("n") ?? 0) > room.cur }.compactMap { $0.s("ref") })
        guard !later.isEmpty else { return [] }
        return room.area.a("sources").compactMap { $0.s("ref") }.filter { !later.contains($0) }
    }

    private func ask() async {
        let text = q.trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else { return }
        q = ""
        do {
            try await API.shared.send("POST", "/api/areas/\(API.enc(room.id))/ask", ["q": text, "anywhere": false, "refs": refs])
            await room.reloadCourse()
            await follow()
        } catch { model.say(error.localizedDescription) }
    }

    private func drop(_ c: J) async {
        guard let cid = c.s("id") else { return }
        do {
            try await API.shared.send("DELETE", "/api/areas/\(API.enc(room.id))/ask/\(API.enc(cid))", nil)
            await room.reloadCourse()
        } catch { model.say(error.localizedDescription) }
    }

    /// An answer on its way: looked for every three and a half seconds.
    private func follow() async {
        while !Task.isCancelled, chat.contains(where: { $0.s("state") == "asking" }) {
            try? await Task.sleep(nanoseconds: 3_500_000_000)
            await room.reloadCourse()
        }
    }

    private var make: some View {
        let cur = room.cur, total = room.lectures.count
        let upto = cur == 1 ? "Lecture 1" : "Lectures 1–\(cur)"
        return TodayCard("Make") {
            makeButton("Study guide", upto) { sheet = "guide" }
            makeButton("Flashcards", cardsBusy ? "Making…" : "To Review") { Task { await cards() } }
            makeButton("Quiz", "10 questions") { sheet = "quiz" }
            makeButton("Listen", upto) { sheet = "listen" }
            makeButton("Timeline", total == 1 ? "Lecture 1" : "Lectures 1–\(total)") { sheet = "timeline" }
            if total > 1 { makeButton("Compare", "Two lectures") { sheet = "compare" } }
        }
    }

    private func makeButton(_ title: String, _ sub: String, _ go: @escaping () -> Void) -> some View {
        Button(action: go) {
            HStack {
                VStack(alignment: .leading, spacing: 1) {
                    Text(title)
                    Text(sub).font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.caption).foregroundStyle(.secondary)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private func cards() async {
        cardsBusy = true
        defer { cardsBusy = false }
        var n = 0
        for l in room.lectures where (l.i("n") ?? 0) <= room.cur {
            if let r = try? J(await API.shared.send("POST", "/api/areas/\(API.enc(room.id))/class/" + API.enc("L\(l.i("n") ?? 0):notes"), ["cards": true])) {
                n += r.i("made") ?? 0
            }
        }
        model.say(n > 0 ? "\(n) in Review" : "No new terms")
    }
}

/// Make's sheets: Study guide, Quiz (mixed), Listen, Timeline and Compare.
struct MakeSheet: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom
    let what: String
    let close: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            switch what {
            case "guide": StudyGuide(room: room, close: close)
            case "quiz": MixedQuiz(room: room, close: close)
            case "listen": ListenSheet(room: room)
            case "timeline": TimelineSheet(room: room, close: close)
            default: CompareSheet(room: room, close: close)
            }
            HStack { Spacer(); Button("Close") { close() }.keyboardShortcut(.cancelAction) }
        }
        .padding(20)
        .frame(width: what == "compare" ? 860 : 620, height: 620)
    }
}

/// Study guide: each lecture's study notes up to where I am, on one page (made here from the notes).
struct StudyGuide: View {
    let room: ClassRoom
    let close: () -> Void
    @State private var loaded = false

    var body: some View {
        Text("Study guide").font(.title2.weight(.semibold))
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                let ns = room.lectures.filter { ($0.i("n") ?? 0) <= room.cur }
                let made = ns.filter { room.data("L\($0.i("n") ?? 0):notes") != nil }
                if loaded && made.isEmpty { Text("No study notes yet").foregroundStyle(.secondary) }
                if !loaded { ProgressView() }
                ForEach(made, id: \.self) { l in
                    let d = room.data("L\(l.i("n") ?? 0):notes")
                    VStack(alignment: .leading, spacing: 6) {
                        Text(l.s("title") ?? "").font(.headline)
                        ForEach(Array((d?.a("ideas") ?? []).enumerated()), id: \.offset) { _, x in
                            HStack(alignment: .firstTextBaseline) { Text("•"); Text(x.s("text") ?? "").fixedSize(horizontal: false, vertical: true); Moment(lecture: l, t: x.d("t"), done: close) }
                        }
                        let terms = (d?.a("terms") ?? []).compactMap { $0.s("term") }
                        if !terms.isEmpty { Text("Terms: " + terms.joined(separator: ", ")).font(.callout).foregroundStyle(.secondary) }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task {
            for l in room.lectures where (l.i("n") ?? 0) <= room.cur { await room.load("L\(l.i("n") ?? 0):notes") }
            loaded = true
        }
    }
}

/// A mixed quiz: ten questions from the lectures' quizzes up to where I am, shuffled; nothing is kept.
struct MixedQuiz: View {
    let room: ClassRoom
    let close: () -> Void
    @State private var qs: [(n: Int, q: J)]?
    @State private var picked: [Int: Int] = [:]

    var body: some View {
        Text("Quiz").font(.title2.weight(.semibold))
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                if let qs {
                    if qs.isEmpty { Text("No quizzes yet").foregroundStyle(.secondary) }
                    let right = picked.filter { qs[$0.key].q.i("answer") == $0.value }.count
                    if !picked.isEmpty { Text("\(right) of \(picked.count)").foregroundStyle(.secondary) }
                    ForEach(Array(qs.enumerated()), id: \.offset) { i, x in
                        let c = picked[i], ans = x.q.i("answer")
                        VStack(alignment: .leading, spacing: 6) {
                            Text("\(i + 1). " + (x.q.s("q") ?? "") + " · \(x.n)").fixedSize(horizontal: false, vertical: true)
                            ForEach(Array(x.q.strings("options").enumerated()), id: \.offset) { j, o in
                                Button { picked[i] = j } label: {
                                    HStack { Text(o); Spacer(); if c != nil, j == ans { Image(systemName: "checkmark").foregroundStyle(.green) } else if c == j { Image(systemName: "xmark").foregroundStyle(.red) } }
                                        .padding(8)
                                        .background(RoundedRectangle(cornerRadius: 6).fill(c != nil && j == ans ? Color.green.opacity(0.12) : c == j ? Color.red.opacity(0.12) : Color.secondary.opacity(0.07)))
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .disabled(c != nil)
                            }
                            if c != nil {
                                HStack(alignment: .firstTextBaseline) {
                                    Text(x.q.s("why") ?? "").font(.callout).foregroundStyle(.secondary)
                                    Moment(lecture: room.lecture(x.n), t: x.q.d("t"), done: close)
                                }
                            }
                        }
                    }
                } else { ProgressView() }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task {
            var pool: [(n: Int, q: J)] = []
            for l in room.lectures where (l.i("n") ?? 0) <= room.cur {
                let n = l.i("n") ?? 0, k = "L\(n):homework"
                await room.load(k)
                pool += (room.data(k)?.a("quiz") ?? []).map { (n, $0) }
            }
            qs = Array(pool.shuffled().prefix(10))
        }
    }
}

/// Listen: a spoken recap of the lectures up to where I am (Kokoro on the server), played in Daf's player
/// with a chapter for each part; the paragraph being said is lit, and a click plays from it.
struct ListenSheet: View {
    @Environment(AppModel.self) private var model
    let room: ClassRoom
    @State private var player = Player.shared

    private var key: String { "listen:\(room.cur)" }

    var body: some View {
        let d = room.data(key), w = room.work(key)
        HStack {
            Text("Listen").font(.title2.weight(.semibold))
            Spacer()
            if d != nil { Button("Again") { Task { await room.make(key) } }.disabled(room.making(key)) }
        }
        if let d {
            let item = recap(d), mine = player.cur?.id == item.id
            HStack {
                Button(mine && player.playing ? "Pause" : "Play") { if mine { player.toggle() } else { player.play(item) } }.buttonStyle(.borderedProminent)
                Text((room.cur == 1 ? "Lecture 1" : "Lectures 1–\(d.i("upto") ?? room.cur)") + " · \(Int(((d.d("seconds") ?? 0) / 60).rounded())) min").foregroundStyle(.secondary)
            }
            ScrollViewReader { sv in
                ScrollView {
                    VStack(alignment: .leading, spacing: 10) {
                        ForEach(Array(d.a("parts").enumerated()), id: \.offset) { pi, p in
                            Text(p.s("title") ?? "").font(.headline).padding(.top, 6)
                            ForEach(Array(p.list("lines").enumerated()), id: \.offset) { li, ln in
                                let x = ln as? [Any] ?? [], a = (x.first as? NSNumber)?.doubleValue ?? 0, b = (x.count > 1 ? x[1] as? NSNumber : nil)?.doubleValue ?? a
                                let lit = mine && player.time >= a && player.time < b + 0.4
                                Button { if mine { player.seek(a); if !player.playing { player.toggle() } } else { player.play(item, at: a) } } label: {
                                    Text(x.count > 2 ? (x[2] as? String ?? "") : "").fixedSize(horizontal: false, vertical: true)
                                        .padding(6)
                                        .frame(maxWidth: .infinity, alignment: .leading)
                                        .background(RoundedRectangle(cornerRadius: 6).fill(lit ? Color.daf.opacity(0.15) : Color.clear))
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .id("\(pi).\(li)")
                                .onChange(of: lit) { _, on in if on, player.playing { withAnimation { sv.scrollTo("\(pi).\(li)", anchor: .center) } } }
                            }
                        }
                    }
                }
            }
        } else if room.making(key) || w == nil {
            HStack { ProgressView().controlSize(.small); Text("Making the recap…").foregroundStyle(.secondary) }
            Spacer()
        } else {
            Text(w?.s("error") ?? "").foregroundStyle(.secondary)
            Button("Again") { Task { await room.make(key) } }
            Spacer()
        }
        Color.clear.frame(height: 0).task { await room.made(key) }
    }

    private func recap(_ d: J) -> Player.Item {
        let file = d.s("file") ?? "", secs = d.d("seconds") ?? 0, upto = d.i("upto") ?? room.cur
        let url = "/api/areas/\(API.enc(room.id))/class/\(API.enc(key))/audio?v=" + (file.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? file)
        return Player.Item(id: "recap:\(room.id):\(file)", kind: "recap", title: upto == 1 ? "Recap · lecture 1" : "Recap · lectures 1–\(upto)",
                           sub: room.area.o("area")?.s("name") ?? "", art: room.course.s("poster"),
                           tracks: [Player.Track(url: url, start: 0, dur: secs)], duration: secs,
                           chapters: d.a("parts").map { Player.Chapter(t: $0.d("start") ?? 0, title: $0.s("title") ?? "") },
                           open: "#learn/" + room.id)
    }
}

/// Timeline: what happened when, across the course, each with its lecture (→ that lecture's notes).
struct TimelineSheet: View {
    let room: ClassRoom
    let close: () -> Void

    var body: some View {
        let d = room.data("timeline"), w = room.work("timeline")
        HStack {
            Text("Timeline").font(.title2.weight(.semibold))
            Spacer()
            if d != nil { Button("Again") { Task { await room.make("timeline") } }.disabled(room.making("timeline")) }
        }
        if let d {
            ScrollView {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(Array(d.a("events").enumerated()), id: \.offset) { _, e in
                        HStack(alignment: .firstTextBaseline, spacing: 12) {
                            Text(e.s("when") ?? "").font(.callout.weight(.semibold)).frame(width: 110, alignment: .leading)
                            VStack(alignment: .leading, spacing: 2) {
                                if let who = e.s("who"), !who.isEmpty { Text(who).fontWeight(.semibold) }
                                Text(e.s("what") ?? "").fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer()
                            if let n = e.i("lecture") {
                                Button("Lecture \(n)") { room.lec = n; room.tab = .notes; close() }.controlSize(.small)
                            }
                        }
                        Divider()
                    }
                }
            }
        } else if room.making("timeline") || w == nil {
            HStack { ProgressView().controlSize(.small); Text("Making the timeline…").foregroundStyle(.secondary) }
            Spacer()
        } else {
            Text(w?.s("error") ?? "").foregroundStyle(.secondary)
            Button("Again") { Task { await room.make("timeline") } }
            Spacer()
        }
        Color.clear.frame(height: 0).task { await room.made("timeline") }
    }
}

/// Compare: two lectures side by side, question by question, and where they agree and where they part.
struct CompareSheet: View {
    let room: ClassRoom
    let close: () -> Void
    @State private var a = 1
    @State private var b = 2

    private var key: String { "compare:\(min(a, b))-\(max(a, b))" }

    var body: some View {
        let d = room.data(key)
        Text("Compare").font(.title2.weight(.semibold))
        HStack {
            picker("First lecture", $a)
            picker("Second lecture", $b)
            Button(d != nil ? "Again" : "Compare") { Task { await room.make(key) } }
                .buttonStyle(.borderedProminent)
                .disabled(room.making(key) || a == b)
        }
        if let d {
            let la = d.o("a"), lb = d.o("b")
            let lecA = room.lecture(la?.i("n")), lecB = room.lecture(lb?.i("n"))
            ScrollView {
                Grid(alignment: .topLeading, horizontalSpacing: 14, verticalSpacing: 10) {
                    GridRow {
                        Text("")
                        head(la)
                        head(lb)
                    }
                    Divider().gridCellColumns(3)
                    ForEach(Array(d.a("rows").enumerated()), id: \.offset) { _, r in
                        GridRow {
                            Text(r.s("point") ?? "").fontWeight(.semibold).frame(maxWidth: 180, alignment: .leading)
                            VStack(alignment: .leading, spacing: 3) { Text(r.s("a") ?? "").fixedSize(horizontal: false, vertical: true); Moment(lecture: lecA, t: r.d("ta"), done: close) }
                            VStack(alignment: .leading, spacing: 3) { Text(r.s("b") ?? "").fixedSize(horizontal: false, vertical: true); Moment(lecture: lecB, t: r.d("tb"), done: close) }
                        }
                        Divider().gridCellColumns(3)
                    }
                }
                VStack(alignment: .leading, spacing: 6) {
                    if let s = d.s("agree"), !s.isEmpty { Text("Where they agree").font(.headline); Text(s).fixedSize(horizontal: false, vertical: true) }
                    if let s = d.s("differ"), !s.isEmpty { Text("Where they part").font(.headline).padding(.top, 6); Text(s).fixedSize(horizontal: false, vertical: true) }
                }
                .padding(.top, 10)
            }
        } else if room.making(key) {
            HStack { ProgressView().controlSize(.small); Text("Comparing…").foregroundStyle(.secondary) }
            Spacer()
        } else {
            if let e = room.work(key)?.s("error"), !e.isEmpty { Text(e).foregroundStyle(.secondary) }
            Spacer()
        }
        Color.clear.frame(height: 0)
            .task(id: key) { await room.load(key) }
            .onAppear {
                let c = room.cur
                if c > 1 { a = c - 1; b = c } else { a = 1; b = min(2, room.lectures.count) }
            }
    }

    private func head(_ x: J?) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(x?.s("name") ?? "").fontWeight(.semibold)
            if let l = x?.s("line"), !l.isEmpty { Text(l).font(.caption).foregroundStyle(.secondary) }
            Text("Lecture \(x?.i("n") ?? 0)").font(.caption).foregroundStyle(.secondary)
        }
    }

    private func picker(_ label: String, _ v: Binding<Int>) -> some View {
        Picker(label, selection: v) {
            ForEach(room.lectures, id: \.self) { l in Text(l.s("title") ?? "").tag(l.i("n") ?? 0) }
        }
        .labelsHidden()
        .frame(maxWidth: 300)
        .accessibilityLabel(label)
    }
}

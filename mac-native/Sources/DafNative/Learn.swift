import AppKit
import SwiftUI

// Learn (web/learn.js, daf/areas.py, docs/learn.md): its pages are Areas, Courses, Highlights and Review.
// An area gathers the books, articles, videos and feeds on one thing I'm learning; a course is an area made
// from a folder of lectures (daf/courses.py), and it opens as a classroom (Classroom.swift).

/// What a row of an area's page opens: its `go`, the page's own address for it.
@MainActor
enum Learn {
    static func open(go: String?, _ m: AppModel) {
        guard var go, !go.isEmpty else { return }
        if !go.hasPrefix("#") { go = "#" + go }          // (a course's lectures and readings come without it)
        let parts = go.dropFirst().split(separator: "/", maxSplits: 1).map(String.init)
        switch parts.first {
        case "book": if parts.count > 1 { m.showBook(parts[1].removingPercentEncoding ?? parts[1]) }
        case "area": if parts.count > 1 { m.place = .area(parts[1].removingPercentEncoding ?? parts[1]) }
        case "learn":
            let rest = parts.count > 1 ? parts[1] : ""
            m.place = rest.isEmpty ? .areas : rest == "courses" ? .courses : .area(String(rest.split(separator: "/").first ?? ""))
        default: m.openRoute = go
        }
    }

    /// An area's colour (#rrggbb), or Daf's.
    static func colour(_ hex: String?) -> Color {
        guard let hex, hex.hasPrefix("#"), hex.count == 7 else { return .daf }
        return Color(nsColor: Theme.rgb(hex))
    }

    /// A lecture folder into Learn as a course, or read again: {area, added, lectures, areas}.
    static func addCourse(_ folder: String) async throws -> J? {
        let r = J(try await API.shared.send("POST", "/api/courses", ["folder": folder]))
        await AppModel.shared.learnCheck()
        return r
    }

    /// A course's pace: {days, per, finish} or {clear: true}.
    static func savePace(_ id: String, _ body: [String: Any]) async throws {
        try await API.shared.send("PUT", "/api/areas/\(API.enc(id))/pace", body)
    }
}

/// Learn › Areas: a card for each area, its colour, its goal and what's in it.
struct AreasPage: View {
    @Environment(AppModel.self) private var model
    @State private var areas: [J] = []
    @State private var loaded = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                if loaded && areas.isEmpty {
                    Text("No Areas").foregroundStyle(.secondary).padding(.top, 30)
                }
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 260, maximum: 380), spacing: 14)], alignment: .leading, spacing: 14) {
                    ForEach(areas.filter { !$0.b("course") }, id: \.self) { a in AreaCard(a: a) }
                }
            }
            .padding(28)
            .frame(maxWidth: 1180, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle("Areas")
        .task {
            areas = (try? await API.shared.json("/api/areas"))?.a("areas") ?? []
            loaded = true
        }
    }
}

/// An area's or a course's card: its pictures across the top, its name, its goal (or its lecturer), and its counts.
struct AreaCard: View {
    @Environment(AppModel.self) private var model
    let a: J

    var body: some View {
        Button { model.place = .area(a.s("id") ?? "") } label: {
            VStack(alignment: .leading, spacing: 8) {
                let pics = a.strings("pics")
                HStack(spacing: 4) {
                    if pics.isEmpty {
                        Learn.colour(a.s("color")).opacity(0.85)
                    } else {
                        ForEach(Array(pics.prefix(a.b("course") ? 1 : 4).enumerated()), id: \.offset) { _, p in
                            AsyncImage(url: API.shared.url(p)) { ph in
                                if let i = ph.image { i.resizable().aspectRatio(contentMode: .fill) } else { Learn.colour(a.s("color")).opacity(0.25) }
                            }
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .clipped()
                        }
                    }
                }
                .frame(height: 96)
                .clipShape(RoundedRectangle(cornerRadius: 10))
                HStack(spacing: 6) {
                    Circle().fill(Learn.colour(a.s("color"))).frame(width: 8, height: 8)
                    Text(a.s("name") ?? "").font(.headline).lineLimit(1)
                }
                if let g = a.s("goal"), !g.isEmpty { Text(g).font(.callout).foregroundStyle(.secondary).lineLimit(2) }
                if let c = a.s("counts"), !c.isEmpty { Text(c).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 14).fill(Color(nsColor: Theme.nsCard)))
            .contentShape(RoundedRectangle(cornerRadius: 14))
        }
        .buttonStyle(.plain)
    }
}

// MARK: Courses

/// Learn › Courses: a card for each course, and New Course: the lecture folders on the server (GET /api/courses),
/// each one Add, or Open and Read Again once it's a course.
struct CoursesPage: View {
    @Environment(AppModel.self) private var model
    @State private var areas: [J] = []
    @State private var adding = false

    var body: some View {
        ScrollView {
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 260, maximum: 380), spacing: 14)], alignment: .leading, spacing: 14) {
                ForEach(areas.filter { $0.b("course") }, id: \.self) { a in AreaCard(a: a) }
                Button { adding = true } label: {
                    Label("New Course", systemImage: "plus")
                        .frame(maxWidth: .infinity, minHeight: 150)
                        .background(RoundedRectangle(cornerRadius: 14).strokeBorder(Color.secondary.opacity(0.35), style: StrokeStyle(lineWidth: 1, dash: [5])))
                        .contentShape(RoundedRectangle(cornerRadius: 14))
                }
                .buttonStyle(.plain)
            }
            .padding(28)
            .frame(maxWidth: 1180, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle("Courses")
        .toolbar { ToolbarItem { Button { adding = true } label: { Label("New Course", systemImage: "plus") }.help("New Course") } }
        .sheet(isPresented: $adding) { NewCourseSheet { id in adding = false; if let id { model.place = .area(id) } } }
        .task { await load() }
    }

    private func load() async {
        areas = (try? await API.shared.json("/api/areas"))?.a("areas") ?? []
    }
}

struct NewCourseSheet: View {
    @Environment(AppModel.self) private var model
    let done: (String?) -> Void
    @State private var folders: [J]?
    @State private var failed: String?
    @State private var busy: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("New Course").font(.title2.weight(.semibold))
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    if let failed { Text(failed).foregroundStyle(.secondary) }
                    else if let folders {
                        if folders.isEmpty { Text("No Courses").foregroundStyle(.secondary) }
                        ForEach(Array(folders.enumerated()), id: \.offset) { k, f in
                            let head = [f.s("provider"), f.s("lecturer")].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
                            let before = k > 0 ? [folders[k - 1].s("provider"), folders[k - 1].s("lecturer")].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ") : nil
                            if !head.isEmpty, head != before {
                                Text(head).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary).padding(.top, k == 0 ? 0 : 12).padding(.bottom, 4)
                            }
                            row(f)
                            Divider()
                        }
                    } else { ProgressView().frame(maxWidth: .infinity) }
                }
            }
            .frame(minHeight: 260)
            HStack { Spacer(); Button("Close") { done(nil) }.keyboardShortcut(.cancelAction) }
        }
        .padding(20)
        .frame(width: 520, height: 480)
        .task { await load() }
    }

    private func row(_ f: J) -> some View {
        let folder = f.s("folder") ?? "", n = f.i("lectures") ?? 0, area = f.s("area")
        return HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(f.s("name") ?? folder).lineLimit(1)
                Text("\(n) " + (n == 1 ? "lecture" : "lectures")).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if let area {
                Button(busy == folder ? "Reading…" : "Read Again") { Task { await add(folder, again: true) } }
                Button("Open") { done(area) }
            } else {
                Button(busy == folder ? "Adding…" : "Add") { Task { await add(folder, again: false) } }.buttonStyle(.borderedProminent)
            }
        }
        .controlSize(.small)
        .disabled(busy != nil)
        .padding(.vertical, 6)
    }

    private func load() async {
        do { folders = try await API.shared.json("/api/courses").a("folders") }
        catch { failed = error.localizedDescription }
    }

    private func add(_ folder: String, again: Bool) async {
        busy = folder
        defer { busy = nil }
        do {
            guard let r = try await Learn.addCourse(folder) else { return }
            if again {
                let n = r.i("added") ?? 0
                model.say(n > 0 ? "\(n) new" : "Nothing new")
                await load()
            } else { done(r.s("area")) }
        } catch { model.say(error.localizedDescription) }
    }
}

// MARK: an area's page, or a course's

struct AreaPage: View {
    @Environment(AppModel.self) private var model
    let id: String
    @State private var data: J?
    @State private var failed: String?

    var body: some View {
        Group {
            if let data, let k = data.o("course") {
                CoursePage(id: id, data: data, course: k) { await load() }
            } else if let data {
                PlainArea(data: data)
            } else if let failed {
                Text(failed).foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
            } else { ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity) }
        }
        .navigationTitle(data?.o("area")?.s("name") ?? "Learn")
        .task(id: id) { data = nil; await load() }
    }

    private func load() async {
        do { data = try await API.shared.json("/api/areas/" + API.enc(id)) }
        catch { failed = error.localizedDescription }
    }
}

/// An area that isn't a course: its band, what's next and everything in it.
/// (Its own pages, Overview, Everything, Plan and Ask, are still the web's: PARITY.md.)
struct PlainArea: View {
    @Environment(AppModel.self) private var model
    let data: J

    var body: some View {
        let a = data.o("area")
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                HStack(spacing: 10) {
                    RoundedRectangle(cornerRadius: 3).fill(Learn.colour(a?.s("color"))).frame(width: 6, height: 40)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(a?.s("name") ?? "").font(.title2.weight(.semibold))
                        if let g = a?.s("goal"), !g.isEmpty { Text(g).foregroundStyle(.secondary) }
                    }
                }
                let next = data.a("next")
                if !next.isEmpty { section("Up Next", next) }
                section("Everything", data.a("items"))
                let feeds = data.a("feeds")
                if !feeds.isEmpty { section("Feeds", feeds) }
            }
            .padding(28)
            .frame(maxWidth: 860, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
    }

    private func section(_ title: String, _ rows: [J]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.headline)
            ForEach(Array(rows.enumerated()), id: \.offset) { _, r in
                Button { Learn.open(go: r.s("go"), model) } label: {
                    HStack(spacing: 10) {
                        Cover(path: r.s("pic"), title: r.s("title") ?? "", book: r.s("kind") == "book").frame(width: 34, height: 46).clipShape(RoundedRectangle(cornerRadius: 4))
                        VStack(alignment: .leading, spacing: 2) {
                            Text(r.s("title") ?? "").lineLimit(1)
                            Text([r.s("by"), r.s("len")].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Spacer()
                        if let st = r.s("st"), !st.isEmpty { Text(st).font(.caption).foregroundStyle(.secondary) }
                    }
                    .padding(.vertical, 3)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                Divider()
            }
        }
    }
}

// MARK: a course

/// A course's page (courses.py, classroom.js): the band (its poster, lecturer · provider · code, watched of
/// total and the time left, Pace, and Start / Continue / Next with the next lecture), then the classroom.
struct CoursePage: View {
    @Environment(AppModel.self) private var model
    let id: String
    let data: J
    let course: J
    let reload: () async -> Void
    @State private var pacing = false

    var body: some View {
        VStack(spacing: 0) {
            band.padding(.horizontal, 28).padding(.top, 20).padding(.bottom, 12)
            Classroom(id: id, data: data, course: course, reload: reload)
        }
        .sheet(isPresented: $pacing) { PaceSheet(id: id, course: course) { saved in pacing = false; if saved { Task { await reload() } } } }
    }

    private var band: some View {
        let a = data.o("area"), k = course
        let total = k.i("total") ?? 0, watched = k.i("watched") ?? 0
        let line = [k.s("lecturer"), k.s("provider"), k.s("code")].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · ")
        return HStack(alignment: .top, spacing: 16) {
            if let p = k.s("poster") {
                AsyncImage(url: API.shared.url(p)) { ph in
                    if let i = ph.image { i.resizable().aspectRatio(contentMode: .fit) } else { Color.clear }
                }
                .frame(maxWidth: 112, maxHeight: 84)
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
            VStack(alignment: .leading, spacing: 6) {
                Text(a?.s("name") ?? "").font(.title2.weight(.semibold)).lineLimit(2)
                let under = line.isEmpty ? (a?.s("goal") ?? "") : line
                if !under.isEmpty { Text(under).foregroundStyle(.secondary).lineLimit(1) }
                ProgressView(value: Double(watched), total: Double(max(1, total))).tint(Learn.colour(a?.s("color"))).frame(maxWidth: 320)
                HStack(spacing: 6) {
                    Text("\(watched) of \(total)").fontWeight(.semibold)
                    if let left = k.s("left"), !left.isEmpty { Text(left + " left").foregroundStyle(.secondary) }
                }
                .font(.callout)
            }
            Spacer()
            if let next = k.o("next") {
                VStack(alignment: .trailing, spacing: 8) {
                    Button { Learn.open(go: next.s("go"), model) } label: {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(Self.goLabel(k, next)).font(.caption)
                            Text(next.s("title") ?? "").fontWeight(.semibold).lineLimit(1)
                        }
                        .frame(maxWidth: 260, alignment: .leading)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Learn.colour(a?.s("color")))
                    Button(Self.paceWords(k.o("pace"))) { pacing = true }
                }
            }
        }
    }

    /// Continue once it's begun; else the day the pace gives it; else Next, or Start before the first.
    static func goLabel(_ k: J, _ next: J) -> String {
        if (next.d("pct") ?? 0) >= 1 { return "Continue" }
        if k.o("pace") != nil, let w = next.s("when"), !w.isEmpty { return w }
        return (k.i("watched") ?? 0) > 0 ? "Next" : "Start"
    }

    static func paceWords(_ pc: J?) -> String {
        guard let pc else { return "Pace" }
        let off = pc.i("off") ?? 0
        let tail: String
        switch pc.s("status") {
        case "behind": tail = " · \(off) behind"
        case "ahead": tail = " · \(off) ahead"
        case "late": tail = " · \(off) " + (off == 1 ? "day late" : "days late")
        default: tail = ""
        }
        return "Ends " + (pc.s("ends") ?? "") + tail
    }
}

/// Pace (courses.py set_pace): the days I study, and how many lectures on each, or the day to be done by.
struct PaceSheet: View {
    let id: String
    let course: J
    let done: (Bool) -> Void
    @State private var days: Set<Int>
    @State private var per: Int
    @State private var by: Bool
    @State private var finish: Date
    @State private var busy = false

    static let names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

    init(id: String, course: J, done: @escaping (Bool) -> Void) {
        self.id = id; self.course = course; self.done = done
        let pc = course.o("pace")
        _days = State(initialValue: Set(pc?.list("days").compactMap { ($0 as? NSNumber)?.intValue } ?? [0, 1, 2, 3, 4]))
        _per = State(initialValue: pc?.s("finish") == nil ? (pc?.i("per") ?? 1) : 0)
        let f = pc?.s("finish").flatMap { Self.iso.date(from: $0) }
        _by = State(initialValue: f != nil)
        _finish = State(initialValue: f ?? Calendar.current.date(byAdding: .day, value: 30, to: Date())!)
    }

    static let iso: DateFormatter = { let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd"; f.locale = Locale(identifier: "en_US_POSIX"); return f }()

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Pace").font(.title2.weight(.semibold))
            HStack(spacing: 4) {
                ForEach(0..<7, id: \.self) { d in
                    WordChip(text: Self.names[d], on: days.contains(d)) { if days.contains(d) { days.remove(d) } else { days.insert(d) } }
                }
            }
            HStack(spacing: 4) {
                ForEach(1...3, id: \.self) { n in WordChip(text: "\(n) a day", on: !by && per == n) { per = n; by = false } }
            }
            HStack {
                Toggle("Finish by", isOn: Binding(get: { by }, set: { by = $0; if !$0, per == 0 { per = 1 } }))
                if by {
                    DatePicker("", selection: $finish, in: Calendar.current.date(byAdding: .day, value: 1, to: Calendar.current.startOfDay(for: Date()))!..., displayedComponents: .date)
                        .labelsHidden().fixedSize()
                }
            }
            Text(ends).foregroundStyle(.secondary).frame(minHeight: 18)
            HStack {
                if course.o("pace") != nil { Button("No Pace") { Task { await save(["clear": true]) } } }
                Spacer()
                Button("Cancel") { done(false) }.keyboardShortcut(.cancelAction)
                Button("Save") {
                    Task { await save(["days": days.sorted(), "per": by ? 1 : max(1, per), "finish": by ? Self.iso.string(from: finish) : NSNull()]) }
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .disabled(days.isEmpty)
            }
        }
        .disabled(busy)
        .padding(20)
        .frame(width: 440)
    }

    /// What the choices come to: how many a day, and the day it ends (learn.js paceEnds, as the server counts it).
    private var ends: String {
        let left = (course.i("total") ?? 0) - (course.i("watched") ?? 0), doneToday = course.i("done_today") ?? 0
        guard !days.isEmpty, left > 0 else { return "" }
        let cal = Calendar.current, today = cal.startOfDay(for: Date())
        let wd = { (d: Date) in cal.component(.weekday, from: d) - 1 }
        var n = by ? 1 : max(1, per)
        if by {
            var room = 0, d = doneToday > 0 ? cal.date(byAdding: .day, value: 1, to: today)! : today
            let end = cal.startOfDay(for: finish)
            while d <= end { if days.contains(wd(d)) { room += 1 }; d = cal.date(byAdding: .day, value: 1, to: d)! }
            n = max(1, Int((Double(left) / Double(max(1, room))).rounded(.up)))
        }
        var d = today, rest = left, free = days.contains(wd(d)) ? max(0, n - doneToday) : 0, guardN = 0
        while rest > 0 && guardN < 5000 {
            guardN += 1
            if free > 0 { let take = min(free, rest); rest -= take; free -= take; if rest == 0 { break } }
            d = cal.date(byAdding: .day, value: 1, to: d)!
            free = days.contains(wd(d)) ? n : 0
        }
        let f = DateFormatter()
        f.setLocalizedDateFormatFromTemplate("EEE MMM d")
        return (by ? "\(n) a day · " : "") + "Ends " + f.string(from: d)
    }

    private func save(_ body: [String: Any]) async {
        busy = true
        defer { busy = false }
        do {
            try await Learn.savePace(id, body)
            done(true)
        } catch { AppModel.shared.say(error.localizedDescription) }
    }
}

/// Today's courses: each paced course's lecture for today, with Watch (GET /api/today "courses").
struct CourseTodayRows: View {
    @Environment(AppModel.self) private var model
    let today: J

    var body: some View {
        ForEach(Array(today.a("courses").enumerated()), id: \.offset) { _, c in
            Notice(icon: "graduationcap") {
                Text(Self.words(c))
            } actions: {
                Button("Watch") { Learn.open(go: c.s("go"), model) }
                Button(c.s("name") ?? "The Course") { if let a = c.s("area") { model.place = .area(a) } }.buttonStyle(.link)
            }
        }
    }

    static func words(_ c: J) -> String {
        let title = (c.s("title") ?? "").replacingOccurrences(of: "^\\d+\\.\\s*", with: "", options: .regularExpression)
        let today = c.i("today") ?? 1, off = c.i("off") ?? 0
        var bits = [title, c.s("name") ?? "", "Lecture \(c.i("n") ?? 0)"]
        if today > 1 { bits.append("\(today) today") }
        if c.s("status") == "behind" { bits.append("\(off) behind") }
        if c.s("status") == "late" { bits.append("\(off) " + (off == 1 ? "day late" : "days late")) }
        return bits.filter { !$0.isEmpty }.joined(separator: " · ")
    }
}

import SwiftUI

/// Today in the new look (/api/today, web/look2.js L.hero and L.todayCards): one panel for the book
/// I'm reading, in its own colour, with the lines where I left off and the day's ring; the notices
/// (Shabbat, a book the Kindle finished, one read off the nightstand); then three cards: what's Next
/// (the day's lectures, the Edition, the Daily Review, Torah), the rest of the nightstand, and Today so
/// far (the sittings and the minutes by source). The week and the years are on Stats. A goal met or a
/// milestone reached gets its moment, once.
struct TodayView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    @State private var finishing: J?
    @AppStorage("celebrated") private var celebrated = ""

    private let cols = [GridItem(.adaptive(minimum: 300), spacing: 20, alignment: .top)]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                if let t = model.today {
                    TodayHero(today: t)
                    notices(t)
                    KindleSoundRow()
                    MusicTodayRow()
                    LazyVGrid(columns: cols, alignment: .leading, spacing: 20) {
                        next(t)
                        nightstand(t)
                        TodayCard("Today so far") { soFar(t) }
                    }
                    keepReading
                    if !t.a("on_this_day").isEmpty { onThisDay(t) }
                    Text(Self.fresh(t)).font(.caption).foregroundStyle(.tertiary)
                } else {
                    ProgressView().frame(maxWidth: .infinity).padding(60)
                }
            }
            .padding(28)
            .frame(maxWidth: 1180, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle("Today")
        .navigationSubtitle(model.today.map { Self.longDate($0.s("date")) } ?? "")
        .toolbar {
            ToolbarItem {
                Button { model.sheet = .paper } label: { Label("Log Paper", systemImage: "book.pages") }
                    .help("Minutes read on paper")
            }
            ToolbarItem {
                Button { model.reload() } label: { Label("Refresh", systemImage: "arrow.clockwise") }
                    .keyboardShortcut("r", modifiers: .command)
            }
        }
        .sheet(item: Binding(get: { finishing.map { Finishing(j: $0) } }, set: { finishing = $0?.j })) { f in
            FinishSheet(bookID: f.j.s("id") ?? "", title: f.j.s("title") ?? "") { model.reload() }.environment(model)
        }
        .onChange(of: model.today) { _, t in if let t { celebrate(t) } }
        .onAppear { if let t = model.today { celebrate(t) } }
    }

    private struct Finishing: Identifiable { let j: J; var id: String { j.s("id") ?? "" } }

    // MARK: the parts

    @ViewBuilder
    private func notices(_ t: J) -> some View {
        if t.b("shabbat") {
            Notice(icon: "moon.stars") {
                let friday = Calendar.current.component(.weekday, from: Date()) == 6
                Text((friday ? "Shabbat is coming. This week's parasha is on the Torah shelf. " : "Shabbat. ") + "Paper counts: log it here after havdalah, or send Ezer \u{201C}shabbat 60\u{201D}.")
            } actions: {
                if Calendar.current.component(.weekday, from: Date()) == 6 { Button("The Torah Shelf") { model.place = .torah } }
                Button("Log Paper") { model.sheet = .paper }
            }
        }
        ForEach(t.a("hc_finished"), id: \.self) { b in
            Notice(icon: "books.vertical") {
                Text("You reached the end of **\(PaperPages.short(b.s("title")))** on the Kindle. Mark it read on Hardcover?")
            } actions: {
                Button("Mark It Read") { finishing = b }.buttonStyle(.borderedProminent)
                Button("Not Yet") { Task { await notYet(b.s("id")) } }
            }
        }
        if let o = t.o("offstand") {
            Notice(icon: "books.vertical") {
                Text("You've been reading **\(PaperPages.short(o.s("title")))**, and it isn't on the nightstand.")
            } actions: {
                Button("Swap It In") { if let id = o.s("id") { model.showBook(id) } }
                Button("Just Browsing") { Task { await justBrowsing(t, o.s("id")) } }
            }
        }
    }

    /// What to keep reading (the Library's home), each opening in a window of its own.
    @ViewBuilder private var keepReading: some View {
        let list = model.continueItems
        if !list.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                Heading("Keep reading")
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(alignment: .top, spacing: 14) {
                        ForEach(list) { item in
                            Button { if let r = model.route(for: item) ?? (item.isBook ? nil : "#read/" + API.enc(item.id)) { openWindow(id: "route", value: r) } } label: {
                                VStack(alignment: .leading, spacing: 5) {
                                    Cover(path: item.thumb ?? (item.j.b("has_cover") ? "/api/cover/" + API.enc(item.id) : nil), title: item.title, book: item.isBook)
                                        .frame(width: item.isBook ? 100 : 150, height: item.isBook ? 150 : 94)
                                    Text(item.title).font(.system(.callout, design: .serif).weight(.semibold)).lineLimit(2)
                                    Text([item.source, item.progress > 1 ? "\(Int(item.progress))%" : nil].compactMap { $0 }.joined(separator: " · "))
                                        .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                                .frame(width: item.isBook ? 120 : 150, alignment: .leading)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .contextMenu { ItemActions(item: item) }
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func sittings(_ t: J) -> some View {
        let list = t.a("sessions").filter { ($0.d("minutes") ?? 0) >= 0.5 }
        if list.isEmpty {
            Text("Nothing yet today. Kindle reading arrives when the Kindle sleeps or closes a book; audiobooks every five minutes.")
                .font(.callout).foregroundStyle(.secondary)
        } else {
            VStack(spacing: 0) {
                ForEach(Array(list.enumerated()), id: \.offset) { k, s in
                    if k > 0 { Divider() }
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Text(s.b("private") ? "Private reading" : PaperPages.short(s.s("title"))).lineLimit(1)
                                if !s.b("counted") { Text("not counted").font(.caption2).padding(.horizontal, 5).padding(.vertical, 1).background(.quaternary, in: Capsule()) }
                            }
                            Text([s.s("start"), s.s("label"), s.s("note")].compactMap { $0 }.joined(separator: " · "))
                                .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Spacer()
                        Text("\(max(1, Int((s.d("minutes") ?? 0).rounded()))) min").monospacedDigit().foregroundStyle(.secondary)
                    }
                    .padding(.vertical, 7)
                }
            }
        }
    }

    /// What's next today: the day's lectures, the Edition, the Daily Review and Torah, a row each.
    @ViewBuilder
    private func next(_ t: J) -> some View {
        let rows = nextRows(t)
        if !rows.isEmpty {
            TodayCard("Next") {
                VStack(spacing: 0) {
                    ForEach(Array(rows.enumerated()), id: \.offset) { k, r in
                        if k > 0 { Divider() }
                        Button(action: r.go) {
                            HStack(spacing: 10) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(r.title).font(.callout.weight(.semibold)).lineLimit(2)
                                    Text(r.sub).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                                Spacer(minLength: 0)
                                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                            }
                            .padding(.vertical, 8)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }

    private func nextRows(_ t: J) -> [(title: String, sub: String, go: () -> Void)] {
        var out: [(title: String, sub: String, go: () -> Void)] = []
        for c in t.a("courses") {
            let today = c.i("today") ?? 1, off = c.i("off") ?? 0
            var sub = [c.s("name") ?? "", "Lecture \(c.i("n") ?? 0)"]
            if today > 1 { sub.append("\(today) today") }
            if c.s("status") == "behind" { sub.append("\(off) behind") }
            if c.s("status") == "late" { sub.append("\(off) " + (off == 1 ? "day late" : "days late")) }
            out.append(((c.s("title") ?? "").replacingOccurrences(of: "^\\d+\\.\\s*", with: "", options: .regularExpression),
                        sub.filter { !$0.isEmpty }.joined(separator: " · "), { Learn.open(go: c.s("go"), model) }))
        }
        if let ed = t.o("edition"), ed.b("on") || (ed.i("total") ?? 0) > 0 {
            let total = ed.i("total") ?? 0, left = total - (ed.i("done") ?? 0)
            out.append(("The Edition", total > 0 ? (left > 0 ? "\(left) of \(total) left" : "Read") : "Not out yet", { model.place = .edition }))
        }
        if let rv = t.o("review"), let total = rv.i("total"), total > 0 {
            let left = total - (rv.i("done") ?? 0), cards = t.i("cards_due") ?? 0
            let sub = left > 0 || cards > 0 ? [left > 0 ? plural(left, "highlight") : nil, cards > 0 ? plural(cards, "flashcard") : nil].compactMap { $0 }.joined(separator: " · ") : "Done for today"
            out.append(("Daily Review", sub, { model.place = .review }))
        }
        if Side.shared.pins(t.o("settings")).contains("torah") { out.append(("Torah", "This week\u{2019}s parasha", { model.place = .torah })) }
        return out
    }

    /// The sittings, then the minutes by source, and the other goals.
    @ViewBuilder
    private func soFar(_ t: J) -> some View {
        sittings(t)
        SourceMinutes(today: t).padding(.top, 4)
        let others = t.a("goals").filter { !$0.b("main") }
        if !others.isEmpty {
            GoalChips(goals: others, icons: GoalChips.icons) {
                UserDefaults.standard.set("goals", forKey: "prefsTab")
                model.showSettings = true
            }
            .padding(.top, 4)
        }
    }

    @ViewBuilder
    private func onThisDay(_ t: J) -> some View {
        TodayCard("On this day", accessory: { Button("Stats") { model.place = .stats }.buttonStyle(.link).font(.caption) }) {
            ForEach(t.a("on_this_day"), id: \.self) { x in
                VStack(alignment: .leading, spacing: 4) {
                    Text("\u{201C}" + (x.s("text") ?? "") + "\u{201D}").font(.system(.body, design: .serif))
                    Text(PaperPages.short(x.s("title")) + (x.i("year").map { " · \($0)" } ?? "")).font(.caption).foregroundStyle(.secondary)
                }
                .contentShape(Rectangle())
                .onTapGesture { if let o = x.s("open") { model.openRoute = o } }
                .help(x.s("open") == nil ? String() : "Open at this spot")
            }
        }
    }

    /// The rest of the nightstand (the book in Today's panel is up there), or the three Daf suggests;
    /// each opens its page on Books.
    @ViewBuilder
    private func nightstand(_ t: J) -> some View {
        let own = t.a("nightstand"), hero = TodayHero.book(t)?.s("id")
        let list = (own.isEmpty ? t.a("nightstand_suggested") : own).filter { $0.s("id") != hero }
        if !list.isEmpty {
            TodayCard(own.isEmpty ? "Suggested" : "Also on the nightstand", accessory: {
                if own.isEmpty {
                    Button("Use These") { Task { await useThese(t.a("nightstand_suggested")) } }.buttonStyle(.link).font(.caption)
                        .help("Suggested from what you read lately")
                } else {
                    Button("Change") { model.place = .books }.buttonStyle(.link).font(.caption)
                }
            }) {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(list, id: \.self) { b in
                        Button { if let id = b.s("id") { model.showBook(id) } } label: {
                            HStack(alignment: .top, spacing: 12) {
                                Cover(path: b.b("has_cover") ? "/api/cover/" + API.enc(b.s("id") ?? "") : nil, title: b.s("title") ?? "", book: true)
                                    .frame(width: 44, height: 66)
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(PaperPages.short(b.s("title"))).font(.system(.callout, design: .serif).weight(.semibold)).lineLimit(2)
                                    Text(b.s("author") ?? "").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                    if let p = b.d("progress") {
                                        HStack(spacing: 6) {
                                            ProgressView(value: min(100, p), total: 100).frame(width: 60)
                                            Text("\(Int(p.rounded()))%" + (b.s("progress_note").map { " · " + $0 } ?? "")).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                                        }
                                    }
                                    if let a = b.s("audio_note") { Text("Audiobook · " + a).font(.caption2).foregroundStyle(.secondary).lineLimit(1) }
                                }
                                Spacer(minLength: 0)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .help("The book's page")
                    }
                }
            }
        }
    }

    // MARK: doing

    private func notYet(_ id: String?) async {
        guard let id else { return }
        do {
            try await API.shared.send("POST", "/api/hardcover/book/\(API.enc(id))/notyet", [:])
            model.reload()
        } catch { model.error = error.localizedDescription }
    }

    private func justBrowsing(_ t: J, _ id: String?) async {
        guard let id else { return }
        do {
            try await API.shared.send("PUT", "/api/nightstand", ["ids": t.a("nightstand").compactMap { $0.s("id") }, "not_nightstand": id])
            model.reload()
        } catch { model.error = error.localizedDescription }
    }

    private func useThese(_ list: [J]) async {
        do {
            try await API.shared.send("PUT", "/api/nightstand", ["ids": list.compactMap { $0.s("id") }])
            model.say("On the nightstand")
            model.reload()
        } catch { model.error = error.localizedDescription }
    }

    /// Goals met and milestones reached, each said once. The first time this Mac sees them, it
    /// remembers what's already met without a party.
    private func celebrate(_ t: J) {
        guard t.s("date") == t.s("today") else { return }
        let first = UserDefaults.standard.string(forKey: "celebrated") == nil
        var done = celebrated.split(separator: "\n").map(String.init)
        var fresh: [(key: String, text: String, big: Bool)] = []
        for g in t.a("goals") where g.b("met") && g.b("on") {
            guard let k = g.s("key"), !done.contains(k) else { continue }
            let words = g.s("text") ?? ""
            let text = g.s("kind") == "streak" ? "\(g.i("target") ?? 0) days in a row at the goal." : Self.metWord(g) + " " + words.prefix(1).uppercased() + words.dropFirst() + "."
            fresh.append((k, text, false))
        }
        for m in t.a("milestones_new") {
            guard let id = m.s("id"), !done.contains("ms:" + id) else { continue }
            fresh.append(("ms:" + id, (m.s("label") ?? "") + ".", true))
        }
        guard !fresh.isEmpty else { return }
        done += fresh.map(\.key)
        celebrated = done.suffix(200).joined(separator: "\n")
        if first { return }
        model.say((fresh.first { $0.big } ?? fresh[0]).text)
    }

    // MARK: words

    static func atWord(_ goal: Double) -> String { goal == 60 ? "at the hour" : "at your goal" }

    static func metWord(_ g: J) -> String {
        let p = g.s("period")
        if g.s("kind") == "minutes" && p == "day" && g.d("target") == 60 { return "That's the hour." }
        return ["day": "That's today's goal.", "week": "That's this week's goal.", "month": "That's this month's goal."][p ?? ""] ?? "Goal met."
    }

    static func longDate(_ iso: String?) -> String {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        guard let iso, let d = f.date(from: String(iso.prefix(10))) else { return "Today" }
        f.dateFormat = "EEEE, MMMM d"
        return f.string(from: d)
    }

    static func ago(_ ts: Double?) -> String {
        guard let ts, ts > 0 else { return "never" }
        let d = Date().timeIntervalSince1970 - ts
        if d < 3600 { return "\(max(1, Int((d / 60).rounded()))) min ago" }
        if d < 172_800 { return "\(Int((d / 3600).rounded())) h ago" }
        return "\(Int((d / 86400).rounded())) days ago"
    }

    static func fresh(_ t: J) -> String {
        let f = t.o("fresh"), kin = f?.o("kindle")?.o("last")
        let plugin = kin?.d("plugin")
        return "Kindle: newest page " + ago(plugin ?? kin?.d("koinsight")) + (plugin != nil ? " (Daf plugin)" : " (KoInsight)")
            + " · Audiobookshelf checked " + ago(f?.o("audiobookshelf")?.d("checked")) + " · updates every five minutes"
    }
}

/// A cover, or the title's first letter on a tile when there's none.
struct Cover: View {
    let path: String?
    let title: String
    var book = true
    var body: some View {
        Group {
            if let path {
                AsyncImage(url: API.shared.url(path)) { p in
                    if let i = p.image { i.resizable().aspectRatio(contentMode: .fill) } else { Color.secondary.opacity(0.08) }
                }
            } else {
                ZStack {
                    Color.daf.opacity(0.12)
                    Text(String(PaperPages.short(title).prefix(1))).font(.system(size: 30, weight: .semibold, design: .serif)).foregroundStyle(Color.daf)
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: book ? 4 : 8))
        .shadow(color: .black.opacity(book ? 0.15 : 0), radius: 2, y: 1)
    }
}

/// A card on Today: a heading (with something beside it), and what's in it.
struct TodayCard<Accessory: View, Content: View>: View {
    let title: String?
    @ViewBuilder let accessory: Accessory
    @ViewBuilder let content: Content
    init(_ title: String? = nil, @ViewBuilder accessory: () -> Accessory = { EmptyView() }, @ViewBuilder content: () -> Content) {
        self.title = title; self.accessory = accessory(); self.content = content()
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let title {
                HStack(alignment: .firstTextBaseline) { CardTitle(title); Spacer(); accessory }
            }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(18)
        .dafCard(16)
    }
}

/// A line across Today with something to do about it.
struct Notice<Words: View, Actions: View>: View {
    let icon: String
    @ViewBuilder let words: Words
    @ViewBuilder let actions: Actions
    init(icon: String, @ViewBuilder words: () -> Words, @ViewBuilder actions: () -> Actions) {
        self.icon = icon; self.words = words(); self.actions = actions()
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Image(systemName: icon).foregroundStyle(Color.daf)
                words.font(.callout).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: 8) { actions }.controlSize(.small).padding(.leading, 26)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.daf.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
    }
}

/// The minutes by source, with the ones that don't count marked.
struct SourceMinutes: View {
    let today: J
    private static let sources = ["kindle", "ebook", "manga", "audio", "article", "paper", "video", "podcast"]

    var body: some View {
        let count = today.o("settings")?.o("count"), mins = today.o("minutes"), labels = today.o("labels")
        let rows = Self.sources.filter { count?.b($0) == true || (mins?.d($0) ?? 0) > 0 }
        if !rows.isEmpty {
            VStack(spacing: 4) {
                ForEach(rows, id: \.self) { k in
                    let on = count?.b(k) == true
                    HStack {
                        Text((labels?.s(k) ?? k.capitalized) + (on ? "" : " · not counted"))
                        Spacer(minLength: 8)
                        Text("\(Int((mins?.d(k) ?? 0).rounded())) min").monospacedDigit()
                    }
                    .foregroundStyle(on ? HierarchicalShapeStyle.primary : .tertiary)
                }
            }
            .font(.callout)
        }
    }
}

/// A card's name, small and in capitals as the new look has them (in a room, in the room's own face).
struct CardTitle: View {
    let title: String
    @Environment(\.colorScheme) private var scheme
    init(_ title: String) { self.title = title }
    var body: some View {
        if Theme.shared.palette(dark: scheme == .dark).room == nil {
            Text(title.uppercased()).font(.caption.weight(.bold)).tracking(1.1).foregroundStyle(.secondary)
        } else {
            Text(title).font(Theme.shared.display(17))
        }
    }
}

/// The other goals, each a chip, filled when it's met.
struct GoalChips: View {
    static let icons = ["minutes": "clock", "pages": "doc.text", "books": "books.vertical", "days": "calendar",
                        "streak": "flame", "highlights": "highlighter", "reviews": "rectangle.stack"]
    let goals: [J]
    let icons: [String: String]
    let tap: () -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(goals, id: \.self) { g in
                Button(action: tap) {
                    Label(g.s("text") ?? "", systemImage: g.b("met") ? "checkmark.circle.fill" : icons[g.s("kind") ?? ""] ?? "target")
                        .font(.caption)
                        .padding(.horizontal, 9).padding(.vertical, 4)
                        .background(g.b("met") ? Color.daf.opacity(0.18) : Color.secondary.opacity(0.1), in: Capsule())
                }
                .buttonStyle(.plain)
                .help(g.s("label") ?? "")
            }
        }
    }
}

/// Year 30: the numbers and every day as a square, a week to a column, shaded by that day's goal.
struct YearCard: View {
    let year: J
    let goal: Double
    var title = "Year 30"
    var range = ""
    /// A year that's over (Year 29): its hours, days read and days at the goal.
    var past = false
    @State private var hover: Int?

    var body: some View {
        let targets = year.list("targets").compactMap { ($0 as? NSNumber)?.doubleValue }
        let days = year.list("days").compactMap { ($0 as? NSNumber)?.doubleValue }
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Text(title).font(.headline).foregroundStyle(past ? .secondary : .primary)
                Spacer()
                Text(range).font(.caption).foregroundStyle(.tertiary)
            }
            HStack(spacing: 22) {
                if past {
                    stat(String(format: "%.1f h", year.d("total_hours") ?? 0), "read")
                    stat("\(year.i("days_read") ?? 0)", "days read")
                    stat("\(year.i("days_goal") ?? 0)", "days at the goal")
                } else {
                    stat(String(format: "%.1f h", year.d("total_hours") ?? 0), "of \(Int((targets.reduce(0, +) / 60).rounded()))")
                    stat("\(year.i("days_read") ?? 0)", "days read")
                    stat("\(year.i("days_goal") ?? 0)", "days " + TodayView.atWord(goal))
                    stat("\((year.i("today_index") ?? -1) + 1)", "days in")
                }
            }
            grid(days, targets)
            HStack(spacing: 4) {
                if let h = hover, h < days.count {
                    Text(day(h) + ": \(Int(days[h].rounded())) min").monospacedDigit()
                } else {
                    Text("none")
                    ForEach(0..<5) { k in RoundedRectangle(cornerRadius: 2).fill(Self.shade(k)).frame(width: 9, height: 9) }
                    Text(goal == 60 ? "an hour or more" : "the day's goal or more")
                }
            }
            .font(.caption2).foregroundStyle(.secondary)
        }
    }

    private func stat(_ v: String, _ l: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(v).font(.system(.headline, design: .rounded)).monospacedDigit()
            Text(l).font(.caption2).foregroundStyle(.secondary)
        }
    }

    /// Fits the column: a square's side is the width over the weeks.
    private func grid(_ days: [Double], _ targets: [Double]) -> some View {
        let lead = ((year.i("weekday") ?? 0) + 1) % 7         // Monday = 0; weeks start on Sunday
        let weeks = (lead + days.count + 6) / 7
        let today = year.i("today_index")
        return GeometryReader { geo in
            let step = geo.size.width / CGFloat(max(1, weeks)), side = step * 0.8
            Canvas { ctx, _ in
                for (i, m) in days.enumerated() {
                    let c = i + lead, x = CGFloat(c / 7) * step, y = CGFloat(c % 7) * step
                    let r = CGRect(x: x, y: y, width: side, height: side)
                    let path = Path(roundedRect: r, cornerRadius: side * 0.22)
                    let future = today.map { i > $0 } ?? false
                    ctx.fill(path, with: .color(Self.shade(Self.level(m, i < targets.count ? targets[i] : goal)).opacity(future ? 0.55 : 1)))
                    if i == today { ctx.stroke(path, with: .color(.primary), lineWidth: 1.2) }
                }
            }
            .onContinuousHover { phase in
                if case .active(let p) = phase {
                    let c = Int(p.x / step) * 7 + Int(p.y / step) - lead
                    hover = c >= 0 && c < days.count && Int(p.y / step) < 7 ? c : nil
                } else { hover = nil }
            }
            .frame(height: step * 7)
        }
        .aspectRatio(CGFloat(max(1, weeks)) / 7, contentMode: .fit)
        .frame(maxWidth: CGFloat(max(1, weeks)) * 16)
    }

    private func day(_ i: Int) -> String {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        guard let s = year.s("start"), let d0 = f.date(from: s), let d = Calendar.current.date(byAdding: .day, value: i, to: d0) else { return "" }
        f.dateFormat = "EEE, MMM d"
        return f.string(from: d)
    }

    /// As the page shades it: against that day's goal (an hour: 60, 30, 15 and 1 minutes).
    static func level(_ m: Double, _ t: Double) -> Int { m >= t ? 4 : m >= t / 2 ? 3 : m >= t / 4 ? 2 : m >= 1 ? 1 : 0 }
    static func shade(_ k: Int) -> Color { k == 0 ? Color.secondary.opacity(0.14) : Color.daf.opacity([0, 0.3, 0.5, 0.75, 1][k]) }
}

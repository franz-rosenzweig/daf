import AVFoundation
import SwiftUI

// Music, as the page has it (web/music.js, daf/music.py): my own quiet music under the page, beside the
// scene's sounds. I pick moods and, under them, the finer tags; a mood shuffles, an album plays in its
// order, and with Auto the scene picks the tags instead (soundscape.py says what music suits where I am).
// It plays in two places: in the book reader while a book is open (kept on for the next book), and with no
// book open from Today's Music row or the Music button in the article reader and the PDF viewer, beside
// the Kindle or a paper book, until it's stopped. Radio is the third thing it can play: one of my own
// stations, passed on by the server. Whole tracks, so two players take turns: the next fades in over FADE
// seconds while the last fades out. What I pick, the volume and whether it's on stay on this Mac.

@MainActor
@Observable
final class Music {
    static let shared = Music()
    static let fade = 4.0, few = 14

    struct Pick: Codable, Equatable { var moods: [String] = []; var tags: [String] = []; var album: String? }
    /// What the scene says would suit it, in my own tag words.
    struct Match: Equatable { let tags: [String]; let energy: Int? }
    enum Page { case main, albums, radio, track }

    /// Whether there's Music at all (GET /api/music says on): nil until asked.
    private(set) var has: Bool?
    private(set) var moods: [J] = []
    private(set) var albums: [J] = []
    /// Wanted now.
    private(set) var on = false
    /// A book is open in the reader.
    private(set) var open = false
    /// Started with no book open (Today, an article, a PDF): it plays on across Daf until it's stopped.
    private(set) var beside = false
    var volume = UserDefaults.standard.object(forKey: "musicVol") as? Double ?? 0.35 {
        didSet { UserDefaults.standard.set(volume, forKey: "musicVol"); run() }
    }
    private(set) var pick: Pick = {
        guard let d = UserDefaults.standard.data(forKey: "musicPick"), let p = try? JSONDecoder().decode(Pick.self, from: d) else { return Pick() }
        return p
    }()
    private(set) var auto = UserDefaults.standard.bool(forKey: "musicAuto")
    private(set) var want: Match?
    /// The track playing: {id, title, artist, album, album_id, secs, moods, tags, energy, src}, or a station's.
    private(set) var cur: J?
    var page: Page = .main
    var more = false
    /// A station playing (Radio), or an album being heard whole from the Music page: neither is a pick.
    private(set) var rad: (id: String, name: String)?
    private(set) var aud: (id: String, name: String, from: String?)?
    private(set) var stations: [J]?
    var radEdit = false
    /// For the self-test: no sound, the same players.
    @ObservationIgnored var muted = false { didSet { slots.forEach { $0.p.isMuted = muted } } }

    final class Slot {
        let p = AVPlayer()
        var item: AVPlayerItem?
        var g = 0.0, to = 0.0, per = 0.0
        var radio = false, failed = false
        var watching: [NSObjectProtocol] = []
    }
    @ObservationIgnored private let slots = [Slot(), Slot()]
    @ObservationIgnored private var q: [J] = []
    @ObservationIgnored private(set) var live = -1
    @ObservationIgnored private var duck = 1.0
    @ObservationIgnored private var held = false
    @ObservationIgnored private var fails = 0
    @ObservationIgnored private var timer: Timer?
    @ObservationIgnored private var last = Date()
    @ObservationIgnored private var soon: Task<Void, Never>?
    @ObservationIgnored private var ahead: Task<Void, Never>?
    @ObservationIgnored private var turning = false

    private init() {
        for s in slots { s.p.automaticallyWaitsToMinimizeStalling = true }
    }

    private var there: Bool { open || beside }
    /// Playing where it's wanted.
    var going: Bool { on && there }
    /// Auto: the scene picks, while nothing else was picked to be heard.
    var follows: Bool { on && auto && there && pick.album == nil && aud == nil && rad == nil }
    /// For the self-test: the players' gains and whether each is playing.
    var gains: [Double] { slots.map(\.g) }
    var playingNow: [Bool] { slots.map { $0.p.timeControlStatus == .playing } }
    var queued: [J] { q }

    // MARK: what there is

    @discardableResult
    func load(again: Bool = false) async -> Bool {
        if let has, !again { return has }
        if let r = try? await API.shared.json("/api/music") {
            has = r.b("on"); moods = r.a("moods"); albums = r.a("albums")
        } else if has == nil { has = false }
        return has ?? false
    }

    /// The tags under the moods picked (every mood's, with none picked), the most used first.
    var tagsNow: [String] {
        var n: [String: Int] = [:]
        for m in moods where pick.moods.isEmpty || pick.moods.contains(m.s("id") ?? "") {
            for g in m.a("tags") { if let id = g.s("id") { n[id, default: 0] += g.i("n") ?? 0 } }
        }
        return n.keys.sorted { n[$0]! != n[$1]! ? n[$0]! > n[$1]! : $0 < $1 }
    }

    // MARK: the two players

    private var recent: [String] {
        get { UserDefaults.standard.stringArray(forKey: "musicRecent") ?? [] }
        set { UserDefaults.standard.set(Array(newValue.suffix(150)), forKey: "musicRecent") }
    }

    private func fade(_ s: Slot, to: Double, over secs: Double) {
        s.to = to
        s.per = secs > 0 ? abs(to - s.g) / secs : 1e9
    }

    private func run() {
        guard timer == nil else { return }
        last = Date()
        timer = Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { _ in MainActor.assumeIsolated { Music.shared.tick() } }
    }

    /// Under the bottom player's audiobook or podcast the music waits; under read-aloud it drops back.
    private func under() -> Double {
        if Player.shared.playing { return 0 }
        if Speaker.shared.playing { return 0.55 }
        return 1
    }

    private func tick() {
        let now = Date(), dt = min(2, now.timeIntervalSince(last))
        last = now
        let d = under()
        if duck != d { duck = d > duck ? min(d, duck + dt / 1.5) : max(d, duck - dt / 1.5) }
        for (k, s) in slots.enumerated() {
            if s.g != s.to { s.g = s.to > s.g ? min(s.to, s.g + s.per * dt) : max(s.to, s.g - s.per * dt) }
            s.p.volume = Float(max(0, min(1, volume * s.g * duck)))
            if k != live && s.g == 0 && s.p.rate != 0 { s.p.pause() }
            if k != live && s.g == 0 && s.radio {            // a station that's faded out is let go of
                s.radio = false
                s.p.replaceCurrentItem(with: nil)
                s.item = nil
            }
        }
        if live >= 0, cur != nil {
            let L = slots[live]
            if d == 0 && duck == 0 && L.p.rate != 0 { L.p.pause(); held = true }
            else if held && d > 0 { held = false; L.p.play() }
            if L.p.timeControlStatus == .playing { fails = 0 }
            if let item = L.item, item.status == .failed, !L.failed { failed(live, item) }
            let dur = L.item?.duration.seconds ?? .nan, t = L.p.currentTime().seconds
            if !L.radio, dur.isFinite, dur > 3 * Self.fade, dur - t <= Self.fade + 0.2 { Task { await next() } }   // the next comes in over this one's end
        }
        if cur == nil && slots.allSatisfy({ $0.p.rate == 0 }) { timer?.invalidate(); timer = nil }
    }

    private func play(_ t: J, over secs: Double) {
        if live >= 0 { fade(slots[live], to: 0, over: secs) }
        live = live == 0 ? 1 : 0
        let s = slots[live], item = Player.playerItem(t.s("src") ?? "")
        s.item = item; s.radio = t.b("radio"); s.failed = false; s.g = 0
        s.p.volume = 0
        s.p.isMuted = muted
        s.p.replaceCurrentItem(with: item)
        watch(live, item)
        fade(s, to: 1, over: secs)
        cur = t
        held = false
        s.p.play()
        run()
        guard !t.b("radio"), let id = t.s("id") else { return }
        recent = recent.filter { $0 != id } + [id]
        ahead?.cancel()
        ahead = Task { [weak self] in                     // the next one's copy gets made ahead
            try? await Task.sleep(nanoseconds: 8_000_000_000)
            guard !Task.isCancelled, let src = self?.q.first?.s("src") else { return }
            var r = URLRequest(url: API.shared.url(src))
            r.setValue("bytes=0-1", forHTTPHeaderField: "Range")
            _ = try? await API.shared.session.data(for: r)
        }
    }

    private func watch(_ k: Int, _ item: AVPlayerItem) {
        let c = NotificationCenter.default
        slots[k].watching.forEach(c.removeObserver)
        slots[k].watching = [
            c.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification, object: item, queue: .main) { _ in
                MainActor.assumeIsolated { if Music.shared.live == k, Music.shared.slots[k].item === item { Task { await Music.shared.next() } } }
            },
            c.addObserver(forName: AVPlayerItem.failedToPlayToEndTimeNotification, object: item, queue: .main) { _ in
                MainActor.assumeIsolated { Music.shared.failed(k, item) }
            },
        ]
    }

    /// A track that won't play: the next one; a fourth in a row, or a station that went quiet, stops.
    private func failed(_ k: Int, _ item: AVPlayerItem) {
        guard k == live, slots[k].item === item, !slots[k].failed else { return }
        slots[k].failed = true
        fails += 1
        if fails < 4 { Task { await next(quick: true) } }
        else if rad != nil { rad = nil; AppModel.shared.say("The station didn't answer"); turn(false) }
        else { stop() }
    }

    private func fill() async {
        let follow = follows
        var body: [String: Any]
        if let au = aud {
            body = ["album": au.id, "all": true]
        } else {
            body = ["moods": pick.album != nil ? [] : pick.moods, "tags": pick.album != nil || follow ? [] : pick.tags,
                    "recent": recent, "n": follow ? 8 : 20]
            if let a = pick.album { body["album"] = a }
            if follow, let w = want { body["match"] = ["tags": w.tags, "energy": w.energy.map { $0 as Any } ?? NSNull()] }
        }
        guard let r = J(try? await API.shared.send("POST", "/api/music/queue", body)) else { return }
        q = r.a("tracks")
        if let from = aud?.from {                         // from the track that was tapped
            if let k = q.firstIndex(where: { $0.s("id") == from }), k > 0 { q = Array(q[k...]) }
            aud?.from = nil
        }
    }

    func next(quick: Bool = false) async {
        guard !turning, on else { return }
        turning = true
        defer { turning = false }
        if let r = rad {                                   // a station: the one stream, joined again if it drops
            let src = "/api/music/radio/\(r.id)/stream?at=\(Int(Date().timeIntervalSince1970 * 1000))"
            play(J(["id": "radio-" + r.id, "title": r.name, "artist": "Radio", "src": src, "moods": [String](), "tags": [String](), "radio": true]),
                 over: quick ? 1.2 : Self.fade)
            return
        }
        if q.isEmpty { await fill() }
        guard on else { return }
        guard !q.isEmpty else { stop(); return }
        play(q.removeFirst(), over: quick ? 1.2 : Self.fade)
    }

    // MARK: on, off, and what's picked

    func start() {
        guard on, cur == nil, there else { return }
        Task {
            guard await load(), on, cur == nil, there else { return }
            if follows && want == nil {                     // a moment for the scene to say what fits
                soon?.cancel()
                soon = Task { try? await Task.sleep(nanoseconds: 5_000_000_000); if !Task.isCancelled, Music.shared.cur == nil { await Music.shared.next() } }
            } else { await next() }
        }
    }

    func stop() {
        slots.forEach { fade($0, to: 0, over: 1.5) }
        cur = nil; live = -1; q = []
        run()
    }

    /// In a book this is the reader's Music, kept for the next book. With no book open it's the music beside
    /// the Kindle or a paper book, which plays on from page to page of Daf until it's stopped.
    func turn(_ v: Bool) {
        on = v
        if open { UserDefaults.standard.set(on, forKey: "musicOn") }
        beside = on && (beside || !open)
        if on { fails = 0; start() } else { aud = nil; rad = nil; stop() }
        SoundBed.shared.remix()
        SoundBed.shared.scene()
    }

    /// The Music page: one album whole, sorted or not, from its start or from one of its tracks. It isn't a
    /// pick: it plays until something is picked in the menu, or it's stopped.
    func hear(_ album: J, from track: String? = nil) {
        aud = (album.s("id") ?? "", album.s("album") ?? album.s("by") ?? "", track)
        rad = nil; q = []; want = nil
        soon?.cancel()
        if !on { turn(true) } else if cur != nil { Task { await next(quick: true) } } else { start() }
    }

    /// Radio: one of my stations, until something is picked in the menu or it's stopped.
    func tune(_ st: J) {
        rad = (st.s("id") ?? "", st.s("name") ?? "Radio")
        aud = nil; q = []; want = nil; page = .main; fails = 0
        soon?.cancel()
        if !on { turn(true) } else { Task { await next(quick: true) } }
    }

    private func suits(_ t: J, _ m: Match) -> Bool {
        (m.tags.isEmpty || t.strings("tags").contains(where: m.tags.contains))
            && (m.energy == nil || t.i("energy") == nil || abs(m.energy! - t.i("energy")!) <= 1)
    }

    /// The scene where I am (SoundBed), with what music would suit it.
    func scene(_ r: J) {
        guard follows, r.s("state") == "ready" else { return }
        let tags = r.o("music")?.strings("tags") ?? [], e = r.o("music")?.i("energy")
        let m: Match? = !tags.isEmpty || e != nil ? Match(tags: tags, energy: e) : nil
        guard m != want else { return }
        want = m; q = []
        guard let now = cur else { soon?.cancel(); Task { await next() }; return }
        if m == nil || suits(now, m!) { return }          // what's playing fits here too: it plays out
        soon?.cancel()                                   // else a slow fade into something that fits
        soon = Task { try? await Task.sleep(nanoseconds: 1_500_000_000); if !Task.isCancelled { await Music.shared.next() } }
    }

    /// A book opened (SoundBed): the music plays while one is, and stops with it.
    func opened() {
        open = true
        if !beside { on = UserDefaults.standard.bool(forKey: "musicOn") }
        start()
    }

    func closed() {
        open = false; want = nil
        soon?.cancel()
        if beside { SoundBed.shared.scene(); return }      // started with no book open: it plays on, and follows the Kindle again
        on = false
        if cur != nil { stop() }
    }

    /// A moment after the last chip, so picking three isn't three changes of track.
    private func picked() {
        if let d = try? JSONEncoder().encode(pick) { UserDefaults.standard.set(d, forKey: "musicPick") }
        q = []; aud = nil; rad = nil
        soon?.cancel()
        if !on { turn(true); return }
        soon = Task { try? await Task.sleep(nanoseconds: 900_000_000); if !Task.isCancelled { await Music.shared.next(quick: true) } }
    }

    private func flip(_ list: [String], _ w: String) -> [String] { list.contains(w) ? list.filter { $0 != w } : list + [w] }

    func mood(_ id: String) {
        pick.moods = flip(pick.moods, id); pick.album = nil
        let can = tagsNow
        pick.tags = pick.tags.filter(can.contains)
        picked()
    }
    func tag(_ id: String) { pick.tags = flip(pick.tags, id); picked() }
    func album(_ id: String?) { pick.album = id; page = .main; picked() }

    func setAuto(_ v: Bool) {
        auto = v
        UserDefaults.standard.set(v, forKey: "musicAuto")
        want = nil; q = []
        if !on { turn(true) } else { SoundBed.shared.scene() }
    }

    func skip() {
        guard rad == nil else { return }
        soon?.cancel()
        Task { await next(quick: true) }
    }

    // MARK: the playing track, as I say it is

    func say(_ change: [String: Any]) async {
        guard var t = cur?.raw, let id = cur?.s("id") else { return }
        for (k, v) in change { t[k] = v }
        cur = J(t)
        do { try await API.shared.send("POST", "/api/music/tracks/" + id, change) }
        catch { AppModel.shared.say("That didn't save"); return }
        await load(again: true)
    }
    func trackMood(_ w: String) async { if let t = cur { await say(["moods": flip(t.strings("moods"), w)]) } }
    func trackTag(_ w: String) async { if let t = cur { await say(["tags": flip(t.strings("tags"), w)]) } }
    func newWord(_ what: String, _ text: String) async {
        let w = text.trimmingCharacters(in: .whitespaces).lowercased()
        guard !w.isEmpty, let t = cur, !t.strings(what).contains(w) else { return }
        await say([what: t.strings(what) + [w]])
    }
    func notForReading() async {
        guard let t = cur, let id = t.s("id") else { return }
        page = .main
        try? await API.shared.send("POST", "/api/music/tracks/" + id, ["off": true])
        q = q.filter { $0.s("id") != id }
        await next(quick: true)
        await load(again: true)
    }

    // MARK: Radio

    func loadStations() async {
        stations = (try? await API.shared.json("/api/music/radio"))?.a("stations") ?? stations ?? []
    }
    func addStation(name: String, url: String) async -> Bool {
        do {
            stations = J(try await API.shared.send("POST", "/api/music/radio", ["name": name, "url": url]))?.a("stations") ?? stations
            return true
        } catch { AppModel.shared.error = error.localizedDescription; return false }
    }
    func removeStation(_ id: String) async {
        do {
            stations = J(try await API.shared.send("DELETE", "/api/music/radio/" + id, nil))?.a("stations") ?? stations
            if rad?.id == id { turn(false) }
        } catch { AppModel.shared.error = error.localizedDescription }
    }
}

// MARK: - the menu

/// A word as a chip: its name, on or off.
struct WordChip: View {
    let text: String
    let on: Bool
    var some = false                       // the Music page: only some of the album's tracks have it
    let act: () -> Void

    var body: some View {
        Button(action: act) {
            Text(text)
                .font(.callout)
                .padding(.horizontal, 10).padding(.vertical, 4)
                .foregroundStyle(on ? Color.white : Color.primary)
                .background(on ? AnyShapeStyle(Color.daf) : AnyShapeStyle(.quaternary), in: Capsule())
                .overlay { if some && !on { Capsule().strokeBorder(Color.daf, lineWidth: 1.5) } }
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(on ? .isSelected : [])
    }
}

/// Music's part of the Sound menu, or Music's menu alone (Today, an article, a PDF): the main page with
/// what's playing, Auto, the moods and their tags; Albums; Radio; and the playing track's page.
struct MusicSection: View {
    @State private var mu = Music.shared
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var newWord = ""
    @State private var newTag = ""
    @State private var stName = ""
    @State private var stURL = ""

    static func label(_ w: String) -> String { w.prefix(1).uppercased() + w.dropFirst() }
    static func length(_ secs: Double) -> String { let m = Int((secs / 60).rounded()); return m >= 60 ? "\(m / 60) h \(m % 60) min" : "\(m) min" }

    var body: some View {
        Group {
            if mu.has == true {
                switch mu.page {
                case .albums: albums
                case .radio: radio
                case .track where mu.cur != nil && mu.cur?.b("radio") == false: track
                default: main
                }
            } else if mu.has == nil {
                ProgressView().frame(maxWidth: .infinity)
            }
        }
        .task { await mu.load() }
    }

    private var main: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Music").font(.headline)
                Spacer()
                if mu.on { Slider(value: $mu.volume, in: 0...1).frame(width: 130).accessibilityLabel("Music volume") }
            }
            if mu.on, let t = mu.cur {
                HStack(spacing: 8) {
                    VStack(alignment: .leading, spacing: 1) {
                        Text(t.s("title") ?? "").font(.callout.weight(.semibold)).lineLimit(1)
                        Text(t.s("artist") ?? "").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer()
                    if !t.b("radio") {
                        Button { mu.page = .track } label: { Image(systemName: "ellipsis") }.buttonStyle(.borderless).help("Moods and Tags")
                        Button { mu.skip() } label: { Image(systemName: "forward.end.fill") }.buttonStyle(.borderless).help("Next")
                    }
                }
            }
            if let name = mu.rad?.name ?? mu.aud?.name ?? mu.albums.first(where: { $0.s("id") == mu.pick.album }).map({ $0.s("album") ?? $0.s("by") ?? "" }) {
                Flow { WordChip(text: name, on: true) { mu.album(nil) } }
            } else {
                Flow {
                    WordChip(text: "Auto", on: mu.auto) { mu.setAuto(!mu.auto) }
                    ForEach(mu.moods, id: \.self) { m in
                        let id = m.s("id") ?? ""
                        WordChip(text: Self.label(id), on: mu.pick.moods.contains(id)) { mu.mood(id) }
                    }
                }
                let tags = mu.tagsNow
                let shown = mu.more ? tags : tags.enumerated().filter { $0.offset < Music.few || mu.pick.tags.contains($0.element) }.map(\.element)
                if !shown.isEmpty && !mu.auto {
                    Flow {
                        ForEach(shown, id: \.self) { g in WordChip(text: Self.label(g), on: mu.pick.tags.contains(g)) { mu.tag(g) } }
                        if tags.count > shown.count || mu.more {
                            Button(mu.more ? "Fewer" : "More") { mu.more.toggle() }.buttonStyle(.link).font(.callout)
                        }
                    }
                }
            }
            Divider()
            Button("Albums") { mu.page = .albums }.buttonStyle(.borderless)
            Button("Radio") { mu.page = .radio; mu.radEdit = false; Task { await mu.loadStations() } }.buttonStyle(.borderless)
            Button(mu.going ? "Turn Off Music" : "Turn On Music") { mu.turn(!mu.going) }.buttonStyle(.borderless)
        }
    }

    private func back(_ title: String, trailing: AnyView? = nil) -> some View {
        HStack {
            Button { mu.page = .main; mu.radEdit = false } label: { Image(systemName: "chevron.left") }.buttonStyle(.borderless).help("Back")
            Text(title).font(.headline).lineLimit(1)
            Spacer()
            trailing
        }
    }

    private var albums: some View {
        VStack(alignment: .leading, spacing: 8) {
            back("Albums")
            ScrollView {
                VStack(alignment: .leading, spacing: 2) {
                    Button {
                        dismiss()
                        model.place = .music
                        NSApp.windows.first(where: Focus.isMain)?.makeKeyAndOrderFront(nil)
                    } label: { Text("All Albums").bold().frame(maxWidth: .infinity, alignment: .leading) }
                        .buttonStyle(.borderless).padding(.vertical, 4)
                    ForEach(mu.albums, id: \.self) { a in
                        Button { mu.album(a.s("id")) } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(a.s("album") ?? a.s("by") ?? "").font(.callout.weight(.semibold)).lineLimit(1)
                                    Text(a.s("by") ?? "").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                                Spacer()
                                if mu.pick.album == a.s("id") { Image(systemName: "checkmark").foregroundStyle(Color.daf) }
                                Text(Self.length(a.d("secs") ?? 0)).font(.caption).foregroundStyle(.secondary)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain).padding(.vertical, 3)
                    }
                }
            }
            .frame(maxHeight: 320)
        }
    }

    private var radio: some View {
        VStack(alignment: .leading, spacing: 8) {
            back("Radio", trailing: (mu.stations ?? []).isEmpty ? nil : AnyView(Button(mu.radEdit ? "Done" : "Edit") { mu.radEdit.toggle() }.controlSize(.small)))
            ForEach(mu.stations ?? [], id: \.self) { st in
                HStack {
                    Button { mu.tune(st) } label: {
                        HStack {
                            Text(st.s("name") ?? "").font(.callout.weight(.semibold))
                            Spacer()
                            if mu.rad?.id == st.s("id") { Image(systemName: "checkmark").foregroundStyle(Color.daf) }
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    if mu.radEdit {
                        Button { Task { await mu.removeStation(st.s("id") ?? "") } } label: { Image(systemName: "xmark") }
                            .buttonStyle(.borderless).help("Remove " + (st.s("name") ?? ""))
                    }
                }
                .padding(.vertical, 3)
            }
            if mu.radEdit || (mu.stations?.isEmpty == true) {
                HStack {
                    TextField("Name", text: $stName).frame(width: 110)
                    TextField("Address", text: $stURL)
                    Button("Add") {
                        let n = stName.trimmingCharacters(in: .whitespaces), u = stURL.trimmingCharacters(in: .whitespaces)
                        guard !n.isEmpty, !u.isEmpty else { return }
                        Task { if await mu.addStation(name: n, url: u) { stName = ""; stURL = "" } }
                    }
                }
                .textFieldStyle(.roundedBorder)
                .controlSize(.small)
            }
        }
    }

    private var track: some View {
        let t = mu.cur ?? J([String: Any]())
        let mine = t.strings("moods"), tagsHad = t.strings("tags")
        var under: [String] = []
        for m in mu.moods where mine.contains(m.s("id") ?? "") {
            for g in m.a("tags") { if let id = g.s("id"), !under.contains(id) { under.append(id) } }
        }
        let tags = tagsHad + Array(under.filter { !tagsHad.contains($0) }.prefix(24))
        let known = mu.moods.compactMap { $0.s("id") }
        return VStack(alignment: .leading, spacing: 8) {
            HStack {
                Button { mu.page = .main } label: { Image(systemName: "chevron.left") }.buttonStyle(.borderless).help("Back")
                VStack(alignment: .leading, spacing: 1) {
                    Text(t.s("title") ?? "").font(.callout.weight(.semibold)).lineLimit(1)
                    Text(t.s("artist") ?? "").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            Text("Moods").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
            Flow {
                ForEach(known + mine.filter { !known.contains($0) }, id: \.self) { w in
                    WordChip(text: Self.label(w), on: mine.contains(w)) { Task { await mu.trackMood(w) } }
                }
            }
            TextField("New Mood", text: $newWord).textFieldStyle(.roundedBorder).controlSize(.small)
                .onSubmit { let w = newWord; newWord = ""; Task { await mu.newWord("moods", w) } }
            Text("Tags").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
            Flow {
                ForEach(tags, id: \.self) { g in WordChip(text: Self.label(g), on: tagsHad.contains(g)) { Task { await mu.trackTag(g) } } }
            }
            TextField("New Tag", text: $newTag).textFieldStyle(.roundedBorder).controlSize(.small)
                .onSubmit { let w = newTag; newTag = ""; Task { await mu.newWord("tags", w) } }
            Divider()
            Button("Not for Reading") { Task { await mu.notForReading() } }.buttonStyle(.borderless)
        }
    }
}

/// Music's menu alone, as a popover (Today's Moods, the readers' note button).
struct MusicMenu: View {
    var body: some View {
        MusicSection()
            .padding(14)
            .frame(width: 330, alignment: .leading)
            .onAppear { Music.shared.page = .main }
    }
}

/// The note button in the article reader's and the PDF viewer's bar: Music's menu alone. Hidden until
/// Daf says there's Music; lit while it plays.
struct MusicButton: View {
    @State private var mu = Music.shared
    @State private var showing = false

    var body: some View {
        ZStack {          // not a Group: a Group with nothing in it has no .task, so Music would never be asked about
            if mu.has == true {
                Button { showing.toggle() } label: { Label("Music", systemImage: "music.note") }
                    .symbolVariant(mu.going ? .circle.fill : .none)
                    .help("Music")
                    .popover(isPresented: $showing, arrowEdge: .bottom) { MusicMenu() }
            }
        }
        .task { await mu.load() }
    }
}

/// Today's Music row: the playing track, the volume, Next, Moods and Play / Stop.
struct MusicTodayRow: View {
    @State private var mu = Music.shared
    @State private var moods = false

    var body: some View {
        ZStack(alignment: .leading) {          // not a Group: an empty Group runs no .task, and the row would never come
            if mu.has == true {
                let on = mu.going, t = on ? mu.cur : nil
                Notice(icon: "music.note") {
                    if let t {
                        HStack(spacing: 6) {
                            Text(t.s("title") ?? "").bold()
                            Text("· " + (t.s("artist") ?? "")).foregroundStyle(.secondary)
                        }
                    } else { Text("Music").bold() }
                } actions: {
                    if on {
                        Slider(value: $mu.volume, in: 0...1).frame(width: 120).accessibilityLabel("Music volume")
                        if mu.rad == nil { Button { mu.skip() } label: { Image(systemName: "forward.end.fill") }.help("Next") }
                    }
                    Button("Moods") { moods.toggle() }
                        .popover(isPresented: $moods, arrowEdge: .bottom) { MusicMenu() }
                    if on { Button("Stop") { mu.turn(false) } }
                    else { Button("Play") { mu.turn(true) }.buttonStyle(.borderedProminent) }
                }
            }
        }
        .task { await mu.load() }
    }
}

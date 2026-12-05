import SwiftUI

/// The Music page, as the page has it (web/musicpage.js, daf/music.py albums): every album in the music
/// folder, sorted into moods or not yet. An album opens under its row: Play to hear it whole, its moods and
/// tags as chips for the whole album (filled: every track has it; ringed: some do), a mood or a tag of my
/// own, how much it moves, and its tracks (a click plays from there). Each track keeps what else it had,
/// so one sad track on a bright album stays sad. It plays through Music, like Today's row.
struct MusicPage: View {
    @State private var mu = Music.shared
    @State private var albums: [J] = []
    @State private var loaded = false
    @AppStorage("musicShow") private var show = "new"
    @State private var q = ""
    @State private var openID: String?
    @State private var one: J?
    @State private var busy = false
    @State private var newMood = ""
    @State private var newTag = ""

    static let energies = [(1, "Quiet"), (2, "Moving"), (3, "Driving")]

    private var shown: [J] {
        let words = q.trimmingCharacters(in: .whitespaces).lowercased()
        // the open album stays in the list whatever it has become: it doesn't vanish from Not Sorted at its first mood
        return albums.filter { a in
            a.s("id") == openID || ((show == "all" || (show == "new") == !a.b("sorted"))
                && (words.isEmpty || ((a.s("album") ?? "") + " " + (a.s("by") ?? "")).lowercased().contains(words)))
        }
    }

    private func count(_ k: String) -> Int { albums.filter { k == "all" || (k == "new") == !$0.b("sorted") }.count }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Picker("", selection: $show) {
                    Text("Not Sorted \(count("new"))").tag("new")
                    Text("Sorted \(count("old"))").tag("old")
                    Text("All \(count("all"))").tag("all")
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .fixedSize()
                .onChange(of: show) { _, _ in openID = nil }
                if loaded && shown.isEmpty {
                    Text(albums.isEmpty ? "No Music" : "Nothing Here").foregroundStyle(.secondary).padding(.top, 20)
                }
                LazyVStack(alignment: .leading, spacing: 0) {
                    ForEach(shown, id: \.self) { a in
                        row(a)
                        if openID == a.s("id") { editor(a).padding(.bottom, 14) }
                        Divider()
                    }
                }
            }
            .padding(28)
            .frame(maxWidth: 820, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .searchable(text: $q, placement: .toolbar, prompt: "Search")
        .navigationTitle("Music")
        .task {
            await mu.load()
            albums = (try? await API.shared.json("/api/music/albums"))?.a("albums") ?? []
            if show == "new" && !albums.contains(where: { !$0.b("sorted") }) { show = "all" }
            loaded = true
        }
    }

    private func row(_ a: J) -> some View {
        let id = a.s("id") ?? ""
        let n = a.i("n") ?? 0
        let sub = [a.s("by"), "\(n) " + (n == 1 ? "track" : "tracks"), MusicSection.length(a.d("secs") ?? 0)].compactMap { $0 }.joined(separator: " · ")
        return Button { Task { await open(id) } } label: {
            HStack(spacing: 10) {
                Image(systemName: openID == id ? "chevron.down" : "chevron.right").font(.caption).foregroundStyle(.secondary).frame(width: 12)
                VStack(alignment: .leading, spacing: 2) {
                    Text(a.s("album") ?? a.s("by") ?? "Unnamed").font(.body.weight(.semibold)).lineLimit(1)
                    Text(sub).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                if a.b("sorted") {
                    Text(a.a("moods").prefix(3).compactMap { $0.s("id") }.map(MusicSection.label).joined(separator: " · "))
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            .padding(.vertical, 8)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder private func editor(_ a: J) -> some View {
        if let one, one.s("id") == a.s("id") {
            let n = one.i("n") ?? 0
            let has = { (list: [J], w: String) -> Int in
                guard let x = list.first(where: { $0.s("id") == w }) else { return 0 }
                return (x.i("n") ?? 0) >= n ? 2 : 1
            }
            let moods = (mu.moods.compactMap { $0.s("id") } + one.a("moods").compactMap { $0.s("id") }).reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
            let known: [String: Int] = mu.moods.reduce(into: [:]) { acc, m in for g in m.a("tags") { if let id = g.s("id") { acc[id, default: 0] += g.i("n") ?? 0 } } }
            let mine = one.a("tags").compactMap { $0.s("id") }
            let tags = mine + known.keys.sorted { known[$0]! > known[$1]! }.filter { !mine.contains($0) }.prefix(28)
            let playing = mu.going && mu.aud?.id == one.s("id")
            VStack(alignment: .leading, spacing: 10) {
                Button(playing ? "Stop" : "Play") { if playing { mu.turn(false) } else { mu.hear(one) } }
                    .buttonStyle(.borderedProminent)
                    .tint(playing ? .secondary : Color.daf)
                Text("Moods").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                Flow {
                    ForEach(moods, id: \.self) { w in
                        let st = has(one.a("moods"), w)
                        WordChip(text: MusicSection.label(w), on: st == 2, some: st == 1) { Task { await say([st == 2 ? "remove" : "add": ["moods": [w]]]) } }
                    }
                }
                TextField("New Mood", text: $newMood).textFieldStyle(.roundedBorder).frame(maxWidth: 220)
                    .onSubmit { let w = newMood.trimmingCharacters(in: .whitespaces).lowercased(); newMood = ""; if !w.isEmpty { Task { await say(["add": ["moods": [w]]]) } } }
                Text("Tags").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                Flow {
                    ForEach(Array(tags), id: \.self) { w in
                        let st = has(one.a("tags"), w)
                        WordChip(text: MusicSection.label(w), on: st == 2, some: st == 1) { Task { await say([st == 2 ? "remove" : "add": ["tags": [w]]]) } }
                    }
                }
                TextField("New Tag", text: $newTag).textFieldStyle(.roundedBorder).frame(maxWidth: 220)
                    .onSubmit { let w = newTag.trimmingCharacters(in: .whitespaces).lowercased(); newTag = ""; if !w.isEmpty { Task { await say(["add": ["tags": [w]]]) } } }
                Text("Energy").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                Flow {
                    ForEach(Self.energies, id: \.0) { k, t in WordChip(text: t, on: one.i("energy") == k) { Task { await say(["energy": k]) } } }
                }
                Text("Tracks").font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
                VStack(spacing: 0) {
                    ForEach(Array(one.a("tracks").enumerated()), id: \.offset) { k, t in
                        Button { mu.hear(one, from: t.s("id")) } label: {
                            HStack(spacing: 10) {
                                Text("\(t.i("n") ?? k + 1)").monospacedDigit().foregroundStyle(.secondary).frame(width: 24, alignment: .trailing)
                                Text(t.s("title") ?? "").lineLimit(1)
                                    .fontWeight(playing && mu.cur?.s("id") == t.s("id") ? .semibold : .regular)
                                Spacer()
                                if t.b("off") { Text("Not for Reading").font(.caption).foregroundStyle(.secondary) }
                                Text(MusicSection.length(t.d("secs") ?? 0)).font(.caption).monospacedDigit().foregroundStyle(.secondary)
                            }
                            .padding(.vertical, 4)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            .padding(.leading, 22)
            .disabled(busy)
        } else {
            ProgressView().padding(.leading, 22)
        }
    }

    private func open(_ id: String) async {
        if openID == id { openID = nil; return }
        openID = id
        if one?.s("id") != id { one = nil }
        do { let j = try await API.shared.json("/api/music/albums/" + id); if openID == id { one = j } }
        catch { AppModel.shared.error = error.localizedDescription }
    }

    /// Words added to or taken from every track of the album, or its energy: the album comes back as it is now.
    private func say(_ body: [String: Any]) async {
        guard let id = one?.s("id"), !busy else { return }
        busy = true
        defer { busy = false }
        do {
            guard let j = J(try await API.shared.send("POST", "/api/music/albums/" + id, body)) else { return }
            one = j
            if let k = albums.firstIndex(where: { $0.s("id") == id }) {
                var raw = j.raw
                raw["tracks"] = nil
                albums[k] = J(raw)
            }
            await mu.load(again: true)
        } catch { AppModel.shared.say("That didn't save") }
    }
}

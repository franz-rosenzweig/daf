import SwiftUI

/// Today's minutes in the menu bar ("38′", "60′ ✓" once the goal's met), with the ring, the review
/// and the quick things. Off unless turned on in Settings (the web-view app shows its own).
struct MenuBarLabel: View {
    @Environment(AppModel.self) private var model
    var body: some View {
        let main = model.today?.o("main")
        let done = Int(main?.d("done") ?? model.today?.d("counted") ?? 0)
        if main?.b("met") == true { Text("\(done)′ ✓") } else { Text(model.today == nil ? "Daf" : "\(done)′") }
    }
}

struct MenuBarPanel: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let t = model.today { Ring(today: t) }
            Divider()
            Button { show(.today) } label: { Label("Open Daf", systemImage: "book") }
            Button { show(.review) } label: { Label("Review", systemImage: "rectangle.stack") }
            Button { show(nil); model.sheet = .addLink } label: { Label("Add to Daf…", systemImage: "plus") }
            Button { show(nil); model.sheet = .paper } label: { Label("Log Paper Minutes…", systemImage: "book.closed") }
        }
        .buttonStyle(.plain)
        .padding(16)
        .frame(width: 300)
        .task { await model.refreshToday() }
    }

    private func show(_ place: Place?) {
        if let place { model.place = place }
        openWindow(id: "main")
        NSApp.activate()
    }
}

/// Today's minutes in the menu bar: on for Daf itself, as the web-view Daf had them; off for the test build.
enum MenuBarSetting {
    static var byDefault: Bool { Bundle.main.bundleIdentifier == "xyz.tiresia.daf" }
    static var on: Bool { UserDefaults.standard.object(forKey: "menuBar") as? Bool ?? byDefault }
}

extension AppModel {
    /// Today's numbers, for the menu bar: every five minutes while the app runs.
    func refreshToday() async {
        if let t = try? await API.shared.json("/api/today") { today = t }
    }

    func startClock() {
        Timer.scheduledTimer(withTimeInterval: 300, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self else { return }
                Task {
                    await self.refreshToday()
                    await FeedNews.shared.check()
                    await Outbox.shared.flush()
                }
            }
        }
    }
}

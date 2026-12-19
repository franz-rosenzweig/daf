import AppKit
import SwiftUI

/// Volumes or chapters chosen to act on together (the page's M.pick), the way Finder chooses: a click takes
/// one, ⌘-click adds or drops one, shift-click takes every row between it and the last one clicked; a
/// double-click opens. While any are chosen, a bar along the bottom has what can be done to them.
@MainActor
@Observable
final class Picks {
    private(set) var on: Set<String> = []
    @ObservationIgnored private var anchor: String?
    @ObservationIgnored private var last: (key: String, at: Date)?

    var count: Int { on.count }
    var isEmpty: Bool { on.isEmpty }
    func has(_ k: String) -> Bool { on.contains(k) }

    /// A click on a row; `order` is the rows as they're shown. Answers true for a double-click, which opens.
    @discardableResult
    func click(_ k: String, in order: [String]) -> Bool {
        // the click's own count when the event is a click (asking another kind of event for one throws), else two
        // clicks on the same row within the double-click time
        let clicks: Set<NSEvent.EventType> = [.leftMouseDown, .leftMouseUp, .otherMouseDown, .otherMouseUp]
        let now = Date()
        let double: Bool
        if let e = NSApp.currentEvent, clicks.contains(e.type) { double = e.clickCount >= 2 }
        else { double = last.map { $0.key == k && now.timeIntervalSince($0.at) < NSEvent.doubleClickInterval } ?? false }
        last = double ? nil : (k, now)
        if double { clear(); return true }
        let f = NSEvent.modifierFlags
        if f.contains(.shift), let a = anchor, let i = order.firstIndex(of: a), let j = order.firstIndex(of: k) {
            let between = Set(order[min(i, j)...max(i, j)])
            on = f.contains(.command) ? on.union(between) : between
            return false
        }
        if f.contains(.command) {
            if on.contains(k) { on.remove(k) } else { on.insert(k) }
        } else {
            on = [k]
        }
        anchor = k
        return false
    }

    /// The same as a ⌘-click and a shift-click, for the self-test.
    func toggle(_ k: String) { if on.contains(k) { on.remove(k) } else { on.insert(k) }; anchor = k }
    func extend(to k: String, in order: [String]) {
        guard let a = anchor, let i = order.firstIndex(of: a), let j = order.firstIndex(of: k) else { toggle(k); return }
        on.formUnion(order[min(i, j)...max(i, j)])
    }

    func all(_ order: [String]) { on = Set(order); anchor = order.first }
    func clear() { on = []; anchor = nil }
    /// Rows that went away (the list changed under the chosen ones) stop being chosen.
    func keep(only order: [String]) { let s = Set(order); if !on.isSubset(of: s) { on.formIntersection(s) } }
}

/// The bar along the bottom while rows are chosen: how many, what can be done to them (only what applies to
/// one of them at least), Select All and Done. Esc is Done.
struct PickBar: View {
    let picks: Picks
    let order: [String]
    let actions: [(String, () -> Void)]

    var body: some View {
        VStack(spacing: 0) {
            Divider()
            HStack(spacing: 8) {
                Text("\(picks.count) selected").monospacedDigit().foregroundStyle(.secondary)
                Spacer(minLength: 12)
                ForEach(actions.indices, id: \.self) { i in
                    Button(actions[i].0, action: actions[i].1)
                }
                Divider().frame(height: 16).padding(.horizontal, 2)
                if picks.count < order.count { Button("Select All") { picks.all(order) } }
                Button("Done") { picks.clear() }.keyboardShortcut(.cancelAction)
            }
            .controlSize(.regular)
            .padding(.horizontal, 16)
            .padding(.vertical, 9)
        }
        .background(.bar)
        .background(Theme.shared.bg)    // the bar alone lets the covers and titles under it show through
    }
}

extension View {
    /// A chosen row's look: lit with the accent, as a list lights what's chosen.
    func picked(_ on: Bool, radius: CGFloat = 6) -> some View {
        background(RoundedRectangle(cornerRadius: radius).fill(on ? Color.accentColor.opacity(0.22) : .clear))
    }
}

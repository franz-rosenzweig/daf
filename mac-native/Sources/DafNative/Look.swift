import AppKit
import SwiftUI

// The new look (web/look2.js, look2.css, docs/new-look.md) as the Mac has it: a book's own colour on
// Today, Books, a book's page, the player and Highlights; the cards a step lighter than the page they sit
// on; and the Rooms' materials (style.css's rooms) on the page behind the cards and on the sidebar.

// MARK: - a book's own colour

/// Two dark shades of a cover's strongest hue (look2.js tintOf), worked out from the picture and kept on
/// this Mac (tint.<id>), as the page keeps them in its own storage. Until they're known, or for a book
/// with no cover, a panel has the theme's own pair (Theme.panel).
@MainActor
enum CoverTint {
    /// By picture address, for the player's art; [] when the picture couldn't be had.
    private static var memo: [String: [String]] = [:]

    /// A book in Daf, from its cover.
    static func book(_ id: String) async -> (Color, Color)? {
        let key = "tint." + id
        if let kept = UserDefaults.standard.stringArray(forKey: key), kept.count == 2 { return pair(kept) }
        guard let t = await from("/api/cover/" + API.enc(id)) else { return nil }
        UserDefaults.standard.set(t, forKey: key)
        return pair(t)
    }

    /// Any picture (what the player is playing).
    static func picture(_ src: String) async -> (Color, Color)? {
        if let t = memo[src] { return t.isEmpty ? nil : pair(t) }
        let t = await from(src) ?? []
        memo[src] = t
        return t.isEmpty ? nil : pair(t)
    }

    private static func pair(_ t: [String]) -> (Color, Color) { (Color(nsColor: Theme.rgb(t[0])), Color(nsColor: Theme.rgb(t[1]))) }

    private static func from(_ src: String) async -> [String]? {
        guard let d = try? await API.shared.data(src), let img = NSImage(data: d)?.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return nil }
        return shades(img)
    }

    /// The picture at 24 by 36; each pixel's hue weighted by how strong it is; that hue at two depths.
    nonisolated static func shades(_ img: CGImage) -> [String]? {
        let w = 24, h = 36
        var px = [UInt8](repeating: 0, count: w * h * 4)
        let drawn: Bool = px.withUnsafeMutableBytes { buf in
            guard let ctx = CGContext(data: buf.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                      space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return false }
            ctx.interpolationQuality = .medium
            ctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
            return true
        }
        guard drawn else { return nil }
        var sw = 0.0, hx = 0.0, hy = 0.0
        for i in stride(from: 0, to: px.count, by: 4) {
            let r = Double(px[i]) / 255, g = Double(px[i + 1]) / 255, b = Double(px[i + 2]) / 255
            let mx = max(r, g, b), mn = min(r, g, b), dl = mx - mn
            if dl == 0 { continue }
            var hh = mx == r ? ((g - b) / dl).truncatingRemainder(dividingBy: 6) : mx == g ? (b - r) / dl + 2 : (r - g) / dl + 4
            hh = (hh / 6 + 1).truncatingRemainder(dividingBy: 1)
            let s = dl / mx, wt = s * s * (0.3 + mx)
            sw += wt; hx += cos(hh * 2 * .pi) * wt; hy += sin(hh * 2 * .pi) * wt
        }
        let hue = (atan2(hy, hx) / (2 * .pi) + 1).truncatingRemainder(dividingBy: 1)
        let sat = min(0.62, max(0.25, sw / Double(w * h) * 2.2))
        return [hsv(hue, sat, 0.30), hsv(hue, sat, 0.47)]
    }

    nonisolated static func hsv(_ h: Double, _ s: Double, _ v: Double) -> String {
        func f(_ n: Double) -> Int {
            let k = (n + h * 6).truncatingRemainder(dividingBy: 6)
            return Int((255 * (v - v * s * max(0, min(k, 4 - k, 1)))).rounded())
        }
        return String(format: "#%02x%02x%02x", f(5), f(3), f(1))
    }
}

/// A panel in a book's own colour: its two shades as a gradient (the theme's own pair until they're
/// known), white on it, with a shadow of its colour; in the Rustic library, leather stitched at its edge.
struct TintPanel: ViewModifier {
    /// A book in Daf (its cover), or any picture.
    var book: String? = nil
    var picture: String? = nil
    var radius: CGFloat = 24
    /// The gradient's lean: the page's 115° for Today, 135° for a book's page.
    var steep = false
    var glow = true
    @State private var tint: (Color, Color)?
    @Environment(\.colorScheme) private var scheme

    func body(content: Content) -> some View {
        let t = Theme.shared, pal = t.palette(dark: scheme == .dark)
        let (c1, c2) = tint ?? (t.p1, t.p2)
        let shape = RoundedRectangle(cornerRadius: radius, style: .continuous)
        content
            .foregroundStyle(.white)
            .environment(\.colorScheme, .dark)
            .background {
                ZStack {
                    LinearGradient(stops: [.init(color: c1, location: 0), .init(color: c2, location: steep ? 0.8 : 0.75)],
                                   startPoint: steep ? UnitPoint(x: 0.12, y: 0.12) : UnitPoint(x: 0.05, y: 0.3),
                                   endPoint: steep ? UnitPoint(x: 0.88, y: 0.88) : UnitPoint(x: 0.95, y: 0.7))
                    if pal.room == "rustic" { Texture.tile(.leather) }
                    if glow {
                        Circle().fill(.white.opacity(0.07)).frame(width: 420, height: 420)
                            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
                            .offset(x: 80, y: -120)
                    }
                }
                .allowsHitTesting(false)
            }
            .clipShape(shape)
            .overlay {
                if pal.room == "rustic" {
                    RoundedRectangle(cornerRadius: max(4, radius - 7), style: .continuous)
                        .strokeBorder(Color(nsColor: Theme.rgb(pal.frameAccent ?? pal.accent)).opacity(0.7), style: StrokeStyle(lineWidth: 1.5, dash: [5, 4]))
                        .padding(7)
                        .allowsHitTesting(false)
                }
            }
            .shadow(color: c1.opacity(0.35), radius: 22, y: 18)
            .animation(.easeOut(duration: 0.35), value: tint.map { "\($0.0)\($0.1)" })
            .task(id: (book ?? "") + "|" + (picture ?? "")) {
                if let book { tint = await CoverTint.book(book) } else if let picture { tint = await CoverTint.picture(picture) } else { tint = nil }
            }
    }
}

extension View {
    /// A panel in a book's own colour (TintPanel).
    func tintPanel(book: String? = nil, picture: String? = nil, radius: CGFloat = 24, steep: Bool = false, glow: Bool = true) -> some View {
        modifier(TintPanel(book: book, picture: picture, radius: radius, steep: steep, glow: glow))
    }

    /// A card on a page: a step lighter than the page, with its edge and a soft lift (look2.css's cards;
    /// in a room, the theme's page with the room's own shadow).
    func dafCard(_ radius: CGFloat = 14) -> some View { modifier(DafCard(radius: radius)) }
}

/// The new look's two buttons on a panel: white with dark words for the one that matters, and glass.
struct PanelButton: ButtonStyle {
    var primary = false
    var big = true
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font((big ? Font.body : Font.callout).weight(primary ? .bold : .semibold))
            .foregroundStyle(primary ? Color(white: 0.11) : .white)
            .padding(.horizontal, primary ? (big ? 26 : 20) : (big ? 18 : 14))
            .frame(minHeight: big ? 42 : 34)
            .background(primary ? Color.white : Color.white.opacity(configuration.isPressed ? 0.26 : 0.16), in: Capsule())
            .shadow(color: .black.opacity(primary ? 0.25 : 0), radius: 10, y: 8)
            .opacity(configuration.isPressed && primary ? 0.85 : 1)
            .contentShape(Capsule())
    }
}

/// A book's spine in its own colour (a book's card on Highlights).
struct TintSpine: View {
    let book: String?
    @State private var tint: Color?
    var body: some View {
        RoundedRectangle(cornerRadius: 2).fill(tint ?? Color.secondary.opacity(0.25)).frame(width: 4)
            .task(id: book) { if let book, book.hasPrefix("cal:") { tint = await CoverTint.book(book)?.1 } }
    }
}

struct DafCard: ViewModifier {
    let radius: CGFloat
    @Environment(\.colorScheme) private var scheme
    func body(content: Content) -> some View {
        let t = Theme.shared, dark = scheme == .dark, pal = t.palette(dark: dark)
        let shape = RoundedRectangle(cornerRadius: pal.room == "cyber" ? 6 : radius, style: .continuous)
        let shade = Color(red: 60 / 255, green: 50 / 255, blue: 30 / 255)
        content
            .background(t.card, in: shape)
            .overlay {
                switch pal.room {
                case "rustic"?:            // parchment inside a brass rule
                    shape.inset(by: 3).strokeBorder(Color(red: 0.69, green: 0.54, blue: 0.24).opacity(0.3), lineWidth: 1)
                case "cyber"?:
                    shape.strokeBorder(Color(nsColor: Theme.rgb(pal.accent)).opacity(0.3), lineWidth: 1)
                case "gothic"?:            // a gold course along its top
                    Rectangle().fill(Color(red: 0.79, green: 0.64, blue: 0.29).opacity(0.7)).frame(height: 2)
                        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
                        .clipShape(shape)
                default:
                    shape.strokeBorder(dark ? Color.white.opacity(0.07) : shade.opacity(0.09), lineWidth: 1)
                }
            }
            .shadow(color: dark ? .black.opacity(0.4) : shade.opacity(0.06), radius: 1, y: 1)
            .shadow(color: dark ? .black.opacity(0.45) : shade.opacity(pal.room == nil ? 0.13 : 0.12), radius: 9, y: 6)
    }
}

// MARK: - the Rooms' materials

/// A room's materials (style.css's textures): SVG noise in the page, made here with the same arithmetic
/// (Turbulence) and the same colour matrices, so the wood, leather and stone are the page's own.
enum Texture: String, CaseIterable, Sendable {
    case grainH, grainHLt, fibre, mottle, stone, stoneLt, grit, gritLt, leather, ashlar, ashlarLt

    /// Tiled across whatever it's under.
    @MainActor static func tile(_ m: Texture) -> some View {
        Group {
            if let img = Materials.shared.image(m) { Image(nsImage: img).resizable(resizingMode: .tile) } else { Color.clear }
        }
        .allowsHitTesting(false)
    }

    /// width, height (in points), base frequency x, y, octaves, seed, and the colour matrix's rgb, alpha·R and alpha's constant
    nonisolated var spec: (w: Int, h: Int, fx: Double, fy: Double, oct: Int, seed: Int, rgb: (Double, Double, Double), a: Double, b: Double) {
        switch self {
        case .grainH: return (640, 220, 0.0022, 0.2, 3, 3, (0.22, 0.11, 0.03), 1.5, -0.6)
        case .grainHLt: return (640, 220, 0.0022, 0.2, 3, 3, (1, 0.84, 0.62), 0.55, -0.22)
        case .fibre: return (180, 180, 0.85, 0.85, 2, 9, (0.25, 0.17, 0.08), 0.45, -0.17)
        case .mottle: return (420, 420, 0.006, 0.007, 3, 11, (0.42, 0.26, 0.08), 1.0, -0.4)
        case .stone: return (400, 400, 0.018, 0.02, 4, 4, (0.1, 0.09, 0.11), 0.5, -0.19)
        case .stoneLt: return (400, 400, 0.018, 0.02, 4, 4, (0.85, 0.82, 0.9), 0.35, -0.12)
        case .grit: return (160, 160, 0.7, 0.7, 3, 21, (0, 0, 0), 0.5, -0.2)
        case .gritLt: return (160, 160, 0.7, 0.7, 3, 21, (1, 1, 1), 0.22, -0.08)
        case .leather: return (220, 220, 0.32, 0.32, 2, 13, (0, 0, 0), -0.28, 0.2576)
        case .ashlar, .ashlarLt: return (176, 112, 0, 0, 0, 0, (0, 0, 0), 0, 0)
        }
    }

    /// Made at twice the size, as a Retina screen draws the page's.
    nonisolated func make() -> NSImage? {
        let sp = spec, scale = 2, w = sp.w * scale, h = sp.h * scale
        var px = [UInt8](repeating: 0, count: w * h * 4)
        if self == .ashlar || self == .ashlarLt {
            // stone courses: two rows of blocks, each row's joint half a block over
            let ok: Bool = px.withUnsafeMutableBytes { buf in
                guard let ctx = CGContext(data: buf.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                          space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
                ctx.scaleBy(x: CGFloat(scale), y: CGFloat(scale))
                ctx.translateBy(x: 0, y: CGFloat(sp.h)); ctx.scaleBy(x: 1, y: -1)      // the page's way up
                ctx.setStrokeColor(self == .ashlar ? CGColor(srgbRed: 60 / 255, green: 50 / 255, blue: 40 / 255, alpha: 0.16) : CGColor(srgbRed: 1, green: 245 / 255, blue: 230 / 255, alpha: 0.07))
                ctx.setLineWidth(1.2)
                for (a, b) in [((0.0, 0.6), (176.0, 0.6)), ((0, 56.6), (176, 56.6)), ((0.6, 0), (0.6, 56)), ((88.6, 56), (88.6, 112))] {
                    ctx.move(to: CGPoint(x: a.0, y: a.1)); ctx.addLine(to: CGPoint(x: b.0, y: b.1))
                }
                ctx.strokePath()
                return true
            }
            return ok ? Self.image(px, w, h, sp.w, sp.h) : nil
        }
        let n = Turbulence(seed: sp.seed)
        // the colour matrix's colour is in the filter's linear light; the screen's is sRGB
        func srgb(_ v: Double) -> Double { v <= 0.0031308 ? 12.92 * v : 1.055 * pow(v, 1 / 2.4) - 0.055 }
        let cr = srgb(sp.rgb.0), cg = srgb(sp.rgb.1), cb = srgb(sp.rgb.2)
        var alpha = [Double](repeating: 0, count: w * h)
        if self == .leather {
            // the noise's alpha as a surface, lit from the top left (feDiffuseLighting: surfaceScale 1.6, azimuth 225°, elevation 52°)
            var s = [Double](repeating: 0, count: w * h)
            for y in 0..<h { for x in 0..<w {
                let v = n.fractal(3, Double(x) / Double(scale), Double(y) / Double(scale), sp.fx, sp.fy, sp.oct, Double(sp.w), Double(sp.h))
                s[y * w + x] = min(1, max(0, (v + 1) / 2))
            } }
            let az = 225.0 * .pi / 180, el = 52.0 * .pi / 180
            let lx = cos(az) * cos(el), ly = sin(az) * cos(el), lz = sin(el), ss = 1.6
            func at(_ x: Int, _ y: Int) -> Double { s[((y + h) % h) * w + (x + w) % w] }
            for y in 0..<h { for x in 0..<w {
                let gx = (at(x + 1, y - 1) + 2 * at(x + 1, y) + at(x + 1, y + 1)) - (at(x - 1, y - 1) + 2 * at(x - 1, y) + at(x - 1, y + 1))
                let gy = (at(x - 1, y + 1) + 2 * at(x, y + 1) + at(x + 1, y + 1)) - (at(x - 1, y - 1) + 2 * at(x, y - 1) + at(x + 1, y - 1))
                let nx = -ss * gx / 4, ny = -ss * gy / 4, len = (nx * nx + ny * ny + 1).squareRoot()
                let lit = min(1, max(0, (nx * lx + ny * ly + lz) / len))
                alpha[y * w + x] = sp.a * lit + sp.b
            } }
        } else {
            for y in 0..<h { for x in 0..<w {
                let v = n.fractal(0, Double(x) / Double(scale), Double(y) / Double(scale), sp.fx, sp.fy, sp.oct, Double(sp.w), Double(sp.h))
                alpha[y * w + x] = sp.a * min(1, max(0, (v + 1) / 2)) + sp.b
            } }
        }
        for i in 0..<(w * h) {
            let a = min(1, max(0, alpha[i]))
            px[i * 4] = UInt8((cr * a * 255).rounded()); px[i * 4 + 1] = UInt8((cg * a * 255).rounded())
            px[i * 4 + 2] = UInt8((cb * a * 255).rounded()); px[i * 4 + 3] = UInt8((a * 255).rounded())
        }
        return Self.image(px, w, h, sp.w, sp.h)
    }

    nonisolated private static func image(_ px: [UInt8], _ w: Int, _ h: Int, _ pw: Int, _ ph: Int) -> NSImage? {
        guard let prov = CGDataProvider(data: Data(px) as CFData),
              let cg = CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: w * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                               bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue), provider: prov, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
        else { return nil }
        return NSImage(cgImage: cg, size: NSSize(width: pw, height: ph))
    }
}

/// The materials, made once each, away from the main thread, as they're first wanted.
@MainActor
@Observable
final class Materials {
    static let shared = Materials()
    private var made: [Texture: NSImage] = [:]
    @ObservationIgnored private var making = Set<Texture>()

    func image(_ m: Texture) -> NSImage? {
        if let i = made[m] { return i }
        if !making.contains(m) {
            making.insert(m)
            Task.detached(priority: .utility) {
                let img = m.make()
                await MainActor.run { if let img { Materials.shared.made[m] = img } }
            }
        }
        return nil
    }
}

/// SVG's feTurbulence, fractal noise (the reference code in SVG 1.1, 15.25.12, with tiles stitched the
/// way browsers do it), so a room's textures come out as the page draws them.
struct Turbulence: Sendable {
    private var lattice = [Int](repeating: 0, count: 514)
    private var gradient = [[Double]](repeating: [Double](repeating: 0, count: 1028), count: 4)

    init(seed s0: Int) {
        let m = 2147483647, a = 16807, q = 127773, r = 2836
        var seed = s0
        if seed <= 0 { seed = -(seed % (m - 1)) + 1 }
        if seed > m - 1 { seed = m - 1 }
        func next() -> Int {
            seed = a * (seed % q) - r * (seed / q)
            if seed <= 0 { seed += m }
            return seed
        }
        for k in 0..<4 {
            for i in 0..<256 {
                lattice[i] = i
                var g0 = Double(next() % 512 - 256) / 256
                var g1 = Double(next() % 512 - 256) / 256
                let s = (g0 * g0 + g1 * g1).squareRoot()
                if s > 0 { g0 /= s; g1 /= s }
                gradient[k][i * 2] = g0; gradient[k][i * 2 + 1] = g1
            }
        }
        var i = 255
        while i > 0 {
            let k = lattice[i], j = next() % 256
            lattice[i] = lattice[j]; lattice[j] = k
            i -= 1
        }
        for i in 0..<258 {
            lattice[256 + i] = lattice[i]
            for k in 0..<4 { gradient[k][(256 + i) * 2] = gradient[k][i * 2]; gradient[k][(256 + i) * 2 + 1] = gradient[k][i * 2 + 1] }
        }
    }

    private func noise2(_ ch: Int, _ vx: Double, _ vy: Double, _ wrapX: Int, _ width: Int, _ wrapY: Int, _ height: Int) -> Double {
        let tx = vx + 4096, ty = vy + 4096
        var bx0 = Int(tx.rounded(.down)), by0 = Int(ty.rounded(.down))
        let rx0 = tx - Double(bx0), ry0 = ty - Double(by0), rx1 = rx0 - 1, ry1 = ry0 - 1
        var bx1 = bx0 + 1, by1 = by0 + 1
        if bx0 >= wrapX { bx0 -= width }
        if bx1 >= wrapX { bx1 -= width }
        if by0 >= wrapY { by0 -= height }
        if by1 >= wrapY { by1 -= height }
        bx0 &= 255; bx1 &= 255; by0 &= 255; by1 &= 255
        let i = lattice[bx0], j = lattice[bx1]
        let b00 = lattice[i + by0], b10 = lattice[j + by0], b01 = lattice[i + by1], b11 = lattice[j + by1]
        let sx = rx0 * rx0 * (3 - 2 * rx0), sy = ry0 * ry0 * (3 - 2 * ry0)
        let g = gradient[ch]
        var u = rx0 * g[b00 * 2] + ry0 * g[b00 * 2 + 1], v = rx1 * g[b10 * 2] + ry0 * g[b10 * 2 + 1]
        let a = u + sx * (v - u)
        u = rx0 * g[b01 * 2] + ry1 * g[b01 * 2 + 1]; v = rx1 * g[b11 * 2] + ry1 * g[b11 * 2 + 1]
        let b = u + sx * (v - u)
        return a + sy * (b - a)
    }

    /// The fractal sum at a point, its frequencies fitted to the tile so it repeats without a seam.
    func fractal(_ ch: Int, _ x: Double, _ y: Double, _ fx0: Double, _ fy0: Double, _ octaves: Int, _ tw: Double, _ th: Double) -> Double {
        func fit(_ f: Double, _ t: Double) -> Double {
            guard f != 0 else { return f }
            let lo = (t * f).rounded(.down) / t, hi = (t * f).rounded(.up) / t
            return lo > 0 && f / lo < hi / f ? lo : hi
        }
        let fx = fit(fx0, tw), fy = fit(fy0, th)
        var width = Int(tw * fx + 0.5), height = Int(th * fy + 0.5)
        var wrapX = 4096 + width, wrapY = 4096 + height
        var vx = x * fx, vy = y * fy, ratio = 1.0, sum = 0.0
        for _ in 0..<octaves {
            sum += noise2(ch, vx, vy, wrapX, width, wrapY, height) / ratio
            vx *= 2; vy *= 2; ratio *= 2
            width *= 2; wrapX = 2 * wrapX - 4096
            height *= 2; wrapY = 2 * wrapY - 4096
        }
        return sum
    }
}

/// The page behind the cards: the new look's sheet, or in a room its wall (style.css --tx-wall).
struct PageBack: View {
    @Environment(\.colorScheme) private var scheme
    var body: some View {
        let t = Theme.shared, dark = scheme == .dark, p = t.palette(dark: dark)
        if p.room != nil {
            RoomWall(p: p, dark: dark)
        } else {
            t.page
        }
    }
}

struct RoomWall: View {
    let p: Palette
    let dark: Bool
    var body: some View {
        let wall = Color(nsColor: Theme.rgb(p.wall ?? p.bg))
        ZStack {
            wall
            switch p.room {
            case "wood"?:
                Texture.tile(dark ? .grainHLt : .grainH)
                wall.opacity(dark ? 0.45 : 0.68)
            case "rustic"?:
                if dark {
                    LinearGradient(colors: [.clear, .black.opacity(0.25)], startPoint: .top, endPoint: .bottom)
                    Texture.tile(.leather)
                } else {
                    Texture.tile(.fibre)
                    Texture.tile(.mottle)
                }
            case "gothic"?:
                Texture.tile(dark ? .gritLt : .grit)
                Texture.tile(dark ? .stoneLt : .stone)
                Texture.tile(dark ? .ashlarLt : .ashlar)
            case "cyber"?:
                CyberGrid(neon: Color(nsColor: Theme.rgb(p.accent)), glow: dark ? Color(red: 1, green: 0.31, blue: 0.6) : Color(red: 0.88, green: 0.16, blue: 0.48), glowAt: 0.1)
            default:
                EmptyView()
            }
        }
        .allowsHitTesting(false)
    }
}

/// The Cyberpunk library's wall: a grid in the neon, lit magenta from above.
struct CyberGrid: View {
    let neon: Color
    let glow: Color
    var glowAt = 0.1
    var lines = true
    var body: some View {
        ZStack {
            if lines {
                Canvas { ctx, size in
                    var p = Path()
                    var x = 0.5
                    while x < size.width { p.move(to: CGPoint(x: x, y: 0)); p.addLine(to: CGPoint(x: x, y: size.height)); x += 32 }
                    var y = 0.5
                    while y < size.height { p.move(to: CGPoint(x: 0, y: y)); p.addLine(to: CGPoint(x: size.width, y: y)); y += 32 }
                    ctx.stroke(p, with: .color(neon.opacity(0.09)), lineWidth: 1)
                }
            }
            GeometryReader { g in
                EllipticalGradient(colors: [glow.opacity(glowAt), .clear], center: .top, startRadiusFraction: 0, endRadiusFraction: 0.5)
                    .frame(width: g.size.width * 1.8, height: g.size.height * 1.2)
                    .position(x: g.size.width / 2, y: 0)
            }
        }
    }
}

/// What a room's frame is made of (look2.css --l2-tx-back over --frame): the sidebar, in a room.
struct RoomFrameBack: View {
    let p: Palette
    let dark: Bool
    var body: some View {
        let frame = Color(nsColor: Theme.rgb(p.frame ?? p.bg))
        ZStack {
            frame
            switch p.room {
            case "wood"?:
                LinearGradient(colors: [Color(red: 1, green: 0.9, blue: 0.75).opacity(dark ? 0.03 : 0.06), .black.opacity(dark ? 0.3 : 0.22)], startPoint: .top, endPoint: .bottom)
                Texture.tile(dark ? .grainHLt : .grainH)
            case "rustic"?:
                LinearGradient(colors: [Color(red: 1, green: 0.86, blue: 0.7).opacity(0.05), .black.opacity(0.24)], startPoint: .top, endPoint: .bottom)
                Texture.tile(.leather)
                HStack { Spacer(); StitchLine(color: Color(nsColor: Theme.rgb(p.frameAccent ?? p.accent)).opacity(0.7)).padding(.trailing, 6) }
            case "gothic"?:
                Texture.tile(.grit)
                LinearGradient(colors: [.white.opacity(0.04), .black.opacity(0.28)], startPoint: .top, endPoint: .bottom)
            case "cyber"?:
                CyberGrid(neon: .clear, glow: Color(red: 1, green: 0.31, blue: 0.6), glowAt: 0.16, lines: false)
                Canvas { ctx, size in          // scanlines
                    var y = 0.0
                    while y < size.height { ctx.fill(Path(CGRect(x: 0, y: y, width: size.width, height: 1)), with: .color(.white.opacity(0.035))); y += 3 }
                }
            default:
                EmptyView()
            }
        }
        .allowsHitTesting(false)
    }
}

/// Stitching down the leather's edge.
struct StitchLine: View {
    let color: Color
    var body: some View {
        GeometryReader { g in
            Path { p in p.move(to: CGPoint(x: 0.75, y: 0)); p.addLine(to: CGPoint(x: 0.75, y: g.size.height)) }
                .stroke(color, style: StrokeStyle(lineWidth: 1.5, dash: [7, 5]))
        }
        .frame(width: 1.5)
    }
}

/// The sidebar in a room: made of the room's frame, its words light on it, and its own accent.
struct RoomFrame: ViewModifier {
    @Environment(\.colorScheme) private var scheme
    func body(content: Content) -> some View {
        let t = Theme.shared, dark = scheme == .dark, p = t.palette(dark: dark)
        if p.room != nil {
            content
                .scrollContentBackground(.hidden)
                .background { RoomFrameBack(p: p, dark: dark).ignoresSafeArea() }
                .environment(\.colorScheme, .dark)
                .tint(Color(nsColor: Theme.rgb(p.frameAccent ?? p.accent)))
        } else {
            content
        }
    }
}

// MARK: - Today's panel and Books' Reading Now

/// Today's panel (look2.js L.hero): the book opened last (from the nightstand or beside it) in its own
/// colour, with the lines where I left off, Continue Reading and the book's page, and the day's ring.
struct TodayHero: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    let today: J
    @State private var excerpt: String?
    /// Kept while Daf is open, as the page keeps them.
    @MainActor private static var excerpts: [String: String] = [:]

    /// The book opened last, from the nightstand or beside it.
    static func book(_ t: J) -> J? {
        var best: J?
        for b in t.a("nightstand") + [t.o("offstand")].compactMap({ $0 }) where best == nil || (b.d("last_read") ?? 0) > (best?.d("last_read") ?? 0) { best = b }
        return best
    }

    var body: some View {
        let b = Self.book(today)
        Group {
            if let b, let id = b.s("id") {
                ViewThatFits(in: .horizontal) {
                    // (the words' ideal width is set, or the lines where I left off, one long line, never fit)
                    HStack(alignment: .center, spacing: 34) { cover(b, id, 180); words(b, id).frame(minWidth: 300, idealWidth: 420, maxWidth: .infinity, alignment: .leading); ring }
                    VStack(alignment: .leading, spacing: 24) {
                        HStack(alignment: .center, spacing: 24) { cover(b, id, 120); words(b, id).frame(minWidth: 200, idealWidth: 300, maxWidth: .infinity, alignment: .leading) }
                        ring
                    }
                }
                .padding(.horizontal, 40).padding(.vertical, 32)
                .frame(maxWidth: .infinity, minHeight: 320, alignment: .leading)
                .tintPanel(book: b.b("has_cover") ? id : nil)
                .task(id: id) { await loadExcerpt(b, id) }
            } else {
                HStack(spacing: 34) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("TODAY").font(.caption.weight(.bold)).tracking(1.2).foregroundStyle(.white.opacity(0.7))
                        Text(TodayView.longDate(today.s("date"))).font(Theme.shared.display(40))
                        Button("Choose a Book") { model.place = .books }.buttonStyle(PanelButton(primary: true)).padding(.top, 16)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    ring
                }
                .padding(.horizontal, 40).padding(.vertical, 32)
                .tintPanel()
            }
        }
    }

    private func cover(_ b: J, _ id: String, _ w: CGFloat) -> some View {
        Button { model.showBook(id) } label: {
            Cover(path: b.b("has_cover") ? "/api/cover/" + API.enc(id) : nil, title: b.s("title") ?? "", book: true)
                .frame(width: w, height: w * 1.5)
                .clipShape(UnevenRoundedRectangle(topLeadingRadius: 4, bottomLeadingRadius: 4, bottomTrailingRadius: 7, topTrailingRadius: 7))
                .shadow(color: .black.opacity(0.5), radius: 22, y: 26)
        }
        .buttonStyle(.plain)
        .help(PaperPages.short(b.s("title")))
    }

    private func words(_ b: J, _ id: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("CONTINUE").font(.caption.weight(.bold)).tracking(1.2).foregroundStyle(.white.opacity(0.7))
            Text(PaperPages.short(b.s("title"))).font(Theme.shared.display(40)).lineLimit(3).minimumScaleFactor(0.7).padding(.top, 6)
            Text([b.s("author"), b.d("progress").map { "\(Int($0.rounded()))%" }, b.s("progress_note")].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                .font(.callout).foregroundStyle(.white.opacity(0.74)).lineLimit(1).padding(.top, 8)
            if let x = excerpt, !x.isEmpty {
                Text(x).font(.system(size: 17, design: .serif)).lineSpacing(5).foregroundStyle(.white.opacity(0.9)).lineLimit(3).padding(.top, 16)
            }
            HStack(spacing: 10) {
                Button("Continue Reading") { read(b, id) }.buttonStyle(PanelButton(primary: true))
                Button("Book") { model.showBook(id) }.buttonStyle(PanelButton())
            }
            .padding(.top, excerpt?.isEmpty == false ? 16 : 22)
        }
    }

    /// The ring of the day's goal, white on the panel, with what's left and the day's count.
    private var ring: some View {
        let m = today.o("main")
        let day = m != nil && !(m?.s("kind") == "minutes" && m?.s("period") == "day")
        let done = day ? m?.d("done") ?? 0 : (today.d("counted") ?? 0).rounded(.down)
        let goal = day ? m?.d("target") ?? 1 : (today.d("goal") ?? 60).rounded()
        let left = max(0, goal - done), unit = day ? m?.s("unit") ?? "" : ""
        let dayN = today.o("year30")?.i("today_index").map { $0 + 1 }
        let st = today.o("streak"), streak: String? = (st?.i("goal") ?? 0) > 1 ? "\(st!.i("goal")!) in a row" : (st?.i("any") ?? 0) > 1 ? "\(st!.i("any")!) days reading" : nil
        return Button { UserDefaults.standard.set("goals", forKey: "prefsTab"); model.showSettings = true } label: {
            VStack(spacing: 8) {
                ZStack {
                    Circle().stroke(.white.opacity(0.2), lineWidth: 12)
                    Circle().trim(from: 0, to: goal > 0 ? min(1, done / goal) : 0)
                        .stroke(.white, style: StrokeStyle(lineWidth: 12, lineCap: .round)).rotationEffect(.degrees(-90))
                    VStack(spacing: 0) {
                        Text("\(Int(done))").font(.system(size: 38, weight: .bold, design: .rounded)).monospacedDigit()
                        Text("of \(Int(goal))").font(.caption).foregroundStyle(.white.opacity(0.74))
                    }
                }
                .frame(width: 150, height: 150)
                Text(left > 0 ? "\(Int(left)) to go" : "Done for today").font(.headline).padding(.top, 4)
                Text([unit.isEmpty ? nil : unit, dayN.map { "Day \($0)" }, streak].compactMap { $0 }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(.white.opacity(0.74))
            }
            .frame(minWidth: 170)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("Goals")
    }

    /// In Daf's own reader when that's where I've been reading it, else its page (look2.js readHref).
    private func read(_ b: J, _ id: String) {
        if (b.s("progress_note") ?? "").hasSuffix("in Daf") { openWindow(id: "route", value: "#ebook/" + API.enc(id)) } else { model.showBook(id) }
    }

    private func loadExcerpt(_ b: J, _ id: String) async {
        if let x = Self.excerpts[id] { excerpt = x; return }
        excerpt = nil
        guard let j = try? await API.shared.json("/api/books/" + API.enc(id) + "/excerpt") else { return }
        let x = j.s("text") ?? ""
        Self.excerpts[id] = x
        withAnimation(.easeOut(duration: 0.25)) { excerpt = x }
    }
}

/// Books: the first book on the nightstand, as a panel in its own colour (look2.js L.readingNow).
struct ReadingNow: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    let book: J

    var body: some View {
        let id = book.s("id") ?? ""
        HStack(alignment: .center, spacing: 16) {
            Button { model.showBook(id) } label: {
                Cover(path: book.b("has_cover") ? "/api/cover/" + API.enc(id) : nil, title: book.s("title") ?? "", book: true)
                    .frame(width: 64, height: 96)
                    .shadow(color: .black.opacity(0.45), radius: 12, y: 12)
            }
            .buttonStyle(.plain)
            VStack(alignment: .leading, spacing: 4) {
                Text("READING NOW").font(.caption2.weight(.bold)).tracking(1.1).foregroundStyle(.white.opacity(0.7))
                Text(PaperPages.short(book.s("title"))).font(Theme.shared.display(20)).lineLimit(2)
                Text([book.s("author"), book.d("progress").map { "\(Int($0.rounded()))%" }, book.s("progress_note")].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(.white.opacity(0.74)).lineLimit(1)
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 8) { buttons(id) }
                    VStack(alignment: .leading, spacing: 6) { buttons(id) }
                }
                .padding(.top, 8)
            }
            Spacer(minLength: 0)
        }
        .padding(16)
        .tintPanel(book: book.b("has_cover") ? id : nil, radius: 18, glow: false)
    }

    @ViewBuilder private func buttons(_ id: String) -> some View {
        if book.b("readable") {
            Button("Continue Reading") { openWindow(id: "route", value: "#ebook/" + API.enc(id)) }.buttonStyle(PanelButton(primary: true, big: false))
        }
        Button("Book") { model.showBook(id) }.buttonStyle(PanelButton(big: false))
    }
}

import AppKit
import AVFoundation
import AVKit
import SwiftUI
import WebKit

/// A video or an episode, as the page's: the player above the transcript, which follows along as it
/// plays; a timestamp plays from there; Clip 30s highlights the last 30 seconds.
/// - YouTube: its private-mode player (youtube-nocookie) in a web view. With no transcript yet,
///   YouTube's captions or a transcription on the server.
/// - A reel (social.py): Daf's own copy of the video, standing up, in AVPlayer (/api/media/<id>).
/// - A lecture (lectures.py): Daf's own file, wide, in AVPlayer (/api/lectures/<id>/video), or Jellyfin's copy
///   when the page came through the public address (`media_jf`), falling back to Daf's own if that won't play.
/// A video (not an episode) is watched as View says (VideoView), and Daf keeps where it was stopped.
/// - A podcast episode (episodes.py): it plays in Daf's player along the bottom (Player), so it goes
///   on while you read something else; here are its −15 and +30, the speed and the chapters, and its
///   transcript follows the player. Where you stop goes to Daf in stretches, for AntennaPod.
@MainActor
@Observable
final class VideoView {
    static let shared = VideoView()
    /// Side by side: the video above the text, as it always was. Theater: as big as the window allows,
    /// on a dark band (Follow Along then leaves the text where it is, and the captions carry the line).
    /// Audio: no picture, a play button and the time.
    enum Mode: String, CaseIterable { case side, theater, audio }
    static let rates: [Double] = [1, 1.25, 1.5, 1.75, 2]
    static let sleeps = [0, 15, 30, 60]

    var mode = Mode(rawValue: UserDefaults.standard.string(forKey: "vview") ?? "") ?? .side {
        didSet { UserDefaults.standard.set(mode.rawValue, forKey: "vview") }
    }
    /// The line being said over the picture, full screen too.
    var caps = UserDefaults.standard.bool(forKey: "vcaps") { didSet { UserDefaults.standard.set(caps, forKey: "vcaps") } }
    /// Dim the room: the window around the video goes dark while its page is the one showing.
    var dim = UserDefaults.standard.bool(forKey: "vdim") { didSet { UserDefaults.standard.set(dim, forKey: "vdim") } }
    var rate: Double = { let r = UserDefaults.standard.double(forKey: "vrate"); return VideoView.rates.contains(r) ? r : 1 }() {
        didSet { UserDefaults.standard.set(rate, forKey: "vrate") }
    }
    /// The sleep timer: its minutes, and when it pauses the video.
    private(set) var sleep = 0
    private(set) var sleepAt: Date?
    @ObservationIgnored private var sleepTask: Task<Void, Never>?

    func theater() { mode = mode == .theater ? .side : .theater }

    func setSleep(_ minutes: Int, _ v: VideoPlayer) {
        sleepTask?.cancel()
        sleep = minutes
        sleepAt = minutes > 0 ? Date().addingTimeInterval(Double(minutes) * 60) : nil
        guard minutes > 0 else { return }
        sleepTask = Task { [weak self, weak v] in
            try? await Task.sleep(nanoseconds: UInt64(minutes) * 60_000_000_000)
            guard !Task.isCancelled, let self else { return }
            v?.pause()
            self.sleep = 0
            self.sleepAt = nil
            AppModel.shared.say("Paused")
        }
    }

    /// Minutes to go on the sleep timer, for the menu.
    var sleepLeft: Int? { sleepAt.map { max(1, Int(($0.timeIntervalSinceNow / 60).rounded())) } }

    static func rateLabel(_ r: Double) -> String { (r == r.rounded() ? String(Int(r)) : String(r)) + "×" }
}

@MainActor
@Observable
final class VideoPlayer {
    enum Kind { case youtube, reel, lecture, episode }
    let kind: Kind
    let ytID: String
    var playing = false
    var time: Double = 0
    var duration: Double = 0
    var follow = true
    /// An episode's speed: the player's, kept for the next one, as the page keeps it.
    var rate: Double = 1
    /// Daf's own video's shape, width over height, once it says: Instagram's feed has square and wide reels too.
    var aspect: Double?
    /// The video's doc, whose place it keeps (POST /api/docs/<id>/video-at, as reader.js keepAt), and
    /// for a lecture how far it has played (its progress, not how far its transcript was scrolled).
    @ObservationIgnored var keepID: String?
    @ObservationIgnored var lecture = false
    @ObservationIgnored var progress: Double = 0
    @ObservationIgnored var kept: Double = 0
    @ObservationIgnored private var keptAt = Date.distantPast
    /// Daf's own copy of a lecture, when Jellyfin's is the one playing: where it goes if that won't play.
    @ObservationIgnored private var fallback: String?
    /// The frame it plays in, with the caption over it (VideoFrame).
    @ObservationIgnored weak var frame: VideoFrameView?
    @ObservationIgnored private var escape: Any?
    /// The line being said, over the picture (View › Captions).
    @ObservationIgnored var caption = "" { didSet { if caption != oldValue { frame?.cap.text = caption } } }
    @ObservationIgnored weak var web: WKWebView?
    @ObservationIgnored private(set) var av: AVPlayer?
    @ObservationIgnored private var timer: Timer?
    @ObservationIgnored var onTick: ((Double, Bool) -> Void)?
    /// An episode as the player takes it, where to start once it plays (and whether to start at once).
    @ObservationIgnored private(set) var item: Player.Item?
    @ObservationIgnored var startAt: Double?
    @ObservationIgnored var startPlaying = false
    /// An episode's page, which changes once if it's saved to the Library.
    var docID: String? {
        get { item?.doc }
        set { item?.doc = newValue }
    }

    static let rates = Player.rates

    init(ytID: String) {
        kind = .youtube
        self.ytID = ytID
    }

    /// A reel's or a lecture's video: from Daf with the sign-in (or Jellyfin's, with Daf's own as the fallback).
    init(media: String, kind: Kind, fallback: String? = nil) {
        self.kind = kind
        ytID = ""
        self.fallback = fallback
        av = AVPlayer(playerItem: Player.playerItem(media))
    }

    /// An episode, played by Daf's player.
    init(episode: Player.Item) {
        kind = .episode
        ytID = ""
        item = episode
        duration = episode.duration
        rate = Player.shared.rate
    }

    /// The episode is the one in the player.
    private var mine: Bool { item.map { Player.shared.is($0.id) } ?? false }

    /// The video's id in a YouTube or Invidious address.
    static func id(_ url: String?) -> String? {
        guard let u = url, let r = u.range(of: "(?:v=|youtu\\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})", options: .regularExpression) else { return nil }
        return String(u[r].suffix(11))
    }

    var html: String {
        """
        <!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;height:100%;background:#000;overflow:hidden}#p{position:absolute;inset:0;width:100%;height:100%}</style></head>
        <body><div id="p"></div><script src="https://www.youtube.com/iframe_api"></script><script>
        var player = null;
        function onYouTubeIframeAPIReady(){ player = new YT.Player('p', { videoId: '\(ytID)', host: 'https://www.youtube-nocookie.com', width: '100%', height: '100%',
          playerVars: { rel: 0, modestbranding: 1, playsinline: 1, fs: 0, start: \(Int(startAt ?? 0)) } }); }
        function dafState(r){ try { if (r && player.getPlaybackRate() !== r) player.setPlaybackRate(r);
          return [player.getCurrentTime() || 0, player.getPlayerState() === 1 ? 1 : 0, player.getDuration() || 0]; } catch(e){ return [0, 0, 0]; } }
        function dafPause(){ try { player.pauseVideo(); } catch(e){} }
        function dafSeek(t){ try { player.seekTo(t, true); player.playVideo(); } catch(e){} }
        function dafToggle(){ try { player.getPlayerState() === 1 ? player.pauseVideo() : player.playVideo(); } catch(e){} }
        </script></body></html>
        """
    }

    func start() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in MainActor.assumeIsolated { self?.poll() } }
        if kind == .episode, let it = item, !mine {
            if let t = startAt { time = t }
            if startPlaying { startPlaying = false; Player.shared.play(it, at: startAt ?? 0) }
            else if duration == 0, let path = it.tracks.first?.url, !path.isEmpty {
                // its length from the file, as the page's audio element finds it, when Daf doesn't say
                Task { [weak self] in
                    guard let d = try? await Player.playerItem(path).asset.load(.duration), d.isNumeric, d.seconds > 0,
                          let self, self.duration == 0 else { return }
                    self.duration = d.seconds
                }
            }
        }
    }

    /// Closed: a video keeps its place and stops playing; an episode goes on in the player.
    func stop() {
        keepAt()
        timer?.invalidate()
        timer = nil
        av?.pause()
        if let f = frame, f.isInFullScreenMode { f.exitFullScreenMode(options: nil) }
        dropEscape()
    }

    /// Paused by the sleep timer.
    func pause() {
        if kind == .episode { if mine, Player.shared.playing { Player.shared.toggle() }; return }
        if let p = av { p.pause() } else { web?.evaluateJavaScript("dafPause()") }
    }

    /// Where it was stopped, for next time; near its end it's kept as the start, so a finished video starts
    /// over. A lecture is also as far along as it has played (PUT /api/docs/<id>/progress).
    func keepAt() {
        guard kind != .episode, let id = keepID else { return }
        keptAt = Date()
        let raw = time.rounded(.down)
        guard raw > 0 else { return }
        if lecture, duration > 0 {
            let pct = raw > duration - 15 ? 100 : (raw / duration * 100).rounded(.down)
            if pct > progress {
                progress = pct
                Task { try? await API.shared.send("PUT", "/api/docs/\(API.enc(id))/progress", ["pct": Int(pct)]) }
            }
        }
        let t = duration > 0 && raw > duration - 15 ? 0 : raw
        guard t != kept else { return }
        kept = t
        Task { try? await API.shared.send("POST", "/api/docs/\(API.enc(id))/video-at", ["at": t]) }
    }

    /// View › Full Screen: the frame, caption and all, over the whole screen; Escape brings it back.
    func fullScreen() {
        guard let f = frame else { return }
        if f.isInFullScreenMode { f.exitFullScreenMode(options: nil); dropEscape(); return }
        guard let screen = f.window?.screen ?? NSScreen.main else { return }
        f.enterFullScreenMode(screen, withOptions: [.fullScreenModeAllScreens: false])
        f.cap.needsDisplay = true
        escape = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] e in
            MainActor.assumeIsolated {
                guard e.keyCode == 53, let self, let f = self.frame, f.isInFullScreenMode else { return e }
                f.exitFullScreenMode(options: nil)
                f.cap.needsDisplay = true
                self.dropEscape()
                return nil
            }
        }
    }

    var fullScreenNow: Bool { frame?.isInFullScreenMode ?? false }

    private func dropEscape() {
        if let e = escape { NSEvent.removeMonitor(e) }
        escape = nil
    }

    /// Playing or paused: kept on a pause, and every ten seconds while it plays.
    private func went(_ on: Bool) {
        if on != playing {
            playing = on
            if !on { keepAt() }
        } else if on, Date().timeIntervalSince(keptAt) > 10 { keepAt() }
    }

    private func poll() {
        if kind == .episode { pollPlayer(); return }
        guard let p = av else { pollWeb(); return }
        if let item = p.currentItem, item.status == .failed, let f = fallback {
            // Jellyfin's copy wouldn't play: Daf's own, from the same moment
            fallback = nil
            if time > 0 { startAt = time }
            startPlaying = startPlaying || playing
            p.replaceCurrentItem(with: Player.playerItem(f))
            return
        }
        if let item = p.currentItem, item.status == .readyToPlay {
            if duration == 0, item.duration.isNumeric, item.duration.seconds > 0 { duration = item.duration.seconds }
            let size = item.presentationSize
            if aspect == nil, size.width > 0, size.height > 0 { aspect = size.width / size.height }
            if let at = startAt {
                startAt = nil
                p.seek(to: CMTime(seconds: at, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
                time = at
                if startPlaying { p.play() }
                return
            }
        }
        let t = p.currentTime().seconds, now = t.isFinite ? max(0, t) : 0
        let on = p.timeControlStatus != .paused
        time = now
        let r = Float(VideoView.shared.rate)
        if p.defaultRate != r { p.defaultRate = r; if on { p.rate = r } }
        went(on)
        onTick?(now, on)
    }

    /// An episode follows the player while it's the one playing there.
    private func pollPlayer() {
        let pl = Player.shared
        if mine {
            time = pl.time
            if pl.total > 0 { duration = pl.total }
            if playing != pl.playing { playing = pl.playing }
        } else if playing { playing = false }
        if abs(rate - pl.rate) > 0.001 { rate = pl.rate }
        onTick?(time, playing)
    }

    private func pollWeb() {
        web?.evaluateJavaScript("dafState(\(VideoView.shared.rate))") { [weak self] r, _ in
            MainActor.assumeIsolated {
                guard let self, let v = r as? [Any], v.count == 3 else { return }
                self.time = (v[0] as? NSNumber)?.doubleValue ?? 0
                let d = (v[2] as? NSNumber)?.doubleValue ?? 0
                if d > 0, d != self.duration { self.duration = d }
                self.went(((v[1] as? NSNumber)?.intValue ?? 0) == 1)
                self.onTick?(self.time, self.playing)
            }
        }
    }

    /// A time picked (a timestamp, a chapter, −15 or +30) plays from there; the slider only moves it.
    func seek(_ t: Double, play: Bool = true) {
        if kind == .episode, let it = item {
            if mine {
                Player.shared.seek(t)
                if play, !Player.shared.playing { Player.shared.toggle() }
            } else if play {
                Player.shared.play(it, at: t)
            } else {
                time = t
                startAt = t
            }
            return
        }
        guard let p = av else { web?.evaluateJavaScript("dafSeek(\(t))"); return }
        let to = max(0, duration > 1 ? min(t, duration - 1) : t)
        p.seek(to: CMTime(seconds: to, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
        time = to
        if p.timeControlStatus == .paused, play { p.play() }
    }

    func skip(_ s: Double) { seek(max(0, time + s)) }

    func toggle() {
        if kind == .episode, let it = item {
            if mine { Player.shared.toggle() } else { Player.shared.play(it, at: time) }
            return
        }
        guard let p = av else { web?.evaluateJavaScript("dafToggle()"); return }
        if p.timeControlStatus == .paused { p.play() } else { p.pause() }
    }

    /// The next speed: 1×, 1.2× and so on to 2×, then 0.8×.
    func nextRate() {
        Player.shared.nextRate()
        rate = Player.shared.rate
    }

    static func rateLabel(_ r: Double) -> String { Player.rateLabel(r) }

    static func clock(_ t: Double) -> String { Player.clock(t) }
}

/// A video's frame: the player (YouTube's in a web view with Daf's address as its page, since its embeds
/// want one, or AVKit's for Daf's own copy) with the caption over it, so View › Full Screen takes both.
struct VideoFrame: NSViewRepresentable {
    let player: VideoPlayer

    func makeNSView(context: Context) -> VideoFrameView {
        let inner: NSView
        if let av = player.av {
            let v = AVPlayerView()
            v.player = av
            v.controlsStyle = .inline
            v.videoGravity = .resizeAspect
            v.showsFullScreenToggleButton = false          // View › Full Screen, which takes the caption too
            v.allowsPictureInPicturePlayback = true
            inner = v
        } else {
            let config = WKWebViewConfiguration()
            config.preferences.isElementFullscreenEnabled = true
            config.mediaTypesRequiringUserActionForPlayback = []
            let web = WKWebView(frame: .zero, configuration: config)
            web.setValue(false, forKey: "drawsBackground")
            web.loadHTMLString(player.html, baseURL: API.shared.base)
            player.web = web
            inner = web
        }
        let f = VideoFrameView(inner)
        f.cap.text = player.caption
        player.frame = f
        player.start()
        return f
    }

    func updateNSView(_ f: VideoFrameView, context: Context) {}

    static func dismantleNSView(_ f: VideoFrameView, coordinator: ()) {
        if f.isInFullScreenMode { f.exitFullScreenMode(options: nil) }
        (f.inner as? WKWebView)?.loadHTMLString("", baseURL: nil)
        (f.inner as? AVPlayerView)?.player = nil
    }
}

final class VideoFrameView: NSView {
    let inner: NSView
    let cap = CaptionView()

    init(_ inner: NSView) {
        self.inner = inner
        super.init(frame: .zero)
        wantsLayer = true
        layer?.backgroundColor = NSColor.black.cgColor
        addSubview(inner)
        addSubview(cap)
    }

    required init?(coder: NSCoder) { fatalError() }

    override func layout() {
        super.layout()
        inner.frame = bounds
        cap.frame = bounds
    }
}

/// The line being said, over the picture: a dark rounded box near the bottom, in the reading serif, bigger
/// full screen (style.css .vcap). Clicks go through it to the player.
final class CaptionView: NSView {
    var text = "" { didSet { if text != oldValue { isHidden = text.isEmpty; needsDisplay = true } } }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        isHidden = true
    }

    required init?(coder: NSCoder) { fatalError() }

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func draw(_ dirtyRect: NSRect) {
        guard !text.isEmpty else { return }
        let full = superview?.isInFullScreenMode ?? false
        let size = full ? min(34, max(20, bounds.width * 0.024)) : min(22, max(15, bounds.width * 0.02))
        let base = NSFont.systemFont(ofSize: size)
        let font = base.fontDescriptor.withDesign(.serif).flatMap { NSFont(descriptor: $0, size: size) } ?? base
        let para = NSMutableParagraphStyle()
        para.alignment = .center
        let attrs: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: NSColor.white, .paragraphStyle: para]
        let most = bounds.width * 0.86 - 24
        let box = (text as NSString).boundingRect(with: NSSize(width: most, height: bounds.height), options: [.usesLineFragmentOrigin], attributes: attrs)
        let w = ceil(box.width) + 24, h = ceil(box.height) + 12
        let r = NSRect(x: (bounds.width - w) / 2, y: bounds.height * 0.15, width: w, height: h)
        NSColor(red: 10 / 255, green: 8 / 255, blue: 6 / 255, alpha: 0.74).setFill()
        NSBezierPath(roundedRect: r, xRadius: 8, yRadius: 8).fill()
        (text as NSString).draw(with: r.insetBy(dx: 12, dy: 6), options: [.usesLineFragmentOrigin], attributes: attrs)
    }
}

/// An episode's own bar, in the theme's colours: play and pause, where it is, and the rest to go.
struct AudioBar: View {
    let player: VideoPlayer
    /// Where the slider is while it's dragged; the audio goes there when it's let go.
    @State private var dragging: Double?

    var body: some View {
        HStack(spacing: 12) {
            Button { player.toggle() } label: {
                Image(systemName: player.playing ? "pause.fill" : "play.fill").font(.title2).frame(width: 28, height: 28)
            }
            .buttonStyle(.borderless)
            .help(player.playing ? "Pause (P)" : "Play (P)")
            Text(VideoPlayer.clock(dragging ?? player.time)).monospacedDigit().foregroundStyle(.secondary)
            Slider(value: Binding(get: { dragging ?? player.time }, set: { dragging = $0 }), in: 0...max(1, player.duration), onEditingChanged: { editing in
                if !editing, let t = dragging {
                    player.seek(t, play: false)
                    dragging = nil
                }
            })
            .disabled(player.duration == 0)
            Text(player.duration > 0 ? "−" + VideoPlayer.clock(max(0, player.duration - (dragging ?? player.time))) : "–:––")
                .monospacedDigit().foregroundStyle(.secondary)
        }
        .onAppear { player.start() }
    }
}

/// A video's or an episode's page: the player and its bar above the transcript (or the way to get one).
struct VideoArticle: View {
    @Environment(AppModel.self) private var app
    let model: ReaderModel
    @State private var asked: String?
    /// An episode's transcript once asked for here (Transcribe, Try Again), before the doc says so.
    @State private var podtr: J?
    @State private var vv = VideoView.shared
    @Environment(\.colorScheme) private var scheme

    private var doc: J? { model.doc }
    private var episode: J? { doc?.o("episode") }
    private var isReel: Bool { doc?.b("reel") ?? false }
    /// Dim the room: the window goes dark while this video's page is the one showing (not in Audio).
    private var dimmed: Bool { vv.dim && vv.mode != .audio && model.video.map { $0.kind != .episode } == true }

    var body: some View {
        GeometryReader { g in
            VStack(spacing: 0) {
                if let v = model.video {
                    switch v.kind {
                    case .youtube, .reel, .lecture: videoHead(v, g.size)
                    case .episode: episodeHead(v)
                    }
                    Divider()
                } else if isReel {
                    reelLink
                    Divider()
                }
                if doc?.list("blocks").isEmpty ?? true {
                    if isReel || doc?.b("lecture") == true { Spacer() } else if episode != nil {
                        Text("Nothing to read yet. The transcript shows here once there is one.")
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else { noTranscript }
                } else {
                    ArticleReader(model: model)
                }
            }
        }
        .task(id: model.id) { await watch() }
        .preferredColorScheme(dimmed ? .dark : nil)
    }

    // MARK: a video: YouTube's, a reel or a lecture, as View says

    /// The frame keeps its view whatever the layout (only its size changes), so YouTube's player isn't loaded again.
    private func videoHead(_ v: VideoPlayer, _ room: CGSize) -> some View {
        let theater = vv.mode == .theater, audio = vv.mode == .audio
        let a = max(0.2, v.aspect ?? (v.kind == .reel ? 9 / 16 : 16 / 9))
        let box = theater ? CGSize(width: max(240, room.width - 40), height: max(240, room.height - 150))
            : CGSize(width: min(760, room.width), height: v.kind == .reel ? min(600, max(240, room.height * 0.62)) : 420)
        let w = min(box.width, box.height * a), h = w / a
        return VStack(spacing: 0) {
            VideoFrame(player: v)
                .frame(width: audio ? 2 : w, height: audio ? 2 : h)
                .opacity(audio ? 0 : 1)
                .frame(maxWidth: .infinity, maxHeight: audio ? 0 : nil)
                .background(audio || theater ? Color.clear : Color.black)
            HStack(spacing: 14) {
                if audio { AudioBar(player: v).frame(maxWidth: 440) }
                clipButton
                followToggle(v)
                if !audio { Text(VideoPlayer.clock(v.time)).monospacedDigit().foregroundStyle(.secondary) }
                viewMenu(v)
                Spacer()
                headLink(v)
            }
            .controlSize(.small)
            .padding(.horizontal, theater ? 4 : 16).padding(.vertical, 8)
            .frame(maxWidth: theater ? w : .infinity)
        }
        .padding(theater ? 12 : 0)
        .background { if theater { RoundedRectangle(cornerRadius: 18).fill(Color(red: 0x14 / 255, green: 0x11 / 255, blue: 0x0d / 255)) } }
        .environment(\.colorScheme, theater ? .dark : scheme)
        .padding(theater ? 8 : 0)
    }

    /// View, beside Clip: the layout, Captions, Dim the Room, the speed, the sleep timer and Full Screen
    /// (picture in picture is on the player's own bar, for Daf's own videos).
    private func viewMenu(_ v: VideoPlayer) -> some View {
        Menu {
            Picker("Layout", selection: Binding(get: { vv.mode }, set: { vv.mode = $0 })) {
                Text("Side by Side").tag(VideoView.Mode.side)
                Text("Theater").tag(VideoView.Mode.theater)
                Text("Audio").tag(VideoView.Mode.audio)
            }
            .pickerStyle(.inline)
            Toggle("Captions", isOn: Binding(get: { vv.caps }, set: { vv.caps = $0 }))
            Toggle("Dim the Room", isOn: Binding(get: { vv.dim }, set: { vv.dim = $0 }))
            Picker("Speed", selection: Binding(get: { vv.rate }, set: { vv.rate = $0 })) {
                ForEach(VideoView.rates, id: \.self) { Text(VideoView.rateLabel($0)).tag($0) }
            }
            .pickerStyle(.inline)
            Picker(vv.sleepLeft.map { "Sleep · \($0) min left" } ?? "Sleep", selection: Binding(get: { vv.sleep }, set: { vv.setSleep($0, v) })) {
                ForEach(VideoView.sleeps, id: \.self) { m in Text(m == 0 ? "Off" : "\(m) min").tag(m) }
            }
            .pickerStyle(.inline)
            Divider()
            Button("Full Screen") { v.fullScreen() }
        } label: {
            Label("View", systemImage: "rectangle.bottomthird.inset.filled")
        }
        .fixedSize()
        .help("View (T: Theater)")
    }

    @ViewBuilder private func headLink(_ v: VideoPlayer) -> some View {
        switch v.kind {
        case .youtube: Link("Watch in Materialious", destination: URL(string: "https://tube.tiresia.xyz/watch/" + v.ytID)!).font(.callout)
        case .reel: instagramLink
        case .lecture: if let u = doc?.s("url").flatMap(URL.init(string:)) { Link("Course Page", destination: u).font(.callout) }
        case .episode: EmptyView()
        }
    }

    private var noTranscript: some View {
        VStack(spacing: 12) {
            Text(asked ?? "No transcript yet.").foregroundStyle(.secondary)
            if asked == nil {
                HStack {
                    Button("Get YouTube's Captions") { Task { await transcript(whisper: false) } }
                    Button("Transcribe on the Server (Slow)") { Task { await transcript(whisper: true) } }
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: a reel

    /// A reel Daf has no video of stays its link: Open on Instagram, and nothing else.
    private var reelLink: some View {
        HStack {
            if let u = doc?.s("url").flatMap(URL.init(string:)) {
                Button("Open on Instagram") { NSWorkspace.shared.open(u) }
                    .buttonStyle(.borderedProminent)
            }
            Spacer()
        }
        .controlSize(.small)
        .padding(.horizontal, 16).padding(.vertical, 8)
    }

    @ViewBuilder private var instagramLink: some View {
        if let u = doc?.s("url").flatMap(URL.init(string:)) { Link("Open on Instagram", destination: u).font(.callout) }
    }

    // MARK: an episode

    private func episodeHead(_ v: VideoPlayer) -> some View {
        let chapters = episode?.a("chapters") ?? []
        return VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                if let img = episode?.s("image") {
                    AsyncImage(url: API.shared.url(img)) { p in
                        if let i = p.image { i.resizable().scaledToFill() } else { Color.secondary.opacity(0.15) }
                    }
                    .frame(width: 56, height: 56)
                    .clipShape(RoundedRectangle(cornerRadius: 10))
                }
                AudioBar(player: v)
            }
            HStack(spacing: 10) {
                Button("−15") { v.skip(-15) }.help("Back 15 seconds (←)")
                Button("+30") { v.skip(30) }.help("Ahead 30 seconds (→)")
                Button(VideoPlayer.rateLabel(v.rate)) { v.nextRate() }.help("Speed")
                clipButton
                followToggle(v)
                if !chapters.isEmpty {
                    Menu("Chapters") {
                        ForEach(Array(chapters.enumerated()), id: \.offset) { _, c in
                            Button(VideoPlayer.clock(c.d("t") ?? 0) + "  " + (c.s("title") ?? "")) { v.seek(c.d("t") ?? 0) }
                        }
                    }
                    .fixedSize()
                }
                if (model.notesBlock ?? 0) > 0 { Button("Show Notes") { model.showNotes() } }
                transcriptState
                Spacer()
                if let feed = episode?.s("feed") {
                    Button(episode?.s("podcast") ?? "The Show") { app.showPodcast(feed) }
                        .buttonStyle(.link)
                        .lineLimit(1)
                        .help("The show's episodes")
                }
            }
            .controlSize(.small)
        }
        .padding(.horizontal, 16).padding(.vertical, 10)
        .frame(maxWidth: 820)
        .frame(maxWidth: .infinity)
    }

    /// The transcript: being made, failed (and Try Again), or Transcribe.
    @ViewBuilder private var transcriptState: some View {
        let st = podtr ?? episode?.o("transcript")
        switch st?.s("status") {
        case "done": EmptyView()
        case "queued", "running": Text("Transcribing…").foregroundStyle(.secondary)
        case "failed":
            Text("No transcript: " + (st?.s("error") ?? "")).foregroundStyle(.secondary).lineLimit(1).help(st?.s("error") ?? "")
            Button("Try Again") { Task { await transcribe() } }
        default: Button("Transcribe") { Task { await transcribe() } }
        }
    }

    private func transcribe() async {
        do {
            let r = J(try await API.shared.send("POST", "/api/podcasts/transcribe", ["doc": model.id]))
            let queued: J = J(["status": "queued"])
            if r?.s("status") == "done" { podtr = nil; await model.load() } else { podtr = queued }
        } catch { app.error = error.localizedDescription }
    }

    // MARK: shared

    private var clipButton: some View {
        Button { Task { await model.clip(30) } } label: { Label("Clip 30s", systemImage: "scissors") }
            .help("Highlight the last 30 seconds (C)")
    }

    private func followToggle(_ v: VideoPlayer) -> some View {
        Toggle("Follow Along", isOn: Binding(get: { v.follow }, set: { v.follow = $0 }))
    }

    /// An episode's transcript on its way, looked for every five seconds as the page does.
    private func watch() async {
        while !Task.isCancelled {
            try? await Task.sleep(nanoseconds: 5_000_000_000)
            guard !Task.isCancelled else { return }
            let tr = (podtr ?? episode?.o("transcript"))?.s("status")
            let trComing = episode != nil && (tr == "queued" || tr == "running")
            guard trComing, let st = try? await API.shared.json("/api/docs/\(API.enc(model.id))/transcript") else { continue }
            if let p = st.o("podtr") {
                if st.b("ready") { podtr = nil; await model.load() } else if p.s("status") == "failed" { podtr = p }
            } else if st.b("ready") {
                await model.load()
            }
        }
    }

    /// Ask for the transcript, then look every five seconds until it's there.
    private func transcript(whisper: Bool) async {
        do {
            try await API.shared.send("POST", "/api/docs/\(API.enc(model.id))/transcript", ["whisper": whisper])
            asked = whisper ? "Transcribing on the server. It shows up here when it's done." : "Asking YouTube for its captions…"
            for _ in 0..<120 {
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                if let st = try? await API.shared.json("/api/docs/\(API.enc(model.id))/transcript"), st.b("ready") {
                    await model.load()
                    asked = nil
                    return
                }
            }
        } catch { app.error = error.localizedDescription }
    }
}

import AppKit

// A card is a small non-activating window. Only its bounds intercept clicks.
// Keep the passive drawing canvas used by "show" independent of these panels.
final class StickerView: NSView {
    var titleText = "" { didSet { needsDisplay = true } }
    var subtitle = "" { didSet { if oldValue != subtitle { needsDisplay = true } } }
    var accent: NSColor = .white
    var header = false
    var card: StickerCard?
    var onMove: ((NSPoint, NSPoint, Bool) -> Void)?
    var onSort: ((CGFloat,Bool) -> Bool)?
    var onClick: (() -> Void)?
    private let portrait = NSRect(x:10,y:9,width:60,height:63)
    private var sorting = false
    private var down: NSPoint?
    private var origin = NSPoint.zero
    private var moving = false
    override var isFlipped: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func resetCursorRects() {
        addCursorRect(bounds, cursor: header ? .openHand : .pointingHand)
        if !header { addCursorRect(portrait, cursor:.openHand) }
    }

    func begin(_ point: NSPoint) {
        down = point
        origin = window?.frame.origin ?? .zero
        sorting = !header && portrait.contains(NSPoint(x:point.x-origin.x,y:origin.y+bounds.height-point.y))
        moving = false
    }
    func move(_ point: NSPoint, ended: Bool) {
        guard let start = down else { return }
        let dx = point.x-start.x, dy = point.y-start.y
        if hypot(dx,dy) >= 5 { moving = true }
        if ended { down = nil }
        if moving {
            if sorting && onSort?(point.y,ended) == true { return }
            onMove?(NSPoint(x: origin.x+dx, y: origin.y+dy), point, ended)
        } else if ended {
            onClick?()
        }
    }
    override func mouseDown(with event: NSEvent) { begin(NSEvent.mouseLocation) }
    override func mouseDragged(with event: NSEvent) { move(NSEvent.mouseLocation, ended: false) }
    override func mouseUp(with event: NSEvent) { move(NSEvent.mouseLocation, ended: true) }

    override func draw(_ dirtyRect: NSRect) {
        NSColor.clear.setFill()
        dirtyRect.fill(using: .copy)
        let card = NSBezierPath(roundedRect: bounds.insetBy(dx: 1,dy: 1), xRadius: 15, yRadius: 15)
        NSColor(srgbRed: 0.10, green: 0.15, blue: 0.21, alpha: 0.90).setFill()
        card.fill()
        (self.card?.expanded == true ? accent : NSColor.white.withAlphaComponent(0.27)).setStroke()
        card.stroke()
        let sub = NSColor.white.withAlphaComponent(0.77)
        sub.setFill()
        if header {
            for x in [14,19] {
                for y in [0,5,10] {
                    NSBezierPath(ovalIn: NSRect(x: CGFloat(x), y: bounds.midY-6+CGFloat(y), width: 2.5, height: 2.5)).fill()
                }
            }
        }
        func text(_ s:String, _ x:CGFloat, _ y:CGFloat, _ size:CGFloat, _ color:NSColor) {
            let style = NSMutableParagraphStyle()
            style.lineBreakMode = .byTruncatingMiddle
            let inset: CGFloat = header ? 12 : 36
            (s as NSString).draw(in: NSRect(x:x, y:y, width:bounds.width-x-inset, height:21),
                withAttributes:[.foregroundColor:color, .paragraphStyle:style,
                                .font:NSFont.systemFont(ofSize:size,weight:.semibold)])
        }
        if header {
            text(titleText,34,10,15,.white)
        } else if let model = self.card {
            if subtitle == model.sender {
                model.heading.draw(with:NSRect(x:76, y:11, width:model.headingWidth, height:model.questionY-11),
                                   options:[.usesLineFragmentOrigin,.usesFontLeading])
            } else {
                text(subtitle,76,11,13,sub)
            }
            model.draw(in:bounds,accent:accent)
        }
    }
}

final class StickerStack: NSObject {
    let header: NSPanel
    private(set) var cards: [String:NSPanel] = [:]
    private(set) var detached = Set<String>()
    private var items: [Note]
    private(set) var replies: StickerReplies?
    private var expired = false
    private let agent: String?
    private var visible: NSRect
    private let width: CGFloat
    private var timer: Timer?
    private var placement: FileHandle?
    private var finished = false
    private(set) var readerAvailable: Bool
    private let receiver: String?
    var report: (([String:Any]) -> Void)?
    var end: (() -> Void)?
    var openReader: (String,Note) -> Bool = StickerLink.open
    var revealFile: (URL) -> Void = { NSWorkspace.shared.activateFileViewerSelecting([$0]) }
    private(set) var selected: String?
    private var models = [String:StickerCard]()
    private var transition: StickerTransition?
    var animating: Bool { transition != nil }
    private var reservedHeight: CGFloat = 0
    private var ordered: [Note] { items.filter { cards[$0.id] != nil && !detached.contains($0.id) } }
    private var totalHeight: CGFloat {
        ordered.reduce(header.frame.height) { $0 + (cards[$1.id]?.frame.height ?? 0) + 3 }
    }

    init(items: [Note], agent: String?, screen: NSScreen, provider: String? = nil) throws {
        self.agent = agent
        receiver = agent == nil ? nil : StickerLink.receiver()
        readerAvailable = receiver != nil
        if agent == nil {
            guard items.count == 1, let item = items.first, item.forwardedFrom != nil,
                  item.file == nil, item.eventID == nil, item.eventTime == nil else {
                throw AnnotationError("Peer Mail requires a single remote question without a destination")
            }
        }
        let agent = agent ?? "Peer Mail"
        self.items = items
        visible = screen.visibleFrame.insetBy(dx: 8,dy: 8)
        width = min(402, visible.width)
        guard width >= 330 else { throw AnnotationError("Display too narrow for stickers") }
        header = Overlay.panel(NSRect(x:visible.maxX-width-10,y:visible.maxY-54,width:width,height:42),
                               title:"ORRERY stickers", passive:false)
        super.init()
        if items.contains(where: { $0.forwardedFrom == nil }) {
            replies = StickerReplies(agent)
            replies?.updated = { [weak self] face in
                guard let self else { return }
                for (id,model) in self.models where !model.forwarded {
                    model.reply?.refresh()
                    if let face {
                        model.face.face = face
                        self.cards[id]?.contentView?.needsDisplay = true
                    }
                }
            }
        }
        let bar = attach(header)
        bar.header = true
        bar.toolTip = "Drag the stack or click to gather all its questions."
        bar.onMove = { [weak self] origin, pointer, _ in
            guard let self else { return }
            let area = Self.screenArea(pointer) ?? self.visible
            guard area.width >= self.width && area.height >= self.totalHeight else { return }
            self.visible = area
            self.arrange(at: NSPoint(x:origin.x,y:origin.y+self.header.frame.height))
        }
        bar.onClick = { [weak self] in self?.gather() }
        let assets = StickerIdentity.assets()
        var identities = [String:StickerIdentity]()
        for item in items {
            let peer = item.forwardedFrom
            let maker = peer == nil ? provider : item.forwardedProvider
            let key = (peer ?? agent) + "/" + (maker ?? "")
            let identity = identities[key] ?? StickerIdentity(
                agent:peer.map { String($0.prefix(while: { $0 != "@" })) } ?? agent,
                provider:maker, assets:assets, inferProvider:peer == nil)
            identities[key] = identity
            let model = StickerCard(note:item, width:width, face:identity, agent:agent)
            models[item.id] = model
            let height = model.collapsed
            let panel = Overlay.panel(NSRect(x:0,y:0,width:width,height:height),
                                      title:"Sticker \(item.id)", passive:false)
            cards[item.id] = panel
            let view = attach(panel)
            view.card = model
            view.subtitle = model.sender
            view.accent = (item.color ?? .gold).color
            view.toolTip = model.forwarded ? "Sender and provider reported by " + agent :
                "Drag the portrait to reorder. Drag the body to separate. Click for details and reply."
            view.setAccessibilityLabel(item.text)
            view.onMove = { [weak self] origin, pointer, done in self?.move(item.id,origin,pointer,done) }
            view.onSort = { [weak self] y,done in self?.sort(item.id, at:y, ended:done) ?? false }
            view.onClick = { [weak self] in self?.toggle(item.id) }
            let close = CloseButton(frame:NSRect(x:width-34,y:5,width:30,height:30))
            close.title = "Dismiss \(item.id)"
            close.setAccessibilityLabel(close.title)
            close.isBordered = false
            close.refusesFirstResponder = true
            close.identifier = NSUserInterfaceItemIdentifier(item.id)
            close.target = self
            close.action = #selector(dismiss(_:))
            view.addSubview(close)
            for action in model.actions { view.addSubview(action) }
            if self.agent == nil {
                let button = model.actions[0]
                button.title = "Remote only"
                button.isEnabled = false
                button.toolTip = "Reply to the sender on the originating computer."
                button.setAccessibilityLabel(button.title)
            } else {
                model.actions[0].invoke = { [weak self] in self?.open(item) }
            }
            if let path = item.file {
                model.actions[1].invoke = { [weak self] in self?.reveal(path, item:item) }
            }
        }
        reservedHeight = totalHeight + (models.values.map(\.maximumExtra).max() ?? 0)
        guard totalHeight <= visible.height else {
            throw AnnotationError("Not enough room. Shorten the questions or send fewer stickers.")
        }
        arrange()
    }
    private func attach(_ panel: NSPanel) -> StickerView {
        let view = StickerView(frame:NSRect(origin:.zero,size:panel.frame.size))
        panel.contentView = view
        panel.hasShadow = true
        return view
    }
    private static func screenArea(_ point: NSPoint) -> NSRect? {
        NSScreen.screens.first { $0.frame.contains(point) }?.visibleFrame.insetBy(dx:8,dy:8)
    }
    private func arrange(at point: NSPoint? = nil) {
        let top = point ?? NSPoint(x:header.frame.minX,y:header.frame.maxY)
        let x = max(visible.minX,min(top.x,visible.maxX-width))
        var y = min(visible.maxY,max(top.y,visible.minY+totalHeight))
        let bar = header.contentView as? StickerView
        let name = "Questions   \(cards.count)"
        if bar?.titleText != name { bar?.titleText = name }
        if header.frame.minX != x || header.frame.maxY != y {
            header.setFrameTopLeftPoint(NSPoint(x:x,y:y))
        }
        y -= header.frame.height
        for item in ordered {
            guard let panel = cards[item.id] else { continue }
            y -= 3
            if panel.frame.minX != x || panel.frame.maxY != y {
                panel.setFrameTopLeftPoint(NSPoint(x:x,y:y))
            }
            y -= panel.frame.height
        }
    }
    private func gather() {
        stopTransition()
        let saved = detached
        detached.removeAll()
        if totalHeight > visible.height {
            guard let larger = NSScreen.screens.map({ $0.visibleFrame.insetBy(dx:8,dy:8) })
                .first(where: { $0.width >= width && $0.height >= totalHeight }) else {
                detached = saved
                return
            }
            visible = larger
        }
        arrange()
        if header.isVisible {
            for panel in cards.values { panel.orderFrontRegardless() }
            header.orderFrontRegardless()
        }
        report?(["status":"grouped"])
    }
    private func sort(_ id:String, at y:CGFloat, ended:Bool) -> Bool {
        guard !detached.contains(id), let from = items.firstIndex(where: { $0.id == id }) else { return false }
        stopTransition()
        // Compare actual midpoints, including the height of an expanded draft.
        let rest = ordered.filter { $0.id != id }
        guard !rest.isEmpty else { return false }
        let before = rest.first { y > (cards[$0.id]?.frame.midY ?? 0) }
        let item = items.remove(at:from)
        let index = items.firstIndex { $0.id == before?.id } ?? items.count
        items.insert(item,at:index)
        if index != from { arrange() }
        if ended { report?(["status":"reordered","ids":ordered.map(\.id)]) }
        return true
    }
    private func move(_ id:String, _ origin:NSPoint, _ pointer:NSPoint, _ ended:Bool) {
        guard let panel = cards[id] else { return }
        stopTransition()
        if detached.insert(id).inserted {
            arrange()
            if header.isVisible { panel.orderFrontRegardless() }
        }
        let target = Self.screenArea(pointer) ?? panel.screen?.visibleFrame ?? visible
        let x = max(target.minX,min(origin.x,target.maxX-width))
        let y = max(target.minY,min(origin.y,target.maxY-panel.frame.height))
        panel.setFrameOrigin(NSPoint(x:x,y:y))
        guard ended else { return }
        if header.frame.insetBy(dx:-6,dy:-6).contains(pointer) {
            detached.remove(id)
            if totalHeight > visible.height { detached.insert(id) }
            arrange()
        }
        if header.isVisible { header.orderFrontRegardless() }
        report?(["status":detached.contains(id) ? "detached" : "attached","id":id])
    }
    private func reveal(_ path:String, item:Note) {
        guard selected == item.id, let panel = cards[item.id] else { return }
        let url = URL(fileURLWithPath:path)
        if let info = try? url.resourceValues(forKeys:[.isRegularFileKey,.isSymbolicLinkKey]),
           info.isRegularFile == true, info.isSymbolicLink != true {
            revealFile(url)
            report?(["status":"file_revealed","id":item.id])
        } else {
            (panel.contentView as? StickerView)?.subtitle = "Local file unavailable"
            report?(["status":"file_unavailable","id":item.id])
        }
    }

    private func makeRoom(_ id:String) {
        guard !detached.contains(id), let model = models[id], let panel = cards[id] else { return }
        let height = ordered.reduce(header.frame.height) { $0 + (models[$1.id]?.collapsed ?? 0) + 3 }
        guard height + model.extra > visible.height else { return }
        // Keep every close button reachable, even when a draft gains lines.
        detached.insert(id)
        arrange()
        let x = header.frame.minX > visible.midX ? visible.minX : visible.maxX-width
        panel.setFrameTopLeftPoint(NSPoint(x:x,y:visible.maxY))
        if header.isVisible { panel.orderFrontRegardless() }
    }

    private func toggle(_ id: String) {
        guard let model = models[id], let panel = cards[id] else { return }
        stopTransition()
        let old = selected
        let next = old == id ? nil : id
        selected = next
        if next != nil, !model.forwarded, model.reply == nil, let replies, let view = panel.contentView {
            let frame = NSRect(x:18,y:model.replyY,width:width-36,height:StickerReply.minimum)
            let editor = StickerReply(frame:frame,channel:replies,question:model.question.string)
            editor.changed = { [weak self] in self?.checkExpiry() }
            editor.resized = { [weak self] in
                guard let self, self.selected == id else { return }
                self.stopTransition()
                self.makeRoom(id)
                self.apply([id],progress:1,opacity:1)
            }
            model.reply = editor
            view.addSubview(editor)
        }
        if next != nil { makeRoom(id) }
        if next != nil, agent != nil { model.actions[0].setReaderAvailable(readerAvailable, relay:model.forwarded) }
        let changed = [old,next].compactMap { $0 }
        for key in changed {
            guard let card = models[key] else { continue }
            card.expanded = next == key
            card.reply?.isHidden = true
            if !card.expanded { cards[key]?.makeFirstResponder(nil) }
            (cards[key]?.contentView as? StickerView)?.subtitle = card.sender
            for action in card.actions { action.isHidden = true }
        }
        report?(["status":next == nil ? "collapsed" : "expanded","id":id])
        guard header.isVisible, !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion else {
            apply(changed, progress:1, opacity:1)
            return
        }
        var height = CardSpring(stiffness:240,damping:21)
        var fade = CardSpring(stiffness:260,damping:28)
        let duration = 0.58
        let motion = StickerTransition(duration:duration, animationCurve:.linear)
        motion.animationBlockingMode = .nonblocking
        motion.frameRate = 30
        var last: CGFloat = 0
        motion.update = { [weak self] progress in
            guard let self else { return }
            if progress >= 1 {
                self.transition = nil
                self.apply(changed,progress:1,opacity:1)
                return
            }
            let now = progress * CGFloat(duration)
            let dt = now-last
            guard dt > 0 else { return }
            last = now
            height.step(toward:1,dt:dt)
            if now >= 0.16 { fade.step(toward:1,dt:dt) }
            self.apply(changed,progress:height.x,opacity:fade.x)
        }
        transition = motion
        motion.start()
    }

    func stopTransition(settle: Bool = true) {
        guard let transition else { return }
        if settle { transition.update?(1) }
        transition.update = nil
        transition.stop()
        self.transition = nil
    }

    private func apply(_ keys:[String], progress:CGFloat, opacity:CGFloat) {
        for key in keys {
            guard let panel = cards[key], let card = models[key] else { continue }
            let p = card.expanded ? progress : 1-progress
            let h = card.collapsed + round(card.extra*max(0,p))
            var frame = panel.frame
            let top = frame.maxY
            frame.size.height = h
            frame.origin.y = top-h
            if detached.contains(key), let screen = panel.screen {
                frame.origin.y = max(frame.origin.y,screen.visibleFrame.minY+8)
            }
            if panel.frame != frame { panel.setFrame(frame, display:false) }
            card.reveal = card.expanded ? min(1,max(0,opacity)) : 0
            card.reply?.isHidden = card.reveal == 0
            card.reply?.alphaValue = card.reveal
            for button in card.actions {
                button.isHidden = card.reveal == 0
                button.alphaValue = card.reveal
            }
            panel.contentView?.needsDisplay = true
        }
        arrange()
    }

    private func open(_ item:Note) {
        guard let agent, selected == item.id, let card = models[item.id] else { return }
        readerAvailable = openReader(agent,item)
        card.actions[0].setReaderAvailable(readerAvailable, relay:card.forwarded)
        report?(["status":readerAvailable ? "reader_requested" : "reader_unavailable","id":item.id])
    }
    @objc private func dismiss(_ sender:NSButton) {
        guard let id = sender.identifier?.rawValue, let panel = cards.removeValue(forKey:id) else { return }
        panel.orderOut(nil)
        if selected == id { selected = nil }
        models.removeValue(forKey:id)
        stopTransition()
        detached.remove(id)
        report?(["status":"dismissed","id":id])
        if cards.isEmpty { finish("dismissed") } else { arrange(); checkExpiry() }
    }
    // Each helper owns one batch. Claim the initial vertical span so that
    // simultaneous agents do not cover each other's questions. The empty
    // per-display file stores no content. The OS releases locks on exit.
    private func placeBatch() throws {
        let name = "orrery-stickers-\(Int(visible.minX))-\(Int(visible.minY)).lock"
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(name)
        let fd = Darwin.open(url.path, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0o600)
        guard fd >= 0 else { throw AnnotationError("Cannot reserve sticker space") }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        let margin = min(10, visible.width-width)
        let space = min(reservedHeight, visible.height)
        let top = visible.maxY - min(12, visible.height-space)
        let rows = Int(top-visible.minY)
        let stride = width + 10
        var x = visible.maxX-width-margin, column = 0
        while x >= visible.minX {
            let base = column * (Int(visible.height) + 16)
            var offset = 0
            while offset + Int(ceil(space)) <= rows {
                var lock = flock()
                lock.l_type = Int16(F_WRLCK)
                lock.l_whence = Int16(SEEK_SET)
                lock.l_start = off_t(base + offset)
                lock.l_len = off_t(ceil(space)) + 10
                if fcntl(fd, F_SETLK, &lock) == 0 {
                    placement = handle
                    arrange(at: NSPoint(x: x, y: top-CGFloat(offset)))
                    return
                }
                // Skip the occupied range. A racing unlock can clear it
                // between the two calls, in which case advance one step.
                guard errno == EACCES || errno == EAGAIN,
                      fcntl(fd, F_GETLK, &lock) == 0 else {
                    throw AnnotationError("Cannot check available sticker space")
                }
                offset = max(offset + 1, Int(lock.l_start + lock.l_len) - base)
            }
            column += 1
            x -= stride
        }
        throw AnnotationError("No room for another stack on this display")
    }

    func show(seconds:Int) throws {
        try placeBatch()
        for panel in cards.values { panel.orderFrontRegardless() }
        header.orderFrontRegardless()
        guard header.isVisible && cards.values.allSatisfy({$0.isVisible}) else {
            throw AnnotationError("Cannot display stickers")
        }
        replies?.bind(receiver)
        timer = Timer.scheduledTimer(withTimeInterval:TimeInterval(seconds),repeats:false) { [weak self] _ in
            self?.expired = true
            self?.checkExpiry()
        }
        NotificationCenter.default.addObserver(self,selector:#selector(changed),name:NSApplication.didChangeScreenParametersNotification,object:nil)
        NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(changed),name:NSWorkspace.activeSpaceDidChangeNotification,object:nil)
    }
    private func checkExpiry() {
        guard expired, !models.values.contains(where: { $0.reply?.hasDraft == true }) else { return }
        finish("expired")
    }
    @objc private func changed(_ note:Notification) { finish("layout_changed") }
    func finish(_ reason:String) {
        guard !finished else { return }
        finished = true
        stopTransition(settle:false)
        timer?.invalidate()
        placement = nil
        NotificationCenter.default.removeObserver(self)
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        for panel in cards.values { panel.orderOut(nil) }
        header.orderOut(nil)
        report?(["status":"closed","reason":reason])
        end?()
    }
}

// Send only a Reader destination to the running Mac app. Never open a browser,
// evaluate agent text as a URL, or pass the contents of a question to the OS.
enum StickerLink {
    static func receiver() -> String? {
        let apps = NSRunningApplication.runningApplications(withBundleIdentifier:"com.orrery.app")
            .filter { $0.executableURL?.lastPathComponent == "orrery" }
        guard apps.count == 1, let app = apps.first else { return nil }
        let path = NSHomeDirectory()+"/Library/Caches/com.orrery.app/stickers/\(app.processIdentifier).sock"
        guard let attributes = try? FileManager.default.attributesOfItem(atPath: path),
              attributes[.type] as? FileAttributeType == .typeSocket else { return nil }
        return path
    }

    static func open(_ agent:String, _ note:Note) -> Bool {
        guard let path = receiver() else { return false }
        return send(agent, note, to: path)
    }

    static func send(_ agent: String, _ note: Note, to path: String) -> Bool {
        var payload = ["session":agent]
        payload["eventID"] = note.eventID
        payload["eventTime"] = note.eventTime
        guard let data = try? JSONSerialization.data(withJSONObject:payload) else { return false }
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        let raw = Array(path.utf8) + [0]
        guard raw.count <= MemoryLayout.size(ofValue:address.sun_path) else { return false }
        withUnsafeMutableBytes(of:&address.sun_path) { $0.copyBytes(from:raw) }
        let fd = socket(AF_UNIX,SOCK_DGRAM,0)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        return withUnsafePointer(to:&address) { pointer in
            pointer.withMemoryRebound(to:sockaddr.self,capacity:1) { target in
                data.withUnsafeBytes {
                    sendto(fd,$0.baseAddress,data.count,MSG_DONTWAIT,target,socklen_t(MemoryLayout<sockaddr_un>.size)) == data.count
                }
            }
        }
    }
}

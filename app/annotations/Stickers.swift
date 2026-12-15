import AppKit

// A card is a small non-activating window. Only its bounds intercept clicks.
// Keep the passive drawing canvas used by "show" independent of these panels.
final class StickerView: NSView {
    var titleText = "" { didSet { needsDisplay = true } }
    var subtitle = "" { didSet { needsDisplay = true } }
    var accent: NSColor = .white
    var header = false
    var onMove: ((NSPoint, NSPoint, Bool) -> Void)?
    var onClick: (() -> Void)?
    private var down: NSPoint?
    private var origin = NSPoint.zero
    private var moving = false
    override var isFlipped: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func resetCursorRects() {
        addCursorRect(bounds, cursor: header ? .openHand : .pointingHand)
    }

    func begin(_ point: NSPoint) {
        down = point
        origin = window?.frame.origin ?? .zero
        moving = false
    }
    func move(_ point: NSPoint, ended: Bool) {
        guard let start = down else { return }
        let dx = point.x-start.x, dy = point.y-start.y
        if hypot(dx,dy) >= 5 { moving = true }
        if ended { down = nil }
        if moving {
            onMove?(NSPoint(x: origin.x+dx, y: origin.y+dy), point, ended)
        } else if ended {
            onClick?()
        }
    }
    override func mouseDown(with event: NSEvent) { begin(NSEvent.mouseLocation) }
    override func mouseDragged(with event: NSEvent) { move(NSEvent.mouseLocation, ended: false) }
    override func mouseUp(with event: NSEvent) { move(NSEvent.mouseLocation, ended: true) }

    static func body(_ text: String) -> NSAttributedString {
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineBreakMode = .byCharWrapping
        return NSAttributedString(string: text, attributes: [
            .font: NSFont.systemFont(ofSize: 16, weight: .medium),
            .foregroundColor: NSColor.white, .paragraphStyle: paragraph
        ])
    }
    static func height(_ text: String, width: CGFloat) -> CGFloat {
        let box = body(text).boundingRect(with: NSSize(width: width-68,height: 2000),
            options: [.usesLineFragmentOrigin, .usesFontLeading])
        return max(62,ceil(box.height)+42)
    }
    override func draw(_ dirtyRect: NSRect) {
        NSColor.clear.setFill()
        dirtyRect.fill(using: .copy)
        let card = NSBezierPath(roundedRect: bounds.insetBy(dx: 1,dy: 1), xRadius: 15, yRadius: 15)
        NSColor(srgbRed: 0.10, green: 0.15, blue: 0.21, alpha: 0.985).setFill()
        card.fill()
        NSColor.white.withAlphaComponent(0.5).setStroke()
        card.stroke()
        let sub = NSColor.white.withAlphaComponent(0.77)
        sub.setFill()
        for x in [14,19] {
            for y in [0,5,10] {
                NSBezierPath(ovalIn: NSRect(x: CGFloat(x), y: bounds.midY-6+CGFloat(y), width: 2.5, height: 2.5)).fill()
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
            text(subtitle,bounds.width-113,12,12,sub)
        } else {
            accent.setFill()
            NSBezierPath(ovalIn: NSRect(x:34,y:15,width:8,height:8)).fill()
            text(subtitle,49,10,12,sub)
            Self.body(titleText).draw(with:NSRect(x:33,y:28,width:bounds.width-68,height:bounds.height-31),
                options:[.usesLineFragmentOrigin,.usesFontLeading])
        }
    }
}

final class StickerStack: NSObject {
    let header: NSPanel
    private(set) var cards: [String:NSPanel] = [:]
    private(set) var detached = Set<String>()
    private let items: [Note]
    private let agent: String
    private var visible: NSRect
    private let width: CGFloat
    private var timer: Timer?
    private var placement: FileHandle?
    private var finished = false
    private(set) var readerAvailable = StickerLink.receiver() != nil
    var report: (([String:Any]) -> Void)?
    var end: (() -> Void)?
    var openReader: (String,Note) -> Bool = StickerLink.open
    private var ordered: [Note] { items.filter { cards[$0.id] != nil && !detached.contains($0.id) } }
    private var totalHeight: CGFloat {
        ordered.reduce(header.frame.height) { $0 + (cards[$1.id]?.frame.height ?? 0) + 3 }
    }

    init(items: [Note], agent: String, screen: NSScreen) throws {
        self.agent = agent
        self.items = items
        visible = screen.visibleFrame.insetBy(dx: 8,dy: 8)
        width = min(402, visible.width)
        guard width >= 330 else { throw AnnotationError("Display too narrow for stickers") }
        header = Overlay.panel(NSRect(x:visible.maxX-width-10,y:visible.maxY-54,width:width,height:42),
                               title:"ORRERY stickers", passive:false)
        super.init()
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
        for item in items {
            let height = StickerView.height(item.text, width:width)
            let panel = Overlay.panel(NSRect(x:0,y:0,width:width,height:height),
                                      title:"Sticker \(item.id)", passive:false)
            cards[item.id] = panel
            let view = attach(panel)
            view.titleText = item.text
            view.subtitle = source(item)
            view.accent = (item.color ?? .gold).color
            view.toolTip = "Click to open Reader. Drag out to separate or drop on the header to return."
            view.setAccessibilityLabel(item.text)
            view.onMove = { [weak self] origin, pointer, done in self?.move(item.id,origin,pointer,done) }
            view.onClick = { [weak self] in self?.open(item) }
            let close = CloseButton(frame:NSRect(x:width-34,y:(height-30)/2,width:30,height:30))
            close.title = "Dismiss \(item.id)"
            close.setAccessibilityLabel(close.title)
            close.isBordered = false
            close.refusesFirstResponder = true
            close.identifier = NSUserInterfaceItemIdentifier(item.id)
            close.target = self
            close.action = #selector(dismiss(_:))
            view.addSubview(close)
        }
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
    private func source(_ item: Note) -> String {
        let target = item.eventID == nil ? "   ↗ Reader" : "   ↗ Message"
        return "ORRERY  ·  " + agent + (readerAvailable ? target : "   ·   Reader offline")
    }
    private static func screenArea(_ point: NSPoint) -> NSRect? {
        NSScreen.screens.first { $0.frame.contains(point) }?.visibleFrame.insetBy(dx:8,dy:8)
    }
    private func arrange(at point: NSPoint? = nil) {
        let top = point ?? NSPoint(x:header.frame.minX,y:header.frame.maxY)
        let x = max(visible.minX,min(top.x,visible.maxX-width))
        var y = min(visible.maxY,max(top.y,visible.minY+totalHeight))
        let bar = header.contentView as? StickerView
        bar?.titleText = "Questions   \(cards.count)"
        bar?.subtitle = detached.isEmpty ? "Drag to move all" : "Click to regroup"
        header.setFrameTopLeftPoint(NSPoint(x:x,y:y))
        y -= header.frame.height
        for item in ordered {
            guard let panel = cards[item.id] else { continue }
            y -= 3
            panel.setFrameTopLeftPoint(NSPoint(x:x,y:y))
            y -= panel.frame.height
        }
    }
    private func gather() {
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
    private func move(_ id:String, _ origin:NSPoint, _ pointer:NSPoint, _ ended:Bool) {
        guard let panel = cards[id] else { return }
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
    private func open(_ item:Note) {
        guard let panel = cards[item.id] else { return }
        let ok = openReader(agent,item)
        if ok != readerAvailable {
            readerAvailable = ok
            for note in items {
                (cards[note.id]?.contentView as? StickerView)?.subtitle = source(note)
            }
        }
        if !ok, let view = panel.contentView as? StickerView {
            view.subtitle = "Open a compatible ORRERY app to use Reader."
            DispatchQueue.main.asyncAfter(deadline:.now()+3) { [weak self,weak view] in
                view?.subtitle = self?.source(item) ?? ""
            }
        }
        report?(["status":ok ? "reader_requested" : "reader_unavailable","id":item.id])
    }
    @objc private func dismiss(_ sender:NSButton) {
        guard let id = sender.identifier?.rawValue, let panel = cards.removeValue(forKey:id) else { return }
        panel.orderOut(nil)
        detached.remove(id)
        report?(["status":"dismissed","id":id])
        if cards.isEmpty { finish("dismissed") } else { arrange() }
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
        let top = visible.maxY - min(12, visible.height-totalHeight)
        let rows = Int(top-visible.minY)
        let stride = width + 10
        var x = visible.maxX-width-margin, column = 0
        while x >= visible.minX {
            let base = column * (Int(visible.height) + 16)
            var offset = 0
            while offset + Int(ceil(totalHeight)) <= rows {
                var lock = flock()
                lock.l_type = Int16(F_WRLCK)
                lock.l_whence = Int16(SEEK_SET)
                lock.l_start = off_t(base + offset)
                lock.l_len = off_t(ceil(totalHeight)) + 10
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
        timer = Timer.scheduledTimer(withTimeInterval:TimeInterval(seconds),repeats:false) { [weak self] _ in
            self?.finish("expired")
        }
        NotificationCenter.default.addObserver(self,selector:#selector(changed),name:NSApplication.didChangeScreenParametersNotification,object:nil)
        NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(changed),name:NSWorkspace.activeSpaceDidChangeNotification,object:nil)
    }
    @objc private func changed(_ note:Notification) { finish("layout_changed") }
    func finish(_ reason:String) {
        guard !finished else { return }
        finished = true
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

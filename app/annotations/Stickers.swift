import AppKit

// A card is a small non-activating window. Only its bounds intercept clicks.
// Keep the passive drawing canvas used by "show" independent of these panels.
final class StickerView: NSView {
    var titleText = "" { didSet { needsDisplay = true } }
    var subtitle = "" { didSet { if oldValue != subtitle { needsDisplay = true } } }
    var accent: NSColor = .white
    var header = false
    var compact = false
    var urgent = false
    var card: StickerCard?
    var onMove: ((NSPoint, NSPoint, Bool) -> Void)?
    var onClick: (() -> Void)?
    private var down: NSPoint?
    private var origin = NSPoint.zero
    private var moving = false
    override var isFlipped: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func resetCursorRects() {
        addCursorRect(bounds, cursor: header && !compact ? .openHand : .pointingHand)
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
        if header && !compact {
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
            let shown = header && compact ? s : StickerMask.shared.text(s)
            (shown as NSString).draw(in: NSRect(x:x, y:y, width:bounds.width-x-inset, height:21),
                withAttributes:[.foregroundColor:color, .paragraphStyle:style,
                                .font:NSFont.systemFont(ofSize:size,weight:.semibold)])
        }
        if header {
            text(titleText,compact ? 42 : 34,10,15,.white)
            if urgent {
                Ink.coral.color.setFill()
                NSBezierPath(ovalIn:NSRect(x:compact ? 69 : 137,y:17,width:8,height:8)).fill()
            }
        } else if let model = self.card {
            if subtitle == model.sender {
                StickerMask.shared.styled(model.heading).draw(with:NSRect(x:76, y:11, width:model.headingWidth, height:model.questionY-11),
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
    let fold = StickerAction("Fold all questions")
    private var unfolded: NSRect?
    private(set) var cards: [String:NSPanel] = [:]
    private(set) var detached = Set<String>()
    // Only detached stacks have links. Pulling a lower card peels it off
    // with its followers. A batch contains at most eight cards.
    private var below = [String:String]()
    private var lifted: String?
    private var items: [Note]
    private(set) var replies: StickerReplies?
    private let agent: String?
    private var visible: NSRect
    private let width: CGFloat
    private var placement: FileHandle?
    private var edgeSlot: FileHandle?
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
        bar.addSubview(fold)
        fold.invoke = { [weak self] in self?.toggleFold() }
        bar.onMove = { [weak self] origin, pointer, _ in
            guard let self, self.unfolded == nil else { return }
            let area = Self.screenArea(pointer) ?? self.visible
            guard area.width >= self.width && area.height >= self.totalHeight else { return }
            _ = self.moveReservation(to:area)
            self.arrange(at: NSPoint(x:origin.x,y:origin.y+self.header.frame.height))
        }
        bar.onClick = { [weak self] in
            guard let self else { return }
            if self.unfolded != nil { self.toggleFold() } else { self.gather() }
        }
        StickerMask.shared.observe(StickerIdentity.preferencesURL)
        let assets = StickerIdentity.assets(photo:StickerMask.shared.photo)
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
            view.onMove = { [weak self] origin, pointer, done in self?.move(item.id,origin,pointer,done) }
            view.onClick = { [weak self] in self?.toggle(item.id) }
            let close = CloseButton(frame:NSRect(x:width-34,y:5,width:30,height:30))
            close.title = "Dismiss question"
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
                button.hint = "Reply to the sender on the originating computer."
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
        configureHeader()
        arrange()
        NotificationCenter.default.addObserver(self,selector:#selector(redrawLabels),name:StickerMask.changed,object:nil)
        NotificationCenter.default.addObserver(self,selector:#selector(changed),name:NSApplication.didChangeScreenParametersNotification,object:nil)
        for name in [NSWorkspace.didWakeNotification, NSWorkspace.screensDidWakeNotification] {
            NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(changed),name:name,object:nil)
        }
        redrawLabels()
    }
    @objc private func redrawLabels() {
        let mask = StickerMask.shared
        // Only replace bundled portraits. Keep reply-supplied custom faces.
        var images = [String:NSImage]()
        var variants: [URL]?
        for model in models.values where model.face.photo != mask.photo {
            guard let file = model.face.bundledFile else { continue }
            if images[file] == nil {
                if variants == nil { variants = StickerIdentity.assets(photo:mask.photo).portraits }
                let source = variants?.first { $0.lastPathComponent == file }
                images[file] = source.flatMap(NSImage.init(contentsOf:))
            }
            if let image = images[file] { model.face.switchPortrait(image,photo:mask.photo) }
        }
        configureHeader()
        header.contentView?.needsDisplay = true
        for item in items {
            guard let panel = cards[item.id], let view = panel.contentView as? StickerView,
                  let model = models[item.id] else { continue }
            panel.title = mask.text("Sticker " + item.id)
            view.setAccessibilityLabel(mask.text(item.text))
            view.toolTip = mask.text(model.forwarded ? "Sender and provider reported by " + (agent ?? "Peer Mail") :
                "Drag up or down to reorder, sideways to separate. Drop near a card to snap.")
            view.needsDisplay = true
            for action in model.actions {
                action.refreshHint()
                action.setAccessibilityLabel(mask.text(action.title))
                action.needsDisplay = true
            }
            model.labels.forEach { $0.refresh() }
            model.reply?.redrawLabels()
            if panel.isVisible { panel.displayIfNeeded() }
        }
        if mask.blocked && unfolded == nil && header.isVisible { toggleFold() }
    }
    private func attach(_ panel: NSPanel) -> StickerView {
        let view = StickerView(frame:NSRect(origin:.zero,size:panel.frame.size))
        panel.contentView = view
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        panel.hasShadow = true
        return view
    }
    private static func screenArea(_ point: NSPoint) -> NSRect? {
        NSScreen.screens.first { $0.frame.contains(point) }?.visibleFrame.insetBy(dx:8,dy:8)
    }
    private func configureHeader() {
        guard let bar = header.contentView as? StickerView else { return }
        let compact = unfolded != nil
        let help = compact ? "Show all questions" : "Fold all questions"
        bar.compact = compact
        bar.urgent = items.contains { $0.color == .coral && cards[$0.id] != nil }
        bar.titleText = compact ? String(cards.count) : "Questions   \(cards.count)"
        bar.toolTip = StickerMask.shared.text(compact ? help : "Drag the stack or click to gather all its questions.")
        bar.setAccessibilityLabel("\(cards.count) questions" + (bar.urgent ? ", urgent" : ""))
        fold.frame = NSRect(x:compact ? 7 : width-40,y:5,width:32,height:32)
        fold.title = help
        fold.setAccessibilityLabel(help)
        fold.symbol(compact ? "square.stack" : "chevron.up.2",help:help)
        fold.needsDisplay = true
    }

    // Separate, nonblocking slots on the current display. Closing this
    // descriptor must not release the original full stack's reservation.
    private func foldedFrame() -> NSRect? {
        let left = header.frame.midX < visible.midX
        var frame = NSRect(x:left ? visible.minX : visible.maxX-92,y:header.frame.minY,width:92,height:42)
        guard placement != nil else { return frame }
        guard let handle = try? displayLock(suffix:"-fold") else { return nil }
        let rows = max(1,Int(visible.height/46))
        let preferred = min(rows-1,max(0,Int((visible.maxY-header.frame.maxY)/46)))
        var lock = flock()
        lock.l_type = Int16(F_WRLCK)
        lock.l_whence = Int16(SEEK_SET)
        lock.l_len = 1
        // Fill both edges first, then work inwards in pairs of columns.
        let columns = max(1,Int((visible.width+4)/96))
        for column in 0..<columns {
            // An unpaired center column has one lock regardless of approach.
            let center = column == columns-1 && !columns.isMultiple(of:2)
            let side = center || (column.isMultiple(of:2) ? left : !left)
            let inset = CGFloat(column/2)*96
            for offset in 0..<rows {
                let row = (preferred+offset)%rows
                lock.l_start = off_t(((column/2)*rows+row)*2 + (side ? 0 : 1))
                if fcntl(handle.fileDescriptor,F_SETLK,&lock) == 0 {
                    edgeSlot = handle
                    frame.origin = NSPoint(x:side ? visible.minX+inset : visible.maxX-frame.width-inset,
                                           y:visible.maxY-frame.height-CGFloat(row*46))
                    return frame
                }
                if errno != EACCES && errno != EAGAIN { return nil }
            }
        }
        edgeSlot = handle
        let point = Self.cascade(in:visible,size:frame.size,index:overflowIndex(handle))
        return NSRect(x:point.x,y:point.y-frame.height,width:frame.width,height:frame.height)
    }
    private func toggleFold() {
        if unfolded != nil && StickerMask.shared.blocked { return }
        guard !finished, !cards.values.contains(where:{ $0.attachedSheet != nil }) else { return }
        stopTransition()
        // Reuse the header. Hiding panels keeps positions and drafts.
        if let frame = unfolded {
            unfolded = nil
            header.setFrame(frame,display:false)
            edgeSlot = nil
            configureHeader()
            arrange()
            if header.isVisible {
                for panel in cards.values { panel.orderFrontRegardless() }
                header.orderFrontRegardless()
            }
        } else {
            guard let slot = foldedFrame() else {
                fold.hint = "No room to fold on this display"
                return
            }
            unfolded = header.frame
            for panel in cards.values { panel.orderOut(nil) }
            header.setFrame(slot,display:false)
            configureHeader()
        }
        report?(["status":unfolded == nil ? "unfolded" : "folded"])
    }

    private func arrange(at point: NSPoint? = nil) {
        guard unfolded == nil else { return }
        let top = point ?? NSPoint(x:header.frame.minX,y:header.frame.maxY)
        let x = max(visible.minX,min(top.x,visible.maxX-width))
        var y = min(visible.maxY,max(top.y,visible.minY+totalHeight))
        if header.frame.minX != x || header.frame.maxY != y {
            header.setFrameTopLeftPoint(NSPoint(x:x,y:y))
        }
        y -= header.frame.height
        for item in ordered {
            guard let panel = cards[item.id] else { continue }
            y -= 3
            if item.id != lifted && (panel.frame.minX != x || panel.frame.maxY != y) {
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
            _ = moveReservation(to:larger)
        }
        below.removeAll()
        arrange()
        if header.isVisible {
            for panel in cards.values { panel.orderFrontRegardless() }
            header.orderFrontRegardless()
        }
        report?(["status":"grouped"])
    }
    private func chain(_ head:String) -> [String] {
        var ids = [head]
        while let next = below[ids.last!] { ids.append(next) }
        return ids
    }
    private func height(_ ids:[String]) -> CGFloat {
        ids.reduce(CGFloat(-3)) { $0 + 3 + (cards[$1]?.frame.height ?? 0) }
    }
    private func place(_ ids:[String], x:CGFloat, top:CGFloat) {
        var y = top
        for id in ids {
            guard let panel = cards[id] else { continue }
            if panel.frame.minX != x || panel.frame.maxY != y {
                panel.setFrameTopLeftPoint(NSPoint(x:x,y:y))
            }
            y -= panel.frame.height + 3
        }
    }
    // Compare the dragged top edge to fixed slots, excluding its own gap.
    // Crossing a neighbor halfway opens the new gap without swapping back.
    private func insert(_ ids:[String], top:CGFloat) {
        var y = header.frame.minY - 3
        let before = ordered.first { item in
            if ids.contains(item.id) { return false }
            let span = (cards[item.id]?.frame.height ?? 0) + 3
            defer { y -= span }
            return top > y-span/2
        }
        let moving = ids.compactMap { id in items.first { $0.id == id } }
        var next = items.filter { !ids.contains($0.id) }
        next.insert(contentsOf:moving,at:next.firstIndex { $0.id == before?.id } ?? next.endIndex)
        if !items.elementsEqual(next,by:{ $0.id == $1.id }) { items = next; arrange() }
    }
    private func move(_ id:String, _ origin:NSPoint, _ pointer:NSPoint, _ ended:Bool) {
        guard let panel = cards[id] else { return }
        if lifted == nil {
            stopTransition()
            lifted = id
            if let above = below.first(where:{ $0.value == id })?.key { below[above] = nil }
            if header.isVisible { panel.orderFrontRegardless() }
        }
        if ended { lifted = nil }
        let top = origin.y + panel.frame.height
        let dx = abs(origin.x-header.frame.minX)
        if !detached.contains(id), dx < 68 {
            insert([id],top:top)
            if ended {
                arrange()
                report?(["status":"reordered","ids":ordered.map(\.id)])
            } else {
                let y = min(visible.maxY,max(top,visible.minY+panel.frame.height))
                panel.setFrameTopLeftPoint(NSPoint(x:header.frame.minX,y:y))
            }
            return
        }
        if detached.insert(id).inserted { arrange() }
        let ids = chain(id), h = height(ids)
        let target = Self.screenArea(pointer) ?? panel.screen?.visibleFrame ?? visible
        let x = max(target.minX,min(origin.x,target.maxX-width))
        let y = min(target.maxY,max(top,target.minY+h))
        let onBar = header.frame.insetBy(dx:-6,dy:-6).contains(pointer)
        let nearStack = abs(x-header.frame.minX) <= 40 && y >= header.frame.maxY-totalHeight-28 && y <= header.frame.minY+28
        if (onBar || nearStack) && totalHeight+h+3 <= visible.height {
            if ended {
                ids.forEach { below[$0] = nil; detached.remove($0) }
                if !onBar || ids.count > 1 { insert(ids,top:y) }
                arrange()
                report?(["status":"attached","id":id])
            } else { place(ids,x:header.frame.minX,top:y) }
            return
        }
        // Check the two free edges of each other detached stack, on drag only.
        var best:CGFloat = 25
        var snap:(x:CGFloat,top:CGFloat,above:String,under:String)?
        for head in detached where head != id && !below.values.contains(head) {
            guard let other = cards[head]?.frame, abs(other.minX-x) <= 40 else { continue }
            let tail = chain(head)
            let lower = other.maxY - height(tail) - 3, upper = other.maxY + h + 3
            if abs(lower-y) < best && lower-h >= target.minY {
                best = abs(lower-y); snap = (other.minX,lower,tail.last!,id)
            }
            if abs(upper-y) < best && upper <= target.maxY {
                best = abs(upper-y); snap = (other.minX,upper,ids.last!,head)
            }
        }
        place(ids,x:snap?.x ?? x,top:snap?.top ?? y)
        if ended {
            if let snap { below[snap.above] = snap.under }
            report?(["status":snap == nil ? "detached" : "snapped","id":id])
        }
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
        if header.isVisible && unfolded == nil { panel.orderFrontRegardless() }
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
            editor.accepted = { [weak self] in self?.removeCard(id) }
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
            if let view = cards[key]?.contentView as? StickerView {
                view.subtitle = card.sender
                card.updateSelection(in:view)
            }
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
            for label in card.labels.dropFirst() { label.alphaValue = card.reveal }
            if card.detail != nil, let detail = card.labels.dropFirst().first {
                detail.setFrameOrigin(NSPoint(x:18,y:card.collapsed+10+(1-card.reveal)*10))
            }
            card.reply?.isHidden = card.reveal == 0
            card.reply?.alphaValue = card.reveal
            for button in card.actions {
                button.isHidden = card.reveal == 0
                button.alphaValue = card.reveal
            }
            panel.contentView?.needsDisplay = true
        }
        if !below.isEmpty {
            for head in detached where !below.values.contains(head) && below[head] != nil {
                let ids = chain(head)
                guard keys.contains(where:ids.contains), let root = cards[head] else { continue }
                let area = root.screen?.visibleFrame.insetBy(dx:8,dy:8) ?? visible
                let h = height(ids)
                if h > area.height { ids.forEach { below[$0] = nil }; continue }
                place(ids,x:root.frame.minX,top:max(root.frame.maxY,area.minY+h))
            }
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
        if let id = sender.identifier?.rawValue { removeCard(id) }
    }
    private func removeCard(_ id:String) {
        guard let panel = cards.removeValue(forKey:id) else { return }
        panel.orderOut(nil)
        if lifted == id { lifted = nil }
        if selected == id { selected = nil }
        models.removeValue(forKey:id)
        stopTransition()
        let next = below.removeValue(forKey:id)
        if let above = below.first(where:{ $0.value == id })?.key, let parent = cards[above] {
            below[above] = next
            if let next { place(chain(next),x:parent.frame.minX,top:parent.frame.minY-3) }
        }
        detached.remove(id)
        report?(["status":"dismissed","id":id])
        if cards.isEmpty { finish("dismissed") } else { configureHeader(); arrange() }
    }
    // Each helper owns one batch. Claim the initial vertical span so that
    // simultaneous agents do not cover each other's questions. The empty
    // per-display file stores no content. The OS releases locks on exit.
    private func displayLock(suffix:String) throws -> FileHandle {
        let name = "orrery-stickers-\(Int(visible.minX))-\(Int(visible.minY))\(suffix).lock"
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(name)
        let fd = Darwin.open(url.path, O_RDWR | O_CREAT | O_CLOEXEC | O_NOFOLLOW, 0o600)
        guard fd >= 0 else { throw AnnotationError("Cannot reserve sticker space") }
        return FileHandle(fileDescriptor:fd,closeOnDealloc:true)
    }
    // Use a separate byte range for overflow. Never reject a batch for lack of space.
    private func overflowIndex(_ handle:FileHandle) -> Int {
        var lock = flock()
        lock.l_type = Int16(F_WRLCK)
        lock.l_whence = Int16(SEEK_SET)
        lock.l_len = 1
        for index in 0..<256 {
            lock.l_start = off_t(1_000_000_000 + index)
            if fcntl(handle.fileDescriptor,F_SETLK,&lock) == 0 { return index }
            if errno != EACCES && errno != EAGAIN { break }
        }
        return Int(getpid())
    }

    static func cascade(in area:NSRect, size:NSSize, index:Int) -> NSPoint {
        let dx = max(0,area.width-size.width), dy = max(0,area.height-size.height)
        let step = CGFloat(1 + index % max(1,Int(max(dx,dy)/32)))
        return NSPoint(x:area.maxX-size.width-min(dx,step*32),y:area.maxY-min(dy,step*32))
    }

    private func moveReservation(to area:NSRect) -> NSPoint? {
        guard area != visible else { return nil }
        visible = area
        guard placement != nil else { return nil }
        // Close before reopening: POSIX record locks belong to the process.
        edgeSlot = nil
        placement = nil
        return try? reserveBatch()
    }

    private func reserveBatch() throws -> NSPoint {
        let handle = try displayLock(suffix:"")
        let fd = handle.fileDescriptor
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
                    return NSPoint(x:x,y:top-CGFloat(offset))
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
        placement = handle
        return Self.cascade(in:visible,size:NSSize(width:width,height:totalHeight),index:overflowIndex(handle))
    }

    func show() throws {
        arrange(at:try reserveBatch())
        for panel in cards.values { panel.orderFrontRegardless() }
        header.orderFrontRegardless()
        guard header.isVisible && cards.values.allSatisfy({$0.isVisible}) else {
            throw AnnotationError("Cannot display stickers")
        }
        if StickerMask.shared.blocked { toggleFold() }
        replies?.bind(receiver)
    }

    @objc private func changed(_ note:Notification) {
        let areas = NSScreen.screens.map { $0.visibleFrame.insetBy(dx:8,dy:8) }
            .filter { $0.width > 0 && $0.height > 0 }
        guard !finished, let fallback = areas.first else { return }
        stopTransition()
        func area(for frame:NSRect) -> NSRect {
            areas.first { $0.contains(NSPoint(x:frame.midX,y:frame.midY)) } ?? fallback
        }
        func clamp(_ frame:NSRect, to bounds:NSRect) -> NSRect {
            var result = frame
            result.origin.x = max(bounds.minX,min(frame.minX,bounds.maxX-frame.width))
            result.origin.y = min(bounds.maxY-frame.height,max(frame.minY,bounds.minY))
            return result
        }
        let previous = visible
        let target = moveReservation(to:area(for:header.frame))
        // On a smaller display, detach overflow so each question can be reached.
        for item in ordered.reversed() where totalHeight > visible.height {
            detached.insert(item.id)
        }
        if var saved = unfolded {
            if let target { saved.origin = NSPoint(x:target.x,y:target.y-saved.height) }
            unfolded = clamp(saved,to:visible)
            let slot = previous != visible ? foldedFrame() : nil
            header.setFrame(slot ?? clamp(header.frame,to:visible),display:false)
        }
        arrange(at:target)
        for id in detached {
            guard let panel = cards[id] else { continue }
            let frame = clamp(panel.frame,to:area(for:panel.frame))
            if frame != panel.frame {
                below[id] = nil
                if let parent = below.first(where:{ $0.value == id })?.key { below[parent] = nil }
                panel.setFrame(frame,display:false)
            }
        }
    }
    func finish(_ reason:String) {
        guard !finished else { return }
        finished = true
        stopTransition(settle:false)
        edgeSlot = nil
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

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
    var scroll: ((Int) -> Void)?
    private var travel: CGFloat = 0
    override func scrollWheel(with event: NSEvent) {
        guard let scroll else { super.scrollWheel(with:event); return }
        if event.phase == .began { travel = 0 }
        travel -= event.scrollingDeltaY * (event.hasPreciseScrollingDeltas ? 1 : 40)
        if abs(travel) >= 36 { scroll(travel > 0 ? 1 : -1); travel = 0 }
    }
    var onClick: (() -> Void)?
    private var down: NSPoint?
    private var origin = NSPoint.zero
    private var moving = false
    override var isFlipped: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func resetCursorRects() {
        addCursorRect(bounds, cursor: header && !compact ? .openHand : .pointingHand)
    }
    // The folded stack is one handle. Its icon must not swallow a drag.
    override func hitTest(_ point: NSPoint) -> NSView? {
        let hit = super.hitTest(point)
        return header && compact && hit != nil ? self : hit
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

struct DisplayArea: Equatable {
    let id: UInt32?
    let frame: NSRect
    let visible: NSRect
    var scale: CGFloat = 1
}

final class StickerStack: NSObject {
    let header: NSPanel
    let fold = StickerAction("Fold all questions")
    private var unfolded: NSRect?
    // Where a person put the folded stack. Until then it folds to the nearest edge.
    private var placed: NSPoint?
    private var carried = false
    private(set) var cards: [String:NSPanel] = [:]
    private(set) var detached = Set<String>()
    // Only detached stacks have links. Pulling a lower card peels it off
    // with its followers.
    private var below = [String:String]()
    private var lifted: String?
    private var store: PendingStickers?
    private var pending = [PendingStickers.Entry]()
    private var sendingReceipts = Set<String>()
    private var retryReceipts = Set<String>()
    private var checking = 0
    private var closedKeys = Set<StickerSync.Key>()
    private var invalidated = [StickerSync.Key:UUID]()
    var recheckEvery: TimeInterval = 30
    var checkStatus: (StickerSync,Int) -> String = { StickerReplies.sync($0,"check",seconds:$1) }
    private var recheckTimer: Timer?
    private var rechecking = 0
    private let checks = DispatchQueue(label:"orrery.stickers.check",qos:.userInitiated)
    private let receiptQueue = DispatchQueue(label:"orrery.stickers.receipts",qos:.userInitiated)
    private var items = [Note]()
    private var senders = [String:String]()
    private(set) var channels = [String:StickerReplies]()
    private var first = 0
    private var anchored = false
    private let earlier = StickerAction("Newer questions")
    private let later = StickerAction("Older questions")
    private(set) var visibleIDs = [String]()
    private var displayNumber: NSNumber?
    private var homeTopLeft: NSPoint?
    var displaysProvider: () -> [DisplayArea] = {
        NSScreen.screens.compactMap { screen in
            let area = screen.visibleFrame.insetBy(dx: 8, dy: 8)
            guard area.width > 0, area.height > 0 else { return nil }
            let id = (screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value
            return DisplayArea(id: id, frame: screen.frame, visible: area, scale: screen.backingScaleFactor)
        }
    }
    var currentDisplay: UInt32? {
        (header.screen?.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value
            ?? displayNumber?.uint32Value
    }
    private var visible: NSRect
    private let width: CGFloat
    private var finished = false
    private(set) var readerAvailable = false
    var report: (([String:Any]) -> Void)?
    var end: (() -> Void)?
    var openReader: (String?,Note) -> Bool = StickerLink.open
    var askVault: (String,Bool,@escaping (String)->Void) -> Void = { StickerReplies.note($0,open:$1,completion:$2) }
    var askAttachment = StickerReplies.attachment
    var revealFile: (URL) -> Void = { NSWorkspace.shared.activateFileViewerSelecting([$0]) }
    private(set) var selected: String?
    private var models = [String:StickerCard]()
    private var transition: StickerTransition?
    var animating: Bool { transition != nil }
    private var ordered: [Note] { items.filter { cards[$0.id] != nil && !detached.contains($0.id) } }
    private var totalHeight: CGFloat {
        ordered.reduce(header.frame.height) { $0 + (cards[$1.id]?.frame.height ?? 0) + 3 }
    }

    init(items: [Note], agent: String?, screen: NSScreen, provider: String? = nil, store: PendingStickers? = nil, owner:UInt32? = nil, displays: (() -> [DisplayArea])? = nil, restorePlacement: Bool = true) throws {
        if let displays { displaysProvider = displays }
        let saved = restorePlacement ? store?.loadPlacement() : nil
        displayNumber = saved.map { NSNumber(value:$0.display) } ?? owner.map { NSNumber(value:$0) } ?? (screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)
        let fallbackVisible = screen.visibleFrame.insetBy(dx: 8,dy: 8)
        if let saved, let matched = displaysProvider().first(where: { $0.id == saved.display && $0.visible.width >= 330 }) {
            visible = matched.visible
        } else {
            visible = fallbackVisible
        }
        if let saved {
            homeTopLeft = NSPoint(x: saved.x, y: saved.y)
            if let px = saved.placedX, let py = saved.placedY {
                placed = NSPoint(x: px, y: py)
            }
        }
        width = min(402, visible.width)
        guard width >= 330 else { throw AnnotationError("Display too narrow for stickers") }
        let initialOrigin: NSPoint
        if let home = homeTopLeft {
            let clamped = Self.clamp(NSRect(x: home.x, y: home.y - 42, width: width, height: 42), to: visible)
            initialOrigin = clamped.origin
        } else {
            initialOrigin = NSPoint(x: visible.maxX - width - 10, y: visible.maxY - 54)
        }
        header = Overlay.panel(NSRect(origin: initialOrigin, size: NSSize(width: width, height: 42)),
                               title:"ORRERY stickers", passive:false)
        super.init()
        for (button,delta,symbol) in [(earlier,-1,"chevron.up"),(later,1,"chevron.down")] {
            button.symbol(symbol,help:button.title)
            button.frame = NSRect(x:width-(delta < 0 ? 108 : 74),y:5,width:32,height:32)
            button.invoke = { [weak self] in self?.scroll(delta) }
        }
        let bar = attach(header)
        bar.addSubview(earlier)
        bar.addSubview(later)
        bar.header = true
        bar.addSubview(fold)
        fold.invoke = { [weak self] in self?.toggleFold() }
        bar.onMove = { [weak self] origin, pointer, ended in
            guard let self else { return }
            let before = self.header.frame
            let displays = self.displaysProvider()
            let minWidth = self.unfolded != nil ? before.width : self.width
            let step = Self.dragHeaderFrame(NSRect(origin: origin, size: before.size),
                                            pointer: pointer,
                                            displays: displays,
                                            minWidth: minWidth,
                                            minHeight: before.height,
                                            current: self.visible,
                                            ended: ended,
                                            preferred: self.displayNumber?.uint32Value)
            if self.unfolded != nil {
                self.header.setFrameOrigin(step.frame.origin)
                self.placed = step.frame.origin
                self.carried = true
                if ended {
                    if let target = step.display {
                        self.visible = target.visible
                        if let id = target.id { self.displayNumber = NSNumber(value: id) }
                    }
                    self.homeTopLeft = NSPoint(x: self.header.frame.minX, y: self.header.frame.maxY)
                    self.savePlacement()
                }
                return
            }
            let top = NSPoint(x: step.frame.minX, y: step.frame.maxY)
            if ended {
                if let target = step.display {
                    self.visible = target.visible
                    if let id = target.id { self.displayNumber = NSNumber(value: id) }
                }
                self.arrange(at: top)
                self.homeTopLeft = NSPoint(x: self.header.frame.minX, y: self.header.frame.maxY)
                if let place = self.placed {
                    self.placed = NSPoint(x: place.x + self.header.frame.minX - before.minX,
                                          y: place.y + self.header.frame.minY - before.minY)
                }
                self.savePlacement()
            } else if displays.count <= 1 {
                self.arrange(at: top)
                if let place = self.placed {
                    self.placed = NSPoint(x: place.x + self.header.frame.minX - before.minX,
                                          y: place.y + self.header.frame.minY - before.minY)
                }
            } else {
                self.moveUnclamped(to: top)
                if let place = self.placed {
                    self.placed = NSPoint(x: place.x + self.header.frame.minX - before.minX,
                                          y: place.y + self.header.frame.minY - before.minY)
                }
            }
        }
        bar.onClick = { [weak self] in
            guard let self else { return }
            if self.unfolded != nil { self.toggleFold() } else { self.gather() }
        }
        StickerMask.shared.observe(StickerIdentity.preferencesURL)
        self.store = store
        pending = try store?.load() ?? []
        let assets = pending.isEmpty ? nil : StickerIdentity.assets(photo:StickerMask.shared.photo)
        for entry in pending.reversed() where entry.note.sync == nil {
            try prepend([entry.note], agent:entry.agent, provider:entry.provider, restoring:entry, assets:assets)
        }
        if !items.isEmpty {
            try prepend(items, agent:agent, provider:provider)
        } else if !cards.isEmpty {
            arrange()
            redrawLabels()
        }
        NotificationCenter.default.addObserver(self,selector:#selector(redrawLabels),name:StickerMask.changed,object:nil)
        NotificationCenter.default.addObserver(self,selector:#selector(changed),name:NSApplication.didChangeScreenParametersNotification,object:nil)
        for name in [NSWorkspace.didWakeNotification, NSWorkspace.screensDidWakeNotification] {
            NSWorkspace.shared.notificationCenter.addObserver(self,selector:#selector(changed),name:name,object:nil)
        }
    }

    // IDs are unique only within one CLI request. Keep the original IDs in
    // acknowledgements and allocate private keys for collisions in this list.
    @discardableResult
    func prepend(_ batch:[Note], agent sender:String?, provider:String? = nil, at arrival:Date = Date(), restoring:PendingStickers.Entry? = nil, assets:StickerIdentity.Assets? = nil, checked:StickerSync? = nil) throws -> [String] {
        guard !finished else { throw AnnotationError("Sticker list closed") }
        if let sync = batch.first?.sync {
            guard sync == checked, !closedKeys.contains(sync.key) else {
                throw AnnotationError("Sticker is not pending")
            }
        }
        if sender == nil {
            guard batch.count == 1, let item = batch.first, item.forwardedFrom != nil,
                  item.file == nil, item.eventID == nil, item.eventTime == nil else {
                throw AnnotationError("Peer Mail requires a single remote question without a destination")
            }
        }
        let agent = sender ?? "Peer Mail"
        // Only a live display can probe its random cockpit request ID. The
        // cockpit must also match the authenticated sender and original text.
        let channel: StickerReplies?
        if sender == nil, restoring == nil, let note = batch.first, let peer = note.forwardedFrom,
           note.id.range(of:#"\As[0-9a-f]{32}\z"#,options:.regularExpression) != nil {
            channel = StickerReplies(peer,peer:note)
        } else {
            channel = batch.contains { $0.forwardedFrom == nil } ? StickerReplies(agent, restored:restoring != nil, route:restoring?.route) : nil
        }
        channel?.terminal = restoring?.terminal
        let receiver = restoring == nil ? StickerLink.receiver() : nil
        readerAvailable = receiver != nil
        // Each delivery has its own Reader moment, even when it joins an older list.
        lazy var stickerTime: String = {
            let clock = ISO8601DateFormatter()
            clock.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            return clock.string(from:arrival)
        }()
        let items = batch.map { original -> Note in
            var item = original
            if item.forwardedFrom == nil && item.eventID == nil {
                item.eventID = "sticker:moment:v1"
                item.eventTime = stickerTime
            }
            if cards[item.id] != nil || (restoring == nil && pending.contains(where:{ $0.note.id == item.id })) {
                item.id += "." + UUID().uuidString
            }
            return item
        }
        let ids = items.map(\.id)
        if let store, restoring == nil {
            let next = items.map { PendingStickers.Entry(note:$0,agent:sender,provider:provider) } + pending
            try store.save(next)
            pending = next
        }
        channel?.updated = { [weak self, weak channel] face in
            guard let self, let channel else { return }
            if let route = channel.route { self.record(channel,\.route,route) }
            for id in ids {
                guard self.channels[id] === channel, let model = self.models[id] else { continue }
                if channel.peerRequest != nil {
                    guard channel.ready else { continue }
                    model.peerEditor = true
                    if self.selected == id {
                        if model.reply == nil, let view = self.cards[id]?.contentView { model.updateSelection(in:view) }
                        self.installEditor(id,model)
                        self.stopTransition()
                        self.apply([id],progress:1,opacity:1)
                    }
                }
                model.reply?.refresh()
                if let face {
                    model.face.face = face
                    self.cards[id]?.contentView?.needsDisplay = true
                }
            }
        }
        let assets = assets ?? StickerIdentity.assets(photo:StickerMask.shared.photo)
        var identities = [String:StickerIdentity]()
        for item in items {
            senders[item.id] = sender
            if item.forwardedFrom == nil || sender == nil { channels[item.id] = channel }
            let peer = item.forwardedFrom
            let maker = peer == nil ? provider : item.forwardedProvider
            let key = (peer ?? agent) + "/" + (maker ?? "")
            let identity = identities[key] ?? StickerIdentity(
                agent:peer.map { String($0.prefix(while: { $0 != "@" })) } ?? agent,
                provider:maker, assets:assets, inferProvider:false)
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
            model.actions[0].invoke = { [weak self] in self?.open(item) }
            if let attachment = model.attachment {
                attachment.invoke = { [weak self] in self?.attachment(item,open:true) }
                view.addSubview(attachment)
            }
            if let path = item.file {
                model.actions[1].invoke = { [weak self] in self?.attachment(item,open:true) }
                model.vault?.invoke = { [weak self] in self?.vault(path,item.id,open:true) }
            }
            if let vault = model.vault { view.addSubview(vault) }
        }
        anchored = (lifted ?? selected).map(visibleIDs.contains) ?? false
        first = anchored ? first + batch.count : 0
        self.items.insert(contentsOf:items,at:0)
        watchSynced()
        if restoring != nil { return ids }
        arrange()
        redrawLabels()
        if header.isVisible { channel?.bind(receiver) }
        if let sender, let channel {
            StickerTerminal.find(sender) { [weak self, weak channel] terminal in
                guard let self, let channel, let terminal else { return }
                channel.terminal = terminal
                self.record(channel,\.terminal,terminal)
                for id in ids where !channel.ready { self.models[id]?.reply?.refresh() }
            }
        }
        return ids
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
            view.toolTip = mask.text(model.forwarded ? "Sender and provider reported by " + (senders[item.id] ?? "Peer Mail") :
                "Drag up or down to reorder, sideways to separate. Drop near a card to snap.")
            view.needsDisplay = true
            for action in model.actions + [model.vault,model.attachment].compactMap({ $0 }) {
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
        view.scroll = { [weak self] delta in self?.scroll(delta) }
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
        earlier.refreshHint()
        later.refreshHint()
        earlier.isHidden = compact || first == 0
        later.isHidden = compact || first + visibleIDs.count >= ordered.count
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

    private static func clamp(_ frame:NSRect, to bounds:NSRect) -> NSRect {
        var result = frame
        result.origin.x = max(bounds.minX,min(frame.minX,bounds.maxX-frame.width))
        result.origin.y = max(bounds.minY,min(frame.minY,bounds.maxY-frame.height))
        if frame.height > bounds.height { result.origin.y = bounds.maxY-frame.height }
        return result
    }
    static func targetDisplay(for pointer: NSPoint, header: NSRect, displays: [DisplayArea],
                              minWidth: CGFloat, minHeight: CGFloat, preferred: UInt32?) -> DisplayArea? {
        guard !displays.isEmpty else { return nil }
        let usable = displays.filter { $0.visible.width >= minWidth && $0.visible.height >= minHeight }
        let pool = usable.isEmpty ? displays : usable
        let containing = pool.filter { $0.frame.contains(pointer) }
        if let preferred, let match = containing.first(where: { $0.id == preferred }) { return match }
        if let first = containing.first { return first }
        var bestOverlap: CGFloat = 0
        var best: DisplayArea?
        for area in pool {
            let intersection = area.frame.intersection(header)
            let overlap = intersection.isNull ? 0 : intersection.width * intersection.height
            if overlap > bestOverlap + 0.5 || (overlap > 0 && abs(overlap - bestOverlap) <= 0.5 && area.id == preferred) {
                bestOverlap = overlap
                best = area
            }
        }
        if let best { return best }
        let center = NSPoint(x: header.midX, y: header.midY)
        return pool.min { a, b in
            let da = hypot(a.frame.midX - center.x, a.frame.midY - center.y)
            let db = hypot(b.frame.midX - center.x, b.frame.midY - center.y)
            return da < db
        }
    }
    static func dragHeaderFrame(_ proposed: NSRect, pointer: NSPoint, displays: [DisplayArea],
                                minWidth: CGFloat, minHeight: CGFloat, current: NSRect,
                                ended: Bool, preferred: UInt32?) -> (frame: NSRect, display: DisplayArea?) {
        guard !displays.isEmpty else { return (clamp(proposed, to: current), nil) }
        guard let target = targetDisplay(for: pointer, header: proposed, displays: displays,
                                         minWidth: minWidth, minHeight: minHeight, preferred: preferred) else {
            return (clamp(proposed, to: current), nil)
        }
        if ended || displays.count <= 1 {
            return (clamp(proposed, to: target.visible), target)
        }
        var overlapping = displays.filter { $0.frame.intersects(proposed) || $0.id == target.id }
        if overlapping.isEmpty { overlapping = [target] }
        let minX = overlapping.map(\.visible.minX).min()!
        let maxX = overlapping.map(\.visible.maxX).max()!
        let minY = overlapping.map(\.visible.minY).min()!
        let maxY = overlapping.map(\.visible.maxY).max()!
        let envelope = NSRect(x: minX, y: minY, width: maxX - minX, height: maxY - minY)
        return (clamp(proposed, to: envelope), target)
    }
    private func savePlacement() {
        guard let store, let id = displayNumber?.uint32Value else { return }
        let home = homeTopLeft ?? NSPoint(x: header.frame.minX, y: header.frame.maxY)
        store.savePlacement(PendingStickers.Placement(display: id, x: home.x, y: home.y,
                                                      placedX: placed?.x, placedY: placed?.y))
    }
    private func moveUnclamped(to top: NSPoint) {
        if header.frame.minX != top.x || header.frame.maxY != top.y {
            header.setFrameTopLeftPoint(top)
        }
        var cursor = header.frame.minY
        for id in visibleIDs {
            guard let panel = cards[id] else { continue }
            cursor -= 3
            if id != lifted && (panel.frame.minX != top.x || panel.frame.maxY != cursor) {
                panel.setFrameTopLeftPoint(NSPoint(x: top.x, y: cursor))
            }
            cursor -= panel.frame.height
        }
    }
    private func foldedFrame(near reference: NSRect? = nil) -> NSRect {
        if let placed { return Self.clamp(NSRect(origin:placed,size:NSSize(width:92,height:42)),to:visible) }
        let frame = reference ?? header.frame
        return NSRect(x:frame.midX < visible.midX ? visible.minX : visible.maxX-92,
                      y:frame.minY,width:92,height:42)
    }
    private func toggleFold() {
        if let selected, models[selected]?.reply?.mayLeave() == false { return }
        if unfolded != nil && StickerMask.shared.blocked { return }
        guard !finished, !cards.values.contains(where:{ $0.attachedSheet != nil }) else { return }
        stopTransition()
        // Reuse the header. Hiding panels keeps positions and drafts.
        if var frame = unfolded {
            let wasCarried = carried
            if carried {
                // Open away from the nearer side. arrange() keeps the cards on the screen.
                let slot = header.frame
                frame.origin = NSPoint(x:slot.midX < visible.midX ? slot.minX : slot.maxX-width,y:slot.minY)
            }
            unfolded = nil
            carried = false
            header.setFrame(frame,display:false)
            configureHeader()
            arrange()
            if wasCarried {
                homeTopLeft = NSPoint(x: header.frame.minX, y: header.frame.maxY)
                savePlacement()
            }
            if header.isVisible {
                for id in detached { cards[id]?.orderFrontRegardless() }
                header.orderFrontRegardless()
            }
        } else {
            let slot = foldedFrame()
            unfolded = header.frame
            for panel in cards.values { panel.orderOut(nil) }
            header.setFrame(slot,display:false)
            configureHeader()
        }
        report?(["status":unfolded == nil ? "unfolded" : "folded"])
    }

    func scroll(_ delta:Int) {
        if let selected, models[selected]?.reply?.mayLeave() == false { return }
        guard unfolded == nil, lifted == nil, delta < 0 ? first > 0 : first + visibleIDs.count < ordered.count else { return }
        anchored = false
        first += delta
        arrange()
    }

    // Scroll by whole panels so offscreen cards cannot intercept clicks.
    private func arrange(at point: NSPoint? = nil, reveal:String? = nil) {
        guard unfolded == nil else { return }
        let rows = ordered
        first = min(first,max(0,rows.count-1))
        let top = point ?? NSPoint(x:header.frame.minX,y:header.frame.maxY)
        let x = max(visible.minX,min(top.x,visible.maxX-width))
        let required = rows.dropFirst(first).reduce(header.frame.height) {
            $0 + (cards[$1.id]?.frame.height ?? 0) + 3
        }
        let y = min(visible.maxY,max(top.y,visible.minY+required))
        if header.frame.minX != x || header.frame.maxY != y {
            header.setFrameTopLeftPoint(NSPoint(x:x,y:y))
        }
        let limit = header.frame.minY-visible.minY
        if let reveal, let target = rows.firstIndex(where: { $0.id == reveal }), target >= first {
            var used:CGFloat = 0
            for index in (first...target).reversed() {
                used += (cards[rows[index].id]?.frame.height ?? 0) + 3
                if used > limit { first = min(index+1,target); break }
            }
        }
        var cursor = header.frame.minY
        visibleIDs = []
        for (index,item) in rows.enumerated() {
            guard let panel = cards[item.id] else { continue }
            let fits = cursor-3-panel.frame.height >= visible.minY
            if index < first || (!fits && !visibleIDs.isEmpty) {
                if panel.isVisible && item.id != lifted { models[item.id]?.reply?.cancelVoice(); panel.orderOut(nil) }
                if index >= first { cursor = visible.minY }
                continue
            }
            visibleIDs.append(item.id)
            cursor -= 3
            if item.id != lifted && (panel.frame.minX != x || panel.frame.maxY != cursor) {
                panel.setFrameTopLeftPoint(NSPoint(x:x,y:cursor))
            }
            cursor -= panel.frame.height
            if header.isVisible && !panel.isVisible { panel.orderFrontRegardless() }
        }
        configureHeader()
    }
    private func gather() {
        stopTransition()
        detached.removeAll()
        below.removeAll()
        first = 0
        anchored = false
        arrange()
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
        var y = header.frame.minY - 3 + ordered.prefix(first).reduce(CGFloat(0)) { $0 + (cards[$1.id]?.frame.height ?? 0) + 3 }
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
                arrange(reveal:id)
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
        if onBar || nearStack {
            if ended {
                ids.forEach { below[$0] = nil; detached.remove($0) }
                if !onBar || ids.count > 1 { insert(ids,top:y) }
                arrange(reveal:id)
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

    // The card never waits for the answer: the button appears when it comes.
    private func vault(_ path:String, _ id:String, open:Bool) {
        askVault(path,open) { [weak self] status in
            guard let self, let model = self.models[id] else { return }
            if !open { model.inVault = status == "here"; return }
            if status != "opened" { (self.cards[id]?.contentView as? StickerView)?.subtitle = "Couldn’t open Obsidian" }
            self.report?(["status":status == "opened" ? "obsidian_opened" : "obsidian_unavailable","id":id])
        }
    }

    private func attachment(_ item:Note, open:Bool) {
        let id = item.id
        if open { (cards[id]?.contentView as? StickerView)?.subtitle = "Opening…" }
        askAttachment(item,senders[id],open) { [weak self] answer in
            guard let self, let model = self.models[id] else { return }
            let status = answer["status"]
            if open, status != "opened", let path = item.file {
                (self.cards[id]?.contentView as? StickerView)?.subtitle = model.sender
                self.reveal(path,item:item)
                return
            }
            if open {
                (self.cards[id]?.contentView as? StickerView)?.subtitle =
                    status == "opened" ? model.sender : answer["reason"] ?? "Couldn’t open the file"
                self.report?(["status":status == "opened" ? "attachment_opened" : "attachment_unavailable","id":id])
                return
            }
            // When the other computer cannot be asked, its notice still tells of a file. A press then says why.
            let told = ["［添付はスマホの付箋","[Open the attachment in phone stickers"].contains { item.detail?.contains($0) == true }
            model.offer(status == "here" ? answer["name"] : status == "offline" && told ? "Attachment" : nil)
            // The copy of the note in a vault of this Mac.
            if let note = answer["note"] { model.vault?.invoke = { [weak self] in self?.vault(note,id,open:true) } }
            model.inVault = answer["note"] != nil
        }
    }

    private func installEditor(_ id:String, _ model:StickerCard) {
        if model.reply == nil, (!model.forwarded || model.peerEditor), let replies = channels[id], let view = cards[id]?.contentView {
            let frame = NSRect(x:18,y:model.replyY,width:width-36,height:StickerReply.minimum)
            let editor = StickerReply(frame:frame,channel:replies,question:model.question.string,pick:model.choices,noOK:model.humanWait)
            editor.persistLock = { [weak self] locked in self?.setLock(id,locked) ?? false }
            if pending.contains(where:{ $0.note.id == id && $0.unconfirmed == true }) {
                editor.unconfirmed()
            }
            editor.accepted = { [weak self] in self?.removeCard(id,accepted:true) }
            editor.resized = { [weak self] in
                guard let self, self.selected == id else { return }
                self.stopTransition()
                self.apply([id],progress:1,opacity:1)
            }
            model.reply = editor
            view.addSubview(editor)
        }
    }

    private func toggle(_ id: String) {
        if let selected, models[selected]?.reply?.mayLeave() == false { return }
        guard let model = models[id], cards[id] != nil else { return }
        stopTransition()
        let old = selected
        let next = old == id ? nil : id
        if anchored && next == nil { first = 0; anchored = false }
        selected = next
        if next != nil {
            installEditor(id,model)
            model.reply?.retry()
            if model.vault != nil, let path = items.first(where:{ $0.id == id })?.file { vault(path,id,open:false) }
            if model.attachment != nil, let item = items.first(where:{ $0.id == id }) { attachment(item,open:false) }
            model.actions[0].setReaderAvailable(StickerLink.receiver() != nil, relay:model.forwarded, peer:senders[id] == nil)
        }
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
            card.vault?.isHidden = true
            card.attachment?.isHidden = true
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
            card.showVault()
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
        arrange(reveal:selected)
    }

    private func open(_ item:Note) {
        guard selected == item.id, let card = models[item.id] else { return }
        let agent = senders[item.id]
        readerAvailable = openReader(agent,item)
        card.actions[0].setReaderAvailable(readerAvailable, relay:card.forwarded, peer:agent == nil)
        report?(["status":readerAvailable ? "reader_requested" : "reader_unavailable","id":item.id])
    }
    @objc private func dismiss(_ sender:NSButton) {
        if let id = sender.identifier?.rawValue, models[id]?.reply?.mayLeave() != false { removeCard(id) }
    }
    private func record(_ channel:StickerReplies, _ field:WritableKeyPath<PendingStickers.Entry,String?>, _ value:String) {
        guard channel.peerRequest == nil, let store else { return }
        let rows = pending.indices.filter { channels[pending[$0].note.id] === channel && pending[$0][keyPath:field] != value }
        for index in rows { pending[index][keyPath:field] = value }
        if !rows.isEmpty { checkpoint(store) }
    }

    private func checkpoint(_ store:PendingStickers) {
        do { try store.save(pending) }
        catch { NSLog("Could not update pending stickers") }
    }

    private func setLock(_ id:String, _ locked:Bool) -> Bool {
        guard let store else { return true }
        guard let index = pending.firstIndex(where:{ $0.note.id == id }) else { return false }
        var next = pending
        next[index].unconfirmed = locked
        do { try store.save(next) } catch { return false }
        pending = next
        return true
    }

    func finishIfIdle() {
        guard cards.isEmpty else { return }
        header.orderOut(nil)
        if checking == 0 && sendingReceipts.isEmpty { finish("dismissed") }
    }

    // A close hint invalidates any earlier result, even if the reply was
    // already waiting on the AppKit queue. Only a verified answer removes a card.
    func checkDisplay(_ sync:StickerSync?, restoring:Bool = false, completion:@escaping (Bool)->Void) {
        guard let sync else { completion(true); return }
        let stamp = invalidated[sync.key]
        checking += 1
        let queue = restoring ? checks : DispatchQueue.global(qos:.userInitiated)
        let ask = checkStatus
        queue.async { [weak self] in
            let started = DispatchTime.now().uptimeNanoseconds
            // The app waits 3 seconds for a new card. Give up sooner, so the
            // sender hears that nothing was shown.
            let status = ask(sync,restoring ? 5 : 2)
            let ms = (DispatchTime.now().uptimeNanoseconds - started) / 1_000_000
            if (status != "pending" && status != "closed") || ms >= 1000 {
                let tag = StickerReplies.syncKeyTag(sync.key)
                let result = status.range(of:#"\A[a-z_-]{1,24}\z"#,options:.regularExpression) != nil ? status : "other"
                NSLog("[orrery sticker] {\"stage\":\"helper-check-display\",\"key\":\"%@\",\"action\":\"check\",\"result\":\"%@\",\"ms\":%llu}",
                      tag, result, ms)
            }
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                defer { self.checking -= 1; self.finishIfIdle() }
                if status == "closed" {
                    self.closedKeys.insert(sync.key)
                    for entry in self.pending where entry.note.sync?.key == sync.key {
                        self.removeCard(entry.note.id,remote:true)
                    }
                }
                completion(!self.finished && status == "pending" && stamp == self.invalidated[sync.key]
                           && !self.closedKeys.contains(sync.key))
            }
        }
    }

    func reconcile(_ key:StickerSync.Key?) {
        if let key { invalidated[key] = UUID() }
        else { for receipt in store?.receipts ?? [] { submit(receipt) } }
        var seen = Set<StickerSync.Key>()
        for entry in pending.reversed() {
            guard let sync = entry.note.sync, key == nil || key == sync.key,
                  seen.insert(sync.key).inserted else { continue }
            checkDisplay(sync,restoring:key == nil) { [weak self] allowed in
                guard let self, allowed, key == nil else { return }
                for row in self.pending.reversed() where row.note.sync == sync && self.cards[row.note.id] == nil {
                    _ = try? self.prepend([row.note],agent:row.agent,provider:row.provider,restoring:row,checked:sync)
                }
                if self.header.isVisible { self.arrange(); self.redrawLabels() }
                else if !self.cards.isEmpty { try? self.show() }
            }
        }
    }

    // A close notice can be lost at any hop, so the list that shows a card
    // also asks for itself. Only a closed answer changes anything.
    private func watchSynced() {
        guard !finished, items.contains(where:{ $0.sync != nil }) else {
            recheckTimer?.invalidate()
            recheckTimer = nil
            return
        }
        guard recheckTimer == nil else { return }
        let timer = Timer.scheduledTimer(withTimeInterval:recheckEvery,repeats:true) { [weak self] _ in
            self?.recheck()
        }
        timer.tolerance = recheckEvery / 6
        recheckTimer = timer
    }

    // One question at a time, and no new round while one is still waiting.
    private func recheck() {
        guard rechecking == 0 else { return }
        var seen = Set<StickerSync.Key>()
        for sync in items.compactMap(\.sync) where seen.insert(sync.key).inserted {
            rechecking += 1
            checkDisplay(sync,restoring:true) { [weak self] _ in self?.rechecking -= 1 }
        }
    }

    private func submit(_ receipt:PendingStickers.Receipt) {
        let id = receipt.operation
        guard sendingReceipts.insert(id).inserted else { retryReceipts.insert(id); return }
        receiptQueue.async { [weak self] in
            let status = StickerReplies.sync(receipt.sync,receipt.action,operation:id)
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.sendingReceipts.remove(id)
                let retry = self.retryReceipts.remove(id) != nil
                if status == "closed", let store = self.store {
                    store.receipts.removeAll { $0.operation == id }
                    self.checkpoint(store)
                } else if retry { self.submit(receipt) }
                self.finishIfIdle()
            }
        }
    }

    private func removeCard(_ id:String, accepted:Bool = false, remote:Bool = false) {
        models[id]?.reply?.cancelVoice()
        let sync = items.first { $0.id == id }?.sync
        let receipt = remote ? nil : sync.map {
            PendingStickers.Receipt(action:accepted ? "reply" : "dismiss",sync:$0,operation:UUID().uuidString.lowercased())
        }
        if let store {
            if let receipt { store.receipts.append(receipt) }
            let next = pending.filter { $0.note.id != id }
            do { try store.save(next) }
            catch {
                NSLog("Could not persist sticker removal")
                if !accepted && !remote {
                    if let receipt { store.receipts.removeAll { $0.operation == receipt.operation } }
                    let view = cards[id]?.contentView as? StickerView
                    view?.subtitle = "Not saved. Click × to retry."
                    view?.needsDisplay = true
                    return
                }
                // The previous snapshot still has the pre-submit lock.
            }
            pending = next
        }
        guard let panel = cards.removeValue(forKey:id) else { return }
        if let receipt {
            closedKeys.insert(receipt.sync.key)
            submit(receipt)
        }
        panel.orderOut(nil)
        if lifted == id { lifted = nil }
        if selected == id { selected = nil }
        models.removeValue(forKey:id)
        items.removeAll { $0.id == id }
        watchSynced()
        channels[id] = nil
        senders[id] = nil
        if selected == nil && anchored { first = 0; anchored = false }
        if first > 0 && !anchored {
            let rows = ordered
            first = min(first, max(0,rows.count-1))
            var room = header.frame.minY - visible.minY
            for item in rows.dropFirst(first) { room -= (cards[item.id]?.frame.height ?? 0) + 3 }
            while first > 0 {
                room -= (cards[rows[first-1].id]?.frame.height ?? 0) + 3
                if room < 0 { break }
                first -= 1
            }
        }
        stopTransition()
        let next = below.removeValue(forKey:id)
        if let above = below.first(where:{ $0.value == id })?.key, let parent = cards[above] {
            below[above] = next
            if let next { place(chain(next),x:parent.frame.minX,top:parent.frame.minY-3) }
        }
        detached.remove(id)
        report?(["status":"dismissed","id":id])
        if cards.isEmpty { finishIfIdle() } else { configureHeader(); arrange() }
    }
    func show() throws {
        header.orderFrontRegardless()
        arrange()
        guard header.isVisible && visibleIDs.allSatisfy({ cards[$0]?.isVisible == true }) else {
            throw AnnotationError("Cannot display stickers")
        }
        if StickerMask.shared.blocked { toggleFold() }
        let receiver = StickerLink.receiver()
        readerAvailable = receiver != nil
        // Probe restored destinations on expansion, once the cockpit has
        // loaded its roster. Never start a burst of lookups on relaunch.
        for channel in channels.values where !channel.unverified { channel.bind(receiver) }
    }

    @objc private func changed(_ note:Notification) {
        let displays = displaysProvider()
        let areas = displays.map(\.visible)
        guard !finished, let fallback = areas.first else { return }
        stopTransition()
        func area(for frame:NSRect) -> NSRect {
            areas.first { $0.contains(NSPoint(x:frame.midX,y:frame.midY)) } ?? fallback
        }
        let previous = visible
        let homeMatch = displays.first { $0.id == displayNumber?.uint32Value }
        visible = homeMatch?.visible ?? area(for:header.frame)
        if let saved = unfolded {
            if let homeMatch, previous != visible, let home = homeTopLeft {
                unfolded = Self.clamp(NSRect(x: home.x, y: home.y - saved.height, width: saved.width, height: saved.height), to: homeMatch.visible)
            } else {
                unfolded = Self.clamp(saved,to:visible)
            }
            let reference = homeMatch != nil && previous != visible && placed == nil ? unfolded : nil
            let slot = placed != nil || previous != visible ? foldedFrame(near: reference) : nil
            header.setFrame(slot ?? Self.clamp(header.frame,to:visible),display:false)
        }
        if unfolded == nil, homeMatch != nil, previous != visible, let home = homeTopLeft {
            arrange(at: home)
        } else {
            arrange()
        }
        for id in detached {
            guard let panel = cards[id] else { continue }
            let frame = Self.clamp(panel.frame,to:area(for:panel.frame))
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
        for model in models.values { model.reply?.cancelVoice() }
        watchSynced()
        stopTransition(settle:false)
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

    static func open(_ agent:String?, _ note:Note) -> Bool {
        guard let path = receiver() else { return false }
        return send(agent, note, to: path)
    }

    static func send(_ agent: String?, _ note: Note, to path: String) -> Bool {
        var payload = [String:String]()
        if let agent {
            payload["session"] = agent
            payload["eventID"] = note.eventID
            payload["eventTime"] = note.eventTime
        } else {
            guard let peer = note.forwardedFrom, note.file == nil,
                  note.eventID == nil, note.eventTime == nil else { return false }
            payload["peerSender"] = peer
        }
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

import AppKit

struct Callout {
    let id: String
    let marks: [NSBezierPath]
    let accent: NSColor
    let label: CGRect
    let body: NSAttributedString
    let sender: NSAttributedString

    var closeRect: CGRect {
        CGRect(x: label.maxX - 37, y: label.midY - 15, width: 30, height: 30)
    }

    init(_ note: Note, in area: CGRect, usable: CGRect, senderName: String) throws {
        guard let x = note.x, let y = note.y, area.contains(CGPoint(x: x, y: y)), usable.width >= 180 else {
            throw AnnotationError("Label outside display or display too narrow")
        }
        id = note.id
        marks = try (note.marks ?? []).map { try $0.path(in: area) }
        accent = (note.color ?? .coral).color
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineBreakMode = .byCharWrapping
        body = NSAttributedString(string: note.text, attributes: [
            .font: NSFont.systemFont(ofSize: 16, weight: .medium),
            .foregroundColor: NSColor.white, .paragraphStyle: paragraph
        ])
        sender = NSAttributedString(string: senderName, attributes: [
            .font: NSFont.systemFont(ofSize: 11, weight: .semibold),
            .foregroundColor: NSColor(white: 0.8, alpha: 1)
        ])
        // Keep the dismissal control reachable even beside a menu bar or Dock.
        let limit = min(392, usable.width - 68)
        let size = body.boundingRect(with: CGSize(width: limit, height: 2048),
                                     options: [.usesLineFragmentOrigin, .usesFontLeading]).size
        let w = min(usable.width, max(ceil(size.width) + 2, ceil(sender.size().width), 98) + 66)
        let h = max(58, ceil(size.height) + 39)
        guard h <= usable.height else { throw AnnotationError("Label too tall for screen") }
        label = CGRect(x: max(usable.minX, min(x, usable.maxX-w)),
                       y: max(usable.minY, min(y, usable.maxY-h)), width: w, height: h)
    }

    static func layout(_ notes: [Note], in area: CGRect, usable: CGRect, sender: String) throws -> [Callout] {
        var placed: [Callout] = []
        for note in notes {
            let next = try Callout(note, in: area, usable: usable, senderName: sender)
            guard !placed.contains(where: { $0.label.intersects(next.label) }) else {
                throw AnnotationError("Overlapping labels. Move an item before displaying this batch.")
            }
            placed.append(next)
        }
        return placed
    }

    func drawMarks() {
        for path in marks {
            path.lineCapStyle = .round
            path.lineJoinStyle = .round
            NSColor.white.withAlphaComponent(0.92).setStroke()
            path.lineWidth = 6.5
            path.stroke()
            accent.setStroke()
            path.lineWidth = 3.5
            path.stroke()
        }
    }

    func drawLabel() {
        let plate = NSBezierPath(roundedRect: label, xRadius: 17, yRadius: 17)
        NSGraphicsContext.saveGraphicsState()
        let shadow = NSShadow()
        shadow.shadowOffset = CGSize(width: 0, height: -3)
        shadow.shadowColor = NSColor.black.withAlphaComponent(0.28)
        shadow.shadowBlurRadius = 9
        shadow.set()
        NSColor(srgbRed: 0.10, green: 0.15, blue: 0.21, alpha: 0.98).setFill()
        plate.fill()
        NSGraphicsContext.restoreGraphicsState()
        NSColor.white.withAlphaComponent(0.45).setStroke()
        plate.stroke()
        accent.setFill()
        NSBezierPath(ovalIn: CGRect(x: label.minX + 15, y: label.minY + 13, width: 8, height: 8)).fill()
        sender.draw(in: CGRect(x: label.minX + 29, y: label.minY + 10, width: label.width - 70, height: 15))
        body.draw(with: CGRect(x: label.minX + 15, y: label.minY + 27,
                              width: label.width - 58, height: label.height - 30),
                  options: [.usesLineFragmentOrigin, .usesFontLeading])
    }
}

final class Canvas: NSView {
    var items: [Callout] = []
    override var isFlipped: Bool { true }
    override func draw(_ dirtyRect: NSRect) {
        NSColor.clear.setFill()
        dirtyRect.fill(using: .copy)
        for item in items { item.drawMarks() }
        for item in items { item.drawLabel() }
    }
}

final class CloseButton: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func draw(_ dirtyRect: NSRect) {
        NSColor.white.withAlphaComponent(isHighlighted ? 0.35 : 0.12).setFill()
        NSBezierPath(ovalIn: bounds.insetBy(dx: 2, dy: 2)).fill()
        let path = NSBezierPath()
        path.move(to: NSPoint(x: 10, y: 10))
        path.line(to: NSPoint(x: 20, y: 20))
        path.move(to: NSPoint(x: 10, y: 20))
        path.line(to: NSPoint(x: 20, y: 10))
        NSColor.white.setStroke()
        path.lineWidth = 1.8
        path.lineCapStyle = .round
        path.stroke()
    }
}

private final class AnnotationPanel: NSPanel {
    override var canBecomeKey: Bool { !ignoresMouseEvents }
}

final class Overlay: NSObject {
    let canvas: Canvas
    let drawing: NSPanel
    private(set) var controls: [String: NSPanel] = [:]
    var onEnd: ((String) -> Void)?
    var onDismiss: ((String) -> Void)?
    private var expiry: Timer?
    private var finished = false

    static func panel(_ frame: CGRect, title: String, passive: Bool) -> NSPanel {
        let panel = AnnotationPanel(contentRect: frame, styleMask: [.borderless, .nonactivatingPanel],
                            backing: .buffered, defer: false)
        panel.title = title
        panel.isReleasedWhenClosed = false
        panel.backgroundColor = .clear
        panel.isOpaque = false
        panel.hasShadow = false
        panel.ignoresMouseEvents = passive
        panel.level = .floating
        panel.collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary, .ignoresCycle]
        panel.hidesOnDeactivate = false
        panel.becomesKeyOnlyIfNeeded = true
        panel.animationBehavior = .none
        // AppKit may constrain initial frames to visibleFrame (menu bar, Dock).
        panel.setFrame(frame, display: false)
        return panel
    }

    init(items: [Callout], frame: CGRect) {
        drawing = Self.panel(frame, title: "ORRERY annotations", passive: true)
        canvas = Canvas(frame: CGRect(origin: .zero, size: frame.size))
        canvas.items = items
        drawing.contentView = canvas
        super.init()
        for item in items {
            let frame = Display.global(item.closeRect, on: frame)
            let panel = Self.panel(frame, title: "Dismiss \(item.id)", passive: false)
            let close = CloseButton(frame: CGRect(origin: .zero, size: frame.size))
            close.title = "Dismiss \(item.id)"
            close.setAccessibilityLabel(close.title)
            close.identifier = NSUserInterfaceItemIdentifier(item.id)
            close.isBordered = false
            close.refusesFirstResponder = true
            close.target = self
            close.action = #selector(dismissButton(_:))
            panel.contentView = close
            controls[item.id] = panel
        }
    }

    func present(seconds: Int) {
        drawing.orderFrontRegardless()
        canvas.display()
        for panel in controls.values { panel.orderFrontRegardless() }
        expiry = Timer.scheduledTimer(withTimeInterval: TimeInterval(seconds), repeats: false) {
            [weak self] _ in self?.finish("expired")
        }
        NotificationCenter.default.addObserver(self, selector: #selector(layoutChanged),
            name: NSApplication.didChangeScreenParametersNotification, object: nil)
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(layoutChanged),
            name: NSWorkspace.activeSpaceDidChangeNotification, object: nil)
    }

    @objc private func layoutChanged(_ notification: Notification) { finish("layout_changed") }

    @objc private func dismissButton(_ sender: NSButton) {
        guard let id = sender.identifier?.rawValue, let panel = controls.removeValue(forKey: id) else { return }
        panel.orderOut(nil)
        canvas.items.removeAll { $0.id == id }
        canvas.needsDisplay = true
        onDismiss?(id)
        if controls.isEmpty { finish("dismissed") }
    }

    func finish(_ reason: String) {
        guard !finished else { return }
        finished = true
        expiry?.invalidate()
        NotificationCenter.default.removeObserver(self)
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        for panel in controls.values { panel.orderOut(nil) }
        controls.removeAll()
        drawing.orderOut(nil)
        onEnd?(reason)
    }
}

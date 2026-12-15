import AppKit

// The 46pt medallion and 24pt lower-right maker badge match cockpit.html.
// Only the current sender's images are decoded, once per stack. No network.
struct StickerIdentity {
    static let providers = [
        "openai":"openai", "codex":"openai", "codex-cli":"openai",
        "anthropic":"anthropic", "claude":"anthropic", "claude-code":"anthropic",
        "google":"google", "gemini":"google", "antigravity":"google",
        "deepseek":"deepseek", "dsh":"deepseek", "dsh-tui":"deepseek", "qwen":"qwen", "alibaba":"qwen",
        "glm":"glm", "zai":"glm", "opencode-go":"opencode-go-dark",
        "thinking-machines":"thinking-machines"
    ]
    var face: NSImage?
    let logo: NSImage?
    let initials: String

    static func provider(_ explicit: String?, env: [String:String]) -> String? {
        if let explicit { return providers[explicit] }
        if env["CODEX_THREAD_ID"] != nil { return "openai" }
        if env["CLAUDECODE"] == "1" { return "anthropic" }
        return nil
    }

    typealias Assets = (portraits:[URL], marks:URL?)
    static func assets(source: URL? = nil) -> Assets {
        let exe = Bundle.main.executableURL?.deletingLastPathComponent()
        let base = exe?.lastPathComponent == "bundle" ? exe?.deletingLastPathComponent() : exe
        // From the checkout, the binary is in app/annotations/target[/bundle].
        let checkout = source ?? (base?.lastPathComponent == "target" ?
            base?.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent() : nil)
        let bundle = Bundle.main.resourceURL?.appendingPathComponent("stickers")
        let portraits = checkout?.appendingPathComponent("assets/portraits_px") ?? bundle?.appendingPathComponent("portraits")
        let marks = checkout?.appendingPathComponent("bridge/assets") ?? bundle?.appendingPathComponent("providers")
        return (portraits.flatMap { try? FileManager.default.contentsOfDirectory(at:$0, includingPropertiesForKeys:nil) } ?? [], marks)
    }

    init(agent: String, provider: String?, assets: Assets, inferProvider: Bool = true) {
        let lower = agent.lowercased()
        face = assets.portraits.lazy.filter { file in
            let key = file.deletingPathExtension().lastPathComponent.lowercased()
            return file.pathExtension == "png" && (lower.hasSuffix(key) || (key == "galileo" && lower.hasSuffix("galilei")))
        }.max { $0.lastPathComponent.count < $1.lastPathComponent.count }.flatMap(NSImage.init(contentsOf:))
        let key = Self.provider(provider, env: inferProvider ? ProcessInfo.processInfo.environment : [:])
        logo = key.flatMap { name in
            guard let url = assets.marks?.appendingPathComponent(name + ".svg"),
                  let svg = try? String(contentsOf:url, encoding:.utf8) else { return nil }
            // AppKit treats width="0.99em" height="1em" as 256 x 1.
            // Let the SVG viewBox supply its native aspect ratio instead.
            let source = svg.contains("em\"") ? svg.replacingOccurrences(
                of: #" (width|height)="[0-9.]+em""#, with:"", options:.regularExpression) : svg
            return NSImage(data: Data(source.utf8))
        }
        let capitals = agent.filter { $0.isUppercase }
        initials = String((capitals.count > 1 ? capitals : agent).prefix(2)).uppercased()
    }

    func draw(accent: NSColor) {
        let box = NSRect(x: 16, y: 15, width: 46, height: 46)
        let facePath = NSBezierPath(ovalIn: box)
        accent.withAlphaComponent(0.68).setStroke()
        facePath.lineWidth = 3
        facePath.stroke()
        NSGraphicsContext.saveGraphicsState()
        facePath.addClip()
        if let face {
            NSColor.white.setFill()
            box.fill()
            NSGraphicsContext.current?.imageInterpolation = .none
            face.draw(in: box, from: .zero, operation: .sourceOver, fraction: 1, respectFlipped: true, hints: nil)
        } else {
            NSColor(white: 0.16, alpha: 1).setFill()
            box.fill()
            let style = NSMutableParagraphStyle()
            style.alignment = .center
            (StickerMask.shared.text(initials) as NSString).draw(in: box.insetBy(dx: 0, dy: 12), withAttributes: [
                .paragraphStyle:style, .font:NSFont.systemFont(ofSize:17,weight:.medium), .foregroundColor:NSColor.white])
        }
        NSGraphicsContext.restoreGraphicsState()
        if let logo {
            let rect = NSRect(x:box.maxX-18, y:box.maxY-18, width:24, height:24)
            let badge = NSBezierPath(ovalIn:rect)
            NSColor(srgbRed:0.067, green:0.075, blue:0.098, alpha:0.98).setFill()
            badge.fill()
            NSColor.white.withAlphaComponent(0.2).setStroke()
            badge.stroke()
            let w = min(20,14*logo.size.width/max(1,logo.size.height))
            logo.draw(in: NSRect(x:rect.midX-w/2,y:rect.midY-7,width:w,height:14),
                      from:.zero, operation:.sourceOver, fraction:0.95, respectFlipped:true, hints:nil)
        }
    }
}

// Ask AppKit for frames only while a card is changing size. A single
// animation drives both panels when switching between two questions.
final class StickerTransition: NSAnimation {
    var update: ((CGFloat) -> Void)?
    override var currentProgress: NSAnimation.Progress {
        didSet { update?(CGFloat(currentProgress)) }
    }
}

// Integrate with four substeps like Expand Card.
struct CardSpring {
    var x: CGFloat = 0
    var velocity: CGFloat = 0
    let stiffness: CGFloat
    let damping: CGFloat

    mutating func step(toward target: CGFloat, dt: CGFloat) {
        let delta = min(dt, 1/30) / 4
        for _ in 0..<4 {
            velocity += (stiffness * (target-x) - damping * velocity) * delta
            x += velocity * delta
        }
    }
}

final class StickerAction: NSButton {
    var primary = false
    var isSend = false
    private var glyph: NSImage?
    var hint: String? { didSet { refreshHint() } }
    func refreshHint() { toolTip = hint.map { StickerMask.shared.text($0) } }
    func symbol(_ key: String, help:String) {
        glyph = NSImage(systemSymbolName:key,accessibilityDescription:title)?
            .withSymbolConfiguration(.init(pointSize:key == "xmark" ? 10 : (isSend ? 16 : 15),
                                           weight:isSend ? .semibold : .regular))
        hint = help
    }
    var invoke: (() -> Void)?
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    init(_ name: String) {
        super.init(frame: .zero)
        title = name
        isBordered = false
        refusesFirstResponder = true
        target = self
        action = #selector(pressAction)
        setAccessibilityLabel(name)
    }
    required init?(coder: NSCoder) { nil }
    @objc private func pressAction() { invoke?() }
    func setReaderAvailable(_ available: Bool, relay: Bool) {
        guard title.isEmpty || primary != available else { return }
        primary = available
        title = relay ? (available ? "Relay Reader" : "Relay offline") :
                        (available ? "Reader  ↗" : "Reader offline")
        hint = available ? "Open the local Reader" : "Open a compatible ORRERY app to use Reader."
        setAccessibilityLabel(title)
        needsDisplay = true
    }
    override func draw(_ dirtyRect: NSRect) {
        let amber = NSColor(srgbRed:0.95,green:0.714,blue:0.353,alpha:1)
        if let glyph, let ctx = NSGraphicsContext.current?.cgContext {
            let tint = isSend && isEnabled ? amber : NSColor(white:1,alpha:isEnabled ? 0.74 : 0.34)
            if isSend || isHighlighted {
                let circle = NSBezierPath(ovalIn:bounds.insetBy(dx:0.5,dy:0.5))
                tint.withAlphaComponent(isHighlighted ? 0.28 : (isEnabled ? 0.18 : 0.06)).setFill()
                circle.fill()
                tint.withAlphaComponent(isEnabled ? 0.50 : 0.13).setStroke()
                circle.stroke()
            }
            let size = glyph.size
            let box = NSRect(x:round(bounds.midX-size.width/2),y:round(bounds.midY-size.height/2),
                             width:size.width,height:size.height)
            ctx.beginTransparencyLayer(auxiliaryInfo:nil)
            glyph.draw(in:box,from:.zero,operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
            tint.setFill()
            box.fill(using:.sourceIn)
            ctx.endTransparencyLayer()
            return
        }
        let bg = primary ? amber : NSColor.white.withAlphaComponent(0.10)
        (isHighlighted ? bg.withAlphaComponent(0.6) : bg).setFill()
        NSBezierPath(roundedRect:bounds,xRadius:9,yRadius:9).fill()
        let style = NSMutableParagraphStyle()
        style.alignment = .center
        style.lineBreakMode = .byTruncatingMiddle
        (StickerMask.shared.text(title) as NSString).draw(in: bounds.insetBy(dx:8,dy:7), withAttributes:[
            .font:NSFont.systemFont(ofSize:13,weight:.semibold), .paragraphStyle:style,
            .foregroundColor:primary ? NSColor.black : NSColor.white])
    }
}

final class StickerCard {
    private static let nameFont: NSFont = {
        let base = NSFont.systemFont(ofSize:16,weight:.medium)
        guard let descriptor = base.fontDescriptor.withDesign(.serif) else { return base }
        return NSFont(descriptor:descriptor, size:16) ?? base
    }()
    var face: StickerIdentity
    let heading: NSAttributedString
    var sender: String { heading.string }
    let questionY: CGFloat
    let forwarded: Bool
    let question: NSAttributedString
    let detail: NSAttributedString?
    let collapsed: CGFloat
    let headingWidth: CGFloat
    let replyY: CGFloat
    var extra: CGFloat { replyY - collapsed + (forwarded ? 0 : reply?.frame.height ?? StickerReply.minimum) + 12 }
    var maximumExtra: CGFloat { extra + (forwarded ? 0 : StickerReply.maximum - StickerReply.minimum) }
    let actions: [StickerAction]
    var reply: StickerReply?
    var expanded = false
    var reveal: CGFloat = 0

    init(note: Note, width: CGFloat, face: StickerIdentity, agent: String) {
        self.face = face
        forwarded = note.forwardedFrom != nil
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineBreakMode = .byCharWrapping
        paragraph.lineSpacing = 2
        func text(_ string: String, _ size: CGFloat, _ opacity: CGFloat) -> NSAttributedString {
            NSAttributedString(string:string, attributes:[
                .font:NSFont.systemFont(ofSize:size,weight:.medium),
                .foregroundColor:NSColor.white.withAlphaComponent(opacity),.paragraphStyle:paragraph])
        }
        func height(_ value: NSAttributedString, _ w: CGFloat) -> CGFloat {
            ceil(value.boundingRect(with:NSSize(width:w,height:4096),
                options:[.usesLineFragmentOrigin,.usesFontLeading]).height)
        }
        // Keep the machine name visible. Measure the attribution only once,
        // and give the relay its own line if both names don't fit together.
        let name = NSMutableAttributedString(string:note.forwardedFrom ?? agent, attributes:[
            .font:Self.nameFont, .foregroundColor:NSColor.white.withAlphaComponent(0.77),
            .paragraphStyle:paragraph])
        if forwarded {
            let relay = text("  ↪︎ via " + agent,12,0.65)
            name.append(ceil(name.size().width + relay.size().width) <= width-112
                        ? relay : text("\n↪︎ via " + agent,12,0.65))
        }
        heading = name
        headingWidth = width - (forwarded ? 112 : 144)
        questionY = max(38, height(name,headingWidth)+16)
        question = text(note.text,15,1)
        detail = note.detail.map { text($0,14,0.82) }
        collapsed = max(80, height(question,width-112)+questionY+17)
        let detailHeight = detail.map { height($0,width-36)+14 } ?? 0
        let rowY = collapsed+detailHeight+11
        let reader = StickerAction("")
        if forwarded {
            reader.frame = NSRect(x:18,y:rowY,width:118,height:32)
        } else {
            reader.frame = NSRect(x:width-66,y:4,width:32,height:32)
            reader.symbol("book",help:"Open Reader")
        }
        var buttons = [reader]
        if let path = note.file {
            let button = StickerAction((path as NSString).lastPathComponent + "  ↗")
            button.hint = "Show in Finder"
            button.frame = NSRect(x:18,y:rowY,width:width-36,height:32)
            buttons.append(button)
        }
        replyY = rowY + (forwarded ? 32 : note.file == nil ? 0 : 42)
        actions = buttons
        for button in buttons { button.isHidden = true }
    }

    func draw(in bounds:NSRect, accent:NSColor) {
        face.draw(accent:accent)
        StickerMask.shared.styled(question).draw(with:NSRect(x:76,y:questionY,width:bounds.width-112,height:collapsed-questionY-2),
                      options:[.usesLineFragmentOrigin,.usesFontLeading])
        let arrow = NSBezierPath()
        let y = questionY + 16
        let offset: CGFloat = expanded ? -3 : 3
        arrow.move(to:NSPoint(x:bounds.maxX-24,y:y-offset))
        arrow.line(to:NSPoint(x:bounds.maxX-18,y:y+offset))
        arrow.line(to:NSPoint(x:bounds.maxX-12,y:y-offset))
        NSColor.white.withAlphaComponent(0.6).setStroke()
        arrow.lineWidth=1.5
        arrow.stroke()
        guard reveal > 0 else { return }
        NSColor.white.withAlphaComponent(0.13*reveal).setFill()
        NSRect(x:18,y:collapsed,width:bounds.width-36,height:1).fill()
        if let detail {
            let context=NSGraphicsContext.current?.cgContext
            context?.saveGState()
            context?.setAlpha(reveal)
            StickerMask.shared.styled(detail).draw(with:NSRect(x:18,y:collapsed+10+(1-reveal)*10,width:bounds.width-36,height:extra-20),
                        options:[.usesLineFragmentOrigin,.usesFontLeading])
            context?.restoreGState()
        }
    }
}

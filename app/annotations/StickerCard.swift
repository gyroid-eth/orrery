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
        "thinking-machines":"thinking-machines",
        "meta":"meta", "mistral":"mistral"
    ]
    var face: NSImage?
    private(set) var photo: Bool
    let bundledFile: String?
    let logo: NSImage?
    let initials: String

    static func provider(_ explicit: String?, env: [String:String]) -> String? {
        if let explicit { return providers[explicit] }
        if env["CODEX_THREAD_ID"] != nil { return "openai" }
        if env["CLAUDECODE"] == "1" { return "anthropic" }
        return nil
    }

    static var preferencesURL: URL {
        let path = ProcessInfo.processInfo.environment["ORRERY_PREFS_PATH"] ?? "~/.orrery/prefs.json"
        return URL(fileURLWithPath:(path as NSString).expandingTildeInPath)
    }

    typealias Assets = (portraits:[URL], marks:URL?, photo:Bool)
    static func assets(source: URL? = nil, photo: Bool = false) -> Assets {
        let exe = Bundle.main.executableURL?.deletingLastPathComponent()
        let base = exe?.lastPathComponent == "bundle" ? exe?.deletingLastPathComponent() : exe
        // From the checkout, the binary is in app/annotations/target[/bundle].
        let checkout = source ?? (base?.lastPathComponent == "target" ?
            base?.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent() : nil)
        // Artwork belongs to the enclosing cockpit, shared by all workers.
        let bundle: URL? = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Resources/stickers")
        let portraits = checkout?.appendingPathComponent(photo ? "assets/portraits_64" : "assets/portraits_px")
            ?? bundle?.appendingPathComponent(photo ? "photos" : "portraits")
        let marks = checkout?.appendingPathComponent("bridge/assets") ?? bundle?.appendingPathComponent("providers")
        return (portraits.flatMap { try? FileManager.default.contentsOfDirectory(at:$0, includingPropertiesForKeys:nil) } ?? [], marks, photo)
    }

    init(agent: String, provider: String?, assets: Assets, inferProvider: Bool = true) {
        let lower = agent.lowercased()
        let file = assets.portraits.lazy.filter { file in
            let key = file.deletingPathExtension().lastPathComponent.lowercased()
            return file.pathExtension == "png" && (lower.hasSuffix(key) || (key == "galileo" && lower.hasSuffix("galilei")))
        }.max { $0.lastPathComponent.count < $1.lastPathComponent.count }
        bundledFile = file?.lastPathComponent
        let image = file.flatMap(NSImage.init(contentsOf:))
        face = image
        photo = assets.photo && image != nil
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

    mutating func switchPortrait(_ image: NSImage, photo: Bool) {
        face = image
        self.photo = photo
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
            NSGraphicsContext.current?.imageInterpolation = photo ? .high : .none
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

// The answers a sender offers at the end of a detail.
struct StickerPick: Equatable {
    let many: Bool
    let list: [String]
    let before: String
    private static let rule = try? NSRegularExpression(pattern:#"^(.*[^A-Za-z0-9_*/`"'“‘「『（(\[\-])?Pick (one|any)[:：]\s*(\S.*)$"#,options:.caseInsensitive)

    // "Pick one: A | B" or "Pick any: A | B" with 2 to 6 answers. Anything else stays text.
    // No space is needed after a sentence, but "Toothpick one:" and a quoted form stay text.
    // Same as app/sticker-win/stickers.js and the phone: bridge/tests/fixtures/sticker_choices.json.
    init?(_ detail:String?) {
        guard let detail, !detail.hasSuffix("…") else { return nil }
        let whole = detail as NSString
        guard let found = Self.rule?.firstMatch(in:detail,range:NSRange(location:0,length:whole.length)) else { return nil }
        let words = whole.substring(with:found.range(at:3))
            .split(omittingEmptySubsequences:false,whereSeparator:{ $0 == "|" || $0 == "｜" })
            .map { $0.trimmingCharacters(in:.whitespaces) }
        guard (2...6).contains(words.count), !words.contains(""), Set(words).count == words.count else { return nil }
        let lead = found.range(at:1)
        many = whole.substring(with:found.range(at:2)).lowercased() == "any"
        list = words
        before = lead.location == NSNotFound ? "" : whole.substring(with:lead).trimmingCharacters(in:.whitespaces)
    }
}

// One line of the sheet above the reply field. The sheet paints its background, so the corners stay round.
final class StickerChoice: NSButton {
    static let amber = NSColor(srgbRed:0.95,green:0.714,blue:0.353,alpha:1)
    private static let dark = NSColor(srgbRed:0.063,green:0.071,blue:0.086,alpha:1)
    let word: String
    private let many: Bool
    var chosen = false
    var sent = false
    var invoke: (() -> Void)?
    var wash: NSColor? {
        if sent && chosen { return Self.amber }
        return isHighlighted && isEnabled ? Self.amber.withAlphaComponent(0.24) : nil
    }
    init(_ word:String, many:Bool) {
        self.word = word
        self.many = many
        super.init(frame:.zero)
        title = word
        isBordered = false
        refusesFirstResponder = true
        target = self
        action = #selector(pressAction)
        if many { setAccessibilityRole(.checkBox) }
        refreshLabel()
    }
    required init?(coder:NSCoder) { nil }
    @objc private func pressAction() { invoke?() }
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool { true }
    override func highlight(_ flag:Bool) {
        super.highlight(flag)
        superview?.needsDisplay = true
    }
    func refreshLabel() {
        setAccessibilityLabel(StickerMask.shared.text(word))
        if many { setAccessibilityValue(chosen ? 1 : 0) }
        needsDisplay = true
    }
    private func text(_ string:String, bold:Bool) -> NSAttributedString {
        NSAttributedString(string:string,attributes:[
            .font:NSFont.systemFont(ofSize:14,weight:bold ? .semibold : .medium),
            .foregroundColor:sent && chosen ? Self.dark : NSColor.white.withAlphaComponent(sent ? 0.4 : 1)])
    }
    // Leaves 14 points on each side, and the mark with its gap.
    private func lines(_ string:NSAttributedString, _ width:CGFloat) -> CGFloat {
        ceil(string.boundingRect(with:NSSize(width:width-59,height:4096),options:[.usesLineFragmentOrigin,.usesFontLeading]).height)
    }
    func height(for width:CGFloat) -> CGFloat { max(44,lines(text(word,bold:true),width)+20) }
    override func draw(_ dirtyRect:NSRect) {
        let shown = text(StickerMask.shared.text(word),bold:chosen)
        let h = lines(shown,bounds.width)
        shown.draw(with:NSRect(x:14,y:(bounds.height-h)/2,width:bounds.width-59,height:h),options:[.usesLineFragmentOrigin,.usesFontLeading])
        let box = NSRect(x:bounds.width-34,y:round(bounds.midY)-10,width:20,height:20)
        let tint = sent && chosen ? Self.dark : Self.amber.withAlphaComponent(sent ? 0.4 : 1)
        if many && !(sent && chosen) {
            let frame = NSBezierPath(roundedRect:box.insetBy(dx:0.75,dy:0.75),xRadius:5.25,yRadius:5.25)
            frame.lineWidth = 1.5
            tint.setStroke()
            frame.stroke()
            if chosen { tint.setFill(); frame.fill() }
        }
        if many && !chosen { return }
        let mark = NSBezierPath()
        func point(_ x:CGFloat, _ y:CGFloat) -> NSPoint { NSPoint(x:box.minX+x,y:box.minY+y) }
        if chosen && (many || sent) {
            mark.move(to:point(5,10.5)); mark.line(to:point(8.5,14)); mark.line(to:point(15,6.5))
        } else {
            mark.move(to:point(10,16)); mark.line(to:point(10,4.5))
            mark.move(to:point(5.5,9)); mark.line(to:point(10,4.5)); mark.line(to:point(14.5,9))
        }
        mark.lineWidth = 1.8
        mark.lineCapStyle = .round
        mark.lineJoinStyle = .round
        (many ? Self.dark : tint).setStroke()
        mark.stroke()
    }
}

final class StickerAction: NSButton {
    var count = 0 { didSet { if count != oldValue { needsDisplay = true } } }
    var primary = false
    var isSend = false
    var isOK = false
    private var glyph: NSImage?
    var hint: String? { didSet { refreshHint() } }
    func refreshHint() { toolTip = hint.map { StickerMask.shared.text($0) } }
    func symbol(_ key: String, help:String) {
        glyph = NSImage(systemSymbolName:key,accessibilityDescription:title)?
            .withSymbolConfiguration(.init(pointSize:key == "xmark" ? 10 : (isSend ? 16 : 15),
                                           weight:isSend ? .semibold : .regular))
        hint = help
    }
    // The mark the cockpit draws beside a vault note: GEM in bridge/vault_notes.js, on a grid of 16.
    func gem() {
        glyph = NSImage(size:NSSize(width:16,height:16),flipped:true) { _ in
            let lines: [[(CGFloat,CGFloat)]] = [
                [(9.6,1.6),(5,4.6),(4.4,8.8),(2.6,11),(6.2,14.4),(11.2,14.6),(13.4,10.2),(12.2,6.8),(9.6,1.6)],
                [(9.6,1.6),(8.8,6),(12.2,6.8)],[(8.8,6),(4.4,8.8)],[(8.8,6),(6.2,14.4)]]
            NSColor.white.setStroke()
            for line in lines {
                let path = NSBezierPath()
                path.lineWidth = 1.4
                path.lineCapStyle = .round
                path.lineJoinStyle = .round
                path.move(to:NSPoint(x:line[0].0,y:line[0].1))
                for (x,y) in line.dropFirst() { path.line(to:NSPoint(x:x,y:y)) }
                path.stroke()
            }
            return true
        }
        hint = title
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
    func setReaderAvailable(_ available: Bool, relay: Bool, peer: Bool) {
        guard title.isEmpty || primary != available else { return }
        primary = available
        if peer { isEnabled = available }
        title = relay && !peer ? (available ? "Relay Reader" : "Relay offline") :
                        (available ? "Reader  ↗" : "Reader offline")
        hint = available ? (peer ? "Open the sender’s Reader" : "Open the local Reader") : "Open a compatible ORRERY app to use Reader."
        setAccessibilityLabel(title)
        needsDisplay = true
    }
    override func draw(_ dirtyRect: NSRect) {
        let amber = NSColor(srgbRed:0.95,green:0.714,blue:0.353,alpha:1)
        if isOK {
            let tint = isEnabled ? amber : NSColor(white:1,alpha:0.34)
            let box = NSBezierPath(roundedRect:bounds.insetBy(dx:0.5,dy:0.5),xRadius:23,yRadius:23)
            tint.withAlphaComponent(isHighlighted ? 0.28 : (isEnabled ? 0.18 : 0.06)).setFill()
            box.fill()
            tint.withAlphaComponent(isEnabled ? 0.50 : 0.13).setStroke()
            box.stroke()
            let text = NSAttributedString(string:title,attributes:[.font:NSFont.systemFont(ofSize:14,weight:.semibold),.foregroundColor:tint])
            let size = text.size()
            text.draw(at:NSPoint(x:bounds.midX-size.width/2,y:bounds.midY-size.height/2))
            return
        }
        if let glyph, let ctx = NSGraphicsContext.current?.cgContext {
            let tint = isSend && isEnabled ? amber : NSColor(white:1,alpha:isEnabled ? 0.74 : 0.34)
            if isSend || isHighlighted {
                let radius = min(bounds.width,bounds.height)/2-0.5
                let circle = NSBezierPath(roundedRect:bounds.insetBy(dx:0.5,dy:0.5),xRadius:radius,yRadius:radius)
                tint.withAlphaComponent(isHighlighted ? 0.28 : (isEnabled ? 0.18 : 0.06)).setFill()
                circle.fill()
                tint.withAlphaComponent(isEnabled ? 0.50 : 0.13).setStroke()
                circle.stroke()
            }
            let size = glyph.size
            // How many choices the arrow sends.
            let number = count > 0 ? NSAttributedString(string:String(count),attributes:[
                .font:NSFont.systemFont(ofSize:14,weight:.semibold),.foregroundColor:tint]) : nil
            let lead = number.map { ceil($0.size().width)+4 } ?? 0
            number?.draw(at:NSPoint(x:round(bounds.midX-(size.width+lead)/2),y:round(bounds.midY-(number?.size().height ?? 0)/2)))
            let box = NSRect(x:round(bounds.midX-size.width/2+lead/2),y:round(bounds.midY-size.height/2),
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

// Only the open card owns text views. Keep masked text in AppKit's backing
// storage too, so selection and accessibility cannot draw the original.
final class StickerText: NSTextView {
    private var source = NSAttributedString(string:"")
    var clipboard: NSPasteboard?
    convenience init(_ source:NSAttributedString, frame:NSRect) {
        self.init(frame:frame)
        self.source = source
        isEditable = false
        isSelectable = true
        isVerticallyResizable = false
        drawsBackground = false
        textContainerInset = .zero
        textContainer?.lineFragmentPadding = 0
        textContainer?.widthTracksTextView = true
        refresh()
    }
    func refresh() {
        let shown = StickerMask.shared.styled(source)
        if shown.string != string {
            setSelectedRange(NSRange(location:0,length:0))
            textStorage?.setAttributedString(shown)
        }
        toolTip = StickerMask.shared.text("Select text and press ⌘C to copy the original.")
    }
    override var needsPanelToBecomeKey: Bool { true }
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool { true }
    override func performKeyEquivalent(with event:NSEvent) -> Bool {
        guard window?.firstResponder === self,
              event.modifierFlags.intersection([.command,.shift,.control,.option]) == .command
              else { return super.performKeyEquivalent(with:event) }
        switch event.charactersIgnoringModifiers {
        case "c": copy(nil)
        case "a": selectAll(nil)
        default: return super.performKeyEquivalent(with:event)
        }
        return true
    }
    override func copy(_ sender:Any?) { _ = copyRange(selectedRange()) }
    func copyRange(_ range:NSRange) -> Bool {
        guard let value = StickerMask.shared.selection(in:source.string,shown:string,range:range)
            else { return false }
        let board = clipboard ?? .general
        board.clearContents()
        return board.setString(value,forType:.string)
    }
}

final class StickerCard {
    static func creationLabel(_ seconds: Int64?) -> String? {
        guard let seconds = seconds, (1...253402300799).contains(seconds) else { return nil }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier:"en_US_POSIX")
        formatter.timeZone = TimeZone(identifier:"Asia/Tokyo")
        formatter.dateFormat = "MM/dd HH:mm"
        return formatter.string(from:Date(timeIntervalSince1970:Double(seconds)))
    }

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
    private(set) var detail: NSAttributedString?
    private var detailHeight: CGFloat
    private let pick: StickerPick?
    private let shorter: (text:NSAttributedString?,height:CGFloat)
    private let command: NSAttributedString?
    private let codeBox: NSRect
    private(set) var labels = [StickerText]()
    let collapsed: CGFloat
    let headingWidth: CGFloat
    // A card from another computer offers its choices once a reply can be sent. Until then they are plain text.
    var peerEditor = false {
        didSet {
            guard peerEditor, !oldValue, forwarded, pick != nil else { return }
            let shift = shorter.height-detailHeight
            detail = shorter.text
            detailHeight = shorter.height
            replyY += shift
            for button in actions + [attachment,vault].compactMap({ $0 }) { button.setFrameOrigin(NSPoint(x:button.frame.minX,y:button.frame.minY+shift)) }
        }
    }
    var choices: StickerPick? { forwarded && !peerEditor ? nil : pick }
    private(set) var replyY: CGFloat
    var extra: CGFloat { replyY - collapsed + (forwarded && !peerEditor ? 0 : reply?.frame.height ?? StickerReply.minimum) + (reply?.pick == nil ? 12 : 2) - (forwarded && !peerEditor ? 10 : 0) }
    var maximumExtra: CGFloat { extra + (forwarded && !peerEditor ? 0 : StickerReply.maximum - StickerReply.minimum) }
    let actions: [StickerAction]
    // Beside the file. It shows once the cockpit finds the file in an Obsidian vault of this Mac.
    let vault: StickerAction?
    var inVault = false {
        didSet {
            guard let vault, inVault != oldValue else { return }
            let file = attachment ?? actions[1]
            file.setFrameSize(NSSize(width:vault.frame.maxX-file.frame.minX-(inVault ? 38 : 0),height:32))
            showVault()
        }
    }
    func showVault() {
        vault?.isHidden = !inVault || reveal == 0
        vault?.alphaValue = reveal
        attachment?.isHidden = !offered || reveal == 0
        attachment?.alphaValue = reveal
    }
    // Beside Reader on a card from another computer. It shows once the cockpit finds a file.
    let attachment: StickerAction?
    private var offered = false
    func offer(_ name:String?) {
        guard let attachment else { return }
        offered = name != nil
        if let name { attachment.title = name + "  ↗" }
        attachment.setAccessibilityLabel(StickerMask.shared.text(attachment.title))
        attachment.needsDisplay = true
        showVault()
    }
    var reply: StickerReply?
    let humanWait: Bool
    var expanded = false
    var reveal: CGFloat = 0

    // A single, explicit shell prompt works through the existing one-line
    // detail field in both Mail and the CLI. Never infer code from prose.
    static func splitDetail(_ detail:String?) -> (String?,String?) {
        guard let detail else { return (nil,nil) }
        if detail.hasPrefix("$ "), !detail.dropFirst(2).allSatisfy(\.isWhitespace) {
            return (nil,String(detail.dropFirst(2)))
        }
        if detail.hasSuffix("`"), let tag = detail.range(of:"`$ ",options:.backwards) {
            let code = detail[tag.upperBound...].dropLast()
            let prefix = detail[..<tag.lowerBound].trimmingCharacters(in:.whitespaces)
            if !code.contains("`"), !code.allSatisfy(\.isWhitespace) {
                return (prefix.isEmpty ? nil : prefix,String(code))
            }
        }
        return (detail,nil)
    }

    init(note: Note, width: CGFloat, face: StickerIdentity, agent: String) {
        self.face = face
        forwarded = note.forwardedFrom != nil
        humanWait = StickerReply.isHumanWait(note.sync?.key.request_id ?? note.id)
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
        if let stamp = Self.creationLabel(note.created) {
            name.append(text("\n" + stamp,12,0.75))
        }
        heading = name
        headingWidth = width - (forwarded ? 112 : 144)
        questionY = max(38, height(name,headingWidth)+16)
        question = text(note.text,15,1)
        let offer = StickerPick(note.detail)
        let before = offer.flatMap { $0.before.isEmpty ? nil : text($0.before,14,0.82) }
        shorter = (before,before.map { height($0,width-36)+14 } ?? 0)
        let (description,code) = Self.splitDetail(forwarded ? note.detail : offer?.before ?? note.detail)
        pick = forwarded && code != nil ? nil : offer
        detail = description.flatMap { $0.isEmpty ? nil : text($0,14,0.82) }
        collapsed = max(80, height(question,width-112)+questionY+17)
        detailHeight = detail.map { height($0,width-36)+14 } ?? 0
        var rowY = collapsed+detailHeight+11
        command = code.map { NSAttributedString(string:$0,attributes:[
            .font:NSFont.monospacedSystemFont(ofSize:14,weight:.medium),
            .paragraphStyle:paragraph,.foregroundColor:NSColor.white]) }
        if let command {
            codeBox = NSRect(x:18,y:rowY,width:width-36,height:max(44,height(command,width-115)+26))
            rowY += codeBox.height+12
        } else { codeBox = .zero }
        let reader = StickerAction("")
        if forwarded {
            reader.frame = NSRect(x:18,y:rowY,width:118,height:32)
        } else {
            reader.frame = NSRect(x:width-66,y:4,width:32,height:32)
            reader.symbol("book",help:"Open Reader")
        }
        var buttons = [reader], gem: StickerAction?
        if let path = note.file {
            let button = StickerAction((path as NSString).lastPathComponent + "  ↗")
            button.hint = "Open the file in ORRERY"
            button.frame = NSRect(x:18,y:rowY,width:width-36,height:32)
            buttons.append(button)
        }
        let remoteFile = forwarded && note.sync != nil
        if remoteFile || !forwarded && note.file?.lowercased().hasSuffix(".md") == true {
            let open = StickerAction("Open in Obsidian")
            open.gem()
            open.frame = NSRect(x:width-50,y:rowY,width:32,height:32)
            open.isHidden = true
            gem = open
        }
        if command != nil {
            let button = StickerAction("Copy command")
            button.frame = NSRect(x:codeBox.maxX-38,y:codeBox.minY+5,width:34,height:34)
            buttons.append(button)
        }
        replyY = rowY + (forwarded || note.file != nil ? 42 : 0)
        actions = buttons
        vault = gem
        attachment = remoteFile ? StickerAction("Attachment  ↗") : nil
        attachment?.hint = "Open the file in ORRERY"
        attachment?.frame = NSRect(x:144,y:rowY,width:width-162,height:32)
        attachment?.isHidden = true
        for button in buttons { button.isHidden = true }
    }

    func updateSelection(in view:NSView) {
        labels.forEach { $0.removeFromSuperview() }
        labels.removeAll()
        guard expanded else { return }
        let w = view.bounds.width
        labels.append(StickerText(question,frame:NSRect(x:76,y:questionY,width:w-112,height:collapsed-questionY-6)))
        if let detail {
            labels.append(StickerText(detail,frame:NSRect(x:18,y:collapsed+10,width:w-36,height:detailHeight-5)))
        }
        if let command, let button = actions.last {
            let line = StickerText(command,frame:NSRect(x:49,y:codeBox.minY+13,width:w-115,height:codeBox.height-18))
            labels.append(line)
            button.symbol("doc.on.doc",help:"Copy original command without the prompt or a newline")
            button.invoke = { [weak line, weak button] in
                guard let line, line.superview != nil, let button, !button.isHidden,
                      line.copyRange(NSRange(location:0,length:line.string.utf16.count)) else { return }
                button.symbol("checkmark",help:"Copied. Click to copy again.")
                button.needsDisplay = true
            }
        }
        for label in labels { view.addSubview(label) }
    }

    func draw(in bounds:NSRect, accent:NSColor) {
        face.draw(accent:accent)
        if !expanded {
            StickerMask.shared.styled(question).draw(with:NSRect(x:76,y:questionY,width:bounds.width-112,height:collapsed-questionY-2),
                          options:[.usesLineFragmentOrigin,.usesFontLeading])
        }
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
        if command != nil {
            let box = NSBezierPath(roundedRect:codeBox.insetBy(dx:0.5,dy:0.5),xRadius:10,yRadius:10)
            NSColor(srgbRed:0.06,green:0.08,blue:0.12,alpha:reveal).setFill()
            box.fill()
            NSColor.white.withAlphaComponent(0.16*reveal).setStroke()
            box.stroke()
            ("$" as NSString).draw(at:NSPoint(x:codeBox.minX+12,y:codeBox.minY+13),withAttributes:[
                .font:NSFont.monospacedSystemFont(ofSize:14,weight:.medium),
                .foregroundColor:Ink.mint.color.withAlphaComponent(reveal)])
        }
    }
}

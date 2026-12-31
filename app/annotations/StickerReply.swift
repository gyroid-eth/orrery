import AppKit
import CryptoKit

// The terminal that held the sender's name when its sticker arrived, read once
// from tmux without the app. A creation time alone proves nothing: an older
// session can take over the name later. The tmux session ID never moves.
enum StickerTerminal {
    static let programs = ["/opt/homebrew/bin/tmux","/usr/local/bin/tmux","/opt/local/bin/tmux","/usr/bin/tmux"]
    static let format = "#{session_name}|#{session_id}|#{session_created}|#{pane_id}"
    static var find: (String, @escaping (String?) -> Void) -> Void = { agent, done in
        DispatchQueue.global(qos:.userInitiated).async {
            let found = read(agent)
            DispatchQueue.main.async { done(found) }
        }
    }

    static func read(_ agent:String, arguments:[String] = []) -> String? {
        guard let program = programs.first(where:FileManager.default.isExecutableFile) else { return nil }
        let task = Process(), pipe = Pipe()
        task.executableURL = URL(fileURLWithPath:program)
        task.arguments = arguments + ["list-panes","-a","-F",format]
        // The list may have been started inside another tmux server.
        task.environment = ProcessInfo.processInfo.environment.filter { $0.key != "TMUX" }
        task.standardInput = FileHandle.nullDevice
        task.standardOutput = pipe
        task.standardError = FileHandle.nullDevice
        guard (try? task.run()) != nil else { return nil }
        let limit = DispatchWorkItem { task.terminate() }
        DispatchQueue.global().asyncAfter(deadline:.now()+2,execute:limit)
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        limit.cancel()
        guard task.terminationStatus == 0 else { return nil }
        return parse(String(decoding:data,as:UTF8.self),agent)
    }

    // A split session has no single destination, as in the cockpit.
    static func parse(_ listing:String, _ agent:String) -> String? {
        let rows = listing.split(separator:"\n").filter { $0.hasPrefix(agent + "|") }
        guard rows.count == 1, rows[0].split(separator:"|").count == 4 else { return nil }
        return String(rows[0])
    }

    // route: name, Mail instance, Mail ID, created, program, pane, session, created
    static func matches(_ terminal:String?, _ route:String) -> Bool {
        guard let terminal,
              let fields = try? JSONSerialization.jsonObject(with:Data(route.utf8)) as? [Any], fields.count == 8,
              let name = fields[0] as? String, let created = fields[3] as? Int, let start = fields[7] as? Int,
              let pane = fields[5] as? String, let session = fields[6] as? String else { return false }
        return start == created && terminal == "\(name)|\(session)|\(created)|\(pane)"
    }
}

// Each batch pins its local agent on the first successful lookup.
// Only the editor can supply text or file paths. No fields in a Note
// can populate an answer or press Send.
final class StickerReplies {
    typealias Completion = ([String:String]) -> Void
    let agent: String
    private(set) var route: String?
    private let restored: Bool
    private var attempted = false
    private var refused = false
    var terminal: String?
    var unverified: Bool { (restored || attempted) && !ready }
    let peerRequest: String?
    let peerQuestion: String?
    // A cockpit that can send files to another computer says so with the pin.
    private(set) var takesFiles: Bool
    // Why the last reply was refused, in the cockpit's words.
    private(set) var reason: String?
    private var destinationFields: [String:Any] {
        if let peerRequest, let peerQuestion {
            return ["peerSender":agent,"requestId":peerRequest,"question":peerQuestion]
        }
        return ["session":agent]
    }
    private var pin: String?
    private var socketPath: String?
    var receiver: () -> String? = StickerLink.receiver
    var exchange: (String, [String:Any], @escaping Completion) -> Void = StickerReplies.exchangeRequest
    var updated: ((NSImage?) -> Void)?
    var ready: Bool { pin != nil }
    private(set) var needsCutover = false
    init(_ agent:String, restored:Bool = false, route:String? = nil, peer:Note? = nil) {
        self.peerRequest = peer?.id
        self.peerQuestion = peer?.text
        self.takesFiles = peer == nil
        self.agent = agent
        self.restored = restored
        self.route = route
    }

    // Say what the person can do about it, not only that it failed.
    var blocked: String? {
        guard !ready else { return nil }
        guard restored || attempted else { return "Replies unavailable" }
        guard !refused, route != nil || terminal != nil else { return "Sender unconfirmed. Answer in its terminal." }
        if socketPath != nil { return "Checking the sender…" }
        return receiver() == nil ? "Open ORRERY, then click here to reply" : "Sender not ready. Click here to retry."
    }

    // Only when a person opens the card or clicks its editor.
    func retryIfNeeded() {
        // A path is retained during lookup and after binding. Never re-pin a draft.
        guard peerRequest == nil, restored || attempted, route != nil || terminal != nil,
              socketPath == nil, !needsCutover, let path = receiver() else { return }
        lookup(path,late:true)
    }

    func bind(_ path:String?) {
        // Only the delivery probe may establish identity from a name.
        guard socketPath == nil, restored ? route != nil : !attempted else { return }
        attempted = true
        guard let path else { return }
        lookup(path,late:restored)
    }

    private func lookup(_ path:String, late:Bool) {
        let destination = (path as NSString).deletingPathExtension + ".reply"
        socketPath = destination
        refused = false
        exchange(destination, destinationFields) { [weak self] response in
            guard let self else { return }
            self.needsCutover = response["status"] == "cutover"
            guard response["status"] == "ready", let key = response["pin"],
                  let route = response["route"], !route.isEmpty,
                  key == route || key.hasPrefix(route + ":"),
                  !late || self.sender(route) else {
                self.refused = response["status"] == "ready"
                self.socketPath = nil
                self.updated?(nil)
                return
            }
            self.route = route
            self.takesFiles = self.peerRequest == nil || response["attachments"] == "1"
            self.pin = key
            self.updated?(response["face"].flatMap { Data(base64Encoded:$0) }.flatMap(NSImage.init(data:)))
        }
    }

    // A name looked up after delivery may belong to another agent by now.
    private func sender(_ current:String) -> Bool {
        route.map { $0 == current } ?? StickerTerminal.matches(terminal,current)
    }

    func send(_ question:String, text:String, files:[[String:String]], completion:@escaping (String)->Void) {
        reason = nil
        guard takesFiles || files.isEmpty else { completion("invalid"); return }
        guard let pin, let socketPath else { completion("unavailable"); return }
        guard let path = receiver() else { completion("unavailable"); return }
        let destination = (path as NSString).deletingPathExtension + ".reply"
        func submit() {
            var fields = destinationFields
            fields["pin"] = pin
            fields["text"] = text
            fields["files"] = files
            fields["question"] = peerQuestion ?? question
            exchange(destination, fields) { [weak self] in
                self?.reason = $0["reason"]
                completion($0["status"] ?? "unknown")
            }
        }
        if destination == socketPath { submit(); return }

        // Probe a restarted cockpit without sending the draft.
        exchange(destination, destinationFields) { response in
            guard response["status"] == "ready", let fresh = response["pin"] else {
                // No draft was sent. Only an uncertain submit must lock the editor.
                completion("unavailable"); return
            }
            // The connection signature can change across restarts. Never replace
            // the original pin: cockpit rechecks its full tmux identity on submit.
            guard let route = response["route"], !route.isEmpty,
                  fresh == route || fresh.hasPrefix(route + ":"),
                  pin == route || pin.hasPrefix(route + ":") else {
                completion("changed"); return
            }
            self.socketPath = destination
            submit()
        }
    }

    private static func exchangeRequest(_ path:String, _ fields:[String:Any], _ completion:@escaping Completion) {
        var payload = fields
        payload["nonce"] = UUID().uuidString.replacingOccurrences(of:"-",with:"")
        guard let data = try? JSONSerialization.data(withJSONObject:payload), data.count <= 65536 else {
            completion(["status":"invalid"]); return
        }
        DispatchQueue.global(qos:.userInitiated).async {
            let response = request(path,data)
            DispatchQueue.main.async { completion(response) }
        }
    }

    static func syncKeyTag(_ key:StickerSync.Key) -> String {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys]
        guard let data = try? encoder.encode(key) else { return "unknown" }
        return SHA256.hash(data:data).prefix(4).map { String(format:"%02x",$0) }.joined()
    }

    // Use the same executable-checked socket as replies. Never send a draft
    // or a display name as part of a ledger operation.
    static func sync(_ metadata:StickerSync, _ action:String, operation:String? = nil, seconds:Int = 10) -> String {
        guard metadata.valid, let path = StickerLink.receiver(),
              let encoded = try? JSONEncoder().encode(metadata),
              let raw = String(data:encoded,encoding:.utf8) else { return "unknown" }
        var fields = ["nonce":UUID().uuidString.replacingOccurrences(of:"-",with:""),
                      "action":action,"sync":raw]
        fields["operation_id"] = operation
        guard let data = try? JSONEncoder().encode(fields) else { return "unknown" }
        let tag = syncKeyTag(metadata.key)
        return request((path as NSString).deletingPathExtension + ".reply",data,
                       seconds:seconds,
                       trace:(tag:tag,action:action))["status"] ?? "unknown"
    }

    // Whether a vault on this Mac holds the note, or open it there. The cockpit knows the vaults and the setting.
    static func note(_ file:String, open:Bool, completion:@escaping (String)->Void) {
        guard let path = StickerLink.receiver() else { completion("unavailable"); return }
        exchangeRequest((path as NSString).deletingPathExtension + ".reply",["note":file,"open":open]) {
            completion($0["status"] ?? "unknown")
        }
    }

    // Local cards already carry the file. Peer cards ask the cockpit for it by ledger key.
    static func attachment(_ note:Note, sender:String?, open:Bool, completion:@escaping Completion) {
        guard let path = StickerLink.receiver() else { completion(["status":"unavailable"]); return }
        let socket = (path as NSString).deletingPathExtension + ".reply"
        if open, let file = note.file, note.forwardedFrom == nil {
            var request = ["file":file,"open":"preview"]
            request["session"] = sender
            request["senderId"] = note.sync.map { String($0.key.sender_id) }
            exchangeRequest(socket,request,completion)
            return
        }
        guard let peer = note.forwardedFrom, let sync = note.sync,
              let raw = try? JSONEncoder().encode(sync) else { completion(["status":"none"]); return }
        exchangeRequest(socket,["attachment":String(decoding:raw,as:UTF8.self),"peerSender":peer,"open":open],completion)
    }

    var voiceRoute: [String]? {
        guard let pin, let socketPath, let path = receiver(),
              (path as NSString).deletingPathExtension + ".reply" == socketPath else { return nil }
        return [(path as NSString).deletingPathExtension + ".voice", pin]
    }

    static func connectEditor(_ path:String, seconds:Int) -> Int32? {
        guard let pid = Int32(((path as NSString).lastPathComponent as NSString).deletingPathExtension),
              let app = NSRunningApplication(processIdentifier:pid),
              app.bundleIdentifier == "com.orrery.app", app.executableURL?.lastPathComponent == "orrery"
              else { return nil }
        let fd = socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { return nil }
        var accepted = false
        defer { if !accepted { close(fd) } }
        var flag:Int32 = 1, timeout = timeval(tv_sec:seconds,tv_usec:0)
        guard setsockopt(fd,SOL_SOCKET,SO_NOSIGPIPE,&flag,4) == 0,
              setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,socklen_t(MemoryLayout<timeval>.size)) == 0,
              setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,socklen_t(MemoryLayout<timeval>.size)) == 0
              else { return nil }
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        let raw = Array(path.utf8) + [0]
        guard raw.count <= MemoryLayout.size(ofValue:address.sun_path) else { return nil }
        withUnsafeMutableBytes(of:&address.sun_path) { $0.copyBytes(from:raw) }
        let connected = withUnsafePointer(to:&address) { p in
            p.withMemoryRebound(to:sockaddr.self,capacity:1) {
                connect(fd,$0,socklen_t(MemoryLayout<sockaddr_un>.size)) == 0
            }
        }
        var peer:pid_t = 0, size = socklen_t(MemoryLayout<pid_t>.size)
        guard connected, getsockopt(fd,SOL_LOCAL,LOCAL_PEERPID,&peer,&size) == 0, peer == pid else { return nil }
        if path.hasSuffix(".voice") {
            var uid:uid_t = 0, gid:gid_t = 0
            let main = Bundle.main.bundleURL.deletingLastPathComponent().deletingLastPathComponent()
                .appendingPathComponent("MacOS/orrery")
            guard getpeereid(fd,&uid,&gid) == 0, uid == geteuid(),
                  app.executableURL?.resolvingSymlinksInPath().path == main.resolvingSymlinksInPath().path else { return nil }
        }
        accepted = true
        return fd
    }

    private static func request(_ path:String, _ data:Data, seconds:Int = 32,
                                trace:(tag:String,action:String)? = nil) -> [String:String] {
        let started = DispatchTime.now().uptimeNanoseconds
        let offline = ["status":"unavailable"]
        guard let fd = connectEditor(path, seconds:seconds) else { return offline }
        defer { close(fd) }
        let sent = data.withUnsafeBytes { Darwin.write(fd,$0.baseAddress,$0.count) }
        guard sent == data.count else { return offline }
        shutdown(fd,SHUT_WR)
        var bytes = Data(), buffer = [UInt8](repeating:0,count:1024)
        var readErrno: Int32 = 0
        while bytes.count <= 32768 {
            let count = read(fd,&buffer,buffer.count)
            if count < 0 { readErrno = errno; break }
            if count == 0 { break }
            bytes.append(contentsOf:buffer.prefix(count))
        }
        if let trace, readErrno != 0 {
            let ms = (DispatchTime.now().uptimeNanoseconds - started) / 1_000_000
            let reason = (readErrno == EAGAIN || readErrno == EWOULDBLOCK) ? "timeout" : "err-\(readErrno)"
            NSLog("[orrery sticker] {\"stage\":\"helper-sync-read\",\"key\":\"%@\",\"action\":\"%@\",\"result\":\"%@\",\"ms\":%llu}",
                  trace.tag, trace.action, reason, ms)
        }
        return (try? JSONDecoder().decode([String:String].self, from:bytes)) ?? ["status":"unknown"]
    }
}

final class ReplyText: NSTextView {
    var submit: (() -> Void)?
    var clicked: (() -> Void)?
    override func mouseDown(with event:NSEvent) {
        clicked?()
        super.mouseDown(with:event)
    }
    // Keep the actual text storage for editing, IME, copy and submit.
    var displayText: String { StickerMask.shared.text(string,draft:true) }
    override func draw(_ dirtyRect:NSRect) {
        let shown = displayText
        if shown == string { super.draw(dirtyRect); return }
        let padding = textContainer?.lineFragmentPadding ?? 0
        let frame = NSRect(x:textContainerOrigin.x+padding,y:textContainerOrigin.y,
                           width:bounds.width-2*padding,height:bounds.height)
        (shown as NSString).draw(with:frame,options:[.usesLineFragmentOrigin,.usesFontLeading],
            attributes:[.font:font ?? NSFont.systemFont(ofSize:14),.foregroundColor:NSColor.white])
    }
    override var needsPanelToBecomeKey: Bool { true }
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool { true }
    override func keyDown(with event:NSEvent) {
        // Check before AppKit interprets Return. The IME may clear marked text
        // during this very event, before insertNewline is dispatched.
        guard (event.keyCode == 36 || event.keyCode == 76),
              event.modifierFlags.intersection([.command,.option,.control,.shift]).isEmpty,
              !hasMarkedText() else { super.keyDown(with:event); return }
        if !event.isARepeat { submit?() }
    }
    override func performKeyEquivalent(with event:NSEvent) -> Bool {
        guard window?.firstResponder === self, event.modifierFlags.intersection([.command,.option,.control,.shift]) == .command,
              !hasMarkedText() else { return super.performKeyEquivalent(with:event) }
        switch event.charactersIgnoringModifiers {
        case "\r", "\u{3}": if !event.isARepeat { submit?() }
        case "a": selectAll(nil)
        case "c": copy(nil)
        case "v": pasteAsPlainText(nil)
        case "x": cut(nil)
        case "z": undoManager?.undo()
        default: return super.performKeyEquivalent(with:event)
        }
        return true
    }
}

final class StickerReply: NSView, NSTextViewDelegate {
    static func isHumanWait(_ id: String) -> Bool {
        id.range(of:#"\Ahw-[0-9a-f]{16}\z"#,options:.regularExpression) != nil
    }
    static let minimum: CGFloat = 52
    // Three rows of files, up to ~four lines of text, and a delivery status.
    static let maximum: CGFloat = minimum + 100 + 60 + 20
    let input = ReplyText()
    // OK sits left of the field, apart from the arrow.
    private let lead: CGFloat
    // The words start beside the paperclip, or in its place where files cannot go.
    var words: CGFloat { lead + (channel.takesFiles ? 41 : 9) }
    // With choices or an approval-wait sticker, OK steps aside.
    let pick: StickerPick?
    let noOK: Bool
    private(set) var choices = [StickerChoice]()
    private(set) var picked = Set<String>()
    let also = NSTextField(labelWithString:"")
    private var fieldTop: CGFloat = 0
    let ok = StickerAction("OK")
    private let mic = StickerAction("Dictate reply")
    private let discard = StickerAction("Cancel dictation")
    private var voice:StickerDictation?
    private var revision = 0
    private var progress = ""

    func cancelVoice() { voice?.cancel() }
    func mayLeave() -> Bool {
        guard let take = voice else { return true }
        let alert = NSAlert()
        alert.messageText = "Keep your voice reply?"
        alert.addButton(withTitle:"Continue")
        alert.addButton(withTitle:"Stop and keep draft").isEnabled = take.recording
        alert.addButton(withTitle:"Discard recording")
        let result = alert.runModal()
        guard voice === take else { return false }
        if result == .alertSecondButtonReturn { take.stop() }
        if result == .alertThirdButtonReturn { take.cancel(); return true }
        return false
    }
    private func dictate() {
        if let voice { voice.stop(); return }
        guard !locked, !picking, !isHidden, StickerMask.shared.allowsVoice,
              Bundle.main.object(forInfoDictionaryKey:"NSMicrophoneUsageDescription") != nil,
              let route = channel.voiceRoute else { refresh("Voice unavailable. Check Cockpit."); return }
        guard !input.hasMarkedText() else { refresh("Finish composing first."); return }
        let at = input.selectedRange().location, generation = revision, draft = input.string
        let take = StickerDictation()
        voice = take
        take.changed = { [weak self,weak take] message in
            guard let self, let take, self.voice === take else { return }
            self.progress = message
            self.refresh()
        }
        take.completed = { [weak self,weak take] error,text in
            guard let self, let take, self.voice === take else { return }
            self.voice = nil
            self.refresh(error)
            guard let text, StickerMask.shared.allowsVoice else { return }
            guard !self.isHidden, self.window?.isVisible == true, self.input.isEditable,
                  !self.input.hasMarkedText(), self.channel.voiceRoute == route,
                  generation == self.revision, draft == self.input.string, at <= (draft as NSString).length
                  else { self.refresh("Reply changed. Draft kept."); return }
            guard self.answer.utf8.count + text.utf8.count <= 32768 else {
                self.refresh("Reply too long. Draft kept."); return
            }
            self.window?.makeFirstResponder(self.input)
            self.input.insertText(text,replacementRange:NSRange(location:at,length:0))
            self.refresh()
        }
        take.changed?("Starting microphone…")
        take.start(route[0])
    }
    let send = StickerAction("Send reply")
    let attach = StickerAction("Attach files")
    private(set) var removeButtons = [StickerAction]()
    private let files = NSView()
    private let status = NSTextField(labelWithString:"")
    private var messageText = ""
    private let channel: StickerReplies
    private let question: String
    private var selectedFiles = [[String:String]]() { didSet { if selectedFiles != oldValue { updateFiles() } } }
    var paths: [String] { selectedFiles.compactMap { $0["path"] } }
    private(set) var locked = false
    var persistLock: ((Bool) -> Bool)?
    func unconfirmed() {
        locked = true
        refresh("Delivery unconfirmed. Check the terminal.")
    }
    var accepted: (() -> Void)?
    var resized: (() -> Void)?
    var hasDraft: Bool { !input.string.isEmpty || !selectedFiles.isEmpty || picking || !picked.isEmpty }
    private var picking = false
    override var isFlipped: Bool { true }
    override var needsPanelToBecomeKey: Bool { true }
    override func acceptsFirstMouse(for event:NSEvent?) -> Bool { true }
    override func mouseDown(with event:NSEvent) {
        if !locked { window?.makeFirstResponder(input) }
        retry()
    }
    func retry() {
        guard !locked, !channel.ready else { return }
        channel.retryIfNeeded()
        refresh()
    }
    override func mouseUp(with event:NSEvent) {}

    init(frame:NSRect, channel:StickerReplies, question:String, pick:StickerPick? = nil, noOK:Bool = false) {
        self.pick = pick
        self.noOK = noOK || pick != nil
        lead = self.noOK ? 0 : 56
        self.channel = channel
        self.question = question
        super.init(frame:frame)
        let w = frame.width
        status.frame = NSRect(x:0,y:0,width:w-2,height:18)
        status.font = .systemFont(ofSize:12,weight:.semibold)
        status.lineBreakMode = .byTruncatingMiddle
        addSubview(status)
        addSubview(files)
        let scroll = NSScrollView(frame:NSRect(x:words,y:16,width:w-words-47,height:20))
        scroll.drawsBackground = false
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.scrollerStyle = .overlay
        input.frame = scroll.contentView.bounds
        input.isRichText = false
        input.importsGraphics = false
        input.allowsUndo = true
        input.drawsBackground = false
        input.font = .systemFont(ofSize:14)
        input.textColor = .white
        input.insertionPointColor = .white
        input.isAutomaticQuoteSubstitutionEnabled = false
        input.isAutomaticDashSubstitutionEnabled = false
        input.isVerticallyResizable = true
        input.isHorizontallyResizable = false
        input.autoresizingMask = [.width]
        input.textContainer?.widthTracksTextView = true
        input.textContainer?.containerSize = NSSize(width:input.frame.width,height:CGFloat.greatestFiniteMagnitude)
        input.delegate = self
        input.setAccessibilityLabel(StickerMask.shared.text("Reply to " + channel.agent))
        input.toolTip = StickerMask.shared.text("Return or ⌘↵ to send. Shift+Return for a new line.")
        scroll.documentView = input
        addSubview(scroll)
        send.isSend = true
        attach.symbol("paperclip", help:"Attach up to five files")
        send.symbol("arrow.up", help:"Send reply (Return or ⌘↵)")
        send.setAccessibilityLabel(StickerMask.shared.text("Send reply to " + channel.agent))
        ok.isOK = true
        ok.hint = "Reply OK"
        ok.setAccessibilityLabel(StickerMask.shared.text("Reply OK to " + channel.agent))
        input.allowsUndo = true
        mic.invoke = { [weak self] in self?.dictate() }
        discard.symbol("xmark",help:"Cancel dictation")
        discard.invoke = { [weak self] in self?.cancelVoice() }
        for button in [ok,attach,send,mic,discard] { addSubview(button) }
        ok.isHidden = self.noOK
        also.font = .systemFont(ofSize:12)
        also.textColor = .white
        also.isHidden = true
        addSubview(also)
        for word in pick?.list ?? [] {
            let choice = StickerChoice(word,many:pick?.many == true)
            choice.invoke = { [weak self] in self?.choose(word) }
            choices.append(choice)
            addSubview(choice)
        }
        ok.invoke = { [weak self] in
            // A double click may have opened this card, or answered the one before.
            let event = NSApp?.currentEvent
            guard let self, self.ok.isEnabled, event?.type != .leftMouseUp || event?.clickCount == 1 else { return }
            self.input.string = "OK"
            self.refresh()
            self.submit()
        }
        attach.invoke = { [weak self] in self?.chooseFiles() }
        send.invoke = { [weak self] in self?.submit() }
        input.submit = send.invoke
        input.clicked = { [weak self] in self?.retry() }
        refresh()
    }
    required init?(coder:NSCoder) { nil }

    private func choose(_ word:String) {
        guard let pick, !locked, !picking, channel.ready else { return }
        if pick.many {
            if picked.remove(word) == nil { picked.insert(word) }
            refresh()
            return
        }
        // A double click may have opened this card, or answered the one before.
        let event = NSApp?.currentEvent
        guard event?.type != .leftMouseUp || event?.clickCount == 1 else { return }
        submit(word)
    }
    // Chosen words go first, one to a line, then what was written.
    private var answer: String {
        let words = pick?.list.filter(picked.contains) ?? []
        if words.isEmpty { return input.string }
        let note = input.string.trimmingCharacters(in:.whitespacesAndNewlines)
        return words.joined(separator:"\n") + (note.isEmpty ? "" : "\n\n" + note)
    }

    // The status line goes above a field. Below a sheet its room is always there: a failure must not move the choices under
    // the pointer, nor the whole sticker when it stands on the bottom of the screen.
    private var above: CGFloat { status.isHidden || pick != nil ? 0 : 20 }
    private var below: CGFloat { pick == nil ? 0 : 20 }

    override func draw(_ dirtyRect:NSRect) {
        if channel.needsCutover { return }
        let inset = above
        let rect = NSRect(x:lead+0.5,y:inset+0.5,width:bounds.width-lead-1,height:bounds.height-1-inset-below)
        let radius: CGFloat = pick == nil ? 23 : 15
        let box = NSBezierPath(roundedRect:rect,xRadius:radius,yRadius:radius)
        let field = NSColor(srgbRed:0.092,green:0.123,blue:0.168,alpha:1)
        if pick == nil {
            field.setFill()
            box.fill()
            NSColor.white.withAlphaComponent(0.17).setStroke()
        } else {
            NSGraphicsContext.saveGraphicsState()
            box.addClip()
            StickerChoice.amber.withAlphaComponent(0.06).setFill()
            rect.fill(using:.sourceOver)
            field.setFill()
            NSRect(x:0,y:fieldTop,width:bounds.width,height:bounds.height-below-fieldTop).fill()
            for choice in choices {
                if let wash = choice.wash { wash.setFill(); choice.frame.fill(using:.sourceOver) }
                NSColor.white.withAlphaComponent(0.13).setFill()
                NSRect(x:0,y:choice.frame.maxY-1,width:bounds.width,height:1).fill(using:.sourceOver)
            }
            NSGraphicsContext.restoreGraphicsState()
            StickerChoice.amber.withAlphaComponent(0.50).setStroke()
        }
        box.stroke()
        if input.string.isEmpty && !locked, let font = input.font {
            (StickerMask.shared.text("Write a reply") as NSString).draw(at:NSPoint(x:words+5,y:bounds.height-below-35),
                withAttributes:[.font:font, .foregroundColor:NSColor.white.withAlphaComponent(0.5)])
        }
    }
    private func fitContent() {
        guard let scroll = input.enclosingScrollView, let layout = input.layoutManager,
              let text = input.textContainer else { return }
        layout.ensureLayout(for:text)
        let end = max(layout.usedRect(for:text).maxY,layout.extraLineFragmentRect.maxY)
        let lines = min(80,max(20,ceil(end)))
        var top = above
        for choice in choices {
            let tall = choice.height(for:bounds.width)
            choice.frame = NSRect(x:0,y:top,width:bounds.width,height:tall)
            top += tall
        }
        fieldTop = top
        if !also.isHidden {
            also.frame = NSRect(x:12,y:top+8,width:bounds.width-24,height:16)
            top += 24
        }
        let wide: CGFloat = send.count > 0 ? 54 : 38
        let offset = top + (selectedFiles.isEmpty ? 0 : files.frame.height + 10)
        let h = Self.minimum + offset + lines - 20
        let resizedEditor = h+below != frame.height
        if resizedEditor { setFrameSize(NSSize(width:bounds.width,height:h+below)) }
        if pick != nil { status.setFrameOrigin(NSPoint(x:0,y:h+2)) }
        files.setFrameOrigin(NSPoint(x:lead+14,y:top+11))
        ok.frame = NSRect(x:0,y:h-Self.minimum,width:48,height:Self.minimum)
        attach.frame = NSRect(x:lead+5,y:h-45,width:38,height:38)
        send.frame = NSRect(x:bounds.width-7-wide,y:h-45,width:wide,height:38)
        discard.frame = send.frame
        mic.frame = NSRect(x:send.frame.minX-34,y:h-45,width:34,height:38)
        let frame = NSRect(x:words,y:offset+16,width:bounds.width-words-9-wide-(mic.isHidden ? 0 : 34),height:lines)
        if scroll.frame != frame {
            scroll.frame = frame
            input.scrollRangeToVisible(input.selectedRange())
        }
        if resizedEditor { resized?() }
    }
    func textDidChange(_ notification:Notification) {
        revision += 1
        input.needsDisplay = true
        refresh()
    }
    func redrawLabels() {
        if !StickerMask.shared.allowsVoice { cancelVoice() }
        mic.isEnabled = StickerMask.shared.allowsVoice && channel.ready && !locked && !picking && (voice?.recording ?? true)
        let mask = StickerMask.shared
        input.toolTip = mask.text("Return or ⌘↵ to send. Shift+Return for a new line.")
        attach.refreshHint()
        send.refreshHint()
        ok.refreshHint()
        ok.setAccessibilityLabel(mask.text("Reply OK to " + channel.agent))
        input.setAccessibilityLabel(mask.text("Reply to " + channel.agent))
        let what = send.count > 0 ? "Send \(send.count) choice\(send.count > 1 ? "s" : "")" : "Send reply"
        send.setAccessibilityLabel(mask.text(what + " to " + channel.agent))
        also.stringValue = mask.text("Sends with your note")
        choices.forEach { $0.refreshLabel() }
        status.stringValue = mask.text(messageText)
        status.toolTip = status.stringValue
        if !selectedFiles.isEmpty { updateFiles() }
        for button in removeButtons { button.isEnabled = !locked && !picking }
        input.needsDisplay = true
        needsDisplay = true
    }
    func refresh(_ message:String? = nil) {
        if locked && message == nil { return }
        let message = voice == nil ? message : progress
        mic.isHidden = channel.needsCutover || !channel.ready
        discard.isHidden = voice == nil
        send.isHidden = voice != nil
        let label = voice == nil ? "Dictate reply" : voice?.recording == true ? "Stop dictation" : progress
        mic.symbol(voice == nil ? "mic" : voice?.recording == true ? "stop.fill" : "ellipsis",help:label)
        mic.setAccessibilityLabel(label)
        mic.needsDisplay = true
        mic.isEnabled = StickerMask.shared.allowsVoice && channel.ready && !locked && !picking && (voice?.recording ?? true)
        if channel.needsCutover {
            locked = true
            input.isEditable = false
            attach.isEnabled = false
            send.isEnabled = false
            ok.isEnabled = false
            choices.forEach { $0.isEnabled = false }
            for view in subviews { view.isHidden = view !== status }
            messageText = "Run the Mail cutover to enable replies."
            status.textColor = Ink.gold.color
            redrawLabels()
            status.setFrameOrigin(.zero)
            setFrameSize(NSSize(width:bounds.width,height:status.frame.height + (pick == nil ? 0 : 10)))
            resized?()
            return
        }
        let written = !selectedFiles.isEmpty || !input.string.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty
        let many = pick?.many == true
        let ready = channel.ready && !locked && !picking && (written || many && !picked.isEmpty)
        for choice in choices {
            choice.chosen = picked.contains(choice.word)
            choice.sent = locked && !picked.isEmpty
            choice.isEnabled = channel.ready && !locked && !picking
            choice.refreshLabel()
        }
        also.isHidden = pick == nil || many || !written
        also.stringValue = StickerMask.shared.text("Sends with your note")
        send.count = many ? picked.count : 0
        send.hint = send.count > 0 ? "Send \(send.count) choice\(send.count > 1 ? "s" : "") (Return or ⌘↵)" : "Send reply (Return or ⌘↵)"
        status.isHidden = channel.ready && message == nil
        messageText = message ?? channel.blocked ?? ""
        status.stringValue = StickerMask.shared.text(messageText)
        status.textColor = Ink.gold.color
        status.toolTip = status.stringValue
        send.isEnabled = ready
        // Only an empty reply can become OK, so written words and chosen files never mix with it.
        ok.isEnabled = !noOK && channel.ready && !locked && !picking && input.string.isEmpty && selectedFiles.isEmpty
        attach.isHidden = !channel.takesFiles
        attach.isEnabled = !attach.isHidden && !locked && !picking && selectedFiles.count < 5
        for button in removeButtons { button.isEnabled = !locked && !picking }
        input.isEditable = !locked && voice == nil
        if voice != nil {
            for button in [send,ok,attach] { button.isEnabled = false }
            choices.forEach { $0.isEnabled = false }
            removeButtons.forEach { $0.isEnabled = false }
        }
        fitContent()
        needsDisplay = true
    }

    private func chooseFiles() {
        guard channel.takesFiles, !locked, !picking, let window else { return }
        picking = true
        refresh()
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.prompt = "Attach"
        panel.beginSheetModal(for:window) { [weak self] result in
            guard let self else { return }
            self.picking = false
            self.addFiles(result == .OK ? panel.urls : [])
        }
    }
    func addFiles(_ urls:[URL]) {
        guard !locked else { return }
        var selected = selectedFiles
        for url in urls where !selected.contains(where: { $0["path"] == url.path }) {
            guard selected.count < 5 else { refresh("Choose up to five files"); return }
            var info = stat()
            guard url.isFileURL, lstat(url.path,&info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
                  info.st_size <= 50*1024*1024 else {
                refresh("Choose regular files up to 50 MiB each"); return
            }
            // Keep inode and nanosecond timestamps as text across JavaScript.
            let t = info.st_ctimespec
            let version = "\(info.st_dev):\(info.st_ino):\(info.st_size):\(t.tv_sec):\(t.tv_nsec)"
            selected.append(["path":url.path, "sourceVersion":version])
        }
        selectedFiles = selected
        refresh()
    }
    private func updateFiles() {
        files.subviews.forEach { $0.removeFromSuperview() }
        removeButtons.removeAll()
        let width = bounds.width-lead-28
        let paths = self.paths
        let rows = (paths.count+1)/2
        files.setFrameSize(NSSize(width:width,height:CGFloat(max(0,rows*32-6))))
        var x:CGFloat = 0
        for (index,path) in paths.enumerated() {
            if index.isMultiple(of:2) { x = 0 }
            let name = StickerMask.shared.text((path as NSString).lastPathComponent)
            let label = NSTextField(labelWithString:name)
            label.font = .systemFont(ofSize:12)
            label.textColor = .white
            label.lineBreakMode = .byTruncatingMiddle
            let w = min(paths.count == 1 ? width : (width-6)/2,ceil(label.intrinsicContentSize.width)+54)
            let chip = NSView(frame:NSRect(x:x,y:CGFloat(rows-1-index/2)*32,width:w,height:26))
            chip.toolTip = name
            chip.wantsLayer = true
            chip.layer?.cornerRadius = 7
            chip.layer?.backgroundColor = NSColor.white.withAlphaComponent(0.09).cgColor
            let icon = NSImageView(frame:NSRect(x:7,y:6,width:14,height:14))
            icon.image = NSImage(systemSymbolName:"doc.text",accessibilityDescription:nil)
            icon.contentTintColor = NSColor.white.withAlphaComponent(0.7)
            label.frame = NSRect(x:24,y:5,width:w-49,height:16)
            let remove = StickerAction("Remove " + name)
            remove.frame = NSRect(x:w-25,y:1,width:24,height:24)
            remove.symbol("xmark", help:"Remove " + name)
            remove.invoke = { [weak self] in
                guard let self, !self.locked, !self.picking else { return }
                self.selectedFiles.removeAll { $0["path"] == path }
                self.refresh()
            }
            removeButtons.append(remove)
            for view in [icon,label,remove] { chip.addSubview(view) }
            files.addSubview(chip)
            x += w + 6
        }
    }

    func submit(_ word:String? = nil) {
        guard voice == nil, !locked, !picking, !isHidden, !input.hasMarkedText(), word != nil || send.isEnabled else { return }
        guard persistLock?(true) != false else {
            refresh("Could not save. Reply not sent.")
            return
        }
        locked = true
        if let word { picked = [word] }
        refresh("Sending…")
        channel.send(question,text:answer,files:selectedFiles) { [weak self] status in
            guard let self else { return }
            switch status {
            case "accepted":
                self.input.string = ""
                self.selectedFiles = []
                self.picked = []
                self.accepted?()
            case "refused", "busy", "approval", "changed", "invalid", "unavailable", "cutover":
                guard self.persistLock?(false) != false else { self.unconfirmed(); return }
                self.locked = false
                if self.pick?.many != true { self.picked = [] }
                let reasons = ["busy":"Another message is being sent", "approval":"Review approval in Reader",
                               "changed":"Recipient changed. Check Reader.", "invalid":"Check the reply and files"]
                let retry = status == "unavailable" && self.channel.peerRequest != nil
                    ? "Check both computers or reply in Reader." : "Couldn’t send. Draft kept."
                self.refresh(self.channel.reason ?? reasons[status] ?? retry)
            case "screen-changed-before-key":
                self.refresh("Key withheld. Check terminal draft.")
            default:
                self.unconfirmed()
            }
        }
    }
}

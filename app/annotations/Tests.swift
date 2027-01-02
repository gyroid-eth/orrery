import AppKit

private func check(_ condition: @autoclosure () -> Bool, _ message: String) throws {
    if !condition() { throw AnnotationError(message) }
}

private func reject<T>(_ message: String, _ operation: () throws -> T) throws {
    do { _ = try operation() }
    catch { return }
    throw AnnotationError("Unexpectedly accepted: " + message)
}

@main
struct Tests {
    static func main() {
        do {
            var pcm = StickerPCM()
            for _ in 0..<319 { try check(pcm.append(0) == nil,"partial packet") }
            try check(pcm.append(0) == [UInt8](repeating:0,count:641),"silent packet")
            _ = pcm.append(1)
            let tail = pcm.tail()
            try check(tail?.count == 641 && tail?.prefix(3) == [1,255,127] && pcm.tail() == nil,"voice tail once")
            let app = NSApplication.shared
            app.setActivationPolicy(.accessory)
            // --recheck runs only this test, which orders no window on screen.
            try lostCloseNotice()
            if CommandLine.arguments.contains("--recheck") {
                print("PASS a lost close notice is recovered")
                return
            }
            try validate()
            try syncIdentity()
            StickerTerminal.find = { _,_ in }
            try restartReply()
            try lateReply()
            try persistence()
            // Simulate a list owner exiting after shown, before our closed.
            let stream = Pipe()
            try stream.fileHandleForWriting.write(contentsOf:Data("{\"status\":\"shown\"}\n".utf8))
            try stream.fileHandleForWriting.close()
            try reject("wait accepted EOF after shown") {
                try StickerInbox.relayWait(from:stream.fileHandleForReading,to:.nullDevice)
            }
            try geometry()
            try multiMonitor()
            try lifecycle()
            try stickers(live: CommandLine.arguments.contains("--live"))
            print("PASS input, geometry and independent dismissal")
            if CommandLine.arguments.contains("--live") {
                app.finishLaunching()
                for screen in NSScreen.screens { try hitTest(on: screen) }
            }
        } catch {
            FileHandle.standardError.write(Data("FAIL \(error)\n".utf8))
            exit(1)
        }
    }

    // The app was closed when the sticker arrived and was opened afterwards.
    static func lateReply() throws {
        let format = { (sid:String,created:Int,pane:String) in "Agent|\(sid)|\(created)|\(pane)" }
        let route = #"["Agent","mail",7,100,"claude","%2","$2",100]"#
        let listing = "Agent2|$1|90|%1\n" + format("$2",100,"%2") + "\nOther|$3|80|%3\n"
        let seen = StickerTerminal.parse(listing,"Agent")
        try check(seen == format("$2",100,"%2"),"terminal not found")
        try check(StickerTerminal.parse(listing,"Missing") == nil &&
                  StickerTerminal.parse(listing + format("$2",100,"%9"),"Agent") == nil,"guessed a terminal")
        func arrived(_ terminal:String?, _ current:String) -> StickerReplies {
            let channel = StickerReplies("Agent")
            channel.receiver = { nil }
            channel.exchange = { _,_,_ in preconditionFailure("asked a closed app") }
            channel.bind(nil)
            channel.terminal = terminal
            channel.retryIfNeeded()
            channel.exchange = { _,request,done in
                precondition(request.count == 1 && request["text"] == nil)
                done(["status":"ready","pin":current + ":x","route":current])
            }
            return channel
        }
        let late = arrived(seen,route)
        try check(late.blocked == "Open ORRERY, then click here to reply","closed app not explained")
        late.receiver = { "/fixture/2.sock" }
        try check(!late.ready,"bound before a person asked")
        late.retryIfNeeded()
        try check(late.ready && late.route == route && late.blocked == nil,"the sender itself was refused")
        // Same name, but renamed, recreated, moved, or not confirmed by tmux.
        for other in [#"["Agent","mail",7,90,"claude","%1","$1",90]"#, #"["Agent","mail",7,200,"claude","%4","$4",200]"#,
                      #"["Agent","mail",7,100,"claude","%2","$5",100]"#, #"["Agent","mail",7,100,"claude","%5","$2",100]"#,
                      #"["Other","mail",7,100,"claude","%2","$2",100]"#, #"["Agent","mail",7,100,"claude","fresh-a",null,null]"#,
                      #"["Agent","mail",7,100,"claude","%2","$2",101]"#, "Agent"] {
            let channel = arrived(seen,other)
            channel.receiver = { "/fixture/2.sock" }
            channel.retryIfNeeded()
            try check(!channel.ready && channel.route == nil && channel.blocked == "Sender unconfirmed. Answer in its terminal.",
                      "reply bound to another terminal: " + other)
            channel.send("question",text:"draft",files:[]) { precondition($0 == "unavailable") }
        }
        // The app was running, but its cockpit could not answer at arrival.
        let starting = StickerReplies("Agent")
        starting.receiver = { "/fixture/2.sock" }
        var status = "unavailable", asked = 0
        starting.exchange = { _,_,done in
            asked += 1
            done(status == "ready" ? ["status":status,"pin":route + ":x","route":route] : ["status":status])
        }
        starting.bind("/fixture/2.sock")
        starting.terminal = seen
        try check(starting.blocked == "Sender not ready. Click here to retry." && asked == 1,"no retry offered")
        starting.retryIfNeeded()
        status = "ready"
        starting.retryIfNeeded()
        starting.retryIfNeeded()
        try check(starting.ready && asked == 3,"failed first lookup stayed final")
        let unknown = arrived(nil,route)
        unknown.receiver = { "/fixture/2.sock" }
        unknown.exchange = { _,_,_ in preconditionFailure("looked up without a terminal") }
        unknown.retryIfNeeded()
        try check(unknown.blocked == "Sender unconfirmed. Answer in its terminal.","no way forward")

        // Through the card: closed app, restart of the list, then a click on the editor.
        guard let screen = NSScreen.screens.first else { throw AnnotationError("No attached display") }
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("sticker-late-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at:root) }
        let store = try PendingStickers(display:42,root:root)
        StickerTerminal.find = { agent,done in done(agent == "Agent" ? seen : nil) }
        defer { StickerTerminal.find = { _,_ in } }
        for restart in [false,true] {
            var stack = try StickerStack(items:[Note(id:"late\(restart)",text:"Proceed?",x:0,y:0)],agent:"Agent",screen:screen,store:store)
            let id = "late\(restart)"
            stack.channels[id]!.receiver = { nil }
            stack.channels[id]!.bind(nil)
            if restart { stack = try StickerStack(items:[],agent:nil,screen:screen,store:store) }
            let channel = stack.channels[id]!, view = stack.cards[id]!.contentView as! StickerView
            channel.receiver = { nil }
            view.onClick?()
            stack.stopTransition()
            let editor = view.card!.reply!
            editor.input.string = "Yes"
            editor.refresh()
            try check(!editor.send.isEnabled,"sent while the app was closed")
            channel.receiver = { "/fixture/2.sock" }
            channel.exchange = { _,_,done in done(["status":"ready","pin":route + ":x","route":route]) }
            editor.input.clicked?()
            try check(editor.send.isEnabled && editor.input.string == "Yes","still no reply after opening the app")
            let saved = try store.load()
            try check(saved.first { $0.note.id == id }?.route == route,"late route not kept")
        }
    }

    static let bounds = CGRect(x: 0, y: 0, width: 800, height: 600)
    static let first = Note(id: "chart", text: "中央値は 24.4 秒です", x: 72, y: 62,
                            marks: [Mark(type: .circle, x: 40, y: 94, radius: 19)])
    static let second = Note(id: "memo", text: "Separate note", x: 192, y: 208, color: .blue)

    static func demo(_ on:Bool) throws -> Data {
        let value = try JSONSerialization.data(withJSONObject:["version":1,"on":on,
            "words":["Line","Agent","Tests","質問"],"hideLocations":true])
        let fields: [String:Any] = ["orrery.demo.shared.v1":String(decoding:value,as:UTF8.self),"other":42]
        return try JSONSerialization.data(withJSONObject:["prefs":fields])
    }

    static func syncIdentity() throws {
        let raw = #"{"display":0,"items":[{"id":"a","forwardedFrom":"Agent@lab","text":"Review?","sync":{"key":{"origin_instance":"sample","sender_id":9223372036854775807,"request_id":"original"},"revision":9223372036854775807}}]}"#
        let note = try Request.parse(Data(raw.utf8),stickers:true).items[0]
        try check(StickerCard.creationLabel(note.created) == nil,"legacy sticker acquired a date")
        var dated = note
        dated.created = 1797809100
        let copy = try JSONDecoder().decode(Note.self,from:JSONEncoder().encode(dated))
        try check(StickerCard.creationLabel(copy.created) == "12/21 08:25","expected JST creation time")
        try check(copy.sync?.revision == Int64.max && copy.sync?.key.sender_id == Int64.max,"lost sync precision")
        try check(copy.sync?.key.request_id == "original","replaced origin request with display ID")
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at:root) }
        let operation = UUID().uuidString.lowercased()
        do {
            let store = try PendingStickers(display:7,root:root)
            store.receipts = [.init(action:"reply",sync:copy.sync!,operation:operation)]
            try store.save([])
        }
        let restored = try PendingStickers(display:7,root:root)
        let cards = try restored.load()
        try check(cards.isEmpty && restored.receipts.count == 1,"receipt restored a card")
        let receipt = restored.receipts[0]
        try check(receipt.action == "reply" && receipt.operation == operation && receipt.sync == copy.sync,
                  "lost receipt identity after restart")
        restored.receipts.removeAll()
        try restored.save([])
        try check(!FileManager.default.fileExists(atPath:root.appendingPathComponent("7.pending").path),
                  "confirmed receipt survived")
        for bad in ["0","-1","true","9223372036854775808"] {
            try reject("invalid sync integer") {
                try Request.parse(Data(raw.replacingOccurrences(of:"9223372036854775807",with:bad).utf8),stickers:true)
            }
        }
    }

    // The close notice never arrives. Only the list's own question can remove
    // the card. No window is ordered on screen.
    static func lostCloseNotice() throws {
        final class Ledger: @unchecked Sendable {
            private let lock = NSLock()
            private var status = "pending", count = 0
            var asked: Int { lock.lock(); defer { lock.unlock() }; return count }
            func answer(_ next:String) { lock.lock(); status = next; lock.unlock() }
            func check() -> String { lock.lock(); defer { lock.unlock() }; count += 1; return status }
        }
        func wait(_ seconds:TimeInterval, until done:() -> Bool = { false }) {
            let deadline = Date().addingTimeInterval(seconds)
            while !done() && Date() < deadline { _ = RunLoop.main.run(mode:.default,before:Date().addingTimeInterval(0.01)) }
        }
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at:root) }
        let screen = NSScreen.screens[0]
        let sync = StickerSync(key:.init(origin_instance:"sample",sender_id:1,request_id:"lost"),revision:1)
        var synced = Note(id:"synced",text:"Review?",x:nil,y:nil)
        synced.sync = sync
        let local = Note(id:"local",text:"Keep me",x:nil,y:nil)
        let ledger = Ledger()
        func list(_ store:PendingStickers) throws -> StickerStack {
            let stack = try StickerStack(items:[],agent:nil,screen:screen,store:store)
            stack.recheckEvery = 0.05
            stack.checkStatus = { _,_ in ledger.check() }
            return stack
        }
        do {
            let store = try PendingStickers(display:9,root:root)
            let stack = try list(store)
            try stack.prepend([local],agent:"Agent")
            wait(0.2)
            try check(ledger.asked == 0,"asked about a list without synchronized cards")
            try stack.prepend([synced],agent:"Agent",checked:sync)
            wait(2) { ledger.asked >= 2 }
            ledger.answer("unknown")
            let asked = ledger.asked
            wait(2) { ledger.asked >= asked+2 }
            try check(stack.cards.count == 2,"an open card was removed")
            stack.finish("quit")
        }
        // The restored card asks again too, and only the closed one goes.
        ledger.answer("pending")
        let store = try PendingStickers(display:9,root:root)
        let saved = try store.load()
        let stack = try list(store)
        for row in saved where row.note.sync != nil {
            try stack.prepend([row.note],agent:row.agent,restoring:row,checked:sync)
        }
        try check(stack.cards.count == 2,"restore lost a card")
        // Slow or failed answers first: the list keeps asking.
        ledger.answer("unknown")
        let failed = ledger.asked
        wait(2) { ledger.asked >= failed+2 }
        ledger.answer("closed")
        wait(2) { stack.cards[synced.id] == nil }
        try check(stack.cards[synced.id] == nil && stack.cards[local.id] != nil,"closed card stayed on screen")
        let left = try store.load()
        try check(left.map(\.note.id) == [local.id] && store.receipts.isEmpty,"remote close was not saved")
        wait(0.1)
        let asked = ledger.asked
        wait(0.3)
        try check(ledger.asked == asked,"kept asking after the last synchronized card")
        try check(!stack.header.isVisible,"test ordered a window")
        stack.finish("quit")
    }

    static func persistence() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at:root) }
        let screen = NSScreen.screens[0]
        let note = Note(id:"same",text:"Agent original",x:nil,y:nil)
        let route = "original-route"
        do {
            let store = try PendingStickers(display:42,root:root)
            try reject("second writer") { try PendingStickers(display:42,root:root) }
            let stack = try StickerStack(items:[],agent:nil,screen:screen,store:store)
            StickerMask.shared.load(try demo(true))
            try stack.prepend([note],agent:"Agent")
            let channel = stack.channels[note.id]!
            channel.exchange = { _,_,done in done(["status":"ready","pin":route+":epoch","route":route]) }
            channel.bind("/fixture/1.sock")
            var peer = note
            peer.forwardedFrom = "Agent@lab"
            peer.forwardedProvider = "codex"
            try stack.prepend([peer],agent:nil)
            stack.finish("quit")
        }
        let file = root.appendingPathComponent("42.pending")
        let bytes = try Data(contentsOf:file)
        try check(bytes.range(of:Data(note.text.utf8)) == nil,"plaintext snapshot")
        let store = try PendingStickers(display:42,root:root)
        let entries = try store.load()
        try check(entries.count == 2 && entries[1].route == route && entries[1].note.text == note.text,
                  "lost original or saved transient pin")
        let restored = try StickerStack(items:[],agent:nil,screen:screen,store:store)
        StickerMask.shared.load(try demo(true))
        let local = restored.cards[note.id]!.contentView as! StickerView
        restored.channels[note.id]!.receiver = { nil }
        local.onClick?()
        restored.stopTransition()
        try check(local.card!.labels[0].string.contains("***** original"),"restored Demo leaked original")
        StickerMask.shared.load(try demo(false))
        try check(local.card!.labels[0].string.contains(note.text),"Demo destroyed original")
        let peerID = entries[0].note.id
        try check(restored.cards.count == 2 && restored.channels[peerID] == nil &&
                  entries[0].note.forwardedFrom == "Agent@lab","peer acquired local channel")
        let channel = restored.channels[note.id]!
        channel.receiver = { "/fixture/2.sock" }
        var destination = "replacement"
        channel.exchange = { _,request,done in
            precondition(request["text"] == nil)
            done(["status":"ready","pin":destination+":new","route":destination])
        }
        channel.retryIfNeeded()
        try check(channel.unverified,"accepted replacement")
        channel.send("question",text:"draft",files:[]) { precondition($0 == "unavailable") }
        destination = route
        channel.retryIfNeeded()
        try check(channel.ready,"matching route rejected")
        let missing = StickerReplies("Agent",restored:true)
        missing.exchange = { _,_,_ in preconditionFailure("rebound without route") }
        missing.bind("/fixture/2.sock")
        var opened = false
        restored.openReader = { agent,item in
            opened = agent == nil && item.forwardedFrom == "Agent@lab"
            return opened
        }
        let peer = restored.cards[peerID]!.contentView as! StickerView
        peer.onClick?()
        peer.card!.actions[0].invoke?()
        try check(opened,"peer Reader lost origin")
        let close = restored.cards[peerID]!.contentView!.subviews.compactMap { $0 as? CloseButton }.first!
        let moved = root.appendingPathExtension("offline")
        defer { try? FileManager.default.removeItem(at:moved) }
        try FileManager.default.moveItem(at:root,to:moved)
        close.performClick(nil)
        try check(restored.cards[peerID] != nil,"failed dismissal lost the card")
        try FileManager.default.moveItem(at:moved,to:root)
        close.performClick(nil)
        let remaining = try store.load()
        try check(remaining.count == 1 && remaining[0].note.id == note.id,"dismissed peer returned")
        let view = restored.cards[note.id]!.contentView as! StickerView
        view.onClick?()
        restored.stopTransition()
        let editor = view.card!.reply!
        var finish: StickerReplies.Completion?
        channel.exchange = { _,_,done in finish = done }
        editor.input.string = "draft"
        editor.refresh()
        try FileManager.default.moveItem(at:root,to:moved)
        editor.submit()
        try check(finish == nil && !editor.locked,"sent despite lock write failure")
        try FileManager.default.moveItem(at:moved,to:root)
        editor.submit()
        let beforeAck = try store.load()
        try check(finish != nil && beforeAck.first?.unconfirmed == true,"sent before durable lock")
        func checkRestart() throws {
            let copy = try StickerStack(items:[],agent:nil,screen:screen,store:store)
            let card = copy.cards[note.id]!.contentView as! StickerView
            copy.channels[note.id]?.exchange = { _,_,_ in preconditionFailure("unconfirmed reply probed") }
            card.onClick?()
            copy.stopTransition()
            let reply = card.card!.reply!
            try check(reply.locked && !reply.send.isEnabled,"restart enabled possible duplicate")
            copy.finish("test")
        }
        try checkRestart()
        finish?(["status":"busy"])
        let refused = try store.load()
        try check(!editor.locked && refused.first?.unconfirmed == false,"refusal kept lock")
        editor.submit()
        finish?(["status":"unknown"])
        try checkRestart()
        // Simulate an accepted reply whose cleanup could not reach disk.
        try FileManager.default.moveItem(at:root,to:moved)
        editor.accepted?()
        try check(restored.cards.isEmpty && editor.locked,"accepted reply became retryable")
        try FileManager.default.moveItem(at:moved,to:root)
        try checkRestart()
        let cleanup = try StickerStack(items:[],agent:nil,screen:screen,store:store)
        cleanup.cards[note.id]!.contentView!.subviews.compactMap { $0 as? CloseButton }.first!.performClick(nil)
        try check(!FileManager.default.fileExists(atPath:file.path),"last dismissal retained snapshot")
        try Data(bytes.dropLast()).write(to:file)
        let recovered = try store.load()
        let names = try FileManager.default.contentsOfDirectory(atPath:root.path)
        try check(recovered.isEmpty && names.contains(where:{$0.hasPrefix("42.pending.damaged-")}),
                  "damaged snapshot was not isolated")
        try store.save(remaining)
        let fresh = try store.load()
        try check(fresh.count == 1,"new arrivals blocked after quarantine")
        let key = root.appendingPathComponent("storage.key")
        let bad = try FileHandle(forWritingTo:key)
        try bad.write(contentsOf:Data(repeating:0,count:32))
        try bad.close()
        try reject("changed key accepted") { try PendingStickers(display:43,root:root) }
        print("PASS encrypted restart, ownership, route validation, peer and removal")
    }

    static func restartReply() throws {
        let replies = StickerReplies("Agent")
        let route = #"["Agent","instance",1,42,"codex","%1","$1",42]"#
        let original = route + #":["old","first","$1",42]"#
        let renewed = route + #":["new","second","$1",42]"#
        let other = route.replacingOccurrences(of:"%1", with:"%2")
        var next = ["status":"ready", "pin":other, "route":other]
        var sent = [String]()
        replies.exchange = { path, request, done in
            if let pin = request["pin"] as? String {
                sent.append(path + pin)
                done(["status":"accepted"])
            } else {
                precondition(request.count == 1)
                done(path == "/fixture/1.reply" ? ["status":"ready", "pin":original,"route":route] : next)
            }
        }
        replies.bind("/fixture/1.sock")
        replies.receiver = { "/fixture/2.sock" }
        var result = ""
        func send() { replies.send("Question", text:"Draft", files:[]) { result = $0 } }
        send()
        try check(result == "changed" && sent.isEmpty, "changed recipient received draft")
        next = ["status":"ready", "pin":renewed]
        send()
        try check(result == "changed" && sent.isEmpty, "missing route accepted")
        next = ["status":"ready", "pin":other, "route":route]
        send()
        try check(result == "changed" && sent.isEmpty, "inconsistent probe accepted")
        next = ["status":"ready", "pin":renewed, "route":route]
        send()
        try check(result == "accepted" && sent == ["/fixture/2.reply" + original], "restart reply")

        replies.receiver = { "/fixture/3.sock" }
        var probes = 0, submissions = [String]()
        replies.exchange = { _, request, done in
            if let text = request["text"] as? String {
                submissions.append(text)
                done(["status":"unknown"])
            } else {
                probes += 1
                done(probes == 1 ? ["status":"unknown"] : ["status":"ready", "pin":renewed, "route":route])
            }
        }
        let editor = StickerReply(frame:NSRect(x:0,y:0,width:320,height:160),
                                  channel:replies, question:"Question")
        editor.input.string = "Draft"
        editor.refresh()
        func enter(repeatKey:Bool = false) {
            editor.input.keyDown(with:NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:[],
                timestamp:0,windowNumber:0,context:nil,characters:"\r",charactersIgnoringModifiers:"\r",
                isARepeat:repeatKey,keyCode:36)!)
        }
        enter(repeatKey:true)
        try check(probes == 0, "held Return must not submit")
        enter()
        try check(probes == 1 && submissions.isEmpty && !editor.locked && editor.send.isEnabled &&
                  editor.input.string == "Draft", "failed probe must allow retry with draft")
        enter()
        enter()
        try check(probes == 2 && submissions == ["Draft"] && editor.locked,
                  "unconfirmed submission must prevent duplicate delivery")

        submissions = []
        let empty = StickerReply(frame:NSRect(x:0,y:0,width:366,height:160),channel:replies,question:"Question")
        try check(empty.ok.isEnabled && !empty.send.isEnabled, "OK must answer an empty reply")
        empty.input.string = "Draft"
        empty.refresh()
        empty.ok.invoke?()
        try check(!empty.ok.isEnabled && submissions.isEmpty && empty.input.string == "Draft", "OK touched a written reply")
        empty.input.string = ""
        empty.refresh()
        empty.ok.invoke?()
        empty.ok.invoke?()
        try check(submissions == ["OK"] && empty.locked, "OK must be sent once, as a reply")
        try check(empty.ok.frame.maxX < empty.attach.frame.minX && empty.send.frame.maxX <= empty.bounds.width, "OK overlaps the field")

        submissions = []
        let localWait = Note(id:"hw-0123456789abcdef",text:"Waiting",x:nil,y:nil)
        let remoteWait = Note(id:"peer-display",text:"Waiting",x:nil,y:nil,forwardedFrom:"Agent@lab",
                              sync:StickerSync(key:.init(origin_instance:"lab",sender_id:1,request_id:"hw-fedcba9876543210"),revision:1))
        let normal = Note(id:"req-1",text:"Question",x:nil,y:nil)
        let shortId = Note(id:"hw-short",text:"Question",x:nil,y:nil)
        let upperId = Note(id:"hw-0123456789ABCDEF",text:"Question",x:nil,y:nil)
        let face = StickerIdentity(agent:"Agent",provider:nil,assets:(portraits:[],marks:nil,photo:false),inferProvider:false)
        try check(StickerCard(note:localWait,width:366,face:face,agent:"Agent").humanWait, "local hw sticker must suppress OK")
        try check(StickerCard(note:remoteWait,width:366,face:face,agent:"Agent").humanWait, "remote hw sticker must suppress OK")
        try check(!StickerCard(note:normal,width:366,face:face,agent:"Agent").humanWait &&
                  !StickerCard(note:shortId,width:366,face:face,agent:"Agent").humanWait &&
                  !StickerCard(note:upperId,width:366,face:face,agent:"Agent").humanWait, "only exact hw id suppresses OK")
        let waitEditor = StickerReply(frame:NSRect(x:0,y:0,width:366,height:160),channel:replies,question:"Waiting",noOK:true)
        waitEditor.ok.invoke?()
        try check(waitEditor.ok.isHidden && !waitEditor.ok.isEnabled && submissions.isEmpty && waitEditor.attach.frame.minX < 10,
                  "human-wait editor must hide OK and fill its space")

        submissions = []
        let room = NSRect(x:0,y:0,width:366,height:52)
        let one = StickerReply(frame:room,channel:replies,question:"Question",pick:StickerPick("Pick one: Merge | Wait"))
        try check(one.ok.isHidden && one.choices.map(\.word) == ["Merge","Wait"] && one.also.isHidden &&
                  one.frame.height == 160 && one.choices[1].frame.maxY == 88, "choices and field must be one sheet")
        one.input.string = "after 18:00"
        one.refresh()
        try check(!one.also.isHidden && one.frame.height == 184, "a note must say it goes along")
        one.choices[0].invoke?()
        one.choices[1].invoke?()
        try check(one.frame.height == 184, "sending changed the height")
        try check(submissions == ["Merge\n\nafter 18:00"] && one.locked && one.picked == ["Merge"] && one.input.string == "after 18:00",
                  "one choice must be sent once with the note")

        one.refresh("Couldn’t send. Draft kept.")
        try check(one.choices.map(\.frame.minY) == [0,44] && one.frame.height == 184, "a failure moved the choices")

        submissions = []
        let any = StickerReply(frame:room,channel:replies,question:"Question",pick:StickerPick("Pick any: Tests | Docs | Mac app"))
        try check(!any.send.isEnabled && !any.hasDraft, "nothing chosen yet")
        for index in [2,1,0,1] { any.choices[index].invoke?() }
        try check(submissions.isEmpty && any.hasDraft && any.send.isEnabled && any.send.count == 2 &&
                  any.send.frame.maxX <= any.bounds.width && any.attach.frame.maxX < any.send.frame.minX, "several choices wait for the arrow")
        any.submit()
        any.submit()
        try check(submissions == ["Tests\nMac app"] && any.locked, "several choices must be sent once, in order")
    }

    static func validate() throws {
        let item = #"{"id":"a","text":"Check 3","x":35,"y":60}"#
        let good = #"{"display":12,"items":[\#(item)],"seconds":3}"#
        let request = try Request.parse(Data(good.utf8))
        try reject("show requires seconds") {
            try Request.parse(Data(good.replacingOccurrences(of: #","seconds":3"#, with:"").utf8))
        }
        try check(request.display == 12 && request.items[0].id == "a", "JSON decode")
        for (original, replacement) in [("Check 3", ""), ("Check 3", "a\\nb"),
            ("Check 3", "a\\u202Eb"), ("Check 3", String(repeating: "x", count: 121)),
            ("[\(item)]", "[]"), ("[\(item)]", "[\(item),\(item)]"),
            (":3}", ":0}"), (":3}", ":601}"), (#""a""#, #""../""#)] {
            try reject(replacement) {
                try Request.parse(Data(good.replacingOccurrences(of: original, with: replacement).utf8))
            }
        }
        try reject("oversize") { try Request.parse(Data(repeating: 32, count: Request.byteLimit + 1)) }
        try reject("malformed") { try Request.parse(Data("{}".utf8)) }
    }

    static func geometry() throws {
        let topLeft = CGRect(x: 41, y: 77, width: 30, height: 30)
        let upper = CGRect(x: -1091, y: 982, width: 1920, height: 1080)
        let global = Display.global(topLeft, on: upper)
        try check(global.minX == -1050 && global.maxY == upper.maxY - 77, "negative offset transform")
        let corner = Note(id: "edge", text: String(repeating: "長文", count: 58), x: 799, y: 599)
        let area = bounds.insetBy(dx: 12, dy: 28)
        let label = try Callout(corner, in: bounds, usable: area, senderName: "ORRERY")
        try check(area.contains(label.label) && area.contains(label.closeRect), "keep controls reachable")
        try check(label.label.height > 80, "wrap long text")
        try reject("label collision") {
            try Callout.layout([first, first], in: bounds, usable: area, sender: "ORRERY")
        }
        let arrow = try Mark(type: .arrow, x: 55, y: 40, toX: 180, toY: 215).path(in: bounds)
        try check(arrow.elementCount == 6, "arrowhead missing")
        let rect = try Mark(type: .rect, x: 0, y: 0, width: 35, height: 60).path(in: bounds)
        try check(rect.bounds.size == CGSize(width: 35, height: 60), "rectangle dimensions")
        for mark in [Mark(type: .circle, x: -1, y: 2, radius: 4),
                     Mark(type: .circle, x: 60, y: 2, radius: -8),
                     Mark(type: .line, x: 200, y: 40, toX: 201, toY: 41),
                     Mark(type: .rect, x: 789, y: 10, width: 20, height: 15),
                     Mark(type: .arrow, x: 50, y: 50, toX: 130, toY: 600)] {
            try reject("mark") { try mark.path(in: bounds) }
        }
    }

    static func lifecycle() throws {
        let items = try Callout.layout([first, second], in: bounds, usable: bounds, sender: "ORRERY")
        let overlay = Overlay(items: items, frame: bounds)
        var dismissed: [String] = []
        var ended: [String] = []
        overlay.onDismiss = { dismissed.append($0) }
        overlay.onEnd = { ended.append($0) }
        try check(overlay.drawing.ignoresMouseEvents && !overlay.drawing.isVisible, "canvas must be passive")
        for (i, id) in ["chart", "memo"].enumerated() {
            guard let panel = overlay.controls[id], let button = panel.contentView as? NSButton else {
                throw AnnotationError("Missing dismissal button")
            }
            try check(!panel.ignoresMouseEvents && panel.styleMask.contains(.nonactivatingPanel), "panel input")
            button.performClick(nil)
            try check(overlay.canvas.items.count == 1 - i && dismissed.last == id, "dismiss only selected group")
            if i == 0 { try check(ended.isEmpty && overlay.canvas.items.first?.id == "memo", "independent group") }
        }
        overlay.finish("expired")
        try check(ended == ["dismissed"] && overlay.controls.isEmpty, "finish once")
    }

    static func arrivals(on screen:NSScreen) throws {
        func note(_ id:String) -> Note { Note(id:id,text:"Review?",x:nil,y:nil) }
        let list = try StickerStack(items:[note("a")],agent:"First",screen:screen)
        defer { list.finish("test") }
        try list.prepend([note("b")],agent:"Second")
        try check(list.visibleIDs == ["b","a"], "newest first")
        let panel = list.cards["b"]!
        let card = panel.contentView as! StickerView
        let start = NSPoint(x:panel.frame.midX,y:panel.frame.midY)
        card.begin(start)
        card.move(NSPoint(x:start.x,y:start.y-panel.frame.height-3),ended:true)
        try check(list.visibleIDs == ["a","b"], "reorder across calls")
        let key = try list.prepend([note("a")],agent:"Third")[0]
        try check(key != "a" && list.visibleIDs == [key,"a","b"], "arrival lost manual order")
        var sent = [String]()
        for (id,agent) in [("a","First"),("b","Second"),(key,"Third")] {
            let channel = list.channels[id]!
            channel.receiver = { "/fixture/1.sock" }
            channel.exchange = { _, request, done in
                if let pin = request["pin"] as? String {
                    sent.append((request["session"] as! String) + "/" + pin)
                    done(["status":"refused"])
                } else { done(["status":"ready","pin":agent,"route":agent]) }
            }
            channel.bind("/fixture/1.sock")
            let view = list.cards[id]!.contentView as! StickerView
            view.onClick?()
            list.stopTransition()
            let editor = view.card!.reply!
            editor.input.string = "Draft"
            editor.refresh()
            editor.submit()
        }
        try check(sent == ["First/First","Second/Second","Third/Third"], "wrong recipient or pin")
        let reading = list.cards[key]!
        let frame = reading.frame
        let editor = (reading.contentView as! StickerView).card!.reply!
        for index in 0..<32 { try list.prepend([note("n" + String(index))],agent:"Next") }
        try check(reading.frame == frame && editor.input.string == "Draft" && list.selected == key,
                  "arrival moved the active draft")
        list.scroll(-1)
        try check(list.visibleIDs.first == "n0", "scroll to incoming questions")
        list.fold.invoke?()
        try list.prepend([note("last")],agent:"Last")
        try check((list.header.contentView as! StickerView).compact, "arrival unfolded stack")
        list.fold.invoke?()
        (list.header.contentView as! StickerView).onClick?()
        try check(list.visibleIDs.first == "last" && list.visibleIDs.count < list.cards.count, "overflow")
        for _ in 0..<list.cards.count { list.scroll(1) }
        try check(list.visibleIDs.last == "b", "oldest question inaccessible")
        print("PASS arrivals, reorder, independent reply pins, anchored draft and overflow")
    }

    static func multiMonitor() throws {
        // Pure geometry across side-by-side (left/right), stacked (top/bottom),
        // height mismatch, mixed scale, narrow display, and outer edges.
        let primary = DisplayArea(id: 1,
                                  frame: NSRect(x: 0, y: 0, width: 1440, height: 900),
                                  visible: NSRect(x: 8, y: 8, width: 1424, height: 860),
                                  scale: 2.0)
        let rightTall = DisplayArea(id: 2,
                                    frame: NSRect(x: 1440, y: -120, width: 1920, height: 1080),
                                    visible: NSRect(x: 1448, y: -112, width: 1904, height: 1040),
                                    scale: 1.0)
        let leftNeg = DisplayArea(id: 3,
                                  frame: NSRect(x: -1280, y: 120, width: 1280, height: 800),
                                  visible: NSRect(x: -1272, y: 128, width: 1264, height: 760),
                                  scale: 1.5)
        let above = DisplayArea(id: 4,
                                frame: NSRect(x: 0, y: 900, width: 1920, height: 1080),
                                visible: NSRect(x: 8, y: 908, width: 1904, height: 1040),
                                scale: 1.0)
        let narrow = DisplayArea(id: 5,
                                 frame: NSRect(x: 1440, y: 0, width: 300, height: 900),
                                 visible: NSRect(x: 1448, y: 8, width: 284, height: 860),
                                 scale: 1.0)

        // Side-by-side right (mixed scale 2x -> 1x): seam straddle does NOT jump, release settles inside right.
        let straddleRight = NSRect(x: 1260, y: 500, width: 402, height: 42)
        let midRight = StickerStack.dragHeaderFrame(straddleRight, pointer: NSPoint(x: 1460, y: 520),
                                                    displays: [primary, rightTall], minWidth: 402, minHeight: 42,
                                                    current: primary.visible, ended: false, preferred: 1)
        try check(midRight.frame == straddleRight && midRight.display?.id == 2, "seam jump dragging right")
        let endRight = StickerStack.dragHeaderFrame(straddleRight, pointer: NSPoint(x: 1460, y: 520),
                                                    displays: [primary, rightTall], minWidth: 402, minHeight: 42,
                                                    current: primary.visible, ended: true, preferred: 1)
        try check(endRight.frame == NSRect(x: rightTall.visible.minX, y: 500, width: 402, height: 42) && endRight.display?.id == 2,
                  "release right did not settle inside target")

        // Left negative coordinates + vertical height mismatch: no vertical/horizontal jump at seam.
        let straddleLeft = NSRect(x: -180, y: 100, width: 402, height: 42)
        let midLeft = StickerStack.dragHeaderFrame(straddleLeft, pointer: NSPoint(x: -10, y: 130),
                                                   displays: [primary, leftNeg], minWidth: 402, minHeight: 42,
                                                   current: primary.visible, ended: false, preferred: 1)
        try check(midLeft.frame == straddleLeft && midLeft.display?.id == 3, "seam jump dragging left with offset")
        let endLeft = StickerStack.dragHeaderFrame(straddleLeft, pointer: NSPoint(x: -10, y: 130),
                                                   displays: [primary, leftNeg], minWidth: 402, minHeight: 42,
                                                   current: primary.visible, ended: true, preferred: 1)
        try check(endLeft.frame.minY == leftNeg.visible.minY && endLeft.frame.maxX <= leftNeg.visible.maxX && endLeft.display?.id == 3,
                  "release left did not settle inside offset monitor")

        // Top/bottom stacked monitors: smooth vertical crossing & settle.
        let straddleUp = NSRect(x: 400, y: 880, width: 402, height: 42)
        let midUp = StickerStack.dragHeaderFrame(straddleUp, pointer: NSPoint(x: 520, y: 910),
                                                 displays: [primary, above], minWidth: 402, minHeight: 42,
                                                 current: primary.visible, ended: false, preferred: 1)
        try check(midUp.frame == straddleUp && midUp.display?.id == 4, "seam jump dragging up")
        let endUp = StickerStack.dragHeaderFrame(straddleUp, pointer: NSPoint(x: 520, y: 910),
                                                 displays: [primary, above], minWidth: 402, minHeight: 42,
                                                 current: primary.visible, ended: true, preferred: 1)
        try check(endUp.frame.minY == above.visible.minY && endUp.display?.id == 4,
                  "release above did not settle inside upper monitor")

        // Outer edge clamping prevents losing the stack off-screen.
        let offRight = StickerStack.dragHeaderFrame(NSRect(x: 5000, y: 500, width: 402, height: 42),
                                                    pointer: NSPoint(x: 5100, y: 520),
                                                    displays: [primary, rightTall], minWidth: 402, minHeight: 42,
                                                    current: primary.visible, ended: false, preferred: 2)
        try check(offRight.frame.maxX == rightTall.visible.maxX, "outer edge failed to clamp")

        // Narrow display is skipped when a wider display exists.
        let skipNarrow = StickerStack.dragHeaderFrame(NSRect(x: 1460, y: 500, width: 402, height: 42),
                                                      pointer: NSPoint(x: 1500, y: 520),
                                                      displays: [primary, narrow], minWidth: 402, minHeight: 42,
                                                      current: primary.visible, ended: true, preferred: 1)
        try check(skipNarrow.display?.id == 1 && primary.visible.contains(skipNarrow.frame),
                  "picked display too narrow for stack")

        // Full off-screen StickerStack lifecycle: drag open, drag folded, unplug/reconnect, persist & reopen.
        guard let screen = NSScreen.main ?? NSScreen.screens.first else { return }
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("orrery-multimon-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: root) }
        var activeDisplays = [primary, rightTall]
        let store = try PendingStickers(display: 1, root: root)
        let firstNote = Note(id: "m1", text: "Move me?", x: 0, y: 0)
        var stack = try StickerStack(items: [firstNote], agent: "Agent", screen: screen,
                                     store: store, owner: 1, displays: { activeDisplays })
        let bar = stack.header.contentView as! StickerView
        func dragHeader(to pointer: NSPoint, from: NSPoint? = nil, ended: Bool = true) {
            let start = from ?? NSPoint(x: stack.header.frame.midX, y: stack.header.frame.midY)
            bar.begin(start)
            bar.move(pointer, ended: ended)
        }

        // Open drag from primary onto rightTall (mid-drag straddle then release).
        let start = NSPoint(x: stack.header.frame.midX, y: stack.header.frame.midY)
        let straddlePt = NSPoint(x: 1450, y: 500)
        bar.begin(start)
        bar.move(straddlePt, ended: false)
        try check(stack.header.frame.minX < rightTall.visible.minX && stack.header.frame.maxX > rightTall.frame.minX,
                  "open stack jumped instead of straddling seam")
        let dropPt = NSPoint(x: 2000, y: 500)
        bar.move(dropPt, ended: true)
        try check(rightTall.visible.contains(stack.header.frame), "open stack did not settle on right monitor")
        let savedAfterOpen = store.loadPlacement()
        try check(savedAfterOpen?.display == 2, "placement did not record moved monitor")
        let openHeaderFrame = stack.header.frame

        // New sticker arriving while open stays on rightTall.
        try stack.prepend([Note(id: "m2", text: "Second?", x: 0, y: 0)], agent: "Agent")
        try check(rightTall.visible.contains(stack.header.frame) &&
                  stack.visibleIDs.allSatisfy { rightTall.visible.contains(stack.cards[$0]!.frame) },
                  "new card did not appear on moved monitor")

        // Unplug rightTall -> falls back inside primary; reconnect rightTall -> returns to saved spot on rightTall.
        activeDisplays = [primary]
        NotificationCenter.default.post(name: NSApplication.didChangeScreenParametersNotification, object: nil)
        try check(primary.visible.contains(stack.header.frame), "unplug did not bring open stack to remaining monitor")
        activeDisplays = [primary, rightTall]
        NotificationCenter.default.post(name: NSApplication.didChangeScreenParametersNotification, object: nil)
        try check(rightTall.visible.contains(stack.header.frame) && stack.header.frame.minX == openHeaderFrame.minX,
                  "reconnect did not restore open stack to moved monitor")

        // Fold, drag folded chip onto leftNeg (negative coordinates), release, then unfold on leftNeg.
        activeDisplays = [primary, rightTall, leftNeg]
        stack.fold.performClick(nil)
        try check(bar.compact, "stack did not fold")
        dragHeader(to: NSPoint(x: -300, y: 400))
        try check(bar.compact && leftNeg.visible.contains(stack.header.frame), "folded stack did not move to left monitor")
        let foldedLeft = stack.header.frame
        // Unplug leftNeg while folded -> visible on primary; reconnect -> exact spot on leftNeg.
        activeDisplays = [primary, rightTall]
        NotificationCenter.default.post(name: NSApplication.didChangeScreenParametersNotification, object: nil)
        try check(primary.visible.contains(stack.header.frame), "unplug did not bring folded stack to remaining monitor")
        activeDisplays = [primary, rightTall, leftNeg]
        NotificationCenter.default.post(name: NSApplication.didChangeScreenParametersNotification, object: nil)
        try check(stack.header.frame == foldedLeft, "reconnect did not restore folded stack")

        bar.onClick?()
        try check(!bar.compact && leftNeg.visible.contains(stack.header.frame),
                  "unfolding after folded drag did not open on left monitor")
        let savedLeft = store.loadPlacement()
        try check(savedLeft?.display == 3, "placement did not persist left monitor after fold move")
        let reopenedFrame = stack.header.frame
        stack.finish("test")

        // Reopen / restart with the same store -> restores onto leftNeg at saved position.
        stack = try StickerStack(items: [Note(id: "m3", text: "After reopen?", x: 0, y: 0)], agent: "Agent",
                                 screen: screen, store: store, owner: 1, displays: { activeDisplays })
        try check(leftNeg.visible.contains(stack.header.frame) &&
                  stack.header.frame.minX == reopenedFrame.minX &&
                  stack.visibleIDs.allSatisfy { leftNeg.visible.contains(stack.cards[$0]!.frame) },
                  "reopened stack did not restore onto saved monitor")
        stack.finish("test")

        // Corrupt placement file is ignored safely.
        let corrupt = root.appendingPathComponent("1.placement")
        try Data("not-json".utf8).write(to: corrupt)
        try check(store.loadPlacement() == nil, "corrupt placement accepted")
        try Data(#"{"display":2,"x":1e309,"y":0}"#.utf8).write(to: corrupt)
        try check(store.loadPlacement() == nil, "invalid placement accepted")
        print("PASS multi-monitor drag, seam stability, unplug/reconnect and persistence")
    }

    static func stickers(live: Bool) throws {
        let line = "2行に折り返す長めの質問です。この内容で進めますか？"
        let payload = #"{"display":0,"seconds":5,"items":[{"id":"one","text":"\#(line)","eventID":"42","eventTime":"2026-01-02T12:00:00Z"},{"id":"two","text":"\#(line)"},{"id":"three","text":"短い質問"},{"id":"four","text":"\#(line)"}]}"#
        let request = try Request.parse(Data(payload.utf8), stickers: true)
        let noExpiry = payload.replacingOccurrences(of: #","seconds":5"#, with:"")
        _ = try Request.parse(Data(noExpiry.utf8), stickers:true)
        try reject("show without coordinates") { try Request.parse(Data(payload.utf8)) }
        for invalid in [#""x":1"#, #""marks":[]"#, #""eventID":"42""#,
                        #""detail":"a\nb""#, #""file":"https://example.invalid/path""#,
                        #""file":"/a/../b""#, #""file":"/./Volumes/a/file""#,
                        #""forwardedFrom":"Someone""#, #""forwardedProvider":"openai""#,
                        #""forwardedFrom":"Agent@lab","file":"/tmp/report""#,
                        #""forwardedFrom":"Agent@lab","forwardedProvider":"unknown""#,
                        #""forwardedFrom":"Agent@lab","eventID":"42","eventTime":"2026-01-02T12:00:00Z""#,
                        #""eventTime":"2026-01-02T12:00:00Z""#,
                        #""eventID":"../a","eventTime":"2026-01-02T12:00:00Z""#] {
            let json = payload.replacingOccurrences(of: #""eventID":"42","eventTime":"2026-01-02T12:00:00Z""#, with: invalid)
            try reject(invalid) { try Request.parse(Data(json.utf8), stickers: true) }
        }
        guard let screen = NSScreen.screens.first else {
            if live { throw AnnotationError("No attached display") }
            return
        }
        try arrivals(on:screen)
        let root = URL(fileURLWithPath:FileManager.default.currentDirectoryPath)
            .deletingLastPathComponent().deletingLastPathComponent()
        let assets = StickerIdentity.assets(source:root)
        let photos = StickerIdentity.assets(source:root,photo:true)
        let photo = StickerIdentity(agent:"ExampleNewton",provider:nil,assets:photos)
        try check(photo.photo && photo.face != nil && !assets.photo, "sticker portrait variants")
        for provider in ["anthropic","openai","google"] {
            let identity = StickerIdentity(agent:"ExampleNewton",provider:provider,assets:assets)
            try check(identity.face != nil && identity.logo != nil, "missing provider or face " + provider)
            let size = identity.logo!.size
            try check(size.height > 0 && (0.8...1.2).contains(size.width/size.height),
                      "distorted provider logo " + provider)
        }
        try check(StickerIdentity.provider(nil,env:["CODEX_THREAD_ID":"1","CLAUDECODE":"1"]) == "openai",
                  "prefer current Codex session")
        try check(StickerIdentity.provider("anthropic",env:["CODEX_THREAD_ID":"1"]) == "anthropic",
                  "explicit provider wins")
        let relayed = #"{"display":0,"seconds":5,"provider":"openai","items":[{"id":"remote","text":"Review?","forwardedFrom":"ExampleNewton@lab","detail":"Ready for review"}]}"#
        let forwarded = try Request.parse(Data(relayed.utf8), stickers:true)
        _ = try Request.parse(Data(relayed.replacingOccurrences(of:"@lab",with:"@lab.office").utf8), stickers:true)
        try reject("unknown provider") {
            try Request.parse(Data(relayed.replacingOccurrences(of:"openai",with:"../other").utf8), stickers:true)
        }
        try check(forwarded.items[0].detail == "Ready for review", "missing context")
        var items = request.items
        items[1].forwardedFrom = forwarded.items[0].forwardedFrom
        items[0].detail = "Check /example/report then reply. `$ echo 'Agent' /example/report`"
        try check(StickerCard.splitDetail("$ sw_vers -productVersion").1 == "sw_vers -productVersion",
                  "bare prompt")
        struct Case: Decodable { let detail: String; let many: Bool?; let before: String?; let list: [String]? }
        let cases = try JSONDecoder().decode([Case].self,from:Data(contentsOf:root.appendingPathComponent("bridge/tests/fixtures/sticker_choices.json")))
        for item in cases {
            let pick = StickerPick(item.detail)
            try check(pick?.list == item.list && pick?.many == item.many && pick?.before == item.before, "choices in " + item.detail)
        }
        for plain in ["Use `README.md`", "Cost $ 5", "Check `$ echo ok` first", "Run `$ `", "$  "] {
            try check(StickerCard.splitDetail(plain).0 == plain, "ordinary detail became a command")
        }
        items[0].color = .coral
        let source = root.appendingPathComponent("app/annotations/Tests.swift")
        items[0].file = source.path
        let stack = try StickerStack(items: items, agent: "Agent", screen: screen)
        var drafts = [[String:Any]]()
        var finishSend: StickerReplies.Completion?
        stack.channels["one"]?.exchange = { _, request, done in
            if request["pin"] == nil {
                done(["status":"ready","pin":"original","route":"original"])
            } else {
                drafts.append(request)
                finishSend = done
            }
        }
        stack.channels["one"]?.receiver = { "/fixture/22.sock" }
        stack.channels["one"]?.bind("/fixture/22.sock")
        var revealed: URL?
        stack.revealFile = { revealed = $0 }
        var vaultAsked = [String](), vaultAnswer = "none"
        stack.askVault = { path, open, done in
            vaultAsked.append((open ? "open " : "look ") + path)
            done(open ? "opened" : vaultAnswer)
        }
        defer { stack.finish("test") }
        var opened = [String](), closed = 0
        stack.openReader = { agent, note in
            opened.append((agent ?? "") + "/" + (note.eventID ?? "-"))
            return true
        }
        stack.end = { closed += 1 }
        let first = stack.cards["one"]!, second = stack.cards["two"]!, header = stack.header
        let card = first.contentView as! StickerView, bar = header.contentView as! StickerView
        let board = NSPasteboard.withUniqueName()
        defer { board.releaseGlobally() }
        try check(card.card!.labels.isEmpty, "collapsed card intercepts drag")
        func center(_ panel: NSPanel) -> NSPoint { NSPoint(x: panel.frame.midX, y: panel.frame.midY) }
        func drag(_ view: StickerView, _ dx: CGFloat, _ dy: CGFloat) {
            let start = center(view.window as! NSPanel)
            view.begin(start)
            view.move(NSPoint(x: start.x+dx, y: start.y+dy), ended: true)
        }
        let peerStack = try StickerStack(items: [items[1]], agent: nil, screen: screen)
        let remote = peerStack.cards["two"]!.contentView as! StickerView
        var peerSender: String?
        peerStack.openReader = { agent, note in
            guard agent == nil else { fatalError("peer sent to a local namesake") }
            peerSender = note.forwardedFrom
            return true
        }
        drag(remote, 0, 0)
        let remoteAction = remote.card!.actions[0]
        remoteAction.invoke?()
        try check(peerSender == "ExampleNewton@lab" && remoteAction.isEnabled &&
                  remoteAction.title == "Reader  ↗" && remote.card!.reply == nil, "peer Reader only")
        var verified = items[1]
        verified.id = "s" + String(repeating:"a",count:32)
        try peerStack.prepend([verified],agent:nil)
        let verifiedView = peerStack.cards[verified.id]!.contentView as! StickerView
        drag(verifiedView, 0, 0)
        try check(verifiedView.card!.reply == nil,"pending peer acquired an editor")
        let editor = peerStack.channels[verified.id]!
        editor.exchange = { _,fields,done in
            precondition(fields["requestId"] as? String == verified.id)
            done(["status":"ready","pin":"proof","route":"proof"])
        }
        editor.bind("/fixture/1.sock")
        try check(verifiedView.card!.reply?.attach.isHidden == true,"peer attachments exposed")
        let peerCard = verifiedView.card!, peerReply = verifiedView.card!.reply!
        try check(peerReply.input.enclosingScrollView!.frame.minX == (peerReply.pick == nil ? 65 : 9),
                  "the words must take the place of the missing paperclip")
        try check(peerCard.replyY-peerCard.actions[0].frame.maxY == 10,"the reply touches the Reader button")
        try check(editor.peerRequest == verified.id && editor.peerQuestion == verified.text,"missing peer probe")
        try check(peerCard.attachment == nil,"a card without a ledger key cannot have a file to open")
        var shared = items[1]
        shared.id = "s" + String(repeating:"b",count:32)
        shared.detail = "［添付はスマホの付箋でも開けます］ 見本です。"
        shared.sync = StickerSync(key:.init(origin_instance:"lab",sender_id:7,request_id:"one"),revision:3)
        var asked = [Bool](), answer = ["status":"none"]
        peerStack.askAttachment = { note,_,open,done in
            precondition(note.id == shared.id)
            asked.append(open)
            done(open ? ["status":"failed","reason":"Computer offline"] : answer)
        }
        try peerStack.prepend([shared],agent:nil,checked:shared.sync)
        let sharedView = peerStack.cards[shared.id]!.contentView as! StickerView
        let sharedCard = sharedView.card!, fileAction = sharedCard.attachment!
        func reopen(_ next:[String:String]) {
            if peerStack.selected == shared.id { sharedView.onClick?() }
            answer = next
            sharedView.onClick?()
            peerStack.stopTransition()
        }
        reopen(["status":"none"])
        try check(fileAction.isHidden,"a button without a file")
        reopen(["status":"offline"])
        try check(!fileAction.isHidden && fileAction.title == "Attachment  ↗","an unreachable computer must not hide the file")
        reopen(["status":"here","name":"図 1.png"])
        try check(!fileAction.isHidden && fileAction.title == "図 1.png  ↗" && !asked.contains(true) &&
                  fileAction.frame.minY == sharedCard.actions[0].frame.minY &&
                  fileAction.frame.minX > sharedCard.actions[0].frame.maxX,"the file sits beside Reader and waits for a press")
        fileAction.invoke?()
        try check(asked.last == true && sharedView.subtitle == "Computer offline","a failure must say why")
        var notes = [String]()
        peerStack.askVault = { path,open,done in
            notes.append((open ? "open " : "look ") + path)
            done("opened")
        }
        let peerGem = sharedCard.vault!, wide = fileAction.frame.width
        try check(peerGem.isHidden && peerGem.superview === sharedView,"a peer note without a vault here has a mark")
        reopen(["status":"here","name":"plan.md","note":"/fixture/vault/plan.md"])
        try check(!peerGem.isHidden && fileAction.frame.width == wide-38 && fileAction.frame.maxX < peerGem.frame.minX &&
                  peerGem.frame.minY == fileAction.frame.minY,"the mark sits beside the peer file")
        peerGem.invoke?()
        try check(notes == ["open /fixture/vault/plan.md"] && peerStack.selected == shared.id,"the mark opens the copy here and keeps the card")
        reopen(["status":"here","name":"plan.md"])
        try check(peerGem.isHidden && fileAction.frame.width == wide && notes.count == 1,"an answer without a note removes the mark")
        editor.send("?",text:"Yes",files:[["path":"sample"]]) { status in
            precondition(status == "invalid")
        }
        // A cockpit that can send files to the other computer says so with the pin.
        let filing = StickerReplies("Example@lab",peer:verified)
        filing.receiver = { "/fixture/1.sock" }
        filing.exchange = { _,_,done in done(["status":"ready","pin":"proof","route":"proof","attachments":"1"]) }
        filing.bind("/fixture/1.sock")
        try check(filing.takesFiles,"the paperclip stays hidden")
        var carried = 0, told = ""
        filing.exchange = { _,fields,done in
            carried = (fields["files"] as? [[String:String]])?.count ?? 0
            done(["status":"refused","reason":"notes.txt is empty."])
        }
        filing.send("?",text:"Yes",files:[["path":"/tmp/notes.txt","sourceVersion":"1:2:0:4:5"]]) { told = $0 }
        try check(carried == 1 && told == "refused" && filing.reason == "notes.txt is empty.","a refused file must say why")
        peerStack.finish("test")
        let area = screen.visibleFrame.insetBy(dx:8,dy:8)
        let sole = DisplayArea(id: (screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value,
                               frame: screen.frame, visible: area, scale: screen.backingScaleFactor)
        let loose = try StickerStack(items:[items[0],items[2]],agent:"Agent",screen:screen, displays: { [sole] })
        let chip = loose.header, handle = chip.contentView as! StickerView
        let home = chip.frame
        loose.fold.performClick(nil)
        let edge = chip.frame
        try check(edge.maxX == area.maxX && edge.minY == home.minY,"an unmoved stack folds to the nearest edge")
        drag(handle,0,0)
        try check(!handle.compact && chip.frame == home,"an unmoved stack opens where it was")
        loose.fold.performClick(nil)
        try check(handle.hitTest(handle.convert(NSPoint(x:20,y:20),to:nil)) === handle,"the icon blocks a drag of the folded stack")
        drag(handle,area.minX+60-edge.minX,-40)
        let left = chip.frame
        try check(handle.compact && left == NSRect(x:area.minX+60,y:edge.minY-40,width:92,height:42),
                  "a folded stack must stay where it is dropped, still folded")
        NotificationCenter.default.post(name:NSApplication.didChangeScreenParametersNotification,object:nil)
        try check(chip.frame == left,"a display change moved the folded stack")
        drag(handle,0,0)
        try check(!handle.compact && chip.frame.minX == left.minX && chip.frame.maxY == left.maxY,"on the left it opens to the right")
        drag(handle,30,-20)
        loose.fold.performClick(nil)
        try check(chip.frame == left.offsetBy(dx:30,dy:-20),"the folded place must follow the moved stack")
        drag(handle,area.width*2,-area.height*2)
        let corner = chip.frame
        try check(corner.maxX == area.maxX && corner.minY == area.minY,"a folded stack left the screen")
        var arrival = items[0]
        arrival.id = "arrival"
        try loose.prepend([arrival],agent:"Agent")
        try check(chip.frame == corner && handle.compact,"an arrival moved the folded stack")
        drag(handle,0,0)
        try check(chip.frame.maxX == area.maxX && area.contains(chip.frame) &&
                  loose.visibleIDs.count == 3 && loose.visibleIDs.allSatisfy { area.contains(loose.cards[$0]!.frame) },
                  "opened off the screen from a corner")
        loose.fold.performClick(nil)
        try check(chip.frame == corner,"making room must not move the folded place")
        loose.finish("test")
        let timed = try StickerStack(items:[items[2]],agent:"Agent",screen:screen)
        var moments = [String](), readers = [String]()
        timed.openReader = { agent, note in
            readers.append(agent ?? "")
            if note.eventID == "sticker:moment:v1", let time = note.eventTime { moments.append(time) }
            return true
        }
        timed.channels["three"]?.receiver = { nil }
        let timedView = timed.cards["three"]!.contentView as! StickerView
        drag(timedView,0,0)
        timed.stopTransition()
        timedView.card!.actions[0].performClick(nil)
        timedView.card!.actions[0].performClick(nil)
        try check(moments.count == 2 && moments[0] == moments[1], "Reader lost the sticker time")
        let added = try timed.prepend([items[2]],agent:"Later",at:Date(timeIntervalSince1970:1))
        timed.channels[added[0]]?.receiver = { nil }
        let addedView = timed.cards[added[0]]!.contentView as! StickerView
        timed.scroll(-1)
        drag(addedView,0,0)
        timed.stopTransition()
        addedView.card!.actions[0].performClick(nil)
        try check(readers == ["Agent","Agent","Later"] && moments.count == 3 &&
                  moments.last == "1970-01-01T00:00:01.000Z", "later card reused the first Reader destination")
        timed.finish("test")
        let startup = try StickerStack(items:[items[0]],agent:"Agent",screen:screen)
        let channel = startup.channels["one"]!
        let question = startup.cards["one"]!.contentView as! StickerView
        var lookups = 0
        channel.receiver = { "/fixture/32.sock" }
        channel.exchange = { path, request, done in
            precondition(request.count == 1 && request["session"] as? String == "Agent")
            lookups += 1
            if path == "/fixture/31.reply" { done(["status":"unavailable"]) }
            else { done(["status":"ready","pin":"replacement","route":"replacement"]) }
        }
        channel.bind("/fixture/31.sock")
        func toggleStartup() { question.onClick?(); startup.stopTransition() }
        toggleStartup()
        let draft = question.card!.reply!
        draft.input.string = "Keep this draft"
        draft.refresh()
        toggleStartup()
        toggleStartup()
        try check(!draft.send.isEnabled && lookups == 1 && channel.route == nil,
                  "failed delivery probe promoted a later recipient")
        let offline = StickerReplies("Agent")
        offline.bind(nil)
        offline.exchange = { _,_,_ in preconditionFailure("offline delivery rebound") }
        offline.bind("/fixture/32.sock")
        startup.finish("test")
        let legacy = try StickerStack(items:[items[0]],agent:"Agent",screen:screen)
        let local = legacy.cards["one"]!.contentView as! StickerView
        legacy.channels["one"]?.exchange = { _, request, done in
            precondition(request["pin"] == nil, "legacy delivery attempted")
            done(["status":"cutover"])
        }
        legacy.channels["one"]?.bind("/fixture/23.sock")
        drag(local,0,0)
        legacy.stopTransition()
        let notice = local.card!.reply!
        let visible = notice.subviews.filter { !$0.isHidden }
        try check(visible.count == 1 && (visible.first as? NSTextField)?.stringValue.contains("Mail cutover") == true
                  && !notice.input.isEditable && !notice.send.isEnabled && !notice.attach.isEnabled, "cutover notice")
        notice.addFiles([source])
        notice.submit()
        try check(notice.paths.isEmpty && legacy.channels["one"]?.ready == false, "legacy reply enabled")
        legacy.finish("test")
        try check((try? StickerStack(items: [items[0]], agent: nil, screen: screen)) == nil,
                  "remote local target")
        func checkLayout() throws {
            var previous = header.frame
            for item in request.items {
                guard let panel = stack.cards[item.id], !stack.detached.contains(item.id) else { continue }
                try check(panel.frame.maxY < previous.minY && panel.frame.minX == previous.minX,
                          "wrapped cards overlap")
                previous = panel.frame
            }
        }
        try check(header.collectionBehavior.contains(.canJoinAllSpaces) &&
                  first.collectionBehavior.contains(.canJoinAllSpaces), "stickers confined to one Space")
        if live {
            let active = NSWorkspace.shared.frontmostApplication?.processIdentifier
            try stack.show()
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.15))
            try check(NSWindow.windowNumber(at: center(first), belowWindowWithWindowNumber: 0) == first.windowNumber,
                      "sticker hit target")
            try check(active == NSWorkspace.shared.frontmostApplication?.processIdentifier, "stole focus")
        }
        try check(first.frame.height > 70 && first.frame.height > stack.cards["three"]!.frame.height,
                  "wrapped and single-line heights")
        try checkLayout()
        let oldX = first.frame.minX
        drag(bar, -42, -30)
        try check(first.frame.minX < oldX, "stack did not move")
        try checkLayout()
        let oldTop = first.frame.maxY
        drag(card, -160, -50)
        try check(stack.detached == ["one"] && second.frame.maxY == oldTop, "gap after detach")
        let moved = first.frame
        drag(bar, 20, 10)
        try check(first.frame == moved && opened.isEmpty, "drag opened Reader or moved detached card")
        card.begin(center(first))
        card.move(center(header), ended: true)
        try check(stack.detached.isEmpty && opened.isEmpty, "drop on header")
        drag(card, -110, -10)
        drag(bar, 0, 0)
        try check(stack.detached.isEmpty, "gather by click")
        try checkLayout()
        let compact = first.frame.height
        let other = second.contentView as! StickerView
        // Drag from the body, move continuously, and snap on release.
        let start = center(first), top = first.frame.maxY
        card.begin(start)
        card.move(NSPoint(x:start.x+6,y:start.y-19),ended:false)
        try check(first.frame.maxY == top-19 && first.frame.minX == header.frame.minX, "drag tracking")
        let after = NSPoint(x:start.x,y:start.y-second.frame.height)
        card.move(after,ended:false)
        try check(second.frame.maxY == top, "no insertion gap")
        card.move(after,ended:true)
        try check(first.frame.maxY == second.frame.minY-3, "body reorder")
        drag(card,0,second.frame.height+3)
        try checkLayout()
        drag(card,-180,-48)
        drag(other,first.frame.minX-second.frame.minX+11,first.frame.minY-second.frame.maxY-8)
        try check(second.frame.maxY == first.frame.minY-3 && second.frame.minX == first.frame.minX,"snap")
        let attached = second.frame
        drag(card,-20,-15)
        try check(second.frame == attached.offsetBy(dx:-20,dy:-15),"snapped group move")
        let saved = stack.cards.mapValues(\.frame)
        stack.fold.performClick(nil)
        try check(bar.compact && bar.urgent && bar.titleText == "4" && header.frame.width == 92 &&
                  stack.cards.values.allSatisfy { !$0.isVisible }, "fold all including detached")
        bar.onClick?()
        try check(!bar.compact && saved == stack.cards.mapValues(\.frame) &&
                  (!live || stack.cards.values.allSatisfy { $0.isVisible }), "restore positions")
        drag(other,-80,0)
        let separate = second.frame
        drag(card,15,0)
        try check(second.frame == separate,"peel lower card")
        drag(bar,0,0)
        try checkLayout()
        try check(other.subtitle == "ExampleNewton@lab  ↪︎ via Agent" &&
                  other.card!.face.logo == nil, "misattributed relay")
        let longRelay = String(repeating:"W", count:32)
        var offered = items[1]
        offered.detail = "Ready for review. Pick one: Merge | Wait"
        let offering = StickerCard(note:offered,width:330,face:other.card!.face,agent:"Agent")
        let wholeHeight = offering.replyY
        try check(offering.choices == nil && offering.detail?.string == offered.detail, "a card without a reply must show the words")
        offering.peerEditor = true
        try check(offering.choices?.list == ["Merge","Wait"] && offering.detail?.string == "Ready for review." && offering.replyY <= wholeHeight,
                  "a verified peer card must offer its choices")
        var noted = items[0]
        noted.file = "/fixture/vault/会議 メモ.md"
        let inVault = StickerCard(note:noted,width:330,face:other.card!.face,agent:"Agent")
        let fileButton = inVault.actions[1], gem = inVault.vault!
        inVault.reveal = 1
        inVault.showVault()
        try check(gem.isHidden && fileButton.frame.width == 294, "Obsidian must wait for the cockpit's answer")
        inVault.inVault = true
        try check(!gem.isHidden && fileButton.frame.maxX < gem.frame.minX && gem.frame.maxX == 312 && gem.toolTip == "Open in Obsidian", "Obsidian sits beside the file")
        inVault.inVault = false
        try check(gem.isHidden && fileButton.frame.width == 294, "without a vault the file has the whole row")
        noted.file = "/fixture/vault/picture.png"
        try check(StickerCard(note:noted,width:330,face:other.card!.face,agent:"Agent").vault == nil, "only notes have a vault")
        let narrow = StickerCard(note:items[1],width:330,face:other.card!.face,agent:longRelay)
        try check(narrow.sender == "ExampleNewton@lab\n↪︎ via " + longRelay &&
                  narrow.questionY > 38 && narrow.collapsed > second.frame.height, "truncated relay")
        drag(card, 2, 1)
        if live {
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.22))
            try check(first.frame.height > compact, "missing animation frames")
            RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.53))
        }
        try check(stack.selected == "one" && !stack.animating && first.frame.height > compact,
                  "expansion did not settle")
        try check(opened.isEmpty && revealed == nil, "expansion opened a destination")
        try checkLayout()
        let labels = card.card!.labels
        try check(labels.count == 3, "missing selectable question, detail or code")
        for label in labels {
            label.clipboard = board
            let point = label.convert(NSPoint(x:4,y:6),to:nil)
            try check(!label.isEditable && label.isSelectable && card.hitTest(point) === label, "text hit target")
        }
        try check(card.hitTest(card.convert(NSPoint(x:38,y:38),to:nil)) === card, "portrait drag blocked")
        let copyButton = card.card!.actions.last!
        try check(copyButton.title == "Copy command" && labels.last!.frame.maxX <= copyButton.frame.minX &&
                  labels.last!.frame.maxY < card.card!.actions[1].frame.minY, "command overlaps file or button")
        copyButton.performClick(nil)
        try check(board.string(forType:.string) == "echo 'Agent' /example/report" && drafts.isEmpty &&
                  opened.isEmpty && revealed == nil && stack.selected == "one", "copy did more than copy")
        try check(first.makeFirstResponder(labels[0]), "cannot select question")
        labels[0].setSelectedRange((line as NSString).range(of:"質問"))
        let copyKey = NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:.command,
            timestamp:0,windowNumber:first.windowNumber,context:nil,characters:"c",
            charactersIgnoringModifiers:"c",isARepeat:false,keyCode:8)!
        try check(first.performKeyEquivalent(with:copyKey) && board.string(forType:.string) == "質問",
                  "copy selected Japanese text")
        guard let reply = card.card?.reply else { throw AnnotationError("missing inline editor") }
        try check(!reply.send.isEnabled && !reply.isHidden && first.canBecomeKey, "idle reply")
        let idleHeight = first.frame.height
        try check(reply.frame.height == 52 && reply.send.frame.width == reply.send.frame.height &&
                  reply.attach.frame.maxX < reply.send.frame.minX, "one-line composer")
        reply.input.string = String(repeating:"wrapped draft ",count:100)
        reply.refresh()
        try check(reply.frame.height > 52 && reply.frame.height <= 112 && first.frame.height > idleHeight,
                  "long answer must grow to a bounded height")
        reply.input.string = "OK"
        reply.refresh()
        try check(first.frame.height == idleHeight, "did not shrink after editing")
        reply.input.string = "Line one\nLine two"
        reply.refresh()
        let multilineHeight = first.frame.height
        try check(multilineHeight > idleHeight, "newline did not grow")
        reply.addFiles([source,source])
        try check(reply.paths == [source.path] && reply.send.isEnabled && first.frame.height == multilineHeight + 36,
                  "attachment selection")
        reply.removeButtons[0].performClick(nil)
        try check(reply.paths.isEmpty && first.frame.height == multilineHeight, "remove attachment")
        let files = ["Annotation","StickerCard","Stickers","Overlay","Tests"].map {
            source.deletingLastPathComponent().appendingPathComponent($0 + ".swift")
        }
        reply.addFiles(files)
        try check(reply.removeButtons.count == 5 && first.frame.height == multilineHeight + 100 &&
                  !reply.attach.isEnabled, "attachment rows")
        reply.removeButtons[2].performClick(nil)
        try check(reply.paths == [0,1,3,4].map { files[$0].path }, "wrong attachment removed")
        for _ in 0..<4 { reply.removeButtons[0].performClick(nil) }
        reply.addFiles([source])
        func reorder(_ y:CGFloat) {
            let x = first.frame.minX + 39
            card.begin(NSPoint(x:x,y:first.frame.maxY-30))
            card.move(NSPoint(x:x,y:y),ended:true)
        }
        if stack.detached.isEmpty {
            reorder(second.frame.midY-1)
            try check(first.frame.maxY < second.frame.minY && stack.detached.isEmpty, "portrait sort down")
            reorder(header.frame.midY)
            try checkLayout()
        }
        try check(reply.paths == [source.path] && reply.input.string.contains("two") && drafts.isEmpty, "draft moved")
        stack.fold.performClick(nil)
        stack.fold.performClick(nil)
        try check(stack.selected == "one" && reply.paths == [source.path] &&
                  reply.input.string.contains("two") && drafts.isEmpty, "fold lost or sent a draft")
        for control in [card.card!.actions[0],reply.attach,reply.send,reply.removeButtons[0]] {
            let point = control.convert(NSPoint(x:control.bounds.midX,y:control.bounds.midY),to:nil)
            try check(card.hitTest(point) === control, "missed action " + control.title)
        }
        try check(!first.isKeyWindow && card.card!.actions[0].frame.maxX <= card.bounds.width-34,
                  "activated panel or covered close button")
        card.card!.actions[0].performClick(nil)
        stack.askAttachment = { item, sender, open, done in
            precondition(open && sender == "Agent" && item.file == source.path)
            done(["status":"opened"])
        }
        card.card!.actions[1].performClick(nil)
        try check(revealed == nil && card.subtitle == card.card!.sender, "preview also opened Finder")
        stack.askAttachment = { _,_,_,done in done(["status":"unavailable"]) }
        card.card!.actions[1].performClick(nil)
        try check(revealed == source && stack.readerAvailable, "offline Finder fallback")
        drag(other,0,0)
        stack.stopTransition()
        try check(stack.selected == "two" && first.frame.height == compact, "only one expansion")
        try check(card.card!.labels.isEmpty && labels[0].superview == nil, "stale selection after collapse")
        try check(other.card!.reply == nil && reply.isHidden, "remote reply or leaked draft")
        try check(other.card!.actions[0].title == "Relay Reader", "ambiguous relay destination")
        other.card!.actions[0].performClick(nil)
        try check(opened == ["Agent/42","Agent/-"], "wrong Reader target")
        stack.openReader = { _,_ in false }
        other.card!.actions[0].performClick(nil)
        try check(!stack.readerAvailable && other.card!.actions[0].title.contains("offline") &&
                  card.card!.actions[0].primary, "refresh only the visible Reader action")
        drag(other,0,0)
        stack.stopTransition()
        try check(stack.selected == nil && !stack.animating, "collapse")
        reply.submit()
        try check(drafts.isEmpty, "hidden reply was sent")
        drag(card,0,0)
        stack.stopTransition()
        try check(first.makeFirstResponder(reply.input), "cannot focus reply")
        let mask = StickerMask.shared
        let prefs = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at:prefs) }
        let initial = StickerMask()
        try check(!initial.photo, "default pixel art")
        initial.load(Data(#"{"prefs":{"oc-settings-portrait-style":"photo"}}"#.utf8))
        try check(initial.photo && !initial.blocked, "photo preference")
        initial.load(Data(#"{"prefs":{"oc-settings-portrait-style":"pixel"}}"#.utf8))
        try check(!initial.photo && !initial.blocked, "return to pixel art")
        initial.observe(prefs)
        try check(!initial.blocked, "absent preferences")
        initial.load(Data(#"{"prefs":{"other":42}}"#.utf8))
        try check(!initial.blocked, "new install without Demo")
        initial.load(nil,unreadable:true)
        try check(initial.blocked, "unreadable first preferences")
        initial.load(try demo(true))
        try check(initial.text("Agent") == "*****", "unrelated numeric setting disabled Demo")
        let corrupt = StickerMask()
        corrupt.load(Data("{".utf8))
        try check(corrupt.blocked && corrupt.text("Agent").isEmpty, "malformed first preferences")
        corrupt.load(try demo(false))
        corrupt.load(nil,unreadable:true)
        try check(!corrupt.blocked, "lost last known off")
        try demo(false).write(to:prefs,options:.atomic)
        mask.observe(prefs)
        try demo(true).write(to:prefs,options:.atomic)
        let until = Date(timeIntervalSinceNow:2)
        while reply.input.displayText == reply.input.string && Date() < until {
            RunLoop.main.run(until:Date(timeIntervalSinceNow:0.01))
        }
        try check(mask.text("Agent") == "*****" && mask.text("質問") == "＊＊" &&
                  mask.text("/private/tmp/example") == "[path]", "shared JS mask")
        try check(reply.input.displayText == "**** one\n**** two", "draft visible")
        try check(reply.removeButtons[0].superview?.toolTip == "*****.swift", "attachment visible")
        let masked = card.card!.labels
        for label in masked { label.clipboard = board }
        try check(masked[0].string.contains("＊＊") && masked[1].string == "Check [path] then reply." &&
                  masked[2].string == "echo '*****' [path]", "unmasked text view")
        masked[1].setSelectedRange((masked[1].string as NSString).range(of:"[path] then"))
        masked[1].copy(nil)
        try check(board.string(forType:.string) == "/example/report then", "copy after a shortened path")
        copyButton.performClick(nil)
        try check(board.string(forType:.string) == "echo 'Agent' /example/report" && drafts.isEmpty,
                  "masked command copy changed the original")
        let changes = board.changeCount
        mask.load(nil)
        try check(mask.blocked && mask.text("Agent").isEmpty, "lost Demo state")
        copyButton.performClick(nil)
        try check(masked.allSatisfy { $0.string.isEmpty } && board.changeCount == changes, "copied blocked text")
        mask.load(try demo(false))
        if bar.compact { bar.onClick?() }
        try check(!mask.blocked && reply.input.displayText == reply.input.string, "restored draft")
        mask.load(try demo(true))
        NotificationCenter.default.post(name:NSApplication.didChangeScreenParametersNotification,object:nil)
        for name in [NSWorkspace.didWakeNotification, NSWorkspace.screensDidWakeNotification,
                     NSWorkspace.activeSpaceDidChangeNotification] {
            NSWorkspace.shared.notificationCenter.post(name:name,object:nil)
        }
        try check(closed == 0 && stack.cards["one"] === first && reply.hasDraft &&
                  reply.paths == [source.path], "lost sticker or draft on display, wake or Space change")
        if live { try check(header.isVisible && first.isVisible, "lost stickers on wake") }
        let shortcut = NSEvent.keyEvent(with:.keyDown,location:.zero,modifierFlags:.command,
            timestamp:0,windowNumber:first.windowNumber,context:nil,characters:"\r",
            charactersIgnoringModifiers:"\r",isARepeat:false,keyCode:36)!
        try check(reply.input.performKeyEquivalent(with:shortcut) && drafts.count == 1, "reply shortcut")
        reply.submit()
        let submittedFiles = drafts.first?["files"] as? [[String:String]]
        try check(drafts.first?["text"] as? String == "Line one\nLine two", "sent masked draft")
        mask.load(try demo(false))
        try check(drafts.count == 1 && drafts[0]["pin"] as? String == "original" &&
                  submittedFiles?.count == 1 && submittedFiles?.first?["path"] == source.path &&
                  submittedFiles?.first?["sourceVersion"]?.split(separator:":").count == 5 &&
                  drafts[0]["question"] as? String == items[0].text && drafts[0]["session"] as? String == "Agent",
                  "wrong destination, attachment or duplicate")
        finishSend?(["status":"refused"])
        try check(!reply.locked && reply.hasDraft && reply.paths == [source.path], "refusal lost draft")
        reply.send.performClick(nil)
        try check(drafts.count == 2, "send button")
        mask.load(try demo(true))
        finishSend?(["status":"accepted"])
        mask.load(try demo(false))
        try check(!reply.hasDraft && reply.locked, "accepted draft retained")
        try check(stack.cards["one"] == nil && stack.cards.count == 3 && closed == 0,
                  "accepted reply must close only its question")
        for item in request.items.dropFirst() {
            let close = stack.cards[item.id]!.contentView!.subviews.compactMap { $0 as? CloseButton }.first!
            close.performClick(nil)
            try check(stack.cards[item.id] == nil, "dismissal")
            try checkLayout()
        }
        try check(closed == 1 && !header.isVisible && opened.count == 2, "dismiss opened Reader")
        print("PASS 4 stickers: layout, reorder, detach, gather, Reader, drafts, files, send, dismiss")
    }

    // WindowServer resolves a real hit target, without injecting an input event.
    static func hitTest(on screen: NSScreen) throws {
        let before = NSWorkspace.shared.frontmostApplication?.processIdentifier
        let area = CGRect(origin: .zero, size: screen.frame.size)
        let x = area.width - 340, y = area.height - 182
        let note = Note(id: "probe", text: "Click-through test", x: x, y: y, marks: [
            Mark(type: .line, x: x-40, y: y+32, toX: x-8, toY: y+32)
        ])
        let item = try Callout(note, in: area, usable: area, senderName: "ORRERY")
        let overlay = Overlay(items: [item], frame: screen.frame)
        let backingRect = CGRect(x: x-42, y: y-6, width: item.label.width+48, height: item.label.height+12)
        let behind = NSPanel(contentRect: Display.global(backingRect, on: screen.frame),
                             styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        behind.hidesOnDeactivate = false
        behind.backgroundColor = .darkGray
        behind.level = .floating
        behind.orderFrontRegardless()
        defer { overlay.finish("test"); behind.orderOut(nil) }
        overlay.present(seconds: 4)
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.2))
        func target(_ dx: CGFloat, _ dy: CGFloat) -> Int {
            let point = NSPoint(x: screen.frame.minX + dx, y: screen.frame.maxY - dy)
            return NSWindow.windowNumber(at: point, belowWindowWithWindowNumber: 0)
        }
        try check(overlay.drawing.frame == screen.frame, "wrong display frame")
        try check(target(x+30, y+30) == behind.windowNumber, "label blocked a click")
        try check(target(x-20, y+32) == behind.windowNumber, "line blocked a click")
        try check(target(item.closeRect.midX, item.closeRect.midY) == overlay.controls[note.id]?.windowNumber,
                  "close button missed")
        try check(NSWorkspace.shared.frontmostApplication?.processIdentifier == before, "frontmost app changed")
        try check(!overlay.drawing.isKeyWindow && !overlay.controls.values.contains { $0.isKeyWindow }, "key window")
        print("PASS hit targets, frame and focus on \(screen.frame) @\(screen.backingScaleFactor)x")
        var reason = ""
        overlay.onEnd = { reason = $0 }
        NotificationCenter.default.post(name: NSApplication.didChangeScreenParametersNotification, object: NSApp)
        try check(reason == "layout_changed" && !overlay.drawing.isVisible, "close on display change")
    }
}

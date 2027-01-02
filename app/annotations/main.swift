import AppKit
import MachO

let usage = """
Usage: orrery-annotate screens | demo [--wait] | show [--wait] | stickers [--wait]
  screens     Print display IDs, dimensions and scale as JSON.
  demo        Show an example on the primary display for 15 seconds.
  show        Read one JSON request from stdin. Use display 0 for primary.
  stickers    Drag to reorder or snap, fold the stack, or click for details, Reader and local replies.
  --wait      Stay attached and report dismissals and expiry as JSON lines.
Example:
  echo '{"display":0,"seconds":30,"items":[{"id":"review","text":"Check this value","x":150,"y":100,"marks":[{"type":"circle","x":100,"y":130,"radius":24}]}]}' | scripts/orrery-annotate show
"""

func emit(_ object: [String: Any], to handle: FileHandle = .standardOutput) {
    if let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]) {
        handle.write(data + Data([10]))
    }
}

func readInput() -> Data {
    var data = Data()
    while data.count <= Request.byteLimit {
        let chunk = FileHandle.standardInput.readData(ofLength: Request.byteLimit + 1 - data.count)
        if chunk.isEmpty { break }
        data.append(chunk)
    }
    return data
}

// Do not tie an agent to the lifetime of the panels. Wait for AppKit to order
// the windows, not merely for a successful spawn.
func launch(_ mode: String, wait:Bool = false) throws {
    let child = Process()
    let reply = Pipe()
    // The enclosing .app's CFBundleExecutable is the cockpit. Relaunch
    // the helper itself even when invoked from Contents/MacOS or via a link.
    var length: UInt32 = 0
    _ = _NSGetExecutablePath(nil, &length)
    var path = [CChar](repeating: 0, count: Int(length))
    guard length > 0, _NSGetExecutablePath(&path, &length) == 0 else {
        throw AnnotationError("Cannot locate the annotation executable")
    }
    child.executableURL = URL(fileURLWithPath: String(cString: path)).resolvingSymlinksInPath()
    child.arguments = [mode, wait ? "--watch" : "--worker"]
    child.standardInput = FileHandle.standardInput
    child.standardOutput = reply
    child.standardError = FileHandle.nullDevice
    try child.run()
    if wait {
        try StickerInbox.relayWait(from:reply.fileHandleForReading,to:.standardOutput)
        return
    }
    let response = reply.fileHandleForReading.readDataToEndOfFile()
    guard let value = try? JSONSerialization.jsonObject(with: response) as? [String: Any] else {
        throw AnnotationError("No display acknowledgement. Check the screen before retrying.")
    }
    if value["status"] as? String == "shown" {
        emit(value)
    } else {
        emit(value, to: .standardError)
        // The app reads 3 as "nothing was shown". No answer at all stays uncertain.
        exit(value["status"] as? String == "error" ? 3 : 1)
    }
}

final class Presenter: NSObject, NSApplicationDelegate {
    let mode: String
    let worker: Bool
    private var layer: Overlay?
    private var stack: StickerStack?
    private let inbox = StickerInbox()
    private var watchers = [UUID:([String:Any]) -> Bool]()

    private func acknowledge(_ request:Request, keys:[String], display:UInt32,
                             output:FileHandle, wait:Bool) {
        guard StickerInbox.write(["status":"shown","display":display,"persistent":true,"pid":getpid(),
                            "ids":request.items.map(\.id),"layout":"stack",
                            "readerAvailable":stack?.readerAvailable == true],to:output) else { return }
        guard wait else { try? output.close(); return }
        // An abandoned --wait pipe must never stall the display's other cards.
        _ = fcntl(output.fileDescriptor,F_SETFL,O_NONBLOCK)
        // A --wait client sees only its own original IDs and ends with its last card.
        var ids = Dictionary(uniqueKeysWithValues:zip(keys,request.items.map(\.id)))
        watchers[UUID()] = { event in
            guard event["status"] as? String != "closed" else { return false }
            var message = event
            if let key = event["id"] as? String {
                guard let original = ids[key] else { return true }
                message["id"] = original
                if event["status"] as? String == "dismissed" { ids[key] = nil }
            }
            if let order = event["ids"] as? [String] { message["ids"] = order.compactMap { ids[$0] } }
            guard StickerInbox.write(message,to:output) else { return false }
            if ids.isEmpty {
                StickerInbox.write(["status":"closed","reason":"dismissed"],to:output)
                try? output.close()
                return false
            }
            return true
        }
    }

    init(mode: String, worker: Bool) {
        self.mode = mode
        self.worker = worker
    }

    private func present(_ request:Request, in stack:StickerStack, agent:String?, provider:String?,
                         display:UInt32, output:FileHandle, wait:Bool) {
        let sync = request.items.first?.sync
        stack.checkDisplay(sync) { [weak self, weak stack] allowed in
            guard let self, let stack else { return }
            do {
                guard allowed else { throw AnnotationError("Sticker is not pending") }
                let keys = try stack.prepend(request.items,agent:agent,provider:provider,checked:sync)
                if !stack.header.isVisible { try stack.show() }
                self.acknowledge(request,keys:keys,display:stack.currentDisplay ?? display,output:output,wait:wait)
            } catch {
                StickerInbox.write(["status":"error","message":(error as? AnnotationError)?.description ?? "Sticker operation failed"],to:output)
                try? output.close()
                stack.finishIfIdle()
            }
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            let screens = NSScreen.screens
            guard let primary = screens.first else { throw AnnotationError("No active display") }
            let displays = try screens.map { try Display(screen: $0, primaryScreen: primary) }
            if mode == "screens" {
                FileHandle.standardOutput.write(try JSONEncoder().encode(displays) + Data([10]))
                exit(0)
            }
            let peer = mode == "peer-stickers"
            let restore = mode == "restore-stickers" ? UInt32(args[1]) : nil
            let input = mode == "demo" ? Data() : readInput()
            let request: Request
            if let restore {
                request = Request(display:restore,seconds:nil,items:[])
            } else if mode == "demo" {
                request = Request.demo(on:displays[0])
            } else {
                request = try Request.parse(input,stickers:mode == "stickers" || peer)
            }
            // Keep the original storage and inbox ID if the display was unplugged.
            guard let index = displays.firstIndex(where: { request.display == 0 || $0.id == request.display }) ?? restore.map({ _ in 0 }) else {
                throw AnnotationError("Unknown display. Run screens again.")
            }
            let screen = screens[index], display = displays[index]
            var name = "ORRERY"
            if let agent = ProcessInfo.processInfo.environment["AGENT_NAME"],
               agent.range(of: #"\A[A-Za-z0-9_-]{1,32}\z"#, options: .regularExpression) != nil {
                name += "  ·  " + agent
            }
            if mode == "stickers" || peer || restore != nil {
                let owner = restore ?? display.id
                let agent = peer ? nil : ProcessInfo.processInfo.environment["AGENT_NAME"]
                guard restore != nil || peer || name != "ORRERY" else { throw AnnotationError("A known AGENT_NAME is required") }
                if peer && StickerLink.receiver() == nil { throw AnnotationError("ORRERY offline") }
                let wait = args.last == "--watch"
                let provider = request.provider ?? StickerIdentity.provider(nil,env:ProcessInfo.processInfo.environment)
                let connection = try inbox.connect(display:owner) { [weak self] delivery, output in
                    guard let self, let stack = self.stack else { throw AnnotationError("Sticker list closed") }
                    if delivery.reconcile == true {
                        let key: StickerSync.Key?
                        if delivery.request.isEmpty { key = nil }
                        else { key = try JSONDecoder().decode(StickerSync.Key.self,from:delivery.request) }
                        stack.reconcile(key)
                        try? output.close()
                        return
                    }
                    let next = try Request.parse(delivery.request,stickers:true)
                    guard next.display == 0 || next.display == owner,
                          delivery.agent.map({ $0.range(of:#"\A[A-Za-z0-9_-]{1,32}\z"#,options:.regularExpression) != nil }) ?? true
                          else { throw AnnotationError("Invalid sticker destination") }
                    self.present(next,in:stack,agent:delivery.agent,provider:next.provider ?? delivery.provider,
                                 display:display.id,output:output,wait:delivery.wait)
                }
                if let connection {
                    let message = StickerInbox.Delivery(request:input,agent:agent,provider:provider,wait:wait,reconcile:restore != nil)
                    try connection.write(contentsOf:JSONEncoder().encode(message))
                    shutdown(connection.fileDescriptor,SHUT_WR)
                    if restore != nil { StickerInbox.awaitClose(connection); exit(0) }
                    var received = false
                    while true {
                        let data = connection.availableData
                        if data.isEmpty { break }
                        received = true
                        try FileHandle.standardOutput.write(contentsOf:data)
                    }
                    // The open list may still show it, so this is not a failure to show.
                    guard received else { exit(1) }
                    exit(0)
                }
                // A close hint must never start a display or replay unrelated cards.
                if restore != nil && !input.isEmpty { inbox.closeList(); exit(0) }
                let store = try PendingStickers(display:owner)
                let stack = try StickerStack(items:[],agent:nil,screen:screen,store:store,owner:owner,
                                             restorePlacement:restore != nil || request.display == 0)
                self.stack = stack
                stack.report = { [weak self] event in
                    guard let self else { return }
                    self.watchers = self.watchers.filter { $0.value(event) }
                }
                stack.end = { [weak self] in self?.inbox.closeList(); NSApp.terminate(nil) }
                if !stack.cards.isEmpty { try stack.show() }
                stack.reconcile(nil)
                if restore != nil { stack.finishIfIdle(); return }
                present(request,in:stack,agent:agent,provider:provider,display:display.id,
                        output:.standardOutput,wait:wait)
                return
            }
            guard let seconds = request.seconds else { throw AnnotationError("Missing seconds") }
            let items = try Callout.layout(request.items, in: CGRect(origin: .zero, size: screen.frame.size),
                                           usable: display.usable, sender: name)
            let overlay = Overlay(items: items, frame: screen.frame)
            layer = overlay
            if !worker {
                overlay.onDismiss = { id in emit(["status": "dismissed", "id": id]) }
            }
            overlay.onEnd = { [worker] reason in
                if !worker { emit(["status": "closed", "reason": reason]) }
                NSApp.terminate(nil)
            }
            overlay.present(seconds: seconds)
            guard overlay.drawing.isVisible, overlay.controls.values.allSatisfy({ $0.isVisible }) else {
                throw AnnotationError("Could not order the annotation windows")
            }
            emit(["status": "shown", "display": display.id, "seconds": seconds, "pid": getpid(),
                  "ids": items.map(\.id)])
            if worker { FileHandle.standardOutput.closeFile() }
        } catch {
            emit(["status": "error", "message": (error as? AnnotationError)?.description ?? "Annotation operation failed"],
                 to: worker ? .standardOutput : .standardError)
            exit(1)
        }
    }
}

let args = Array(CommandLine.arguments.dropFirst())
if args.isEmpty || args == ["--help"] || args == ["-h"] {
    print(usage)
    exit(0)
}
let mode = args[0]
if ["show", "stickers", "peer-stickers"].contains(mode) && isatty(STDIN_FILENO) != 0 {
    emit(["status": "error", "message": "Pipe one JSON request into show."], to: .standardError)
    exit(2)
}
guard args == ["screens"] || (mode == "restore-stickers" && args.count == 2 && UInt32(args[1]) != nil) || (["show", "demo", "stickers", "peer-stickers"].contains(mode) &&
      (args.count == 1 || args == [mode, "--wait"] || args == [mode, "--worker"] || args == [mode, "--watch"])) else {
    FileHandle.standardError.write(Data((usage + "\n").utf8))
    exit(2)
}

let watching = ["stickers","peer-stickers"].contains(mode) && args.last == "--wait"
if mode != "screens" && (args.count == 1 || watching) {
    do { try launch(mode,wait:watching) }
    catch {
        emit(["status": "error", "message": (error as? AnnotationError)?.description ?? "Annotation launch failed"], to: .standardError)
        exit(1)
    }
} else {
    let worker = mode == "restore-stickers" || args.last == "--worker" || args.last == "--watch"
    if worker { signal(SIGHUP, SIG_IGN); signal(SIGPIPE, SIG_IGN) }
    let app = NSApplication.shared
    app.setActivationPolicy(.accessory)
    let presenter = Presenter(mode: mode, worker: worker)
    app.delegate = presenter
    withExtendedLifetime(presenter) { app.run() }
}

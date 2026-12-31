import AppKit
import JavaScriptCore
import MachO

// One stack per helper. Only demo mode starts a JS context, using the exact
// cockpit source linked into the executable. Preferences are data, never code.
final class StickerMask {
    static let shared = StickerMask()
    private struct State: Decodable, Equatable {
        let version: Int
        let on: Bool
        let words: [String]
        let hideLocations: Bool?
    }
    private var state: State?
    private var mask: JSValue?
    private var watcher: DispatchSourceFileSystemObject?
    private var labels = [String:String]()
    private(set) var blocked = false
    private(set) var allowsVoice = false
    private(set) var photo = false
    static let changed = Notification.Name("StickerMaskChanged")

    private static func compile(_ value:State) -> JSValue? {
        guard let raw = _dyld_get_image_header(0), let context = JSContext() else { return nil }
        let header = UnsafeRawPointer(raw).assumingMemoryBound(to:mach_header_64.self)
        var count: UInt = 0
        guard let bytes = getsectiondata(header,"__TEXT","__sticker_mask",&count) else { return nil }
        context.evaluateScript(String(decoding:UnsafeBufferPointer(start:bytes,count:Int(count)),as:UTF8.self))
        let home = ProcessInfo.processInfo.environment["HOME"] ?? NSHomeDirectory()
        let host = ProcessInfo.processInfo.hostName
        let config: [String:Any] = ["users":[NSUserName(), (home as NSString).lastPathComponent],
            "hosts":[host,String(host.prefix(while: { $0 != "." }))], "words":value.words,
            "hideLocations":value.hideLocations ?? false]
        guard let api = context.objectForKeyedSubscript("OrreryDemoMask"),
              let instance = api.invokeMethod("create",withArguments:[config]),
              instance.forProperty("active")?.toBool() == true else { return nil }
        return instance
    }

    func load(_ data: Data?, unreadable: Bool = false) {
        // Demo and portrait preferences share one file and watcher.
        let root = data.flatMap { try? JSONSerialization.jsonObject(with:$0) } as? [String:Any]
        let prefs = root?["prefs"] as? [String:Any]
        let wasPhoto = photo
        if !unreadable && (data == nil || prefs != nil) {
            photo = prefs?["oc-settings-portrait-style"] as? String == "photo"
        }
        var notify = photo != wasPhoto
        defer {
            if notify { NotificationCenter.default.post(name:Self.changed,object:self) }
        }
        let raw = prefs?["orrery.demo.shared.v1"]
        let next = (raw as? String).flatMap { try? JSONDecoder().decode(State.self,from:Data($0.utf8)) }
        let safe = !unreadable && (data == nil || prefs != nil) &&
            (raw == nil ? state?.on != true : next?.version == 1 && next?.on == false)
        if allowsVoice != safe { allowsVoice = safe; notify = true }
        if let next, next.version == 1 {
            guard next != state || blocked else { return }
            state = next
            mask = next.on ? Self.compile(next) : nil
            blocked = next.on && mask == nil
        } else {
            // No file or no Demo setting is normal on a new install. An
            // unreadable existing file is not proof that Demo is off.
            let invalid = unreadable || (data != nil && prefs == nil) || raw != nil
            let hide = state?.on ?? invalid
            guard blocked != hide else { return }
            blocked = hide
            mask = nil
        }
        labels.removeAll()
        notify = true
    }

    // Cockpit replaces prefs.json atomically. Re-arm on the new inode before
    // reading. For a new installation, observe creation in the parent directory.
    func observe(_ file: URL) {
        watcher?.cancel()
        let fd = open(file.path,O_EVTONLY | O_CLOEXEC)
        let descriptor = fd >= 0 ? fd : open(file.deletingLastPathComponent().path,O_EVTONLY | O_CLOEXEC)
        if descriptor >= 0 {
            let source = DispatchSource.makeFileSystemObjectSource(fileDescriptor:descriptor,
                eventMask:[.rename,.delete,.write,.revoke], queue:.main)
            source.setCancelHandler { close(descriptor) }
            source.setEventHandler { [weak self] in self?.observe(file) }
            watcher = source
            source.resume()
        }
        do { load(try Data(contentsOf:file)) }
        catch { load(nil,unreadable:(error as? CocoaError)?.code != .fileReadNoSuchFile) }
    }
    deinit { watcher?.cancel() }

    func text(_ original:String, draft:Bool = false) -> String {
        if blocked { return "" }
        guard let mask else { return original }
        if !draft, let label = labels[original] { return label }
        let result = mask.invokeMethod("mask",withArguments:[original])
        let shown = result?.isString == true ? result?.toString() ?? "" : ""
        if !draft && labels.count < 100 { labels[original] = shown }
        return shown
    }

    // Both AppKit and the cockpit's offset map count UTF-16 units. A short
    // [path] or [URL] can stand for a much longer substring of the original.
    func selection(in original:String, shown:String, range:NSRange) -> String? {
        guard !blocked, range.length > 0, range.location != NSNotFound,
              NSMaxRange(range) <= shown.utf16.count, shown == text(original) else { return nil }
        if range.length == shown.utf16.count { return original }
        var source = range
        if let mask, shown != original {
            guard let ranges = mask.invokeMethod("project",withArguments:[original])?.forProperty("ranges"),
                  let api = mask.context.objectForKeyedSubscript("OrreryDemoMask"),
                  let start = api.invokeMethod("originalOffset",withArguments:[range.location,ranges])?.toInt32(),
                  let end = api.invokeMethod("originalOffset",withArguments:[NSMaxRange(range),ranges,true])?.toInt32(),
                  start >= 0, end > start, end <= original.utf16.count else { return nil }
            source = NSRange(location:Int(start),length:Int(end-start))
        }
        let value = original as NSString
        return value.substring(with:value.rangeOfComposedCharacterSequences(for:source))
    }

    func styled(_ original:NSAttributedString) -> NSAttributedString {
        let shown = text(original.string)
        guard shown != original.string, original.length > 0 else { return original }
        return NSAttributedString(string:shown,attributes:original.attributes(at:0,effectiveRange:nil))
    }
}

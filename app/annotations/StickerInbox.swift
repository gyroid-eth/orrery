import AppKit
import CryptoKit

// Only the first worker on a display listens. The startup lock covers
// connect-or-bind, never the lifetime of a card or a waiting CLI.
final class StickerInbox {
    struct Delivery: Codable {
        let request: Data
        let agent: String?
        let provider: String?
        let wait: Bool
        var reconcile: Bool?
    }

    private var listener: DispatchSourceRead?
    private var path: String?
    private let queue = DispatchQueue(label:"orrery.stickers.receive")
    private let failure = AnnotationError("Cannot contact the sticker list")

    // A closing list can disappear between connect and accept. Re-elect once
    // before sending any request bytes. Never replay an ambiguous submission.
    func connect(display:UInt32, receive:@escaping (Delivery,FileHandle) throws -> Void) throws -> FileHandle? {
        for _ in 0..<2 {
            guard let peer = try connectOrListen(display:display,receive:receive) else { return nil }
            var ready:UInt8 = 0
            let count = Darwin.read(peer.fileDescriptor,&ready,1)
            if count == 1 && ready == 1 { return peer }
            guard count == 0 || (count < 0 && errno == ECONNRESET) else { throw failure }
        }
        throw failure
    }

    private func connectOrListen(display:UInt32, receive:@escaping (Delivery,FileHandle) throws -> Void) throws -> FileHandle? {
        guard let executable = Bundle.main.executableURL?.resolvingSymlinksInPath().path else { throw failure }
        let key = SHA256.hash(data:Data(executable.utf8)).prefix(8).map { String(format:"%02x",$0) }.joined()
        let base = FileManager.default.temporaryDirectory.appendingPathComponent("os-\(key)-\(display)").path
        let lock = open(base+".lock",O_CREAT | O_EXLOCK | O_NOFOLLOW | O_CLOEXEC | O_RDWR,0o600)
        guard lock >= 0 else { throw failure }
        defer { close(lock) }
        var address = sockaddr_un()
        address.sun_family = sa_family_t(AF_UNIX)
        address.sun_len = UInt8(MemoryLayout<sockaddr_un>.size)
        let bytes = Array(base.utf8) + [0]
        guard bytes.count <= MemoryLayout.size(ofValue:address.sun_path) else { throw failure }
        withUnsafeMutableBytes(of:&address.sun_path) { $0.copyBytes(from:bytes) }
        return try withUnsafePointer(to:&address) { p in
            try p.withMemoryRebound(to:sockaddr.self,capacity:1) { addr in
                let length = socklen_t(MemoryLayout<sockaddr_un>.size)
                let client = socket(AF_UNIX,SOCK_STREAM,0)
                guard client >= 0 else { throw failure }
                if Darwin.connect(client,addr,length) == 0 {
                    guard let peer = Self.peer(client,executable) else { throw failure }
                    return peer
                }
                let reason = errno
                close(client)
                guard reason == ENOENT || reason == ECONNREFUSED else { throw failure }
                if reason == ECONNREFUSED { unlink(base) }
                let fd = socket(AF_UNIX,SOCK_STREAM,0)
                guard fd >= 0 else { throw failure }
                guard bind(fd,addr,length) == 0, listen(fd,16) == 0,
                      fcntl(fd,F_SETFL,O_NONBLOCK) == 0 else { close(fd); throw failure }
                path = base
                let source = DispatchSource.makeReadSource(fileDescriptor:fd,queue:queue)
                source.setCancelHandler { close(fd) }
                source.setEventHandler { [weak self] in
                    let incoming = accept(fd,nil,nil)
                    guard incoming >= 0, let peer = Self.peer(incoming,executable) else { return }
                    // Set the socket up while the peer still waits for the ready
                    // byte. macOS refuses these calls once the peer has closed,
                    // and a close hint would be dropped with its data unread.
                    var timeout = timeval(tv_sec:5,tv_usec:0)
                    guard fcntl(incoming,F_SETFL,0) == 0,
                          setsockopt(incoming,SOL_SOCKET,SO_RCVTIMEO,&timeout,socklen_t(MemoryLayout.size(ofValue:timeout))) == 0
                          else { return }
                    // The main queue also handles the last dismiss. A peer
                    // receives permission only while the list is still open.
                    let ready = DispatchQueue.main.sync {
                        guard self?.path != nil else { return false }
                        do { try peer.write(contentsOf:Data([1])); return true }
                        catch { return false }
                    }
                    guard ready else { return }
                    // Base64 envelope around the original bounded request.
                    let limit = 2 * Request.byteLimit
                    var data = Data()
                    do {
                        while data.count < limit, let chunk = try peer.read(upToCount:limit-data.count), !chunk.isEmpty {
                            data.append(chunk)
                        }
                    } catch { return }
                    guard data.count < limit,
                          let delivery = try? JSONDecoder().decode(Delivery.self,from:data) else { return }
                    DispatchQueue.main.async {
                        do { try receive(delivery,peer) }
                        catch {
                            Self.write(["status":"error","message":(error as? AnnotationError)?.description ?? "Sticker operation failed"],to:peer)
                            try? peer.close()
                        }
                    }
                }
                listener = source
                source.resume()
                return nil
            }
        }
    }

    // A delivery without a reply ends when the list closes its side. Leaving
    // earlier loses it on a list from an older build that is still running.
    static func awaitClose(_ handle:FileHandle) {
        var end = pollfd(fd:handle.fileDescriptor,events:Int16(POLLIN),revents:0)
        _ = poll(&end,1,5000)
    }

    private static func peer(_ fd:Int32,_ executable:String) -> FileHandle? {
        let handle = FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        var pid:pid_t = 0, flag:Int32 = 1
        var size = socklen_t(MemoryLayout.size(ofValue:pid))
        var uid:uid_t = 0, gid:gid_t = 0
        guard getpeereid(fd,&uid,&gid) == 0, uid == geteuid(),
              getsockopt(fd,SOL_LOCAL,LOCAL_PEERPID,&pid,&size) == 0,
              NSRunningApplication(processIdentifier:pid)?.executableURL?.resolvingSymlinksInPath().path == executable,
              setsockopt(fd,SOL_SOCKET,SO_NOSIGPIPE,&flag,socklen_t(MemoryLayout.size(ofValue:flag))) == 0
              else { return nil }
        return handle
    }

    @discardableResult
    static func write(_ object:[String:Any],to handle:FileHandle) -> Bool {
        do {
            try handle.write(contentsOf:JSONSerialization.data(withJSONObject:object) + Data([10]))
            return true
        } catch {
            try? handle.close()
            return false
        }
    }

    // Pipe reads may split a JSON line or combine several. Only the per-batch
    // watcher emits closed, after its own last dismissal.
    static func relayWait(from pipe:FileHandle, to output:FileHandle) throws {
        var pending = Data(), shown = false
        let invalid = AnnotationError("Sticker stream ended without a confirmed close")
        while true {
            let chunk = pipe.availableData
            guard !chunk.isEmpty else { throw invalid }
            pending.append(chunk)
            while let end = pending.firstIndex(of:10) {
                let line = pending[...end]
                guard let event = try JSONSerialization.jsonObject(with:line) as? [String:Any],
                      let status = event["status"] as? String, !status.isEmpty, status != "error",
                      shown ? status != "shown" : status == "shown" else { throw invalid }
                try output.write(contentsOf:line)
                if status == "closed" { return }
                shown = true
                pending.removeSubrange(...end)
            }
            guard pending.count <= Request.byteLimit else { throw invalid }
        }
    }

    func closeList() {
        listener?.cancel()
        if let path { unlink(path) }
        path = nil
    }
    deinit { closeList() }
}

// One writer per display, including across helper upgrades. Keep the key
// separate from the encrypted snapshot. POSIX access is independent of the ad-hoc
// CDHash and never asks Security.framework to authorize a new executable.
// This protects against other users and disclosure of pending files alone,
// not an attacker running as this user or a backup containing both files.
final class PendingStickers {
    struct Receipt: Codable {
        let action: String
        let sync: StickerSync
        let operation: String
    }
    private struct Snapshot: Codable {
        let entries: [Entry]
        let receipts: [Receipt]
    }
    var receipts = [Receipt]()
    struct Entry: Codable {
        let note: Note
        let agent: String?
        let provider: String?
        var route: String?
        var terminal: String?
        var unconfirmed: Bool?
    }
    struct Placement: Codable, Equatable {
        let display: UInt32
        let x: CGFloat
        let y: CGFloat
        var placedX: CGFloat?
        var placedY: CGFloat?
    }

    static let root = URL(fileURLWithPath:NSHomeDirectory())
        .appendingPathComponent("Library/Application Support/com.orrery.app/StickerState")
    private let file: URL
    private let placementFile: URL
    private let key: SymmetricKey
    private let lock: FileHandle
    private let context: Data

    init(display:UInt32, root:URL = PendingStickers.root) throws {
        let failure = AnnotationError("Cannot secure pending stickers")
        let manager = FileManager.default
        try manager.createDirectory(at:root,withIntermediateDirectories:true,
                                    attributes:[.posixPermissions:0o700])
        var info = stat()
        guard lstat(root.path,&info) == 0, info.st_uid == getuid(),
              info.st_mode & S_IFMT == S_IFDIR, info.st_mode & 0o077 == 0 else { throw failure }
        file = root.appendingPathComponent("\(display).pending")
        placementFile = root.appendingPathComponent("\(display).placement")
        context = Data("stickers-v1-\(display)".utf8)
        let flags = O_RDWR | O_NOFOLLOW | O_CLOEXEC | O_EXLOCK
        let owner = open(file.path+".lock",flags | O_CREAT | O_NONBLOCK,0o600)
        guard owner >= 0 else { throw AnnotationError("Sticker list already in use") }
        lock = FileHandle(fileDescriptor:owner,closeOnDealloc:true)
        let path = root.appendingPathComponent("storage.key").path
        let fd = open(path,flags | O_CREAT,0o600)
        guard fd >= 0 else { throw failure }
        defer { close(fd) }
        guard fstat(fd,&info) == 0, info.st_uid == getuid(), info.st_nlink == 1,
              info.st_mode & S_IFMT == S_IFREG, info.st_mode & 0o077 == 0 else { throw failure }
        let handle = FileHandle(fileDescriptor:fd,closeOnDealloc:false)
        let check = root.appendingPathComponent("storage.check")
        if info.st_size == 0 {
            guard try !manager.contentsOfDirectory(atPath:root.path).contains(where:{$0.hasSuffix(".pending") || $0 == "storage.check"})
                else { throw failure }
            let fresh = SymmetricKey(size:.bits256)
            try handle.write(contentsOf:fresh.withUnsafeBytes { Data($0) })
            try handle.synchronize()
            key = fresh
            try fresh.withUnsafeBytes { try Data(SHA256.hash(data:Data($0))).write(to:check,options:.atomic) }
        } else {
            guard info.st_size == 32, let bytes = try handle.readToEnd(), bytes.count == 32 else { throw failure }
            key = SymmetricKey(data:bytes)
            // A changed key can also cause GCM authentication failures.
            // Never quarantine records when the key cannot be verified.
            let digest = Data(SHA256.hash(data:bytes))
            do {
                guard try Data(contentsOf:check) == digest else { throw failure }
            } catch CocoaError.fileReadNoSuchFile {
                // Upgrade an earlier store only after authenticating a snapshot.
                if let name = try manager.contentsOfDirectory(atPath:root.path).first(where:{$0.hasSuffix(".pending")}) {
                    let data = try Data(contentsOf:root.appendingPathComponent(name))
                    _ = try AES.GCM.open(AES.GCM.SealedBox(combined:data),using:key,
                                         authenticating:Data("stickers-v1-\(name.dropLast(8))".utf8))
                }
                try digest.write(to:check,options:.atomic)
            }
        }
    }

    func load() throws -> [Entry] {
        receipts = []
        let bytes: Data
        do { bytes = try Data(contentsOf:file) }
        catch CocoaError.fileReadNoSuchFile { return [] }
        do {
            let box = try AES.GCM.SealedBox(combined:bytes)
            let clear = try AES.GCM.open(box,using:key,authenticating:context)
            if let legacy = try? JSONDecoder().decode([Entry].self,from:clear) { return legacy }
            let snapshot = try JSONDecoder().decode(Snapshot.self,from:clear)
            receipts = snapshot.receipts
            return snapshot.entries
        } catch CryptoKitError.authenticationFailure, CryptoKitError.incorrectParameterSize, is DecodingError {
            try FileManager.default.moveItem(at:file,to:file.appendingPathExtension("damaged-" + UUID().uuidString))
            NSLog("Quarantined damaged pending stickers")
            return []
        }
    }

    func save(_ entries:[Entry]) throws {
        if entries.isEmpty && receipts.isEmpty {
            if unlink(file.path) != 0 { throw AnnotationError("Cannot clear pending stickers") }
            return
        }
        let clear: Data
        if receipts.isEmpty { clear = try JSONEncoder().encode(entries) }
        else { clear = try JSONEncoder().encode(Snapshot(entries:entries,receipts:receipts)) }
        guard let bytes = try AES.GCM.seal(clear,using:key,authenticating:context).combined else {
            throw AnnotationError("Cannot encrypt pending stickers")
        }
        try bytes.write(to:file,options:.atomic)
    }

    func loadPlacement() -> Placement? {
        var info = stat()
        guard lstat(placementFile.path,&info) == 0, info.st_uid == getuid(),
              info.st_mode & S_IFMT == S_IFREG, info.st_size > 0, info.st_size <= 4096,
              let data = try? Data(contentsOf:placementFile),
              let placement = try? JSONDecoder().decode(Placement.self,from:data),
              placement.x.isFinite, placement.y.isFinite,
              placement.placedX.map(\.isFinite) ?? true,
              placement.placedY.map(\.isFinite) ?? true
        else { return nil }
        return placement
    }

    func savePlacement(_ placement:Placement) {
        guard placement.x.isFinite, placement.y.isFinite,
              placement.placedX.map(\.isFinite) ?? true,
              placement.placedY.map(\.isFinite) ?? true,
              let data = try? JSONEncoder().encode(placement) else { return }
        do {
            try data.write(to:placementFile,options:.atomic)
            _ = chmod(placementFile.path,0o600)
        } catch {
            NSLog("Could not save sticker placement")
        }
    }
}

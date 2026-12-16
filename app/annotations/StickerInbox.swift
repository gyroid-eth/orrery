import AppKit
import CryptoKit

// Only the first worker on a display listens. The startup lock covers
// connect-or-bind, never the lifetime of a card or a waiting CLI.
final class StickerInbox {
    struct Delivery: Codable {
        let request: Data
        let agent: String?
        let wait: Bool
    }

    private var listener: DispatchSourceRead?
    private var path: String?
    private let queue = DispatchQueue(label:"orrery.stickers.receive")
    private let failure = AnnotationError("Cannot contact the sticker list")

    func connect(display:UInt32, receive:@escaping (Delivery,FileHandle) throws -> Void) throws -> FileHandle? {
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
                source.setEventHandler {
                    let incoming = accept(fd,nil,nil)
                    guard incoming >= 0, let peer = Self.peer(incoming,executable) else { return }
                    var timeout = timeval(tv_sec:5,tv_usec:0)
                    guard fcntl(incoming,F_SETFL,0) == 0,
                          setsockopt(incoming,SOL_SOCKET,SO_RCVTIMEO,&timeout,socklen_t(MemoryLayout.size(ofValue:timeout))) == 0
                          else { return }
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
                            Self.write(["status":"error","message":String(describing:error)],to:peer)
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

    static func write(_ object:[String:Any],to handle:FileHandle) {
        if let line = try? JSONSerialization.data(withJSONObject:object) {
            try? handle.write(contentsOf:line + Data([10]))
        }
    }

    func closeList() {
        listener?.cancel()
        if let path { unlink(path) }
        path = nil
    }
    deinit { closeList() }
}

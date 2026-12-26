import WebKit

typealias SenderOrigin = (scheme: String, host: String, port: Int)

extension WKSecurityOrigin {
    var senderOrigin: SenderOrigin { (self.protocol, host, port) }
}

// Reader uses same-origin child frames for /reader-pane.
func connectedTo(_ home: URL?, _ origins: SenderOrigin...) -> Bool {
    guard let home, home.scheme == "https", let host = home.host, !origins.isEmpty else { return false }
    return origins.allSatisfy {
        $0.scheme == "https" && $0.host == host.lowercased()
            && ($0.port == 0 ? 443 : $0.port) == (home.port ?? 443)
    }
}

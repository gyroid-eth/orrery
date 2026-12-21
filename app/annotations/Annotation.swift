import AppKit

struct AnnotationError: Error, CustomStringConvertible {
    let description: String
    init(_ message: String) { description = message }
}

// All coordinates in a request are local to one display, in logical points.
struct Display: Encodable {
    let id: UInt32
    let primary: Bool
    let x, y, width, height, scale: CGFloat
    let usable: CGRect

    init(screen: NSScreen, primaryScreen: NSScreen) throws {
        guard let number = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else {
            throw AnnotationError("No display identifier")
        }
        id = number.uint32Value
        primary = screen == primaryScreen
        let frame = screen.frame
        x = frame.minX
        y = primaryScreen.frame.maxY - frame.maxY
        width = frame.width
        height = frame.height
        scale = screen.backingScaleFactor
        let visible = screen.visibleFrame
        usable = CGRect(x: visible.minX - frame.minX, y: frame.maxY - visible.maxY,
                        width: visible.width, height: visible.height)
    }

    // NSScreen is bottom-up. Only convert to global coordinates at the window boundary.
    static func global(_ rect: CGRect, on screen: CGRect) -> CGRect {
        CGRect(x: screen.minX + rect.minX, y: screen.maxY - rect.maxY,
               width: rect.width, height: rect.height)
    }
}

enum Ink: String, Codable {
    case coral, blue, gold, mint

    var color: NSColor {
        switch self {
        case .coral: return NSColor(srgbRed: 0.94, green: 0.25, blue: 0.20, alpha: 1)
        case .blue: return NSColor(srgbRed: 0.13, green: 0.53, blue: 0.98, alpha: 1)
        case .gold: return NSColor(srgbRed: 0.98, green: 0.66, blue: 0.10, alpha: 1)
        case .mint: return NSColor(srgbRed: 0.03, green: 0.71, blue: 0.57, alpha: 1)
        }
    }
}

struct Mark: Codable {
    enum Kind: String, Codable { case circle, rect, arrow, line }
    let type: Kind
    let x, y: CGFloat
    var radius: CGFloat?
    var width, height: CGFloat?
    var toX, toY: CGFloat?

    func path(in area: CGRect) throws -> NSBezierPath {
        let start = CGPoint(x: x, y: y)
        guard area.contains(start) else { throw AnnotationError("Mark starts outside display") }
        switch type {
        case .circle:
            guard let r = radius, r >= 3, r <= max(area.width, area.height) else {
                throw AnnotationError("Invalid circle radius")
            }
            return NSBezierPath(ovalIn: CGRect(x: x-r, y: y-r, width: 2*r, height: 2*r))
        case .rect:
            guard let w = width, let h = height, w > 0, h > 0,
                  x+w <= area.maxX, y+h <= area.maxY else { throw AnnotationError("Invalid rectangle") }
            return NSBezierPath(roundedRect: CGRect(x: x, y: y, width: w, height: h),
                                xRadius: min(8, w/2), yRadius: min(8, h/2))
        case .arrow, .line:
            guard let tx = toX, let ty = toY, area.contains(CGPoint(x: tx, y: ty)) else {
                throw AnnotationError("Missing endpoint or endpoint outside display")
            }
            let length = hypot(tx-x, ty-y)
            guard length >= 3 else { throw AnnotationError("Line too short") }
            let p = NSBezierPath()
            p.move(to: start)
            p.line(to: CGPoint(x: tx, y: ty))
            if type == .arrow {
                let angle = atan2(ty-y, tx-x)
                let wing = min(16, length * 0.45)
                for offset: CGFloat in [-0.50, 0.50] {
                    p.move(to: CGPoint(x: tx, y: ty))
                    p.line(to: CGPoint(x: tx - cos(angle+offset)*wing, y: ty - sin(angle+offset)*wing))
                }
            }
            return p
        }
    }
}

struct StickerSync: Codable, Equatable {
    struct Key: Codable, Hashable {
        let origin_instance: String
        let sender_id: Int64
        let request_id: String
    }
    let key: Key
    let revision: Int64
    var valid: Bool {
        revision > 0 && key.sender_id > 0 &&
        key.origin_instance.range(of:#"\A[A-Za-z0-9_-]{1,64}\z"#,options:.regularExpression) != nil &&
        key.request_id.range(of:#"\A[A-Za-z0-9_-]{1,48}\z"#,options:.regularExpression) != nil
    }
}

struct Note: Codable {
    var id: String
    let text: String
    let x, y: CGFloat?
    var detail: String?
    var file: String?
    var forwardedFrom: String?
    var forwardedProvider: String?
    var color: Ink?
    var marks: [Mark]?
    var eventID: String?
    var eventTime: String?
    var created: Int64?
    var sync: StickerSync?
}

struct Request: Decodable {
    let display: UInt32
    let seconds: Int?
    let items: [Note]
    var provider: String?

    static let byteLimit = 32 * 1024

    private static func plain(_ value: String, limit: Int) -> Bool {
        !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
        value.utf16.count <= limit * 2 && value.count <= limit &&
        !value.unicodeScalars.contains {
            $0.properties.generalCategory == .control || $0.properties.isBidiControl ||
            CharacterSet.newlines.contains($0)
        }
    }

    static func parse(_ data: Data, stickers: Bool = false) throws -> Request {
        guard data.count <= byteLimit else { throw AnnotationError("Request exceeds 32 KiB") }
        let result = try JSONDecoder().decode(Request.self, from: data)
        if let provider = result.provider {
            guard stickers, StickerIdentity.providers[provider] != nil else {
                throw AnnotationError("Unknown sticker provider")
            }
        }
        guard (stickers || (1...600).contains(result.seconds ?? 0)), (1...8).contains(result.items.count) else {
            throw AnnotationError("Expected 1–600 seconds and 1–8 items")
        }
        var seen = Set<String>()
        for note in result.items {
            if let sync = note.sync {
                guard stickers, result.items.count == 1, sync.valid,
                      note.forwardedFrom != nil || note.id == sync.key.request_id else {
                    throw AnnotationError("Invalid sticker sync")
                }
            }
            if stickers {
                guard note.x == nil, note.y == nil, note.marks == nil else {
                    throw AnnotationError("Use show for coordinates or marks. Stickers arrange themselves.")
                }
            } else if note.x == nil || note.y == nil || note.detail != nil || note.file != nil {
                throw AnnotationError("Use x and y with show. Detail and file are for stickers.")
            }
            if let detail = note.detail {
                guard plain(detail, limit: 240) else { throw AnnotationError("Invalid sticker detail") }
            }
            // A relay reports a peer's question. It never accepts a destination
            // on the peer's behalf, even if a local agent has the same name.
            if let from = note.forwardedFrom {
                guard stickers, note.file == nil, note.eventID == nil, note.eventTime == nil,
                      from.range(of: #"\A[A-Za-z0-9_-]{1,32}@[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}\z"#,
                                 options:.regularExpression) != nil else {
                    throw AnnotationError("Forwarded stickers require agent@machine and no destinations")
                }
            }
            if let provider = note.forwardedProvider {
                guard note.forwardedFrom != nil, StickerIdentity.providers[provider] != nil else {
                    throw AnnotationError("Invalid forwarded provider")
                }
            }
            if let path = note.file {
                guard plain(path, limit: 1024), path.hasPrefix("/"), !path.hasPrefix("//"),
                      !["volumes","network","net"].contains(path.split(separator:"/").first?.lowercased() ?? ""),
                      !path.split(separator: "/").contains(where: { $0 == ".." || $0 == "." }) else {
                    throw AnnotationError("Expected a local absolute file path")
                }
            }
            guard note.id.range(of: #"\A[A-Za-z0-9_-]{1,48}\z"#, options: .regularExpression) != nil,
                  seen.insert(note.id).inserted else { throw AnnotationError("Invalid or repeated item id") }
            guard plain(note.text, limit: 120) else {
                throw AnnotationError("Expected a short single line of plain text")
            }
            if let id = note.eventID {
                guard stickers, note.eventTime != nil, id.range(of: #"\A[A-Za-z0-9_.:-]{1,160}\z"#, options: .regularExpression) != nil else {
                    throw AnnotationError("Reader eventID requires a valid ID and eventTime")
                }
            }
            if let time = note.eventTime {
                guard note.eventID != nil, time.range(of: #"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,12})?(?:Z|[+-][0-9]{2}:[0-9]{2})\z"#, options: .regularExpression) != nil else {
                    throw AnnotationError("Invalid Reader eventTime")
                }
            }
            guard (note.marks?.count ?? 0) <= 12 else { throw AnnotationError("Too many marks") }
        }
        return result
    }

    static func demo(on display: Display) -> Request {
        let a = display.usable
        let x = a.maxX - min(a.width - 15, 366)
        let y = a.maxY - 115
        return Request(display: display.id, seconds: 15, items: [
            Note(id: "demo", text: "Desktop note · click × to dismiss", x: x, y: y,
                 color: .blue, marks: [
                    Mark(type: .circle, x: x + 34, y: y - 57, radius: 19),
                    Mark(type: .arrow, x: x + 124, y: y - 20, toX: x + 57, toY: y - 53)
                 ])
        ])
    }
}

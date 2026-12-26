// Isolated macOS PDF text helper: PDF bytes on stdin, one JSON line on stdout.
//   orrery-pdf-page-reader PAGE          page text in reading order, and `at`: [start, count]
//                                         runs naming where its visible characters are
//   orrery-pdf-page-reader PAGE START    the same, from the START-th visible character
//   orrery-pdf-page-reader PAGE lines    line pieces in reading order with character positions,
//                                         and the page's links
// Build: swiftc -O pdf-page-reader.swift -o orrery-pdf-page-reader
// START and a piece's `start` count the non-space characters of PDFKit's own page
// text, so a selection made on the pieces names the same place for reading aloud.
import AppKit
import Foundation
import PDFKit

let maxInput = 32 * 1024 * 1024
let maxCharacters = 80_000
let maxOutput = 512 * 1024
let scale: CGFloat = 10_000
let maxLinks = 500
let maxAddress = 2048

func write(_ value: [String: Any]) -> Bool {
    guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]),
          data.count + 1 <= maxOutput else { return false }
    FileHandle.standardOutput.write(data + Data([0x0a]))
    return true
}

func fail(_ code: String, page: Int = 0, count: Int = 0, status: Int32 = 65) -> Never {
    _ = write(["page": page, "page_count": count, "text": "", "layout": "error", "warnings": [code]])
    exit(status)
}

func readInput() throws -> Data {
    var data = Data()
    while let chunk = try FileHandle.standardInput.read(upToCount: min(65_536, maxInput + 1 - data.count)),
          !chunk.isEmpty {
        data.append(chunk)
        if data.count > maxInput { fail("pdf_too_large") }
    }
    return data
}

func blank(_ c: Unicode.Scalar) -> Bool {
    CharacterSet.whitespacesAndNewlines.contains(c) || CharacterSet.controlCharacters.contains(c)
}

/// A run of characters on one line with no column-sized gap. `rect` is in the
/// displayed page: points from the top left of the rotated CropBox.
struct Piece {
    var text: String
    var start: Int
    var ink: Int
    var rect: CGRect
    /// Left edge of every character in `text`.
    var edges: [CGFloat]
    /// Font size of most of its characters; 0 when the PDF does not tell.
    var size: CGFloat = 0
}

struct Screen {
    let width: CGFloat
    let height: CGFloat
    private let box: CGRect
    private let rotation: Int

    init?(_ page: PDFPage) {
        box = page.bounds(for: .cropBox).intersection(page.bounds(for: .mediaBox))
        rotation = ((page.rotation % 360) + 360) % 360
        guard !box.isNull, box.width >= 1, box.height >= 1, rotation % 90 == 0 else { return nil }
        width = rotation % 180 == 0 ? box.width : box.height
        height = rotation % 180 == 0 ? box.height : box.width
    }

    func rect(_ r: CGRect) -> CGRect {
        let x = r.minX - box.minX, y = r.minY - box.minY
        switch rotation {
        case 90: return CGRect(x: y, y: x, width: r.height, height: r.width)
        case 180: return CGRect(x: box.width - x - r.width, y: y, width: r.width, height: r.height)
        case 270: return CGRect(x: box.height - y - r.height, y: box.width - x - r.width,
                                width: r.height, height: r.width)
        default: return CGRect(x: x, y: box.height - y - r.height, width: r.width, height: r.height)
        }
    }
}

func pieces(_ page: PDFPage, _ source: String, _ screen: Screen) -> [Piece]? {
    let units = Array(source.utf16)
    guard page.numberOfCharacters == units.count else { return nil }
    let styled = page.attributedString.flatMap { $0.length == units.count ? $0 : nil }
    var sizes: [CGFloat: Int] = [:]
    var found: [Piece] = []
    var current: Piece?
    var ink = 0, at = 0, gap = false
    func close() {
        if var piece = current, piece.ink > 0 {
            piece.size = sizes.max { ($0.value, $0.key) < ($1.value, $1.key) }?.key ?? 0
            found.append(piece)
        }
        current = nil; gap = false; sizes = [:]
    }
    for scalar in source.unicodeScalars {
        let index = at
        at += scalar.value > 0xffff ? 2 : 1
        if CharacterSet.newlines.contains(scalar) { close(); continue }
        if blank(scalar) { gap = true; continue }
        // characterBounds(at:) does not count line ends; a selection range follows `string`.
        let raw = page.selection(for: NSRange(location: index, length: at - index))?.bounds(for: page) ?? .null
        let rect = raw.isEmpty || !raw.minX.isFinite || !raw.maxY.isFinite ? CGRect.null : screen.rect(raw)
        if let last = current, !rect.isNull, !last.rect.isNull {
            let size = max(rect.height, last.rect.height)
            let sameLine = abs(rect.midY - last.rect.midY) <= size * 0.5
            let step = rect.minX - last.rect.maxX
            if !sameLine || step > size * 1.25 || rect.minX < last.rect.minX - size { close() }
        }
        if current == nil {
            current = Piece(text: "", start: ink, ink: 0, rect: .null, edges: [])
        } else if gap {
            current!.text += " "
            current!.edges.append(current!.rect.maxX)
        }
        gap = false
        current!.text.unicodeScalars.append(scalar)
        current!.ink += 1
        if let font = styled?.attribute(.font, at: index, effectiveRange: nil) as? NSFont { sizes[font.pointSize, default: 0] += 1 }
        current!.edges.append(rect.isNull ? (current!.rect.isNull ? 0 : current!.rect.maxX) : rect.minX)
        current!.rect = current!.rect.union(rect)
        ink += 1
    }
    close()
    // A piece without any position could not be ordered or selected.
    return found.contains { $0.rect.isNull } ? nil : found
}

/// The x that divides two text columns, or nil for a single column.
func columnSplit(_ all: [Piece], _ width: CGFloat) -> CGFloat? {
    var best: (crossing: Int, far: CGFloat, x: CGFloat)?
    for x in stride(from: width * 0.38, through: width * 0.62, by: 1) {
        let crossing = all.filter { $0.rect.minX < x - 0.5 && $0.rect.maxX > x + 0.5 }.count
        let far = abs(x - width / 2)
        if best == nil || (crossing, far) < (best!.crossing, best!.far) { best = (crossing, far, x) }
    }
    guard let split = best?.x else { return nil }
    let body = all.filter { $0.rect.width >= width * 0.2 }
    let left = body.filter { $0.rect.maxX <= split + 0.5 }.count
    let right = body.filter { $0.rect.minX >= split - 0.5 }.count
    let across = body.count - left - right
    return min(left, right) >= 3 && across * 2 <= left + right ? split : nil
}

func rows(_ column: [Piece]) -> [[Piece]] {
    var result: [(rect: CGRect, items: [Piece])] = []
    for piece in column.sorted(by: { ($0.rect.midY, $0.rect.minX) < ($1.rect.midY, $1.rect.minX) }) {
        if let last = result.last {
            let shared = min(last.rect.maxY, piece.rect.maxY) - max(last.rect.minY, piece.rect.minY)
            if shared >= min(last.rect.height, piece.rect.height) * 0.6 {
                // Keep the first piece's height: a tall neighbour must not swallow the next line.
                result[result.count - 1].items.append(piece)
                continue
            }
        }
        result.append((piece.rect, [piece]))
    }
    return result.map { $0.items.sorted { $0.rect.minX < $1.rect.minX } }
}

/// Blocks of lines in reading order: the left column before the right one, with
/// anything that spans both (a title, a wide caption) kept between them.
func readingOrder(_ all: [Piece], _ width: CGFloat) -> (blocks: [[[Piece]]], two: Bool) {
    guard let split = columnSplit(all, width) else { return ([rows(all)], false) }
    var blocks: [[[Piece]]] = []
    var left: [Piece] = [], right: [Piece] = [], wide: [[Piece]] = []
    func flush() {
        if !wide.isEmpty { blocks.append(wide) }
        for column in [left, right] where !column.isEmpty { blocks.append(rows(column)) }
        left = []; right = []; wide = []
    }
    func bounds(_ row: [Piece]) -> CGRect { row.reduce(CGRect.null) { $0.union($1.rect) } }
    for row in rows(all) {
        let rect = bounds(row)
        if row.contains(where: { $0.rect.minX < split - 0.5 && $0.rect.maxX > split + 0.5 }) {
            if !left.isEmpty || !right.isEmpty { flush() }
            wide.append(row)
        } else if let last = wide.last.map(bounds), left.isEmpty, right.isEmpty, rect.maxX <= split,
                  rect.minY - last.maxY <= last.height * 1.1, abs(rect.height - last.height) <= last.height * 0.2 {
            // The short last line of a paragraph that spans both columns.
            wide.append(row); flush()
        } else {
            left += row.filter { $0.rect.midX < split }
            right += row.filter { $0.rect.midX >= split }
        }
    }
    flush()
    return (blocks, true)
}

/// The words inside figures and tables, one set of indices for each. Only text set
/// smaller than the body counts, and only where it adjoins a caption: above that of a
/// figure, below that of a table. The caption itself stays.
func insides(_ all: [Piece], _ width: CGFloat) -> [Set<Int>] {
    func caption(_ piece: Piece) -> (figure: Bool, table: Bool) {
        func starts(_ words: String) -> Bool {
            piece.text.range(of: "^(\(words)) ?[0-9]", options: .regularExpression) != nil
        }
        return (starts("図|Fig\\.|Figure"), starts("表|Table"))
    }
    var count: [CGFloat: Int] = [:]
    for piece in all where piece.size > 0 { count[piece.size, default: 0] += piece.ink }
    guard let usual = count.max(by: { ($0.value, $0.key) < ($1.value, $1.key) })?.key else { return [] }
    let split = columnSplit(all, width)
    var result: [Set<Int>] = []
    for title in all {
        let kind = caption(title)
        guard kind.figure || kind.table else { continue }
        // A page that is mostly a table: its caption still has the size of the body.
        let body = max(usual, title.size)
        let near = all.indices.filter { index in
            guard let split, title.rect.maxX <= split + 0.5 || title.rect.minX >= split - 0.5 else { return true }
            return (all[index].rect.midX < split) == (title.rect.midX < split)
        }
        func walk(_ order: [Int], _ distance: (CGRect, CGRect) -> CGFloat, _ widest: CGFloat) -> Set<Int> {
            var inside = Set<Int>(), letters: [Int] = [], last = title.rect
            for index in order {
                let piece = all[index], other = caption(piece)
                let large = piece.size >= body * 0.95
                // A large letter among the small words is a label; any other body-sized text ends the figure.
                if other.figure || other.table || piece.size == 0 || large && piece.ink >= 3 { break }
                if distance(last, piece.rect) > widest { break }
                last = last.union(piece.rect)
                if large { letters.append(index) } else { inside.formUnion(letters + [index]); letters = [] }
            }
            return inside
        }
        let above = near.filter { all[$0].rect.midY < title.rect.minY }.sorted { all[$0].rect.maxY > all[$1].rect.maxY }
        let below = near.filter { all[$0].rect.midY > title.rect.maxY }.sorted { all[$0].rect.minY < all[$1].rect.minY }
        // Footnotes are small too, but stand apart from the last row of a table.
        let under = kind.table ? walk(below, { $1.minY - $0.maxY }, body * 2) : []
        let inside = under.isEmpty ? walk(above, { $0.minY - $1.maxY }, kind.table ? body * 2 : .infinity) : under
        if !inside.isEmpty { result.append(inside) }
    }
    return result
}

func text(_ blocks: [[[Piece]]], from start: Int?) -> (body: String, at: [[Int]])? {
    var waiting = start != nil
    var out = ""
    var runs: [[Int]] = []
    /// The visible characters of the piece just added, by their place on the page.
    func mark(_ first: Int, _ count: Int) {
        if let last = runs.last, last[0] + last[1] == first { runs[runs.count - 1][1] += count }
        else { runs.append([first, count]) }
    }
    for block in blocks {
        if !out.isEmpty { out += "\n\n" }
        var previous: CGRect?
        let heights = block.flatMap { $0.map(\.rect.height) }.sorted()
        let usual = heights[heights.count / 2]
        for row in block {
            var parts: [String] = []
            for piece in row {
                if waiting, let start {
                    guard (piece.start..<piece.start + piece.ink).contains(start) else { continue }
                    waiting = false
                    var skip = start - piece.start
                    let rest = piece.text.unicodeScalars.drop { c in
                        if skip == 0 { return false }
                        if !blank(c) { skip -= 1 }
                        return true
                    }
                    parts.append(String(String.UnicodeScalarView(rest)))
                    mark(start, piece.start + piece.ink - start)
                } else {
                    parts.append(piece.text)
                    mark(piece.start, piece.ink)
                }
            }
            guard !parts.isEmpty else { continue }
            let rect = row.reduce(CGRect.null) { $0.union($1.rect) }
            if let previous {
                // A heading or a wide gap ends the paragraph; wrapped lines continue it.
                let apart = rect.minY - previous.maxY > usual * 1.1
                    || abs(rect.height - previous.height) > usual * 0.2
                out += apart ? "\n\n" : "\n"
            }
            previous = rect
            out += parts.joined(separator: " ")
        }
    }
    return waiting ? nil : (out.trimmingCharacters(in: .whitespacesAndNewlines), runs)
}

func units(_ box: CGRect, _ screen: Screen) -> [Int]? {
    let edges = [box.minX / screen.width, box.minY / screen.height,
                 box.maxX / screen.width, box.maxY / screen.height]
    guard edges.allSatisfy({ $0.isFinite }) else { return nil }
    let n = edges.map { Int((min(1, max(0, $0)) * scale).rounded()) }
    return n[0] < n[2] && n[1] < n[3] ? n : nil
}

/// Links to web pages and to places in this document. Everything else a PDF can
/// hold there (files, programs, scripts, other documents) is left out.
func links(_ doc: PDFDocument, _ page: PDFPage, _ screen: Screen) -> [[String: Any]] {
    var found: [[String: Any]] = []
    for note in page.annotations where note.type == "Link" {
        guard found.count < maxLinks else { break }
        guard let box = units(screen.rect(note.bounds), screen) else { continue }
        if let url = (note.action as? PDFActionURL)?.url ?? note.url {
            let address = url.absoluteString
            guard ["http", "https"].contains(url.scheme?.lowercased() ?? ""), url.host?.isEmpty == false,
                  address.utf8.count <= maxAddress else { continue }
            found.append(["box": box, "url": address])
        } else if let place = (note.action as? PDFActionGoTo)?.destination ?? note.destination,
                  let target = place.page, target.document === doc {
            let index = doc.index(for: target)
            guard index != NSNotFound else { continue }
            var top = 0
            // A destination may leave either coordinate open; then the page's top is meant.
            let at = place.point, open = CGFloat(kPDFDestinationUnspecifiedValue)
            if let there = Screen(target), at.x != open, at.y != open, at.x.isFinite, at.y.isFinite {
                let y = there.rect(CGRect(origin: at, size: .zero)).minY / there.height
                top = Int((min(1, max(0, y)) * scale).rounded())
            }
            found.append(["box": box, "page": index + 1, "y": top])
        }
    }
    return found
}

func main() {
    let args = CommandLine.arguments.dropFirst().map { $0 }
    func number(_ s: String, _ digits: Int) -> Int? {
        (1...digits).contains(s.utf8.count) && s.utf8.allSatisfy({ (48...57).contains($0) }) ? Int(s) : nil
    }
    guard (1...2).contains(args.count), let index = number(args[0], 6), index > 0 else {
        fail("invalid_page_argument", status: 64)
    }
    let wantsLines = args.count == 2 && args[1] == "lines"
    let start = args.count == 2 && !wantsLines ? number(args[1], 6) : nil
    if args.count == 2 && !wantsLines && start == nil { fail("invalid_page_argument", status: 64) }

    let data: Data
    do { data = try readInput() } catch { fail("input_read_failed", page: index) }
    guard data.starts(with: "%PDF-".utf8), let doc = PDFDocument(data: data) else {
        fail("invalid_pdf", page: index)
    }
    guard !doc.isLocked else { fail("locked_pdf", page: index) }
    let count = doc.pageCount
    guard doc.allowsCopying else { fail("copy_not_allowed", page: index, count: count) }
    guard index <= count, let page = doc.page(at: index - 1) else {
        fail("page_out_of_range", page: index, count: count)
    }
    guard page.numberOfCharacters <= maxCharacters else { fail("text_limit", page: index, count: count) }
    let source = page.string ?? ""
    let screen = Screen(page)
    let found = screen.flatMap { pieces(page, source, $0) }

    if wantsLines {
        // A scanned page has no lines; its picture is still usable for area notes.
        var lines: [[String: Any]] = []
        if let screen, let found, !found.isEmpty {
            for block in readingOrder(found, screen.width).blocks {
                for piece in block.joined() {
                    let r = piece.rect
                    let box = [r.minX / screen.width, r.minY / screen.height,
                               r.maxX / screen.width, r.maxY / screen.height]
                        .map { Int((min(1, max(0, $0)) * scale).rounded()) }
                    guard box[0] < box[2], box[1] < box[3] else { continue }
                    lines.append(["text": piece.text, "start": piece.start, "box": box,
                                  "x": piece.edges.map { Int((min(1, max(0, $0 / screen.width)) * scale).rounded()) }])
                }
            }
        }
        let base: [String: Any] = ["page": index, "page_count": count, "lines": lines]
        let there = screen.map { links(doc, page, $0) } ?? []
        // The text matters more than its links when both do not fit.
        if !write(base.merging(["links": there]) { $1 }), !write(base) {
            fail("output_too_large", page: index, count: count)
        }
        return
    }

    guard source.unicodeScalars.contains(where: { !blank($0) }) else {
        fail("no_text_layer", page: index, count: count)
    }
    var reply: [String: Any] = ["page": index, "page_count": count]
    if let screen, let found, !found.isEmpty {
        // Words selected inside a figure are read; otherwise only its caption is.
        let chosen = start.flatMap { at in found.firstIndex { ($0.start..<$0.start + $0.ink).contains(at) } }
        let silent = insides(found, screen.width)
            .filter { set in chosen.map { !set.contains($0) } ?? true }
            .reduce(into: Set<Int>()) { $0.formUnion($1) }
        let order = readingOrder(found.indices.filter { !silent.contains($0) }.map { found[$0] }, screen.width)
        guard let (body, at) = text(order.blocks, from: start), !body.isEmpty else {
            fail("start_not_found", page: index, count: count)
        }
        reply["text"] = body
        reply["at"] = at
        reply["layout"] = order.two ? "two_column" : "one_column"
        reply["warnings"] = [String]()
    } else {
        reply["text"] = source
        reply["at"] = [[Int]]() // never read aloud
        reply["layout"] = "source_order"
        reply["warnings"] = ["unverified_line_geometry"]
    }
    if !write(reply) { fail("output_too_large", page: index, count: count) }
}

main()

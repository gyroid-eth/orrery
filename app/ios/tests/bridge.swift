import AppKit
import WebKit

let home = URL(string: "https://reader.invalid:9443/")
let local = ("https", "reader.invalid", 9443), other = ("https", "other.invalid", 9443)
precondition(connectedTo(home, local) && connectedTo(home, local, local))
precondition(!connectedTo(home, other) && !connectedTo(home, other, local))
precondition(!connectedTo(home, local, other))
precondition(!connectedTo(home, ("http", "reader.invalid", 9443)))
precondition(!connectedTo(home, ("https", "reader.invalid", 0)))
print("ok   sender origins")

let args = CommandLine.arguments
func read(_ path: String) -> String { try! String(contentsOfFile: path, encoding: .utf8) }
let bridge = read(args[1]).replacingOccurrences(of: "HOLD=120000", with: "HOLD=3000")
let voice = read(args[2]), fakes = read(args[3])

@MainActor final class Case: NSObject, WKScriptMessageHandlerWithReply {
    let name: String
    var log: [String] = []
    init(_ name: String) { self.name = name }
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) async -> (Any?, String?) {
        log.append(m.body as? String ?? "?")
        return (name != "refused", nil)
    }
    func run() async -> String? {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.inactiveSchedulingPolicy = .none
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "orrery")
        for source in [fakes, name == "control" ? "" : bridge, voice] {
            config.userContentController.addUserScript(WKUserScript(source: source, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        let web = WKWebView(frame: .init(x: 0, y: 0, width: 400, height: 600), configuration: config)
        web.loadHTMLString("<body></body>", baseURL: URL(string: "https://reader.invalid/"))
        while web.isLoading { try? await Task.sleep(for: .milliseconds(50)) }
        do { _ = try await web.callAsyncJavaScript("await tests[name]()", arguments: ["name": name], contentWorld: .page) }
        catch { return ((error as NSError).userInfo["WKJavaScriptExceptionMessage"] as? String ?? "\(error)") + " \(log)" }
        if name == "stopButton" { web.loadHTMLString("", baseURL: nil); try? await Task.sleep(for: .seconds(1)) }
        let quiet = ["dictation", "secondTalk", "control"].contains(name)
        let want = name == "secondTalk" ? ["start", "end"] : quiet ? [] : ["start", "end"]
        return log == want ? nil : "messages \(log), expected \(want)"
    }
}

Task { @MainActor in
    let names = args.dropFirst(4)
    let bad = await withTaskGroup(of: (String, String?).self) { group in
        for name in names { group.addTask { (name, await Case(name).run()) } }
        var bad = 0
        for await (name, problem) in group {
            print(problem == nil ? "ok   \(name)" : "FAIL \(name): \(problem!)")
            if problem != nil { bad += 1 }
        }
        return bad
    }
    exit(bad == 0 ? 0 : 1)
}
NSApplication.shared.setActivationPolicy(.prohibited)
NSApplication.shared.run()

import ActivityKit
import UIKit
import WebKit

@main
final class App: UIResponder, UIApplicationDelegate {
    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        window = UIWindow(frame: UIScreen.main.bounds)
        window?.rootViewController = Reader()
        window?.makeKeyAndVisible()
        return true
    }

    func applicationWillTerminate(_ application: UIApplication) {
        let done = DispatchSemaphore(value: 0)
        Task.detached { await Reader.removeCards(); done.signal() }
        _ = done.wait(timeout: .now() + 2)
    }
}

/// Shows the relay's own page. The page does all voice work; this side only
/// lends it the background, shows that it is on, and stops it.
final class Reader: UIViewController, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandlerWithReply {
    private var web: WKWebView!
    private var talks = 0
    private var card: Activity<Talk>?
    private var stopped = false
    private var home: URL? { UserDefaults.standard.url(forKey: "home") }

    override func loadView() {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        let source = try! String(contentsOf: Bundle.main.url(forResource: "bridge", withExtension: "js")!, encoding: .utf8)
        config.userContentController.addUserScript(
            WKUserScript(source: source, injectionTime: .atDocumentStart, forMainFrameOnly: false))
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "orrery")
        web = WKWebView(frame: .zero, configuration: config)
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.uiDelegate = self
        web.navigationDelegate = self
        view = web
    }

    override func viewDidLoad() {
        super.viewDidLoad()
        let center = NotificationCenter.default
        center.addObserver(self, selector: #selector(stop), name: StopTalk.stopped, object: nil)
        center.addObserver(self, selector: #selector(active), name: UIApplication.didBecomeActiveNotification, object: nil)
        Task { await Self.removeCards() }  // Left over from a crash.
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        if web.url == nil { load() }
    }

    // MARK: Address

    private func load() {
        guard let home else { return askAddress() }
        web.load(URLRequest(url: home))
    }

    private func askAddress(_ message: String? = nil) {
        guard presentedViewController == nil else { return }
        let alert = UIAlertController(title: "ORRERY address", message: message, preferredStyle: .alert)
        alert.addTextField {
            $0.text = self.home?.absoluteString
            $0.placeholder = "https://"
            $0.keyboardType = .URL
            $0.clearButtonMode = .always
            $0.autocapitalizationType = .none
            $0.autocorrectionType = .no
        }
        alert.addAction(UIAlertAction(title: "Connect", style: .default) { [weak self, weak alert] _ in
            let text = (alert?.textFields?.first?.text ?? "").trimmingCharacters(in: .whitespaces)
            var parts = URLComponents(string: text.contains("://") ? text : "https://" + text)
            parts?.path = "/"; parts?.query = nil; parts?.fragment = nil; parts?.user = nil; parts?.password = nil
            guard let url = parts?.url, url.scheme == "https", url.host?.isEmpty == false else {
                return DispatchQueue.main.async { self?.askAddress("Enter an https address.") }
            }
            UserDefaults.standard.set(url, forKey: "home")
            self?.load()
        })
        present(alert, animated: true)
    }

    private func isHome(_ origin: WKSecurityOrigin) -> Bool {
        guard let home else { return false }
        return origin.protocol == "https" && origin.host == home.host?.lowercased()
            && (origin.port == 0 ? 443 : origin.port) == (home.port ?? 443)
    }

    private func isHome(_ url: URL?) -> Bool {
        guard let url, let home else { return false }
        return url.scheme == "https" && url.host?.lowercased() == home.host?.lowercased()
            && (url.port ?? 443) == (home.port ?? 443)
    }

    // MARK: Conversation

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) async -> (Any?, String?) {
        guard isHome(message.frameInfo.securityOrigin) else { return (false, nil) }
        switch message.body as? String {
        case "start":
            if card == nil {
                // Without a visible stop button the page does not get the background.
                guard let new = try? Activity.request(attributes: Talk(), content: .init(state: .init(), staleDate: nil))
                else { return (false, nil) }
                card = new
                Task { [weak self] in
                    for await state in new.activityStateUpdates where state == .dismissed || state == .ended {
                        if self?.card?.id == new.id { self?.stop() }  // Swiped away, or eight hours.
                    }
                }
            }
            talks += 1
            return (true, nil)
        case "end":
            talks = max(0, talks - 1)
            if talks == 0 { removeCard() }
            return (true, nil)
        default:
            return (false, nil)
        }
    }

    /// Ends microphone, playback and connection together by removing the page.
    @objc private func stop() {
        stopped = true
        web.setMicrophoneCaptureState(.none)
        web.loadHTMLString("", baseURL: nil)
        removeCard()
        if UIApplication.shared.applicationState == .active { active() }
    }

    @objc private func active() {
        guard stopped else { return }
        stopped = false
        load()
    }

    private func removeCard() {
        talks = 0
        card = nil
        Task { await Self.removeCards() }
    }

    nonisolated static func removeCards() async {
        for old in Activity<Talk>.activities { await old.end(nil, dismissalPolicy: .immediate) }
    }

    // MARK: Web view

    func webView(_ webView: WKWebView, decideMediaCapturePermissionsFor origin: WKSecurityOrigin,
                 initiatedBy frame: WKFrameInfo, type: WKMediaCaptureType) async -> WKPermissionDecision {
        type == .microphone && isHome(origin) && isHome(frame.securityOrigin) ? .grant : .deny
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let frame = action.targetFrame, frame.isMainFrame else {
            if action.targetFrame == nil { openOutside(action) }
            return action.targetFrame == nil ? .cancel : .allow
        }
        if isHome(action.request.url) || action.request.url?.absoluteString == "about:blank" { return .allow }
        openOutside(action)
        return .cancel
    }

    private func openOutside(_ action: WKNavigationAction) {
        guard action.navigationType == .linkActivated, let url = action.request.url,
              ["https", "http"].contains(url.scheme) else { return }
        UIApplication.shared.open(url)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if (error as? URLError)?.code == .cancelled || stopped { return }
        askAddress("Could not connect. Check Tailscale.")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        removeCard()
        load()
    }
}

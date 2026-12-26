import ActivityKit
import AppIntents

/// The card on the Lock Screen. It carries no agent name and no words.
struct Talk: ActivityAttributes {
    struct ContentState: Codable, Hashable {}
}

/// Runs inside the app's process, also from the Lock Screen.
struct StopTalk: LiveActivityIntent {
    static let title: LocalizedStringResource = "Stop talking"
    static let isDiscoverable = false
    static let stopped = Notification.Name("orrery.stop")

    @MainActor func perform() async throws -> some IntentResult {
        NotificationCenter.default.post(name: Self.stopped, object: nil)
        return .result()
    }
}

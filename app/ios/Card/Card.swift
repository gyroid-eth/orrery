import ActivityKit
import SwiftUI
import WidgetKit

@main
struct Card: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: Talk.self) { _ in
            HStack {
                Label("Microphone on", systemImage: "mic.fill")
                Spacer()
                stop
            }.padding()
        } dynamicIsland: { _ in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) { Image(systemName: "mic.fill") }
                DynamicIslandExpandedRegion(.trailing) { stop }
            } compactLeading: { Image(systemName: "mic.fill") }
            compactTrailing: { Text("ORRERY") }
            minimal: { Image(systemName: "mic.fill") }
        }
    }

    private var stop: some View {
        Button(intent: StopTalk()) { Image(systemName: "stop.fill") }
            .tint(.red)
            .accessibilityLabel("Stop talking")
    }
}

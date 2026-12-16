import Foundation

// Keep the public CLI path and PID. Only the nested app initializes AppKit.
let helper = Bundle.main.bundleURL.appendingPathComponent(
    "Contents/Helpers/Annotations.app/Contents/MacOS/orrery-annotate")
execv(helper.path, CommandLine.unsafeArgv)
perror("orrery-annotate")
exit(1)

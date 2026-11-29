import Cocoa
import ApplicationServices

// Passive macOS key-down / key-up monitor for hold-to-talk dictation.
// Uses NSEvent.addGlobalMonitorForEvents (read-only, never intercepts or blocks input).

struct KeySpec {
    let keyCode: UInt16
    let modifiers: NSEvent.ModifierFlags
}

func parseSpec(_ raw: String) -> KeySpec? {
    let parts = raw.split(separator: "+").map { $0.trimmingCharacters(in: .whitespaces).lowercased() }
    var mods: NSEvent.ModifierFlags = []
    var code: UInt16? = nil

    for part in parts {
        switch part {
        case "commandorcontrol", "command", "cmd", "super":
            mods.insert(.command)
        case "shift":
            mods.insert(.shift)
        case "alt", "option":
            mods.insert(.option)
        case "control", "ctrl":
            mods.insert(.control)
        case "space":
            code = 49
        case "d":
            code = 2
        default:
            break
        }
    }
    guard let keyCode = code else { return nil }
    return KeySpec(keyCode: keyCode, modifiers: mods)
}

guard CommandLine.arguments.count >= 2, let spec = parseSpec(CommandLine.arguments[1]) else {
    fputs("Usage: keymon <accelerator>\n", stderr)
    exit(2)
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)

var isHeld = false
var monitorInstalled = false
let relevantMask: NSEvent.ModifierFlags = [.command, .shift, .option, .control]

func emit(_ event: String) {
    print("{\"event\":\"\(event)\"}")
    fflush(stdout)
}

func installMonitor() {
    guard !monitorInstalled else { return }
    monitorInstalled = true
    NSEvent.addGlobalMonitorForEvents(matching: [.keyDown, .keyUp, .flagsChanged]) { event in
        let activeMods = event.modifierFlags.intersection(relevantMask)
        switch event.type {
        case .keyDown:
            if !event.isARepeat && event.keyCode == spec.keyCode && activeMods == spec.modifiers && !isHeld {
                isHeld = true
                emit("down")
            }
        case .keyUp:
            if event.keyCode == spec.keyCode && isHeld {
                isHeld = false
                emit("up")
            }
        case .flagsChanged:
            if isHeld && !activeMods.contains(spec.modifiers) {
                isHeld = false
                emit("up")
            }
        default:
            break
        }
    }
    emit("trusted")
}

if AXIsProcessTrusted() {
    installMonitor()
} else {
    emit("permission_needed")
    Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { timer in
        if AXIsProcessTrusted() {
            timer.invalidate()
            installMonitor()
        }
    }
}

app.run()

import Cocoa
import ApplicationServices

// Passive macOS key-down / key-up monitor for hold-to-talk dictation,
// plus `--paste` helper for layout-independent Cmd+V via CGEvent.

if CommandLine.arguments.contains("--paste") {
    guard let src = CGEventSource(stateID: .combinedSessionState),
          let down = CGEvent(keyboardEventSource: src, virtualKey: 0x09, keyDown: true),
          let up = CGEvent(keyboardEventSource: src, virtualKey: 0x09, keyDown: false) else {
        exit(1)
    }
    down.flags = .maskCommand
    up.flags = .maskCommand
    down.post(tap: .cgAnnotatedSessionEventTap)
    usleep(20_000)
    up.post(tap: .cgAnnotatedSessionEventTap)
    exit(0)
}

struct KeySpec {
    let keyCode: UInt16
    let modifiers: NSEvent.ModifierFlags
    let modifierOnly: NSEvent.ModifierFlags?
}

let keyCodeMap: [String: UInt16] = [
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04, "g": 0x05, "z": 0x06, "x": 0x07,
    "c": 0x08, "v": 0x09, "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E, "r": 0x0F, "y": 0x10,
    "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "=": 0x18,
    "9": 0x19, "7": 0x1A, "-": 0x1B, "8": 0x1C, "0": 0x1D, "]": 0x1E, "o": 0x1F, "u": 0x20,
    "[": 0x21, "i": 0x22, "p": 0x23, "return": 0x24, "enter": 0x24, "l": 0x25, "j": 0x26,
    "'": 0x27, "k": 0x28, ";": 0x29, "\\": 0x2A, ",": 0x2B, "/": 0x2C, "n": 0x2D, "m": 0x2E,
    ".": 0x2F, "tab": 0x30, "space": 0x31, "`": 0x32, "backspace": 0x33, "escape": 0x35,
    "esc": 0x35, "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61,
    "f7": 0x62, "f8": 0x64, "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F,
]

func parseSpec(_ raw: String) -> KeySpec? {
    let lower = raw.trimmingCharacters(in: .whitespaces).lowercased()
    if lower == "rightcmd" || lower == "rightcommand" {
        return KeySpec(keyCode: 54, modifiers: .command, modifierOnly: .command)
    }
    if lower == "rightalt" || lower == "rightoption" {
        return KeySpec(keyCode: 61, modifiers: .option, modifierOnly: .option)
    }
    let parts = lower.split(separator: "+").map { $0.trimmingCharacters(in: .whitespaces) }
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
        default:
            if let mapped = keyCodeMap[part] {
                code = mapped
            }
        }
    }
    guard let keyCode = code else { return nil }
    return KeySpec(keyCode: keyCode, modifiers: mods, modifierOnly: nil)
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
        if let modFlag = spec.modifierOnly {
            if event.type == .flagsChanged && event.keyCode == spec.keyCode {
                if activeMods.contains(modFlag) && !isHeld {
                    isHeld = true
                    emit("down")
                } else if !activeMods.contains(modFlag) && isHeld {
                    isHeld = false
                    emit("up")
                }
            }
            return
        }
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

// Accessibility permission belongs to the process that installs the global
// monitor. This helper is a separate executable, so granting it to the Electron
// app alone is not enough. Ask for the helper itself; the polling timer below
// waits for the person's answer without asking on every key press.
let promptOptions = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
if AXIsProcessTrustedWithOptions(promptOptions) {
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

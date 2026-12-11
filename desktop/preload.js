const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("protokolDesktop", {
  setRecording: (active) => ipcRenderer.send("recording-state", Boolean(active)),
  setDictationState: (active) => ipcRenderer.send("dictation-state", Boolean(active)),
  hideDictationOverlay: () => ipcRenderer.send("dictation-hide"),
  setDictationConfig: (cfg) => ipcRenderer.send("dictation-config", cfg),
  openAccessibilitySettings: () => ipcRenderer.send("open-accessibility-settings"),
  openMicrophoneSettings: () => ipcRenderer.send("open-microphone-settings"),
  openScreenRecordingSettings: () => ipcRenderer.send("open-screen-recording-settings"),
  getPermissionsStatus: () => ipcRenderer.invoke("get-permissions-status"),
  requestMicrophonePermission: () => ipcRenderer.invoke("request-microphone-permission"),
  requestAccessibilityPermission: () => ipcRenderer.invoke("request-accessibility-permission"),
  getDesktopLogs: () => ipcRenderer.invoke("get-desktop-logs"),
  deliverDictation: (text) => ipcRenderer.invoke("dictation-deliver", String(text ?? "")),
  onOpenAudioFile: (callback) => {
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("open-audio-file", handler);
    return () => ipcRenderer.removeListener("open-audio-file", handler);
  },
  ackOpenAudioFile: (filePath) => ipcRenderer.send("open-audio-file-ack", String(filePath || "")),
  onDictationToggle: (callback) => {
    const handler = () => callback();
    ipcRenderer.on("dictation-toggle", handler);
    return () => ipcRenderer.removeListener("dictation-toggle", handler);
  },
  onDictationStart: (callback) => {
    const handler = () => callback();
    ipcRenderer.on("dictation-start", handler);
    return () => ipcRenderer.removeListener("dictation-start", handler);
  },
  onDictationStop: (callback) => {
    const handler = () => callback();
    ipcRenderer.on("dictation-stop", handler);
    return () => ipcRenderer.removeListener("dictation-stop", handler);
  },
  onDictationCancel: (callback) => {
    const handler = () => callback();
    ipcRenderer.on("dictation-cancel", handler);
    return () => ipcRenderer.removeListener("dictation-cancel", handler);
  },
  onDictationUpdated: (callback) => {
    const handler = () => callback();
    ipcRenderer.on("dictation-updated", handler);
    return () => ipcRenderer.removeListener("dictation-updated", handler);
  },
  onTrayAction: (callback) => {
    const handler = (_event, action) => callback(action);
    ipcRenderer.on("tray-action", handler);
    return () => ipcRenderer.removeListener("tray-action", handler);
  },
  onCallDetected: (callback) => {
    const handler = (_event, appName) => callback(appName);
    ipcRenderer.on("call-detected", handler);
    return () => ipcRenderer.removeListener("call-detected", handler);
  },
  // The engine under the window stopped, or the dictation key belongs to someone
  // else. Both are things the person can act on, so both are handed to the page.
  onSidecarDown: (callback) => {
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("sidecar-down", handler);
    return () => ipcRenderer.removeListener("sidecar-down", handler);
  },
  restartSidecar: () => ipcRenderer.send("restart-sidecar"),
  closeSettings: () => ipcRenderer.send("close-settings"),
  closeSettingsWindow: () => ipcRenderer.send("close-settings"),
  setWindowTitle: (title) => ipcRenderer.send("set-window-title", String(title || "")),
  setTitlebarTheme: (dark) => ipcRenderer.send("titlebar-theme", Boolean(dark)),
  shareText: (payload) => ipcRenderer.invoke("share-text", payload),
  onDictationHotkeyConflict: (callback) => {
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("dictation-hotkey-conflict", handler);
    return () => ipcRenderer.removeListener("dictation-hotkey-conflict", handler);
  },
  onDictationModeFallback: (callback) => {
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on("dictation-mode-fallback", handler);
    return () => ipcRenderer.removeListener("dictation-mode-fallback", handler);
  },
  onCallEnded: (callback) => {
    const handler = (_event, appName) => callback(appName);
    ipcRenderer.on("call-ended", handler);
    return () => ipcRenderer.removeListener("call-ended", handler);
  },
});

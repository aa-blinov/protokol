const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("protokolDesktop", {
  setRecording: (active) => ipcRenderer.send("recording-state", Boolean(active)),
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
  onCallEnded: (callback) => {
    const handler = (_event, appName) => callback(appName);
    ipcRenderer.on("call-ended", handler);
    return () => ipcRenderer.removeListener("call-ended", handler);
  },
});

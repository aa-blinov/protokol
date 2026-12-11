/**
 * Desktop shell: spawns the Python sidecar on a free local port and shows its UI.
 *
 * The sidecar is a FastAPI process that serves both the API and the built web UI
 * from 127.0.0.1, so the window is a plain local page — no CORS, no proxy, and
 * nothing listens outside the machine.
 */
const { app, BrowserWindow, Menu, Notification, Tray, clipboard, dialog, globalShortcut, ipcMain, nativeImage, nativeTheme, screen, session, shell, systemPreferences } = require("electron");
const crypto = require("node:crypto");
const { execFile, spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");
const { sameOrigin: allowedOrigin } = require("./origin");
const { createFileInbox, isCleanAbsolutePath } = require("./file-inbox");
const { autoUpdater } = require("electron-updater");
const { setupAutoUpdater } = require("./updater");
const packageJson = require("./package.json");

const STARTUP_TIMEOUT_MS = 120_000; // first run compiles/loads ONNX models
const HIDDEN_FLAG = "--hidden";
const startedHidden = process.argv.includes(HIDDEN_FLAG);

// Handed to the sidecar and to the window it serves. The API is on 127.0.0.1, which
// every process on this machine can reach; the token is what makes the difference
// between our interface and something else on the machine.
const apiToken = crypto.randomUUID();
const HEALTH_PATH = "/api/health";

let sidecar = null;
let autoUpdateService = null;
let sidecarPort = null;
let sidecarLog = "";
// The process whose exit still matters. A sidecar we killed ourselves during a
// restart must not be reported as a crash.
let currentSidecar = null;
let restarting = false;
let quitting = false;
let mainWindow = null;
let settingsWindow = null;
let uiLanguage = "en";
let dictationOverlay = null;
let tray = null;
let isRecording = false;
let dictationActive = false;
let dictationHotkey =
  process.platform === "darwin" ? "RightCmd" : process.platform === "win32" ? "RightAlt" : "CommandOrControl+Shift+Space";
let dictationMode = "hold";
let dictationAutoPaste = true;
let dictationMuteOutput = false;
let dictationMinHoldMs = 200;
let dictationCancelKey = "Escape";
let dictationPasteDelayMs = 50;
let dictationHoldDownAt = 0;
let mutedSystemForDictation = false;
let cancelShortcutRegistered = false;
let keymonProc = null;
let windowsInputProc = null;

const fileInbox = createFileInbox({
  send: deliverAudioFile,
  canSend: () => Boolean(mainWindow && !mainWindow.isDestroyed() && !mainWindow.webContents.isLoading()),
});

function queueAudioFile(filePath) {
  if (!isCleanAbsolutePath(filePath)) return;
  if (!fs.existsSync(filePath)) return;
  fileInbox.add(filePath);
}

async function deliverAudioFile(filePath) {
  try {
    const buf = await fs.promises.readFile(filePath);
    if (!mainWindow || mainWindow.isDestroyed()) return;
    mainWindow.webContents.send("open-audio-file", {
      name: path.basename(filePath),
      path: filePath,
      bytes: new Uint8Array(buf),
    });
  } catch {
    fileInbox.ack(filePath);
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", (_event, argv) => {
    focusMainWindow();
    for (const arg of argv.slice(1)) {
      if (arg && !arg.startsWith("-") && fs.existsSync(arg)) queueAudioFile(arg);
    }
  });
}

app.whenReady().then(() => {
  buildApplicationMenu();
});

app.on("open-file", (event, filePath) => {
  event.preventDefault();
  focusMainWindow();
  queueAudioFile(filePath);
});

// The page reports its resolved theme (applyTheme in App.svelte): its own
// light/dark choice wins over the OS one, so the caption buttons sit on the
// canvas colour instead of a slab of a different shade cutting into the bar.
// The hexes are the gruvbox tokens the UI renders with (--ui-bg / --ui-ink in
// the monos-ui themes); keep the two in step when the theme recolours.
let titlebarThemeDark = null;

function titleBarOverlay() {
  const dark = titlebarThemeDark ?? nativeTheme.shouldUseDarkColors;
  return {
    color: dark ? "#282828" : "#fbf1c7",
    symbolColor: dark ? "#ebdbb2" : "#3c3836",
    height: 34,
  };
}

function refreshTitleBars() {
  for (const win of [mainWindow, settingsWindow]) {
    if (win && !win.isDestroyed() && process.platform === "win32") {
      win.setTitleBarOverlay(titleBarOverlay());
    }
  }
}

// The app builds its own menu. Without this, macOS shows Electron's default menu
// with DevTools and no Settings shortcut. Renderer actions use the same tray-action
// channel as the tray menu.
function buildApplicationMenu() {
  const send = (action) => {
    focusMainWindow();
    mainWindow?.webContents.send("tray-action", action);
  };
  const isMac = process.platform === "darwin";
  const en = uiLanguage === "en";
  const label = (ru, english) => en ? english : ru;
  const template = [
    ...(isMac
      ? [
          {
            label: "Protokol",
            submenu: [
              { role: "about", label: label("О Protokol", "About Protokol") },
              { type: "separator" },
              { label: label("Настройки…", "Settings…"), accelerator: "CmdOrCtrl+,", click: openSettingsWindow },
              { type: "separator" },
              { role: "services", label: label("Службы", "Services") },
              { type: "separator" },
              { role: "hide", label: label("Скрыть Protokol", "Hide Protokol") },
              { role: "hideOthers", label: label("Скрыть остальные", "Hide Others") },
              { role: "unhide", label: label("Показать все", "Show All") },
              { type: "separator" },
              { role: "quit", label: label("Завершить Protokol", "Quit Protokol") },
            ],
          },
        ]
      : []),
    {
      label: label("Файл", "File"),
      submenu: [
        { label: label("Новая встреча", "New meeting"), accelerator: "CmdOrCtrl+N", click: () => send("home") },
        { label: label("Открыть аудио…", "Open audio…"), accelerator: "CmdOrCtrl+O", click: () => send("open-file") },
        { label: label("Печать…", "Print…"), accelerator: "CmdOrCtrl+P", click: () => send("print") },
        { label: label("Найти…", "Find…"), accelerator: "CmdOrCtrl+F", click: () => send("find") },
        { label: label("Экспорт TXT…", "Export TXT…"), click: () => send("export-txt") },
        { label: label("Экспорт Markdown…", "Export Markdown…"), click: () => send("export-md") },
        { label: label("История", "History"), accelerator: "CmdOrCtrl+1", click: () => send("history") },
        ...(isMac ? [] : [{ type: "separator" }, { role: "quit", label: label("Выход", "Quit") }]),
      ],
    },
    {
      label: label("Правка", "Edit"),
      submenu: [
        { role: "undo", label: label("Отменить", "Undo") },
        { role: "redo", label: label("Повторить", "Redo") },
        { type: "separator" },
        { role: "cut", label: label("Вырезать", "Cut") },
        { role: "copy", label: label("Скопировать", "Copy") },
        { role: "paste", label: label("Вставить", "Paste") },
        { role: "selectAll", label: label("Выбрать всё", "Select All") },
      ],
    },
    {
      label: label("Вид", "View"),
      submenu: [
        { label: label("Записать встречу", "Record meeting"), click: () => send("start") },
        { label: label("Стоп и расшифровать", "Stop and transcribe"), click: () => send("stop") },
        { type: "separator" },
        { label: label("Показать/скрыть боковую панель", "Toggle sidebar"), click: () => send("toggle-sidebar") },
        { role: "reload", label: label("Перезагрузить", "Reload") },
        { role: "togglefullscreen", label: label("Полный экран", "Toggle Full Screen") },
      ],
    },
    {
      role: "window",
      label: label("Окно", "Window"),
      submenu: [
        { role: "minimize", label: label("Свернуть", "Minimize") },
        { role: "zoom", label: label("Изменить масштаб", "Zoom") },
        ...(isMac ? [{ type: "separator" }, { role: "front", label: label("Все окна на передний план", "Bring All to Front") }] : []),
      ],
    },
    {
      role: "help",
      label: label("Справка", "Help"),
      submenu: [{ label: label("Открыть справку", "Open Help"), click: () => send("help") }],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function openSettingsWindow() {
  if (!sidecarPort) return;
  if (settingsWindow && !settingsWindow.isDestroyed()) {
    if (settingsWindow.isMinimized()) settingsWindow.restore();
    settingsWindow.show(); settingsWindow.focus(); return;
  }
  const origin = `http://127.0.0.1:${sidecarPort}`;
  settingsWindow = new BrowserWindow({ width: 900, height: 760, title: uiLanguage === "en" ? "Settings" : "Настройки", resizable: true, minimizable: false, maximizable: false, webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  settingsWindow.setMenuBarVisibility(false);
  settingsWindow.on("closed", () => { settingsWindow = null; });
  settingsWindow.webContents.setWindowOpenHandler(({ url }) => { if (!allowedOrigin(url, origin)) { try { if (["https:", "http:"].includes(new URL(url).protocol)) void shell.openExternal(url); } catch {} } return { action: "deny" }; });
  settingsWindow.webContents.on("will-navigate", (event, url) => { if (!allowedOrigin(url, origin)) { event.preventDefault(); try { if (["https:", "http:"].includes(new URL(url).protocol)) void shell.openExternal(url); } catch {} } });
  await settingsWindow.loadURL(`${origin}/?settings=1&token=${encodeURIComponent(apiToken)}`);
}

function focusMainWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function updateTrayMenu() {
  if (!tray) return;
  if (process.platform === "darwin") {
    tray.setTitle(isRecording ? ` ● ${uiLanguage === "en" ? "Recording" : "Запись"}` : "");
  }
  const sendAction = (action) => {
    focusMainWindow();
    mainWindow?.webContents.send("tray-action", action);
  };
  const label = (ru, english) => uiLanguage === "en" ? english : ru;
  const template = isRecording
    ? [
        { label: label("Идёт запись встречи", "Meeting recording in progress"), enabled: false },
        { label: label("Стоп и расшифровать", "Stop and transcribe"), click: () => sendAction("stop") },
        { type: "separator" },
        { label: label("Открыть Protokol", "Open Protokol"), click: focusMainWindow },
        { label: label("Выйти", "Quit"), click: () => app.quit() },
      ]
    : [
        { label: label("Начать запись встречи", "Record meeting"), click: () => sendAction("start") },
        {
          label: dictationActive ? label("Остановить диктовку", "Stop dictation") : label("Быстрая диктовка", "Quick dictation"),
          ...(dictationHotkey.includes("+") ? { accelerator: dictationHotkey } : {}),
          click: () => void triggerDictation(),
        },
        { type: "separator" },
        { label: label("Открыть Protokol", "Open Protokol"), click: focusMainWindow },
        { label: label("Выйти", "Quit"), click: () => app.quit() },
      ];
  tray.setContextMenu(Menu.buildFromTemplate(template));
}

function positionDictationOverlay(win) {
  if (!win || win.isDestroyed()) return;
  const cursor = screen.getCursorScreenPoint();
  const display = screen.getDisplayNearestPoint(cursor);
  const area = display.workArea;
  const [w, h] = win.getSize();
  const x = Math.round(area.x + (area.width - w) / 2);
  const y = Math.round(area.y + area.height - h - 24);
  win.setPosition(x, y, false);
}

async function ensureDictationOverlay() {
  if (!sidecarPort) return null;
  if (dictationOverlay && !dictationOverlay.isDestroyed()) return dictationOverlay;
  dictationOverlay = new BrowserWindow({
    width: 440,
    height: 84,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    skipTaskbar: true,
    focusable: false,
    hasShadow: false,
    show: false,
    alwaysOnTop: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  if (process.platform === "darwin") {
    dictationOverlay.setAlwaysOnTop(true, "floating");
    dictationOverlay.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  }
  dictationOverlay.on("closed", () => {
    dictationOverlay = null;
  });
  await dictationOverlay.loadURL(
    `http://127.0.0.1:${sidecarPort}/?dictation_overlay=1&token=${encodeURIComponent(apiToken)}`,
  );
  return dictationOverlay;
}

function setSystemOutputMutedForDictation(shouldMute) {
  if (process.platform !== "darwin") return;
  if (shouldMute) {
    if (!dictationMuteOutput || mutedSystemForDictation) return;
    execFile("osascript", ["-e", "get volume settings"], { timeout: 1500 }, (err, stdout) => {
      if (err || !String(stdout || "").includes("output muted:false")) return;
      execFile("osascript", ["-e", "set volume with output muted"], { timeout: 1500 }, (muteErr) => {
        if (!muteErr) mutedSystemForDictation = true;
      });
    });
  } else if (mutedSystemForDictation) {
    mutedSystemForDictation = false;
    execFile("osascript", ["-e", "set volume without output muted"], { timeout: 1500 }, () => {});
  }
}

function unregisterCancelShortcut() {
  if (!cancelShortcutRegistered) return;
  cancelShortcutRegistered = false;
  if (dictationCancelKey) {
    try {
      globalShortcut.unregister(dictationCancelKey);
    } catch {
      /* ignore */
    }
  }
}

function registerCancelShortcut() {
  unregisterCancelShortcut();
  const key = String(dictationCancelKey || "").trim();
  if (!key || key === dictationHotkey) return;
  try {
    cancelShortcutRegistered = globalShortcut.register(key, () => {
      void triggerDictation("cancel");
    });
  } catch {
    cancelShortcutRegistered = false;
  }
}

async function triggerDictation(action = "toggle") {
  const win = await ensureDictationOverlay();
  if (!win || win.isDestroyed()) return;
  let effectiveAction = action;
  if (action === "start") {
    dictationHoldDownAt = Date.now();
    setSystemOutputMutedForDictation(true);
  } else if (action === "stop") {
    const heldMs = dictationHoldDownAt > 0 ? Date.now() - dictationHoldDownAt : dictationMinHoldMs;
    dictationHoldDownAt = 0;
    setSystemOutputMutedForDictation(false);
    if (dictationMode === "hold" && dictationMinHoldMs > 0 && heldMs < dictationMinHoldMs) {
      effectiveAction = "cancel";
    }
  } else if (action === "cancel") {
    dictationHoldDownAt = 0;
    setSystemOutputMutedForDictation(false);
  }
  if (effectiveAction !== "stop" && effectiveAction !== "cancel") {
    positionDictationOverlay(win);
    win.showInactive();
  }
  const channel =
    effectiveAction === "start"
      ? "dictation-start"
      : effectiveAction === "stop"
        ? "dictation-stop"
        : effectiveAction === "cancel"
          ? "dictation-cancel"
          : "dictation-toggle";
  win.webContents.send(channel);
}

function stopKeymon() {
  if (keymonProc) {
    try {
      keymonProc.kill("SIGTERM");
    } catch {
      /* ignore */
    }
    keymonProc = null;
  }
}

function startKeymon(hotkey) {
  stopKeymon();
  if (process.platform !== "darwin") return false;
  const bin = app.isPackaged ? path.join(process.resourcesPath, "keymon") : path.join(__dirname, "bin", "keymon");
  if (!fs.existsSync(bin)) return false;
  const proc = spawn(bin, [hotkey], { stdio: ["ignore", "pipe", "ignore"] });
  keymonProc = proc;
  let buf = "";
  proc.stdout.on("data", (chunk) => {
    buf += chunk.toString("utf8");
    const lines = buf.split("\n");
    buf = lines.pop() || "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const msg = JSON.parse(trimmed);
        if (msg.event === "down") void triggerDictation("start");
        else if (msg.event === "up") void triggerDictation("stop");
        else if (msg.event === "trusted") {
          globalShortcut.unregisterAll();
        } else if (msg.event === "permission_needed") {
          try {
            globalShortcut.register(hotkey, () => {
              void triggerDictation("toggle");
            });
          } catch {
            /* ignore */
          }
          mainWindow?.webContents.send("dictation-permission-needed");
        }
      } catch {
        /* ignore malformed line */
      }
    }
  });
  proc.on("exit", () => {
    if (keymonProc === proc) keymonProc = null;
  });
  return true;
}

function stopWindowsInputHelper() {
  if (windowsInputProc) {
    try {
      windowsInputProc.kill();
    } catch {
      /* ignore */
    }
    windowsInputProc = null;
  }
}

function windowsInputCommand(args) {
  if (app.isPackaged) {
    const exe = process.platform === "win32" ? "protokol-api.exe" : "protokol-api";
    return {
      command: path.join(process.resourcesPath, "sidecar", "protokol-api", exe),
      args,
      cwd: path.join(process.resourcesPath, "sidecar", "protokol-api"),
    };
  }
  return {
    command: process.env.PROTOKOL_PYTHON || process.env.STTSHKA_PYTHON || "python",
    args: [path.join(__dirname, "..", "api", "windows_input.py"), ...args],
    cwd: path.join(__dirname, "..", "api"),
  };
}

function startWindowsInputHelper(hotkey) {
  stopWindowsInputHelper();
  if (process.platform !== "win32") return false;
  const { command, args, cwd } = windowsInputCommand(["--monitor", hotkey]);
  const proc = spawn(command, args, { cwd, stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
  windowsInputProc = proc;
  let buf = "";
  proc.stdout.on("data", (chunk) => {
    buf += chunk.toString("utf8");
    const lines = buf.split("\n");
    buf = lines.pop() || "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const msg = JSON.parse(trimmed);
        if (msg.event === "down") void triggerDictation("start");
        else if (msg.event === "up") void triggerDictation("stop");
        else if (msg.error) reportHotkey(hotkey, false);
      } catch {
        /* ignore malformed line */
      }
    }
  });
  proc.on("error", () => reportHotkey(hotkey, false));
  proc.on("exit", () => {
    if (windowsInputProc === proc) windowsInputProc = null;
  });
  return true;
}

function registerDictationHotkey(nextHotkey, nextMode = dictationMode) {
  const platformDefault =
    process.platform === "darwin" ? "RightCmd" : process.platform === "win32" ? "RightAlt" : "CommandOrControl+Shift+Space";
  let clean = String(nextHotkey || "").trim() || platformDefault;
  if (process.platform !== "darwin" && (clean === "RightCmd" || clean === "RightOption")) {
    clean = platformDefault;
  }
  const modeClean = nextMode === "hold" || nextMode === "silence" ? nextMode : "toggle";
  stopKeymon();
  stopWindowsInputHelper();
  globalShortcut.unregisterAll();
  dictationHotkey = clean;

  if (modeClean === "hold" && startWindowsInputHelper(clean)) {
    dictationMode = "hold";
    reportHotkey(clean, true);
    updateTrayMenu();
    return;
  }
  if (modeClean === "hold" && startKeymon(clean)) {
    dictationMode = "hold";
    reportHotkey(clean, true);
    updateTrayMenu();
    return;
  }

  // A global shortcut reports presses but not key-up. If no native hold helper
  // is available, toggle is the only mode that cannot leave the microphone open.
  dictationMode = modeClean === "hold" ? "toggle" : modeClean;
  if (dictationMode !== modeClean) {
    mainWindow?.webContents.send("dictation-mode-fallback", { requested: modeClean, effective: dictationMode });
  }

  let registered = false;
  try {
    // register returns false when another application already owns the accelerator,
    // and it does not throw. Ignoring the answer left the person with a hotkey the
    // settings screen showed as active and a key that did nothing in the call they
    // were taking.
    registered = globalShortcut.register(clean, () => {
      void triggerDictation("toggle");
    });
  } catch {
    /* an accelerator Chromium cannot parse is a conflict too */
  }
  reportHotkey(clean, registered);
  updateTrayMenu();
}

/** Tell the window whether the dictation key is ours, so it can say so. */
function reportHotkey(hotkey, registered) {
  try {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("dictation-hotkey-conflict", {
        hotkey,
        registered: Boolean(registered),
      });
    }
  } catch {
    /* the window may be reloading */
  }
}

function applyStartAtLogin(enabled) {
  if (process.platform !== "darwin" && process.platform !== "win32") return;
  try {
    const settings = { openAtLogin: Boolean(enabled) };
    if (enabled) {
      settings.args = [HIDDEN_FLAG];
      if (process.platform === "win32") settings.path = app.getPath("exe");
      if (process.platform === "darwin") settings.openAsHidden = true;
    } else if (process.platform === "win32") {
      settings.path = app.getPath("exe");
      settings.args = [HIDDEN_FLAG];
    }
    app.setLoginItemSettings(settings);
  } catch {
    /* ignore in dev/sandboxed runs */
  }
}

function syncDictationFromSidecar(port) {
  http
    .get(
      {
        host: "127.0.0.1",
        port,
        path: "/api/settings",
        timeout: 3000,
        headers: { "X-Protokol-Token": apiToken },
      },
      (res) => {
      let body = "";
      res.on("data", (chunk) => {
        body += chunk;
      });
      res.on("end", () => {
        try {
          const parsed = JSON.parse(body);
          const hk = parsed?.dictation_hotkey || dictationHotkey;
          const mode = parsed?.dictation_mode || dictationMode;
          if (typeof parsed?.dictation_auto_paste === "boolean") dictationAutoPaste = parsed.dictation_auto_paste;
          if (typeof parsed?.dictation_mute_output === "boolean") dictationMuteOutput = parsed.dictation_mute_output;
          if (typeof parsed?.dictation_min_hold_ms === "number") dictationMinHoldMs = parsed.dictation_min_hold_ms;
          if (typeof parsed?.dictation_cancel_key === "string") dictationCancelKey = parsed.dictation_cancel_key;
          if (typeof parsed?.dictation_paste_delay_ms === "number") dictationPasteDelayMs = parsed.dictation_paste_delay_ms;
          registerDictationHotkey(hk, mode);
          if (typeof parsed?.start_at_login === "boolean" && app.isPackaged) {
            applyStartAtLogin(parsed.start_at_login);
          }
        } catch {
          registerDictationHotkey(dictationHotkey);
        }
      });
    })
    .on("error", () => registerDictationHotkey(dictationHotkey));
}

function setupTray() {
  if (tray) return;
  const icon = nativeImage.createFromPath(path.join(__dirname, "icon.png")).resize({ width: 18, height: 18 });
  tray = new Tray(icon);
  tray.setToolTip("Protokol");
  updateTrayMenu();
}

function freePort() {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.unref();
    probe.on("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const { port } = probe.address();
      probe.close(() => resolve(port));
    });
  });
}

function waitForHealth(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const attempt = () => {
      const request = http.get({ host: "127.0.0.1", port, path: HEALTH_PATH, timeout: 3000 }, (response) => {
        response.resume();
        if (response.statusCode === 200) return resolve();
        retry();
      });
      request.on("error", retry);
      request.on("timeout", () => {
        request.destroy();
        retry();
      });
    };
    const retry = () => {
      if (Date.now() > deadline) {
        return reject(new Error(`Сервер не ответил за ${Math.round(timeoutMs / 1000)} с`));
      }
      setTimeout(attempt, 500);
    };
    attempt();
  });
}

/** Sidecar as a packaged binary, or straight from source during development. */
function sidecarCommand() {
  if (app.isPackaged) {
    // PyInstaller onedir: resources/sidecar/protokol-api/{protokol-api,_internal/}
    const exe = process.platform === "win32" ? "protokol-api.exe" : "protokol-api";
    return {
      command: path.join(process.resourcesPath, "sidecar", "protokol-api", exe),
      args: [],
      cwd: path.join(process.resourcesPath, "sidecar", "protokol-api"),
    };
  }
  return {
    command: process.env.PROTOKOL_PYTHON || process.env.STTSHKA_PYTHON || "python3",
    args: [path.join(__dirname, "..", "api", "main.py")],
    cwd: path.join(__dirname, "..", "api"),
  };
}

function sidecarEnv(port) {
  const env = {
    ...process.env,
    HOST: "127.0.0.1",
    PORT: String(port),
    PROTOKOL_VERSION: app.getVersion(),
    PYTHONUNBUFFERED: "1",
    PYTHONIOENCODING: "utf-8",
    ORT_DISABLE_TELEMETRY: "1",
    // Long files pin one core for minutes. The window and whatever the person is
    // doing beside it should keep their turn, so the sidecar runs a little lower.
    PROTOKOL_NICE: "1",
    // The sidecar is a child of this process; if this process is killed with -9 the
    // child would keep serving on a port nobody owns, so it is told whose it is.
    PROTOKOL_PARENT_PID: String(process.pid),
    PROTOKOL_API_TOKEN: apiToken,
  };
  if (!env.MODELS_DIR) {
    // Packaged builds fetch their models on first launch into the user's data folder,
    // so the installer stays small and the models survive an app update. A development
    // run keeps reading ./models, which download_models.sh fills.
    env.MODELS_DIR = app.isPackaged
      ? path.join(app.getPath("userData"), "models")
      : path.join(__dirname, "..", "models");
    fs.mkdirSync(env.MODELS_DIR, { recursive: true });
  }
  if (!env.WEB_DIST_DIR) {
    env.WEB_DIST_DIR = app.isPackaged
      ? path.join(process.resourcesPath, "web")
      : path.join(__dirname, "..", "web", "dist");
  }
  if (!env.PROTOKOL_ENV_FILE) {
    if (env.STTSHKA_ENV_FILE) {
      env.PROTOKOL_ENV_FILE = env.STTSHKA_ENV_FILE;
    } else if (app.isPackaged) {
      const envFile = path.join(app.getPath("userData"), ".env");
      migrateLegacyEnv(envFile);
      env.PROTOKOL_ENV_FILE = envFile;
    } else {
      env.PROTOKOL_ENV_FILE = path.join(__dirname, "..", ".env");
    }
  }
  return env;
}

/**
 * Copy settings/sessions/folders from earlier app names ("STT PII", "sttshka-desktop")
 * into the current userData folder once, before the sidecar starts.
 */
function migrateLegacyEnv(target) {
  try {
    const targetDir = path.dirname(target);
    fs.mkdirSync(targetDir, { recursive: true });
    for (const legacyName of ["sttshka-desktop", "STT PII"]) {
      const legacyDir = path.join(app.getPath("appData"), legacyName);
      for (const file of [".env", "sessions.json", "folders.json"]) {
        const src = path.join(legacyDir, file);
        const dst = path.join(targetDir, file);
        if (!fs.existsSync(dst) && fs.existsSync(src)) {
          fs.copyFileSync(src, dst);
        }
      }
    }
  } catch {
    /* best effort */
  }
}

/** One sentence and a button, instead of an error box and a quit. */
function reportSidecarDown(message) {
  const detail = sidecarLog
    .split("\n")
    .filter((line) => line.trim())
    .slice(-12)
    .join("\n");
  try {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send("sidecar-down", { message, detail });
    }
  } catch {
    /* the window may already be gone */
  }
}

async function restartSidecar() {
  if (restarting) return;
  restarting = true;
  try {
    stopSidecar();
    await createWindow();
  } catch (error) {
    reportSidecarDown(`Перезапуск не удался: ${error.message}`);
  } finally {
    restarting = false;
  }
}

function stopSidecar() {
  if (sidecar && sidecar.exitCode === null) {
    const dying = sidecar;
    if (process.platform === "win32") dying.kill();
    else dying.kill("SIGTERM");
    // uvicorn stops on SIGTERM, but a sidecar holding an ONNX session can sit in a
    // native call and ignore it. Left alone, it keeps serving on an unauthenticated
    // API on a port nobody owns any more.
    const force = setTimeout(() => {
      if (dying.exitCode === null && dying.signalCode === null) {
        if (process.platform === "win32") dying.kill();
        else dying.kill("SIGKILL");
      }
    }, 3000);
    force.unref?.();
    sidecar = null;
  }
}

async function createWindow() {
  const port = await freePort();
  const { command, args, cwd } = sidecarCommand();

  sidecar = spawn(command, args, { cwd, env: sidecarEnv(port), stdio: ["ignore", "pipe", "pipe"], windowsHide: true });
  const record = (chunk) => {
    sidecarLog = (sidecarLog + chunk.toString()).slice(-8000);
  };
  sidecar.stdout.on("data", record);
  sidecar.stderr.on("data", record);
  sidecar.on("exit", (code) => {
    const dying = sidecar;
    sidecar = null;
    if (quitting || dying !== currentSidecar) return;
    // The process that does the work is gone but the window is still up: every
    // request from here on fails, and an error box followed by a quit took the
    // history and the open transcript down with it. Say what happened and offer
    // the restart instead.
    reportSidecarDown(
      code === 0 || code === null
        ? "Обработка остановилась сама."
        : `Обработка остановилась с кодом ${code}.`,
    );
  });
  currentSidecar = sidecar;

  try {
    await waitForHealth(port, STARTUP_TIMEOUT_MS);
  } catch (error) {
    stopSidecar();
    if (mainWindow && !mainWindow.isDestroyed()) {
      reportSidecarDown(`Обработка не запустилась: ${error.message}`);
      return;
    }
    dialog.showErrorBox("Не удалось запустить обработку", `${error.message}\n\n${sidecarLog.slice(-2000)}`);
    app.quit();
  }

  sidecarPort = port;
  console.log(`[protokol] sidecar ready on http://127.0.0.1:${port}`);
  await openMainWindow(port, { reload: true });
}

async function openMainWindow(port, { reload = false } = {}) {
  if (mainWindow && !mainWindow.isDestroyed() && !reload) {
    focusMainWindow();
    return;
  }
  if (mainWindow && !mainWindow.isDestroyed() && reload) {
    // Restarting the engine means a new port and a new token, so the page has to
    // be loaded again rather than focused.
    await mainWindow.loadURL(`${`http://127.0.0.1:${port}`}/?token=${encodeURIComponent(apiToken)}`);
    syncDictationFromSidecar(port);
    return;
  }
  const origin = `http://127.0.0.1:${port}`;
  // The token travels in the address of the page the shell opens; the interface
  // keeps it for the session, sends it in a header and takes it out of the address.
  // Navigation is judged by the origin alone: the token is not part of every URL.
  const startUrl = `${origin}/?token=${encodeURIComponent(apiToken)}`;
  const isMac = process.platform === "darwin";
  const isWindows = process.platform === "win32";
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    show: false,
    title: "Protokol",
    titleBarStyle: isMac ? "hiddenInset" : isWindows ? "hidden" : "default",
    ...(isWindows ? { titleBarOverlay: titleBarOverlay() } : {}),
    ...(isMac ? { trafficLightPosition: { x: 16, y: 18 } } : {}),
    autoHideMenuBar: !isMac,
    // The UI is our own local page; keep node out of it.
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow.webContents.on("render-process-gone", (_event, details) => recoverMainWindow(`render-process-gone:${details.reason}`));
  mainWindow.webContents.on("did-start-loading", () => fileInbox.loaded());
  mainWindow.webContents.on("did-finish-load", () => fileInbox.ready());

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (!allowedOrigin(url, origin) && ["https:", "http:"].includes((() => { try { return new URL(url).protocol; } catch { return ""; } })())) void shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (!allowedOrigin(url, origin)) {
      event.preventDefault();
      if (["https:", "http:"].includes((() => { try { return new URL(url).protocol; } catch { return ""; } })())) {
        void shell.openExternal(url);
      }
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  await mainWindow.loadURL(startUrl);
  if (!startedHidden) mainWindow.show();
  // Load persisted language before rebuilding native labels.
  fetch(`${origin}/api/settings`, { headers: { "x-protokol-token": apiToken } }).then(r => r.json()).then(s => {
    const preference = s.ui_language || s.language || "en";
    uiLanguage = preference === "ru" ? "ru" : "en";
    buildApplicationMenu();
  }).catch(() => {});
  syncDictationFromSidecar(port);
  void ensureDictationOverlay();
  for (const arg of process.argv.slice(app.isPackaged ? 1 : 2)) {
    if (arg && !arg.startsWith("-") && fs.existsSync(arg)) queueAudioFile(arg);
  }
  fileInbox.ready();
}

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    stopSidecar();
    app.quit();
  }
});

app.on("activate", () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    focusMainWindow();
  } else if (sidecar && sidecarPort) {
    void openMainWindow(sidecarPort);
  } else {
    void createWindow();
  }
});

app.on("before-quit", () => {
  quitting = true;
  autoUpdateService?.dispose();
  if (settingsWindow && !settingsWindow.isDestroyed()) settingsWindow.destroy();
  stopKeymon();
  stopWindowsInputHelper();
  fileInbox.stop();
  globalShortcut.unregisterAll();
  stopSidecar();
});

function recoverMainWindow(reason) {
  if (quitting) return;
  // Keep crash diagnostics free of renderer content, which may hold transcripts.
  console.error(`[protokol] renderer recovery: ${reason}`);
  if (mainWindow && !mainWindow.isDestroyed()) {
    const win = mainWindow;
    setTimeout(() => { if (!quitting && !win.isDestroyed()) win.reload(); }, 300);
  } else if (sidecarPort) void openMainWindow(sidecarPort);
}

app.on("child-process-gone", (_event, details) => recoverMainWindow(`child-process-gone:${details.type}:${details.reason}`));
process.on("uncaughtException", () => recoverMainWindow("uncaughtException"));

app.whenReady().then(() => {
  nativeTheme.on("updated", refreshTitleBars);
  autoUpdateService = setupAutoUpdater({
    app,
    autoUpdater,
    dialog,
    mainWindow,
    enabled: packageJson.build?.extraMetadata?.protokol?.autoUpdate === true,
  });

  // Capture system audio on macOS 14.2+ (CoreAudio Taps / ScreenCaptureKit) without virtual drivers.
  session.defaultSession.setDisplayMediaRequestHandler(
    (_request, callback) => {
      // Let macOS present its system picker. Never choose a screen or enable
      // loopback audio without the person's explicit selection.
      try { callback(process.platform === "darwin" ? {} : { audio: "loopback" }); } catch { /* request was cancelled */ }
    },
    { useSystemPicker: process.platform === "darwin" },
  );

  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const url = webContents.getURL();
    const isLocal = allowedOrigin(url, `http://127.0.0.1:${sidecarPort}`) || allowedOrigin(url, `http://localhost:${sidecarPort}`);
    const allowed = permission === "media" || permission === "display-capture";
    callback(isLocal && allowed);
  });

  ipcMain.on("titlebar-theme", (_event, dark) => {
    titlebarThemeDark = Boolean(dark);
    refreshTitleBars();
  });

  ipcMain.on("open-audio-file-ack", (event, filePath) => {
    if (mainWindow && !mainWindow.isDestroyed() && event.sender === mainWindow.webContents) {
      fileInbox.ack(String(filePath || ""));
    }
  });

  ipcMain.on("recording-state", (_event, active) => {
    isRecording = Boolean(active);
    updateTrayMenu();
  });

  ipcMain.on("dictation-state", (_event, active) => {
    dictationActive = Boolean(active);
    if (dictationActive) {
      setSystemOutputMutedForDictation(true);
      registerCancelShortcut();
    } else {
      setSystemOutputMutedForDictation(false);
      unregisterCancelShortcut();
    }
    updateTrayMenu();
  });

  ipcMain.on("dictation-hide", () => {
    if (dictationOverlay && !dictationOverlay.isDestroyed()) dictationOverlay.hide();
  });
  ipcMain.on("close-settings", (event) => {
    if (settingsWindow && !settingsWindow.isDestroyed() && event.sender === settingsWindow.webContents) settingsWindow.close();
  });

  ipcMain.on("dictation-config", (_event, cfg) => {
    const nextHk = cfg && typeof cfg.hotkey === "string" && cfg.hotkey.trim() ? cfg.hotkey : dictationHotkey;
    const nextMode = cfg && typeof cfg.mode === "string" ? cfg.mode : dictationMode;
    registerDictationHotkey(nextHk, nextMode);
    if (cfg && typeof cfg.autoPaste === "boolean") {
      dictationAutoPaste = cfg.autoPaste;
    }
    if (cfg && typeof cfg.muteOutput === "boolean") {
      dictationMuteOutput = cfg.muteOutput;
    }
    if (cfg && typeof cfg.minHoldMs === "number") {
      dictationMinHoldMs = cfg.minHoldMs;
    }
    if (cfg && typeof cfg.cancelKey === "string") {
      dictationCancelKey = cfg.cancelKey;
    }
    if (cfg && typeof cfg.pasteDelayMs === "number") {
      dictationPasteDelayMs = cfg.pasteDelayMs;
    }
    if (cfg && typeof cfg.startAtLogin === "boolean") {
      applyStartAtLogin(cfg.startAtLogin);
    }
  });

  ipcMain.on("restart-sidecar", () => {
    void restartSidecar();
  });

  // The classic share handoff: write the protocol to a temp .md the OS can
  // attach, then prefer the platform's own share sheet when one exists.
  // macOS: NSSharingServicePicker via `open` is not scriptable, so the file
  // opens in the default markdown handler instead. Windows has no system
  // share target for files, so the dialog offers copy/mailto/save.
  ipcMain.handle("share-text", async (event, payload) => {
    const win = BrowserWindow.fromWebContents(event.sender);
    const title = String(payload?.title || "Protokol").slice(0, 200);
    const text = String(payload?.text || "").slice(0, 2_000_000);
    if (!text) return { ok: false, error: "empty" };
    const safeName = (String(payload?.filename || "protocol.md").replace(/[^a-zA-Z0-9._-]+/g, "-") || "protocol.md").slice(0, 120);
    const dir = path.join(app.getPath("temp"), "protokol-share");
    await fs.promises.mkdir(dir, { recursive: true });
    const filePath = path.join(dir, safeName);
    await fs.promises.writeFile(filePath, text, "utf8");
    const cleanTitle = title.replace(/[\r\n]+/g, " ").trim();
    if (process.platform === "darwin") {
      await shell.openPath(filePath);
      return { ok: true, via: "open" };
    }
    const opened = await shell.openPath(filePath).catch(() => "error");
    if (opened) return { ok: false, error: opened };
    try {
      const mailto = `mailto:?subject=${encodeURIComponent(cleanTitle)}&body=${encodeURIComponent(text.slice(0, 1800))}`;
      const res = await dialog.showMessageBox(win ?? undefined, {
        type: "question",
        buttons: ["Скопировать текст", "Открыть почту", "Отмена"],
        defaultId: 0,
        cancelId: 2,
        title: cleanTitle,
        message: cleanTitle,
        detail: "Файл протокола сохранён во временной папке. Выберите, что сделать дальше.",
      });
      if (res.response === 0) {
        clipboard.writeText(text);
        return { ok: true, via: "clipboard" };
      }
      if (res.response === 1) {
        await shell.openExternal(mailto);
        return { ok: true, via: "mailto" };
      }
      return { ok: true, via: "file" };
    } catch (error) {
      return { ok: false, error: String(error?.message ?? error) };
    }
  });

  ipcMain.on("open-accessibility-settings", () => {
    if (process.platform === "darwin") {
      void shell.openExternal("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility");
    }
  });

  ipcMain.on("open-microphone-settings", () => {
    if (process.platform === "darwin") {
      void shell.openExternal("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone");
    } else if (process.platform === "win32") {
      void shell.openExternal("ms-settings:privacy-microphone");
    }
  });

  ipcMain.on("open-screen-recording-settings", () => {
    if (process.platform === "darwin") {
      void shell.openExternal("x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture");
    }
  });

  ipcMain.handle("get-permissions-status", () => ({
    platform: process.platform,
    microphone: process.platform === "darwin" ? systemPreferences.getMediaAccessStatus("microphone") : "granted",
    accessibility: process.platform === "darwin" ? systemPreferences.isTrustedAccessibilityClient(false) : true,
    screen: process.platform === "darwin" ? systemPreferences.getMediaAccessStatus("screen") : "granted",
  }));

  ipcMain.handle("request-microphone-permission", async () => {
    if (process.platform !== "darwin") return true;
    try {
      return await systemPreferences.askForMediaAccess("microphone");
    } catch {
      return false;
    }
  });

  ipcMain.handle("request-accessibility-permission", () => {
    if (process.platform !== "darwin") return true;
    return systemPreferences.isTrustedAccessibilityClient(true);
  });

  ipcMain.on("set-window-title", (event, title) => {
    if (mainWindow && !mainWindow.isDestroyed() && event.sender === mainWindow.webContents) {
      mainWindow.setTitle(String(title || "").slice(0, 80));
    }
  });

  ipcMain.handle("get-desktop-logs", () => sidecarLog);

  function runPasteCommand(command, args, timeout = 3000, options = {}) {
    return new Promise((resolve) => {
      execFile(command, args, { timeout, ...options }, (error) => resolve(!error));
    });
  }

  async function pasteIntoActiveWindow() {
    if (process.platform === "darwin") {
      const keymonBin = app.isPackaged
        ? path.join(process.resourcesPath, "keymon")
        : path.join(__dirname, "bin", "keymon");
      if (fs.existsSync(keymonBin) && await runPasteCommand(keymonBin, ["--paste"], 2000)) return true;
      return runPasteCommand(
        "osascript",
        ["-e", 'tell application "System Events" to key code 9 using command down'],
      );
    }
    if (process.platform === "win32") {
      const { command, args, cwd } = windowsInputCommand(["--paste"]);
      return runPasteCommand(command, args, 3000, { cwd, windowsHide: true });
    }
    return runPasteCommand("xdotool", ["key", "ctrl+v"]);
  }

  ipcMain.handle("dictation-deliver", (_event, text) => {
    const clean = String(text || "").trim();
    if (!clean) return { copied: false, pasted: false };
    // The trailing space belongs to the insertion, not the text: it keeps the
    // next typed word from growing onto the dictated one mid-sentence.
    // Clipboard-only delivery (auto-paste off) keeps the text exact.
    clipboard.writeText(dictationAutoPaste ? clean + " " : clean);
    mainWindow?.webContents.send("dictation-updated");
    if (!dictationAutoPaste) return { copied: true, pasted: false };
    const delay = Math.max(0, Math.min(1000, Number(dictationPasteDelayMs) || 0));
    return new Promise((resolve) => {
      setTimeout(async () => {
        resolve({ copied: true, pasted: await pasteIntoActiveWindow() });
      }, delay);
    });
  });

  // Protokol is not registered as an MCP server here. Writing into
  // ~/.claude.json on launch is a silent change to someone else's config, and the
  // server hands out raw transcripts and unmasked summaries -- a path out of the
  // machine that the person never asked for. The Help screen offers it explicitly
  // (`POST /api/mcp/install`), which is where a decision like this belongs.

  setupTray();

  if (process.platform === "darwin") {
    let lastNotifiedAt = 0;
    let activeCallApp = "";
    let missedCallCount = 0;
    const CALL_PROCS = [
      ["CptHost", "Zoom"],
      ["zoom.us", "Zoom"],
      ["Microsoft Teams", "Teams"],
      ["FaceTime", "FaceTime"],
      ["Webex", "Webex"],
      ["Discord", "Discord"],
      ["Telegram", "Telegram"],
    ];
    const probeCall = () => {
      execFile("pmset", ["-g", "assertions"], { timeout: 2000 }, (err, stdout) => {
        if (err || !stdout) return;
        const lines = stdout.split("\n").filter((l) => /PreventUserIdleSystemSleep|NoIdleSleepAssertion|audio/i.test(l));
        const joined = lines.join("\n");
        const found = CALL_PROCS.find(([proc]) => joined.includes(proc));

        if (isRecording) {
          if (found) {
            activeCallApp = found[1];
            missedCallCount = 0;
          } else if (activeCallApp) {
            missedCallCount += 1;
            if (missedCallCount >= 2) {
              const endedApp = activeCallApp;
              activeCallApp = "";
              missedCallCount = 0;
              mainWindow?.webContents.send("call-ended", endedApp);
              if (Notification.isSupported()) {
                const n = new Notification({
                  title: `Звонок завершился (${endedApp})`,
                  body: "Нажмите, чтобы остановить запись и расшифровать",
                });
                n.on("click", () => {
                  focusMainWindow();
                  mainWindow?.webContents.send("tray-action", "stop");
                });
                n.show();
              }
            }
          }
          return;
        }

        activeCallApp = "";
        missedCallCount = 0;
        if (!found || Date.now() - lastNotifiedAt < 10 * 60_000) return;
        lastNotifiedAt = Date.now();
        const appName = found[1];
        mainWindow?.webContents.send("call-detected", appName);
        if (Notification.isSupported()) {
          const n = new Notification({
            title: uiLanguage === "en" ? `Call in progress (${appName})` : `Идёт звонок (${appName})`,
            body: uiLanguage === "en" ? "Click to start recording in Protokol" : "Нажмите, чтобы начать запись в Protokol",
          });
          n.on("click", () => {
            focusMainWindow();
            mainWindow?.webContents.send("tray-action", "start");
          });
          n.show();
        }
      });
    };
    const timer = setInterval(probeCall, 6000);
    timer.unref();
  }

  createWindow().catch((error) => {
    dialog.showErrorBox("Не удалось запустить приложение", String(error?.message ?? error));
    app.quit();
  });

  // No second `activate` handler here: the one above already covers a window that
  // is gone. Two of them both called `createWindow()` while the sidecar port was
  // still unknown, and the app started a second sidecar that nothing stopped.
});

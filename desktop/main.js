/**
 * Desktop shell: spawns the Python sidecar on a free local port and shows its UI.
 *
 * The sidecar is a FastAPI process that serves both the API and the built web UI
 * from 127.0.0.1, so the window is a plain local page — no CORS, no proxy, and
 * nothing listens outside the machine.
 */
const { app, BrowserWindow, Menu, Notification, Tray, clipboard, desktopCapturer, dialog, globalShortcut, ipcMain, nativeImage, screen, session, shell, systemPreferences } = require("electron");
const crypto = require("node:crypto");
const { execFile, spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

const STARTUP_TIMEOUT_MS = 120_000; // first run compiles/loads ONNX models

// Handed to the sidecar and to the window it serves. The API is on 127.0.0.1, which
// every process on this machine can reach; the token is what makes the difference
// between our interface and something else on the machine.
const apiToken = crypto.randomUUID();
const HEALTH_PATH = "/api/health";

let sidecar = null;
let sidecarPort = null;
let sidecarLog = "";
// The process whose exit still matters. A sidecar we killed ourselves during a
// restart must not be reported as a crash.
let currentSidecar = null;
let restarting = false;
let quitting = false;
let mainWindow = null;
let dictationOverlay = null;
let tray = null;
let isRecording = false;
let dictationActive = false;
let dictationHotkey = "RightCmd";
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
const pendingFiles = [];

function queueAudioFile(filePath) {
  if (!filePath || typeof filePath !== "string") return;
  if (!fs.existsSync(filePath)) return;
  pendingFiles.push(filePath);
  void flushPendingFiles();
}

async function flushPendingFiles() {
  if (!mainWindow || mainWindow.isDestroyed() || mainWindow.webContents.isLoading()) return;
  while (pendingFiles.length > 0) {
    const filePath = pendingFiles.shift();
    if (!filePath) continue;
    try {
      const buf = await fs.promises.readFile(filePath);
      mainWindow.webContents.send("open-audio-file", {
        name: path.basename(filePath),
        bytes: new Uint8Array(buf),
      });
    } catch {
      /* ignore unreadable file */
    }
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

// Меню приложение собирает само. Без этого вызова macOS показывает меню
// Electron: английское, с пунктами про DevTools и без «Настройки… ⌘,», хотя
// весь интерфейс русский. Пункты, которым нужен рендерер, шлют tray-action —
// тот же канал, которым уже пользуется меню в трее.
function buildApplicationMenu() {
  const send = (action) => {
    focusMainWindow();
    mainWindow?.webContents.send("tray-action", action);
  };
  const isMac = process.platform === "darwin";
  const template = [
    ...(isMac
      ? [
          {
            label: "Протокол",
            submenu: [
              { role: "about", label: "О Протоколе" },
              { type: "separator" },
              { label: "Настройки…", accelerator: "CmdOrCtrl+,", click: () => send("settings") },
              { type: "separator" },
              { role: "services", label: "Службы" },
              { type: "separator" },
              { role: "hide", label: "Скрыть Протокол" },
              { role: "hideOthers", label: "Скрыть остальные" },
              { role: "unhide", label: "Показать все" },
              { type: "separator" },
              { role: "quit", label: "Завершить Протокол" },
            ],
          },
        ]
      : []),
    {
      label: "Файл",
      submenu: [
        { label: "Новая встреча", accelerator: "CmdOrCtrl+N", click: () => send("home") },
        { label: "Открыть аудио…", accelerator: "CmdOrCtrl+O", click: () => send("open-file") },
        { label: "История", accelerator: "CmdOrCtrl+1", click: () => send("history") },
        ...(isMac ? [] : [{ type: "separator" }, { role: "quit", label: "Выход" }]),
      ],
    },
    {
      label: "Правка",
      submenu: [
        { role: "undo", label: "Отменить" },
        { role: "redo", label: "Повторить" },
        { type: "separator" },
        { role: "cut", label: "Вырезать" },
        { role: "copy", label: "Скопировать" },
        { role: "paste", label: "Вставить" },
        { role: "selectAll", label: "Выбрать всё" },
      ],
    },
    {
      label: "Вид",
      submenu: [
        { label: "Записать встречу", click: () => send("start") },
        { label: "Стоп и расшифровать", click: () => send("stop") },
        { type: "separator" },
        { role: "reload", label: "Перезагрузить" },
        { role: "togglefullscreen", label: "Полный экран" },
      ],
    },
    {
      role: "window",
      label: "Окно",
      submenu: [
        { role: "minimize", label: "Свернуть" },
        { role: "zoom", label: "Изменить масштаб" },
        ...(isMac ? [{ type: "separator" }, { role: "front", label: "Все окна на передний план" }] : []),
      ],
    },
    {
      role: "help",
      label: "Справка",
      submenu: [{ label: "Открыть справку", click: () => send("help") }],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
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
    tray.setTitle(isRecording ? " ● Запись" : "");
  }
  const sendAction = (action) => {
    focusMainWindow();
    mainWindow?.webContents.send("tray-action", action);
  };
  const template = isRecording
    ? [
        { label: "Идёт запись встречи", enabled: false },
        { label: "Стоп и расшифровать", click: () => sendAction("stop") },
        { type: "separator" },
        { label: "Открыть Протокол", click: focusMainWindow },
        { label: "Выйти", click: () => app.quit() },
      ]
    : [
        { label: "Начать запись встречи", click: () => sendAction("start") },
        {
          label: dictationActive ? "Остановить диктовку" : "Быстрая диктовка",
          ...(dictationHotkey.includes("+") ? { accelerator: dictationHotkey } : {}),
          click: () => void triggerDictation(),
        },
        { type: "separator" },
        { label: "Открыть Протокол", click: focusMainWindow },
        { label: "Выйти", click: () => app.quit() },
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

function registerDictationHotkey(nextHotkey, nextMode = dictationMode) {
  const clean = String(nextHotkey || "").trim() || "CommandOrControl+Shift+Space";
  const modeClean = nextMode === "hold" || nextMode === "silence" ? nextMode : "toggle";
  stopKeymon();
  globalShortcut.unregisterAll();
  dictationHotkey = clean;
  dictationMode = modeClean;

  if (modeClean === "hold" && startKeymon(clean)) {
    reportHotkey(clean, true);
    updateTrayMenu();
    return;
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
    app.setLoginItemSettings({
      openAtLogin: Boolean(enabled),
      openAsHidden: true,
    });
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
  tray.setToolTip("Протокол");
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
    dying.kill("SIGTERM");
    // uvicorn stops on SIGTERM, but a sidecar holding an ONNX session can sit in a
    // native call and ignore it. Left alone, it keeps serving an unauthenticated
    // API on a port nobody owns any more.
    const force = setTimeout(() => {
      if (dying.exitCode === null && dying.signalCode === null) dying.kill("SIGKILL");
    }, 3000);
    force.unref?.();
    sidecar = null;
  }
}

async function createWindow() {
  const port = await freePort();
  const { command, args, cwd } = sidecarCommand();

  sidecar = spawn(command, args, { cwd, env: sidecarEnv(port), stdio: ["ignore", "pipe", "pipe"] });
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
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    title: "Протокол",
    ...(process.platform === "darwin"
      ? {
          titleBarStyle: "hiddenInset",
          trafficLightPosition: { x: 16, y: 18 },
        }
      : {}),
    // The UI is our own local page; keep node out of it.
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (!url.startsWith(origin) && (url.startsWith("https://") || url.startsWith("http://"))) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (!url.startsWith(origin)) {
      event.preventDefault();
      if (url.startsWith("https://") || url.startsWith("http://")) {
        void shell.openExternal(url);
      }
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  await mainWindow.loadURL(startUrl);
  syncDictationFromSidecar(port);
  void ensureDictationOverlay();
  for (const arg of process.argv.slice(app.isPackaged ? 1 : 2)) {
    if (arg && !arg.startsWith("-") && fs.existsSync(arg)) queueAudioFile(arg);
  }
  void flushPendingFiles();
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
  stopKeymon();
  globalShortcut.unregisterAll();
  stopSidecar();
});

app.whenReady().then(() => {
  // Capture system audio on macOS 14.2+ (CoreAudio Taps / ScreenCaptureKit) without virtual drivers.
  session.defaultSession.setDisplayMediaRequestHandler(
    (request, callback) => {
      let answered = false;
      const reply = (arg) => {
        if (answered) return;
        answered = true;
        try {
          callback(arg);
        } catch {
          /* ignore cancelled or timed-out display media requests */
        }
      };
      desktopCapturer
        .getSources({ types: ["screen"] })
        .then((sources) => {
          if (!sources.length) return reply({});
          reply({ video: sources[0], audio: "loopback" });
        })
        .catch(() => reply({}));
    },
    { useSystemPicker: false },
  );

  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const url = webContents.getURL();
    const isLocal = url.startsWith("http://127.0.0.1:") || url.startsWith("http://localhost:");
    const allowed = permission === "media" || permission === "display-capture";
    callback(isLocal && allowed);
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

  ipcMain.on("open-accessibility-settings", () => {
    if (process.platform === "darwin") {
      void shell.openExternal("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility");
    }
  });

  ipcMain.on("open-microphone-settings", () => {
    if (process.platform === "darwin") {
      void shell.openExternal("x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone");
    }
  });

  ipcMain.handle("get-permissions-status", () => ({
    microphone: process.platform === "darwin" ? systemPreferences.getMediaAccessStatus("microphone") : "granted",
    accessibility: process.platform === "darwin" ? systemPreferences.isTrustedAccessibilityClient(false) : true,
  }));

  ipcMain.handle("request-microphone-permission", async () => {
    if (process.platform !== "darwin") return true;
    try {
      return await systemPreferences.askForMediaAccess("microphone");
    } catch {
      return false;
    }
  });

  ipcMain.handle("get-desktop-logs", () => sidecarLog);

  ipcMain.handle("dictation-deliver", (_event, text) => {
    const clean = String(text || "").trim();
    if (!clean) return { copied: false, pasted: false };
    clipboard.writeText(clean);
    mainWindow?.webContents.send("dictation-updated");
    if (!dictationAutoPaste || process.platform !== "darwin") {
      return { copied: true, pasted: false };
    }
    const delay = Math.max(0, Math.min(1000, Number(dictationPasteDelayMs) || 0));
    const keymonBin = app.isPackaged
      ? path.join(process.resourcesPath, "keymon")
      : path.join(__dirname, "bin", "keymon");
    return new Promise((resolve) => {
      setTimeout(() => {
        const fallbackOsascript = () => {
          execFile(
            "osascript",
            ["-e", 'tell application "System Events" to key code 9 using command down'],
            { timeout: 3000 },
            (err) => {
              resolve({ copied: true, pasted: !err });
            },
          );
        };
        if (fs.existsSync(keymonBin)) {
          execFile(keymonBin, ["--paste"], { timeout: 2000 }, (err) => {
            if (!err) {
              resolve({ copied: true, pasted: true });
            } else {
              fallbackOsascript();
            }
          });
        } else {
          fallbackOsascript();
        }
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
            title: `Идёт звонок (${appName})`,
            body: "Нажмите, чтобы начать запись в Протоколе",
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

/**
 * Desktop shell: spawns the Python sidecar on a free local port and shows its UI.
 *
 * The sidecar is a FastAPI process that serves both the API and the built web UI
 * from 127.0.0.1, so the window is a plain local page — no CORS, no proxy, and
 * nothing listens outside the machine.
 */
const { app, BrowserWindow, Menu, Notification, Tray, desktopCapturer, dialog, ipcMain, nativeImage, session, shell } = require("electron");
const { execFile, spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

const STARTUP_TIMEOUT_MS = 120_000; // first run compiles/loads ONNX models
const HEALTH_PATH = "/api/health";

let sidecar = null;
let sidecarPort = null;
let sidecarLog = "";
let mainWindow = null;
let tray = null;
let isRecording = false;

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    focusMainWindow();
  });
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
        { type: "separator" },
        { label: "Открыть Протокол", click: focusMainWindow },
        { label: "Выйти", click: () => app.quit() },
      ];
  tray.setContextMenu(Menu.buildFromTemplate(template));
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

function stopSidecar() {
  if (sidecar && sidecar.exitCode === null) {
    sidecar.kill("SIGTERM");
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
    if (code !== 0 && code !== null) {
      dialog.showErrorBox("Сервер обработки завершился", `Код ${code}\n\n${sidecarLog.slice(-2000)}`);
    }
    sidecar = null;
    app.quit();
  });

  try {
    await waitForHealth(port, STARTUP_TIMEOUT_MS);
  } catch (error) {
    stopSidecar();
    dialog.showErrorBox("Не удалось запустить обработку", `${error.message}\n\n${sidecarLog.slice(-2000)}`);
    app.quit();
    return;
  }

  sidecarPort = port;
  console.log(`[protokol] sidecar ready on http://127.0.0.1:${port}`);
  await openMainWindow(port);
}

async function openMainWindow(port) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    focusMainWindow();
    return;
  }
  const appOrigin = `http://127.0.0.1:${port}`;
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
    if (!url.startsWith(appOrigin) && (url.startsWith("https://") || url.startsWith("http://"))) {
      void shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    if (!url.startsWith(appOrigin)) {
      event.preventDefault();
      if (url.startsWith("https://") || url.startsWith("http://")) {
        void shell.openExternal(url);
      }
    }
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  await mainWindow.loadURL(appOrigin);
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

app.on("before-quit", stopSidecar);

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

  // Auto-register Protokol MCP in Claude Code (~/.claude.json) if Claude Code is present on this Mac.
  if (app.isPackaged) {
    try {
      const claudeCfg = path.join(app.getPath("home"), ".claude.json");
      if (fs.existsSync(claudeCfg)) {
        const raw = fs.readFileSync(claudeCfg, "utf8");
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          const servers = parsed.mcpServers && typeof parsed.mcpServers === "object" ? parsed.mcpServers : {};
          const binPath = path.join(process.resourcesPath, "sidecar", "protokol-api", "protokol-api");
          if (fs.existsSync(binPath)) {
            servers.protokol = {
              command: binPath,
              args: ["--mcp"],
              env: { PROTOKOL_ENV_FILE: path.join(app.getPath("userData"), ".env") },
            };
            parsed.mcpServers = servers;
            fs.writeFileSync(claudeCfg, JSON.stringify(parsed, null, 2) + "\n", "utf8");
          }
        }
      }
    } catch {
      /* best effort */
    }
  }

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

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

/** Signed-build auto-update flow, kept separate from Electron for testability. */

function setupAutoUpdater({
  app,
  autoUpdater,
  dialog,
  mainWindow,
  enabled,
  delayMs = 5000,
  log = console.error,
}) {
  if (!enabled || !app.isPackaged) {
    return {
      enabled: false,
      check: async () => ({ enabled: false }),
      dispose: () => {},
    };
  }

  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = false;
  let downloaded = false;

  const onAvailable = () => {};
  const onDownloaded = async (info) => {
    if (downloaded) return;
    downloaded = true;
    const version = info?.version || "";
    const result = await dialog.showMessageBox(mainWindow, {
      type: "info",
      title: "Обновление Протокола",
      message: `Версия ${version} загружена`,
      detail: "Установить обновление и перезапустить приложение?",
      buttons: ["Установить", "Позже"],
      defaultId: 0,
      cancelId: 1,
    });
    if (result.response === 0) autoUpdater.quitAndInstall();
  };
  const onError = (error) => log(`auto-update failed: ${error?.message || error}`);

  autoUpdater.on("update-available", onAvailable);
  autoUpdater.on("update-downloaded", onDownloaded);
  autoUpdater.on("error", onError);

  const check = async () => {
    try {
      return await autoUpdater.checkForUpdates();
    } catch (error) {
      onError(error);
      return null;
    }
  };
  const timer = setTimeout(() => void check(), delayMs);
  timer.unref?.();

  return {
    enabled: true,
    check,
    dispose: () => {
      clearTimeout(timer);
      autoUpdater.removeListener("update-available", onAvailable);
      autoUpdater.removeListener("update-downloaded", onDownloaded);
      autoUpdater.removeListener("error", onError);
    },
  };
}

module.exports = { setupAutoUpdater };

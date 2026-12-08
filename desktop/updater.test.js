const { test } = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { setupAutoUpdater } = require("./updater");

function fakeUpdater() {
  const events = new EventEmitter();
  const updater = {
    events,
    calls: 0,
    installed: false,
    on: (...args) => events.on(...args),
    removeListener: (...args) => events.removeListener(...args),
    checkForUpdates: async () => {
      updater.calls += 1;
      return { updateInfo: { version: "9.9.9" } };
    },
    quitAndInstall: () => {
      updater.installed = true;
    },
  };
  return updater;
}

test("ad-hoc and development builds do not run the updater", async () => {
  const updater = fakeUpdater();
  const service = setupAutoUpdater({
    app: { isPackaged: true },
    autoUpdater: updater,
    enabled: false,
    delayMs: 0,
  });
  assert.equal(service.enabled, false);
  await service.check();
  assert.equal(updater.calls, 0);
});

test("signed builds check and install only after confirmation", async () => {
  const updater = fakeUpdater();
  const prompts = [];
  const service = setupAutoUpdater({
    app: { isPackaged: true },
    autoUpdater: updater,
    enabled: true,
    delayMs: 60000,
    dialog: {
      showMessageBox: async (_window, options) => {
        prompts.push(options);
        return { response: 0 };
      },
    },
  });
  await service.check();
  assert.equal(updater.calls, 1);
  updater.events.emit("update-downloaded", { version: "9.9.9" });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(prompts.length, 1);
  assert.equal(updater.installed, true);
  service.dispose();
});

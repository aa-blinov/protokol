const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { createFileInbox, isCleanAbsolutePath } = require("./file-inbox");

test("local absolute paths are accepted and network/device paths are refused", () => {
  assert.equal(isCleanAbsolutePath(path.resolve("audio.wav")), true);
  assert.equal(isCleanAbsolutePath("audio.wav"), false);
  const unc = process.platform === "win32" ? "\\\\server\\share\\audio.wav" : "//server/share/audio.wav";
  assert.equal(isCleanAbsolutePath(unc), false);
});

test("a file is retried until the renderer acknowledges it", () => {
  const sent = [];
  const timers = [];
  let ready = false;
  const inbox = createFileInbox({
    send: (file) => sent.push(file),
    canSend: () => ready,
    resendMs: 1000,
    setTimer: (fn) => {
      timers.push(fn);
      return { unref() {} };
    },
    clearTimer: () => {},
  });

  inbox.add("C:\\audio.wav");
  assert.deepEqual(sent, []);
  assert.equal(timers.length, 1);

  ready = true;
  inbox.ready();
  assert.deepEqual(sent, ["C:\\audio.wav"]);
  assert.equal(inbox.size(), 1);

  inbox.ack("C:\\audio.wav");
  assert.equal(inbox.size(), 0);
});

test("adding the same path twice does not duplicate the queue", () => {
  let sends = 0;
  const inbox = createFileInbox({
    send: () => { sends += 1; },
    canSend: () => true,
    setTimer: () => ({ unref() {} }),
    clearTimer: () => {},
  });
  inbox.add("C:\\audio.wav");
  inbox.add("C:\\audio.wav");
  assert.equal(sends, 2);
  assert.equal(inbox.size(), 1);
});

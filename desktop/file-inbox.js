const path = require("node:path");

/** A normalized absolute local path, never a UNC share or Windows device path. */
function isCleanAbsolutePath(value) {
  return (
    typeof value === "string" &&
    value.length > 0 &&
    value.length <= 4096 &&
    !value.includes("\0") &&
    path.isAbsolute(value) &&
    path.normalize(value) === value &&
    !/^[\\/]{2}/.test(value)
  );
}

/**
 * Files handed over by the OS stay queued until the renderer acknowledges them.
 * A page that has loaded is not necessarily listening yet, so pushes repeat.
 */
function createFileInbox({
  send,
  canSend,
  resendMs = 1000,
  maxResends = 60,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
}) {
  let queue = [];
  let listening = false;
  let pushedToListener = new Set();
  let timer = null;
  let resends = 0;

  function stop() {
    if (timer) clearTimer(timer);
    timer = null;
  }

  function arm() {
    if (timer || queue.length === 0 || resends >= maxResends) return;
    timer = setTimer(() => {
      timer = null;
      resends += 1;
      flush();
    }, resendMs);
    timer.unref?.();
  }

  function flush() {
    if (queue.length === 0) {
      stop();
      return;
    }
    if (canSend()) {
      for (const filePath of queue.slice()) {
        send(filePath);
        if (listening) pushedToListener.add(filePath);
      }
    }
    arm();
  }

  return {
    add(filePath) {
      if (!queue.includes(filePath)) queue.push(filePath);
      resends = 0;
      flush();
    },
    loaded() {
      listening = false;
      pushedToListener.clear();
      resends = 0;
      flush();
    },
    ready() {
      listening = true;
      resends = 0;
      stop();
      flush();
    },
    ack(filePath) {
      queue = queue.filter((item) => item !== filePath);
      pushedToListener.delete(filePath);
      if (queue.length === 0) stop();
    },
    size: () => queue.length,
    stop,
  };
}

module.exports = { createFileInbox, isCleanAbsolutePath };

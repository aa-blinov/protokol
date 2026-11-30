const { test } = require("node:test");
const assert = require("node:assert/strict");
const { sameOrigin } = require("./origin");

test("same origin compares parsed origins, not string prefixes", () => {
  const app = "http://127.0.0.1:31415";
  assert.equal(sameOrigin(`${app}/?token=x`, app), true);
  assert.equal(sameOrigin("http://127.0.0.1:31415.evil.test/", app), false);
  assert.equal(sameOrigin("http://127.0.0.1:31415@evil.test/", app), false);
  assert.equal(sameOrigin("https://127.0.0.1:31415/", app), false);
  assert.equal(sameOrigin("not a url", app), false);
});

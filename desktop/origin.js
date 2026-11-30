function sameOrigin(candidate, expected) {
  try { return new URL(candidate).origin === new URL(expected).origin; } catch { return false; }
}
module.exports = { sameOrigin };

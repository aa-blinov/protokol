const fs = require("node:fs");
const path = require("node:path");

/** Keep third-party notices inside every packaged app before it is signed. */
module.exports = async function afterPack(context) {
  const { appOutDir, electronPlatformName } = context;
  const resources =
    electronPlatformName === "darwin"
      ? path.join(appOutDir, "Contents", "Resources")
      : path.join(appOutDir, "resources");
  fs.mkdirSync(resources, { recursive: true });
  for (const name of ["THIRD_PARTY_NOTICES.txt", "THIRD_PARTY_NOTICES-npm.txt"]) {
    fs.copyFileSync(path.join(__dirname, name), path.join(resources, name));
  }
};

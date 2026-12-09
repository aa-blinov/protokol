const fs = require("node:fs");
const path = require("node:path");

function appDirectory(context) {
  const { appOutDir, electronPlatformName } = context;
  if (electronPlatformName !== "darwin") return appOutDir;
  const bundle = fs.readdirSync(appOutDir).find((name) => name.endsWith(".app"));
  if (!bundle) throw new Error(`macOS app bundle not found in ${appOutDir}`);
  return path.join(appOutDir, bundle);
}

function executablePath(context) {
  const { electronPlatformName, packager } = context;
  const appDir = appDirectory(context);
  if (electronPlatformName === "darwin") {
    const dir = path.join(appDir, "Contents", "MacOS");
    const preferred = packager.appInfo.executableName || "protokol";
    const found = fs.readdirSync(dir).find((name) => name === preferred || name === "protokol" || name === "Protokol");
    if (!found) throw new Error(`Electron executable not found in ${dir}`);
    return path.join(dir, found);
  }
  const name = `${packager.appInfo.executableName || "protokol"}${electronPlatformName === "win32" ? ".exe" : ""}`;
  return path.join(appDir, name);
}

/** Keep third-party notices inside every packaged app and harden Electron. */
module.exports = async function afterPack(context) {
  const appDir = appDirectory(context);
  const resources =
    context.electronPlatformName === "darwin"
      ? path.join(appDir, "Contents", "Resources")
      : path.join(appDir, "resources");
  fs.mkdirSync(resources, { recursive: true });
  for (const name of ["THIRD_PARTY_NOTICES.txt", "THIRD_PARTY_NOTICES-npm.txt"]) {
    fs.copyFileSync(path.join(__dirname, name), path.join(resources, name));
  }

  const { flipFuses, FuseVersion, FuseV1Options } = await import("@electron/fuses");
  await flipFuses(executablePath(context), {
    version: FuseVersion.V1,
    resetAdHocDarwinSignature: context.electronPlatformName === "darwin" && process.arch === "arm64",
    [FuseV1Options.RunAsNode]: false,
    [FuseV1Options.EnableNodeOptionsEnvironmentVariable]: false,
    [FuseV1Options.EnableNodeCliInspectArguments]: false,
    [FuseV1Options.EnableEmbeddedAsarIntegrityValidation]: true,
    [FuseV1Options.OnlyLoadAppFromAsar]: true,
    [FuseV1Options.GrantFileProtocolExtraPrivileges]: false,
  });
};

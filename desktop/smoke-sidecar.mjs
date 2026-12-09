// Start a freshly built sidecar once before it is packaged. A bundle that builds
// but cannot serve /api/health fails here instead of on the user's first launch.
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import net from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";

const [sidecar, webDist] = process.argv.slice(2);
if (!sidecar || !webDist) {
  console.error("usage: node desktop/smoke-sidecar.mjs <sidecar> <web-dist>");
  process.exit(2);
}

const port = await new Promise((resolve, reject) => {
  const probe = net.createServer();
  probe.on("error", reject);
  probe.listen(0, "127.0.0.1", () => {
    const value = probe.address().port;
    probe.close(() => resolve(value));
  });
});

const home = mkdtempSync(path.join(tmpdir(), "protokol-sidecar-smoke-"));
const child = spawn(sidecar, [], {
  cwd: path.dirname(sidecar),
  stdio: ["ignore", "pipe", "pipe"],
  windowsHide: true,
  env: {
    ...process.env,
    HOST: "127.0.0.1",
    PORT: String(port),
    PROTOKOL_ENV_FILE: path.join(home, "settings.env"),
    MODELS_DIR: path.join(home, "models"),
    WEB_DIST_DIR: webDist,
    PROTOKOL_LICENSING: "0",
    PROTOKOL_API_TOKEN: "smoke-token",
    PYTHONUNBUFFERED: "1",
    PYTHONIOENCODING: "utf-8",
    ORT_DISABLE_TELEMETRY: "1",
  },
});

let stderr = "";
child.stderr.on("data", (chunk) => {
  stderr = (stderr + chunk.toString()).slice(-4000);
});

try {
  const deadline = Date.now() + 60_000;
  let healthy = false;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`sidecar exited with code ${child.exitCode}`);
    try {
      const response = await fetch(`http://127.0.0.1:${port}/api/health`, { signal: AbortSignal.timeout(2000) });
      if (response.ok) {
        healthy = true;
        break;
      }
    } catch {
      // not listening yet
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  if (!healthy) throw new Error(`sidecar did not become healthy\n${stderr}`);
  console.log("sidecar smoke: ok");
} finally {
  if (child.exitCode === null) child.kill();
  rmSync(home, { recursive: true, force: true });
}

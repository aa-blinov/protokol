import "./app.css";
import App from "./App.svelte";
import { bootLocale } from "./lib/i18n";

// The language is read before the window paints: the sidecar answers from memory, and the
// alternative is one frame of Russian on an English machine.
void bootLocale().finally(() => {
  new App({ target: document.getElementById("root")! });
});

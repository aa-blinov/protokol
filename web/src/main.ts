import "./app.css";
import { mount } from "svelte";
import App from "./App.svelte";
import { bootLocale } from "./lib/i18n";

// The language is read before the window paints: the sidecar answers from memory, and the
// alternative is one frame of the fallback language before the selected one appears.
void bootLocale().finally(() => {
  mount(App, { target: document.getElementById("root")! });
});

import preset from "@monos/ui/tailwind-preset";

/** @type {import('tailwindcss').Config} */
export default {
  presets: [preset],
  content: [
    "./index.html",
    "./src/**/*.{svelte,ts,js}",
    "./node_modules/@monos/ui/src/**/*.{svelte,js}",
  ],
};

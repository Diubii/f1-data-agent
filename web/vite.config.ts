import { defineConfig } from "vite";
import solid from "vite-plugin-solid";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [solid(), tailwindcss()],
  // One .env at the repo root, shared with the Python backend. Vite exposes only VITE_* variables.
  envDir: "..",
});

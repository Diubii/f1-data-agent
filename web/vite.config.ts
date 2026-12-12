import { readFileSync } from "node:fs";
import { defineConfig } from "vite";
import solid from "vite-plugin-solid";
import tailwindcss from "@tailwindcss/vite";

/** Highest `## improvement-N` heading of the tool improvement log, 0 when there is none. */
function latestImprovement(): number {
  try {
    const log = readFileSync(new URL("../documents/tool-improvements.md", import.meta.url), "utf-8");
    const numbers = [...log.matchAll(/^## improvement-(\d+)/gm)].map((m) => Number(m[1]));
    return numbers.length ? Math.max(...numbers) : 0;
  } catch {
    return 0;
  }
}

export default defineConfig({
  plugins: [solid(), tailwindcss()],
  // One .env at the repo root, shared with the Python backend. Vite exposes only VITE_* variables.
  envDir: "..",
  // Goes into the default name of exported JSON files (src/lib/exportName.ts).
  define: { __IMPROVEMENT__: JSON.stringify(latestImprovement()) },
});

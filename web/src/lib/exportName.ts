import type { ToolGroup, ToolInfo } from "../agent";
import { PRESET_QUERY_SETS, TEST_QUERIES } from "../data/queries";
import type { RunRecord } from "../store/runs";

/**
 * Default file name of an export:
 * `<querySet>_imp<N>_<tools>_<model>.json`, e.g. `standard_imp5_json-web_qwen3.5-4b.json`.
 *
 * - querySet: `standard` (queries.json), `analytic` (queriesAnalythic.json), `test` (queries.test.json),
 *   `mixed` when the runs are not all from one of them (free queries included).
 * - N: latest improvement in Documents/ToolImprovements.md, read at build time (`__IMPROVEMENT__`).
 * - tools: the data the runs could use, `pdf`, `json` and `web` joined by `-` (`pdf-json-web`).
 *   `alltools` when race data was on or all three were used, `custom` when a run switched off
 *   only part of a tool group (or every tool of one group, as for math tools).
 * - model: the agent model id, several joined by `+`.
 *
 * DataElaboration/Plots.py and PlotsImprovements.py parse this name: keep them in step.
 */

const QUERY_SET_NAMES: Record<string, string> = {
  "queries.json": "standard",
  "queriesAnalythic.json": "analytic",
};

const QUERY_SETS: { name: string; ids: Set<string> }[] = [
  ...PRESET_QUERY_SETS.filter((s) => s.id in QUERY_SET_NAMES).map((s) => ({
    name: QUERY_SET_NAMES[s.id],
    ids: new Set(s.queries.map((q) => q.id)),
  })),
  { name: "test", ids: new Set(TEST_QUERIES.map((q) => q.id)) },
];

export function querySetName(runs: readonly RunRecord[]): string {
  if (runs.length === 0 || runs.some((r) => r.queryId === null)) return "mixed";
  const match = QUERY_SETS.find((set) => runs.every((r) => set.ids.has(r.queryId as string)));
  return match?.name ?? "mixed";
}

const DATA_TOKENS = ["pdf", "json", "web"] as const;

export function toolsName(runs: readonly RunRecord[], catalogue: readonly ToolInfo[]): string {
  const used = new Set<string>();
  let race = false;
  for (const run of runs) {
    const disabled = new Set(run.disabledTools ?? []);
    const groups: ToolGroup[] = [run.dataSource ?? "pdf", "math"];
    if (run.webSearch) groups.push("web");
    if (run.raceData) groups.push("openf1");
    // Without the catalogue the switched-off tools cannot be placed in a group.
    if (disabled.size > 0 && catalogue.length === 0) return "custom";
    for (const group of groups) {
      const members = catalogue.filter((t) => t.group === group).map((t) => t.name);
      const off = members.filter((n) => disabled.has(n)).length;
      const fullyOff = members.length > 0 && off === members.length;
      if (off > 0 && !fullyOff) return "custom";
      if (fullyOff) {
        // Switching off a whole data group just narrows the run; math has no name of its own.
        if (group === "math") return "custom";
        continue;
      }
      if (group === "openf1") race = true;
      else if (group !== "math") used.add(group);
    }
  }
  if (race || DATA_TOKENS.every((t) => used.has(t))) return "alltools";
  const tokens = DATA_TOKENS.filter((t) => used.has(t));
  return tokens.length > 0 ? tokens.join("-") : "custom";
}

export function modelName(runs: readonly RunRecord[]): string {
  const ids = [...new Set(runs.map((r) => r.modelId))].sort();
  if (ids.length === 0) return "none";
  return ids.map((id) => id.replace(/[^A-Za-z0-9.-]+/g, "-")).join("+");
}

export function exportFileName(runs: readonly RunRecord[], catalogue: readonly ToolInfo[]): string {
  return `${querySetName(runs)}_imp${__IMPROVEMENT__}_${toolsName(runs, catalogue)}_${modelName(runs)}.json`;
}

import type { ToolGroup, ToolInfo } from "../agent/types";
import type { RunRecord } from "../store/runs";

/** Pure parts of the export file name (`exportName.ts`), also used by `scripts/batch.ts` outside Vite. */

/** `standard`, `analytic` or `test` when every run comes from that set, `mixed` otherwise. */
export function querySetNameFrom(runs: readonly RunRecord[], sets: readonly { name: string; ids: ReadonlySet<string> }[]): string {
  if (runs.length === 0 || runs.some((r) => r.queryId === null)) return "mixed";
  const match = sets.find((set) => runs.every((r) => set.ids.has(r.queryId as string)));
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


import type { ToolInfo } from "../agent";
import { modelName, querySetNameFrom, toolsName } from "./exportNameParts";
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

export { modelName, toolsName };

export function querySetName(runs: readonly RunRecord[]): string {
  return querySetNameFrom(runs, QUERY_SETS);
}

export function exportFileName(runs: readonly RunRecord[], catalogue: readonly ToolInfo[]): string {
  return `${querySetName(runs)}_imp${__IMPROVEMENT__}_${toolsName(runs, catalogue)}_${modelName(runs)}.json`;
}

import type { ToolInfo } from "../agent";
import { toolsFor } from "../agent/tools";
import type { PresetQuery } from "../data/queries";
import type { RunSettings } from "./runner";
import { runs, type RunRecord } from "../store/runs";

/**
 * Enable the tool under test and the settings it needs. The web search test also reads the PDF it finds.
 * A math test runs on the JSON data source with its tools on, since the math tools need figures to work on.
 * The mul test also has div, since its percentage takes a division first.
 * Null when the backend catalogue does not contain a required tool.
 */
export function settingsForTool(tool: string | undefined, tools: readonly ToolInfo[]): RunSettings | null {
  const info = tools.find((t) => t.name === tool);
  if (!info || (info.name === "web_search" && !tools.some((t) => t.name === "read_web_page"))) return null;
  const dataSource = info.group === "json" || info.group === "math" ? "json" : "pdf";
  const webSearch = info.group === "web";
  const raceData = info.group === "openf1";
  const allowed = new Set([info.name]);
  if (info.name === "web_search") allowed.add("read_web_page");
  if (info.name === "mul") allowed.add("div");
  if (info.group === "math") for (const t of tools) if (t.group === "json") allowed.add(t.name);
  return {
    dataSource,
    webSearch,
    raceData,
    disabledTools: toolsFor(tools, dataSource, webSearch, raceData).filter((t) => !allowed.has(t.name)).map((t) => t.name),
  };
}

export type ToolTestStatus = "running" | "pass" | "partial" | "fail" | "error";

export interface ToolTestResult {
  status: ToolTestStatus;
  /** The agent called the tool under test. */
  called: boolean;
  /** The answer contains the verified value (executionAccuracy), null when not scored. */
  correct: boolean | null;
  run: RunRecord;
}

/**
 * Outcome of the latest run of a test query: pass when the agent called the tool under test and the answer
 * holds the verified value; partial when only one of the two holds; fail when neither does.
 */
export function toolTestResult(query: PresetQuery): ToolTestResult | null {
  const run = runs.findLast((r) => r.queryId === query.id);
  if (!run) return null;
  const called = (run.toolCalls ?? []).some((c) => c.name === query.tool);
  const accuracy = run.metrics.executionAccuracy;
  const correct = accuracy == null ? null : accuracy === 1;
  let status: ToolTestStatus;
  if (run.status === "running") status = "running";
  else if (run.status === "error") status = "error";
  else if (called && correct !== false) status = "pass";
  else if (called || correct) status = "partial";
  else status = "fail";
  return { status, called, correct, run };
}

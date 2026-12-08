import type { ToolInfo } from "../agent";
import type { PresetQuery } from "../data/queries";
import type { RunSettings } from "./runner";
import { runs, type RunRecord } from "../store/runs";

/**
 * Settings that give the agent the tool a test query exercises: the JSON data source for the JSON and math tools,
 * web search for the web tools, race data for the OpenF1 tools. Every tool is on, except the PDF tools in a
 * web test: the same document is on disk, and a model would read it there instead of on the web.
 * Null when the tool is unknown (mock agent, or a tool the backend no longer has): the run then uses the panel's settings.
 */
export function settingsForTool(tool: string | undefined, tools: readonly ToolInfo[]): RunSettings | null {
  const info = tools.find((t) => t.name === tool);
  if (!info) return null;
  return {
    dataSource: info.group === "json" || info.group === "math" ? "json" : "pdf",
    webSearch: info.group === "web",
    raceData: info.group === "openf1",
    disabledTools: info.group === "web" ? tools.filter((t) => t.group === "pdf").map((t) => t.name) : [],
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

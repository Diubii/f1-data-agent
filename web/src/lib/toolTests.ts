import type { PresetQuery } from "../data/queries";
export { settingsForTool } from "./toolSettings";
import { runs, type RunRecord } from "../store/runs";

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

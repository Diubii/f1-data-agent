import { createRoot, createEffect } from "solid-js";
import { createStore, produce } from "solid-js/store";
import type { AgentStep, DataSource, EvaluationResponse, LegacyApproach, LoopStats, SourceRef, ToolCall } from "../agent";
import { METRICS, type MetricValues } from "../metrics/definitions";

/** One agent run: the unit that is saved and exported (STEP 0). */
export interface RunRecord {
  id: string;
  /** Runs launched together with "Run all" share the batchId. */
  batchId: string | null;
  /** Preset query id, null for free-form queries. */
  queryId: string | null;
  query: string;
  modelId: string;
  modelLabel: string;
  /** Only on runs saved before the in-loop validator was removed. */
  approach?: LegacyApproach;
  /** Web search was allowed for this run. Missing on runs saved before the toggle existed: read it as false. */
  webSearch?: boolean;
  /** Race data (OpenF1) tools were allowed. Missing on runs saved before the toggle existed: read it as false. */
  raceData?: boolean;
  /** Data the agent read. Missing on runs saved before the toggle existed: read it as "pdf". */
  dataSource?: DataSource;
  /** Tools switched off for this run. Missing on older runs: read it as none. */
  disabledTools?: string[];
  startedAt: string;
  finishedAt: string | null;
  status: "running" | "ok" | "error";
  reasoning: AgentStep[];
  answer: string | null;
  sources: SourceRef[];
  /** Tool calls and their outputs. Missing on older runs and for the mock. */
  toolCalls?: ToolCall[];
  metrics: MetricValues;
  error: string | null;
  /** How the agent loop went (missing on older runs and when the client cannot tell). */
  loop?: LoopStats;
  /** Tool observations the answer can draw on, kept so the run can be evaluated again later. */
  contexts?: string[];
  /** Post-hoc evaluation (RAGAS + LLM judge). Missing until one is started. */
  evaluation?: EvaluationRecord;
  raw?: unknown;
}

/** One evaluation of a written answer. Its scores are also merged into `RunRecord.metrics`. */
export interface EvaluationRecord {
  status: "running" | "ok" | "error";
  judgeModelId: string;
  judgeModelLabel: string;
  startedAt: string;
  finishedAt: string | null;
  /** Backend result: scores, judge rubric, why some scores are missing. */
  result: EvaluationResponse | null;
  error: string | null;
}

const STORAGE_KEY = "f1-agent.runs.v1";
export const EXPORT_SCHEMA = "f1-agent-runs/v1";

function load(): RunRecord[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]");
    // Runs left "running" (page closed mid-run) have no result: drop them. An evaluation left
    // running never finished either: forget it, the run can be evaluated again.
    return Array.isArray(parsed)
      ? (parsed as RunRecord[])
          .filter((r) => r.status !== "running")
          .map((r) => (r.evaluation?.status === "running" ? { ...r, evaluation: undefined } : r))
      : [];
  } catch {
    return [];
  }
}

const store = createRoot(() => {
  const [runs, setRuns] = createStore<RunRecord[]>(load());
  createEffect(() => {
    const finished = runs.filter((r) => r.status !== "running");
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(finished));
    } catch {
      // Quota full: the JSON export is still available.
    }
  });
  return { runs, setRuns };
});

export const runs = store.runs;

export function addRun(run: RunRecord) {
  store.setRuns(produce((list) => void list.push(run)));
}

export function updateRun(id: string, patch: Partial<RunRecord>) {
  store.setRuns((r) => r.id === id, patch);
}

export function updateEvaluation(id: string, evaluation: EvaluationRecord, metrics?: MetricValues) {
  store.setRuns((r) => r.id === id, produce((r) => {
    r.evaluation = evaluation;
    if (metrics) Object.assign(r.metrics, metrics);
  }));
}

export function clearRuns() {
  store.setRuns([]);
}

export function lastFinishedRun(): RunRecord | null {
  for (let i = runs.length - 1; i >= 0; i--) if (runs[i].status === "ok") return runs[i];
  return null;
}

export function buildExport() {
  return {
    schema: EXPORT_SCHEMA,
    exportedAt: new Date().toISOString(),
    metricDefinitions: METRICS.map(({ id, group, label, unit, better, origin, description }) => ({
      id,
      group,
      label,
      unit,
      better,
      origin,
      description,
    })),
    runs: runs.filter((r) => r.status !== "running"),
  };
}

export function downloadExport() {
  const blob = new Blob([JSON.stringify(buildExport(), null, 2)], { type: "application/json" });
  const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `f1-agent-runs-${stamp}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

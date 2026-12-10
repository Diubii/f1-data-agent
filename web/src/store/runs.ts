import { createRoot, createEffect } from "solid-js";
import { createStore, produce } from "solid-js/store";
import type { AgentStep, DataSource, EvaluationResponse, EvaluationSuite, LegacyApproach, LoopStats, SourceRef, ToolCall, ToolInfo } from "../agent";
import { metricMeans } from "../metrics/aggregate";
import { METRICS, type MetricValues } from "../metrics/definitions";
import { isSupervisedScore } from "../metrics/supervisedScore";
import { exportFileName } from "../lib/exportName";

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
  /** Post-hoc evaluation (LLM judge, plus RAGAS with the full suite). Missing until one is started. */
  evaluation?: EvaluationRecord;
  raw?: unknown;
}

/** One evaluation of a written answer. Its scores are also merged into `RunRecord.metrics`. */
export interface EvaluationRecord {
  status: "running" | "ok" | "error";
  judgeModelId: string;
  judgeModelLabel: string;
  /** What ran: the LLM judge alone, or RAGAS and the LLM judge. Missing means "full". */
  suite?: EvaluationSuite;
  startedAt: string;
  finishedAt: string | null;
  /** Backend result: scores, judge rubric, why some scores are missing. */
  result: EvaluationResponse | null;
  error: string | null;
}

const STORAGE_KEY = "f1-agent.runs.v1";
export const EXPORT_SCHEMA = "f1-agent-runs/v1";

/**
 * Runs left "running" (page closed mid-run) have no result: drop them. An evaluation left
 * running never finished either: forget it, the run can be evaluated again.
 */
function settled(list: RunRecord[]): RunRecord[] {
  return list
    .filter((r) => r.status !== "running")
    .map((r) => (r.evaluation?.status === "running" ? { ...r, evaluation: undefined } : r));
}

function load(): RunRecord[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]");
    return Array.isArray(parsed) ? settled(parsed as RunRecord[]) : [];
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

export function updateSupervisedScore(id: string, score: number | null) {
  if (score !== null && !isSupervisedScore(score)) return;
  store.setRuns((r) => r.id === id && r.status === "ok", "metrics", "supervisedScore", score);
}

export function clearRuns() {
  store.setRuns([]);
}

/** Replaces the whole history, e.g. with the runs of an imported export. */
export function replaceRuns(list: RunRecord[]) {
  store.setRuns(list);
}

export function lastFinishedRun(): RunRecord | null {
  for (let i = runs.length - 1; i >= 0; i--) if (runs[i].status === "ok") return runs[i];
  return null;
}

export function buildExport() {
  const finished = runs.filter((r) => r.status !== "running");
  const trimFractionPerTail = 0.05;
  const { trimmedMeans, untrimmedMeans } = metricMeans(finished, trimFractionPerTail);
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
    metricSummary: {
      method: "trimmedMean",
      trimFractionPerTail,
      means: trimmedMeans,
      untrimmedMeans,
    },
    runs: finished,
  };
}

/** Downloads the history; `tools` is the backend catalogue, used to name the file (`exportFileName`). */
export function downloadExport(tools: readonly ToolInfo[] = []) {
  const data = buildExport();
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = exportFileName(data.runs, tools);
  a.click();
  URL.revokeObjectURL(url);
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/**
 * Reads a file written by `downloadExport` and returns its runs, ready for `replaceRuns`.
 * Throws an Error with a readable message when the file is not such an export.
 */
export function parseExport(text: string): RunRecord[] {
  let data: unknown;
  try {
    data = JSON.parse(text);
  } catch {
    throw new Error("The file is not valid JSON.");
  }
  if (!isObject(data) || typeof data.schema !== "string") {
    throw new Error("The file is not an export of this dashboard: it has no schema.");
  }
  if (data.schema !== EXPORT_SCHEMA) {
    throw new Error(`Unsupported export schema “${data.schema}”: this dashboard reads “${EXPORT_SCHEMA}”.`);
  }
  if (!Array.isArray(data.runs)) throw new Error("The export has no list of runs.");

  const ids = new Set<string>();
  data.runs.forEach((r: unknown, i: number) => {
    const where = `Run ${i + 1}`;
    if (!isObject(r)) throw new Error(`${where} is not an object.`);
    for (const key of ["id", "query", "modelId", "modelLabel", "startedAt"] as const) {
      if (typeof r[key] !== "string") throw new Error(`${where} has no “${key}”.`);
    }
    if (r.status !== "ok" && r.status !== "error" && r.status !== "running") {
      throw new Error(`${where} has an unknown status.`);
    }
    if (!Array.isArray(r.reasoning) || !Array.isArray(r.sources) || !isObject(r.metrics)) {
      throw new Error(`${where} lacks its reasoning, sources or metrics.`);
    }
    if (r.metrics.supervisedScore != null && !isSupervisedScore(r.metrics.supervisedScore)) {
      throw new Error(`${where} has an invalid supervised score. Use a whole number from 0 to 10 or null.`);
    }
    if (ids.has(r.id as string)) throw new Error(`${where} repeats the id “${r.id as string}”.`);
    ids.add(r.id as string);
  });
  return settled(data.runs as RunRecord[]);
}

/**
 * What the dashboard's runner does for one query, without the browser: run the agent, compute the metrics,
 * evaluate the answer. Shared by scripts/batch.ts and scripts/campaign.ts.
 */
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { createHttpAgentClient } from "../../src/agent/httpClient";
import type { DataSource, EvaluationSuite, ModelInfo } from "../../src/agent/types";
import type { ExpectedAnswer, PresetQuery } from "../../src/data/queries";
import { METRICS, type MetricValues } from "../../src/metrics/definitions";
import { computeMetrics, evaluationMetrics } from "../../src/metrics/evaluate";
import type { EvaluationRecord, RunRecord } from "../../src/store/runs";

// Bun's fetch drops a connection after 5 minutes with no data. POST /evaluate sends nothing until the scores are
// ready, and RAGAS on a local judge takes longer than that: switch the idle timeout off for the scripts (the browser
// has no such limit). Aborts still work through the request's signal.
const bunFetch = globalThis.fetch;
globalThis.fetch = Object.assign(
  (input: Parameters<typeof fetch>[0], init?: RequestInit) => bunFetch(input, { ...init, timeout: false } as RequestInit),
  bunFetch,
);

export type AgentClient = ReturnType<typeof createHttpAgentClient>;
export { createHttpAgentClient };

export const ROOT = resolve(dirname(new URL(import.meta.url).pathname), "../../..");
export const DATA = join(ROOT, "web/src/data");

export interface RunSettings {
  dataSource: DataSource;
  webSearch: boolean;
  raceData: boolean;
  disabledTools: string[];
}

export const errorText = (error: unknown) => (error instanceof Error ? error.message : String(error));

export const list = (text: string | undefined) => (text ? text.split(",").map((s) => s.trim()).filter(Boolean) : []);

/** VITE_AGENT_URL from the root .env, like the dashboard. */
export function envUrl(): string | null {
  try {
    const line = readFileSync(join(ROOT, ".env"), "utf-8")
      .split("\n")
      .find((l) => l.trim().startsWith("VITE_AGENT_URL="));
    const value = line?.split("=").slice(1).join("=").trim().replace(/^["']|["']$/g, "");
    return value || null;
  } catch {
    return null;
  }
}

/** Highest `## improvement-N` of the tool improvement log, as in vite.config.ts. */
export function latestImprovement(): number {
  try {
    const log = readFileSync(join(ROOT, "documents/tool-improvements.md"), "utf-8");
    const numbers = [...log.matchAll(/^## improvement-(\d+)/gm)].map((m) => Number(m[1]));
    return numbers.length ? Math.max(...numbers) : 0;
  } catch {
    return 0;
  }
}

/** A query file of web/src/data, read once (the campaign reads them all before its first checkout). */
export function loadSet(file: string): PresetQuery[] {
  const data = JSON.parse(readFileSync(join(DATA, file), "utf-8")) as { version?: number; queries?: PresetQuery[] };
  if (data.version !== 1 || !Array.isArray(data.queries)) throw new Error(`${file}: expected { version: 1, queries: [...] }`);
  return data.queries.map((q) => ({ ...q, expected: q.expected ?? null }));
}

/** Query set names of the export file name, as in src/lib/exportName.ts. */
export const SET_FILES = { standard: "queries.json", analytic: "queries.analytic.json", test: "queries.test.json" } as const;

export function namedSets(sets: Record<string, PresetQuery[]>) {
  return Object.entries(SET_FILES).map(([name, file]) => ({ name, ids: new Set((sets[file] ?? []).map((q) => q.id)) }));
}

const CLEARED_JUDGED: MetricValues = Object.fromEntries(METRICS.filter((m) => m.origin === "judged").map((m) => [m.id, null]));

/** Runs one query; the record has status ok or error, never throws. */
export async function runQuery(
  client: AgentClient,
  q: PresetQuery,
  model: ModelInfo,
  settings: RunSettings,
  batchId: string,
  signal: AbortSignal,
): Promise<RunRecord> {
  const record: RunRecord = {
    id: crypto.randomUUID(),
    batchId,
    queryId: q.id,
    query: q.text,
    modelId: model.id,
    modelLabel: model.label,
    ...settings,
    startedAt: new Date().toISOString(),
    finishedAt: null,
    status: "running",
    reasoning: [],
    answer: null,
    sources: [],
    metrics: {},
    error: null,
  };
  const started = performance.now();
  try {
    const response = await client.run({ query: q.text, modelId: model.id, ...settings, signal });
    const latencyMs = performance.now() - started;
    Object.assign(record, {
      status: "ok",
      reasoning: response.reasoning,
      answer: response.answer,
      sources: response.sources,
      toolCalls: response.toolCalls,
      metrics: computeMetrics(response, latencyMs, q.expected),
      loop: response.loop,
      contexts: response.contexts,
      raw: response.raw,
    });
  } catch (error) {
    record.status = "error";
    record.error = signal.aborted ? "Run aborted." : errorText(error);
  }
  record.finishedAt = new Date().toISOString();
  return record;
}

/** Post-hoc evaluation of a written answer, as `evaluateRun` in src/lib/runner.ts. Updates the record in place. */
export async function evaluateRecord(
  client: AgentClient,
  record: RunRecord,
  expected: ExpectedAnswer | null,
  judge: ModelInfo,
  suite: EvaluationSuite,
  signal: AbortSignal,
): Promise<void> {
  if (record.status !== "ok" || !record.answer) return;
  const base: EvaluationRecord = {
    status: "running",
    judgeModelId: judge.id,
    judgeModelLabel: judge.label,
    suite,
    startedAt: new Date().toISOString(),
    finishedAt: null,
    result: null,
    error: null,
  };
  record.metrics = { ...record.metrics, ...CLEARED_JUDGED };
  try {
    const result = await client.evaluate({
      question: record.query,
      answer: record.answer,
      contexts: record.contexts ?? [],
      reference: expected?.answer == null ? null : String(expected.answer),
      judgeModelId: judge.id,
      suite,
      signal,
    });
    record.evaluation = { ...base, status: "ok", finishedAt: new Date().toISOString(), result };
    record.metrics = { ...record.metrics, ...evaluationMetrics(result) };
  } catch (error) {
    record.evaluation = {
      ...base,
      status: "error",
      finishedAt: new Date().toISOString(),
      error: signal.aborted ? "Evaluation aborted." : errorText(error),
    };
  }
}

/** Tool test outcome, as `toolTestResult` in src/lib/toolTests.ts. */
export function toolTestOutcome(record: RunRecord, tool: string | undefined): string {
  if (record.status === "error") return "error";
  const called = (record.toolCalls ?? []).some((c) => c.name === tool);
  const accuracy = record.metrics.executionAccuracy;
  const correct = accuracy == null ? null : accuracy === 1;
  if (called && correct !== false) return "pass";
  if (called || correct) return "partial";
  return "fail";
}

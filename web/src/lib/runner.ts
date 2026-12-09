import { createSignal } from "solid-js";
import { useMutation } from "@tanstack/solid-query";
import { agentClient, type DataSource, type ModelInfo } from "../agent";
import { presetById } from "../data/queries";
import { evaluationSuite, querySetId } from "./settings";
import { METRICS, type MetricValues } from "../metrics/definitions";
import { computeMetrics, evaluationMetrics } from "../metrics/evaluate";
import { applyEvaluationEvent, applyEvent, clearLive, clearLiveEvaluation } from "../store/live";
import { addRun, runs, updateEvaluation, updateRun, type EvaluationRecord, type RunRecord } from "../store/runs";

export interface RunInput {
  query: string;
  queryId: string | null;
  model: ModelInfo;
  webSearch: boolean;
  raceData: boolean;
  dataSource: DataSource;
  disabledTools: string[];
  /** Judge for the post-hoc evaluation; null skips it. */
  judge: ModelInfo | null;
  batchId?: string | null;
}

export type RunSettings = Pick<RunInput, "webSearch" | "raceData" | "dataSource" | "disabledTools">;

/** Which list a batch runs: the preset queries or the tool tests. */
export type BatchKind = "preset" | "test";

export interface BatchProgress {
  kind: BatchKind;
  done: number;
  total: number;
}

export interface BatchItem {
  query: string;
  queryId: string;
  settings?: Partial<RunSettings>;
}

/** Every judged metric set to null: a new evaluation must not inherit the scores of an earlier one. */
const CLEARED_JUDGED: MetricValues = Object.fromEntries(
  METRICS.filter((m) => m.origin === "judged").map((m) => [m.id, null]),
);

/** Tool observations of a run. Runs saved before `contexts` existed keep them in the raw messages. */
function contextsOf(run: RunRecord): string[] {
  if (run.contexts) return run.contexts;
  const messages = (run.raw as { messages?: { type?: string; data?: { name?: string; content?: unknown } }[] } | undefined)
    ?.messages;
  if (!Array.isArray(messages)) return [];
  return messages
    .filter((m) => m.type === "tool" && typeof m.data?.content === "string" && m.data.content)
    .map((m) => `[${m.data!.name ?? "tool"}] ${m.data!.content as string}`);
}

const errorText = (error: unknown, aborted: string) =>
  error instanceof DOMException && error.name === "AbortError"
    ? aborted
    : error instanceof Error
      ? error.message
      : String(error);

const newId = () => crypto.randomUUID();

/**
 * Runs queries through a TanStack Query mutation: creates the "running" row,
 * calls the agent, measures end-to-end latency, computes metrics and saves.
 */
export function useRunner() {
  const [batch, setBatch] = createSignal<BatchProgress | null>(null);
  const [evaluating, setEvaluating] = createSignal(0);
  let controller: AbortController | null = null;

  const mutation = useMutation(() => ({
    mutationKey: ["agent-run"],
    mutationFn: async (input: RunInput & { runId: string; signal: AbortSignal }) => {
      const started = performance.now();
      const response = await agentClient.run({
        query: input.query,
        modelId: input.model.id,
        webSearch: input.webSearch,
        raceData: input.raceData,
        dataSource: input.dataSource,
        disabledTools: input.disabledTools,
        signal: input.signal,
        onEvent: (event) => applyEvent(input.runId, event),
      });
      return { response, latencyMs: performance.now() - started };
    },
    onMutate: (input) => {
      addRun({
        id: input.runId,
        batchId: input.batchId ?? null,
        queryId: input.queryId,
        query: input.query,
        modelId: input.model.id,
        modelLabel: input.model.label,
        webSearch: input.webSearch,
        raceData: input.raceData,
        dataSource: input.dataSource,
        disabledTools: input.disabledTools,
        startedAt: new Date().toISOString(),
        finishedAt: null,
        status: "running",
        reasoning: [],
        answer: null,
        sources: [],
        metrics: {},
        error: null,
      });
    },
    onSuccess: ({ response, latencyMs }, input) => {
      updateRun(input.runId, {
        status: "ok",
        finishedAt: new Date().toISOString(),
        reasoning: response.reasoning,
        answer: response.answer,
        sources: response.sources,
        toolCalls: response.toolCalls,
        metrics: computeMetrics(response, latencyMs, presetById(input.queryId, querySetId())?.expected ?? null),
        loop: response.loop,
        contexts: response.contexts,
        raw: response.raw,
      });
      clearLive(input.runId);
    },
    onError: (error, input) => {
      updateRun(input.runId, {
        status: "error",
        finishedAt: new Date().toISOString(),
        error: errorText(error, "Run aborted."),
      });
      clearLive(input.runId);
    },
  }));

  /**
   * Post-hoc evaluation on an answer that is already written: the LLM judge, plus RAGAS with the full suite
   * (the suite picked in the configuration panel when the evaluation starts).
   * Runs after the agent call, so it never counts in the run's latency or tokens.
   */
  async function evaluateRun(runId: string, judge: ModelInfo, signal: AbortSignal) {
    const run = runs.find((r) => r.id === runId);
    if (!run || run.status !== "ok" || !run.answer) return;
    const expected = presetById(run.queryId, querySetId())?.expected?.answer;
    const base: EvaluationRecord = {
      status: "running",
      judgeModelId: judge.id,
      judgeModelLabel: judge.label,
      suite: evaluationSuite(),
      startedAt: new Date().toISOString(),
      finishedAt: null,
      result: null,
      error: null,
    };
    updateEvaluation(runId, base, CLEARED_JUDGED);
    setEvaluating((n) => n + 1);
    try {
      const result = await agentClient.evaluate({
        question: run.query,
        answer: run.answer,
        contexts: contextsOf(run),
        reference: expected == null ? null : String(expected),
        judgeModelId: judge.id,
        suite: base.suite,
        signal,
        onEvent: (event) => applyEvaluationEvent(runId, event),
      });
      updateEvaluation(runId, { ...base, status: "ok", finishedAt: new Date().toISOString(), result }, evaluationMetrics(result));
    } catch (error) {
      updateEvaluation(runId, {
        ...base,
        status: "error",
        finishedAt: new Date().toISOString(),
        error: errorText(error, "Evaluation aborted."),
      });
    } finally {
      clearLiveEvaluation(runId);
      setEvaluating((n) => n - 1);
    }
  }

  async function runAndEvaluate(input: RunInput & { runId: string; signal: AbortSignal }) {
    await mutation.mutateAsync(input);
    if (input.judge && !input.signal.aborted) await evaluateRun(input.runId, input.judge, input.signal);
  }

  async function runOne(input: RunInput) {
    controller = new AbortController();
    try {
      await runAndEvaluate({ ...input, runId: newId(), signal: controller.signal });
    } catch {
      // The error is already recorded on the run row.
    } finally {
      controller = null;
    }
  }

  /** Evaluates (again) a run already in the record, e.g. one saved with evaluation off. */
  async function evaluateOne(runId: string, judge: ModelInfo) {
    controller = new AbortController();
    try {
      await evaluateRun(runId, judge, controller.signal);
    } finally {
      controller = null;
    }
  }

  /**
   * STEP 0: every query in sequence, same model and settings, same batchId. Each answer is judged before the next run.
   * An item may override the run settings (the tool tests turn on what each tool needs).
   */
  async function runBatch(
    items: BatchItem[],
    model: ModelInfo,
    webSearch: boolean,
    raceData: boolean,
    dataSource: DataSource,
    disabledTools: string[],
    judge: ModelInfo | null,
    kind: BatchKind = "preset",
  ) {
    const batchId = newId();
    controller = new AbortController();
    const signal = controller.signal;
    setBatch({ kind, done: 0, total: items.length });
    try {
      for (const [i, item] of items.entries()) {
        if (signal.aborted) break;
        try {
          const { settings, ...query } = item;
          await runAndEvaluate({
            ...query,
            model,
            webSearch,
            raceData,
            dataSource,
            disabledTools,
            ...settings,
            judge,
            batchId,
            runId: newId(),
            signal,
          });
        } catch {
          // A failed query does not stop the batch.
        }
        setBatch({ kind, done: i + 1, total: items.length });
      }
    } finally {
      setBatch(null);
      controller = null;
    }
  }

  return {
    runOne,
    runBatch,
    evaluateOne,
    cancel: () => controller?.abort(),
    busy: () => mutation.isPending || batch() !== null || evaluating() > 0,
    batch,
  };
}

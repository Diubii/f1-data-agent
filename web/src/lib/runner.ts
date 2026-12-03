import { createSignal } from "solid-js";
import { useMutation } from "@tanstack/solid-query";
import { agentClient, type Approach, type DataSource, type ModelInfo } from "../agent";
import { presetById } from "../data/queries";
import { computeMetrics } from "../metrics/evaluate";
import { addRun, updateRun } from "../store/runs";

export interface RunInput {
  query: string;
  queryId: string | null;
  model: ModelInfo;
  approach: Approach;
  webSearch: boolean;
  dataSource: DataSource;
  disabledTools: string[];
  batchId?: string | null;
}

const newId = () => crypto.randomUUID();

/**
 * Runs queries through a TanStack Query mutation: creates the "running" row,
 * calls the agent, measures end-to-end latency, computes metrics and saves.
 */
export function useRunner() {
  const [batch, setBatch] = createSignal<{ done: number; total: number } | null>(null);
  let controller: AbortController | null = null;

  const mutation = useMutation(() => ({
    mutationKey: ["agent-run"],
    mutationFn: async (input: RunInput & { runId: string; signal: AbortSignal }) => {
      const started = performance.now();
      const response = await agentClient.run({
        query: input.query,
        modelId: input.model.id,
        approach: input.approach,
        webSearch: input.webSearch,
        dataSource: input.dataSource,
        disabledTools: input.disabledTools,
        signal: input.signal,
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
        approach: input.approach,
        webSearch: input.webSearch,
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
        metrics: computeMetrics(response, latencyMs, presetById(input.queryId)?.expected ?? null),
        raw: response.raw,
      });
    },
    onError: (error, input) => {
      const aborted = error instanceof DOMException && error.name === "AbortError";
      updateRun(input.runId, {
        status: "error",
        finishedAt: new Date().toISOString(),
        error: aborted ? "Run aborted." : error instanceof Error ? error.message : String(error),
      });
    },
  }));

  async function runOne(input: RunInput) {
    controller = new AbortController();
    try {
      await mutation.mutateAsync({ ...input, runId: newId(), signal: controller.signal });
    } catch {
      // The error is already recorded on the run row.
    } finally {
      controller = null;
    }
  }

  /** STEP 0: every query in sequence, same model and approach, same batchId. */
  async function runBatch(
    items: { query: string; queryId: string }[],
    model: ModelInfo,
    approach: Approach,
    webSearch: boolean,
    dataSource: DataSource,
    disabledTools: string[],
  ) {
    const batchId = newId();
    controller = new AbortController();
    const signal = controller.signal;
    setBatch({ done: 0, total: items.length });
    try {
      for (const [i, item] of items.entries()) {
        if (signal.aborted) break;
        try {
          await mutation.mutateAsync({ ...item, model, approach, webSearch, dataSource, disabledTools, batchId, runId: newId(), signal });
        } catch {
          // A failed query does not stop the batch.
        }
        setBatch({ done: i + 1, total: items.length });
      }
    } finally {
      setBatch(null);
      controller = null;
    }
  }

  return {
    runOne,
    runBatch,
    cancel: () => controller?.abort(),
    busy: () => mutation.isPending || batch() !== null,
    batch,
  };
}

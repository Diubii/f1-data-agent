import type { RunRecord } from "../store/runs";
import { METRIC_IDS, type MetricId, type MetricValues } from "./definitions";

/**
 * Pure functions that turn the run history into per-metric series.
 * This is the shape meant for the future charts (one metric, one chart, one series per model).
 */

export interface MetricPoint {
  runId: string;
  queryId: string | null;
  at: string;
  value: number;
}

export interface MetricSeries {
  modelId: string;
  modelLabel: string;
  points: MetricPoint[];
  /** Completed runs for the model, including those with no value for this metric. */
  runs: number;
  mean: number | null;
}

const mean = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : null);

/** Compute both means from the same finite values across successful runs. */
export function metricMeans(runs: readonly RunRecord[], trimFractionPerTail: number) {
  const completed = runs.filter((run) => run.status === "ok");
  const trimmedMeans: MetricValues = {};
  const untrimmedMeans: MetricValues = {};
  for (const metric of METRIC_IDS) {
    const values = completed
      .map((run) => run.metrics[metric])
      .filter((value): value is number => typeof value === "number" && Number.isFinite(value))
      .sort((a, b) => a - b);
    const trimCount = Math.floor(values.length * trimFractionPerTail);
    untrimmedMeans[metric] = mean(values);
    trimmedMeans[metric] = mean(values.slice(trimCount, values.length - trimCount));
  }
  return { trimmedMeans, untrimmedMeans };
}

export function seriesByMetric(runs: readonly RunRecord[], metric: MetricId): MetricSeries[] {
  const byModel = new Map<string, MetricSeries>();
  for (const run of runs) {
    if (run.status !== "ok") continue;
    let series = byModel.get(run.modelId);
    if (!series) {
      series = { modelId: run.modelId, modelLabel: run.modelLabel, points: [], runs: 0, mean: null };
      byModel.set(run.modelId, series);
    }
    series.runs++;
    const value = run.metrics[metric];
    if (value != null) series.points.push({ runId: run.id, queryId: run.queryId, at: run.startedAt, value });
  }
  for (const series of byModel.values()) series.mean = mean(series.points.map((p) => p.value));
  return [...byModel.values()];
}

export function modelSummary(runs: readonly RunRecord[], metric: MetricId, modelId: string) {
  return seriesByMetric(runs, metric).find((s) => s.modelId === modelId) ?? null;
}

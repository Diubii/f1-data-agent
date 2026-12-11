import { metricMeans } from "../metrics/aggregate";
import { METRICS } from "../metrics/definitions";
import type { RunRecord } from "./runs";

export const EXPORT_SCHEMA = "f1-agent-runs/v1";

/** The Export JSON payload for a list of runs. Pure, so `scripts/batch.ts` writes the same files outside the browser. */
export function exportPayload(list: readonly RunRecord[]) {
  const finished = list.filter((r) => r.status !== "running");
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


import { For, Show, createMemo } from "solid-js";
import { METRICS, formatMetric } from "../metrics/definitions";
import { modelSummary } from "../metrics/aggregate";
import { lastFinishedRun, runs } from "../store/runs";

/**
 * Metrics of the last completed run, next to its model's mean over the whole
 * history. Reads METRICS: a new metric shows up on its own.
 */
export function MetricsStrip() {
  const last = createMemo(() => lastFinishedRun());

  return (
    <section class="shrink-0 border-b border-rule bg-paper" aria-labelledby="metrics-head">
      <div class="flex flex-wrap items-baseline gap-x-4 gap-y-1 px-8 pt-4">
        <h2 id="metrics-head" class="panel-head">
          Metrics
        </h2>
        <p class="text-sm text-muted">
          <Show when={last()} fallback="No completed runs yet.">
            {(r) => (
              <>
                Last run: {r().modelLabel}, {r().queryId ?? "free query"}. Under each value, the model’s mean
                over the history.
              </>
            )}
          </Show>
        </p>
      </div>
      <dl class="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-y-2 px-8 pb-4">
        <For each={METRICS}>
          {(m) => {
            const summary = createMemo(() => {
              const r = last();
              return r ? modelSummary(runs, m.id, r.modelId) : null;
            });
            const subline = () => {
              const s = summary();
              if (!s) return "no data";
              const n = s.points.length;
              return s.mean == null
                ? `n/a over ${s.runs} ${s.runs === 1 ? "run" : "runs"}`
                : `mean ${formatMetric(m.id, s.mean)} over ${n} ${n === 1 ? "run" : "runs"}`;
            };
            return (
              <div class="flex min-w-0 flex-col gap-1 border-l border-rule py-3 pl-4 first:border-l-0 first:pl-0" title={m.description}>
                <dt class="text-sm font-medium text-muted">{m.label}</dt>
                <dd class="flex flex-col gap-0.5">
                  <span class="text-xl font-semibold leading-tight text-ink tabular-nums">
                    {last() ? formatMetric(m.id, last()!.metrics[m.id]) : "n/a"}
                  </span>
                  <span class="text-sm text-muted tabular-nums">{subline()}</span>
                </dd>
              </div>
            );
          }}
        </For>
      </dl>
    </section>
  );
}

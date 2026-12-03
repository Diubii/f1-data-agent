import { For, Show, createMemo, createSignal } from "solid-js";
import { Tabs } from "@kobalte/core/tabs";
import { METRIC_GROUPS, formatMetric, metricsInGroup, type MetricDefinition, type MetricGroup } from "../metrics/definitions";
import { modelSummary } from "../metrics/aggregate";
import { lastFinishedRun, runs } from "../store/runs";
import { MetricInfo } from "./MetricInfo";

const TAB_KEY = "f1-agent.metrics.tab";

function savedTab(): MetricGroup {
  try {
    const v = localStorage.getItem(TAB_KEY);
    return METRIC_GROUPS.some((g) => g.id === v) ? (v as MetricGroup) : "run";
  } catch {
    return "run";
  }
}

/**
 * Metrics of the last completed run, next to its model's mean over the whole
 * history, one group per tab. Reads METRICS: a new metric shows up on its own.
 */
export function MetricsStrip() {
  const last = createMemo(() => lastFinishedRun());
  const [tab, setTab] = createSignal<MetricGroup>(savedTab());
  const changeTab = (value: string) => {
    setTab(value as MetricGroup);
    try {
      localStorage.setItem(TAB_KEY, value);
    } catch {
      // Not remembered: fine.
    }
  };

  return (
    <section class="shrink-0 border-b border-rule bg-paper" aria-labelledby="metrics-head">
      <Tabs value={tab()} onChange={changeTab}>
        <div class="flex flex-wrap items-baseline gap-x-4 gap-y-2 px-8 pt-4">
          <h2 id="metrics-head" class="panel-head">
            Metrics
          </h2>
          <Tabs.List class="flex border border-muted" aria-label="Metric group">
            <For each={METRIC_GROUPS}>
              {(g) => (
                <Tabs.Trigger
                  value={g.id}
                  class="h-8 cursor-pointer px-3 text-sm font-semibold text-ink-2 outline-offset-[-3px] transition-colors duration-(--dur-micro) hover:bg-paper-3 focus-visible:outline-2 focus-visible:outline-(--color-focus) data-selected:bg-ink data-selected:text-paper"
                >
                  {g.label}
                </Tabs.Trigger>
              )}
            </For>
          </Tabs.List>
          <p class="text-sm text-muted">
            <Show when={last()} fallback="No completed runs yet.">
              {(r) => (
                <>
                  Last run: {r().modelLabel}, {r().queryId ?? "free query"}. Under each value, the model’s mean over the
                  history.
                </>
              )}
            </Show>
          </p>
        </div>
        <For each={METRIC_GROUPS}>
          {(g) => (
            <Tabs.Content value={g.id}>
              <dl class="grid grid-cols-[repeat(auto-fit,minmax(8.5rem,1fr))] gap-y-2 px-8 pb-4">
                <For each={metricsInGroup(g.id)}>{(m) => <MetricCell metric={m} />}</For>
              </dl>
            </Tabs.Content>
          )}
        </For>
      </Tabs>
    </section>
  );
}

function MetricCell(props: { metric: MetricDefinition }) {
  const last = createMemo(() => lastFinishedRun());
  const summary = createMemo(() => {
    const r = last();
    return r ? modelSummary(runs, props.metric.id, r.modelId) : null;
  });
  const subline = () => {
    const s = summary();
    if (!s) return "no data";
    const n = s.points.length;
    return s.mean == null
      ? `n/a over ${s.runs} ${s.runs === 1 ? "run" : "runs"}`
      : `mean ${formatMetric(props.metric.id, s.mean)} over ${n} ${n === 1 ? "run" : "runs"}`;
  };
  return (
    <div
      class="flex min-w-0 flex-col gap-1 border-l border-rule py-3 pl-4 first:border-l-0 first:pl-0"
    >
      <dt class="flex items-center gap-1 text-sm font-medium text-muted">
        {props.metric.label}
        <MetricInfo metric={props.metric} />
      </dt>
      <dd class="flex flex-col gap-0.5">
        <span class="text-xl font-semibold leading-tight text-ink tabular-nums">
          {last() ? formatMetric(props.metric.id, last()!.metrics[props.metric.id]) : "n/a"}
        </span>
        <span class="text-sm text-muted tabular-nums">{subline()}</span>
      </dd>
    </div>
  );
}

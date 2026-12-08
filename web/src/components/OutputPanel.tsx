import { For, Show, createEffect, createMemo, createSignal, on } from "solid-js";
import type { ModelInfo } from "../agent";
import { isSupervisedScore, SUPERVISED_SCORES } from "../metrics/supervisedScore";
import { liveVersion } from "../store/live";
import { runs, type RunRecord } from "../store/runs";
import { ChatComposer } from "./ChatComposer";
import { MetricsStrip } from "./MetricsStrip";
import { RunEntry } from "./RunEntry";

interface Props {
  onRunAll: () => void;
  runAllDisabled: boolean;
  onRetry: (run: RunRecord) => void;
  onEvaluate: (run: RunRecord) => void;
  /** Stops the run or evaluation in progress. */
  onStop: () => void;
  judge: ModelInfo | null;
  busy: boolean;
  model: ModelInfo | null;
  onSend: (query: string) => void;
}

export function OutputPanel(props: Props) {
  const [scoreFilter, setScoreFilter] = createSignal("all");
  const visibleRuns = createMemo(() => {
    const filter = scoreFilter();
    const threshold = Number(filter.slice(4));
    return runs.flatMap((run, index) => {
      if (filter === "all" || run.status === "running" || run.evaluation?.status === "running") {
        return [{ run, index }];
      }
      if (run.status !== "ok") return [];
      const score = run.metrics.supervisedScore;
      const matches = isSupervisedScore(score)
        ? (filter.startsWith("max:") && score <= threshold) || (filter.startsWith("min:") && score >= threshold)
        : filter === "unscored";
      return matches ? [{ run, index }] : [];
    });
  });
  const visibleIndexes = createMemo(() => new Map(visibleRuns().map(({ run, index }) => [run.id, index])));
  let scroller!: HTMLDivElement;
  // true while the user stays at the bottom: if they scroll up to read, leave them there.
  let stick = true;

  // Like a chat: a new row scrolls into view, follows what the agent streams, and again when its answer arrives.
  createEffect(
    on(
      () => [runs.length, runs.at(-1)?.status, liveVersion()] as const,
      (_, prev) => {
        if (prev !== undefined && stick) queueMicrotask(() => scroller.scrollTo({ top: scroller.scrollHeight }));
      },
    ),
  );

  return (
    <section class="flex min-h-0 flex-col bg-paper" aria-labelledby="output-head">
      <MetricsStrip />
      <div class="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2 border-b border-rule px-8 py-4">
        <h2 id="output-head" class="panel-head">
          Output
        </h2>
        <div class="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted">
          <label class="flex flex-wrap items-center gap-x-2 gap-y-1">
            Filter by supervised score
            <select
              class="field w-auto px-2 py-1 text-sm"
              onChange={(event) => setScoreFilter(event.currentTarget.value)}
              value={scoreFilter()}
            >
              <option value="all">All runs</option>
              <option value="unscored">Unscored answers</option>
              <optgroup label="Find low scores">
                <For each={SUPERVISED_SCORES}>
                  {(score) => <option value={`max:${score}`}>At most {score} / 10</option>}
                </For>
              </optgroup>
              <optgroup label="Keep high scores">
                <For each={SUPERVISED_SCORES}>
                  {(score) => <option value={`min:${score}`}>At least {score} / 10</option>}
                </For>
              </optgroup>
            </select>
          </label>
          <span class="tabular-nums" role="status">
            {scoreFilter() === "all"
              ? `${runs.length} ${runs.length === 1 ? "run" : "runs"}, saved in the browser`
              : `${visibleRuns().length} of ${runs.length} runs shown`}
          </span>
        </div>
      </div>

      <div
        ref={scroller}
        class="min-h-0 flex-1 overflow-y-auto px-8"
        aria-live="polite"
        onScroll={() => (stick = scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop < 80)}
      >
        <Show
          when={runs.length > 0}
          fallback={
            <div class="flex max-w-[52ch] flex-col items-start gap-4 py-16">
              <p class="font-display text-3xl uppercase leading-none text-ink">No runs yet</p>
              <p>
                Each run’s question, reasoning, answer and metrics appear here. Pick a query on the left, ask one
                below, or run the whole set.
              </p>
              <button
                type="button"
                class="btn btn-secondary"
                disabled={props.runAllDisabled}
                onClick={() => props.onRunAll()}
              >
                Run all preset queries
              </button>
            </div>
          }
        >
          <For
            each={visibleRuns().map(({ run }) => run)}
            fallback={<p class="py-8 text-sm text-muted">No answers match this score filter.</p>}
          >
            {(run) => (
              <RunEntry
                run={run}
                index={visibleIndexes().get(run.id) ?? 0}
                onRetry={props.onRetry}
                retryDisabled={props.busy}
                onEvaluate={props.onEvaluate}
                onStop={props.onStop}
                judge={props.judge}
              />
            )}
          </For>
        </Show>
      </div>

      <ChatComposer model={props.model} busy={props.busy} onSend={props.onSend} />
    </section>
  );
}

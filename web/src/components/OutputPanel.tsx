import { For, Show, createEffect, on } from "solid-js";
import type { ModelInfo } from "../agent";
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
      <div class="flex items-baseline justify-between gap-4 border-b border-rule px-8 py-4">
        <h2 id="output-head" class="panel-head">
          Output
        </h2>
        <span class="text-sm text-muted tabular-nums">
          {runs.length === 1 ? "1 run" : `${runs.length} runs`}, saved in the browser
        </span>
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
          <For each={runs}>
            {(run, i) => (
              <RunEntry
                run={run}
                index={i()}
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

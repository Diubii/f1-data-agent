import { For, Show, createSignal, onCleanup } from "solid-js";
import { Collapsible } from "@kobalte/core/collapsible";
import type { RetryNotice } from "../agent";
import { live, type LiveRetry, type LiveTurn } from "../store/live";
import { ChevronRight, Stop } from "./icons";
import { Markdown } from "./Markdown";

/** What the agent is doing now, in a few words, from the last thing it streamed. */
function phase(turns: LiveTurn[]): string {
  const turn = turns.at(-1);
  if (!turn) return "Waiting for the model";
  if (turn.done) {
    const pending = turn.toolCalls.find((c) => c.output === undefined);
    return pending ? `Running ${pending.name}` : "Waiting for the model";
  }
  return turn.text ? "Writing" : "Thinking";
}

/** The retry the run is waiting on: the model call in progress was refused and has produced nothing since. */
function pendingRetry(turns: LiveTurn[]): LiveRetry | undefined {
  const turn = turns.at(-1);
  if (!turn || turn.done || turn.text || turn.thinking) return undefined;
  return turn.retries.at(-1);
}

/** "Provider is busy, retrying in 5", 4, 3, 2, 1, then "retrying…" while the new attempt runs. */
export function BusyCountdown(props: { retry: LiveRetry }) {
  const [now, setNow] = createSignal(Date.now());
  const timer = setInterval(() => setNow(Date.now()), 250);
  onCleanup(() => clearInterval(timer));
  const left = () => Math.ceil(props.retry.delaySeconds - (now() - props.retry.at) / 1000);
  return (
    <span title={props.retry.reason}>
      Provider is busy, {left() > 0 ? <>retrying in <span class="tabular-nums">{left()}</span></> : "retrying…"}
    </span>
  );
}

/**
 * Stops the work in progress: the run (a busy provider is retried with no limit, so this is the way out),
 * its evaluation, or the batch it belongs to.
 */
export function StopButton(props: { onStop: () => void }) {
  return (
    <button type="button" class="btn btn-quiet" onClick={() => props.onStop()}>
      <Stop />
      Stop
    </button>
  );
}

/** A model call the provider refused, sent again after a pause. Also used under a saved evaluation. */
export function RetryLine(props: { retries: RetryNotice[]; detail?: string }) {
  const last = () => props.retries.at(-1);
  return (
    <Show when={last()}>
      {(l) => (
        <p class="border-l-2 border-rule pl-3 text-sm text-ink-2">
          <span class="font-semibold text-ink">Provider busy</span>, retried{" "}
          <span class="tabular-nums">{props.retries.length === 1 ? "once" : `${props.retries.length} times`}</span>
          {props.detail ? ` (${props.detail})` : ""}: {l().reason}
        </p>
      )}
    </Show>
  );
}

/**
 * A run while it is still running: the model's thinking, the tools it calls with their output and the
 * reply, as they stream in. Once the run ends the saved record takes its place.
 */
export function LiveRun(props: { runId: string; startedAt: string; onStop: () => void }) {
  const turns = () => live[props.runId] ?? [];
  const [now, setNow] = createSignal(Date.now());
  const timer = setInterval(() => setNow(Date.now()), 1000);
  onCleanup(() => clearInterval(timer));
  const elapsed = () => Math.max(0, Math.round((now() - new Date(props.startedAt).getTime()) / 1000));

  return (
    <div class="flex flex-col gap-4">
      <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <p class="flex items-center gap-2 text-sm text-ink-2" role="status">
          <span class="live-dot size-2 shrink-0 bg-accent" aria-hidden="true" />
          <Show
            when={pendingRetry(turns())}
            fallback={
              <span>
                {phase(turns())}, <span class="tabular-nums">{elapsed()} s</span>
              </span>
            }
          >
            {(retry) => <BusyCountdown retry={retry()} />}
          </Show>
        </p>
        <StopButton onStop={props.onStop} />
      </div>

      <Show
        when={turns().length > 0}
        fallback={
          <div class="flex flex-col gap-2" aria-hidden="true">
            <div class="h-3 w-11/12 bg-paper-3" />
            <div class="h-3 w-3/4 bg-paper-3" />
            <div class="h-3 w-1/2 bg-paper-3" />
          </div>
        }
      >
        <ol class="flex flex-col gap-4">
          <For each={turns()}>
            {(turn) => (
              <li class="flex min-w-0 flex-col gap-3">
                <Show when={turn.thinking}>
                  <Show
                    when={turn.done}
                    fallback={
                      <div class="flex flex-col gap-1 border-l-2 border-rule pl-3">
                        <span class="text-sm text-muted">Thinking</span>
                        <p class="text-sm leading-relaxed whitespace-pre-wrap text-ink-2">{turn.thinking}</p>
                      </div>
                    }
                  >
                    <Collapsible>
                      <Collapsible.Trigger class="flex cursor-pointer items-center gap-2 text-left text-sm text-muted outline-offset-2 hover:text-ink">
                        <ChevronRight class="chevron shrink-0" />
                        Thinking, {turn.thinking.split(/\s+/).length} words
                      </Collapsible.Trigger>
                      <Collapsible.Content>
                        <p class="mt-2 border-l-2 border-rule pl-3 text-sm leading-relaxed whitespace-pre-wrap text-ink-2">
                          {turn.thinking}
                        </p>
                      </Collapsible.Content>
                    </Collapsible>
                  </Show>
                </Show>

                <Show when={turn.text}>
                  <Show
                    when={turn.done && turn.toolCalls.length > 0}
                    fallback={<Markdown text={turn.text} class="max-w-[72ch] text-base leading-relaxed text-ink" />}
                  >
                    <p class="text-sm whitespace-pre-wrap text-ink-2">{turn.text}</p>
                  </Show>
                </Show>

                <For each={turn.toolCalls}>
                  {(call) => (
                    <div class="flex min-w-0 flex-col gap-1">
                      <span class="text-sm text-ink-2">
                        <code class="font-semibold text-ink">{call.name}</code>{" "}
                        <code class="break-all text-muted">{JSON.stringify(call.args)}</code>
                      </span>
                      <Show
                        when={call.output !== undefined}
                        fallback={<span class="text-sm text-muted">Running…</span>}
                      >
                        <pre class="max-h-40 overflow-auto border-l-2 border-rule bg-paper-2 px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-ink">
                          {call.output}
                        </pre>
                      </Show>
                    </div>
                  )}
                </For>
              </li>
            )}
          </For>
        </ol>
      </Show>
    </div>
  );
}

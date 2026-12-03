import { For, Match, Show, Switch } from "solid-js";
import { Collapsible } from "@kobalte/core/collapsible";
import type { AgentStepKind } from "../agent";
import { METRICS, formatMetric } from "../metrics/definitions";
import { APPROACH_LABELS } from "../lib/settings";
import type { RunRecord } from "../store/runs";
import { ChevronRight } from "./icons";
import { Markdown } from "./Markdown";

const STEP_LABEL: Record<AgentStepKind, string> = {
  thought: "Thought",
  query: "Query",
  result: "Result",
  validation: "Validation",
};

const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

interface Props {
  run: RunRecord;
  index: number;
  onRetry: (run: RunRecord) => void;
  retryDisabled: boolean;
}

/** One row of the record: question, collapsible reasoning, answer, sources and metrics. */
export function RunEntry(props: Props) {
  const r = () => props.run;
  return (
    <article
      class="grid grid-cols-[3rem_minmax(0,1fr)] gap-x-4 border-b border-rule py-6"
      aria-busy={r().status === "running"}
    >
      <span class="font-display text-3xl leading-none text-muted tabular-nums" aria-hidden="true">
        {String(props.index + 1).padStart(2, "0")}
      </span>

      <div class="flex min-w-0 flex-col gap-4">
        <header class="flex flex-col gap-1.5">
          <h3 class="max-w-none font-body text-lg font-semibold normal-case leading-snug text-ink">{r().query}</h3>
          <p class="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted">
            <span>{r().modelLabel}</span>
            <span>{APPROACH_LABELS[r().approach]}</span>
            <Show when={r().webSearch}>
              <span>web search on</span>
            </Show>
            <Show when={r().dataSource === "json"}>
              <span>extracted JSON</span>
            </Show>
            <Show when={r().disabledTools?.length}>
              <span>tools off: {r().disabledTools?.join(", ")}</span>
            </Show>
            <span>{r().queryId ?? "free query"}</span>
            <time dateTime={r().startedAt}>{time.format(new Date(r().startedAt))}</time>
            <Show when={r().batchId}>
              <span>batch {r().batchId!.slice(0, 6)}</span>
            </Show>
          </p>
        </header>

        <Switch>
          <Match when={r().status === "running"}>
            <div class="flex flex-col gap-2" role="status">
              <span class="text-sm text-ink-2">The agent is working…</span>
              <div class="h-3 w-11/12 bg-paper-3" />
              <div class="h-3 w-3/4 bg-paper-3" />
              <div class="h-3 w-1/2 bg-paper-3" />
            </div>
          </Match>

          <Match when={r().status === "error"}>
            <div class="flex flex-col items-start gap-3 border-l-2 border-error pl-4" role="alert">
              <p class="text-error">{r().error}</p>
              <button
                type="button"
                class="btn btn-secondary"
                disabled={props.retryDisabled}
                onClick={() => props.onRetry(r())}
              >
                Retry
              </button>
            </div>
          </Match>

          <Match when={r().status === "ok"}>
            <Show when={r().reasoning.length > 0}>
              <Collapsible class="border-y border-rule">
                <Collapsible.Trigger class="flex w-full cursor-pointer items-center gap-2 py-2.5 text-left text-sm font-semibold text-ink-2 outline-offset-[-2px] hover:text-ink">
                  <ChevronRight class="chevron shrink-0" />
                  Reasoning, {r().reasoning.length} steps
                </Collapsible.Trigger>
                <Collapsible.Content>
                  <ol class="flex flex-col gap-4 pb-4 pl-6">
                    <For each={r().reasoning}>
                      {(step) => (
                        <li class="flex flex-col gap-1">
                          <span class="text-sm text-muted">
                            {STEP_LABEL[step.kind]}: {step.title}
                          </span>
                          <Show when={step.kind === "query"} fallback={<Markdown text={step.content} class="text-ink-2" />}>
                            <pre class="overflow-x-auto border-l-2 border-rule bg-paper-2 px-3 py-2 text-sm leading-relaxed text-ink">
                              <code>{step.content}</code>
                            </pre>
                          </Show>
                        </li>
                      )}
                    </For>
                  </ol>
                </Collapsible.Content>
              </Collapsible>
            </Show>

            <section class="flex flex-col gap-2" aria-label="Answer">
              <span class="text-sm text-muted">Answer</span>
              <Markdown text={r().answer ?? ""} class="max-w-[72ch] text-base leading-relaxed text-ink" />
            </section>

            <Show when={r().sources.length > 0}>
              <Collapsible class="border-y border-rule" aria-label="Sources">
                <Collapsible.Trigger class="flex w-full cursor-pointer items-center gap-2 py-2.5 text-left text-sm font-semibold text-ink-2 outline-offset-[-2px] hover:text-ink">
                  <ChevronRight class="chevron shrink-0" />
                  Sources, {r().sources.length}
                </Collapsible.Trigger>
                <Collapsible.Content>
                  <ul class="flex flex-col gap-0.5 pb-4 pl-6 text-sm text-ink-2">
                  <For each={r().sources}>
                    {(s) => (
                      <li>
                        <Show when={s.url} fallback={s.label}>
                          {(url) => (
                            <a
                              href={url()}
                              target="_blank"
                              rel="noreferrer"
                              class="text-ink underline decoration-rule underline-offset-2 transition-colors duration-(--dur-micro) hover:decoration-ink focus-visible:outline-2 focus-visible:outline-(--color-focus)"
                            >
                              {s.label}
                            </a>
                          )}
                        </Show>
                        <Show when={s.path}>
                          {" "}
                          <code class="text-muted">{s.path}</code>
                        </Show>
                        <Show when={s.page}> p. {s.page}</Show>
                      </li>
                    )}
                  </For>
                </ul>
              </Collapsible.Content>
              </Collapsible>
            </Show>

            <Show when={r().toolCalls?.length}>
              <Collapsible
                class={`border-rule ${r().sources.length > 0 ? "-mt-4 border-b" : "border-y"}`}
                aria-label="Tool output"
              >
                <Collapsible.Trigger class="flex w-full cursor-pointer items-center gap-2 py-2.5 text-left text-sm font-semibold text-ink-2 outline-offset-[-2px] hover:text-ink">
                  <ChevronRight class="chevron shrink-0" />
                  Tool output, {r().toolCalls?.length} calls
                </Collapsible.Trigger>
                <Collapsible.Content>
                  <ol class="flex flex-col gap-4 pb-4 pl-6">
                    <For each={r().toolCalls}>
                      {(call) => (
                        <li class="flex min-w-0 flex-col gap-1">
                          <span class="text-sm text-ink-2">
                            <code class="font-semibold text-ink">{call.name}</code>{" "}
                            <code class="break-all text-muted">{JSON.stringify(call.args)}</code>
                          </span>
                          <pre class="max-h-80 overflow-auto border-l-2 border-rule bg-paper-2 px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap text-ink">
                            {call.output}
                          </pre>
                        </li>
                      )}
                    </For>
                  </ol>
                </Collapsible.Content>
              </Collapsible>
            </Show>

            <dl class="flex flex-wrap gap-x-6 gap-y-2 border-t border-rule pt-3 text-sm">
              <For each={METRICS}>
                {(m) => (
                  <div class="flex gap-1.5">
                    <dt class="text-muted">{m.label}</dt>
                    <dd class="font-semibold text-ink-2 tabular-nums">{formatMetric(m.id, r().metrics[m.id])}</dd>
                  </div>
                )}
              </For>
            </dl>
          </Match>
        </Switch>
      </div>
    </article>
  );
}

import { For, Match, Show, Switch } from "solid-js";
import { Collapsible } from "@kobalte/core/collapsible";
import type { AgentStepKind, ModelInfo } from "../agent";
import { METRIC_GROUPS, formatMetric, metricById, metricsInGroup, type MetricId } from "../metrics/definitions";
import { SUPERVISED_SCORES } from "../metrics/supervisedScore";
import { updateSupervisedScore, type RunRecord } from "../store/runs";
import { ChevronRight } from "./icons";
import { BusyCountdown, LiveRun, RetryLine, StopButton } from "./LiveRun";
import { liveEvaluation } from "../store/live";
import { MetricInfo } from "./MetricInfo";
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
  onEvaluate: (run: RunRecord) => void;
  /** Stops the run or evaluation in progress (and the batch it belongs to). */
  onStop: () => void;
  /** The judge an "Evaluate" click would use now. */
  judge: ModelInfo | null;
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
            <Show when={r().approach === "validated"}>
              <span>in-loop validation (legacy)</span>
            </Show>
            <Show when={r().webSearch}>
              <span>web search on</span>
            </Show>
            <Show when={r().raceData}>
              <span>race data on</span>
            </Show>
            <Show when={r().dataSource === "json"}>
              <span>extracted JSON</span>
            </Show>
            <Show when={r().loop?.retries}>
              {(n) => (
                <span>
                  provider busy, retried {n()} {n() === 1 ? "time" : "times"}
                </span>
              )}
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
            <LiveRun runId={r().id} startedAt={r().startedAt} onStop={props.onStop} />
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
              <label class="flex w-fit flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
                Supervised score
                <select
                  class="field w-auto px-2 py-1 text-sm"
                  value={r().metrics.supervisedScore ?? ""}
                  onChange={(event) => {
                    const value = event.currentTarget.value;
                    updateSupervisedScore(r().id, value === "" ? null : Number(value));
                  }}
                >
                  <option value="">Unscored</option>
                  <For each={SUPERVISED_SCORES}>{(score) => <option value={score}>{score} / 10</option>}</For>
                </select>
              </label>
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

            <Evaluation
              run={r()}
              judge={props.judge}
              disabled={props.retryDisabled}
              onEvaluate={() => props.onEvaluate(r())}
              onStop={props.onStop}
            />

            <div class="flex flex-col gap-2 border-t border-rule pt-3 text-sm">
              <For each={METRIC_GROUPS}>
                {(g) => (
                  <dl class="flex flex-wrap gap-x-6 gap-y-1">
                    <span class="w-24 shrink-0 text-muted">{g.label}</span>
                    <For each={metricsInGroup(g.id)}>
                      {(m) => (
                        <div class="flex items-center gap-1.5">
                          <dt class="flex items-center gap-0.5 text-muted">
                            {m.label}
                            <MetricInfo metric={m} />
                          </dt>
                          <dd class="font-semibold text-ink-2 tabular-nums">{formatMetric(m.id, r().metrics[m.id])}</dd>
                        </div>
                      )}
                    </For>
                  </dl>
                )}
              </For>
            </div>
          </Match>
        </Switch>
      </div>
    </article>
  );
}

/** Post-hoc evaluation of the answer: status, judge verdict and rubric, why some scores are missing. */
function Evaluation(props: {
  run: RunRecord;
  judge: ModelInfo | null;
  disabled: boolean;
  onEvaluate: () => void;
  onStop: () => void;
}) {
  const ev = () => props.run.evaluation;
  const result = () => ev()?.result ?? null;
  const errors = () => Object.entries(result()?.errors ?? {});
  const label = (key: string) => (key === "judge" ? "LLM judge" : metricById(key as MetricId)?.label ?? key);
  /** The latest retry among the scores still waiting on a busy provider. */
  const busyRetry = () =>
    Object.values(liveEvaluation[props.run.id] ?? {}).sort((a, b) => b.at - a.at)[0];

  const evaluateButton = (text: string) => (
    <button
      type="button"
      class="btn btn-secondary"
      disabled={props.disabled || !props.judge}
      onClick={() => props.onEvaluate()}
    >
      {text}
    </button>
  );

  return (
    <section class="flex flex-col gap-2" aria-label="Evaluation">
      <span class="text-sm text-muted">Evaluation</span>
      <Switch>
        <Match when={!ev()}>
          <div class="flex flex-wrap items-center gap-3">
            <p class="text-sm text-ink-2">
              Not evaluated yet.{" "}
              {props.judge ? `${props.judge.label} would judge it.` : "Pick a judge model on the left."}
            </p>
            {evaluateButton("Evaluate")}
          </div>
        </Match>

        <Match when={ev()?.status === "running"}>
          <div class="flex flex-col gap-2" role="status">
            <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
              <span class="text-sm text-ink-2">
                <Show when={busyRetry()} fallback={<>{ev()?.judgeModelLabel} is judging the answer…</>}>
                  {(retry) => <BusyCountdown retry={retry()} />}
                </Show>
              </span>
              <StopButton onStop={props.onStop} />
            </div>
          </div>
        </Match>

        <Match when={ev()?.status === "error"}>
          <div class="flex flex-col items-start gap-3 border-l-2 border-error pl-4" role="alert">
            <p class="text-error">{ev()?.error}</p>
            {evaluateButton("Evaluate again")}
          </div>
        </Match>

        <Match when={ev()?.status === "ok" && ev()!.result}>
          <div class="flex flex-col gap-2">
            <p class="text-ink-2">
              <Show
                when={result()?.judge}
                fallback={<span class="font-semibold text-ink">No verdict from the judge.</span>}
              >
                {(j) => (
                  <>
                    <span class="font-semibold text-ink">{j().passed ? "Passed" : "Not passed"}</span>
                    <Show when={j().feedback && j().feedback !== "OK"}>: {j().feedback}</Show>
                  </>
                )}
              </Show>{" "}
              <span class="text-sm text-muted">
                Judged by {ev()?.judgeModelLabel}
                {(ev()?.suite ?? "full") === "judge" ? ", LLM judge only," : ", RAGAS and LLM judge,"} in{" "}
                {formatMetric("e2eLatencyMs", result()?.latencyMs)}.
              </span>
            </p>

            <Show when={result()?.judge}>
              {(j) => (
                <Collapsible class="border-y border-rule">
                  <Collapsible.Trigger class="flex w-full cursor-pointer items-center gap-2 py-2.5 text-left text-sm font-semibold text-ink-2 outline-offset-[-2px] hover:text-ink">
                    <ChevronRight class="chevron shrink-0" />
                    Judge rubric
                  </Collapsible.Trigger>
                  <Collapsible.Content>
                    <ul class="flex flex-col gap-2 pb-4 pl-6 text-sm">
                      <For each={j().criteria}>
                        {(c) => (
                          <li class="grid grid-cols-[8rem_3rem_minmax(0,1fr)] gap-x-3">
                            <span class="text-muted">{c.label}</span>
                            <span class="font-semibold text-ink tabular-nums">
                              {c.score == null ? "n/a" : `${c.score}/5`}
                            </span>
                            <span class="text-ink-2">{c.comment}</span>
                          </li>
                        )}
                      </For>
                    </ul>
                  </Collapsible.Content>
                </Collapsible>
              )}
            </Show>

            <Show when={result()?.judge?.note}>
              {(note) => <p class="text-sm text-muted">{note()}</p>}
            </Show>

            <Show when={result()?.retries?.length}>
              <RetryLine
                retries={result()?.retries ?? []}
                detail={[...new Set((result()?.retries ?? []).map((r) => label(r.metric)))].join(", ")}
              />
            </Show>

            <Show when={errors().length > 0}>
              <ul class="flex flex-col gap-0.5 text-sm text-muted">
                <For each={errors()}>
                  {([key, why]) => (
                    <li>
                      {label(key)} not scored: {why}
                    </li>
                  )}
                </For>
              </ul>
            </Show>

            <div>{evaluateButton("Evaluate again")}</div>
          </div>
        </Match>
      </Switch>
    </section>
  );
}

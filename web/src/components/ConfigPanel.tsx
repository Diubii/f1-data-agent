import { For, Match, Show, Switch } from "solid-js";
import { Select } from "@kobalte/core/select";
import { RadioGroup } from "@kobalte/core/radio-group";
import { Switch as Toggle } from "@kobalte/core/switch";
import { Checkbox } from "@kobalte/core/checkbox";
import { toolsFor, type DataSource, type EvaluationSuite, type ModelInfo, type ToolInfo } from "../agent";
import { PRESET_QUERY_SETS, presetQuerySetById, TEST_QUERIES, type PresetQuery, type PresetQuerySet } from "../data/queries";
import type { BatchKind, BatchProgress } from "../lib/runner";
import { toolTestResult, type ToolTestResult } from "../lib/toolTests";
import {
  DATA_SOURCE_LABELS,
  EVALUATION_SUITE_LABELS,
  dataSource,
  evaluate,
  evaluationSuite,
  disabledTools,
  querySetId,
  setToolEnabled,
  setDataSource,
  setEvaluate,
  setEvaluationSuite,
  setQuerySetId,
  setRaceData,
  setToolsEnabled,
  setWebSearch,
  raceData,
  webSearch,
} from "../lib/settings";
import { Check, ChevronDown, ChevronRight, Minus, Play, Stop } from "./icons";
import { Collapsible } from "@kobalte/core/collapsible";
import { LocationBadge } from "./LocationBadge";

interface Props {
  models: ModelInfo[] | undefined;
  /** From the backend; the Tools list stays hidden while it is empty. */
  tools: ToolInfo[] | undefined;
  modelsLoading: boolean;
  modelsError: Error | null;
  onRetryModels: () => void;
  toolsError: Error | null;
  onRetryTools: () => void;
  model: ModelInfo | null;
  onModelChange: (model: ModelInfo) => void;
  judge: ModelInfo | null;
  onJudgeChange: (model: ModelInfo) => void;
  busy: boolean;
  batch: BatchProgress | null;
  onRun: (query: string, queryId: string | null) => void;
  onRunAll: () => void;
  canRunTest: (query: PresetQuery) => boolean;
  onRunTest: (query: PresetQuery) => void;
  onRunAllTests: () => void;
  onCancel: () => void;
}

export function ConfigPanel(props: Props) {
  const blocked = () => props.busy || !props.model;
  const batchOf = (kind: BatchKind) => (props.batch?.kind === kind ? props.batch : null);
  const activeTools = () => toolsFor(props.tools ?? [], dataSource(), webSearch(), raceData());
  const toolsDisabled = () => props.busy || props.model?.location === "simulated";
  const activeQuerySet = () => presetQuerySetById(querySetId());

  return (
    <aside class="flex min-h-0 flex-col overflow-y-auto bg-paper-2" aria-label="Configuration">
      <section class="flex flex-col gap-4 border-b border-rule p-6">
        <h2 class="panel-head">Model</h2>
        <Switch>
          <Match when={props.modelsLoading}>
            <div class="flex flex-col gap-2" aria-busy="true">
              <span class="label">Model</span>
              <div class="h-10 border border-rule bg-paper-3" />
            </div>
          </Match>
          <Match when={props.modelsError}>
            <div class="flex flex-col items-start gap-3" role="alert">
              <p class="text-error">Could not load the model list: {props.modelsError?.message}</p>
              <button type="button" class="btn btn-secondary" onClick={() => props.onRetryModels()}>
                Retry
              </button>
            </div>
          </Match>
          <Match when={props.models}>
            {(models) => (
              <ModelSelect
                label="Model"
                models={models()}
                value={props.model}
                onChange={props.onModelChange}
                disabled={props.busy}
              />
            )}
          </Match>
        </Switch>

        <RadioGroup
          class="flex flex-col gap-2"
          value={dataSource()}
          onChange={(v) => setDataSource(v as DataSource)}
          disabled={props.busy || props.model?.location === "simulated"}
        >
          <RadioGroup.Label class="label">Data source</RadioGroup.Label>
          <div class="grid grid-cols-2 border border-muted">
            <For each={Object.entries(DATA_SOURCE_LABELS)}>
              {([value, label]) => (
                <RadioGroup.Item value={value} class="relative">
                  <RadioGroup.ItemInput class="peer" />
                  <RadioGroup.ItemLabel class="flex h-10 cursor-pointer items-center justify-center px-2 text-sm font-semibold text-ink-2 transition-colors duration-(--dur-micro) peer-focus-visible:outline-2 peer-focus-visible:-outline-offset-3 peer-focus-visible:outline-(--color-focus) hover:bg-paper-3 data-checked:bg-ink data-checked:text-paper data-disabled:cursor-not-allowed data-disabled:opacity-55">
                    {label}
                  </RadioGroup.ItemLabel>
                </RadioGroup.Item>
              )}
            </For>
          </div>
          <RadioGroup.Description class="text-sm text-muted">
            PDF: the agent reads the FIA pages as text. Extracted JSON: it queries the tables extracted from the same PDFs, with counts already computed.
          </RadioGroup.Description>
        </RadioGroup>

        <ToggleRow
          label="Web search"
          description="Off: answers come only from the FIA documents. On: the agent may also search the web and cite the pages."
          checked={webSearch()}
          onChange={setWebSearch}
          disabled={props.busy || props.model?.location === "simulated"}
        />

        <ToggleRow
          label="Race data"
          description="On: the agent may also query the OpenF1 API for what happened on track: results, lap times, pit stops, tyres, weather, race control."
          checked={raceData()}
          onChange={setRaceData}
          disabled={props.busy || props.model?.location === "simulated"}
        />

        <Show when={activeTools().length > 0}>
          <fieldset class="flex flex-col gap-3" disabled={toolsDisabled()}>
            <legend class="label mb-2">Tools</legend>
            <For each={toolSections(activeTools())}>
              {(section) => (
                <Show
                  when={section.category}
                  fallback={
                    <For each={section.tools}>
                      {(tool) => <ToolCheckbox tool={tool} disabled={toolsDisabled()} />}
                    </For>
                  }
                >
                  {(category) => <ToolCategory name={category()} tools={section.tools} disabled={toolsDisabled()} />}
                </Show>
              )}
            </For>
          </fieldset>
        </Show>
      </section>

      <section class="flex flex-col gap-4 border-b border-rule p-6">
        <h2 class="panel-head">Evaluation</h2>
        <ToggleRow
          label="Evaluate answers"
          description="Once the agent has written its answer, a judge model scores it. Not counted in the run’s latency or tokens."
          checked={evaluate()}
          onChange={setEvaluate}
          disabled={props.busy}
        />
        <RadioGroup
          class="flex flex-col gap-2"
          value={evaluationSuite()}
          onChange={(v) => setEvaluationSuite(v as EvaluationSuite)}
          disabled={props.busy || !evaluate()}
        >
          <RadioGroup.Label class="label">Evaluation suite</RadioGroup.Label>
          <div class="grid grid-cols-2 border border-muted">
            <For each={Object.entries(EVALUATION_SUITE_LABELS)}>
              {([value, label]) => (
                <RadioGroup.Item value={value} class="relative">
                  <RadioGroup.ItemInput class="peer" />
                  <RadioGroup.ItemLabel class="flex h-10 cursor-pointer items-center justify-center px-2 text-sm font-semibold text-ink-2 transition-colors duration-(--dur-micro) peer-focus-visible:outline-2 peer-focus-visible:-outline-offset-3 peer-focus-visible:outline-(--color-focus) hover:bg-paper-3 data-checked:bg-ink data-checked:text-paper data-disabled:cursor-not-allowed data-disabled:opacity-55">
                    {label}
                  </RadioGroup.ItemLabel>
                </RadioGroup.Item>
              )}
            </For>
          </div>
          <RadioGroup.Description class="text-sm text-muted">
            LLM judge: one rubric call per answer, RAGAS scores read n/a. RAGAS + LLM judge: also faithfulness, answer relevancy, context utilization and factual correctness, with more calls and an embedding model.
          </RadioGroup.Description>
        </RadioGroup>
        <Show when={props.models}>
          {(models) => (
            <ModelSelect
              label="Judge model"
              models={models()}
              value={props.judge}
              onChange={props.onJudgeChange}
              disabled={props.busy || !evaluate()}
            />
          )}
        </Show>
      </section>

      <section class="flex flex-col gap-4 p-6">
        <div class="flex items-baseline justify-between gap-3">
          <h2 class="panel-head">Preset queries</h2>
          <span class="text-sm text-muted tabular-nums">
            {activeQuerySet().queries.length} in {activeQuerySet().id}
          </span>
        </div>

        <QuerySetSelect
          sets={PRESET_QUERY_SETS}
          value={activeQuerySet()}
          onChange={(s) => setQuerySetId(s.id)}
          disabled={props.busy}
        />

        <Show
          when={batchOf("preset")}
          fallback={
            <button type="button" class="btn btn-primary" disabled={blocked()} onClick={() => props.onRunAll()}>
              <Play />
              Run all and save
            </button>
          }
        >
          {(b) => <BatchStatus done={b().done} total={b().total} onCancel={props.onCancel} />}
        </Show>

        <ol class="flex flex-col border-t border-rule">
          <For each={activeQuerySet().queries}>
            {(q, i) => (
              <li class="border-b border-rule">
                <button
                  type="button"
                  class="group grid w-full cursor-pointer grid-cols-[2.25rem_minmax(0,1fr)] gap-x-2 px-1 py-3 text-left outline-offset-[-2px] transition-colors duration-(--dur-micro) hover:bg-paper-3 disabled:cursor-not-allowed disabled:opacity-55 disabled:hover:bg-transparent"
                  disabled={blocked()}
                  onClick={() => props.onRun(q.text, q.id)}
                  title={q.notes}
                >
                  <span class="font-display text-lg leading-none text-muted tabular-nums">
                    {String(i() + 1).padStart(2, "0")}
                  </span>
                  <span class="flex min-w-0 flex-col gap-1">
                    <span class="text-ink">{q.text}</span>
                    <span class="text-sm text-muted">
                      {q.category}
                      <Show when={q.expected}>, verified</Show>
                    </span>
                  </span>
                </button>
              </li>
            )}
          </For>
        </ol>
      </section>

      <section class="flex flex-col gap-4 border-t border-rule p-6" aria-labelledby="tool-tests-head">
        <div class="flex items-baseline justify-between gap-3">
          <h2 id="tool-tests-head" class="panel-head">Tool tests</h2>
          <span class="text-sm text-muted tabular-nums">{TEST_QUERIES.length} in queries.test.json</span>
        </div>
        <p class="text-sm text-muted">
          Each test enables its target tool. The web search test also enables the page reader to open the result.
          A test passes when the agent calls the target tool and returns the verified value.
        </p>
        <Show when={props.model && props.model.location !== "simulated" && !props.tools}>
          <Show when={props.toolsError} fallback={<p role="status" class="text-sm text-muted">Loading the tool list…</p>}>
            <div class="flex flex-col items-start gap-2" role="alert">
              <p class="text-sm text-error">Could not load the tool list.</p>
              <button type="button" class="btn btn-secondary" onClick={() => props.onRetryTools()}>Retry tool list</button>
            </div>
          </Show>
        </Show>

        <Show
          when={batchOf("test")}
          fallback={
            <button type="button" class="btn btn-secondary" disabled={blocked() || !TEST_QUERIES.some(props.canRunTest)} onClick={() => props.onRunAllTests()}>
              <Play />
              {props.tools && !TEST_QUERIES.every(props.canRunTest) ? "Run available tool tests" : "Run all tool tests"}
            </button>
          }
        >
          {(b) => <BatchStatus done={b().done} total={b().total} onCancel={props.onCancel} />}
        </Show>

        <Show when={TEST_QUERIES.some((q) => toolTestResult(q))}>
          <TestSummary />
        </Show>

        <ol class="flex flex-col border-t border-rule">
          <For each={TEST_QUERIES}>
            {(q, i) => (
              <li class="border-b border-rule">
                <button
                  type="button"
                  class="group grid w-full cursor-pointer grid-cols-[2.25rem_minmax(0,1fr)] gap-x-2 px-1 py-3 text-left outline-offset-[-2px] transition-colors duration-(--dur-micro) hover:bg-paper-3 disabled:cursor-not-allowed disabled:opacity-55 disabled:hover:bg-transparent"
                  disabled={blocked() || !props.canRunTest(q)}
                  onClick={() => props.onRunTest(q)}
                  title={props.tools && !props.canRunTest(q) ? "Required tool unavailable" : q.notes}
                >
                  <span class="font-display text-lg leading-none text-muted tabular-nums">
                    {String(i() + 1).padStart(2, "0")}
                  </span>
                  <span class="flex min-w-0 flex-col gap-1">
                    <code class="text-sm font-semibold text-ink-2">{q.tool}</code>
                    <span class="text-ink">{q.text}</span>
                    <Show when={toolTestResult(q)} fallback={<span class="text-sm text-muted">Not run yet</span>}>
                      {(r) => <TestOutcome result={r()} />}
                    </Show>
                  </span>
                </button>
              </li>
            )}
          </For>
        </ol>
      </section>
    </aside>
  );
}

function ModelSelect(props: {
  label: string;
  models: ModelInfo[];
  value: ModelInfo | null;
  onChange: (model: ModelInfo) => void;
  disabled: boolean;
}) {
  return (
    <Select<ModelInfo>
      class="flex flex-col gap-2"
      options={props.models}
      optionValue="id"
      optionTextValue="label"
      optionDisabled={(m) => m.available === false}
      value={props.value}
      onChange={(m) => m && props.onChange(m)}
      disallowEmptySelection
      disabled={props.disabled}
      placeholder="Pick a model"
      itemComponent={(item) => (
        <Select.Item
          item={item.item}
          class="flex cursor-pointer items-start justify-between gap-3 px-3 py-2.5 text-ink-2 outline-none data-highlighted:bg-paper-3 data-highlighted:text-ink data-disabled:cursor-not-allowed data-disabled:opacity-55"
        >
          <div class="flex flex-col gap-0.5">
            <div class="flex items-center gap-2">
              <Select.ItemLabel class="font-semibold text-ink">{item.item.rawValue.label}</Select.ItemLabel>
              <LocationBadge location={item.item.rawValue.location} />
            </div>
            <Select.ItemDescription class="text-sm text-muted">
              <Show when={item.item.rawValue.available === false} fallback={item.item.rawValue.description}>
                Unavailable: {item.item.rawValue.unavailableReason ?? "not configured"}
              </Show>
            </Select.ItemDescription>
          </div>
          <Select.ItemIndicator class="pt-1 text-accent-text">
            <Check />
          </Select.ItemIndicator>
        </Select.Item>
      )}
    >
      <Select.Label class="label">{props.label}</Select.Label>
      <Select.Trigger class="field flex h-10 items-center justify-between gap-2 px-3 text-left">
        <Select.Value<ModelInfo> class="flex min-w-0 items-center gap-2">
          {(s) => (
            <>
              <span class="truncate">{s.selectedOption()?.label}</span>
              <Show when={s.selectedOption()}>{(m) => <LocationBadge location={m().location} />}</Show>
            </>
          )}
        </Select.Value>
        <Select.Icon class="text-muted">
          <ChevronDown />
        </Select.Icon>
      </Select.Trigger>
      <Select.Description class="text-sm text-muted">
        <Show when={props.value}>
          {(m) => (
            <>
              Provider: {m().provider}
              <Show when={m().location === "simulated"}>, simulated data</Show>
              <Show when={m().available === false}>
                <span class="block text-error">Unavailable: {m().unavailableReason ?? "not configured"}</span>
              </Show>
            </>
          )}
        </Show>
      </Select.Description>
      <Select.Portal>
        <Select.Content class="z-(--z-dropdown) border border-ink-2 bg-paper-2">
          <Select.Listbox class="max-h-80 overflow-y-auto py-1" />
        </Select.Content>
      </Select.Portal>
    </Select>
  );
}

function QuerySetSelect(props: {
  sets: readonly PresetQuerySet[];
  value: PresetQuerySet;
  onChange: (set: PresetQuerySet) => void;
  disabled: boolean;
}) {
  return (
    <Select<PresetQuerySet>
      class="flex flex-col gap-2"
      options={[...props.sets]}
      optionValue="id"
      optionTextValue="label"
      value={props.value}
      onChange={(s) => s && props.onChange(s)}
      disallowEmptySelection
      disabled={props.disabled}
      itemComponent={(item) => (
        <Select.Item
          item={item.item}
          class="flex cursor-pointer items-center justify-between gap-3 px-3 py-2.5 text-ink-2 outline-none data-highlighted:bg-paper-3 data-highlighted:text-ink data-disabled:cursor-not-allowed data-disabled:opacity-55"
        >
          <div class="flex min-w-0 items-baseline gap-2">
            <Select.ItemLabel class="truncate font-semibold text-ink">{item.item.rawValue.label}</Select.ItemLabel>
            <span class="shrink-0 text-sm text-muted tabular-nums">
              {item.item.rawValue.queries.length} {item.item.rawValue.queries.length === 1 ? "query" : "queries"}
            </span>
          </div>
          <Select.ItemIndicator class="text-accent-text">
            <Check />
          </Select.ItemIndicator>
        </Select.Item>
      )}
    >
      <Select.Label class="label">Prompt set</Select.Label>
      <Select.Trigger class="field flex h-10 items-center justify-between gap-2 px-3 text-left">
        <Select.Value<PresetQuerySet> class="min-w-0 truncate">{(s) => s.selectedOption()?.label}</Select.Value>
        <Select.Icon class="text-muted">
          <ChevronDown />
        </Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content class="z-(--z-dropdown) border border-ink-2 bg-paper-2">
          <Select.Listbox class="max-h-80 overflow-y-auto py-1" />
        </Select.Content>
      </Select.Portal>
    </Select>
  );
}

/** Tools in display order: uncategorised ones as they come, then one section per category. */
function toolSections(tools: ToolInfo[]): { category: string | null; tools: ToolInfo[] }[] {
  const sections: { category: string | null; tools: ToolInfo[] }[] = [];
  for (const tool of tools) {
    const category = tool.category ?? null;
    const last = sections.at(-1);
    if (last && last.category === category) last.tools.push(tool);
    else sections.push({ category, tools: [tool] });
  }
  return sections;
}

const CHECK_CONTROL =
  "mt-0.5 inline-flex size-5 shrink-0 cursor-pointer items-center justify-center border border-muted bg-paper transition-colors duration-(--dur-micro) peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-(--color-focus) data-checked:border-accent data-checked:bg-accent data-indeterminate:border-accent data-indeterminate:bg-accent data-disabled:cursor-not-allowed data-disabled:opacity-55";

function ToolCheckbox(props: { tool: ToolInfo; disabled: boolean }) {
  return (
    <Checkbox
      class="flex items-start gap-3"
      checked={!disabledTools().includes(props.tool.name)}
      onChange={(on) => setToolEnabled(props.tool.name, on)}
      disabled={props.disabled}
    >
      <Checkbox.Input class="peer" />
      <Checkbox.Control class={CHECK_CONTROL}>
        <Checkbox.Indicator class="text-accent-ink">
          <Check />
        </Checkbox.Indicator>
      </Checkbox.Control>
      <div class="flex flex-col gap-0.5">
        <Checkbox.Label class="cursor-pointer text-sm font-semibold text-ink-2">
          {props.tool.label} <code class="font-normal text-muted">{props.tool.name}</code>
        </Checkbox.Label>
        <Checkbox.Description class="text-sm text-muted">{props.tool.description}</Checkbox.Description>
      </div>
    </Checkbox>
  );
}

/** One category of tools: a checkbox for the whole group (mixed when only some are on) and its tools, collapsed. */
function ToolCategory(props: { name: string; tools: ToolInfo[]; disabled: boolean }) {
  const names = () => props.tools.map((t) => t.name);
  const on = () => names().filter((n) => !disabledTools().includes(n)).length;
  return (
    <Collapsible class="flex flex-col gap-3 border-t border-rule pt-3">
      <div class="flex items-start gap-3">
        <Checkbox
          checked={on() === names().length}
          indeterminate={on() > 0 && on() < names().length}
          onChange={(value) => setToolsEnabled(names(), value)}
          disabled={props.disabled}
        >
          <Checkbox.Input class="peer" aria-label={`All ${props.name} tools`} />
          <Checkbox.Control class={CHECK_CONTROL}>
            <Checkbox.Indicator class="text-accent-ink">
              <Show when={on() === names().length} fallback={<Minus />}>
                <Check />
              </Show>
            </Checkbox.Indicator>
          </Checkbox.Control>
        </Checkbox>
        <Collapsible.Trigger class="flex flex-1 cursor-pointer items-center justify-between gap-2 text-left text-sm font-semibold text-ink-2 outline-offset-2 hover:text-ink">
          <span>{props.name}</span>
          <span class="ml-auto font-normal text-muted tabular-nums">
            {on()} of {names().length} on
          </span>
          <ChevronRight class="chevron shrink-0 text-muted" />
        </Collapsible.Trigger>
      </div>
      <Collapsible.Content class="flex flex-col gap-2 pl-8">
        <For each={props.tools}>{(tool) => <ToolCheckbox tool={tool} disabled={props.disabled} />}</For>
      </Collapsible.Content>
    </Collapsible>
  );
}

function ToggleRow(props: {
  label: string;
  description: string;
  checked: boolean;
  onChange: (value: boolean) => void;
  disabled: boolean;
}) {
  return (
    <Toggle
      class="flex items-start justify-between gap-4"
      checked={props.checked}
      onChange={(v) => props.onChange(v)}
      disabled={props.disabled}
    >
      <div class="flex flex-col gap-0.5">
        <Toggle.Label class="label text-ink-2">{props.label}</Toggle.Label>
        <Toggle.Description class="text-sm text-muted">{props.description}</Toggle.Description>
      </div>
      <Toggle.Input class="peer" />
      <Toggle.Control class="mt-0.5 inline-flex h-6 w-11 shrink-0 cursor-pointer items-center border border-muted bg-paper p-0.5 transition-colors duration-(--dur-micro) peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-(--color-focus) data-checked:border-accent data-checked:bg-accent data-disabled:cursor-not-allowed data-disabled:opacity-55">
        <Toggle.Thumb class="size-4 bg-ink-2 transition-transform duration-(--dur-micro) data-checked:translate-x-5 data-checked:bg-accent-ink" />
      </Toggle.Control>
    </Toggle>
  );
}

function BatchStatus(props: { done: number; total: number; onCancel: () => void }) {
  return (
    <div class="flex items-center justify-between gap-3 border border-rule bg-paper px-4 py-2" role="status">
      <span class="text-sm tabular-nums text-ink">
        Batch running: {props.done} of {props.total}
      </span>
      <button type="button" class="btn btn-quiet" onClick={() => props.onCancel()}>
        <Stop />
        Stop
      </button>
    </div>
  );
}

const OUTCOME_TEXT: Record<ToolTestResult["status"], string> = {
  running: "Running",
  pass: "Passed",
  partial: "Partly passed",
  fail: "Failed",
  error: "Run failed",
};

/** Outcome of the latest run of one test query. */
function TestOutcome(props: { result: ToolTestResult }) {
  const detail = () => {
    const r = props.result;
    if (r.status === "running") return null;
    if (r.status === "error") return r.run.error;
    const tool = r.called ? "tool called" : "tool not called";
    const answer = r.correct == null ? "answer not scored" : r.correct ? "verified value found" : "verified value missing";
    return `${tool}, ${answer}`;
  };
  return (
    <span class="text-sm">
      <span
        classList={{
          "font-semibold": true,
          "text-ink": props.result.status === "pass",
          "text-error": props.result.status === "fail" || props.result.status === "error",
          "text-muted": props.result.status === "running" || props.result.status === "partial",
        }}
      >
        {OUTCOME_TEXT[props.result.status]}
      </span>
      <Show when={detail()}>
        <span class="text-muted">: {detail()}</span>
      </Show>
    </span>
  );
}

/** Counts of the latest outcome of every test query. */
function TestSummary() {
  const counts = () => {
    const c = { pass: 0, partial: 0, fail: 0, error: 0, running: 0, none: 0 };
    for (const q of TEST_QUERIES) {
      const r = toolTestResult(q);
      c[r ? r.status : "none"] += 1;
    }
    return c;
  };
  return (
    <p class="text-sm tabular-nums text-ink-2" role="status">
      Latest results: {counts().pass} passed, {counts().partial} partly, {counts().fail + counts().error} failed
      <Show when={counts().none > 0}>, {counts().none} not run</Show>
    </p>
  );
}

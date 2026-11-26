import { For, Match, Show, Switch } from "solid-js";
import { Select } from "@kobalte/core/select";
import { RadioGroup } from "@kobalte/core/radio-group";
import { Switch as Toggle } from "@kobalte/core/switch";
import { Checkbox } from "@kobalte/core/checkbox";
import { toolsFor, type Approach, type DataSource, type ModelInfo, type ToolInfo } from "../agent";
import { PRESET_QUERIES } from "../data/queries";
import {
  APPROACH_LABELS,
  DATA_SOURCE_LABELS,
  approach,
  dataSource,
  disabledTools,
  setApproach,
  setToolEnabled,
  setDataSource,
  setWebSearch,
  webSearch,
} from "../lib/settings";
import { Check, ChevronDown, Play, Stop } from "./icons";
import { LocationBadge } from "./LocationBadge";

interface Props {
  models: ModelInfo[] | undefined;
  /** From the backend; the Tools list stays hidden while it is empty. */
  tools: ToolInfo[] | undefined;
  modelsLoading: boolean;
  modelsError: Error | null;
  onRetryModels: () => void;
  model: ModelInfo | null;
  onModelChange: (model: ModelInfo) => void;
  busy: boolean;
  batch: { done: number; total: number } | null;
  onRun: (query: string, queryId: string | null) => void;
  onRunAll: () => void;
  onCancel: () => void;
}

export function ConfigPanel(props: Props) {
  const blocked = () => props.busy || !props.model;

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
              <Select<ModelInfo>
                class="flex flex-col gap-2"
                options={models()}
                optionValue="id"
                optionTextValue="label"
                optionDisabled={(m) => m.available === false}
                value={props.model}
                onChange={(m) => m && props.onModelChange(m)}
                disallowEmptySelection
                disabled={props.busy}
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
                <Select.Label class="label">Model</Select.Label>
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
                  <Show when={props.model}>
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
            )}
          </Match>
        </Switch>

        <RadioGroup
          class="flex flex-col gap-2"
          value={approach()}
          onChange={(v) => setApproach(v as Approach)}
          disabled={props.busy}
        >
          <RadioGroup.Label class="label">Approach</RadioGroup.Label>
          <div class="grid grid-cols-2 border border-muted">
            <For each={Object.entries(APPROACH_LABELS)}>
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
        </RadioGroup>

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

        <Toggle
          class="flex items-start justify-between gap-4"
          checked={webSearch()}
          onChange={setWebSearch}
          disabled={props.busy || props.model?.location === "simulated"}
        >
          <div class="flex flex-col gap-0.5">
            <Toggle.Label class="label text-ink-2">Web search</Toggle.Label>
            <Toggle.Description class="text-sm text-muted">
              Off: answers come only from the FIA documents. On: the agent may also search the web and cite the pages.
            </Toggle.Description>
          </div>
          <Toggle.Input class="peer" />
          <Toggle.Control class="mt-0.5 inline-flex h-6 w-11 shrink-0 cursor-pointer items-center border border-muted bg-paper p-0.5 transition-colors duration-(--dur-micro) peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-(--color-focus) data-checked:border-accent data-checked:bg-accent data-disabled:cursor-not-allowed data-disabled:opacity-55">
            <Toggle.Thumb class="size-4 bg-ink-2 transition-transform duration-(--dur-micro) data-checked:translate-x-5 data-checked:bg-accent-ink" />
          </Toggle.Control>
        </Toggle>

        <Show when={toolsFor(props.tools ?? [], dataSource(), webSearch()).length > 0}>
        <fieldset class="flex flex-col gap-2" disabled={props.busy || props.model?.location === "simulated"}>
          <legend class="label mb-2">Tools</legend>
          <For each={toolsFor(props.tools ?? [], dataSource(), webSearch())}>
            {(tool) => (
              <Checkbox
                class="flex items-start gap-3"
                checked={!disabledTools().includes(tool.name)}
                onChange={(on) => setToolEnabled(tool.name, on)}
                disabled={props.busy || props.model?.location === "simulated"}
              >
                <Checkbox.Input class="peer" />
                <Checkbox.Control class="mt-0.5 inline-flex size-5 shrink-0 cursor-pointer items-center justify-center border border-muted bg-paper transition-colors duration-(--dur-micro) peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-(--color-focus) data-checked:border-accent data-checked:bg-accent data-disabled:cursor-not-allowed data-disabled:opacity-55">
                  <Checkbox.Indicator class="text-accent-ink">
                    <Check />
                  </Checkbox.Indicator>
                </Checkbox.Control>
                <div class="flex flex-col gap-0.5">
                  <Checkbox.Label class="cursor-pointer text-sm font-semibold text-ink-2">
                    {tool.label} <code class="font-normal text-muted">{tool.name}</code>
                  </Checkbox.Label>
                  <Checkbox.Description class="text-sm text-muted">{tool.description}</Checkbox.Description>
                </div>
              </Checkbox>
            )}
          </For>
        </fieldset>
        </Show>
      </section>

      <section class="flex flex-col gap-4 p-6">
        <div class="flex items-baseline justify-between gap-3">
          <h2 class="panel-head">Preset queries</h2>
          <span class="text-sm text-muted tabular-nums">{PRESET_QUERIES.length} in queries.json</span>
        </div>

        <Show
          when={props.batch}
          fallback={
            <button type="button" class="btn btn-primary" disabled={blocked()} onClick={() => props.onRunAll()}>
              <Play />
              Run all and save
            </button>
          }
        >
          {(b) => (
            <div class="flex items-center justify-between gap-3 border border-rule bg-paper px-4 py-2" role="status">
              <span class="text-sm tabular-nums text-ink">
                Batch running: {b().done} of {b().total}
              </span>
              <button type="button" class="btn btn-quiet" onClick={() => props.onCancel()}>
                <Stop />
                Stop
              </button>
            </div>
          )}
        </Show>

        <ol class="flex flex-col border-t border-rule">
          <For each={PRESET_QUERIES}>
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
    </aside>
  );
}

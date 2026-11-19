import { For, Match, Show, Switch, createSignal } from "solid-js";
import { Select } from "@kobalte/core/select";
import { RadioGroup } from "@kobalte/core/radio-group";
import { TextField } from "@kobalte/core/text-field";
import type { Approach, ModelInfo } from "../agent";
import { PRESET_QUERIES } from "../data/queries";
import { APPROACH_LABELS, approach, setApproach } from "../lib/settings";
import { Check, ChevronDown, Play, Stop } from "./icons";

interface Props {
  models: ModelInfo[] | undefined;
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
  const [draft, setDraft] = createSignal("");
  const submitDraft = (e?: Event) => {
    e?.preventDefault();
    const text = draft().trim();
    if (!text || props.busy || !props.model) return;
    props.onRun(text, null);
    setDraft("");
  };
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
                value={props.model}
                onChange={(m) => m && props.onModelChange(m)}
                disallowEmptySelection
                disabled={props.busy}
                placeholder="Pick a model"
                itemComponent={(item) => (
                  <Select.Item
                    item={item.item}
                    class="flex cursor-pointer items-start justify-between gap-3 px-3 py-2.5 text-ink-2 outline-none data-highlighted:bg-paper-3 data-highlighted:text-ink"
                  >
                    <div class="flex flex-col gap-0.5">
                      <Select.ItemLabel class="font-semibold text-ink">{item.item.rawValue.label}</Select.ItemLabel>
                      <Select.ItemDescription class="text-sm text-muted">
                        {item.item.rawValue.description}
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
                  <Select.Value<ModelInfo> class="truncate">{(s) => s.selectedOption()?.label}</Select.Value>
                  <Select.Icon class="text-muted">
                    <ChevronDown />
                  </Select.Icon>
                </Select.Trigger>
                <Select.Description class="text-sm text-muted">
                  <Show when={props.model}>
                    {(m) => (
                      <>
                        Provider: {m().provider}
                        <Show when={m().provider === "mock"}>, simulated data</Show>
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
      </section>

      <section class="flex flex-col gap-3 border-b border-rule p-6">
        <form class="flex flex-col gap-3" onSubmit={submitDraft}>
          <TextField class="flex flex-col gap-2" value={draft()} onChange={setDraft}>
            <TextField.Label class="panel-head">Free query</TextField.Label>
            <TextField.TextArea
              class="field min-h-24 resize-y px-3 py-2.5"
              name="query"
              autocomplete="off"
              rows={3}
              placeholder="E.g. how many floor upgrades did Williams bring in 2025?"
              onKeyDown={(e: KeyboardEvent) => {
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submitDraft(e);
              }}
            />
            <TextField.Description class="text-sm text-muted">Ctrl+Enter to send.</TextField.Description>
          </TextField>
          <button type="submit" class="btn btn-secondary self-start" disabled={blocked() || !draft().trim()}>
            Send query
          </button>
        </form>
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

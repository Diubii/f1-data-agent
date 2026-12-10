import { AlertDialog } from "@kobalte/core/alert-dialog";
import { Match, Show, Switch, createSignal } from "solid-js";
import { clearRuns, downloadExport, parseExport, replaceRuns, runs, type RunRecord } from "../store/runs";
import type { ToolInfo } from "../agent";
import { Check, Download, Upload } from "./icons";

/** What the import dialog is showing: the runs read from a file, or why the file was refused. */
type ImportState =
  | { kind: "confirm"; fileName: string; runs: RunRecord[] }
  | { kind: "error"; fileName: string; message: string };

const plural = (n: number) => `${n} ${n === 1 ? "run" : "runs"}`;

export function AppHeader(props: { busy: boolean; tools: readonly ToolInfo[] }) {
  const finished = () => runs.filter((r) => r.status !== "running").length;
  const [confirming, setConfirming] = createSignal(false);
  const [importing, setImporting] = createSignal<ImportState | null>(null);
  const [exported, setExported] = createSignal(false);
  let fileInput: HTMLInputElement | undefined;
  const importError = () => {
    const s = importing();
    return s?.kind === "error" ? s : undefined;
  };
  const importConfirm = () => {
    const s = importing();
    return s?.kind === "confirm" ? s : undefined;
  };

  async function readFile(file: File) {
    try {
      const imported = parseExport(await file.text());
      // With no history to lose there is nothing to warn about.
      if (finished() === 0) replaceRuns(imported);
      else {
        setExported(false);
        setImporting({ kind: "confirm", fileName: file.name, runs: imported });
      }
    } catch (e) {
      setImporting({ kind: "error", fileName: file.name, message: e instanceof Error ? e.message : String(e) });
    }
  }

  return (
    <header class="flex h-16 shrink-0 items-center justify-between gap-6 border-b-4 border-ink px-8">
      <div class="flex min-w-0 items-baseline gap-4">
        <h1 class="font-display text-2xl leading-none whitespace-nowrap">
          <span class="text-accent-text">F1</span> Upgrade Agent
        </h1>
      </div>

      <div class="flex items-center gap-2">
        <input
          ref={fileInput}
          type="file"
          accept="application/json,.json"
          class="hidden"
          onChange={(e) => {
            const file = e.currentTarget.files?.[0];
            // Reset so picking the same file again still fires a change.
            e.currentTarget.value = "";
            if (file) void readFile(file);
          }}
        />
        <button
          type="button"
          class="btn btn-secondary"
          disabled={props.busy}
          onClick={() => fileInput?.click()}
          title="Replace the history with the runs of an exported JSON file"
        >
          <Upload />
          Import JSON
        </button>

        <button
          type="button"
          class="btn btn-secondary"
          disabled={finished() === 0}
          onClick={() => downloadExport(props.tools)}
          title="Download every run as a JSON file"
        >
          <Download />
          Export JSON
        </button>

        <AlertDialog open={importing() !== null} onOpenChange={(open) => !open && setImporting(null)}>
          <AlertDialog.Portal>
            <AlertDialog.Overlay class="fixed inset-0 z-(--z-modal) bg-paper/80" />
            <div class="fixed inset-0 z-(--z-modal) grid place-items-center p-4">
              <AlertDialog.Content class="flex w-full max-w-md flex-col gap-4 border border-ink-2 bg-paper-2 p-8">
                <Switch>
                  <Match when={importError()}>
                    {(state) => (
                      <>
                        <AlertDialog.Title class="font-display text-2xl uppercase leading-none text-ink">
                          Cannot import
                        </AlertDialog.Title>
                        <AlertDialog.Description class="text-ink-2">
                          <span class="break-all">{state().fileName}</span>: {state().message} The history was not
                          changed.
                        </AlertDialog.Description>
                        <div class="flex justify-end gap-2 pt-2">
                          <button type="button" class="btn btn-secondary" onClick={() => setImporting(null)}>
                            Close
                          </button>
                        </div>
                      </>
                    )}
                  </Match>
                  <Match when={importConfirm()}>
                    {(state) => (
                      <>
                        <AlertDialog.Title class="font-display text-2xl uppercase leading-none text-ink">
                          Replace the history?
                        </AlertDialog.Title>
                        <AlertDialog.Description class="text-ink-2">
                          Imports {plural(state().runs.length)} from <span class="break-all">{state().fileName}</span>{" "}
                          and deletes the {plural(finished())} now in the browser. If you need them, export them to
                          JSON first.
                        </AlertDialog.Description>
                        <div class="flex flex-wrap justify-end gap-2 pt-2">
                          <button type="button" class="btn btn-quiet" onClick={() => setImporting(null)}>
                            Cancel
                          </button>
                          <button
                            type="button"
                            class="btn btn-secondary"
                            onClick={() => {
                              downloadExport(props.tools);
                              setExported(true);
                            }}
                          >
                            <Show when={exported()} fallback={<Download />}>
                              <Check />
                            </Show>
                            {exported() ? "Exported" : "Export first"}
                          </button>
                          <button
                            type="button"
                            class="btn btn-primary"
                            onClick={() => {
                              replaceRuns(state().runs);
                              setImporting(null);
                            }}
                          >
                            Replace history
                          </button>
                        </div>
                      </>
                    )}
                  </Match>
                </Switch>
              </AlertDialog.Content>
            </div>
          </AlertDialog.Portal>
        </AlertDialog>

        <AlertDialog open={confirming()} onOpenChange={setConfirming}>
          <AlertDialog.Trigger class="btn btn-quiet" disabled={finished() === 0 || props.busy}>
            Clear
          </AlertDialog.Trigger>
          <AlertDialog.Portal>
            <AlertDialog.Overlay class="fixed inset-0 z-(--z-modal) bg-paper/80" />
            <div class="fixed inset-0 z-(--z-modal) grid place-items-center p-4">
              <AlertDialog.Content class="flex w-full max-w-md flex-col gap-4 border border-ink-2 bg-paper-2 p-8">
                <AlertDialog.Title class="font-display text-2xl uppercase leading-none text-ink">
                  Clear the history?
                </AlertDialog.Title>
                <AlertDialog.Description class="text-ink-2">
                  Deletes {finished()} {finished() === 1 ? "run" : "runs"} from the browser.
                  <Show when={finished() > 0}> If you need them, export them to JSON first.</Show>
                </AlertDialog.Description>
                <div class="flex justify-end gap-2 pt-2">
                  <button type="button" class="btn btn-quiet" onClick={() => setConfirming(false)}>
                    Cancel
                  </button>
                  <button
                    type="button"
                    class="btn btn-primary"
                    onClick={() => {
                      clearRuns();
                      setConfirming(false);
                    }}
                  >
                    Clear history
                  </button>
                </div>
              </AlertDialog.Content>
            </div>
          </AlertDialog.Portal>
        </AlertDialog>
      </div>
    </header>
  );
}

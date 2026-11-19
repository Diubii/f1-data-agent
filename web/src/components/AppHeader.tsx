import { AlertDialog } from "@kobalte/core/alert-dialog";
import { Show, createSignal } from "solid-js";
import { clearRuns, downloadExport, runs } from "../store/runs";
import { Download } from "./icons";

export function AppHeader(props: { busy: boolean }) {
  const finished = () => runs.filter((r) => r.status !== "running").length;
  const [confirming, setConfirming] = createSignal(false);

  return (
    <header class="flex h-16 shrink-0 items-center justify-between gap-6 border-b-4 border-ink px-8">
      <div class="flex min-w-0 items-baseline gap-4">
        <h1 class="font-display text-2xl leading-none whitespace-nowrap">
          <span class="text-accent-text">F1</span> Upgrade Agent
        </h1>
        <p class="hidden truncate text-sm text-muted md:block">Test bench for 2024, 2025 and 2026 upgrades</p>
      </div>

      <div class="flex items-center gap-2">
        <button
          type="button"
          class="btn btn-secondary"
          disabled={finished() === 0}
          onClick={downloadExport}
          title="Download every run as a JSON file"
        >
          <Download />
          Export JSON
        </button>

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

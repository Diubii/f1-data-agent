import { createSignal } from "solid-js";
import { TextField } from "@kobalte/core/text-field";
import type { ModelInfo } from "../agent";
import { dataSource, evaluate, evaluationSuite, raceData, webSearch } from "../lib/settings";
import { Send } from "./icons";

interface Props {
  model: ModelInfo | null;
  busy: boolean;
  onSend: (query: string) => void;
}

/** Chat-style free query box, pinned under the run record. */
export function ChatComposer(props: Props) {
  const [draft, setDraft] = createSignal("");
  const blocked = () => props.busy || !props.model;

  const send = (e?: Event) => {
    e?.preventDefault();
    const text = draft().trim();
    if (!text || blocked()) return;
    props.onSend(text);
    setDraft("");
  };

  return (
    <form class="border-t border-rule bg-paper-2 px-8 py-4" onSubmit={send}>
      <TextField class="flex flex-col gap-2" value={draft()} onChange={setDraft}>
        <TextField.Label class="visually-hidden">Free query</TextField.Label>
        <div class="flex items-end gap-2">
          <TextField.TextArea
            class="field composer max-h-48 min-h-10 flex-1 resize-none px-3 py-[7px] leading-6"
            name="query"
            autocomplete="off"
            rows={1}
            placeholder="Ask the agent, e.g. how many floor upgrades did Williams bring in 2025?"
            onKeyDown={(e: KeyboardEvent) => {
              if (e.key === "Enter" && !e.shiftKey && !e.isComposing) send(e);
            }}
          />
          <button type="submit" class="btn btn-secondary" disabled={blocked() || !draft().trim()}>
            <Send />
            Send
          </button>
        </div>
        <TextField.Description class="text-sm text-muted">
          {props.model
            ? `${props.model.label}${dataSource() === "json" ? ", extracted JSON" : ""}${webSearch() ? ", web search on" : ""}${raceData() ? ", race data on" : ""}${evaluate() ? (evaluationSuite() === "judge" ? ", judged by the LLM judge after answering" : ", judged with RAGAS and the LLM judge after answering") : ""}. `
            : ""}
          Enter to send, Shift+Enter for a new line.
        </TextField.Description>
      </TextField>
    </form>
  );
}

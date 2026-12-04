import { createSignal } from "solid-js";
import { createStore, produce } from "solid-js/store";
import type { AgentStreamEvent, RetryNotice, StreamedToolCall } from "../agent";

/**
 * What a running run has streamed so far. Kept in memory only, never in localStorage: when the run
 * ends, the saved record (reasoning, answer, tool output) replaces it.
 */
export interface LiveToolCall extends StreamedToolCall {
  /** Missing while the tool is still running. */
  output?: string;
}

export interface LiveTurn {
  thinking: string;
  text: string;
  toolCalls: LiveToolCall[];
  /** The provider refused this model call and it was sent again, once per notice. */
  retries: RetryNotice[];
  /** The model call is over: its text and tool calls are final. */
  done: boolean;
}

const [live, setLive] = createStore<Record<string, LiveTurn[]>>({});
/** Bumped on every event: lets the output panel follow the stream. */
const [liveVersion, setLiveVersion] = createSignal(0);

export { live, liveVersion };

const newTurn = (): LiveTurn => ({ thinking: "", text: "", toolCalls: [], retries: [], done: false });

export function applyEvent(runId: string, event: AgentStreamEvent) {
  setLive(
    produce((all) => {
      const turns = (all[runId] ??= []);
      if (event.type === "tool_result") {
        for (const turn of [...turns].reverse()) {
          const call = turn.toolCalls.find((c) => c.id === event.id && c.output === undefined);
          if (call) {
            call.output = event.output;
            return;
          }
        }
        return;
      }
      let turn = turns.at(-1);
      if (!turn || turn.done) {
        turn = newTurn();
        turns.push(turn);
      }
      if (event.type === "retry") {
        turn.retries.push({
          attempt: event.attempt,
          attempts: event.attempts,
          delaySeconds: event.delaySeconds,
          reason: event.reason,
        });
      } else if (event.type === "thinking") turn.thinking += event.text;
      else if (event.type === "text") turn.text += event.text;
      else {
        // Authoritative full values: they also cover providers that send the whole reply at once.
        if (event.text) turn.text = event.text;
        if (event.thinking) turn.thinking = event.thinking;
        turn.toolCalls = event.toolCalls.map((c) => ({ ...c }));
        turn.done = true;
      }
    }),
  );
  setLiveVersion((v) => v + 1);
}

export function clearLive(runId: string) {
  setLive(produce((all) => void delete all[runId]));
}

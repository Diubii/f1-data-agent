import { createSignal } from "solid-js";
import { createStore, produce } from "solid-js/store";
import type { AgentStreamEvent, EvaluationStreamEvent, RetryNotice, StreamedToolCall } from "../agent";

/**
 * What a running run has streamed so far. Kept in memory only, never in localStorage: when the run
 * ends, the saved record (reasoning, answer, tool output) replaces it.
 */
export interface LiveToolCall extends StreamedToolCall {
  /** Missing while the tool is still running. */
  output?: string;
}

/** A retry notice and when it arrived (ms), for the "retrying in N" countdown. */
export interface LiveRetry extends RetryNotice {
  at: number;
}

export interface LiveTurn {
  thinking: string;
  text: string;
  toolCalls: LiveToolCall[];
  /** The provider refused this model call and it was sent again, once per notice. */
  retries: LiveRetry[];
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
          delaySeconds: event.delaySeconds,
          reason: event.reason,
          at: Date.now(),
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

/** Scores of a running evaluation whose model call a busy provider refused, by metric: the latest retry. */
const [liveEvaluation, setLiveEvaluation] = createStore<Record<string, Record<string, LiveRetry>>>({});

export { liveEvaluation };

export function applyEvaluationEvent(runId: string, event: EvaluationStreamEvent) {
  setLiveEvaluation(
    produce((all) => {
      const busy = (all[runId] ??= {});
      if (event.type === "retry") {
        busy[event.metric] = { attempt: event.attempt, delaySeconds: event.delaySeconds, reason: event.reason, at: Date.now() };
      } else delete busy[event.metric];
    }),
  );
}

export function clearLiveEvaluation(runId: string) {
  setLiveEvaluation(produce((all) => void delete all[runId]));
}

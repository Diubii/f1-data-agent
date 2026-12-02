import { createSignal } from "solid-js";

/**
 * Model, judge and toggles live in the query string (?model=…&judge=…&web=on&eval=off),
 * so a link reopens the same setup. When TanStack Router arrives
 * (charts page) they become typed search params of the route.
 */

const params = new URLSearchParams(location.search);

function writeParam(key: string, value: string | null) {
  const next = new URLSearchParams(location.search);
  if (value) next.set(key, value);
  else next.delete(key);
  const qs = next.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

const [modelId, setModelIdSignal] = createSignal<string | null>(params.get("model"));
const [judgeModelId, setJudgeModelIdSignal] = createSignal<string | null>(params.get("judge"));
// On by default: every answer is judged once it is written.
const [evaluate, setEvaluateSignal] = createSignal<boolean>(params.get("eval") !== "off");

const [webSearch, setWebSearchSignal] = createSignal<boolean>(params.get("web") === "on");

export { modelId, judgeModelId, webSearch, evaluate };

export function setWebSearch(value: boolean) {
  setWebSearchSignal(value);
  writeParam("web", value ? "on" : null);
}

export function setModelId(id: string) {
  setModelIdSignal(id);
  writeParam("model", id);
}

export function setJudgeModelId(id: string) {
  setJudgeModelIdSignal(id);
  writeParam("judge", id);
}

export function setEvaluate(value: boolean) {
  setEvaluateSignal(value);
  writeParam("eval", value ? null : "off");
}

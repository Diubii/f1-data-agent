import { createSignal } from "solid-js";
import type { DataSource } from "../agent";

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

const [dataSource, setDataSourceSignal] = createSignal<DataSource>(params.get("source") === "json" ? "json" : "pdf");

const [disabledTools, setDisabledToolsSignal] = createSignal<string[]>(
  (params.get("off") ?? "").split(",").filter(Boolean),
);

export { modelId, judgeModelId, webSearch, evaluate, dataSource, disabledTools };

/** Switches one tool on or off; kept in the query string as `?off=name,name`. */
export function setToolEnabled(name: string, enabled: boolean) {
  const next = disabledTools().filter((n) => n !== name);
  if (!enabled) next.push(name);
  next.sort();
  setDisabledToolsSignal(next);
  writeParam("off", next.join(",") || null);
}

export function setDataSource(value: DataSource) {
  setDataSourceSignal(value);
  writeParam("source", value === "pdf" ? null : value);
}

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

export const DATA_SOURCE_LABELS: Record<DataSource, string> = {
  pdf: "PDF documents",
  json: "Extracted JSON",
};

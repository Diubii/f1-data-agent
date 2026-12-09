import { createSignal } from "solid-js";
import type { DataSource, EvaluationSuite } from "../agent";
import { DEFAULT_QUERY_SET_ID, PRESET_QUERY_SETS } from "../data/queries";

/**
 * Model, judge and toggles live in the query string (?model=…&judge=…&web=on&race=on&eval=off&suite=judge),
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
// RAGAS and the LLM judge by default; `?suite=judge` runs the LLM judge alone.
const [evaluationSuite, setEvaluationSuiteSignal] = createSignal<EvaluationSuite>(
  params.get("suite") === "judge" ? "judge" : "full",
);

const [webSearch, setWebSearchSignal] = createSignal<boolean>(params.get("web") === "on");

const [raceData, setRaceDataSignal] = createSignal<boolean>(params.get("race") === "on");

const [dataSource, setDataSourceSignal] = createSignal<DataSource>(params.get("source") === "json" ? "json" : "pdf");

const [disabledTools, setDisabledToolsSignal] = createSignal<string[]>(
  (params.get("off") ?? "").split(",").filter(Boolean),
);

const requestedQuerySet = params.get("queries");
const [querySetId, setQuerySetIdSignal] = createSignal<string>(
  requestedQuerySet && PRESET_QUERY_SETS.some((s) => s.id === requestedQuerySet)
    ? requestedQuerySet
    : DEFAULT_QUERY_SET_ID,
);

export { modelId, judgeModelId, webSearch, raceData, evaluate, evaluationSuite, dataSource, disabledTools, querySetId };

/** Switches one tool on or off; kept in the query string as `?off=name,name`. */
export function setToolEnabled(name: string, enabled: boolean) {
  setToolsEnabled([name], enabled);
}

/** Switches several tools on or off at once (a whole category of the Tools list). */
export function setToolsEnabled(names: string[], enabled: boolean) {
  const next = disabledTools().filter((n) => !names.includes(n));
  if (!enabled) next.push(...names);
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

export function setRaceData(value: boolean) {
  setRaceDataSignal(value);
  writeParam("race", value ? "on" : null);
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

export function setEvaluationSuite(value: EvaluationSuite) {
  setEvaluationSuiteSignal(value);
  writeParam("suite", value === "full" ? null : value);
}

export function setQuerySetId(id: string) {
  setQuerySetIdSignal(id);
  writeParam("queries", id === DEFAULT_QUERY_SET_ID ? null : id);
}

export const EVALUATION_SUITE_LABELS: Record<EvaluationSuite, string> = {
  judge: "LLM judge",
  full: "RAGAS + LLM judge",
};

export const DATA_SOURCE_LABELS: Record<DataSource, string> = {
  pdf: "PDF documents",
  json: "Extracted JSON",
};

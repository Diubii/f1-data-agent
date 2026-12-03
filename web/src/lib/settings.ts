import { createSignal } from "solid-js";
import type { Approach, DataSource } from "../agent";

/**
 * Model and approach live in the query string (?model=…&approach=…),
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
const [approach, setApproachSignal] = createSignal<Approach>(
  params.get("approach") === "validated" ? "validated" : "direct",
);

const [webSearch, setWebSearchSignal] = createSignal<boolean>(params.get("web") === "on");

const [dataSource, setDataSourceSignal] = createSignal<DataSource>(params.get("source") === "json" ? "json" : "pdf");

const [disabledTools, setDisabledToolsSignal] = createSignal<string[]>(
  (params.get("off") ?? "").split(",").filter(Boolean),
);

export { modelId, approach, webSearch, dataSource, disabledTools };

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

export function setApproach(value: Approach) {
  setApproachSignal(value);
  writeParam("approach", value === "direct" ? null : value);
}

export const APPROACH_LABELS: Record<Approach, string> = {
  direct: "Direct query",
  validated: "With validation",
};

export const DATA_SOURCE_LABELS: Record<DataSource, string> = {
  pdf: "PDF documents",
  json: "Extracted JSON",
};

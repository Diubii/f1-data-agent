import { createSignal } from "solid-js";
import type { Approach } from "../agent";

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

export { modelId, approach };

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

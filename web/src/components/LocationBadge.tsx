import type { ModelLocation } from "../agent";

const LABELS: Record<ModelLocation, string> = {
  remote: "Remote",
  local: "Local",
  simulated: "Mock",
};

const STYLES: Record<ModelLocation, string> = {
  remote: "border-ink bg-ink text-paper",
  local: "border-ink-2 text-ink",
  simulated: "border-rule text-muted",
};

/** Tells where a model runs: a provider's API (remote), this machine (local) or the mock. */
export function LocationBadge(props: { location: ModelLocation }) {
  return (
    <span
      class={`inline-flex shrink-0 items-center border px-1.5 py-0.5 text-xs font-semibold leading-none ${STYLES[props.location]}`}
      title={props.location === "remote" ? "Runs on the provider’s API" : props.location === "local" ? "Runs on this machine" : "Simulated model"}
    >
      {LABELS[props.location]}
    </span>
  );
}

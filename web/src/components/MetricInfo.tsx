import { Popover } from "@kobalte/core/popover";
import type { MetricDefinition } from "../metrics/definitions";
import { Info } from "./icons";

/** An info button next to a metric's label: opens what the metric measures, on click, tap or keyboard. */
export function MetricInfo(props: { metric: MetricDefinition }) {
  return (
    <Popover gutter={6} placement="bottom-start">
      <Popover.Trigger
        class="inline-flex size-5 shrink-0 cursor-pointer items-center justify-center text-muted outline-offset-2 hover:text-ink data-[expanded]:text-ink"
        aria-label={`What ${props.metric.label} means`}
      >
        <Info class="size-3.5" />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content class="z-50 max-w-72 border border-rule bg-paper-2 px-3 py-2 text-sm leading-relaxed text-ink outline-none">
          <Popover.Title class="font-semibold">{props.metric.label}</Popover.Title>
          <Popover.Description class="mt-1 text-ink-2">{props.metric.description}</Popover.Description>
        </Popover.Content>
      </Popover.Portal>
    </Popover>
  );
}

import { createMemo } from "solid-js";
import DOMPurify from "dompurify";
import { marked } from "marked";

interface Props {
  text: string;
  class?: string;
}

/**
 * Renders model output as Markdown (GFM: tables, lists, code).
 * The text comes from an LLM, so the HTML is always sanitised before it reaches the DOM.
 */
export function Markdown(props: Props) {
  const html = createMemo(() => {
    const raw = marked.parse(props.text, { gfm: true, breaks: true, async: false });
    return DOMPurify.sanitize(raw, { USE_PROFILES: { html: true } });
  });
  // eslint-disable-next-line solid/no-innerhtml -- sanitised by DOMPurify above
  return <div class={`prose ${props.class ?? ""}`} innerHTML={html()} />;
}

import { createSignal, onCleanup, onMount, Show, type JSX } from "solid-js";

interface Props {
  left: JSX.Element;
  right: JSX.Element;
  /** localStorage key that remembers the width across sessions. */
  storageKey: string;
  defaultLeft?: number;
  minLeft?: number;
  minRight?: number;
}

const HANDLE = 12;
const STEP = 16;

/**
 * Two panels with a draggable divider (mouse, touch, keyboard).
 * Below 60rem the panels stack and the divider goes away.
 */
export function ResizableSplit(props: Props) {
  const minLeft = () => props.minLeft ?? 300;
  const minRight = () => props.minRight ?? 420;
  const defaultLeft = () => props.defaultLeft ?? 400;

  // The key is read once on mount: it is a configuration constant.
  // eslint-disable-next-line solid/reactivity
  const stored = Number(localStorage.getItem(props.storageKey));
  const [width, setWidth] = createSignal(stored > 0 ? stored : defaultLeft());
  const [dragging, setDragging] = createSignal(false);
  const [stacked, setStacked] = createSignal(false);
  let container!: HTMLDivElement;

  const maxLeft = () => Math.max(minLeft(), container.clientWidth - minRight() - HANDLE);
  const clamp = (w: number) => Math.round(Math.min(maxLeft(), Math.max(minLeft(), w)));
  const commit = (w: number) => {
    setWidth(clamp(w));
    localStorage.setItem(props.storageKey, String(width()));
  };

  onMount(() => {
    const media = matchMedia("(max-width: 60rem)");
    const sync = () => setStacked(media.matches);
    sync();
    media.addEventListener("change", sync);
    const observer = new ResizeObserver(() => setWidth((w) => clamp(w)));
    observer.observe(container);
    onCleanup(() => {
      media.removeEventListener("change", sync);
      observer.disconnect();
    });
  });

  const onPointerDown = (e: PointerEvent) => {
    if (e.button !== 0) return;
    const handle = e.currentTarget as HTMLElement;
    handle.setPointerCapture(e.pointerId);
    setDragging(true);
    document.documentElement.dataset.resizing = "";
    e.preventDefault();
  };

  const onPointerMove = (e: PointerEvent) => {
    if (!dragging()) return;
    setWidth(clamp(e.clientX - container.getBoundingClientRect().left - HANDLE / 2));
  };

  const onPointerUp = () => {
    if (!dragging()) return;
    setDragging(false);
    delete document.documentElement.dataset.resizing;
    commit(width());
  };

  const onKeyDown = (e: KeyboardEvent) => {
    const step = e.shiftKey ? STEP * 4 : STEP;
    const next: Record<string, number> = {
      ArrowLeft: width() - step,
      ArrowRight: width() + step,
      Home: minLeft(),
      End: maxLeft(),
    };
    if (e.key in next) {
      e.preventDefault();
      commit(next[e.key]);
    }
  };

  return (
    <div
      ref={container}
      class="grid min-h-0 flex-1"
      style={{
        "grid-template-columns": stacked() ? "minmax(0, 1fr)" : `${width()}px ${HANDLE}px minmax(0, 1fr)`,
      }}
    >
      {props.left}
      <Show when={!stacked()}>
        <div
          class="splitter"
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize panels"
          aria-valuemin={minLeft()}
          aria-valuemax={container ? maxLeft() : undefined}
          aria-valuenow={width()}
          tabindex="0"
          data-dragging={dragging() ? "" : undefined}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onDblClick={() => commit(defaultLeft())}
          onKeyDown={onKeyDown}
          title="Drag to resize, double-click to reset"
        />
      </Show>
      {props.right}
    </div>
  );
}

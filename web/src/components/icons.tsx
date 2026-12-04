import type { JSX } from "solid-js";

type IconProps = JSX.SvgSVGAttributes<SVGSVGElement>;

const base = {
  width: 16,
  height: 16,
  viewBox: "0 0 16 16",
  fill: "none",
  stroke: "currentColor",
  "stroke-width": 1.5,
  "stroke-linecap": "square",
  "aria-hidden": true,
} as const;

export const ChevronRight = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M6 3.5 10.5 8 6 12.5" />
  </svg>
);

export const ChevronDown = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M3.5 6 8 10.5 12.5 6" />
  </svg>
);

export const Check = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M3 8.5 6.5 12 13 4.5" />
  </svg>
);

export const Download = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M8 2.5v8M4.5 7 8 10.5 11.5 7M2.5 13.5h11" />
  </svg>
);

export const Upload = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M8 10.5v-8M4.5 6 8 2.5 11.5 6M2.5 13.5h11" />
  </svg>
);

export const Play = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M4.5 3v10L12.5 8z" fill="currentColor" stroke="none" />
  </svg>
);

export const Stop = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M4 4h8v8H4z" fill="currentColor" stroke="none" />
  </svg>
);

export const Send = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M2.5 8h10M9 4.5 12.5 8 9 11.5" />
  </svg>
);

export const Info = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <circle cx="8" cy="8" r="6.25" />
    <path d="M8 7v4.5M8 4.5v.5" />
  </svg>
);

export const Minus = (p: IconProps) => (
  <svg {...base} {...p} aria-hidden="true">
    <path d="M3.5 8h9" />
  </svg>
);

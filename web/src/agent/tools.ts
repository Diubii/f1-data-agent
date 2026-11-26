import type { DataSource } from "./types";

/** The agent's tools, mirrored from `agent/f1agent/tools.py` and `json_tools.py`. Names must match the backend. */
export type ToolGroup = DataSource | "web";

export interface ToolInfo {
  name: string;
  label: string;
  description: string;
  group: ToolGroup;
}

export const TOOLS: readonly ToolInfo[] = [
  { name: "list_documents", label: "List documents", description: "Lists the FIA PDFs by season and Grand Prix.", group: "pdf" },
  { name: "read_document", label: "Read document", description: "Reads a PDF page by page.", group: "pdf" },
  { name: "list_events", label: "List events", description: "Lists the Grand Prix in the extracted data.", group: "json" },
  { name: "query_updates", label: "Query updates", description: "Filters updates and returns totals and breakdowns.", group: "json" },
  { name: "read_event", label: "Read event", description: "Reads the full declarations of one Grand Prix.", group: "json" },
  { name: "web_search", label: "Web search", description: "Searches the web.", group: "web" },
  { name: "read_web_page", label: "Read web page", description: "Opens a web page or PDF found online.", group: "web" },
];

/** Tools a run can use with this data source and web setting, before the user's switches. */
export function toolsFor(dataSource: DataSource, webSearch: boolean): ToolInfo[] {
  return TOOLS.filter((t) => t.group === dataSource || (webSearch && t.group === "web"));
}

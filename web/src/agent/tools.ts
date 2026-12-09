import type { DataSource, ToolInfo } from "./types";

/** Tools a run can use with this data source and web setting, before the user's switches. */
export function toolsFor(
  tools: readonly ToolInfo[],
  dataSource: DataSource,
  webSearch: boolean,
  raceData: boolean,
): ToolInfo[] {
  return tools.filter(
    (t) => t.group === dataSource || t.group === "math" || (webSearch && t.group === "web") || (raceData && t.group === "openf1"),
  );
}

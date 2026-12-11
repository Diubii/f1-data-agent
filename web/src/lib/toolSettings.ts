import type { ToolInfo } from "../agent/types";
import { toolsFor } from "../agent/tools";
import type { RunSettings } from "./runner";

/**
 * Enable the tool under test and the settings it needs. The web search test also reads the PDF it finds.
 * A math test runs on the JSON data source with its tools on, since the math tools need figures to work on.
 * The mul test also has div, since its percentage takes a division first.
 * Null when the backend catalogue does not contain a required tool.
 */
export function settingsForTool(tool: string | undefined, tools: readonly ToolInfo[]): RunSettings | null {
  const info = tools.find((t) => t.name === tool);
  if (!info || (info.name === "web_search" && !tools.some((t) => t.name === "read_web_page"))) return null;
  const dataSource = info.group === "json" || info.group === "math" ? "json" : "pdf";
  const webSearch = info.group === "web";
  const raceData = info.group === "openf1";
  const allowed = new Set([info.name]);
  if (info.name === "web_search") allowed.add("read_web_page");
  if (info.name === "mul") allowed.add("div");
  if (info.group === "math") for (const t of tools) if (t.group === "json") allowed.add(t.name);
  return {
    dataSource,
    webSearch,
    raceData,
    disabledTools: toolsFor(tools, dataSource, webSearch, raceData).filter((t) => !allowed.has(t.name)).map((t) => t.name),
  };
}

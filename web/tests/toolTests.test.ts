import { expect, test } from "bun:test";
import type { ToolGroup, ToolInfo } from "../src/agent";
import { toolsFor } from "../src/agent/tools";
import { settingsForTool } from "../src/lib/toolTests";

function tool(name: string, group: ToolGroup): ToolInfo {
  return { name, group, label: name, description: "" };
}

const catalogue = [
  tool("list_documents", "pdf"),
  tool("read_document", "pdf"),
  tool("query_updates", "json"),
  tool("read_event", "json"),
  tool("web_search", "web"),
  tool("read_web_page", "web"),
  tool("pit_stops", "openf1"),
  tool("tyre_stints", "openf1"),
];

test("each tool test keeps its tool and any required helper", () => {
  for (const { name } of catalogue) {
    const settings = settingsForTool(name, catalogue);
    if (!settings) throw new Error(`Missing settings for ${name}`);
    const active = toolsFor(catalogue, settings.dataSource, settings.webSearch, settings.raceData)
      .filter((entry) => !settings.disabledTools.includes(entry.name))
      .map((entry) => entry.name);
    expect(active).toEqual(name === "web_search" ? ["web_search", "read_web_page"] : [name]);
  }
});

test("tool tests require their tools in the backend catalogue", () => {
  expect(settingsForTool("pit_stops", [])).toBeNull();
  expect(settingsForTool("web_search", [tool("web_search", "web")])).toBeNull();
});

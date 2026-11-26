import { createHttpAgentClient } from "./httpClient";
import { createMockAgentClient } from "./mockClient";
import type { AgentClient } from "./types";

/**
 * The single place where the agent implementation is chosen.
 * With VITE_AGENT_URL set (in the .env at the repo root) the dashboard talks to the
 * Python backend in `agent/`; without it, it falls back to the mock.
 */
const agentUrl = import.meta.env.VITE_AGENT_URL as string | undefined;

export const agentClient: AgentClient = agentUrl ? createHttpAgentClient(agentUrl) : createMockAgentClient();

export type * from "./types";
export { TOOLS, toolsFor, type ToolInfo } from "./tools";

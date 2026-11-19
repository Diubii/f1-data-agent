import { createMockAgentClient } from "./mockClient";
import type { AgentClient } from "./types";

/**
 * The single place where the agent implementation is chosen.
 * The model branch replaces this line with the real client
 * (e.g. `createHttpAgentClient(import.meta.env.VITE_AGENT_URL)`).
 */
export const agentClient: AgentClient = createMockAgentClient();

export type * from "./types";

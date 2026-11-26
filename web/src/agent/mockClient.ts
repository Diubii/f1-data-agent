import modelsFile from "../data/models.json";
import type { AgentClient, AgentRequest, AgentResponse, AgentStep, ModelInfo } from "./types";

/**
 * Fake agent. It holds no real F1 data and never invents numbers:
 * it returns placeholder steps and a placeholder answer after a simulated delay,
 * so the UI, persistence and metrics can be exercised end to end.
 *
 * To try the error state, include `[error]` in the query text.
 */

interface MockModel extends Omit<ModelInfo, "location"> {
  latencyMs: [number, number];
}

const MODELS = modelsFile.models as MockModel[];

function hash(text: string): number {
  let h = 2166136261;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** Rough estimate: about 4 characters per token. */
const estimateTokens = (text: string) => Math.ceil(text.length / 4);

function wait(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) return reject(new DOMException("Run aborted", "AbortError"));
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("Run aborted", "AbortError"));
      },
      { once: true },
    );
  });
}

function seasonsIn(query: string): number[] {
  const found = query.match(/20(24|25|26)/g) ?? [];
  return [...new Set(found.map(Number))];
}

function buildSteps(req: AgentRequest, deliberate: boolean): AgentStep[] {
  const seasons = seasonsIn(req.query);
  const seasonFilter = seasons.length ? `season IN (${seasons.join(", ")})` : "season IN (2024, 2025, 2026)";
  const steps: AgentStep[] = [
    {
      kind: "thought",
      title: "Interpretation",
      content: seasons.length
        ? `The question is about the ${seasons.join(" and ")} season. Looking for entities (team, Grand Prix, component) and the requested metric.`
        : "The question names no season: I consider all three (2024, 2025, 2026) and say so in the answer.",
    },
    {
      kind: "query",
      title: "SQL on the upgrades table",
      content: `SELECT team, COUNT(*) AS n_upgrade\nFROM upgrades\nWHERE ${seasonFilter}\nGROUP BY team\nORDER BY n_upgrade DESC;`,
    },
    {
      kind: "result",
      title: "Execution outcome",
      content: "Simulated result: no dataset is connected to the mock.",
    },
  ];
  if (deliberate) {
    steps.splice(1, 0, {
      kind: "thought",
      title: "Choosing the table",
      content: "Upgrades are one row per component declared in the Car Presentation Submissions document; I count rows, not documents.",
    });
  }
  if (req.approach === "validated") {
    steps.push(
      {
        kind: "validation",
        title: "Schema check",
        content: "The columns used (team, season) exist in the documented schema.",
      },
      {
        kind: "validation",
        title: "Plausibility check",
        content: "The result is not empty and each team appears at most once.",
      },
    );
  }
  return steps;
}

export function createMockAgentClient(): AgentClient {
  return {
    // The mock calls no tools, so there is nothing to switch off.
    listTools: () => Promise.resolve([]),

    async listModels() {
      await wait(250);
      return MODELS.map(({ id, label, provider, description }) => ({
        id,
        label,
        provider,
        location: "simulated" as const,
        description,
      }));
    },

    async run(req): Promise<AgentResponse> {
      const model = MODELS.find((m) => m.id === req.modelId);
      if (!model) throw new Error(`Unknown model: ${req.modelId}`);

      const [min, max] = model.latencyMs;
      const jitter = (hash(req.query + req.modelId + Date.now()) % 1000) / 1000;
      const extra = req.approach === "validated" ? 400 : 0;
      await wait(min + (max - min) * jitter + extra, req.signal);

      if (req.query.includes("[error]")) {
        throw new Error("The mock simulated a provider error (the query contains [error]).");
      }

      const deliberate = model.id === "mock-deliberate";
      const reasoning = buildSteps(req, deliberate);
      const answer =
        `Simulated answer from the mock: no model is connected yet, so there is no real figure here. ` +
        `With the real model, the question “${req.query}” would be answered with the query shown in the reasoning` +
        (req.approach === "validated" ? " and checked before answering." : ".");
      const seasons = seasonsIn(req.query);

      const systemPrompt = 1200; // fixed tokens: instructions + dataset schema
      return {
        reasoning,
        answer,
        sources: (seasons.length ? seasons : [2024, 2025, 2026]).map((s) => ({
          label: `Car Presentation Submissions ${s} (simulated reference)`,
          path: `Data/UpdateData/${s}/`,
        })),
        usage: {
          inputTokens: systemPrompt + estimateTokens(req.query) + (req.approach === "validated" ? 600 : 0),
          outputTokens: estimateTokens(reasoning.map((s) => s.content).join("\n") + answer) * (deliberate ? 3 : 1),
        },
        stepCount: reasoning.length,
        raw: { mock: true, modelId: model.id },
      };
    },
  };
}

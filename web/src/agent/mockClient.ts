import modelsFile from "../data/models.json";
import type { AgentClient, AgentRequest, AgentResponse, AgentStep, EvaluationResponse, ModelInfo } from "./types";

/**
 * Fake agent. It holds no real F1 data and never invents numbers:
 * it returns placeholder steps and a placeholder answer after a simulated delay,
 * so the UI, persistence and metrics can be exercised end to end.
 *
 * To try the error state, include `[error]` in the query text; to see a busy provider retried, `[busy]`
 * (two retries, then the answer; Stop works during the waits).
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
  return steps;
}

/** Sends `text` a few words at a time, like a model streaming its tokens. */
async function streamWords(text: string, type: "thinking" | "text", req: AgentRequest, totalMs: number) {
  if (!req.onEvent) return wait(totalMs, req.signal);
  const words = text.split(/(?<=\s)/);
  const chunks = Math.max(1, Math.ceil(words.length / 3));
  for (let i = 0; i < words.length; i += 3) {
    await wait(totalMs / chunks, req.signal);
    req.onEvent({ type, text: words.slice(i, i + 3).join("") });
  }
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
      const latency = min + (max - min) * jitter;
      await wait(latency * 0.2, req.signal);

      if (req.query.includes("[error]")) {
        throw new Error("The mock simulated a provider error (the query contains [error]).");
      }

      const deliberate = model.id === "mock-deliberate";
      const reasoning = buildSteps(req, deliberate);
      const busy = req.query.includes("[busy]");
      const retries = busy ? 2 : 0;
      for (let attempt = retries; attempt >= 1; attempt--) {
        const notice = { attempt: retries - attempt + 1, delaySeconds: 5, reason: "503 UNAVAILABLE: simulated by the mock ([busy] in the query)" };
        req.onEvent?.({ type: "retry", ...notice });
        await wait(notice.delaySeconds * 1000, req.signal);
      }
      if (retries > 0) {
        reasoning.unshift({
          kind: "validation",
          title: `Provider busy: retried ${retries} times`,
          content: "503 UNAVAILABLE: simulated by the mock ([busy] in the query). The same prompt was sent again every 5 s.",
        });
      }
      const answer =
        `Simulated answer from the mock: no model is connected yet, so there is no real figure here. ` +
        `With the real model, the question “${req.query}” would be answered with the query shown in the reasoning.`;

      // Simulated stream: thinking, one tool call with its result, then the answer. Same total latency.
      const thinking = reasoning.filter((s) => s.kind === "thought").map((s) => s.content).join("\n\n");
      const query = reasoning.find((s) => s.kind === "query");
      const result = reasoning.find((s) => s.kind === "result");
      await streamWords(thinking, "thinking", req, latency * 0.35);
      const call = { id: "mock-call-1", name: "mock_sql", args: { query: query?.content ?? "" } };
      req.onEvent?.({ type: "turn_end", text: "", thinking, toolCalls: [call] });
      await wait(latency * 0.1, req.signal);
      req.onEvent?.({ type: "tool_result", id: call.id, name: call.name, output: result?.content ?? "" });
      await streamWords(answer, "text", req, latency * 0.35);
      req.onEvent?.({ type: "turn_end", text: answer, thinking: "", toolCalls: [] });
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
          inputTokens: systemPrompt + estimateTokens(req.query),
          outputTokens: estimateTokens(reasoning.map((s) => s.content).join("\n") + answer) * (deliberate ? 3 : 1),
        },
        stepCount: reasoning.length,
        loop: {
          llmCalls: reasoning.filter((s) => s.kind === "thought").length,
          toolCalls: reasoning.filter((s) => s.kind === "query").length,
          redundantToolCalls: 0,
          stepLimitHit: false,
          retries,
        },
        contexts: [],
        raw: { mock: true, modelId: model.id },
      };
    },

    /** No judge behind the mock: every score is null, never a made-up value. */
    async evaluate(req): Promise<EvaluationResponse> {
      await wait(300, req.signal);
      const why = "the mock has no judge model: connect the backend (VITE_AGENT_URL) to evaluate";
      const suite = req.suite ?? "full";
      return {
        judgeModelId: req.judgeModelId,
        suite,
        metrics: {
          faithfulness: null,
          answerRelevancy: null,
          contextUtilization: null,
          factualCorrectness: null,
          judgeScore: null,
          judgePass: null,
        },
        judge: null,
        errors:
          suite === "judge"
            ? { judge: why }
            : { judge: why, faithfulness: why, answerRelevancy: why, contextUtilization: why, factualCorrectness: why },
        latencyMs: 300,
      };
    },
  };
}

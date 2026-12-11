/**
 * Contract between the UI and the agent. The UI talks ONLY to `AgentClient`:
 * the model branch replaces the mock by implementing this interface
 * (see `src/agent/index.ts`) without touching any component.
 */

/**
 * Answering strategy of runs saved before the in-loop validator was removed. New runs have none:
 * validation now happens after the answer is written (`AgentClient.evaluate`).
 */
export type LegacyApproach = "direct" | "validated";

/** Where the model runs: a provider's API, this machine (Ollama), or the mock. */
export type ModelLocation = "remote" | "local" | "simulated";

export interface ModelInfo {
  id: string;
  label: string;
  /** E.g. "mock", "google", "ollama". */
  provider: string;
  location: ModelLocation;
  description?: string;
  /** False when the model cannot run now (missing API key, Ollama down, model not pulled). Defaults to true. */
  available?: boolean;
  /** Why the model is unavailable, shown in the picker. */
  unavailableReason?: string | null;
}

export type AgentStepKind = "thought" | "query" | "result" | "validation";

/** One step of the agent's chain of thought / workflow. */
export interface AgentStep {
  kind: AgentStepKind;
  /** Short step title. */
  title: string;
  /** Step text. For `kind: "query"` this is the code (SQL, pandas…). */
  content: string;
}

/** Pointer to the data the answer comes from (traceability). */
export interface SourceRef {
  /** Human-readable name of the document or table. */
  label: string;
  /** Path in the repo, e.g. `Data/UpdateData/2025/...pdf`. */
  path?: string;
  /** Web page, when the source comes from web search. */
  url?: string;
  page?: number;
  excerpt?: string;
}

export type DataSource = "pdf" | "json";

/** One tool call of the run, with what the tool returned. */
export interface ToolCall {
  name: string;
  args: Record<string, unknown>;
  /** The tool observation or the notice that a duplicate was skipped, cut at 20,000 characters. */
  output: string;
}

export interface AgentRequest {
  query: string;
  modelId: string;
  /** Lets the agent search the web besides the FIA documents. Off by default. */
  webSearch?: boolean;
  /** Race data tools over the OpenF1 API (results, timing, strategy, conditions). Off by default. */
  raceData?: boolean;
  /** Where the agent reads the data: the FIA PDFs (default) or the JSON extracted from them. */
  dataSource?: DataSource;
  /** Tools switched off for this run (names from `listTools()`). Empty or missing: every tool of the set. */
  disabledTools?: string[];
  signal?: AbortSignal;
  /** Called for each event while the agent works, so the UI can show it live. Optional: `run` still
   *  resolves with the complete response, and clients that cannot stream never call it. */
  onEvent?: (event: AgentStreamEvent) => void;
}

/** A tool the model asked for in one turn. */
export interface StreamedToolCall {
  id: string;
  name: string;
  args: Record<string, unknown>;
}

/**
 * What the agent does while it runs (`POST /run/stream`, one JSON object per line).
 * A turn is one model call: thinking and text arrive piece by piece, then `turn_end` closes it with the
 * full text (authoritative, also for providers that do not stream) and the tools it asked for.
 * A turn with no tool calls is the answer.
 */
/** A model call the remote provider refused (busy, rate limited): the same prompt goes again after a pause. */
export interface RetryNotice {
  /** The attempt that failed, from 1. There is no limit: the backend retries until the user presses Stop. */
  attempt: number;
  delaySeconds: number;
  /** The provider's error, e.g. "503 UNAVAILABLE: This model is currently experiencing high demand". */
  reason: string;
}

export type AgentStreamEvent =
  | ({ type: "retry" } & RetryNotice)
  | { type: "thinking"; text: string }
  | { type: "text"; text: string }
  | { type: "turn_end"; text: string; thinking: string; toolCalls: StreamedToolCall[] }
  | { type: "tool_result"; id: string; name: string; output: string };

export interface AgentResponse {
  /** Chain of thought / workflow steps, in order. May be empty. */
  reasoning: AgentStep[];
  /** Final natural-language answer. */
  answer: string;
  sources: SourceRef[];
  /** Tool calls behind the answer, with their outputs. Optional: the mock has none. */
  toolCalls?: ToolCall[];
  /** Tokens reported by the provider. null when the provider does not expose them. */
  usage: { inputTokens: number | null; outputTokens: number | null };
  /** LLM + tool calls performed. Falls back to `reasoning.length` when missing. */
  stepCount?: number;
  /** How the agent loop went. Missing when the client cannot tell (e.g. the mock). */
  loop?: LoopStats;
  /** Full tool observations the answer can draw on: what the evaluator checks the answer against. */
  contexts?: string[];
  /** Whatever the provider returns, saved as-is in the export. */
  raw?: unknown;
}

export interface LoopStats {
  /** Iterations of the ReAct loop: one model call each. */
  llmCalls: number;
  /** Tool requests sent for execution. */
  toolCalls: number;
  /** Duplicate tool requests skipped within the run. */
  redundantToolCalls: number;
  /** The loop ran out of steps before answering. */
  stepLimitHit: boolean;
  /** Model calls sent again because the provider was busy (missing on runs saved before retries). */
  retries?: number;
}

/** What the post-hoc evaluation runs: the LLM judge alone, or RAGAS and the LLM judge. */
export type EvaluationSuite = "judge" | "full";

/** Post-hoc evaluation request: sent only once the answer is written. */
export interface EvaluationRequest {
  question: string;
  answer: string;
  contexts: string[];
  /** Verified answer (`expected.answer`), when the preset query has one. */
  reference?: string | null;
  judgeModelId: string;
  /** "full" (default): RAGAS and the LLM judge. "judge": the LLM judge alone, RAGAS scores stay null. */
  suite?: EvaluationSuite;
  signal?: AbortSignal;
  /** Live events while the judge works: a busy provider retried, and when it answers again. */
  onEvent?: (event: EvaluationStreamEvent) => void;
}

/** Events of `POST /evaluate/stream`, each for one score (`metric`: a metric id or "judge"). */
export type EvaluationStreamEvent =
  | ({ type: "retry"; metric: string } & RetryNotice)
  | { type: "recovered"; metric: string };

export interface JudgeCriterion {
  id: string;
  label: string;
  /** 1 to 5, null when the criterion does not apply. */
  score: number | null;
  comment: string;
}

export interface EvaluationResponse {
  judgeModelId: string;
  /** The suite that ran; missing on results saved before the choice existed (they ran "full"). */
  suite?: EvaluationSuite;
  /** RAGAS scores (0–1) and the judge's score (0–1) and verdict (1/0). null = not measurable, see `errors`. */
  metrics: {
    faithfulness: number | null;
    answerRelevancy: number | null;
    contextUtilization: number | null;
    factualCorrectness: number | null;
    judgeScore: number | null;
    judgePass: number | null;
  };
  judge: {
    criteria: JudgeCriterion[];
    passed: boolean;
    feedback: string;
    score: number | null;
    usage: { inputTokens: number; outputTokens: number } | null;
    /** Set when the first reply gave no verdict and the judge was asked again (local thinking models: thinking off). */
    note?: string | null;
  } | null;
  /** Why a score is missing, by metric id (or "judge"). */
  errors: Record<string, string>;
  /** Judge calls sent again because the provider was busy, with the score they were for (metric id or "judge"). */
  retries?: (RetryNotice & { metric: string })[];
  /** Time the evaluation took on the backend. */
  latencyMs: number;
}

/** Which runs get the tool: those on that data source, those with web search on, or those with race data on. */
export type ToolGroup = DataSource | "web" | "math" | "openf1";

/** One tool of the agent, as the backend lists it (`GET /tools`). */
export interface ToolInfo {
  name: string;
  label: string;
  description: string;
  group: ToolGroup;
  /** Heading the tool is listed under (race data tools: Sessions, Results, Timing, Strategy, Conditions). */
  category?: string;
}

export interface AgentClient {
  listModels(): Promise<ModelInfo[]>;
  /** The agent's tools; the user can switch them off one by one. Empty when the client has none (mock). */
  listTools(): Promise<ToolInfo[]>;
  /** Must honour `signal` and throw a readable `Error` on failure. */
  run(request: AgentRequest): Promise<AgentResponse>;
  /** Scores a written answer with an LLM judge, and RAGAS when `suite` is "full". Same error and `signal` rules as `run`. */
  evaluate(request: EvaluationRequest): Promise<EvaluationResponse>;
}

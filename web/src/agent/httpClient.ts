import type { AgentClient, AgentResponse, AgentStreamEvent, EvaluationResponse, EvaluationStreamEvent, ModelInfo, ToolInfo } from "./types";

/**
 * Talks to the Python backend in `agent/` (FastAPI + LangChain/LangGraph).
 * API keys stay on the backend: the browser only knows the backend URL.
 */
export function createHttpAgentClient(baseUrl: string): AgentClient {
  const url = (path: string) => `${baseUrl.replace(/\/+$/, "")}${path}`;

  async function send(path: string, init?: RequestInit): Promise<Response> {
    let res: Response;
    try {
      res = await fetch(url(path), init);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") throw err;
      throw new Error(
        `The agent backend is not reachable at ${baseUrl}. Start it with: cd agent && .venv/bin/uvicorn f1agent.server:app --port 8000`,
        { cause: err },
      );
    }
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      const detail = typeof body?.detail === "string" ? body.detail : JSON.stringify(body?.detail ?? res.statusText);
      throw new Error(detail);
    }
    return res;
  }

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
    return (await (await send(path, init)).json()) as T;
  }

  /** Reads an NDJSON stream (`POST /run/stream`, `/evaluate/stream`), forwards each event, resolves with `done`. */
  async function stream<TEvent, TDone>(res: Response, onEvent?: (event: TEvent) => void): Promise<TDone> {
    if (!res.body) throw new Error("The agent backend sent no stream.");
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (value) buffer += value;
      const lines = buffer.split("\n");
      buffer = done ? "" : (lines.pop() ?? "");
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line) as { type: string; response?: TDone; message?: string };
        if (event.type === "done") return event.response as TDone;
        if (event.type === "error") throw new Error(event.message);
        onEvent?.(event as TEvent);
      }
      if (done) throw new Error("The agent stream ended without an answer.");
    }
  }

  return {
    listModels: () => request<ModelInfo[]>("/models"),

    listTools: () => request<ToolInfo[]>("/tools"),

    run: async (req) => {
      const res = await send("/run/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: req.query,
          modelId: req.modelId,
          webSearch: req.webSearch ?? false,
          raceData: req.raceData ?? false,
          dataSource: req.dataSource ?? "pdf",
          disabledTools: req.disabledTools ?? [],
        }),
        signal: req.signal,
      });
      return stream<AgentStreamEvent, AgentResponse>(res, req.onEvent);
    },

    evaluate: async ({ signal, onEvent, ...body }) => {
      const res = await send("/evaluate/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal,
      });
      return stream<EvaluationStreamEvent, EvaluationResponse>(res, onEvent);
    },
  };
}

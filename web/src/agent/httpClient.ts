import type { AgentClient, AgentResponse, EvaluationResponse, ModelInfo, ToolInfo } from "./types";

/**
 * Talks to the Python backend in `agent/` (FastAPI + LangChain/LangGraph).
 * API keys stay on the backend: the browser only knows the backend URL.
 */
export function createHttpAgentClient(baseUrl: string): AgentClient {
  const url = (path: string) => `${baseUrl.replace(/\/+$/, "")}${path}`;

  async function request<T>(path: string, init?: RequestInit): Promise<T> {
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
    return (await res.json()) as T;
  }

  return {
    listModels: () => request<ModelInfo[]>("/models"),

    listTools: () => request<ToolInfo[]>("/tools"),

    run: (req) =>
      request<AgentResponse>("/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: req.query,
          modelId: req.modelId,
          webSearch: req.webSearch ?? false,
          dataSource: req.dataSource ?? "pdf",
          disabledTools: req.disabledTools ?? [],
        }),
        signal: req.signal,
      }),

    evaluate: ({ signal, ...body }) =>
      request<EvaluationResponse>("/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal,
      }),
  };
}

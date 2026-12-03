import { createEffect } from "solid-js";
import { useQuery } from "@tanstack/solid-query";
import { agentClient, type ModelInfo } from "./agent";
import { PRESET_QUERIES } from "./data/queries";
import { approach, dataSource, disabledTools, modelId, setModelId, webSearch } from "./lib/settings";
import { toolsFor } from "./agent";
import { useRunner } from "./lib/runner";
import type { RunRecord } from "./store/runs";
import { AppHeader } from "./components/AppHeader";
import { ConfigPanel } from "./components/ConfigPanel";
import { OutputPanel } from "./components/OutputPanel";
import { ResizableSplit } from "./components/ResizableSplit";

export default function App() {
  const models = useQuery(() => ({
    queryKey: ["models"],
    queryFn: () => agentClient.listModels(),
    staleTime: Infinity,
  }));

  const tools = useQuery(() => ({
    queryKey: ["tools"],
    queryFn: () => agentClient.listTools(),
    staleTime: Infinity,
  }));

  const model = (): ModelInfo | null => {
    const list = models.data;
    if (!list?.length) return null;
    return list.find((m) => m.id === modelId()) ?? list.find((m) => m.available !== false) ?? list[0];
  };

  // If ?model= is missing or no longer exists, pin the first available model.
  createEffect(() => {
    const m = model();
    if (m && m.id !== modelId()) setModelId(m.id);
  });

  const runner = useRunner();

  // Only the switched-off tools that this run's set actually contains reach the backend.
  const activeDisabled = () => {
    const names = new Set(toolsFor(tools.data ?? [], dataSource(), webSearch()).map((t) => t.name));
    return disabledTools().filter((n) => names.has(n));
  };

  const run = (query: string, queryId: string | null) => {
    const m = model();
    if (m) void runner.runOne({ query, queryId, model: m, approach: approach(), webSearch: webSearch(), dataSource: dataSource(), disabledTools: activeDisabled() });
  };

  const runAll = () => {
    const m = model();
    if (m) {
      void runner.runBatch(
        PRESET_QUERIES.map((q) => ({ query: q.text, queryId: q.id })),
        m,
        approach(),
        webSearch(),
        dataSource(),
        activeDisabled(),
      );
    }
  };

  const retry = (r: RunRecord) => {
    const m = models.data?.find((x) => x.id === r.modelId) ?? model();
    if (m) void runner.runOne({
        query: r.query,
        queryId: r.queryId,
        model: m,
        approach: r.approach,
        webSearch: r.webSearch ?? false,
        dataSource: r.dataSource ?? "pdf",
        disabledTools: r.disabledTools ?? [],
      });
  };

  return (
    <div class="flex h-dvh flex-col max-[60rem]:h-auto">
      <AppHeader busy={runner.busy()} />
      <ResizableSplit
        storageKey="f1-agent.split.left"
        defaultLeft={400}
        minLeft={300}
        minRight={420}
        left={
          <ConfigPanel
            models={models.data}
            tools={tools.data}
            modelsLoading={models.isPending}
            modelsError={models.error}
            onRetryModels={() => void models.refetch()}
            model={model()}
            onModelChange={(m) => setModelId(m.id)}
            busy={runner.busy()}
            batch={runner.batch()}
            onRun={run}
            onRunAll={runAll}
            onCancel={runner.cancel}
          />
        }
        right={
          <OutputPanel
            onRunAll={runAll}
            runAllDisabled={runner.busy() || !model()}
            onRetry={retry}
            busy={runner.busy()}
            model={model()}
            onSend={(q) => run(q, null)}
          />
        }
      />
    </div>
  );
}

import { createEffect } from "solid-js";
import { useQuery } from "@tanstack/solid-query";
import { agentClient, type ModelInfo } from "./agent";
import { PRESET_QUERIES } from "./data/queries";
import { approach, dataSource, modelId, setModelId, webSearch } from "./lib/settings";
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

  const run = (query: string, queryId: string | null) => {
    const m = model();
    if (m) void runner.runOne({ query, queryId, model: m, approach: approach(), webSearch: webSearch(), dataSource: dataSource() });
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

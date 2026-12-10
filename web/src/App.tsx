import { createEffect } from "solid-js";
import { useQuery } from "@tanstack/solid-query";
import { agentClient, type ModelInfo } from "./agent";
import { presetById, presetQuerySetById, TEST_QUERIES, type PresetQuery } from "./data/queries";
import { dataSource, disabledTools, evaluate, judgeModelId, modelId, querySetId, setJudgeModelId, setModelId, raceData, webSearch } from "./lib/settings";
import { toolsFor } from "./agent";
import { useRunner } from "./lib/runner";
import { settingsForTool } from "./lib/toolTests";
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

  // Default judge: the first available remote model (a stronger judge than a small local one), else any available.
  const judge = (): ModelInfo | null => {
    const list = models.data;
    if (!list?.length) return null;
    return (
      list.find((m) => m.id === judgeModelId()) ??
      list.find((m) => m.available !== false && m.location === "remote") ??
      list.find((m) => m.available !== false) ??
      list[0]
    );
  };

  // If ?model= or ?judge= is missing or no longer exists, pin the default.
  createEffect(() => {
    const m = model();
    if (m && m.id !== modelId()) setModelId(m.id);
    const j = judge();
    if (j && j.id !== judgeModelId()) setJudgeModelId(j.id);
  });

  /** The judge to use now, or null when evaluation is off. */
  const activeJudge = () => (evaluate() ? judge() : null);

  const runner = useRunner();

  // Only the switched-off tools that this run's set actually contains reach the backend.
  const activeDisabled = () => {
    const names = new Set(toolsFor(tools.data ?? [], dataSource(), webSearch(), raceData()).map((t) => t.name));
    return disabledTools().filter((n) => names.has(n));
  };

  const run = (query: string, queryId: string | null) => {
    const m = model();
    if (m) void runner.runOne({ query, queryId, model: m, webSearch: webSearch(), raceData: raceData(), dataSource: dataSource(), disabledTools: activeDisabled(), judge: activeJudge() });
  };

  const activeQuerySet = () => presetQuerySetById(querySetId());

  const runAll = () => {
    const m = model();
    if (m) {
      void runner.runBatch(
        activeQuerySet().queries.map((q) => ({ query: q.text, queryId: q.id })),
        m,
        webSearch(),
        raceData(),
        dataSource(),
        activeDisabled(),
        activeJudge(),
      );
    }
  };

  const testSettings = (q: PresetQuery, m: ModelInfo) => (
    m.location === "simulated"
      ? { webSearch: webSearch(), raceData: raceData(), dataSource: dataSource(), disabledTools: activeDisabled() }
      : settingsForTool(q.tool, tools.data ?? [])
  );

  const canRunTest = (q: PresetQuery) => {
    const m = model();
    return !!m && testSettings(q, m) !== null;
  };

  const runTest = (q: PresetQuery) => {
    const m = model();
    const settings = m && testSettings(q, m);
    if (m && settings) void runner.runOne({ query: q.text, queryId: q.id, model: m, ...settings, judge: activeJudge() });
  };

  const runAllTests = () => {
    const m = model();
    if (m) {
      const items = TEST_QUERIES.flatMap((q) => {
        const settings = testSettings(q, m);
        return settings ? [{ query: q.text, queryId: q.id, settings }] : [];
      });
      if (!items.length) return;
      void runner.runBatch(
        items,
        m,
        webSearch(),
        raceData(),
        dataSource(),
        activeDisabled(),
        activeJudge(),
        "test",
      );
    }
  };

  const retry = (r: RunRecord) => {
    const m = models.data?.find((x) => x.id === r.modelId) ?? model();
    if (m) {
      const test = presetById(r.queryId, querySetId());
      const settings = test?.tool && m.location !== "simulated" ? testSettings(test, m) : {
        webSearch: r.webSearch ?? false,
        raceData: r.raceData ?? false,
        dataSource: r.dataSource ?? "pdf",
        disabledTools: r.disabledTools ?? [],
      };
      if (!settings) return;
      void runner.runOne({
        query: r.query,
        queryId: r.queryId,
        model: m,
        ...settings,
        judge: activeJudge(),
      });
    }
  };

  const evaluateRun = (r: RunRecord) => {
    const j = judge();
    if (j) void runner.evaluateOne(r.id, j);
  };

  return (
    <div class="flex h-dvh flex-col max-[60rem]:h-auto">
      <AppHeader busy={runner.busy()} tools={tools.data ?? []} />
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
            toolsError={tools.error}
            onRetryTools={() => void tools.refetch()}
            model={model()}
            onModelChange={(m) => setModelId(m.id)}
            judge={judge()}
            onJudgeChange={(m) => setJudgeModelId(m.id)}
            busy={runner.busy()}
            batch={runner.batch()}
            onRun={run}
            onRunAll={runAll}
            canRunTest={canRunTest}
            onRunTest={runTest}
            onRunAllTests={runAllTests}
            onCancel={runner.cancel}
          />
        }
        right={
          <OutputPanel
            onRunAll={runAll}
            runAllDisabled={runner.busy() || !model()}
            onRetry={retry}
            onEvaluate={evaluateRun}
            onStop={runner.cancel}
            judge={judge()}
            busy={runner.busy()}
            model={model()}
            onSend={(q) => run(q, null)}
          />
        }
      />
    </div>
  );
}

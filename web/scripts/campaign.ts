/**
 * Runs the planned run combinations of results/plan.json across tool improvements.
 *
 *   cd web && bun scripts/campaign.ts --who Alessandro [--only 12,15] [--limit 2] [--dry-run]
 *
 * For each improvement it checks out the tag (`improvement-N`, or the main branch for improvement 4), starts the
 * agent backend from that checkout and runs the agent; then it checks out main again and evaluates the answers with
 * the judge of main. The query files are read from the current checkout before the first switch, so every
 * improvement answers the same questions (including queries.analytic.json, which older tags do not have).
 *
 * One Export JSON file per run in the plan's outDir, named `<id>_<set>_imp<N>_<tools>_<model>.json`. The file is
 * written after every query: run the command again to resume (errored queries and evaluations are tried again).
 * The tracked files must be committed: a checkout refuses to run over local changes.
 */
import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { createWriteStream, existsSync, mkdirSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { toolsFor } from "../src/agent/tools";
import type { DataSource, EvaluationSuite, ModelInfo, ToolGroup, ToolInfo } from "../src/agent/types";
import type { PresetQuery } from "../src/data/queries";
import { modelName, querySetNameFrom, toolsName } from "../src/lib/exportNameParts";
import { settingsForTool } from "../src/lib/toolSettings";
import { exportPayload } from "../src/store/exportPayload";
import type { RunRecord } from "../src/store/runs";
import {
  ROOT,
  SET_FILES,
  createHttpAgentClient,
  errorText,
  evaluateRecord,
  list,
  loadSet,
  namedSets,
  runQuery,
  toolTestOutcome,
  type AgentClient,
  type RunSettings,
} from "./lib/agentRun";

type Evaluation = "toolTest" | "judge" | "full";

interface PlannedRun {
  id: number;
  owner: string;
  model: string;
  improvement: number;
  querySet: string;
  dataSource?: DataSource;
  web?: boolean;
  race?: boolean;
  /** Tool groups left on; every other tool is switched off. Not used by tool tests. */
  tools?: ToolGroup[];
  evaluation: Evaluation;
  status: "todo" | "done" | "skip";
}

interface Plan {
  version: number;
  judge: string;
  mainRef: string;
  outDir: string;
  runs: PlannedRun[];
}

const HELP = `Usage: bun scripts/campaign.ts [options]

  --plan        Plan file (default results/plan.json)
  --who         Only the runs of this owner (e.g. Alessandro)
  --only        Only these run ids, comma separated (status is ignored for them)
  --limit       Only the first N queries of each run (for a test)
  --port        Port of the backend the campaign starts (default 8765)
  --dry-run     Print what would run, start nothing
`;

const { values: opts } = parseArgs({
  options: {
    plan: { type: "string", default: join(ROOT, "results/plan.json") },
    who: { type: "string" },
    only: { type: "string" },
    limit: { type: "string" },
    port: { type: "string", default: "8765" },
    "dry-run": { type: "boolean", default: false },
    help: { type: "boolean", short: "h", default: false },
  },
});

function fail(message: string): never {
  throw new Error(message);
}

const isLlama = (modelId: string) => modelId.toLowerCase().startsWith("llama");

// ---------------------------------------------------------------- git

function git(...args: string[]): string {
  const res = spawnSync("git", args, { cwd: ROOT, encoding: "utf-8" });
  if (res.status !== 0) fail(`git ${args.join(" ")}: ${res.stderr.trim()}`);
  return res.stdout.trim();
}

const currentRef = () => {
  const branch = git("rev-parse", "--abbrev-ref", "HEAD");
  return branch === "HEAD" ? git("rev-parse", "HEAD") : branch;
};

function checkout(ref: string) {
  if (currentRef() === ref) return;
  console.log(`\n$ git checkout ${ref}`);
  git("checkout", "--quiet", ref);
}

const refFor = (plan: Plan, improvement: number) => (improvement >= 4 ? plan.mainRef : `improvement-${improvement}`);

// ---------------------------------------------------------------- backend

class Backend {
  private proc: ChildProcess | null = null;
  readonly url: string;
  readonly client: AgentClient;

  constructor(
    private readonly port: number,
    private readonly logDir: string,
  ) {
    this.url = `http://127.0.0.1:${port}`;
    this.client = createHttpAgentClient(this.url);
  }

  async isUp(): Promise<boolean> {
    try {
      return (await fetch(`${this.url}/models`, { signal: AbortSignal.timeout(2000) })).ok;
    } catch {
      return false;
    }
  }

  /** Starts uvicorn from the current checkout and waits until it answers. */
  async start(label: string) {
    await this.stop();
    const uvicorn = join(ROOT, "agent/.venv/bin/uvicorn");
    if (!existsSync(uvicorn)) fail("missing agent/.venv: cd agent && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt");
    const log = createWriteStream(join(this.logDir, `backend-${label}.log`), { flags: "a" });
    this.proc = spawn(uvicorn, ["f1agent.server:app", "--host", "127.0.0.1", "--port", String(this.port)], {
      cwd: join(ROOT, "agent"),
      stdio: ["ignore", "pipe", "pipe"],
    });
    this.proc.stdout?.pipe(log);
    this.proc.stderr?.pipe(log);
    const started = Date.now();
    while (Date.now() - started < 120_000) {
      if (this.proc.exitCode !== null) fail(`the backend (${label}) exited, see ${join(this.logDir, `backend-${label}.log`)}`);
      if (await this.isUp()) return console.log(`Backend (${label}) up on ${this.url}`);
      await Bun.sleep(1000);
    }
    fail(`the backend (${label}) did not answer within 2 minutes`);
  }

  async stop() {
    const proc = this.proc;
    this.proc = null;
    if (!proc || proc.exitCode !== null) return;
    const exited = new Promise((r) => proc.once("exit", r));
    proc.kill("SIGTERM");
    await Promise.race([exited, Bun.sleep(10_000)]);
    if (proc.exitCode === null) proc.kill("SIGKILL");
  }
}

// ---------------------------------------------------------------- run files

interface RunFile {
  path: string | null;
  records: RunRecord[];
}

function loadRunFile(outDir: string, id: number): RunFile {
  const name = readdirSync(outDir).find((f) => f.startsWith(`${id}_`) && f.endsWith(".json"));
  if (!name) return { path: null, records: [] };
  const path = join(outDir, name);
  const data = JSON.parse(readFileSync(path, "utf-8")) as { runs?: RunRecord[] };
  return { path, records: data.runs ?? [] };
}

function saveRunFile(file: RunFile, outDir: string, run: PlannedRun, sets: ReturnType<typeof namedSets>, catalogue: ToolInfo[] | null) {
  if (file.records.length === 0) return;
  if (catalogue) {
    const name = `${run.id}_${querySetNameFrom(file.records, sets)}_imp${run.improvement}_${toolsName(file.records, catalogue)}_${modelName(file.records)}.json`;
    const path = join(outDir, name);
    if (file.path && file.path !== path) unlinkSync(file.path);
    file.path = path;
  }
  if (!file.path) fail(`run ${run.id}: no file to save to`);
  writeFileSync(file.path, JSON.stringify(exportPayload(file.records), null, 2));
}

// ---------------------------------------------------------------- settings

/** Settings of one query of a run on this backend's catalogue; null when the query is skipped. */
function settingsFor(run: PlannedRun, q: PresetQuery, catalogue: ToolInfo[]): RunSettings | null {
  if (run.evaluation === "toolTest") {
    const tool = catalogue.find((t) => t.name === q.tool);
    if (isLlama(run.model) && tool?.group === "math") return null;
    return settingsForTool(q.tool, catalogue);
  }
  const dataSource = run.dataSource ?? "pdf";
  const webSearch = run.web ?? false;
  const raceData = run.race ?? false;
  const groups = new Set((run.tools ?? []).filter((g) => !(g === "math" && isLlama(run.model))));
  const available = toolsFor(catalogue, dataSource, webSearch, raceData);
  if (!available.some((t) => groups.has(t.group))) fail(`run ${run.id}: none of the groups ${[...groups].join(", ")} has a tool on this backend`);
  return { dataSource, webSearch, raceData, disabledTools: available.filter((t) => !groups.has(t.group)).map((t) => t.name) };
}

const needsEvaluation = (run: PlannedRun, r: RunRecord) =>
  run.evaluation !== "toolTest" && r.status === "ok" && !!r.answer && r.evaluation?.status !== "ok";

// ---------------------------------------------------------------- main

async function main() {
  if (opts.help) return console.log(HELP);

  // Everything read from the working tree is read now, before the first checkout.
  const plan = JSON.parse(readFileSync(resolve(opts.plan!), "utf-8")) as Plan;
  if (plan.version !== 1) fail("plan: expected version 1");
  const querySets = Object.fromEntries(Object.values(SET_FILES).map((f) => [f, loadSet(f)]));
  const sets = namedSets(querySets);
  const outDir = resolve(ROOT, plan.outDir);
  const logDir = join(outDir, "logs");
  mkdirSync(logDir, { recursive: true });
  const limit = opts.limit ? Number(opts.limit) : Infinity;

  const only = list(opts.only).map(Number);
  const runs = plan.runs.filter((r) =>
    only.length ? only.includes(r.id) : r.status === "todo" && (!opts.who || r.owner.toLowerCase() === opts.who.toLowerCase()),
  );
  if (runs.length === 0) fail("no run to do: check --who, --only and the status in the plan");
  for (const r of runs) if (!querySets[r.querySet]) fail(`run ${r.id}: unknown query set ${r.querySet}`);

  // Old improvements first, main last: one checkout per improvement, the judge always on main.
  const groups = new Map<string, PlannedRun[]>();
  for (const r of [...runs].sort((a, b) => a.improvement - b.improvement || a.id - b.id)) {
    const ref = refFor(plan, r.improvement);
    groups.set(ref, [...(groups.get(ref) ?? []), r]);
  }

  console.log(`Plan: ${runs.length} runs, judge ${plan.judge}, output ${outDir}`);
  for (const [ref, group] of groups) {
    console.log(`  ${ref}:`);
    for (const r of group) {
      const n = Math.min(limit, querySets[r.querySet].length);
      const tools = r.evaluation === "toolTest" ? "per-tool settings" : (r.tools ?? []).filter((g) => !(g === "math" && isLlama(r.model))).join("+");
      console.log(`    run ${String(r.id).padStart(2)}  ${r.model.padEnd(22)} ${r.querySet.padEnd(22)} ${n} queries  ${r.dataSource ?? ""}${r.web ? " web" : ""}${r.race ? " race" : ""}  tools ${tools}  eval ${r.evaluation}`);
    }
  }
  if (opts["dry-run"]) return;

  for (const ref of groups.keys()) git("rev-parse", "--verify", "--quiet", `${ref}^{commit}`);
  if (git("status", "--porcelain", "--untracked-files=no")) fail("commit or stash your changes first: the campaign checks out other improvements");
  const backend = new Backend(Number(opts.port), logDir);
  if (await backend.isUp()) fail(`something already answers on ${backend.url}: stop it or pass --port`);

  const startRef = currentRef();
  const controller = new AbortController();
  const signal = controller.signal;
  process.on("SIGINT", () => {
    if (signal.aborted) process.exit(130);
    console.log("\nStopping after the current call: the results so far are saved. Ctrl+C again to quit at once.");
    controller.abort();
  });

  try {
    let judge: ModelInfo | null = null;
    for (const [ref, group] of groups) {
      if (signal.aborted) break;
      // Agent phase, on the improvement's checkout.
      checkout(ref);
      await backend.start(ref);
      const [models, catalogue] = await Promise.all([backend.client.listModels(), backend.client.listTools()]);
      for (const run of group) {
        if (signal.aborted) break;
        await agentPhase(run, backend.client, models, catalogue, querySets[run.querySet].slice(0, limit), outDir, sets, signal);
      }
      // Evaluation phase, on main.
      const toEvaluate = group.filter((r) => r.evaluation !== "toolTest");
      if (toEvaluate.length === 0 || signal.aborted) continue;
      if (ref !== plan.mainRef) {
        checkout(plan.mainRef);
        await backend.start(plan.mainRef);
      }
      judge ??= findModel(await backend.client.listModels(), plan.judge);
      for (const run of toEvaluate) {
        if (signal.aborted) break;
        await evaluationPhase(run, backend.client, judge, querySets[run.querySet], outDir, sets, signal);
      }
    }
  } finally {
    await backend.stop();
    checkout(startRef);
  }
  console.log(signal.aborted ? "\nStopped. Run the same command to resume." : "\nCampaign done.");
}

function findModel(models: ModelInfo[], id: string): ModelInfo {
  const model = models.find((m) => m.id === id);
  if (!model) fail(`unknown model ${id} on this backend. Known: ${models.map((m) => m.id).join(", ")}`);
  if (model.available === false) fail(`model ${id} is unavailable: ${model.unavailableReason ?? "no reason given"}`);
  return model;
}

async function agentPhase(
  run: PlannedRun,
  client: AgentClient,
  models: ModelInfo[],
  catalogue: ToolInfo[],
  queries: PresetQuery[],
  outDir: string,
  sets: ReturnType<typeof namedSets>,
  signal: AbortSignal,
) {
  const model = findModel(models, run.model);
  const file = loadRunFile(outDir, run.id);
  const batchId = file.records[0]?.batchId ?? crypto.randomUUID();
  console.log(`\n== run ${run.id}: ${run.model} on ${run.querySet}, improvement ${run.improvement} ==`);
  for (const [i, q] of queries.entries()) {
    if (signal.aborted) return;
    const tag = `[${i + 1}/${queries.length}] ${q.id}`;
    const done = file.records.find((r) => r.queryId === q.id && r.status === "ok");
    if (done) {
      console.log(`${tag}: already done`);
      continue;
    }
    const settings = settingsFor(run, q, catalogue);
    if (!settings) {
      console.log(`${tag}: skipped (${isLlama(run.model) ? "no math tools for Llama" : `tool ${q.tool} not on this improvement`})`);
      continue;
    }
    const record = await runQuery(client, q, model, settings, batchId, signal);
    if (signal.aborted && record.status === "error") return;
    file.records = [...file.records.filter((r) => r.queryId !== q.id), record];
    saveRunFile(file, outDir, run, sets, catalogue);
    const outcome = run.evaluation === "toolTest" ? toolTestOutcome(record, q.tool) : record.status;
    console.log(`${tag}: ${outcome} (${((record.metrics.e2eLatencyMs ?? 0) / 1000).toFixed(1)} s)${record.error ? ` ${record.error}` : ""}`);
  }
  if (file.path) console.log(`Saved to ${file.path}`);
}

async function evaluationPhase(
  run: PlannedRun,
  client: AgentClient,
  judge: ModelInfo,
  queries: PresetQuery[],
  outDir: string,
  sets: ReturnType<typeof namedSets>,
  signal: AbortSignal,
) {
  const file = loadRunFile(outDir, run.id);
  const pending = file.records.filter((r) => needsEvaluation(run, r));
  const suite: EvaluationSuite = run.evaluation === "full" ? "full" : "judge";
  console.log(`\n== run ${run.id}: evaluation (${suite}) by ${judge.id}, ${pending.length} answers ==`);
  for (const [i, record] of pending.entries()) {
    if (signal.aborted) return;
    const expected = queries.find((q) => q.id === record.queryId)?.expected ?? null;
    await evaluateRecord(client, record, expected, judge, suite, signal);
    if (signal.aborted && record.evaluation?.status !== "ok") return;
    saveRunFile(file, outDir, run, sets, null);
    const ev = record.evaluation;
    console.log(
      `[${i + 1}/${pending.length}] ${record.queryId}: ${ev?.status === "ok" ? `pass=${record.metrics.judgePass ?? "n/a"} score=${record.metrics.judgeScore?.toFixed(2) ?? "n/a"}` : `error ${ev?.error ?? ""}`}`,
    );
  }
}

try {
  await main();
} catch (error) {
  console.error(`Error: ${errorText(error)}`);
  process.exit(1);
}

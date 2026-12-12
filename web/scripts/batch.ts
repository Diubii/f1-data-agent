/**
 * Headless batch runner: sends a query set to a running agent backend, evaluates each answer and saves
 * Export JSON files (same schema and file name as the dashboard's Export JSON) into a folder.
 *
 *   cd web && bun scripts/batch.ts --model qwen3.5-4b --set test --repeat 3
 *
 * For the planned run combinations across improvements, use scripts/campaign.ts.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { parseArgs } from "node:util";
import type { DataSource, EvaluationSuite, ModelInfo } from "../src/agent/types";
import { modelName, querySetNameFrom, toolsName } from "../src/lib/exportNameParts";
import { settingsForTool } from "../src/lib/toolSettings";
import { exportPayload } from "../src/store/exportPayload";
import type { RunRecord } from "../src/store/runs";
import {
  ROOT,
  SET_FILES,
  createHttpAgentClient,
  envUrl,
  errorText,
  evaluateRecord,
  latestImprovement,
  list,
  loadSet,
  namedSets,
  runQuery,
  toolTestOutcome,
} from "./lib/agentRun";

const HELP = `Usage: bun scripts/batch.ts --model <id[,id…]> [options]

  --model, -m   Agent model id(s), comma separated (one file per model)
  --set, -s     queries.json | queriesAnalythic.json | test   (default queries.json)
  --only        Only these query ids, comma separated
  --source      pdf | json            (default pdf; ignored by --set test)
  --web         Enable web search
  --race        Enable race data (OpenF1)
  --off         Tools to switch off, comma separated
  --judge, -j   Judge model id (default: first available remote model)
  --no-eval     Skip the post-hoc evaluation
  --suite       full | judge          (default full)
  --repeat, -r  Repeat the whole set K times, one file per repetition (-run1, -run2…)
  --out, -o     Output folder (default data-elaboration/campaign)
  --url         Backend URL (default VITE_AGENT_URL from .env, else http://localhost:8000)
  --list        Print models and tools, then exit
`;

const { values: opts } = parseArgs({
  options: {
    model: { type: "string", short: "m" },
    set: { type: "string", short: "s", default: "queries.json" },
    only: { type: "string" },
    source: { type: "string", default: "pdf" },
    web: { type: "boolean", default: false },
    race: { type: "boolean", default: false },
    off: { type: "string" },
    judge: { type: "string", short: "j" },
    "no-eval": { type: "boolean", default: false },
    suite: { type: "string", default: "full" },
    repeat: { type: "string", short: "r", default: "1" },
    out: { type: "string", short: "o" },
    url: { type: "string" },
    list: { type: "boolean", default: false },
    help: { type: "boolean", short: "h", default: false },
  },
});

function fail(message: string): never {
  console.error(`Error: ${message}`);
  process.exit(1);
}

async function main() {
  if (opts.help) return console.log(HELP);
  const baseUrl = opts.url ?? envUrl() ?? "http://localhost:8000";
  const client = createHttpAgentClient(baseUrl);
  const [models, tools] = await Promise.all([client.listModels(), client.listTools()]).catch((e) => fail(errorText(e)));

  if (opts.list) {
    console.log("Models:");
    for (const m of models)
      console.log(`  ${m.id.padEnd(24)} ${m.location.padEnd(7)} ${m.available === false ? `unavailable: ${m.unavailableReason ?? ""}` : "available"}`);
    console.log("Tools:");
    for (const t of tools) console.log(`  ${t.name.padEnd(24)} ${t.group}`);
    return;
  }

  const findModel = (id: string): ModelInfo => {
    const model = models.find((m) => m.id === id);
    if (!model) fail(`unknown model ${id}. Known: ${models.map((m) => m.id).join(", ")}`);
    if (model.available === false) fail(`model ${id} is unavailable: ${model.unavailableReason ?? "no reason given"}`);
    return model;
  };
  const agentModels = list(opts.model).map(findModel);
  if (agentModels.length === 0) fail("--model is required (see --list)");

  const judge = opts["no-eval"]
    ? null
    : opts.judge
      ? findModel(opts.judge)
      : (models.find((m) => m.location === "remote" && m.available !== false) ?? fail("no remote judge available: pass --judge or --no-eval"));
  if (opts.suite !== "full" && opts.suite !== "judge") fail("--suite must be full or judge");
  const suite = opts.suite as EvaluationSuite;
  if (opts.source !== "pdf" && opts.source !== "json") fail("--source must be pdf or json");
  const dataSource = opts.source as DataSource;
  const repeat = Number(opts.repeat);
  if (!Number.isInteger(repeat) || repeat < 1) fail("--repeat must be a positive integer");

  const isTest = opts.set === "test" || opts.set === SET_FILES.test;
  const setFile = isTest ? SET_FILES.test : opts.set!;
  const allSets = Object.fromEntries(Object.values(SET_FILES).map((f) => [f, loadSet(f)]));
  let queries = allSets[setFile] ?? loadSet(setFile);
  const only = list(opts.only);
  if (only.length) {
    const unknown = only.filter((id) => !queries.some((q) => q.id === id));
    if (unknown.length) fail(`unknown query ids in ${setFile}: ${unknown.join(", ")}`);
    queries = queries.filter((q) => only.includes(q.id));
  }

  const disabled = list(opts.off);
  const unknownTools = disabled.filter((n) => !tools.some((t) => t.name === n));
  if (unknownTools.length) fail(`unknown tools: ${unknownTools.join(", ")}`);
  const baseSettings = { dataSource, webSearch: opts.web, raceData: opts.race, disabledTools: disabled };

  const outDir = resolve(opts.out ?? join(ROOT, "data-elaboration/campaign"));
  mkdirSync(outDir, { recursive: true });
  const improvement = latestImprovement();
  const sets = namedSets(allSets);

  const controller = new AbortController();
  process.on("SIGINT", () => {
    if (controller.signal.aborted) process.exit(130);
    console.log("\nStopping: the runs so far are saved. Ctrl+C again to quit at once.");
    controller.abort();
  });

  for (const model of agentModels) {
    for (let k = 1; k <= repeat && !controller.signal.aborted; k++) {
      const records: RunRecord[] = [];
      const batchId = crypto.randomUUID();
      const suffix = repeat > 1 ? `-run${k}` : "";
      let file = "";
      const save = () => {
        const name = `${querySetNameFrom(records, sets)}_imp${improvement}_${toolsName(records, tools)}_${modelName(records)}${suffix}.json`;
        file = join(outDir, name);
        writeFileSync(file, JSON.stringify(exportPayload(records), null, 2));
      };

      console.log(`\n== ${model.id}${suffix} on ${setFile} (${queries.length} queries) ==`);
      for (const [i, q] of queries.entries()) {
        if (controller.signal.aborted) break;
        const settings = isTest ? settingsForTool(q.tool, tools) : baseSettings;
        if (!settings) {
          console.log(`[${i + 1}/${queries.length}] ${q.id}: skipped, tool ${q.tool} not in the backend catalogue`);
          continue;
        }
        const record = await runQuery(client, q, model, settings, batchId, controller.signal);
        let line = `[${i + 1}/${queries.length}] ${q.id}: ${isTest ? toolTestOutcome(record, q.tool) : record.status}`;
        if (judge && !controller.signal.aborted) {
          await evaluateRecord(client, record, q.expected, judge, suite, controller.signal);
          if (record.evaluation) line += `, judge ${record.evaluation.status} pass=${record.metrics.judgePass ?? "n/a"}`;
        }
        console.log(`${line} (${((record.metrics.e2eLatencyMs ?? 0) / 1000).toFixed(1)} s)${record.error ? ` ${record.error}` : ""}`);
        records.push(record);
        save();
      }
      if (file) console.log(`Saved ${records.length} runs to ${file}`);
    }
  }
}

await main();

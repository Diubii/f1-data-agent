import testFile from "./queries.test.json";

export interface ExpectedAnswer {
  answer?: string | number | null;
  sql?: string | null;
  minSteps?: number | null;
  sources?: string[];
}

export interface PresetQuery {
  id: string;
  text: string;
  category: string;
  /** Test queries only: the agent tool the query exercises. */
  tool?: string;
  seasons?: number[];
  teams?: string[];
  notes?: string;
  expected: ExpectedAnswer | null;
}

export interface PresetQuerySet {
  id: string;
  label: string;
  queries: readonly PresetQuery[];
}

export const DEFAULT_QUERY_SET_ID = "queries.json";

const EXCLUDED_FILES = new Set(["queries.test.json", "queries.schema.json", "models.json"]);
const presetFiles = import.meta.glob("./*.json", { eager: true, import: "default" });

function parse(raw: unknown, name: string): PresetQuery[] {
  const data = raw as { version?: number; queries?: unknown };
  if (data.version !== 1 || !Array.isArray(data.queries)) {
    throw new Error(`${name}: expected { version: 1, queries: [...] }`);
  }
  const seen = new Set<string>();
  return data.queries.map((q, i) => {
    const item = q as Partial<PresetQuery>;
    if (!item.id || !item.text || !item.category) {
      throw new Error(`${name}: the query at index ${i} is missing id, text or category`);
    }
    if (seen.has(item.id)) throw new Error(`${name}: duplicate id ${item.id}`);
    seen.add(item.id);
    return { ...item, expected: item.expected ?? null } as PresetQuery;
  });
}

export const PRESET_QUERY_SETS: readonly PresetQuerySet[] = Object.entries(presetFiles)
  .map(([path, raw]) => ({ name: path.replace(/^\.\//, ""), raw }))
  .filter(({ name }) => !EXCLUDED_FILES.has(name))
  .sort((a, b) => {
    if (a.name === DEFAULT_QUERY_SET_ID) return -1;
    if (b.name === DEFAULT_QUERY_SET_ID) return 1;
    return a.name.localeCompare(b.name);
  })
  .map(({ name, raw }) => ({
    id: name,
    label: name,
    queries: parse(raw, name),
  }));

export function presetQuerySetById(id: string | null | undefined): PresetQuerySet {
  return PRESET_QUERY_SETS.find((s) => s.id === id) ?? PRESET_QUERY_SETS[0];
}

export const PRESET_QUERIES: readonly PresetQuery[] = presetQuerySetById(DEFAULT_QUERY_SET_ID).queries;

/** One query per agent tool, to check that each tool works (queries.test.json). */
export const TEST_QUERIES: readonly PresetQuery[] = parse(testFile, "queries.test.json");

const ALL_PRESET_QUERIES = PRESET_QUERY_SETS.flatMap((s) => s.queries);
{
  const presetIds = new Set(ALL_PRESET_QUERIES.map((q) => q.id));
  const clash = TEST_QUERIES.find((q) => presetIds.has(q.id));
  if (clash) throw new Error(`queries.test.json: id ${clash.id} is already used in a preset query set`);
}

export function presetById(id: string | null, setId?: string | null): PresetQuery | null {
  if (!id) return null;
  if (setId) {
    const inSet = PRESET_QUERY_SETS.find((s) => s.id === setId)?.queries.find((q) => q.id === id);
    if (inSet) return inSet;
  }
  return ALL_PRESET_QUERIES.find((q) => q.id === id) ?? TEST_QUERIES.find((q) => q.id === id) ?? null;
}

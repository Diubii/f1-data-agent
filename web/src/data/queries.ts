import file from "./queries.json";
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

export const PRESET_QUERIES: readonly PresetQuery[] = parse(file, "queries.json");

/** One query per agent tool, to check that each tool works (queries.test.json). */
export const TEST_QUERIES: readonly PresetQuery[] = parse(testFile, "queries.test.json");

const ALL_QUERIES = [...PRESET_QUERIES, ...TEST_QUERIES];
{
  const presetIds = new Set(PRESET_QUERIES.map((q) => q.id));
  const clash = TEST_QUERIES.find((q) => presetIds.has(q.id));
  if (clash) throw new Error(`queries.test.json: id ${clash.id} is already used in queries.json`);
}

export const presetById = (id: string | null) => (id ? (ALL_QUERIES.find((q) => q.id === id) ?? null) : null);

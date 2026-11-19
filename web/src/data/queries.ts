import file from "./queries.json";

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
  seasons?: number[];
  teams?: string[];
  notes?: string;
  expected: ExpectedAnswer | null;
}

function parse(raw: unknown): PresetQuery[] {
  const data = raw as { version?: number; queries?: unknown };
  if (data.version !== 1 || !Array.isArray(data.queries)) {
    throw new Error("queries.json: expected { version: 1, queries: [...] }");
  }
  const seen = new Set<string>();
  return data.queries.map((q, i) => {
    const item = q as Partial<PresetQuery>;
    if (!item.id || !item.text || !item.category) {
      throw new Error(`queries.json: the query at index ${i} is missing id, text or category`);
    }
    if (seen.has(item.id)) throw new Error(`queries.json: duplicate id ${item.id}`);
    seen.add(item.id);
    return { ...item, expected: item.expected ?? null } as PresetQuery;
  });
}

export const PRESET_QUERIES: readonly PresetQuery[] = parse(file);

export const presetById = (id: string | null) => (id ? (PRESET_QUERIES.find((q) => q.id === id) ?? null) : null);

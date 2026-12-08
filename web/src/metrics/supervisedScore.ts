export const SUPERVISED_SCORES = Array.from({ length: 11 }, (_, score) => score);

export function isSupervisedScore(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= 10;
}

import type { AgentResponse, EvaluationResponse } from "../agent";
import type { ExpectedAnswer } from "../data/queries";
import type { MetricValues } from "./definitions";

const normalize = (text: string) =>
  text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^\p{L}\p{N}.,]+/gu, " ")
    .trim();

/**
 * Provisional check against the verified answer: the answer contains the expected value.
 * The real evaluator (comparing query results, numeric tolerances) arrives with the
 * dataset: replace this function, keep the signature.
 */
export function isCorrect(answer: string, expected: ExpectedAnswer["answer"]): boolean | null {
  if (expected == null) return null;
  return normalize(answer).includes(normalize(String(expected)));
}

export function computeMetrics(
  response: AgentResponse,
  latencyMs: number,
  expected: ExpectedAnswer | null,
): MetricValues {
  const steps = response.stepCount ?? response.reasoning.length;
  const correct = expected ? isCorrect(response.answer, expected.answer ?? null) : null;
  return {
    e2eLatencyMs: latencyMs,
    inputTokens: response.usage.inputTokens,
    outputTokens: response.usage.outputTokens,
    steps,
    stepEfficiency: expected?.minSteps && steps > 0 ? Math.min(1, expected.minSteps / steps) : null,
    executionAccuracy: correct == null ? null : correct ? 1 : 0,
    loops: response.loop?.llmCalls ?? null,
    toolCalls: response.loop?.toolCalls ?? null,
    redundantToolCalls: response.loop?.redundantToolCalls ?? null,
  };
}

/** Scores that arrive later, from the judge model, once the answer is written. */
export function evaluationMetrics(evaluation: EvaluationResponse): MetricValues {
  const m = evaluation.metrics;
  return {
    faithfulness: m.faithfulness,
    answerRelevancy: m.answerRelevancy,
    contextUtilization: m.contextUtilization,
    factualCorrectness: m.factualCorrectness,
    judgeScore: m.judgeScore,
    judgePass: m.judgePass,
  };
}

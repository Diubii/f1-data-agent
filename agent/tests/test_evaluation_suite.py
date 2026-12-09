import unittest
from unittest.mock import patch

from f1agent import evaluation
from f1agent.config import ModelConfig

JUDGE = ModelConfig(id="judge-model", label="Judge", provider="google", location="remote", model="judge")
VERDICT = {"criteria": [], "passed": True, "feedback": "OK", "score": 1.0, "usage": None}


async def fake_judge(*args, **kwargs):
    return VERDICT


class EvaluationSuiteTest(unittest.IsolatedAsyncioTestCase):
    async def test_judge_suite_runs_the_judge_alone(self):
        with (
            patch.object(evaluation, "build_llm", return_value=object()),
            patch.object(evaluation, "_judge", fake_judge),
            patch.object(evaluation, "_ragas_components", side_effect=AssertionError("RAGAS must not run")),
        ):
            result = await evaluation.evaluate_answer(JUDGE, "Q?", "A.", ["ctx"], None, suite="judge")

        self.assertEqual(result["suite"], "judge")
        self.assertEqual(result["metrics"]["judgeScore"], 1.0)
        self.assertEqual(result["metrics"]["judgePass"], 1.0)
        for name in evaluation.RAGAS_METRICS:
            self.assertIsNone(result["metrics"][name])
        self.assertEqual(result["errors"], {})

    async def test_full_suite_also_runs_ragas(self):
        with (
            patch.object(evaluation, "build_llm", return_value=object()),
            patch.object(evaluation, "_judge", fake_judge),
            patch.object(evaluation, "_ragas_components", side_effect=RuntimeError("ragas reached")),
        ):
            with self.assertRaisesRegex(RuntimeError, "ragas reached"):
                await evaluation.evaluate_answer(JUDGE, "Q?", "A.", ["ctx"], None)


if __name__ == "__main__":
    unittest.main()

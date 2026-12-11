import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage

from f1agent import evaluation
from f1agent.config import ModelConfig

LOCAL = ModelConfig(id="qwen", label="Qwen", provider="ollama", location="local", model="qwen3.5:4b")
REMOTE = ModelConfig(id="gemini", label="Gemini", provider="google", location="remote", model="gemini")

CRITERION = {"score": 4, "comment": "Fine."}
VERDICT = evaluation.LocalJudgeVerdict(
    groundedness=CRITERION,
    completeness=CRITERION,
    scope=CRITERION,
    interpretation={"score": None, "comment": "Not ambiguous."},
    citation=CRITERION,
    correctness=CRITERION,
    passed=True,
    feedback="OK",
)


def reply(content: str, done_reason: str, output_tokens: int) -> AIMessage:
    return AIMessage(
        content=content,
        response_metadata={"done_reason": done_reason},
        usage_metadata={"input_tokens": 100, "output_tokens": output_tokens, "total_tokens": 100 + output_tokens},
    )


CUT = {"raw": reply("", "length", 16384), "parsed": None, "parsing_error": "Invalid json output: "}
GOOD = {"raw": reply("{...}", "stop", 500), "parsed": VERDICT, "parsing_error": None}


class FakeLLM:
    """Stands in for the judge model: hands out the given structured outputs and records the calls."""

    def __init__(self, outputs: list[dict], calls: list, thinking):
        self.outputs, self.calls, self.thinking, self.num_predict = outputs, calls, thinking, 16384

    def with_structured_output(self, schema, include_raw=False):
        self.calls.append((self.thinking, schema))
        return self

    async def ainvoke(self, prompt):
        return self.outputs.pop(0)


class JudgeFallbackTest(unittest.IsolatedAsyncioTestCase):
    def fake(self, outputs: list[dict]):
        calls: list = []
        return calls, (lambda cfg, thinking=None: FakeLLM(outputs, calls, thinking))

    async def test_local_thinking_judge_cut_at_cap_is_asked_again_without_thinking(self):
        calls, make = self.fake([CUT, GOOD])
        with patch.object(evaluation, "_judge_llm", make), patch.object(evaluation, "ollama_thinks", return_value=True):
            result = await evaluation._judge(LOCAL, "Q?", "A.", ["ctx"], "ref")

        self.assertEqual(calls, [(None, evaluation.LocalJudgeVerdict), (False, evaluation.LocalJudgeVerdict)])
        self.assertTrue(result["passed"])
        self.assertEqual(result["usage"], {"inputTokens": 200, "outputTokens": 16884})
        self.assertIn("16384 token cap while thinking", result["note"])

    async def test_verdict_on_first_reply_has_no_note(self):
        calls, make = self.fake([GOOD])
        with patch.object(evaluation, "_judge_llm", make):
            result = await evaluation._judge(LOCAL, "Q?", "A.", ["ctx"], None)

        self.assertEqual(len(calls), 1)
        self.assertIsNone(result["note"])
        correctness = next(c for c in result["criteria"] if c["id"] == "correctness")
        self.assertIsNone(correctness["score"])  # no verified answer

    async def test_both_replies_without_verdict_explain_why(self):
        _, make = self.fake([CUT, CUT])
        with patch.object(evaluation, "_judge_llm", make), patch.object(evaluation, "ollama_thinks", return_value=True):
            with self.assertRaisesRegex(ValueError, "asked again with thinking off, the reply hit the 16384 token cap"):
                await evaluation._judge(LOCAL, "Q?", "A.", ["ctx"], None)

    async def test_remote_judge_is_not_asked_again(self):
        calls, make = self.fake([{"raw": reply("not json", "stop", 10), "parsed": None, "parsing_error": "bad"}])
        with patch.object(evaluation, "_judge_llm", make):
            with self.assertRaisesRegex(ValueError, "does not fit the rubric"):
                await evaluation._judge(REMOTE, "Q?", "A.", ["ctx"], None)

        self.assertEqual(calls, [(None, evaluation.JudgeVerdict)])

    def test_local_schema_caps_comment_and_feedback(self):
        schema = evaluation.LocalJudgeVerdict.model_json_schema()
        self.assertEqual(schema["$defs"]["Criterion"]["properties"]["comment"]["maxLength"], evaluation.COMMENT_MAX_CHARS)
        self.assertEqual(schema["properties"]["feedback"]["maxLength"], evaluation.FEEDBACK_MAX_CHARS)
        self.assertNotIn("maxLength", str(evaluation.JudgeVerdict.model_json_schema()))


if __name__ == "__main__":
    unittest.main()

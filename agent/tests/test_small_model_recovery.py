import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from f1agent.graph import described_calls, stream_agent, text_tool_calls
from f1agent.math_tools import MATH_TOOLS, avg_numbers, div_numbers, sum_numbers

from test_goal_anchoring import RecordingModel


@tool
def query_updates(team: str, grand_prix: str = "") -> str:
    """Count updates."""
    return f"TOTAL updates: {len(team) + len(grand_prix)}"


TOOLS = [query_updates, *MATH_TOOLS]


async def run(responses):
    model = RecordingModel(responses=responses)
    with patch("f1agent.graph.get_tools", return_value=TOOLS):
        events = [event async for event in stream_agent(model, "Updates?")]
    return model, events[-1]["response"]


class MathArgumentsTest(unittest.TestCase):
    def test_figures_as_separate_arguments(self):
        self.assertEqual(sum_numbers.invoke({"a": "4", "b": 5, "c": "5"}), "Sum of 3 numbers: 4 + 5 + 5 = 14")
        self.assertIn("= 2.75", avg_numbers.invoke({"x": 2.5, "y": 3}))
        self.assertEqual(div_numbers.invoke({"a": 58, "b": 32}), "Quotient: 58 / 32 = 1.8125")

    def test_data_filters_are_never_figures(self):
        self.assertEqual(sum_numbers.invoke({"season": 2025, "a": 4, "b": 5}), "Sum of 2 numbers: 4 + 5 = 9")
        self.assertIn("No number", div_numbers.invoke({"season": 2026, "dividend": "query_updates", "divisor": 100}))
        self.assertIn("No numbers to add", sum_numbers.invoke({}))


class TextToolCallsTest(unittest.TestCase):
    def test_reads_calls_written_as_json(self):
        names = {"query_updates", "read_event"}
        text = 'First {"name": "read_event", "parameters": {"Season": "2025", "Grand_Prix": "Monaco", "team": ""}}; ' \
               'then {"name":"query_updates","parameters{"team":"Williams","season":"2026"}}'
        calls = text_tool_calls(text, names)
        self.assertEqual([(c["name"], c["args"]) for c in calls], [
            ("read_event", {"season": "2025", "grand_prix": "Monaco"}),
            ("query_updates", {"team": "Williams", "season": "2026"}),
        ])
        self.assertEqual(text_tool_calls('{"name": "web_search", "parameters": {"query": "x"}}', names), [])

    def test_described_calls(self):
        names = {"div", "query_updates", "sum"}
        self.assertEqual(described_calls("div(58, 32) = 1.8125", names), ["div"])
        self.assertEqual(described_calls('I need to call the tool "query_updates" first', names), ["query_updates"])
        self.assertEqual(described_calls("McLaren declared 14 updates in total.", names), [])


class RecoveryInTheLoopTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_call_written_as_text_runs(self):
        model, response = await run([
            AIMessage(content='{"name": "query_updates", "parameters": {"team": "mclaren"}}'),
            AIMessage(content="McLaren: 7 updates."),
        ])
        self.assertEqual([c["name"] for c in response["toolCalls"]], ["query_updates"])
        self.assertEqual(response["answer"], "McLaren: 7 updates.")

    async def test_math_asked_with_its_data_waits_for_the_figures(self):
        model, response = await run([
            AIMessage(content="", tool_calls=[
                {"name": "query_updates", "args": {"team": "ab"}, "id": "q"},
                {"name": "sum", "args": {"numbers": [1, 2]}, "id": "early"},
            ]),
            AIMessage(content="", tool_calls=[{"name": "sum", "args": {"numbers": [1, 2]}, "id": "late"}]),
            AIMessage(content="3 updates."),
        ])
        self.assertEqual([(c["name"], c["output"]) for c in response["toolCalls"]], [
            ("query_updates", "TOTAL updates: 2"), ("sum", "Sum of 2 numbers: 1 + 2 = 3"),
        ])
        self.assertEqual(response["loop"]["toolCalls"], 2)
        self.assertEqual(response["loop"]["redundantToolCalls"], 0)
        self.assertTrue(all("Not run" not in c for c in response["contexts"]))

    async def test_a_reply_that_describes_calls_is_asked_to_make_them(self):
        model, response = await run([
            AIMessage(content="The ratio is div(58, 32) = 1.81."),
            AIMessage(content="", tool_calls=[{"name": "div", "args": {"dividend": 58, "divisor": 32}, "id": "d"}]),
            AIMessage(content="1.8125 times."),
        ])
        self.assertEqual([c["name"] for c in response["toolCalls"]], ["div"])
        self.assertEqual(response["answer"], "1.8125 times.")
        self.assertIn("describes tool calls (div)", model.requests[1][-1].content)

    async def test_a_nudge_answered_without_calls_ends_the_run(self):
        model, response = await run([
            AIMessage(content="I will call the tool query_updates."), AIMessage(content="No data, sorry."),
        ])
        self.assertEqual(len(model.requests), 2)
        self.assertEqual(response["answer"], "No data, sorry.")

    async def test_describing_calls_is_nudged_at_most_twice(self):
        plan = AIMessage(content="I will call the tool query_updates.")
        call = AIMessage(content="", tool_calls=[{"name": "query_updates", "args": {"team": "a"}, "id": "1"}])
        call2 = AIMessage(content="", tool_calls=[{"name": "query_updates", "args": {"team": "b"}, "id": "2"}])
        model, response = await run([plan, call, plan, call2, plan])
        self.assertEqual(len(model.requests), 5)  # the third plan is the answer: no more nudges
        self.assertEqual(response["answer"], "I will call the tool query_updates.")

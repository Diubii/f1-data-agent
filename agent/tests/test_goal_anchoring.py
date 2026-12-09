import asyncio
import json
import unittest
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import Field

from f1agent.config import ModelConfig
from f1agent.graph import stream_agent, system_prompt
from f1agent.llms import retry_transient
from f1agent.server import RunBody, run_stream


class RecordingModel(FakeMessagesListChatModel):
    requests: list[list[BaseMessage]] = Field(default_factory=list)
    tools_enabled: list[bool] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=tools, **kwargs)

    def _generate(self, messages, *args, **kwargs):
        self.requests.append(messages)
        self.tools_enabled.append(bool(kwargs.get("tools")))
        return super()._generate(messages, *args, **kwargs)


def lookup(grand_prix: str):
    return {
        "name": "query_updates",
        "args": {"season": 2024, "team": "Ferrari", "grand_prix": grand_prix},
        "id": grand_prix,
    }


class GoalAnchoringTest(unittest.IsolatedAsyncioTestCase):
    async def test_reminder_follows_complete_tool_batches_and_stays_out_of_history(self):
        query = "  How many Ferrari upgrades at Monaco, Belgium and Italy in 2024?\n"
        disabled = frozenset({"list_events", "read_event"})
        model = RecordingModel(responses=[
            AIMessage(content="", tool_calls=[lookup("Monaco"), lookup("Belgian")]),
            AIMessage(content="", tool_calls=[lookup("Italian")]),
            AIMessage(content="Monaco: 1. Belgian: 2. Italian: 9."),
        ])

        events = [event async for event in stream_agent(model, query, data_source="json", disabled_tools=disabled)]

        self.assertEqual(len(model.requests), 3)
        for messages, tool_ids in zip(model.requests, [set(), {"Monaco", "Belgian"}, {"Italian"}]):
            with self.subTest(tool_ids=tool_ids):
                self.assertIsInstance(messages[0], SystemMessage)
                self.assertEqual(messages[0].content, system_prompt(False, "json", disabled))
                self.assertEqual([m for m in messages if isinstance(m, HumanMessage)], [messages[1]])
                self.assertEqual(messages[1].content, query)
                if tool_ids:
                    batch = messages[-len(tool_ids):]
                    self.assertTrue(all(isinstance(m, ToolMessage) for m in batch))
                    self.assertEqual({m.tool_call_id for m in batch}, tool_ids)
                    previous_call = messages[-len(tool_ids) - 1]
                    self.assertEqual({call["id"] for call in previous_call.tool_calls}, tool_ids)
                    self.assertIn(f"\n<original_request>\n{query}\n</original_request>\n", batch[-1].content)
                    self.assertTrue(all("<original_request>" not in str(m.content) for m in messages[:-1]))
                else:
                    self.assertEqual(len(messages), 2)

        tool_results = [e["id"] for e in events if e["type"] == "tool_result"]
        self.assertCountEqual(tool_results[:2], ["Monaco", "Belgian"])
        self.assertEqual(tool_results[2:], ["Italian"])
        response = events[-1]["response"]
        history = response["raw"]["messages"]
        self.assertEqual([m["type"] for m in history], ["human", "ai", "tool", "tool", "ai", "tool", "ai"])
        self.assertEqual(history[0]["data"]["content"], query)
        self.assertNotIn("<original_request>", json.dumps(history))
        self.assertEqual(response["stepCount"], 6)

    async def test_duplicate_requests_are_skipped_and_force_a_final_answer_after_two_batches(self):
        executed = []

        @tool
        def list_documents(season: int, grand_prix: str | None = None) -> str:
            """List available documents."""
            executed.append((season, grand_prix))
            return f"Season {season}: 21 documents"

        model = RecordingModel(responses=[
            AIMessage(content="", tool_calls=[
                {"name": "list_documents", "args": {"season": "2026"}, "id": "first"},
                {"name": "list_documents", "args": {"season": 2026}, "id": "same-batch"},
            ]),
            AIMessage(content="", tool_calls=[
                {"name": "list_documents", "args": {"season": 2026, "grand_prix": None}, "id": "repeated"},
                {"name": "list_documents", "args": {"season": 2025}, "id": "new"},
            ]),
            AIMessage(content="", tool_calls=[
                {"name": "list_documents", "args": {"season": 2025}, "id": "only-duplicate"},
            ]),
            AIMessage(content="", tool_calls=[
                {"name": "list_documents", "args": {"season": 2026}, "id": "again-duplicate"},
            ]),
            AIMessage(content="2026: 21 documents."),
        ])

        with patch("f1agent.graph.get_tools", return_value=[list_documents]):
            events = [event async for event in stream_agent(model, "How many documents are available for 2026?")]

        self.assertCountEqual(executed, [(2026, None), (2025, None)])
        self.assertEqual(model.tools_enabled, [True, True, True, True, False])
        self.assertIn("Give the final answer now", model.requests[-1][0].content)
        results = [e for e in events if e["type"] == "tool_result"]
        self.assertEqual([e["id"] for e in results], ["first", "same-batch", "repeated", "new", "only-duplicate", "again-duplicate"])
        self.assertTrue(all("already attempted" in results[i]["output"] for i in [1, 2, 4, 5]))
        response = events[-1]["response"]
        self.assertEqual(response["answer"], "2026: 21 documents.")
        self.assertEqual(response["stepCount"], 7)
        self.assertFalse(response["loop"]["stepLimitHit"])
        self.assertEqual(response["loop"]["toolCalls"], 2)
        self.assertEqual(response["loop"]["redundantToolCalls"], 4)
        self.assertEqual(response["contexts"], [
            "[list_documents] Season 2026: 21 documents", "[list_documents] Season 2025: 21 documents",
        ])

    async def test_a_new_call_after_repeats_runs_instead_of_ending_the_run(self):
        executed = []

        @tool
        def list_documents(season: int) -> str:
            """List available documents."""
            executed.append(season)
            return f"Season {season}: 21 documents"

        def call(season, call_id):
            return AIMessage(content="", tool_calls=[{"name": "list_documents", "args": {"season": season}, "id": call_id}])

        model = RecordingModel(responses=[
            call(2026, "first"), call(2026, "repeat-1"), call(2026, "repeat-2"),
            call(2025, "new-while-answering"),  # tools are off, the model asks anyway
            AIMessage(content="2025 and 2026: 21 documents each."),
        ])
        with patch("f1agent.graph.get_tools", return_value=[list_documents]):
            events = [event async for event in stream_agent(model, "Documents in 2025 and 2026?")]

        self.assertEqual(executed, [2026, 2025])
        self.assertEqual(model.tools_enabled, [True, True, True, False, True])
        self.assertEqual(events[-1]["response"]["answer"], "2025 and 2026: 21 documents each.")

    async def test_text_with_a_tool_call_while_answering_keeps_the_text(self):
        @tool
        def list_documents(season: int) -> str:
            """List available documents."""
            return f"Season {season}: 21 documents"

        def call(call_id, content=""):
            return AIMessage(content=content, tool_calls=[{"name": "list_documents", "args": {"season": 2026}, "id": call_id}])

        model = RecordingModel(responses=[
            call("first"), call("repeat-1"), call("repeat-2"), call("ignored", "2026: 21 documents."),
        ])
        with patch("f1agent.graph.get_tools", return_value=[list_documents]):
            events = [event async for event in stream_agent(model, "Documents in 2026?")]

        self.assertEqual(events[-1]["response"]["answer"], "2026: 21 documents.")
        self.assertEqual(len(model.requests), 4)

    async def test_distinct_requests_still_report_the_step_limit(self):
        model = RecordingModel(responses=[
            AIMessage(content="", tool_calls=[lookup(name)]) for name in ("Monaco", "Belgian", "Italian")
        ])
        with patch("f1agent.graph.RECURSION_LIMIT", 5):
            events = [event async for event in stream_agent(model, "Keep looking up races", data_source="json")]

        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue(events[-1]["response"]["loop"]["stepLimitHit"])

    async def test_disconnect_cancels_retry_while_sending_an_event(self):
        retry_sent = asyncio.Event()
        retry_cancelled = asyncio.Event()

        async def provider_unavailable():
            raise RuntimeError("UNAVAILABLE")

        class RetryingModel(RecordingModel):
            async def _agenerate(self, messages, *args, **kwargs):
                try:
                    return await retry_transient(provider_unavailable)
                except asyncio.CancelledError:
                    retry_cancelled.set()
                    raise

        async def send(message):
            if message["type"] == "http.response.body":
                self.assertEqual(json.loads(message["body"])["type"], "retry")
                retry_sent.set()
                await asyncio.Future()  # The client disconnects before the send completes.

        async def receive():
            await retry_sent.wait()
            return {"type": "http.disconnect"}

        config = ModelConfig("test", "Test model", "google", "remote", "test")
        model = RetryingModel(responses=[])
        with patch("f1agent.server._prepare", return_value=(config, model, frozenset())):
            response = await run_stream(RunBody(query="How many upgrades?", modelId="test"))

        scope = {"type": "http", "asgi": {"spec_version": "2.3"}}
        await asyncio.wait_for(response(scope, receive, send), timeout=2)
        await asyncio.wait_for(retry_cancelled.wait(), timeout=2)

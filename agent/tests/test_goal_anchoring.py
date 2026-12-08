import asyncio
import json
import unittest
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import Field

from f1agent.config import ModelConfig
from f1agent.graph import stream_agent, system_prompt
from f1agent.llms import retry_transient
from f1agent.server import RunBody, run_stream


class RecordingModel(FakeMessagesListChatModel):
    requests: list[list[BaseMessage]] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=tools, **kwargs)

    def _generate(self, messages, *args, **kwargs):
        self.requests.append(messages)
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
                self.assertEqual([m for m in messages if isinstance(m, HumanMessage)], [messages[1], messages[-1]])
                self.assertEqual(messages[1].content, query)
                self.assertIn(f"\n<original_request>\n{query}\n</original_request>\n", messages[-1].content)
                if tool_ids:
                    batch = messages[-len(tool_ids) - 1:-1]
                    self.assertTrue(all(isinstance(m, ToolMessage) for m in batch))
                    self.assertEqual({m.tool_call_id for m in batch}, tool_ids)
                    previous_call = messages[-len(tool_ids) - 2]
                    self.assertEqual({call["id"] for call in previous_call.tool_calls}, tool_ids)
                else:
                    self.assertEqual(len(messages), 3)

        tool_results = [e["id"] for e in events if e["type"] == "tool_result"]
        self.assertCountEqual(tool_results[:2], ["Monaco", "Belgian"])
        self.assertEqual(tool_results[2:], ["Italian"])
        response = events[-1]["response"]
        history = response["raw"]["messages"]
        self.assertEqual([m["type"] for m in history], ["human", "ai", "tool", "tool", "ai", "tool", "ai"])
        self.assertEqual(history[0]["data"]["content"], query)
        self.assertEqual(response["stepCount"], 6)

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

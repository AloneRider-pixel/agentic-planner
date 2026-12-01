"""Offline unit tests. FakeLLM only scripts the model's replies so control flow can be tested without network."""
import json
import unittest

import requests

from agent.core import Agent
from agent.faults import FaultInjector
from agent.llm import extract_json
from agent.tools import ToolError, calculator, read_file


class FakeLLM:
    calls = 0

    def __init__(self, replies):
        self.replies = list(replies)

    def chat_json(self, messages, **kw):
        self.calls += 1
        return self.replies.pop(0)


class ToolTests(unittest.TestCase):
    def test_calculator(self):
        self.assertEqual(calculator("(1,200 - 900) / 900 * 100"), "33.333333")

    def test_calculator_rejects_code(self):
        with self.assertRaises(ToolError):
            calculator("__import__('os').system('ls')")

    def test_division_by_zero(self):
        with self.assertRaises(ToolError):
            calculator("1/0")

    def test_read_file_blocks_escape(self):
        with self.assertRaises(ToolError):
            read_file("../secret.txt")

    def test_extract_json_from_fence(self):
        self.assertEqual(extract_json('text ```json\n{"a": 1}\n``` more'), {"a": 1})
        self.assertIsNone(extract_json("no json here"))


class AgentTests(unittest.TestCase):
    def make(self, replies, fault=None):
        return Agent(llm=FakeLLM(replies), faults=FaultInjector(fault), log=lambda *_: None)

    def test_unknown_tool_is_reported_to_model(self):
        ok, text = self.make([]).call_tool("nope", {})
        self.assertFalse(ok)
        self.assertIn("unknown tool", text)

    def test_transient_failure_is_retried(self):
        a = self.make([], "calculator:timeout:1")
        ok, text = a.call_tool("calculator", {"expression": "2+2"})
        self.assertTrue(ok)
        self.assertEqual(text, "4")
        self.assertEqual(a.trace[0]["kind"], "transient_error")

    def test_persistent_failure_returns_error(self):
        a = self.make([], "calculator:timeout:9")
        ok, text = a.call_tool("calculator", {"expression": "2+2"})
        self.assertFalse(ok)
        self.assertIn("keeps failing", text)

    def test_step_self_corrects_after_tool_error(self):
        replies = [
            {"thought": "try", "action": {"tool": "calculator", "args": {"expression": "ten plus two"}}},
            {"thought": "that failed, use digits", "action": {"tool": "calculator", "args": {"expression": "10+2"}}},
            {"thought": "done", "step_done": True, "result": "12"},
        ]
        ok, text = self.make(replies).run_step("g", {"id": 1, "description": "add"}, [])
        self.assertTrue(ok)
        self.assertEqual(text, "12")

    def test_step_gives_up_after_budget(self):
        bad = {"thought": "x", "action": {"tool": "calculator", "args": {"expression": "???"}}}
        ok, text = self.make([bad] * 6).run_step("g", {"id": 1, "description": "x"}, [])
        self.assertFalse(ok)

    def test_failed_step_triggers_one_replan_and_is_reported(self):
        bad = {"thought": "x", "action": {"tool": "calculator", "args": {"expression": "???"}}}
        replies = [
            {"understanding": "u", "steps": [{"id": 1, "description": "s1", "suggested_tool": "calculator"}]},
            *[bad] * 6,
            {"understanding": "u2", "steps": [{"id": 2, "description": "s2", "suggested_tool": "calculator"}]},
            {"thought": "ok", "action": {"tool": "calculator", "args": {"expression": "1+1"}}},
            {"thought": "done", "step_done": True, "result": "2"},
            {"title": "t", "answer": "2", "key_facts": [], "limitations": [], "confidence": "medium"},
        ]
        r = self.make(replies).run("goal")
        self.assertEqual(len(r["failed_steps"]), 1)
        self.assertEqual(r["tool_calls"][-1]["observation"], "2")


if __name__ == "__main__":
    unittest.main()

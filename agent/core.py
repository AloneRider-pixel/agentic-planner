"""Plan -> execute step by step with tools -> self-correct -> structured report."""
import json
import time

import requests

from .faults import FaultInjector
from .llm import LLMClient, LLMError
from .tools import TOOLS, ToolError, describe_tools

MAX_ACTIONS_PER_STEP = 6
TRANSIENT_RETRIES = 2

PLAN_PROMPT = """You are the planner of an autonomous research agent.
Tools available:
{tools}

Break the user's goal into 2-6 concrete steps that the tools can carry out.
If the goal is ambiguous, state the assumption you will make.
Reply with one JSON object only:
{{"understanding": "...", "assumptions": ["..."],
  "steps": [{{"id": 1, "description": "...", "suggested_tool": "tool name or none"}}]}}"""

STEP_PROMPT = """You are executing ONE step of a plan for an autonomous agent.
Tools available:
{tools}

Reply with one JSON object only, either
{{"thought": "short reasoning", "action": {{"tool": "name", "args": {{...}}}}}}
to call a tool, or
{{"thought": "short reasoning", "step_done": true, "result": "what this step established, with exact numbers and the tool call they came from"}}
when the step is complete. If a tool returned an ERROR, read it and change your approach (different query, exact title, other tool).
Never invent numbers: use values that appeared in tool results, and use the calculator for arithmetic.
For numeric facts about a place (area, population, elevation) call wikidata_facts with the exact page title first; use wiki_page only for text context."""

REPLAN_PROMPT = """A step of your plan failed after several attempts. Produce a revised list of the REMAINING steps
(an alternative approach), as the same JSON object format as the plan. If the goal cannot be met, return an empty steps list."""

REPORT_PROMPT = """Write the final report for the user's goal using ONLY the step results below.
Reply with one JSON object only:
{{"title": "...", "answer": "direct answer to the goal", "key_facts": [{{"fact": "...", "from_step": 1}}],
  "reasoning_summary": "why the agent did what it did", "limitations": ["..."], "confidence": "low|medium|high"}}
If a step failed, say so in limitations and do not fill the gap with guesses."""


class Agent:
    def __init__(self, llm=None, faults=None, log=print, trace_path=None):
        self.llm = llm or LLMClient()
        self.faults = faults or FaultInjector()
        self.log = log
        self.trace_path = trace_path
        self.trace = []

    # ---------- logging ----------
    def event(self, kind, **data):
        rec = {"t": round(time.time(), 2), "kind": kind, **data}
        self.trace.append(rec)
        if self.trace_path:
            with open(self.trace_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def say(self, text):
        self.log(text)

    # ---------- tool execution with recovery ----------
    def call_tool(self, name, args):
        """Returns (ok, text). Transient errors are retried with backoff; tool errors go back to the model."""
        if name not in TOOLS:
            return False, f"ERROR: unknown tool '{name}'. Available: {', '.join(TOOLS)}"
        fn = TOOLS[name][0]
        if not isinstance(args, dict):
            return False, "ERROR: args must be a JSON object"
        for attempt in range(1, TRANSIENT_RETRIES + 2):
            try:
                self.faults.maybe_fail(name)
                return True, fn(**args)
            except ToolError as exc:
                return False, f"ERROR: {exc}"
            except TypeError as exc:
                return False, f"ERROR: bad arguments for {name}: {exc}"
            except (requests.RequestException, ValueError, RuntimeError) as exc:
                self.event("transient_error", tool=name, attempt=attempt, error=str(exc))
                self.say(f"      ! transient failure in {name} (attempt {attempt}): {exc}")
                if attempt > TRANSIENT_RETRIES:
                    return False, f"ERROR: {name} keeps failing ({exc}). Try another approach or tool."
                self.say(f"      -> retrying after backoff")
                time.sleep(attempt)
        return False, "ERROR: unreachable"

    # ---------- phases ----------
    def make_plan(self, goal, extra=""):
        msgs = [{"role": "system", "content": PLAN_PROMPT.format(tools=describe_tools())},
                {"role": "user", "content": goal + extra}]
        plan = self.llm.chat_json(msgs)
        steps = plan.get("steps", [])
        if not isinstance(steps, list):
            raise LLMError("plan has no steps list")
        return plan

    def run_step(self, goal, step, done_results):
        history = [{"role": "system", "content": STEP_PROMPT.format(tools=describe_tools())},
                   {"role": "user", "content": json.dumps({
                       "goal": goal, "current_step": step, "results_of_earlier_steps": done_results})}]
        for n in range(1, MAX_ACTIONS_PER_STEP + 1):
            msg = self.llm.chat_json(history)
            thought = msg.get("thought", "")
            if msg.get("step_done"):
                self.say(f"    thought: {thought}")
                return True, str(msg.get("result", ""))
            action = msg.get("action") or {}
            name, args = action.get("tool"), action.get("args", {})
            self.say(f"    thought: {thought}")
            self.say(f"    action : {name}({json.dumps(args, ensure_ascii=False)})")
            ok, obs = self.call_tool(name, args)
            self.event("tool_call", step=step.get("id"), tool=name, args=args, ok=ok, observation=obs[:600])
            self.say(f"    result : {'OK' if ok else 'FAILED'} {obs[:240].replace(chr(10), ' | ')}")
            history += [{"role": "assistant", "content": json.dumps(msg)},
                        {"role": "user", "content": f"OBSERVATION ({'ok' if ok else 'error'}): {obs}"}]
        return False, f"step did not finish within {MAX_ACTIONS_PER_STEP} actions"

    def run(self, goal):
        self.say(f"GOAL: {goal}\n")
        plan = self.make_plan(goal)
        self.event("plan", plan=plan)
        self.say("PLAN (agent's own, before acting):")
        self.say(f"  understanding: {plan.get('understanding')}")
        for a in plan.get("assumptions", []) or []:
            self.say(f"  assumption   : {a}")
        for s in plan["steps"]:
            self.say(f"  {s.get('id')}. {s.get('description')}  [tool: {s.get('suggested_tool')}]")
        self.say("")

        results, failures, replans = [], [], 0
        queue = list(plan["steps"])
        while queue:
            step = queue.pop(0)
            self.say(f"STEP {step.get('id')}: {step.get('description')}")
            ok, text = self.run_step(goal, step, results)
            self.event("step", step=step.get("id"), ok=ok, result=text)
            if ok:
                results.append({"step": step.get("id"), "description": step.get("description"), "result": text})
                self.say(f"  => done: {text[:300]}\n")
                continue
            failures.append({"step": step.get("id"), "reason": text})
            self.say(f"  => FAILED: {text}")
            if replans >= 1:
                self.say("  => no replans left, continuing and reporting the gap\n")
                continue
            replans += 1
            self.say("  => replanning remaining work\n")
            revised = self.make_plan(
                goal, "\n\n" + REPLAN_PROMPT + "\nCompleted: " + json.dumps(results) +
                "\nFailed step: " + json.dumps(step) + "\nReason: " + text)
            self.event("replan", plan=revised)
            queue = list(revised.get("steps", []))
            for s in queue:
                self.say(f"  revised {s.get('id')}. {s.get('description')}")
            self.say("")

        report = self.llm.chat_json([
            {"role": "system", "content": REPORT_PROMPT},
            {"role": "user", "content": json.dumps({"goal": goal, "plan": plan, "step_results": results,
                                                     "failed_steps": failures})}])
        report["goal"] = goal
        report["failed_steps"] = failures
        report["tool_calls"] = [e for e in self.trace if e["kind"] == "tool_call"]
        report["recovered_errors"] = [e for e in self.trace if e["kind"] == "transient_error"]
        report["llm_calls"] = self.llm.calls
        self.event("report", report=report)
        return report


def report_to_markdown(r):
    lines = [f"# {r.get('title', 'Report')}", "", f"**Goal:** {r['goal']}", "",
             f"**Answer:** {r.get('answer')}", "", "## Key facts"]
    lines += [f"- {f.get('fact')} (step {f.get('from_step')})" for f in r.get("key_facts", [])]
    lines += ["", "## Why the agent did this", str(r.get("reasoning_summary", "")), "", "## Limitations"]
    lines += [f"- {x}" for x in r.get("limitations", [])]
    lines += ["", f"Confidence: {r.get('confidence')}",
              f"Tool calls: {len(r['tool_calls'])}, recovered transient errors: {len(r['recovered_errors'])}, "
              f"failed steps: {len(r['failed_steps'])}, LLM calls: {r['llm_calls']}"]
    return "\n".join(lines)

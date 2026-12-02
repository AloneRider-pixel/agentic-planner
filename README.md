# Agentic Planner

A small command-line agent. It takes a goal in plain language, writes a visible plan, runs the plan step by step with tools, recovers from tool failures, and prints a structured final report.

## Setup

    python3 -m venv .venv && . .venv/bin/activate
    pip install -r requirements.txt

Python 3.9+ and the `requests` package. No API key is needed by default.

## Run

    python3 main.py "Find the area in square kilometres of Haldwani and Dehradun from public sources and compute how many times larger Dehradun is." --inject-failure wiki_search:timeout:1 --out runs/demo

- `--inject-failure tool:kind:count` makes a tool fail on purpose. Kinds: `timeout`, `badresponse`, `error`.
- `--cache FILE` records every LLM reply to FILE and replays it on the next run. This lets an interrupted run resume. `./run.sh NAME "GOAL"` wraps this.
- Output: `<out>.md` (report), `<out>.json` (structured result), `<out>.trace.jsonl` (every plan, call and result).

## LLM settings (environment variables)

- `LLM_BASE_URL` (default: the free anonymous endpoint `https://text.pollinations.ai/openai`)
- `LLM_API_KEY` (optional), `LLM_MODEL` (default `openai`)
- `LLM_MIN_INTERVAL` seconds between calls. The free endpoint allows about one reply per 45 seconds per IP, so runs are slow. Any OpenAI-compatible endpoint works.

## Layout

- `agent/core.py`: planner prompt, step loop, retry on transient errors, replanning after a failed step, final report.
- `agent/tools.py`: `calculator` (safe arithmetic), `wiki_search`, `wiki_page`, `wikidata_facts` (live Wikipedia and Wikidata APIs), `read_file`.
- `agent/faults.py`: deliberate failure injection.
- `agent/llm.py`: OpenAI-compatible client with rate-limit waiting and the record/replay cache.
- `tests/test_agent.py`: unit tests, run with `python3 -m unittest discover tests`.
- `1-architecture.png` / `architecture.dot`: component and control-flow diagram.
- `runs/`: sample transcripts.

## How this meets the brief

| Requirement | Where it lives |
|---|---|
| Autonomous, LLM-driven, no hard-coded answers or predefined rules | The plan, every tool choice, every argument and the final report come from the model (`agent/core.py`, `agent/llm.py`). Code only validates tool names and arguments and enforces limits (6 actions per step, 2 retries, 1 replan). |
| Perceive the environment | Tools read live Wikipedia and Wikidata and local files (`agent/tools.py`). Each observation goes back into the model's context. |
| Reason about goals | The agent writes a plan with its understanding and assumptions before acting. |
| Independent action, minimal supervision | One command, no prompts. It plans, calls tools, retries, replans and reports on its own. |
| Handles failure | Transient errors are retried with backoff. Tool errors are shown to the model, which changes its approach. A step that runs out of actions triggers a replan. `--inject-failure` forces a failure on demand. |
| Source code, README, install steps, repo link | This repo. Setup is above. Tests: `python3 -m unittest discover tests` (11 pass, offline). |

## Quick check without waiting on the free model

    python3 -m unittest discover tests
    cat runs/run1_failure_recovery.md        # finished run with an injected timeout that was recovered

A live run on the free endpoint takes 5 to 10 minutes. Set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` for a faster OpenAI-compatible endpoint.

![architecture](1-architecture.png)

## Limitations

- The free model is slow and can pick poor search queries, so steps sometimes use all 6 allowed actions and trigger a replan.
- Wikipedia text extracts do not include tables, so some figures (for example a city's census table) are not reachable. `wikidata_facts` covers some of them.
- Answers depend on live public data and can change between runs.
- No persistent memory between runs.

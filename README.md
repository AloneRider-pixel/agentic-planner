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
- `architecture.png` / `architecture.dot`: component and control-flow diagram.
- `runs/`: sample transcripts.

## Limitations

- The free model is slow and can pick poor search queries, so steps sometimes use all 6 allowed actions and trigger a replan.
- Wikipedia text extracts do not include tables, so some figures (for example a city's census table) are not reachable. `wikidata_facts` covers some of them.
- Answers depend on live public data and can change between runs.
- No persistent memory between runs.

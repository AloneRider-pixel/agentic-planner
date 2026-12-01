# Agentic Planner: write-up

**What it is.** A command-line agent. You give it a goal in plain language. It writes a visible plan with assumptions, runs each step with tools, recovers from tool failures, and prints a structured final report (Markdown and JSON, plus a JSONL trace of every plan, call and result).

**Design.**
- Planner: one LLM call returns a JSON plan (steps, tool hint per step, assumptions).
- Step executor: for each step the model picks a tool and arguments, or finishes the step. Tool names and arguments are validated first. At most 6 actions per step.
- Tools: calculator (safe arithmetic parser, no eval), wiki_search, wiki_page, wikidata_facts (live Wikipedia and Wikidata APIs), read_file.
- Failure handling: transient errors (timeouts, bad responses) are retried with backoff, twice. If it still fails, the error goes back to the model as an observation so it can change its query. If a step uses its whole action budget, the agent replans once.
- Fault injection: `--inject-failure tool:kind:count` forces a timeout, bad response or error so recovery can be shown on demand.
- Report: written by the model only from step results, with facts, limitations, confidence, tool call count and recovered errors.

**Sample runs (in `runs/`).**
1. `run1_failure_recovery`: area of Haldwani and Dehradun and the ratio. A wiki_search timeout was injected once. The agent retried, recovered and finished (4 tool calls, 1 recovered error).
2. `run2`: population of Uttarakhand versus Himachal Pradesh and the difference, no injected failure.

**Model and limits.** I used a free anonymous OpenAI-compatible endpoint (pollinations). It allows about one reply per 45 seconds per IP and has a daily cap of 100 replies, so runs are slow, and one run was paused until the cap reset and resumed from the reply cache (`--cache`). Any OpenAI-compatible endpoint works through `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`.

**Known weaknesses.** The free model sometimes picks poor search queries. Wikipedia extracts lack tables, so some figures are only reachable through Wikidata. Wikidata figures can mix definitions (city versus urban area), which the report notes as a limitation. Answers depend on live data. No memory between runs. 11 unit tests pass.

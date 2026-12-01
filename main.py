"""CLI: python main.py "your goal" [--inject-failure wiki_search:timeout:1] [--out runs/name]"""
import argparse
import json
import sys
from pathlib import Path

from agent.core import Agent, report_to_markdown
from agent.faults import FaultInjector
from agent.llm import LLMClient


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("goal")
    ap.add_argument("--inject-failure", help="tool:kind:count, kind in timeout|badresponse|error")
    ap.add_argument("--out", default="runs/latest", help="output prefix (writes .md, .json, .trace.jsonl)")
    ap.add_argument("--cache", help="record/replay file for LLM replies (resume or replay a run)")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    trace = out.with_suffix(".trace.jsonl")
    trace.write_text("")
    agent = Agent(llm=LLMClient(cache_path=a.cache), faults=FaultInjector(a.inject_failure), trace_path=str(trace))
    report = agent.run(a.goal)
    out.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    md = report_to_markdown(report)
    out.with_suffix(".md").write_text(md)
    print("\nFINAL REPORT\n" + md)
    return 0


if __name__ == "__main__":
    sys.exit(main())

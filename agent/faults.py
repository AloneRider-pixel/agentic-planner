"""Deliberate failure injection, used to show recovery. Spec: tool:kind:count e.g. wiki_search:timeout:1"""
import requests


class FaultInjector:
    def __init__(self, spec=None):
        self.remaining = {}
        if spec:
            tool, kind, count = spec.split(":")
            self.remaining[tool] = [kind, int(count)]

    def maybe_fail(self, tool):
        entry = self.remaining.get(tool)
        if not entry or entry[1] <= 0:
            return
        entry[1] -= 1
        if entry[0] == "timeout":
            raise requests.Timeout(f"injected timeout in {tool}")
        if entry[0] == "badresponse":
            raise ValueError(f"injected invalid response from {tool}")
        raise RuntimeError(f"injected failure in {tool}")

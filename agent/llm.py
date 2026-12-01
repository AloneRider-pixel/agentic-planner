"""Thin OpenAI-compatible chat client. No hard-coded answers: every decision comes from the model."""
import hashlib
import json
import os
import re
import time

import requests

DEFAULT_BASE_URL = "https://text.pollinations.ai/openai"  # anonymous, no key needed
DEFAULT_MODEL = "openai"


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, base_url=None, api_key=None, model=None, timeout=60, retries=3, cache_path=None):
        self.base_url = (base_url or os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key or os.getenv("LLM_API_KEY", "")
        self.model = model or os.getenv("LLM_MODEL") or DEFAULT_MODEL
        self.timeout = timeout
        self.retries = retries
        self.calls = 0
        self._last_call = 0.0
        self.cache_path = cache_path
        self.cache = {}
        if cache_path and os.path.exists(cache_path):
            for line in open(cache_path, encoding='utf-8'):
                rec = json.loads(line)
                self.cache[rec['key']] = rec['reply']
        # Free anonymous endpoint allows one reply per 45 s per IP; set LLM_MIN_INTERVAL=0 with your own key.
        default_gap = 46 if self.base_url == DEFAULT_BASE_URL.rstrip("/") else 0
        self.min_interval = float(os.getenv("LLM_MIN_INTERVAL", default_gap))

    def _respect_min_interval(self):
        wait = self.min_interval - (time.time() - self._last_call)
        if wait > 0:
            time.sleep(wait)

    def _url(self):
        if self.base_url.endswith("/chat/completions") or self.base_url.endswith("/openai"):
            return self.base_url
        return self.base_url + "/chat/completions"

    def chat(self, messages, temperature=0.2):
        """Record/replay: real model replies are stored per request so a long run can resume after an
        interruption (the free tier allows one reply per 45 s) and a finished run can be replayed exactly."""
        key = hashlib.sha256(json.dumps([self.model, messages, temperature], sort_keys=True).encode()).hexdigest()
        if key in self.cache:
            self.calls += 1
            return self.cache[key]
        reply = self._chat_live(messages, temperature)
        self.cache[key] = reply
        if self.cache_path:
            with open(self.cache_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"key": key, "reply": reply}, ensure_ascii=False) + "\n")
        return reply

    def _chat_live(self, messages, temperature):
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {"model": self.model, "messages": messages, "temperature": temperature}
        last = None
        attempt = 0
        while attempt < self.retries:
            self._respect_min_interval()
            try:
                self.calls += 1
                r = requests.post(self._url(), headers=headers, json=body, timeout=self.timeout)
                self._last_call = time.time()
                if r.status_code == 402 and "FREE_LIMIT" in r.text:
                    # free anonymous tier: 1 reply per ~45 s per IP. Wait as told; this is not a failure.
                    m = re.search(r"Retry after (\d+)s", r.text)
                    wait = int(m.group(1)) + 1 if m else 46
                    print(f"      (LLM free-tier rate limit, waiting {wait}s)", flush=True)
                    self.calls -= 1
                    time.sleep(wait)
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except (requests.RequestException, KeyError, ValueError) as exc:
                last = exc
                attempt += 1
                time.sleep(min(2 ** attempt, 8))
        raise LLMError(f"LLM call failed after {self.retries} attempts: {last}")

    def chat_json(self, messages, temperature=0.2, repair_attempts=2):
        """Ask for JSON; if the reply is not valid JSON, show the model its own reply and ask again."""
        msgs = list(messages)
        for _ in range(repair_attempts + 1):
            text = self.chat(msgs, temperature)
            data = extract_json(text)
            if data is not None:
                return data
            msgs += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": "That was not valid JSON. Reply again with a single JSON object only."},
            ]
        raise LLMError("model did not return valid JSON")


def extract_json(text):
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    start, depth = text.find("{"), 0
    if start < 0:
        return None
    for i in range(start, len(text)):
        depth += text[i] == "{"
        depth -= text[i] == "}"
        if depth == 0:
            try:
                return json.loads(text[start : i + 1])
            except ValueError:
                return None
    return None

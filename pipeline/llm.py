"""Tiny JSON-only LLM client: Gemini first, Groq as backup. Keys from env / .env.

A provider that answers 429 (quota) is skipped for the rest of the run."""
import json, os, re, time
from pathlib import Path

import requests

from . import config as C

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def load_env():
    p = C.ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class LLM:
    def __init__(self, settings):
        load_env()
        self.s = settings
        self.dead = set()
        self.last_call = 0.0
        self.usage = {}           # provider -> {"requests": n, "tokens": n, "errors": n}

    # -- public ---------------------------------------------------------------
    def json(self, system, user):
        """Return parsed JSON dict or None."""
        for prov in self.s["providers"]:
            if prov in self.dead or not os.environ.get(f"{prov.upper()}_API_KEY"):
                continue
            cap = self.s.get(f"{prov}_max_requests")
            if cap and self.usage.get(prov, {}).get("requests", 0) >= cap:
                continue
            for attempt in range(2):
                self._throttle(prov)
                try:
                    text, tokens = getattr(self, f"_{prov}")(system, user)
                    self._count(prov, tokens)
                    return parse_json(text)
                except QuotaError as q:
                    self._count(prov, 0, error=True)
                    # per-minute limit: wait and retry once; daily limit: skip provider this run
                    if not q.daily and attempt == 0 and q.retry <= 65:
                        time.sleep(q.retry + 2)
                        continue
                    self.dead.add(prov)
                    break
                except Exception as e:  # noqa: BLE001  (bad JSON, 5xx, timeout)
                    self._count(prov, 0, error=True)
                    if attempt == 1:
                        print(f"  llm {prov} failed: {str(e)[:120]}")
                    time.sleep(3)
        return None

    @property
    def requests(self):
        return sum(u["requests"] for u in self.usage.values())

    # -- providers -------------------------------------------------------------
    def _gemini(self, system, user):
        r = requests.post(
            GEMINI_URL.format(model=self.s["gemini_model"]),
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json={"systemInstruction": {"parts": [{"text": system}]},
                  "contents": [{"role": "user", "parts": [{"text": user}]}],
                  "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}},
            timeout=120)
        if r.status_code == 429:
            raise QuotaError.from_gemini(r)
        r.raise_for_status()
        j = r.json()
        text = j["candidates"][0]["content"]["parts"][0]["text"]
        return text, j.get("usageMetadata", {}).get("totalTokenCount", 0)

    def _groq(self, system, user):
        r = requests.post(
            GROQ_URL, headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
            json={"model": self.s["groq_model"], "temperature": 0.3, "max_tokens": 6000,
                  "reasoning_effort": "low", "response_format": {"type": "json_object"},
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": user}]},
            timeout=120)
        if r.status_code == 429:
            raise QuotaError()
        r.raise_for_status()
        j = r.json()
        return j["choices"][0]["message"]["content"], j.get("usage", {}).get("total_tokens", 0)

    # -- helpers ---------------------------------------------------------------
    def _throttle(self, prov):
        gap = 60.0 / max(1, self.s.get(f"{prov}_rpm", 10))
        wait = self.last_call + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        self.last_call = time.time()

    def _count(self, prov, tokens, error=False):
        u = self.usage.setdefault(prov, {"requests": 0, "tokens": 0, "errors": 0})
        u["requests"] += 1
        u["tokens"] += tokens or 0
        u["errors"] += int(error)


class QuotaError(Exception):
    def __init__(self, daily=False, retry=60.0):
        super().__init__(f"quota daily={daily} retry={retry}")
        self.daily, self.retry = daily, retry

    @classmethod
    def from_gemini(cls, r):
        try:
            err = r.json().get("error", {})
            details = err.get("details", [])
            ids = " ".join(v.get("quotaId", "") for d in details for v in d.get("violations", []))
            delay = next((d["retryDelay"] for d in details if d.get("retryDelay")), "60s")
            return cls(daily="PerDay" in ids, retry=float(str(delay).rstrip("s") or 60))
        except Exception:  # noqa: BLE001
            return cls()


def parse_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    return json.loads(text)

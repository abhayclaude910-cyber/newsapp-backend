"""Check the AI keys in .env work. Never prints the keys.
python tools/test_keys.py"""
from pathlib import Path

import requests

ENV = {}
for line in (Path(__file__).resolve().parent.parent / ".env").read_text(encoding="utf-8-sig").splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, _, v = line.partition("=")
        ENV[k.strip()] = v.strip().strip('"').strip("'")

PROMPT = "Reply with exactly: OK"


def gemini():
    key = ENV.get("GEMINI_API_KEY", "")
    base = "https://generativelanguage.googleapis.com/v1beta"
    r = requests.get(f"{base}/models", headers={"x-goog-api-key": key}, timeout=20)
    print("Gemini list models:", r.status_code, "" if r.ok else r.text[:200])
    if not r.ok:
        return
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    flash = [n for n in names if "flash" in n]
    print("  flash models:", ", ".join(flash[:14]))
    lite = next((n for n in flash if "lite" in n and "preview" not in n), flash[0] if flash else None)
    r = requests.post(f"{base}/models/{lite}:generateContent", headers={"x-goog-api-key": key},
                      json={"contents": [{"parts": [{"text": PROMPT}]}]}, timeout=30)
    text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip() if r.ok else r.text[:200]
    usage = r.json().get("usageMetadata", {}) if r.ok else {}
    print(f"  test call {lite}:", r.status_code, repr(text[:40]), "tokens", usage.get("totalTokenCount"))


def groq():
    key = ENV.get("GROQ_API_KEY", "")
    r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": "openai/gpt-oss-120b", "max_tokens": 200,
                            "messages": [{"role": "user", "content": PROMPT}]}, timeout=30)
    ok = r.ok
    text = r.json()["choices"][0]["message"]["content"].strip() if ok else r.text[:200]
    print("Groq gpt-oss-120b:", r.status_code, repr(text[:40]))
    h = r.headers
    print("  limits: requests/day", h.get("x-ratelimit-limit-requests"),
          "| left", h.get("x-ratelimit-remaining-requests"),
          "| tokens/min", h.get("x-ratelimit-limit-tokens"))


if __name__ == "__main__":
    gemini()
    groq()

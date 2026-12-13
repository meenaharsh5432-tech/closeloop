"""Optional model access. Only free providers are preset, and no provider is needed at all.

CLOSELOOP_PROVIDER=ollama runs on your own machine with no key. `gemini` and `groq` have free tiers and need a key
from their console in CLOSELOOP_MODEL_KEY. Another Chat Completions endpoint can be set with CLOSELOOP_MODEL_URL.
"""

import json
import os
import time
import urllib.error
import urllib.request


# provider -> (endpoint, default model, needs a key). Model names change often: override with CLOSELOOP_MODEL.
PROVIDERS = {
    "ollama": ("http://127.0.0.1:11434/v1/chat/completions", "llama3.2", False),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "gemini-flash-latest", True),
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "openai/gpt-oss-120b", True),
}


def settings():
    """The active model configuration, or None for offline mode."""
    provider = os.getenv("CLOSELOOP_PROVIDER", "").strip().lower()
    url, model, needs_key = PROVIDERS.get(provider, ("", "", False))
    url = os.getenv("CLOSELOOP_MODEL_URL", "") or url
    key = os.getenv("CLOSELOOP_MODEL_KEY", "")
    if not url or (needs_key and not key):
        return None
    return {"provider": provider or "custom", "url": url, "model": os.getenv("CLOSELOOP_MODEL", "") or model, "key": key}


def parse_object(text):
    """Models often wrap JSON in prose or code fences. Take the outermost object."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The model did not return a JSON object.")
    return json.loads(text[start:end + 1], strict=False)


MAX_WAIT = 20  # seconds; a longer wait hands the case to the playbook instead


def retry_after(error):
    try:
        return max(float(error.headers.get("retry-after", "")), 0) + 0.5
    except ValueError:
        return MAX_WAIT + 1


def post(url, body, headers):
    request = urllib.request.Request(url, json.dumps(body).encode(), headers)
    timeout = float(os.getenv("CLOSELOOP_MODEL_TIMEOUT", "30"))
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read(200_000))
        except urllib.error.HTTPError as error:
            # Free tiers limit tokens per minute and say how long to wait. Only short waits are worth it.
            wait = retry_after(error)
            if error.code != 429 or attempt == 2 or wait > MAX_WAIT:
                raise
            time.sleep(wait)


def model_request(prompt):
    """Return (parsed object, usage), or None when no model is configured. prompt is (instruction, payload)."""
    config = settings()
    if not config:
        return None
    headers = {"Content-Type": "application/json", "User-Agent": "closeloop/1.0"}
    if config["key"]:
        headers["Authorization"] = f"Bearer {config['key']}"
    body = {"model": config["model"], "max_tokens": 2000, "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": prompt[0]},
                         {"role": "user", "content": json.dumps(prompt[1])}]}
    try:
        output = post(config["url"], body, headers)
    except urllib.error.HTTPError as error:
        # Some providers reject their own model's output: invalid JSON in strict mode, or a built-in style
        # tool call. Ask once more in plain mode; parse_object still has to find a valid object in the reply.
        detail = error.read(10_000) if error.code == 400 else b""
        if not any(code in detail for code in (b"json_validate_failed", b"tool_use_failed")):
            raise
        del body["response_format"]
        body["messages"][0]["content"] += "\nReply with the JSON object as plain text. Do not call any function."
        output = post(config["url"], body, headers)
    return parse_object(output["choices"][0]["message"]["content"] or ""), output.get("usage") or {}

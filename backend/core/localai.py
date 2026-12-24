"""The language model on this Mac (Ollama). It gives opinions as filled-in forms. It never decides, draws or prices anything."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from fastapi import HTTPException

MODEL = os.environ.get("SPINE_MODEL", "qwen3:4b")
OLLAMA = "http://127.0.0.1:11434"  # on this Mac only


def fill(form: dict, system: str, text: str, tokens: int = 220, context: int = 2048) -> dict:
    body = {"model": MODEL, "stream": False, "think": False, "format": form, "options": {"temperature": 0, "num_predict": tokens, "num_ctx": context},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(body).encode(), {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as res:
            got = json.loads(json.loads(res.read())["message"]["content"])
        if not isinstance(got, dict):
            raise ValueError
        return got
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as exc:
        raise HTTPException(503, f"The local AI did not answer. Open Ollama and check that {MODEL} is installed.") from exc

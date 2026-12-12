"""Calls to the VEZILKA LiteLLM gateway (OpenAI-compatible). Every call fails soft: it returns None
and the pipeline falls back, so a slow or busy gateway never breaks a citizen's submission."""
import json
import logging
import os
import re

import httpx

log = logging.getLogger("models")

BASE = os.environ.get("VEZILKA_BASE_URL", "").strip().strip('"').rstrip("/")
KEY = os.environ.get("VEZILKA_API_KEY", "").strip().strip('"')
EMBED_MODEL = os.environ.get("EMBED_MODEL", "qwen3-embedding-0.6b")
NER_MODEL = os.environ.get("NER_MODEL", "gliner-ner")
LLM_MODEL = os.environ.get("LLM_MODEL", "qwen4-5")
STT_MODEL = os.environ.get("STT_MODEL", "whisper")
TTS_MODEL = os.environ.get("TTS_MODEL", "omnivoice")
TTS_VOICE = os.environ.get("TTS_VOICE", "")  # must be an empty string: any voice name makes OmniVoice return no audio
TTS_STYLE = os.environ.get("TTS_STYLE", "female, middle-aged, moderate pitch")

_client = httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0))


def _post(path: str, body: dict, timeout: float) -> dict | None:
    if not BASE or not KEY:
        log.warning("model gateway not configured")
        return None
    try:
        r = _client.post(f"{BASE}{path}", json=body, timeout=timeout,
                         headers={"Authorization": f"Bearer {KEY}"})
        r.raise_for_status()
        return r.json()
    except Exception as e:  # noqa: BLE001 - logged and handled by the caller's fallback
        log.warning("model call %s %s failed: %s", path, body.get("model"), e)
        return None


def embed(texts: list[str]) -> list[list[float]] | None:
    vecs = []
    for k in range(0, len(texts), 64):
        out = _post("/embeddings", {"model": EMBED_MODEL, "input": texts[k:k + 64]}, timeout=30)
        if not out:
            return None
        vecs += [d["embedding"] for d in sorted(out["data"], key=lambda d: d["index"])]
    return vecs


NER_LABELS = ["location", "street", "neighbourhood", "municipality", "date", "duration", "document"]


def entities(text: str) -> list[dict] | None:
    out = _post("/chat/completions", {"model": NER_MODEL, "labels": NER_LABELS,
                                      "messages": [{"role": "user", "content": text}]}, timeout=30)
    if not out:
        return None
    try:
        ents = json.loads(out["choices"][0]["message"]["content"])["entities"]
        return [{"text": e["text"], "label": e["label"], "score": round(e["score"], 2),
                 "start": e["start"], "end": e["end"]} for e in ents]
    except Exception as e:  # noqa: BLE001
        log.warning("bad NER reply: %s", e)
        return None


def chat_json(system: str, user: str, timeout: float = 45) -> dict | None:
    """Qwen4 with thinking off (about 1 s per answer); returns the parsed JSON object or None."""
    out = _post("/chat/completions", {
        "model": LLM_MODEL, "max_tokens": 800, "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }, timeout=timeout)
    if not out:
        return None
    content = out["choices"][0]["message"].get("content") or ""
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        log.warning("LLM reply had no JSON: %r", content[:200])
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        log.warning("LLM reply JSON did not parse: %r", content[:200])
        return None


def transcribe(audio: bytes, filename: str, content_type: str, language: str = "mk") -> str | None:
    """Whisper speech-to-text; returns the recognised text, or None if the gateway failed."""
    if not BASE or not KEY:
        log.warning("model gateway not configured")
        return None
    try:
        r = _client.post(f"{BASE}/audio/transcriptions", timeout=60,
                         headers={"Authorization": f"Bearer {KEY}"},
                         data={"model": STT_MODEL, "language": language},
                         files={"file": (filename, audio, content_type)})
        r.raise_for_status()
        return (r.json().get("text") or "").strip()
    except Exception as e:  # noqa: BLE001
        log.warning("transcription failed: %s", e)
        return None


_tts_down_until = 0.0


def speak(text: str) -> bytes | None:
    """Text to speech on the gateway. After a failure it is not tried again for 5 minutes, so the
    browser's own voice takes over at once instead of waiting on a broken backend.
    Tried again after 2 minutes."""
    global _tts_down_until
    import time
    if not BASE or not KEY or time.time() < _tts_down_until:
        return None
    try:
        # OmniVoice reads the language from the text itself (Macedonian Cyrillic); "instructions" designs
        # the voice (gender, age, pitch, style, accent). "voice" must be sent, and empty: with a name in it the
        # backend returns empty audio.
        r = _client.post(f"{BASE}/audio/speech", timeout=30, headers={"Authorization": f"Bearer {KEY}"},
                         json={"model": TTS_MODEL, "input": text, "voice": TTS_VOICE, "instructions": TTS_STYLE,
                               "response_format": "mp3"})
        r.raise_for_status()
        if len(r.content) < 500:
            raise ValueError("empty audio")
        return r.content
    except Exception as e:  # noqa: BLE001
        log.warning("speech synthesis failed, using the browser voice for 2 min: %s", e)
        _tts_down_until = time.time() + 120
        return None

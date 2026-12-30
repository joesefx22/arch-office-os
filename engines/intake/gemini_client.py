"""
ARCH-OFFICE-OS Unified Gemini Multimodal Client (Vision + Audio)
Supports both Vertex AI Express (?key=AQ....) and Google AI Studio REST endpoints
with gemini-2.5-flash, fault-tolerant error handling, and secret-safe diagnostics.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_MODEL = "gemini-2.5-flash"
REQUEST_TIMEOUT_SEC = 45
MAX_INLINE_BYTES = 20 * 1024 * 1024  # 20 MB inline REST payload safety guard

ENDPOINT_TEMPLATES = {
    "aistudio": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}",
    "vertex": "https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key={key}",
}

IMAGE_MIME_MAP = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".heic": "image/heic",
    ".heif": "image/heif",
}

AUDIO_MIME_MAP = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
}


def load_env_key(name: str) -> str:
    """Load an environment variable from os.environ or fallback to root .env."""
    val = os.environ.get(name, "").strip()
    if val:
        return val
    env_file = ROOT / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            k, v = line.split("=", 1)
            if k.strip() == name:
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                return v.strip()
    return ""


def get_endpoint_mode(api_key: str | None = None) -> str:
    """Determine endpoint mode: explicit GEMINI_ENDPOINT_MODE, else 'vertex' for AQ. keys or 'aistudio'."""
    explicit = load_env_key("GEMINI_ENDPOINT_MODE").strip().lower()
    if explicit in ENDPOINT_TEMPLATES:
        return explicit
    key = load_env_key("GEMINI_API_KEY") if api_key is None else api_key
    return "vertex" if key.startswith("AQ.") else "aistudio"


def is_configured() -> bool:
    """Return True if GEMINI_API_KEY is available without exposing its value."""
    return bool(load_env_key("GEMINI_API_KEY"))


def get_config() -> dict[str, Any]:
    """Return safe, secret-free client configuration metadata."""
    key = load_env_key("GEMINI_API_KEY")
    mode = get_endpoint_mode(key)
    masked_url = ENDPOINT_TEMPLATES[mode].format(model=DEFAULT_MODEL, key="***")
    return {
        "configured": bool(key),
        "endpoint_mode": mode,
        "model": DEFAULT_MODEL,
        "endpoint_template": masked_url,
        "timeout_sec": REQUEST_TIMEOUT_SEC,
    }


def _redact_secrets(message: str) -> str:
    """Scrub API keys from URLs or error messages before returning to callers."""
    return re.sub(r"([?&]key=)[^&\s\"']+", r"\1***", str(message))


def _detect_mime(path: Path, kind: str) -> str:
    ext = path.suffix.lower()
    if kind == "image":
        if ext in IMAGE_MIME_MAP:
            return IMAGE_MIME_MAP[ext]
        guessed, _ = mimetypes.guess_type(str(path))
        return guessed if (guessed and guessed.startswith("image/")) else "image/jpeg"
    if kind == "audio":
        if ext in AUDIO_MIME_MAP:
            return AUDIO_MIME_MAP[ext]
        guessed, _ = mimetypes.guess_type(str(path))
        return guessed if (guessed and guessed.startswith("audio/")) else "audio/mpeg"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _extract_response_text(resp_json: dict[str, Any]) -> str:
    """Extract non-thought text parts from a Gemini generateContent response."""
    candidates = resp_json.get("candidates") or []
    if not candidates:
        feedback = resp_json.get("promptFeedback") or {}
        block_reason = feedback.get("blockReason")
        if block_reason:
            raise ValueError(f"Response blocked by safety filter: {block_reason}")
        raise ValueError("Empty candidates list in Gemini response")

    parts = candidates[0].get("content", {}).get("parts") or []
    texts = [
        p.get("text", "")
        for p in parts
        if isinstance(p, dict) and p.get("text") and not p.get("thought")
    ]
    if not texts:
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
    combined = "\n".join(texts).strip()
    if not combined:
        finish = candidates[0].get("finishReason", "UNKNOWN")
        raise ValueError(f"No text content returned by Gemini (finishReason={finish})")
    return combined


def _strip_code_fences(text: str) -> str:
    """Remove leading/trailing markdown code fences such as ```json ... ```."""
    cleaned = text.strip()
    fenced = re.match(r"^```(?:json|JSON)?\s*\n?(.*?)\n?```$", cleaned, flags=re.DOTALL)
    if fenced:
        return fenced.group(1).strip()
    cleaned = re.sub(r"^```(?:json|JSON)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_json_response(text: str) -> dict[str, Any]:
    """Parse JSON from model output after stripping markdown code fences."""
    cleaned = _strip_code_fences(text)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
        return {"data": parsed}
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}") + 1
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start:end])
                if isinstance(parsed, dict):
                    return parsed
                return {"data": parsed}
            except json.JSONDecodeError:
                pass
        return {
            "error": "Failed to parse JSON from Gemini response",
            "raw_text": cleaned[:1000],
        }


def _call_multimodal(file_path: Path, kind: str, prompt: str) -> tuple[str | None, str | None]:
    """Send an inline base64 media file + prompt to Gemini REST API. Returns (text, error)."""
    api_key = load_env_key("GEMINI_API_KEY")
    if not api_key:
        return None, "GEMINI_API_KEY not configured"

    path = Path(file_path)
    if not path.exists() or not path.is_file():
        return None, f"File not found: {path}"

    try:
        file_size = path.stat().st_size
    except OSError as exc:
        return None, f"Cannot stat file {path.name}: {exc}"

    if file_size == 0:
        return None, f"File is empty: {path.name}"
    if file_size > MAX_INLINE_BYTES:
        mb = round(file_size / (1024 * 1024), 1)
        return None, f"File {path.name} ({mb} MB) exceeds 20 MB inline API limit"

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        return None, f"Failed to read file {path.name}: {exc}"

    mime_type = _detect_mime(path, kind)
    b64_data = base64.b64encode(raw_bytes).decode("ascii")
    mode = get_endpoint_mode(api_key)
    url = ENDPOINT_TEMPLATES[mode].format(model=DEFAULT_MODEL, key=api_key)

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": prompt},
                    {
                        "inlineData": {
                            "mimeType": mime_type,
                            "data": b64_data,
                        }
                    },
                ],
            }
        ]
    }

    try:
        resp = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT_SEC)
    except requests.Timeout:
        return None, f"Request timed out after {REQUEST_TIMEOUT_SEC}s ({mode})"
    except requests.RequestException as exc:
        return None, f"Network error ({mode}): {_redact_secrets(str(exc))}"

    if resp.status_code == 429:
        return None, f"Quota or rate limit exceeded (HTTP 429, {mode})"
    if resp.status_code >= 400:
        detail = ""
        try:
            err_body = resp.json()
            detail = err_body.get("error", {}).get("message", "")
        except ValueError:
            detail = resp.text[:240]
        detail = _redact_secrets(detail)
        return None, f"HTTP {resp.status_code} ({mode}): {detail or resp.reason}"

    try:
        data = resp.json()
        text = _extract_response_text(data)
        return text, None
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        return None, f"Malformed API response ({mode}): {_redact_secrets(str(exc))}"


def analyze_image(image_path: Path, prompt: str, expect_json: bool = False) -> dict | str:
    """Analyze an image via Gemini Vision. Never raises; returns dict or error dict/string."""
    text, err = _call_multimodal(Path(image_path), "image", prompt)
    if err is not None:
        if expect_json:
            return {"error": err}
        return f"[Gemini Vision error: {err}]"

    assert text is not None
    if expect_json:
        return _parse_json_response(text)
    return text


def transcribe_audio(audio_path: Path, prompt: str) -> str:
    """Transcribe and analyze an audio file via Gemini Audio. Never raises; returns str."""
    text, err = _call_multimodal(Path(audio_path), "audio", prompt)
    if err is not None:
        return f"[Gemini Audio error: {err}]"
    assert text is not None
    return text

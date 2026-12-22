"""Nebius Token Factory client (OpenAI-compatible chat completions API).

Direct runtime calls only: base URL https://api.tokenfactory.nebius.com/v1
(no third-party router). Images are sent as base64 data URLs, as documented in
the Token Factory "Vision capabilities" example.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

import requests

from . import config, prompts


class NebiusError(RuntimeError):
    """Raised when the Token Factory request fails or returns unreadable output."""


class NebiusParseError(NebiusError):
    """Raised when the model output cannot be parsed as a condition ledger."""


def image_part(path: str | Path) -> dict:
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}


def _message_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    out.append(part["text"])
                elif isinstance(part.get("text"), str):
                    out.append(part["text"])
            elif isinstance(part, str):
                out.append(part)
        return "\n".join(out)
    return str(content)


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_json_object(text: str) -> dict:
    """Best-effort extraction of a JSON object from model text."""
    if not text or not text.strip():
        raise NebiusParseError("empty model response")
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidate = cleaned[start : end + 1]
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
    raise NebiusParseError("response did not contain a JSON object")


class NebiusClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else config.NEBIUS_API_KEY).strip()
        self.base_url = (base_url or config.NEBIUS_BASE_URL).rstrip("/")
        self.model = model or config.NEBIUS_MODEL
        self.timeout = timeout or config.NEBIUS_TIMEOUT
        self.session = session or requests.Session()

    # -- low level ---------------------------------------------------------
    def chat(
        self,
        messages: list[dict],
        *,
        response_format: dict | None = None,
        max_tokens: int = 3000,
        temperature: float = 0.1,
        extra: dict | None = None,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise NebiusError("NEBIUS_API_KEY is not configured")
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if extra:
            payload.update(extra)

        started = time.time()
        structured_fallback = False
        resp = self._post(payload)
        if resp.status_code == 400 and response_format is not None:
            body = resp.text or ""
            if "response_format" in body or "json_schema" in body:
                # Some models/gateways reject json_schema; retry with prompt-only JSON.
                payload = {k: v for k, v in payload.items() if k != "response_format"}
                structured_fallback = True
                resp = self._post(payload)
        duration_ms = int((time.time() - started) * 1000)
        if resp.status_code >= 400:
            raise NebiusError(
                f"Nebius Token Factory returned HTTP {resp.status_code}: {resp.text[:400]}"
            )
        try:
            data = resp.json()
        except ValueError as exc:
            raise NebiusError(f"Nebius returned non-JSON HTTP body: {resp.text[:200]}") from exc
        choices = data.get("choices") or []
        if not choices:
            raise NebiusError(f"Nebius response had no choices: {str(data)[:300]}")
        msg = choices[0].get("message") or {}
        return {
            "content": _message_text(msg.get("content")),
            "reasoning": _message_text(msg.get("reasoning_content") or msg.get("reasoning")),
            "usage": data.get("usage") or {},
            "model": data.get("model") or self.model,
            "id": data.get("id"),
            "finish_reason": choices[0].get("finish_reason"),
            "duration_ms": duration_ms,
            "structured_fallback": structured_fallback,
            "request_url": f"{self.base_url}/chat/completions",
        }

    def _post(self, payload: dict) -> requests.Response:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            return self.session.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise NebiusError(f"Nebius request failed: {exc}") from exc

    # -- condition ledger ----------------------------------------------------
    # The Token Factory public endpoint accepts at most 8 images in one prompt.
    MAX_IMAGES_PER_PROMPT = 8

    def analyze_frames(
        self,
        phase: str,
        frames: list[dict],
        frame_paths: list[str | Path],
        *,
        address: str = "",
        date_str: str = "",
    ) -> dict[str, Any]:
        paths = [str(p) for p in frame_paths]
        if len(frames) != len(paths):
            raise NebiusError("frames and frame_paths must have the same length")
        size = self.MAX_IMAGES_PER_PROMPT
        chunks = [
            (start, frames[start : start + size], paths[start : start + size])
            for start in range(0, len(frames), size)
        ] or [(0, [], [])]

        observations: list[dict] = []
        usage: dict[str, Any] = {}
        contents: list[str] = []
        reasoning: list[str] = []
        request_ids: list[str] = []
        duration_ms = 0
        structured_fallback = False
        model = self.model
        finish_reason = None

        for start, chunk_frames, chunk_paths in chunks:
            messages = prompts.build_messages(
                phase, chunk_frames, chunk_paths, image_part, address, date_str, start
            )
            result = self.chat(
                messages,
                response_format=prompts.LEDGER_RESPONSE_FORMAT,
                max_tokens=3000,
                temperature=0.1,
                # Nemotron 3.5 Super VL reasons by default and the reasoning tokens
                # count against max_tokens, which can leave `content` empty. The
                # ledger is a structured extraction task, so answer directly.
                extra={"chat_template_kwargs": {"enable_thinking": False}},
            )
            try:
                obj = extract_json_object(result["content"])
            except NebiusParseError as exc:
                raise NebiusParseError(
                    f"model output was not a JSON condition ledger: {result['content'][:200]}"
                ) from exc
            valid = validate_ledger(obj, phase, len(chunk_frames))
            observations.extend(valid["observations"])
            _accumulate_usage(usage, result.get("usage") or {})
            contents.append(result.get("content") or "")
            reasoning.append(result.get("reasoning") or "")
            if result.get("id"):
                request_ids.append(str(result["id"]))
            duration_ms += int(result.get("duration_ms") or 0)
            structured_fallback = structured_fallback or bool(result.get("structured_fallback"))
            model = result.get("model") or model
            finish_reason = result.get("finish_reason")

        # An item repeated across batches is one observation: keep the most confident.
        deduped: dict[tuple[str, str], dict] = {}
        for obs in observations:
            key = (obs["area"].strip().lower(), obs["item"].strip().lower())
            prev = deduped.get(key)
            if prev is None or obs["confidence"] > prev["confidence"]:
                deduped[key] = obs

        return {
            "content": "\n".join(c for c in contents if c),
            "reasoning": "\n".join(r for r in reasoning if r),
            "usage": usage,
            "model": model,
            "id": ",".join(request_ids) or None,
            "finish_reason": finish_reason,
            "duration_ms": duration_ms,
            "structured_fallback": structured_fallback,
            "request_url": f"{self.base_url}/chat/completions",
            "batch_count": len(chunks),
            "ledger": {
                "phase": phase,
                "frames_reviewed": len(frames),
                "observations": list(deduped.values()),
            },
        }


def _accumulate_usage(total: dict, part: dict) -> None:
    """Add numeric usage fields (including nested token details) into total."""
    for key, value in part.items():
        if isinstance(value, dict):
            sub = total.get(key)
            if not isinstance(sub, dict):
                sub = {}
                total[key] = sub
            _accumulate_usage(sub, value)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            total[key] = total.get(key, 0) + value
        elif key not in total:
            total[key] = value


def validate_ledger(obj: dict, phase: str, n_frames: int) -> dict:
    """Normalise + validate a ledger object; raises NebiusParseError on failure."""
    if isinstance(obj, dict) and "observations" not in obj:
        # Tolerate a single-key wrapper such as {"condition_ledger": {...}}.
        inner = [v for v in obj.values() if isinstance(v, dict) and "observations" in v]
        if inner:
            obj = inner[0]
    obs_in = obj.get("observations")
    if not isinstance(obs_in, list):
        raise NebiusParseError("ledger JSON has no 'observations' array")
    out: list[dict] = []
    for raw in obs_in:
        if not isinstance(raw, dict):
            continue
        area = str(raw.get("area") or "").strip()
        item = str(raw.get("item") or "").strip()
        state = str(raw.get("state") or "").strip().lower().replace(" ", "_")
        summary = str(raw.get("summary") or "").strip()
        if not area or not item or not summary:
            continue
        if state not in prompts.STATES:
            # Map common near-misses rather than dropping a real observation.
            state = {
                "wear": "minor_wear",
                "normal_wear": "minor_wear",
                "wear_and_tear": "minor_wear",
                "cracked": "damaged",
                "broken": "damaged",
                "stain": "defect",
            }.get(state, "defect")
        try:
            severity = int(round(float(raw.get("severity", 0))))
        except (TypeError, ValueError):
            severity = 0
        severity = max(0, min(5, severity))
        try:
            ts = max(0.0, float(raw.get("evidence_timestamp_sec", 0)))
        except (TypeError, ValueError):
            ts = 0.0
        try:
            conf = float(raw.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        conf = max(0.0, min(1.0, conf))
        out.append(
            {
                "area": area,
                "item": item,
                "state": state,
                "severity": severity,
                "summary": summary,
                "reported_ts": round(ts, 1),
                "confidence": round(conf, 2),
            }
        )
    if not out:
        raise NebiusParseError("ledger JSON contained no usable observations")
    return {
        "phase": phase,
        "frames_reviewed": int(obj.get("frames_reviewed", n_frames) or n_frames),
        "observations": out,
    }

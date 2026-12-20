"""Minimal Tavily Search API client (runtime call for the Best Use of Tavily prize)."""
from __future__ import annotations

import time
from typing import Any

import requests

from . import config


class TavilyError(RuntimeError):
    pass


def search(
    query: str,
    max_results: int = 3,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    timeout: float | None = None,
    session: requests.Session | None = None,
) -> dict[str, Any]:
    key = (api_key if api_key is not None else config.TAVILY_API_KEY).strip()
    if not key:
        raise TavilyError("TAVILY_API_KEY is not configured")
    session = session or requests.Session()
    url = f"{(base_url or config.TAVILY_BASE_URL).rstrip('/')}/search"
    payload = {
        "query": query,
        "search_depth": "basic",
        "max_results": int(max_results),
        "include_answer": False,
    }
    started = time.time()
    try:
        resp = session.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout or config.TAVILY_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise TavilyError(f"Tavily request failed: {exc}") from exc
    duration_ms = int((time.time() - started) * 1000)
    if resp.status_code >= 400:
        raise TavilyError(f"Tavily returned HTTP {resp.status_code}: {resp.text[:200]}")
    try:
        data = resp.json()
    except ValueError as exc:
        raise TavilyError("Tavily returned a non-JSON body") from exc
    results = []
    for r in (data.get("results") or [])[:max_results]:
        results.append(
            {
                "title": (r.get("title") or "").strip()[:200],
                "url": (r.get("url") or "").strip(),
                "content": (r.get("content") or "").strip()[:600],
                "score": r.get("score"),
            }
        )
    return {
        "provider": "tavily",
        "query": query,
        "results": results,
        "duration_ms": duration_ms,
    }

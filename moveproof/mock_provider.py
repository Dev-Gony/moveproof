"""Scripted demo provider used when no Nebius API key is configured.

It does NOT look at pixels. It replays the observations shipped in
``sample_data/demo_case.json`` for the bundled synthetic demo videos so the
whole pipeline (sampling, ledger, diff, claims, letter) can be exercised
offline. The app labels this provider clearly as ``mock-scripted-demo``.
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import config

FIXTURE_PATH = config.SAMPLE_DIR / "demo_case.json"


@lru_cache(maxsize=1)
def fixture() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def observations_for(phase: str, frames: list[dict]) -> list[dict]:
    """Return scripted observations bound to the sampled frames."""
    scripted = fixture().get("mock_observations", {}).get(phase, [])
    if not frames:
        return []
    out = []
    for obs in scripted:
        target = float(obs.get("target_ts", 0.0))
        # Bind to the sampled frame closest to the scripted evidence time.
        idx = min(range(len(frames)), key=lambda i: abs(float(frames[i]["ts"]) - target))
        fr = frames[idx]
        out.append(
            {
                "area": obs["area"],
                "item": obs["item"],
                "state": obs["state"],
                "severity": int(obs["severity"]),
                "summary": obs["summary"],
                "confidence": float(obs["confidence"]),
                "reported_ts": round(float(fr["ts"]), 1),
                "ts": round(float(fr["ts"]), 1),
                "frame_index": idx,
                "frame": fr["file"],
                "kind": fr.get("kind", "video"),
            }
        )
    return out

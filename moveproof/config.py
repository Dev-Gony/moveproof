"""Runtime configuration for MoveProof.

Everything is read from environment variables so the app can run offline
(mock mode, no keys) or against Nebius Token Factory (live mode).
"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "MoveProof"
VERSION = "0.1.0"
PIPELINE_VERSION = "moveproof-0.1.0"
PROMPT_VERSION = "condition-ledger-v1"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("MOVEPROOF_DATA_DIR", str(BASE_DIR / "data")))
SAMPLE_DIR = BASE_DIR / "sample_data"

# --- Nebius Token Factory ------------------------------------------------
NEBIUS_BASE_URL = os.environ.get(
    "NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1"
).rstrip("/")
NEBIUS_MODEL = os.environ.get("NEBIUS_MODEL", "nvidia/Nemotron-3.5-Super-VL")
NEBIUS_API_KEY = os.environ.get("NEBIUS_API_KEY", "").strip()
NEBIUS_TIMEOUT = float(os.environ.get("NEBIUS_TIMEOUT_SECONDS", "180"))

# --- Tavily (optional, Best Use of Tavily runtime call) ------------------
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "").strip()
TAVILY_BASE_URL = os.environ.get("TAVILY_BASE_URL", "https://api.tavily.com").rstrip("/")
TAVILY_TIMEOUT = float(os.environ.get("TAVILY_TIMEOUT_SECONDS", "30"))

# --- Pipeline knobs -----------------------------------------------------
MAX_FRAMES = int(os.environ.get("MOVEPROOF_MAX_FRAMES", "10"))
FRAME_MAX_WIDTH = int(os.environ.get("MOVEPROOF_FRAME_WIDTH", "768"))
FRAME_JPEG_QUALITY = int(os.environ.get("MOVEPROOF_FRAME_QUALITY", "85"))
CONFIDENCE_FLOOR = float(os.environ.get("MOVEPROOF_CONFIDENCE_FLOOR", "0.55"))
MAX_UPLOAD_MB = int(os.environ.get("MOVEPROOF_MAX_UPLOAD_MB", "200"))
ALLOWED_VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}

# --- Mode ---------------------------------------------------------------
# auto  -> live when NEBIUS_API_KEY is set, otherwise mock
# live  -> always try the Nebius Token Factory API (falls back to mock if no key)
# mock  -> never call Nebius; scripted demo observations for bundled media
_mode_raw = os.environ.get("MOVEPROOF_MODE", "auto").strip().lower()


def nebius_mode() -> str:
    """Return the effective inference mode: 'live' or 'mock'."""
    if _mode_raw == "mock":
        return "mock"
    if _mode_raw == "live":
        return "live" if NEBIUS_API_KEY else "mock"
    return "live" if NEBIUS_API_KEY else "mock"


def mode_configured() -> str:
    return _mode_raw


def tavily_enabled() -> bool:
    return bool(TAVILY_API_KEY)


def describe_runtime() -> dict:
    return {
        "app": APP_NAME,
        "version": VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "prompt_version": PROMPT_VERSION,
        "mode": nebius_mode(),
        "mode_configured": mode_configured(),
        "model": NEBIUS_MODEL if nebius_mode() == "live" else None,
        "model_configured": NEBIUS_MODEL,
        "nebius_base_url": NEBIUS_BASE_URL,
        "nebius_key_present": bool(NEBIUS_API_KEY),
        "tavily_enabled": tavily_enabled(),
        "max_frames": MAX_FRAMES,
        "confidence_floor": CONFIDENCE_FLOOR,
    }

"""Prompts and JSON schema for the Nemotron 3.5 Super VL condition ledger."""
from __future__ import annotations

from . import config

STATES = ("good", "minor_wear", "defect", "damaged", "missing")

LEDGER_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["phase", "frames_reviewed", "observations"],
    "properties": {
        "phase": {"type": "string", "enum": ["move_in", "move_out"]},
        "frames_reviewed": {"type": "integer"},
        "observations": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "area",
                    "item",
                    "state",
                    "severity",
                    "summary",
                    "evidence_timestamp_sec",
                    "confidence",
                ],
                "properties": {
                    "area": {"type": "string"},
                    "item": {"type": "string"},
                    "state": {"type": "string", "enum": list(STATES)},
                    "severity": {"type": "integer", "minimum": 0, "maximum": 5},
                    "summary": {"type": "string"},
                    "evidence_timestamp_sec": {"type": "number", "minimum": 0},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        },
    },
}

LEDGER_RESPONSE_FORMAT: dict = {
    "type": "json_schema",
    "json_schema": {
        "name": "condition_ledger",
        "strict": True,
        "schema": LEDGER_SCHEMA,
    },
}

SYSTEM_PROMPT = """You are MoveProof's condition inspector: a careful, factual rental-unit inspector.
You receive frames sampled in chronological order from a phone walkthrough video (or photo set) of one rental unit.

Produce a CONDITION LEDGER: one observation per distinct area + item that is actually visible in the frames.
Rules:
1. Report only what you can see. Never invent an item, damage, cause, cost, or legal conclusion.
2. Use these states:
   - good: clean and undamaged (also use for items that look new/normal).
   - minor_wear: cosmetic aging from normal use (light scuffs/scratches, faded sealant, slightly worn surfaces).
   - defect: an inherent or building-related condition (water stain, mold, settlement crack, bubbling paint).
   - damaged: broken, chipped, gouged, cracked, burned, stained beyond wear, or missing parts.
   - missing: the item is absent when it would normally be present.
3. severity is 0-5 (0 = no issue, 5 = severe). minor_wear is usually 1-2; defect/damaged 2-5.
4. summary: one short factual sentence (<= 30 words). Include approximate size/location when visible.
5. evidence_timestamp_sec: the timestamp (seconds) of the frame that best shows the item.
6. confidence: 0-1. Lower it when the item is blurry, partially out of frame or ambiguous.
7. Cover the main rooms/surfaces shown: floors, walls, ceilings, windows, doors, kitchen fixtures, bathroom fixtures, appliances.
8. If the same item appears in several frames, emit ONE observation and use the clearest frame's timestamp.
9. Respond with JSON only, matching the schema exactly."""


def frame_label(i: int, ts: float, kind: str) -> str:
    if kind == "photo":
        return f"Photo {i + 1} (upload order {i + 1})"
    m = int(ts // 60)
    s = ts - 60 * m
    return f"Frame {i} - t={m:02d}:{s:04.1f} ({ts:.1f}s)"


def build_user_content(
    phase: str,
    frames: list[dict],
    frame_paths: list[str],
    image_part_builder,
    address: str = "",
    date_str: str = "",
    start_index: int = 0,
) -> list[dict]:
    label = "MOVE-IN (baseline)" if phase == "move_in" else "MOVE-OUT (after vacating)"
    intro = (
        f"Walkthrough phase: {label}.\n"
        f"Property: {address or 'rental unit'}.\n"
        f"Walkthrough date: {date_str or 'unspecified'}.\n"
        f"Frames supplied: {len(frames)} (chronological). Each frame is preceded by its label.\n"
        "Build the condition ledger for this phase. Respond with JSON only."
    )
    parts: list[dict] = [{"type": "text", "text": intro}]
    for j, (fr, path) in enumerate(zip(frames, frame_paths)):
        i = start_index + j
        parts.append({"type": "text", "text": frame_label(i, fr["ts"], fr.get("kind", "video"))})
        parts.append(image_part_builder(path))
    return parts


def build_messages(
    phase: str,
    frames: list[dict],
    frame_paths: list[str],
    image_part_builder,
    address: str = "",
    date_str: str = "",
    start_index: int = 0,
) -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_user_content(
                phase, frames, frame_paths, image_part_builder, address, date_str, start_index
            ),
        },
    ]


def meta() -> dict:
    return {"prompt_version": config.PROMPT_VERSION, "schema": "condition_ledger"}

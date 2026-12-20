"""Deterministic evidence diff between the move-in and move-out ledgers.

The language model only reports observations. Every classification below is a
transparent rule over those observations, so the same inputs always produce the
same verdicts and the reasoning can be shown next to the evidence.
"""
from __future__ import annotations

import re
from typing import Any

from .frames import fmt_ts

CLASSIFICATIONS = (
    "tenant_damage",
    "aggravated",
    "unclear",
    "baseline_missing",
    "pre_existing",
    "normal_wear",
    "no_change",
    "baseline_only",
)

CLASS_LABELS = {
    "tenant_damage": "NEW DAMAGE",
    "aggravated": "NEW DAMAGE BEYOND BASELINE",
    "unclear": "NEEDS REVIEW",
    "baseline_missing": "NO MOVE-IN BASELINE",
    "pre_existing": "PRE-EXISTING",
    "normal_wear": "ORDINARY WEAR & TEAR",
    "no_change": "NO CHANGE",
    "baseline_only": "MOVE-IN ONLY",
}

SEVERITY_TOLERANCE = 1
_WORD_RE = re.compile(r"[a-z0-9]+")


def _norm(text: str) -> str:
    return " ".join(_WORD_RE.findall((text or "").lower()))


def _tokens(text: str) -> set[str]:
    return set(_WORD_RE.findall((text or "").lower()))


def _key(obs: dict) -> str:
    return _norm(obs.get("area", "")) + "|" + _norm(obs.get("item", ""))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / float(len(a | b))


def _state_rank(state: str) -> int:
    return {"good": 0, "minor_wear": 1, "defect": 2, "damaged": 3, "missing": 4}.get(state, 0)


def _q(text: str | None) -> str:
    return (text or "").strip().rstrip(".")


def _ev(obs: dict | None) -> dict | None:
    if not obs:
        return None
    return {
        "id": obs.get("id"),
        "state": obs.get("state"),
        "severity": obs.get("severity"),
        "ts": obs.get("ts"),
        "ts_label": fmt_ts(obs.get("ts", 0.0)) if obs.get("kind", "video") == "video" else f"photo {int(obs.get('frame_index', 0)) + 1}",
        "frame": obs.get("frame"),
        "summary": obs.get("summary"),
        "confidence": obs.get("confidence"),
        "kind": obs.get("kind", "video"),
    }


def _match_out(obs_in: dict, outs: list[dict], used: set[int]) -> dict | None:
    k = _key(obs_in)
    for i, o in enumerate(outs):
        if i in used:
            continue
        if _key(o) == k:
            used.add(i)
            return o
    # Fuzzy fallback inside the same area: share >= half of the item tokens.
    ta, ti = _tokens(obs_in.get("area")), _tokens(obs_in.get("item"))
    best_i, best_s = None, 0.0
    for i, o in enumerate(outs):
        if i in used:
            continue
        if _tokens(o.get("area")) != ta:
            continue
        s = _jaccard(ti, _tokens(o.get("item")))
        if s >= 0.5 and s > best_s:
            best_i, best_s = i, s
    if best_i is not None:
        used.add(best_i)
        return outs[best_i]
    return None


def _classify(mi: dict | None, mo: dict, floor: float) -> tuple[str, str]:
    """Return (classification, rule-based rationale)."""
    if mi is None:
        if mo["state"] == "good":
            return (
                "no_change",
                f"Move-out recording at {fmt_ts(mo.get('ts', 0))} shows {mo['item'].lower()} in good condition "
                "(no move-in baseline needed).",
            )
        return (
            "baseline_missing",
            f"The move-out recording shows {mo['item'].lower()} ({mo['state']}, severity {mo['severity']}) "
            f"at {fmt_ts(mo.get('ts', 0))}, but the move-in recording has no matching observation. "
            "Without a baseline this cannot be attributed to the tenancy from the walkthrough evidence alone.",
        )

    mi_ts, mo_ts = fmt_ts(mi.get("ts", 0)), fmt_ts(mo.get("ts", 0))

    if mo["state"] == "good":
        return (
            "no_change",
            f"Move-in: {mi['state']} (severity {mi['severity']}) at {mi_ts}. "
            f"Move-out at {mo_ts}: good. No deterioration recorded.",
        )

    if mo.get("confidence", 1.0) < floor:
        return (
            "unclear",
            f"The move-out observation of {mo['item'].lower()} has low confidence "
            f"({mo.get('confidence', 0):.2f} < {floor:.2f}); a person should re-check the frame at {mo_ts}.",
        )

    # Pre-existing defect / damage / missing recorded at move-in.
    if mi["state"] in ("defect", "damaged", "missing"):
        if mo["severity"] >= mi["severity"] + 2 or (
            mo["severity"] > mi["severity"] + SEVERITY_TOLERANCE
            and _state_rank(mo["state"]) > _state_rank(mi["state"])
        ):
            return (
                "aggravated",
                f"Move-in at {mi_ts} already recorded a {mi['state']} condition (severity {mi['severity']}): "
                f"\"{_q(mi['summary'])}\". Move-out at {mo_ts} shows a materially worse condition "
                f"(severity {mo['severity']}): \"{_q(mo['summary'])}\". Only the worsening beyond the documented "
                "baseline can be attributed to the tenancy.",
            )
        return (
            "pre_existing",
            f"Already documented at move-in ({mi_ts}, {mi['state']}, severity {mi['severity']}): "
            f"\"{_q(mi['summary'])}\". Move-out ({mo_ts}) records {mo['state']} severity {mo['severity']} — "
            "unchanged within tolerance. Preexisting conditions are not chargeable to the tenant.",
        )

    # Minor wear at move-in.
    if mi["state"] == "minor_wear":
        if mo["state"] in ("good", "minor_wear"):
            return (
                "normal_wear",
                f"Move-in ({mi_ts}) already noted minor wear (severity {mi['severity']}): \"{_q(mi['summary'])}\". "
                f"Move-out ({mo_ts}) shows {mo['state']} severity {mo['severity']} — only ordinary wear "
                "and tear in the direction expected from normal use.",
            )
        if mo["state"] == "damaged":
            return (
                "aggravated",
                f"Move-in ({mi_ts}) documented existing minor wear (severity {mi['severity']}): \"{_q(mi['summary'])}\". "
                f"Move-out ({mo_ts}) records damage (severity {mo['severity']}): \"{_q(mo['summary'])}\". "
                "This is damage beyond the documented baseline: the pre-existing wear is not chargeable, "
                "only the new damage is.",
            )
        if mo["state"] == "missing":
            return (
                "tenant_damage",
                f"Move-out ({mo_ts}) records the item as missing; it was present at move-in ({mi_ts}).",
            )
        return (
            "unclear",
            f"Move-out classifies the item as {mo['state']} at {mo_ts}, which is ambiguous against the "
            f"minor-wear baseline at {mi_ts}. Needs a human review.",
        )

    # Good at move-in.
    if mi["state"] == "good":
        if mo["state"] == "minor_wear":
            return (
                "normal_wear",
                f"Move-in ({mi_ts}) recorded the item as good. Move-out ({mo_ts}) shows minor wear "
                f"(severity {mo['severity']}): \"{_q(mo['summary'])}\" — ordinary wear and tear, not damage.",
            )
        if mo["state"] in ("damaged", "missing"):
            return (
                "tenant_damage",
                f"Move-in ({mi_ts}) recorded this item as good. Move-out ({mo_ts}) shows "
                f"{mo['state']} (severity {mo['severity']}): \"{_q(mo['summary'])}\". This is new damage "
                "during the tenancy.",
            )
        return (
            "unclear",
            f"Move-in ({mi_ts}) recorded the item as good, but move-out ({mo_ts}) classifies it as a "
            f"{mo['state']}: \"{_q(mo['summary'])}\". Needs a human review before any charge.",
        )

    return ("unclear", "The comparison rules could not classify this pair; needs a human review.")


def compare(
    ledger_in: dict,
    ledger_out: dict,
    confidence_floor: float = 0.55,
) -> list[dict[str, Any]]:
    """Compare both ledgers and return the findings list."""
    ins = list(ledger_in.get("observations", []))
    outs = list(ledger_out.get("observations", []))
    used: set[int] = set()
    findings: list[dict[str, Any]] = []

    for mi in ins:
        mo = _match_out(mi, outs, used)
        if mo is None:
            findings.append(
                {
                    "area": mi["area"],
                    "item": mi["item"],
                    "classification": "baseline_only",
                    "rationale": (
                        f"Recorded at move-in ({fmt_ts(mi.get('ts', 0))}, {mi['state']}, severity "
                        f"{mi['severity']}) but not re-recorded at move-out."
                    ),
                    "move_in": _ev(mi),
                    "move_out": None,
                    "confidence": mi.get("confidence", 0.0),
                }
            )
            continue
        classification, rationale = _classify(mi, mo, confidence_floor)
        findings.append(
            {
                "area": mi["area"],
                "item": mi["item"],
                "classification": classification,
                "rationale": rationale,
                "move_in": _ev(mi),
                "move_out": _ev(mo),
                "confidence": round(min(float(mi.get("confidence", 1.0)), float(mo.get("confidence", 1.0))), 2),
            }
        )

    for i, mo in enumerate(outs):
        if i in used:
            continue
        classification, rationale = _classify(None, mo, confidence_floor)
        findings.append(
            {
                "area": mo["area"],
                "item": mo["item"],
                "classification": classification,
                "rationale": rationale,
                "move_in": None,
                "move_out": _ev(mo),
                "confidence": mo.get("confidence", 0.0),
            }
        )

    order = {c: i for i, c in enumerate(CLASSIFICATIONS)}
    findings.sort(key=lambda f: (order.get(f["classification"], 99), f["area"], f["item"]))
    for i, f in enumerate(findings, start=1):
        f["id"] = f"f-{i:02d}"
    return findings


def summarize(findings: list[dict]) -> dict[str, int]:
    counts = {c: 0 for c in CLASSIFICATIONS}
    for f in findings:
        counts[f["classification"]] = counts.get(f["classification"], 0) + 1
    counts["total"] = len(findings)
    return counts

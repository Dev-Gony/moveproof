"""Claim check: match the landlord's proposed deductions against the findings.

Like the diff engine, everything here is deterministic keyword matching plus a
fixed verdict table — no generative model decides money.
"""
from __future__ import annotations

import re
from typing import Any

from . import diff_engine
from .frames import fmt_ts

_WORD_RE = re.compile(r"[a-z0-9]+")

GENERIC_TOKENS = {
    "a", "an", "the", "and", "or", "of", "to", "for", "in", "on", "at", "by", "with",
    "from", "into", "over", "under", "is", "are", "was", "were", "be", "been", "this",
    "that", "these", "those", "my", "our", "your", "their", "its", "it", "as", "per",
    "fee", "fees", "charge", "charges", "cost", "costs", "repair", "repairs", "fix",
    "fixing", "replacement", "replace", "replacing", "replaced", "full", "new", "old",
    "work", "labor", "labour", "material", "materials", "service", "services", "item",
    "items", "total", "minus", "plus", "paint", "repaint", "repainting", "cleaning",
    "clean", "remediation", "treatment",
}

VERDICT_LABELS = {
    "supported": "UPHELD",
    "disputed": "DISPUTED",
    "negotiate": "NEGOTIATE",
    "review": "NEEDS REVIEW",
    "no_evidence": "NO EVIDENCE",
}

_VERDICT_BY_CLASS = {
    "tenant_damage": "supported",
    "pre_existing": "disputed",
    "normal_wear": "disputed",
    "aggravated": "negotiate",
    "baseline_missing": "review",
    "unclear": "review",
    "no_change": "disputed",
    "baseline_only": "disputed",
}


def tokenize(text: str) -> list[str]:
    return [t for t in _WORD_RE.findall((text or "").lower()) if len(t) > 1]


def distinctive_tokens(text: str) -> list[str]:
    return [t for t in tokenize(text) if t not in GENERIC_TOKENS]


def _finding_haystack(f: dict) -> str:
    parts = [f.get("area", ""), f.get("item", "")]
    for side in ("move_in", "move_out"):
        ev = f.get(side)
        if ev:
            parts.append(ev.get("summary", ""))
    return " ".join(parts).lower()


def add_claim(case: dict, label: str, amount: float, area_hint: str = "") -> dict:
    claims = case.setdefault("claims", [])
    claim = {
        "id": f"c-{len(claims) + 1:02d}",
        "label": " ".join((label or "").split())[:200],
        "amount": round(float(amount or 0), 2),
        "area_hint": (area_hint or "").strip(),
    }
    claims.append(claim)
    case["claim_results"] = None  # totals change; require re-check
    case["letter"] = None
    return claim


def parse_claim_lines(text: str) -> list[tuple[str, float, str]]:
    """Parse bulk lines such as ``Wall repaint - living room | 650 | living room``."""
    out = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        label = parts[0]
        if not label:
            continue
        amount_s = parts[1] if len(parts) > 1 else line
        amount_s = re.sub(r"[^0-9.\-]", "", amount_s.replace(",", ""))
        try:
            amount = float(amount_s) if amount_s else 0.0
        except ValueError:
            amount = 0.0
        area = parts[2] if len(parts) > 2 else ""
        out.append((label, amount, area))
    return out


def _ev_line(phase: str, ev: dict | None) -> str:
    if not ev:
        return ""
    ts = ev.get("ts_label") or fmt_ts(ev.get("ts", 0))
    return f"{phase} {ts}: {ev.get('state')} (severity {ev.get('severity')}) — {ev.get('summary')}"


def _q(s: str | None) -> str:
    return (s or "").strip().rstrip(".")


def _response_for(verdict: str, classification: str, f: dict | None, claim_label: str) -> str:
    if f is None:
        return (
            "No condition in the move-in/move-out walkthrough recordings matches this charge. "
            "Ask the landlord for dated photographs and an itemized invoice before accepting it."
        )
    mi, mo = f.get("move_in"), f.get("move_out")
    ts_in = mi.get("ts_label") if mi else "-"
    ts_out = mo.get("ts_label") if mo else "-"
    if verdict == "supported":
        return (
            f"Supported. Move-in ({ts_in}) recorded this item as {mi['state'] if mi else 'not present'} "
            f"with no damage, while move-out ({ts_out}) records {mo['state']}: \"{_q(mo.get('summary'))}\". "
            "This is new damage during the tenancy; an itemized invoice is still required."
        )
    if verdict == "disputed" and classification == "pre_existing":
        return (
            f"Disputed — pre-existing condition. The same condition was already recorded at move-in "
            f"({ts_in}): \"{_q(mi.get('summary') if mi else '')}\". Move-out ({ts_out}) shows it unchanged "
            f"(\"{_q(mo.get('summary') if mo else '')}\"). Preexisting conditions are not chargeable to the tenant."
        )
    if verdict == "disputed" and classification == "normal_wear":
        return (
            f"Disputed — ordinary wear and tear. Move-in ({ts_in}) already recorded: "
            f"\"{_q(mi.get('summary') if mi else '')}\". Move-out ({ts_out}) shows only minor further aging "
            f"(\"{_q(mo.get('summary') if mo else '')}\"), which is ordinary wear and tear, not tenant damage."
        )
    if verdict == "negotiate":
        return (
            f"Partially supported — request an itemized invoice. Move-in ({ts_in}) already documented: "
            f"\"{_q(mi.get('summary') if mi else '')}\". Move-out ({ts_out}) records additional damage: "
            f"\"{_q(mo.get('summary') if mo else '')}\". Only the cost attributable to the new damage is "
            "chargeable; the pre-existing condition and its share of any replacement must be excluded."
        )
    if verdict == "review":
        return (
            f"Needs review — the evidence is not conclusive ({ts_out}). "
            f"{f.get('rationale', '')} Ask for dated photos and an itemized receipt before accepting."
        )
    return (
        f"Disputed — the evidence records no change related to this charge (move-in {ts_in}, move-out {ts_out})."
    )


def evaluate_claims(case: dict) -> dict[str, Any] | None:
    """Evaluate all claims against the case findings; stores and returns the result."""
    findings = case.get("findings") or []
    claims = case.get("claims") or []
    if not findings:
        return None
    results = []
    totals = {"claimed": 0.0, "supported": 0.0, "disputed": 0.0, "review": 0.0}
    counts = {v: 0 for v in VERDICT_LABELS}

    for claim in claims:
        toks = distinctive_tokens(claim.get("label", ""))
        hint = tokenize(claim.get("area_hint", ""))
        scored = []
        for f in findings:
            if f.get("classification") in ("no_change", "baseline_only"):
                # Only match informational rows if nothing else fits.
                pass
            hay = _finding_haystack(f)
            hits = sum(1 for t in toks if t in hay)
            area_bonus = 0.5 if hint and all(h in hay for h in hint) else 0.0
            if hits:
                scored.append((hits + area_bonus, -diff_engine.CLASSIFICATIONS.index(f["classification"]), f))
        best = None
        if scored:
            scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
            best = scored[0][2]
        if best is None:
            verdict, classification = "no_evidence", None
        else:
            classification = best["classification"]
            verdict = _VERDICT_BY_CLASS.get(classification, "review")

        amount = float(claim.get("amount") or 0.0)
        if verdict == "supported":
            recommended = amount
        elif verdict == "disputed":
            recommended = 0.0
        else:
            recommended = None

        totals["claimed"] += amount
        if recommended is not None:
            totals["supported" if verdict == "supported" else "disputed"] += amount
        else:
            totals["review"] += amount
        counts[verdict] += 1

        results.append(
            {
                "claim_id": claim["id"],
                "label": claim["label"],
                "amount": round(amount, 2),
                "verdict": verdict,
                "verdict_label": VERDICT_LABELS[verdict],
                "classification": classification,
                "classification_label": diff_engine.CLASS_LABELS.get(classification or "", "—"),
                "finding_id": best["id"] if best else None,
                "area": best["area"] if best else None,
                "item": best["item"] if best else None,
                "rationale": best["rationale"] if best else "",
                "response": _response_for(verdict, classification or "", best, claim["label"]),
                "recommended_amount": None if recommended is None else round(recommended, 2),
                "evidence": {
                    "move_in": best.get("move_in") if best else None,
                    "move_out": best.get("move_out") if best else None,
                },
            }
        )

    for k in ("claimed", "supported", "disputed", "review"):
        totals[k] = round(totals[k], 2)
    out = {
        "results": results,
        "totals": totals,
        "counts": counts,
        "currency": case.get("currency", "USD"),
        "evaluated_at": None,
    }
    case["claim_results"] = out
    case["letter"] = None
    return out

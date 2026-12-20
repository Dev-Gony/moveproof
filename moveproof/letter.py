"""Dispute-letter generator.

The letter is assembled deterministically from the findings and claim results;
the language model never writes the letter, so every number and timestamp in it
comes straight from the evidence ledger.
"""
from __future__ import annotations

from typing import Any

from . import config
from .store import now_iso

_SYMBOL = {"USD": "$", "KRW": "₩", "EUR": "€", "GBP": "£", "JPY": "¥", "CAD": "$", "AUD": "$"}


def money(amount: float | None, currency: str = "USD") -> str:
    if amount is None:
        return "TBD"
    cur = (currency or "USD").upper()
    sym = _SYMBOL.get(cur, "")
    if cur in ("KRW", "JPY"):
        s = f"{amount:,.0f}"
    else:
        s = f"{amount:,.2f}"
    return f"{sym}{s}" if sym else f"{s} {cur}"


def _ev_inline(ev: dict | None) -> str:
    if not ev:
        return "not shown in this recording"
    return (
        f"{ev.get('ts_label', '')} — {ev.get('state', '')} (severity {ev.get('severity', 0)}): "
        f"\"{ev.get('summary', '')}\""
    )


def build_letter(case: dict[str, Any]) -> dict[str, Any]:
    cr = case.get("claim_results")
    if not cr:
        raise ValueError("claims must be evaluated before a letter can be built")
    findings = case.get("findings") or []
    rules = case.get("rules") or {}
    manifest = case.get("manifest") or {}
    cur = case.get("currency", "USD")
    today = now_iso()[:10]
    totals = cr["totals"]
    results = cr["results"]

    tenant = case.get("tenant_name") or "[Tenant name]"
    landlord = case.get("landlord_name") or "[Landlord / property manager]"
    address = case.get("address", "")

    L: list[str] = []
    a = L.append
    a("# Response to Proposed Security Deposit Deductions")
    a("")
    a(f"**Date:** {today}  ")
    a(f"**From (tenant):** {tenant}  ")
    a(f"**To (landlord / property manager):** {landlord}  ")
    a(f"**Property:** {address}  ")
    tenancy = []
    if case.get("move_in_date"):
        tenancy.append(f"move-in {case['move_in_date']}")
    if case.get("move_out_date"):
        tenancy.append(f"move-out {case['move_out_date']}")
    if case.get("deposit_amount") is not None:
        tenancy.append(f"deposit held {money(case.get('deposit_amount'), cur)}")
    if tenancy:
        a(f"**Tenancy:** {' · '.join(tenancy)}  ")
    a("")
    a(f"Dear {landlord},")
    a("")
    a(
        "I am writing about the deductions you proposed from my security deposit for the property above. "
        "I recorded a walkthrough of the unit when I moved in"
        + (f" ({case['move_in_date']})" if case.get("move_in_date") else "")
        + " and again when I moved out"
        + (f" ({case['move_out_date']})" if case.get("move_out_date") else "")
        + ". I compared the two recordings using MoveProof, which pairs each observation from the two "
        "recordings and applies fixed, published comparison rules to them. Each point below cites the "
        "timestamp in the recordings where the condition is visible."
    )
    a("")

    a("## 1. Summary")
    a("")
    a("| Item | Amount |")
    a("|---|---:|")
    a(f"| Deductions proposed | {money(totals['claimed'], cur)} |")
    a(f"| Not contested (supported by the recordings) | {money(totals['supported'], cur)} |")
    a(f"| Disputed (pre-existing or ordinary wear and tear) | {money(totals['disputed'], cur)} |")
    a(f"| To be itemized / negotiated | {money(totals['review'], cur)} |")
    a("")

    a("## 2. Response to each proposed deduction")
    a("")
    for i, r in enumerate(results, start=1):
        ev = r.get("evidence") or {}
        a(f"### 2.{i} {r['label']} — {money(r['amount'], cur)} — **{r['verdict_label']}**")
        a("")
        if r.get("finding_id"):
            a(f"- Matched evidence row: **{r.get('area')} — {r.get('item')}** ({r.get('classification_label')})")
        else:
            a("- Matched evidence row: none")
        if ev.get("move_in"):
            a(f"- Move-in recording: {_ev_inline(ev['move_in'])}")
        else:
            a("- Move-in recording: no matching observation")
        if ev.get("move_out"):
            a(f"- Move-out recording: {_ev_inline(ev['move_out'])}")
        a(f"- Response: {r['response']}")
        rec = r.get("recommended_amount")
        if rec is not None:
            a(f"- Amount supported by this evidence: {money(rec, cur)} of {money(r['amount'], cur)}")
        else:
            a("- Amount supported by this evidence: to be substantiated by an itemized invoice")
        a("")

    a("## 3. Conditions already documented at move-in that are not chargeable to me")
    a("")
    pre = [f for f in findings if f["classification"] in ("pre_existing", "normal_wear", "aggravated")]
    if pre:
        for f in pre:
            mi = f.get("move_in") or {}
            label = {
                "pre_existing": "pre-existing",
                "normal_wear": "ordinary wear and tear",
                "aggravated": "pre-existing condition, later worsened",
            }.get(f["classification"], f["classification"])
            a(
                f"- **{f['area']} — {f['item']}** ({label}; move-in {mi.get('ts_label', '')}): "
                f"{mi.get('summary', '')}"
            )
    else:
        a("- None recorded.")
    a("")

    a(f"## 4. Deposit-return reference ({rules.get('name', case.get('jurisdiction', ''))})")
    a("")
    if rules.get("summary"):
        a(rules["summary"])
        a("")
    if rules.get("source_title"):
        a(f"Reference: {rules['source_title']} {rules.get('source_url', '')}".strip())
        a("")
    if rules.get("live_results"):
        a("Live search results reviewed (Tavily):")
        for r in rules["live_results"]:
            a(f"- {r.get('title', '')} — {r.get('url', '')}")
        a("")
    a("This reference is general information, not legal advice; confirm the current rules for your jurisdiction.")
    a("")

    a("## 5. What I request")
    a("")
    n = 1
    if totals["disputed"] > 0:
        a(
            f"{n}. Remove the disputed deductions totalling {money(totals['disputed'], cur)} — they relate to "
            "conditions that were already documented at move-in or to ordinary wear and tear."
        )
        n += 1
    if totals["review"] > 0:
        a(
            f"{n}. Provide itemized invoices or receipts for the {money(totals['review'], cur)} that remains in "
            "dispute or needs substantiation, limited to damage attributable to the tenancy and excluding the "
            "documented pre-existing condition."
        )
        n += 1
    a(
        f"{n}. Return the undisputed balance to me within the time required by the rule cited in section 4 "
        f"({rules.get('deadline_text', 'the applicable deposit-return period')}), together with the itemized statement."
    )
    a("")
    a("Sincerely,")
    a("")
    a(tenant)
    a("")

    a("---")
    a("")
    a("## Appendix A — Evidence manifest")
    a("")
    files = manifest.get("files") or []
    if files:
        for f in files:
            a(
                f"- **{f.get('phase')}** — {f.get('filename')} · {f.get('bytes', 0):,} bytes · "
                f"SHA-256 `{f.get('sha256', '')}` · captured {f.get('captured_date') or 'not specified'}"
            )
            ts = ", ".join(fr.get("ts_label", "") for fr in f.get("frames", []))
            if ts:
                a(f"  - frames analyzed: {ts}")
    else:
        a("- No media registered.")
    a("")
    a(
        f"- Analysis: {manifest.get('model') or 'mock demo provider'}"
        f" · mode: {manifest.get('mode')} · pipeline {manifest.get('pipeline_version')}"
        f" · prompt {manifest.get('prompt_version')}"
    )
    if manifest.get("generated_at"):
        a(f"- Manifest generated: {manifest['generated_at']}")
    a("")
    a(
        f"*Generated by MoveProof {config.VERSION} — decision support built from the tenant's own walkthrough "
        "recordings; not legal advice. The recordings and this report should be kept as evidence.*"
    )

    md = "\n".join(L).strip() + "\n"
    return {"markdown": md, "generated_at": now_iso()}

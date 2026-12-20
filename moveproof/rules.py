"""Jurisdiction deposit-return references.

Bundled knowledge is deliberately small and cited; when TAVILY_API_KEY is set
the lookup also performs a live Tavily Search at runtime and stores the top
results next to the bundled reference.
"""
from __future__ import annotations

from typing import Any

from . import config, tavily_tool

KB: dict[str, dict[str, Any]] = {
    "US-CA": {
        "name": "California, USA",
        "summary": (
            "Cal. Civ. Code § 1950.5: after the tenant vacates, the landlord must return the security "
            "deposit or furnish a written, itemized statement of deductions (with copies of invoices, "
            "receipts, or bills) no later than 21 calendar days after the tenant has vacated. "
            "The landlord may not claim for defective conditions that preexisted the tenancy or for "
            "ordinary wear and tear, whether it preexisted or occurred during the tenancy; deductions "
            "are limited to amounts reasonably necessary to restore the unit to its condition at "
            "the inception of the tenancy, exclusive of ordinary wear and tear."
        ),
        "deadline_days": 21,
        "deadline_text": "no later than 21 calendar days after the tenant has vacated (Cal. Civ. Code § 1950.5)",
        "source_title": "California Civil Code § 1950.5 (leginfo.legislature.ca.gov)",
        "source_url": "https://leginfo.legislature.ca.gov/faces/codes_displaySection.xhtml?lawCode=CIV&sectionNum=1950.5",
        "key_points": [
            "Itemized statement and supporting receipts/invoices required",
            "No claim for pre-existing defective conditions or ordinary wear and tear",
            "Deductions limited to restoring the unit to its move-in condition",
        ],
    },
    "KR": {
        "name": "South Korea",
        "summary": (
            "주택임대차보호법은 임차인에게 대항력·우선변제권(확정일자) 등을 인정하고, 임대차가 종료하면 "
            "임대인은 보증금 반환 의무를 부담합니다. 보증금이 반환되지 않으면 내용증명으로 반환을 청구하고, "
            "이행되지 않으면 지급명령·소송 등을 고려합니다. 임대차 종료 전후로 집 상태를 사진·영상으로 "
            "남겨 두고, 원상복구 비용은 임대인의 수선 의무와 통상의 사용으로 인한 마모를 구분해 다퉈야 합니다."
        ),
        "deadline_days": None,
        "deadline_text": (
            "보증금 반환은 임대차 종료(목적물 반환)와 동시이행 관계가 원칙이며, 미반환 시 내용증명을 "
            "보내고 지급명령·소송을 고려하세요. 구체적인 기한·절차는 변호사 상담이나 법령 원문으로 확인하세요."
        ),
        "source_title": "주택임대차보호법 (국가법령정보센터)",
        "source_url": "https://www.law.go.kr/법령/주택임대차보호법",
        "key_points": [
            "임대차 종료 시 보증금 반환 청구 (내용증명으로 증거 확보)",
            "대항력(인도+전입신고)과 우선변제권(확정일자) 확인",
            "미반환 시 지급명령·소액소송, 필요 시 임차권등기명령 검토",
        ],
    },
}

_ALIASES = {
    "US-CA": "US-CA", "CA": "US-CA", "CALIFORNIA": "US-CA", "US_CA": "US-CA", "USCA": "US-CA",
    "KR": "KR", "KOREA": "KR", "SOUTH KOREA": "KR", "REPUBLIC OF KOREA": "KR", "대한민국": "KR", "한국": "KR",
}


def normalize(jurisdiction: str) -> str:
    raw = (jurisdiction or "").strip()
    return _ALIASES.get(raw.upper(), raw if raw.upper() in KB else "")


def kb_entry(jurisdiction: str) -> dict[str, Any] | None:
    key = normalize(jurisdiction)
    return KB.get(key)


def lookup(jurisdiction: str, *, use_tavily: bool = True, session=None) -> dict[str, Any]:
    key = normalize(jurisdiction)
    entry = KB.get(key)
    out: dict[str, Any] = {
        "jurisdiction": key or (jurisdiction or "unspecified"),
        "name": entry["name"] if entry else (jurisdiction or "unspecified jurisdiction"),
        "summary": entry["summary"] if entry else (
            "No bundled reference covers this jurisdiction. Consult your local tenancy authority "
            "or a legal aid service for the deposit-return deadline and deduction rules."
        ),
        "deadline_days": entry.get("deadline_days") if entry else None,
        "deadline_text": entry.get("deadline_text") if entry else "",
        "source_title": entry.get("source_title") if entry else "",
        "source_url": entry.get("source_url") if entry else "",
        "key_points": entry.get("key_points", []) if entry else [],
        "provider": "bundled-kb",
        "live_results": [],
        "live_query": None,
        "note": "Bundled reference only — verify against the current law. Not legal advice.",
    }
    if use_tavily and config.tavily_enabled():
        name = out["name"]
        query = (
            f"security deposit return deadline itemized deductions ordinary wear and tear "
            f"preexisting condition {name} law"
        )
        try:
            res = tavily_tool.search(query, max_results=3, session=session)
            out["live_results"] = res["results"]
            out["live_query"] = query
            out["provider"] = "tavily+bundled-kb" if entry else "tavily"
            out["tavily_duration_ms"] = res["duration_ms"]
            out["note"] = "Bundled reference plus live Tavily Search results — verify against current law. Not legal advice."
        except Exception as exc:  # keep the bundled reference if the live call fails
            out["note"] = f"Tavily lookup failed ({exc}); showing bundled reference only. Not legal advice."
    return out

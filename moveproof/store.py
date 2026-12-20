"""File-system case store.

A case is a single JSON document under ``{DATA_DIR}/cases/{id}.json`` and a
folder with uploaded media and sampled frames. No database is required.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from . import config

_LOCK = threading.RLock()
_KST = timezone(timedelta(hours=9))


def now_iso() -> str:
    return datetime.now(_KST).replace(microsecond=0).isoformat()


def cases_dir() -> Path:
    d = config.DATA_DIR / "cases"
    d.mkdir(parents=True, exist_ok=True)
    return d


def case_dir(case_id: str) -> Path:
    d = cases_dir() / case_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def uploads_dir(case_id: str) -> Path:
    d = case_dir(case_id) / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def frames_dir(case_id: str) -> Path:
    d = case_dir(case_id) / "frames"
    d.mkdir(parents=True, exist_ok=True)
    return d


def case_path(case_id: str) -> Path:
    return cases_dir() / f"{case_id}.json"


_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")


def valid_case_id(case_id: str) -> bool:
    return bool(case_id and _ID_RE.match(case_id))


def new_case_id() -> str:
    return "c-" + secrets.token_hex(4)


def save_case(case: dict[str, Any]) -> dict[str, Any]:
    with _LOCK:
        case["updated_at"] = now_iso()
        path = case_path(case["id"])
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    return case


def load_case(case_id: str) -> dict[str, Any] | None:
    if not valid_case_id(case_id):
        return None
    path = case_path(case_id)
    if not path.exists():
        return None
    with _LOCK:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None


def list_cases() -> list[dict[str, Any]]:
    out = []
    for p in sorted(cases_dir().glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            c = json.loads(p.read_text(encoding="utf-8"))
            out.append(
                {
                    "id": c.get("id"),
                    "address": c.get("address"),
                    "is_demo": c.get("is_demo", False),
                    "updated_at": c.get("updated_at"),
                    "status": case_status(c),
                }
            )
        except (OSError, json.JSONDecodeError):
            continue
    return out


def case_status(case: dict[str, Any]) -> str:
    if case.get("letter"):
        return "letter_ready"
    if case.get("claim_results"):
        return "claims_checked"
    if case.get("findings"):
        return "analyzed"
    return "draft"


def add_trace(case: dict[str, Any], step: str, detail: str = "", **extra: Any) -> dict[str, Any]:
    entry = {"step": step, "detail": detail, "at": now_iso()}
    entry.update({k: v for k, v in extra.items() if v is not None})
    case.setdefault("trace", []).append(entry)
    return entry


def new_case(
    address: str,
    jurisdiction: str = "US-CA",
    move_in_date: str = "",
    move_out_date: str = "",
    deposit_amount: float | None = None,
    currency: str = "USD",
    is_demo: bool = False,
    case_id: str | None = None,
) -> dict[str, Any]:
    case = {
        "id": case_id or new_case_id(),
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "address": address.strip() or "Untitled rental",
        "jurisdiction": (jurisdiction or "US-CA").strip(),
        "tenant_name": "",
        "landlord_name": "",
        "move_in_date": move_in_date or "",
        "move_out_date": move_out_date or "",
        "deposit_amount": deposit_amount,
        "currency": currency,
        "is_demo": is_demo,
        "media": {"move_in": None, "move_out": None},
        "frames": {"move_in": [], "move_out": []},
        "ledgers": {"move_in": None, "move_out": None},
        "findings": [],
        "claims": [],
        "claim_results": None,
        "rules": None,
        "letter": None,
        "manifest": None,
        "trace": [],
    }
    return save_case(case)

"""Pipeline orchestration: frames -> condition ledgers -> diff -> claims -> letter."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import claims as claims_mod
from . import config, diff_engine, frames as frames_mod, letter as letter_mod
from . import mock_provider, nebius_client, prompts, rules as rules_mod, store

PROVIDER_LABELS = {
    "nebius": "nebius-token-factory",
    "mock": "mock-scripted-demo",
}


class AnalyzeError(RuntimeError):
    """User-facing analysis error."""


def media_source_path(case: dict, phase: str) -> Path | None:
    media = (case.get("media") or {}).get(phase)
    if not media:
        return None
    if media.get("sample_relpath"):
        return config.SAMPLE_DIR / media["sample_relpath"]
    if media.get("stored_relpath"):
        return config.DATA_DIR / media["stored_relpath"]
    if media.get("stored_relpaths"):
        return config.DATA_DIR / media["stored_relpaths"][0]
    return None


def register_demo_media(case: dict) -> None:
    """Point the demo case at the bundled synthetic videos (hashing them once)."""
    fx = mock_provider.fixture()
    for phase in ("move_in", "move_out"):
        name = fx["videos"][phase]
        p = config.SAMPLE_DIR / "videos" / name
        if not p.exists():
            continue
        case["media"][phase] = {
            "kind": "video",
            "filename": name,
            "sample_relpath": f"videos/{name}",
            "sha256": frames_mod.sha256_file(p),
            "bytes": p.stat().st_size,
            "captured_date": fx.get("dates", {}).get(phase, ""),
            "synthetic": True,
        }


def _attach_ids(obs: list[dict], phase: str) -> list[dict]:
    prefix = "mi" if phase == "move_in" else "mo"
    obs = sorted(obs, key=lambda o: (float(o.get("ts", 0)), o.get("area", ""), o.get("item", "")))
    for i, o in enumerate(obs, start=1):
        o["id"] = f"{prefix}-{i:02d}"
    return obs


def ensure_frames(case: dict) -> None:
    """Extract frames for any phase that has media but no sampled frames yet."""
    for phase, prefix in (("move_in", "mi"), ("move_out", "mo")):
        if case["frames"].get(phase):
            continue
        media = case["media"].get(phase)
        if not media:
            continue
        src = media_source_path(case, phase)
        if src is None or not src.exists():
            raise AnalyzeError(f"The {phase.replace('_', '-')} media file is missing on disk.")
        out_dir = store.frames_dir(case["id"])
        started = time.time()
        try:
            if media["kind"] == "video":
                res = frames_mod.sample_video(
                    src,
                    out_dir,
                    prefix,
                    max_frames=config.MAX_FRAMES,
                    max_width=config.FRAME_MAX_WIDTH,
                    quality=config.FRAME_JPEG_QUALITY,
                )
                case["frames"][phase] = res["frames"]
                media["duration_sec"] = res["duration_sec"]
                media["fps"] = res["fps"]
            else:
                paths = [config.DATA_DIR / p for p in media.get("stored_relpaths", [])]
                res = frames_mod.import_photos(
                    paths,
                    out_dir,
                    prefix,
                    max_frames=config.MAX_FRAMES,
                    max_width=config.FRAME_MAX_WIDTH,
                    quality=config.FRAME_JPEG_QUALITY,
                )
                case["frames"][phase] = res["frames"]
        except Exception as exc:
            raise AnalyzeError(f"Could not sample frames from the {phase} media: {exc}") from exc
        store.add_trace(
            case,
            "frame_sampling",
            f"{phase}: sampled {len(case['frames'][phase])} frames from {media.get('filename')}",
            phase=phase,
            frames=len(case["frames"][phase]),
            duration_ms=int((time.time() - started) * 1000),
        )


def _bind_live_observations(raw_obs: list[dict], phase_frames: list[dict]) -> list[dict]:
    out = []
    for o in raw_obs:
        target = float(o.get("reported_ts", 0.0))
        idx = min(range(len(phase_frames)), key=lambda i: abs(float(phase_frames[i]["ts"]) - target))
        fr = phase_frames[idx]
        out.append(
            {
                "area": o["area"],
                "item": o["item"],
                "state": o["state"],
                "severity": int(o["severity"]),
                "summary": o["summary"],
                "confidence": float(o["confidence"]),
                "reported_ts": round(target, 1),
                "ts": round(float(fr["ts"]), 1),
                "frame_index": idx,
                "frame": fr["file"],
                "kind": fr.get("kind", "video"),
            }
        )
    return out


def run_phase(case: dict, phase: str, provider: str, session=None) -> dict:
    frames = case["frames"][phase]
    frame_paths = [store.frames_dir(case["id"]) / f["file"] for f in frames]
    media = case["media"][phase]
    started = time.time()

    if provider == "nebius":
        client = nebius_client.NebiusClient(session=session)
        date_str = case.get("move_in_date" if phase == "move_in" else "move_out_date") or ""
        try:
            result = client.analyze_frames(
                phase, frames, frame_paths, address=case.get("address", ""), date_str=date_str
            )
        except nebius_client.NebiusError as exc:
            store.add_trace(case, "vision_error", str(exc)[:400], phase=phase)
            raise AnalyzeError(f"Nebius Token Factory analysis failed for {phase}: {exc}") from exc
        raw = result["ledger"]["observations"]
        obs = _bind_live_observations(raw, frames)
        ledger = {
            "phase": phase,
            "observations": _attach_ids(obs, phase),
            "provider": PROVIDER_LABELS["nebius"],
            "model": result.get("model"),
            "usage": result.get("usage") or {},
            "finish_reason": result.get("finish_reason"),
            "structured_fallback": result.get("structured_fallback", False),
            "request_id": result.get("id"),
            "duration_ms": result.get("duration_ms"),
            "analyzed_at": store.now_iso(),
        }
        store.add_trace(
            case,
            "vision_analysis",
            f"{phase}: {len(obs)} observations from {result.get('model')}",
            phase=phase,
            provider=PROVIDER_LABELS["nebius"],
            model=result.get("model"),
            usage=result.get("usage") or None,
            duration_ms=result.get("duration_ms"),
        )
        return ledger

    # ---- mock provider ---------------------------------------------------
    if not case.get("is_demo"):
        raise AnalyzeError(
            "Mock mode cannot analyze your own recordings: there is no API key configured. "
            "Set NEBIUS_API_KEY (Builder Program credits) and MOVEPROOF_MODE=auto to run live inference, "
            "or open the bundled sample case for an offline demo."
        )
    obs = mock_provider.observations_for(phase, frames)
    ledger = {
        "phase": phase,
        "observations": _attach_ids(obs, phase),
        "provider": PROVIDER_LABELS["mock"],
        "model": None,
        "usage": {},
        "duration_ms": int((time.time() - started) * 1000),
        "analyzed_at": store.now_iso(),
    }
    store.add_trace(
        case,
        "vision_analysis",
        f"{phase}: {len(obs)} observations (scripted demo fixture, no model call)",
        phase=phase,
        provider=PROVIDER_LABELS["mock"],
        duration_ms=ledger["duration_ms"],
    )
    return ledger


def build_manifest(case: dict, provider: str) -> dict:
    files = []
    for phase in ("move_in", "move_out"):
        media = case["media"].get(phase)
        if not media:
            continue
        frs = []
        for f in case["frames"].get(phase, []):
            frs.append(
                {
                    "index": f["index"],
                    "ts": f["ts"],
                    "ts_label": frames_mod.fmt_ts(f["ts"]) if f.get("kind") == "video" else f"photo {f['index'] + 1}",
                    "sha256": f.get("sha256"),
                }
            )
        files.append(
            {
                "phase": phase,
                "filename": media.get("filename"),
                "bytes": media.get("bytes"),
                "sha256": media.get("sha256"),
                "captured_date": media.get("captured_date") or "",
                "frames": frs,
            }
        )
    ledgers = case.get("ledgers") or {}
    model = None
    for ph in ("move_in", "move_out"):
        lg = ledgers.get(ph)
        if lg and lg.get("provider") == PROVIDER_LABELS["nebius"]:
            model = lg.get("model")
    return {
        "generated_at": store.now_iso(),
        "mode": PROVIDER_LABELS[provider],
        "model": model,
        "model_configured": config.NEBIUS_MODEL,
        "pipeline_version": config.PIPELINE_VERSION,
        "prompt_version": config.PROMPT_VERSION,
        "app_version": config.VERSION,
        "files": files,
    }


def analyze_case(case: dict, *, force_provider: str | None = None, session=None) -> dict:
    """Run the full pipeline on a case (frames -> ledgers -> findings -> rules -> claims -> letter)."""
    if force_provider:
        provider = force_provider
    else:
        provider = "nebius" if config.nebius_mode() == "live" else "mock"
    if provider not in ("mock", "nebius"):
        raise AnalyzeError(f"unknown provider {provider}")
    if provider == "nebius" and not config.NEBIUS_API_KEY:
        raise AnalyzeError("NEBIUS_API_KEY is not configured")

    missing = [p for p in ("move_in", "move_out") if not case["media"].get(p)]
    if missing:
        raise AnalyzeError(
            "Add both a move-in and a move-out walkthrough before analyzing (missing: "
            + ", ".join(m.replace("_", "-") for m in missing)
            + ")."
        )
    if provider == "mock" and not case.get("is_demo"):
        raise AnalyzeError(
            "Mock mode cannot analyze your own recordings: there is no API key configured. "
            "Set NEBIUS_API_KEY (Builder Program credits) with MOVEPROOF_MODE=auto to run live inference, "
            "or open the bundled sample case for an offline demo."
        )

    ensure_frames(case)
    case["ledgers"] = {"move_in": None, "move_out": None}
    case["ledgers"]["move_in"] = run_phase(case, "move_in", provider, session=session)
    case["ledgers"]["move_out"] = run_phase(case, "move_out", provider, session=session)

    findings = diff_engine.compare(
        case["ledgers"]["move_in"], case["ledgers"]["move_out"], config.CONFIDENCE_FLOOR
    )
    case["findings"] = findings
    summary = diff_engine.summarize(findings)
    store.add_trace(
        case,
        "evidence_diff",
        f"{len(findings)} findings: "
        + ", ".join(f"{k}={summary[k]}" for k in diff_engine.CLASSIFICATIONS if summary.get(k)),
    )

    started = time.time()
    rl = rules_mod.lookup(case.get("jurisdiction", ""), session=session)
    case["rules"] = rl
    store.add_trace(
        case,
        "rules_lookup",
        f"{rl['jurisdiction']} via {rl['provider']}",
        provider=rl["provider"],
        duration_ms=int((time.time() - started) * 1000),
        live_results=len(rl.get("live_results") or []),
    )

    if case.get("claims"):
        claims_mod.evaluate_claims(case)
        store.add_trace(case, "claim_check", f"{len(case['claims'])} claims evaluated")

    case["manifest"] = build_manifest(case, provider)
    if case.get("claim_results"):
        case["letter"] = letter_mod.build_letter(case)
        store.add_trace(case, "letter_generation", "dispute letter built from findings and claim results")

    case["analysis_mode"] = PROVIDER_LABELS[provider]
    case["analyzed_at"] = store.now_iso()
    return store.save_case(case)


def evaluate_and_letter(case: dict) -> dict:
    """Re-run claim evaluation and letter generation with the existing findings."""
    if not case.get("findings"):
        raise AnalyzeError("Run the analysis first — there are no findings to check claims against.")
    if case.get("claims"):
        claims_mod.evaluate_claims(case)
    case["letter"] = letter_mod.build_letter(case) if case.get("claim_results") else None
    return store.save_case(case)

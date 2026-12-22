"""Deterministic frame sampling for walkthrough videos and photo sets.

Videos are sampled at evenly spaced timestamps (midpoints of equal slices), so
the same video always yields the same frames and timestamps. Every sampled
frame is hashed (SHA-256) for the evidence manifest.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

def _cv2():
    """Import OpenCV on demand so pages that only view an existing case work without it."""
    import cv2

    return cv2


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fmt_ts(ts: float) -> str:
    ts = max(0.0, float(ts))
    m = int(ts // 60)
    s = ts - 60 * m
    return f"{m:02d}:{s:04.1f}"


def _resize(img, max_width: int):
    h, w = img.shape[:2]
    if w <= max_width:
        return img
    scale = max_width / float(w)
    cv2 = _cv2()
    return cv2.resize(img, (max_width, int(round(h * scale))), interpolation=cv2.INTER_AREA)


def _write_jpeg(img, path: Path, quality: int = 85) -> tuple[int, int]:
    cv2 = _cv2()
    ok = cv2.imwrite(str(path), img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError(f"could not write frame {path}")
    h, w = img.shape[:2]
    return w, h


def sample_video(
    src: str | Path,
    out_dir: str | Path,
    prefix: str,
    max_frames: int = 9,
    max_width: int = 768,
    quality: int = 85,
) -> dict[str, Any]:
    """Sample up to ``max_frames`` frames from a video.

    Returns ``{"duration_sec", "fps", "frame_count", "frames": [...], "sampled_from": src_name}``.
    """
    src = Path(src)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cv2 = _cv2()
    cap = cv2.VideoCapture(str(src))
    if not cap.isOpened():
        raise ValueError(f"cannot open video: {src.name}")
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if fps <= 0 or count <= 0:
            raise ValueError("video has no readable frame timing")
        duration = count / fps
        # ~1 frame per 2 seconds, capped by max_frames, at least 1.
        n = min(max_frames, max(1, int(round(duration / 2.0))))
        n = min(n, max(1, count))
        frames: list[dict[str, Any]] = []
        for i in range(n):
            ts = duration * (i + 0.5) / n
            idx = min(count - 1, max(0, int(ts * fps)))
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, img = cap.read()
            if not ok or img is None:
                continue
            img = _resize(img, max_width)
            fname = f"{prefix}_{i:02d}_ts{int(ts):03d}.jpg"
            fpath = out_dir / fname
            w, h = _write_jpeg(img, fpath, quality)
            frames.append(
                {
                    "index": len(frames),
                    "ts": round(float(ts), 1),
                    "kind": "video",
                    "file": fname,
                    "sha256": sha256_file(fpath),
                    "width": w,
                    "height": h,
                }
            )
        if not frames:
            raise ValueError("no frames could be extracted from the video")
        return {
            "kind": "video",
            "duration_sec": round(duration, 2),
            "fps": round(fps, 2),
            "frame_count": count,
            "sampled_from": src.name,
            "frames": frames,
        }
    finally:
        cap.release()


def import_photos(
    paths: list[str | Path],
    out_dir: str | Path,
    prefix: str,
    max_frames: int = 9,
    max_width: int = 768,
    quality: int = 85,
) -> dict[str, Any]:
    """Normalise a photo set (already in walkthrough order) into sampled frames."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    chosen = list(paths)[:max_frames]
    frames: list[dict[str, Any]] = []
    for i, p in enumerate(chosen):
        cv2 = _cv2()
        img = cv2.imread(str(p))
        if img is None:
            continue
        img = _resize(img, max_width)
        fname = f"{prefix}_{len(frames):02d}_photo.jpg"
        fpath = out_dir / fname
        w, h = _write_jpeg(img, fpath, quality)
        frames.append(
            {
                "index": len(frames),
                "ts": float(len(frames)),  # ordinal, not a timestamp
                "kind": "photo",
                "file": fname,
                "sha256": sha256_file(fpath),
                "width": w,
                "height": h,
            }
        )
    if not frames:
        raise ValueError("no readable photos were provided")
    return {
        "kind": "photo_set",
        "duration_sec": None,
        "fps": None,
        "frame_count": len(frames),
        "sampled_from": f"{len(frames)} photo(s)",
        "frames": frames,
    }


def read_frame_bytes(path: str | Path) -> bytes:
    return Path(path).read_bytes()

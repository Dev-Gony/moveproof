from pathlib import Path

import numpy as np
import cv2

from moveproof import config, frames

ROOT = Path(__file__).resolve().parent.parent
DEMO_IN = config.SAMPLE_DIR / "videos" / "movein_demo.mp4"


def test_fmt_ts():
    assert frames.fmt_ts(0) == "00:00.0"
    assert frames.fmt_ts(3) == "00:03.0"
    assert frames.fmt_ts(63.5) == "01:03.5"


def test_sample_video_demo(tmp_path):
    assert DEMO_IN.exists(), "run scripts/make_sample_media.py first"
    res = frames.sample_video(DEMO_IN, tmp_path, "mi", max_frames=10, max_width=768)
    assert res["kind"] == "video"
    assert abs(res["duration_sec"] - 60.0) < 0.5
    assert len(res["frames"]) == 10
    ts = [f["ts"] for f in res["frames"]]
    assert ts == [3.0, 9.0, 15.0, 21.0, 27.0, 33.0, 39.0, 45.0, 51.0, 57.0]
    for f in res["frames"]:
        p = tmp_path / f["file"]
        assert p.exists() and p.stat().st_size > 1000
        assert len(f["sha256"]) == 64
        assert f["width"] <= 768
    # Deterministic: a second run yields identical hashes.
    res2 = frames.sample_video(DEMO_IN, tmp_path / "again", "mi", max_frames=10, max_width=768)
    assert [f["sha256"] for f in res["frames"]] == [f["sha256"] for f in res2["frames"]]


def test_import_photos(tmp_path):
    paths = []
    for i, color in enumerate([(200, 50, 50), (50, 200, 50), (50, 50, 200)]):
        p = tmp_path / f"IMG_{i:04d}.jpg"
        img = np.full((480, 640, 3), color, dtype=np.uint8)
        cv2.imwrite(str(p), img)
        paths.append(p)
    out = tmp_path / "frames"
    res = frames.import_photos(paths, out, "mi", max_frames=2, max_width=320)
    assert res["kind"] == "photo_set"
    assert len(res["frames"]) == 2
    assert all(f["kind"] == "photo" for f in res["frames"])
    assert all(f["width"] <= 320 for f in res["frames"])
    assert (out / res["frames"][0]["file"]).exists()


def test_sample_video_rejects_non_video(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    try:
        frames.sample_video(bad, tmp_path, "x", max_frames=3)
        raise AssertionError("expected ValueError")
    except ValueError:
        pass

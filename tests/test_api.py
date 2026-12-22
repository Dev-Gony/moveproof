import io
import json

import cv2
import numpy as np

from moveproof import config, store


def _photo_bytes(color=(180, 120, 90)):
    img = np.full((360, 640, 3), color, dtype=np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return io.BytesIO(buf.tobytes())


def test_index_and_health(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"MoveProof" in r.data and b"Open the sample case" in r.data
    h = client.get("/healthz").get_json()
    assert h["ok"] is True and h["mode"] == "mock"
    meta = client.get("/api/meta").get_json()
    assert meta["runtime"]["app"] == "MoveProof"


def test_demo_flow_end_to_end(client):
    r = client.post("/demo")
    assert r.status_code == 302 and "/cases/demo" in r.headers["Location"]

    page = client.get("/cases/demo")
    assert page.status_code == 200
    assert b"12 Harbor Ave" in page.data
    assert b"Bundled sample case" in page.data

    ledger = client.get("/cases/demo/ledger")
    assert ledger.status_code == 200
    assert b"PRE-EXISTING" in ledger.data and b"NEW DAMAGE" in ledger.data
    assert b"ORDINARY WEAR" in ledger.data

    claims = client.get("/cases/demo/claims")
    assert claims.status_code == 200
    assert b"DISPUTED" in claims.data and b"NEGOTIATE" in claims.data and b"UPHELD" in claims.data
    assert b"$2,970.00" in claims.data

    letter = client.get("/cases/demo/letter")
    assert letter.status_code == 200
    assert b"Response to Proposed Security Deposit Deductions" in letter.data
    assert b"letter-paper" in letter.data

    md = client.get("/cases/demo/letter.md")
    assert md.status_code == 200
    assert "attachment" in md.headers["Content-Disposition"]
    assert md.data.decode().startswith("# Response to Proposed")

    trace = client.get("/cases/demo/trace")
    assert trace.status_code == 200
    assert b"Evidence manifest" in trace.data and b"mock-scripted-demo" in trace.data

    api = client.get("/api/cases/demo").get_json()
    assert api["status"] == "letter_ready"
    assert len(api["findings"]) == 10
    assert api["claim_results"]["totals"]["supported"] == 300.0
    assert api["manifest"]["files"][0]["sha256"]

    # Frame image is served from the case's frames directory
    case = store.load_case("demo")
    fname = case["frames"]["move_in"][0]["file"]
    fr = client.get(f"/frames/demo/{fname}")
    assert fr.status_code == 200 and fr.data[:2] == b"\xff\xd8"
    assert client.get("/frames/demo/../../etc/passwd").status_code == 404
    assert client.get("/frames/demo/badname.jpg").status_code == 404


def test_create_case_and_uploads(client, isolated):
    r = client.post("/cases", data={"address": "7 Maple St, Apt 2", "jurisdiction": "US-CA", "currency": "USD",
                                    "move_in_date": "2026-04-01", "move_out_date": "2026-10-01", "deposit_amount": "1,500"})
    assert r.status_code == 302
    case_id = r.headers["Location"].rsplit("/", 1)[-1]
    case = store.load_case(case_id)
    assert case["address"] == "7 Maple St, Apt 2" and case["deposit_amount"] == 1500.0

    # Upload photos for both phases
    r1 = client.post(f"/cases/{case_id}/upload", data={"phase": "move_in", "captured_date": "2026-04-01",
                                                       "files": [(_photo_bytes((200, 80, 80)), "IMG_001.jpg"), (_photo_bytes((190, 90, 80)), "IMG_002.jpg")]},
                     content_type="multipart/form-data", follow_redirects=True)
    assert b"Move-in walkthrough saved" in r1.data
    r2 = client.post(f"/cases/{case_id}/upload", data={"phase": "move_out", "captured_date": "2026-10-01",
                                                       "files": [(_photo_bytes((80, 80, 200)), "IMG_101.jpg")]},
                     content_type="multipart/form-data", follow_redirects=True)
    assert b"Move-out walkthrough saved" in r2.data
    case = store.load_case(case_id)
    assert case["media"]["move_in"]["kind"] == "photo_set"
    assert len(case["media"]["move_in"]["stored_relpaths"]) == 2
    assert case["media"]["move_out"]["kind"] == "photo_set"

    # Analyzing own recordings in mock mode is refused with a clear message
    r3 = client.post(f"/cases/{case_id}/analyze", follow_redirects=True)
    assert b"Mock mode cannot analyze your own recordings" in r3.data
    case = store.load_case(case_id)
    assert case["frames"]["move_in"] == []  # refused before spending work
    assert case["findings"] == []

    # Unsupported file type is rejected
    bad = client.post(f"/cases/{case_id}/upload", data={"phase": "move_out", "files": [(io.BytesIO(b"hello"), "notes.txt")]},
                      content_type="multipart/form-data", follow_redirects=True)
    assert b"Unsupported file type" in bad.data

    # Claim page without findings asks for the analysis
    cp = client.get(f"/cases/{case_id}/claims")
    assert b"Run the analysis first" in cp.data


def test_claims_add_and_delete(client, demo):
    r = client.post("/cases/demo/claims", data={"action": "add", "label": "Kitchen countertop resurfacing", "amount": "250", "area_hint": "kitchen"},
                    follow_redirects=True)
    assert r.status_code == 200 and b"Kitchen countertop resurfacing" in r.data
    case = store.load_case("demo")
    assert len(case["claims"]) == 6
    new_res = [x for x in case["claim_results"]["results"] if x["label"] == "Kitchen countertop resurfacing"][0]
    assert new_res["verdict"] == "disputed" and new_res["classification"] == "pre_existing"
    assert case["claim_results"]["totals"]["claimed"] == 3220.0

    # Bulk add
    rb = client.post("/cases/demo/claims", data={"action": "bulk", "bulk": "Bathroom bathtub chip repair | 95 | bathroom\nMystery fee | 40"},
                     follow_redirects=True)
    assert rb.status_code == 200
    case = store.load_case("demo")
    assert len(case["claims"]) == 8
    verdicts = [x["verdict"] for x in case["claim_results"]["results"][-2:]]
    assert verdicts == ["disputed", "no_evidence"]

    # Delete one
    rd = client.post("/cases/demo/claims", data={"action": "delete", "claim_id": "c-08"}, follow_redirects=True)
    assert rd.status_code == 200
    case = store.load_case("demo")
    assert len(case["claims"]) == 7 and case["claims"][-1]["id"] == "c-07"


def test_letter_regenerate_and_empty_states(client, isolated):
    r = client.post("/cases", data={"address": "Empty case"})
    case_id = r.headers["Location"].rsplit("/", 1)[-1]
    assert b"No letter yet" in client.get(f"/cases/{case_id}/letter").data
    assert b"No findings yet" in client.get(f"/cases/{case_id}/ledger").data
    regen = client.post(f"/cases/{case_id}/letter", follow_redirects=True)
    assert b"Run the analysis first" in regen.data
    assert client.post(f"/cases/{case_id}/claims", data={"action": "add", "label": "x", "amount": "1"}, follow_redirects=True).status_code == 200


def test_404s(client):
    assert client.get("/cases/does-not-exist").status_code == 404
    assert client.get("/api/cases/nope").status_code == 404
    assert client.get("/cases/demo/letter.md").status_code == 404


def test_demo_reseed_is_fresh(client, demo):
    first = client.get("/cases/demo").data
    client.post("/demo")
    second = client.get("/cases/demo").data
    assert b"12 Harbor Ave" in first and b"12 Harbor Ave" in second
    case = store.load_case("demo")
    assert len(case["claims"]) == 5


def test_video_upload_registers_sha256(client, isolated):
    from moveproof import frames as frames_mod

    sample = config.SAMPLE_DIR / "videos" / "moveout_demo.mp4"
    r = client.post("/cases", data={"address": "9 Video Way"})
    case_id = r.headers["Location"].rsplit("/", 1)[-1]
    for phase, date in (("move_in", "2026-05-01"), ("move_out", "2026-11-01")):
        with open(sample, "rb") as fh:
            resp = client.post(
                f"/cases/{case_id}/upload",
                data={"phase": phase, "captured_date": date, "files": [(io.BytesIO(fh.read()), "walkthrough.mp4")]},
                content_type="multipart/form-data",
                follow_redirects=True,
            )
        assert b"walkthrough saved" in resp.data
    case = store.load_case(case_id)
    media = case["media"]["move_in"]
    assert media["kind"] == "video" and media["bytes"] == sample.stat().st_size
    assert media["sha256"] == frames_mod.sha256_file(sample)
    stored = isolated / media["stored_relpath"]
    assert stored.exists() and stored.stat().st_size == sample.stat().st_size
    assert case["media"]["move_out"]["captured_date"] == "2026-11-01"


def test_readonly_demo_blocks_post_actions(client, demo, monkeypatch):
    monkeypatch.setenv("MOVEPROOF_READONLY_DEMO", "1")
    resp = client.post("/cases/demo/analyze")
    assert resp.status_code == 302
    assert client.get("/cases/demo/ledger").status_code == 200

import json
from pathlib import Path

import pytest

from moveproof import analyzer, claims, config, mock_provider, nebius_client, store

ROOT = Path(__file__).resolve().parent.parent


class FakeResp:
    def __init__(self, status_code, payload=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload or {})

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def _ledger_text(phase="move_in"):
    fx = mock_provider.fixture()
    obs = [
        {
            "area": o["area"],
            "item": o["item"],
            "state": o["state"],
            "severity": o["severity"],
            "summary": o["summary"],
            "evidence_timestamp_sec": o["target_ts"],
            "confidence": o["confidence"],
        }
        for o in fx["mock_observations"][phase]
    ]
    return json.dumps({"phase": phase, "frames_reviewed": len(obs), "observations": obs})


def _chat_payload(content, model="nvidia/Nemotron-3.5-Super-VL", usage=None):
    return {
        "id": "cmpl-test",
        "model": model,
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": usage or {"prompt_tokens": 1234, "completion_tokens": 321, "total_tokens": 1555},
    }


def _frames(tmp_path, n=10):
    frames = []
    paths = []
    for i in range(n):
        p = tmp_path / f"f{i}.jpg"
        p.write_bytes(b"\xff\xd8\xff\xd9" + bytes([i]))
        paths.append(p)
        frames.append({"index": i, "ts": 3.0 + 6 * i, "kind": "video", "file": p.name, "sha256": "0" * 64, "width": 768, "height": 432})
    return frames, paths


def test_chat_and_analyze_frames_payload(tmp_path):
    frames, paths = _frames(tmp_path)
    text = "```json\n" + _ledger_text("move_in") + "\n```"
    sess = FakeSession([FakeResp(200, _chat_payload(text)), FakeResp(200, _chat_payload(text))])
    client = nebius_client.NebiusClient(api_key="nb-test", session=sess)
    res = client.analyze_frames("move_in", frames, paths, address="12 Test St", date_str="2026-03-15")
    assert len(res["ledger"]["observations"]) == 10
    assert res["ledger"]["frames_reviewed"] == 10
    assert res["ledger"]["observations"][0]["area"] == "Living room"
    assert res["usage"]["total_tokens"] == 3110
    assert res["duration_ms"] >= 0 and res["structured_fallback"] is False

    # 10 frames exceed the 8-image prompt limit, so they go out as 8 + 2.
    assert res["batch_count"] == 2
    assert len(sess.calls) == 2
    call = sess.calls[0]
    assert call["url"] == "https://api.tokenfactory.nebius.com/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer nb-test"
    body = call["json"]
    assert body["model"] == "nvidia/Nemotron-3.5-Super-VL"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "condition_ledger"
    assert body["chat_template_kwargs"]["enable_thinking"] is False
    user_content = body["messages"][1]["content"]
    image_parts = [p for p in user_content if p["type"] == "image_url"]
    assert len(image_parts) == 8
    assert image_parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    text_parts = [p["text"] for p in user_content if p["type"] == "text"]
    assert any("MOVE-IN" in t for t in text_parts)
    assert any("Frame 0" in t and "00:03.0" in t for t in text_parts)

    second = sess.calls[1]["json"]["messages"][1]["content"]
    second_images = [p for p in second if p["type"] == "image_url"]
    assert len(second_images) == 2
    assert any("Frame 8" in (p.get("text") or "") for p in second if p["type"] == "text")


def test_structured_output_fallback(tmp_path):
    frames, paths = _frames(tmp_path, n=1)
    sess = FakeSession([
        FakeResp(400, text='{"detail":"response_format json_schema is not supported"}'),
        FakeResp(200, _chat_payload(_ledger_text("move_out"))),
    ])
    client = nebius_client.NebiusClient(api_key="k", session=sess)
    res = client.analyze_frames("move_out", frames, paths)
    assert res["structured_fallback"] is True
    assert len(sess.calls) == 2
    assert "response_format" in sess.calls[0]["json"]
    assert "response_format" not in sess.calls[1]["json"]


def test_http_error_raises():
    sess = FakeSession([FakeResp(500, text="boom")])
    client = nebius_client.NebiusClient(api_key="k", session=sess)
    with pytest.raises(nebius_client.NebiusError):
        client.chat([{"role": "user", "content": "hi"}], response_format=None)


def test_request_exception_raises():
    import requests

    sess = FakeSession([requests.ConnectionError("offline")])
    client = nebius_client.NebiusClient(api_key="k", session=sess)
    with pytest.raises(nebius_client.NebiusError):
        client.chat([{"role": "user", "content": "hi"}], response_format=None)


def test_validate_ledger_normalizes():
    obj = {
        "ledger": {
            "observations": [
                {
                    "area": "Kitchen",
                    "item": "Sink",
                    "state": "wear",
                    "severity": 9,
                    "summary": "Scratched.",
                    "evidence_timestamp_sec": "5",
                    "confidence": 2,
                }
            ]
        }
    }
    out = nebius_client.validate_ledger(obj, "move_in", 3)
    o = out["observations"][0]
    assert o["state"] == "minor_wear" and o["severity"] == 5
    assert o["confidence"] == 1.0 and o["reported_ts"] == 5.0
    assert out["frames_reviewed"] == 3


def test_validate_ledger_rejects_empty():
    with pytest.raises(nebius_client.NebiusParseError):
        nebius_client.validate_ledger({"observations": []}, "move_in", 1)
    with pytest.raises(nebius_client.NebiusParseError):
        nebius_client.validate_ledger({"observations": [{"area": "", "item": "", "summary": ""}]}, "move_in", 1)


def test_extract_json_object_variants():
    assert nebius_client.extract_json_object('{"a": 1}') == {"a": 1}
    assert nebius_client.extract_json_object('```json\n{"a": 2}\n```') == {"a": 2}
    assert nebius_client.extract_json_object('Here you go: {"a": 3} done') == {"a": 3}
    with pytest.raises(nebius_client.NebiusParseError):
        nebius_client.extract_json_object("no json here")
    with pytest.raises(nebius_client.NebiusParseError):
        nebius_client.extract_json_object("")


def test_chat_requires_key(monkeypatch):
    monkeypatch.setattr(config, "NEBIUS_API_KEY", "")
    client = nebius_client.NebiusClient(api_key="")
    with pytest.raises(nebius_client.NebiusError):
        client.chat([{"role": "user", "content": "hi"}])


def test_analyze_case_live_path_with_fake_session(isolated, monkeypatch):
    """The full analyzer pipeline in live mode, with the HTTP layer stubbed."""
    monkeypatch.setattr(config, "NEBIUS_API_KEY", "nb-test")
    monkeypatch.setattr(config, "_mode_raw", "auto")
    assert config.nebius_mode() == "live"

    case = store.new_case(
        "12 Test St, Oakland, CA",
        jurisdiction="US-CA",
        move_in_date="2026-03-15",
        move_out_date="2026-11-28",
        deposit_amount=3200,
    )
    analyzer.register_demo_media(case)  # reuses the bundled synthetic videos as stand-ins
    for c in mock_provider.fixture()["claims"]:
        claims.add_claim(case, c["label"], c["amount"], c.get("area_hint", ""))
    store.save_case(case)

    sess = FakeSession([
        FakeResp(200, _chat_payload(_ledger_text("move_in"))),
        FakeResp(200, _chat_payload(_ledger_text("move_in"))),
        FakeResp(200, _chat_payload(_ledger_text("move_out"))),
        FakeResp(200, _chat_payload(_ledger_text("move_out"))),
    ])
    done = analyzer.analyze_case(case, session=sess)
    assert len(sess.calls) == 4  # two batches per walkthrough (10 frames = 8 + 2)
    assert done["ledgers"]["move_in"]["provider"] == "nebius-token-factory"
    assert done["ledgers"]["move_out"]["provider"] == "nebius-token-factory"
    assert done["ledgers"]["move_in"]["model"] == "nvidia/Nemotron-3.5-Super-VL"
    assert done["analysis_mode"] == "nebius-token-factory"
    assert len(done["findings"]) == 10
    assert done["manifest"]["model"] == "nvidia/Nemotron-3.5-Super-VL"
    assert done["claim_results"]["totals"]["disputed"] == 1270.0
    assert done["letter"]["markdown"].count("SHA-256") >= 1


def test_analyze_case_live_failure_records_trace(isolated, monkeypatch):
    monkeypatch.setattr(config, "NEBIUS_API_KEY", "nb-test")
    monkeypatch.setattr(config, "_mode_raw", "auto")
    case = store.new_case("x", move_in_date="2026-01-01", move_out_date="2026-02-01")
    analyzer.register_demo_media(case)
    sess = FakeSession([FakeResp(401, text="unauthorized")])
    with pytest.raises(analyzer.AnalyzeError) as exc:
        analyzer.analyze_case(case, session=sess)
    assert "401" in str(exc.value)
    assert any(t["step"] == "vision_error" for t in case["trace"])


def test_describe_runtime_switches_with_key(isolated, monkeypatch):
    monkeypatch.setattr(config, "NEBIUS_API_KEY", "nb-test")
    monkeypatch.setattr(config, "_mode_raw", "auto")
    rt = config.describe_runtime()
    assert rt["mode"] == "live" and rt["model"] == config.NEBIUS_MODEL
    assert rt["nebius_key_present"] is True
    monkeypatch.setattr(config, "_mode_raw", "mock")
    rt2 = config.describe_runtime()
    assert rt2["mode"] == "mock" and rt2["model"] is None

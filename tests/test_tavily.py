import json

import pytest

from moveproof import config, rules, tavily_tool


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
    def __init__(self, resp):
        self.resp = resp
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return self.resp


def test_tavily_search_payload_and_parse():
    payload = {
        "query": "q",
        "results": [
            {"title": "CA 1950.5", "url": "https://example.gov/1950-5", "content": "x" * 900, "score": 0.9},
            {"title": "T2", "url": "https://example.gov/2", "content": "short", "score": 0.5},
            {"title": "T3", "url": "https://example.gov/3", "content": "short", "score": 0.4},
            {"title": "T4", "url": "https://example.gov/4", "content": "extra", "score": 0.1},
        ],
    }
    sess = FakeSession(FakeResp(200, payload))
    res = tavily_tool.search("CA deposit rule", max_results=3, api_key="tvly-test", session=sess)
    assert res["provider"] == "tavily" and len(res["results"]) == 3
    assert len(res["results"][0]["content"]) == 600
    call = sess.calls[0]
    assert call["url"] == "https://api.tavily.com/search"
    assert call["headers"]["Authorization"] == "Bearer tvly-test"
    assert call["json"]["query"] == "CA deposit rule"
    assert call["json"]["search_depth"] == "basic"
    assert call["json"]["max_results"] == 3


def test_tavily_requires_key(monkeypatch):
    monkeypatch.setattr(config, "TAVILY_API_KEY", "")
    with pytest.raises(tavily_tool.TavilyError):
        tavily_tool.search("q")


def test_tavily_http_error():
    sess = FakeSession(FakeResp(401, text="unauthorized"))
    with pytest.raises(tavily_tool.TavilyError):
        tavily_tool.search("q", api_key="bad", session=sess)


def test_rules_kb_fallback_without_key(isolated):
    out = rules.lookup("US-CA")
    assert out["provider"] == "bundled-kb"
    assert "21 calendar days" in out["summary"]
    assert out["deadline_days"] == 21
    assert out["live_results"] == []
    assert "Not legal advice" in out["note"]


def test_rules_alias_and_kb_content():
    kr = rules.lookup("대한민국")
    assert kr["jurisdiction"] == "KR" and "주택임대차보호법" in kr["summary"]
    other = rules.lookup("Atlantis")
    assert other["provider"] == "bundled-kb" and "No bundled reference" in other["summary"]


def test_rules_lookup_with_tavily(monkeypatch):
    monkeypatch.setattr(config, "TAVILY_API_KEY", "tvly-test")

    def fake_search(query, max_results=3, session=None):
        return {"provider": "tavily", "query": query, "results": [{"title": "T", "url": "https://x", "content": "c", "score": 0.9}], "duration_ms": 12}

    monkeypatch.setattr(tavily_tool, "search", fake_search)
    out = rules.lookup("US-CA")
    assert out["provider"] == "tavily+bundled-kb"
    assert out["live_results"][0]["url"] == "https://x"
    assert "Tavily" in out["note"]
    assert "California" in out["live_query"]


def test_rules_tavily_failure_falls_back(monkeypatch):
    monkeypatch.setattr(config, "TAVILY_API_KEY", "tvly-test")

    def boom(query, max_results=3, session=None):
        raise tavily_tool.TavilyError("rate limited")

    monkeypatch.setattr(tavily_tool, "search", boom)
    out = rules.lookup("US-CA")
    assert out["provider"] == "bundled-kb"
    assert "failed" in out["note"]

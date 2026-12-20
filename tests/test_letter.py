import pytest

from moveproof import letter, mdmini


def test_money_formats():
    assert letter.money(2970, "USD") == "$2,970.00"
    assert letter.money(None, "USD") == "TBD"
    assert letter.money(1234567, "KRW") == "₩1,234,567"
    assert letter.money(10, "EUR") == "€10.00"


def test_demo_letter_structure(demo):
    md = demo["letter"]["markdown"]
    assert md.startswith("# Response to Proposed Security Deposit Deductions")
    assert "## 1. Summary" in md
    assert "| Deductions proposed | $2,970.00 |" in md
    assert "| Not contested (supported by the recordings) | $300.00 |" in md
    assert "| Disputed (pre-existing or ordinary wear and tear) | $1,270.00 |" in md
    assert "| To be itemized / negotiated | $1,400.00 |" in md
    assert "### 2.1 Wall repaint - living room moisture stain — $650.00 — **DISPUTED**" in md
    assert "### 2.4 Bathroom vanity mirror replacement — $300.00 — **UPHELD**" in md
    assert "### 2.2 Hardwood floor full replacement - scratches and gouge — $1,400.00 — **NEGOTIATE**" in md
    assert "Move-in recording: 00:09.0" in md
    assert "Appendix A — Evidence manifest" in md
    assert "SHA-256" in md
    assert demo["manifest"]["files"][0]["sha256"] in md
    assert "Cal. Civ. Code" in md
    assert "not legal advice" in md.lower()


def test_letter_requires_claim_results():
    with pytest.raises(ValueError):
        letter.build_letter({"id": "x", "findings": [], "claim_results": None})


def test_md_to_html_renders_letter(demo):
    html = mdmini.md_to_html(demo["letter"]["markdown"])
    assert "<h1>Response to Proposed Security Deposit Deductions</h1>" in html
    assert "<h2>1. Summary</h2>" in html
    assert "<table>" in html and "<th>Item</th>" in html
    assert "<strong>DISPUTED</strong>" in html
    assert "<ul>" in html and "<li>" in html
    assert "<hr>" in html
    assert "&lt;" not in html  # no stray escaping of our own text


def test_md_to_html_escapes_html():
    out = mdmini.md_to_html("# Hello <script>alert(1)</script>")
    assert "&lt;script&gt;" in out and "<script>" not in out

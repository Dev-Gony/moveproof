from moveproof import claims, diff_engine, store


def test_parse_claim_lines():
    parsed = claims.parse_claim_lines("Wall repaint | 650 | living room\n\nBathroom mirror | $300\nplain line 120")
    assert parsed[0] == ("Wall repaint", 650.0, "living room")
    assert parsed[1] == ("Bathroom mirror", 300.0, "")
    assert parsed[2][0] == "plain line 120"


def test_add_claim_ids():
    case = store.new_case("x")
    c1 = claims.add_claim(case, "  A   claim ", 100, "kitchen")
    c2 = claims.add_claim(case, "B claim", "200.567")
    assert c1["id"] == "c-01" and c1["label"] == "A claim" and c1["amount"] == 100.0
    assert c2["id"] == "c-02" and c2["amount"] == 200.57


def test_demo_claims_verdicts_and_totals(demo):
    cr = demo["claim_results"]
    verdicts = {r["label"]: r for r in cr["results"]}
    wall = verdicts["Wall repaint - living room moisture stain"]
    assert wall["verdict"] == "disputed" and wall["recommended_amount"] == 0.0
    assert wall["classification"] == "pre_existing"

    floor = verdicts["Hardwood floor full replacement - scratches and gouge"]
    assert floor["verdict"] == "negotiate" and floor["recommended_amount"] is None
    assert floor["classification"] == "aggravated"

    mold = verdicts["Bathroom mold remediation"]
    assert mold["verdict"] == "disputed" and mold["classification"] == "pre_existing"

    mirror = verdicts["Bathroom vanity mirror replacement"]
    assert mirror["verdict"] == "supported" and mirror["recommended_amount"] == 300.0
    assert mirror["classification"] == "tenant_damage"

    closet = verdicts["Closet door repair - rollers off track"]
    assert closet["verdict"] == "disputed" and closet["classification"] == "normal_wear"

    t = cr["totals"]
    assert t == {"claimed": 2970.0, "supported": 300.0, "disputed": 1270.0, "review": 1400.0}
    assert cr["counts"]["supported"] == 1
    assert cr["counts"]["disputed"] == 3
    assert cr["counts"]["negotiate"] == 1


def test_unmatched_claim_is_no_evidence(demo):
    claims.add_claim(demo, "Pool umbrella replacement", 500, "")
    res = claims.evaluate_claims(demo)
    last = res["results"][-1]
    assert last["verdict"] == "no_evidence"
    assert last["finding_id"] is None
    assert last["recommended_amount"] is None
    assert res["totals"]["claimed"] == 3470.0
    assert res["totals"]["review"] == 1900.0


def test_evaluate_claims_without_findings_returns_none():
    case = store.new_case("x")
    claims.add_claim(case, "Something", 10)
    assert claims.evaluate_claims(case) is None


def test_evidence_is_attached_to_results(demo):
    r = demo["claim_results"]["results"][0]
    assert r["evidence"]["move_in"]["ts_label"].startswith("00:")
    assert r["evidence"]["move_out"]["frame"].startswith("mo_") or r["evidence"]["move_out"]["frame"].startswith("mi_")


def test_add_claim_invalidates_results_and_letter(demo):
    assert demo["claim_results"] and demo["letter"]
    claims.add_claim(demo, "New fee", 50)
    assert demo["claim_results"] is None and demo["letter"] is None

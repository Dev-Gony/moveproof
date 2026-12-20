import json
from pathlib import Path

from moveproof import diff_engine

ROOT = Path(__file__).resolve().parent.parent


def _obs(i, area, item, state, sev, conf=0.9, ts=None):
    return {
        "id": f"{i:02d}",
        "area": area,
        "item": item,
        "state": state,
        "severity": sev,
        "summary": f"{state} summary for {item}.",
        "ts": ts if ts is not None else float(i),
        "frame_index": 0,
        "frame": "x.jpg",
        "kind": "video",
        "confidence": conf,
    }


def _ledger(*obs):
    return {"phase": "x", "observations": list(obs)}


def _one(mi, mo, floor=0.55):
    findings = diff_engine.compare(_ledger(mi) if mi else _ledger(), _ledger(mo), floor)
    assert len(findings) == 1
    return findings[0]


def test_good_to_damaged_is_tenant_damage():
    f = _one(_obs(1, "Bathroom", "Vanity mirror", "good", 0), _obs(1, "Bathroom", "Vanity mirror", "damaged", 3))
    assert f["classification"] == "tenant_damage"
    assert "good" in f["rationale"] and "new damage" in f["rationale"].lower()


def test_defect_unchanged_is_pre_existing():
    f = _one(_obs(1, "Living room", "West wall", "defect", 3), _obs(1, "Living room", "West wall", "defect", 3))
    assert f["classification"] == "pre_existing"


def test_defect_within_tolerance_is_pre_existing():
    f = _one(_obs(1, "Living room", "West wall", "defect", 2), _obs(1, "Living room", "West wall", "defect", 3))
    assert f["classification"] == "pre_existing"


def test_defect_much_worse_is_aggravated():
    f = _one(_obs(1, "Bathroom", "Ceiling above shower", "defect", 1), _obs(1, "Bathroom", "Ceiling above shower", "defect", 4))
    assert f["classification"] == "aggravated"


def test_minor_wear_to_damaged_is_aggravated():
    f = _one(_obs(1, "Living room", "Hardwood floor", "minor_wear", 1), _obs(1, "Living room", "Hardwood floor", "damaged", 3))
    assert f["classification"] == "aggravated"
    assert "baseline" in f["rationale"].lower()


def test_minor_wear_stays_normal_wear():
    f = _one(_obs(1, "Bedroom", "Closet door", "minor_wear", 1), _obs(1, "Bedroom", "Closet door", "minor_wear", 2))
    assert f["classification"] == "normal_wear"


def test_good_to_minor_wear_is_normal_wear():
    f = _one(_obs(1, "Kitchen", "Oven door", "good", 0), _obs(1, "Kitchen", "Oven door", "minor_wear", 1))
    assert f["classification"] == "normal_wear"


def test_good_to_defect_is_unclear():
    f = _one(_obs(1, "Kitchen", "Countertop", "good", 0), _obs(1, "Kitchen", "Countertop", "defect", 2))
    assert f["classification"] == "unclear"


def test_missing_at_moveout_from_good_is_tenant_damage():
    f = _one(_obs(1, "Kitchen", "Oven door", "good", 0), _obs(1, "Kitchen", "Oven door", "missing", 4))
    assert f["classification"] == "tenant_damage"


def test_no_baseline_is_baseline_missing():
    f = _one(None, _obs(1, "Bathroom", "Vanity mirror", "damaged", 3))
    assert f["classification"] == "baseline_missing"
    assert f["move_in"] is None


def test_low_confidence_moveout_is_unclear():
    f = _one(_obs(1, "Kitchen", "Countertop", "defect", 2), _obs(1, "Kitchen", "Countertop", "defect", 2, conf=0.3))
    assert f["classification"] == "unclear"


def test_movein_only_is_baseline_only():
    findings = diff_engine.compare(
        _ledger(_obs(1, "Bedroom", "Window sill", "defect", 1)),
        _ledger(_obs(2, "Kitchen", "Countertop", "good", 0)),
    )
    classes = {x["classification"] for x in findings}
    assert classes == {"baseline_only", "no_change"}


def test_fuzzy_item_match_within_same_area():
    mi = _obs(1, "Kitchen", "Laminate countertop", "defect", 2)
    mo = _obs(1, "Kitchen", "Countertop", "defect", 2)
    f = _one(mi, mo)
    assert f["classification"] == "pre_existing"


def test_classification_ids_and_summary():
    findings = diff_engine.compare(
        _ledger(_obs(1, "A", "x", "good", 0), _obs(2, "A", "y", "defect", 2)),
        _ledger(_obs(1, "A", "x", "damaged", 3), _obs(2, "A", "y", "defect", 2)),
    )
    assert [f["id"] for f in findings] == ["f-01", "f-02"]
    s = diff_engine.summarize(findings)
    assert s["total"] == 2
    assert s["tenant_damage"] == 1 and s["pre_existing"] == 1


def test_demo_fixture_classifications():
    from moveproof import mock_provider

    fx = mock_provider.fixture()
    led_in = {"observations": [dict(o, ts=o["target_ts"], frame_index=0, frame="a.jpg", kind="video") for o in fx["mock_observations"]["move_in"]]}
    led_out = {"observations": [dict(o, ts=o["target_ts"], frame_index=0, frame="b.jpg", kind="video") for o in fx["mock_observations"]["move_out"]]}
    findings = diff_engine.compare(led_in, led_out)
    by_item = {(f["area"], f["item"]): f["classification"] for f in findings}
    assert by_item[("Living room", "West wall")] == "pre_existing"
    assert by_item[("Living room", "Hardwood floor")] == "aggravated"
    assert by_item[("Bathroom", "Vanity mirror")] == "tenant_damage"
    assert by_item[("Bedroom", "Closet door")] == "normal_wear"
    assert by_item[("Kitchen", "Countertop")] == "pre_existing"
    assert len(findings) == 10

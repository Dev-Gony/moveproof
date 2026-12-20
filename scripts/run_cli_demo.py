#!/usr/bin/env python3
"""End-to-end CLI demo: seeds the sample case, runs the offline pipeline and
prints the summary, verdict table and letter preview.

Usage: python3 scripts/run_cli_demo.py [--out docs/demo-letter.md]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from moveproof import analyzer, config  # noqa: E402
from moveproof.app import _seed_demo  # noqa: E402
from moveproof.frames import fmt_ts  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "demo-letter.md"))
    args = ap.parse_args()

    case = _seed_demo(run_analysis=True)
    print(f"runtime mode     : {config.nebius_mode()} (configured={config.mode_configured()})")
    print(f"model configured : {config.NEBIUS_MODEL}")
    print(f"case             : {case['id']} — {case['address']}")
    print(f"frames sampled   : move-in {len(case['frames']['move_in'])}, move-out {len(case['frames']['move_out'])}")
    print()
    print("FINDINGS")
    print(f"{'id':4} {'classification':18} {'area':22} {'item':26} move-in   move-out")
    for f in case["findings"]:
        mi = f["move_in"]["ts_label"] if f["move_in"] else "—"
        mo = f["move_out"]["ts_label"] if f["move_out"] else "—"
        print(f"{f['id']:4} {f['classification']:18} {f['area']:22} {f['item']:26} {mi:9} {mo:9}")
    print()
    cr = case["claim_results"]
    print("CLAIM CHECK")
    for r in cr["results"]:
        rec = "—" if r["recommended_amount"] is None else f"${r['recommended_amount']:,.2f}"
        print(f"  {r['claim_id']} {r['verdict_label']:12} ${r['amount']:>9,.2f}  recommended {rec:>10}  | {r['label']}")
    t = cr["totals"]
    print(f"  totals: claimed ${t['claimed']:,.2f} · upheld ${t['supported']:,.2f} · disputed ${t['disputed']:,.2f} · to itemize ${t['review']:,.2f}")
    print()
    print("TRACE")
    for tr in case["trace"]:
        mob = ""
        if "provider" in tr:
            mob = f" [provider={tr['provider']}]"
        print(f"  {tr['at'][11:19]} {tr['step']:16} {tr['detail'][:90]}{mob}")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(case["letter"]["markdown"], encoding="utf-8")
    print()
    print(f"letter written   : {out} ({len(case['letter']['markdown']):,} chars)")
    print(f"manifest sha256  : {case['manifest']['files'][0]['sha256'][:16]}… (move-in) · {case['manifest']['files'][1]['sha256'][:16]}… (move-out)")


if __name__ == "__main__":
    main()

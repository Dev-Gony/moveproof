# MoveProof — 3-minute demo video script

Rules: the video must be **under 3:00**, show the project **working end to end**, explain with audio **how the project uses Nebius Token Factory**, and be public on YouTube. No copyrighted music or third-party trademarks.

Target runtime: **2:45**.

## Pre-recording checklist

- [ ] `export NEBIUS_API_KEY="…"` and run `python3 app.py` so the header pill reads **LIVE · nvidia/Nemotron-3.5-Super-VL** (if credits are not yet approved, record in offline mode and say plainly that the bundled sample uses the scripted demo fixture).
- [ ] Browser 1440×900, 100% zoom, no extensions; site is `http://127.0.0.1:5057`.
- [ ] Press **Sample case** once so the demo case is fresh.
- [ ] Prepare a real-looking deduction list to paste on the Claim check page (`description | amount | area`).
- [ ] Mic check; screen recorder at 30 fps.

## Storyboard

| Time | Screen | Narration (approx.) |
|---|---|---|
| 0:00–0:12 | Landing hero (title + two frames + PRE-EXISTING verdict) | "You recorded a walkthrough when you moved in — and another when you moved out. MoveProof actually uses them. It compares the two, checks the landlord's deductions against the evidence, and writes your dispute letter." |
| 0:12–0:30 | Landing sections: "How it works" then "Why it holds up" | "Move-in and move-out video go in. Frames are sampled at exact timestamps. **NVIDIA Nemotron 3.5 Super VL, served by Nebius Token Factory, is called directly at runtime** — one multimodal request per walkthrough — and returns a structured condition ledger: room, item, state, severity, evidence timestamp, confidence. The model only reports what it sees; every verdict and every dollar comes from fixed rules over that ledger." |
| 0:30–0:55 | `/cases/demo`: stepper, evidence panels with hash and frame strip | "Here is the sample case: a $3,200 deposit in Oakland, California. MoveProof sampled ten frames at 3, 9, 15 seconds and so on, and hashed every frame — that hash list is our evidence manifest. Press **Run analysis**." (Show the click; it redirects to the ledger.) |
| 0:55–1:40 | `/cases/demo/ledger`: scroll through 4 cards — Vanity mirror (`NEW DAMAGE`), Hardwood floor (`NEW DAMAGE BEYOND BASELINE`), West wall (`PRE-EXISTING`), Oven door (`ORDINARY WEAR & TEAR`) | "Each card pairs the move-in frame with the move-out frame at the same room and item. **Vanity mirror**: good at move-in, cracked at move-out — new damage. **Hardwood floor**: light scratches already documented at move-in; the move-out recording adds a 40 cm gouge — that is new damage on top of a documented baseline, so only the gouge is attributable. **West wall**: the damp patch with bubbling paint was already there at move-in at 00:09 and unchanged at move-out — pre-existing, not the tenant's. **Oven door**: a fine scratch, ordinary wear and tear. The rule application is printed under every card." |
| 1:40–2:15 | `/cases/demo/claims`: point at totals, then each verdict row | "Now the landlord's proposed deductions — five line items, $2,970. MoveProof matches each claim to a ledger row and applies the verdict table. Wall repaint, $650 — **disputed**: pre-existing. Mold remediation, $400 — **disputed**: pre-existing. Closet door, $220 — **disputed**: wear and tear. Mirror, $300 — **upheld**: new damage. Floor, $1,400 — **negotiate**: request an itemized invoice limited to the new gouge. Totals: $300 upheld, $1,270 disputed, $1,400 to be itemized." |
| 2:15–2:38 | `/cases/demo/letter` (scroll) → click **Download .md** | "The dispute letter is assembled deterministically — no model writes it. Every claim has its matching row, both timestamps, the quoted observation, our response and the amount we support. The appendix carries the SHA-256 of both recordings and every frame, the model name and the pipeline version. Download the Markdown and send it." |
| 2:38–2:48 | `/cases/demo/trace` (quick scroll) | "The trace shows every step: frame sampling, the Token Factory vision call with provider and token usage, the diff, and the optional live Tavily lookup for the jurisdiction's deposit-return rule." |
| 2:48–2:58 | Landing or ledger | "MoveProof is open source, runs locally, and refuses to invent results without a key. Your move-in video was already the evidence — now it can argue for you. Not legal advice." |

## YouTube listing

- **Title:** MoveProof — turn your move-in video into a deposit-deduction defense (Nebius Token Factory + NVIDIA Nemotron 3.5 Super VL)
- **Visibility:** Public
- **Description:**
  MoveProof compares move-in and move-out walkthrough recordings with NVIDIA Nemotron 3.5 Super VL on Nebius Token Factory, builds a timestamped condition ledger, classifies every item with deterministic rules (pre-existing / wear and tear / new damage), checks the landlord's deductions line by line, and generates a dispute letter with an SHA-256 evidence manifest. Optional live Tavily lookup for jurisdiction rules.
  Built for the Nebius AI Builder Hackathon. Code + run instructions: <REPO URL>. Decision support from your own recordings — not legal advice.
- **Tags:** Nebius, Token Factory, NVIDIA, Nemotron, multimodal, AI agent, renters, deposit, hackathon

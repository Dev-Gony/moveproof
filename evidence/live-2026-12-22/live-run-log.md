# Live verification log — 2026-12-22 (KST)

**Account:** `gwonyi190000@gmail.com` (Google sign-in, Nebius AI Cloud tenant `jade-silkworm-tenant-ugp`, Token Factory organization `MoveProof-wxc`, project `default-project`)
**Model:** `nvidia/Nemotron-3.5-Super-VL` on Nebius Token Factory (`https://api.tokenfactory.nebius.com/v1`)
**Zero-card rule:** obeyed. Both promo codes were applied through the promo-code billing path; no bank card was added (`Billing details → Payment details: No details yet`), $0 charged.

> Promo code values are stored only in the vault (`NEBIUS_PROMO_AI_CLOUD`, `NEBIUS_PROMO_TOKEN_FACTORY`) and the API key only in the vault (`NEBIUS_API_KEY`) / Vercel server-side env var. They are not written in this repo or in chat.

## 1. Credits applied

| Service | Transaction | Amount | Closing balance | Evidence |
|---|---|---:|---:|---|
| Nebius AI Cloud | `Adjustment: AI Cloud Promo Codes for Builder Program` (22 Dec, 06:29 UTC) | +$25.00 | **$25.00** | `01-nebius-aicloud-25-credit.png` |
| Nebius Token Factory | `Adjustment: Token Factory $25 Single Use - AI Builder Program` (22 Dec, 06:33 UTC) | +$25.00 | **$25.00** | `02-nebius-tokenfactory-25-credit.png` |

Token Factory API key created: name `MoveProof`, key id prefix `v1.CmQKH**9j7oEG` (expires 21 Dec 2031), service account `serviceaccount-e00qbpwdbdbx248c8c` → `03-nebius-tokenfactory-apikey.png`.

## 2. Live API behaviour found (and fixed in code)

1. **Image limit:** the public endpoint rejects prompts with more than 8 images —
   `HTTP 400: At most 8 image(s) may be provided in one prompt. (parameter=image)`.
   Fix: `NebiusClient.analyze_frames` now sends frames in batches of at most 8
   (`MAX_IMAGES_PER_PROMPT = 8`), keeps global frame numbering in labels, merges
   the ledgers and de-duplicates an item repeated across batches (keeps the most
   confident row).
2. **Reasoning tokens:** Nemotron 3.5 Super VL reasons by default and reasoning
   counts against `max_tokens`, so a 20-token smoke test returned
   `finish_reason: length` with empty `content`. Fix: the ledger call sends
   `chat_template_kwargs: {"enable_thinking": false}` (structured extraction).
   With that, `reasoning_tokens = 0`, `finish_reason = stop`.
3. **JSON schema:** `response_format: json_schema` was accepted directly
   (`structured_fallback: false`).

`pytest -q` → **58 passed** after these changes.

## 3. Live end-to-end run (bundled sample case, default settings)

Command: seeded the bundled demo case into a fresh data dir with
`MOVEPROOF_MODE=live` and ran `analyzer.analyze_case(case, force_provider="nebius")`
(10 sampled frames per walkthrough → 2 batched calls per walkthrough, 4 calls total).

- Elapsed: **9.0 s** for both walkthroughs
- move_in: 10 observations, `prompt_tokens 4572`, `completion_tokens 827`,
  `reasoning_tokens 0`, 4.5 s, request ids `chatcmpl-a03b950b388646c9`,
  `chatcmpl-b8e300cab6609303`
- move_out: 10 observations, `prompt_tokens 4576`, `completion_tokens 829`,
  `reasoning_tokens 0`, 4.3 s, request ids `chatcmpl-8ed6dd828fa3e220`,
  `chatcmpl-9e140c48c711a50d`
- Findings: 10 (`tenant_damage=1`, `aggravated=1`, `pre_existing=6`, `normal_wear=2`)
- Claim check totals: claimed **$2,970.00** · upheld **$300.00** · disputed
  **$1,270.00** · to itemize **$1,400.00**
  - c-01 Wall repaint — living room moisture stain → DISPUTED ($0)
  - c-02 Hardwood floor full replacement → NEGOTIATE (to itemize)
  - c-03 Bathroom mold remediation → DISPUTED ($0)
  - c-04 Bathroom vanity mirror replacement → UPHELD ($300)
  - c-05 Closet door repair — rollers off track → DISPUTED ($0)

Model observations (move-in → move-out pairs):
- Living Room / Hardwood floor: `minor_wear` (light scuffs) → `damaged` (new ~40 cm gouge)
- Living Room / West wall: `defect` (~30 cm damp patch, bubbling paint) → unchanged `defect`
- Kitchen / Countertop: `defect` (~12 cm chip, front edge) → unchanged `defect`
- Kitchen / Oven door: `minor_wear` (fine scratch) → unchanged `minor_wear`
- Bathroom / Ceiling above shower: `defect` (~20 cm mold patch) → unchanged `defect`
- Bathroom / Bathtub: `defect` (enamel chip) → unchanged `defect`
- Bedroom / Closet door: `minor_wear` (roller squeak) → `minor_wear` (sev 2, loose track screw)
- Hallway / Door frame trim: `defect` (dent on left trim) → unchanged `defect`
- Bathroom / Vanity mirror: `good` (intact) → `damaged` (crack from lower-right corner)
- Bedroom / Window sill: `defect` (hairline crack in grout) → unchanged `defect`

Artifacts: `live-demo-case.json` (full case state incl. ledgers, findings,
claims, letter, manifest, trace) and app screenshots `10`–`14`.

### Earlier run (8-frame cap, before batching existed)
Also succeeded: 8 observations per phase, 6.4 s, same verdict totals; token
usage 6,752 prompt + 1,290 completion. Superseded by the default-settings run above.

## 4. Spend

- Metered tokens across all live calls today (smoke test + 8-frame run + 10-frame
  batched run): ~15.9k prompt + ~3.0k completion → **≈ $0.008** at
  $0.30 / 1M input and $0.90 / 1M output.
- Posted usage (Token Factory Transactions, 15:44 KST): `Consumption -$0.01`,
  **closing balance $24.99** (`02b-nebius-tokenfactory-24.99-after-run.png`).
  AI Cloud balance **$25.00** (not used; no AI Cloud resources created).
- No card on file: if credits run out, resources stop.

## 5. Hosted demo (Vercel Hobby, $0)

- URL: **https://moveproof-demo.vercel.app** (Production deployment,
  project `moveproof-demo`, `prj_kxQaWcsH7am68RpqqPtgRhTJ5rRR`).
- Bundle built by `deploy/build_vercel.py`: Flask WSGI app as one Python
  function (`api/index.py`, rewrites `/(.*) → /api/index?__p=/$1`), carrying
  `moveproof/` and the precomputed live case (copied to `/tmp` at cold start).
  OpenCV is not bundled; `cv2` is imported lazily and is only needed to sample
  new uploads.
- Env vars set **server-side only** on the Vercel project:
  `NEBIUS_API_KEY` (type `sensitive`, never in code or client) and
  `MOVEPROOF_READONLY_DEMO=1`.
- Read-only guard: any `POST` returns a flash message and a 302 redirect
  (`POST /cases/live-demo/analyze` → 302 `/`), so visitors cannot spend credits.
- Verified: `/`, `/cases/live-demo`, `/ledger`, `/claims`, `/letter`, `/trace`,
  `/frames/live-demo/mi_00_ts003.jpg` all return 200; `/api/meta` reports
  `mode: live`, `model: nvidia/Nemotron-3.5-Super-VL`, `nebius_key_present: true`;
  the trace page shows `LIVE · nvidia/Nemotron-3.5-Super-VL` and
  `mode nebius-token-factory` (`20-vercel-deployed-trace-live.png`).
- Limitation: the hosted demo is a read-only snapshot of the live analysis.
  Real uploads/analysis need a normal host (OpenCV + >4.5 MB request bodies);
  run locally with `NEBIUS_API_KEY` set.

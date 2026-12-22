# MoveProof — walkthrough evidence for renters

**MoveProof** turns the two phone walkthroughs you already recorded — one at **move-in**, one at **move-out** — into a timestamped **condition ledger**, a line-by-line **verdict on the landlord's deposit deductions**, and a formal **dispute letter** you can send today.

Built for the **Nebius AI Builder Hackathon** (deadline 2027-03-12 05:00 KST) on **Nebius Token Factory** using **NVIDIA Nemotron 3.5 Super VL**, with an optional live **Tavily** rule lookup.

![MoveProof landing page](docs/screenshots/01-home-desktop.png)

---

## 1. The problem

A rental deposit is often the largest lump sum a renter ever hands over, and the fight at move-out is almost always a fight about **evidence**:

- Was the stain on the wall there when you moved in, or did you cause it?
- Is the scratched floor ordinary wear and tear, or new damage?
- Is a $1,400 "full replacement" claim even proportional to the 40 cm gouge in the video?

Renters usually *do* have a walkthrough video on their phone. What they do not have is the time and patience to scrub through two recordings, align every room, quote timestamps, compare them against the landlord's line items, and write a firm, itemized rebuttal. So they accept the deduction.

**MoveProof does that comparison and writing for them.**

| | |
|---|---|
| ![Condition ledger](docs/screenshots/04-ledger-desktop.png) | ![Claim check](docs/screenshots/05-claims-desktop.png) |
| Condition ledger & evidence diff | Claim check with fixed verdicts |
| ![Dispute letter](docs/screenshots/06-letter-desktop.png) | ![Trace & manifest](docs/screenshots/07-trace-desktop.png) |
| Dispute letter | Agent trace & SHA-256 manifest |

More screenshots (desktop + mobile): [`docs/screenshots/`](docs/screenshots/), and a generated sample letter: [`docs/demo-letter.md`](docs/demo-letter.md).

---

## 2. What it does

1. **Evidence** — Upload a move-in walkthrough and a move-out walkthrough (one video each, or an ordered photo set). MoveProof samples evenly spaced frames at exact timestamps (10 frames per walkthrough by default; every frame is hashed with SHA-256). Frames are sent to the model in batches of at most 8 images per prompt — the Token Factory public endpoint limit — and the ledgers are merged.
2. **Vision condition ledger** — Each walkthrough goes to **`nvidia/Nemotron-3.5-Super-VL`** on **Nebius Token Factory** in one direct runtime call. The model reads the frames and returns structured JSON observations: `area`, `item`, `state`, `severity`, `summary`, `evidence_timestamp_sec`, `confidence`.
3. **Deterministic evidence diff** — Fixed, published rules pair every item across the two ledgers and classify it:
   - `PRE-EXISTING` — already documented at move-in, unchanged within tolerance
   - `ORDINARY WEAR & TEAR` — normal aging, not damage
   - `NEW DAMAGE` — good at move-in, damaged at move-out
   - `NEW DAMAGE BEYOND BASELINE` — a documented condition that was materially worsened
   - `NEEDS REVIEW` / `NO MOVE-IN BASELINE` — low confidence or no baseline
4. **Claim check** — Enter the landlord's proposed deductions (one by one or pasted as `description | amount | area`). Each claim is matched to a ledger row and answered with a fixed verdict and a recommended amount:

   | Verdict | Meaning | Recommended amount |
   |---|---|---|
   | **UPHELD** | new damage during the tenancy | full claim |
   | **DISPUTED** | pre-existing condition or ordinary wear and tear | $0 |
   | **NEGOTIATE** | new damage on top of a documented baseline — request an itemized invoice limited to the new damage | to be substantiated |
   | **NEEDS REVIEW** | no baseline or low-confidence frame | to be substantiated |
   | **NO EVIDENCE** | no ledger row matches the charge | to be substantiated |

5. **Dispute letter** — Deterministically assembled from the findings and verdicts: summary table, itemized response per deduction with move-in/move-out timestamps and quoted observations, list of pre-existing conditions, jurisdiction reference, requests, and an **evidence manifest** appendix (file SHA-256s, frame timestamps, model, pipeline version). Download as Markdown.
6. **Trace & manifest** — Every step is logged (frame sampling, vision call with provider/model/usage, diff, rules lookup, claim check, letter) and every artifact is hashed.

### Sample case results (bundled demo)

Five proposed deductions totalling **$2,970** on a $3,200 deposit:

| Claim | Amount | Verdict | Why |
|---|---:|---|---|
| Wall repaint — living room moisture stain | $650.00 | **DISPUTED** | Same damp patch documented at move-in 00:09 and unchanged at move-out 00:09 |
| Hardwood floor full replacement — scratches and gouge | $1,400.00 | **NEGOTIATE** | Light scratches existed at move-in 00:03; only the new 40 cm gouge at move-out 00:03 is attributable |
| Bathroom mold remediation | $400.00 | **DISPUTED** | Mold patch already recorded at move-in 00:27, unchanged at move-out 00:27 |
| Bathroom vanity mirror replacement | $300.00 | **UPHELD** | Mirror was intact at move-in 00:51; new crack at move-out 00:51 |
| Closet door repair — rollers off track | $220.00 | **DISPUTED** | Rollers already squeaked at move-in 00:39; only minor further wear at move-out |

**Totals:** proposed $2,970.00 · upheld $300.00 · disputed $1,270.00 · to itemize $1,400.00.

---

## 3. How Nebius is used

| Requirement | How MoveProof satisfies it |
|---|---|
| Runtime call to **Nebius Token Factory** directly | `moveproof/nebius_client.py` calls `POST https://api.tokenfactory.nebius.com/v1/chat/completions` directly — OpenAI-compatible, no third-party router |
| Model | `nvidia/Nemotron-3.5-Super-VL` (configurable with `NEBIUS_MODEL`) — multimodal (text + images), 1M-token context, structured output, reasoning |
| Meaningful use of the model | One multimodal call per walkthrough: frames + labels → strict JSON **condition ledger** (JSON-schema `response_format`; falls back to prompt-only JSON if a gateway rejects `json_schema`). Reasoning is turned off for this extraction call via `chat_template_kwargs.enable_thinking=false`, because Nemotron 3.5 Super VL spends reasoning tokens out of `max_tokens` and can otherwise return empty `content` |
| NVIDIA bonus eligibility | Every analysis meaningfully uses **NVIDIA Nemotron 3.5 Super VL** as the perception layer |
| Optional partner tool | **Tavily** — when `TAVILY_API_KEY` is set, each analysis performs a live `POST https://api.tavily.com/search` for the jurisdiction's deposit-return rule and stores the top sources (Best Use of Tavily) |

### Live verification (2026-12-22)

Verified end to end against the real Token Factory endpoint with the Builder Program credits (no card on file):

- **Hosted demo:** <https://moveproof-demo.vercel.app> — read-only snapshot of the live analysis (Vercel Hobby; `NEBIUS_API_KEY` is a server-side `sensitive` env var and `MOVEPROOF_READONLY_DEMO=1` blocks POSTs). Build with `python3 deploy/build_vercel.py`.
- **Run:** bundled sample case, 10 frames per walkthrough (batched 8 + 2), `nvidia/Nemotron-3.5-Super-VL`, 9.0 s, 20 observations, same verdicts ($2,970 claimed · $300 upheld · $1,270 disputed · $1,400 to itemize), ≈ $0.004 in tokens.
- **Evidence & log:** [`evidence/live-2026-12-22/`](evidence/live-2026-12-22/) (`live-run-log.md`, credits/API key screenshots, app screenshots).

**Design principle: the model reports; the rules decide.** The language model never decides a verdict, a classification or a dollar amount. It only produces structured observations. Pairing, classification, claim matching, totals and the letter are deterministic code over that ledger — so every number is reproducible and auditable.

---

## 4. Quickstart

### A. Offline demo mode (no key needed)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# (optional) regenerate the synthetic demo videos
python3 scripts/make_sample_media.py

# seed + analyze the bundled sample case from the CLI
python3 scripts/run_cli_demo.py

# …or run the web app
python3 app.py            # http://127.0.0.1:5057  → press “Open the sample case”
```

In offline mode the app runs the full pipeline on the bundled sample case using **scripted demo observations** (`mock-scripted-demo`), clearly labelled in the UI and in the trace. Your own uploads are **not** analyzed in mock mode — the app tells you to add a key instead of faking results.

### B. Live mode (Nebius Token Factory)

```bash
export NEBIUS_API_KEY="<your Token Factory API key>"
# optional for the Tavily partner bonus:
export TAVILY_API_KEY="<your Tavily API key>"
python3 app.py
```

`MOVEPROOF_MODE=auto` (default) selects live inference whenever `NEBIUS_API_KEY` is present. Get a key in the Nebius Token Factory console (API keys section). Nebius **Builder Program** members receive $25 Token Factory credit + $25 AI Cloud credit.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `NEBIUS_API_KEY` | — | Token Factory API key (live mode when set) |
| `NEBIUS_BASE_URL` | `https://api.tokenfactory.nebius.com/v1` | OpenAI-compatible endpoint |
| `NEBIUS_MODEL` | `nvidia/Nemotron-3.5-Super-VL` | Model id |
| `MOVEPROOF_MODE` | `auto` | `auto` / `live` / `mock` |
| `TAVILY_API_KEY` | — | Enables the live Tavily rule lookup |
| `MOVEPROOF_MAX_FRAMES` | `10` | Max frames sampled per walkthrough (sent in batches of ≤ 8 images per prompt) |
| `MOVEPROOF_FRAME_WIDTH` | `768` | Max frame width sent to the model |
| `MOVEPROOF_CONFIDENCE_FLOOR` | `0.55` | Below this, a move-out observation becomes `NEEDS REVIEW` |
| `MOVEPROOF_DATA_DIR` | `./data` | Case store location |
| `MOVEPROOF_MAX_UPLOAD_MB` | `200` | Upload limit |
| `PORT` | `5057` | Local server port |

Copy `.env.example` for a template. Secrets are read from the environment only; nothing is committed.

---

## 5. Pages and API

| Route | What it shows |
|---|---|
| `GET /` | Landing: how it works, why it holds up, new-case form, recent cases |
| `POST /demo` | (Re)seeds the bundled sample case and runs the offline pipeline |
| `POST /cases` | Create a case (address, jurisdiction, dates, deposit) |
| `GET /cases/<id>` | Case overview: stepper, evidence panels, frame strips, upload forms |
| `POST /cases/<id>/upload` | Upload a video or photo set for `move_in` / `move_out` |
| `POST /cases/<id>/analyze` | Run the pipeline (live or mock) |
| `GET /cases/<id>/ledger` | Condition ledger & evidence diff |
| `GET/POST /cases/<id>/claims` | Add / bulk-add / remove deductions; verdicts & totals |
| `GET/POST /cases/<id>/letter` | Rendered dispute letter; rebuild |
| `GET /cases/<id>/letter.md` | Markdown download of the letter |
| `GET /cases/<id>/trace` | Runtime, evidence manifest, step trace, jurisdiction reference |
| `GET /frames/<id>/<file>` | Sampled frame JPEG |
| `GET /healthz`, `GET /api/meta`, `GET /api/cases/<id>` | JSON status / metadata / case data |

---

## 6. Project layout

```
app.py                     WSGI entry (gunicorn app:app / python3 app.py)
moveproof/
  app.py                   Flask routes
  analyzer.py              pipeline orchestration (frames → ledgers → diff → rules → claims → letter)
  frames.py                deterministic frame sampling (OpenCV) + SHA-256 hashing
  nebius_client.py         Token Factory OpenAI-compatible client (multimodal, JSON schema, fallback)
  prompts.py               system prompt + JSON schema for the condition ledger
  mock_provider.py         scripted demo observations for the bundled sample (offline mode only)
  diff_engine.py           deterministic classification rules
  claims.py                claim ↔ finding matching, verdicts, totals
  rules.py / tavily_tool.py  jurisdiction references + optional live Tavily search
  letter.py / mdmini.py    dispute letter builder + tiny Markdown renderer
  store.py / config.py     file-based case store, runtime config
  templates/ static/       Jinja pages + CSS/JS (no build step, no CDN)
sample_data/
  demo_case.json           demo case, claims and scripted observations
  videos/                  synthetic demo walkthrough videos (generated)
scripts/
  make_sample_media.py     renders the synthetic demo videos
  run_cli_demo.py          CLI end-to-end demo (prints verdicts, writes docs/demo-letter.md)
  screenshot.py            Playwright screenshots for docs
tests/                     pytest suite (58 tests)
docs/                      screenshots, demo letter
deploy/build_vercel.py     packages the read-only Vercel Hobby demo (live case snapshot + serverless Flask entry)
evidence/                  Devpost join & Nebius Builder Program confirmation screenshots
evidence/live-2026-12-22/  live Token Factory run log, credit/API-key/app screenshots
```

---

## 7. Tests

```bash
python3 -m pytest -q
# 58 passed
```

Coverage highlights:

- `tests/test_diff_engine.py` — every classification rule, tolerance, low-confidence gate, fuzzy matching, demo fixture
- `tests/test_claims.py` — demo verdicts/totals, unmatched claim, bulk parsing
- `tests/test_letter.py` — letter sections, totals, timestamps, manifest hash, Markdown renderer & escaping
- `tests/test_frames.py` — deterministic sampling timestamps/hashes, photo-set import
- `tests/test_nebius_client.py` — request payload (model, data-URL images, `json_schema`), structured-output fallback, error handling, **full live-mode pipeline with a stubbed HTTP session**
- `tests/test_tavily.py` — Tavily request/parse, lookup integration and fallback
- `tests/test_api.py` — Flask flows: demo end-to-end, case creation, uploads (photos), mock-mode refusal for own media, claims add/bulk/delete, letter regeneration, 404s

---

## 8. Demo honesty

- The bundled sample videos are **synthetic illustrations** generated by `scripts/make_sample_media.py` and labelled `SYNTHETIC DEMO` in every frame.
- In offline mode the observations come from `sample_data/demo_case.json` via the **`mock-scripted-demo`** provider — the app says so on screen and in the trace. No model is called.
- Live mode (`NEBIUS_API_KEY` set) sends sampled frames to Nebius Token Factory and uses the model's returned observations. Mock mode refuses to analyze user uploads rather than inventing results.

---

## 9. Limitations and what's next

- **Not legal advice.** The jurisdiction reference is a general summary; confirm current law or talk to a tenant-rights adviser.
- A walkthrough must actually show the item to serve as baseline evidence; `NO MOVE-IN BASELINE` rows are flagged, not guessed.
- Photos are treated as an ordered photo set (ordinal evidence labels instead of timestamps).
- Model spend: two chat completions per analysis (one per walkthrough, max 8 frames each) at published Nemotron 3.5 Super VL pricing ($0.30 / 1M input, $0.90 / 1M output). A measured live run of the bundled sample case cost about $0.003 (two calls, 6,752 prompt + 1,290 completion tokens).
- Roadmap: hosted demo (Render/Fly), audio-guided recording checklist, multi-language letter (KO/EN), PDF export, more jurisdictions, vault-style local encryption, optional Composio action to file the dispute by email.

## License

MIT — see [`LICENSE`](LICENSE).

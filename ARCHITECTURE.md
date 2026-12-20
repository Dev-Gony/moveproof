# MoveProof — Architecture

```
                 ┌──────────────────────────── Flask app (moveproof/app.py) ───────────────────────────┐
  browser ──────▶│  cases · upload · analyze · ledger · claims · letter · trace · /api/*               │
                 └───────────────┬──────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
                 ┌──────────────────────── analyzer.py (pipeline) ────────────────────────┐
                 │ 1. ensure_frames      frames.py (OpenCV): sample N frames + SHA-256    │
                 │ 2. run_phase x2       nebius_client.py  ──▶ Nebius Token Factory API   │
                 │                       (or mock_provider.py for the bundled sample)      │
                 │ 3. diff_engine.py     deterministic classification of every item        │
                 │ 4. rules.lookup       tavily_tool.py (if key) else bundled KB           │
                 │ 5. claims.py          claim ↔ finding match · verdicts · totals         │
                 │ 6. letter.py          deterministic dispute letter + mdmini renderer    │
                 │ 7. manifest + trace   SHA-256 of media & frames, model, pipeline ver.   │
                 └────────────────────────────────────────────────────────────────────────┘
                                 │
                                 ▼
                 file store: data/cases/<id>.json  +  data/cases/<id>/{uploads,frames}/
```

## 1. Components

| Module | Responsibility |
|---|---|
| `config.py` | Env-driven config; effective mode (`live` iff `NEBIUS_API_KEY` and mode ≠ `mock`) |
| `store.py` | Case JSON CRUD on disk (atomic replace), upload/frame dirs, trace helper |
| `frames.py` | Deterministic frame sampling (`sample_video`, `import_photos`) and hashing |
| `prompts.py` | System prompt, user content builder, condition-ledger JSON schema |
| `nebius_client.py` | OpenAI-compatible chat-completions client; base64 image parts; JSON extraction/validation; `json_schema` → prompt-only fallback |
| `mock_provider.py` | Scripted demo observations bound to the sampled frames (bundled sample only) |
| `analyzer.py` | Orchestrates the pipeline, builds the manifest, records the trace |
| `diff_engine.py` | Pairing + classification rules + summary counts |
| `claims.py` | Claim storage, token matching, verdict table, totals, response text |
| `rules.py`, `tavily_tool.py` | Bundled jurisdiction references; live Tavily Search when configured |
| `letter.py` | Markdown dispute letter from findings + claim results + manifest |
| `mdmini.py` | Minimal Markdown→HTML renderer for the letter page |
| `app.py` | Flask routes, upload validation, template filters, JSON API, error pages |

## 2. Pipeline (run on `POST /cases/<id>/analyze`)

1. **Media check** — both `move_in` and `move_out` media must exist. In `mock` mode a non-demo case is refused *before* any work (no fabricated results).
2. **Frame sampling** (`frames.sample_video`) — `n = min(MAX_FRAMES, round(duration / 2))`; timestamps are the midpoints of `n` equal slices: `ts_i = duration·(i+0.5)/n`. Each frame is resized to ≤ 768 px wide, saved as JPEG(85), and hashed. For the 60 s demo videos this yields 10 frames at 00:03, 00:09, …, 00:57 — one per shot. Photo sets are imported in filename order with ordinal labels.
3. **Condition ledger per phase** (`analyzer.run_phase`):
   - **live**: build messages → one `POST {NEBIUS_BASE_URL}/chat/completions` → parse + validate JSON → bind each observation to the sampled frame closest to `evidence_timestamp_sec`.
   - **mock**: scripted observations from `sample_data/demo_case.json` bound to the closest sampled frame.
   - Observations are sorted by timestamp and get stable ids `mi-01…` / `mo-01…`.
4. **Evidence diff** — `diff_engine.compare(ledger_in, ledger_out, confidence_floor)` output rows `f-01…`.
5. **Rules lookup** — `rules.lookup(jurisdiction)` returns the bundled KB entry and, when `TAVILY_API_KEY` is set, performs one live Tavily Search and stores the top 3 results.
6. **Claim check** — if claims exist, `claims.evaluate_claims` matches and scores them.
7. **Letter** — if claim results exist, `letter.build_letter` regenerates the Markdown.
8. **Manifest + trace** — manifest of files/frames/model/pipeline versions; trace entries for every step.

## 3. Nebius Token Factory contract

**Request** (`moveproof/nebius_client.py`):

```http
POST https://api.tokenfactory.nebius.com/v1/chat/completions
Authorization: Bearer $NEBIUS_API_KEY
Content-Type: application/json

{
  "model": "nvidia/Nemotron-3.5-Super-VL",
  "temperature": 0.1,
  "max_tokens": 3000,
  "response_format": {
    "type": "json_schema",
    "json_schema": { "name": "condition_ledger", "strict": true, "schema": { … } }
  },
  "messages": [
    { "role": "system", "content": "<condition inspector instructions>" },
    { "role": "user", "content": [
        { "type": "text", "text": "Walkthrough phase: MOVE-IN (baseline). …" },
        { "type": "text", "text": "Frame 0 - t=00:03.0 (3.0s)" },
        { "type": "image_url", "image_url": { "url": "data:image/jpeg;base64,…" } },
        …
    ]}
  ]
}
```

**Response handling**
- `choices[0].message.content` (string or list of parts) → strip code fences → `extract_json_object` → `validate_ledger`.
- `reasoning_content` is captured when present and ignored for parsing.
- If the gateway answers HTTP 400 mentioning `response_format`/`json_schema`, the request is retried once **without** `response_format` (prompt-only JSON) and flagged `structured_fallback: true`.
- HTTP ≥ 400 or unreadable JSON → `NebiusError` / `NebiusParseError`; the route flashes the message and records a `vision_error` trace; the case keeps its previous state.

**Ledger schema** (`prompts.LEDGER_SCHEMA`)

```json
{
  "phase": "move_in",
  "frames_reviewed": 10,
  "observations": [
    {
      "area": "Living room",
      "item": "West wall",
      "state": "good | minor_wear | defect | damaged | missing",
      "severity": 3,
      "summary": "Dark damp patch (about 30 cm) with bubbling paint at the lower west wall.",
      "evidence_timestamp_sec": 9,
      "confidence": 0.92
    }
  ]
}
```

Validation normalises near-miss states (`wear` → `minor_wear`, `cracked` → `damaged`…), clamps severity to 0–5 and confidence to 0–1, and rejects ledgers with no usable observations.

## 4. Deterministic classification rules

State rank: `good 0 < minor_wear 1 < defect 2 < damaged 3 < missing 4`. Severity 0–5. Tolerance = 1.

| Move-in | Move-out | Result |
|---|---|---|
| — | any, not `good` | `baseline_missing` |
| — | `good` | `no_change` |
| any | `good` | `no_change` |
| any | any (confidence < floor 0.55) | `unclear` |
| `defect` / `damaged` / `missing` | same state, severity ≤ in + 1 (or ≤ in + tolerance without higher rank) | `pre_existing` |
| `defect` / `damaged` / `missing` | severity ≥ in + 2 or worse state beyond tolerance | `aggravated` |
| `minor_wear` | `good` / `minor_wear` | `normal_wear` |
| `minor_wear` | `damaged` | `aggravated` (baseline exists; new damage added) |
| `minor_wear` | `missing` | `tenant_damage` |
| `minor_wear` | `defect` | `unclear` |
| `good` | `minor_wear` | `normal_wear` |
| `good` | `damaged` / `missing` | `tenant_damage` |
| `good` | `defect` | `unclear` |
| (move-in only) | — | `baseline_only` |

**Pairing**: exact normalised `area|item` key first; otherwise, within the same area, token Jaccard ≥ 0.5 on the item name. Every finding carries both evidence blocks (state, severity, timestamp, frame file, summary, confidence) and the rule rationale string.

## 5. Claim matching and verdicts

- Tokens = lowercased alphanumerics minus generic claim words (`repair`, `replacement`, `fee`, `paint`, `cleaning`, …).
- Each finding's haystack = area + item + move-in summary + move-out summary. Score = distinct claim-token hits (+0.5 if the `area_hint` tokens all appear); ties prefer the higher-severity classification.
- Verdict map: `tenant_damage → UPHELD`, `pre_existing | normal_wear → DISPUTED`, `aggravated → NEGOTIATE`, `baseline_missing | unclear → NEEDS REVIEW`, no match → `NO EVIDENCE`.
- Recommended amount: UPHELD = claim amount, DISPUTED = 0, others = null (itemized invoice required).
- Totals: `claimed = supported + disputed + review`.

## 6. Case data model (`data/cases/<id>.json`)

```
id, created_at, updated_at, address, jurisdiction, tenant_name, landlord_name,
move_in_date, move_out_date, deposit_amount, currency, is_demo
media   : { move_in: {kind, filename, sha256, bytes, duration_sec, captured_date, …}, move_out: … }
frames  : { move_in: [{index, ts, kind, file, sha256, width, height}], move_out: […] }
ledgers : { move_in: {observations[], provider, model, usage, duration_ms, analyzed_at}, move_out: … }
findings: [ {id, area, item, classification, rationale, move_in{…}, move_out{…}, confidence} ]
claims  : [ {id, label, amount, area_hint} ]
claim_results: { results[], totals{}, counts{}, currency }
rules   : { jurisdiction, name, summary, deadline_text, source_url, provider, live_results[], note }
letter  : { markdown, generated_at }
manifest: { generated_at, mode, model, pipeline_version, prompt_version, files[{phase, filename, bytes, sha256, captured_date, frames[]}] }
trace   : [ {at, step, detail, provider?, model?, usage?, duration_ms?, frames?} ]
analysis_mode, analyzed_at
```

## 7. Evidence manifest & letter

- Media SHA-256 is computed on upload/registration; each sampled frame is hashed separately and listed with its timestamp label.
- The letter is pure string assembly from findings/claim results (no model). Sections: header, summary table, per-claim responses (matched row, move-in line, move-out line, response, supported amount), pre-existing conditions, jurisdiction reference, requests, appendix with SHA-256 manifest and pipeline/model metadata.

## 8. Privacy & security choices

- Local-first: cases are plain files under `MOVEPROOF_DATA_DIR`; no accounts, no telemetry, no CDN assets.
- When live, only downscaled sampled frames (≤ 768 px JPEG) are sent to the configured `NEBIUS_BASE_URL` (Token Factory); no audio, no full video.
- Uploads: extension allow-list (video: mp4/mov/m4v/webm/avi/mkv; images: jpg/jpeg/png/webp), `secure_filename`, prefixed storage name, 200 MB request cap, mixed video+photo rejected, and one video (or one photo set) per phase.
- Frame serving is path-validated (`^[a-z]{2}_\d{2}_[a-z0-9_]+\.jpg$`) inside the case's frames directory.
- Secrets come only from environment variables; `.env` and `data/` are git-ignored.
- Mock integrity: scripted observations are only served for the bundled sample; user media in mock mode returns an explicit error rather than fake output.

## 9. Failure modes & limits

| Situation | Behaviour |
|---|---|
| Missing API key in mock mode, user uploads | Clear error flash; no analysis; case state untouched |
| Nebius 401/429/5xx/timeout | `vision_error` trace + flash; findings from the previous run are kept |
| Model returns non-JSON or empty ledger | `NebiusParseError` → surfaced as an analysis failure |
| `json_schema` rejected by gateway | One retry without `response_format`, flagged in trace |
| Blurry/ambiguous frame | Confidence < 0.55 → `NEEDS REVIEW` instead of a verdict |
| Tavily failure | Bundled KB entry still returned; note explains the fallback |
| Very long video | Frames stay capped at `MOVEPROOF_MAX_FRAMES` (10 by default); each call carries the labelled frame batch |
| Non-video upload | 413/415-style flash messages; nothing saved on rejection |

## 10. Extension points

- Swap `NEBIUS_MODEL` (e.g. a text-only drafting model) — the client is generic OpenAI-compatible.
- Add jurisdictions in `rules.KB`.
- Add export formats in `letter.py` (PDF/HTML already render via `mdmini`).
- Add Composio / email delivery step after the letter page.
- Batch mode CLI for multiple units.

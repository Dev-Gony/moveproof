"""Flask web app for MoveProof."""
from __future__ import annotations

import os
import re
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from werkzeug.utils import secure_filename

from . import analyzer, claims as claims_mod, config, diff_engine, frames as frames_mod
from . import letter as letter_mod, mdmini, rules as rules_mod, store

ALLOWED_VIDEO = config.ALLOWED_VIDEO_EXT
ALLOWED_IMAGE = config.ALLOWED_IMAGE_EXT
_FRAME_NAME_RE = re.compile(r"^[a-z]{2}_\d{2}_[a-z0-9_]+\.jpg$")


def _runtime_flash_provider():
    return config.nebius_mode()


def _load_or_404(case_id: str) -> dict:
    case = store.load_case(case_id)
    if not case:
        abort(404)
    return case


def _reset_analysis(case: dict) -> None:
    case["ledgers"] = {"move_in": None, "move_out": None}
    case["findings"] = []
    case["claim_results"] = None
    case["letter"] = None
    case["manifest"] = None
    case["rules"] = None
    case.pop("analysis_mode", None)
    case.pop("analyzed_at", None)


def _seed_demo(run_analysis: bool = True) -> dict:
    fx = analyzer.mock_provider.fixture()
    demo_id = "demo"
    existing = store.load_case(demo_id)
    case = store.new_case(
        address=fx["address"],
        jurisdiction=fx["jurisdiction"],
        move_in_date=fx["dates"]["move_in"],
        move_out_date=fx["dates"]["move_out"],
        deposit_amount=fx.get("deposit_amount"),
        currency=fx.get("currency", "USD"),
        is_demo=True,
        case_id=demo_id,
    )
    case["tenant_name"] = fx.get("tenant_name", "")
    case["landlord_name"] = fx.get("landlord_name", "")
    analyzer.register_demo_media(case)
    for c in fx.get("claims", []):
        claims_mod.add_claim(case, c["label"], c["amount"], c.get("area_hint", ""))
    store.add_trace(case, "demo_seeded", "Bundled sample case loaded with synthetic demo footage")
    if existing and existing.get("is_demo"):
        # Fresh demo state each time the sample is opened.
        pass
    store.save_case(case)
    if run_analysis:
        try:
            analyzer.analyze_case(case, force_provider="mock")
        except analyzer.AnalyzeError as exc:  # pragma: no cover - defensive
            flash(str(exc), "error")
    return case


def create_app(data_dir: str | Path | None = None, secret_key: str | None = None) -> Flask:
    if data_dir is not None:
        config.DATA_DIR = Path(data_dir)
    app = Flask(__name__)
    app.secret_key = secret_key or os.environ.get("MOVEPROOF_SECRET_KEY") or os.urandom(24)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024

    # ---- template helpers -------------------------------------------------
    @app.template_filter("money")
    def _money_filter(v, currency="USD"):
        return letter_mod.money(v, currency)

    @app.template_filter("tslabel")
    def _tslabel(sec):
        return frames_mod.fmt_ts(sec or 0)

    @app.context_processor
    def _inject():
        return {
            "runtime": config.describe_runtime(),
            "class_labels": diff_engine.CLASS_LABELS,
            "verdict_labels": claims_mod.VERDICT_LABELS,
            "app_version": config.VERSION,
        }

    @app.before_request
    def _readonly_demo_guard():
        """Hosted demo deployments set MOVEPROOF_READONLY_DEMO=1 to stay read-only."""
        if os.environ.get("MOVEPROOF_READONLY_DEMO") == "1" and request.method == "POST":
            flash(
                "This hosted demo is a read-only snapshot of a live Nebius analysis; "
                "run MoveProof locally to upload recordings or change the case.",
                "error",
            )
            return redirect(request.referrer or url_for("index"))

    # ---- pages ------------------------------------------------------------
    @app.get("/")
    def index():
        return render_template("index.html", cases=store.list_cases()[:5], runtime=config.describe_runtime())

    @app.post("/demo")
    def demo():
        case = _seed_demo(run_analysis=True)
        flash("Sample case loaded and analyzed in offline demo mode.", "success")
        return redirect(url_for("case_overview", case_id=case["id"]))

    @app.post("/cases")
    def create_case():
        address = (request.form.get("address") or "").strip()
        if not address:
            flash("Enter the rental address to start a case.", "error")
            return redirect(url_for("index") + "#new-case")
        deposit_raw = (request.form.get("deposit_amount") or "").replace(",", "").strip()
        try:
            deposit = float(deposit_raw) if deposit_raw else None
        except ValueError:
            deposit = None
        case = store.new_case(
            address=address,
            jurisdiction=(request.form.get("jurisdiction") or "US-CA").strip(),
            move_in_date=(request.form.get("move_in_date") or "").strip(),
            move_out_date=(request.form.get("move_out_date") or "").strip(),
            deposit_amount=deposit,
            currency=(request.form.get("currency") or "USD").strip() or "USD",
        )
        store.add_trace(case, "case_created", f"Case created for {address}")
        store.save_case(case)
        return redirect(url_for("case_overview", case_id=case["id"]))

    @app.get("/cases/<case_id>")
    def case_overview(case_id: str):
        case = _load_or_404(case_id)
        return render_template("case.html", case=case, summary=_summary(case))

    @app.post("/cases/<case_id>/upload")
    def upload(case_id: str):
        case = _load_or_404(case_id)
        phase = request.form.get("phase")
        if phase not in ("move_in", "move_out"):
            flash("Unknown walkthrough phase.", "error")
            return redirect(url_for("case_overview", case_id=case_id))
        files = [f for f in request.files.getlist("files") if f and f.filename]
        if not files:
            flash("Choose a video or photos to upload.", "error")
            return redirect(url_for("case_overview", case_id=case_id))
        exts = [Path(f.filename).suffix.lower() for f in files]
        kinds = {"video" if e in ALLOWED_VIDEO else "image" if e in ALLOWED_IMAGE else "other" for e in exts}
        if "other" in kinds:
            flash(f"Unsupported file type: {', '.join(exts)}. Use mp4/mov/m4v/webm or jpg/png/webp.", "error")
            return redirect(url_for("case_overview", case_id=case_id))
        if len(kinds) > 1:
            flash("Upload either one video or a set of photos for each phase, not both.", "error")
            return redirect(url_for("case_overview", case_id=case_id))

        up_dir = store.uploads_dir(case_id)
        captured = (request.form.get("captured_date") or "").strip()
        if kinds == {"video"}:
            f = files[0]
            safe = secure_filename(f.filename) or "walkthrough.mp4"
            stored_name = f"{phase}_{safe}"
            dest = up_dir / stored_name
            f.save(dest)
            case["media"][phase] = {
                "kind": "video",
                "filename": safe,
                "stored_relpath": f"cases/{case_id}/uploads/{stored_name}",
                "sha256": frames_mod.sha256_file(dest),
                "bytes": dest.stat().st_size,
                "captured_date": captured,
            }
        else:
            stored_relpaths = []
            total = 0
            first_name = secure_filename(files[0].filename) or "photo.jpg"
            for idx, f in enumerate(sorted(files, key=lambda x: x.filename), start=1):
                safe = secure_filename(f.filename) or f"photo_{idx}.jpg"
                stored_name = f"{phase}_{idx:02d}_{safe}"
                dest = up_dir / stored_name
                f.save(dest)
                stored_relpaths.append(f"cases/{case_id}/uploads/{stored_name}")
                total += dest.stat().st_size
            case["media"][phase] = {
                "kind": "photo_set",
                "filename": first_name + (f" (+{len(stored_relpaths) - 1} more)" if len(stored_relpaths) > 1 else ""),
                "stored_relpaths": stored_relpaths,
                "sha256": frames_mod.sha256_file(config.DATA_DIR / stored_relpaths[0]),
                "bytes": total,
                "captured_date": captured,
            }
        case["frames"][phase] = []
        _reset_analysis(case)
        store.add_trace(
            case,
            "media_uploaded",
            f"{phase}: {case['media'][phase]['filename']} ({case['media'][phase]['bytes']:,} bytes)",
            phase=phase,
        )
        store.save_case(case)
        label = {"move_in": "Move-in", "move_out": "Move-out"}[phase]
        flash(f"{label} walkthrough saved.", "success")
        return redirect(url_for("case_overview", case_id=case_id))

    @app.post("/cases/<case_id>/analyze")
    def analyze(case_id: str):
        case = _load_or_404(case_id)
        try:
            analyzer.analyze_case(case)
        except analyzer.AnalyzeError as exc:
            flash(str(exc), "error")
            return redirect(url_for("case_overview", case_id=case_id))
        flash("Analysis complete: condition ledgers compared and claim check refreshed.", "success")
        return redirect(url_for("ledger", case_id=case_id))

    @app.get("/cases/<case_id>/ledger")
    def ledger(case_id: str):
        case = _load_or_404(case_id)
        return render_template("ledger.html", case=case, summary=_summary(case))

    @app.get("/cases/<case_id>/claims")
    def claims_page(case_id: str):
        case = _load_or_404(case_id)
        return render_template("claims.html", case=case, summary=_summary(case))

    @app.post("/cases/<case_id>/claims")
    def claims_submit(case_id: str):
        case = _load_or_404(case_id)
        if not case.get("findings"):
            flash("Run the analysis first so claims can be checked against the evidence.", "error")
            return redirect(url_for("case_overview", case_id=case_id))
        action = request.form.get("action", "add")
        if action == "add":
            label = (request.form.get("label") or "").strip()
            amount_raw = (request.form.get("amount") or "").replace(",", "").replace("$", "").strip()
            if not label:
                flash("Enter a description for the deduction.", "error")
                return redirect(url_for("claims_page", case_id=case_id))
            try:
                amount = float(amount_raw or 0)
            except ValueError:
                flash("Amount must be a number.", "error")
                return redirect(url_for("claims_page", case_id=case_id))
            c = claims_mod.add_claim(case, label, amount, request.form.get("area_hint") or "")
            store.add_trace(case, "claim_added", f"{c['id']}: {c['label']} — {c['amount']}")
        elif action == "bulk":
            parsed = claims_mod.parse_claim_lines(request.form.get("bulk") or "")
            if not parsed:
                flash("No claim lines found. Use one line per claim: description | amount | area.", "error")
                return redirect(url_for("claims_page", case_id=case_id))
            for label, amount, area in parsed:
                claims_mod.add_claim(case, label, amount, area)
            store.add_trace(case, "claim_added", f"{len(parsed)} claims added in bulk")
        elif action == "delete":
            cid = request.form.get("claim_id")
            before = len(case.get("claims", []))
            case["claims"] = [c for c in case.get("claims", []) if c["id"] != cid]
            for i, c in enumerate(case["claims"], start=1):
                c["id"] = f"c-{i:02d}"
            if len(case["claims"]) != before:
                store.add_trace(case, "claim_removed", f"{cid} removed")
                _reset_analysis_claims(case)
        try:
            analyzer.evaluate_and_letter(case)
            store.save_case(case)
        except analyzer.AnalyzeError as exc:
            flash(str(exc), "error")
        if request.form.get("next") == "letter":
            return redirect(url_for("letter_page", case_id=case_id))
        return redirect(url_for("claims_page", case_id=case_id))

    @app.get("/cases/<case_id>/letter")
    def letter_page(case_id: str):
        case = _load_or_404(case_id)
        md = (case.get("letter") or {}).get("markdown") if case.get("letter") else None
        html = mdmini.md_to_html(md) if md else None
        return render_template("letter.html", case=case, letter_html=html, letter_md=md)

    @app.post("/cases/<case_id>/letter")
    def letter_regenerate(case_id: str):
        case = _load_or_404(case_id)
        try:
            analyzer.evaluate_and_letter(case)
            store.save_case(case)
            flash("Dispute letter rebuilt from the current evidence.", "success")
        except analyzer.AnalyzeError as exc:
            flash(str(exc), "error")
        return redirect(url_for("letter_page", case_id=case_id))

    @app.get("/cases/<case_id>/letter.md")
    def letter_md(case_id: str):
        case = _load_or_404(case_id)
        letter = case.get("letter")
        if not letter:
            abort(404)
        from flask import Response

        return Response(
            letter["markdown"],
            mimetype="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="moveproof-letter-{case_id}.md"'},
        )

    @app.get("/cases/<case_id>/trace")
    def trace_page(case_id: str):
        case = _load_or_404(case_id)
        return render_template("trace.html", case=case, runtime=config.describe_runtime())

    @app.get("/frames/<case_id>/<filename>")
    def frame_file(case_id: str, filename: str):
        if not store.valid_case_id(case_id) or not _FRAME_NAME_RE.match(filename):
            abort(404)
        directory = store.frames_dir(case_id)
        if not (directory / filename).exists():
            abort(404)
        return send_from_directory(directory, filename, max_age=3600)

    # ---- JSON API ---------------------------------------------------------
    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, **config.describe_runtime()})

    @app.get("/api/meta")
    def api_meta():
        return jsonify({"runtime": config.describe_runtime(), "cases": store.list_cases()})

    @app.get("/api/cases/<case_id>")
    def api_case(case_id: str):
        case = _load_or_404(case_id)
        return jsonify(
            {
                "id": case["id"],
                "address": case.get("address"),
                "jurisdiction": case.get("jurisdiction"),
                "status": store.case_status(case),
                "findings": case.get("findings", []),
                "claim_results": case.get("claim_results"),
                "rules": case.get("rules"),
                "manifest": case.get("manifest"),
            }
        )

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, message="That case or page was not found."), 404

    @app.errorhandler(413)
    def too_large(_e):
        return (
            render_template(
                "error.html",
                code=413,
                message=f"Upload too large. The limit is {config.MAX_UPLOAD_MB} MB per request.",
            ),
            413,
        )

    return app


def _summary(case: dict) -> dict | None:
    if not case.get("findings"):
        return None
    return diff_engine.summarize(case["findings"])


def _reset_analysis_claims(case: dict) -> None:
    case["claim_results"] = None
    case["letter"] = None


app = create_app()

if __name__ == "__main__":  # pragma: no cover
    port = int(os.environ.get("PORT", "5057"))
    app.run(host="127.0.0.1", port=port, debug=False)

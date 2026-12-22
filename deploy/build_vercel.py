#!/usr/bin/env python3
"""Assemble a Vercel (Hobby) serverless bundle for the MoveProof demo.

The bundle is a read-only snapshot: it ships the MoveProof package plus the
precomputed LIVE case (live-demo, analyzed with nvidia/Nemotron-3.5-Super-VL
on Nebius Token Factory) and its sampled frames. On cold start the data is
copied to /tmp (the only writable path on Vercel) and the Flask app is served
as a single Python function. OpenCV is not bundled; cv2 is imported lazily and
is only needed to sample new uploads, not to view the precomputed case.

Usage: python3 deploy/build_vercel.py [live-data-dir]
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "vercel"
DEFAULT_DATA = Path("/workspace/tmp_nebius/live_data")

VERCEL_JSON = """{
  "functions": {
    "api/index.py": {
      "includeFiles": "lib/**",
      "maxDuration": 30
    }
  },
  "rewrites": [
    { "source": "/(.*)", "destination": "/api/index?__p=/$1" }
  ]
}
"""

REQS = """flask==3.1.3
requests==2.34.2
"""

INDEX_PY = '''"""Vercel serverless entry point for the MoveProof demo (Flask WSGI app).

Vercel routes every request to this function via the rewrite
`/(.*) -> /api/index?__p=/$1`, so the original path arrives in the `__p`
query parameter. The WSGI wrapper below restores it as PATH_INFO.

The bundled case data lives next to the code in `lib/data` and is copied to
`/tmp/moveproof-data` at cold start, because only /tmp is writable on Vercel.
`NEBIUS_API_KEY` is read from the Vercel project's server-side environment
variables (never from the client).
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
LIB = HERE.parent.parent / "lib"
if LIB.is_dir() and str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

DATA_DIR = Path(os.environ.setdefault("MOVEPROOF_DATA_DIR", "/tmp/moveproof-data"))
os.environ.setdefault("MOVEPROOF_MODE", "auto")

_src = LIB / "data"
if _src.is_dir() and not (DATA_DIR / "cases" / "live-demo.json").exists():
    shutil.copytree(_src, DATA_DIR, dirs_exist_ok=True)

from urllib.parse import parse_qs, urlencode  # noqa: E402

from moveproof.app import create_app  # noqa: E402

flask_app = create_app()


class _RestorePath:
    def __init__(self, wsgi):
        self.wsgi = wsgi

    def __call__(self, environ, start_response):
        qs = environ.get("QUERY_STRING", "")
        params = parse_qs(qs, keep_blank_values=True)
        if "__p" in params:
            original = params.pop("__p")[0]
            environ["PATH_INFO"] = original or "/"
            environ["QUERY_STRING"] = urlencode({k: v[0] for k, v in params.items()})
        return self.wsgi(environ, start_response)


flask_app.wsgi_app = _RestorePath(flask_app.wsgi_app)
app = flask_app
'''


def main() -> None:
    data_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DATA
    if not (data_dir / "cases" / "live-demo.json").exists():
        raise SystemExit(f"live case not found under {data_dir}/cases/live-demo.json")

    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "api").mkdir(parents=True)
    (OUT / "lib").mkdir()

    (OUT / "vercel.json").write_text(VERCEL_JSON, encoding="utf-8")
    (OUT / "requirements.txt").write_text(REQS, encoding="utf-8")
    (OUT / "api" / "index.py").write_text(INDEX_PY, encoding="utf-8")

    shutil.copytree(
        ROOT / "moveproof",
        OUT / "lib" / "moveproof",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
    )
    shutil.copytree(data_dir, OUT / "lib" / "data")

    files = [p for p in OUT.rglob("*") if p.is_file()]
    print("vercel bundle:", OUT)
    print("files:", len(files), "bytes:", sum(p.stat().st_size for p in files))


if __name__ == "__main__":
    main()

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from moveproof import config  # noqa: E402
from moveproof.app import _seed_demo, create_app  # noqa: E402


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    """Point the app at a temp data dir and force offline mock mode."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "NEBIUS_API_KEY", "")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "")
    monkeypatch.setattr(config, "_mode_raw", "mock")
    return tmp_path


@pytest.fixture
def app(isolated):
    return create_app(isolated, secret_key="test-key")


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def demo(isolated):
    return _seed_demo(run_analysis=True)

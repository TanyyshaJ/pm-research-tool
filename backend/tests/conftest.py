import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["INLINE_WORKER"] = "0"
os.environ["LLM_BACKEND"] = "fake"
os.environ["SAMPLE_REPORTS"] = "0"
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-bytes-long"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine, init_db  # noqa: E402
from app.engine.demo import DemoEngine  # noqa: E402
from app.engine.service import set_engine_factory  # noqa: E402
from app.main import app  # noqa: E402


class Recorder:
    """Hands out demo engines and keeps every call they make, across runs."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __call__(self) -> DemoEngine:
        eng = DemoEngine()
        eng.calls = self.calls
        return eng


@pytest.fixture(autouse=True)
def fresh_db():
    init_db()
    rec = Recorder()
    set_engine_factory(rec)
    yield rec
    Base.metadata.drop_all(engine)
    set_engine_factory(None)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def signup(client, email="pm@example.com", password="correct horse"):
    r = client.post("/api/auth/signup", json={"email": email, "password": password, "name": "PM"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}

import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="estateflow-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db".replace("\\", "/")
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["AI_PROVIDER"] = "mock"
os.environ["REDIS_URL"] = ""
for k in ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN",
          "N8N_WEBHOOK_BASE_URL", "N8N_BASE_URL", "N8N_SHARED_SECRET", "SMTP_HOST", "GEMINI_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(k, None)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.ratelimit import limiter  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services import automation  # noqa: E402

automation.RUN_SYNC = True
BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSWORD = "EstateFlow2026!"


@pytest.fixture(scope="session", autouse=True)
def database():
    cfg = Config(os.path.join(BACKEND, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND, "alembic"))
    command.upgrade(cfg, "head")  # exercises the real migration
    from app.seed import seed
    db = SessionLocal()
    seed(db)
    db.close()
    yield


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield


@pytest.fixture(scope="session")
def app():
    from app.main import app as fastapi_app
    return fastapi_app


def _client(app, email):
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    c.headers["authorization"] = f"Bearer {r.json()['access_token']}"
    return c


@pytest.fixture()
def admin(app):
    return _client(app, "layla.haddad@estateflow.demo")


@pytest.fixture()
def manager(app):
    return _client(app, "omar.siddiqui@estateflow.demo")


@pytest.fixture()
def agent(app):
    return _client(app, "priya.nair@estateflow.demo")


@pytest.fixture()
def viewer(app):
    return _client(app, "daniel.costa@estateflow.demo")


@pytest.fixture()
def outsider(app):
    return _client(app, "admin@isolation.demo")

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND_ROOT = REPO_ROOT / "backend"
SCRIPTS_ROOT = REPO_ROOT / "scripts"
for p in (str(BACKEND_ROOT), str(SCRIPTS_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

# Use an isolated temporary test SQLite database before app imports initialize engine
TEST_DB_PATH = BACKEND_ROOT / "test_twiggy_suite.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["SIMULATOR_ENABLED"] = "false"
os.environ["ORDER_STAGE_SECONDS"] = "1"
os.environ["CONFIRMATION_TTL_SECONDS"] = "5"

from app.config import get_settings

get_settings.cache_clear()

from app.main import create_app  # noqa: E402
from seed_database import seed_database  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def seeded_test_db():
    seed_database(data_dir=REPO_ROOT / "data" / "raw", prefer_format="json", create_tables=True)
    yield
    if TEST_DB_PATH.exists():
        try:
            TEST_DB_PATH.unlink()
        except OSError:
            pass


@pytest.fixture()
def client():
    app = create_app()
    with TestClient(app) as tc:
        yield tc

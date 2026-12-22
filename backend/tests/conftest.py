from pathlib import Path
import sys
import tempfile

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app import main
from app.config import settings
from app.services import import_amlsim, ensure_dataset_cases, recalculate_account_risk


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    test_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        with TestSession() as db:
            yield db

    app = main.app
    original_startup = main.startup_database
    original_evidence_dir = settings.evidence_dir
    evidence_dir = tmp_path_factory.mktemp("fraudshield-evidence")
    settings.evidence_dir = evidence_dir
    main.startup_database = lambda: None
    app.dependency_overrides[get_db] = override_get_db

    with TestSession() as db:
        import_amlsim(db, BACKEND_DIR / "data" / "amlsim_source")
        ensure_dataset_cases(db)
        recalculate_account_risk(db)

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    main.startup_database = original_startup
    settings.evidence_dir = original_evidence_dir
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


@pytest.fixture
def complaint_payload():
    import csv
    with (BACKEND_DIR / "data" / "amlsim_source" / "transactions.csv").open(encoding="utf-8-sig", newline="") as handle:
        first_tx = next(csv.DictReader(handle))
    return {
        "contact_name": "Test Complainant",
        "contact_email": "complainant@example.test",
        "category": "UPI payment fraud",
        "incident_description": "A caller claiming to represent my bank asked me to update KYC and I transferred money using a UPI app.",
        "incident_at": "2026-12-20T10:15:00+05:30",
        "transactions": [{
            "amount": float(first_tx["TX_AMOUNT"]), "currency": "INR",
            "occurred_at": "2026-12-20T10:30:00+05:30", "payment_method": "UPI",
            "payment_provider": "Bank UPI", "reference_type": "TRANSACTION_ID",
            "transaction_reference": first_tx["TX_ID"],
        }],
    }

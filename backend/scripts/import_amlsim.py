"""Idempotently import the bundled AMLSim extract and create alert-backed investigation cases."""
from pathlib import Path
import sys, argparse
BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))
from app.database import Base, SessionLocal, engine
from app.services import import_amlsim, recalculate_account_risk

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default=str(BACKEND_DIR / "data" / "amlsim_source"))
    args = parser.parse_args()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        result = import_amlsim(db, Path(args.data_dir))
        risk = recalculate_account_risk(db)
    print("AMLSim import completed")
    print(result)
    print(risk)

if __name__ == "__main__": main()

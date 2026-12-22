from pathlib import Path

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app import main
from app.database import Base


def test_previous_phase1_database_is_backed_up_before_schema_reset(tmp_path, monkeypatch):
    database_path = tmp_path / "fraudshield.db"
    old_engine = create_engine(f"sqlite:///{database_path}")
    with old_engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE demo_users (id TEXT PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE complaints (id TEXT PRIMARY KEY, owner_user_id TEXT NOT NULL)")
    old_engine.dispose()

    new_engine = create_engine(f"sqlite:///{database_path}")
    monkeypatch.setattr(main, "engine", new_engine)
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(bind=new_engine, autoflush=False, autocommit=False))
    empty_backend = tmp_path / "backend"
    (empty_backend / "data").mkdir(parents=True)
    monkeypatch.setattr(main, "BACKEND_DIR", empty_backend)

    main.startup_database()

    backups = list(tmp_path.glob("fraudshield.phase1-backup-*.db"))
    assert len(backups) == 1
    columns = {column["name"] for column in inspect(new_engine).get_columns("complaints")}
    assert "access_token_hash" in columns
    assert "owner_user_id" not in columns
    new_engine.dispose()

import logging
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")

DATABASE_PATH = BASE_DIR.parent.parent / "database" / "mama_plus.db"
TURSO_DATABASE_URL = (
    None
    if os.getenv("DATABASE_SCHEMA_ONLY") == "1"
    else os.getenv("DB_URL")
)
TURSO_AUTH_TOKEN = os.getenv("TURSO_TOKEN")
logger = logging.getLogger(__name__)

if TURSO_DATABASE_URL:
    parsed_database_url = urlsplit(TURSO_DATABASE_URL)
    if parsed_database_url.scheme != "libsql" or not parsed_database_url.hostname:
        raise ValueError("DB_URL must be a libsql:// Turso database URL.")
    if not TURSO_AUTH_TOKEN:
        raise RuntimeError("TURSO_TOKEN is required when DB_URL is configured.")

if TURSO_DATABASE_URL and sys.platform != "win32":
    from sqlalchemy.engine import URL

    DATABASE_URL = URL.create(
        "sqlite+libsql",
        host=parsed_database_url.hostname,
        port=parsed_database_url.port,
        query={"secure": "true"},
    )
    engine = create_engine(
        DATABASE_URL,
        connect_args={"auth_token": TURSO_AUTH_TOKEN},
        pool_pre_ping=True,
    )
elif TURSO_DATABASE_URL and sys.platform == "win32":
    logger.warning(
        "Turso's SQLAlchemy driver is unsupported on Windows; "
        "using the local SQLite database instead."
    )
    DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


@event.listens_for(engine, "connect")
def enable_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()



from . import models

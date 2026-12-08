from pathlib import Path
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base

#Locating database folder
BASE_DIR = Path(__file__).resolve().parent

DATABASE_PATH = BASE_DIR / "mama_plus.db"

DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})

#enabling foreign key relations 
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

Base.metadata.create_all(bind=engine)

if "users" in inspect(engine).get_table_names():
    user_columns = {
        column["name"] for column in inspect(engine).get_columns("users")
    }
    if "profile_picture" not in user_columns:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE users ADD COLUMN profile_picture TEXT")
            )

if "patients" in inspect(engine).get_table_names():
    patient_columns = {
        column["name"] for column in inspect(engine).get_columns("patients")
    }
    if "full_name" not in patient_columns:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE patients ADD COLUMN full_name VARCHAR(150)")
            )

if "appointment_clinical_details" in inspect(engine).get_table_names():
    appointment_detail_columns = {
        column["name"]
        for column in inspect(engine).get_columns("appointment_clinical_details")
    }
    if "follow_up_instructions" not in appointment_detail_columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE appointment_clinical_details "
                    "ADD COLUMN follow_up_instructions VARCHAR(1000)"
                )
            )

if "medications" in inspect(engine).get_table_names():
    medication_columns = {
        column["name"] for column in inspect(engine).get_columns("medications")
    }
    if "dose_log_date" not in medication_columns:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE medications ADD COLUMN dose_log_date DATE")
            )

if "notifications" in inspect(engine).get_table_names():
    notification_columns = {
        column["name"] for column in inspect(engine).get_columns("notifications")
    }
    missing_notification_columns = {
        "target_type": "VARCHAR(50)",
        "target_id": "INTEGER",
    }
    with engine.begin() as connection:
        for column_name, column_type in missing_notification_columns.items():
            if column_name not in notification_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE notifications ADD COLUMN "
                        f"{column_name} {column_type}"
                    )
                )

if "patient_profiles" in inspect(engine).get_table_names():
    patient_profile_columns = {
        column["name"]
        for column in inspect(engine).get_columns("patient_profiles")
    }
    if "gestation_recorded_on" not in patient_profile_columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE patient_profiles "
                    "ADD COLUMN gestation_recorded_on DATE"
                )
            )
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE patient_profiles "
                "SET gestation_recorded_on = ("
                "SELECT date(users.created_at) "
                "FROM patients JOIN users ON users.user_id = patients.user_id "
                "WHERE patients.patient_id = patient_profiles.patient_id"
                ") "
                "WHERE gestation_recorded_on IS NULL"
            )
        )
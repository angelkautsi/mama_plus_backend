import base64
import unittest
from datetime import datetime, timedelta, timezone

from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.auth.dependencies import get_current_user
from backend.main import app
from database.database import Base, get_db
from database.models import (
    Facility,
    Nurse,
    Patient,
    PatientProfile,
    User,
)


class ClinicalWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )
        db = self.session_factory()

        self.mother_users = [
            User(
                username=f"mother{number}",
                email=f"mother{number}@example.test",
                password_hash="test",
                role="patient",
                is_active=True,
            )
            for number in (1, 2)
        ]
        nurse_user = User(
            username="nurse",
            email="nurse@example.test",
            password_hash="test",
            role="nurse",
            is_active=True,
        )
        self.admin_user = User(
            username="admin",
            email="admin@example.test",
            password_hash="test",
            role="admin",
            is_active=True,
        )
        db.add_all([*self.mother_users, nurse_user, self.admin_user])
        db.flush()
        self.patients = [
            Patient(user_id=user.user_id, full_name=user.username)
            for user in self.mother_users
        ]
        self.nurse = Nurse(user_id=nurse_user.user_id)
        self.facility = Facility(facility_name="Maternal Care Centre")
        db.add_all([*self.patients, self.nurse, self.facility])
        db.flush()
        for patient in self.patients:
            db.add(PatientProfile(
                patient_id=patient.patient_id,
                assigned_nurse_id=self.nurse.nurse_id,
                assigned_facility_id=self.facility.facility_id,
            ))
        db.commit()
        self.patient_ids = [patient.patient_id for patient in self.patients]
        self.nurse_user = nurse_user
        self.current_user = self.mother_users[0]
        db.close()

        def override_db():
            session = self.session_factory()
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = lambda: self.current_user
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.engine.dispose()

    def test_mothers_and_nurse_threads_are_scoped_to_one_patient(self) -> None:
        for index, user in enumerate(self.mother_users):
            self.current_user = user
            response = self.client.post(
                "/messages",
                json={"content": f"private message {index + 1}"},
            )
            self.assertEqual(response.status_code, 201)

        self.current_user = self.mother_users[0]
        mother_thread = self.client.get("/messages")
        self.assertEqual(
            [message["content"] for message in mother_thread.json()],
            ["private message 1"],
        )
        self.current_user = self.nurse_user
        nurse_thread = self.client.get(
            f"/messages?patient_id={self.patient_ids[1]}"
        )
        self.assertEqual(
            [message["content"] for message in nurse_thread.json()],
            ["private message 2"],
        )

    def test_patient_nurse_and_admin_can_save_their_own_profile_picture(self) -> None:
        def current_user_for_request(db=Depends(get_db)):
            return db.query(User).filter(
                User.user_id == self.current_user.user_id
            ).first()

        app.dependency_overrides[get_current_user] = current_user_for_request
        picture_bytes = b"\xff\xd8\xfftest\xff\xd9"
        picture = (
            "data:image/jpeg;base64,"
            + base64.b64encode(picture_bytes).decode("ascii")
        )

        for user in (*self.mother_users, self.nurse_user, self.admin_user):
            self.current_user = user
            saved = self.client.put(
                "/users/me",
                json={"profile_picture": picture},
            )
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(saved.json()["profile_picture"], picture)
            self.assertEqual(
                self.client.get("/users/me").json()["profile_picture"],
                picture,
            )
            if user.role == "patient":
                own_profile = self.client.get("/patients/me/profile")
                self.assertEqual(own_profile.json()["avatar"], picture)
            elif user.role == "nurse":
                nurse_profile = next(
                    item for item in self.client.get("/nurses").json()
                    if item["userId"] == user.user_id
                )
                self.assertEqual(nurse_profile["avatar"], picture)
            else:
                admin_profile = next(
                    item for item in self.client.get("/admin/users").json()
                    if item["user_id"] == user.user_id
                )
                self.assertEqual(admin_profile["profile_picture"], picture)

        self.current_user = self.mother_users[0]
        invalid_picture = self.client.put(
            "/users/me",
            json={"profile_picture": "javascript:alert(1)"},
        )
        self.assertEqual(invalid_picture.status_code, 422)

        cleared = self.client.put(
            "/users/me",
            json={"profile_picture": None},
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.json()["profile_picture"])

    def test_nurse_can_save_patient_medication(self) -> None:
        self.current_user = self.nurse_user
        response = self.client.post(
            f"/patients/{self.patient_ids[0]}/medications",
            json={
                "name": "Prenatal supplement",
                "dosage": "1 tablet",
                "frequency": "Once daily",
                "timeOfDay": ["08:00 AM"],
                "purpose": "As directed by the care team",
                "safetyCategory": "B",
            },
        )

        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["name"], "Prenatal supplement")
        self.assertEqual(response.json()["safetyCategory"], "B")

    def test_mothers_cannot_create_appointments_and_overdue_visits_are_missed(self) -> None:
        self.current_user = self.mother_users[0]
        denied = self.client.post(
            "/appointments",
            json={
                "title": "ANC visit",
                "date": datetime.now().date().isoformat(),
                "time": "10:00",
                "patientId": self.patient_ids[0],
            },
        )
        self.assertEqual(denied.status_code, 403)

        self.current_user = self.nurse_user
        created = self.client.post(
            "/appointments",
            json={
                "title": "Past ANC visit",
                "date": (datetime.now() - timedelta(days=1)).date().isoformat(),
                "time": "10:00",
                "patientId": self.patient_ids[0],
            },
        )
        self.assertEqual(created.status_code, 201, created.text)

        self.current_user = self.mother_users[0]
        listed = self.client.get("/appointments")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()[0]["status"], "missed")

    def test_appointment_completion_requires_follow_up_and_notifies_mother(self) -> None:
        self.current_user = self.nurse_user
        created = self.client.post(
            "/appointments",
            json={
                "title": "ANC visit",
                "date": (datetime.now() + timedelta(days=1)).date().isoformat(),
                "time": "10:00",
                "patientId": self.patient_ids[0],
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        appointment_id = created.json()["id"].split("-")[-1]

        incomplete = self.client.patch(
            f"/appointments/{appointment_id}",
            json={"status": "completed"},
        )
        self.assertEqual(incomplete.status_code, 422)

        completed = self.client.patch(
            f"/appointments/{appointment_id}",
            json={
                "status": "completed",
                "followUpInstructions": "Continue the care plan and return next week.",
            },
        )
        self.assertEqual(completed.status_code, 200, completed.text)
        self.assertEqual(completed.json()["status"], "completed")
        self.assertIn("return next week", completed.json()["followUpInstructions"])

        self.current_user = self.mother_users[0]
        notifications = self.client.get("/notifications")
        self.assertEqual(notifications.status_code, 200, notifications.text)
        self.assertTrue(any(
            item["type"] == "appointment_scheduled"
            for item in notifications.json()
        ))

    def test_nurse_reply_creates_only_the_recipient_mothers_notification(self) -> None:
        self.current_user = self.nurse_user
        response = self.client.post(
            "/messages",
            json={
                "content": "Please call the clinic if symptoms worsen.",
                "patientId": self.patient_ids[0],
            },
        )
        self.assertEqual(response.status_code, 201)

        self.current_user = self.mother_users[0]
        own_notifications = self.client.get("/notifications").json()
        self.assertTrue(any(item["type"] == "nurse_reply" for item in own_notifications))

        self.current_user = self.mother_users[1]
        other_notifications = self.client.get("/notifications").json()
        self.assertFalse(any(item["type"] == "nurse_reply" for item in other_notifications))

    def test_notification_click_clears_only_the_selected_unread_item(self) -> None:
        for index, user in enumerate(self.mother_users):
            self.current_user = user
            response = self.client.post(
                "/messages",
                json={"content": f"Message for the nurse from mother {index + 1}."},
            )
            self.assertEqual(response.status_code, 201, response.text)

        self.current_user = self.nurse_user
        nurse_notifications = self.client.get("/notifications")
        self.assertEqual(nurse_notifications.status_code, 200, nurse_notifications.text)
        first_items = nurse_notifications.json()
        self.assertEqual(len(first_items), 2)
        self.assertEqual(
            {item["targetId"] for item in first_items},
            set(self.patient_ids),
        )
        self.assertTrue(all(item["targetType"] == "patient" for item in first_items))

        read = self.client.patch(
            f"/notifications/{first_items[0]['id'].removeprefix('notification-')}/read"
        )
        self.assertEqual(read.status_code, 200, read.text)
        remaining = self.client.get("/notifications").json()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["id"], first_items[1]["id"])

        for patient_id in self.patient_ids:
            response = self.client.post(
                "/messages",
                json={
                    "content": "Your nurse has replied.",
                    "patientId": patient_id,
                },
            )
            self.assertEqual(response.status_code, 201, response.text)

        self.current_user = self.mother_users[0]
        mother_one = self.client.get("/notifications").json()
        self.assertEqual([item["type"] for item in mother_one], ["nurse_reply"])
        self.current_user = self.mother_users[1]
        mother_two = self.client.get("/notifications").json()
        self.assertEqual([item["type"] for item in mother_two], ["nurse_reply"])
        self.assertNotEqual(mother_one[0]["id"], mother_two[0]["id"])

    def test_admin_receives_and_can_clear_emergency_notifications(self) -> None:
        self.current_user = self.mother_users[0]
        emergency = self.client.post(
            "/emergency-alerts",
            json={"notes": "Please contact me urgently."},
        )
        self.assertEqual(emergency.status_code, 201, emergency.text)

        self.current_user = self.admin_user
        notifications = self.client.get("/notifications")
        self.assertEqual(notifications.status_code, 200, notifications.text)
        self.assertEqual(len(notifications.json()), 1)
        notification = notifications.json()[0]
        self.assertEqual(notification["type"], "emergency_alert")
        self.assertEqual(notification["targetType"], "patient")
        self.assertEqual(notification["targetId"], self.patient_ids[0])

        read = self.client.patch(
            f"/notifications/{notification['id'].removeprefix('notification-')}/read"
        )
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual(self.client.get("/notifications").json(), [])

    def test_patient_gestation_week_advances_from_recorded_week(self) -> None:
        recorded_on = datetime.now(timezone.utc).date() - timedelta(days=21)
        db = self.session_factory()
        profile = db.query(PatientProfile).filter(
            PatientProfile.patient_id == self.patient_ids[0]
        ).first()
        profile.gestation_week = 20
        profile.gestation_recorded_on = recorded_on
        db.commit()
        db.close()

        self.current_user = self.mother_users[0]
        response = self.client.get("/patients/me/profile")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["gestationWeek"], 23)
        self.assertEqual(response.json()["gestationRecordedWeek"], 20)
        self.assertEqual(response.json()["gestationRecordedOn"], recorded_on.isoformat())

        self.current_user = self.nurse_user
        nurse_update = self.client.patch(
            f"/patients/{self.patient_ids[0]}/profile",
            json={"gestationWeek": 24},
        )
        self.assertEqual(nurse_update.status_code, 200, nurse_update.text)
        self.assertEqual(nurse_update.json()["gestationWeek"], 23)


if __name__ == "__main__":
    unittest.main()

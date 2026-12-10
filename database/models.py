from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Date, JSON,
    ForeignKey, CheckConstraint, Text
)
from sqlalchemy.sql import func

from database.database import Base


class User(Base):
    __tablename__ = "users"

    __table_args__ = (
    CheckConstraint(
        "role IN ('patient', 'nurse', 'admin')",
        name="check_user_role"
    ),
)

    user_id = Column(Integer, primary_key=True, index=True)

    username = Column(String(50), unique=True, nullable=False, index=True)

    email = Column(String(100), unique=True, nullable=False, index=True)

    password_hash = Column(String(255), nullable=False)

    role = Column(String(20), nullable=False)

    profile_picture = Column(Text, nullable=True)

    is_active = Column(Boolean, default=True, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    reset_token_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False,
        index=True,
    )
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Patient(Base):
    __tablename__ = "patients"

    patient_id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        unique=True,
        nullable=False
    )

    full_name = Column(String(150), nullable=True)

    date_of_birth = Column(Date, nullable=True)

    phone_number = Column(String(20), nullable=True)

    address = Column(String(255), nullable=True)

    emergency_contact_name = Column(String(100), nullable=True)

    emergency_contact_phone = Column(String(20), nullable=True)

class Nurse(Base):
    __tablename__ = "nurses"

    nurse_id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        unique=True,
        nullable=False
    )

    facility_id = Column(
        Integer,
        ForeignKey("facilities.facility_id"),
        nullable=True
    )

    professional_registration_number = Column(
        String(100),
        unique=True,
        nullable=True
    )

    phone_number = Column(String(20), nullable=True)

    specialization = Column(String(100), nullable=True)

class Facility(Base):
    __tablename__ = "facilities"

    facility_id = Column(Integer, primary_key=True, index=True)

    facility_name = Column(String(150), nullable=False)

    facility_type = Column(String(50), nullable=True)

    address = Column(String(255), nullable=True)

    district = Column(String(100), nullable=True)

    phone_number = Column(String(20), nullable=True)

    email = Column(String(100), nullable=True)

class FacilityServiceDetail(Base):
    __tablename__ = "facility_service_details"

    facility_id = Column(
        Integer,
        ForeignKey("facilities.facility_id"),
        primary_key=True
    )
    distance_km = Column(Integer, nullable=False, default=0)
    estimated_drive_time_mins = Column(Integer, nullable=False, default=0)
    emergency_hotline = Column(String(30), nullable=False, default="")
    maternity_beds_available = Column(Integer, nullable=False, default=0)
    has_nic_unit = Column(Boolean, nullable=False, default=False)
    open_24_hours = Column(Boolean, nullable=False, default=False)

class ITPersonnel(Base):
    __tablename__ = "it_personnel"

    it_personnel_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        unique=True,
        nullable=False
    )

    employee_number = Column(
        String(50),
        unique=True,
        nullable=True
    )

    phone_number = Column(String(20), nullable=True)

    department = Column(String(100), nullable=True)

class Pregnancy(Base):
    __tablename__ = "pregnancies"

    pregnancy_id = Column(Integer, primary_key=True, index=True)

    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False
    )

    last_menstrual_period = Column(Date, nullable=True)

    expected_delivery_date = Column(Date, nullable=True)

    pregnancy_start_date = Column(Date, nullable=True)

    pregnancy_status = Column(String(30), default="active")

    created_at = Column(DateTime(timezone=True), server_default=func.now())

class SymptomLog(Base):
    __tablename__ = "symptom_logs"

    symptom_log_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False
    )

    pregnancy_id = Column(
        Integer,
        ForeignKey("pregnancies.pregnancy_id"),
        nullable=False
    )

    symptoms = Column(String(500), nullable=False)

    severity = Column(String(30), nullable=True)

    notes = Column(String(1000), nullable=True)

    recorded_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class Appointment(Base):
    __tablename__ = "appointments"

    appointment_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False
    )

    nurse_id = Column(
        Integer,
        ForeignKey("nurses.nurse_id"),
        nullable=False
    )

    facility_id = Column(
        Integer,
        ForeignKey("facilities.facility_id"),
        nullable=False
    )

    appointment_date = Column(DateTime, nullable=False)

    purpose = Column(String(255), nullable=True)

    status = Column(String(30), default="scheduled")

    notes = Column(String(1000), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class AppointmentClinicalDetail(Base):
    __tablename__ = "appointment_clinical_details"

    appointment_id = Column(
        Integer,
        ForeignKey("appointments.appointment_id"),
        primary_key=True
    )
    appointment_type = Column(String(50), nullable=False, default="anc_visit")
    provider_name = Column(String(150), nullable=False, default="")
    follow_up_instructions = Column(String(1000), nullable=True)

class Message(Base):
    __tablename__ = "messages"

    message_id = Column(Integer, primary_key=True, index=True)

    sender_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False
    )

    receiver_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False
    )

    message_content = Column(String(2000), nullable=False)

    sent_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    is_read = Column(Boolean, default=False, nullable=False)

class MessageClinicalDetail(Base):
    __tablename__ = "message_clinical_details"

    message_id = Column(
        Integer,
        ForeignKey("messages.message_id"),
        primary_key=True
    )
    is_urgent = Column(Boolean, nullable=False, default=False)
    is_audio = Column(Boolean, nullable=False, default=False)
    audio_duration = Column(String(20), nullable=True)

class Notification(Base):
    __tablename__ = "notifications"

    notification_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False
    )

    title = Column(String(150), nullable=False)

    message = Column(String(500), nullable=False)

    notification_type = Column(String(50), nullable=True)

    target_type = Column(String(50), nullable=True)

    target_id = Column(Integer, nullable=True)

    is_read = Column(Boolean, default=False, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class KnowledgeArticle(Base):
    __tablename__ = "knowledge_articles"

    article_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    title = Column(String(255), nullable=False)

    content = Column(Text, nullable=False)

    category = Column(String(100), nullable=True)

    source_name = Column(String(255), nullable=True)

    source_url = Column(String(500), nullable=True)

    reviewed_by = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=True
    )

    is_approved = Column(Boolean, default=False, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class ChatbotConversation(Base):
    __tablename__ = "chatbot_conversations"

    conversation_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False
    )

    started_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    is_active = Column(Boolean, default=True, nullable=False)

class ChatbotMessage(Base):
    __tablename__ = "chatbot_messages"

    chatbot_message_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    conversation_id = Column(
        Integer,
        ForeignKey("chatbot_conversations.conversation_id"),
        nullable=False
    )

    sender = Column(String(20), nullable=False)

    message_content = Column(String(5000), nullable=False)

    sent_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class ChatbotFeedback(Base):
    __tablename__ = "chatbot_feedback"

    feedback_id = Column(
        Integer,
        primary_key=True,
        index=True
    )

    chatbot_message_id = Column(
        Integer,
        ForeignKey("chatbot_messages.chatbot_message_id"),
        nullable=False
    )

    user_id = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False
    )

    rating = Column(Integer, nullable=False)

    comments = Column(String(1000), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )


class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        primary_key=True
    )
    age = Column(Integer, nullable=True)
    due_date = Column(Date, nullable=True)
    gestation_week = Column(Integer, nullable=True)
    gestation_recorded_on = Column(
        Date,
        nullable=True,
        server_default=func.current_date(),
    )
    gravida = Column(Integer, nullable=False, default=1)
    para = Column(Integer, nullable=False, default=0)
    blood_type = Column(String(20), nullable=True)
    risk_status = Column(String(20), nullable=False, default="low")
    allergies = Column(JSON, nullable=False, default=list)
    medical_conditions = Column(JSON, nullable=False, default=list)
    assigned_nurse_id = Column(
        Integer,
        ForeignKey("nurses.nurse_id"),
        nullable=True
    )
    assigned_facility_id = Column(
        Integer,
        ForeignKey("facilities.facility_id"),
        nullable=True
    )


class Medication(Base):
    __tablename__ = "medications"

    medication_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True
    )
    name = Column(String(150), nullable=False)
    dosage = Column(String(100), nullable=False)
    frequency = Column(String(100), nullable=False)
    time_of_day = Column(JSON, nullable=False, default=list)
    purpose = Column(String(500), nullable=False, default="")
    safety_category = Column(String(10), nullable=True)
    doses_taken = Column(JSON, nullable=False, default=list)
    dose_log_date = Column(Date, nullable=True)
    last_taken_date = Column(Date, nullable=True)
    streak_days = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)


class SymptomClinicalDetail(Base):
    __tablename__ = "symptom_clinical_details"

    symptom_log_id = Column(
        Integer,
        ForeignKey("symptom_logs.symptom_log_id"),
        primary_key=True
    )
    symptom_name = Column(String(150), nullable=False)
    category = Column(String(30), nullable=False, default="other")
    gestation_week = Column(Integer, nullable=False, default=1)
    ai_assessment = Column(JSON, nullable=True)
    reviewed_by_nurse = Column(Boolean, nullable=False, default=False)
    nurse_review_note = Column(String(1000), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=True
    )


class NurseAlert(Base):
    __tablename__ = "nurse_alerts"

    alert_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True
    )
    nurse_id = Column(
        Integer,
        ForeignKey("nurses.nurse_id"),
        nullable=True,
        index=True
    )
    alert_type = Column(String(50), nullable=False)
    urgency = Column(String(20), nullable=False)
    message = Column(String(1000), nullable=False)
    is_read = Column(Boolean, nullable=False, default=False)
    is_resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class EmergencyAlert(Base):
    __tablename__ = "emergency_alerts"

    emergency_alert_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True
    )
    notes = Column(String(1000), nullable=True)
    status = Column(String(30), nullable=False, default="active")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class KickSession(Base):
    __tablename__ = "kick_sessions"

    kick_session_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True
    )
    session_date = Column(Date, nullable=False)
    start_time = Column(String(30), nullable=False)
    duration_minutes = Column(Integer, nullable=False)
    kick_count = Column(Integer, nullable=False)
    notes = Column(String(1000), nullable=True)


class ContractionLog(Base):
    __tablename__ = "contraction_logs"

    contraction_log_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True
    )
    start_time = Column(DateTime(timezone=True), nullable=False)
    duration_seconds = Column(Integer, nullable=False)
    interval_minutes = Column(Integer, nullable=False)
    intensity = Column(String(20), nullable=False)


class EducationalArticleRecord(Base):
    __tablename__ = "educational_article_records"

    article_id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    category = Column(String(100), nullable=False, default="other")
    read_time = Column(String(30), nullable=False, default="")
    summary = Column(String(1000), nullable=False, default="")
    content = Column(JSON, nullable=False, default=list)
    key_takeaways = Column(JSON, nullable=False, default=list)
    evidence_source = Column(String(255), nullable=False, default="")
    danger_sign = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AiKnowledgeRuleRecord(Base):
    __tablename__ = "ai_knowledge_rule_records"

    rule_id = Column(Integer, primary_key=True, index=True)
    category = Column(String(50), nullable=False)
    title = Column(String(255), nullable=False)
    guideline = Column(Text, nullable=False)
    evidence_source = Column(String(255), nullable=False, default="")
    is_active = Column(Boolean, nullable=False, default=True)
    is_red_flag_trigger = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now())


class AiAuditRecord(Base):
    __tablename__ = "ai_audit_records"

    audit_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    gestation_week = Column(Integer, nullable=False, default=1)
    prompt = Column(String(2000), nullable=False)
    response_summary = Column(String(2000), nullable=False)
    non_diagnostic_score = Column(Integer, nullable=False, default=100)
    red_flag_detected = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default="safe")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    reviewed_by = Column(Integer, ForeignKey("users.user_id"), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)


class SystemActivityRecord(Base):
    __tablename__ = "system_activity_records"

    activity_id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.user_id"), nullable=False, index=True)
    action_type = Column(String(50), nullable=False)
    description = Column(String(1000), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AdminReportRecord(Base):
    __tablename__ = "admin_report_records"

    report_id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False)
    period = Column(String(100), nullable=False, default="Active Real-Time Audit")
    metrics = Column(JSON, nullable=False)
    created_by = Column(Integer, ForeignKey("users.user_id"), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=func.now(),
        server_default=func.now(),
    )


class NurseReferral(Base):
    __tablename__ = "nurse_referrals"

    referral_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True,
    )
    referring_nurse_id = Column(
        Integer,
        ForeignKey("nurses.nurse_id"),
        nullable=False,
    )
    receiving_nurse_id = Column(
        Integer,
        ForeignKey("nurses.nurse_id"),
        nullable=False,
    )
    reason = Column(String(1000), nullable=False)
    status = Column(String(30), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PatientClinicalRecord(Base):
    __tablename__ = "patient_clinical_records"

    record_id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.patient_id"),
        nullable=False,
        index=True,
    )
    category = Column(String(20), nullable=False)
    title = Column(String(200), nullable=False)
    details = Column(Text, nullable=False)
    effective_from = Column(Date, nullable=True)
    effective_until = Column(Date, nullable=True)
    recorded_by = Column(
        Integer,
        ForeignKey("users.user_id"),
        nullable=False,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
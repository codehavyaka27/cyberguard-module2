from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_reference: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    access_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_email: Mapped[str | None] = mapped_column(String(180), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    incident_description: Mapped[str] = mapped_column(Text, nullable=False)
    incident_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="SUBMITTED", index=True)
    match_status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_RUN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    transactions: Mapped[list["ReportedTransaction"]] = relationship(back_populates="complaint", cascade="all, delete-orphan", order_by="ReportedTransaction.created_at")
    investigation_case: Mapped["InvestigationCase"] = relationship(back_populates="complaint", uselist=False)
    status_history: Mapped[list["ComplaintStatusHistory"]] = relationship(back_populates="complaint", cascade="all, delete-orphan", order_by="ComplaintStatusHistory.changed_at")


class ReportedTransaction(Base):
    __tablename__ = "reported_transactions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    complaint_id: Mapped[str] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True, nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False)
    payment_provider: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reference_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    transaction_reference: Mapped[str | None] = mapped_column(String(160), nullable=True, index=True)
    sender_identifier: Mapped[str | None] = mapped_column(String(180), nullable=True)
    recipient_identifier: Mapped[str | None] = mapped_column(String(180), nullable=True)
    recipient_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    complaint: Mapped[Complaint] = relationship(back_populates="transactions")


class ComplaintStatusHistory(Base):
    __tablename__ = "complaint_status_history"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    complaint_id: Mapped[str] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_by: Mapped[str] = mapped_column(String(80), nullable=False, default="Investigation team")
    changed_by_role: Mapped[str] = mapped_column(String(20), nullable=False, default="INVESTIGATOR")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    complaint: Mapped[Complaint] = relationship(back_populates="status_history")


class DatasetImportBatch(Base):
    __tablename__ = "dataset_import_batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    dataset_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_files: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="COMPLETED")
    account_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    transaction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alert_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class FinancialAccount(Base):
    __tablename__ = "financial_accounts"
    __table_args__ = (UniqueConstraint("dataset_name", "external_account_id", name="uq_dataset_account"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    external_account_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    customer_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    initial_balance: Mapped[float | None] = mapped_column(Numeric(18, 2), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    account_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    dataset_is_fraud: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    transaction_behavior_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    first_seen_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_seen_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class FinancialTransaction(Base):
    __tablename__ = "financial_transactions"
    __table_args__ = (
        UniqueConstraint("dataset_name", "external_transaction_id", name="uq_dataset_transaction"),
        Index("ix_fin_tx_sender_step", "sender_account_id", "simulation_step"),
        Index("ix_fin_tx_receiver_step", "receiver_account_id", "simulation_step"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    import_batch_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_import_batches.id"), nullable=True)
    external_transaction_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    sender_account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    receiver_account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id"), nullable=False, index=True)
    transaction_type: Mapped[str] = mapped_column(String(60), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    simulation_step: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    dataset_is_fraud: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    dataset_alert_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DatasetAlert(Base):
    __tablename__ = "dataset_alerts"
    __table_args__ = (UniqueConstraint("dataset_name", "external_alert_id", name="uq_dataset_alert"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset_name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    import_batch_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_import_batches.id"), nullable=True)
    external_alert_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    alert_type: Mapped[str] = mapped_column(String(80), nullable=False)
    dataset_is_fraud: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    transaction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class DatasetAlertTransaction(Base):
    __tablename__ = "dataset_alert_transactions"
    __table_args__ = (UniqueConstraint("alert_id", "transaction_id", name="uq_alert_transaction"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    alert_id: Mapped[str] = mapped_column(ForeignKey("dataset_alerts.id", ondelete="CASCADE"), nullable=False, index=True)
    transaction_id: Mapped[str] = mapped_column(ForeignKey("financial_transactions.id", ondelete="CASCADE"), nullable=False, index=True)


class InvestigationCase(Base):
    __tablename__ = "investigation_cases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_reference: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # VICTIM / DATASET
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    complaint_id: Mapped[str | None] = mapped_column(ForeignKey("complaints.id", ondelete="CASCADE"), unique=True, nullable=True)
    dataset_alert_id: Mapped[str | None] = mapped_column(ForeignKey("dataset_alerts.id", ondelete="CASCADE"), unique=True, nullable=True)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="NOT_REVIEWED", index=True)
    investigation_status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPEN", index=True)
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="NORMAL")
    risk_score: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
    complaint: Mapped[Complaint | None] = relationship(back_populates="investigation_case")
    notes: Mapped[list["CaseNote"]] = relationship(back_populates="case", cascade="all, delete-orphan", order_by="CaseNote.created_at")
    activities: Mapped[list["CaseActivity"]] = relationship(back_populates="case", cascade="all, delete-orphan", order_by="CaseActivity.created_at")
    evidence: Mapped[list["CaseEvidence"]] = relationship(back_populates="case", cascade="all, delete-orphan", order_by="CaseEvidence.created_at")


class ComplaintTransactionMatch(Base):
    __tablename__ = "complaint_transaction_matches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reported_transaction_id: Mapped[str] = mapped_column(ForeignKey("reported_transactions.id", ondelete="CASCADE"), index=True, nullable=False)
    financial_transaction_id: Mapped[str] = mapped_column(ForeignKey("financial_transactions.id", ondelete="CASCADE"), index=True, nullable=False)
    match_type: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)


class CaseNote(Base):
    __tablename__ = "case_notes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("investigation_cases.id", ondelete="CASCADE"), index=True, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    note_type: Mapped[str] = mapped_column(String(30), nullable=False, default="INVESTIGATION")
    author_label: Mapped[str] = mapped_column(String(100), nullable=False, default="Investigator")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    case: Mapped[InvestigationCase] = relationship(back_populates="notes")


class CaseActivity(Base):
    __tablename__ = "case_activities"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("investigation_cases.id", ondelete="CASCADE"), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    actor_label: Mapped[str] = mapped_column(String(100), nullable=False, default="System")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    case: Mapped[InvestigationCase] = relationship(back_populates="activities")


class CaseEvidence(Base):
    __tablename__ = "case_evidence"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("investigation_cases.id", ondelete="CASCADE"), index=True, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    case: Mapped[InvestigationCase] = relationship(back_populates="evidence")


class AccountRiskAssessment(Base):
    __tablename__ = "account_risk_assessments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    risk_score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(20), nullable=False)
    calculation_version: Mapped[str] = mapped_column(String(40), nullable=False)
    calculation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)


class AccountRiskIndicator(Base):
    __tablename__ = "account_risk_indicators"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("account_risk_assessments.id", ondelete="CASCADE"), nullable=False, index=True)
    indicator_type: Mapped[str] = mapped_column(String(60), nullable=False)
    observed_value: Mapped[str] = mapped_column(String(160), nullable=False)
    contribution: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)


class AccountRiskCurrent(Base):
    __tablename__ = "account_risk_current"
    account_id: Mapped[str] = mapped_column(ForeignKey("financial_accounts.id", ondelete="CASCADE"), primary_key=True)
    latest_assessment_id: Mapped[str] = mapped_column(ForeignKey("account_risk_assessments.id"), nullable=False)
    current_score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    current_level: Mapped[str] = mapped_column(String(20), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

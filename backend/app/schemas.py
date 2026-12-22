from datetime import datetime, timezone
from decimal import Decimal
from pydantic import BaseModel, Field, field_validator, model_validator

class ReportedTransactionCreate(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("100000000000"))
    currency: str = Field(default="INR", min_length=3, max_length=3)
    occurred_at: datetime
    payment_method: str = Field(min_length=2, max_length=40)
    payment_provider: str | None = Field(default=None, max_length=100)
    reference_type: str | None = Field(default=None, max_length=40)
    transaction_reference: str | None = Field(default=None, max_length=160)
    sender_identifier: str | None = Field(default=None, max_length=180)
    recipient_identifier: str | None = Field(default=None, max_length=180)
    recipient_name: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=1000)
    @field_validator("occurred_at")
    @classmethod
    def normalise_time(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    @field_validator("currency")
    @classmethod
    def uppercase_currency(cls, value: str) -> str:
        return value.upper()

class ComplaintCreate(BaseModel):
    contact_name: str = Field(min_length=2, max_length=120)
    contact_email: str | None = Field(default=None, max_length=180)
    contact_phone: str | None = Field(default=None, max_length=30)
    category: str = Field(min_length=2, max_length=60)
    incident_description: str = Field(min_length=20, max_length=5000)
    incident_at: datetime
    transactions: list[ReportedTransactionCreate] = Field(min_length=1, max_length=20)
    @field_validator("incident_at")
    @classmethod
    def normalise_incident_time(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    @model_validator(mode="after")
    def require_contact_channel(self):
        if not (self.contact_email or self.contact_phone):
            raise ValueError("Provide at least one contact method: email or mobile number.")
        return self

class VictimLookup(BaseModel):
    credentials: list[dict[str, str]] = Field(default_factory=list, max_length=50)

class CaseStatusUpdate(BaseModel):
    status: str = Field(min_length=2, max_length=30)
    note: str | None = Field(default=None, max_length=2000)

class ReviewDecision(BaseModel):
    action: str = Field(min_length=3, max_length=30)
    note: str | None = Field(default=None, max_length=2000)

class NoteCreate(BaseModel):
    body: str = Field(min_length=3, max_length=5000)
    note_type: str = Field(default="INVESTIGATION", max_length=30)

class AssistantQuestion(BaseModel):
    question: str = Field(min_length=4, max_length=1200)

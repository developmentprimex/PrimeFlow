from datetime import datetime
from email.utils import parseaddr
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

MailSource = Literal["info-px", "it", "hf", "px-eu"]
MailboxRuleSource = Literal[MailSource, "all"]
MailboxRuleName = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]

class MailboxEmailConditions(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    sender_address: Annotated[EmailStr, Field(max_length=254)] | None = None
    subject_text: Annotated[str, Field(min_length=1, max_length=255, pattern=r"^[^\x00]+$")] | None = None
    subject_mode: Literal["starts_with", "contains"] | None = None

    @model_validator(mode="after")
    def validate_conditions(self) -> Self:
        if (self.subject_text is None) != (self.subject_mode is None):
            raise ValueError("Plotëso frazën dhe mënyrën e përputhjes së subjektit.")
        if self.sender_address is None and self.subject_text is None:
            raise ValueError("Vendos një dërgues ose një kusht për subjektin.")
        return self

    def matches(self, sender: str | None, subject: str | None) -> bool:
        if self.sender_address is not None and parseaddr(sender or "")[1].casefold() != self.sender_address.casefold():
            return False
        if self.subject_text is None:
            return True
        text = (subject or "").strip().casefold()
        phrase = self.subject_text.casefold()
        if self.subject_mode == "starts_with":
            return text.startswith(phrase)
        return phrase in text


class MailboxEmailPreviewInput(MailboxEmailConditions):
    source: MailboxRuleSource | None = None


class MailboxEmailRuleInput(MailboxEmailPreviewInput):
    name: MailboxRuleName | None = None
    category: Literal["app_notification", "routine_report", "auto_confirmation", "marketing", "duplicate", "other"]


class MailboxEmailRuleOut(MailboxEmailRuleInput):
    name: MailboxRuleName
    source: MailboxRuleSource
    id: UUID
    is_active: bool
    creator_initials: str | None = None


class MailboxEmailRuleStatus(BaseModel):
    is_active: bool


class MailboxEmailPreviewMessage(BaseModel):
    subject: str
    sender: str
    received_datetime: datetime


class MailboxEmailPreview(BaseModel):
    messages: list[MailboxEmailPreviewMessage]
    has_more: bool


class MailboxEmailPreviewResult(MailboxEmailPreview):
    source: MailSource
    error: str | None = None

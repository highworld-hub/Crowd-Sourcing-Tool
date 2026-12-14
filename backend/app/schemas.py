"""Request and response shapes. The intake shape matches what report-form/app.js sends."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .reference import CATEGORIES, CHANNELS, COUNTY_CODE_BY_NAME, STARTED, STATUSES

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(v: str | None) -> str:
    return _CONTROL.sub("", v or "").strip()


class PhotoIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(default="photo.jpg", max_length=200)
    mime: str = "image/jpeg"
    data: str = Field(max_length=8_000_000)  # base64
    width: int | None = None
    height: int | None = None
    takenAt: datetime | None = None


class MetaIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hp: str = ""
    elapsedMs: int | None = None
    embeddedOn: str = ""


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    v: int = 1
    type: Literal["incident", "claim"]
    lang: Literal["en", "sw"] = "en"
    text: str
    county: str
    contact: str = ""
    consent: bool
    photos: list[PhotoIn] = Field(default_factory=list, max_length=3)
    meta: MetaIn = Field(default_factory=MetaIn)
    # Incident fields
    category: str | None = None
    place: str | None = None
    started: str | None = None
    affected: int | None = None
    # Claim fields
    channel: str | None = None

    @field_validator("text", "contact", "place", mode="before")
    @classmethod
    def _strip(cls, v):
        return _clean(v) if isinstance(v, str) else v

    @field_validator("text")
    @classmethod
    def _text_len(cls, v: str) -> str:
        if len(v) < 10:
            raise ValueError("Describe what you saw in at least a few words.")
        return v[:4000]

    @field_validator("contact")
    @classmethod
    def _contact_len(cls, v: str) -> str:
        return v[:120]

    @field_validator("place")
    @classmethod
    def _place_len(cls, v: str | None) -> str | None:
        return (v[:200] or None) if v else None

    @field_validator("county")
    @classmethod
    def _county(cls, v: str) -> str:
        if v not in COUNTY_CODE_BY_NAME:
            raise ValueError("Unknown county")
        return v

    @field_validator("consent")
    @classmethod
    def _consent(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("Consent is required")
        return v

    @field_validator("affected", mode="before")
    @classmethod
    def _affected(cls, v):
        if v in (None, ""):
            return None
        n = int(v)
        return min(n, 1_000_000) if n > 0 else None

    @model_validator(mode="after")
    def _per_kind(self):
        if self.type == "incident":
            if self.category not in CATEGORIES:
                self.category = "other"
            if self.started not in STARTED:
                self.started = None
            self.channel = None
        else:
            if self.channel not in CHANNELS:
                self.channel = "other"
            self.category = self.place = self.started = None
            self.affected = None
        return self


class ReportCreated(BaseModel):
    ok: bool = True
    ref: str


class AttachmentOut(BaseModel):
    id: str
    position: int
    mime: str
    size_bytes: int
    width: int
    height: int
    sha256: str
    dhash: str
    file_date: datetime | None
    url: str
    seen_before: list[str] = Field(
        default_factory=list, description="Other reports with a near-identical photo"
    )


class NoteOut(BaseModel):
    author: str
    body: str
    created_at: datetime


class ReportSummary(BaseModel):
    ref: str
    kind: str
    status: str
    assigned_to: str | None = None
    county: str
    place: str | None
    category: str | None
    channel: str | None
    affected: int | None
    lang: str
    text_preview: str
    photos: int
    has_contact: bool
    created_at: datetime


class ReportDetail(ReportSummary):
    text: str
    started: str | None
    source: str
    embedded_on: str | None
    contact: str | None = Field(
        default=None, description="Only included when requested; every view is logged"
    )
    attachments: list[AttachmentOut]
    notes: list[NoteOut]
    updated_at: datetime


class ReportUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = None
    note: str | None = Field(default=None, max_length=4000)
    # A desk user's label to assign, or "" to unassign. Leave it out to keep the current assignment.
    assigned_to: str | None = Field(default=None, max_length=80)

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        if v is not None and v not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        return v

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v):
        return _clean(v) or None if isinstance(v, str) else v


class CountySummary(BaseModel):
    code: int
    county: str
    incidents_72h: int
    claims_30d: int


class DeskMe(BaseModel):
    label: str
    team: list[str] = Field(description="Every desk user, for assignment")

"""Request and response shapes. The intake shape matches what report-form/app.js sends."""

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import links
from .reference import (
    CATEGORIES,
    CHANNELS,
    COUNTY_CODE_BY_NAME,
    HARM_LEVELS,
    STARTED,
    STATUSES,
    TOPICS,
    VERDICTS,
    VERIFICATION,
)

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
    # The original file's metadata sections only (EXIF, GPS, XMP, IPTC, Content Credentials), base64,
    # without the picture. Read once on arrival; see app/photometa.py.
    meta: str | None = Field(default=None, max_length=1_100_000)


class MetaIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hp: str = ""
    elapsedMs: int | None = None
    embeddedOn: str = ""


class VideoLocationIn(BaseModel):
    """Where the phone was while filming, shared only if the reporter allowed it."""

    model_config = ConfigDict(extra="ignore")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0, le=100_000, description="metres")
    at: datetime | None = None


class VideoIn(BaseModel):
    """A video that will be uploaded after the report. Times are from the reporter's phone clock."""

    model_config = ConfigDict(extra="ignore")
    source: Literal["recorded", "camera_app", "upload"]
    mime: str = Field(max_length=80)
    size: int = Field(gt=0)
    durationMs: int | None = Field(default=None, ge=0)
    recordedStart: datetime | None = None
    recordedEnd: datetime | None = None
    sentAt: datetime | None = None  # phone clock when Send was pressed
    location: VideoLocationIn | None = None

    @field_validator("mime")
    @classmethod
    def _mime(cls, v: str) -> str:
        if not v.lower().startswith(("video/", "audio/")):
            raise ValueError("must be a video or audio type")

        return v.lower()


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
    video: VideoIn | None = None  # incident reports only; the file follows in a second request
    voice: VideoIn | None = None  # a voice note, any report; the file follows in a second request
    meta: MetaIn = Field(default_factory=MetaIn)
    # Incident fields
    category: str | None = None
    place: str | None = None
    started: str | None = None
    affected: int | None = None
    # Claim fields
    channel: str | None = None
    link: str | None = Field(default=None, max_length=2000)  # the post or video where they saw it

    @field_validator("link", mode="before")
    @classmethod
    def _link(cls, v):
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        try:
            return links.clean(str(v))
        except links.BadLink as exc:
            raise ValueError(f"link: {exc}") from None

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
    reading: "PhotoReadingOut | None" = Field(default=None, description="Claude's latest reading, if any")
    metadata: dict | None = Field(
        default=None, description="Findings from the original's metadata. No GPS coordinates."
    )
    has_full_metadata: bool = Field(default=False, description="Full metadata (with GPS) can be opened")
    web_search: dict | None = Field(default=None, description="Latest reverse image search, if any")
    ai_check: dict | None = Field(default=None, description="Latest AI-generated image check, if any")
    frame_ms: int | None = Field(default=None, description="For a video keyframe: where in the video")


class PhotoReadingOut(BaseModel):
    description: str
    visible_text: str
    matches_report: str
    matches_report_why: str
    time_and_place_clues: str
    reuse_or_editing_signs: str
    identifying_details: list[str]
    checks_to_do: list[str]
    model: str
    read_by: str
    read_at: datetime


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
    link_platform: str | None = None
    affected: int | None
    lang: str
    text_preview: str
    photos: int
    video_count: int = 0
    has_contact: bool
    created_at: datetime


class ReportDetail(ReportSummary):
    text: str
    started: str | None
    source: str
    embedded_on: str | None
    link: str | None = Field(default=None, description="The post or video the reporter pasted, for claims")
    same_link: list[str] = Field(default_factory=list, description="Other reports pointing to the same post")
    contact: str | None = Field(
        default=None, description="Only included when requested; every view is logged"
    )
    attachments: list[AttachmentOut]
    videos: list[dict] = Field(default_factory=list, description="Videos, each with its keyframes")
    notes: list[NoteOut]
    updated_at: datetime
    fact_checks: list["FactCheckLinkOut"] = Field(default_factory=list)
    alert: "AlertLinkOut | None" = None
    story_leads: list["LeadLinkOut"] = Field(default_factory=list)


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
    active_alerts: int = 0
    alert_severity: str | None = Field(default=None, description="Highest severity of its active alerts")


class DeskMe(BaseModel):
    label: str
    team: list[str] = Field(description="Every desk user, for assignment")
    is_editor: bool = False
    editors: list[str] = Field(default_factory=list, description="Desk users who approve fact-checks")
    claude: bool = Field(default=False, description="Whether Claude photo reading and drafting are set up")
    web_search: bool = Field(default=False, description="Whether reverse image search is set up")
    ai_check: bool = Field(default=False, description="Whether the AI-generated image check is set up")
    transcription: bool = Field(default=False, description="Whether recordings are transcribed")
    name: str | None = Field(default=None, description="Display name from Microsoft sign-in")
    method: str = Field(default="code", description="microsoft or code")


# ---------- Fact-checks ----------


class SourceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(default="", max_length=1000)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v):
        return _clean(v) if isinstance(v, str) else v

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip()
        if v and not re.match(r"^https?://", v, re.I):
            raise ValueError("Source links must start with http:// or https://")
        return v


class FactCheckCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim: str = Field(min_length=5, max_length=4000)
    topic: str = "other"
    harm: str | None = None
    report_refs: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("claim", mode="before")
    @classmethod
    def _claim(cls, v):
        return _clean(v) if isinstance(v, str) else v

    @field_validator("topic")
    @classmethod
    def _topic(cls, v):
        if v not in TOPICS:
            raise ValueError(f"topic must be one of {', '.join(TOPICS)}")
        return v

    @field_validator("harm")
    @classmethod
    def _harm(cls, v):
        if v is not None and v not in HARM_LEVELS:
            raise ValueError("harm must be low, medium or high")
        return v


class FactCheckUpdate(BaseModel):
    """Fields left out are kept. Send "" to clear a text field."""

    model_config = ConfigDict(extra="forbid")
    claim: str | None = Field(default=None, min_length=5, max_length=4000)
    topic: str | None = None
    harm: str | None = None
    verdict: str | None = None
    headline_en: str | None = Field(default=None, max_length=300)
    headline_sw: str | None = Field(default=None, max_length=300)
    explanation_en: str | None = Field(default=None, max_length=8000)
    explanation_sw: str | None = Field(default=None, max_length=8000)
    sources: list[SourceIn] | None = Field(default=None, max_length=30)
    expert_name: str | None = Field(default=None, max_length=200)
    expert_note: str | None = Field(default=None, max_length=4000)

    @field_validator(
        "claim",
        "headline_en",
        "headline_sw",
        "explanation_en",
        "explanation_sw",
        "expert_name",
        "expert_note",
        mode="before",
    )
    @classmethod
    def _text(cls, v):
        return _clean(v) if isinstance(v, str) else v

    @field_validator("topic")
    @classmethod
    def _topic(cls, v):
        if v is not None and v not in TOPICS:
            raise ValueError(f"topic must be one of {', '.join(TOPICS)}")
        return v

    @field_validator("harm")
    @classmethod
    def _harm(cls, v):
        if v is not None and v not in HARM_LEVELS:
            raise ValueError("harm must be low, medium or high")
        return v

    @field_validator("verdict")
    @classmethod
    def _verdict(cls, v):
        if v not in (None, "") and v not in VERDICTS:
            raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
        return v


class ReviewNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=4000)

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v):
        return _clean(v) if isinstance(v, str) else v


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=5, max_length=4000)
    verdict: str | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v):
        return _clean(v) if isinstance(v, str) else v

    @field_validator("verdict")
    @classmethod
    def _verdict(cls, v):
        if v not in (None, "") and v not in VERDICTS:
            raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
        return v or None


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_ref: str = Field(min_length=3, max_length=20)


class FactCheckSummary(BaseModel):
    ref: str
    status: str
    claim: str
    topic: str
    harm: str
    verdict: str | None
    headline_en: str | None
    approvals: int
    approvals_needed: int
    reports: int
    created_by: str
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None


class HistoryItem(BaseModel):
    at: datetime
    actor: str
    action: str
    details: dict


class FactCheckDetail(FactCheckSummary):
    headline_sw: str | None
    explanation_en: str | None
    explanation_sw: str | None
    sources: list[dict]
    expert_name: str | None
    expert_note: str | None
    approved_by: list[dict]
    corrections: list[dict]
    linked_reports: list[ReportSummary]
    history: list[HistoryItem]
    can_approve: bool = Field(description="Whether the signed-in user may approve it now")


class FactCheckLinkOut(BaseModel):
    ref: str
    status: str
    verdict: str | None
    headline_en: str | None
    claim: str


# ---------- Outbreak alerts ----------


class AlertLinkOut(BaseModel):
    ref: str
    status: str
    severity: str
    group: str


class AlertNote(BaseModel):
    """Who on the county team was told and how, or why the alert is closed."""

    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, v):
        v = _clean(v) if isinstance(v, str) else v
        if not v:
            raise ValueError("Write a short note")
        return v


class AlertSummary(BaseModel):
    ref: str
    status: str
    severity: str
    group: str
    county: str
    reports: int = Field(description="Reports counted: not marked false alarm or rejected")
    reports_total: int
    deaths: int = Field(description="Counted reports in the deaths category")
    affected: int = Field(description="Sum of people affected, as reported")
    confirmed: int
    places: list[str]
    first_report_at: datetime
    last_report_at: datetime
    quiet: bool = Field(description="No new report in the last 72 hours")
    county_informed_at: datetime | None
    county_informed_by: str | None
    created_at: datetime
    closed_at: datetime | None


class AlertDetail(AlertSummary):
    county_informed_note: str | None
    closed_by: str | None
    close_note: str | None
    linked_reports: list[ReportSummary]
    history: list[HistoryItem]
    story_leads: list["LeadLinkOut"] = Field(default_factory=list)


# ---------- Story leads ----------


class LeadCreate(BaseModel):
    """Start a lead from an alert, a report, an approved fact-check, or from scratch (none of them)."""

    model_config = ConfigDict(extra="forbid")
    alert_ref: str | None = Field(default=None, max_length=20)
    report_ref: str | None = Field(default=None, max_length=20)
    fact_check_ref: str | None = Field(default=None, max_length=20)
    title: str | None = Field(default=None, max_length=300)


class LeadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verification: str | None = None
    county: str | None = Field(default=None, description='County name, or "" for none')
    topic: str | None = Field(default=None, description='A fact-check topic, or "" for none')
    title: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=4000)
    known: str | None = Field(default=None, max_length=8000)
    unknown: str | None = Field(default=None, max_length=4000)
    reporter_followup: str | None = Field(default=None, max_length=2000)
    angles: str | None = Field(default=None, max_length=4000)
    advice: str | None = Field(default=None, max_length=4000)
    sources: list[SourceIn] | None = Field(default=None, max_length=30)
    photo_id: str | None = Field(default=None, description='A photo from a ticked report, or "" for none')
    photo_note: str | None = Field(default=None, max_length=1000)

    @field_validator(
        "title",
        "summary",
        "known",
        "unknown",
        "reporter_followup",
        "angles",
        "advice",
        "photo_note",
        mode="before",
    )
    @classmethod
    def _text(cls, v):
        # Keep line breaks: these are multi-line boxes.
        return _CONTROL.sub("", v).strip() if isinstance(v, str) else v

    @field_validator("verification")
    @classmethod
    def _verification(cls, v):
        if v is not None and v not in VERIFICATION:
            raise ValueError(f"verification must be one of {', '.join(VERIFICATION)}")
        return v

    @field_validator("county")
    @classmethod
    def _county(cls, v):
        if v not in (None, "") and v not in COUNTY_CODE_BY_NAME:
            raise ValueError("unknown county")
        return v

    @field_validator("topic")
    @classmethod
    def _topic(cls, v):
        if v not in (None, "") and v not in TOPICS:
            raise ValueError(f"topic must be one of {', '.join(TOPICS)}")
        return v


class MaterialIn(BaseModel):
    """The full set of ticked material. Replaces what was ticked before."""

    model_config = ConfigDict(extra="forbid")
    report_refs: list[str] = Field(default_factory=list, max_length=200)
    fact_check_refs: list[str] = Field(default_factory=list, max_length=100)


class LeadSummary(BaseModel):
    ref: str
    status: str
    verification: str
    county: str | None
    topic: str | None
    title: str | None
    summary: str | None
    reports: int
    fact_checks: int
    alert_ref: str | None
    created_by: str
    created_at: datetime
    updated_at: datetime
    sent_at: datetime | None
    sent_by: str | None


class LeadPhoto(BaseModel):
    id: str
    report_ref: str
    position: int
    url: str


class LeadDetail(LeadSummary):
    known: str | None
    unknown: str | None
    reporter_followup: str | None
    angles: str | None
    advice: str | None
    sources: list[dict]
    photo: LeadPhoto | None
    photo_options: list[LeadPhoto] = Field(default_factory=list, description="Photos from the ticked reports")
    photo_note: str | None
    linked_reports: list[ReportSummary]
    linked_fact_checks: list[FactCheckLinkOut]
    history: list[HistoryItem]


class LeadOptions(BaseModel):
    """Material that can be ticked: recent incident reports and approved fact-checks."""

    reports: list[ReportSummary]
    fact_checks: list[FactCheckLinkOut]


class BriefOut(BaseModel):
    text: str


class LeadLinkOut(BaseModel):
    ref: str
    status: str
    title: str | None


# ---------- Dashboard ----------


class DayCount(BaseModel):
    date: str
    count: int


class TrendingClaim(BaseModel):
    ref: str
    claim: str
    headline_en: str | None
    verdict: str | None
    status: str
    topic: str
    this_week: int
    last_week: int


class Dashboard(BaseModel):
    topic: str | None
    active_alerts: int
    alerts_by_severity: dict[str, int]
    claims_7d: int
    claims_prev_7d: int = Field(description="Claim reports in the 7 days before that")
    claims_awaiting_verdict: int = Field(
        description="Open claim reports (new, being checked or fact-checked) with no approved fact-check"
    )
    fact_checks_approved: int
    fact_checks_in_progress: int
    median_days_to_verdict: float | None = Field(
        description="Median days from the first linked report to the approved fact-check"
    )
    verdict_sample: int = Field(description="Approved fact-checks the median is based on")
    story_leads_draft: int
    story_leads_sent_30d: int
    claims_per_day: list[DayCount] = Field(description="Claim reports per day, last 30 days, Nairobi dates")
    trending: list[TrendingClaim] = Field(description="Fact-checks by claim reports linked this week")
    unlinked_claims_7d: int = Field(description="Claim reports this week not linked to any fact-check")
    claim_stages: dict[str, int] = Field(description="Claim reports in the last 30 days by status")
    verdicts: dict[str, int] = Field(description="Approved fact-checks by verdict")
    channels: dict[str, int] = Field(description="Claim reports in the last 30 days by where people saw them")


ReportDetail.model_rebuild()
AlertDetail.model_rebuild()
AttachmentOut.model_rebuild()

"""Claude helpers for the desk: reading a report photo, and drafting a story lead.

What is sent to Anthropic: the photo (already stripped of location and camera data), the report's
text, county, place, kind and numbers, and for story leads the ticked fact-checks. Reporters' contact
details are never sent. Claude's output is a suggestion for the desk, never a verdict.

Every call uses structured outputs (a JSON schema), so the answer always has the same fields, and
server-side fallbacks, so a request declined by a safety classifier is retried on another model.
"""

import base64
import json
import logging
from functools import lru_cache

import anthropic
from fastapi import Depends
from pydantic import BaseModel, ValidationError

from .config import Settings, get_settings

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeUnavailable(Exception):
    """Claude isn't set up, can't be reached, or declined. The message is safe to show the desk."""


# ---------- Photo reading ----------

PHOTO_SYSTEM = """You help the verification desk of Kweli Afya, a Kenyan health-reporting service run by \
Willow Health Media. Members of the public send photos with reports of health events. You describe one \
photo so a desk member can decide how to check the report. You are not deciding whether the report is true.

Rules:
- Describe only what is visible. Say when something is unclear. Don't guess a diagnosis or name a \
disease from a photo.
- Copy any readable text exactly (signs, labels, packaging, documents, screens), in its original language.
- Note clues to time and place: weather, shadows, signage, vehicles, buildings, vegetation, language on \
signs. Say whether they fit the reported county and place.
- Note signs the photo may be old, reused from elsewhere, a screenshot, or edited.
- List anything that could identify a person: faces, names, house or plot numbers, number plates, \
uniforms with names, documents. The desk must remove or blur these before any photo is used.
- Suggest practical checks the desk can do (for example: ask the reporter when it was taken, call the \
named facility, reverse image search).
- Write plain English, short sentences."""

PHOTO_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string", "description": "What the photo shows, in 2-4 sentences"},
        "visible_text": {"type": "string", "description": "Readable text copied exactly, or empty"},
        "matches_report": {"type": "string", "enum": ["consistent", "unclear", "inconsistent"]},
        "matches_report_why": {"type": "string"},
        "time_and_place_clues": {"type": "string"},
        "reuse_or_editing_signs": {"type": "string", "description": "Signs of reuse or editing, or empty"},
        "identifying_details": {"type": "array", "items": {"type": "string"}},
        "checks_to_do": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "description",
        "visible_text",
        "matches_report",
        "matches_report_why",
        "time_and_place_clues",
        "reuse_or_editing_signs",
        "identifying_details",
        "checks_to_do",
    ],
    "additionalProperties": False,
}


class PhotoReading(BaseModel):
    description: str
    visible_text: str
    matches_report: str
    matches_report_why: str
    time_and_place_clues: str
    reuse_or_editing_signs: str
    identifying_details: list[str]
    checks_to_do: list[str]


# ---------- Story lead drafts ----------

LEAD_SYSTEM = """You draft internal story leads for the Willow Health Media newsroom in Kenya, from \
material the Kweli Afya verification desk has ticked. A desk member edits your draft before it is sent. \
Nothing is published as written.

Rules:
- Use only the material given. Don't add facts, numbers, places or quotes from anywhere else.
- Mark unverified reports as unverified. A report is verified only if its desk status is "confirmed".
- Never name a disease or cause unless an approved fact-check or a health authority in the material \
confirms it. Describe what people reported instead ("several people with diarrhoea and vomiting").
- Never name or identify reporters, patients or neighbours, even if a report names them. No house \
numbers, phone numbers or exact addresses.
- Name people to contact by role (for example: county disease surveillance coordinator, facility \
in-charge), never by name.
- Public-health advice must be general and safe, in line with Kenya Ministry of Health guidance, and \
tell anyone seriously ill to go to a health facility or call 999 or 112.
- In "known" and "unknown", one point per line, each starting with "- ". In "known", give the report \
or fact-check reference for each point.
- Plain English, short sentences. The headline is a working headline, not clickbait."""

LEAD_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string", "description": "2-3 sentences: what, where, how sure we are"},
        "known": {"type": "string"},
        "unknown": {"type": "string"},
        "reporter_followup": {"type": "string", "description": "What the desk should ask reporters"},
        "angles": {"type": "string"},
        "advice": {"type": "string"},
    },
    "required": ["title", "summary", "known", "unknown", "reporter_followup", "angles", "advice"],
    "additionalProperties": False,
}


class LeadDraft(BaseModel):
    title: str
    summary: str
    known: str
    unknown: str
    reporter_followup: str
    angles: str
    advice: str


class Claude:
    """Thin wrapper so tests can swap in a fake."""

    def __init__(self, api_key: str, model: str):
        self.model = model
        self._client = anthropic.Anthropic(api_key=api_key, timeout=120.0)

    def _ask(self, system: str, content: list, schema: dict, max_tokens: int = 16000) -> dict:
        try:
            response = self._client.beta.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
                system=system,
                messages=[{"role": "user", "content": content}],
            )
        except anthropic.AuthenticationError:
            raise ClaudeUnavailable("Claude's API key was refused. Check KWELI_ANTHROPIC_API_KEY.") from None
        except anthropic.RateLimitError:
            raise ClaudeUnavailable("Claude is busy right now. Try again in a minute.") from None
        except anthropic.APIConnectionError:
            raise ClaudeUnavailable(
                "Couldn't reach Claude. Check the server's internet connection."
            ) from None
        except anthropic.APIStatusError as e:
            log.warning("Claude request failed: %s %s", e.status_code, e.message)
            raise ClaudeUnavailable(f"Claude returned an error ({e.status_code}). Try again later.") from None
        if response.stop_reason == "refusal":
            raise ClaudeUnavailable("Claude declined to answer this one. Check it by hand.")
        if response.stop_reason == "max_tokens":
            raise ClaudeUnavailable("Claude's answer was cut off. Try again.")
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            raise ClaudeUnavailable("Claude's answer couldn't be read. Try again.") from None

    def read_photo(self, image: bytes, context: str) -> PhotoReading:
        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.standard_b64encode(image).decode(),
                },
            },
            {"type": "text", "text": context},
        ]
        try:
            return PhotoReading.model_validate(self._ask(PHOTO_SYSTEM, content, PHOTO_SCHEMA))
        except ValidationError:
            raise ClaudeUnavailable("Claude's answer couldn't be read. Try again.") from None

    def draft_lead(self, material: str) -> LeadDraft:
        content = [{"type": "text", "text": material}]
        try:
            return LeadDraft.model_validate(self._ask(LEAD_SYSTEM, content, LEAD_SCHEMA))
        except ValidationError:
            raise ClaudeUnavailable("Claude's answer couldn't be read. Try again.") from None


@lru_cache
def _client(api_key: str, model: str) -> Claude:
    return Claude(api_key, model)


def get_claude(settings: Settings = Depends(get_settings)) -> Claude | None:
    """The Claude helper, or None when no API key is set."""
    if not settings.anthropic_api_key:
        return None
    return _client(settings.anthropic_api_key, settings.claude_model)


def require_claude(claude: Claude | None) -> Claude:
    if claude is None:
        raise ClaudeUnavailable(
            "Claude isn't set up on this server. Add KWELI_ANTHROPIC_API_KEY to turn it on."
        )
    return claude

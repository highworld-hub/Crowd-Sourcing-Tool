"""Story leads: the template that drafts a brief from ticked material, and the plain-text brief.

Privacy rules the template follows (the desk must keep to them when editing):
- Report text is never copied in, because it can name reporters, patients or neighbours.
  Only structured facts are used: county, place, kind of event, numbers affected, desk status.
- Reporters' contact details never appear. Follow-up goes through the desk, by report reference.
- No disease is named: events are described by kind ("several people sick"), since only health
  authorities can confirm a diagnosis.
- People to contact are named by role, never by name.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from .alerts import GROUP_LABELS, counted, group_for
from .models import Report, StoryLead

_NAIROBI = ZoneInfo("Africa/Nairobi")

CATEGORY_LABELS = {
    "illness": "several people sick",
    "water": "unsafe water or food",
    "deaths": "unexplained deaths",
    "animals": "sick or dying animals",
    "facility": "a health facility problem",
    "other": "another health event",
}
VERDICT_LABELS = {
    "false": "False",
    "misleading": "Misleading",
    "context": "Missing context",
    "true": "True",
    "unproven": "Unproven",
}
VERIFICATION_LABELS = {
    "unverified": "Unverified: reports from the public, not yet checked",
    "partly_confirmed": "Partly confirmed: some reports confirmed by the desk",
    "confirmed": "Confirmed by the desk",
    "fact_checked": "Based on approved fact-checks",
}
STATUS_WORDS = {
    "new": "not checked yet",
    "verifying": "being checked",
    "confirmed": "confirmed by the desk",
    "not_confirmed": "couldn't be confirmed",
    "sent_to_review": "being fact-checked",
}
# Safe, general advice by kind of event. The desk should check it against current MoH guidance.
ADVICE = {
    "people": (
        "- Anyone who is unwell should go to the nearest health facility. In an emergency, call 999 or 112.\n"
        "- Wash hands with soap and clean water, especially before eating and after using the toilet.\n"
        "- Drink water that has been boiled or treated."
    ),
    "water": (
        "- Boil or treat drinking water until the supply is declared safe.\n"
        "- Wash hands with soap and clean water.\n"
        "- Anyone with diarrhoea or vomiting should seek care at the nearest health facility."
    ),
    "animals": (
        "- Don't touch, slaughter or eat animals that are sick or died suddenly.\n"
        "- Report sick or dead animals to the county veterinary officer.\n"
        "- Anyone who handled a sick animal and feels unwell should go to a health facility."
    ),
    "facility": "- Tell people where else they can get care, and how to raise complaints with the county.",
    "other": (
        "- Anyone who is unwell should go to the nearest health facility. In an emergency, call 999 or 112."
    ),
}


def _day(dt: datetime) -> str:
    return dt.astimezone(_NAIROBI).strftime("%d %b %Y").lstrip("0")


def verification_for(reports: list[Report], approved_fact_checks: int) -> str:
    live = counted(reports)
    if not live:
        return "fact_checked" if approved_fact_checks else "unverified"
    confirmed = sum(1 for r in live if r.status == "confirmed")
    if confirmed == len(live):
        return "confirmed"
    return "partly_confirmed" if confirmed else "unverified"


def template(lead: StoryLead) -> dict:
    """Suggested text for each part of the brief, from the lead's ticked material."""
    reports = counted([r for r in lead.reports if r.kind == "incident"])
    fcs = [f for f in lead.fact_checks if f.status == "approved"]
    counties = sorted({r.county.name for r in reports})
    county = lead.county.name if lead.county else (counties[0] if len(counties) == 1 else None)
    groups = {group_for(r.category) for r in reports}
    group = groups.pop() if len(groups) == 1 else None
    where = county or ", ".join(counties) or "Kenya"
    out: dict = {"verification": verification_for(reports, len(fcs))}

    if reports:
        kind = GROUP_LABELS[group] if group else "health events"
        out["title"] = f"Reports of {kind} in {where}"
        confirmed = sum(1 for r in reports if r.status == "confirmed")
        places = list(dict.fromkeys(r.place.strip() for r in reports if r.place and r.place.strip()))
        first, last = min(r.created_at for r in reports), max(r.created_at for r in reports)
        when = f"on {_day(first)}" if _day(first) == _day(last) else f"between {_day(first)} and {_day(last)}"
        affected = sum(r.affected or 0 for r in reports)
        summary = (
            f"Kweli Afya received {len(reports)} report{'s' if len(reports) != 1 else ''} of {kind} "
            f"from {where}" + (f" ({', '.join(places[:6])})" if places else "") + f" {when}"
        )
        who = {"people": "people", "animals": "animals"}.get(group or "", "people or animals")
        summary += f", with about {affected} {who} affected as reported. " if affected else ". "
        if confirmed == len(reports):
            summary += "The desk has confirmed them."
        elif confirmed:
            summary += f"{confirmed} of them confirmed by the desk; the rest are unverified."
        else:
            summary += "None has been confirmed yet: treat them as unverified."
        out["summary"] = summary
        known = [
            f"- {_day(r.created_at)}, {r.place or r.county.name}: "
            + CATEGORY_LABELS.get(r.category or "other", "another health event")
            + (f", about {r.affected} affected" if r.affected else "")
            + f" ({STATUS_WORDS.get(r.status, r.status)}, {r.ref})"
            for r in reports
        ]
    else:
        known = []
        if fcs:
            out["title"] = fcs[0].headline_en or "Claim: " + fcs[0].claim[:200]
            out["summary"] = (
                f"The desk fact-checked {len(fcs)} claim{'s' if len(fcs) != 1 else ''} people are sharing"
                + (f" in {county}" if county else "")
                + ". "
                + " ".join(
                    f"“{f.claim[:200]}” was rated {VERDICT_LABELS.get(f.verdict or '', 'unrated')}."
                    for f in fcs[:3]
                )
            )
    known += [
        f"- Fact-check {f.ref}: {VERDICT_LABELS.get(f.verdict or '', f.verdict or 'no verdict')}: "
        f"{f.headline_en or f.claim[:200]}"
        for f in fcs
    ]
    if known:
        out["known"] = "\n".join(known)

    unknown = []
    if reports:
        unknown.append("- The cause. No diagnosis has been confirmed by health authorities.")
        unknown.append("- How many people are affected in total, beyond these reports.")
        a = lead.alert
        if a is not None and a.county_informed_at:
            unknown.append(
                f"- What the county health team found. The desk told them on {_day(a.county_informed_at)}."
            )
        else:
            unknown.append("- Whether the county health team is investigating.")
    if unknown:
        out["unknown"] = "\n".join(unknown)

    if reports:
        refs = ", ".join(r.ref for r in reports if r.contact_encrypted is not None)
        out["reporter_followup"] = (
            f"Reporters who left contact details: {refs}. Ask the desk to contact them; "
            "their details are not shared in this brief."
            if refs
            else "None of these reporters left contact details."
        )
        out["angles"] = (
            "- What the county health department is doing, and what residents should do now.\n"
            "- Access to clean water, sanitation and health care in the area."
        )
        if group:
            out["advice"] = ADVICE[group]
    elif fcs:
        out["angles"] = "- Why the claim is spreading, and what the evidence says."
        out["advice"] = "- Share the official guidance cited in the fact-check sources."

    sources = []
    seen = set()
    for f in fcs:
        for s in f.sources or []:
            key = (s.get("title"), s.get("url"))
            if key not in seen:
                seen.add(key)
                sources.append({"title": s.get("title", ""), "url": s.get("url", "")})
    if sources:
        out["sources"] = sources
    if county and lead.county_code is None:
        out["county"] = county
    topics = {f.topic for f in fcs}
    if len(topics) == 1:
        out["topic"] = topics.pop()
    return {k: v for k, v in out.items() if v}


def brief_text(lead: StoryLead) -> str:
    """The whole brief as plain text, for pasting into the newsroom's own tools."""
    lines = [
        f"KWELI AFYA STORY LEAD {lead.ref}",
        "Internal brief from the Willow Health Media verification desk. Not for publication as written.",
        "",
        f"Verification: {VERIFICATION_LABELS.get(lead.verification, lead.verification)}",
    ]
    if lead.county:
        lines.append(f"County: {lead.county.name}")
    if lead.topic:
        lines.append(f"Topic: {lead.topic}")
    lines += ["", f"Working headline: {lead.title or '(none yet)'}"]

    def part(heading: str, body: str | None) -> None:
        if body and body.strip():
            lines.extend(["", heading.upper(), body.strip()])

    part("Summary", lead.summary)
    part("What we know", lead.known)
    part("What we don't know yet", lead.unknown)
    part("Follow-up with the reporter", lead.reporter_followup)
    part("Possible angles", lead.angles)
    part("Public-health advice to include", lead.advice)

    src = [f"- {s.get('title')}" + (f": {s.get('url')}" if s.get("url") else "") for s in lead.sources or []]
    if lead.reports:
        src.append("- Kweli Afya reports (via the desk): " + ", ".join(r.ref for r in lead.reports))
    if lead.fact_checks:
        src.append(
            "- Kweli Afya fact-checks: "
            + ", ".join(
                f"{f.ref} ({VERDICT_LABELS.get(f.verdict or '', 'no verdict')})" for f in lead.fact_checks
            )
        )
    part("Sources", "\n".join(src))

    if lead.photo is not None:
        part(
            "Photo flagged",
            f"Photo {lead.photo.position + 1} from report {lead.photo.report.ref}. "
            + (lead.photo_note.strip() + " " if lead.photo_note else "")
            + "Ask the desk for the file. Before using it, check for faces, names and house numbers, "
            "and get the sender's permission.",
        )
    lines += [
        "",
        f"Prepared by {lead.created_by} on {_day(lead.created_at)}"
        + (
            f". Marked as sent to the newsroom by {lead.sent_by} on {_day(lead.sent_at)}."
            if lead.sent_at
            else "."
        ),
    ]
    return "\n".join(lines) + "\n"


def claude_material(lead: StoryLead, readings: dict) -> str:
    """The ticked material as text for Claude. readings maps attachment id to a photo reading.

    Includes report text (Claude is told never to repeat names from it) and photo descriptions.
    Never includes contact details.
    """
    parts = ["Draft a story lead from this material only.", ""]
    if lead.county:
        parts.append(f"County chosen by the desk: {lead.county.name}")
    if lead.alert is not None:
        parts.append(
            f"These reports were grouped automatically into alert {lead.alert.ref} "
            f"({lead.alert.severity} severity)"
            + (
                f"; the desk told the county health team on {_day(lead.alert.county_informed_at)}."
                if lead.alert.county_informed_at
                else "; the county health team has not been told yet."
            )
        )
    for r in lead.reports:
        parts += [
            "",
            f"REPORT {r.ref} ({'something happening' if r.kind == 'incident' else 'claim or rumour'})",
            f"Received: {_day(r.created_at)}. County: {r.county.name}. Place: {r.place or 'not given'}.",
            f"Kind: {CATEGORY_LABELS.get(r.category or '', r.category or 'not given')}. "
            f"Affected, as reported: {r.affected or 'not given'}.",
            f"Desk status: {STATUS_WORDS.get(r.status, r.status)}"
            + (" (verified)" if r.status == "confirmed" else " (unverified)"),
            f"Reporter left contact details: {'yes' if r.contact_encrypted is not None else 'no'}.",
            "Text from the reporter:",
            r.text,
        ]
        for a in r.attachments:
            reading = readings.get(a.id)
            if reading:
                parts.append(f"Photo {a.position + 1}, as read by Claude: {reading.get('description', '')}")
        for v in r.videos:
            if v.transcript_status == "done" and (v.transcript or {}).get("text"):
                what = "voice note" if v.kind == "audio" else "video"
                parts.append(
                    f"What is said in the {what} (automatic transcript, may contain errors): "
                    + v.transcript["text"]
                )
    for f in lead.fact_checks:
        parts += [
            "",
            f"APPROVED FACT-CHECK {f.ref}: verdict {VERDICT_LABELS.get(f.verdict or '', f.verdict)}",
            f"Claim: {f.claim}",
            f"Headline: {f.headline_en or ''}",
            f"Explanation: {f.explanation_en or ''}",
            "Sources: " + "; ".join(s.get("title", "") for s in f.sources or []),
        ]
    return "\n".join(parts)

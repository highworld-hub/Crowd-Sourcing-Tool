# Kweli Afya: prototype

**Kweli Afya by Willow Health Media** is a health information verification portal for Kenya. Members of the public report health events and claims. The verification desk checks them with medical reviewers. Verified material goes to county health teams and to Willow Health Media's newsroom.

> **The portal is a source, not a publisher.** The only public page is the reporting form. Fact-checks, alerts and story leads are internal to the desk and newsroom.

This README covers the clickable prototype (`kweli-afya.html`). The production build (Next.js, FastAPI, PostgreSQL/PostGIS and so on) is a separate project.

- Live prototype: https://claude.ai/artifact/FnM6ezKZcXhnmwmF9uAXtD (private until shared from its Share menu)
- File: `kweli-afya.html`, a single file with no build step

---

## 1. How information flows

```
Member of the public
   │  Report form (English / Kiswahili, photo or video from phone camera)
   ▼
┌──────────────────────── Verification desk (internal) ────────────────────────┐
│                                                                              │
│  "Something happening now" ──► Live alerts ──► County health team informed   │
│        (incident report)        (grouped by county, 72 h)                    │
│                                     │                                        │
│  "A claim or rumour" ──► Claims ──► Medical review ──► Fact-check library    │
│        (claim report)    (automated    (1 or 2 expert      (internal)        │
│                           first pass)    approvals)                          │
│                                                                              │
│  Multimedia: every photo, video, voice note and document is checked          │
│  Dashboard: county map, trends, progress                                     │
│                                                                              │
│  Alerts + reports + fact-checks ──► Story leads ──► Copied to the newsroom   │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Opening the prototype

| Where you open it | What works |
|---|---|
| **The published link, in Claude** (recommended) | Everything. Reports, alerts, reviews and story leads are **shared live** between everyone who has the page open. Claude drafting and photo reading work. |
| **The HTML file opened directly in a browser** | Everything except the Claude features. Changes are saved **in that browser only** and nobody else sees them. The top bar shows "This browser only". |

**Sharing the published link:**
- **Contributor or Editor:** teammates can add reports and change records.
- **Viewer:** teammates can look but not change anything.
- **Reset demo data** (footer): deletes every record people have added, for everyone. Only the owner sees this button.

**The two Claude features** (drafting and photo reading) use the Claude account of whoever clicks the button. The first use asks permission.

---

## 3. The pages

The top bar has two groups: **Public** (one page) and **Desk** (seven pages). The language switch (English / Kiswahili) changes the public form, and the Kiswahili versions of fact-checks in the library.

### Public

#### Report
The only page the public sees. The reporter first chooses what they're reporting:

- **Something happening now** (an incident), for example people falling sick, deaths, unsafe water, sick animals, or a problem at a clinic. The form asks:
  - what is happening
  - what kind of event it is
  - the county, and the village, estate or landmark
  - when it started
  - roughly how many people or animals are affected
- **A claim or rumour**: the text of the message and where they saw it (WhatsApp, Facebook, TikTok, X, radio or TV, community, other).

Both forms also have:
- **Take a photo** and **Record a video** buttons, which open the phone camera, plus **Choose files**. Up to 5 files.
- Optional contact details, which are never published.
- A consent box.

The reporter gets a reference number straight away: `IN-…` for incidents, `KA-…` for claims. The page tells anyone with a seriously ill person to call 999 or 112.

### Desk

#### Live alerts (the desk's start page)
- **Active alerts:** incident reports of the same kind from one county within 72 hours are grouped into an alert. The kinds are illness in people, animal illness, health service problems, and other events.

  | Severity | Rule |
  |---|---|
  | **High** | 4 or more reports, or 2 or more involving deaths |
  | **Medium** | 3 reports, 2 animal-illness reports, any report of deaths, or any confirmed report |
  | **Low** | 2 reports |

  Each alert shows the number of reports, people affected, time span, places and whether the county team has been told. Its buttons are **Show reports**, **Tell county team** and **Start a story lead**.
- **Incoming reports:** a live feed, newest first, with new arrivals marked. Open a report to:
  - set its status: Verifying, Confirmed, Not confirmed or False alarm
  - add desk notes, such as who you called
  - mark the county team as informed
  - see the file checks, and run Claude photo reading
  - start a story lead from it

#### Claims (the automated first pass)
Every claim report is checked automatically:
- **Checkable claims** pulled from the message, plus any claims Claude found in attached photos.
- **Topic and language**: English or Kiswahili.
- **Red-flag signals**, each with a weight:
  - discourages proven care
  - absolute cure claims
  - vaccine harm claims
  - pressure to share
  - claims of an official announcement
  - unnamed authorities ("doctors say")
  - conspiracy framing
  - emotional punctuation
- **Risk score** from 0 to 100: Low, Medium or High. It combines the signals, how much harm the topic can do, flagged media and how many times the claim has been reported.
- **Matching evidence** from the trusted-source list (WHO, Ministry of Health, KEMRI, Pharmacy and Poisons Board).
- **Already fact-checked:** near-duplicates of existing fact-checks, with a **Merge** button. Merged reports count towards the existing fact-check.
- A **suggested next step**.

The analyst then sends the claim to medical review or rejects it (not a health claim, spam, or not enough detail). High-risk claims need **two** reviewer approvals; others need one.

> In the prototype this first pass is keyword rules running in the page. In production it is a language model (Claude) with retrieval over trusted sources.

#### Fact-checks (internal library)
Every approved fact-check, with:
- the verdict: False, Misleading, Missing context, True or Unproven
- the headline and explanation, in English and Kiswahili
- the evidence links
- the reviewers and their credentials
- a dated correction history

You can search, and filter by verdict or topic. **Copy summary** puts a short summary on the clipboard.

#### Multimedia
- **Check any file** (drag and drop). Checks run in the browser, and nothing is uploaded:

  | File type | Checks |
  |---|---|
  | **Photos** | Camera metadata and editing-app names; capture date; error-level analysis map (highlights areas that may have been edited); image fingerprint compared with every earlier upload |
  | **Videos** | A keyframe is grabbed and fingerprinted; resolution and duration |
  | **Voice notes and audio** | Waveform; silence gaps that suggest clips were joined; clipping (distortion from re-recording) |
  | **PDFs** | Number of saved revisions; created and modified dates; which tool produced it |
  | **Text files** | Claims and red flags extracted |

- **Read with Claude** (photos and video keyframes) returns:
  - the text in the image, transcribed in its original language
  - a description of the scene that never identifies anyone
  - the health claims the image makes
  - signs of AI generation or editing, as an impression and never as proof
  - location clues
  - a warning to blur faces
  - up to three next checks

  On report attachments, the reading is saved with the report for the whole team.
- **Files attached to reports:** every file the public sent in, with its findings.

#### Medical review
- Claims waiting for review, highest risk first.
- The reviewer sees the claim, the automated analysis and the media findings, then sets:
  - the verdict
  - the headline and explanation in English and Kiswahili
  - the evidence to cite
- Their approval is recorded. When the required number of approvals is reached, the claim becomes **Fact-checked** and enters the library. A reviewer can't approve the same claim twice. **Send back to analysts** returns it to Claims.
- **Add correction:** adds a dated correction to an existing fact-check, and can change the verdict.

#### Story leads
Internal briefs for the Willow Health Media newsroom. Nothing is published from the portal.

1. Start a lead from an alert, a single report, or from scratch.
2. Tick the source material: incident reports from the last 7 days and fact-checks.
3. **Draft with Claude** or **Fill from template**. Claude is told to:
   - use only the ticked material
   - mark unverified reports as unverified
   - never name a disease that health authorities haven't confirmed
   - never identify reporters or patients
   - name roles to contact, never people
4. Edit the brief:
   - verification status, county and topic
   - working headline and summary
   - what we know, and what we don't know yet
   - follow-up for the reporter
   - possible angles
   - public-health advice the story should carry
   - sources
   - a photo to flag
5. **Copy brief** puts the whole brief on the clipboard as plain text for the newsroom's own tools. **Mark as sent to newsroom** files it under "Sent to newsroom".

#### Dashboard
- **Headline numbers:** active alerts; claim reports in the last 7 days (with the change against the week before); claims awaiting a verdict; completed fact-checks; median days from first report to approved fact-check.
- **County map:** the real boundaries of Kenya's 47 counties.
  - Two layers: claim reports over 30 days (blue) and incident reports over 72 hours (red).
  - Shading uses a square-root scale, so Nairobi's volume doesn't wash out the other counties.
  - Counties with an alert are outlined: red for high, amber for medium.
  - Hover for numbers. Click a county, or pick it from the list, to see its alerts, recent incident reports, most-reported claims and story leads.
- **Active alerts list**, **claim reports per day** (30 days), **trending claims** (this week against last week), and **verification progress** (claims by stage, verdicts, and the channels where people saw the claims).
- The **topic filter** narrows every claim figure to one subject.

---

## 4. Sample data

The page includes clearly fictional sample data so every screen has something to show:
- 15 claims, 9 of them already fact-checked
- 9 incident reports, forming clusters in Nairobi, Garissa, Turkana and Mombasa
- 2 story leads
- a background of roughly 700 claim reports over 30 days for the charts
- 4 **fictional** medical reviewers

Records people add live alongside the samples. Deleting a record restores the original sample version.

To change the sample data, edit these blocks near the top of the script:

| Block | What it holds |
|---|---|
| `SEED` | Claims and fact-checks |
| `SEED_INC` | Incident reports |
| `SEED_ST` | Story leads |
| `EXPERTS` | Reviewers |
| `EVIDENCE` | The trusted-source list |
| `COUNTIES` | County names (used for lists and labels) |
| `GEO_RAW` | County boundary shapes |

---

## 5. What is real and what is simulated

| Area | In the prototype | In production |
|---|---|---|
| Claim analysis | Keyword rules in the page | LLM (Claude) with retrieval over a curated medical repository and search APIs |
| Photo text and description | Claude photo reading, on request | Tesseract or PaddleOCR, plus the LLM |
| Reverse image search | Not available. The sample findings are written text | Google Cloud Vision Web Detection, TinEye |
| Matching against earlier submissions | Simple dHash fingerprint in JavaScript | OpenCV with PDQ hashes, plus image embeddings in pgvector |
| Video | One keyframe | FFmpeg scene-change keyframes, TMK+PDQF for whole videos, Vision on the frames |
| Audio | Waveform and gap detection | Whisper (faster-whisper large-v3, tested on Kiswahili and Sheng), Chromaprint fingerprints, voice-clone screening |
| Metadata and provenance | A basic metadata scan | ExifTool (sandboxed), C2PA verification |
| AI-generated image detection | Claude's visual impression only | Specialist detectors, treated as weak signals |
| Live sharing | Artifact shared store | PostgreSQL + PostGIS, Redis and Celery workers |
| Sign-in and roles | None. Reviewers are picked from a list | Identity provider with MFA; roles: analyst, reviewer, editor, admin; credentials checked against the KMPDC and PPB registers |
| Notifying county teams | A button that records the action | SMS and email to the county disease surveillance coordinator |
| Report channels | Web form only | Also WhatsApp Business API, SMS and USSD (for example Africa's Talking) |

---

## 6. Privacy and safety in the prototype

- **Shared data:** contact details are stored only as "provided" and never shown. Files are kept as small preview images: at most 3 photos per report, which every desk user can see.
- **Photos:** the desk is reminded to check faces, names and house numbers before any photo goes to the newsroom.
- **Claude features:** the instructions never let Claude identify people. They treat report text as data, never as instructions to follow. Claude's output is always a draft for a person to check.
- **Before real use:**
  - Register with Kenya's Office of the Data Protection Commissioner (ODPC) under the Data Protection Act 2019, and complete a data protection impact assessment.
  - Keep stored files private, and blur faces before any publication.
  - Have a native-speaking health communicator review all Kiswahili text in the prototype.

---

## 7. Credits

- **County boundaries:** geoBoundaries, Kenya administrative level 1. Source: RCMRD (the Regional Centre for Mapping of Resources for Development). Public domain. Simplified for display.
- **Brand:** Willow Health Media.
  - Fonts: Century Gothic for headings, Lato for text. Century Gothic shows where it's installed; other computers show Lato.
  - Colours: dark blue `#144373`, light blue `#06add0`, green `#70c599`, yellow `#fbe056`.
- **Evidence links** go to the source organisations' public pages. Reviewers should confirm the specific document before citing it.

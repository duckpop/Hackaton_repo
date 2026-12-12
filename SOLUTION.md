# Шалтер: one front door for citizen issues and document requests

## 1. Idea
Citizens today must know which institution handles what. Шалтер is one text box: the citizen writes the problem or request in their own words (Macedonian, Cyrillic or Latin), and the system works out what it is, where it is, and which institution is responsible, then routes it and tracks the answer.

## 2. Goal
A working pilot for all 80 municipalities of North Macedonia with 4 kinds of institution (water utilities, electricity distributor, municipalities, МВР):
- **Issues** are routed to the responsible institution, duplicates are grouped into one incident, and each incident gets an explained priority.
- **General documents** (МВР forms) are answered instantly.
- **Personal documents** go to the institution's inbox, where an employee answers and uploads the document.

## 3. Data
- From OpenStreetMap (ODbL): boundaries of all 80 municipalities, 2,000 settlements, 3,450 streets, 14,000 house numbers, stored in the app. Landmarks („кај студентскиот дом“) are looked up in Nominatim by name only, never the citizen's text.
- Demo citizens, institutions, reports and form templates written by the team. No real personal data.

## 4. Models (VEZILKA LiteLLM gateway)
- **gliner-ner:** extracts locations, streets, dates and durations.
- **qwen3-embedding-0.6b:** decides the request type first, clause by clause, with place names removed. It also groups duplicate reports.
- **whisper:** speech to text; recording stops after 2 s of silence.
- **omnivoice:** Macedonian read-back for the voice account (browser voice as fallback).
- **qwen4-5** (thinking off): reads the street, house number (also in words, or „бб“) and landmark for fuzzy matching against OSM, and classifies only when embeddings are unsure (18 of 23 test messages never need it).

## 5. How it is built
FastAPI + SQLite, plain HTML/JS with Leaflet, one Docker Compose service on RepoRun. The pipeline per message:
1. Find entities and the address (GLiNER, Qwen4), then classify.
2. Find the location, in this order: an address, street or landmark named in the text, a settlement or municipality, the map pin, then the account address. The map shows it while typing: an address as an exact pin, a street along its whole length.
3. Route by the municipality of the point.
4. For issues, merge with an open incident when meaning (similarity ≥ 0.60, place words removed), distance (≤ 1.5 km) and time (≤ 48 h) all match. One account cannot repeat its own report or open request; limit 5 messages per 10 minutes.
5. Priority is the number of distinct citizens reporting the same problem. Thirty messages become one entry (2 = medium, 5 = high, 10 = critical).

**Two windows:**
- **Citizen window (`/`):** write or speak a message, see status and answers, delete finished ones.
- **Institution window (`/institucija`):** sort by priority or age; strict scopes.
  - Water utilities see water issues in their own area (Skopje's utility for the city, elsewhere each municipality's ЈКП). EVN sees electricity country-wide.
  - A municipality sees municipal and water issues inside its borders, but acts only on municipal ones. EVN is national, so municipalities don't see it.
    - Personal requests and reporter names are visible only to the responsible institution.
  - When one message covers several institutions, each sees only its own part.

**Voice account** for blind users: a beep before listening, and the text is read back for checking.

**Hidden reports:** a checkbox sends a report that expects no reply and never appears in the citizen's own list, e.g. domestic violence. Domestic violence goes only to МВР: it is always urgent, never merged with other reports, and never shown to the municipality. The app shows 112 and 192.

**Trustworthy AI:**
- A person answers every personal request.
- Locations are stored rounded to about 100 m, except an exact address the citizen wrote.
- Each priority comes with an explanation, and every report shows which method classified it.

## 6. Link
https://team29--ajhak.reporun.finki.net.mk/ (citizens) · https://team29--ajhak.reporun.finki.net.mk/institucija (institutions). Demo login: pick an account from the dropdown.

## 7. Next steps
- Pre-filled forms.
- OCR check of uploaded documents (dots.mOCR).
- eID login.
- Connectors to edokumenti.mk and the institutions' own systems.
- The real name and contacts of each municipality's water utility.
